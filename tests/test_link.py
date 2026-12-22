"""The link built by dbt over artificial landing files."""

from datetime import date

import duckdb
import pytest

from public_spend import privacy
from public_spend.landing import Partition, land
from public_spend.link.build import DATABASE, build
from public_spend.link.report import link_report
from public_spend.privacy import Record, Source

DAY = date(2026, 1, 5)
ZOO = "SPÓŁKA Z OGRANICZONĄ ODPOWIEDZIALNOŚCIĄ"


def _checked(stem: str, weights: tuple[int, ...]) -> str:
    """The first number from ``stem`` on whose check digit exists."""
    for number in range(int(stem), int(stem) + 100):
        digits = f"{number:0{len(stem)}d}"
        check = sum(int(d) * w for d, w in zip(digits, weights, strict=True)) % 11
        if check < 10:
            return f"{digits}{check}"
    raise AssertionError(stem)


def nip(number: int) -> str:
    return _checked(f"000{number:04d}00", (6, 5, 7, 2, 3, 4, 5, 6, 7))


def regon(number: int) -> str:
    return _checked(f"99{number:04d}00", (8, 9, 2, 3, 4, 5, 6, 7))


def padded_regon() -> tuple[str, str]:
    """A 9 digit REGON whose padding with five zeros is a valid 14 digit one."""
    weights = (2, 4, 8, 5, 0, 9, 7, 3, 6, 1, 2, 4, 8)
    for number in range(100, 1000):
        short = regon(number)
        total = sum(int(d) * w for d, w in zip(f"{short}0000", weights, strict=True))
        if total % 11 % 10 == 0:
            return short, f"{short}00000"
    raise AssertionError("no padded REGON")


def krs(number: int) -> str:
    return f"{9000000 + number:010d}"


# number: (register name, legal form, NIP, REGON)
COMPANIES = {
    1: (f"ALFA TESTOWA {ZOO}", ZOO, nip(1), regon(1)),
    2: (f"BETA TESTOWA {ZOO}", ZOO, nip(2), regon(2)),
    3: ('"GAMMA - TEST" SPÓŁKA AKCYJNA', "SPÓŁKA AKCYJNA", nip(3), None),
    4: (f"DELTA TESTOWA {ZOO}", ZOO, nip(4), None),
    5: (f"DELTA TESTOWA {ZOO}", ZOO, nip(5), None),
    6: (f"EPSILON TESTOWY {ZOO} SPÓŁKA KOMANDYTOWA", "SPÓŁKA KOMANDYTOWA", nip(6), None),
    7: ("FUNDACJA TESTOWA ZETA", "FUNDACJA", None, None),
    8: (f"ETA TESTOWA {ZOO} W LIKWIDACJI", ZOO, nip(8), None),
    9: (f"THETA TESTOWA {ZOO}", ZOO, nip(9), None),
    10: (f"JOTA TESTOWA {ZOO}", ZOO, nip(10), None),
    11: (f"KAPPA TESTOWA {ZOO}", ZOO, nip(10), None),
    13: (f"LAMBDA TESTOWA {ZOO}", ZOO, None, padded_regon()[0]),
}

