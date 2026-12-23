"""Match rates of the built link, per source and role; counts only, never a name."""

from __future__ import annotations

from pathlib import Path

import duckdb

from public_spend.marts.build import DATABASE

STATES = ("confirmed", "probable", "ambiguous", "absent")


def _rates(connection: duckdb.DuckDBPyConnection, title: str, counted: str) -> list[str]:
    columns = ", ".join(f"count({counted}) filter (state = '{state}')" for state in STATES)
    rows = connection.execute(
        f"select source, record, role, count({counted}), {columns} from party_link "
        "join stg_party using (party_id, source, record, role, row_id) "
        "group by all order by all"
    ).fetchall()
    lines = [title]
    for source, record, role, total, *counts in rows:
        shares = ", ".join(
            f"{state} {count} ({count / total:.1%})"
            for state, count in zip(STATES, counts, strict=True)
        )
        lines.append(f"  {source} {record} {role}: {total}; {shares}")
    return lines


def link_report(data_dir: Path) -> str:
    """Rates over party rows and over distinct parties, and the methods behind them.

    A distinct party is one combination of name, NIP and REGON within a source and role.
    """
    with duckdb.connect(data_dir / DATABASE, read_only=True) as connection:
        companies = connection.execute("select count(*) from stg_krs_company").fetchone()[0]
        methods = connection.execute(
            "select source, method, count(*) from party_link group by all order by all"
        ).fetchall()
        lines = [f"KRS companies to link against: {companies}"]
        lines += _rates(connection, "party rows:", "*")
        lines += _rates(
            connection, "distinct parties:", "distinct (stg_party.name, nip, regon)"
        )
    lines.append("methods:")
    lines += [f"  {source} {method}: {count}" for source, method, count in methods]
    return "\n".join(lines)
