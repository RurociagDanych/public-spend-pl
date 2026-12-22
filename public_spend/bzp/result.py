"""Read one result notice into its lots and winners.

Names and identifiers must agree between the ``contractors`` array of the API and section VII of
the HTML; lot, outcome, joint bid flag, contract date and value come from the HTML alone.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from public_spend.bzp.fields import cpv_codes, money, warsaw_date
from public_spend.bzp.page import Item, read_items
from public_spend.bzp.party import party


class Unreadable(Exception):
    """A notice that cannot be trusted. The reason is a fixed word, never notice text."""

    def __init__(self, reason: str, blocks: int = 0):
        super().__init__(reason)
        self.reason = reason
        self.blocks = blocks
        """The section VII blocks of the notice, which count as not parsed."""


@dataclass(frozen=True)
class Lot:
    """The result of one lot and, when it was awarded, its winners."""

    fields: dict[str, object]
    winners: list[dict]
    value: str | None
    currency: str | None
    concluded_on: str | None
    joint: bool | None


@dataclass(frozen=True)
class Result:
    """What one result notice says."""

    contract_notice_number: str | None
    published_on: str | None
    lots: list[Lot]


def _outcome(text: str) -> str | None:
    folded = text.casefold()
    if "zawarciem umowy" in folded:
        return "awarded"
    if "unieważnieni" in folded:
        return "cancelled"
    return "unresolved" if "nie rozstrzygnięt" in folded else None


def _values(items: list[Item], section: str, number: str) -> dict[int, str]:
    """The value of one label per lot; an undivided tender has lot 1."""
    found: dict[int, str] = {}
    for item in items:
        if item.section == section and item.number == number:
            found[item.section_lot or 1] = item.value
    return found


def _lot_cpv(items: list[Item]) -> dict[int, str]:
    """The main CPV per lot; section IV opens each lot of several with its number."""
    found: dict[int, str] = {}
    lot = 1
    for item in items:
        if item.section != "IV":
            continue
        if item.label.startswith("Część "):
            number = item.label.removeprefix("Część ")
            lot = int(number) if number.isdecimal() else 0
        codes = cpv_codes(item.value) if item.number == "4.5.3" else []
        if codes:
            found[lot] = codes[0]
    return found


def _winners(items: list[Item]) -> dict[int, list[dict[str, str]]]:
    """The winners of every section VII block: one dictionary per name, by label number."""
    blocks: dict[int, list[dict[str, str]]] = {}
    for item in items:
        if item.section != "VII":
            continue
        winners = blocks.setdefault(item.section_lot or 1, [])
        if item.number == "7.3.1":
            winners.append({})
        if winners and item.number:
            winners[-1][item.number] = item.value
        if winners and item.number == "7.3.1":
            # A joint bid names its leader in the heading and the other bidders below it.
            below = " ".join(" ".join(item.below).split())
            if below.startswith("Nazwy (firmy) pozostałych"):
                winners[-1]["others"] = below.partition(":")[2].strip()
    return blocks


def _text(value: object) -> str:
    return " ".join(value.split()) if isinstance(value, str) else ""


def _lots(items: list[Item], contractors: list) -> list[Lot]:
    stated = [item for item in items if item.section == "V" and item.number == "5.1"]
    numbers = [item.section_lot for item in stated]
    if not stated:
        raise Unreadable("outcome")
    if len(set(numbers)) != len(numbers) or (None in numbers and len(numbers) > 1):
        raise Unreadable("lot")
    outcomes = {item.section_lot or 1: _outcome(item.value) for item in stated}
    if None in outcomes.values():
        raise Unreadable("outcome")
    blocks = _winners(items)
    awarded = {lot for lot, outcome in outcomes.items() if outcome == "awarded"}
    if set(blocks) != awarded or not all(
        winners and all(winner["7.3.1"] for winner in winners) for winners in blocks.values()
    ):
        raise Unreadable("block")
    written = [
        (winner["7.3.1"], winner.get("7.3.2", ""))
        for winners in blocks.values()
        for winner in winners
    ]
    listed = [
        (_text(entry.get("contractorName")), _text(entry.get("contractorNationalId")))
        for entry in contractors
        if _text(entry.get("contractorName"))
    ]
    if written != listed:
        raise Unreadable("contractors")
    named = iter(entry for entry in contractors if _text(entry.get("contractorName")))
    cpv = _lot_cpv(items)
    offers = _values(items, "VI", "6.1")
    basis = _values(items, "V", "5.2")
    joint = _values(items, "VII", "7.1")
    signed = _values(items, "VIII", "8.1")
    values = _values(items, "VIII", "8.2")
    parties = {
        lot: [
            party(
                entry.get("contractorName"),
                entry.get("contractorNationalId"),
                entry.get("contractorCity"),
                entry.get("contractorProvince"),
                entry.get("contractorCountry"),
            )
            for _, entry in zip(winners, named, strict=False)
        ]
        # Without identifiers; a text naming several of them is dropped by the filter.
        + [party(w["others"], None, None, None, None) for w in winners if w.get("others")]
        for lot, winners in blocks.items()
    }
    lots = []
    for lot, outcome in outcomes.items():
        winners = parties.get(lot, [])
        flag = {"Tak": True, "Nie": False}.get(joint.get(lot))
        value, currency = money(values.get(lot, ""))
        lots.append(
            Lot(
                fields={
                    "lot_number": lot,
                    "cpv": cpv.get(lot),
                    "outcome": outcome,
                    "offers": offers.get(lot),
                    "cancellation_basis": basis.get(lot),
                },
                winners=winners,
                value=value,
                currency=currency,
                concluded_on=signed.get(lot),
                joint=True if len(winners) > 1 else flag,
            )
        )
    return lots


def parse_result(notice: Mapping) -> Result:
    """The lots of one notice of the API. Raises ``Unreadable``."""
    blocks = 0
    try:
        items = read_items(notice["htmlBody"])
        blocks = len(_winners(items))
        number = [item.value for item in items if item.number == "2.14"]
        return Result(
            contract_notice_number=number[0] if number else None,
            published_on=warsaw_date(notice.get("publicationDate")),
            lots=_lots(items, notice.get("contractors") or []),
        )
    except Unreadable as error:
        raise Unreadable(error.reason, blocks) from None
    except Exception:
        # The message of any other error could quote the notice.
        raise Unreadable("notice", blocks) from None
