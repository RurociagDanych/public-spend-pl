"""Read one eForms contract award notice into one award per winning tender.

Everything is joined by the identifiers inside the notice, never by position: a lot result names
its lot and settled contracts, a contract names its tenders, a tender its lot, its value and its
tendering party, and that party its organisations. Only the elements named here are read, so
contact points, beneficial owners and free text never leave the XML.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import dataclass

from public_spend.ted.identifiers import polish_identifiers

_ROOT = "{urn:oasis:names:specification:ubl:schema:xsd:ContractAwardNotice-2}ContractAwardNotice"
_WON = "selec-w"
# Buyer legal types that no natural person can have. Undertakings, subsidised entities and
# holders of special rights are left out.
_PUBLIC_TYPES = frozenset(
    {"cga", "ra", "la", "body-pl", "body-pl-cga", "body-pl-ra", "body-pl-la", "grp-p-aut"}
)


@dataclass(frozen=True)
class Award:
    """One winning tender of one lot: what its winners share, and the winners."""

    fields: dict[str, object]
    buyer: dict[str, object] | None
    winners: list[dict[str, object]]
    """One party per tenderer, the group leader first; more than one for a joint tender."""


def _find(element: ET.Element, path: str) -> list[ET.Element]:
    """Children along ``path``, whatever their XML namespace."""
    return element.findall("/".join(f"{{*}}{step}" for step in path.split("/")))


def _text(element: ET.Element | None, path: str) -> str | None:
    found = _find(element, path) if element is not None else []
    return found[0].text if found else None


def _by_id(element: ET.Element, path: str, key: str = "ID") -> dict[str, ET.Element]:
    return {_text(child, key): child for child in _find(element, path)}


def _date(element: ET.Element | None, path: str) -> str | None:
    """The date without the time zone that eForms appends to it."""
    text = _text(element, path)
    return text[:10] if text else None


def _leads(element: ET.Element) -> bool:
    return _text(element, "GroupLeadIndicator") == "true"


def _party(organisation: ET.Element) -> dict[str, object]:
    company = _find(organisation, "Company")[0]
    names = _find(company, "PartyName/Name")
    polish = [name for name in names if name.get("languageID") == "POL"]
    country = _text(company, "PostalAddress/Country/IdentificationCode")
    raw = [item.text or "" for item in _find(company, "PartyLegalEntity/CompanyID")]
    nip, regon = polish_identifiers(raw, country)
    return {
        "name": (polish or names)[0].text if names else None,
        "nip": nip,
        "regon": regon,
        "country": country,
        "locality": _text(company, "PostalAddress/CityName"),
        "natural_person": _text(organisation, "NaturalPersonIndicator") in ("true", "1"),
        # Not stored: the filter searches every value of a party for a PESEL.
        "identifiers": raw,
    }


def _public_bodies(root: ET.Element) -> set[str | None]:
    """The organisations that the notice classes as a public authority or body."""
    return {
        _text(party, "Party/PartyIdentification/ID")
        for party in _find(root, "ContractingParty")
        for code in _find(party, "ContractingPartyType/PartyTypeCode")
        if code.get("listName") == "buyer-legal-type" and code.text in _PUBLIC_TYPES
    }


def _framework(lot: ET.Element | None) -> bool:
    """True for a framework agreement: each of its winners can carry the same ceiling."""
    codes = lot.iter() if lot is not None else ()
    return any(
        code.tag.endswith("}ContractingSystemTypeCode")
        and code.get("listName") == "framework-agreement"
        and code.text != "none"
        for code in codes
    )


def _cpv(element: ET.Element | None) -> str | None:
    path = "ProcurementProject/MainCommodityClassification/ItemClassificationCode"
    return _text(element, path)


def parse_notice(body: bytes) -> list[Award]:
    """The awards of one notice; lots that nobody won give none.

    Raises on a document that is not a contract award notice or that names an identifier it
    does not define. The message may quote the notice, so callers must not show it.
    """
    root = ET.fromstring(body)
    if root.tag != _ROOT:
        raise ValueError("not a contract award notice")
    # Lots and award criteria carry extensions too; the notice's own is the one with the result.
    (extension,) = [
        e
        for e in root.iter()
        if e.tag.rpartition("}")[2] == "EformsExtension" and _find(e, "NoticeResult")
    ]
    (result,) = _find(extension, "NoticeResult")
    organisations = _by_id(
        extension, "Organizations/Organization", "Company/PartyIdentification/ID"
    )
    tenders = _by_id(result, "LotTender")
    contracts = _by_id(result, "SettledContract")
    parties = _by_id(result, "TenderingParty")
    lots = _by_id(root, "ProcurementProjectLot")
    buyers = [
        _text(party, "Party/PartyIdentification/ID") for party in _find(root, "ContractingParty")
    ]
    changed = [e for e in extension.iter() if e.tag.endswith("}ChangedNoticeIdentifier")]
    notice = {
        "publication_number": (_text(extension, "Publication/NoticePublicationID") or "").lstrip(
            "0"
        ),
        "published_on": _date(extension, "Publication/PublicationDate"),
        "notice_id": f"{_text(root, 'ID')}-{_text(root, 'VersionID')}",
        "changes_notice": changed[0].text if changed else None,
        "procedure_id": _text(root, "ContractFolderID"),
    }
    public = _public_bodies(root)
    # Some notices give one lot several results that name one contract, so tenders are gathered
    # over all results before any award is made.
    won: dict[tuple[str | None, str | None], dict[str | None, ET.Element]] = {}
    for lot_result in _find(result, "LotResult"):
        if _text(lot_result, "TenderResultCode") != _WON:
            continue
        lot = _text(lot_result, "TenderLot/ID")
        for reference in _find(lot_result, "SettledContract"):
            identifier = _text(reference, "ID")
            contract = contracts[identifier]
            for tender in _find(contract, "LotTender"):
                key = _text(tender, "ID")
                # A contract over several lots also names the tenders of the other lots.
                if _text(tenders[key], "TenderLot/ID") == lot:
                    won.setdefault((lot, key), {})[identifier] = contract
    awards = []
    for (lot, key), settled in won.items():
        signed = list(settled.values())
        tender = tenders[key]
        amounts = _find(tender, "LegalMonetaryTotal/PayableAmount")
        party = parties[_text(tender, "TenderingParty/ID")]
        listed = sorted(_find(party, "Tenderer"), key=lambda t: not _leads(t))
        # Some notices repeat one tenderer in a party, which is not a joint tender.
        tenderers = list(dict.fromkeys(_text(t, "ID") for t in listed))
        buyer = _buyer(buyers, signed, organisations)
        awards.append(
            Award(
                fields=notice
                | {
                    "lot_number": lot,
                    "cpv": _cpv(lots.get(lot)) or _cpv(root),
                    "value": amounts[0].text if amounts else None,
                    "currency": amounts[0].get("currencyID") if amounts else None,
                    "tender_id": key,
                    "framework": _framework(lots.get(lot)),
                    "tenderers": len(tenderers),
                    "awarded_on": min(
                        filter(None, (_date(c, "AwardDate") for c in signed)), default=None
                    ),
                    "concluded_on": min(
                        filter(None, (_date(c, "IssueDate") for c in signed)), default=None
                    ),
                },
                buyer=_party(organisations[buyer]) | {"public_body": buyer in public}
                if buyer
                else None,
                winners=[_party(organisations[t]) for t in tenderers],
            )
        )
    return awards


def _buyer(
    buyers: list[str | None],
    contracts: list[ET.Element],
    organisations: dict[str, ET.Element],
) -> str | None:
    """The buyer of a contract. Joint procurements list several.

    The one who signed, else the one marked as group leader, else the first one listed.
    """
    signed = {
        _text(signatory, "PartyIdentification/ID")
        for contract in contracts
        for signatory in _find(contract, "SignatoryParty")
    }
    listed = sorted(
        (buyer for buyer in buyers if buyer),
        key=lambda b: (b not in signed, not _leads(organisations[b])),
    )
    return listed[0] if listed else None
