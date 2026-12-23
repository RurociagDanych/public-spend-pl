"""Command line entry: build the link from the landing files and print its match rates."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from public_spend.link.report import link_report
from public_spend.marts.build import build


def main(argv: list[str] | None = None) -> int:
    """Build, or only report, and return the exit status."""
    parser = argparse.ArgumentParser(prog="public_spend.link")
    parser.add_argument("command", nargs="?", choices=("build", "report"), default="build")
    args = parser.parse_args(argv)
    data_dir = os.environ.get("PUBLIC_SPEND_DATA_DIR")
    if not data_dir:
        print("set PUBLIC_SPEND_DATA_DIR", file=sys.stderr)
        return 2
    if args.command == "build" and not build(Path(data_dir)):
        return 1
    print(link_report(Path(data_dir)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
