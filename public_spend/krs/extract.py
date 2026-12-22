"""Read the kept fields of a current extract. No other section or field is returned."""

from __future__ import annotations

import json
from datetime import datetime


def _mapping(value: object) -> dict:
    return value if isinstance(value, dict) else {}


def _entries(value: object) -> list[dict]:
    """The objects of a value the API shows as one object or as a list of them."""
    return [item for item in (value if isinstance(value, list) else [value]) if item]


def _date(value: object) -> str | None:
    """Turn the API's ``DD.MM.YYYY`` into ISO form."""
    try:
        return datetime.strptime(value, "%d.%m.%Y").date().isoformat()
    except (TypeError, ValueError):
        return None


def _main_pkd(dzial3: object) -> str | None:
    subject = _mapping(_mapping(dzial3).get("przedmiotDzialalnosci"))
    codes = _entries(subject.get("przedmiotPrzewazajacejDzialalnosci"))
    if not codes:
        return None
    code = _mapping(codes[0])
    return ".".join(str(code.get(part)) for part in ("kodDzial", "kodKlasa", "kodPodklasa"))


def _status(dzial6: object, name: object) -> str:
    """Judge by which proceedings Dzial 6 and the name show; their content is not kept."""
    sections = _mapping(dzial6)
    keys = " ".join(key for key, value in sections.items() if value).lower()
    text = name.upper() if isinstance(name, str) else ""
    if "upadlos" in keys or "W UPADŁOŚCI" in text:
        return "bankrupt"
    if "likwidac" in keys or "rozwiazanie" in keys or "W LIKWIDACJI" in text:
        return "liquidation"
    if "restruktur" in keys or "W RESTRUKTURYZACJI" in text:
        return "restructuring"
    pauses = _entries(sections.get("zawieszenieWznowienie"))
    if pauses:
        last = _mapping(pauses[-1])
        if last.get("dataZawieszenia") and not last.get("dataWznowienia"):
            return "suspended"
    return "active"


def parse_extract(body: bytes, krs: str) -> dict[str, object]:
    """Return the filter input of the extract of ``krs``.

    Raises ``ValueError`` when the body is not the register P extract of that number. REGON is
    cut to nine digits, the number of the entity itself.
    """
    odpis = _mapping(_mapping(json.loads(body)).get("odpis"))
    header = _mapping(odpis.get("naglowekA"))
    if header.get("numerKRS") != krs or header.get("rejestr") != "RejP":
        raise ValueError("not the extract that was asked for")
    sections = _mapping(odpis.get("dane"))
    dzial1 = _mapping(sections.get("dzial1"))
    subject = _mapping(dzial1.get("danePodmiotu"))
    numbers = _mapping(subject.get("identyfikatory"))
    seat = _mapping(_mapping(dzial1.get("siedzibaIAdres")).get("siedziba"))
    regon = numbers.get("regon")
    return {
        "krs": krs,
        "nip": numbers.get("nip"),
        "regon": regon[:9] if isinstance(regon, str) else None,
        "name": subject.get("nazwa"),
        "legal_form": subject.get("formaPrawna"),
        "registered_on": _date(header.get("dataRejestracjiWKRS")),
        "country": seat.get("kraj"),
        "locality": seat.get("miejscowosc"),
        "voivodeship": seat.get("wojewodztwo"),
        "pkd_main": _main_pkd(sections.get("dzial3")),
        "status": _status(sections.get("dzial6"), subject.get("nazwa")),
        "last_entry_on": _date(header.get("dataOstatniegoWpisu")),
    }
