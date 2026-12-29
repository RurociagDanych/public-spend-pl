"""Copy the mart tables, and nothing else, into the file the portal reads.

BZP procedures and lot results are published as sums only, with TWO approved exceptions:

- ``open_return`` has a row per failed procedure that has not come back yet. It gives the notice
  number, buyer and its voivodeship, CPV code, day, reason and end of the wait.
- ``open_tender`` has a row per tender whose deadline for offers has not passed. It gives the notice
  number, buyer id, name, town and voivodeship, CPV code, title, number of lots, estimate and its
  currency, day of announcement, day and time of the deadline and the day it was last moved. A
  title is published only while its tender is open.

Neither gives a contractor, the result of a lot or a number of offers. Another column or another
table with a row per procedure needs a new approval of the owner.
"""

from __future__ import annotations

from pathlib import Path

import duckdb

PUBLISHED = "portal.duckdb"
# Days after the last partition before a source counts as out of date. TED and BZP publish on
# working days; the EU Funds lists are quarterly.
STALE_AFTER = {"ted": 5, "bzp": 5, "krs": 45, "eu_funds": 130}

ALLOWED: dict[str, tuple[str, ...]] = {
    "company": (
        *("krs", "nip", "regon", "name", "legal_form", "registered_on", "locality"),
        *("voivodeship", "pkd_main", "status", "awards_won", "grants_received"),
    ),
    "award": (
        *("award_id", "source", "notice_number", "lot_number", "cpv", "published_on"),
        *("awarded_on", "concluded_on", "buyer_id", "buyer_voivodeship"),
        *("winner_name", "winner_krs", "winner_probable_krs", "joint_bid"),
        *("framework", "value", "currency", "value_repaired", "currency_assumed"),
        *("summable_value", "summable_company_value", "value_status"),
    ),
    "buyer": (
        *("buyer_id", "name", "nip", "regon", "krs", "locality", "voivodeship", "awards"),
    ),
    "buyer_outcome": (
        *("buyer_id", "procedures", "lots", "awarded_lots", "offer_lots", "single_offer_lots"),
        *("cancelled_lots", "no_offer_lots", "over_budget_lots"),
        *("first_result_on", "last_result_on"),
        *("single_offer_share", "similar_single_offer_share"),
        *("cancelled_share", "similar_cancelled_share"),
        *("no_offer_share", "similar_no_offer_share"),
        *("over_budget_share", "similar_over_budget_share"),
        *("median_days", "similar_median_days"),
    ),
    "outcome_coverage": (
        *("lots", "without_notice_number", "notice_not_found", "without_buyer"),
        *("buyer_without_award", "used", "used_single_offer_share", "unused_single_offer_share"),
    ),
    "return_rate": ("reason", "procedures", "returned_30", "returned_90"),
    "buyer_return": ("buyer_id", "failed_procedures", "returned_90"),
    # The two approved exceptions of the module docstring: do not add a column.
    "open_return": (
        *("notice_number", "buyer_id", "buyer_voivodeship", "cpv", "cancelled_on", "reason"),
        "return_until",
    ),
    "open_tender": (
        *("notice_number", "buyer_id", "buyer_name", "buyer_locality", "buyer_voivodeship"),
        *("cpv", "title", "lots", "estimate", "currency", "announced_on"),
        *("deadline_on", "deadline_time", "deadline_moved_on"),
    ),
    "purchase_calendar": (
        *("buyer_id", "cpv_class", "first_on_1", "first_on_2", "first_on_3", "expected_on"),
    ),
    "calendar_accuracy": ("test_year", "forecasts", "hit_30", "returned"),
    "grant": (
        *("grant_id", "contract_number", "programme", "fund", "beneficiary_name"),
        *("beneficiary_krs", "beneficiary_probable_krs", "started_on", "ended_on", "value"),
        *("eu_amount", "currency"),
        *("summable_value", "summable_eu_amount", "value_status"),
    ),
    "monthly_summary": (
        *("month", "source", "currency", "records", "counted_records", "total_value"),
        *("total_eu_amount", "out_of_range_records", "unconfirmed_records", "unconfirmed_value"),
    ),
    "source_status": (
        *("source", "files", "first_date", "last_date", "missing_days", "landed_records"),
        *("published_records", "superseded_or_repeated", "masked_records", "dropped_by_filter"),
        *("unreadable", "out_of_range_values"),
    ),
    "quality": (
        *("source", "month", "month_check", "problems", "files", "missing_days", "listed"),
        *("parsed", "kept", "masked", "dropped_malformed", "dropped_pesel", "dropped_mixed"),
        *("dropped_no_legal_form", "dropped_other", "errors", "uncounted_files"),
        "unreconciled_files",
        "older_filter_files",
        *("records", "value_empty_share", "party_empty_share", "cpv_empty_share"),
        *("date_empty_share", "linked_share", "out_of_range"),
    ),
}


# Rows of one buyer sit together, so its page reads a few row groups and not the whole table.
_SORTED = {"award": "buyer_id, published_on desc, award_id"}


class UnexpectedColumns(Exception):
    """A mart does not have exactly its allowed columns."""


def publish(database: Path, target: Path) -> None:
    """Write the marts of ``database`` to the new file ``target``.

    Raises ``UnexpectedColumns`` before anything is copied when a mart differs from ``ALLOWED``.
    """
    # The sort must stay within the memory of the host; it spills to disk past the limit.
    with duckdb.connect(target, config={"memory_limit": "1500MB", "threads": 2}) as connection:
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
            order = f" order by {_SORTED[table]}" if table in _SORTED else ""
            connection.execute(
                f'create table "{table}" as select {listed} from built."{table}"{order}'
            )
