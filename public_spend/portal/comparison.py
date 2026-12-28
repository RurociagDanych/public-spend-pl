"""The sums of TED and BZP beside the yearly reports of the public procurement office (UZP)."""

from __future__ import annotations

from decimal import Decimal

from public_spend.portal import layout, records, text
from public_spend.portal.data import Reader
from public_spend.portal.html import Html, tag

ANCHOR = "uzp"
HEADING = "Sumy a sprawozdania UZP"
_REPORTS = (
    "https://www.gov.pl/web/uzp/sprawozdania-o-funkcjonowaniu-systemu-zamowien-publicznych"
)
_YEARS = range(2021, 2026)
# In bn PLN by year, as printed in the reports: below the EU thresholds and from them up.
_UZP = {
    "bzp": dict(zip(_YEARS, map(Decimal, "49.1 74.6 73.6 75.6 82.0".split()), strict=True)),
    "ted": dict(zip(_YEARS, map(Decimal, "134.8 200.2 206.2 254.8 268.2".split()), strict=True)),
}
_TITLES = {
    "bzp": "BZP i zamówienia poniżej progów unijnych, mld zł",
    "ted": "TED i zamówienia od progów unijnych, mld zł",
}
_COLUMNS = ("Nasza suma", "UZP", "Różnica")
_NOTHING = "-"


def _difference(own: Decimal, reported: Decimal) -> str:
    percent = text.whole(100 * (own - reported) / reported)
    sign = "+" if percent > 0 else "\N{MINUS SIGN}" if percent < 0 else ""
    return f"{sign}{text.number(abs(percent))}%"


def _row(year: int, value: Decimal | None, reported: Decimal) -> Html:
    own = difference = _NOTHING
    if value is not None:
        # The difference is that of the printed figures, so that a reader gets the same one.
        rounded = round(value / 10**9, 1)
        own, difference = text.number(rounded, 1), _difference(rounded, reported)
    cells = zip(_COLUMNS, (own, text.number(reported, 1), difference), strict=True)
    # The roles and data-label serve the phone layout of the table, as on the buyer page.
    return tag(
        "tr",
        tag("th", year, scope="row", role="rowheader"),
        [tag("td", cell, class_="n", role="cell", data_label=label) for label, cell in cells],
        role="row",
    )


def _table(source: str, sums: dict[tuple[str, int], Decimal | None]) -> list[Html]:
    head = [tag("th", label, scope="col", class_="n") for label in _COLUMNS]
    rows = [
        _row(year, sums.get((source, year)), reported) for year, reported in _UZP[source].items()
    ]
    return [
        tag("h3", _TITLES[source], class_="list"),
        tag(
            "table",
            tag("thead", tag("tr", tag("th", "Rok", scope="col"), head)),
            tag("tbody", rows, role="rowgroup"),
            class_="cmp",
            role="table",
            aria_label=_TITLES[source],
        ),
    ]


def _rules(waiting: int, left_out: Decimal | None, contractors: bool) -> Html:
    """Every rule of the sums; no other page repeats them."""
    return layout.notes(
        *text.AWARD_NOTES,
        "Kwotę oferty wspólnej liczymy raz." + (f" {text.JOINT_NOTE}" if contractors else ""),
        [
            f"Wątpliwych kwot ({text.number(waiting)}) nie dodajemy: ",
            tag("a", "lista", href=records.UNCONFIRMED),
            ".",
            left_out and f" W BZP za 2022 r. brakuje przez to {text.short_money(left_out)}.",
        ],
        "Porównanie z UZP obejmuje tylko kwoty w złotych. Innych walut nie przeliczamy.",
        "Inne błędne kwoty poniżej limitu pozostają w sumach.",
        *(["Projekty UE: " + text.GRANT_LIMIT_NOTE] if contractors else []),
    )


def section(reader: Reader, contractors: bool) -> Html:
    """Both tables, then the rules, why UZP differs, what was repaired and what is unexplained."""
    sums = {
        (row["source"], row["year"]): row["value"]
        for row in reader.rows(
            "select source, year(month) as year, sum(total_value) as value from monthly_summary "
            "where currency = 'PLN' and source in ('bzp', 'ted') group by all"
        )
    }
    # Read from the data, so that days fetched again change the numbers together with the table.
    found = reader.one(
        "select count(*) filter (value_repaired) as repaired, "
        "count(*) filter (currency_assumed) as assumed, "
        "count(*) filter (value_status = 'unconfirmed') as waiting from award"
    )
    left_out = reader.one(
        "select sum(unconfirmed_value) as value from monthly_summary "
        "where source = 'bzp' and currency = 'PLN' and year(month) = 2022"
    )["value"]
    return tag(
        "section",
        tag("h2", HEADING, id=ANCHOR),
        tag(
            "p",
            "Kwoty z ogłoszeń, dodane rok po roku, obok danych ze ",
            tag("a", "sprawozdań Urzędu Zamówień Publicznych", href=_REPORTS, rel="noreferrer"),
            " (UZP).",
        ),
        [_table(source, sums) for source in _UZP],
        tag("h3", layout.RULES_HEADING, id=layout.RULES_ANCHOR, class_="list"),
        _rules(found["waiting"], left_out, contractors),
        tag("h3", "Co UZP liczy inaczej", class_="list"),
        layout.notes(
            "UZP liczy sprawozdania zamawiających: bez VAT, według roku umowy, razem z umowami "
            "ramowymi.",
            "My liczymy ogłoszenia według dnia publikacji. Kwoty w BZP często zawierają VAT.",
        ),
        tag("h3", "Co znaleźliśmy i zrobiliśmy", class_="list"),
        layout.notes(
            "Jesień 2022: kwoty w BZP dokładnie 100 razy za wysokie "
            f"({text.number(found['repaired'])}) zastąpiliśmy ceną wybranej oferty. W grudniu "
            "2026 r. obniżyło to sumę BZP za 2022 r. z 248,7 do 97,9 mld zł.",
            f"Początek 2021: zamówienia bez waluty ({text.number(found['assumed'])}) liczymy jako "
            "złote. Poza sumami zostaje 15 ogłoszeń bez waluty: 14 podaje szacunek w innej "
            "walucie, a w jednym kwota przeczy szacunkowi.",
        ),
        tag("h3", "Czego nie umiemy wyjaśnić", class_="list"),
        layout.notes(
            "BZP w 2024 r. jest dużo powyżej UZP, bardziej, niż tłumaczyłby to sam VAT.",
            "Rok 2021 jest dużo poniżej UZP. Po części dlatego, że w pierwszych miesiącach jest "
            "mało wyników.",
        ),
        tag(
            "p",
            "Dlatego poza stronami spółek portal nie pokazuje innych sum."
            if contractors
            else "Dlatego portal nie pokazuje innych sum.",
        ),
    )
