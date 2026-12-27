"""Company search by name or register number."""

from __future__ import annotations

import re

from public_spend.portal import layout, text
from public_spend.portal.data import Reader
from public_spend.portal.html import Html, join, tag

MAX_QUERY = 100
MAX_PAGE = 20
_WORDS = 6
_NUMBER = re.compile(r"(?:PL)?[\d -]{9,20}", re.IGNORECASE)
_FOLDED = "replace(strip_accents(lower({})), 'ł', 'l')"


def _condition(query: str) -> tuple[str, list[str]] | None:
    """A where clause for ``query``, or None when it is too short to search."""
    if _NUMBER.fullmatch(query):
        digits = re.sub(r"\D", "", query)
        return "krs = ? or nip = ? or regon = ?", [digits] * 3
    if len(query) < 3:
        return None
    words = query.split()[:_WORDS]
    clause = f"contains(folded, {_FOLDED.format('?')})"
    matches = " and ".join([clause] * len(words))
    return f"krs in (select krs from company_name where {matches})", words


def search(reader: Reader, query: str, current: int) -> Html:
    """The body of ``/firmy``."""
    query = " ".join(query.split())[:MAX_QUERY]
    head = join(tag("h1", "Spółki"), layout.search_form(query))
    condition = _condition(query)
    if condition is None:
        count = reader.one("select count(*) as n from company")["n"]
        if not count:
            return join(head, layout.empty("Rejestr spółek jest jeszcze pusty."))
        return join(
            head,
            layout.empty(
                "Wpisz co najmniej 3 znaki nazwy albo pełny numer.",
                f"W tym wydaniu danych jest {text.number(count)} podmiotów z KRS.",
            ),
        )
    where, values = condition
    count = reader.one(f"select count(*) as n from company where {where}", *values)["n"]
    if not count:
        return join(
            head,
            tag("h2", "Brak wyników"),
            layout.empty(
                "Nie znaleźliśmy takiej spółki.",
                "Sprawdź pisownię lub numer. Rejestr może być jeszcze niepełny. Szukamy tylko "
                "w KRS, a jednoosobowe działalności do niego nie należą.",
            ),
        )
    shown = min(count, MAX_PAGE * layout.PAGE_SIZE)
    current = min(current, -(-shown // layout.PAGE_SIZE))
    rows = reader.rows(
        "select krs, nip, name, locality, awards_won, grants_received from company "
        f"where {where} order by awards_won + grants_received desc, name, krs limit ? offset ?",
        *values,
        layout.PAGE_SIZE,
        (current - 1) * layout.PAGE_SIZE,
    )
    items = [
        tag(
            "li",
            tag("h3", tag("a", row["name"], href=f"/firmy/{row['krs']}")),
            tag(
                "p",
                tag("span", row["locality"] or "miejscowość nieznana"),
                tag("span", f"KRS {row['krs']}"),
                row["nip"] and tag("span", f"NIP {row['nip']}"),
                tag("span", f"udzielenia: {row['awards_won']}"),
                row["grants_received"] > 0
                and tag("span", f"projekty UE: {row['grants_received']}"),
                class_="facts",
            ),
            class_="record",
        )
        for row in rows
    ]
    return join(
        head,
        tag("h2", f"Wyniki: {text.number(count)}", id="s"),
        count > shown and tag("p", f"Pokazujemy pierwsze {shown}. Doprecyzuj zapytanie."),
        tag("ul", items, class_="records"),
        layout.pages("/firmy", {"q": query}, "s", current, shown),
    )
