"""Buyers and winners of BZP notices as the mappings that the privacy filter reads."""

from __future__ import annotations

import re
from collections.abc import Mapping

from public_spend.privacy.identifiers import normalise_nip, normalise_regon

# The API codes a voivodeship as PL and its TERC number.
_VOIVODESHIPS = {
    f"PL{2 * number:02d}": name
    for number, name in enumerate(
        (
            "dolnośląskie kujawsko-pomorskie lubelskie lubuskie łódzkie małopolskie mazowieckie "
            "opolskie podkarpackie podlaskie pomorskie śląskie świętokrzyskie "
            "warmińsko-mazurskie wielkopolskie zachodniopomorskie"
        ).split(),
        1,
    )
}
_DIGITS = re.compile(r"\d(?:[ -]?\d)*")
_LABEL = re.compile(r"[^\W\d_]+")


def identifiers(raw: str) -> tuple[str | None, str | None]:
    """The NIP and REGON written in ``raw``, with their checksums.

    A number labelled KRS is ignored, and two different numbers of one kind give none.
    """
    text = re.sub(r"[\u2010-\u2015\u2212]", "-", raw)
    text = re.sub(r" ?- ?", "-", text)
    nips, regons = set(), set()
    for match in _DIGITS.finditer(text):
        labels = _LABEL.findall(text[: match.start()])
        if labels and labels[-1].casefold() == "krs":
            continue
        nips.add(normalise_nip(match[0]))
        regons.add(normalise_regon(match[0]))
    nips.discard(None)
    regons.discard(None)
    return (
        nips.pop() if len(nips) == 1 else None,
        regons.pop() if len(regons) == 1 else None,
    )


def party(name: object, raw_id: object, city: object, province: object, country: object) -> dict:
    """One party. ``identifiers`` is not stored: the filter searches it for a PESEL."""
    raw = raw_id if isinstance(raw_id, str) else ""
    nip, regon = identifiers(raw)
    return {
        "name": name,
        "nip": nip,
        "regon": regon,
        "locality": city,
        "voivodeship": _VOIVODESHIPS.get(province) if isinstance(province, str) else None,
        "country": country,
        "identifiers": raw,
    }


def buyer(notice: Mapping) -> dict:
    """The contracting authority of a notice. ``public_body`` is not stored: the filter reads it."""
    keys = ("Name", "NationalId", "City", "Province", "Country")
    kind = notice.get("clientType")
    # The classes 1.1.x are the authorities of the public finance sector.
    public = isinstance(kind, str) and kind.startswith("1.1.")
    return party(*(notice.get(f"organization{key}") for key in keys)) | {"public_body": public}
