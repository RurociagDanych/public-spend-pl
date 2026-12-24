"""Counts of one landing file, their reconciliation and the checks a new file must pass.

``source`` is what the publisher listed: notices of TED and BZP, rows of an EU Funds list, numbers
of a KRS bulletin. ``kept``, ``masked`` and ``dropped`` count filtered rows, each row once; one
notice can give several. A masked row is stored without the name of at least one party.
"""

from __future__ import annotations

import gzip
import json
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from public_spend.privacy import MASKED, Reason, Source

# A few unreadable records are normal for a source; more than these mean a changed format.
MAX_ERRORS = 3
MAX_ERROR_SHARE = 0.05
# A refetch listing less than this share of the old source count is taken for a short answer.
MIN_REFETCH_SHARE = 0.5
MIN_REFETCH_COUNT = 10
_ROLES = ("buyer", "winner", "beneficiary")


class QualityError(Exception):
    """A new partition file failed a check, so the old state stays."""


@dataclass(frozen=True)
class Tally:
    """The counts of one file. ``source`` is None for a file written without that count."""

    source: int | None
    parsed: int
    kept: int
    masked: int
    dropped: dict[str, int]
    errors: int
    reconciles: bool
    filter_version: int | None = None
    parser_version: str | None = None


def tally(path: Path, source: Source) -> Tally:
    """Count one finished or temporary landing file."""
    counters: Counter[str] = Counter()
    dropped: Counter[str] = Counter()
    kept = masked = errors = 0
    listed: int | None = None
    filter_version: int | None = None
    parser_version: str | None = None
    with gzip.open(path, "rt", encoding="utf-8") as text:
        for row in map(json.loads, text):
            kind, fields = row["kind"], row.get("fields", {})
            if kind == "drops":
                dropped[row["reason"]] += row["count"]
            elif kind == "meta":
                filter_version = row.get("filter_version")
                parser_version = row.get("parser_version")
            elif kind == "counter":
                counters[fields["counter"]] += fields["count"]
            elif kind == "batch":
                if fields.get("numbers") is not None:
                    listed = (listed or 0) + fields["numbers"]
            elif kind == "lookup" and fields["outcome"] == "error":
                errors += 1
            elif any(fields.get(f"{role}_name") == MASKED for role in _ROLES):
                masked += 1
            else:
                kept += 1
    rows = kept + masked + dropped.total()
    if source in (Source.BZP, Source.TED):
        errors = sum(n for name, n in counters.items() if name.startswith("fail_"))
        listed = counters.get("listed_notices")
        # TED counts no parsed notices: its collector counts each one as listed or also unreadable.
        parsed = (
            counters["contract_notices"]
            + counters["contract_notices_dropped"]
            + counters["result_notices"]
            if source == Source.BZP
            else (listed or 0) - errors
        )
        reconciles = listed is None or listed == parsed + errors
    elif source == Source.EU_FUNDS:
        errors = counters["rows_unreadable"]
        listed = counters.get("rows")
        parsed = rows
        reconciles = listed is None or listed == rows + errors
    else:
        parsed = rows
        reconciles = listed is None or listed == rows + errors
    return Tally(
        listed,
        parsed,
        kept,
        masked,
        dict(sorted(dropped.items())),
        errors,
        reconciles,
        filter_version,
        parser_version,
    )


def _refuse_filter_errors(source: Source, found: Tally) -> None:
    if errors := found.dropped.get(Reason.FILTER_ERROR):
        raise QualityError(f"{source}: filter error on {errors} records")


def check_filter(source: Source, new: Path, old: Path) -> None:
    """Raise ``QualityError`` when the filter itself failed on a record of ``new``.

    For KRS number ranges, which keep unreadable answers for a second pass, so ``check`` is too
    strict. A finished range is not asked for again, so a fault counted as a drop would stay.
    """
    _refuse_filter_errors(source, tally(new, source))


def check(source: Source, new: Path, old: Path) -> None:
    """Raise ``QualityError`` unless ``new`` may take the place of ``old``, which may not exist."""
    found = tally(new, source)
    _refuse_filter_errors(source, found)
    if found.source is None or not found.reconciles:
        raise QualityError(f"{source}: counts do not reconcile")
    if source == Source.EU_FUNDS and not found.source:
        raise QualityError(f"{source}: the list has no rows")
    errors = found.errors
    if errors and (
        errors >= found.source or errors > max(MAX_ERRORS, MAX_ERROR_SHARE * found.source)
    ):
        raise QualityError(f"{source}: {errors} of {found.source} records unreadable")
    before = tally(old, source).source if old.exists() else None
    if (
        before is not None
        and before >= MIN_REFETCH_COUNT
        and found.source < MIN_REFETCH_SHARE * before
    ):
        raise QualityError(f"{source}: {found.source} records listed, {before} before")
