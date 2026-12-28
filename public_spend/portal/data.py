"""Open the published file read-only and run parameterised queries on it."""

from __future__ import annotations

import contextlib
import threading
from collections.abc import Iterator
from pathlib import Path

import duckdb

from public_spend.marts.publish import ALLOWED

# The portal reads one file; nothing it runs may reach the network or other files.
_CONFIG = {"enable_external_access": False, "threads": 2, "memory_limit": "512MB"}


class Unavailable(Exception):
    """The published file is missing, unreadable or of another version."""


class Reader:
    """Queries of one request; rows come back as dictionaries."""

    def __init__(self, connection: duckdb.DuckDBPyConnection) -> None:
        self._connection = connection

    def rows(self, query: str, *values: object) -> list[dict]:
        """Run ``query`` with ``?`` placeholders."""
        cursor = self._connection.execute(query, list(values))
        names = [column[0] for column in cursor.description]
        return [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]

    def one(self, query: str, *values: object) -> dict | None:
        """The first row, or None."""
        return next(iter(self.rows(query, *values)), None)


class Database:
    """The published file, kept open until a rebuild replaces it."""

    def __init__(self, path: Path) -> None:
        self.path = path
        # One request at a time: queries are short, and the old instance must be closed before
        # the new file is opened, or DuckDB hands out the old one again.
        self._lock = threading.Lock()
        self._connection: duckdb.DuckDBPyConnection | None = None
        self._version: tuple[int, int, int] | None = None

    @contextlib.contextmanager
    def read(self) -> Iterator[Reader]:
        """Yield a reader; raises ``Unavailable``."""
        with self._lock:
            try:
                yield Reader(self._current())
            except (OSError, duckdb.Error) as error:
                self._close()
                raise Unavailable(type(error).__name__) from None

    def _current(self) -> duckdb.DuckDBPyConnection:
        found = self.path.stat()
        version = (found.st_ino, found.st_mtime_ns, found.st_size)
        if self._connection is None or version != self._version:
            self._close()
            self._connection = duckdb.connect(self.path, read_only=True, config=_CONFIG)
            try:
                _check_schema(self._connection)
            except Unavailable:
                self._close()
                raise
            # Folding 700 000 names on every search takes seconds: do it once per file.
            folded = "replace(strip_accents(lower({})), 'ł', 'l') as {}"
            name, town = folded.format("name", "folded"), folded.format("locality", "town")
            self._connection.execute(
                f"create temp table company_name as select krs, {name} from company"
            )
            self._connection.execute(
                f"create temp table buyer_name as select buyer_id, {name}, {town} from buyer"
            )
            self._version = version
        return self._connection

    def _close(self) -> None:
        if self._connection is not None:
            self._connection.close()
            self._connection = None


def _check_schema(connection: duckdb.DuckDBPyConnection) -> None:
    found: dict[str, list[str]] = {}
    for table, column in connection.execute(
        "select table_name, column_name from duckdb_columns() "
        "where not internal order by table_name, column_index"
    ).fetchall():
        found.setdefault(table, []).append(column)
    if {table: tuple(columns) for table, columns in found.items()} != ALLOWED:
        raise Unavailable("schema")
