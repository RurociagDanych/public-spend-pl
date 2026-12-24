"""The sample report, computed from the landing files of the sample alone."""

from __future__ import annotations

import gzip
import json
import re
from collections import Counter
from datetime import date
from pathlib import Path

from public_spend.krs.collect import FULL_RANGE, sample_batches
from public_spend.landing import partition_path
from public_spend.privacy import Source
from public_spend.privacy.identifiers import has_pesel
from public_spend.privacy.records import ALLOWED

_CONTACT = re.compile(r"@|www\.|https?:|\bAE:PL-|(?<!\w)ul\.", re.IGNORECASE)


def _share(part: int, whole: int) -> str:
    return f"{part} ({part / whole:.1%})" if whole else f"{part}"


def _table(title: str, counts: Counter) -> list[str]:
    return [title, *(f"  {name}: {count}" for name, count in counts.most_common())]


def sample_report(data_dir: Path) -> tuple[str, bool]:
    """Return the report and whether the field and personal-data scan of the files passed.

    Only finished partitions count, so the report of a running sample is partial.
    """
    batches = sample_batches(date.min)
    paths = [partition_path(data_dir, Source.KRS, partition) for partition, _ in batches]
    finished = [
        (path, numbers) for path, (_, numbers) in zip(paths, batches, strict=True) if path.exists()
    ]
    total = Counter()
    lookups, drops, forms, statuses = Counter(), Counter(), Counter(), Counter()
    for path, numbers in finished:
        total["numbers"] += len(numbers)
        total["bytes"] += path.stat().st_size
        with gzip.open(path, "rt", encoding="utf-8") as text:
            for row in map(json.loads, text):
                if row["kind"] == "drops":
                    drops[row["reason"]] += row["count"]
                    continue
                if row["kind"] == "meta":
                    continue
                kind, fields = row["kind"], row["fields"]
                total["rows"] += 1
                if set(fields) != ALLOWED.get((Source.KRS, kind)):
                    total["outside"] += 1
                values = [value for value in fields.values() if isinstance(value, str)]
                if any(_CONTACT.search(value) or has_pesel(value) for value in values):
                    total["personal"] += 1
                if kind == "company":
                    total["companies"] += 1
                    total["nip"] += bool(fields.get("nip"))
                    total["regon"] += bool(fields.get("regon"))
                    total["pkd"] += bool(fields.get("pkd_main"))
                    forms[fields.get("legal_form") or "unknown"] += 1
                    statuses[fields.get("status") or "unknown"] += 1
                elif kind == "lookup":
                    lookups[fields.get("outcome")] += 1
                else:
                    total["requests"] += fields.get("requests") or 0
                    total["seconds"] += fields.get("seconds") or 0
    numbers, companies = total["numbers"], total["companies"]
    lines = [f"KRS sample: {len(finished)} of {len(batches)} partitions, {numbers} numbers"]
    if not numbers:
        return "\n".join(lines), True
    found = companies + sum(drops.values())
    full = FULL_RANGE / numbers
    lines += [
        f"200 (extract): {_share(found, numbers)}",
        f"204 (empty): {_share(lookups['empty'], numbers)}",
        f"404 (not found): {_share(lookups['not_found'], numbers)}",
        f"error rate: {_share(lookups['error'], numbers)}",
        f"requests: {total['requests']}, retries: {total['requests'] - numbers}",
        f"hit rate (200): {found / numbers:.1%}",
        f"stored companies: {_share(companies, numbers)}",
        f"NIP coverage: {_share(total['nip'], companies)}",
        f"REGON coverage: {_share(total['regon'], companies)}",
        f"main PKD coverage: {_share(total['pkd'], companies)}",
        *_table("legal forms:", forms),
        *_table("status:", statuses),
        *_table("dropped by the privacy filter:", drops),
        f"bytes per stored row: {total['bytes'] / companies:.0f}" if companies else "no rows",
        f"full range of {FULL_RANGE} numbers, projected:",
        f"  time: {total['seconds'] * full / 86400:.1f} days",
        f"  disk: {total['bytes'] * full / 1e6:.0f} MB",
        f"  stored companies: {companies * full:.0f}",
        f"scan of {total['rows']} rows: {total['outside']} outside the field allowlist, "
        f"{total['personal']} with contact or personal data",
    ]
    return "\n".join(lines), not (total["outside"] or total["personal"])
