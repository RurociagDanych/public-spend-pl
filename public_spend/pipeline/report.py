"""The quality report as text: the open problems, then the published quality mart."""

from __future__ import annotations

from pathlib import Path

import duckdb

from public_spend.marts.publish import PUBLISHED
from public_spend.pipeline.alerts import problems

# Column of the mart and its heading; shares are printed as percentages.
_COLUMNS = (
    ("source", "source"),
    ("month", "month"),
    ("month_check", "check"),
    ("missing_days", "missing"),
    ("listed", "listed"),
    ("parsed", "parsed"),
    ("kept", "kept"),
    ("masked", "masked"),
    ("dropped_malformed", "malformed"),
    ("dropped_pesel", "pesel"),
    ("dropped_mixed", "mixed"),
    ("dropped_no_legal_form", "no_form"),
    ("dropped_other", "other"),
    ("errors", "errors"),
    ("uncounted_files", "uncounted"),
    ("unreconciled_files", "unreconciled"),
    ("older_filter_files", "older_filter"),
    ("records", "published"),
    ("value_empty_share", "no_value"),
    ("party_empty_share", "no_party"),
    ("cpv_empty_share", "no_cpv"),
    ("date_empty_share", "no_date"),
    ("linked_share", "linked"),
    ("out_of_range", "over_limit"),
)


def _cell(column: str, value: object) -> str:
    if value is None:
        return "-"
    if column == "month":
        return f"{value:%Y-%m}"
    return f"{value:.1%}" if column.endswith("_share") else str(value)


def quality_report(data_dir: Path, source: str | None = None) -> str:
    """The report of the published file; raises ``duckdb.Error`` when it has none."""
    names = ", ".join(name for name, _ in _COLUMNS)
    with duckdb.connect(data_dir / PUBLISHED, read_only=True) as connection:
        rows = connection.execute(
            f"select {names}, problems from quality "
            "where source = coalesce(?, source) order by source, month",
            [source],
        ).fetchall()
    table = [[heading for _, heading in _COLUMNS]]
    table += [
        [_cell(name, value) for (name, _), value in zip(_COLUMNS, row[:-1], strict=True)]
        for row in rows
    ]
    widths = [max(map(len, column)) for column in zip(*table, strict=True)]
    lines = ["open problems:"]
    lines += [f"  {text}" for text in problems(data_dir).values()] or ["  none"]
    lines += ["", "as of the last build (a month without files has no counts):"]
    lines += [
        "  ".join(cell.rjust(width) for cell, width in zip(cells, widths, strict=True))
        for cells in table
    ]
    checked = [row for row in rows if row[-1]]
    if checked:
        lines += ["", "month checks with problems:"]
        lines += [f"  {row[0]} {row[1]:%Y-%m} {row[2]}: {row[-1]}" for row in checked]
    return "\n".join(lines)
