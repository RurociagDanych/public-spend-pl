"""Run the dbt project over the landing files into one DuckDB file."""

from __future__ import annotations

import json
import os
from pathlib import Path

from dbt.adapters.duckdb.connections import DuckDBConnectionManager
from dbt.cli.main import dbtRunner

PROJECT = Path(__file__).resolve().parents[2] / "transform"
DATABASE = "public_spend.duckdb"


def build(data_dir: Path, *, quiet: bool = False) -> bool:
    """Build every model and run the data tests; False when a model or a test failed.

    The database and the dbt logs are written to ``data_dir``; the landing files are only read.
    """
    data_dir = data_dir.resolve()
    os.environ["PUBLIC_SPEND_DUCKDB"] = str(data_dir / DATABASE)
    arguments = [
        *(["--quiet"] if quiet else []),
        "build",
        *("--project-dir", str(PROJECT), "--profiles-dir", str(PROJECT)),
        *("--target-path", str(data_dir / "dbt" / "target")),
        *("--log-path", str(data_dir / "dbt" / "logs")),
        *("--vars", json.dumps({"landing": str(data_dir / "landing")})),
    ]
    try:
        return dbtRunner().invoke(arguments).success
    finally:
        # The adapter keeps the file open for the process, which blocks a read-only reader.
        DuckDBConnectionManager.close_all_connections()
