"""The front page: totals per source, twelve months and the busiest buyers."""

from __future__ import annotations

from datetime import date
from urllib.parse import quote

from public_spend.portal import layout, text
from public_spend.portal.chart import AMOUNTS, amounts, bars
from public_spend.portal.data import Reader
from public_spend.portal.html import Html, join, tag
from public_spend.portal.newest import PATH
from public_spend.privacy import MASKED


def overview(reader: Reader, today: date, contractors: bool) -> Html:
    """The body of ``/``."""
    if contractors:
        sources = (*text.TENDER_SOURCES, "eu_funds")
        lead = "Zamówienia publiczne i projekty unijne, powiązane ze spółkami z KRS. "
        form = layout.search_form()
    else:
        sources = text.TENDER_SOURCES
        lead = (
            "Ile ofert wpływa, dlaczego przetargi są unieważniane, co wraca i kiedy urząd zwykle "
            "kupuje. "
        )
        form = layout.buyer_search_form()
    totals = {
        row["source"]: row
        for row in reader.rows(
            "select source, sum(total_value) filter (currency = 'PLN') as value, "
            "sum(total_eu_amount) filter (currency = 'PLN') as eu, "
            "sum(records) as records, "
            "coalesce(sum(counted_records) filter (currency = 'PLN'), 0) as counted "
            "from monthly_summary group by source"
        )
        if row["source"] in sources
    }
    intro = join(
        tag("h1", "Jak publiczni zamawiający prowadzą przetargi"),
        tag("p", lead, "Każde udzielenie prowadzi do oficjalnego ogłoszenia.", class_="lead"),
        form,
        tag(
            "p",
            tag("a", "Zobacz najnowsze zamówienia i przetargi, które mogą wrócić", href=PATH),
        ),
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
        )
        for source in sources
        if (row := totals.get(source))
    ]
    return join(
        intro,
        tag(
            "section",
            tag("h2", "Sumy w złotych"),
            tag("div", figures, class_="totals"),
            contractors
            and layout.masked_group(
                reader.rows(
                    f"select {layout.MASKED_SUMS} from award "
                    "where winner_name = ? and currency = 'PLN' group by all union all "
                    "select 'eu_funds', currency, count(*), sum(summable_value) "
                    "from \"grant\" where beneficiary_name = ? and currency = 'PLN' "
                    "group by currency order by all",
                    MASKED,
                    MASKED,
                )
            ),
            layout.notes(
                *text.AWARD_NOTES,
                *(["Fundusze Europejskie: " + text.GRANT_LIMIT_NOTE] if contractors else []),
                "Źródeł nie należy dodawać: ta sama umowa może być w TED i BZP z innymi danymi.",
                *([text.PRIVACY_NOTE] if contractors else []),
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
    values: dict[str, dict[date, object]] = {}
    for row in reader.rows(
        "select source, month, total_value from monthly_summary "
        "where source in ('ted', 'bzp') and currency = 'PLN' and month <= ?",
        today,
    ):
        values.setdefault(row["source"], {})[row["month"]] = row["total_value"]
    months = _range([month for found in values.values() for month in found])
    # A source that stopped before the range has no chart; the warning at the top names it.
    drawn = [
        source
        for source in ("ted", "bzp")
        if any(month in values.get(source, {}) for month in months)
    ]
    charts = [bars(source, months, values[source]) for source in drawn]
    lists = [amounts(source, months, values[source]) for source in drawn]
    return tag(
        "section",
        tag("h2", "Miesiąc po miesiącu"),
        tag(
            "p",
            "Według daty publikacji ogłoszenia. Skrajne miesiące mogą być niepełne; brak słupka "
            "to brak danych. Każdy wykres ma własną skalę pionową.",
            class_="detail",
        ),
        tag("div", charts, class_="charts") if charts else layout.empty("Brak miesięcy."),
        lists and tag("details", tag("summary", AMOUNTS), tag("div", lists, class_="charts")),
    )


def _range(found: list[date]) -> list[date]:
    """Up to twelve calendar months ending with the newest, the same for every chart."""
    if not found:
        return []
    numbers = [m.year * 12 + m.month - 1 for m in found]
    first = max(min(numbers), max(numbers) - 11)
    return [date(n // 12, n % 12 + 1, 1) for n in range(first, max(numbers) + 1)]


def _buyers(reader: Reader) -> Html | None:
    rows = reader.rows(
        "select buyer_id, name, awards from buyer where awards > 0 and name <> ? "
        "order by awards desc, name limit 10",
        MASKED,
    )
    if not rows:
        return None
    items = [
        tag(
            "li",
            tag("a", row["name"], href=f"/zamawiajacy/{quote(row['buyer_id'], safe=':')}"),
            tag(
                "span",
                f"{text.number(row['awards'])} "
                + text.plural(row["awards"], "udzielenie", "udzielenia", "udzieleń"),
            ),
        )
        for row in rows
    ]
    return tag(
        "section",
        tag("h2", "Zamawiający z największą liczbą udzieleń"),
        tag("p", "Pozycje z TED i BZP razem; ta sama umowa może być w obu.", class_="detail"),
        tag("ol", items, class_="ranking"),
    )
