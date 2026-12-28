"""Search of companies and of buyers, by name or register number."""

from __future__ import annotations

import re
from collections.abc import Callable
from urllib.parse import quote

from public_spend.portal import layout, text
from public_spend.portal.data import Reader
from public_spend.portal.html import Html, join, tag
from public_spend.portal.newest import Filters
from public_spend.portal.words import MAX_WORDS, MIN_LENGTH, clean
from public_spend.privacy import MASKED

MAX_QUERY = 100
MAX_PAGE = 20
_NUMBER = re.compile(r"(?:PL)?[\d -]{9,20}", re.IGNORECASE)
# People type the office, the notices name the commune or the county.
_OFFICE_WORD = r"(?:urz[aą]d|urz[eę]du|gminy|miasta|miejski|gminny|starostwo|powiatowe)\s"
_OFFICE = re.compile(rf"(?:{_OFFICE_WORD}(?:i\s(?={_OFFICE_WORD}))?)+(?:we?\s)?", re.IGNORECASE)
_FOLDED = "replace(strip_accents(lower({})), 'ł', 'l')"
# Folded case endings of a town. A shared beginning is not enough: Ryn is not Rybno.
_ADDED = "|a|u|i|ie|ia|iu|em|ze|zie"
# The last letter of the town, then what stands in its place.
_CHANGED = "[aeioy](|a|e|i|u|y|ie|ze|zie|ej|em|ego|ach)|tcie"
# The one large city that is inflected inside the word: Białegostoku, Białymstoku.
_BIALYSTOK = re.compile(r"^bia[łl](?:ego|ym)stok", re.IGNORECASE)


def _condition(
    query: str, key: str, names: str, numbers: tuple[str, ...]
) -> tuple[str, list[str]] | None:
    """A where clause and its values, or None when ``query`` is too short to search.

    ``names`` is the table of folded names, ``key`` the column it shares with the searched table.
    """
    if _NUMBER.fullmatch(query):
        digits = re.sub(r"\D", "", query)
        return " or ".join(f"{column} = ?" for column in numbers), [digits] * len(numbers)
    if len(query) < MIN_LENGTH:
        return None
    words = query.split()[:MAX_WORDS]
    clause = f"contains(folded, {_FOLDED.format('?')})"
    matches = " and ".join([clause] * len(words))
    return f"{key} in (select {key} from {names} where {matches})", words


def _without_office(query: str) -> str:
    """A clean query without the words of an office at its start; empty when it has no others."""
    # The added space lets the last word match as well.
    words = f"{query} "
    office = _OFFICE.match(words)
    return words[office.end() :].strip() if office else query


