import gzip
import json
import signal
import subprocess
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

import pytest

from public_spend import __main__ as cli
from public_spend import privacy
from public_spend.fetch import Client, Response
from public_spend.landing import AlreadyRunning, Partition, land, partition_path, source_lock
from public_spend.privacy import Source

ROOT = Path(__file__).resolve().parents[1]
DAYS = [date(2026, 1, 1) + timedelta(days=number) for number in range(3)]
PARTITIONS = [Partition.of_day(day) for day in DAYS]
# Artificial; the PESEL is assembled to pass the gates.
PESEL = "4405140" + "1359"
PLANTED = {
    "person": "Anna Testowa",
    "email": "osoba" + "@" + "example.com",
    "phone": "000 111 222",
    "street": "ul. Testowa 7",
    "pesel": PESEL,
    "raw": "nieznane-pole",
}


def award(number, winner):
    return {
        "notice_number": f"2026/BZP {number:08d}",
        "published_on": "2026-01-01",
        "buyer": {"name": "Gmina Testowo", "street": PLANTED["street"]},
        "winner": {"name": winner, "email": PLANTED["email"], "phone": PLANTED["phone"]},
        "contact": PLANTED["raw"],
    }


def rows(path):
    with gzip.open(path, "rt", encoding="utf-8") as text:
        return [json.loads(line) for line in text]


def numbered(partition):
    for number in range(3):
        yield privacy.bzp_award(award(partition.day.day * 10 + number, "Testowa sp. z o.o."))


def finished(data_dir):
    return sorted(path.name for path in (data_dir / "landing" / "bzp").iterdir())


ALL_FILES = [".lock"] + [f"{partition.name}.jsonl.gz" for partition in PARTITIONS]


def test_killed_run_resumes_without_gaps_or_duplicates(tmp_path):
    script = """
import os, signal, sys
from pathlib import Path
from test_landing import PARTITIONS, numbered
from public_spend.landing import land
from public_spend.privacy import Source

def collect(partition):
    for count, item in enumerate(numbered(partition)):
        if partition == PARTITIONS[1] and count == 2:
            os.kill(os.getpid(), signal.SIGKILL)
        yield item

land(Path(sys.argv[1]), Source.BZP, PARTITIONS, collect)
"""
    path = f"import sys; sys.path[:0] = [{str(ROOT)!r}, {str(ROOT / 'tests')!r}]\n"
    killed = subprocess.run([sys.executable, "-c", path + script, str(tmp_path)])
    assert killed.returncode == -signal.SIGKILL
    first = partition_path(tmp_path, Source.BZP, PARTITIONS[0])
    assert finished(tmp_path) == [f".{PARTITIONS[1].name}.jsonl.gz.tmp", ".lock", first.name]

    collected = []
    before = first.read_bytes()
    land(
        tmp_path,
        Source.BZP,
        PARTITIONS,
        lambda partition: collected.append(partition) or numbered(partition),
    )
    assert collected == PARTITIONS[1:]
    assert first.read_bytes() == before
    assert finished(tmp_path) == ALL_FILES
    numbers = [
        row["fields"]["notice_number"]
        for partition in PARTITIONS
        for row in rows(partition_path(tmp_path, Source.BZP, partition))
        if row["kind"] != "meta"
    ]
    assert numbers == [f"2026/BZP {day * 10 + n:08d}" for day in (1, 2, 3) for n in range(3)]


def test_replace_rewrites_only_listed_partitions(tmp_path):
    land(tmp_path, Source.BZP, PARTITIONS[:2], numbered)
    land(tmp_path, Source.BZP, PARTITIONS[:1], lambda partition: [], replace=True)
    sizes = [
        len([row for row in rows(partition_path(tmp_path, Source.BZP, p)) if row["kind"] != "meta"])
        for p in PARTITIONS[:2]
    ]
    assert sizes == [0, 3]


def test_runs_of_one_source_cannot_overlap(tmp_path):
    with source_lock(tmp_path, Source.BZP):
        with pytest.raises(AlreadyRunning):
            land(tmp_path, Source.BZP, PARTITIONS, numbered)
        land(tmp_path, Source.TED, [], numbered)
    land(tmp_path, Source.BZP, PARTITIONS, numbered)


class Lookalike:
    source = Source.BZP
    kind = "award"
    fields = {"winner_name": "Osoba Testowa"}


@pytest.mark.parametrize(
    "item",
    [Lookalike(), {"winner_name": "Osoba Testowa"}, privacy.ted_award({})],
    ids=["lookalike", "mapping", "other-source"],
)
def test_only_filter_output_of_the_source_is_written(tmp_path, item):
    with pytest.raises(TypeError) as caught:
        land(tmp_path, Source.BZP, PARTITIONS[:1], lambda partition: [item])
    assert "Osoba" not in str(caught.value)
    assert finished(tmp_path) == [".lock"]


