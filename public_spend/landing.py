"""Landing files: filtered rows, one gzipped JSON-lines file per source and partition.

A partition is finished when its file exists, because the file appears by rename only after the
last row. A restarted run skips finished partitions and redoes the interrupted one.
``lot_outcome`` rows are internal: a loader must never publish or log them per row.
"""

from __future__ import annotations

import contextlib
import fcntl
import gzip
import io
import json
import os
import re
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import TextIO

from public_spend.fetch import USER_AGENT, FetchError, SourceStopped
from public_spend.privacy import FILTER_VERSION, Drop, DropCounter, Record, Source

# This many partitions in a row refused one by one mean the source, not the partition.
MAX_FAILED_REQUESTS = 5
_NAME = re.compile(
    r"\d{4}-\d{2}-\d{2}|\d{10}-\d{10}(-retry)?|\d{1,6}-\d{4}-\d{2}-\d{2}-\d{1,10}", re.ASCII
)


class AlreadyRunning(Exception):
    """Another run of the same source holds its lock."""


@dataclass(frozen=True)
class Partition:
    """A unit of work and of resume: one day, one range of register numbers, or one file.

    Ranges must be cut the same way on every run, or a resumed run repeats rows. A day or range
    that can still grow stays as first written until it is replaced.
    """

    name: str
    day: date
    """The day that drops are counted on: the data's day, or the retrieval day of a range."""

    def __post_init__(self) -> None:
        if not _NAME.fullmatch(self.name):
            raise ValueError("a partition is a day, a number range or a dataset file")

    @classmethod
    def of_day(cls, day: date) -> Partition:
        """The partition of one publication day."""
        return cls(day.isoformat(), day)

    @classmethod
    def of_numbers(cls, first: int, last: int, retrieved_on: date) -> Partition:
        """The partition of the numbers ``first`` to ``last``, both included."""
        return cls(f"{first:010d}-{last:010d}", retrieved_on)

    @classmethod
    def of_retry(cls, first: int, last: int, retrieved_on: date) -> Partition:
        """The partition of a second pass over numbers between ``first`` and ``last``."""
        return cls(f"{first:010d}-{last:010d}-retry", retrieved_on)

    @classmethod
    def of_resource(cls, dataset_id: int, resource_id: int, data_date: date) -> Partition:
        """The partition of one published file of a dataset."""
        return cls(f"{dataset_id}-{data_date.isoformat()}-{resource_id}", data_date)


def partition_path(data_dir: Path, source: Source, partition: Partition) -> Path:
    """Where the finished file of a partition is."""
    return data_dir / "landing" / Source(source).value / f"{partition.name}.jsonl.gz"


def originals_dir(data_dir: Path, source: Source) -> Path:
    """Where the original notices of ``source`` are, when the operator keeps them."""
    return data_dir / "originals" / Source(source).value


@contextlib.contextmanager
def source_lock(data_dir: Path, source: Source) -> Iterator[None]:
    """Hold the only run of ``source``. The kernel releases the lock when a process dies."""
    directory = data_dir / "landing" / Source(source).value
    directory.mkdir(parents=True, exist_ok=True)
    with open(directory / ".lock", "wb") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise AlreadyRunning(f"{source}: another run is active") from None
        # Only a killed run leaves these, and no other run of this source can be writing.
        for leftover in directory.glob(".*.tmp"):
            leftover.unlink()
        # Trouble with the originals never stops landing.
        with contextlib.suppress(OSError):
            for leftover in originals_dir(data_dir, source).glob(".*.tmp"):
                leftover.unlink()
        yield


@contextlib.contextmanager
def replacing(
    path: Path, check: Callable[[Path, Path], None] | None = None, *, private: bool = False
) -> Iterator[TextIO]:
    """Open a gzipped text file that takes the place of ``path`` only once it is complete.

    ``check`` gets the new file and the final path before the rename. An error, there or in the
    caller, keeps the old file. Only its owner can read a ``private`` file, whatever the umask.
    """
    temporary = path.with_name(f".{path.name}.tmp")
    try:
        with open(temporary, "wb") as raw:
            if private:
                os.fchmod(raw.fileno(), 0o600)
            with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as packed:
                with io.TextIOWrapper(packed, encoding="utf-8", newline="\n") as text:
                    yield text
            raw.flush()
            os.fsync(raw.fileno())
        if check:
            check(temporary, path)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
    directory = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


def write_partition(
    path: Path,
    source: Source,
    partition: Partition,
    items: Iterable[Record | Drop],
    check: Callable[[Path, Path], None] | None = None,
) -> None:
    """Write one partition file atomically. The caller holds the ``source_lock``.

    ``check`` gets the new file and the final path before the rename; raising keeps the old file.
    """
    drops = DropCounter()
    with replacing(path, check) as text:
        for item in items:
            # Exact types: nothing that only looks filtered is written.
            if type(item) not in (Record, Drop) or item.source != source:
                raise TypeError("only filter output of this source can be landed")
            if type(item) is Drop:
                drops.add(item, partition.day)
                continue
            row = {"kind": item.kind, "fields": dict(item.fields)}
            print(json.dumps(row, ensure_ascii=False, default=str), file=text)
        for (_, day, reason), count in sorted(drops.counts.items()):
            row = {"kind": "drops", "day": day, "reason": reason, "count": count}
            print(json.dumps(row, default=str), file=text)
        meta = {
            "kind": "meta",
            "filter_version": FILTER_VERSION,
            "parser_version": USER_AGENT,
        }
        print(json.dumps(meta), file=text)


def land(
    data_dir: Path,
    source: Source,
    partitions: Iterable[Partition],
    collect: Callable[[Partition], Iterable[Record | Drop]],
    *,
    replace: bool = False,
    report: Callable[[str], None] = lambda line: None,
    skip: type[Exception] | tuple[type[Exception], ...] = (),
    check: Callable[[Path, Path], None] | None = None,
    failed: Callable[[Partition, Exception], None] = lambda partition, error: None,
) -> int:
    """Write every unfinished partition, or every listed one when ``replace`` is set.

    Raises ``AlreadyRunning`` when the source is locked. A failure leaves finished partitions and
    nothing of the interrupted one. A ``skip`` error leaves its partition unwritten and goes on;
    the number of such partitions is returned and each is given to ``failed``. The messages of
    ``skip`` errors are reported, so they must hold no source data. A ``SourceStopped`` or
    ``MAX_FAILED_REQUESTS`` failed requests in a row are raised.
    """
    skipped = refused = 0
    with source_lock(data_dir, source):
        for partition in partitions:
            path = partition_path(data_dir, source, partition)
            if path.exists() and not replace:
                report(f"{source} {partition.name}: already finished")
                continue
            try:
                write_partition(path, source, partition, collect(partition), check)
            except SourceStopped:
                raise
            except skip as error:
                skipped += 1
                report(f"{source} {partition.name}: not written: {error}")
                failed(partition, error)
                refused = refused + 1 if isinstance(error, FetchError) else 0
                if refused == MAX_FAILED_REQUESTS:
                    raise
                continue
            refused = 0
            report(f"{source} {partition.name}: written")
    return skipped
