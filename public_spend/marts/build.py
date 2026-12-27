"""Build the dbt project into new database files and rename them over the old ones."""

from __future__ import annotations

import contextlib
import fcntl
import json
import os
import shutil
from collections.abc import Iterator
from pathlib import Path

import duckdb
from dbt.adapters.duckdb.connections import DuckDBConnectionManager
from dbt.cli.main import dbtRunner

from public_spend.marts.publish import PUBLISHED, publish
from public_spend.pipeline import manifest
from public_spend.privacy import FILTER_VERSION, Source

PROJECT = Path(__file__).resolve().parents[2] / "transform"
DATABASE = "public_spend.duckdb"
# A source publishing less than this share of the rows online is taken for a fault.
MIN_KEPT_SHARE = 0.8


@contextlib.contextmanager
def _lock(data_dir: Path) -> Iterator[None]:
    with open(data_dir / ".build.lock", "wb") as handle:
        # A second build waits: both would use the same work directory.
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield


def _snapshot_tree(source: Path, target: Path, suffix: str) -> None:
    """Hardlink finished files per source into ``target``, falling back to copy on OSError."""
    for item in Source:
        src = source / item.value
        dest = target / item.value
        dest.mkdir(parents=True, exist_ok=True)
        for path in sorted(src.glob(f"*{suffix}")):
            if path.name.startswith("."):
                continue
            link = dest / path.name
            try:
                os.link(path, link)
            except FileNotFoundError:
                continue
            except OSError:
                try:
                    shutil.copy2(path, link)
                except FileNotFoundError:
                    continue


def _dbt(
    data_dir: Path,
    database: Path,
    *,
    quiet: bool,
    landing: Path | None = None,
    manifests: Path | None = None,
    month_checks: Path | None = None,
) -> bool:
    os.environ["PUBLIC_SPEND_DUCKDB"] = str(database)
    variables = {
        "landing": str(landing or (data_dir / "landing")),
        "manifests": str(manifests or (data_dir / "pipeline" / "manifest")),
        "month_checks": str(month_checks or (data_dir / "pipeline" / "backfill")),
        "filter_version": FILTER_VERSION,
    }
    arguments = [
        *(["--quiet"] if quiet else []),
        "build",
        # Unit tests check the code on invented rows; the test suite runs them.
        *("--exclude-resource-type", "unit_test"),
        *("--project-dir", str(PROJECT), "--profiles-dir", str(PROJECT)),
        *("--target-path", str(data_dir / "dbt" / "target")),
        *("--log-path", str(data_dir / "dbt" / "logs")),
        *("--vars", json.dumps(variables)),
    ]
    try:
        return dbtRunner().invoke(arguments).success
    finally:
        # The adapter keeps the file open for the process, which blocks a read-only reader.
        DuckDBConnectionManager.close_all_connections()


def _published(path: Path) -> dict[str, int]:
    with duckdb.connect(path, read_only=True) as connection:
        query = "select source, published_records from source_status"
        return dict(connection.execute(query).fetchall())


def _shrunk(old: Path, new: Path) -> list[str]:
    """The sources that would lose too many published rows against the file online."""
    try:
        before = _published(old) if old.exists() else {}
    except duckdb.Error:
        # A broken file or one of another version is no last good state.
        return []
    after = _published(new)
    return sorted(s for s, n in before.items() if after.get(s, 0) < MIN_KEPT_SHARE * n)


def build(data_dir: Path, *, quiet: bool = False) -> bool:
    """Build every model, run the data tests and publish; False when a check failed.

    A check is a model, a data test or the row count of a source against the file online.

    ``DATABASE`` holds every model and is internal; ``PUBLISHED`` holds the marts only. Both are
    replaced by rename after all checks, so a failed build leaves the old files. The landing
    files are only read; manifest entries that are missing or old are written first.
    """
    data_dir = data_dir.resolve()
    work = data_dir / ".build"
    with _lock(data_dir):
        shutil.rmtree(work, ignore_errors=True)
        work.mkdir()
        try:
            # Snapshot landing files and month checks so concurrent runs cannot race dbt.
            _snapshot_tree(data_dir / "landing", work / "landing", ".jsonl.gz")
            _snapshot_tree(data_dir / "pipeline" / "backfill", work / "backfill", ".json")
            # Build snapshot manifests directly into work/manifests without mixing live updates.
            manifest.refresh(data_dir, work / "landing", work / "manifests")
            if not _dbt(
                data_dir,
                work / DATABASE,
                quiet=quiet,
                landing=work / "landing",
                manifests=work / "manifests",
                month_checks=work / "backfill",
            ):
                return False
            publish(work / DATABASE, work / PUBLISHED)
            shrunk = _shrunk(data_dir / PUBLISHED, work / PUBLISHED)
            if shrunk:
                print(f"marts: not published, far fewer rows of {', '.join(shrunk)}", flush=True)
                return False
            for name in (DATABASE, PUBLISHED):
                # A log left by a killed writer of the old file must not meet the new one.
                (data_dir / f"{name}.wal").unlink(missing_ok=True)
                os.replace(work / name, data_dir / name)
            return True
        finally:
            shutil.rmtree(work, ignore_errors=True)
