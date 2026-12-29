"""The page of open tenders, newest awards and failed tenders; it never reads a contractor."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from itertools import groupby
from typing import NamedTuple
from urllib.parse import quote, urlencode

from public_spend.portal import layout, records, returns, tenders, text
from public_spend.portal.branches import BRANCHES
from public_spend.portal.cpv import cpv_name
from public_spend.portal.data import Reader
from public_spend.portal.html import Html, join, tag
from public_spend.portal.regions import REGIONS, UNKNOWN, region
from public_spend.portal.words import MAX_WORDS, MIN_LENGTH, Words, clean
from public_spend.privacy import MASKED

PATH = "/najnowsze"
# Shorter than in the search of buyers: with every box ticked the address must stay below
# ``app.MAX_QUERY_STRING``, and one typed character can take nine there.
MAX_TYPED = 50
OPEN, AWARDS, RETURNS = "otwarte", "udzielone", "wroci"
_VIEWS = {OPEN: tenders.HEADING, AWARDS: "Udzielone zamówienia", RETURNS: "Może wrócić"}
_TIMES = {"": "dowolny", "7": "co najmniej 7 dni", "14": "co najmniej 14 dni"}
_ORDERS = {tenders.NEWEST: "najnowsze ogłoszenia", tenders.NEAREST: "najbliższy termin"}
_DAYS = {"3": "3 dni", "7": "7 dni", "30": "30 dni"}
_MINIMUM = {
    "": "dowolna",
    "100000": "od 100 tys. zł",
    "1000000": "od 1 mln zł",
    "10000000": "od 10 mln zł",
}
_REASONS = {"": "dowolny", "no_offers": "brak ofert", "over_budget": "oferty ponad budżet"}
_FORMS = {
    OPEN: ("otwarty przetarg", "otwarte przetargi", "otwartych przetargów"),
    AWARDS: ("ogłoszenie", "ogłoszenia", "ogłoszeń"),
    RETURNS: ("unieważniony przetarg", "unieważnione przetargi", "unieważnionych przetargów"),
}


class _Select(NamedTuple):
    """A filter with one value that only ``view`` uses."""

    view: str
    parameter: str
    label: str
    options: dict[str, str]


# By the field of ``Filters``, whose default is the value that stays out of the addresses.
_SELECTS = {
    "time": _Select(OPEN, "czas", "Czas na ofertę", _TIMES),
    "order": _Select(OPEN, "sort", "Kolejność", _ORDERS),
    "days": _Select(AWARDS, "dni", "Ostatnie", _DAYS),
    "minimum": _Select(AWARDS, "od", "Kwota", _MINIMUM),
    "reason": _Select(RETURNS, "powod", "Powód unieważnienia", _REASONS),
}
# Each is a field of ``Filters`` with the chosen values and one of a row with its own values.
_CHOICES = {"branches": BRANCHES, "regions": REGIONS}

# One row per notice and buyer of the period. Amounts are added within one currency: PLN when the
# notice has any, as currencies cannot be compared. The amount of a joint partner is already in the
# sum at another row, so it does not count as left out.
_AWARDS = """
with picked as materialized (
    select a.source, coalesce(a.notice_number, a.award_id) as notice, a.notice_number, a.buyer_id,
        b.name as buyer_name, b.locality as buyer_locality, a.buyer_voivodeship, a.published_on,
        a.lot_number, left(a.cpv, 8) as code, a.currency, a.value, a.summable_value, a.value_status
    from award as a join buyer as b on b.buyer_id = a.buyer_id
    where a.published_on > ? and b.name <> ?
),
sums as (
    select source, notice, buyer_id, currency, sum(summable_value) as amount
    from picked where value_status = 'counted' and summable_value is not null group by all
),
total as (
    select distinct on (source, notice, buyer_id) * from sums
    order by source, notice, buyer_id, (currency is not distinct from 'PLN') desc,
        amount desc, currency
),
subject as (
    select p.source, p.notice, p.buyer_id, p.code, count(*) as n,
        sum(p.summable_value) filter (
            where p.value_status = 'counted' and p.currency is not distinct from t.currency
        ) as amount
    from picked as p left join total as t
        on t.source = p.source and t.notice = p.notice and t.buyer_id = p.buyer_id
    where p.code is not null
    group by all
),
heading as (
    select source, notice, buyer_id, list(code) as codes,
        first(code order by amount desc nulls last, n desc, code) as code
    from subject group by source, notice, buyer_id
)
select p.source, p.buyer_id, t.currency, t.amount, h.code, h.codes,
    any_value(p.notice_number) as notice_number, any_value(p.buyer_name) as buyer_name,
    any_value(p.buyer_locality) as buyer_locality, min(p.buyer_voivodeship) as buyer_voivodeship,
    max(p.published_on) as published_on, count(distinct p.lot_number) as lots,
    bool_or(p.value is not null) as priced,
    bool_or(
        p.value_status not in ('counted', 'joint_partner')
        or (p.value_status = 'counted' and p.currency is distinct from t.currency)
    ) as left_out
