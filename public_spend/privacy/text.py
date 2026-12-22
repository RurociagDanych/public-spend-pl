"""Normalise source text before any rule reads it."""

from __future__ import annotations

import unicodedata

MAX_TEXT = 300
_PLAIN = str.maketrans("ąćęłńóśźż", "acelnoszz")


def clean(value: object) -> str | None:
    """Return the text in NFKC form with single spaces, or None when it is unusable.

    Line breaks and tabs are kept as ``;`` because they separate parties. Other control and
    format characters make the value unusable: they can hide a word from the rules.
    """
    if not isinstance(value, str) or len(value) > MAX_TEXT:
        return None
    text = unicodedata.normalize("NFKC", value).strip()
    text = text.replace("\r", "\n").replace("\t", "\n").replace("\n", " ; ")
    if any(unicodedata.category(char).startswith("C") for char in text):
        return None
    return " ".join(text.split()) or None


def fold(text: str) -> str:
    """Lowercase and remove Polish diacritics, so one pattern covers every spelling."""
    return text.casefold().translate(_PLAIN)
