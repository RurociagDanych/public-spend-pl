"""Fetch the TED result notices of one publication day into filtered items.

The Search API lists the notices of Polish buyers and the OJ S issue of each. The XML comes from
the daily package of that issue, one download for a whole day, held in memory only.
"""

from __future__ import annotations

import io
import json
import tarfile
from collections.abc import Iterator
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from public_spend import privacy
from public_spend.fetch import Client
from public_spend.landing import Partition
from public_spend.privacy import Drop, Record
from public_spend.ted.parse import Award, parse_notice

SEARCH_URL = "https://api.ted.europa.eu/v3/notices/search"
PACKAGE_URL = "https://ted.europa.eu/packages/daily"
HISTORY_DAYS = 365
PAGE_SIZE = 250
_MAX_WINDOW = 15_000


class Incomplete(Exception):
    """TED gave less than the whole day, so the day must not be stored as finished."""


def history_days(today: date | None = None) -> list[Partition]:
    """The finished publication days of the last twelve months, oldest first."""
    today = today or datetime.now(ZoneInfo("Europe/Warsaw")).date()
    return [Partition.of_day(today - timedelta(days=n)) for n in range(HISTORY_DAYS, 0, -1)]


def list_notices(client: Client, day: date) -> list[tuple[str, str]]:
    """The publication number and OJ S issue of every result notice of ``day``."""
    listed: list[tuple[str, str]] = []
    for page in range(1, _MAX_WINDOW // PAGE_SIZE + 1):
        query = {
            # SORT BY takes no ASC keyword; TED answers 400 to it.
            "query": f"publication-date={day:%Y%m%d} AND buyer-country=POL "
            "AND form-type=result SORT BY publication-number",
            "fields": ["publication-number", "ojs-number"],
            "page": page,
            "limit": PAGE_SIZE,
            "scope": "ALL",
            "paginationMode": "PAGE_NUMBER",
            "onlyLatestVersions": False,
        }
        answer = json.loads(client.post(SEARCH_URL, query))
        if answer.get("timedOut"):
            raise Incomplete("search timed out")
        notices = answer["notices"]
        listed += [(n["publication-number"], n["ojs-number"]) for n in notices]
        if len(listed) >= answer["totalNoticeCount"]:
            return listed
        if not notices:
            break
    raise Incomplete("search gave fewer notices than it counted")


def day_notices(client: Client, day: date) -> Iterator[bytes]:
    """The XML of every listed notice of ``day``. Raises ``Incomplete`` when one is missing."""
    issues: dict[str, set[str]] = {}
    for number, issue in list_notices(client, day):
        notice, year = number.split("-")
        serial, issue_year = issue.split("/")
        package = f"{int(issue_year)}{int(serial):05d}"
        issues.setdefault(package, set()).add(f"{int(notice):08d}_{int(year)}.xml")
    for package, wanted in sorted(issues.items()):
        body = io.BytesIO(client.get(f"{PACKAGE_URL}/{package}"))
        with tarfile.open(fileobj=body, mode="r|gz") as archive:
            for member in archive:
                name = member.name.rpartition("/")[2]
                if name in wanted and member.isfile():
                    wanted.remove(name)
                    yield archive.extractfile(member).read()
        if wanted:
            raise Incomplete("the daily package lacks a listed notice")


def filtered(award: Award) -> Iterator[Record | Drop]:
    """One item per tenderer. Only the first one kept carries the value of the tender.

    A sum over records therefore counts a joint tender once; its other parties have the same
    ``publication_number``, ``lot_number`` and ``tender_id``, and no value.
    """
    fields = dict(award.fields)
    for winner in award.winners:
        item = privacy.ted_award(fields | {"buyer": award.buyer, "winner": winner})
        if isinstance(item, Record):
            fields |= {"value": None, "currency": None}
        yield item


def collect(client: Client, partition: Partition) -> Iterator[Record | Drop]:
    """The filtered awards of one publication day, then the counters of that day."""
    listed = unreadable = 0
    for body in day_notices(client, partition.day):
        listed += 1
        try:
            awards = parse_notice(body)
        except Exception:
            # Counted only; the message could quote the notice.
            unreadable += 1
            continue
        for award in awards:
            yield from filtered(award)
    for name, count in (("listed_notices", listed), ("fail_notice", unreadable)):
        yield privacy.ted_counter({"counter": name, "count": count})
