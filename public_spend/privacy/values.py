"""Validate single field values. A value that does not match its shape becomes None."""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from public_spend.privacy.identifiers import has_pesel
from public_spend.privacy.person import title_names_person
from public_spend.privacy.text import clean, fold, squash

_VOIVODESHIPS = {
    fold(name): name
    for name in (
        "dolnośląskie",
        "kujawsko-pomorskie",
        "lubelskie",
        "lubuskie",
        "łódzkie",
        "małopolskie",
        "mazowieckie",
        "opolskie",
        "podkarpackie",
        "podlaskie",
        "pomorskie",
        "śląskie",
        "świętokrzyskie",
        "warmińsko-mazurskie",
        "wielkopolskie",
        "zachodniopomorskie",
    )
}
_STREET = re.compile(r"(?<!\w)(?:ul|al|os|pl|ulica|aleja|osiedle|plac)(?!\w)")
_CITATION = re.compile(
    r"\bart\.? ?(\d{1,3}[a-z]?)(?: ust\.? ?\d{1,2})?(?: pkt\.? ?(\d{1,2}))?(?!\w)"
)
# How phone numbers are grouped; a date or a case number such as "271.12.2026" is not.
_PHONE = re.compile(
    r"(?<!\d)(?:\(?0?\d{2}\)?[ .-]?\d{3}[ .-]?\d{2}[ .-]?\d{2}|\d{3}[ .-]?\d{3}[ .-]?\d{3}"
    r"|\d{3}[ -]\d{2}[ -]\d{2}[ -]\d{2})(?!\d)"
    r"|(?:\+|(?<!\d)00)\d(?:[ .()-]*\d){8,}"
    r"|(?<!\w)(?:tel|telefon|fax|faks|kom)\b[.:]* ?[+(]?\d",
    re.IGNORECASE,
)
# A case number such as "WT.zp.25.612.2026" can hold the digit groups of a phone number.
# Digits after a word for a phone, and nine digits before the year, are left to the phone search.
_CASE_NUMBER = re.compile(
    r"(?<=[^\W\d_]\.)(?<!\btel\.)(?<!\btelefon\.)(?<!\bfax\.)(?<!\bfaks\.)(?<!\bkom\.)"
    r"(?<!\bnr\.)(?<!\bwew\.)(?<!\b[pt]\.)"
    r"(?!\d{2,3}\.\d{3}\.\d{3,4}\.\d)\d{1,4}(?:\.\d{1,4}){0,2}\.20[23]\d(?!\.?\d)",
    re.IGNORECASE,
)

Validator = Callable[[object], object]


def _matching(pattern: str) -> Validator:
    compiled = re.compile(pattern, re.ASCII)

    def check(value: object) -> str | None:
        text = clean(value)
        if text and compiled.fullmatch(text) and not has_pesel(text):
            return text
        return None

    return check


def iso_date(value: object) -> date | None:
    """A date, or the date that opens an ISO 8601 string."""
    text = clean(value.isoformat() if isinstance(value, date) else value)
    if not text or not re.fullmatch(r"\d{4}-\d{2}-\d{2}(?:[T ].*)?", text, re.ASCII):
        return None
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def clock_time(value: object) -> datetime | None:
    """A day and time as a clock shows them, so without a UTC offset."""
    text = value if isinstance(value, str) else ""
    shape = r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:\.\d{1,6})?)?"
    if not re.fullmatch(shape, text, re.ASCII):
        return None
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def title(value: object) -> str | None:
    """The title of an order, unless it may name a person or holds contact data or a PESEL."""
    text = clean(value)
    if not text:
        return None
    plain = squash(text)
    if "@" in plain or _PHONE.search(_CASE_NUMBER.sub(" ", plain)) or has_pesel(plain):
        return None
    if title_names_person(plain):
        return None
    return text


def amount(value: object) -> Decimal | None:
    """A finite, non-negative amount."""
    try:
        number = Decimal(str(value)[:30])
    except InvalidOperation:
        return None
    return number if number.is_finite() and 0 <= number < Decimal("1e14") else None


def offers(value: object) -> int | None:
    """A number of offers."""
    text = str(value) if isinstance(value, int | str) else ""
    return int(text) if re.fullmatch(r"\d{1,4}", text, re.ASCII) else None


def lot_number(value: object) -> int | None:
    """A lot number, also in the ``LOT-0001`` spelling."""
    text = str(value) if isinstance(value, int | str) else ""
    match = re.fullmatch(r"(?:LOT-)?(\d{1,5})", text, re.ASCII)
    return int(match[1]) if match else None


def locality(value: object) -> str | None:
    """A seat locality: letters only, so a street address with a number cannot pass."""
    text = clean(value)
    if not text or len(text) > 60 or _STREET.search(fold(text)):
        return None
    return text if re.fullmatch(r"[^\W\d_]+(?:(?:[ -]|\. )[^\W\d_]+)*", text) else None


def voivodeship(value: object) -> str | None:
    """One of the sixteen voivodeships, in its standard spelling."""
    text = clean(value)
    return _VOIVODESHIPS.get(fold(text).removeprefix("wojewodztwo ")) if text else None


def voivodeships(value: object) -> list[str]:
    """The distinct voivodeships of a list of names."""
    names = value[:100] if isinstance(value, list) else []
    return list(dict.fromkeys(filter(None, map(voivodeship, names))))


