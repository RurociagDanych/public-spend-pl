"""The daily run over fake sources: manifests, failures, overlap and the checks on new data."""

import json
from datetime import date

import duckdb
import pytest

from public_spend import __main__ as cli
from public_spend import privacy
from public_spend.fetch import Client, FetchError, Response
from public_spend.krs.api import Register
from public_spend.landing import AlreadyRunning, Partition, land, partition_path, source_lock
from public_spend.marts import build as marts_build
from public_spend.marts.publish import ALLOWED, PUBLISHED
from public_spend.pipeline import __main__ as command
from public_spend.pipeline import daily as pipeline
from public_spend.pipeline import manifest
from public_spend.privacy import Source
from public_spend.tally import QualityError, check

DAYS = [Partition(f"2026-01-{n:02d}", date(2026, 1, n)) for n in range(1, 10)]


def _notices(source, listed, unreadable=0):
    counter = privacy.bzp_counter if source == Source.BZP else privacy.ted_counter
    build_award = privacy.bzp_award if source == Source.BZP else privacy.ted_award
    counts = {"listed_notices": listed, "fail_notice": unreadable}
    if source == Source.BZP:
        counts = {"listed_notices": listed, "result_notices": listed - unreadable}
        counts["fail_result_outcome"] = unreadable
    # An award without fields is dropped as malformed: one filtered row per readable notice.
    yield from (build_award({}) for _ in range(listed - unreadable))
    yield from (counter({"counter": name, "count": n}) for name, n in counts.items())


class Sources:
    def __init__(self, monkeypatch):
        self.asked: list[str] = []
        self.known: list[tuple] = []
        self.refusing: set[Source] = set()
        self.built = True
        for source in (Source.TED, Source.BZP, Source.EU_FUNDS):
            partitions = DAYS if source != Source.EU_FUNDS else [Partition("1-2026-01-01-2", _DAY)]
            job = cli.Job(lambda p=partitions: p, self._collect(source))
            monkeypatch.setitem(cli.JOBS, source, job)
        monkeypatch.setattr(
            pipeline, "Client", lambda s: Client(s, transport=self._send, sleep=_no_sleep)
        )
        monkeypatch.setattr(pipeline, "build", lambda data_dir, quiet: self.built)

    def _collect(self, source):
        def collect(client, partition, known_ids):
            self.known.append((source, known_ids))
            client.get(f"https://{source.value}.test/{partition.name}")
            if source != Source.EU_FUNDS:
                yield from _notices(source, 2)
                return
            yield privacy.eu_funds_project({})
            yield privacy.eu_funds_counter({"counter": "rows", "count": 1})

        return collect

    def _send(self, url, *args):
        source = Source(url.split("//")[1].split(".")[0])
        self.asked.append(source)
        return Response(403 if source in self.refusing else 200, b"[]")

    def krs(self):
        def send(url, *args):
            self.asked.append(Source.KRS)
            return Response(200, b'["9000001"]') if "Biuletyn" in url else Response(404)

        return Register(transport=send, sleep=_no_sleep)


_DAY = DAYS[0].day


def _no_sleep(seconds):
    pass


@pytest.fixture
def sources(monkeypatch):
    return Sources(monkeypatch)


def _daily(data_dir, sources):
    good = pipeline.daily(data_dir, lambda line: None, sources.krs(), _no_sleep)
    newest = max((data_dir / "pipeline" / "runs").iterdir())
    return good, json.loads(newest.read_text())


def _landed(data_dir):
    return {p: p.read_bytes() for p in (data_dir / "landing").rglob("*.gz")}


def test_a_second_run_changes_nothing_and_every_count_reconciles(tmp_path, sources):
    good, first = _daily(tmp_path, sources)
    files, asked = _landed(tmp_path), len(sources.asked)
    again, second = _daily(tmp_path, sources)

    assert good and again and first["status"] == "ok" and first["build"] == "published"
    assert _landed(tmp_path) == files
    # Only BZP fetches its last seven days again, and KRS has nothing new.
    assert sources.asked[asked:].count(Source.BZP) == 7
    assert set(sources.asked[asked:]) == {Source.BZP}
    for name, result in second["sources"].items():
        counts = result["counts"]
        assert counts == first["sources"][name]["counts"], name
        assert counts["source"] == counts["parsed"] + counts["errors"] > 0, name
        assert not result["missing"] and not counts["unverified"]
    assert second["sources"]["ted"]["counts"]["dropped"] == {"malformed": 18}


