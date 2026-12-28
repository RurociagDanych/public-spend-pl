"""Fetch the TED result notices of one publication day into filtered items.

The Search API lists the notices of Polish buyers and the OJ S issue of each. The XML comes from
the daily package of that issue, one download for a whole day. The package is held in memory only.
"""

from __future__ import annotations

import base64
import io
import json
import re
import tarfile
from collections.abc import Callable, Container, Iterable, Iterator
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from public_spend import privacy
from public_spend.fetch import Client
from public_spend.landing import Partition
from public_spend.privacy import Drop, Record
from public_spend.ted.award import UnknownFormat
from public_spend.ted.parse import Award, parse_notice

SEARCH_URL = "https://api.ted.europa.eu/v3/notices/search"
PACKAGE_URL = "https://ted.europa.eu/packages/daily"
HISTORY_DAYS = 365
PAGE_SIZE = 250
_MAX_WINDOW = 15_000
_MEMBER = re.compile(r"(\d+)_(\d{4})\.xml", re.ASCII)


class Incomplete(Exception):
    """TED gave less than the whole day, so the day must not be stored as finished."""


def history_days(today: date | None = None) -> list[Partition]:
    """The finished publication days of the last twelve months, oldest first."""
    today = today or datetime.now(ZoneInfo("Europe/Warsaw")).date()
    return [Partition.of_day(today - timedelta(days=n)) for n in range(HISTORY_DAYS, 0, -1)]


def _query(first: date, last: date) -> str:
    published = (
        f"publication-date={first:%Y%m%d}"
        if first == last
        else f"publication-date>={first:%Y%m%d} AND publication-date<={last:%Y%m%d}"
    )
    # SORT BY takes no ASC keyword; TED answers 400 to it.
    return f"{published} AND buyer-country=POL AND form-type=result SORT BY publication-number"


def _search(client: Client, first: date, last: date, page: int, limit: int) -> dict:
    query = {
        "query": _query(first, last),
        "fields": ["publication-number", "ojs-number"],
        "page": page,
        "limit": limit,
        "scope": "ALL",
        "paginationMode": "PAGE_NUMBER",
        "onlyLatestVersions": False,
    }
    answer = json.loads(client.post(SEARCH_URL, query, isolated=True))
    if answer.get("timedOut"):
        raise Incomplete("search timed out")
    return answer


def count_notices(client: Client, first: date, last: date) -> int:
    """How many result notices TED counts from ``first`` to ``last``, both included."""
    return _search(client, first, last, 1, 1)["totalNoticeCount"]


def list_notices(client: Client, day: date) -> list[tuple[str, str]]:
    """The publication number and OJ S issue of every result notice of ``day``."""
    # By number: one repeated over two pages must not make up for a missing one.
    listed: dict[str, str] = {}
    for page in range(1, _MAX_WINDOW // PAGE_SIZE + 1):
        answer = _search(client, day, day, page, PAGE_SIZE)
        notices = answer["notices"]
        listed |= {n["publication-number"]: n["ojs-number"] for n in notices}
        if len(listed) >= answer["totalNoticeCount"]:
            return list(listed.items())
        if not notices:
            break
    raise Incomplete("search gave fewer notices than it counted")


def _original(number: str, body: bytes) -> dict[str, str]:
    try:
        return {"publication_number": number, "xml": body.decode()}
    except UnicodeDecodeError:
        return {"publication_number": number, "xml_base64": base64.b64encode(body).decode()}


def _body(original: dict[str, str]) -> bytes:
    if "xml" in original:
        return original["xml"].encode()
    return base64.b64decode(original["xml_base64"])


def day_notices(client: Client, day: date) -> Iterator[dict[str, str]]:
    """Every listed notice of ``day``. Raises ``Incomplete`` when one is missing.

    Each is ``{"publication_number", "xml"}``, with ``xml_base64`` instead when it is not UTF-8.
    """
    issues: dict[str, dict[tuple[int, int], str]] = {}
    for number, issue in list_notices(client, day):
        notice, year = number.split("-")
        serial, issue_year = issue.split("/")
        package = f"{int(issue_year)}{int(serial):05d}"
        issues.setdefault(package, {})[int(notice), int(year)] = number
    for package, wanted in sorted(issues.items()):
        body = io.BytesIO(client.get(f"{PACKAGE_URL}/{package}", isolated=True))
        with tarfile.open(fileobj=body, mode="r|gz") as archive:
            for member in archive:
                # Older packages do not pad the number in a file name with zeros.
                name = _MEMBER.fullmatch(member.name.rpartition("/")[2])
                key = (int(name[1]), int(name[2])) if name else None
                if key in wanted and member.isfile():
                    yield _original(wanted.pop(key), archive.extractfile(member).read())
        if wanted:
            raise Incomplete("the daily package lacks a listed notice")


def filtered(award: Award, known_ids: Container[str] = frozenset()) -> Iterator[Record | Drop]:
    """One item per tenderer. Only the first one kept carries the value of the tender.

    A sum over records therefore counts a joint tender once; its other parties have the same
    ``publication_number``, ``lot_number`` and ``tender_id``, and no value.
    """
    fields = dict(award.fields)
    for winner in award.winners:
        item = privacy.ted_award(fields | {"buyer": award.buyer, "winner": winner}, known_ids)
        if isinstance(item, Record):
            fields |= {"value": None, "currency": None}
        yield item


def collect(
    client: Client | None,
    partition: Partition,
    known_ids: Container[str] = frozenset(),
    notices: Callable[[Client | None, date], Iterable[dict]] = day_notices,
) -> Iterator[Record | Drop]:
    """The filtered awards of one publication day, then the counters of that day.

    ``notices`` gives what ``day_notices`` does, from the network or from a stored file.
    """
    listed = unreadable = 0
    for original in notices(client, partition.day):
        listed += 1
        try:
            awards = parse_notice(_body(original))
        except UnknownFormat as error:
            # A new format must not pass as a few unreadable notices.
            raise Incomplete(f"unknown notice format {error}") from None
        except Exception:
            # Counted only; the message could quote the notice.
            unreadable += 1
            continue
        for award in awards:
            yield from filtered(award, known_ids)
    for name, count in (("listed_notices", listed), ("fail_notice", unreadable)):
        yield privacy.ted_counter({"counter": name, "count": count})
