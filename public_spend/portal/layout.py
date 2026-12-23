"""The page frame and the blocks that several pages share."""

from __future__ import annotations

from datetime import date
from urllib.parse import urlencode

from public_spend.portal import text
from public_spend.portal.html import Html, join, tag

PAGE_SIZE = 25
# Days after the last partition before a source counts as out of date. TED and BZP publish on
# working days; the EU Funds lists are quarterly.
STALE_AFTER = {"ted": 5, "bzp": 5, "krs": 45, "eu_funds": 130}
_NAV = (("/", "Przegląd"), ("/firmy", "Spółki"), ("/dane", "Dane i metoda"))


def stale_sources(status: list[dict], today: date, shown: set[str]) -> list[str]:
    """One phrase for each source on the page that is too old or was never loaded."""
    last = {row["source"]: row["last_date"] for row in status}
    phrases = []
    for source in (s for s in STALE_AFTER if s in shown):
        found = last.get(source)
        if found is None:
            phrases.append(f"{text.SOURCES[source]}: brak danych")
        elif (today - found).days > STALE_AFTER[source]:
            phrases.append(f"{text.SOURCES[source]}: dane tylko do {text.day(found)}")
    return phrases


# The columns of ``masked_group``.
MASKED_SUMS = "source, currency, count(*) as records, sum(summable_value) as value"


def masked_group(rows: list[dict]) -> Html | None:
    """One line on all masked winners together, or None when there are none."""
    if not rows:
        return None
    parts = [
        f"{text.SOURCES[row['source']]}: {text.short_money(row['value'], row['currency'])} "
        f"(pozycje: {text.number(row['records'])})"
        for row in rows
    ]
    return tag("p", f"{text.MASKED_GROUP}, razem w tych sumach: ", "; ".join(parts), ".")


def page(title: str, path: str, *body: object, stale: list[str] = ()) -> str:
    """A whole document; ``path`` marks the current section."""
    links = [
        tag("li", tag("a", label, href=href, aria_current="page" if href == path else None))
        for href, label in _NAV
    ]
    banner = stale and tag("p", "Uwaga. ", "; ".join(stale), ".", class_="banner")
    document = tag(
        "html",
        tag(
            "head",
            tag("meta", charset="utf-8"),
            tag("meta", name="viewport", content="width=device-width, initial-scale=1"),
            tag("title", f"{title} | Public Spend PL"),
            tag("link", rel="icon", href="data:,"),
            tag("link", rel="stylesheet", href="/style.css"),
        ),
        tag(
            "body",
            tag("a", "Przejdź do treści", href="#tresc", class_="skip"),
            tag(
                "header",
                tag(
                    "div",
                    tag("a", "Public Spend ", tag("span", "PL"), href="/", class_="brand"),
                    tag("nav", tag("ul", links), aria_label="Główna"),
                    class_="wrap",
                ),
            ),
            tag("main", banner or None, body, id="tresc", class_="wrap"),
            tag(
                "footer",
                tag(
                    "div",
                    tag(
                        "p",
                        "Dane przetworzone z KRS, list projektów Funduszy Europejskich, BZP "
                        "i TED (© Unia Europejska). To nie jest urzędowy rejestr; przed "
                        "wykorzystaniem sprawdź źródło. Żaden z wydawców nie firmuje projektu.",
                    ),
                    tag(
                        "p",
                        tag("a", "Źródła, zasady liczenia i zgłaszanie błędów", href="/dane"),
                        ". Bez ciasteczek i śledzenia.",
                    ),
                    class_="wrap",
                ),
            ),
        ),
        lang="pl",
    )
    return "<!doctype html>" + document


def search_form(query: str = "") -> Html:
    """The company search, a plain GET form."""
    return tag(
        "form",
        tag("label", "Nazwa spółki, NIP, KRS lub REGON", for_="q"),
        tag(
            "div",
            tag("input", type="search", id="q", name="q", value=query, maxlength=100),
            tag("button", "Szukaj", type="submit"),
            class_="row",
        ),
        action="/firmy",
        method="get",
        role="search",
        class_="search",
    )


def empty(heading: str, *explanation: object) -> Html:
    """The designed state for nothing to show."""
    return tag("div", tag("p", tag("strong", heading)), tag("p", explanation), class_="empty")


def notes(*lines: str) -> Html:
    """The caveats printed beside totals."""
    return tag("ul", [tag("li", line) for line in lines], class_="notes")


def total(source: str, amount: str, *detail: object) -> Html:
    """One headline figure, marked with the colour of its source."""
    return tag(
        "div",
        tag("h3", text.SOURCES[source]),
        tag("p", amount, class_="figure"),
        [tag("p", line, class_="detail") for line in detail if line],
        class_=f"total {source}",
    )


def record(source: str, heading: object, amount: str, status: str, *facts: object) -> Html:
    """One award or grant."""
    return tag(
        "li",
        tag(
            "div",
            tag("h3", heading),
            tag("p", _facts(facts), class_="facts"),
        ),
        tag("div", tag("p", amount, class_="amount"), tag("p", status, class_="status")),
        class_=f"record {source}",
    )


def _facts(facts: tuple[object, ...]) -> Html:
    return join([tag("span", fact) for fact in facts if fact])


def pages(path: str, parameters: dict, name: str, current: int, count: int) -> Html | None:
    """Previous and next links of a list of ``count`` rows."""
    last = max(1, -(-count // PAGE_SIZE))
    if last == 1:
        return None

    def link(number: int, label: str) -> Html:
        query = urlencode({**parameters, name: number})
        return tag("a", label, href=f"{path}?{query}#{name}")

    return tag(
        "nav",
        current > 1 and link(current - 1, "← Poprzednia"),
        tag("span", f"Strona {current} z {last}"),
        current < last and link(current + 1, "Następna →"),
        class_="pages",
        aria_label="Strony listy",
    )
