"""Notices after a run, sent to a fake receiver."""

import gzip
import json
import shlex
import sys
import threading
from datetime import UTC, date, datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer

import duckdb
import pytest

from public_spend.marts.publish import ALLOWED
from public_spend.pipeline import __main__ as command
from public_spend.pipeline import manifest
from public_spend.pipeline.alerts import COMMAND_ENV, REMIND_AFTER, URL_ENV, alert, problems
from public_spend.pipeline.report import quality_report

NOW = datetime(2026, 1, 20, tzinfo=UTC)
FIRST = date(2025, 1, 1)
AWARD = (
    "source varchar, notice_number varchar, published_on date, value decimal(20, 4), "
    "currency varchar, value_status varchar"
)
LARGE = {"ted": "100000000", "bzp": "20000000"}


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


def _changes(data_dir, day, **counters):
    path = data_dir / "landing" / "bzp" / f"2026-01-{day:02}.jsonl.gz"
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = [
        {"kind": "counter", "fields": {"counter": name, "count": count}}
        for name, count in counters.items()
    ]
    with gzip.open(path, "wt", encoding="utf-8") as text:
        text.writelines(f"{json.dumps(row)}\n" for row in [*rows, {"kind": "meta"}])


@pytest.mark.parametrize(
    ("unread", "changes", "open_"),
    [
        *((0, 0, False), (0, 100, False), (5, 100, False), (6, 1000, True)),
        *((5, 99, True), (1, 20, False), (1, 19, True)),
    ],
)
def test_unread_moves_of_deadlines_are_a_problem_above_the_limits(
    tmp_path, unread, changes, open_
):
    # The first and the last of the seven days before the run count together.
    _changes(tmp_path, 13, unread_deadline_change=unread, change_notices=changes)
    _changes(tmp_path, 19, unread_deadline_change=0, change_notices=0)
    expected = {"deadlines:bzp": f"BZP has {unread} unread deadline changes"}
    assert problems(tmp_path, NOW) == (expected if open_ else {})


def test_older_days_and_files_without_the_counters_raise_nothing(tmp_path):
    _changes(tmp_path, 12, unread_deadline_change=50, change_notices=60)
    _changes(tmp_path, 18, listed_notices=400)
    assert problems(tmp_path, NOW) == {}
    for day in (17, 19):
        _changes(tmp_path, day, unread_deadline_change=3, change_notices=300)
    assert problems(tmp_path, NOW) == {"deadlines:bzp": "BZP has 6 unread deadline changes"}


@pytest.mark.parametrize(
    "content",
    [
        b"no gzip",
        gzip.compress(b"{}\n" * 99)[:-9],
        gzip.compress(b"no json"),
        gzip.compress(b"[]"),
        gzip.compress(b'{"fields": null}'),
        gzip.compress(b'{"kind": "counter"}'),
    ],
)
def test_an_unreadable_landing_file_keeps_the_other_problems(tmp_path, content):
    _run(tmp_path, 19, ted="failed")
    _changes(tmp_path, 19)
    (tmp_path / "landing" / "bzp" / "2026-01-19.jsonl.gz").write_bytes(content)
    (tmp_path / "portal.duckdb").write_bytes(b"no database")
    assert set(problems(tmp_path, NOW)) == {"failed:ted", "landing:bzp", "published"}


def test_old_and_absent_published_data_is_stale(tmp_path):
    with duckdb.connect(tmp_path / "portal.duckdb") as connection:
        connection.execute("create table source_status (source varchar, last_date date)")
        connection.execute(
            "insert into source_status values "
            "('ted', '2026-01-19'), ('bzp', '2026-01-01'), ('krs', '2026-01-01')"
        )
        connection.execute(f"create table award ({AWARD})")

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


def _day(number):
    return FIRST + timedelta(days=number)


