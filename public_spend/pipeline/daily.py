"""One daily run: each source on its own, then the build. A failed source stays stale.

Partitions, landing files and checks are those of the single source commands, and the backfill
goes through the same ones.
"""

from __future__ import annotations

import contextlib
import fcntl
import json
import time
from collections.abc import Callable, Container, Iterator
from datetime import UTC, date, datetime, timedelta
from functools import cache, partial
from pathlib import Path
from zoneinfo import ZoneInfo

from public_spend.__main__ import JOBS, skipped_errors
from public_spend.fetch import POLICIES, Client, FetchError
from public_spend.krs.api import Register, Throttled
from public_spend.krs.collect import UNSETTLED_DAYS, Collector, refresh_days
from public_spend.krs.known import known_ids
from public_spend.landing import AlreadyRunning, Partition, land, partition_path, source_lock
from public_spend.marts.build import build
from public_spend.pipeline import manifest
from public_spend.privacy import Source
from public_spend.tally import check, tally

SOURCES = (Source.KRS, Source.TED, Source.BZP, Source.EU_FUNDS)
# BZP notices of a day can still arrive later.
BZP_REFETCH_DAYS = 7
# A recent day listed as empty can be a wrong answer, so it is asked for again.
EMPTY_REFETCH_DAYS = 14
# How long to wait for the backfill to finish its partition of a source.
_BACKFILL_WAIT = 1800
# After a source refuses a request, no run sends it another one for this long.
REFUSED_PAUSE = 6 * 3600
_KRS_FIRST_DAYS = 7
RUN_LOCK = ".lock"
BACKFILL_LOCK = ".backfill.lock"


@contextlib.contextmanager
def process_lock(data_dir: Path, name: str, taken: str) -> Iterator[None]:
    """Hold the lock ``name`` of the pipeline, or raise ``AlreadyRunning`` with ``taken``."""
    directory = data_dir / "pipeline"
    directory.mkdir(parents=True, exist_ok=True)
    with open(directory / name, "wb") as handle:
        for attempt in range(3):
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                # ``locked`` of the other process holds it for an instant.
                if attempt == 2:
                    raise AlreadyRunning(taken) from None
                time.sleep(0.05)
        yield


def locked(data_dir: Path, name: str) -> bool:
    """True while a process holds the lock ``name``."""
    try:
        with open(data_dir / "pipeline" / name, "rb") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except FileNotFoundError:
        return False
    except BlockingIOError:
        return True
    return False


def _run_lock(data_dir: Path) -> contextlib.AbstractContextManager[None]:
    return process_lock(data_dir, RUN_LOCK, "pipeline: another daily run is active")


def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def paused(data_dir: Path, source: Source) -> bool:
    """True while ``source`` must not be asked after a refusal."""
    until = _read(data_dir / "pipeline" / "pauses.json").get(source.value, 0)
    if source == Source.KRS:
        # The pause of the full run holds for this run too. Its state is only read.
        until = max(until, _read(data_dir / "krs_run" / "state.json").get("not_before", 0))
    return time.time() < until


def pause(data_dir: Path, source: Source) -> None:
    """Keep every run from asking ``source`` for ``REFUSED_PAUSE``."""
    directory = data_dir / "pipeline"
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "pauses.json"
    with open(directory / ".pauses.lock", "wb") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        manifest.save(path, _read(path) | {source.value: time.time() + REFUSED_PAUSE})


def fetch_partitions(
    data_dir: Path,
    source: Source,
    partitions: list[Partition],
    client: Client,
    report: Callable[[str], None],
    known: Container[str],
) -> int:
    """Land ``partitions`` of TED, BZP or EU Funds, replacing files; return how many failed."""
    job = JOBS[source]
    return land(
        data_dir,
        source,
        partitions,
        lambda partition: job.collect(client, partition, known_ids=known),
        replace=True,
        report=report,
        skip=skipped_errors(job),
        check=partial(check, source),
    )


def _fetch_source(
    data_dir: Path,
    source: Source,
    planned: list[Partition],
    report: Callable[[str], None],
    sleep: Callable[[float], None],
    known: Callable[[], Container[str]],
) -> int:
    planned += JOBS[source].partitions()
    again = planned[-BZP_REFETCH_DAYS:] if source == Source.BZP else []
    if source in (Source.BZP, Source.TED):
        for partition in planned[-EMPTY_REFETCH_DAYS:]:
            path = partition_path(data_dir, source, partition)
            if path.exists() and tally(path, source).source == 0:
                again = [*again, partition]
    due = [p for p in planned if p in again or not partition_path(data_dir, source, p).exists()]
    if not due:
        return 0
    client = Client(source)
    ids = known()
    for waited in range(0, _BACKFILL_WAIT + 1, 10):
        try:
            if locked(data_dir, BACKFILL_LOCK):
                # The backfill may have just sent a request of its own.
                sleep(POLICIES[source].interval)
            return fetch_partitions(data_dir, source, due, client, report, ids)
        except AlreadyRunning:
            # The backfill releases the source after one partition; another command may not.
            if waited == _BACKFILL_WAIT or not locked(data_dir, BACKFILL_LOCK):
                raise
            sleep(10)


def _krs_first(data_dir: Path, today: date) -> date:
    """Where the bulletin refresh starts: it goes on from every earlier day, leaving no gap."""
    frozen = _read(data_dir / "krs_run" / "state.json").get("refresh_from")
    if frozen:
        return date.fromisoformat(frozen)
    landed = (data_dir / "landing" / "krs").glob("????-??-??.jsonl.gz")
    days = [date.fromisoformat(path.name[:10]) for path in landed]
    # Kept from the first run: an oldest day that failed then must not drop out of the refresh.
    path = data_dir / "pipeline" / "krs_first.json"
    saved = _read(path).get("day")
    days += [date.fromisoformat(saved)] if saved else []
    first = min(days, default=today - timedelta(days=_KRS_FIRST_DAYS))
    manifest.save(path, {"day": first.isoformat()})
    return first


