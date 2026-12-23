"""Notices after a run, sent to a fake receiver."""

import json
import shlex
import sys
import threading
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer

import duckdb
import pytest

from public_spend.pipeline import __main__ as command
from public_spend.pipeline import manifest
from public_spend.pipeline.alerts import COMMAND_ENV, REMIND_AFTER, URL_ENV, alert, problems

NOW = datetime(2026, 1, 20, tzinfo=UTC)


def _run(data_dir, day, build="published", **statuses):
    started = datetime(2026, 1, day, tzinfo=UTC)
    sources = {source: {"status": status} for source, status in statuses.items()}
    manifest.save(
        data_dir / "pipeline" / "runs" / f"{started:%Y%m%dT%H%M%S%fZ}.json",
        {
            "started_at": started.isoformat(),
            "status": "failed",
            "sources": sources,
            "build": build,
        },
    )


@pytest.fixture
def receiver(tmp_path):
    """A command that appends its input to a file, and a reader of what arrived."""
    received = tmp_path / "received"
    script = "import sys; open(sys.argv[1], 'a').write(sys.stdin.read() + '\\n')"
    environ = {COMMAND_ENV: shlex.join([sys.executable, "-S", "-c", script, str(received)])}
    return environ, lambda: received.read_text().splitlines() if received.exists() else []


def test_every_kind_of_problem_has_a_key_and_no_detail(tmp_path):
    _run(tmp_path, 15, krs="deferred", ted="ok")
    _run(tmp_path, 19, krs="deferred", ted="failed", bzp="deferred", build="failed")
    month = tmp_path / "pipeline" / "backfill" / "bzp" / "2025-03.json"
    manifest.save(month, {"status": "held", "problems": [str(tmp_path)]})
    manifest.save(tmp_path / "pipeline" / "backfill_run.json", {"ted": True, "bzp": False})

    found = problems(tmp_path, NOW)

    assert set(found) == {
        "failed:ted",
        "failed:build",
        "deferred:krs",
        "held:bzp:2025-03",
        "backfill:ted",
    }
    assert str(tmp_path) not in " ".join(found.values())


def test_old_and_absent_published_data_is_stale(tmp_path):
    with duckdb.connect(tmp_path / "portal.duckdb") as connection:
        connection.execute("create table source_status (source varchar, last_date date)")
        connection.execute(
            "insert into source_status values "
            "('ted', '2026-01-19'), ('bzp', '2026-01-01'), ('krs', '2026-01-01')"
        )

    assert set(problems(tmp_path, NOW)) == {"stale:bzp", "stale:eu_funds"}


def test_a_problem_is_sent_once_until_it_is_due_again_or_returns(tmp_path, receiver):
    environ, received = receiver
    lines = []

    def send(now):
        alert(tmp_path, "daily", lines.append, environ=environ, now=now)

    _run(tmp_path, 18, ted="failed")
    send(NOW)
    send(NOW + timedelta(days=1))
    assert received() == ["Public Spend PL, after daily: TED failed in the daily run"]
    _run(tmp_path, 19, ted="failed", bzp="failed")
    send(NOW + timedelta(days=1))
    assert received()[-1].endswith("BZP failed in the daily run (1 reported earlier still open)")
    send(NOW + timedelta(seconds=REMIND_AFTER))
    assert received()[-1].count("TED") == 1 and len(received()) == 3
    _run(tmp_path, 20, ted="ok", bzp="ok")
    send(NOW + timedelta(days=8))
    _run(tmp_path, 21, ted="failed")
    send(NOW + timedelta(days=9))
    assert len(received()) == 4 and lines == ["alert: sent, 1 problems"] * 4


def test_problems_beyond_one_notice_are_named_by_the_next(tmp_path, receiver):
    environ, received = receiver
    for month in range(1, 13):
        path = tmp_path / "pipeline" / "backfill" / "bzp" / f"2025-{month:02}.json"
        manifest.save(path, {"status": "held"})

    for day in range(3):
        alert(tmp_path, "daily", print, environ=environ, now=NOW + timedelta(days=day))

    assert len(received()) == 2
    assert received()[0].endswith("; and 2 more")
    assert "2025-11 held; BZP month 2025-12 held (10 reported earlier" in received()[1]


def test_a_webhook_gets_json_and_its_failure_is_only_reported(tmp_path):
    bodies = []
    answers = [500, 302, 200]

    class Receiver(BaseHTTPRequestHandler):
        def do_POST(self):
            bodies.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            self.send_response(answers.pop(0))
            self.send_header("Location", "/elsewhere")
            self.end_headers()

        def log_message(self, *args):
            pass

    _run(tmp_path, 19, ted="failed")
    lines = []
    with HTTPServer(("127.0.0.1", 0), Receiver) as server:
        threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
        environ = {URL_ENV: f"http://127.0.0.1:{server.server_port}/token"}
        for _ in range(4):
            alert(tmp_path, "daily", lines.append, environ=environ, now=NOW)
        server.shutdown()

    assert bodies == [{"text": "Public Spend PL, after daily: TED failed in the daily run"}] * 3
    assert lines == [
        "alert: not sent (HTTPError)",
        "alert: not sent (HTTPError)",
        "alert: sent, 1 problems",
    ]


@pytest.mark.parametrize(
    "environ",
    [{}, {COMMAND_ENV: "no-such-command-here"}, {URL_ENV: "file:///nowhere"}],
)
def test_no_target_or_a_broken_one_never_raises(tmp_path, environ):
    _run(tmp_path, 19, ted="failed")
    lines = []
    alert(tmp_path, "daily", lines.append, environ=environ, now=NOW)
    assert all(line.startswith("alert: not sent (") for line in lines)
    assert bool(lines) == bool(environ)


@pytest.mark.parametrize(("outcome", "status"), [(True, 0), (False, 1), (KeyError, None)])
def test_the_command_alerts_after_a_run_and_keeps_its_exit_status(
    tmp_path, monkeypatch, receiver, outcome, status
):
    environ, received = receiver

    def daily(data_dir, report):
        if outcome is KeyError:
            raise KeyError("a parsed value")
        return outcome

    monkeypatch.setattr(command, "daily", daily)
    monkeypatch.setenv("PUBLIC_SPEND_DATA_DIR", str(tmp_path))
    monkeypatch.setenv(COMMAND_ENV, environ[COMMAND_ENV])
    monkeypatch.delenv(URL_ENV, raising=False)

    if status is None:
        with pytest.raises(KeyError):
            command.main(["daily"])
        assert received() == ["Public Spend PL, after daily: the daily run crashed: KeyError"]
    else:
        assert command.main(["daily"]) == status
        assert received() == []