def test_number_range_partition_name():
    assert Partition.of_numbers(9000000000, 9000000999, DAYS[0]).name == "9000000000-9000000999"
    with pytest.raises(ValueError):
        Partition("../x", DAYS[0])


@pytest.mark.parametrize("broken", [False, True])
def test_no_planted_value_reaches_disk_or_output(tmp_path, monkeypatch, capsys, broken):
    data, temporary = tmp_path / "data", tmp_path / "temporary"
    temporary.mkdir()
    monkeypatch.setenv("TMPDIR", str(temporary))
    monkeypatch.setattr(tempfile, "tempdir", str(temporary))
    monkeypatch.setenv(cli.DATA_DIR_ENV, str(data))
    winners = ["Testowa sp. z o.o.", PLANTED["person"], f"Testowa S.A. {PESEL}"]
    body = json.dumps([award(number, name) for number, name in enumerate(winners)]).encode()

    def collect(client, partition, known_ids):
        parsed = json.loads(client.get("https://example.test/notice"))
        for name in ("listed_notices", "result_notices"):
            yield privacy.bzp_counter({"counter": name, "count": len(parsed)})
        yield from map(privacy.bzp_award, parsed)
        if broken and partition == PARTITIONS[1]:
            raise KeyError(PLANTED["person"])

    monkeypatch.setitem(cli.JOBS, Source.BZP, cli.Job(lambda: PARTITIONS[:2], collect))
    monkeypatch.setattr(
        cli,
        "Client",
        lambda source: Client(
            source, transport=lambda *args: Response(200, body), sleep=lambda seconds: None
        ),
    )

    assert cli.main(["bzp"]) == (1 if broken else 0)

    files = [path for path in (*data.rglob("*"), *temporary.rglob("*")) if path.is_file()]
    contents = b"".join(
        gzip.decompress(path.read_bytes()) if path.suffix == ".gz" else path.read_bytes()
        for path in files
    )
    output = "".join(capsys.readouterr())
    assert b"Gmina Testowo" in contents
    for value in PLANTED.values():
        assert value.encode() not in contents
        assert value not in output
    written = rows(partition_path(data, Source.BZP, PARTITIONS[0]))
    assert [row["kind"] for row in written] == [
        "counter",
        "counter",
        "award",
        "award",
        "award",
        "meta",
    ]
    names = [row["fields"]["winner_name"] for row in written[2:5]]
    assert names == ["Testowa sp. z o.o.", privacy.MASKED, privacy.MASKED]
    assert partition_path(data, Source.BZP, PARTITIONS[1]).exists() is not broken


def test_cli_needs_a_data_directory_and_a_collector(monkeypatch, capsys):
    monkeypatch.delenv(cli.DATA_DIR_ENV, raising=False)
    assert cli.main(["krs"]) == 2
    monkeypatch.setenv(cli.DATA_DIR_ENV, "unused")
    assert cli.main(["krs"]) == 2
    assert "no collector yet" in capsys.readouterr().err


def test_tally_check_rejects_filter_error_drops(tmp_path):
    from public_spend import tally

    new = tmp_path / "new.jsonl.gz"
    lines = [
        {"kind": "counter", "fields": {"counter": "listed_notices", "count": 1}},
        {"kind": "counter", "fields": {"counter": "result_notices", "count": 1}},
        {"kind": "drops", "reason": privacy.Reason.FILTER_ERROR.value, "count": 1},
    ]
    with gzip.open(new, "wt", encoding="utf-8") as handle:
        for line in lines:
            handle.write(json.dumps(line) + "\n")
    with pytest.raises(tally.QualityError, match="filter error"):
        tally.check(Source.BZP, new, tmp_path / "old.jsonl.gz")


def test_partition_writes_meta_trailer_and_old_file_without_meta_reconciles(tmp_path):
    from public_spend import fetch, tally

    land(tmp_path, Source.BZP, PARTITIONS[:1], lambda partition: [])
    path = partition_path(tmp_path, Source.BZP, PARTITIONS[0])
    assert rows(path) == [
        {
            "kind": "meta",
            "filter_version": privacy.FILTER_VERSION,
            "parser_version": fetch.USER_AGENT,
        }
    ]
    fresh = tally.tally(path, Source.BZP)
    assert (fresh.kept, fresh.filter_version, fresh.parser_version) == (
        0,
        privacy.FILTER_VERSION,
        fetch.USER_AGENT,
    )

    legacy = tmp_path / "legacy.jsonl.gz"
    lines = [
        {"kind": "counter", "fields": {"counter": "listed_notices", "count": 1}},
        {"kind": "counter", "fields": {"counter": "result_notices", "count": 1}},
        {"kind": "award", "fields": {"winner_name": "Testowa sp. z o.o."}},
    ]
    with gzip.open(legacy, "wt", encoding="utf-8") as handle:
        for line in lines:
            handle.write(json.dumps(line) + "\n")
    old = tally.tally(legacy, Source.BZP)
    assert (old.kept, old.reconciles, old.filter_version, old.parser_version) == (
        1,
        True,
        None,
        None,
    )