def _publish(data_dir, large, *, days=80, source="ted", **changed):
    """``days`` days of 100 small awards; ``large`` maps a day to its number of large notices."""
    row = {"value": LARGE[source], "currency": "PLN", "value_status": "counted"} | changed
    with duckdb.connect(data_dir / "portal.duckdb") as connection:
        connection.execute("create table source_status (source varchar, last_date date)")
        connection.execute(f"create table award ({AWARD})")
        connection.execute(
            "insert into award select ?, 'small-' || d || '-' || n, ?::date + d::int, 1000, "
            "'PLN', 'counted' from range(?) days(d), range(100) awards(n)",
            [source, FIRST, days],
        )
        for day, count in large.items():
            connection.execute(
                "insert into award select ?, 'large-' || ? || '-' || n, ?, ?, ?, ? "
                "from range(?) awards(n)",
                [source, str(day), _day(day), *row.values(), count],
            )


def _amounts(data_dir):
    found = problems(data_dir, NOW)
    assert "published" not in found
    return {key: text for key, text in found.items() if key.startswith("amounts:")}


def _since(number, source="ted"):
    name = source.upper()
    text = f"{name} amounts look wrong since {_day(number)}: many large ones without grosze"
    return {f"amounts:{source}:{_day(number)}": text}


@pytest.mark.parametrize("source", ["ted", "bzp"])
def test_a_jump_of_large_whole_amounts_is_a_problem(tmp_path, source):
    _publish(tmp_path, {20: 1, 50: 1, 75: 10}, source=source)
    assert _amounts(tmp_path) == _since(75, source)


def test_a_steady_number_of_large_amounts_is_quiet(tmp_path):
    _publish(tmp_path, dict.fromkeys(range(80), 5))
    assert _amounts(tmp_path) == {}


@pytest.mark.parametrize(("last", "expected"), [(5, _since(79)), (4, {})])
def test_five_days_need_ten_large_notices(tmp_path, last, expected):
    _publish(tmp_path, {75: 3, 77: 2, 79: last})
    assert _amounts(tmp_path) == expected


def test_large_notices_of_a_sixth_day_are_not_added(tmp_path):
    _publish(tmp_path, {74: 5, 79: 5})
    assert _amounts(tmp_path) == {}


@pytest.mark.parametrize(("last", "expected"), [(15, _since(79)), (14, {})])
def test_five_days_need_three_times_the_expected_number(tmp_path, last, expected):
    # One a day over the 60 days before the last 5 leads to expect 5.
    _publish(tmp_path, dict.fromkeys(range(15, 75), 1) | {79: last})
    assert _amounts(tmp_path) == expected


@pytest.mark.parametrize(
    "changed",
    [
        {"value": "100000000.5"},
        {"value": "99999999"},
        {"currency": "EUR"},
        {"value_status": "repeated"},
    ],
)
def test_other_amounts_do_not_count(tmp_path, changed):
    _publish(tmp_path, {75: 30}, **changed)
    assert _amounts(tmp_path) == {}


def test_a_notice_counts_once_however_many_awards_it_has(tmp_path):
    _publish(tmp_path, {75: 30})
    with duckdb.connect(tmp_path / "portal.duckdb") as connection:
        connection.execute("update award set notice_number = 'one' where value > 1000")
    assert _amounts(tmp_path) == {}


@pytest.mark.parametrize(("removed", "expected"), [(10, _since(75)), (11, {})])
def test_a_day_with_fewer_than_100_awards_is_left_out(tmp_path, removed, expected):
    _publish(tmp_path, {75: 10})
    with duckdb.connect(tmp_path / "portal.duckdb") as connection:
        connection.execute(
            "delete from award where published_on = ? and value = 1000 "
            "and split_part(notice_number, '-', 3)::int < ?",
            [_day(75), removed],
        )
    assert _amounts(tmp_path) == expected


