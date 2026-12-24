"""The resumable run over the whole number range, and its progress.

Order: the numbers of all bulletins, then every other number in blocks of ``BLOCK``, then one
second pass over the numbers that ended in error. Sample partitions are reused. The run holds the
KRS lock throughout and fetches the new daily bulletins itself, so one request per second is
shared. Its state is in ``<data>/krs_run``: the frozen number lists and the manifest, one line of
reconciled outcome counts per partition.
"""

from __future__ import annotations

import gzip
import json
import os
import shutil
import time
from collections import Counter
from collections.abc import Callable, Iterator
from datetime import date, timedelta
from pathlib import Path

from public_spend.fetch import FetchError, SourceStopped
from public_spend.krs.api import EARLIEST_BULLETIN, Register, Throttled
from public_spend.krs.collect import (
    BROKEN_IN_A_ROW,
    CHECK,
    FULL_RANGE,
    Collector,
    refresh_days,
    sample_batches,
)
from public_spend.landing import Partition, partition_path, source_lock, write_partition
from public_spend.privacy import Source

BLOCK = 100
MIN_FREE_GB = 5.0
# Pauses kept across restarts, so that no restart policy can hammer the service.
THROTTLED_PAUSE = 6 * 3600
UNAVAILABLE_PAUSE = 15 * 60
OUTCOMES = ("company", "dropped", "empty", "not_found", "error")


class DiskFull(Exception):
    """Free space is below the floor."""


class Paused(Exception):
    """An earlier stop asks for no requests yet."""

    def __init__(self, until: float, throttled: bool):
        super().__init__(f"krs: paused for another {(until - time.time()) / 60:.0f} minutes")
        self.throttled = throttled


def _read(path: Path, default: object = None) -> object:
    return json.loads(path.read_text()) if path.exists() else default


def _save(path: Path, value: object) -> None:
    temporary = path.with_name(f".{path.name}.tmp")
    with open(temporary, "w") as handle:
        json.dump(value, handle)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)


def _manifest(directory: Path) -> dict[str, dict]:
    path = directory / "manifest.jsonl"
    entries = {}
    for line in path.read_text().splitlines() if path.exists() else []:
        try:
            entry = json.loads(line)
        except ValueError:
            # A line cut off by a kill; its partition is counted again.
            continue
        entries[entry["name"]] = entry
    return entries


def _rows(path: Path) -> Iterator[dict]:
    with gzip.open(path, "rt", encoding="utf-8") as text:
        yield from map(json.loads, text)


def _count(path: Path, name: str, kind: str, numbers: list[str] | None) -> dict:
    """The manifest entry of a finished file, checked against the numbers asked for."""
    counts, errors = Counter(), []
    for row in _rows(path):
        if row["kind"] == "drops":
            counts["dropped"] += row["count"]
        elif row["kind"] == "company":
            counts["company"] += 1
        elif row["kind"] == "lookup":
            counts[row["fields"]["outcome"]] += 1
            if row["fields"]["outcome"] == "error":
                errors.append(row["fields"]["krs"])
        elif row["kind"] == "batch":
            counts["requests"] += row["fields"]["requests"]
            counts["seconds"] += row["fields"]["seconds"]
    total = sum(counts[outcome] for outcome in OUTCOMES)
    if numbers is not None and total != len(numbers):
        raise ValueError("outcome counts do not reconcile")
    entry = {"name": name, "kind": kind, "numbers": total, "errors": errors}
    entry |= {key: counts[key] for key in (*OUTCOMES, "requests", "seconds")}
    if kind == "retry":
        entry["resolved"] = sorted(set(numbers) - set(errors))
    return entry


