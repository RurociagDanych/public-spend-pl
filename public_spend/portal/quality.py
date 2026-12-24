"""The data quality page: every source by month, with what its checks found."""

from __future__ import annotations

from public_spend.portal import layout, text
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


def _percent(share: float | None) -> str | None:
    return None if share is None else text.number(100 * share, 1) + "%"


def _count(value: int | None) -> str | None:
    return None if value is None else text.number(value)


def _facts(row: dict) -> list[tuple[str, str | None]]:
    dropped = ", ".join(f"{label}: {text.number(row[key])}" for key, label in _DROPPED if row[key])
    return [
        ("Kontrola miesiąca", _CHECKS.get(row["month_check"])),
        ("Pliki", text.number(row["files"])),
        ("Brakujące dni", _count(row["missing_days"])),
        ("W źródle", _count(row["listed"])),
        ("Odczytane", _count(row["parsed"])),
        ("Wiersze zachowane", _count(row["kept"])),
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
        ("Bez kodu CPV", _percent(row["cpv_empty_share"])),
        (
            "Bez daty rozpoczęcia" if row["source"] == "eu_funds" else "Bez daty umowy",
            _percent(row["date_empty_share"]),
        ),
        ("Powiązane ze spółką", _percent(row["linked_share"])),
        ("Kwoty poza limitem", _count(row["out_of_range"])),
    ]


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


def _month(row: dict) -> Html:
    bad = row["files"] == 0 or row["missing_days"] or row["month_check"] == "held"
    facts = [(name, value) for name, value in _facts(row) if value is not None]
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


def quality(reader: Reader) -> Html:
    """The body of ``/jakosc``."""
    rows = reader.rows("select * from quality order by month desc")
    held = [row for row in rows if row["month_check"] == "held"]
    sections = []
    for source, name in text.SOURCES.items():
        months = [_month(row) for row in rows if row["source"] == source]
        sections.append(
            tag(
                "section",
                tag("h2", name),
                months or layout.empty("Brak danych w tym wydaniu."),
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
            "Co źródła wykazały, co z tego zostało i czego brakuje, miesiąc po miesiącu. "
            "Stan z ostatniej publikacji danych.",
            class_="lead",
        ),
        warning or None,
        layout.notes(
            "Miesiąc to data ogłoszenia (TED, BZP), data listy (Fundusze Europejskie) albo "
            "biuletynu lub pobrania (KRS).",
            "Jedno ogłoszenie może dać kilka wierszy, więc wierszy bywa więcej niż ogłoszeń.",
        ),
        sections,
    )
