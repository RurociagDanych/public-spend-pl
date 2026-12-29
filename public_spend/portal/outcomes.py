"""How the BZP procedures of a buyer ended, beside similar procedures of other buyers."""

from __future__ import annotations

from decimal import Decimal
from typing import NamedTuple

from public_spend.portal import layout, text
from public_spend.portal.data import Reader
from public_spend.portal.html import Html, join, tag

# Rounded figures up to this many percentage points or days apart count as alike.
_ALIKE = 2
ANCHOR = "wyniki"
_HEADING = "Jak kończą się tu przetargi"
_OWN, _SIMILAR, _DIFFERENCE = "Tutaj", "Podobne przetargi", "Różnica"
AVERAGE_NOTE = (
    "Procent to średnia z przetargów: każdy liczy się raz, bez względu na liczbę części. "
    f"„Podobnie” oznacza, że pokazane liczby różnią się najwyżej o {_ALIKE} punkty procentowe "
    f"albo o {_ALIKE} dni."
)
SIMILAR_NOTE = (
    "Podobne przetargi to ogłoszone przez innych zamawiających przetargi tego samego rodzaju "
    "(dostawy, usługi, roboty) i z tej samej branży (dwie pierwsze cyfry kodu CPV). Gdy jest ich "
    f"mniej niż {text.OUTCOME_MIN_PROCEDURES}, bierzemy wszystkie branże tego rodzaju. Tylko "
    "czas podobnych przetargów obejmuje też przetargi tego zamawiającego, a przy kilku "
    "branżach lub rodzajach jest średnią z ich median."
)
PAST_NOTE = "To opis przeszłości, nie prognoza wyniku konkretnego przetargu."
# True for every buyer. The table counts lots, so this speaks of lots too.
_READING = (
    "Jak to czytać: jedna oferta znaczy, że nikt inny nie ubiegał się o tę część przetargu, "
    "a unieważnienie, że ta część skończyła się bez umowy."
)


class _Share(NamedTuple):
    name: str
    label: str
    base: str
    whole: str
    article: str | None = None


_SHARES = (
    _Share(
        "single_offer",
        "Wpłynęła tylko jedna oferta",
        "z części z wybranym wykonawcą i znaną liczbą ofert",
        "offer_lots",
    ),
    _Share("cancelled", "Unieważniono", "ze wszystkich części", "lots"),
    _Share("no_offer", "bo nikt nie złożył oferty", "ze wszystkich części", "lots", "pkt 1"),
    _Share(
        "over_budget", "bo oferty przekroczyły budżet", "ze wszystkich części", "lots", "pkt 3"
    ),
)


class _Pair(NamedTuple):
    """A figure of the buyer and that of similar procedures: percent or days."""

    own: Decimal | None
    similar: Decimal | None

    @property
    def change(self) -> int | None:
        """Difference of the rounded figures, 0 when they count as alike, None without both.

        Judged on the rounded figures only, so it always agrees with the two printed beside it.
        """
        if self.own is None or self.similar is None:
            return None
        change = text.whole(self.own) - text.whole(self.similar)
        return 0 if abs(change) <= _ALIKE else change


def _pairs(row: dict) -> dict[str, _Pair]:
    def exact(column: str, scale: int) -> Decimal | None:
        # Through the text: a binary float just below a half would round down.
        return None if row[column] is None else Decimal(str(row[column])) * scale

    pairs = {
        share.name: _Pair(
            exact(f"{share.name}_share", 100), exact(f"similar_{share.name}_share", 100)
        )
        for share in _SHARES
    }
    return pairs | {"days": _Pair(exact("median_days", 1), exact("similar_median_days", 1))}


def _choose(change: int, more: str, less: str, same: str) -> str:
    return same if change == 0 else more if change > 0 else less


def _summary(pairs: dict[str, _Pair]) -> str | None:
    """One sentence on the three main measures, or None when none can be compared."""
    wording = {
        "single_offer": (
            "jedna oferta wpływa tu częściej",
            "jedna oferta wpływa tu rzadziej",
            "jedna oferta wpływa tu podobnie często",
        ),
        "cancelled": (
            "unieważnienia są częstsze",
            "unieważnienia są rzadsze",
            "unieważnienia są podobnie częste",
        ),
        "days": (
            "na wynik czeka się dłużej",
            "na wynik czeka się krócej",
            "na wynik czeka się podobnie długo",
        ),
    }
    parts = [
        _choose(change, *words)
        for name, words in wording.items()
        if (change := pairs[name].change) is not None
    ]
    if not parts:
        return None
    listed = " i ".join(filter(None, [", ".join(parts[:-1]), parts[-1]]))
    return f"Na tle podobnych przetargów {listed}."


