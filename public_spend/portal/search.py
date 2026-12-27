"""Search of companies and of buyers, by name or register number."""

from __future__ import annotations

import re
from collections.abc import Callable
from urllib.parse import quote

from public_spend.portal import layout, text
from public_spend.portal.data import Reader
from public_spend.portal.html import Html, join, tag
from public_spend.privacy import MASKED

MAX_QUERY = 100
MAX_PAGE = 20
_WORDS = 6
_NUMBER = re.compile(r"(?:PL)?[\d -]{9,20}", re.IGNORECASE)
_FOLDED = "replace(strip_accents(lower({})), 'ł', 'l')"


def _clean(query: str) -> str:
    return " ".join(query.split())[:MAX_QUERY]


def _condition(
    query: str, key: str, names: str, numbers: tuple[str, ...]
) -> tuple[str, list[str]] | None:
    """A where clause and its values, or None when ``query`` is too short to search.

    ``names`` is the table of folded names, ``key`` the column it shares with the searched table.
    """
    if _NUMBER.fullmatch(query):
        digits = re.sub(r"\D", "", query)
        return " or ".join(f"{column} = ?" for column in numbers), [digits] * len(numbers)
    if len(query) < 3:
        return None
    words = query.split()[:_WORDS]
    clause = f"contains(folded, {_FOLDED.format('?')})"
    matches = " and ".join([clause] * len(words))
    return f"{key} in (select {key} from {names} where {matches})", words


def _results(
    path: str, query: str, count: int, current: int, items: Callable[[int, int], list[Html]]
) -> Html:
    """One page of ``count`` results; ``items`` gets its limit and offset."""
    shown = min(count, MAX_PAGE * layout.PAGE_SIZE)
    current = min(current, -(-shown // layout.PAGE_SIZE))
    return join(
        tag("h2", f"Wyniki: {text.number(count)}", id="s"),
        count > shown and tag("p", f"Pokazujemy pierwsze {shown}. Doprecyzuj zapytanie."),
        tag("ul", items(layout.PAGE_SIZE, (current - 1) * layout.PAGE_SIZE), class_="records"),
        layout.pages(path, {"q": query}, "s", current, shown),
    )


def _item(name: str, href: str, *facts: object) -> Html:
    return tag(
        "li",
        tag("h3", tag("a", name, href=href)),
        tag("p", [tag("span", fact) for fact in facts if fact], class_="facts"),
        class_="record",
    )


def search(reader: Reader, query: str, current: int) -> Html:
    """The body of ``/firmy``."""
    query = _clean(query)
    head = join(tag("h1", "Spółki"), layout.search_form(query))
    condition = _condition(query, "krs", "company_name", ("krs", "nip", "regon"))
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

    def items(limit: int, offset: int) -> list[Html]:
        rows = reader.rows(
            "select krs, nip, name, locality, awards_won, grants_received from company "
            f"where {where} order by awards_won + grants_received desc, name, krs "
            "limit ? offset ?",
            *values,
            limit,
            offset,
        )
        return [
            _item(
                row["name"],
                f"/firmy/{row['krs']}",
                row["locality"] or "miejscowość nieznana",
                f"KRS {row['krs']}",
                row["nip"] and f"NIP {row['nip']}",
                f"udzielenia: {row['awards_won']}",
                row["grants_received"] > 0 and f"projekty UE: {row['grants_received']}",
            )
            for row in rows
        ]

    return join(head, _results("/firmy", query, count, current, items))


def search_buyers(reader: Reader, query: str, current: int) -> Html:
    """The body of ``/zamawiajacy``; the group of masked buyers is never part of it."""
    query = _clean(query)
    head = join(
        tag("h1", "Zamawiający"),
        layout.buyer_search_form(query),
    )
    condition = _condition(query, "buyer_id", "buyer_name", ("nip", "regon"))
    if condition is None:
        count = reader.one("select count(*) as n from buyer where name <> ?", MASKED)["n"]
        if not count:
            return join(head, layout.empty("Lista zamawiających jest jeszcze pusta."))
        return join(
            head,
            layout.empty(
                "Wpisz co najmniej 3 znaki nazwy albo pełny numer.",
                f"Zamawiający w tym wydaniu danych: {text.number(count)}.",
            ),
        )
    where, values = f"({condition[0]}) and name <> ?", [*condition[1], MASKED]
    count = reader.one(f"select count(*) as n from buyer where {where}", *values)["n"]
    if not count:
        return join(
            head,
            tag("h2", "Brak wyników"),
            layout.empty(
                "Nie znaleźliśmy takiego zamawiającego.",
                "Sprawdź pisownię lub numer. Szukamy tylko w ogłoszeniach TED i BZP z tego "
                "wydania danych, a część z nich nie podaje numerów.",
            ),
        )

    # Someone who types a whole name or town means that one, not the largest buyer containing it.
    exact = (
        f"{_FOLDED.format('?')} in "
        f"({_FOLDED.format('name')}, {_FOLDED.format("coalesce(locality, '')")})"
    )

    def items(limit: int, offset: int) -> list[Html]:
        rows = reader.rows(
            "select buyer_id, name, nip, regon, locality, voivodeship, awards, procedures "
            "from buyer left join buyer_outcome using (buyer_id) "
            f"where {where} order by {exact} desc, awards desc, name, buyer_id limit ? offset ?",
            *values,
            query,
            limit,
            offset,
        )
        return [
            _item(
                row["name"],
                f"/zamawiajacy/{quote(row['buyer_id'], safe=':')}",
                text.seat(row["locality"], row["voivodeship"]),
                _buyer_number(row),
                row["procedures"] is not None
                and f"postępowania z wynikiem: {text.number(row['procedures'])}",
                f"udzielenia: {text.number(row['awards'])}",
            )
            for row in rows
        ]

    return join(
        head,
        _results("/zamawiajacy", query, count, current, items),
        tag(
            "p",
            "Ten sam urząd może być na liście kilka razy, gdy w ogłoszeniu nie podał NIP. "
            "Nie łączymy ich po samej nazwie.",
            class_="detail",
        ),
    )


def _buyer_number(row: dict) -> str:
    if row["nip"]:
        return f"NIP {row['nip']}"
    return f"REGON {row['regon']}" if row["regon"] else "bez numeru w ogłoszeniu"
