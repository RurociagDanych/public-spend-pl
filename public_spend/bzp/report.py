"""Counts over the landed BZP files: lots, failures and how results link to contract notices."""

from __future__ import annotations

import gzip
import json
import os
import sys
from collections import Counter, defaultdict
from collections.abc import Collection, Iterable
from itertools import chain
from pathlib import Path

from public_spend.privacy import Source


def _key(number: str) -> str:
    """A notice number without its version."""
    return number[:17]


def link_counts(numbers: Iterable[str | None], fetched: Collection[str]) -> dict[str, int]:
    """How many contract notice numbers of results are among the fetched ones, and why not.

    Numbers rise through a year, so one outside the lowest and highest fetched is outside the
    fetched range. A missing one inside it was dropped, not parsed or on a day not landed.
    """
    fetched = {_key(number) for number in fetched}
    ordered = sorted((key[:4], key[-8:]) for key in fetched)
    counts: Counter[str] = Counter()
    for number in numbers:
        if not number:
            counts["no_number"] += 1
        elif _key(number) in fetched:
            counts["linked"] += 1
        elif ordered and ordered[0] <= (number[:4], _key(number)[-8:]) <= ordered[-1]:
            counts["not_collected"] += 1
        else:
            counts["outside_range"] += 1
    return dict(counts)


def main() -> int:
    """Print counts only; lot outcomes are never shown per row."""
    data_dir = os.environ.get("PUBLIC_SPEND_DATA_DIR")
    if not data_dir:
        print("set PUBLIC_SPEND_DATA_DIR", file=sys.stderr)
        return 2
    totals: Counter[str] = Counter()
    # Contract notice numbers of results, by the year of publication of the result.
    numbers: defaultdict[str, list[str | None]] = defaultdict(list)
    awarded: defaultdict[str, list[str | None]] = defaultdict(list)
    fetched: set[str] = set()
    for path in sorted((Path(data_dir) / "landing" / Source.BZP.value).glob("*.jsonl.gz")):
        totals["days"] += 1
        with gzip.open(path, "rt", encoding="utf-8") as file:
            for line in file:
                row = json.loads(line)
                fields = row.get("fields", {})
                if row["kind"] == "counter":
                    totals[fields["counter"]] += fields["count"]
                elif row["kind"] == "drops":
                    totals[f"dropped_{row['reason']}"] += row["count"]
                elif row["kind"] == "lot_outcome":
                    numbers[path.name[:4]].append(fields["contract_notice_number"])
                elif row["kind"] == "award":
                    awarded[path.name[:4]].append(fields["contract_notice_number"])
                elif row["kind"] == "contract_notice":
                    fetched.add(fields["notice_number"])
    for name, number in sorted(totals.items()):
        print(f"{name}: {number}")
    # Lot outcomes of every buyer first, then awards, whose buyer passed the privacy filter.
    for prefix, years in (("", numbers), ("award ", awarded)):
        links = link_counts(chain.from_iterable(years.values()), fetched)
        for name, number in sorted(links.items()):
            print(f"{prefix}{name}: {number}")
        _print_rate(prefix, links)
        for year, rows in sorted(years.items()):
            links = link_counts(rows, fetched)
            _print_rate(f"{year} {prefix}", links)
            print(f"{year} {prefix}no_number: {links.get('no_number', 0)} of {len(rows)}")
    return 0


def _print_rate(prefix: str, links: dict[str, int]) -> None:
    in_range = links.get("linked", 0) + links.get("not_collected", 0)
    if in_range:
        print(f"{prefix}link rate in range: {100 * links.get('linked', 0) / in_range:.1f}%")
