"""Read the values that the notice types write the same way."""

from __future__ import annotations

import re
from datetime import datetime
from zoneinfo import ZoneInfo

from public_spend.bzp.page import Item

_WARSAW = ZoneInfo("Europe/Warsaw")
_CPV = re.compile(r"(?<!\d)\d{8}-\d(?!\d)")
_MONEY = re.compile(r"(\d+(?: \d{3})*(?:[.,]\d+)?)(?: ?([A-Z]{3}))?")
_SUBJECTS = {"umowy ramowej": True, "zamówienia publicznego": False}


def cpv_codes(text: str) -> list[str]:
    """The CPV codes in a text, in the order written and without their descriptions."""
    return _CPV.findall(text)


def money(text: str) -> tuple[str | None, str | None]:
    """The amount and currency of ``1234,50 PLN``; None for both when the text is not one."""
    match = _MONEY.fullmatch(" ".join(text.split()))
    if not match:
        return None, None
    return match[1].replace(" ", "").replace(",", "."), match[2]


def framework(items: list[Item]) -> bool | None:
    """Whether item 2.1 of section II names a framework agreement; None when it does not say."""
    stated = (item.value for item in items if item.section == "II" and item.number == "2.1")
    return _SUBJECTS.get(next(stated, "").rstrip(" .").casefold())


def warsaw_date(timestamp: object) -> str | None:
    """The calendar date in Poland of an API timestamp, or None when it is not one."""
    try:
        moment = datetime.fromisoformat(timestamp)
    except (TypeError, ValueError):
        return None
    if not moment.tzinfo:
        return moment.date().isoformat()
    return moment.astimezone(_WARSAW).date().isoformat()


def warsaw_time(timestamp: object) -> str | None:
    """The clock time in Poland of an API timestamp, or None when it states no UTC offset."""
    try:
        moment = datetime.fromisoformat(timestamp)
    except (TypeError, ValueError):
        return None
    if not moment.tzinfo:
        return None
    return moment.astimezone(_WARSAW).replace(tzinfo=None).isoformat()
