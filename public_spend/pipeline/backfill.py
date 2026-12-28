"""Load a range of TED and BZP days through the partitions and checks of the daily run.

Days are fetched into ``backfill/landing`` of the data directory and moved among the published
landing files one month at a time, after the checks of the month. A day is done when its file is
in either place, so a killed run goes on where it stopped. The source lock is held for one day
only, and the run waits while a daily run is active.

``pipeline/failed/<source>/<day>.json`` says why a day was not written and
``pipeline/backfill/<source>/<month>.json`` how its month was judged.
"""

from __future__ import annotations

import json
import os
import time
from collections.abc import Callable, Container, Iterator, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from functools import partial
from itertools import groupby
from pathlib import Path

from public_spend.__main__ import JOBS, fetching, skipped_errors
from public_spend.bzp import collect as bzp
from public_spend.fetch import POLICIES, USER_AGENT, Client, FetchError, SourceStopped
from public_spend.krs.known import known_ids
from public_spend.landing import (
    MAX_FAILED_REQUESTS,
    AlreadyRunning,
    Partition,
    land,
    partition_path,
    source_lock,
)
from public_spend.pipeline import manifest, quality
from public_spend.pipeline.daily import (
    BACKFILL_LOCK,
    BZP_REFETCH_DAYS,
    RUN_LOCK,
    locked,
    pause,
    paused,
    process_lock,
)
from public_spend.privacy import Source
from public_spend.tally import check
from public_spend.ted import collect as ted

SOURCES = (Source.TED, Source.BZP)
FIRST_DAY = date(2021, 1, 1)
_COUNT = {Source.TED: ted.count_notices, Source.BZP: bzp.count_notices}
_WAIT = 30


def last_finished_day() -> date:
    """Yesterday in UTC, which is over for both sources."""
    return datetime.now(UTC).date() - timedelta(days=1)


def _months(first: date, last: date) -> Iterator[list[Partition]]:
    days = (first + timedelta(days=n) for n in range((last - first).days + 1))
    for _, month in groupby(days, lambda day: (day.year, day.month)):
        yield [Partition.of_day(day) for day in month]


def _month_name(days: list[Partition]) -> str:
    return days[0].name[:7]


def _whole_month(month: str) -> list[Partition]:
    """Every finished day of ``month`` that a backfill may ask for."""
    first = date.fromisoformat(f"{month}-01")
    end = (first + timedelta(days=31)).replace(day=1) - timedelta(days=1)
    (days,) = _months(max(first, FIRST_DAY), min(end, last_finished_day()))
    return days


def _record(data_dir: Path, *parts: str) -> Path:
    return data_dir.joinpath("pipeline", *parts[:-1], f"{parts[-1]}.json")


