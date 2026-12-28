"""Typed words: their limits, and which names hold them, without a dictionary of inflection."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable, Iterable
from dataclasses import dataclass

MIN_LENGTH = 3
MAX_WORDS = 6
_ACCENTS = re.compile("[\\u0300-\\u036f]")
_EDGES = re.compile(r"^[\W_]+|[\W_]+$")
# Cut from a word that keeps four letters: "drogi", "drogowe" and "Olsztynie" become "drog" and
# "olsztyn".
_ENDING = re.compile(r"(?<=\w{4})(?:ow[aeiy]|[aeiouy]{1,2})$")
# What may stand in its place: "drog", "droga", "drogowe", "drogowych".
_OTHER_ENDING = r"(?:\w{0,3}|ow(?:ej|ego|ych|ymi?))\b"


def clean(typed: str, limit: int) -> str:
    """``typed`` with single spaces and at most ``limit`` characters."""
    return " ".join(typed.split())[:limit].rstrip()


def fold(name: str) -> str:
    """``name`` without case and Polish letters, as in the tables of folded names."""
    return _ACCENTS.sub("", unicodedata.normalize("NFD", name.lower())).replace("ł", "l")


def _pattern(word: str) -> re.Pattern:
    """Finds ``word`` anywhere, or a whole word that differs from it by a short ending only.

    The shorter form must start a word and end soon: "porty" is not in "transport", nor "farmy" in
    "farmaceutyczne".
    """
    folded = fold(word)
    found = re.escape(folded)
    stem = _ENDING.sub("", folded)
    if stem != folded:
        found += rf"|\b{re.escape(stem)}{_OTHER_ENDING}"
    return re.compile(found)


@dataclass(frozen=True)
class Words:
    """The words of a clean text: those looked for, and those that are not."""

    used: tuple[str, ...]
    short: tuple[str, ...]
    extra: tuple[str, ...]

    @classmethod
    def read(cls, typed: str) -> Words:
        """Split ``typed``; signs around a word and a repeated word do not count."""
        words: dict[str, tuple[str, str]] = {}
        for word in typed.split():
            bare = _EDGES.sub("", word)
            words.setdefault(fold(bare or word), (word, bare))
        long = [bare for _, bare in words.values() if len(bare) >= MIN_LENGTH]
        short = [word for word, bare in words.values() if len(bare) < MIN_LENGTH]
        return cls(tuple(long[:MAX_WORDS]), tuple(short), tuple(long[MAX_WORDS:]))

    def matcher(self) -> Callable[[Iterable[str | None]], bool]:
        """Tell whether each used word stands in any of the given names.

        It remembers the names, as thousands of notices share a few buyers and codes.
        """
        patterns = [_pattern(word) for word in self.used]
        every = frozenset(range(len(patterns)))
        known: dict[str, frozenset[int]] = {}

        def held(name: str) -> frozenset[int]:
            if name not in known:
                folded = fold(name)
                known[name] = frozenset(n for n in every if patterns[n].search(folded))
            return known[name]

        def matches(names: Iterable[str | None]) -> bool:
            return every <= frozenset().union(*(held(name) for name in names if name))

        return matches
