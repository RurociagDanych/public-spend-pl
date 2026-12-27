"""The page of the newest awards and failed tenders of all buyers; it never reads a contractor."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, replace
from datetime import date, timedelta
from itertools import groupby
from urllib.parse import quote, urlencode

from public_spend.portal import layout, records, returns, text
from public_spend.portal.branches import BRANCHES, branch_name, by_name
from public_spend.portal.cpv import cpv_name
from public_spend.portal.data import Reader
from public_spend.portal.html import Html, join, tag
from public_spend.privacy import MASKED

PATH = "/najnowsze"
AWARDS, RETURNS = "udzielone", "wroci"
_VIEWS = {AWARDS: "Udzielone zamówienia", RETURNS: "Może wrócić"}
# The first value of each filter is its default and stays out of the addresses.
_DAYS = {"7": "7 dni", "3": "3 dni", "30": "30 dni"}
_MINIMUM = {
    "": "dowolna",
    "100000": "od 100 tys. zł",
    "1000000": "od 1 mln zł",
    "10000000": "od 10 mln zł",
}
_REASONS = {"": "dowolny", "no_offers": "brak ofert", "over_budget": "oferty ponad budżet"}
_SOURCES = {
    "bzp": "BZP, przetargi krajowe",
    "ted": "TED, duże przetargi ogłaszane w całej UE",
}

# One row per notice and buyer of the period. Amounts are added within one currency: PLN when the
# notice has any, as currencies cannot be compared. The amount of a joint partner is already in the
# sum at another row, so it does not count as left out.
_AWARDS = """
with picked as materialized (
    select a.source, coalesce(a.notice_number, a.award_id) as notice, a.notice_number, a.buyer_id,
        b.name as buyer_name, a.published_on, a.lot_number, left(a.cpv, 8) as code, a.currency,
        a.value, a.summable_value, a.value_status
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
    select source, notice, buyer_id, count(*) as codes, list(distinct left(code, 2)) as divisions,
        first(code order by amount desc nulls last, n desc, code) as code
    from subject group by source, notice, buyer_id
)
select p.source, p.buyer_id, t.currency, t.amount, h.code, h.codes, h.divisions,
    any_value(p.notice_number) as notice_number, any_value(p.buyer_name) as buyer_name,
    max(p.published_on) as published_on, count(distinct p.lot_number) as lots,
    bool_or(p.value is not null) as priced,
    bool_or(
        p.value_status not in ('counted', 'joint_partner')
        or (p.value_status = 'counted' and p.currency is distinct from t.currency)
    ) as left_out
from picked as p
left join total as t on t.source = p.source and t.notice = p.notice and t.buyer_id = p.buyer_id
left join heading as h on h.source = p.source and h.notice = p.notice and h.buyer_id = p.buyer_id
group by p.source, p.notice, p.buyer_id, t.currency, t.amount, h.code, h.codes, h.divisions
order by max(p.published_on) desc, t.amount is null, t.currency is distinct from 'PLN',
    t.amount desc, p.source, p.notice, p.buyer_id
