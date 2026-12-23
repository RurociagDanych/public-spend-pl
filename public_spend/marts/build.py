"""Build the dbt project into new database files and rename them over the old ones."""

from __future__ import annotations

import contextlib
import fcntl
import json
import os
import shutil
from collections.abc import Iterator
from pathlib import Path

from dbt.adapters.duckdb.connections import DuckDBConnectionManager
from dbt.cli.main import dbtRunner

from public_spend.marts.publish import PUBLISHED, publish

PROJECT = Path(__file__).resolve().parents[2] / "transform"
DATABASE = "public_spend.duckdb"


@contextlib.contextmanager
def _lock(data_dir: Path) -> Iterator[None]:
    with open(data_dir / ".build.lock", "wb") as handle:
        # A second build waits: both would use the same work directory.
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield


def _dbt(data_dir: Path, database: Path, *, quiet: bool) -> bool:
    os.environ["PUBLIC_SPEND_DUCKDB"] = str(database)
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


def build(data_dir: Path, *, quiet: bool = False) -> bool:
    """Build every model, run the data tests and publish; False when a model or a test failed.

    ``DATABASE`` holds every model and is internal; ``PUBLISHED`` holds the marts only. Both are
    replaced by rename after all checks, so a failed build leaves the old files. The landing
    files are only read.
    """
    data_dir = data_dir.resolve()
    work = data_dir / ".build"
    with _lock(data_dir):
        shutil.rmtree(work, ignore_errors=True)
        work.mkdir()
        try:
            if not _dbt(data_dir, work / DATABASE, quiet=quiet):
                return False
            publish(work / DATABASE, work / PUBLISHED)
            for name in (DATABASE, PUBLISHED):
                # A log left by a killed writer of the old file must not meet the new one.
                (data_dir / f"{name}.wal").unlink(missing_ok=True)
                os.replace(work / name, data_dir / name)
            return True
        finally:
            shutil.rmtree(work, ignore_errors=True)