from picked as p
left join total as t on t.source = p.source and t.notice = p.notice and t.buyer_id = p.buyer_id
left join heading as h on h.source = p.source and h.notice = p.notice and h.buyer_id = p.buyer_id
group by p.source, p.notice, p.buyer_id, t.currency, t.amount, h.code, h.codes
order by max(p.published_on) desc, t.amount is null, t.currency is distinct from 'PLN',
    t.amount desc, p.source, p.notice, p.buyer_id
"""


@dataclass(frozen=True)
class Filters:
    """What the address asks for; anything unknown in it became the default.

    Each field of ``_SELECTS`` belongs to one view. The other views carry it in their addresses, so
    that it is still set on the way back.
    """

    view: str = OPEN
    time: str = ""
    order: str = tenders.NEWEST
    days: str = "7"
    minimum: str = ""
    reason: str = ""
    branches: tuple[str, ...] = ()
    regions: tuple[str, ...] = ()
    typed: str = ""

    @classmethod
    def read(cls, parameters: dict[str, list[str]]) -> Filters:
        """The filters of a parsed query string."""
        chosen = {}
        for field, select in _SELECTS.items():
            value = parameters.get(select.parameter, [""])[0]
            chosen[field] = value if value in select.options else getattr(cls, field)
        found = cls(
            **chosen,
            **{field: choice.read(parameters) for field, choice in _CHOICES.items()},
            typed=clean(parameters.get("q", [""])[0], MAX_TYPED),
        )
        view = parameters.get("widok", [""])[0]
        if view not in _VIEWS:
            # The awards were the default once: an old address with a filter of theirs means them,
            # also at its default, which the form sent too.
            old = any(
                select.view == AWARDS
                and parameters.get(select.parameter, [None])[0] in select.options
                for select in _SELECTS.values()
            )
            view = AWARDS if old else OPEN
        return replace(found, view=view)

    def _changed(self, *views: str) -> dict[str, str]:
        """The parameters of the selects of ``views`` that are not at their default."""
        return {
            select.parameter: getattr(self, field)
            for field, select in _SELECTS.items()
            if select.view in views and getattr(self, field) != getattr(Filters, field)
        }

    def parameters(self) -> dict[str, object]:
        """The parameters that lead back here, without defaults."""
        implied = self.view == OPEN and not self._changed(AWARDS)
        chosen: dict[str, object] = {"widok": "" if implied else self.view}
        chosen |= self._changed(*_VIEWS)
        chosen |= {choice.parameter: getattr(self, field) for field, choice in _CHOICES.items()}
        chosen["q"] = self.typed
        return {name: value for name, value in chosen.items() if value}

    def address(self) -> str:
        """The address of the first page with these filters."""
        query = urlencode(self.parameters(), doseq=True)
        return f"{PATH}?{query}" if query else PATH

    def accept(self, row: dict) -> bool:
        """Whether ``row`` has a chosen value of every choice in which something is chosen."""
        for field in _CHOICES:
            chosen = getattr(self, field)
            if chosen and not set(chosen) & set(row[field]):
                return False
        return True


def _found(
    reader: Reader, filters: Filters, last: date | None, today: date, now: datetime
) -> list[dict]:
    """The rows of the view under its own filters, each with the branches it belongs to."""
    # A view holds a few thousand short rows, so one query serves the counts and every page.
    if filters.view == AWARDS:
        if last is None:
            return []
        return [
            row | {"branches": {code[:2] for code in row["codes"] or ()}}
            for row in reader.rows(_AWARDS, last - timedelta(days=int(filters.days)), MASKED)
            if _reaches(row, filters.minimum)
        ]
    if filters.view == RETURNS:
        rows = [
            row for row in returns.waiting(reader, today) if filters.reason in ("", row["reason"])
        ]
    else:
        earliest = now.date() + timedelta(days=int(filters.time or 0))
        rows = [
            row
            for row in tenders.still_open(reader, now, filters.order)
            if row["deadline_on"] >= earliest
        ]
    return [row | {"branches": [row["cpv"][:2]] if row["cpv"] else []} for row in rows]


def newest(
    reader: Reader, parameters: dict[str, list[str]], current: int, today: date, now: datetime
) -> Html:
    """The body of ``/najnowsze``; ``now`` is the Warsaw time that deadlines are compared with."""
    filters = Filters.read(parameters)
    last = reader.one("select max(published_on) as last from award")["last"]
    found = _found(reader, filters, last, today, now)
    words = Words.read(filters.typed)
    if words.used:
        matches = words.matcher()
        found = [
            row
            for row in found
            if matches(
                [row["buyer_name"], row["buyer_locality"], row.get("title"), *_branch_names(row)]
            )
        ]
    found = [row | {"regions": [region(row["buyer_voivodeship"])]} for row in found]
    # A count says what ticking the box would find, so it follows the other filters only.
    counts = {}
    for field in _CHOICES:
        others = replace(filters, **{field: ()})
        counts[field] = Counter(
            value for row in found if others.accept(row) for value in row[field]
        )
    listed = [row for row in found if filters.accept(row)]
    return join(
        tag("h1", "Najnowsze"),
        tag(
            "p",
            "Gdzie można teraz złożyć ofertę, co urzędy w całej Polsce ostatnio zamówiły i które "
            "nieudane przetargi mogą wrócić. ",
            # The day is that of the awards, and an open tender can be newer.
            filters.view != OPEN and last and f"Najnowszy dzień w danych: {text.day(last)}.",
            class_="lead",
        ),
        _tabs(filters),
        _form(filters, words, counts),
        _chosen(filters, words),
        # The form can fill a phone screen, so this also stands right above the list.
        words.short
        and not words.used
        and tag(
            "p",
            f"Lista nie jest zawężona słowem: wpisz co najmniej {MIN_LENGTH} znaki.",
            class_="said",
        ),
        _results(reader, filters, words, listed, current, counts["regions"][UNKNOWN], now),
        _notes(filters),
    )


def _branch_names(row: dict) -> list[str | None]:
    codes = [row["cpv"]] if "cpv" in row else row["codes"] or []
    return [cpv_name(code) for code in codes]


def _reaches(row: dict, minimum: str) -> bool:
    if not minimum:
        return True
    return row["currency"] == "PLN" and row["amount"] >= int(minimum)


def _tabs(filters: Filters) -> Html:
    links = [
        tag(
            "li",
            tag(
                "a",
                label,
                href=replace(filters, view=view).address(),
                aria_current="page" if view == filters.view else None,
            ),
        )
        for view, label in _VIEWS.items()
    ]
    return tag("nav", tag("ul", links), class_="tabs", aria_label="Widok")


def _select(label: str, name: str, options: dict[str, str], chosen: str) -> Html:
    return tag(
        "label",
        label,
        tag(
            "select",
            [
                tag("option", words, value=value, selected="" if value == chosen else None)
                for value, words in options.items()
            ],
            name=name,
        ),
    )


def _quoted(words: tuple[str, ...]) -> str:
    return ", ".join(f"„{word}”" for word in words)


def _searched(view: str) -> str:
    """Where the words are looked for; only open tenders have titles."""
    title = "tytule, " if view == OPEN else ""
    return f"w {title}nazwie zamawiającego, miejscowości lub branży"


def _word_field(filters: Filters, words: Words) -> Html:
    """The text field, its hint and what of the typed text is not looked for."""
    field = tag(
        "input",
        type="search",
        name="q",
        value=filters.typed,
        maxlength=MAX_TYPED,
        aria_describedby="slowo",
    )
    return tag(
        "div",
        tag("label", f"Słowo {_searched(filters.view)}", field),
        tag(
            "p",
            "Na przykład „szkoła” albo „dróg”. Wystarczy część słowa, co najmniej "
            f"{MIN_LENGTH} znaki, a krótsza forma znajdzie więcej. Gdy wpiszesz kilka słów, "
            "muszą pasować wszystkie.",
            id="slowo",
            class_="detail",
        ),
        words.short
        and tag(
            "p",
            f"Nie szukamy słów krótszych niż {MIN_LENGTH} znaki: {_quoted(words.short)}.",
            class_="said",
        ),
        words.extra
        and tag(
            "p",
            f"Szukamy najwyżej {MAX_WORDS} słów, więc pomijamy: {_quoted(words.extra)}.",
            class_="said",
        ),
        class_="word",
    )


def _form(filters: Filters, words: Words, counts: dict[str, Counter]) -> Html:
    own = [
        _select(select.label, select.parameter, select.options, getattr(filters, field))
        for field, select in _SELECTS.items()
        if select.view == filters.view
    ]
    others = [select.parameter for select in _SELECTS.values() if select.view != filters.view]
    carried = ("widok", *others)
    parameters = filters.parameters()
    return tag(
        "form",
        [
            tag("input", type="hidden", name=name, value=parameters[name])
            for name in carried
            if name in parameters
        ],
        tag("div", own, class_="row"),
        _word_field(filters, words),
        [
            choice.field(getattr(filters, field), counts[field])
            for field, choice in _CHOICES.items()
        ],
        tag("button", "Pokaż", type="submit"),
        action=PATH,
        method="get",
        class_="filters",
    )


def _chosen(filters: Filters, words: Words) -> Html | None:
    links = []
    if words.used:
        label = f"{'słowo' if len(words.used) == 1 else 'słowa'}: {' '.join(words.used)}"
        links.append(
            tag(
                "a",
                f"{label} ×",
                href=replace(filters, typed="").address(),
                aria_label=f"Usuń {label}",
            )
        )
    for field, choice in _CHOICES.items():
        chosen = getattr(filters, field)
        for value in chosen:
            rest = tuple(other for other in chosen if other != value)
            links.append(choice.removal_link(value, replace(filters, **{field: rest}).address()))
    if not links:
        return None
    # The filters of the other views are not seen here, so none of them may stay behind.
    unseen = {
        field: getattr(Filters, field)
        for field, select in _SELECTS.items()
        if select.view != filters.view
    }
    cleared = replace(filters, branches=(), regions=(), typed="", **unseen)
    links.append(tag("a", "wyczyść", href=cleared.address()))
    return tag(
        "nav",
        tag("ul", [tag("li", link) for link in links]),
        class_="chips",
        aria_label="Wybrane słowa, branże i województwa",
    )


def _without_region(filters: Filters, count: int) -> Html | None:
    """How many entries the chosen voivodeships leave out only because theirs is not known."""
    if not count or not filters.regions or UNKNOWN in filters.regions:
        return None
    forms = _FORMS[filters.view]
    first, one = ("Kolejne", "to") if filters.view == AWARDS else ("Kolejny", "ten")
    link = replace(filters, regions=(*filters.regions, UNKNOWN)).address()
    return tag(
        "p",
        f"{first if count == 1 else 'Kolejne'} {text.number(count)} {text.plural(count, *forms)} "
        f"{text.plural(count, 'nie ma', 'nie mają', 'nie ma')} województwa. ",
        tag("a", f"Pokaż także {one if count == 1 else 'te'}", href=link),
    )


def _results(
    reader: Reader,
    filters: Filters,
    words: Words,
    rows: list[dict],
    current: int,
    unknown: int,
    now: datetime,
) -> Html:
    without_region = _without_region(filters, unknown)
    if not rows:
        others = {
            OPEN: "lub czasu na ofertę",
            AWARDS: "lub kwoty albo z dłuższym okresem",
            RETURNS: "i powodu",
        }[filters.view]
        without = "" if filters.view == OPEN else ", a nie w tytułach, bo ta lista ich nie ma"
        return join(
            layout.empty(
                "Nic nie pasuje do tych filtrów.",
                words.used
                and f"Szukaliśmy {_quoted(words.used)} tylko {_searched(filters.view)}{without}. "
                "Spróbuj krótszej formy słowa. ",
                f"Spróbuj z mniejszą liczbą filtrów, na przykład bez branży, województwa {others}.",
            ),
            without_region,
        )
    count = len(rows)
    current, limit, offset = layout.page_slice(current, count)
    page = rows[offset : offset + limit]
    if filters.view == OPEN:
        hints = tenders.hints(reader, page)
        items = [
            tenders.record(
                row, now.date(), _buyer(row), _region(row), hint=hints.get(row["buyer_id"])
            )
            for row in page
        ]
        lists = [tag("p", tenders.NOTE, class_="detail"), records.listing(items)]
    elif filters.view == RETURNS:
        lists = returns.listing(page, _return)
    else:
        lists = [
            [
                tag("h3", text.day_in_words(day), class_="list"),
                records.listing([_award(row) for row in group]),
            ]
            for day, group in groupby(page, key=lambda row: row["published_on"])
        ]
    return tag(
        "section",
        tag("h2", f"{text.number(count)} {text.plural(count, *_FORMS[filters.view])}", id="s"),
        without_region,
        lists,
        layout.pages(PATH, filters.parameters(), "s", current, count),
    )


def _buyer(row: dict) -> Html:
    name = row["buyer_name"]
    # Only an open tender can be of a buyer without a page.
    if row["buyer_id"]:
        name = tag("a", name, href=f"/zamawiajacy/{quote(row['buyer_id'], safe=':')}")
    return join(name, row["buyer_locality"] and f", {row['buyer_locality']}")


def _region(row: dict) -> str | None:
    # Apart from the town: the notice of a branch can name another voivodeship than its buyer.
    return text.seat(None, row["buyer_voivodeship"])


def _award(row: dict) -> Html:
    heading = records.subject(row["code"])
    if len(row["codes"] or ()) > 1:
        heading += " i inne"
    if row["amount"] is not None:
        amount = text.money(row["amount"], row["currency"])
        status = "bez części kwot z ogłoszenia" if row["left_out"] else None
    else:
        amount = "bez kwoty"
        status = "kwota jest w ogłoszeniu, ale może nie być wydatkiem" if row["priced"] else None
    lots = row["lots"]
    return layout.record(
        row["source"],
        heading,
        amount,
        status,
        _buyer(row),
        _region(row),
        text.SOURCES[row["source"]],
        lots > 1 and f"{text.number(lots)} {text.plural(lots, 'część', 'części', 'części')}",
        records.notice_link(row["source"], row["notice_number"]),
    )


def _return(row: dict) -> Html:
    return layout.record(
        "bzp",
        records.subject(row["cpv"]),
        returns.REASONS[row["reason"]],
        f"Może wrócić do {text.day(row['return_until'])}",
        _buyer(row),
        _region(row),
        f"unieważniony {text.day(row['cancelled_on'])}",
        records.notice_link("bzp", row["notice_number"]),
        None if row["cpv"] else returns.NO_CODE,
        returns.awarded_since(row),
    )


def _notes(filters: Filters) -> Html:
    if filters.view == OPEN:
        return layout.notes(
            "Dużych przetargów ogłaszanych w TED tu nie ma.",
            "Tytuł, który może zawierać nazwisko osoby, ukrywamy i podajemy zamiast niego branżę.",
            "Przetarg bez kodu branży (CPV) nie należy do żadnej branży.",
            text.SEAT_NOTE,
            layout.method_link(tenders.ANCHOR),
            layout.method_link("porownanie"),
            layout.method_link("slowniczek"),
        )
    if filters.view == RETURNS:
        return layout.notes(
            "To krajowe przetargi (BZP) unieważnione z braku ofert lub pieniędzy, których urząd "
            "jeszcze nie ogłosił ponownie. Nowsze ogłoszenie mogło się już ukazać.",
            "Ten sam zamawiający i kod branży (CPV) nie dowodzą, że to ten sam zakup.",
            "Przetarg bez kodu branży (CPV) nie należy do żadnej branży.",
            text.SEAT_NOTE,
            layout.method_link("slowniczek"),
        )
    return layout.notes(
        "Ogłoszenie na kilka branż znajdziesz w każdej z nich, a kwota zawsze dotyczy całego "
        "ogłoszenia.",
        text.SEAT_NOTE,
        "Okres liczymy wstecz od najnowszego dnia w danych, a nie od dzisiaj.",
        "Kwot w innych walutach nie przeliczamy: stoją za kwotami w złotych, a filtr kwoty je "
        "pomija.",
        "Ta sama umowa może być w TED i w BZP.",
        layout.method_link("sumy"),
        layout.method_link("slowniczek"),
    )
