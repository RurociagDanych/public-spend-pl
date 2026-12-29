"""Originals of BZP and TED: kept on request only, whole, private, and enough for a rebuild."""

import base64
import contextlib
import dataclasses
import gzip
import json
import os
from collections import namedtuple
from datetime import date

import pytest
import test_bzp
import test_ted

from public_spend import __main__ as cli
from public_spend import originals
from public_spend.bzp import collect as bzp
from public_spend.fetch import Client
from public_spend.landing import Partition, partition_path, source_lock
from public_spend.pipeline import __main__ as command
from public_spend.pipeline import backfill
from public_spend.pipeline import daily as pipeline
from public_spend.privacy import Source
from public_spend.tally import tally
from public_spend.ted import collect as ted

DAY = date(2026, 1, 5)
PARTITION = Partition.of_day(DAY)
PERSON = "Anna Testowa"
BOTH = pytest.mark.parametrize("source", [Source.BZP, Source.TED])
Usage = namedtuple("Usage", "total used free")


def latin():
    """An XML notice whose bytes are not UTF-8."""
    text = test_ted.notice().decode().replace("Delta Testowa", "Żółta Testowa")
    return ('<?xml version="1.0" encoding="ISO-8859-2"?>' + text).encode("iso-8859-2")


# A lone surrogate is valid JSON, but UTF-8 cannot hold it.
BZP_NOTICES = [test_bzp.multi(), test_bzp.contract(orderObject="Zażółć \ud800\u2028")]
TED_NOTICES = {"123-2026": test_ted.notice(), "00000124-2026": latin()}


def bzp_api(**options):
    return test_bzp.Api(*BZP_NOTICES, **options)


def ted_api(members=TED_NOTICES):
    files = [(f"{int(n.split('-')[0]):08d}_2026.xml", body) for n, body in members.items()]
    return test_ted.Ted(*TED_NOTICES, packed=test_ted.package(*files)).send


GOOD = {Source.BZP: bzp_api, Source.TED: ted_api}
INCOMPLETE = {
    Source.BZP: lambda: bzp_api(stats={bzp.RESULT: 2, bzp.CONTRACT: 1}),
    Source.TED: lambda: ted_api({"123-2026": test_ted.notice()}),
}


def no_sleep(seconds):
    pass


@pytest.fixture
def keep(monkeypatch):
    monkeypatch.setenv(originals.ORIGINALS_ENV, "keep")


def fetch(data_dir, source, transport=None):
    """Land the day as the daily run does; return the report lines."""
    lines: list[str] = []
    client = Client(source, transport=transport or GOOD[source](), sleep=no_sleep)
    pipeline.fetch_partitions(data_dir, source, [PARTITION], client, lines.append, set())
    return lines


def kept(data_dir, source):
    return originals.originals_path(data_dir, source, DAY)


def landed(data_dir, source):
    return partition_path(data_dir, source, PARTITION)


def rebuild(data_dir, source, monkeypatch, first=DAY):
    """Run the command with every request refused; return the exit status and the requests."""
    sent = []

    def refuse(self, url, data):
        sent.append(url)
        raise AssertionError("a rebuild sends no request")

    with monkeypatch.context() as patch:
        patch.setattr(Client, "_send", refuse)
        patch.setenv(cli.DATA_DIR_ENV, str(data_dir))
        status = command.main(
            ["rebuild", "--source", source.value, "--from", str(first), "--to", str(DAY)]
        )
    return status, sent


@BOTH
@pytest.mark.parametrize("value", [None, "", "1", "KEEP"])
def test_nothing_is_written_unless_asked_for(tmp_path, monkeypatch, source, value):
    monkeypatch.delenv(originals.ORIGINALS_ENV, raising=False)
    if value is not None:
        monkeypatch.setenv(originals.ORIGINALS_ENV, value)
    fetch(tmp_path, source)
    assert landed(tmp_path, source).exists()
    assert not (tmp_path / "originals").exists()


@pytest.mark.parametrize("run", ["single", "daily", "backfill"])
@BOTH
def test_every_command_keeps_the_notices_as_received(tmp_path, monkeypatch, keep, source, run):
    def client(asked):
        return Client(asked, transport=GOOD[asked](), sleep=no_sleep)

    if run == "single":
        job = dataclasses.replace(cli.JOBS[source], partitions=lambda: [PARTITION])
        monkeypatch.setitem(cli.JOBS, source, job)
        monkeypatch.setattr(cli, "Client", client)
        monkeypatch.setenv(cli.DATA_DIR_ENV, str(tmp_path))
        assert cli.main([source.value]) == 0
    elif run == "daily":
        fetch(tmp_path, source)
    else:
        monkeypatch.setattr(backfill, "Client", client)
        backfill.backfill(
            tmp_path, DAY, DAY, lambda line: None, sources=(source,), sleep=no_sleep
        )

    # Not beside the staged landing files of the backfill, but in the one place.
    assert list(tmp_path.rglob("originals/*/*")) == [kept(tmp_path, source)]
    with gzip.open(kept(tmp_path, source), "rt", encoding="utf-8") as text:
        lines = [json.loads(line) for line in text]
    if source == Source.BZP:
        assert [line["notice"] for line in lines] == BZP_NOTICES
        assert [line["type"] for line in lines] == [n["noticeType"] for n in BZP_NOTICES]
    else:
        plain, other = lines
        assert plain == {"publication_number": "123-2026", "xml": test_ted.notice().decode()}
        assert other["publication_number"] == "00000124-2026"
        assert base64.b64decode(other["xml_base64"]) == latin()