def test_a_refused_source_stays_missing_and_is_left_alone(tmp_path, sources):
    sources.refusing = {Source.TED}
    good, run = _daily(tmp_path, sources)

    assert not good and run["status"] == "failed" and run["build"] == "published"
    assert run["sources"]["ted"]["status"] == "failed"
    assert len(run["sources"]["ted"]["missing"]) == len(DAYS)
    assert [run["sources"][s]["status"] for s in ("krs", "bzp", "eu_funds")] == ["ok"] * 3
    asked = sources.asked.count(Source.TED)
    _, run = _daily(tmp_path, sources)
    assert run["sources"]["ted"]["status"] == "paused"
    assert sources.asked.count(Source.TED) == asked == 1


def test_a_krs_run_in_progress_is_neither_disturbed_nor_a_failure(tmp_path, sources):
    with source_lock(tmp_path, Source.KRS):
        good, run = _daily(tmp_path, sources)
    assert good and run["sources"]["krs"]["status"] == "deferred"
    assert Source.KRS not in sources.asked

    (tmp_path / "krs_run").mkdir()
    state = tmp_path / "krs_run" / "state.json"
    state.write_text(json.dumps({"not_before": 2**40}))
    good, run = _daily(tmp_path, sources)
    assert not good and run["sources"]["krs"]["status"] == "paused"
    assert Source.KRS not in sources.asked
    assert state.read_text() == json.dumps({"not_before": 2**40})


def test_a_first_krs_day_that_failed_is_asked_again(tmp_path, sources):
    broken: list[str] = []

    def send(url, *args):
        if "Biuletyn" not in url:
            return Response(404)
        if not broken or url == broken[0]:
            broken[:] = [url]
            return Response(200, b"{}")
        return Response(200, b"[]")

    sources.krs = lambda: Register(transport=send, sleep=_no_sleep)
    good, first = _daily(tmp_path, sources)
    failed = first["sources"]["krs"]["missing"]
    assert not good and len(failed) == 1

    good, second = _daily(tmp_path, sources)
    assert not good and second["sources"]["krs"]["missing"] == failed


def test_a_failed_build_fails_the_run(tmp_path, sources):
    sources.built = False
    good, run = _daily(tmp_path, sources)
    assert not good and run["build"] == "failed"


def test_overlapping_runs_are_refused(tmp_path, monkeypatch, sources):
    monkeypatch.setenv(cli.DATA_DIR_ENV, str(tmp_path))
    with pipeline._run_lock(tmp_path):
        with pytest.raises(AlreadyRunning):
            pipeline.daily(tmp_path, print)
        assert command.main(["daily"]) == 6
    assert not sources.asked


@pytest.mark.parametrize(
    "items",
    [
        # Too many unreadable notices: the format has changed.
        lambda: _notices(Source.TED, 100, 6),
        # A refetch far shorter than what is stored.
        lambda: _notices(Source.TED, 40),
        # No count of what was listed.
        lambda: iter([privacy.ted_award({})]),
    ],
    ids=["unreadable", "short", "uncounted"],
)
def test_a_new_file_that_fails_a_check_keeps_the_old_one(tmp_path, items):
    def write(collect):
        return land(
            tmp_path,
            Source.TED,
            DAYS[:1],
            lambda _: collect(),
            replace=True,
            skip=QualityError,
            check=lambda new, old: check(Source.TED, new, old),
        )

    assert write(lambda: _notices(Source.TED, 100, 5)) == 0
    path = partition_path(tmp_path, Source.TED, DAYS[0])
    kept = path.read_bytes()
    assert write(items) == 1
    assert path.read_bytes() == kept