# Register spellings that prove a legal entity. A professional partnership is left out on purpose.
LEGAL_ENTITY_FORMS = frozenset(
    {
        "SPÓŁKA Z OGRANICZONĄ ODPOWIEDZIALNOŚCIĄ",
        "SPÓŁKA AKCYJNA",
        "PROSTA SPÓŁKA AKCYJNA",
        "SPÓŁKA JAWNA",
        "SPÓŁKA KOMANDYTOWA",
        "SPÓŁKA KOMANDYTOWO-AKCYJNA",
        "SPÓŁKA EUROPEJSKA",
        "SPÓŁDZIELNIA",
        "SPÓŁDZIELNIA EUROPEJSKA",
        "PRZEDSIĘBIORSTWO PAŃSTWOWE",
        "INSTYTUT BADAWCZY",
        "TOWARZYSTWO UBEZPIECZEŃ WZAJEMNYCH",
        "FUNDACJA",
        "STOWARZYSZENIE",
    }
)


def legal_form(value: object) -> str | None:
    """A register legal form: capital words only."""
    text = clean(value)
    if not text or len(text) > 120 or text != text.upper():
        return None
    return text if re.fullmatch(r"[^\W\d_]+(?:(?:[ -]| - )[^\W\d_]+)*", text) else None


def count(value: object) -> int | None:
    """A small non-negative whole number."""
    return value if type(value) is int and 0 <= value < 10**9 else None


def cancellation_basis(value: object) -> str | None:
    """The article and point cited in a cancellation reason; the free text is discarded."""
    text = value[:5000] if isinstance(value, str) else ""
    match = _CITATION.search(" ".join(text.split()).casefold())
    if not match:
        return None
    return f"art. {match[1]} pkt {match[2]}" if match[2] else f"art. {match[1]}"


def flag(value: object) -> bool | None:
    """A yes or no that the parser already read."""
    return value if type(value) is bool else None


order_type = _matching(r"Delivery|Services|Works")
period_unit = _matching(r"days|weeks|months|years")
criterion_kind = _matching(
    r"price|cost|quality|social|environmental|innovation|service|organisation|other|unknown"
)
counter = _matching(
    r"listed_notices|fail_notice|result_notices|contract_notices(?:_dropped)?|lots|lots_(?:awarded|cancelled|unresolved)|awards"
    r"|section7_(?:blocks|parsed)|block_no_value|fail_contract_notice"
    r"|fail_result_(?:contractors|outcome|block|lot|notice)"
    r"|result_no_outcome|source_count_excess|change_notices|unread_deadline_change"
    r"|unknown_(?:basis|period|criterion)"
)
country = _matching(r"[A-Z]{2,3}")
currency = _matching(r"[A-Z]{3}")
cpv = _matching(r"\d{8}(?:-\d)?")
krs = _matching(r"\d{10}")
pkd = _matching(r"\d{2}\.\d{2}\.[A-Z]")
bzp_notice_number = _matching(r"\d{4}/BZP \d{8}(?:/\d{2})?")
ted_publication_number = _matching(r"\d{1,8}-\d{4}")
_UUID = r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"
_UUID_VERSION = rf"{_UUID}-\d{{2}}"


def _shaped(pattern: str) -> Validator:
    """No PESEL search: for fixed shapes whose digit groups pass its checksum by chance."""
    compiled = re.compile(pattern, re.ASCII)

    def check(value: object) -> str | None:
        text = clean(value)
        return text if text and compiled.fullmatch(text) else None

    return check


ted_notice_id = _shaped(_UUID_VERSION)
# Older forms name the earlier notice of the procedure instead.
ted_procedure_id = _shaped(rf"{_UUID}|\d{{4}}/S \d{{1,3}}-\d{{1,7}}")
ted_notice_reference = _shaped(rf"\d{{1,8}}-\d{{4}}|{_UUID_VERSION}")
ted_tender_id = _matching(r"TEN-\d{4}|ITEM-\d{1,4}")
contract_notice_type = _matching(r"ContractNotice")
procedure_type = _matching(r"[A-Za-z0-9][A-Za-z0-9._-]{0,39}")
outcome = _matching(r"awarded|cancelled|unresolved")
lookup_outcome = _matching(r"empty|not_found|error")
company_status = _matching(r"active|suspended|restructuring|liquidation|bankrupt")
# Some regional programme codes carry Polish letters.
_listed_number = _matching(r"(?=[^ ]*\d)[A-Z0-9ŁŚ][A-Za-z0-9ŁŚ./_-]{5,59}")
# The dotted digit groups of a programme code pass the PESEL checksum by chance.
_programme_code = _shaped(r"[A-ZŁŚ]{4}(?:\.\d{2}){3}-[0-9A-Z]{2}-[0-9A-Z]{4}/\d{2}")


def contract_number(value: object) -> str | None:
    """A contract or decision number of a funded project."""
    return _programme_code(value) or _listed_number(value)


fund = _matching(r"EFRR|EFS|EFS\+|FS|FST|EFMR|EFMRA|BAR|FAMI|FBWP|IZGW")
row_counter = _matching(r"rows|rows_unreadable")


def programme(value: object) -> str | None:
    """An operational programme name, recognised by how it opens."""
    text = clean(value)
    if not text or len(text) > 150 or has_pesel(text) or "@" in text:
        return None
    opens = (
        r"(?:(?:wielkopolski )?(?:regionalny )?program|fundusz(?:e europejskie)?|interreg"
        r"|pomoc techniczna|pobrexitowa rezerwa|south baltic|the eni) "
    )
    return text if re.match(opens, fold(text)) else None