# case: (name, NIP, REGON, state, method, company number)
CASES = {
    "nip": ("Inna Nazwa sp. z o.o.", nip(1), None, "confirmed", "nip", 1),
    "regon": ("Inna Nazwa sp. z o.o.", None, regon(1), "confirmed", "regon", 1),
    "both": ("Alfa Testowa sp. z o.o.", nip(1), regon(1), "confirmed", "nip_regon", 1),
    "conflict": (
        "Alfa Testowa sp. z o.o.", nip(1), regon(2), "ambiguous", "identifier_conflict", 0
    ),
    "other_regon": ("Alfa sp. z o.o.", nip(1), regon(50), "ambiguous", "identifier_conflict", 0),
    "shared_nip": ("Jota sp. z o.o.", nip(10), None, "ambiguous", "identifier_shared", 0),
    "name": ("Alfa Testowa Sp. z o.o.", None, None, "probable", "name_form", 1),
    "name_dashes": ("„Gamma-Test” S.A.", None, None, "probable", "name_form", 3),
    "name_two_forms": (
        "Epsilon Testowy sp. z o.o. sp.k.", None, None, "probable", "name_form", 6
    ),
    "name_opening": ("Fundacja Testowa Zeta", None, None, "probable", "name_form", 7),
    "name_status": ("Eta Testowa sp z o o", None, None, "probable", "name_form", 8),
    "name_shared": ("Delta Testowa sp. z o.o.", None, None, "ambiguous", "name_shared", 0),
    "name_other_nip": (
        "Theta Testowa sp. z o.o.", nip(60), None, "ambiguous", "name_identifier_conflict", 0
    ),
    "other_form": ("Alfa Testowa S.A.", None, None, "absent", "none", 0),
    "near_name": ("Alfa Testow sp. z o.o.", None, None, "absent", "none", 0),
    "unknown_nip": ("Nieznana sp. z o.o.", nip(61), None, "absent", "none", 0),
}


def _company(number: int) -> Record:
    name, form, own_nip, own_regon = COMPANIES[number]
    return privacy.krs_company(
        {"krs": krs(number), "name": name, "legal_form": form, "nip": own_nip, "regon": own_regon}
    )


def _award(name: str, own_nip: str | None, own_regon: str | None, number: int, **extra) -> Record:
    return privacy.ted_award(
        {
            "publication_number": f"{number}-2026",
            "published_on": DAY,
            "value": "10.50",
            "buyer": {"name": "Gmina Testowa", "country": "POL"},
            "winner": {"name": name, "nip": own_nip, "regon": own_regon, "country": "POL"},
            **extra,
        }
    )


def _project(number: int, name: str) -> Record:
    return privacy.eu_funds_project(
        {"contract_number": f"TEST/000{number}", "beneficiary": {"name": name}}
    )


def _land(data_dir, source: Source, partition: Partition, items: list) -> None:
    assert all(type(item) is Record for item in items)
    land(data_dir, source, [partition], lambda _: items)


AWARD = {
    "notice_number": "2026/BZP 00000002",
    "contract_notice_number": "2026/BZP 00000001",
    "published_on": DAY,
    "buyer": {"name": "Gmina Testowa"},
    "winner": {"name": "Inna sp. z o.o.", "regon": padded_regon()[1]},
}


@pytest.fixture(scope="module")
def data_dir(tmp_path_factory):
    path = tmp_path_factory.mktemp("link")
    # Company 9 is gone by the second answer, so the older row must not count.
    for day, items in (
        (date(2026, 1, 1), [_company(n) for n in COMPANIES] + [_removed(12)]),
        (date(2026, 1, 2), [_removed(9, "error"), _company(1)]),
    ):
        batch = privacy.krs_batch({"retrieved_on": day, "requests": 1, "seconds": 1})
        _land(path, Source.KRS, Partition.of_day(day), [*items, batch])
    awards = [
        _award(name, own_nip, own_regon, number)
        for number, (name, own_nip, own_regon, *_) in enumerate(CASES.values(), 1)
    ]
    awards.append(_award("Nowa sp. z o.o.", None, None, 99, changes_notice="1-2026"))
    awards += [
        _award("Nowa sp. z o.o.", None, None, 99, framework=True, lot_number=1, tender_id=key)
        for key in ("TEN-0001", "TEN-0002")
    ]
    _land(path, Source.TED, Partition.of_day(DAY), [*awards, awards[0]])
    notice = privacy.bzp_notice(
        {
            "notice_number": "2026/BZP 00000001",
            "notice_type": "ContractNotice",
            "published_on": DAY,
            "buyer": {"name": "Gmina Testowa", "nip": nip(2)},
        }
    )
    award = privacy.bzp_award(AWARD)
    _land(path, Source.BZP, Partition.of_day(DAY), [notice, award])
    # The day before returns the same notices again, and a result under a later number.
    again = privacy.bzp_award({**AWARD, "notice_number": "2026/BZP 00000003"})
    _land(path, Source.BZP, Partition.of_day(date(2026, 1, 4)), [notice, award, again])
    for data_date, name in ((date(2026, 1, 1), "Stara"), (date(2026, 2, 1), "Alfa Testowa")):
        _land(
            path,
            Source.EU_FUNDS,
            Partition.of_resource(1, 2, data_date),
            [_project(1, f"{name} sp. z o.o.")],
        )
    # Two files of one date: the higher resource id is newer, though not the higher text.
    for resource, name in ((9, "Alfa Testowa"), (10, "Beta Testowa")):
        _land(
            path,
            Source.EU_FUNDS,
            Partition.of_resource(3, resource, DAY),
            [_project(2, f"{name} sp. z o.o.")],
        )
    assert build(path, quiet=True), "a model or a dbt test failed"
    return path


