"""Command line entry for BZP: ``report``. Fetching runs through ``python -m public_spend``."""

from __future__ import annotations

import argparse

from public_spend.bzp import report


def main(argv: list[str] | None = None) -> int:
    """Run one BZP command and return the exit status."""
    parser = argparse.ArgumentParser(prog="public_spend.bzp")
    parser.add_argument("command", choices=["report"])
    parser.parse_args(argv)
    return report.main()


if __name__ == "__main__":
    raise SystemExit(main())
