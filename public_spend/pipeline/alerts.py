"""One short notice after a run about failures, held months, deferrals, old data and odd amounts.

The problems are read from the run manifests, the month checks, the landing files and the published
file, so every run sees the same set. A notice holds source names, dates, counts and fixed words.
"""

from __future__ import annotations

import gzip
import json
import os
import re
import shlex
import subprocess
import time
import urllib.request
from collections import Counter
from collections.abc import Callable, Mapping
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import duckdb

from public_spend.landing import Partition, partition_path
from public_spend.marts.publish import PUBLISHED, STALE_AFTER
from public_spend.pipeline import manifest
from public_spend.privacy import Source

URL_ENV = "PUBLIC_SPEND_ALERT_URL"
COMMAND_ENV = "PUBLIC_SPEND_ALERT_COMMAND"
DEFERRED_LIMIT = timedelta(days=3)
# An open problem is named again after this long, not after every run.
REMIND_AFTER = 7 * 86400
# Over the last days, more unread moves of deadlines than this, or than this percentage of all
# notices of a change, are a problem.
_UNREAD_LIMIT = 5
_UNREAD_PERCENT = 5
_UNREAD_DAYS = 7
_TIMEOUT = 10
_LISTED = 10
_NAMES = {"krs": "KRS", "ted": "TED", "bzp": "BZP", "eu_funds": "EU Funds"}
_MONTH = re.compile(r"\d{4}-\d{2}", re.ASCII)
# From this amount in PLN on, one without grosze is suspicious when many come at once.
_LARGE = {Source.TED: 100_000_000, Source.BZP: 20_000_000}
# The first day of the newest run of alarm days, or no row when that run is closed. A run goes on
# over a gap in which the problem stayed open. All days are read: a source with few days that count
# needs them for the comparison, and a limit would move the first day of a long run.
_AMOUNTS_SINCE = """
with newest as (
    select max(published_on) as day from award where source = $source
),
daily as (
    select
        published_on as day,
        count(distinct notice_number) filter (value >= $large and value = trunc(value)) as large
    from award
    where source = $source
        and published_on is not null
        and currency = 'PLN'
        and value > 0
        and value_status is distinct from 'repeated'
    group by published_on
    having count(*) >= 100
),
compared as (
    select
        day,
        row_number() over (order by day) as position,
        sum(large) over (order by day rows between 4 preceding and current row) as recent,
        sum(large) over earlier as earlier_large,
        count(*) over earlier as earlier_days
    from daily
    window earlier as (order by day rows between 64 preceding and 5 preceding)
),
alarms as (
    select day, day - lag(day) over (order by day) as gap
    from compared
    where position > 30
        and recent >= 10
        -- 3 times what 5 days hold at the mean of the earlier days, without a division.
        and recent * earlier_days >= 3 * 5 * earlier_large
)
select max(day) filter (gap is null or gap > 14)
from alarms
having max(day) >= (select day - 14 from newest)
"""


def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def _runs(data_dir: Path) -> list[dict]:
    """The finished daily runs, newest first."""
    paths = sorted((data_dir / "pipeline" / "runs").glob("*.json"), reverse=True)
    return [run for run in map(_read, paths) if run["status"] != "running"]


def _run_problems(data_dir: Path, now: datetime) -> dict[str, str]:
    runs = _runs(data_dir)
    if not runs:
        return {}
    found = {}
    for source, result in runs[0]["sources"].items():
        if result["status"] in ("failed", "paused"):
            found[f"failed:{source}"] = f"{_NAMES[source]} failed in the daily run"
        since = None
        for run in runs:
            if run["sources"].get(source, {}).get("status") != "deferred":
                break
            since = datetime.fromisoformat(run["started_at"])
        if since and now - since >= DEFERRED_LIMIT:
            days = DEFERRED_LIMIT.days
            found[f"deferred:{source}"] = f"{_NAMES[source]} deferred for over {days} days"
    if runs[0]["build"] == "failed":
        found["failed:build"] = "build failed, older data stays published"
    return found


def _backfill_problems(data_dir: Path) -> dict[str, str]:
    found = {
        f"backfill:{source}": f"{_NAMES[source]} backfill left days out"
        for source, incomplete in _read(data_dir / "pipeline" / "backfill_run.json").items()
        if incomplete
    }
    for path in sorted((data_dir / "pipeline" / "backfill").glob("*/*.json")):
        source, month = path.parent.name, path.stem
        if source in _NAMES and _MONTH.fullmatch(month) and _read(path)["status"] == "held":
            found[f"held:{source}:{month}"] = f"{_NAMES[source]} month {month} held"
    return found


def _deadline_problems(data_dir: Path, today: date) -> dict[str, str]:
    """Moves of deadlines that could not be read, so that the portal may show the old ones."""
    counts: Counter[str] = Counter()
    for age in range(1, _UNREAD_DAYS + 1):
        day = Partition.of_day(today - timedelta(days=age))
        path = partition_path(data_dir, Source.BZP, day)
        if not path.exists():
            continue
        with gzip.open(path, "rt", encoding="utf-8") as rows:
            for row in map(json.loads, rows):
                if row["kind"] == "counter":
                    counts[row["fields"]["counter"]] += row["fields"]["count"]
    unread, changes = counts["unread_deadline_change"], counts["change_notices"]
    if unread <= _UNREAD_LIMIT and 100 * unread <= _UNREAD_PERCENT * changes:
        return {}
    return {"deadlines:bzp": f"{_NAMES['bzp']} has {unread} unread deadline changes"}


