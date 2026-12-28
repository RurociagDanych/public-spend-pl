"""Command line entry: fetch one source into landing files."""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Callable, Container, Iterable
from dataclasses import dataclass
from datetime import date
from functools import partial
from pathlib import Path

from public_spend import originals
from public_spend.bzp import collect as bzp
from public_spend.eu_funds import collect as eu_funds
from public_spend.fetch import Client, FetchError
from public_spend.krs.known import known_ids
from public_spend.landing import AlreadyRunning, Partition, land
from public_spend.privacy import Drop, Record, Source
from public_spend.tally import QualityError, check
from public_spend.ted import collect as ted

DATA_DIR_ENV = "PUBLIC_SPEND_DATA_DIR"


@dataclass(frozen=True)
class Job:
    """What one source fetches: its partitions, and the filtered items of each."""

    partitions: Callable[[], Iterable[Partition]]
    collect: Callable[..., Iterable[Record | Drop]]
    """Takes the client, the partition and the ``known_ids`` of registered companies."""
    skip: type[Exception] | tuple[type[Exception], ...] = ()
    """An error that leaves one partition for the next run without stopping this one."""
    notices: Callable[[Client, date], Iterable[dict]] | None = None
    """Fetches the original notices of a day, for a source whose originals can be kept."""


JOBS: dict[Source, Job] = {
    Source.BZP: Job(bzp.history_days, bzp.collect, bzp.Incomplete, bzp.day_notices),
    Source.EU_FUNDS: Job(eu_funds.newest_files, eu_funds.collect),
    Source.TED: Job(ted.history_days, ted.collect, ted.Incomplete, ted.day_notices),
}


def _errors(skip: type[Exception] | tuple[type[Exception], ...]) -> tuple[type[Exception], ...]:
    return skip if isinstance(skip, tuple) else (skip,)


def skipped_errors(job: Job) -> tuple[type[Exception], ...]:
    """What leaves one partition for the next run: failed requests, checks and the source's own."""
    return (*_errors(job.skip), QualityError, FetchError)


def fetching(
    source: Source,
    client: Client,
    data_dir: Path,
    known: Container[str],
    report: Callable[[str], None],
) -> Callable[[Partition], Iterable[Record | Drop]]:
    """What every fetching command gives ``land`` as ``collect``, so all keep originals alike."""
    job = JOBS[source]
    collect = partial(job.collect, client, known_ids=known)
    if job.notices and originals.wanted():
        keep = partial(originals.fetch_and_keep, data_dir, source, job.notices, report)
        return partial(collect, notices=keep)
    return collect


def main(argv: list[str] | None = None) -> int:
    """Run one source and return the exit status."""
    parser = argparse.ArgumentParser(prog="public_spend")
    parser.add_argument("source", type=Source, choices=list(Source))
    parser.add_argument("--replace", action="store_true", help="fetch finished partitions again")
    parser.add_argument("--last", type=int, help="only the newest N partitions")
    args = parser.parse_args(argv)
    if args.last is not None and args.last < 1:
        parser.error("--last needs a positive number")
    data_dir = os.environ.get(DATA_DIR_ENV)
    job = JOBS.get(args.source)
    if not data_dir or not job:
        problem = f"set {DATA_DIR_ENV}" if not data_dir else f"{args.source}: no collector yet"
        print(problem, file=sys.stderr)
        return 2
    client = Client(args.source)
    report = partial(print, flush=True)
    try:
        partitions = list(job.partitions())
        known = known_ids(Path(data_dir))
        skipped = land(
            Path(data_dir),
            args.source,
            partitions[-args.last :] if args.last else partitions,
            fetching(args.source, client, Path(data_dir), known, report),
            replace=args.replace,
            report=report,
            skip=skipped_errors(job),
            check=partial(check, args.source),
        )
    except (AlreadyRunning, FetchError) as error:
        print(error, file=sys.stderr)
        return 1
    except Exception as error:
        # A parser error message or traceback can quote a response.
        print(f"{args.source}: failed with {type(error).__name__}", file=sys.stderr)
        return 1
    return 1 if skipped else 0


if __name__ == "__main__":
    raise SystemExit(main())