class _Run:
    def __init__(self, data_dir: Path, register: Register, today, report, min_free_gb: float):
        self.data_dir, self.register, self.today, self.report = data_dir, register, today, report
        self.floor = min_free_gb * 1e9
        self.directory = data_dir / "krs_run"
        self.state = _read(self.directory / "state.json", {})
        self.entries = _manifest(self.directory)
        self.collector = Collector(register, today())
        self.checked_on = None

    def save_state(self) -> None:
        _save(self.directory / "state.json", self.state)

    def check_disk(self) -> None:
        if shutil.disk_usage(self.data_dir).free < self.floor:
            raise DiskFull("krs: stopped, free space is below the floor")

    def record(self, path: Path, name: str, kind: str, numbers: list[str] | None) -> None:
        entry = _count(path, name, kind, numbers)
        with open(self.directory / "manifest.jsonl", "a+b") as handle:
            if handle.tell():
                handle.seek(-1, os.SEEK_END)
                if handle.read(1) != b"\n":
                    handle.write(b"\n")
            handle.write(json.dumps(entry).encode() + b"\n")
            handle.flush()
            os.fsync(handle.fileno())
        self.entries[name] = entry

    def partition(self, partition: Partition, numbers: list[str], kind: str) -> None:
        """Fetch and record one partition unless that is done already."""
        path = partition_path(self.data_dir, Source.KRS, partition)
        if partition.name in self.entries and path.exists():
            return
        if not path.exists():
            self.refresh()
            self.check_disk()
            retrieved = self.today()
            self.collector.today = retrieved
            items = self.collector.collect(numbers)
            write_partition(path, Source.KRS, partition, items, CHECK)
            self.report(f"krs {partition.name}: written")
        self.record(path, partition.name, kind, numbers)

    def raise_upper(self, highest: int) -> None:
        if self.state["upper"] < highest <= 2 * FULL_RANGE:
            self.state["upper"] = highest
            self.save_state()

    def refresh(self) -> None:
        """Once a day, fetch the bulletins that are new and move the upper bound."""
        today = self.today()
        if today == self.checked_on:
            return
        self.check_disk()
        first = date.fromisoformat(self.state["refresh_from"])
        self.collector.today = today
        try:
            refresh_days(
                self.data_dir,
                self.collector,
                first,
                today,
                today,
                lambda line: None,
                self.raise_upper,
            )
        except SourceStopped:
            raise
        except FetchError as error:
            # Broken bulletins must not hold up the range; they are asked again tomorrow.
            self.report(str(error))
        self.checked_on = today
        day = first
        while day < today:
            partition = Partition.of_day(day)
            path = partition_path(self.data_dir, Source.KRS, partition)
            if path.exists() and partition.name not in self.entries:
                self.record(path, partition.name, "day", None)
            day += timedelta(days=1)

    def listed(self) -> list[int]:
        """The numbers of all bulletins before the first run, frozen once gathered.

        The reading is saved about once a month of days, so that a restart goes on from there.
        """
        path = self.directory / "listed.json"
        if path.exists():
            return _read(path)
        checkpoint = self.directory / "listing.json"
        saved = _read(checkpoint, {})
        day = date.fromisoformat(saved.get("next", EARLIEST_BULLETIN.isoformat()))
        found = set(saved.get("found", []))
        missing = [date.fromisoformat(text) for text in saved.get("missing", [])]
        broken = saved.get("broken", [])
        today, saved_at = self.today(), day
        while day < today:
            self.check_disk()
            try:
                numbers = self.collector.bulletin(day)
            except SourceStopped:
                raise
            except (FetchError, ValueError) as error:
                # Only the order suffers: the blocks cover every number. A ValueError can
                # quote the body.
                problem = error if isinstance(error, FetchError) else "not a list of numbers"
                self.report(f"krs {day}: {problem}")
                broken.append(day.isoformat())
                numbers = None
            if numbers is None:
                missing.append(day)
            else:
                found.update(map(int, numbers))
            if day.day == 1:
                self.report(f"krs: bulletins read up to {day}, {len(found)} numbers")
            day += timedelta(days=1)
            # Not inside a short row of broken days: it may be the start of an outage.
            if (day - saved_at).days >= 30 and self.collector.broken % BROKEN_IN_A_ROW == 0:
                _save(
                    checkpoint,
                    {
                        "next": day.isoformat(),
                        "found": sorted(found),
                        "missing": [each.isoformat() for each in missing],
                        "broken": broken,
                    },
                )
                saved_at = day
        numbers = sorted(number for number in found if 0 < number <= 2 * FULL_RANGE)
        late = [day for day in missing if today - day <= timedelta(days=3)]
        self.state["refresh_from"] = min([today, *late]).isoformat()
        self.state["upper"] = max([FULL_RANGE, *numbers[-1:]])
        self.state["broken_bulletins"] = broken
        self.save_state()
        _save(path, numbers)
        checkpoint.unlink(missing_ok=True)
        if broken:
            self.report(f"krs: {len(broken)} bulletin days not read: {', '.join(broken)}")
        return numbers

    def run(self) -> None:
        sampled = set()
        for partition, numbers in sample_batches(self.today()):
            path = partition_path(self.data_dir, Source.KRS, partition)
            if not path.exists():
                continue
            sampled.update(map(int, numbers))
            if partition.name not in self.entries:
                self.record(path, partition.name, "sample", numbers)
            if not self.collector.canary:
                companies = (r["fields"]["krs"] for r in _rows(path) if r["kind"] == "company")
                self.collector.canary = next(companies, None)
        self.report(f"krs: {len(sampled)} sampled numbers reused")
        listed = self.listed()
        self.refresh()
        first_pass = [number for number in listed if number not in sampled]
        for start in range(0, len(first_pass), BLOCK):
            batch = first_pass[start : start + BLOCK]
            partition = Partition.of_numbers(batch[0], batch[-1], self.today())
            self.partition(partition, [f"{n:010d}" for n in batch], "listed")
        skipped = sampled.union(listed)
        start = 1
        while start <= self.state["upper"]:
            end = start + BLOCK - 1
            batch = [f"{n:010d}" for n in range(start, end + 1) if n not in skipped]
            if batch:
                partition = Partition.of_numbers(start, end, self.today())
                self.partition(partition, batch, "block")
            start += BLOCK
        self.retry()

    def retry(self) -> None:
        """The second pass, over the error numbers as they were when the range was done."""
        path = self.directory / "retry.json"
        if not path.exists():
            _save(path, sorted({n for entry in self.entries.values() for n in entry["errors"]}))
        numbers = _read(path)
        for start in range(0, len(numbers), BLOCK):
            batch = numbers[start : start + BLOCK]
            partition = Partition.of_retry(int(batch[0]), int(batch[-1]), self.today())
            self.partition(partition, batch, "retry")


