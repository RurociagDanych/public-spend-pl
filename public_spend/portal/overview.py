"""The front page: totals per source, twelve months and the busiest buyers."""

from __future__ import annotations

from datetime import date
from urllib.parse import quote

from public_spend.portal import layout, text
from public_spend.portal.chart import bars
from public_spend.portal.data import Reader
from public_spend.portal.html import Html, join, tag


def overview(reader: Reader, today: date) -> Html:
    """The body of ``/``."""
    totals = {
        row["source"]: row
        for row in reader.rows(
            "select source, sum(total_value) filter (currency = 'PLN') as value, "
            "sum(total_eu_amount) filter (currency = 'PLN') as eu, "
            "sum(records) as records, "
            "coalesce(sum(counted_records) filter (currency = 'PLN'), 0) as counted "
            "from monthly_summary group by source"
        )
    }
    intro = join(
        tag("h1", "Na co idą publiczne pieniądze"),
        tag(
            "p",
            "Zamówienia publiczne i projekty unijne, powiązane ze spółkami z KRS. "
            "Każde udzielenie prowadzi do oficjalnego ogłoszenia.",
            class_="lead",
        ),
        layout.search_form(),
    )
    if not totals:
        return join(
            intro,
            layout.empty("Nie ma jeszcze danych.", "Pojawią się po pierwszej publikacji."),
        )
    spans = {row["source"]: row for row in reader.rows("select * from source_status")}
    figures = [
        layout.total(
            source,
            text.short_money(row["value"]),
            _period(source, spans.get(source)),
            f"{text.number(row['counted'])} pozycji w sumie z {text.number(row['records'])}",
            source == "eu_funds" and f"w tym z UE: {text.short_money(row['eu'])}",
            text.GRANT_LIMIT_NOTE if source == "eu_funds" else text.AWARD_LIMIT_NOTE,
        )
        for source in ("ted", "bzp", "eu_funds")
        if (row := totals.get(source))
    ]
    return join(
        intro,
        tag(
            "section",
            tag("h2", "Sumy w złotych"),
            tag("div", figures, class_="totals"),
            layout.notes(
                "Źródeł nie należy dodawać: ta sama umowa może być w TED i BZP z innymi danymi.",
                text.SOLE_TRADER_NOTE,
                "Kwot w innych walutach nie przeliczamy i nie ma ich w tych sumach.",
            ),
        ),
        _months(reader, today),
        _buyers(reader),
    )


def _period(source: str, span: dict | None) -> str | None:
    """What a headline sum covers: without it the three cards read as one period."""
    if span is None:
        return None
    if source == "eu_funds":
        return (
            "Wartość projektów (z wkładem własnym), nie wypłaty. "
            f"Lista z {text.day(span['last_date'])}"
        )
    period = f"Ogłoszenia: {text.day(span['first_date'])} - {text.day(span['last_date'])}"
    missing = span["missing_days"]
    return f"{period}, brakujące dni: {text.number(missing)}" if missing else period


def _months(reader: Reader, today: date) -> Html:
    charts = []
    for source in ("ted", "bzp"):
        rows = reader.rows(
            "select month, total_value from monthly_summary "
            "where source = ? and currency = 'PLN' and month <= ? order by month desc limit 12",
            source,
            today,
        )
        if rows:
            charts.append(bars(source, rows[::-1]))
    return tag(
        "section",
        tag("h2", "Miesiąc po miesiącu"),
        tag(
            "p",
            "Według daty publikacji ogłoszenia. Skrajne miesiące mogą być niepełne. ",
            text.AWARD_LIMIT_NOTE,
        ),
        tag("div", charts, class_="charts") if charts else layout.empty("Brak miesięcy."),
    )


def _buyers(reader: Reader) -> Html | None:
    rows = reader.rows(
        "select buyer_id, name, awards from buyer where awards > 0 "
        "order by awards desc, name limit 10"
    )
    if not rows:
        return None
    items = [
        tag(
            "li",
            tag("a", row["name"], href=f"/zamawiajacy/{quote(row['buyer_id'], safe=':')}"),
            tag("span", f"{text.number(row['awards'])} udzieleń"),
        )
        for row in rows
    ]
    return tag(
        "section",
        tag("h2", "Zamawiający z największą liczbą udzieleń"),
        tag("p", "Pozycje z TED i BZP razem; ta sama umowa może być w obu.", class_="detail"),
        tag("ol", items, class_="ranking"),
    )