@pytest.mark.parametrize(("day", "expected"), [(30, _since(30)), (29, {})])
def test_the_first_thirty_days_never_alarm(tmp_path, day, expected):
    _publish(tmp_path, {day: 10}, days=day + 1)
    assert _amounts(tmp_path) == expected


@pytest.mark.parametrize(("after", "expected"), [(14, _since(70)), (15, {})])
def test_the_problem_closes_after_fourteen_days(tmp_path, after, expected):
    # Day 70 is among the last 5 days up to day 74, the last alarm day.
    _publish(tmp_path, {70: 10}, days=74 + after + 1)
    assert _amounts(tmp_path) == expected


@pytest.mark.parametrize(("second", "since"), [(88, 70), (89, 89)])
def test_since_is_the_first_day_of_the_open_run(tmp_path, second, since):
    # Days 70 to 74 alarm; 14 days later the problem is still open, 15 days later it is new.
    _publish(tmp_path, {70: 10, second: 20}, days=95)
    assert _amounts(tmp_path) == _since(since)


def test_a_source_with_few_days_is_compared_with_all_of_them(tmp_path):
    _publish(tmp_path, {75: 10}, days=76)
    with duckdb.connect(tmp_path / "portal.duckdb") as connection:
        connection.execute(
            "update award set published_on = ?::date + 14 * (published_on - ?::date)::int",
            [FIRST, FIRST],
        )
    assert _amounts(tmp_path) == _since(14 * 75)


def test_awards_without_a_day_or_a_value_do_not_count(tmp_path):
    _publish(tmp_path, {75: 10})
    with duckdb.connect(tmp_path / "portal.duckdb") as connection:
        connection.execute(
            "insert into award select 'ted', 'no-day-' || n, null, 100000000, 'PLN', 'counted' "
            "from range(200) awards(n)"
        )
        connection.execute(
            "insert into award select 'ted', 'no-value-' || n, ?, null, 'PLN', null "
            "from range(200) awards(n)",
            [_day(79)],
        )
    assert _amounts(tmp_path) == _since(75)


def test_a_new_run_is_sent_at_once_and_the_same_run_is_not_repeated(tmp_path, receiver):
    environ, received = receiver
    # Days 70 to 74 alarm. No check sees the problem closed: after day 88 the newest day is 89.
    for number, (large, days) in enumerate([({70: 10}, 89), ({70: 10, 89: 20}, 90)]):
        (tmp_path / "portal.duckdb").unlink(missing_ok=True)
        _publish(tmp_path, large, days=days)
        for hours in (0, 1):
            now = NOW + timedelta(days=number, hours=hours)
            alert(tmp_path, "daily", print, environ=environ, now=now)
    assert [_day(70).isoformat() in text for text in received()] == [True, False]
    assert _day(89).isoformat() in received()[1]


def test_a_published_file_without_awards_has_no_odd_amounts(tmp_path):
    _publish(tmp_path, {}, days=0)
    assert _amounts(tmp_path) == {}


def test_a_failed_check_of_the_amounts_keeps_the_other_problems(tmp_path, receiver):
    environ, received = receiver
    with duckdb.connect(tmp_path / "portal.duckdb") as connection:
        connection.execute("create table source_status (source varchar, last_date date)")
    alert(tmp_path, "daily", print, environ=environ, now=NOW)
    assert "TED has no published data" in received()[0]
    assert "published file unreadable: CatalogException" in received()[0]


def test_the_notice_and_the_report_name_the_odd_amounts(tmp_path, receiver):
    environ, received = receiver
    _publish(tmp_path, {75: 10})
    with duckdb.connect(tmp_path / "portal.duckdb") as connection:
        columns = ", ".join(f'"{column}" varchar' for column in ALLOWED["quality"])
        connection.execute(f"create table quality ({columns})")
    alert(tmp_path, "daily", print, environ=environ, now=NOW)
    (text,) = _since(75).values()
    assert text in received()[0]
    assert f"  {text}\n" in quality_report(tmp_path)
