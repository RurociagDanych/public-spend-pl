"""Command line entry: build the marts from the landing files and publish them."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from public_spend.marts.build import build


def main() -> int:
    """Build, publish and return the exit status."""
    data_dir = os.environ.get("PUBLIC_SPEND_DATA_DIR")
    if not data_dir:
        print("set PUBLIC_SPEND_DATA_DIR", file=sys.stderr)
        return 2
    return 0 if build(Path(data_dir)) else 1


if __name__ == "__main__":
    raise SystemExit(main())
