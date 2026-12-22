"""Find NIP and REGON numbers in the free-form company identifiers of eForms notices.

Publishers write a bare number, a labelled one (``NIP: 000-000-00-17``), a ``PL`` prefix or
several of these in one text. The source names no identifier scheme, so a number counts only
with a valid checksum.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

from public_spend.privacy.identifiers import normalise_nip, normalise_regon

_PARTS = re.compile(r"[,;/|]|(?=(?<![A-Za-z])(?:NIP|REGON|KRS))", re.IGNORECASE)
_LABEL = re.compile(r"^\W*(NIP|REGON|KRS)?[\W_]*(PL)?[\W_]*", re.IGNORECASE)
_SEPARATORS = re.compile(r"[\s.\-\u2010-\u2015]")


def polish_identifiers(texts: Iterable[str], country: str | None) -> tuple[str | None, str | None]:
    """The first NIP and the first REGON of a party, each or both None.

    A number without a label or ``PL`` prefix counts only for a party from Poland: a foreign
    registration number can pass a Polish checksum.
    """
    nip = regon = None
    for text in texts:
        for part in _PARTS.split(text[:200]):
            found = _LABEL.match(part)
            label, prefix = (found[1] or "").upper(), found[2]
            digits = _SEPARATORS.sub("", part[found.end() :])
            if label == "KRS" or not (label or prefix or country == "POL"):
                continue
            if label != "REGON":
                nip = nip or normalise_nip(digits)
            if label != "NIP" and not prefix:
                regon = regon or normalise_regon(digits)
    return nip, regon