def _removed(number: int, outcome: str = "not_found") -> Record:
    return privacy.krs_lookup({"krs": krs(number), "outcome": outcome})


def _rows(data_dir, query: str) -> list[tuple]:
    with duckdb.connect(data_dir / DATABASE, read_only=True) as connection:
        return connection.execute(query).fetchall()


def test_each_case_gets_its_state_method_and_company(data_dir):
    linked = {
        row[0]: row[1:]
        for row in _rows(
            data_dir,
            "select publication_number, state, method, confirmed_krs, probable_krs "
            "from party_link join stg_ted_award using (row_id) "
            "where source = 'ted' and role = 'winner'",
        )
    }
    for number, (case, (*_, state, method, company)) in enumerate(CASES.items(), 1):
        expected = (
            state,
            method,
            krs(company) if state == "confirmed" else None,
            krs(company) if state == "probable" else None,
        )
        assert linked[f"{number}-2026"] == expected, case


def test_every_source_is_staged_and_only_the_newest_list_counts(data_dir):
    rows = _rows(
        data_dir,
        "select source, record, role, state, coalesce(confirmed_krs, probable_krs) "
        "from party_link where source <> 'ted' order by all",
    )
    assert rows == [
        ("bzp", "award", "buyer", "absent", None),
        ("bzp", "award", "buyer", "absent", None),
        ("bzp", "award", "winner", "confirmed", krs(13)),
        ("bzp", "award", "winner", "confirmed", krs(13)),
        ("bzp", "contract_notice", "buyer", "confirmed", krs(2)),
        ("eu_funds", "project", "beneficiary", "probable", krs(1)),
        ("eu_funds", "project", "beneficiary", "probable", krs(2)),
    ]


def test_a_changed_notice_is_marked_superseded(data_dir):
    query = "select publication_number from stg_ted_award where superseded"
    assert _rows(data_dir, query) == [("1-2026",)]


def test_a_sum_skips_superseded_rows_and_repeated_framework_values(data_dir):
    query = (
        "select publication_number, count(value), count(countable_value) from stg_ted_award "
        "where publication_number in ('1-2026', '99-2026') group by all order by all"
    )
    assert _rows(data_dir, query) == [("1-2026", 1, 0), ("99-2026", 3, 2)]


def test_a_repeated_result_is_superseded_and_repeated_rows_count_once(data_dir):
    query = "select notice_number, superseded from stg_bzp_award order by all"
    assert _rows(data_dir, query) == [("2026/BZP 00000002", True), ("2026/BZP 00000003", False)]
    query = "select count(*) from stg_ted_award where publication_number = '1-2026'"
    assert _rows(data_dir, query) == [(1,)]


def test_a_company_the_register_no_longer_returns_is_not_a_candidate(data_dir):
    assert _rows(data_dir, "select count(*) from stg_krs_company") == [(len(COMPANIES),)]


def test_report_counts_each_state_without_names(data_dir):
    report = link_report(data_dir)
    assert "eu_funds project beneficiary: 2; confirmed 0 (0.0%), probable 2 (100.0%)" in report
    assert "Testow" not in report
