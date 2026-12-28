"""The data quality page: sums beside UZP, then every source by month with what its checks found."""

from __future__ import annotations

from itertools import groupby

from public_spend.portal import comparison, layout, text
from public_spend.portal.data import Reader
from public_spend.portal.html import Html, join, tag

_CHECKS = {
    "held": "wstrzymany",
    "accepted": "opublikowany mimo zastrzeżeń",
    "passed": "kontrola zaliczona",
}
_DROPPED = (
    ("dropped_malformed", "błędny zapis"),
    ("dropped_pesel", "PESEL"),
    ("dropped_mixed", "konsorcjum lub zapis mieszany"),
    ("dropped_no_legal_form", "brak formy prawnej"),
    ("dropped_other", "inne powody (starsze reguły)"),
)
_ON_CONTRACTORS = ("Z nazwą ukrytą", "Bez nazwy wykonawcy", "Powiązane ze spółką")


def _percent(share: float | None) -> str | None:
    return None if share is None else text.number(100 * share, 1) + "%"


def _count(value: int | None) -> str | None:
    return None if value is None else text.number(value)


def _facts(row: dict, contractors: bool) -> list[tuple[str, str | None]]:
    kept = row["kept"]
    dropped = ", ".join(f"{label}: {text.number(row[key])}" for key, label in _DROPPED if row[key])
    if not contractors:
        # Rows with a masked party are kept too; without their own line they belong to this sum.
        kept = None if kept is None else kept + (row["masked"] or 0)
        dropped = text.number(sum(row[key] or 0 for key, _ in _DROPPED))
    facts = [
        ("Kontrola miesiąca", _CHECKS.get(row["month_check"])),
        ("Pliki", text.number(row["files"])),
        ("Brakujące dni", _count(row["missing_days"])),
        ("W źródle", _count(row["listed"])),
        ("Odczytane", _count(row["parsed"])),
        ("Wiersze zachowane", _count(kept)),
        ("Z nazwą ukrytą", _count(row["masked"])),
        ("Odrzucone", None if row["kept"] is None else dropped or "0"),
        ("Nieczytelne", _count(row["errors"])),
        ("Pliki bez licznika źródła", _count(row["uncounted_files"] or None)),
        ("Pliki z niezgodnymi licznikami", _count(row["unreconciled_files"] or None)),
        ("Pliki ze starszym filtrem", _count(row["older_filter_files"] or None)),
        ("Opublikowane", _count(row["records"])),
        ("Bez kwoty", _percent(row["value_empty_share"])),
        (
            "Bez nazwy beneficjenta" if row["source"] == "eu_funds" else "Bez nazwy wykonawcy",
            _percent(row["party_empty_share"]),
        ),
        ("Bez kodu branży (CPV)", _percent(row["cpv_empty_share"])),
        (
            "Bez daty rozpoczęcia" if row["source"] == "eu_funds" else "Bez daty umowy",
            _percent(row["date_empty_share"]),
        ),
        ("Powiązane ze spółką", _percent(row["linked_share"])),
        ("Kwoty poza limitem", _count(row["out_of_range"])),
    ]
    return [fact for fact in facts if contractors or fact[0] not in _ON_CONTRACTORS]


def _summary(row: dict) -> list[str]:
    parts = []
    if row["files"] == 0:
        parts.append("brak danych")
    elif row["records"] is not None:
        parts.append(f"opublikowane: {text.number(row['records'])}")
    elif row["listed"] is not None:
        parts.append(f"w źródle: {text.number(row['listed'])}")
    if row["files"] and row["missing_days"]:
        parts.append(f"brakujące dni: {text.number(row['missing_days'])}")
    if row["errors"]:
        parts.append(f"nieczytelne: {text.number(row['errors'])}")
    if row["month_check"] in ("held", "accepted"):
        parts.append(_CHECKS[row["month_check"]])
    return parts


def _has_gaps(row: dict) -> bool:
    return row["files"] == 0 or bool(row["missing_days"])


def _is_held(row: dict) -> bool:
    return row["month_check"] == "held"


