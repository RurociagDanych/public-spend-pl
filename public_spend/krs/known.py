"""The NIP and REGON numbers of the registered companies among the landed KRS files."""

from __future__ import annotations

import gzip
import json
from pathlib import Path

from public_spend.privacy import Source
from public_spend.privacy.values import LEGAL_ENTITY_FORMS


def known_ids(data_dir: Path) -> set[str]:
    """Read the identifiers of companies from the KRS landing, file by file and row by row.

    Only a register form of a legal entity counts, so no person or sole trader can get in. A company
    struck off since is still not a person, so every landed version of it counts. Without a
    finished KRS file the set is empty: the filter then only knows less.
    """
    found: set[str] = set()
    for path in (data_dir / "landing" / Source.KRS.value).glob("*.jsonl.gz"):
        with gzip.open(path, "rt", encoding="utf-8") as text:
            for row in map(json.loads, text):
                if row["kind"] != "company":
                    continue
                fields = row["fields"]
                if fields["legal_form"] in LEGAL_ENTITY_FORMS:
                    # All zeros stands for "no number" and passes the checksum.
                    numbers = (fields["nip"], fields["regon"])
                    found.update(number for number in numbers if number and number.strip("0"))
    return found
