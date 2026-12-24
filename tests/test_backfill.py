"""The backfill over fake sources: resume, replace, gaps, month checks and the daily run."""

import gzip
import json
from datetime import date

import pytest
from test_pipeline import _no_sleep, _notices

from public_spend import __main__ as cli
from public_spend.fetch import Client, FetchError, Response
from public_spend.landing import AlreadyRunning, Partition, partition_path, source_lock
from public_spend.pipeline import __main__ as command
from public_spend.pipeline import backfill, quality
from public_spend.pipeline import daily as pipeline
from public_spend.privacy import Source
from public_spend.ted.collect import Incomplete

FIRST, LAST = date(2021, 1, 30), date(2021, 2, 2)
NAMES = ["2021-01-30", "2021-01-31", "2021-02-01", "2021-02-02"]


class Fake:
    def __init__(self, monkeypatch):
        self.fetched: list[str] = []
        self.broken: dict[str, BaseException] = {}
        self.total = None
        self.listed = 2
        job = cli.Job(lambda: [], self.collect)
        monkeypatch.setitem(cli.JOBS, Source.TED, job)
        monkeypatch.setitem(backfill._COUNT, Source.TED, self.count)
        send = lambda *args: Response(200, b"[]")  # noqa: E731
        monkeypatch.setattr(
            backfill, "Client", lambda s: Client(s, transport=send, sleep=_no_sleep)
        )

    def collect(self, client, partition, known_ids):
        self.known = known_ids
        self.fetched.append(partition.name)
        if partition.name in self.broken:
            raise self.broken[partition.name]
        yield from _notices(Source.TED, self.listed)

    def count(self, client, first, last):
        return self.total if self.total is not None else 2 * ((last - first).days + 1)


@pytest.fixture
def fake(monkeypatch):
    return Fake(monkeypatch)


def run(data_dir, **options):
    lines: list[str] = []
    done = backfill.backfill(
        data_dir, FIRST, LAST, lines.append, sources=(Source.TED,), sleep=_no_sleep, **options
    )
    return done, lines


def landed(data_dir):
    return {p.name[:10]: p.read_bytes() for p in (data_dir / "landing" / "ted").glob("*.gz")}


def test_a_killed_run_resumes_and_a_rerun_or_replace_never_repeats(tmp_path, fake):
    fake.broken = {"2021-02-02": KeyboardInterrupt()}
    with pytest.raises(KeyboardInterrupt):
        run(tmp_path)
    # January passed its checks and is published; February waits for the rest of its days.
    assert sorted(landed(tmp_path)) == NAMES[:2]

    fake.broken, fake.fetched = {}, []
    assert run(tmp_path)[0]
    assert fake.fetched == ["2021-02-02"]
    files = landed(tmp_path)
    assert sorted(files) == NAMES
    assert not list((tmp_path / "backfill").rglob("*.gz"))
    entry = json.loads((tmp_path / "pipeline/manifest/ted/2021-01-30.json").read_text())
    assert (entry["status"], entry["source"], entry["parsed"]) == ("complete", 2, 2)
    assert entry["dropped"] == {"malformed": 2} and entry["parser_version"]

    fake.fetched = []
    assert run(tmp_path)[0] and fake.fetched == []
    assert run(tmp_path, replace=True)[0] and fake.fetched == NAMES
    assert landed(tmp_path) == files


