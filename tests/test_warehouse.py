"""The link and the marts built by dbt over artificial landing files."""

from datetime import date

import duckdb
import pytest

from public_spend import privacy
from public_spend.landing import Partition, land
from public_spend.link.report import link_report
from public_spend.marts import build as marts_build
from public_spend.marts.build import DATABASE, build
from public_spend.marts.publish import ALLOWED, PUBLISHED, UnexpectedColumns
from public_spend.privacy import MASKED, Drop, Reason, Record, Source

DAY = date(2026, 1, 5)
PROCEDURE = "-".join(("0" * 8, "0000", "4000", "8000", "0" * 11 + "{}"))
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


def _project(number: int, name: str, value: str) -> Record:
    return privacy.eu_funds_project(
        {
            "contract_number": f"TEST/000{number}",
            "beneficiary": {"name": name},
            "value": value,
            "currency": "PLN",
            "started_on": DAY,
        }
    )


def _contract_award(number: int, winners: list[tuple[str, int]], **extra) -> list[Record]:
    """The TED rows of one tender of buyer 70; only the first winner carries the value."""
    shared = {
        "publication_number": f"{number}-2026",
        "published_on": DAY,
        "concluded_on": DAY,
        "currency": "PLN",
        "tender_id": "TEN-0001",
        "lot_number": 1,
        "buyer": {"name": "Gmina Przykładowa", "nip": nip(70), "country": "POL"},
        **extra,
    }
    return [
        privacy.ted_award(
            shared
            | {"value": extra.get("value") if position == 0 else None}
            | {"winner": {"name": name, "nip": nip(company), "country": "POL"}}
        )
        for position, (name, company) in enumerate(winners)
    ]