"""


@dataclass(frozen=True)
class Filters:
    """What the address asks for; anything unknown in it became the default."""

    view: str = AWARDS
    days: str = "7"
    minimum: str = ""
    reason: str = ""
    branches: tuple[str, ...] = ()

    @classmethod
    def read(cls, parameters: dict[str, list[str]]) -> Filters:
        """The filters of a parsed query string."""

        def known(name: str, options: dict[str, str]) -> str:
            value = parameters.get(name, [""])[0]
            return value if value in options else next(iter(options))

        return cls(
            known("widok", _VIEWS),
            known("dni", _DAYS),
            known("od", _MINIMUM),
            known("powod", _REASONS),
            tuple(by_name(set(parameters.get("b", [])))),
        )

    def parameters(self) -> dict[str, object]:
        """The parameters that lead back here, without defaults and filters of the other view."""
        if self.view == AWARDS:
            own = {"dni": self.days if self.days != "7" else "", "od": self.minimum}
        else:
            own = {"widok": RETURNS, "powod": self.reason}
        own["b"] = self.branches
        return {name: value for name, value in own.items() if value}

    def address(self) -> str:
        """The address of the first page with these filters."""
        query = urlencode(self.parameters(), doseq=True)
        return f"{PATH}?{query}" if query else PATH


def newest(reader: Reader, parameters: dict[str, list[str]], current: int, today: date) -> Html:
    """The body of ``/najnowsze``."""
    filters = Filters.read(parameters)
    last = reader.one("select max(published_on) as last from award")["last"]
    # A period holds a few thousand short rows, so one query serves the counts and every page.
    if filters.view == RETURNS:
        found = [
            row | {"divisions": [row["cpv"][:2]] if row["cpv"] else []}
            for row in returns.waiting(reader, today)
            if filters.reason in ("", row["reason"])
        ]
    elif last is None:
        found = []
    else:
        found = [
            row
            for row in reader.rows(_AWARDS, last - timedelta(days=int(filters.days)), MASKED)
            if _reaches(row, filters.minimum)
        ]
    counts = Counter(division for row in found for division in row["divisions"] or ())
    chosen = set(filters.branches)
    listed = [row for row in found if not chosen or chosen & set(row["divisions"] or ())]
    return join(
        tag("h1", "Najnowsze"),
        tag(
            "p",
            "Co urzędy w całej Polsce ostatnio zamówiły i które nieudane przetargi mogą wrócić. ",
            last and f"Najnowszy dzień w danych: {text.day(last)}.",
            class_="lead",
        ),
        _tabs(filters),
        _form(filters, counts),
        _chosen(filters),
        _results(filters, listed, current),
        _notes(filters),
    )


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
                href=Filters(view=view, branches=filters.branches).address(),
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


def _form(filters: Filters, counts: Counter) -> Html:
    if filters.view == RETURNS:
        own = [
            tag("input", type="hidden", name="widok", value=RETURNS),
            _select("Powód unieważnienia", "powod", _REASONS, filters.reason),
        ]
    else:
        ordered = {days: _DAYS[days] for days in sorted(_DAYS, key=int)}
        own = [
            _select("Ostatnie", "dni", ordered, filters.days),
            _select("Kwota", "od", _MINIMUM, filters.minimum),
        ]
    names = [branch_name(division) for division in filters.branches]
    if len(names) > 2:
        summary = f"wybrane: {len(names)}"
    else:
        summary = " i ".join(names) or "wszystkie"
    return tag(
        "form",
        tag("div", own, class_="row"),
        # Always closed: the summary and the links above the list tell what is chosen.
        tag(
            "details",
            tag("summary", tag("strong", "Branże: "), summary),
            tag("ul", [_choice(d, d in filters.branches, counts[d]) for d in BRANCHES]),
        ),
        tag("button", "Pokaż", type="submit"),
        action=PATH,
        method="get",
        class_="filters",
    )


def _choice(division: str, chosen: bool, count: int) -> Html:
    return tag(
        "li",
        tag(
            "label",
            tag(
                "input",
                type="checkbox",
                name="b",
                value=division,
                checked="" if chosen else None,
            ),
            branch_name(division),
            tag("span", text.number(count)),
        ),
    )


def _chosen(filters: Filters) -> Html | None:
    if not filters.branches:
        return None
    links = [
        tag(
            "a",
            f"{branch_name(division)} ×",
            href=replace(
                filters, branches=tuple(d for d in filters.branches if d != division)
            ).address(),
            aria_label=f"Usuń branżę: {branch_name(division)}",
        )
        for division in filters.branches
    ]
    links.append(tag("a", "wyczyść", href=replace(filters, branches=()).address()))
    return tag(
        "nav",
        tag("ul", [tag("li", link) for link in links]),
        class_="chips",
        aria_label="Wybrane branże",
    )


def _results(filters: Filters, rows: list[dict], current: int) -> Html:
    if not rows:
        others = "i powodu" if filters.view == RETURNS else "lub kwoty albo z dłuższym okresem"
        return layout.empty(
            "Nic nie pasuje do tych filtrów.",
            f"Spróbuj z mniejszą liczbą filtrów, na przykład bez branży {others}.",
        )
    count = len(rows)
    current, limit, offset = layout.page_slice(current, count)
    page = rows[offset : offset + limit]
    if filters.view == RETURNS:
        forms = ("unieważniony przetarg", "unieważnione przetargi", "unieważnionych przetargów")
        lists = [records.listing([_return(row) for row in page])]
    else:
        forms = ("ogłoszenie", "ogłoszenia", "ogłoszeń")
        lists = [
            [
                tag("h3", text.day_in_words(day), class_="list"),
                records.listing([_award(row) for row in group]),
            ]
            for day, group in groupby(page, key=lambda row: row["published_on"])
        ]
    return tag(
        "section",
        tag("h2", f"{text.number(count)} {text.plural(count, *forms)}", id="s"),
        lists,
        layout.pages(PATH, filters.parameters(), "s", current, count),
    )


def _subject(code: str | None) -> str:
    if not code:
        return "Przedmiot nieznany"
    return cpv_name(code) or "Kod CPV spoza słownika"


def _buyer(row: dict) -> Html:
    return tag("a", row["buyer_name"], href=f"/zamawiajacy/{quote(row['buyer_id'], safe=':')}")


def _award(row: dict) -> Html:
    heading = _subject(row["code"])
    if (row["codes"] or 0) > 1:
        heading += " i inne"
    if row["amount"] is not None:
        amount = text.money(row["amount"], row["currency"])
        status = "część kwot poza sumą" if row["left_out"] else None
    else:
        amount = "bez kwoty"
        status = "kwota z ogłoszenia nie wchodzi do sum" if row["priced"] else None
    lots = row["lots"]
    return layout.record(
        row["source"],
        heading,
        amount,
        status,
        _buyer(row),
        _SOURCES[row["source"]],
        lots > 1 and f"{text.number(lots)} {text.plural(lots, 'część', 'części', 'części')}",
        records.notice_link(row["source"], row["notice_number"]),
    )


def _return(row: dict) -> Html:
    return layout.record(
        "bzp",
        _subject(row["cpv"]),
        returns.REASONS[row["reason"]],
        f"Może wrócić do {text.day(row['return_until'])}",
        _buyer(row),
        f"unieważniony {text.day(row['cancelled_on'])}",
        records.notice_link("bzp", row["notice_number"]),
        None if row["cpv"] else returns.NO_CODE,
        returns.awarded_since(row),
    )


def _notes(filters: Filters) -> Html:
    if filters.view == RETURNS:
        return layout.notes(
            "To przetargi krajowe (BZP) unieważnione z braku ofert lub pieniędzy, których urząd "
            "jeszcze nie ogłosił ponownie. Nowsze ogłoszenie mogło się już ukazać.",
            "Ten sam zamawiający i kod CPV nie dowodzą, że to ten sam zakup.",
            "Postępowanie bez kodu CPV nie należy do żadnej branży.",
        )
    return layout.notes(
        "Ogłoszenie na kilka branż znajdziesz w każdej z nich, a kwota zawsze dotyczy całego "
        "ogłoszenia.",
        "Okres liczymy wstecz od najnowszego dnia w danych, a nie od dzisiaj.",
        "Kwot w innych walutach nie przeliczamy: stoją za kwotami w złotych, a filtr kwoty je "
        "pomija.",
        "Ta sama umowa może być w TED i w BZP.",
        join(tag("a", "Które kwoty nie wchodzą do sum", href="/dane"), "."),
    )
