"""Personal data: identifiers with a valid checksum, e-mail addresses and phone numbers."""

from __future__ import annotations

import re

from gates.identity import EMAIL

ALLOWED_EMAILS = frozenset({EMAIL.lower()})

_NIP_WEIGHTS = (6, 5, 7, 2, 3, 4, 5, 6, 7)
_REGON9_WEIGHTS = (8, 9, 2, 3, 4, 5, 6, 7)
_REGON14_WEIGHTS = (2, 4, 8, 5, 0, 9, 7, 3, 6, 1, 2, 4, 8)
_PESEL_WEIGHTS = (1, 3, 7, 9, 1, 3, 7, 9, 1, 3)

_NUMBER = re.compile(
    r"(?i)(?<![A-Za-z0-9])(?:PL|NIP|REGON|PESEL)?(\d{14}|\d{9,11})(?![A-Za-z0-9])"
)
_FORMATTED_NIP = re.compile(
    r"(?i)(?<![A-Za-z0-9-])(?:PL|NIP)?"
    r"(\d{3}([- ])(?:\d{3}\2\d{2}\2\d{2}|\d{2}\2\d{2}\2\d{3}))(?![\w-])"
)
_EMAIL = re.compile(r"(?<![\w.%+-])[\w.%+-]+@(?:[\w-]+\.)+[A-Za-z]{2,}")
_EXAMPLE_DOMAIN = re.compile(r"(?:^|\.)(?:example\.(?:com|org|net)|example|invalid|test)$")
_INTERNATIONAL = re.compile(r"(?<![\w+])\+\d[\d ()-]{7,17}\d")
_PHONES = (
    re.compile(r"(?<![\w+-])(\d{3}([ -])\d{3}\2\d{3})(?![\w-])"),
    re.compile(
        r"(?i)\b(?:tel|telefon|phone|mobile|fax)\b\W{0,4}(?<!\+)(\d(?:[ ()-]{0,2}\d){8})(?!\d)"
    ),
)


def _weighted(digits: str, weights: tuple[int, ...]) -> int:
    return sum(int(digit) * weight for digit, weight in zip(digits, weights, strict=False))


def is_valid_nip(digits: str) -> bool:
    """True for ten digits whose weighted checksum matches the last digit."""
    return len(digits) == 10 and _weighted(digits, _NIP_WEIGHTS) % 11 == int(digits[9])


def is_valid_regon(digits: str) -> bool:
    """True for a nine or fourteen digit REGON whose checksum matches its last digit."""
    weights = {9: _REGON9_WEIGHTS, 14: _REGON14_WEIGHTS}.get(len(digits))
    return weights is not None and _weighted(digits, weights) % 11 % 10 == int(digits[-1])


def is_valid_pesel(digits: str) -> bool:
    """True for eleven digits whose weighted checksum matches the last digit."""
    return len(digits) == 11 and (-_weighted(digits, _PESEL_WEIGHTS)) % 10 == int(digits[10])


def find(line: str) -> set[str]:
    """Return the names of the personal-data rules that ``line`` breaks."""
    found = set()
    for digits in _NUMBER.findall(line):
        if is_valid_pesel(digits):
            found.add("pesel")
        # Artificial values: NIP starting with 000, REGON starting with 99.
        if is_valid_nip(digits) and not digits.startswith("000"):
            found.add("nip")
        if is_valid_regon(digits) and not digits.startswith("99"):
            found.add("regon")
    for match in _FORMATTED_NIP.finditer(line):
        digits = re.sub(r"\D", "", match[1])
        if is_valid_nip(digits) and not digits.startswith("000"):
            found.add("nip")
    for address in _EMAIL.findall(line):
        domain = address.rsplit("@", 1)[1].lower()
        if address.lower() not in ALLOWED_EMAILS and not _EXAMPLE_DOMAIN.search(domain):
            found.add("email")
    # Artificial phone numbers start with 000 (after +48 in the international form).
    for number in _INTERNATIONAL.findall(line):
        digits = re.sub(r"\D", "", number)
        if len(digits) >= 9 and not digits.startswith("48000"):
            found.add("phone")
    for pattern in _PHONES:
        for match in pattern.finditer(line):
            if not match[1].startswith("000"):
                found.add("phone")
    return found
