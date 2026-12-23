"""NIP, REGON and PESEL checksums."""

from __future__ import annotations

import re

_NIP_WEIGHTS = (6, 5, 7, 2, 3, 4, 5, 6, 7)
_REGON_WEIGHTS = {
    9: (8, 9, 2, 3, 4, 5, 6, 7),
    14: (2, 4, 8, 5, 0, 9, 7, 3, 6, 1, 2, 4, 8),
}
_PESEL_WEIGHTS = (1, 3, 7, 9, 1, 3, 7, 9, 1, 3)
_PREFIX = re.compile(r"^(?:PL|NIP|REGON)[\s:]*", re.IGNORECASE)
_SEPARATORS = re.compile(r"[\s-]")
# Eleven digits, also when written in groups.
_ELEVEN = re.compile(r"(?<!\d)\d(?:[ .-]?\d){10}(?!\d)")


def _weighted(digits: str, weights: tuple[int, ...]) -> int:
    return sum(int(digit) * weight for digit, weight in zip(digits, weights, strict=False))


def _digits(value: object) -> str:
    if not isinstance(value, str) or len(value) > 40:
        return ""
    digits = _SEPARATORS.sub("", _PREFIX.sub("", value.strip()))
    return digits if digits.isascii() and digits.isdigit() else ""


def normalise_nip(value: object) -> str | None:
    """Return the ten digits of a NIP with a valid checksum, else None."""
    digits = _digits(value)
    if len(digits) == 10 and _weighted(digits, _NIP_WEIGHTS) % 11 == int(digits[9]):
        return digits
    return None


def normalise_regon(value: object) -> str | None:
    """Return the 9 or 14 digits of a REGON with a valid checksum, else None."""
    digits = _digits(value)
    weights = _REGON_WEIGHTS.get(len(digits))
    if weights and _weighted(digits, weights) % 11 % 10 == int(digits[-1]):
        return digits
    return None


def has_pesel(text: str) -> bool:
    """True when the text holds eleven digits with the birth date and checksum of a PESEL."""
    for match in _ELEVEN.findall(text):
        digits = re.sub(r"\D", "", match)
        # The century is added to the month in steps of twenty.
        born = 1 <= int(digits[2:4]) % 20 <= 12 and 1 <= int(digits[4:6]) <= 31
        if born and (-_weighted(digits, _PESEL_WEIGHTS)) % 10 == int(digits[10]):
            return True
    return False
