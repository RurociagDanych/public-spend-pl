"""Fetch the contract and result notices of one publication day into filtered items.

A day is complete only when the number of notices listed per type reaches ``notice/stats``.
A day window is midnight to midnight without a UTC offset: ``stats`` misreads an offset.
Contract notices are kept as first published; later changes, such as a moved deadline, are
published as notices of another type, which is not read.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Iterator
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from public_spend import privacy
from public_spend.bzp.contract import parse_contract
from public_spend.bzp.party import buyer
from public_spend.bzp.result import Result, Unreadable, parse_result
from public_spend.fetch import Client, FetchError
from public_spend.landing import Partition
from public_spend.privacy import Drop, Record

URL = "https://ezamowienia.gov.pl/mo-board/api/v1/notice"
CONTRACT = "ContractNotice"
RESULT = "TenderResultNotice"
HISTORY_DAYS = 365
PAGE_SIZE = 100
_MAX_PAGES = 200


class Incomplete(Exception):
    """BZP gave less than it counts, so the day must not be stored as finished."""


def history_days(today: date | None = None) -> list[Partition]:
    """The finished publication days of the last twelve months, oldest first."""
    today = today or datetime.now(ZoneInfo("Europe/Warsaw")).date()
    return [Partition.of_day(today - timedelta(days=n)) for n in range(HISTORY_DAYS, 0, -1)]


def _window(day: date) -> dict[str, str]:
    end = day + timedelta(days=1)
    return {
        "PublicationDateFrom": f"{day.isoformat()}T00:00:00",
        "PublicationDateTo": f"{end.isoformat()}T00:00:00",
    }


def list_notices(client: Client, day: date, notice_type: str) -> list[dict]:
    """Every notice of one type published on ``day``."""
    found: dict[str, dict] = {}
    query = {"NoticeType": notice_type, **_window(day), "PageSize": PAGE_SIZE}
    for _ in range(_MAX_PAGES):
        try:
            page = json.loads(client.get(URL, query))
        except FetchError as error:
            # The service can answer 404 for no notices; the stats decide whether that is true.
            if error.status != 404:
                raise
            page = []
        before = len(found)
        found |= {notice["objectId"]: notice for notice in page}
        if len(page) < PAGE_SIZE:
            return list(found.values())
        if len(found) == before:
            break
        query["SearchAfter"] = page[-1]["objectId"]
    raise Incomplete("the list did not end")


def day_notices(client: Client, day: date) -> dict[str, list[dict]]:
    """The notices of both types. Raises ``Incomplete`` when two listings stay short."""
    for _ in range(2):
        listed = {kind: list_notices(client, day, kind) for kind in (RESULT, CONTRACT)}
        rows = json.loads(client.get(f"{URL}/stats", _window(day)))
        counted = {row["noticeType"]: row["numberOfNotices"] for row in rows}
        if all(len(notices) >= counted.get(kind, 0) for kind, notices in listed.items()):
            return listed
    raise Incomplete("fewer notices than the statistics count")


def _contract(notice: dict, counts: Counter) -> Iterator[Record | Drop]:
    try:
        parsed = parse_contract(notice)
    except Exception:
        # The message could quote the notice.
        counts["fail_contract_notice"] += 1
        return
    item = privacy.bzp_notice(parsed)
    # Its results cannot link to it, so the report needs the number of these.
    counts["contract_notices_dropped"] += isinstance(item, Drop)
    if isinstance(item, Record):
        counts["contract_notices"] += 1
        for lot in item.fields["lots"]:
            period = lot["period"]
            counts["unknown_period"] += bool(period) and not (period["unit"] or period["to"])
            counts["unknown_criterion"] += sum(c["kind"] == "unknown" for c in lot["criteria"])
    yield item


def _result(notice: dict, counts: Counter) -> Iterator[Record | Drop]:
    try:
        result = parse_result(notice)
    except Unreadable as error:
        counts[f"fail_result_{error.reason}"] += 1
        counts["section7_blocks"] += error.blocks
        return
    counts["result_notices"] += 1
    yield from _lots(notice, result, counts)


def _lots(notice: dict, result: Result, counts: Counter) -> Iterator[Record | Drop]:
    shared = {
        "notice_number": notice.get("noticeNumber"),
        "contract_notice_number": result.contract_notice_number,
        "published_on": result.published_on,
    }
    for lot in result.lots:
        counts["lots"] += 1
        outcome = privacy.bzp_lot_outcome(shared | lot.fields)
        if isinstance(outcome, Record):
            state = outcome.fields["outcome"]
            counts[f"lots_{state}"] += 1
            unread = state == "cancelled" and not outcome.fields["cancellation_basis"]
            counts["unknown_basis"] += unread
        yield outcome
        if lot.fields["outcome"] != "awarded":
            continue
        counts["section7_blocks"] += 1
        counts["section7_parsed" if lot.value else "block_no_value"] += 1
        award = shared | lot.fields
        award |= {
            "buyer": buyer(notice),
            "value": lot.value,
            "currency": lot.currency,
            "concluded_on": lot.concluded_on,
            "joint_bid": lot.joint,
        }
        for winner in lot.winners:
            item = privacy.bzp_award(award | {"winner": winner})
            if isinstance(item, Record):
                counts["awards"] += 1
                # A sum over records counts a joint bid once.
                award |= {"value": None, "currency": None}
            yield item


def collect(client: Client, partition: Partition) -> Iterator[Record | Drop]:
    """The filtered notices of one publication day, then the counters of that day."""
    listed = day_notices(client, partition.day)
    counts: Counter[str] = Counter()
    for notice in listed[CONTRACT]:
        yield from _contract(notice, counts)
    for notice in listed[RESULT]:
        yield from _result(notice, counts)
    for name, number in sorted(counts.items()):
        if number:
            yield privacy.bzp_counter({"counter": name, "count": number})