def _results(
    path: str,
    query: str,
    count: int,
    current: int,
    items: Callable[[int, int], list[Html]],
    note: str | None = None,
) -> Html:
    """One page of ``count`` results; ``items`` gets its limit and offset."""
    shown = min(count, MAX_PAGE * layout.PAGE_SIZE)
    current = min(current, -(-shown // layout.PAGE_SIZE))
    return join(
        tag("h2", f"Wyniki: {text.number(count)}", id="s"),
        count > shown and tag("p", f"Pokazujemy pierwsze {shown}. Doprecyzuj zapytanie."),
        note and tag("p", note, class_="detail"),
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
    query = clean(query, MAX_QUERY)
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
                f"zamówienia: {row['awards_won']}",
                row["grants_received"] > 0 and f"projekty UE: {row['grants_received']}",
            )
            for row in rows
        ]

    return join(head, _results("/firmy", query, count, current, items))


def _buyer_condition(query: str) -> tuple[str, list[str]] | None:
    return _condition(query, "buyer_id", "buyer_name", ("nip", "regon"))


def _matching_buyers(reader: Reader, query: str) -> tuple[str, list[str], int] | None:
    """A where clause, its values and the number of buyers; None when ``query`` is too short.

    Unless it is a number, ``query`` can also be the town, inflected too: Olsztyn for Olsztyna.
    """
    condition = _buyer_condition(query)
    if condition is None:
        return None
    where, values = condition
    if not _NUMBER.fullmatch(query):
        town, typed = _FOLDED.format("locality"), _FOLDED.format("?")
        where += (
            f" or (starts_with({typed}, {town}) and "
            f"regexp_full_match(substr({typed}, length({town}) + 1), '{_ADDED}'))"
            f" or (starts_with({typed}, left({town}, -1)) and "
            f"regexp_full_match(right({town}, 1) || substr({typed}, length({town})), '{_CHANGED}'))"
        )
        values = [*values, *[_BIALYSTOK.sub("Białystok", query)] * 4]
    where, values = f"({where}) and name <> ?", [*values, MASKED]
    count = reader.one(f"select count(*) as n from buyer where {where}", *values)["n"]
    return where, values, count


def search_buyers(reader: Reader, query: str, current: int) -> Html:
    """The body of ``/zamawiajacy``; the group of masked buyers is never part of it."""
    query = clean(query, MAX_QUERY)
    head = join(
        tag("h1", "Zamawiający"),
        layout.buyer_search_form(query),
    )
    found, searched = _matching_buyers(reader, query), query
    if found is None:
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
    if not found[2] and (shorter := _without_office(query)) != query:
        found, searched = _matching_buyers(reader, shorter) or found, shorter
    where, values, count = found
    if not count:
        # The newest page looks for words in names, never for a register number.
        number = _NUMBER.fullmatch(searched)
        newest = Filters.read({} if number else {"q": [query]}).address()
        return join(
            head,
            tag("h2", "Brak wyników"),
            layout.empty(
                "Nie znaleźliśmy takiego zamawiającego.",
                "Wpisz samą miejscowość albo część nazwy. Szukamy tu zamawiających, a nie "
                "przedmiotów zamówień: branże i województwa wybierzesz na stronie ",
                tag("a", "Najnowsze", href=newest),
                "." if number else ". Link przenosi tam wpisane słowa, ale one też mogą nic nie "
                "znaleźć.",
            ),
        )

    # Someone who types a whole name or town means that one, not the largest buyer containing it.
    exact = (
        f"{_FOLDED.format('?')} in "
        f"({_FOLDED.format('name')}, {_FOLDED.format("coalesce(locality, '')")})"
    )
    order, order_values = f"{exact} desc, awards desc, name, buyer_id", [searched]
    # A town has many schools and hospitals: its office comes before them.
    county = query.lower().startswith(("starostwo", "powiatowe"))
    words = "powiatu?|starostwo" if county else "gmin[ay]|miast[ao]"
    office = f"regexp_matches({_FOLDED.format('name')}, '\\b({words})\\b')"
    if searched == query:
        # Without the words of an office only an exact match tells that a town was typed.
        by_name, values_by_name = _buyer_condition(query)
        order = f"({exact} and {office}) desc, ({by_name}) desc, {order}"
        order_values = [searched, *values_by_name, searched]
    else:
        order = f"{office} desc, {order}"

    def items(limit: int, offset: int) -> list[Html]:
        rows = reader.rows(
            "select buyer_id, name, nip, regon, locality, voivodeship, awards, procedures "
            "from buyer left join buyer_outcome using (buyer_id) "
            f"where {where} order by {order} limit ? offset ?",
            *values,
            *order_values,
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
                and f"przetargi z wynikiem: {text.number(row['procedures'])}",
                f"zamówienia: {text.number(row['awards'])}",
            )
            for row in rows
        ]

    note = join(
        not _NUMBER.fullmatch(searched)
        and "Szukaliśmy w nazwach zamawiających i w ich miejscowościach, także odmienionych. ",
        "Ten sam urząd może być na liście kilka razy. Nie łączymy ich po samej nazwie: zgadzać się "
        "musi też miejscowość. ",
        layout.method_link("laczenie"),
    )
    return join(
        head,
        searched != query
        and tag("p", f"Nie ma „{query}”. Pokazujemy wyniki dla „{searched}”.", class_="said"),
        # The links to further pages keep the whole query, so each page says the same.
        _results(
            "/zamawiajacy",
            query,
            count,
            current,
            items,
            note,
        ),
    )


def _buyer_number(row: dict) -> str:
    if row["nip"]:
        return f"NIP {row['nip']}"
    return f"REGON {row['regon']}" if row["regon"] else "bez numeru w ogłoszeniu"