def test_a_failed_day_is_listed_with_its_reason_and_retried(tmp_path, fake):
    fake.broken = {"2021-01-31": FetchError(Source.TED, 404)}
    done, lines = run(tmp_path)

    assert not done and sorted(landed(tmp_path)) == [NAMES[0], *NAMES[2:]]
    (gap,) = backfill.gaps(tmp_path, FIRST, LAST, (Source.TED,))
    assert gap == "ted 2021-01-31 (1 days): ted: request failed (HTTP 404)"
    assert gap in lines
    record = tmp_path / "pipeline" / "backfill_run.json"
    assert json.loads(record.read_text()) == {"ted": [NAMES[0], NAMES[-1]]}
    # A run over other days does not clear the flag of a day it did not ask for.
    day = date(2021, 1, 30)
    assert backfill.backfill(
        tmp_path, day, day, lambda line: None, sources=(Source.TED,), sleep=_no_sleep
    )
    assert json.loads(record.read_text())["ted"] == [NAMES[0], NAMES[-1]]

    fake.broken, fake.fetched = {}, []
    assert run(tmp_path)[0]
    assert json.loads(record.read_text()) == {"ted": False}
    assert fake.fetched == ["2021-01-31"]
    assert backfill.gaps(tmp_path, FIRST, LAST, (Source.TED,)) == []


def test_days_failing_in_a_row_leave_the_source(tmp_path, fake, monkeypatch):
    monkeypatch.setattr(backfill, "MAX_FAILED_REQUESTS", 2)
    fake.broken = {name: ValueError("Osoba Testowa") for name in NAMES}
    done, lines = run(tmp_path)

    assert not done and fake.fetched == NAMES[:2]
    assert "Osoba" not in "".join(lines)
    assert any("ValueError" in line for line in lines)


def test_days_known_as_broken_do_not_block_the_days_after_them(tmp_path, fake, monkeypatch):
    monkeypatch.setattr(backfill, "MAX_FAILED_REQUESTS", 2)
    fake.broken = {name: FetchError(Source.TED, 500) for name in NAMES[:2]}
    assert not run(tmp_path)[0] and landed(tmp_path) == {}
    run(tmp_path)
    assert sorted(landed(tmp_path)) == NAMES[2:]


def test_a_month_count_that_fails_leaves_the_later_months_alone(tmp_path, fake, monkeypatch):
    def count(client, first, last):
        if first.month == 1:
            raise Incomplete("search timed out")
        return fake.count(client, first, last)

    monkeypatch.setitem(backfill._COUNT, Source.TED, count)
    lines: list[str] = []
    assert not backfill.backfill(
        tmp_path, date(2021, 1, 1), date(2021, 2, 28), lines.append,
        sources=(Source.TED,), sleep=_no_sleep,
    )
    assert sorted(landed(tmp_path))[0] == "2021-02-01" and len(landed(tmp_path)) == 28
    assert "ted 2021-01: not checked: Incomplete" in lines


def test_a_month_after_a_held_one_is_compared_with_the_last_published(tmp_path, monkeypatch):
    landing = tmp_path / "landing" / "ted"
    landing.mkdir(parents=True)
    for name in ("2020-11-30", "2020-12-31", "2021-02-01"):
        (landing / f"{name}.jsonl.gz").touch()
    awards = {"2020-11": 100, "2020-12": 5}
    monkeypatch.setattr(
        quality,
        "month_stats",
        lambda source, files: {"awards": awards[next(iter(files)).name[:7]]},
    )
    one = backfill._Run(tmp_path, Source.TED, None, str, _no_sleep, False, set())
    assert one._before([Partition.of_day(date(2021, 2, 1))]) == {"awards": 100}


def test_a_month_that_does_not_match_the_source_is_not_published(tmp_path, fake):
    fake.total = 9
    lines: list[str] = []

    def month(**options):
        return backfill.backfill(
            tmp_path, date(2021, 1, 1), date(2021, 1, 31), lines.append,
            sources=(Source.TED,), sleep=_no_sleep, **options
        )

    assert not month() and landed(tmp_path) == {}
    assert any("2021-01: held" in line and "counts 9" in line for line in lines)
    record = json.loads((tmp_path / "pipeline/backfill/ted/2021-01.json").read_text())
    assert (record["status"], record["source_total"], record["listed"]) == ("held", 9, 62)
    fake.fetched = []
    assert month(accept=["2021-01"])
    assert fake.fetched == [] and len(landed(tmp_path)) == 31