@BOTH
def test_a_rebuild_gives_the_fetched_landing_file_without_a_request(
    tmp_path, monkeypatch, capsys, keep, source
):
    fetch(tmp_path, source)
    fetched = landed(tmp_path, source).read_bytes()
    landed(tmp_path, source).unlink()

    status, sent = rebuild(tmp_path, source, monkeypatch, first=date(2026, 1, 4))

    assert (status, sent) == (0, [])
    assert landed(tmp_path, source).read_bytes() == fetched
    # A day without originals is listed and gets no file.
    assert capsys.readouterr().out.splitlines() == [
        f"{source} 2026-01-04: no originals, left alone",
        f"{source} 2026-01-05: written",
    ]
    assert len(list((tmp_path / "landing" / source).glob("*.gz"))) == 1


@pytest.mark.parametrize("stated", [1, 3], ids=["repaired", "wrong"])
def test_a_rebuild_keeps_the_count_error_the_statistics_had(tmp_path, monkeypatch, keep, stated):
    known = {bzp.RESULT: (1, 3), bzp.CONTRACT: (1, 1)}
    monkeypatch.setattr(bzp, "KNOWN_COUNT_ERRORS", {DAY: known})
    fetch(tmp_path, Source.BZP, bzp_api(stats={bzp.RESULT: stated, bzp.CONTRACT: 1}))
    fetched = landed(tmp_path, Source.BZP).read_bytes()
    assert (b"source_count_excess" in gzip.decompress(fetched)) == (stated == 3)

    landed(tmp_path, Source.BZP).unlink()
    assert rebuild(tmp_path, Source.BZP, monkeypatch) == (0, [])
    assert landed(tmp_path, Source.BZP).read_bytes() == fetched


def test_changes_are_kept_and_a_day_kept_before_them_still_rebuilds(tmp_path, monkeypatch, keep):
    monkeypatch.setattr(bzp, "CHANGES_FROM", DAY)
    moved = test_bzp.change(test_bzp.MOVED, publicationDate="2026-01-05T08:00:00Z")
    fetch(tmp_path, Source.BZP, test_bzp.Api(*BZP_NOTICES, moved))
    fetched = landed(tmp_path, Source.BZP).read_bytes()
    assert b"deadline_change" in gzip.decompress(fetched)
    assert rebuild(tmp_path, Source.BZP, monkeypatch) == (0, [])
    assert landed(tmp_path, Source.BZP).read_bytes() == fetched
    listed = tally(landed(tmp_path, Source.BZP), Source.BZP).source

    path = kept(tmp_path, Source.BZP)
    lines = gzip.decompress(path.read_bytes()).splitlines(keepends=True)
    assert json.loads(lines[-1])["type"] == bzp.CHANGE
    path.write_bytes(gzip.compress(b"".join(lines[:-1])))
    assert rebuild(tmp_path, Source.BZP, monkeypatch) == (0, [])
    assert b"change" not in gzip.decompress(landed(tmp_path, Source.BZP).read_bytes())
    found = tally(landed(tmp_path, Source.BZP), Source.BZP)
    assert (found.source, found.reconciles) == (listed, True) == (2, True)


def test_a_day_without_notices_is_kept_and_rebuilt(tmp_path, monkeypatch, keep):
    fetch(tmp_path, Source.BZP, test_bzp.Api())
    fetched = landed(tmp_path, Source.BZP).read_bytes()
    landed(tmp_path, Source.BZP).unlink()
    assert rebuild(tmp_path, Source.BZP, monkeypatch) == (0, [])
    assert landed(tmp_path, Source.BZP).read_bytes() == fetched


@BOTH
def test_a_parser_error_loses_no_originals_and_a_rebuild_repairs_the_day(
    tmp_path, monkeypatch, capsys, keep, source
):
    def broken(notice):
        raise ValueError(PERSON)

    with monkeypatch.context() as patch:
        patch.setattr(ted, "parse_notice", broken)
        patch.setattr(bzp, "parse_result", broken)
        with contextlib.suppress(ValueError):
            fetch(tmp_path, source)
        assert not landed(tmp_path, source).exists() and kept(tmp_path, source).exists()
        assert rebuild(tmp_path, source, monkeypatch)[0] == 1
    assert PERSON not in "".join(capsys.readouterr())
    assert not landed(tmp_path, source).exists()

    assert rebuild(tmp_path, source, monkeypatch)[0] == 0
    assert landed(tmp_path, source).exists()


