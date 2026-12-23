"""Command line entry: ``python -m public_spend.pipeline daily``."""

from __future__ import annotations

import argparse
import os
import signal
import sys
from functools import partial
from pathlib import Path

from public_spend.__main__ import DATA_DIR_ENV
from public_spend.landing import AlreadyRunning
from public_spend.pipeline.daily import daily


def _stop(*_: object) -> None:
    # Unwinding removes the partition being written; finished ones stay.
    raise SystemExit(143)


def main(argv: list[str] | None = None) -> int:
    """Run and return 0, 1 for a failed source or build, 2 for usage, 6 for an overlap."""
    parser = argparse.ArgumentParser(prog="public_spend.pipeline")
    parser.add_argument("command", choices=["daily"])
    parser.parse_args(argv)
    data_dir = os.environ.get(DATA_DIR_ENV)
    if not data_dir:
        print(f"set {DATA_DIR_ENV}", file=sys.stderr)
        return 2
    signal.signal(signal.SIGTERM, _stop)
    try:
        return 0 if daily(Path(data_dir), partial(print, flush=True)) else 1
    except AlreadyRunning as error:
        print(error, file=sys.stderr)
        return 6


if __name__ == "__main__":
    raise SystemExit(main())
