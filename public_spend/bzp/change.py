"""Read the moved deadline for offers out of a notice that changes a contract notice.

Nothing else of the notice is returned, and the text of a change never leaves this module.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import datetime

from public_spend.bzp.fields import warsaw_time
from public_spend.bzp.page import read_items

_CONTRACT_KIND = "ogłoszenie o zamówieniu"
_NAMES_DEADLINE = re.compile(r"8\.1(?!\d|\.\d)")
_MOVED = re.compile(
    r"8\.1\.?\)? Termin składania ofert:? Przed zmianą: .*"
    r"Po zmianie: (\d{4}-\d{2}-\d{2} \d{2}:\d{2})",
    re.IGNORECASE,
)


class Unreadable(Exception):
    """The notice moves the deadline, or may do so, but does not say to when."""


def _moment(text: str) -> str:
    moved = _MOVED.fullmatch(text)
    if not moved:
        raise Unreadable
    try:
        return datetime.fromisoformat(moved[1]).isoformat()
    except ValueError:
        raise Unreadable from None


def parse_change(notice: Mapping) -> dict[str, object] | None:
    """The new deadline of a contract notice; None when the notice changes something else.

    Raises ``Unreadable`` when field 8.1 of a contract notice is changed in another form, or to
    several deadlines at once, and any error on a body that is no notice of a change.
    """
    items = read_items(notice["htmlBody"])
    stated: dict[str | None, str] = {}
    for item in items:
        stated.setdefault(item.number, item.value)
    if stated["3.1"].rstrip(" .").casefold() != _CONTRACT_KIND:
        return None
    changes = [item.value for item in items if item.number == "3.4.1"]
    deadlines = {_moment(text) for text in changes if _NAMES_DEADLINE.match(text)}
    if not deadlines:
        return None
    if len(deadlines) > 1:
        raise Unreadable
    return {
        "changed_notice_number": stated.get("3.2"),
        "published_at": warsaw_time(notice.get("publicationDate")),
        "offer_deadline_at": deadlines.pop(),
    }
