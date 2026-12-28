"""Command line entry: ``python -m public_spend.pipeline <daily|backfill|gaps|rebuild|quality>``."""

from __future__ import annotations

import argparse
import os
import signal
import sys
from collections.abc import Callable
from datetime import date
from functools import partial
from pathlib import Path

import duckdb

from public_spend.__main__ import DATA_DIR_ENV
from public_spend.landing import AlreadyRunning
from public_spend.pipeline.alerts import alert
from public_spend.pipeline.backfill import FIRST_DAY, SOURCES, backfill, gaps, last_finished_day
from public_spend.pipeline.daily import daily
from public_spend.pipeline.rebuild import rebuild
from public_spend.pipeline.report import quality_report
from public_spend.privacy import Source


def _stop(*_: object) -> None:
    # Unwinding removes the partition being written; finished ones stay.
    raise SystemExit(143)


def _alerting(data_dir: Path, run: str, report: Callable[[str], None], work: Callable) -> int:
    """Run ``work`` and send the notice after it, also when it crashes."""
    try:
        done = work()
    except AlreadyRunning:
        raise
    except Exception as error:
        alert(data_dir, run, report, crash=error)
        raise
    alert(data_dir, run, report)
    return 0 if done else 1


def main(argv: list[str] | None = None) -> int:
    """Run and return 0, 1 for a failure or a gap, 2 for usage, 6 for an overlap."""
    parser = argparse.ArgumentParser(prog="public_spend.pipeline")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("daily")
    commands.add_parser("quality").add_argument("--source", type=Source, choices=list(Source))
    for name in ("backfill", "gaps", "rebuild"):
        command = commands.add_parser(name)
        command.add_argument("--from", dest="first", type=date.fromisoformat, default=FIRST_DAY)
        command.add_argument("--to", dest="last", type=date.fromisoformat)
        only = name == "rebuild"
        command.add_argument("--source", type=Source, choices=SOURCES, required=only)
        if name == "backfill":
            again = "fetch published days again"
            command.add_argument("--replace", action="store_true", help=again)
            command.add_argument(
                "--accept", action="append", default=[], metavar="YYYY-MM",
                help="publish a month although its checks fail",
            )
    args = parser.parse_args(argv)
    if args.command in ("backfill", "gaps", "rebuild"):
        newest = last_finished_day()
        args.last = args.last or newest
        if not FIRST_DAY <= args.first <= args.last <= newest:
            parser.error(f"give days from {FIRST_DAY} to {newest}, the first not after the last")
    data_dir = os.environ.get(DATA_DIR_ENV)
    if not data_dir:
        print(f"set {DATA_DIR_ENV}", file=sys.stderr)
        return 2
    signal.signal(signal.SIGTERM, _stop)
    report = partial(print, flush=True)
    data_dir = Path(data_dir)
    try:
        if args.command == "daily":
            return _alerting(data_dir, "daily", report, partial(daily, data_dir, report))
        if args.command == "quality":
            try:
                report(quality_report(data_dir, args.source))
            except duckdb.Error as error:
                print(f"no quality report: {type(error).__name__}, build first", file=sys.stderr)
                return 1
            return 0
        if args.command == "rebuild":
            return 0 if rebuild(data_dir, args.source, args.first, args.last, report) else 1
        sources = (args.source,) if args.source else SOURCES
        if args.command == "gaps":
            left = gaps(data_dir, args.first, args.last, sources)
            report("\n".join(left) if left else "no gaps")
            return 1 if left else 0
        work = partial(
            backfill, data_dir, args.first, args.last, report,
            sources=sources, replace=args.replace, accept=args.accept,
        )
        return _alerting(data_dir, "backfill", report, work)
    except AlreadyRunning as error:
        print(error, file=sys.stderr)
        return 6


if __name__ == "__main__":
    raise SystemExit(main())