def _stale_problems(data_dir: Path, today: date) -> dict[str, str]:
    published = data_dir / PUBLISHED
    if not published.exists():
        return {}
    with duckdb.connect(published, read_only=True) as connection:
        last = dict(connection.execute("select source, last_date from source_status").fetchall())
    found = {}
    for source in Source:
        day = last.get(source.value)
        if day is None:
            found[f"stale:{source.value}"] = f"{_NAMES[source]} has no published data"
        elif (today - day).days > STALE_AFTER[source]:
            found[f"stale:{source.value}"] = f"{_NAMES[source]} is stale, last data {day}"
    return found


def _amount_problems(data_dir: Path) -> dict[str, str]:
    published = data_dir / PUBLISHED
    if not published.exists():
        return {}
    found = {}
    with duckdb.connect(published, read_only=True) as connection:
        for source, large in _LARGE.items():
            row = connection.execute(
                _AMOUNTS_SINCE, {"source": source.value, "large": large}
            ).fetchone()
            if row:
                # With the day, a new run is sent as new even if no check saw the last one closed.
                found[f"amounts:{source.value}:{row[0]}"] = (
                    f"{_NAMES[source]} amounts look wrong since {row[0]}: "
                    "many large ones without grosze"
                )
    return found


def problems(data_dir: Path, now: datetime | None = None) -> dict[str, str]:
    """The open problems, each under a key that stays the same while it lasts."""
    now = now or datetime.now(UTC)
    found = _run_problems(data_dir, now) | _backfill_problems(data_dir)
    try:
        found |= _deadline_problems(data_dir, now.date())
    except Exception as error:
        # A damaged file can fail in many ways, and none may hide the other problems.
        found["landing:bzp"] = f"{_NAMES['bzp']} landing file unreadable: {type(error).__name__}"
    try:
        # One after the other: a failed check of the amounts keeps what the first one found.
        found |= _stale_problems(data_dir, now.date())
        found |= _amount_problems(data_dir)
    except duckdb.Error as error:
        found["published"] = f"published file unreadable: {type(error).__name__}"
    return found


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    # A redirected POST turns into a GET, which would pass for a delivered notice.
    def redirect_request(self, *args: object) -> None:
        return None


def _post(url: str, message: str) -> None:
    if not url.startswith(("https://", "http://")):
        raise ValueError("the alert URL is not http or https")
    request = urllib.request.Request(
        url,
        data=json.dumps({"text": message}).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.build_opener(_NoRedirect).open(request, timeout=_TIMEOUT):
        pass


def _execute(command: str, message: str) -> None:
    # Its output could hold addresses or tokens, so it is not logged.
    subprocess.run(
        shlex.split(command),
        input=message,
        text=True,
        check=True,
        timeout=_TIMEOUT,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def _sender(environ: Mapping[str, str]) -> Callable[[str], None] | None:
    if url := environ.get(URL_ENV):
        return lambda message: _post(url, message)
    if command := environ.get(COMMAND_ENV):
        return lambda message: _execute(command, message)
    return None


def _message(run: str, due: list[str], open_count: int) -> str:
    text = f"Public Spend PL, after {run}: " + "; ".join(due[:_LISTED])
    if len(due) > _LISTED:
        text += f"; and {len(due) - _LISTED} more"
    if open_count > len(due):
        text += f" ({open_count - len(due)} reported earlier still open)"
    return text


def alert(
    data_dir: Path,
    run: str,
    report: Callable[[str], None],
    *,
    crash: BaseException | None = None,
    environ: Mapping[str, str] = os.environ,
    now: datetime | None = None,
) -> None:
    """Send the problems that are new or due again; never raises.

    Without a target in ``environ`` nothing happens. A notice that could not be sent is tried
    again after the next run.
    """
    send = _sender(environ)
    if send is None:
        return
    try:
        try:
            found = problems(data_dir, now)
        except Exception as error:
            # What broke the run may break this too; a crash must still be told.
            found = {"unread": f"the problems cannot be read: {type(error).__name__}"}
        if crash is not None:
            found[f"crash:{run}"] = f"the {run} run crashed: {type(crash).__name__}"
        path = data_dir / "pipeline" / "alerts.json"
        sent = {key: at for key, at in _read(path).items() if key in found}
        stamp = now.timestamp() if now else time.time()
        due = [key for key in found if stamp - sent.get(key, 0) >= REMIND_AFTER]
        if due:
            # Only the problems a notice names count as sent; the longest unnamed go first.
            due.sort(key=lambda key: sent.get(key, 0))
            send(_message(run, [found[key] for key in due], len(found)))
            sent |= dict.fromkeys(due[:_LISTED], stamp)
            report(f"alert: sent, {len(due)} problems")
        manifest.save(path, sent)
    except Exception as error:
        # The message of the error can hold the URL or the command.
        report(f"alert: not sent ({type(error).__name__})")
