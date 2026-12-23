"""Identifiers of landed KRS companies reach the collectors of every run path."""

from datetime import date

from test_backfill import FIRST, Fake, run
from test_pipeline import Sources, _daily

from public_spend import __main__ as cli
from public_spend import privacy
from public_spend.krs.known import known_ids
from public_spend.landing import Partition, partition_path, write_partition
from public_spend.privacy import Source

NIP, REGON = "0000000017", "990000000"


def land_company(data_dir, form="SPÓŁDZIELNIA", name="Testowa Spółdzielnia", **numbers):
    partition = Partition.of_day(date(2026, 1, 1))
    path = partition_path(data_dir, Source.KRS, partition)
    path.parent.mkdir(parents=True, exist_ok=True)
    company = {"krs": "0009000000", "name": name, "legal_form": form, "nip": NIP, "regon": REGON}
    lookup = {"krs": "0009000001", "outcome": "not_found"}
    built = privacy.krs_company(company | numbers), privacy.krs_lookup(lookup)
    items = [*built, privacy.krs_company({})]
    write_partition(path, Source.KRS, partition, items)


def test_only_companies_of_an_entity_form_are_known(tmp_path):
    assert known_ids(tmp_path) == set()
    land_company(tmp_path)
    assert known_ids(tmp_path) == {NIP, REGON}
    # Stored for its name, but the register form does not show an entity.
    land_company(tmp_path, "SPÓŁKA PARTNERSKA", "Testowa sp. z o.o.")
    assert known_ids(tmp_path) == set()


def test_every_run_path_passes_the_known_companies(tmp_path, monkeypatch):
    land_company(tmp_path)

    backfilled = Fake(monkeypatch)
    run(tmp_path)
    assert backfilled.known == {NIP, REGON}

    daily = Sources(monkeypatch)
    _daily(tmp_path, daily)
    assert {source for source, _ in daily.known} == {Source.TED, Source.BZP, Source.EU_FUNDS}
    assert all(known == {NIP, REGON} for _, known in daily.known)

    seen = []
    job = cli.Job(
        lambda: [Partition.of_day(FIRST)],
        lambda client, partition, known_ids: seen.append(known_ids) or iter(()),
    )
    monkeypatch.setitem(cli.JOBS, Source.TED, job)
    monkeypatch.setattr(cli, "check", lambda *args: None)
    monkeypatch.setenv(cli.DATA_DIR_ENV, str(tmp_path))
    assert cli.main(["ted", "--replace"]) == 0
    assert seen == [{NIP, REGON}]


def test_a_zero_placeholder_is_not_a_known_number(tmp_path):
    land_company(tmp_path, nip="0000000000")
    assert known_ids(tmp_path) == {REGON}
