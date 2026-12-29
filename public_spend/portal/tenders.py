"""BZP tenders that still take offers: which they are, one entry, and those of one buyer."""

from __future__ import annotations

from datetime import date, datetime

from public_spend.portal import layout, outcomes, records, text
from public_spend.portal.branches import BRANCHES
from public_spend.portal.data import Reader
from public_spend.portal.html import Html, join, tag

ANCHOR = "otwarte"
HEADING = "Otwarte przetargi"
NOTE = (
    "Krajowe przetargi (BZP). Dane odświeżamy raz dziennie, w nocy, więc termin sprawdź "
    "w ogłoszeniu."
)
NEWEST, NEAREST = "", "termin"
# Without an hour a tender is open until the end of its day, so it stands last in that day.
_ORDERS = {
    NEWEST: "announced_on desc nulls last, notice_number desc",
    NEAREST: "deadline_on, deadline_time nulls last, notice_number",
}
# The buyer page shows this many at once and folds the others.
_SHOWN = 10


def still_open(
    reader: Reader, now: datetime, order: str, buyer_id: str | None = None
) -> list[dict]:
    """The tenders whose deadline is not before ``now``, a Warsaw time, of one buyer or of all.

    The published file is a day old at most times, so the deadline is compared on every request.
    """
    return reader.rows(
        "select * from open_tender where (deadline_on > ? "
        "or (deadline_on = ? and (deadline_time is null or deadline_time >= ?)))"
        f"{'' if buyer_id is None else ' and buyer_id = ?'} order by {_ORDERS[order]}",
        now.date(),
        now.date(),
        now.time(),
        *([] if buyer_id is None else [buyer_id]),
    )


def hints(reader: Reader, rows: list[dict]) -> dict[str, str]:
    """What sets each buyer of ``rows`` apart, by buyer id, for those that can be compared."""
    buyers = list({row["buyer_id"] for row in rows if row["buyer_id"]})
    if not buyers:
        return {}
    found = reader.rows("select * from buyer_outcome where buyer_id in (select unnest(?))", buyers)
    return {row["buyer_id"]: hint for row in found if (hint := outcomes.hint(row))}


def _left(deadline: date, today: date) -> str:
    days = (deadline - today).days
    return {0: "dziś", 1: "jutro"}.get(days, f"za {days} dni")


def record(row: dict, today: date, *buyer: object, hint: str | None = None) -> Html:
    """One entry; ``buyer`` are the facts on the buyer, which its own page leaves out."""
    lots, hour, moved = row["lots"], row["deadline_time"], row["deadline_moved_on"]
    return layout.record(
        "bzp",
        tag(
            "a",
            row["title"] or records.subject(row["cpv"]),
            href=text.notice_url("bzp", row["notice_number"]),
            rel="noreferrer",
        ),
        _left(row["deadline_on"], today),
        join(
            f"Oferty do {text.day(row['deadline_on'])}",
            hour is not None and f", {hour:%H:%M}",
            moved and [tag("br"), f"termin zmieniony {text.day(moved)}"],
        ),
        *buyer,
        row["cpv"] and BRANCHES.names.get(row["cpv"][:2]),
        (lots or 0) > 1
        and f"{text.number(lots)} {text.plural(lots, 'część', 'części', 'części')}",
        f"ogłoszony {text.day(row['announced_on'])}",
        row["estimate"] is not None
        and f"szacunek {text.money(row['estimate'], row['currency'])} bez VAT",
        records.notice_link("bzp", row["notice_number"]),
        hint,
    )


def section(rows: list[dict], outcome: dict | None, today: date) -> Html | None:
    """The section of the buyer page, None without ``rows``, which come with the nearest first."""
    if not rows:
        return None
    items = [record(row, today) for row in rows]
    rest = items[_SHOWN:]
    hint = outcome and outcomes.hint(outcome)
    return tag(
        "section",
        tag("h2", f"{HEADING} ({text.number(len(rows))})"),
        tag("p", f"{NOTE} Najbliższy termin jest na górze.", class_="detail"),
        hint and tag("p", hint, class_="said"),
        records.listing(items[:_SHOWN]),
        # Not a link to the list of all buyers: words there also find other names and titles.
        rest
        and tag(
            "details",
            tag("summary", f"Pokaż pozostałe ({text.number(len(rest))})"),
            records.listing(rest),
        ),
        layout.notes(layout.method_link(ANCHOR)),
        id=ANCHOR,
    )