def hint(row: dict) -> str | None:
    """What sets a buyer apart from similar tenders, in one line for its open tenders.

    None when its page compares neither measure: then nothing says that it is like the others.
    """
    if row["procedures"] < text.OUTCOME_MIN_PROCEDURES:
        return None
    pairs = _pairs(row)
    wording = {
        "single_offer": "jedna oferta w {} przetargów (podobne: {})",
        "cancelled": "unieważnione {} (podobne: {})",
    }
    compared = [name for name in wording if pairs[name].change is not None]
    if not compared:
        return None
    parts = [
        wording[name].format(_percent(pairs[name].own), _percent(pairs[name].similar))
        for name in compared
        if pairs[name].change
    ]
    return f"Ten urząd: {'; '.join(parts) or 'podobnie jak inni w podobnych przetargach'}"


def _count(part: int, whole: int) -> str:
    return f"{text.number(part)} z {text.number(whole)}" if whole else "brak danych"


def _days(value: Decimal) -> str:
    return f"{text.number(value)} {'dzień' if text.whole(value) == 1 else 'dni'}"


def _percent(value: Decimal) -> str:
    return f"{text.number(value)}%"


def _row(label: str, detail: str, own: str, similar: str, change: str, sub: bool = False) -> Html:
    # The phone layout changes the display of the table, and some browsers then drop its meaning for
    # screen readers unless the roles are explicit. It also prints data-label in place of the head.
    return tag(
        "tr",
        tag("th", label, tag("small", detail), scope="row", role="rowheader"),
        tag("td", own, class_="n own", role="cell", data_label=_OWN),
        tag("td", similar, class_="n", role="cell", data_label=_SIMILAR),
        tag("td", change, class_="diff", role="cell", data_label=_DIFFERENCE),
        class_="sub" if sub else None,
        role="row",
    )


def _missing(pair: _Pair) -> str:
    return "za mało przetargów" if pair.own is None else "brak podobnych"


def _share_row(share: _Share, row: dict, pair: _Pair) -> Html:
    own, detail = _count(row[f"{share.name}_lots"], row[share.whole]), share.base
    if pair.own is not None:
        own, detail = _percent(pair.own), f"średnio w przetargu, {share.base}"
    if share.article:
        detail = f"Prawo zamówień publicznych, art. 255 {share.article}; {detail}"
    if pair.change is None:
        change = _missing(pair)
    else:
        points = f"o {abs(pair.change)} pkt proc."
        change = _choose(pair.change, f"więcej {points}", f"mniej {points}", "podobnie")
    similar = "brak" if pair.change is None else _percent(pair.similar)
    return _row(share.label, detail, own, similar, change, sub=share.article is not None)


def _days_row(pair: _Pair) -> Html:
    if pair.change is None:
        change = _missing(pair)
    else:
        gap = f"o {_days(Decimal(abs(pair.change)))}"
        change = _choose(pair.change, f"dłużej {gap}", f"krócej {gap}", "podobnie")
    return _row(
        "Czas od ogłoszenia do wyniku",
        "do pierwszego wyniku; połowa przetargów trwa najwyżej tyle",
        "brak" if pair.own is None else _days(pair.own),
        "brak" if pair.change is None else _days(pair.similar),
        change,
    )


def _table(row: dict, pairs: dict[str, _Pair]) -> Html:
    head = tag(
        "tr",
        tag("th", "Co się dzieje", scope="col"),
        tag("th", _OWN, scope="col", class_="n"),
        tag("th", _SIMILAR, scope="col", class_="n"),
        tag("th", _DIFFERENCE, scope="col", class_="diff"),
    )
    body = [_share_row(share, row, pairs[share.name]) for share in _SHARES]
    return tag(
        "table",
        tag("thead", head),
        tag("tbody", body, _days_row(pairs["days"]), role="rowgroup"),
        class_="cmp",
        role="table",
    )