def _month(row: dict, contractors: bool) -> Html:
    bad = _has_gaps(row) or _is_held(row)
    facts = [(name, value) for name, value in _facts(row, contractors) if value is not None]
    return tag(
        "details",
        tag(
            "summary",
            tag("strong", text.month(row["month"])),
            [tag("span", part) for part in _summary(row)],
        ),
        row["problems"] and tag("p", row["problems"], lang="en", class_="detail"),
        tag("dl", [tag("div", tag("dt", name), tag("dd", value)) for name, value in facts]),
        class_="month bad" if bad else "month",
    )


def _year(year: int, rows: list[dict], contractors: bool, newest: bool) -> Html:
    # The summary names what a closed year would hide.
    gaps = sum(map(_has_gaps, rows))
    held = sum(map(_is_held, rows))
    return tag(
        "details",
        tag(
            "summary",
            tag("strong", year),
            tag("span", f"miesiące: {len(rows)}"),
            tag("span", f"z brakami danych: {gaps}") if gaps else None,
            tag("span", f"wstrzymane: {held}") if held else None,
        ),
        [_month(row, contractors) for row in rows],
        class_="year bad" if gaps or held else "year",
        open="" if newest else None,
    )


def _years(rows: list[dict], contractors: bool) -> list[Html]:
    # The rows of one source come newest first.
    return [
        _year(year, list(months), contractors, newest=year == rows[0]["month"].year)
        for year, months in groupby(rows, key=lambda row: row["month"].year)
    ]


def quality(reader: Reader, contractors: bool) -> Html:
    """The body of ``/jakosc``."""
    if contractors:
        sources, masked = tuple(text.SOURCES), ", bez wierszy z nazwą ukrytą"
        dates = (
            "Miesiąc to data ogłoszenia (TED, BZP), data listy (Fundusze Europejskie) albo "
            "biuletynu lub pobrania (KRS)."
        )
    else:
        sources, masked = text.TENDER_SOURCES, ""
        dates = "Miesiąc to data ogłoszenia."
    found = reader.rows("select * from quality order by month desc")
    rows = [row for row in found if row["source"] in sources]
    held = [row for row in rows if _is_held(row)]
    sections = []
    for source in sources:
        years = _years([row for row in rows if row["source"] == source], contractors)
        sections.append(
            tag(
                "section",
                tag("h2", text.SOURCES[source]),
                years or layout.empty("Brak danych w tym wydaniu."),
                class_=f"quality {source}",
            )
        )
    warning = held and tag(
        "p",
        "Wstrzymane miesiące (nowe dane nie przeszły kontroli i nie zostały opublikowane): ",
        "; ".join(f"{row['source'].upper()} {text.month(row['month'])}" for row in held),
        ".",
        class_="warning",
    )
    return join(
        tag("h1", "Jakość danych"),
        tag(
            "p",
            "Jak nasze sumy mają się do sprawozdań UZP i czego brakuje w danych. "
            "Stan z ostatniej publikacji danych.",
            class_="lead",
        ),
        warning or None,
        comparison.section(reader, contractors),
        tag("h2", "Kontrola miesiąc po miesiącu"),
        layout.notes(
            dates,
            "Wiersz to jeden wpis odczytany ze źródła, w TED i BZP zwykle jedna część u jednego "
            "wykonawcy. "
            "Jedno ogłoszenie może dać kilka wierszy, więc wierszy bywa więcej niż ogłoszeń.",
            "Kontrola miesiąca: sprawdzamy, czy pobrany miesiąc jest kompletny i podobny do "
            "wcześniejszego; „wstrzymany” to problem, „opublikowany mimo zastrzeżeń” każe uważać, "
            "a brak tej pozycji znaczy, że kontroli nie było.",
            f"Wiersze zachowane: wszystko, co zapisaliśmy po filtrze danych osób{masked}; "
            "liczba większa niż „Opublikowane” to nic złego, bo nie każdy wiersz publikujemy.",
            "Pliki ze starszym filtrem: pobrane przed ostatnią zmianą reguł, które chronią dane "
            "osób; to nie błąd, ale nowe reguły obejmą je dopiero po ponownym pobraniu.",
            *([] if contractors else [text.CONTRACTORS_LEFT_OUT]),
        ),
        tag("div", sections, class_="sources"),
    )