def _saved(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


@dataclass
class _Run:
    """One source of one backfill."""

    data_dir: Path
    source: Source
    client: Client
    report: Callable[[str], None]
    sleep: Callable[[float], None]
    replace: bool
    known: Container[str]
    failures: int = 0

    @property
    def staging(self) -> Path:
        return self.data_dir / "backfill"

    def _locked_source(self, work: Callable[[], None]) -> None:
        """Run ``work`` as the only user of the source, after any daily run."""
        while True:
            while locked(self.data_dir, RUN_LOCK):
                self.sleep(_WAIT)
            try:
                with source_lock(self.data_dir, self.source):
                    # Whoever held the lock before may have just sent a request.
                    self.sleep(POLICIES[self.source].interval)
                    work()
                return
            except AlreadyRunning:
                self.sleep(_WAIT)

    def _month_record(self, month: str) -> Path:
        return _record(self.data_dir, "backfill", self.source.value, month)

    def _due(self, day: Partition) -> bool:
        if partition_path(self.staging, self.source, day).exists():
            # A kill keeps fetched days; only those of a held month can be asked for again.
            held = _saved(self._month_record(day.name[:7])).get("status") == "held"
            return self.replace and held
        return self.replace or not partition_path(self.data_dir, self.source, day).exists()

    def _failed(self, day: Partition, error: Exception) -> None:
        # The messages of the skipped errors hold no source data; any other one may.
        known = isinstance(error, skipped_errors(JOBS[self.source]))
        manifest.save(
            _record(self.data_dir, "failed", self.source.value, day.name),
            {
                "source_name": self.source.value,
                "partition": day.name,
                "status": "failed",
                "problem": str(error) if known else type(error).__name__,
                "parser_version": USER_AGENT,
                "recorded_at": manifest.now(),
            },
        )

    def _fetch_day(self, day: Partition) -> None:
        published = partition_path(self.data_dir, self.source, day)
        record = _record(self.data_dir, "failed", self.source.value, day.name)
        # Days known as broken must not add up to an outage, or no rerun gets past them.
        known = record.exists()

        def checked(new: Path, old: Path) -> None:
            check(self.source, new, old if old.exists() else published)

        try:
            written = not land(
                self.staging,
                self.source,
                [day],
                fetching(self.source, self.client, self.data_dir, self.known, self.report),
                replace=True,
                report=self.report,
                skip=skipped_errors(JOBS[self.source]),
                check=checked,
                failed=self._failed,
            )
        except SourceStopped as error:
            self._failed(day, error)
            raise
        except Exception as error:
            self._failed(day, error)
            self.report(f"{self.source} {day.name}: not written: {type(error).__name__}")
            written = False
        if written:
            record.unlink(missing_ok=True)
            self.failures = 0
        elif not known:
            self.failures += 1
        if self.failures >= MAX_FAILED_REQUESTS:
            raise SourceStopped(self.source, None, "stopped after failed days in a row")

    def _effective(self, day: Partition) -> Path | None:
        for directory in (self.staging, self.data_dir):
            path = partition_path(directory, self.source, day)
            if path.exists():
                return path
        return None

    def _before(self, days: list[Partition]) -> dict | None:
        """The counts of the last published month before this one with enough awards to compare.

        Not only the month just before: after a held month the next one would pass unchecked.
        """
        landing = self.data_dir / "landing" / self.source.value
        files = sorted(landing.glob("????-??-??.jsonl.gz"), reverse=True)
        earlier = [path for path in files if path.name[:7] < _month_name(days)]
        for _, month in groupby(earlier, lambda path: path.name[:7]):
            found = quality.month_stats(self.source, month)
            if found["awards"] >= quality.MIN_REFERENCE:
                return found
        return None

    def _judge(self, month_days: str, accept: bool) -> None:
        """Check and publish the month ``month_days`` (``YYYY-MM``) over all its finished days.

        Also after a run over part of it: the record describes the month, not the request.
        """
        days = _whole_month(month_days)
        staged = [d for d in days if partition_path(self.staging, self.source, d).exists()]
        if not staged:
            return
        files = [path for path in map(self._effective, days) if path]
        found = quality.month_stats(self.source, files)
        total = None
        # The newest days of BZP can still grow, so their counts are not compared.
        settled = (last_finished_day() - days[-1].day).days >= BZP_REFETCH_DAYS
        if len(files) == len(days) and (self.source == Source.TED or settled):
            total = _COUNT[self.source](self.client, days[0].day, days[-1].day)
        failed = quality.problems(found, self._before(days), total)
        month = _month_name(days)
        status = "held" if failed and not accept else "published"
        manifest.save(
            self._month_record(month),
            {
                "source_name": self.source.value,
                "month": month,
                "status": status,
                "problems": failed,
                "source_total": total,
                "missing_days": len(days) - len(files),
                **found,
                "parser_version": USER_AGENT,
                "recorded_at": manifest.now(),
            },
        )
        if status == "held":
            self.report(f"{self.source} {month}: held, not published: {'; '.join(failed)}")
            return
        for day in staged:
            new = partition_path(self.staging, self.source, day)
            path = partition_path(self.data_dir, self.source, day)
            path.parent.mkdir(parents=True, exist_ok=True)
            if path.exists() and path.stat().st_mtime_ns > new.stat().st_mtime_ns:
                # The daily run landed the day after it was fetched here.
                new.unlink()
            else:
                os.replace(new, path)
            manifest.partition_entry(self.data_dir, self.source, path)
        self.report(f"{self.source} {month}: {len(staged)} days published")

    def month(self, days: list[Partition], accept: bool) -> None:
        for day in days:
            if self._due(day):
                self._locked_source(partial(self._fetch_day, day))
        try:
            self._locked_source(partial(self._judge, _month_name(days), accept))
        except SourceStopped:
            raise
        except Exception as error:
            # The days stay staged for the next run; the message can quote a response.
            month = _month_name(days)
            self.report(f"{self.source} {month}: not checked: {type(error).__name__}")


def gaps(data_dir: Path, first: date, last: date, sources: Sequence[Source] = SOURCES) -> list[str]:
    """Every day of the range that is not published, with why; runs of one reason are joined."""
    lines = []
    for source in sources:
        found: list[tuple[str, str]] = []
        for days in _months(first, last):
            month = _saved(_record(data_dir, "backfill", source.value, _month_name(days)))
            for day in days:
                record = _record(data_dir, "failed", source.value, day.name)
                path = partition_path(data_dir, source, day)
                staged = partition_path(data_dir / "backfill", source, day).exists()
                published = path.exists()
                failed = _saved(record)
                # A file written since, by the daily run, settles the failure.
                if failed and published and path.stat().st_mtime_ns > record.stat().st_mtime_ns:
                    failed = {}
                if failed:
                    reason = failed["problem"] + (" (older file published)" if published else "")
                elif staged and month.get("status") == "held":
                    reason = f"month held: {'; '.join(month['problems'])}"
                elif staged:
                    reason = "fetched, month not checked yet"
                elif not published:
                    reason = "not fetched"
                else:
                    reason = ""
                found.append((day.name, reason))
        for reason, run in groupby(found, lambda item: item[1]):
            names = [name for name, _ in run]
            if reason:
                span = names[0] if len(names) == 1 else f"{names[0]}..{names[-1]}"
                lines.append(f"{source} {span} ({len(names)} days): {reason}")
    return lines


def _incomplete(
    data_dir: Path, source: Source, first: date, last: date, before: object
) -> list[str] | bool:
    """The range that still has days left out, or False.

    A run over part of an earlier incomplete range looks at both, so it cannot clear the alert
    for days it did not ask for. ``before`` is the saved flag; True is one without its range.
    """
    if isinstance(before, list):
        first = min(first, date.fromisoformat(before[0]))
        last = max(last, date.fromisoformat(before[1]))
    elif before:
        first, last = FIRST_DAY, max(last, last_finished_day())
    left = gaps(data_dir, first, last, (source,))
    # A held month is told by its own record.
    if all("): month held: " in line for line in left):
        return False
    return [first.isoformat(), last.isoformat()]


def backfill(
    data_dir: Path,
    first: date,
    last: date,
    report: Callable[[str], None],
    *,
    sources: Sequence[Source] = SOURCES,
    replace: bool = False,
    accept: Sequence[str] = (),
    sleep: Callable[[float], None] = time.sleep,
) -> bool:
    """Fetch and publish every day from ``first`` to ``last``; False when one is left out.

    ``accept`` names months (``YYYY-MM``) to publish although their month checks fail. Raises
    ``AlreadyRunning`` when another backfill is active.
    """
    with process_lock(data_dir, BACKFILL_LOCK, "pipeline: another backfill is active"):
        known = known_ids(data_dir)
        runs = [_Run(data_dir, s, Client(s), report, sleep, replace, known) for s in sources]
        for days in _months(first, last):
            for run in list(runs):
                try:
                    if paused(data_dir, run.source):
                        raise SourceStopped(run.source, None, "paused after an earlier refusal")
                    run.month(days, _month_name(days) in accept)
                except FetchError as error:
                    if error.status in (403, 429):
                        pause(data_dir, run.source)
                    report(f"{run.source}: left for a later run: {error}")
                    runs.remove(run)
                except Exception as error:
                    # The message can quote a response.
                    report(f"{run.source}: left for a later run: {type(error).__name__}")
                    runs.remove(run)
        left = gaps(data_dir, first, last, sources)
        for line in left:
            report(line)
        # For the alerts. A held month is told apart there, by its own record.
        record = _record(data_dir, "backfill_run")
        flags = _saved(record)
        for source in sources:
            before = flags.get(source.value)
            flags[source.value] = _incomplete(data_dir, source, first, last, before)
        manifest.save(record, flags)
        return not left
