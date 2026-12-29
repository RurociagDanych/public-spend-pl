"""Fetch the contract, result and change notices of one publication day into filtered items.

A day is complete only when the notices listed per type are as many as ``notice/stats`` counts
and all of them were published on that day, which the service cuts in UTC. A day window is
sent without a UTC offset: ``stats`` misreads an offset.
A contract notice is landed as the service gives it on the day of the fetch: the service changes
its deadline for offers silently. A later move is read from the notice of the change, a type of its
own that is listed from ``CHANGES_FROM`` on. Changes of anything else are counted and not landed.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Callable, Container, Iterable, Iterator
from datetime import UTC, date, datetime, timedelta

from public_spend import privacy
from public_spend.bzp.change import parse_change
from public_spend.bzp.contract import parse_contract
from public_spend.bzp.party import buyer
from public_spend.bzp.result import Result, Unreadable, parse_result
from public_spend.fetch import Client, FetchError
from public_spend.landing import Partition
from public_spend.privacy import Drop, Record

URL = "https://ezamowienia.gov.pl/mo-board/api/v1/notice"
CONTRACT = "ContractNotice"
RESULT = "TenderResultNotice"
CHANGE = "NoticeUpdateNotice"
# Moves published earlier are not read: a contract notice fetched since then already holds them. One
# fetched before must be fetched again, or its deadline can be an old one.
CHANGES_FROM = date(2026, 12, 1)
HISTORY_DAYS = 365
PAGE_SIZE = 100
_MAX_PAGES = 200
# Days whose statistics are wrong at BZP: per type, what the list holds and what ``stats`` says.
# Only these very numbers are let through; see docs/DATA_SOURCES.md before adding a day.
KNOWN_COUNT_ERRORS = {date(2024, 2, 14): {RESULT: (370, 702), CONTRACT: (460, 887)}}


class Incomplete(Exception):
    """BZP gave less than it counts, so the day must not be stored as finished."""


def history_days(today: date | None = None) -> list[Partition]:
    """The finished publication days of the last twelve months, oldest first."""
    # Days are cut in UTC: after midnight in Warsaw the UTC day before is still growing.
    today = today or datetime.now(UTC).date()
    return [Partition.of_day(today - timedelta(days=n)) for n in range(HISTORY_DAYS, 0, -1)]


def _window(day: date) -> dict[str, str]:
    # Both ends name ``day``: the list reads one more day after the end, ``stats`` reads whole days.
    midnight = f"{day.isoformat()}T00:00:00"
    return {"PublicationDateFrom": midnight, "PublicationDateTo": midnight}


def list_notices(client: Client, day: date, notice_type: str) -> list[dict]:
    """Every notice of one type published on ``day``."""
    found: dict[str, dict] = {}
    query = {"NoticeType": notice_type, **_window(day), "PageSize": PAGE_SIZE}
    for _ in range(_MAX_PAGES):
        try:
            page = json.loads(client.get(URL, query, isolated=True))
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


def count_notices(client: Client, first: date, last: date) -> int:
    """How many contract and result notices BZP counts from ``first`` to ``last``, both included.

    Changes are left out, as in the counter ``listed_notices``: older days were landed without them.
    The recorded excess of the days in ``KNOWN_COUNT_ERRORS`` is taken off.
    """
    window = _window(first) | {"PublicationDateTo": _window(last)["PublicationDateTo"]}
    rows = json.loads(client.get(f"{URL}/stats", window, isolated=True))
    total = sum(r["numberOfNotices"] for r in rows if r["noticeType"] in (CONTRACT, RESULT))
    return total - sum(_excess(day) for day in KNOWN_COUNT_ERRORS if first <= day <= last)


def _excess(day: date) -> int:
    return sum(counted - listed for listed, counted in KNOWN_COUNT_ERRORS[day].values())


def day_notices(client: Client, day: date) -> list[dict]:
    """Every notice of the read types published on ``day``, as the service gave it.

    Each is ``{"type", "counted", "notice"}``. ``counted`` is how many of the type the statistics
    state, so that a stored day gives the same ``source_count_excess`` as the fetched one.
    Raises ``Incomplete`` when two listings differ from the statistics other than as recorded in
    ``KNOWN_COUNT_ERRORS``, or on a notice of another day.
    """
    kinds = (RESULT, CONTRACT, CHANGE) if day >= CHANGES_FROM else (RESULT, CONTRACT)
    for _ in range(2):
        listed = {kind: list_notices(client, day, kind) for kind in kinds}
        rows = json.loads(client.get(f"{URL}/stats", _window(day), isolated=True))
        counted = {row["noticeType"]: row["numberOfNotices"] for row in rows}
        if any(_published(n) != day for notices in listed.values() for n in notices):
            raise Incomplete("a notice of another day")
        found = {kind: (len(n), counted.get(kind, 0)) for kind, n in listed.items()}
        exact = all(number == stated for number, stated in found.values())
        if exact or found == KNOWN_COUNT_ERRORS.get(day):
            return [
                {"type": kind, "counted": found[kind][1], "notice": notice}
                for kind, notices in listed.items()
                for notice in notices
            ]
    raise Incomplete("the list and the statistics count differently")


def _published(notice: dict) -> date | None:
    try:
        return datetime.fromisoformat(notice["publicationDate"]).astimezone(UTC).date()
    except (KeyError, TypeError, ValueError):
        return None


def _contract(notice: dict, counts: Counter, known_ids: Container[str]) -> Iterator[Record | Drop]:
    try:
        parsed = parse_contract(notice)
    except Exception:
        # The message could quote the notice.
        counts["fail_contract_notice"] += 1
        return
    item = privacy.bzp_notice(parsed, known_ids)
    # Its results cannot link to it, so the report needs the number of these.
    counts["contract_notices_dropped"] += isinstance(item, Drop)
    if isinstance(item, Record):
        counts["contract_notices"] += 1
        for lot in item.fields["lots"]:
            period = lot["period"]
            counts["unknown_period"] += bool(period) and not (period["unit"] or period["to"])
            counts["unknown_criterion"] += sum(c["kind"] == "unknown" for c in lot["criteria"])
    yield item


def _change(notice: dict, counts: Counter) -> Iterator[Record | Drop]:
    counts["change_notices"] += 1
    try:
        parsed = parse_change(notice)
    except Exception:
        # The message could quote the notice.
        counts["unread_deadline_change"] += 1
        return
    if parsed is None:
        return
    item = privacy.bzp_deadline_change(parsed)
    counts["unread_deadline_change"] += isinstance(item, Drop)
    yield item


def _result(notice: dict, counts: Counter, known_ids: Container[str]) -> Iterator[Record | Drop]:
    try:
        result = parse_result(notice)
    except Unreadable as error:
        counts[f"fail_result_{error.reason}"] += 1
        counts["section7_blocks"] += error.blocks
        return
    counts["result_notices"] += 1
    counts["result_no_outcome"] += not result.lots
    yield from _lots(notice, result, counts, known_ids)


def _lots(
    notice: dict, result: Result, counts: Counter, known_ids: Container[str]
) -> Iterator[Record | Drop]:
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
            "offer_price": lot.offer_price,
            "offer_currency": lot.offer_currency,
            "concluded_on": lot.concluded_on,
            "joint_bid": lot.joint,
            "framework": result.framework,
        }
        for winner in lot.winners:
            item = privacy.bzp_award(award | {"winner": winner}, known_ids)
            if isinstance(item, Record):
                counts["awards"] += 1
                # A sum over records counts a joint bid once.
                award |= dict.fromkeys(("value", "currency", "offer_price", "offer_currency"))
            yield item


def collect(
    client: Client | None,
    partition: Partition,
    known_ids: Container[str] = frozenset(),
    notices: Callable[[Client | None, date], Iterable[dict]] = day_notices,
) -> Iterator[Record | Drop]:
    """The filtered notices of one publication day, then the counters of that day.

    ``notices`` gives what ``day_notices`` does, from the network or from a stored file.
    """
    listed: dict[str, list[dict]] = {CONTRACT: [], RESULT: [], CHANGE: []}
    counted: dict[str, int] = {}
    for original in notices(client, partition.day):
        listed[original["type"]].append(original["notice"])
        counted[original["type"]] = original["counted"]
    excess = sum(counted.values()) - sum(map(len, listed.values()))
    counts: Counter[str] = Counter(source_count_excess=excess)
    # The changes have a counter of their own, see ``count_notices``.
    found = len(listed[CONTRACT]) + len(listed[RESULT])
    yield privacy.bzp_counter({"counter": "listed_notices", "count": found})
    for notice in listed[CONTRACT]:
        yield from _contract(notice, counts, known_ids)
    for notice in listed[RESULT]:
        yield from _result(notice, counts, known_ids)
    for notice in listed[CHANGE]:
        yield from _change(notice, counts)
    for name, number in sorted(counts.items()):
        if number:
            yield privacy.bzp_counter({"counter": name, "count": number})
