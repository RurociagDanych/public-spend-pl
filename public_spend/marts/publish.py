"""Copy the mart tables, and nothing else, into the file the portal reads."""

from __future__ import annotations

from pathlib import Path

import duckdb

PUBLISHED = "portal.duckdb"

ALLOWED: dict[str, tuple[str, ...]] = {
    "company": (
        *("krs", "nip", "regon", "name", "legal_form", "registered_on", "locality"),
        *("voivodeship", "pkd_main", "status", "awards_won", "grants_received"),
    ),
    "award": (
        *("award_id", "source", "notice_number", "lot_number", "cpv", "published_on"),
        *("awarded_on", "concluded_on", "buyer_id", "winner_name", "winner_krs",
          "winner_probable_krs", "joint_bid"),
        *("framework", "value", "currency", "summable_value"),
        *("summable_company_value", "value_status"),
    ),
    "buyer": ("buyer_id", "name", "nip", "regon", "krs", "awards"),
    "grant": (
        *("grant_id", "contract_number", "programme", "fund", "beneficiary_name"),
        *("beneficiary_krs", "beneficiary_probable_krs", "started_on", "ended_on", "value"),
        *("eu_amount", "currency"),
        *("summable_value", "summable_eu_amount", "value_status"),
    ),
    "monthly_summary": (
        *("month", "source", "currency", "records", "counted_records", "total_value"),
        *("total_eu_amount", "out_of_range_records"),
    ),
    "source_status": (
        *("source", "files", "first_date", "last_date", "missing_days", "landed_records"),
        *("published_records", "superseded_or_repeated", "masked_records", "dropped_by_filter"),
        *("unreadable", "out_of_range_values"),
    ),
}


class UnexpectedColumns(Exception):
    """A mart does not have exactly its allowed columns."""


def publish(database: Path, target: Path) -> None:
    """Write the marts of ``database`` to the new file ``target``.

    Raises ``UnexpectedColumns`` before anything is copied when a mart differs from ``ALLOWED``.
    """
    with duckdb.connect(target) as connection:
        source = str(database).replace("'", "''")
        connection.execute(f"attach '{source}' as built (read_only)")
        for table, columns in ALLOWED.items():
            found = connection.execute(
                "select column_name from duckdb_columns() "
                "where database_name = 'built' and table_name = ? order by column_index",
                [table],
            ).fetchall()
            if tuple(name for (name,) in found) != columns:
                raise UnexpectedColumns(table)
        for table, columns in ALLOWED.items():
            listed = ", ".join(f'"{column}"' for column in columns)
            connection.execute(f'create table "{table}" as select {listed} from built."{table}"')
