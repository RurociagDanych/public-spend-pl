"""When a buyer usually announces what it buys every year."""

from __future__ import annotations

from datetime import date, timedelta

from public_spend.portal import layout, records, text
from public_spend.portal.cpv import cpv_name
from public_spend.portal.data import Reader
from public_spend.portal.html import Html, tag

ANCHOR = "zakupy"
_MARGIN = timedelta(days=text.FORECAST_DAYS)


def _accuracy(reader: Reader, last: date | None) -> tuple[Html | None, str]:
    """The result of the newest test year, and a caveat while ``last`` is before its end."""
    row = reader.one(
        "select * from calendar_accuracy where forecasts > 0 order by test_year desc limit 1"
    )
    if row is None:
        return None, ""
    year = row["test_year"]
    hits = text.number(100 * row["hit_30"] / row["forecasts"])
    cases = "przypadku" if hits == "1" else "przypadkach"
    sentence = tag("strong", f"W {year} r. takie przewidywanie trafiło w {hits} {cases} na 100")
    unfinished = last is not None and last < date(year, 12, 31)
    return sentence, f", więc wynik za {year} r. może jeszcze wzrosnąć" if unfinished else ""


def _record(row: dict) -> Html:
    expected = row["expected_on"]
    first, last = (text.day_and_month(expected + step) for step in (-_MARGIN, _MARGIN))
    return layout.record(
        "bzp",
        cpv_name(row["cpv_class"]) or f"Kod branży (CPV) {row['cpv_class']}",
        f"około {text.day_and_month(expected)} {expected.year}",
        f"między {first} a {last}",
        *(text.day(row[f"first_on_{n}"]) for n in (1, 2, 3)),
    )


def section(reader: Reader, buyer_id: str, today: date) -> Html:
    """The section "Kiedy ten urząd zwykle kupuje" of the buyer page."""
    heading = tag("h2", "Kiedy ten urząd zwykle kupuje")
    rows = reader.rows(
        "select * from purchase_calendar where buyer_id = ? and expected_on >= ? "
        "order by expected_on, cpv_class",
        buyer_id,
        today - _MARGIN,
    )
    if not rows:
        return tag(
            "section",
            heading,
            tag(
                "p",
                "Nie widać tu zakupów, które wracają co roku o podobnej porze i są jeszcze przed "
                "nami.",
                class_="said",
            ),
            id=ANCHOR,
        )
    status = reader.one("select last_date from source_status where source = 'bzp'")
    last = status and status["last_date"]
    accuracy, caveat = _accuracy(reader, last)
    return tag(
        "section",
        heading,
        tag(
            "p",
            "Zakupy ogłaszane co roku o podobnej porze. ",
            accuracy
            and [
                accuracy,
                f" (z dokładnością do {text.FORECAST_DAYS} dni, dla wszystkich zamawiających). ",
            ],
            "To nie jest zapowiedź urzędu.",
            class_="said",
        ),
        records.listing([_record(row) for row in rows]),
        layout.notes(
            *filter(
                None,
                [
                    "Trzy daty to pierwsze ogłoszenia z trzech poprzednich lat; ten sam kod branży "
                    "(CPV) nie dowodzi, że to ten sam zakup.",
                    last and f"Dane BZP sięgają {text.day(last)}{caveat}.",
                    layout.method_link("powtorki"),
                ],
            )
        ),
        id=ANCHOR,
    )