def _fetch_krs(
    data_dir: Path,
    planned: list[Partition],
    report: Callable[[str], None],
    register: Register,
    sleep: Callable[[float], None],
) -> int:
    today = datetime.now(ZoneInfo("Europe/Warsaw")).date()
    first = _krs_first(data_dir, today)
    days = [first + timedelta(days=n) for n in range((today - first).days)]
    # A young day without a file only has no bulletin yet, so it is not planned.
    planned += [
        partition
        for partition in map(Partition.of_day, days)
        if (today - partition.day).days > UNSETTLED_DAYS
        or partition_path(data_dir, Source.KRS, partition).exists()
    ]
    # The lock of the full run: only its holder sends requests to KRS. Waiting one interval on
    # both sides keeps the rate when the lock changes hands.
    with source_lock(data_dir, Source.KRS):
        sleep(POLICIES[Source.KRS].interval)
        try:
            refresh_days(
                data_dir,
                Collector(register, today),
                first,
                today,
                today,
                report,
                check=partial(check, Source.KRS),
            )
        finally:
            sleep(POLICIES[Source.KRS].interval)
    planned += [
        p
        for p in map(Partition.of_day, days[-UNSETTLED_DAYS:])
        if p not in planned and partition_path(data_dir, Source.KRS, p).exists()
    ]
    return 0


def _run_source(
    data_dir: Path,
    source: Source,
    report: Callable[[str], None],
    register: Register,
    sleep: Callable[[float], None],
    known: Callable[[], Container[str]],
) -> dict:
    planned: list[Partition] = []
    written: list[str] = []
    status, problem = "ok", None

    def progress(line: str) -> None:
        if line.endswith(": written"):
            written.append(line.split()[1].rstrip(":"))
        if not line.endswith("already finished"):
            report(line)

    try:
        if paused(data_dir, source):
            status, problem = "paused", "an earlier refusal asks for no requests yet"
        elif source == Source.KRS:
            _fetch_krs(data_dir, planned, progress, register, sleep)
        elif _fetch_source(data_dir, source, planned, progress, sleep, known):
            status, problem = "failed", "partitions failed, see missing and the log"
    except AlreadyRunning:
        status, problem = "deferred", "another run of this source holds its lock"
    except (FetchError, Throttled) as error:
        status, problem = "failed", str(error)
        if isinstance(error, Throttled) or error.status in (403, 429):
            pause(data_dir, source)
    except Exception as error:
        # A message can quote a response.
        status, problem = "failed", type(error).__name__
    # The window of TED and BZP is known without a request, also when the source was not asked.
    if not planned and source in (Source.TED, Source.BZP):
        planned = list(JOBS[source].partitions())
    landed, missing = [], []
    for partition in planned:
        path = partition_path(data_dir, source, partition)
        if path.exists():
            landed.append(path)
        else:
            missing.append(partition.name)
    try:
        counts = manifest.totals(manifest.partition_entry(data_dir, source, p) for p in landed)
    except Exception as error:
        counts = manifest.totals([])
        status, problem = "failed", f"a landing file cannot be counted: {type(error).__name__}"
    if counts["unreconciled"]:
        status, problem = "failed", "counts do not reconcile"
    elif missing and status == "ok":
        status, problem = "failed", "partitions are missing"
    return {
        "status": status,
        "problem": problem,
        "written": written,
        "missing": missing,
        "counts": counts,
    }


_COUNTS = ("source", "parsed", "kept", "masked", "errors")


def _summary(source: Source, result: dict) -> str:
    counts = result["counts"]
    numbers = ", ".join(f"{key} {counts[key]}" for key in _COUNTS)
    return (
        f"pipeline {source.value}: {result['status']}"
        + (f" ({result['problem']})" if result["problem"] else "")
        + f"; {numbers}, dropped {sum(counts['dropped'].values())}, "
        f"written {len(result['written'])}, missing {len(result['missing'])}, "
        f"unverified {len(counts['unverified'])}"
    )


def daily(
    data_dir: Path,
    report: Callable[[str], None],
    register: Register | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> bool:
    """Fetch every source, build and publish; False when a source or the build failed.

    Raises ``AlreadyRunning`` when another daily run is active. A deferred source is one that
    another run is fetching; it is not a failure.
    """
    with _run_lock(data_dir):
        started = datetime.now(UTC)
        path = data_dir / "pipeline" / "runs" / f"{started:%Y%m%dT%H%M%S%fZ}.json"
        run = {"started_at": manifest.now(), "status": "running", "sources": {}, "build": None}
        manifest.save(path, run)
        register = register or Register()
        # Read once, when first needed: KRS comes first, so today's companies are in.
        known = cache(partial(known_ids, data_dir))
        for source in SOURCES:
            result = _run_source(data_dir, source, report, register, sleep, known)
            run["sources"][source.value] = result
            manifest.save(path, run)
            report(_summary(source, result))
        try:
            built = build(data_dir, quiet=True)
        except Exception as error:
            report(f"pipeline build: {type(error).__name__}")
            built = False
        good = built and all(s["status"] in ("ok", "deferred") for s in run["sources"].values())
        run |= {"build": "published" if built else "failed", "finished_at": manifest.now()}
        run["status"] = "ok" if good else "failed"
        manifest.save(path, run)
        report(f"pipeline build: {run['build']}; run {run['status']}")
        return good
