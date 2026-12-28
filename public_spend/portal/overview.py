"""The front page: numbers of awards per source, twelve months and the busiest buyers."""

from __future__ import annotations

from datetime import date
from urllib.parse import quote

from public_spend.portal import layout, text
from public_spend.portal.chart import COUNTS, bars, counts
from public_spend.portal.data import Reader
from public_spend.portal.html import Html, join, tag
from public_spend.portal.newest import PATH, RETURNS, Filters
from public_spend.privacy import MASKED

# The last two are sections of a buyer page, so they start with the choice of a buyer.
_USES = (
    ("Najnowsze zamówienia", PATH),
    ("Które unieważnione przetargi mogą wrócić", Filters(view=RETURNS).address()),
    ("Kiedy urząd zwykle kupuje: wybierz urząd", "/zamawiajacy"),
    ("Jak urząd wypada na tle podobnych przetargów: wybierz urząd", "/zamawiajacy"),
)


def overview(reader: Reader, today: date, contractors: bool) -> Html:
    """The body of ``/``."""
    if contractors:
        sources = (*text.TENDER_SOURCES, "eu_funds")
        lead = (
            "Sprawdź spółkę, zanim złożysz z nią ofertę: jakie zamówienia dostała, od których "
            "urzędów i jakie jej projekty unijne znamy. Dla firm, dziennikarzy i mieszkańców."
        )
        form = layout.search_form()
    else:
        sources = text.TENDER_SOURCES
        lead = (
            "Sprawdź urząd, zanim złożysz ofertę: jak często wpływa tam tylko jedna oferta, co "
            "urząd unieważnia i kiedy zwykle kupuje. Dla firm, dziennikarzy i mieszkańców."
        )
        form = layout.buyer_search_form()
    totals = {
        row["source"]: row["records"]
        for row in reader.rows(
            "select source, sum(records) as records from monthly_summary group by source"
        )
        if row["source"] in sources
    }
    intro = join(
        tag("h1", "Jak publiczni zamawiający prowadzą przetargi"),
        tag("p", lead, class_="lead"),
        form,
        tag("ul", [tag("li", tag("a", label, href=href)) for label, href in _USES]),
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
            _projects(totals[source]) if source == "eu_funds" else text.awards(totals[source]),
            _period(source, spans.get(source)),
        )
        for source in sources
        if source in totals
    ]
    return join(
        intro,
        tag(
            "section",
            tag("h2", "Udzielone zamówienia"),
            tag("div", figures, class_="totals"),
            contractors
            and layout.masked_group(
                reader.rows(
                    "select source, count(*) as records from award where winner_name = ? "
                    "group by source union all select 'eu_funds', count(*) from \"grant\" "
                    "where beneficiary_name = ? having count(*) > 0 order by source",
                    MASKED,
                    MASKED,
                )
            ),
            tag(
                "p",
                f"{text.ENTRY_NOTE} {text.BOTH_NOTE} ",
                layout.method_link("slowniczek"),
                class_="detail",
            ),
        ),
        _months(reader, today),
        _buyers(reader),
    )


def _projects(count: int) -> str:
    return f"{text.number(count)} {text.plural(count, 'projekt', 'projekty', 'projektów')}"


def _period(source: str, span: dict | None) -> str | None:
    """What a headline number covers: without it the three cards read as one period."""
    if span is None:
        return None
    if source == "eu_funds":
        return f"Lista z {text.day(span['last_date'])}"
    period = f"Ogłoszenia: {text.day(span['first_date'])} - {text.day(span['last_date'])}"
    missing = span["missing_days"]
    return f"{period}, brakujące dni: {text.number(missing)}" if missing else period


def _months(reader: Reader, today: date) -> Html:
    values: dict[str, dict[date, int]] = {}
    for row in reader.rows(
        "select source, month, sum(records) as records from monthly_summary "
        "where source in ('ted', 'bzp') and month <= ? group by all",
        today,
    ):
        values.setdefault(row["source"], {})[row["month"]] = row["records"]
    months = _range([month for found in values.values() for month in found])
    # A source that stopped before the range has no chart; the warning at the top names it.
    drawn = [
        source
        for source in ("ted", "bzp")
        if any(month in values.get(source, {}) for month in months)
    ]
    charts = [bars(source, months, values[source]) for source in drawn]
    lists = [counts(source, months, values[source]) for source in drawn]
    return tag(
        "section",
        tag("h2", "Miesiąc po miesiącu"),
        tag(
            "p",
            "Liczba zamówień według daty publikacji ogłoszenia. Skrajne miesiące mogą być "
            "niepełne; brak słupka to brak danych. Każdy wykres ma własną skalę pionową.",
            class_="detail",
        ),
        tag("div", charts, class_="charts") if charts else layout.empty("Brak miesięcy."),
        lists and tag("details", tag("summary", COUNTS), tag("div", lists, class_="charts")),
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
            tag("span", text.awards(row["awards"])),
        )
        for row in rows
    ]
    return tag(
        "section",
        tag("h2", "Zamawiający z największą liczbą zamówień"),
        tag(
            "p",
            "Zamówienia z TED i BZP razem; ta sama umowa może być w obu.",
            class_="detail",
        ),
        tag("ol", items, class_="ranking"),
        tag("p", "Lista liczy wpisy, a jedna instytucja może mieć ich kilka.", class_="detail"),
    )
