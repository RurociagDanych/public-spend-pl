"""The page frame and the blocks that several pages share."""

from __future__ import annotations

import re
from datetime import date
from urllib.parse import urlencode

from public_spend.marts.publish import STALE_AFTER
from public_spend.portal import text
from public_spend.portal.html import Html, join, tag

PAGE_SIZE = 25
_NAV = (
    ("/", "Przegląd"),
    ("/najnowsze", "Najnowsze"),
    ("/firmy", "Spółki"),
    ("/zamawiajacy", "Zamawiający"),
    ("/dane", "Metoda"),
    ("/jakosc", "Jakość"),
)
# The sections of the data page that other pages link to, by anchor.
METHOD = {
    "slowniczek": "Słowniczek",
    "sumy": "Jak traktujemy kwoty",
    "laczenie": "Jak łączymy wpisy zamawiających",
    "otwarte": "Skąd wiemy o otwartych przetargach",
    "porownanie": "Jak porównujemy zamawiających",
    "powtorki": "Jak szukamy powtórek i stałych zakupów",
    "prywatnosc": "Prywatność",
}
# The section of the quality page with the rules of all sums.
RULES_ANCHOR = "zasady"
RULES_HEADING = "Zasady liczenia sum"


def method_link(anchor: str) -> Html:
    """The link to a section of the data page, in the words of its heading."""
    return tag("a", METHOD[anchor], href=f"/dane#{anchor}")


def rules_link() -> Html:
    """The link to the rules of the sums, in the words of their heading."""
    return tag("a", RULES_HEADING, href=f"/jakosc#{RULES_ANCHOR}")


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


def masked_group(rows: list[dict]) -> Html | None:
    """One line with the number of rows of masked parties per source, or None without any."""
    if not rows:
        return None
    parts = [f"{text.SOURCES[row['source']]}: {text.number(row['records'])}" for row in rows]
    return tag(
        "p",
        f"{text.MASKED_GROUP}, wliczone wyżej: ",
        "; ".join(parts),
        ". Kiedy ukrywamy nazwę: ",
        method_link("prywatnosc"),
        ".",
    )


def _preview(title: str, description: str) -> Html:
    """What a shared link shows. Without an address, as the portal does not know its own."""
    properties = {
        "title": title,
        "description": description,
        "type": "website",
        "site_name": text.SITE,
        "locale": "pl_PL",
    }
    return join(
        tag("meta", name="description", content=description),
        [tag("meta", property=f"og:{key}", content=value) for key, value in properties.items()],
    )


def page(
    title: str,
    path: str,
    *body: object,
    contractors: bool,
    stale: list[str] = (),
    description: str | None = None,
) -> str:
    """A whole document; ``path`` marks the current section. An error has no ``description``."""
    title = f"{title} | {text.SITE}"
    links = [
        tag("li", tag("a", label, href=href, aria_current="page" if href == path else None))
        for href, label in _NAV
        if contractors or href != "/firmy"
    ]
    registers = "KRS, list projektów Funduszy Europejskich, " if contractors else ""
    banner = stale and tag("p", "Uwaga. ", "; ".join(stale), ".", class_="banner")
    document = tag(
        "html",
        tag(
            "head",
            tag("meta", charset="utf-8"),
            tag("meta", name="viewport", content="width=device-width, initial-scale=1"),
            tag("title", title),
            description and _preview(title, description),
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
                    tag("a", text.SITE, href="/", class_="brand"),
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
                        f"Dane przetworzone z {registers}BZP "
                        "i TED (© Unia Europejska). To nie jest urzędowy rejestr; przed "
                        "wykorzystaniem sprawdź źródło. Żaden z wydawców nie firmuje projektu.",
                    ),
                    tag(
                        "p",
                        tag("a", "Źródła, metoda i zgłaszanie błędów", href="/dane"),
                        ". Bez ciasteczek i śledzenia.",
                    ),
                    class_="wrap",
                ),
            ),
        ),
        lang="pl",
    )
    return "<!doctype html>" + document


def search_form(
    query: str = "", path: str = "/firmy", label: str = "Nazwa spółki, NIP, KRS lub REGON"
) -> Html:
    """A search as a plain GET form, of companies unless told otherwise."""
    return tag(
        "form",
        tag("label", label, for_="q"),
        tag(
            "div",
            tag("input", type="search", id="q", name="q", value=query, maxlength=100),
            tag("button", "Szukaj", type="submit"),
            class_="row",
        ),
        action=path,
        method="get",
        role="search",
        class_="search",
    )


def buyer_search_form(query: str = "") -> Html:
    """The search form of buyers."""
    return search_form(query, "/zamawiajacy", "Nazwa urzędu, szkoły lub szpitala, NIP albo REGON")


def empty(heading: str, *explanation: object) -> Html:
    """The designed state for nothing to show."""
    return tag("div", tag("p", tag("strong", heading)), tag("p", explanation), class_="empty")


def notes(*lines: object) -> Html:
    """The caveats printed beside figures and lists."""
    return tag("ul", [tag("li", line) for line in lines], class_="notes")


def sum_notes() -> Html:
    """What a reader must know beside the sums of a company, and the links to all the rules."""
    return notes(*text.SUM_NOTES, rules_link(), method_link("sumy"))


def _breakable(amount: str) -> str:
    """``amount`` with an ordinary space before its unit, where a narrow box can wrap it.

    With non-breaking spaces only it is one long word, which ``overflow-wrap`` cuts anywhere.
    """
    return re.sub(rf"(?<=\d){text.NBSP}(?=[^\d\s])", " ", amount)


def total(source: str, figure: str, *detail: object) -> Html:
    """One headline figure, marked with the colour of its source."""
    return tag(
        "div",
        tag("h3", text.SOURCES[source]),
        tag("p", _breakable(figure), class_="figure"),
        [tag("p", line, class_="detail") for line in detail if line],
        class_=f"total {source}",
    )


def record(source: str, heading: object, amount: str, status: object, *facts: object) -> Html:
    """One row of a list: an award, a grant or a day to expect."""
    return tag(
        "li",
        tag(
            "div",
            tag("h3", heading),
            tag("p", _facts(facts), class_="facts"),
        ),
        tag(
            "div",
            tag("p", _breakable(amount), class_="amount"),
            status and tag("p", status, class_="status"),
        ),
        class_=f"record {source}",
    )


def _facts(facts: tuple[object, ...]) -> Html:
    return join([tag("span", fact) for fact in facts if fact])


def page_slice(current: int, count: int) -> tuple[int, int, int]:
    """The page inside a list of ``count`` rows, then its limit and offset."""
    current = min(current, max(1, -(-count // PAGE_SIZE)))
    return current, PAGE_SIZE, (current - 1) * PAGE_SIZE


def pages(path: str, parameters: dict, name: str, current: int, count: int) -> Html | None:
    """Previous and next links of a list of ``count`` rows; a sequence repeats its parameter."""
    last = max(1, -(-count // PAGE_SIZE))
    if last == 1:
        return None

    def link(number: int, label: str) -> Html:
        query = urlencode({**parameters, name: number}, doseq=True)
        return tag("a", label, href=f"{path}?{query}#{name}")

    return tag(
        "nav",
        current > 1 and link(current - 1, "← Poprzednia"),
        tag("span", f"Strona {current} z {last}"),
        current < last and link(current + 1, "Następna →"),
        class_="pages",
        aria_label="Strony listy",
    )
