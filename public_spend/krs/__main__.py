"""Command line entry: the KRS sample and full run, their reports and the bulletin refresh."""

from __future__ import annotations

import argparse
import os
import signal
import sys
from datetime import date, datetime, timedelta
from functools import partial
from pathlib import Path
from zoneinfo import ZoneInfo

from public_spend.__main__ import DATA_DIR_ENV
from public_spend.fetch import FetchError
from public_spend.krs.api import Register, Throttled
from public_spend.krs.collect import refresh, run_sample
from public_spend.krs.full import MIN_FREE_GB, DiskFull, Paused, run, status
from public_spend.krs.report import sample_report
from public_spend.landing import AlreadyRunning
from public_spend.tally import QualityError


def _today() -> date:
    """The date in Poland, the day the register works by."""
    return datetime.now(ZoneInfo("Europe/Warsaw")).date()


def _stop(*_: object) -> None:
    # Unwinding removes the partition being written; finished ones stay.
    raise SystemExit(143)


def _exit_code(error: Exception) -> int:
    if isinstance(error, Throttled) or getattr(error, "throttled", False):
        return 3
    if isinstance(error, FetchError | Paused):
        return 4
    return 5 if isinstance(error, DiskFull) else 6


def main(argv: list[str] | None = None) -> int:
    """Run one KRS command and return the exit status."""
    parser = argparse.ArgumentParser(prog="public_spend.krs")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("sample", help="fetch the fixed sample; a rerun resumes it")
    commands.add_parser("report", help="print the sample report")
    full = commands.add_parser("run", help="fetch the whole range; a rerun resumes it")
    full.add_argument("--min-free-gb", type=float, default=MIN_FREE_GB)
    commands.add_parser("status", help="print the progress of the full run")
    update = commands.add_parser("refresh", help="refetch the numbers in the daily bulletins")
    update.add_argument("--from", dest="first", type=date.fromisoformat, required=True)
    update.add_argument("--to", dest="last", type=date.fromisoformat)
    args = parser.parse_args(argv)
    directory = os.environ.get(DATA_DIR_ENV)
    if not directory:
        print(f"set {DATA_DIR_ENV}", file=sys.stderr)
        return 2
    data_dir, today, say = Path(directory), _today(), partial(print, flush=True)
    try:
        if args.command == "report":
            text, clean = sample_report(data_dir)
            say(text)
            return 0 if clean else 1
        if args.command == "status":
            say(status(data_dir))
            return 0
        if args.command == "run":
            signal.signal(signal.SIGTERM, _stop)
            run(data_dir, Register(), _today, say, args.min_free_gb)
        elif args.command == "sample":
            run_sample(data_dir, Register(), today, say)
        else:
            last = args.last or today - timedelta(days=1)
            refresh(data_dir, Register(), args.first, last, today, say)
    except (AlreadyRunning, DiskFull, FetchError, Paused, Throttled) as error:
        print(error, file=sys.stderr)
        return _exit_code(error) if args.command == "run" else 1
    except QualityError as error:
        print(error, file=sys.stderr)
        return 1
    except Exception as error:
        # A message or traceback can quote a response.
        print(f"krs: failed with {type(error).__name__}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