@BOTH
def test_an_incomplete_day_stores_nothing_and_keeps_the_older_file(tmp_path, keep, source):
    fetch(tmp_path, source, INCOMPLETE[source]())
    assert not kept(tmp_path, source).exists()

    fetch(tmp_path, source)
    before = kept(tmp_path, source).read_bytes()
    assert "not written" in fetch(tmp_path, source, INCOMPLETE[source]())[0]
    assert kept(tmp_path, source).read_bytes() == before


def test_a_refetch_replaces_the_older_file(tmp_path, keep):
    fetch(tmp_path, Source.BZP, test_bzp.Api(test_bzp.contract()))
    before = kept(tmp_path, Source.BZP).read_bytes()
    fetch(tmp_path, Source.BZP)
    assert kept(tmp_path, Source.BZP).read_bytes() != before
    assert len(gzip.decompress(kept(tmp_path, Source.BZP).read_bytes()).splitlines()) == 2


def test_only_the_owner_can_read_whatever_the_umask(tmp_path, keep):
    (tmp_path / "originals").mkdir(mode=0o755)
    before = os.umask(0)
    try:
        fetch(tmp_path, Source.BZP)
    finally:
        os.umask(before)
    path = kept(tmp_path, Source.BZP)
    modes = [entry.stat().st_mode & 0o777 for entry in (path, path.parent, path.parent.parent)]
    assert modes == [0o600, 0o700, 0o700]


@BOTH
def test_a_low_disk_skips_the_originals_and_lands_the_day(tmp_path, monkeypatch, keep, source):
    fetch(tmp_path, source)
    before = kept(tmp_path, source).read_bytes()
    landed(tmp_path, source).unlink()
    monkeypatch.setattr(originals.shutil, "disk_usage", lambda path: Usage(0, 0, 5e9 - 1))
    monkeypatch.setattr(originals, "replacing", None)

    assert fetch(tmp_path, source) == [
        f"{source} 2026-01-05: originals not kept: less than 5 GB free",
        f"{source} 2026-01-05: written",
    ]
    assert landed(tmp_path, source).exists() and kept(tmp_path, source).read_bytes() == before


def test_a_failed_write_lands_the_day_and_quotes_nothing(tmp_path, monkeypatch, keep):
    def full(path, *, private):
        raise OSError(PERSON)

    monkeypatch.setattr(originals, "replacing", full)
    assert fetch(tmp_path, Source.BZP) == [
        "bzp 2026-01-05: originals not kept: OSError",
        "bzp 2026-01-05: written",
    ]


@pytest.mark.parametrize("damage", [lambda b: b[:-20], lambda b: b"x" + b, lambda b: b""])
def test_a_damaged_file_fails_its_day_and_leaves_the_landing_file(
    tmp_path, monkeypatch, capsys, keep, damage
):
    fetch(tmp_path, Source.BZP)
    before = landed(tmp_path, Source.BZP).read_bytes()
    path = kept(tmp_path, Source.BZP)
    path.write_bytes(damage(path.read_bytes()))

    status, sent = rebuild(tmp_path, Source.BZP, monkeypatch)

    assert (status, sent) == (1, [])
    assert landed(tmp_path, Source.BZP).read_bytes() == before
    assert PERSON not in "".join(capsys.readouterr())


def test_a_day_waiting_in_the_backfill_is_not_published_by_a_rebuild(
    tmp_path, monkeypatch, capsys, keep
):
    fetch(tmp_path, Source.BZP)
    staged = landed(tmp_path / "backfill", Source.BZP)
    staged.parent.mkdir(parents=True)
    landed(tmp_path, Source.BZP).rename(staged)
    assert rebuild(tmp_path, Source.BZP, monkeypatch) == (0, [])
    assert "waits in the backfill" in capsys.readouterr().out
    assert staged.exists() and not landed(tmp_path, Source.BZP).exists()


def test_a_rebuild_waits_for_no_other_run_and_needs_one_source(tmp_path, monkeypatch, keep):
    fetch(tmp_path, Source.BZP)
    with source_lock(tmp_path, Source.BZP):
        assert rebuild(tmp_path, Source.BZP, monkeypatch) == (6, [])
    with pytest.raises(SystemExit):
        command.main(["rebuild"])


def test_the_rest_of_a_killed_write_is_removed_by_the_next_run(tmp_path, keep):
    fetch(tmp_path, Source.BZP)
    rest = kept(tmp_path, Source.BZP).with_name(".2026-01-04.jsonl.gz.tmp")
    rest.touch()
    with source_lock(tmp_path, Source.BZP):
        assert not rest.exists() and kept(tmp_path, Source.BZP).exists()


def test_a_rest_that_cannot_be_removed_does_not_stop_landing(tmp_path, keep):
    # A directory stands for any path that unlink refuses, also when the tests run as root.
    kept(tmp_path, Source.BZP).with_name(".2026-01-04.jsonl.gz.tmp").mkdir(parents=True)
    assert fetch(tmp_path, Source.BZP) == ["bzp 2026-01-05: written"]
