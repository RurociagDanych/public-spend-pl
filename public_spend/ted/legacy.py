"""Read the award notices published before eForms, in the ``TED_EXPORT`` schemas R2.0.8 and R2.0.9.

The standard forms F03, F06, F21, F22, F25 and T02 share one award block, defence awards
(form 18) have their own, and a design contest result (F13) awards no contract. Only the elements
named here are read, so contact points and free text never leave the XML.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from decimal import Decimal, InvalidOperation

from public_spend.ted.award import Award, UnknownFormat
from public_spend.ted.identifiers import polish_identifiers

_FORMS = frozenset({"F03_2014", "F06_2014", "F21_2014", "F22_2014", "F25_2014", "MOVE"})
_DEFENCE = "CONTRACT_AWARD_DEFENCE"
_NO_CONTRACT = "F13_2014"
# The codes of the public authorities and bodies, as ``PUBLIC_TYPES`` of eForms.
_PUBLIC_CODES = frozenset({"1", "3", "6", "N", "R"})
_DEFENCE_AUTHORITY = "CONTRACTING_AUTHORITY_INFORMATION_CONTRACT_AWARD_DEFENCE"
_DEFENCE_OBJECT = "OBJECT_CONTRACT_INFORMATION_CONTRACT_AWARD_NOTICE_DEFENCE"


def _local(element: ET.Element) -> str:
    return element.tag.rpartition("}")[2]


def _find(element: ET.Element, path: str) -> list[ET.Element]:
    return element.findall("/".join(f"{{*}}{step}" for step in path.split("/")))


def _first(element: ET.Element | None, path: str) -> ET.Element | None:
    found = _find(element, path) if element is not None else []
    return found[0] if found else None


def _text(element: ET.Element | None, path: str) -> str | None:
    found = _first(element, path)
    return found.text if found is not None else None


def _attribute(element: ET.Element | None, path: str, name: str) -> str | None:
    found = _first(element, path)
    return found.get(name) if found is not None else None


def _party(name: str | None, identifier: str | None, town: str | None, country: str | None) -> dict:
    # eForms writes POL where these forms write PL.
    country = "POL" if country == "PL" else country
    raw = [identifier or ""]
    nip, regon = polish_identifiers(raw, country)
    return {
        "name": name,
        "nip": nip,
        "regon": regon,
        "country": country,
        "locality": town,
        # Not stored: the filter searches every value of a party for a PESEL.
        "identifiers": raw,
    }


def _address(address: ET.Element | None) -> dict:
    return _party(
        _text(address, "OFFICIALNAME"),
        _text(address, "NATIONALID"),
        _text(address, "TOWN"),
        _attribute(address, "COUNTRY", "VALUE"),
    )


def _standard(form: ET.Element, notice: dict) -> list[Award]:
    body = _first(form, "CONTRACTING_BODY/ADDRESS_CONTRACTING_BODY")
    subject = _first(form, "OBJECT_CONTRACT")
    notice |= {
        "procedure_id": _text(form, "PROCEDURE/NOTICE_NUMBER_OJ"),
        "cpv": _attribute(subject, "CPV_MAIN/CPV_CODE", "CODE"),
        "framework": _first(form, "PROCEDURE/FRAMEWORK") is not None,
    }
    buyer = _address(body) if body is not None else None
    total = _first(subject, "VAL_TOTAL")
    if total is not None:
        notice |= {"notice_value": total.text, "notice_currency": total.get("CURRENCY")}
    # An undivided contract is lot 1, as in eForms.
    whole = "1" if _first(subject, "NO_LOT_DIVISION") is not None else None
    awards = []
    for number, block in enumerate(_find(form, "AWARD_CONTRACT"), 1):
        awarded = _first(block, "AWARDED_CONTRACT")
        if awarded is None:
            continue
        winners = [
            _address(_first(contractor, "ADDRESS_CONTRACTOR"))
            for contractor in _find(awarded, "CONTRACTORS/CONTRACTOR")
        ]
        if not winners:
            # A utility may publish only the date. The nameless winner makes the filter count a
            # drop; any other award without a contractor stays unreadable.
            date_only = [_local(child) for child in awarded] == ["DATE_CONCLUSION_CONTRACT"]
            if _local(form) != "F06_2014" or not date_only:
                raise ValueError("an awarded contract without a contractor")
            winners = [_address(None)]
        amount = _first(awarded, "VALUES/VAL_TOTAL")
        awards.append(
            Award(
                notice
                | {
                    "lot_number": _text(block, "LOT_NO") or whole,
                    "value": amount.text if amount is not None else None,
                    "currency": amount.get("CURRENCY") if amount is not None else None,
                    # These forms name no tender: the position keeps two contracts apart.
                    "tender_id": f"ITEM-{number}",
                    "tenderers": len(winners),
                    "concluded_on": _text(awarded, "DATE_CONCLUSION_CONTRACT"),
                },
                buyer,
                winners,
            )
        )
    return awards


def _defence_date(block: ET.Element) -> str | None:
    date = _first(block, "CONTRACT_AWARD_DATE")
    parts = [_text(date, part) for part in ("YEAR", "MONTH", "DAY")]
    if not all(parts):
        return None
    return f"{parts[0]}-{int(parts[1]):02d}-{int(parts[2]):02d}"


def _defence_value(final: ET.Element | None) -> str | None:
    """The final value without VAT, as every other form states it; None when that is unknown."""
    value = _attribute(final, "VALUE_COST", "FMTVAL")
    if value is None or _first(final, "INCLUDING_VAT") is None:
        return value
    rate = _text(final, "INCLUDING_VAT/VAT_PRCT") or ""
    try:
        net = Decimal(value) / (1 + Decimal(rate.strip().replace(",", ".")) / 100)
        return str(net.quantize(Decimal("0.01")))
    except (InvalidOperation, ZeroDivisionError):
        return None


def _defence(form: ET.Element, notice: dict) -> list[Award]:
    content = _first(form, "FD_CONTRACT_AWARD_DEFENCE")
    profile = _first(
        content,
        f"{_DEFENCE_AUTHORITY}/NAME_ADDRESSES_CONTACT_CONTRACT_AWARD/CA_CE_CONCESSIONAIRE_PROFILE",
    )
    buyer = None
    if profile is not None:
        buyer = _party(
            _text(profile, "ORGANISATION/OFFICIALNAME"),
            _text(profile, "ORGANISATION/NATIONALID"),
            _text(profile, "TOWN"),
            _attribute(profile, "COUNTRY", "VALUE"),
        )
    notice |= {
        "cpv": _attribute(
            content,
            f"{_DEFENCE_OBJECT}/DESCRIPTION_AWARD_NOTICE_INFORMATION_DEFENCE/CPV/CPV_MAIN/CPV_CODE",
            "CODE",
        ),
        "procedure_id": _text(
            content,
            "PROCEDURE_DEFINITION_CONTRACT_AWARD_NOTICE_DEFENCE/"
            "ADMINISTRATIVE_INFORMATION_CONTRACT_AWARD_DEFENCE/"
            "PREVIOUS_PUBLICATION_INFORMATION_NOTICE_F18/PREVIOUS_PUBLICATION_EXISTS_F18/"
            "CNT_NOTICE_INFORMATION_F18/NOTICE_NUMBER_OJ",
        ),
        "framework": False,
    }
    total = _first(
        content, f"{_DEFENCE_OBJECT}/TOTAL_FINAL_VALUE/COSTS_RANGE_AND_CURRENCY_WITH_VAT_RATE"
    )
    stated = _defence_value(total)
    if stated:
        notice |= {"notice_value": stated, "notice_currency": total.get("CURRENCY")}
    awards = []
    for number, block in enumerate(_find(content, "AWARD_OF_CONTRACT_DEFENCE"), 1):
        winners = []
        for operator in _find(block, "ECONOMIC_OPERATOR_NAME_ADDRESS"):
            data = _first(operator, "CONTACT_DATA_WITHOUT_RESPONSIBLE_NAME")
            winners.append(
                _party(
                    _text(data, "ORGANISATION/OFFICIALNAME"),
                    _text(data, "ORGANISATION/NATIONALID"),
                    _text(data, "TOWN"),
                    _attribute(data, "COUNTRY", "VALUE"),
                )
            )
        if not winners:
            continue
        # The final value only: the block also holds the estimate, and can hold a range.
        final = _first(block, "CONTRACT_VALUE_INFORMATION/COSTS_RANGE_AND_CURRENCY_WITH_VAT_RATE")
        value = _defence_value(final)
        awards.append(
            Award(
                notice
                | {
                    "lot_number": _text(block, "LOT_NUMBER"),
                    "value": value,
                    "currency": final.get("CURRENCY") if value else None,
                    "tender_id": f"ITEM-{number}",
                    "tenderers": len(winners),
                    "concluded_on": _defence_date(block),
                },
                buyer,
                winners,
            )
        )
    return awards


def parse_export(root: ET.Element) -> list[Award]:
    """The awards of one ``TED_EXPORT`` document. Raises ``UnknownFormat`` on another form."""
    sections = _find(root, "FORM_SECTION")
    forms = list(sections[0]) if sections else []
    if not forms:
        raise UnknownFormat("TED_EXPORT without a form")
    original = [form for form in forms if form.get("CATEGORY") == "ORIGINAL"]
    form = (original or forms)[0]
    kind = _local(form)
    if kind == _NO_CONTRACT:
        return []
    if kind not in _FORMS and kind != _DEFENCE:
        raise UnknownFormat(kind)
    published = _text(root, "CODED_DATA_SECTION/REF_OJS/DATE_PUB") or ""
    notice = {
        "publication_number": (root.get("DOC_ID") or "").lstrip("0"),
        "published_on": f"{published[:4]}-{published[4:6]}-{published[6:8]}",
        "notice_id": None,
        "changes_notice": None,
        "awarded_on": None,
    }
    code = _attribute(root, "CODED_DATA_SECTION/CODIF_DATA/AA_AUTHORITY_TYPE", "CODE")
    awards = _defence(form, notice) if kind == _DEFENCE else _standard(form, notice)
    for award in awards:
        if award.buyer is not None:
            award.buyer["public_body"] = code in _PUBLIC_CODES
    return awards
