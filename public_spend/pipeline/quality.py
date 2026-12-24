"""Checks over one month of partitions of TED or BZP, before the backfill publishes them."""

from __future__ import annotations

import gzip
import json
from collections import Counter
from collections.abc import Iterable
from pathlib import Path

from public_spend.privacy import FILTER_VERSION, Reason, Source
from public_spend.tally import tally

# Fields that a kept award practically always has, so more gaps mean a parser fault.
MAX_NULL_SHARE = 0.05
_NUMBER = {Source.TED: "publication_number", Source.BZP: "notice_number"}
_KEY_FIELDS = ("published_on", "buyer_name", "winner_name", "cpv")
# How far a share may move from the month before.
MAX_FILTER_DRIFT = 0.15
MAX_VALUE_DRIFT = 0.25
# Awards per listed notice, as a share of the earlier rate; less means that awards got lost.
MIN_AWARD_RATE = 0.2
# Fewer awards than this give shares too noisy to judge.
_MIN_AWARDS = 20
MIN_REFERENCE = 100


def month_stats(source: Source, files: Iterable[Path]) -> dict:
    """Counts over the landing files of one month."""
    sums: Counter[str] = Counter()
    nulls: Counter[str] = Counter()
    versions: set[int] = set()
    for path in files:
        found = tally(path, source)
        # A file from before the source count was kept cannot be reconciled.
        sums["uncounted_files"] += found.source is None
        sums["listed"] += found.source or 0
        sums["errors"] += found.errors
        sums["kept"] += found.kept
        sums["masked"] += found.masked
        sums["dropped"] += sum(found.dropped.values())
        if found.filter_version is not None:
            versions.add(found.filter_version)
        sums["older_filter_files"] += (
            found.filter_version is None or found.filter_version < FILTER_VERSION
        )
        # The filter drops an award or notice for a missing name only; before masking it dropped
        # persons for other reasons, and such a file has no comparable share.
        sums["premasking_files"] += bool(
            found.dropped.keys() - {Reason.MALFORMED.value, Reason.FILTER_ERROR.value}
        )
        with gzip.open(path, "rt", encoding="utf-8") as text:
            for row in map(json.loads, text):
                if row["kind"] != "award":
                    continue
                sums["awards"] += 1
                for name in (_NUMBER[source], *_KEY_FIELDS, "value"):
                    nulls[name] += row["fields"].get(name) is None
    keys = ("uncounted_files", "premasking_files", "older_filter_files", "listed", "errors")
    keys += ("kept", "masked", "dropped", "awards")
    awards = sums["awards"]
    filtered = sums["masked"] + sums["dropped"]
    rows = sums["kept"] + filtered
    return {key: sums[key] for key in keys} | {
        "filter_versions": sorted(versions),
        "filtered_share": filtered / rows if rows else 0.0,
        "null_share": {name: count / awards for name, count in sorted(nulls.items())},
    }


def problems(found: dict, before: dict | None, source_total: int | None) -> list[str]:
    """Why a month must not be published; empty when it may.

    ``before`` are the counts of the last month published before, ``source_total`` what the
    publisher counts for the same days, or None when a day is missing and the two cannot be
    compared.
    """
    failed = []
    comparable = source_total is not None and not found["uncounted_files"]
    if comparable and found["listed"] != source_total:
        failed.append(f"days list {found['listed']} notices, the source counts {source_total}")
    if found["listed"] >= MIN_REFERENCE:
        usual = 0.0
        if before and before["awards"] >= MIN_REFERENCE and not before["uncounted_files"]:
            usual = before["awards"] / before["listed"]
        if not found["awards"] or found["awards"] / found["listed"] < MIN_AWARD_RATE * usual:
            failed.append(f"only {found['awards']} awards in {found['listed']} notices")
    if found["awards"] < _MIN_AWARDS:
        return failed
    nulls = found["null_share"]
    for name, share in nulls.items():
        if name != "value" and share > MAX_NULL_SHARE:
            failed.append(f"{name} is empty in {share:.0%} of awards")
    if before is None or before["awards"] < MIN_REFERENCE:
        return failed
    share, earlier = found["filtered_share"], before["filtered_share"]
    found_versions = set(found.get("filter_versions") or ())
    before_versions = set(before.get("filter_versions") or ())
    version_changed = bool(found_versions and before_versions and found_versions != before_versions)
    same_rule = (
        not found["premasking_files"]
        and not before["premasking_files"]
        and not version_changed
    )
    if same_rule and abs(share - earlier) > MAX_FILTER_DRIFT:
        failed.append(f"masked or dropped share {share:.0%}, {earlier:.0%} before")
    empty, earlier = nulls["value"], before["null_share"]["value"]
    if empty - earlier > MAX_VALUE_DRIFT:
        failed.append(f"value is empty in {empty:.0%} of awards, {earlier:.0%} before")
    return failed