def test_the_backfill_waits_for_a_daily_run_and_holds_the_source_per_day(tmp_path, fake):
    slept = []
    daily_run = pipeline._run_lock(tmp_path)
    daily_run.__enter__()

    def sleep(seconds):
        slept.append(seconds)
        if seconds == backfill._WAIT:
            assert not fake.fetched
            daily_run.__exit__(None, None, None)

    assert backfill.backfill(
        tmp_path, FIRST, LAST, lambda line: None, sources=(Source.TED,), sleep=sleep
    )
    assert backfill._WAIT in slept and fake.fetched == NAMES
    with source_lock(tmp_path, Source.TED):
        pass


def test_the_daily_run_waits_out_the_backfill_but_no_other_holder(tmp_path, monkeypatch):
    monkeypatch.setattr(pipeline, "fetch_partitions", pipeline.fetch_partitions)
    day = Partition.of_day(FIRST)
    job = cli.Job(lambda: [day], lambda client, partition, known_ids: _notices(Source.TED, 2))
    monkeypatch.setitem(cli.JOBS, Source.TED, job)
    monkeypatch.setattr(pipeline, "Client", lambda s: None)

    def fetch(sleep):
        return pipeline._fetch_source(tmp_path, Source.TED, [], lambda line: None, sleep, set)

    held = source_lock(tmp_path, Source.TED)
    held.__enter__()
    with pytest.raises(AlreadyRunning):
        fetch(_no_sleep)
    with pipeline.process_lock(tmp_path, pipeline.BACKFILL_LOCK, "taken"):
        assert fetch(lambda s: s == 10 and held.__exit__(None, None, None)) == 0
    assert partition_path(tmp_path, Source.TED, day).exists()


def test_the_daily_run_asks_again_for_a_recent_empty_day(tmp_path, monkeypatch, fake):
    day = Partition.of_day(FIRST)
    job = cli.Job(lambda: [day], fake.collect)
    monkeypatch.setitem(cli.JOBS, Source.TED, job)
    monkeypatch.setattr(pipeline, "Client", lambda s: None)
    for listed, calls in ((0, 1), (2, 2), (2, 2)):
        fake.listed = listed
        pipeline._fetch_source(tmp_path, Source.TED, [], lambda line: None, _no_sleep, set)
        assert len(fake.fetched) == calls


def stats(awards=100, drop=0.3, value=0.1, listed=10, premasking=0, **nulls):
    shares = {"value": value, "cpv": 0.0, "winner_name": 0.0} | nulls
    return {
        "awards": awards,
        "filtered_share": drop,
        "null_share": shares,
        "listed": listed,
        "uncounted_files": 0,
        "premasking_files": premasking,
    }


@pytest.mark.parametrize(
    ("found", "problem"),
    [
        (stats(), None),
        (stats(cpv=0.2), "cpv is empty"),
        (stats(drop=0.6), "masked or dropped share"),
        (stats(value=0.5), "value is empty"),
        (stats(awards=5, cpv=1.0), None),
        (stats(awards=0, drop=1.0, listed=2000), "only 0 awards"),
        (stats(awards=30, listed=2000), "only 30 awards"),
    ],
)
def test_month_checks(found, problem):
    failed = quality.problems(found, stats(), found["listed"])
    assert failed == [] if problem is None else problem in failed[0]


def test_a_month_filtered_before_masking_gives_no_share_to_compare():
    old, new = stats(drop=0.36, premasking=1), stats(drop=0.05)
    assert quality.problems(new, old, 10) == quality.problems(old, new, 10) == []
    assert quality.problems(new, stats(drop=0.36), 10)


def test_files_from_before_masking_are_known_by_their_drop_reasons(tmp_path):
    files = {}
    for reason in ("malformed", "no_legal_form", "civil_partnership"):
        files[reason] = tmp_path / f"{reason}.jsonl.gz"
        with gzip.open(files[reason], "wt", encoding="utf-8") as text:
            text.write(json.dumps({"kind": "drops", "reason": reason, "count": 3}) + "\n")
    found = [quality.month_stats(Source.TED, [path]) for path in files.values()]
    assert [stats["premasking_files"] for stats in found] == [0, 1, 1]


