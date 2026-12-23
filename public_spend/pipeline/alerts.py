"""One short notice after a run about failures, held months, deferrals and old data.

The problems are read from the run manifests, the month checks and the published file, so every
run sees the same set. A notice holds source names, months and fixed words only.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import time
import urllib.request
from collections.abc import Callable, Mapping
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import duckdb

from public_spend.marts.publish import PUBLISHED, STALE_AFTER
from public_spend.pipeline import manifest
from public_spend.privacy import Source

URL_ENV = "PUBLIC_SPEND_ALERT_URL"
COMMAND_ENV = "PUBLIC_SPEND_ALERT_COMMAND"
DEFERRED_LIMIT = timedelta(days=3)
# An open problem is named again after this long, not after every run.
REMIND_AFTER = 7 * 86400
_TIMEOUT = 10
_LISTED = 10
_NAMES = {"krs": "KRS", "ted": "TED", "bzp": "BZP", "eu_funds": "EU Funds"}
_MONTH = re.compile(r"\d{4}-\d{2}", re.ASCII)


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


def problems(data_dir: Path, now: datetime | None = None) -> dict[str, str]:
    """The open problems, each under a key that stays the same while it lasts."""
    now = now or datetime.now(UTC)
    found = _run_problems(data_dir, now) | _backfill_problems(data_dir)
    try:
        return found | _stale_problems(data_dir, now.date())
    except duckdb.Error as error:
        return found | {"published": f"published file unreadable: {type(error).__name__}"}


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
