"""Read one contract notice into the listed fields; of its free text only the title leaves."""

from __future__ import annotations

import re
from collections.abc import Mapping

from public_spend.bzp.fields import cpv_codes, framework, money, warsaw_date, warsaw_time
from public_spend.bzp.page import Item, read_items
from public_spend.bzp.party import buyer

_KINDS = (
    ("inne", "other"),
    ("jakość", "quality"),
    ("aspekty społeczne", "social"),
    ("aspekty środowiskowe", "environmental"),
    ("aspekty innowacyjne", "innovation"),
    ("serwis", "service"),
    ("organizacja", "organisation"),
)
_UNITS = (("dni", "days"), ("dzień", "days"), ("tydz", "weeks"), ("tygod", "weeks"),
          ("miesi", "months"), ("lat", "years"), ("rok", "years"))
_DAY = r"\d{4}-\d{2}-\d{2}"
_DURATION = re.compile(r"(\d+(?:[.,]\d+)?) ([^\W\d_]+)")
_DATES = re.compile(rf"(?:od ({_DAY}) )?do ({_DAY})")


def _kind(stated: str, name: str, only_price: bool) -> str:
    """The kind of a criterion. The first one, price or cost, is often given by its name only."""
    for opening, kind in _KINDS:
        if stated.casefold().startswith(opening):
            return kind
    if not stated:
        for opening, kind in (("cena", "price"), ("koszt", "cost")):
            if name.casefold().startswith(opening):
                return kind
        if only_price:
            return "price"
    return "unknown"


def _period(text: str) -> dict[str, object]:
    period = {"amount": None, "unit": None, "from": None, "to": None}
    duration = _DURATION.fullmatch(text)
    if duration:
        unit = next((unit for stem, unit in _UNITS if duration[2].startswith(stem)), None)
        if unit:
            period |= {"amount": duration[1].replace(",", "."), "unit": unit}
    dates = _DATES.fullmatch(text)
    if dates:
        period |= {"from": dates[1], "to": dates[2]}
    return period


def _flag(text: str | None) -> bool | None:
    return {"Tak": True, "Nie": False}.get(text)


def _lot(number: int, items: list[Item]) -> dict[str, object]:
    values = {item.number: item.value for item in items if item.number}
    criteria: list[dict[str, str]] = []
    only_price = values.get("4.3.3") == "Wyłącznie kryterium ceny"
    for item in items:
        if item.label.startswith("Kryterium "):
            criteria.append({})
        if criteria and item.number:
            criteria[-1][item.number] = item.value
    main = cpv_codes(values.get("4.2.6", ""))
    amount, currency = money(values.get("4.2.5", ""))
    period = values.get("4.2.10")
    return {
        "lot_number": number,
        "cpv": main[0] if main else None,
        "cpv_additional": cpv_codes(values.get("4.2.7", "")),
        "value": amount,
        "currency": currency,
        "options": _flag(values.get("4.2.8")),
        "period": _period(period) if period else None,
        "criteria": [
            {
                "kind": _kind(row.get("4.3.4", ""), row.get("4.3.5", ""), only_price),
                "weight": row.get("4.3.6", "").replace(",", "."),
            }
            for row in criteria
        ],
    }


def parse_contract(notice: Mapping) -> dict[str, object]:
    """The fields of one notice of the API. Raises on a body without the subject of the order."""
    items = read_items(notice["htmlBody"])
    subject = [item for item in items if item.section == "IV"]
    if not subject:
        raise ValueError("no subject section")
    lots: dict[int, list[Item]] = {}
    number = 1
    for item in subject:
        if item.label.startswith("Część "):
            number = int(item.label.removeprefix("Część "))
            lots[number] = []
        elif number in lots:
            lots[number].append(item)
    values = {item.number: item.value for item in items if item.number}
    codes = cpv_codes(notice.get("cpvCode") or "")
    amount, currency = money(values.get("4.1.5") or values.get("4.1.6") or "")
    return {
        "notice_number": notice.get("noticeNumber"),
        "notice_type": notice.get("noticeType"),
        "title": notice.get("orderObject"),
        "published_on": warsaw_date(notice.get("publicationDate")),
        "cpv": codes[0] if codes else None,
        "cpv_additional": codes[1:],
        "order_type": notice.get("orderType"),
        "procedure_type": notice.get("tenderType"),
        "buyer_type": notice.get("clientType"),
        "buyer": buyer(notice),
        "lot_count": len(lots) or 1,
        "lots": [_lot(n, part) for n, part in lots.items()] or [_lot(1, subject)],
        "offer_deadline": warsaw_date(notice.get("submittingOffersDate")),
        "offer_deadline_at": warsaw_time(notice.get("submittingOffersDate")),
        "value": amount,
        "currency": currency,
        "deposit_required": _flag(values.get("6.4")),
        "performance_bond_required": _flag(values.get("6.5")),
        "variants_allowed": _flag(values.get("6.1")),
        "framework": framework(items),
    }