def test_the_commands_refuse_days_outside_the_range(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv(cli.DATA_DIR_ENV, str(tmp_path))
    for days in (["--from", "2020-12-31"], ["--to", "2999-01-01"]):
        with pytest.raises(SystemExit) as stopped:
            command.main(["backfill", *days])
        assert stopped.value.code == 2
    assert command.main(["gaps", "--to", "2021-01-02", "--source", "bzp"]) == 1
    assert "bzp 2021-01-01..2021-01-02 (2 days): not fetched" in capsys.readouterr().out
    with pipeline.process_lock(tmp_path, pipeline.BACKFILL_LOCK, "taken"):
        assert command.main(["backfill"]) == 6


def test_a_run_over_part_of_a_month_judges_and_records_the_whole_month(tmp_path, fake):
    first, last = date(2021, 2, 1), date(2021, 2, 28)

    def month(start, end, **options):
        return backfill.backfill(
            tmp_path, start, end, lambda line: None, sources=(Source.TED,),
            sleep=_no_sleep, **options
        )

    assert month(first, last)
    record = tmp_path / "pipeline/backfill/ted/2021-02.json"
    whole = json.loads(record.read_text())
    assert (whole["listed"], whole["source_total"], whole["missing_days"]) == (56, 56, 0)

    assert month(date(2021, 2, 14), date(2021, 2, 14), replace=True)
    again = json.loads(record.read_text())
    assert again | {"recorded_at": ""} == whole | {"recorded_at": ""}


def test_manifest_refresh_backfills_filter_version_and_quality_checks_version_change(tmp_path):
    from public_spend.pipeline import manifest

    landed = tmp_path / "landing" / "ted" / "2026-01-01.jsonl.gz"
    landed.parent.mkdir(parents=True)
    meta = {"kind": "meta", "filter_version": 2, "parser_version": "p/1"}
    with gzip.open(landed, "wt", encoding="utf-8") as handle:
        handle.write(json.dumps(meta) + "\n")
    cached = tmp_path / "pipeline" / "manifest" / "ted" / "2026-01-01.json"
    manifest.save(
        cached,
        {
            "source_name": "ted",
            "partition": "2026-01-01",
            "masked": 0,
            "file_modified_ns": landed.stat().st_mtime_ns,
        },
    )
    entry = manifest.partition_entry(tmp_path, Source.TED, landed)
    assert entry["filter_version"] == 2
    assert entry["parser_version"] == "p/1"

    legacy = tmp_path / "landing" / "ted" / "2026-01-02.jsonl.gz"
    with gzip.open(legacy, "wt", encoding="utf-8") as handle:
        handle.write(json.dumps({"kind": "drops", "reason": "malformed", "count": 1}) + "\n")
    legacy_entry = manifest.partition_entry(tmp_path, Source.TED, legacy)
    assert legacy_entry["filter_version"] is None
    assert legacy_entry["parser_version"] is None
    assert quality.month_stats(Source.TED, [legacy])["filter_versions"] == [0]

    base = {
        "uncounted_files": 0,
        "premasking_files": 0,
        "listed": 100,
        "errors": 0,
        "kept": 100,
        "masked": 0,
        "dropped": 0,
        "awards": 100,
        "filtered_share": 0.0,
        "null_share": {"value": 0.0},
    }
    legacy_month = base | {"filter_versions": [0]}
    before = base | {"filter_versions": [1]}
    after = base | {"filtered_share": 0.5, "filter_versions": [2]}
    mixed = base | {"filtered_share": 0.5, "filter_versions": [0, 2]}
    assert quality.problems(after, before, 100) == []
    assert quality.problems(after, legacy_month, 100) == []
    assert quality.problems(mixed, legacy_month, 100) == []
    same = base | {"filtered_share": 0.5, "filter_versions": [1]}
    assert any("masked or dropped share" in p for p in quality.problems(same, before, 100))
    assert any("masked or dropped share" in p for p in quality.problems(same, legacy_month, 100))
