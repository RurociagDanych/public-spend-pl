"""Allowlist the nested parts of a BZP contract notice: CPV lists, lots and criteria."""

from __future__ import annotations

from collections.abc import Mapping

from public_spend.privacy import values


def _codes(value: object) -> list[object]:
    codes = value if isinstance(value, list | tuple) else []
    return [code for code in map(values.cpv, codes[:100]) if code]


def _period(value: object) -> dict[str, object] | None:
    if not isinstance(value, Mapping):
        return None
    return {
        "amount": values.amount(value.get("amount")),
        "unit": values.period_unit(value.get("unit")),
        "from": values.iso_date(value.get("from")),
        "to": values.iso_date(value.get("to")),
    }


def _lot(lot: Mapping) -> dict[str, object]:
    return {
        "lot_number": values.lot_number(lot.get("lot_number")),
        "cpv": values.cpv(lot.get("cpv")),
        "cpv_additional": _codes(lot.get("cpv_additional")),
        "value": values.amount(lot.get("value")),
        "currency": values.currency(lot.get("currency")),
        "options": values.flag(lot.get("options")),
        "period": _period(lot.get("period")),
        "criteria": [
            {
                "kind": values.criterion_kind(row.get("kind")),
                "weight": values.amount(row.get("weight")),
            }
            for row in list(lot.get("criteria") or [])[:100]
        ],
    }


def contract_parts(parsed: Mapping) -> dict[str, object]:
    """The additional CPV codes and the lots, with every value checked like a plain field."""
    return {
        "cpv_additional": _codes(parsed.get("cpv_additional")),
        "lots": [_lot(lot) for lot in list(parsed.get("lots") or [])[:1000]],
    }