def run(
    data_dir: Path,
    register: Register,
    today: Callable[[], date],
    report: Callable[[str], None],
    min_free_gb: float = MIN_FREE_GB,
) -> None:
    """Run the whole range until it is done; a rerun resumes where this one stopped."""
    with source_lock(data_dir, Source.KRS):
        (data_dir / "krs_run").mkdir(exist_ok=True)
        full = _Run(data_dir, register, today, report, min_free_gb)
        until = full.state.get("not_before", 0)
        if time.time() < until:
            raise Paused(until, full.state["throttled"])
        try:
            full.run()
        except (Throttled, FetchError) as error:
            throttled = isinstance(error, Throttled)
            pause = THROTTLED_PAUSE if throttled else UNAVAILABLE_PAUSE
            full.state |= {"not_before": time.time() + pause, "throttled": throttled}
            full.save_state()
            raise
        report("krs: the range is done")


def status(data_dir: Path) -> str:
    """Progress, outcome totals, unresolved numbers and the time left. Reads files only."""
    directory = data_dir / "krs_run"
    entries = _manifest(directory)
    state = _read(directory / "state.json", {})
    pause = []
    if state.get("not_before", 0) > time.time():
        reason = "throttled or blocked" if state["throttled"] else "source unavailable"
        pause = [f"paused: {reason}, {(state['not_before'] - time.time()) / 60:.0f} minutes"]
    if "upper" not in state:
        return "\n".join(["KRS run: reading the bulletins or not started", *pause])
    main = [e for e in entries.values() if e["kind"] in ("sample", "listed", "block")]
    total = -(-state["upper"] // BLOCK) * BLOCK
    done = sum(e["numbers"] for e in main)
    recent = [e for e in main if e["kind"] != "sample"][-200:]
    fetched = sum(e["numbers"] for e in recent)
    pace = sum(e["seconds"] for e in recent) / fetched if fetched else 1.0
    errors = {n for e in entries.values() for n in e["errors"]}
    errors -= {n for e in entries.values() for n in e.get("resolved", [])}
    totals = ", ".join(f"{key} {sum(e[key] for e in main)}" for key in OUTCOMES)
    lines = [
        f"KRS run: {done} of {total} numbers ({done / total:.1%}), {len(entries)} partitions",
        f"first answers: {totals}",
        f"ETA of the first pass: {(total - done) * pace / 86400:.1f} days at {pace:.2f} s a number",
    ]
    manifest = directory / "manifest.jsonl"
    if manifest.exists():
        age = (time.time() - manifest.stat().st_mtime) / 60
        lines.append(f"last partition recorded {age:.0f} minutes ago")
    lines += pause
    if broken := state.get("broken_bulletins"):
        lines.append(f"bulletin days not read: {len(broken)}: {', '.join(broken)}")
    lines.append(f"numbers in error: {len(errors)}")
    lines += [f"  {number}" for number in sorted(errors)]
    return "\n".join(lines)