def _bzp_copy(number: int, **extra) -> Record:
    """A BZP result of buyer 70 for company 1."""
    return privacy.bzp_award(
        {
            "notice_number": f"2026/BZP 000000{number}",
            "published_on": DAY,
            "concluded_on": DAY,
            "lot_number": 1,
            "value": "500",
            "currency": "PLN",
            "buyer": {"name": "Gmina Przykładowa", "nip": nip(70)},
            "winner": {"name": "Alfa sp. z o.o.", "nip": nip(1)},
            **extra,
        }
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
    shared = {"framework": True, "lot_number": 1, "currency": "PLN"}
    awards += [
        _award("Nowa sp. z o.o.", None, None, 99, tender_id=key, **shared)
        for key in ("TEN-0001", "TEN-0002")
    ]
    alfa, beta = ("Alfa sp. z o.o.", 1), ("Beta sp. z o.o.", 2)
    contracts = [
        *_contract_award(201, [alfa], value="500"),
        # One company under two organisation numbers of the notice.
        *_contract_award(202, [beta, beta], value="70", tenderers=2),
        *_contract_award(203, [alfa, beta], value="30", tenderers=2),
        *_contract_award(204, [alfa], value="1000000000.01"),
        # A later notice lists the contract of 205 again.
        *_contract_award(205, [beta], value="90", procedure_id=PROCEDURE.format(1)),
        *_contract_award(
            206, [beta], value="90", procedure_id=PROCEDURE.format(1), published_on=date(2026, 1, 6)
        ),
        # Another procedure with the same price and day is another contract.
        *_contract_award(207, [beta], value="90", procedure_id=PROCEDURE.format(2)),
    ]
    _land(path, Source.TED, Partition.of_day(DAY), [*awards, *contracts, awards[0]])
    _land(path, Source.TED, Partition.of_day(date(2026, 1, 6)), [])
    notice = privacy.bzp_notice(
        {
            "notice_number": "2026/BZP 00000001",
            "notice_type": "ContractNotice",
            "published_on": DAY,
            "buyer": {"name": "Gmina Testowa", "nip": nip(2)},
        }
    )
    award = privacy.bzp_award(AWARD)
    # The first repeats TED 201; the second was signed on another day, so it is another contract.
    copies = [_bzp_copy(11), _bzp_copy(12, concluded_on=date(2026, 1, 6))]
    person = {"name": "Anna Testowa", "nip": nip(1), "regon": COMPANIES[1][3]}
    masked = [
        # Two persons win one lot at one price: two awards. The one of 13 has a masked buyer.
        _bzp_copy(14, winner=person, value="40"),
        _bzp_copy(14, winner=person, value="40"),
        _bzp_copy(13, winner=person, buyer=person, value="7"),
    ]
    land(
        path,
        Source.BZP,
        [Partition.of_day(DAY)],
        lambda _: [notice, award, *copies, *masked, Drop(Source.BZP, Reason.MALFORMED)],
    )
    # The day before returns the same notices again, and a result under a later number.
    again = privacy.bzp_award({**AWARD, "notice_number": "2026/BZP 00000003"})
    _land(path, Source.BZP, Partition.of_day(date(2026, 1, 4)), [notice, award, again])
    for data_date, name in ((date(2026, 1, 1), "Stara"), (date(2026, 2, 1), "Alfa Testowa")):
        _land(
            path,
            Source.EU_FUNDS,
            Partition.of_resource(1, 2, data_date),
            [_project(1, f"{name} sp. z o.o.", "20000000000")],
        )
    # Two files of one date: the higher resource id is newer, though not the higher text.
    for resource, name in ((9, "Alfa Testowa"), (10, "Beta Testowa")):
        _land(
            path,
            Source.EU_FUNDS,
            Partition.of_resource(3, resource, DAY),
            [_project(2, f"{name} sp. z o.o.", "2000000000"), _project(3, "Jan Testowy", "5")],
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
        "from party_link join stg_party using (party_id, source, record, role, row_id) "
        f"where source <> 'ted' and name <> '{MASKED}' and row_id not in "
        "(select row_id from stg_bzp_award where buyer_nip is not null) order by all",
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


def test_row_ids_follow_the_content_so_every_build_gives_the_same_ids(data_dir):
    query = (
        "select publication_number from stg_ted_award where row_id like '2026-01-05:%' "
        "order by split_part(row_id, ':', 2)::int"
    )
    numbers = [number for (number,) in _rows(data_dir, query)]
    assert numbers == sorted(numbers)


def test_a_changed_notice_is_marked_superseded(data_dir):
    query = "select publication_number from stg_ted_award where superseded"
    assert _rows(data_dir, query) == [("1-2026",)]


def test_a_repeated_result_is_superseded_and_repeated_rows_count_once(data_dir):
    query = (
        "select notice_number, superseded from stg_bzp_award where buyer_nip is null "
        "and notice_number < '2026/BZP 00000009' order by all"
    )
    assert _rows(data_dir, query) == [("2026/BZP 00000002", True), ("2026/BZP 00000003", False)]
    query = "select count(*) from stg_ted_award where publication_number = '1-2026'"
    assert _rows(data_dir, query) == [(1,)]


def test_a_company_the_register_no_longer_returns_is_not_a_candidate(data_dir):
    assert _rows(data_dir, "select count(*) from stg_krs_company") == [(len(COMPANIES),)]


def test_report_counts_each_state_without_names(data_dir):
    report = link_report(data_dir)
    assert "eu_funds project beneficiary: 3; confirmed 0 (0.0%), probable 2 (66.7%)" in report
    assert "Testow" not in report


def _published(data_dir, query: str) -> list[tuple]:
    with duckdb.connect(data_dir / PUBLISHED, read_only=True) as connection:
        return connection.execute(query).fetchall()


def test_the_published_file_holds_the_allowed_columns_only(data_dir):
    query = (
        "select table_name, list(column_name order by column_index) from duckdb_columns() "
        "where not internal group by table_name"
    )
    assert dict(_published(data_dir, query)) == {k: list(v) for k, v in ALLOWED.items()}


def test_each_award_is_summed_once_or_says_why_not(data_dir):
    query = (
        "select notice_number, winner_name, value::int, value_status, joint_bid from award "
        "where notice_number like '20_-2026' and notice_number <> '204-2026' "
        "or notice_number like '2026/BZP 0000001_' and winner_krs is not null order by all"
    )
    assert _published(data_dir, query) == [
        ("201-2026", "Alfa sp. z o.o.", 500, "counted", False),
        ("202-2026", "Beta sp. z o.o.", 70, "counted", False),
        ("2026/BZP 00000011", "Alfa sp. z o.o.", 500, "also_in_ted", False),
        ("2026/BZP 00000012", "Alfa sp. z o.o.", 500, "counted", False),
        ("203-2026", "Alfa sp. z o.o.", 30, "counted", True),
        ("203-2026", "Beta sp. z o.o.", None, "joint_partner", True),
        ("205-2026", "Beta sp. z o.o.", 90, "repeated", False),
        ("206-2026", "Beta sp. z o.o.", 90, "counted", False),
        ("207-2026", "Beta sp. z o.o.", 90, "counted", False),
    ]
    query = (
        "select value_status, value is not null, summable_value from award "
        "where notice_number in ('99-2026', '204-2026') order by all"
    )
    assert _published(data_dir, query) == [
        ("framework", True, None),
        ("framework", True, None),
        # The fixture's correcting row has no currency, so it cannot be added up.
        ("no_value", True, None),
        ("out_of_range", True, None),
    ]


def test_masked_parties_count_in_totals_and_are_linked_to_nothing(data_dir):
    query = (
        "select notice_number, buyer_id, winner_name, winner_krs, summable_value::int "
        f"from award where winner_name = '{MASKED}' order by all"
    )
    assert _published(data_dir, query) == [
        ("2026/BZP 00000013", "masked", MASKED, None, 7),
        ("2026/BZP 00000014", f"nip:{nip(70)}", MASKED, None, 40),
        ("2026/BZP 00000014", f"nip:{nip(70)}", MASKED, None, 40),
    ]
    query = "select name, nip, regon, krs, awards from buyer where buyer_id = 'masked'"
    assert _published(data_dir, query) == [(MASKED, None, None, None, 1)]
    linked = (
        "select distinct state from party_link join stg_party using (party_id) "
        f"where name = '{MASKED}'"
    )
    assert _rows(data_dir, linked) == [("absent",)]


def test_buyer_and_company_totals(data_dir):
    query = (
        "select buyer.awards, sum(summable_value)::int from award join buyer using (buyer_id) "
        f"where buyer.nip = '{nip(70)}' group by all"
    )
    assert _published(data_dir, query) == [(12, 1360)]
    query = (
        "select awards_won, grants_received, sum(summable_company_value)::int from company "
        f"join award on winner_krs = krs where krs = '{krs(1)}' and buyer_id = 'nip:{nip(70)}' "
        "group by all"
    )
    # Its grants are linked by name only, which is never shown. The joint bid of 30 is left out.
    ((won, received, total),) = _published(data_dir, query)
    assert (won >= 5, received, total) == (True, 0, 1000)


def test_links_by_name_are_not_published_while_the_switch_is_off(data_dir):
    query = (
        "select (select count(winner_probable_krs) from award), "
        '(select count(beneficiary_probable_krs) from "grant")'
    )
    assert _published(data_dir, query) == [(0, 0)]


def test_grants_and_months_leave_out_amounts_out_of_range(data_dir):
    query = (
        "select value_status, summable_value::int, beneficiary_krs from \"grant\" order by all"
    )
    assert _published(data_dir, query) == [
        ("counted", 5, None),
        ("counted", 2000000000, None),
        ("out_of_range", None, None),
    ]
    query = (
        "select source, total_value::int, out_of_range_records from monthly_summary "
        "where currency = 'PLN' order by all"
    )
    assert _published(data_dir, query) == [
        ("bzp", 587, 0),
        ("eu_funds", 2000000005, 1),
        ("ted", 780, 1),
    ]


def test_source_status_reconciles_landed_published_and_dropped(data_dir):
    query = (
        "select source, landed_records - published_records - superseded_or_repeated, "
        "superseded_or_repeated > 0, dropped_by_filter, masked_records "
        "from source_status order by source"
    )
    assert _published(data_dir, query) == [
        ("bzp", 0, True, 1, 3),
        ("eu_funds", 0, True, 0, 2),
        ("krs", 0, True, 0, 0),
        ("ted", 0, True, 0, 0),
    ]


def test_a_finished_day_without_rows_is_not_missing(data_dir):
    query = "select files, last_date, missing_days from source_status where source = 'ted'"
    assert _published(data_dir, query) == [(2, date(2026, 1, 6), 0)]


@pytest.mark.parametrize("failure", ["dbt", "column"])
def test_a_failed_build_keeps_the_old_files(tmp_path, monkeypatch, failure):
    def run(data_dir, database, *, quiet):
        with duckdb.connect(database) as connection:
            for table, columns in ALLOWED.items():
                listed = ", ".join(f'"{c}" int' for c in (*columns, "extra"))
                connection.execute(f'create table "{table}" ({listed})')
        return failure != "dbt"

    monkeypatch.setattr(marts_build, "_dbt", run)
    for name in (DATABASE, PUBLISHED):
        (tmp_path / name).write_text("old")

    if failure == "dbt":
        assert not marts_build.build(tmp_path)
    else:
        with pytest.raises(UnexpectedColumns):
            marts_build.build(tmp_path)

    assert [(tmp_path / name).read_text() for name in (DATABASE, PUBLISHED)] == ["old", "old"]
    assert not (tmp_path / ".build").exists()