def test_a_source_losing_most_rows_is_not_published(tmp_path, monkeypatch):
    def empty_marts(data_dir, database, *, quiet, **_):
        with duckdb.connect(database) as connection:
            for table, columns in ALLOWED.items():
                listed = ", ".join(f'"{column}" int' for column in columns)
                connection.execute(f'create table "{table}" ({listed})')
        return True

    monkeypatch.setattr(marts_build, "_dbt", empty_marts)
    with duckdb.connect(tmp_path / PUBLISHED) as connection:
        connection.execute("create table source_status as select 'ted' source, 9 published_records")
    online = (tmp_path / PUBLISHED).read_bytes()

    assert not marts_build.build(tmp_path)
    assert (tmp_path / PUBLISHED).read_bytes() == online


def test_a_refused_day_is_named_and_does_not_block_later_days(tmp_path):
    def collect(partition):
        if partition == DAYS[0]:
            raise FetchError(Source.TED, 404)
        return _notices(Source.TED, 100, 6 if partition == DAYS[1] else 0)

    lines = []
    assert (
        land(
            tmp_path,
            Source.TED,
            DAYS[:3],
            collect,
            report=lines.append,
            skip=cli.skipped_errors(cli.JOBS[Source.TED]),
            check=lambda new, old: check(Source.TED, new, old),
        )
        == 2
    )
    assert lines == [
        "ted 2026-01-01: not written: ted: request failed (HTTP 404)",
        "ted 2026-01-02: not written: ted: 6 of 100 records unreadable",
        "ted 2026-01-03: written",
    ]


def test_the_manifest_counts_masked_rows_apart_and_recounts_older_entries(tmp_path):
    names = {"kept": "Testowa sp. z o.o.", "masked": "Anna Testowa", "dropped": ""}
    projects = [
        privacy.eu_funds_project({"contract_number": "TEST/0001", "beneficiary": {"name": name}})
        for name in names.values()
    ]
    counter = privacy.eu_funds_counter({"counter": "rows", "count": 3})
    partition = Partition("1-2026-01-01-2", _DAY)
    land(tmp_path, Source.EU_FUNDS, [partition], lambda _: [*projects, counter])
    path = partition_path(tmp_path, Source.EU_FUNDS, partition)
    entry = manifest.partition_entry(tmp_path, Source.EU_FUNDS, path)
    assert (entry["source"], entry["kept"], entry["masked"], entry["reconciles"]) == (3, 1, 1, True)
    old = tmp_path / "pipeline/manifest/eu_funds" / f"{partition.name}.json"
    manifest.save(old, {key: value for key, value in entry.items() if key != "masked"})
    totals = manifest.totals([manifest.partition_entry(tmp_path, Source.EU_FUNDS, path)])
    assert (totals["masked"], totals["dropped"]) == (1, {"malformed": 1})


def test_concurrent_pause_updates_are_serialized_without_losing_entries(tmp_path, monkeypatch):
    import threading

    real_read = pipeline._read
    first_entered = threading.Event()
    release_first = threading.Event()
    second_entered = threading.Event()
    overlap = threading.Event()
    calls = 0
    calls_lock = threading.Lock()

    def slow_read(path):
        nonlocal calls
        with calls_lock:
            calls += 1
            number = calls
        if number == 1:
            first_entered.set()
            release_first.wait(timeout=2)
        else:
            if not release_first.is_set():
                overlap.set()
            second_entered.set()
        return real_read(path)

    monkeypatch.setattr(pipeline, "_read", slow_read)
    first = threading.Thread(target=pipeline.pause, args=(tmp_path, Source.TED))
    second = threading.Thread(target=pipeline.pause, args=(tmp_path, Source.BZP))
    first.start()
    assert first_entered.wait(timeout=2)
    second.start()
    second_entered.wait(timeout=0.15)
    release_first.set()
    first.join(timeout=5)
    second.join(timeout=5)

    assert not overlap.is_set()
    saved = json.loads((tmp_path / "pipeline" / "pauses.json").read_text(encoding="utf-8"))
    assert set(saved) == {Source.TED.value, Source.BZP.value}