def _cards(row: dict) -> Html:
    cards = (
        ("Wybrano wykonawcę", "awarded_lots", "lots", "części"),
        (
            "Tylko jedna oferta",
            "single_offer_lots",
            "offer_lots",
            "części z wybranym wykonawcą i znaną liczbą ofert",
        ),
        ("Unieważniono", "cancelled_lots", "lots", "części"),
    )
    return tag(
        "div",
        [
            tag(
                "div",
                tag("h3", heading),
                tag("p", _count(row[part], row[whole]), class_="figure"),
                tag("p", detail, class_="detail"),
                class_="total bzp",
            )
            for heading, part, whole, detail in cards
        ],
        class_="totals",
    )


def _unknown(row: dict) -> Html | None:
    """The lots that were neither awarded nor cancelled, None without any."""
    unknown = row["lots"] - row["awarded_lots"] - row["cancelled_lots"]
    return tag("p", f"Nieznany wynik: {_count(unknown, row['lots'])} części.") if unknown else None


def _too_few(row: dict) -> Html:
    least = text.OUTCOME_MIN_PROCEDURES
    if row["procedures"] >= least:
        return tag("p", tag("strong", "Brak danych, z którymi można porównać."), class_="said")
    return tag(
        "p",
        tag("strong", "Za mało przetargów, żeby porównywać."),
        f" Porównanie pokazujemy od {least} przetargów, bo przy mniejszej liczbie jeden zmienia "
        "cały obraz.",
        class_="said",
    )


def left_out(reader: Reader) -> str | None:
    """How many lots no buyer page counts and how their offers differ, None without such lots."""
    row = reader.one("select * from outcome_coverage")
    if row is None or row["used"] >= row["lots"]:
        return None
    line = (
        f"Pomijamy {text.number(row['lots'] - row['used'])} z {text.number(row['lots'])} części, "
        "bo ich wyniku nie da się połączyć z ogłoszeniem o zamówieniu albo z zamawiającym."
    )
    if row["used_single_offer_share"] is None or row["unused_single_offer_share"] is None:
        return line
    used, unused = (
        text.number(100 * Decimal(str(row[f"{part}_single_offer_share"])), 1)
        for part in ("used", "unused")
    )
    # The words follow the printed figures, whatever the next build brings.
    change = row["unused_single_offer_share"] - row["used_single_offer_share"]
    often = "tak samo często" if used == unused else _choose(change, "częściej", "rzadziej", "")
    return (
        f"{line} Pominięte mają jedną ofertę {often}: {unused}% wobec {used}% w uwzględnionych "
        "(z części z wybranym wykonawcą i znaną liczbą ofert)."
    )


def _scope_note(reader: Reader) -> str:
    found = reader.one(
        "select min(first_result_on) as first, max(last_result_on) as last from buyer_outcome"
    )
    return (
        "Tylko krajowe przetargi (BZP), bez TED. Okres wyników wszystkich zamawiających: "
        f"{text.day(found['first'])} - {text.day(found['last'])}, a tego zamawiającego: na górze "
        "strony."
    )


def facts(row: dict | None) -> list[tuple[str, str]]:
    """What the head of the buyer page says about its procedures."""
    if row is None:
        return []
    lots = "część" if row["lots"] == 1 else "części"
    # Newer awards stand further down the page, so the period has to say what it is of.
    use = "użytych w porównaniu" if _summary(_pairs(row)) else "policzonych niżej"
    return [
        (
            "Przetargi z wynikiem",
            f"{text.number(row['procedures'])} ({text.number(row['lots'])} {lots})",
        ),
        (
            f"Okres wyników {use}",
            f"{text.day(row['first_result_on'])} - {text.day(row['last_result_on'])}",
        ),
    ]


def section(reader: Reader, row: dict | None) -> Html:
    """The section of the buyer page; ``row`` is that of ``buyer_outcome``, None without one."""
    heading = tag("h2", _HEADING)
    if row is None:
        return tag(
            "section",
            heading,
            tag(
                "p",
                "Nie mamy wyników krajowych przetargów (BZP) połączonych z tym zamawiającym "
                f"z ostatnich {text.OUTCOME_MONTHS} miesięcy danych, co nie znaczy, że ich nie "
                "było.",
                class_="said",
            ),
            id=ANCHOR,
        )
    pairs = _pairs(row)
    summary = _summary(pairs)
    if summary:
        shown = join(
            tag("p", tag("strong", summary), class_="said"),
            tag("p", _READING, class_="said"),
            _table(row, pairs),
        )
    else:
        shown = join(_too_few(row), _cards(row))
    notes = layout.notes(PAST_NOTE, _scope_note(reader), layout.method_link("porownanie"))
    return tag("section", heading, shown, _unknown(row), notes, id=ANCHOR)
