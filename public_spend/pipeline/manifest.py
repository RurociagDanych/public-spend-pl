"""Run manifests: one entry per landing file and one document per run, written atomically."""

from __future__ import annotations

import json
import os
from collections import Counter
from collections.abc import Iterable
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

from public_spend.privacy import Source
from public_spend.tally import tally

_TOTALS = ("partitions", "source", "parsed", "kept", "masked", "errors")


def now() -> str:
    """The current time in UTC."""
    return datetime.now(UTC).isoformat(timespec="seconds")


def save(path: Path, value: object) -> None:
    """Replace ``path`` with ``value`` as JSON."""
    path.parent.mkdir(parents=True, exist_ok=True)
    # Daily run and backfill may write the same entry at once.
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with open(temporary, "w", encoding="utf-8") as handle:
        json.dump(value, handle, indent=1)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)


def partition_entry(
    data_dir: Path, source: Source, landed: Path, *, target: Path | None = None
) -> dict:
    """The manifest entry of a landing file, counted again only when the file has changed.

    When ``target`` is given, the entry is written there (for a build snapshot) and the live
    manifest cache is updated only if the live landing file still has the same modification time.
    """
    name = landed.name.removesuffix(".jsonl.gz")
    live_manifest = data_dir / "pipeline" / "manifest" / source.value / f"{name}.json"
    modified = landed.stat().st_mtime_ns
    if live_manifest.exists():
        entry = json.loads(live_manifest.read_text(encoding="utf-8"))
        # Entries from before masking or filter-version lineage are counted again.
        if (
            entry.get("file_modified_ns") == modified
            and "masked" in entry
            and "filter_version" in entry
        ):
            if target is not None:
                save(target / source.value / f"{name}.json", entry)
            return entry
    found = asdict(tally(landed, source))
    parser_version = found.pop("parser_version")
    entry = {"source_name": source.value, "partition": name, **found}
    entry |= {"status": "complete", "parser_version": parser_version}
    entry |= {"recorded_at": now(), "file_modified_ns": modified}
    if target is None:
        save(live_manifest, entry)
    else:
        save(target / source.value / f"{name}.json", entry)
        live_landed = data_dir / "landing" / source.value / landed.name
        try:
            same_live = live_landed.stat().st_mtime_ns == modified
        except FileNotFoundError:
            same_live = False
        if same_live:
            save(live_manifest, entry)
    return entry


def refresh(
    data_dir: Path, landing: Path | None = None, target: Path | None = None
) -> None:
    """Write the entry of every landing file that has none or has changed."""
    root = landing or (data_dir / "landing")
    for source in Source:
        if target is not None:
            (target / source.value).mkdir(parents=True, exist_ok=True)
        for landed in sorted((root / source.value).glob("*.jsonl.gz")):
            partition_entry(data_dir, source, landed, target=target)


def totals(entries: Iterable[dict]) -> dict:
    """Sums over partition entries; files without a source count are listed, not summed."""
    sums: Counter[str] = Counter()
    dropped: Counter[str] = Counter()
    unverified, unreconciled = [], []
    for entry in entries:
        sums["partitions"] += 1
        if entry["source"] is None:
            unverified.append(entry["partition"])
            continue
        if not entry["reconciles"]:
            unreconciled.append(entry["partition"])
        for key in ("source", "parsed", "kept", "masked", "errors"):
            sums[key] += entry[key]
        dropped.update(entry["dropped"])
    counts = {key: sums[key] for key in _TOTALS}
    counts["dropped"] = dict(sorted(dropped.items()))
    return counts | {"unverified": unverified, "unreconciled": unreconciled}
