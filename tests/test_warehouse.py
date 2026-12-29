"""The link and the marts built by dbt over artificial landing files."""

import gzip
import json
import shutil
from datetime import date, time, timedelta
from decimal import Decimal

import duckdb
import pytest
from dbt.adapters.duckdb.connections import DuckDBConnectionManager
from dbt.cli.main import dbtRunner
from test_portal import get

from public_spend import privacy
from public_spend.landing import Partition, land
from public_spend.link.report import link_report
from public_spend.marts import build as marts_build
from public_spend.marts.build import DATABASE, build
from public_spend.marts.publish import ALLOWED, PUBLISHED, UnexpectedColumns
from public_spend.pipeline import manifest
from public_spend.pipeline.__main__ import main
from public_spend.portal.app import Portal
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


def _stated(
    number: int, winners: list[tuple[str, int]], value: str, total: str, currency: str = "PLN"
) -> list[Record]:
    """Equal contracts of one lot, one per winner, in a notice that states its total."""
    extra = {"value": value, "notice_value": total, "notice_currency": currency}
    return [
        row
        for tender, winner in enumerate(winners, 1)
        for row in _contract_award(number, [winner], tender_id=f"TEN-000{tender}", **extra)
    ]


SEAT = {"locality": "Testowo", "voivodeship": "opolskie"}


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
            "buyer": {"name": "Gmina Przykładowa", "nip": nip(70), **SEAT},
            "winner": {"name": "Alfa sp. z o.o.", "nip": nip(1), "locality": "Inne"},
            **extra,
        }
    )


ANNOUNCED = date(2025, 6, 1)
AWARDED = ("awarded", 2, None)
SINGLE = ("awarded", 1, None)
UNRESOLVED = ("unresolved", None, None)
NO_OFFER = ("cancelled", None, "art. 255 pkt 1 ustawy")
OVER_BUDGET = ("cancelled", 2, "art. 255 pkt 3 ustawy")
BUILDING = {"order_type": "Services", "cpv": "45000000-7"}
CLEANING = {"order_type": "Services", "cpv": "90000000-5"}
TWICE = range(600, 620)
TWO_BUYERS = (("Gmina Druga", 72), ("Gmina Inna", 73))


def _notice(number: int, buyer: dict, version: int = 1, **extra) -> Record:
    return privacy.bzp_notice(
        {
            "notice_number": f"2025/BZP {number:08d}/{version:02d}",
            "notice_type": "ContractNotice",
            "published_on": ANNOUNCED,
            "buyer": buyer,
            **extra,
        }
    )


def _lot(number: str | None, result: tuple, days: int, lot: int = 1, since=ANNOUNCED) -> Record:
    outcome, offers, basis = result
    return privacy.bzp_lot_outcome(
        {
            "notice_number": "2025/BZP 99999999/01",
            "contract_notice_number": number,
            "lot_number": lot,
            "outcome": outcome,
            "offers": offers,
            "cancellation_basis": basis,
            "published_on": since + timedelta(days=days),
        }
    )


def _procedures(first: int, buyer: int, days: int, results: list[list], **extra) -> list[Record]:
    """Procedures numbered from ``first`` on, each with one list of lot results."""
    party = {"name": "Gmina Przykładowa", "nip": nip(buyer)}
    rows = []
    for number, lots in enumerate(results, first):
        # Results name the notice with and without its version.
        named = f"2025/BZP {number:08d}" + ("/01" if number % 2 else "")
        rows.append(_notice(number, party, **extra))
        rows += [_lot(named, result, days, lot) for lot, result in enumerate(lots, 1)]
    return rows


def _recurring() -> list[Record]:
    """Procedures that came back or did not, and a yearly purchase, all of buyer 75."""
    party = {"name": "Gmina Trzecia", "nip": nip(75)}
    ended = date(2025, 2, 10)
    # An order type of their own keeps them out of the similar procedures of the other buyers.
    ways, roofs, floors = (
        {"order_type": "Works", "cpv": cpv} for cpv in ("45233000-9", "45260000-7", "45430000-0")
    )
    yearly = (date(2022, 3, 1), date(2023, 3, 11), date(2024, 3, 6), date(2025, 3, 1))
    return [
        _bzp_copy(
            21, buyer=party, winner={"name": "Nieznana sp. z o.o."}, value=None, currency=None
        ),
        _notice(700, party, **ways, published_on=date(2025, 1, 10)),
        _lot("2025/BZP 00000700", NO_OFFER, 0, since=ended),
        _notice(701, party, **ways, published_on=date(2025, 2, 20)),
        _notice(702, party, **roofs, published_on=date(2025, 1, 10)),
        _lot("2025/BZP 00000702", OVER_BUDGET, 0, since=ended),
        _notice(703, party, **floors, published_on=date(2025, 1, 10)),
        _lot("2025/BZP 00000703", ("awarded", None, None), 0, since=ended),
        *(
            _notice(number, party, cpv="90910000-9", published_on=day)
            for number, day in enumerate(yearly, 710)
        ),
    ]


def _tenders() -> list[Record]:
    """Contract notices of ``DAY`` with a deadline, and the notices that moved one."""
    known = {"name": "Gmina Nowa", "nip": nip(70), **SEAT}
    unknown = {"name": "Gmina Inna", "nip": nip(88), **SEAT}
    stated = {"published_on": DAY, "offer_deadline": "2026-01-02", "lot_count": 1}
    whole = {
        "title": "Remont dachu szkoły",
        "cpv": "45000000-7",
        "lot_count": 2,
        "value": "1234.50",
        "currency": "PLN",
        "offer_deadline_at": "2026-01-02T10:00:00",
    }
    return [
        # The first version is of another buyer and a day earlier.
        _notice(800, unknown, **stated | {"published_on": date(2026, 1, 4)}),
        _notice(800, known, 2, **stated | whole),
        # Landed before titles and hours were read.
        _notice(801, unknown, **stated | {"offer_deadline": DAY}),
        _notice(802, known, **stated | {"offer_deadline": "2026-02-01"}),
        *(
            privacy.bzp_deadline_change(
                {
                    "changed_notice_number": f"2025/BZP {number:08d}",
                    "published_at": published,
                    "offer_deadline_at": moved,
                }
            )
            for number, published, moved in (
                (800, "2026-01-04T09:00:00.5", "2026-01-30T10:00:00"),
                (800, "2026-01-05T09:00:00", "2026-01-20T12:30:00"),
                (802, "2026-01-05T09:00:00", "2026-01-04T10:00:00"),
            )
        ),
    ]


def _outcomes() -> list[Record]:
    """Lot results of buyers 70 and 72; buyer 73 has only procedures to compare with."""
    old = date(2022, 6, 1)
    own = {"name": "Gmina Przykładowa", "nip": nip(70)}
    return [
        *_procedures(100, 70, 30, [[SINGLE]] * 5 + [[AWARDED]] * 6 + [[NO_OFFER]], **BUILDING),
        *_procedures(112, 70, 30, [[AWARDED]] * 7, **CLEANING),
        # The newest version decides, the first one starts the clock.
        _notice(119, {"name": "Gmina Inna", "nip": nip(73)}, order_type="Works", cpv="09000000-3"),
        _notice(119, own, 2, **CLEANING | {"published_on": ANNOUNCED + timedelta(days=9)}),
        _lot("2025/BZP 00000119", AWARDED, 30),
        # An unresolved row, earlier or later, gives way to the decision.
        _lot("2025/BZP 00000100", UNRESOLVED, 10),
        _lot("2025/BZP 00000101/01", UNRESOLVED, 60),
        # Of two decisions the newest counts.
        _lot("2025/BZP 00000102", NO_OFFER, 10),
        # The newest result is of 2025-07-31, so one of 2022-07-31 is just outside 36 months.
        _notice(120, own, **BUILDING | {"published_on": old}),
        _lot("2025/BZP 00000120", OVER_BUDGET, 60, since=old),
        *_procedures(
            200, 73, 50, [[NO_OFFER]] * 4 + [[OVER_BUDGET]] * 2 + [[AWARDED]] * 14, **BUILDING
        ),
        *_procedures(220, 73, 40, [[AWARDED]] * 10, **CLEANING),
        # No order type and no CPV code: a group of its own.
        *_procedures(300, 72, 40, [[SINGLE, AWARDED]] * 19 + [[SINGLE] * 8]),
        *_procedures(320, 73, 10, [[SINGLE]] * 5 + [[AWARDED]] * 15),
        _bzp_copy(
            20,
            buyer={"name": "Gmina Druga", "nip": nip(72)},
            winner={"name": "Nieznana sp. z o.o."},
            value=None,
        ),
        _notice(400, {"name": "Anna Testowa", "nip": nip(74)}, **BUILDING),
        _lot("2025/BZP 00000400", SINGLE, 30),
        # One lot of a notice that is not landed, under both spellings of its number.
        _lot("2025/BZP 00000500", ("awarded", None, None), 30),
        _lot("2025/BZP 00000500/01", ("awarded", None, None), 30),
        _lot(None, SINGLE, 30),
        _lot(None, NO_OFFER, 30),
        # Notices that one day file holds twice, with two buyers and in either order.
        *(
            _notice(number, {"name": name, "nip": nip(buyer)})
            for number in TWICE
            for name, buyer in (TWO_BUYERS if number % 2 else reversed(TWO_BUYERS))
        ),
    ]


AUTUMN = date(2022, 11, 8)
# case: (stated value, offer price, other fields, published value, repaired, status)
COMMAS = {
    "exactly_100": ("809853777", "8098537.77", {}, "8098537.77", True, "counted"),
    "above_the_limit": ("1200000050", "12000000.50", {}, "12000000.50", True, "counted"),
    "first_day": ("1234", "12.34", {"published_on": date(2022, 10, 1)}, "12.34", True, "counted"),
    "last_day": ("1234", "12.34", {"published_on": date(2022, 12, 31)}, "12.34", True, "counted"),
    "day_before": ("1234", "12.34", {"published_on": date(2022, 9, 30)}, "1234", False, "counted"),
    "day_after": ("1234", "12.34", {"published_on": date(2023, 1, 1)}, "1234", False, "counted"),
    "equal": ("55.55", "55.55", {}, "55.55", False, "counted"),
    "near_miss": ("9999", "100", {}, "9999", False, "unconfirmed"),
    "just_above": ("10001", "100", {}, "10001", False, "unconfirmed"),
    "90_times": ("9000", "100", {}, "9000", False, "unconfirmed"),
    "110_times": ("11000", "100", {}, "11000", False, "unconfirmed"),
    "below_90": ("8999.99", "100", {}, "8999.99", False, "counted"),
    "above_110": ("11000.01", "100", {}, "11000.01", False, "counted"),
    "doubtful_first_day": (
        *("9500", "100", {"published_on": date(2022, 10, 1)}, "9500", False, "unconfirmed"),
    ),
    "doubtful_last_day": (
        *("9500", "100", {"published_on": date(2022, 12, 31)}, "9500", False, "unconfirmed"),
    ),
    "doubtful_day_before": (
        *("9500", "100", {"published_on": date(2022, 9, 30)}, "9500", False, "counted"),
    ),
    "doubtful_day_after": (
        *("9500", "100", {"published_on": date(2023, 1, 1)}, "9500", False, "counted"),
    ),
    "doubtful_other_currency": (
        *("9500", "100", {"offer_currency": "EUR"}, "9500", False, "counted"),
    ),
    "doubtful_in_euro": (
        *("9500", "100", {"currency": "EUR", "offer_currency": "EUR"}),
        *("9500", False, "unconfirmed"),
    ),
    "doubtful_framework": ("9500", "100", {"framework": True}, "9500", False, "framework"),
    "doubtful_zero_price": ("9500", "0", {}, "9500", False, "counted"),
    # The largest amount the privacy filter lets through must not overflow the comparison.
    "largest": ("9" * 14, "9" * 14, {}, "9" * 14, False, "out_of_range"),
    "other_ratio": ("53980996", "5398099.68", {}, "53980996", False, "counted"),
    "zero": ("0", "0", {}, "0", False, "counted"),
    "other_currency": ("1234", "12.34", {"offer_currency": "EUR"}, "1234", False, "counted"),
    "no_price": ("1234", None, {"framework": False}, "1234", False, "counted"),
    "old_file": ("1234", None, {"offer_currency": None}, "1234", False, "counted"),
    # Buyer 70 signed this contract with company 1 in TED 201 too.
    "also_in_ted": (
        *("50000", "500"),
        {
            "buyer": {"name": "Gmina Przykładowa", "nip": nip(70)},
            "winner": {"name": "Alfa sp. z o.o.", "nip": nip(1)},
        },
        *("500", True, "also_in_ted"),
    ),
    # Doubtful, but the contract of TED 201 all the same.
    "doubtful_in_ted": (
        *("500", "5.10"),
        {
            "buyer": {"name": "Gmina Przykładowa", "nip": nip(70)},
            "winner": {"name": "Alfa sp. z o.o.", "nip": nip(1)},
        },
        *("500", False, "also_in_ted"),
    ),
}

SPRING = date(2026, 3, 10)
# case: (value, other fields, status) of the TED notices from 301 on, all of buyer 77
SPRING_AMOUNTS = {
    "at_the_limit": ("100000000", {}, "unconfirmed"),
    "below": ("99999999", {}, "counted"),
    "above": ("640000000", {}, "unconfirmed"),
    "with_grosze": ("100000000.50", {}, "counted"),
    "day_before": ("200000000", {"published_on": date(2026, 2, 23)}, "counted"),
    "first_day": ("200000000", {"published_on": date(2026, 2, 24)}, "unconfirmed"),
    "last_day": ("200000000", {"published_on": date(2026, 4, 30)}, "unconfirmed"),
    "day_after": ("200000000", {"published_on": date(2026, 5, 1)}, "counted"),
    "other_currency": ("200000000", {"currency": "EUR"}, "counted"),
    "framework": ("200000000", {"framework": True}, "framework"),
}


def _spring_amounts() -> list[Record]:
    """The cases of ``SPRING_AMOUNTS``, a joint bid and one amount of two winners."""
    alfa, beta = ("Alfa sp. z o.o.", 1), ("Beta sp. z o.o.", 2)
    shared = {
        "published_on": SPRING,
        "buyer": {"name": "Gmina Wiosenna", "nip": nip(77), "country": "POL"},
    }
    return [
        *(
            row
            for number, (value, extra, _) in enumerate(SPRING_AMOUNTS.values(), 301)
            for row in _contract_award(number, [alfa], **shared | {"value": value} | extra)
        ),
        *_contract_award(321, [alfa, beta], **shared, value="300000000", tenderers=2),
        *_contract_award(322, [alfa], **shared, value="150000000"),
        *_contract_award(322, [beta], **shared, value="150000000", tender_id="TEN-0002"),
    ]


_NO_CURRENCY = date(2021, 6, 11)
# notice number: (value, other fields, published currency, assumed, status)
CURRENCIES = {
    "2021/BZP 00000001/01": ("5", {}, "PLN", True, "counted"),
    "2021/BZP 00000002/01": (
        *("5", {"published_on": date(2021, 1, 1)}, "PLN", True, "counted"),
    ),
    "2021/BZP 00000003/01": (
        *("5", {"published_on": date(2021, 6, 12)}, None, False, "no_value"),
    ),
    "2020/BZP 00000004/01": (
        *("5", {"published_on": date(2020, 12, 31)}, None, False, "no_value"),
    ),
    "2021/BZP 00000005/01": ("5", {"currency": "EUR"}, "EUR", False, "counted"),
    "2021/BZP 00000006/01": (None, {}, None, False, "no_value"),
    "2021/BZP 00000007/01": ("2000000000", {}, "PLN", True, "out_of_range"),
    # Another estimate, and an amount far from its own estimate.
    "2021/BZP 00014144/01": ("5", {}, None, False, "no_value"),
    "2021/BZP 00036328/01": ("5", {}, None, False, "no_value"),
    # The contract of TED 201.
    "2021/BZP 00000008/01": (
        "500",
        {
            "buyer": {"name": "Gmina Przykładowa", "nip": nip(70)},
            "winner": {"name": "Alfa sp. z o.o.", "nip": nip(1)},
        },
        *("PLN", True, "also_in_ted"),
    ),
}


def _without_currency() -> list[Record]:
    """The cases of ``CURRENCIES``, of buyer 78 unless they say otherwise."""
    shared = {
        "published_on": _NO_CURRENCY,
        "currency": None,
        "buyer": {"name": "Gmina Bez Waluty", "nip": nip(78)},
        "winner": {"name": "Nieznana sp. z o.o."},
    }
    return [
        _bzp_copy(0, **shared | {"notice_number": number, "value": value} | extra)
        for number, (value, extra, *_) in CURRENCIES.items()
    ]


def _comma(number: int, value: str | None, price: str | None, **extra) -> Record:
    """A BZP result of buyer 76, published in autumn 2022 unless ``extra`` says otherwise."""
    shared = {
        "notice_number": f"2022/BZP {number:08d}",
        "published_on": AUTUMN,
        "value": value,
        "offer_price": price,
        "offer_currency": "PLN",
        "buyer": {"name": "Gmina Jesienna", "nip": nip(76)},
        "winner": {"name": "Nieznana sp. z o.o."},
    }
    return _bzp_copy(0, **shared | extra)


def _lost_commas() -> list[Record]:
    """The cases of ``COMMAS``, then notices whose rows are read together."""
    again = {"contract_notice_number": "2022/BZP 00000001"}
    joint = {"joint_bid": True}
    return [
        *(
            _comma(number, value, price, **extra)
            for number, (value, price, extra, *_) in enumerate(COMMAS.values(), 100)
        ),
        # Only the first of two lots lost its comma.
        _comma(200, "777", "7.77"),
        _comma(200, "8.88", "8.88", lot_number=2),
        # A joint bid: one row carries the value.
        _comma(201, "999", "9.99", **joint),
        _comma(201, None, None, **joint, currency=None, winner={"name": "Druga sp. z o.o."}),
        # Published again with the right value.
        _comma(202, "666", "6.66", **again),
        _comma(203, "6.66", "6.66", **again),
        # A doubtful joint bid.
        _comma(204, "9500", "100", **joint),
        _comma(204, None, None, **joint, currency=None, winner={"name": "Druga sp. z o.o."}),
    ]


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
        # A lot with one amount on several contracts: two companies, one company, two persons.
        *_contract_award(208, [alfa], value="11"),
        *_contract_award(208, [beta], value="11", tender_id="TEN-0002"),
        *_contract_award(209, [beta], value="12"),
        *_contract_award(209, [beta], value="12", tender_id="TEN-0002"),
        *_contract_award(210, [("Anna Testowa", 1)], value="13"),
        *_contract_award(210, [("Jan Testowy", 2)], value="13", tender_id="TEN-0002"),
        # The stated total of the notice: once for one company, all for two, none for persons, and
        # another currency.
        *_stated(211, [beta, beta], "14", total="14"),
        *_stated(212, [alfa, beta], "15", total="30"),
        *_stated(213, [("Anna Testowa", 1), ("Jan Testowy", 2)], "16", total="99"),
        *_stated(214, [alfa, beta], "17", total="34", currency="EUR"),
        *_spring_amounts(),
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
    # The third repeats TED 201 too, but is marked as a framework itself.
    copies = [
        _bzp_copy(11),
        _bzp_copy(12, concluded_on=date(2026, 1, 6)),
        _bzp_copy(15, framework=True),
    ]
    person = {"name": "Anna Testowa", "nip": nip(1), "regon": COMPANIES[1][3], **SEAT}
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
        lambda _: [
            *_outcomes(),
            *_recurring(),
            *_tenders(),
            *(notice, award, *copies, *masked, Drop(Source.BZP, Reason.MALFORMED)),
            *_lost_commas(),
            *_without_currency(),
            # Two notices listed, one unreadable; the other files have no source count.
            *(
                privacy.bzp_counter({"counter": name, "count": count})
                for name, count in (
                    ("listed_notices", 2),
                    ("result_notices", 1),
                    ("fail_result_outcome", 1),
                )
            ),
        ],
    )
    manifest.save(
        path / "pipeline" / "backfill" / "bzp" / "2025-11.json",
        {
            "source_name": "bzp",
            "month": "2025-11",
            "status": "held",
            "problems": ["only 1 awards in 200 notices"],
        },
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
    # A drop of the rules before masking, which files of that time still hold (no meta trailer).
    landed = path / "landing" / "bzp" / f"{DAY}.jsonl.gz"
    old = {"kind": "drops", "day": str(DAY), "reason": "sole_trader", "count": 3}
    with gzip.open(landed, "rt", encoding="utf-8") as text:
        rows = [row for row in map(json.loads, text) if row["kind"] != "meta"]
    # Rows of that time lack the fields read since; a row with a framework mark keeps its nulls.
    for row in rows:
        if "fields" in row and row["fields"].get("framework") is None:
            for name in ("framework", "offer_price", "offer_currency"):
                if row["fields"].get(name) is None:
                    row["fields"].pop(name, None)
    with gzip.open(landed, "wt", encoding="utf-8") as text:
        text.writelines(json.dumps(row, ensure_ascii=False) + "\n" for row in [*rows, old])
    # Files another run adds or replaces during the build must not enter the snapshot.
    late = path / "landing" / "ted" / "2026-03-02.jsonl.gz"
    empty_ted = path / "landing" / "ted" / "2026-01-06.jsonl.gz"
    original_empty = empty_ted.read_bytes()
    refresh = manifest.refresh

    def refresh_then_land(data_dir, landing=None, target=None):
        refresh(data_dir, landing, target)
        _land(data_dir, Source.TED, Partition.of_day(date(2026, 3, 2)), [])
        extra = _award("Alfa Testowa sp. z o.o.", None, None, 999)
        land(
            data_dir,
            Source.TED,
            [Partition.of_day(date(2026, 1, 6))],
            lambda _: [extra],
            replace=True,
        )

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(manifest, "refresh", refresh_then_land)
        assert build(path, quiet=True), "a model or a dbt test failed"
    late.unlink()
    empty_ted.write_bytes(original_empty)
    assert not (path / ".build").exists()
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
        "(select row_id from stg_bzp_award where buyer_nip is not null) and row_id not in "
        "(select row_id from stg_bzp_contract_notice where notice_number like '2025/%') "
        "order by all",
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


def test_of_a_notice_twice_in_one_file_the_content_decides_which_row_stays(data_dir):
    query = (
        "select buyer_name, count(*) from stg_bzp_contract_notice "
        "where notice_number like '2025/BZP 000006%' group by all"
    )
    # The last one in the order of the content, wherever it is in the file.
    assert _rows(data_dir, query) == [("Gmina Inna", len(TWICE))]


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


def test_every_published_column_has_a_description(data_dir):
    dbt_manifest = json.loads((data_dir / "dbt" / "target" / "manifest.json").read_text())
    models = {n["name"]: n for n in dbt_manifest["nodes"].values() if n["resource_type"] == "model"}

    assert [name for name, model in models.items() if not model["description"].strip()] == []
    for table, columns in ALLOWED.items():
        described = {n for n, c in models[table]["columns"].items() if c["description"].strip()}
        assert described == set(columns), table


def test_the_dbt_unit_tests_pass_and_are_not_part_of_a_build(data_dir, tmp_path, monkeypatch):
    results = json.loads((data_dir / "dbt" / "target" / "run_results.json").read_text())
    assert not [r for r in results["results"] if r["unique_id"].startswith("unit_test.")]

    # They take the column types of their inputs from a built database, so one build serves both.
    database = shutil.copy(data_dir / DATABASE, tmp_path / DATABASE)
    monkeypatch.setenv("PUBLIC_SPEND_DUCKDB", str(database))
    arguments = [
        *("--quiet", "test", "--select", "test_type:unit"),
        *("--project-dir", str(marts_build.PROJECT), "--profiles-dir", str(marts_build.PROJECT)),
        *("--target-path", str(tmp_path / "target"), "--log-path", str(tmp_path / "logs")),
    ]
    try:
        outcome = dbtRunner().invoke(arguments)
    finally:
        DuckDBConnectionManager.close_all_connections()

    assert outcome.result is not None, outcome.exception
    assert outcome.result.results, "no unit test was found"
    assert {r.node.name: r.message for r in outcome.result if r.status != "pass"} == {}


def test_each_award_is_summed_once_or_says_why_not(data_dir):
    query = (
        "select notice_number, winner_name, value::int, value_status, joint_bid from award "
        "where notice_number like '20_-2026' and notice_number not in ('204-2026', '208-2026', "
        "'209-2026', '210-2026', '211-2026', '212-2026', '213-2026', '214-2026') "
        "or notice_number like '2026/BZP 0000001_' and winner_krs is not null order by all"
    )
    assert _published(data_dir, query) == [
        ("201-2026", "Alfa sp. z o.o.", 500, "counted", False),
        ("202-2026", "Beta sp. z o.o.", 70, "counted", False),
        ("2026/BZP 00000011", "Alfa sp. z o.o.", 500, "also_in_ted", False),
        ("2026/BZP 00000012", "Alfa sp. z o.o.", 500, "counted", False),
        ("2026/BZP 00000015", "Alfa sp. z o.o.", 500, "framework", False),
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


_REPAIRS = "select notice_number, lot_number, value, value_repaired, value_status from award "


def test_a_lost_decimal_comma_is_repaired_only_when_the_offer_price_proves_it(data_dir):
    query = _REPAIRS + "where notice_number between '2022/BZP 00000100' and '2022/BZP 00000199'"
    found = {number: (value, *rest) for number, _, value, *rest in _published(data_dir, query)}
    assert len(found) == len(COMMAS)
    for number, (case, (*_, value, repaired, status)) in enumerate(COMMAS.items(), 100):
        assert found[f"2022/BZP {number:08d}"] == (Decimal(value), repaired, status), case


def test_a_repaired_value_stays_in_its_lot_and_row_and_marks_a_repeated_result(data_dir):
    query = _REPAIRS + "where notice_number like '2022/BZP 0000020_' order by 1, 2, 3 nulls last"
    assert _published(data_dir, query) == [
        ("2022/BZP 00000200", 1, Decimal("7.77"), True, "counted"),
        ("2022/BZP 00000200", 2, Decimal("8.88"), False, "counted"),
        ("2022/BZP 00000201", 1, Decimal("9.99"), True, "counted"),
        ("2022/BZP 00000201", 1, None, False, "joint_partner"),
        ("2022/BZP 00000203", 1, Decimal("6.66"), False, "counted"),
        ("2022/BZP 00000204", 1, Decimal(9500), False, "unconfirmed"),
        ("2022/BZP 00000204", 1, None, False, "joint_partner"),
    ]


def test_a_large_whole_amount_of_spring_2026_in_ted_is_unconfirmed(data_dir):
    query = (
        "select notice_number, value, value_status, summable_value, summable_company_value "
        f"from award where buyer_id = 'nip:{nip(77)}' and notice_number < '320-2026'"
    )
    found = {number: rest for number, *rest in _published(data_dir, query)}
    assert len(found) == len(SPRING_AMOUNTS)
    for number, (case, (value, _, status)) in enumerate(SPRING_AMOUNTS.items(), 301):
        summed = Decimal(value) if status == "counted" else None
        assert found[f"{number}-2026"] == [Decimal(value), status, summed, summed], case


def test_an_unconfirmed_amount_of_several_rows_waits_once(data_dir):
    query = (
        "select notice_number, value_status, summable_value, summable_company_value from award "
        "where notice_number in ('321-2026', '322-2026') order by all"
    )
    assert _published(data_dir, query) == [
        ("321-2026", "joint_partner", None, None),
        ("321-2026", "unconfirmed", None, None),
        ("322-2026", "same_amount", None, None),
        ("322-2026", "unconfirmed", None, None),
    ]


def test_months_hold_the_unconfirmed_amounts_beside_the_total(data_dir):
    query = (
        "select month, total_value, unconfirmed_records, unconfirmed_value from monthly_summary "
        "where source = 'ted' and currency = 'PLN' and month > date '2026-01-01' order by month"
    )
    million = Decimal(10**6)
    assert _published(data_dir, query) == [
        (date(2026, 2, 1), 200 * million, 1, 200 * million),
        (date(2026, 3, 1), Decimal("199999999.50"), 4, 1190 * million),
        (date(2026, 4, 1), None, 1, 200 * million),
        (date(2026, 5, 1), 200 * million, 0, None),
    ]
    query = (
        "select currency, unconfirmed_records, unconfirmed_value from monthly_summary "
        "where source = 'bzp' and month = date '2022-11-01' order by currency"
    )
    assert _published(data_dir, query) == [("EUR", 1, 9500), ("PLN", 5, 49500), (None, 0, None)]


def test_a_missing_currency_is_assumed_only_in_early_2021(data_dir):
    query = (
        "select notice_number, currency, currency_assumed, value_status from award "
        "where notice_number < '2022' and source = 'bzp'"
    )
    found = {number: tuple(rest) for number, *rest in _published(data_dir, query)}
    assert found == {number: tuple(case[2:]) for number, case in CURRENCIES.items()}
    assert _published(data_dir, "select count(*) from award where currency_assumed") == [(4,)]


def test_one_amount_of_several_named_winners_of_a_ted_lot_is_summed_once(data_dir):
    query = (
        "select notice_number, value_status, summable_value::int, summable_company_value::int "
        "from award where notice_number in ('208-2026', '209-2026', '210-2026') order by all"
    )
    assert _published(data_dir, query) == [
        # Two winners: the buyer pays it once, no company is credited.
        ("208-2026", "counted", 11, None),
        ("208-2026", "same_amount", None, None),
        # Equal contracts of one winner, or of two persons, are separate contracts.
        ("209-2026", "counted", 12, 12),
        ("209-2026", "counted", 12, 12),
        ("210-2026", "counted", 13, 13),
        ("210-2026", "counted", 13, 13),
    ]


def test_the_stated_total_of_a_notice_decides_how_equal_amounts_are_summed(data_dir):
    query = (
        "select notice_number, value_status, summable_value::int, summable_company_value::int "
        "from award where notice_number in ('211-2026', '212-2026', '213-2026', '214-2026') "
        "order by all"
    )
    assert _published(data_dir, query) == [
        ("211-2026", "counted", 14, 14),
        ("211-2026", "same_amount", None, None),
        ("212-2026", "counted", 15, 15),
        ("212-2026", "counted", 15, 15),
        # No sum gives the total, or it is in another currency: the rule without a total holds.
        ("213-2026", "counted", 16, 16),
        ("213-2026", "counted", 16, 16),
        ("214-2026", "counted", 17, None),
        ("214-2026", "same_amount", None, None),
    ]


def test_masked_parties_count_in_totals_and_are_linked_to_nothing(data_dir):
    query = (
        "select notice_number, buyer_id, winner_name, winner_krs, summable_value::int "
        f"from award where source = 'bzp' and winner_name = '{MASKED}' order by all"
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
    # The BZP copies of TED 201 and the marked one are awards of the buyer, but add nothing to it.
    assert _published(data_dir, query) == [(30, 1514)]
    query = (
        "select awards_won, grants_received, sum(summable_company_value)::int from company "
        f"join award on winner_krs = krs where krs = '{krs(1)}' and buyer_id = 'nip:{nip(70)}' "
        "group by all"
    )
    # Its grants are linked by name only, which is never shown. The joint bid of 30 is left out.
    ((won, received, total),) = _published(data_dir, query)
    assert (won >= 5, received, total) == (True, 0, 1015)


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
        "where currency = 'PLN' and month = date '2026-01-01' order by all"
    )
    assert _published(data_dir, query) == [
        ("bzp", 587, 0),
        ("eu_funds", 2000000005, 1),
        ("ted", 934, 1),
    ]


def test_source_status_reconciles_landed_published_and_dropped(data_dir):
    query = (
        "select source, landed_records - published_records - superseded_or_repeated, "
        "superseded_or_repeated > 0, dropped_by_filter, masked_records "
        "from source_status order by source"
    )
    assert _published(data_dir, query) == [
        ("bzp", 0, True, 4, 3),
        ("eu_funds", 0, True, 0, 2),
        ("krs", 0, True, 0, 0),
        ("ted", 0, True, 0, 4),
    ]


def test_a_finished_day_without_rows_is_not_missing(data_dir):
    query = "select files, last_date, missing_days from source_status where source = 'ted'"
    assert _published(data_dir, query) == [(2, date(2026, 1, 6), 0)]


def test_a_procedure_joins_notice_versions_and_keeps_one_result_per_lot(data_dir):
    query = (
        "select notice_key[-3:], lots, awarded_lots, unresolved_lots, buyer_id, order_type, "
        "cpv_division, announced_on, days_to_result from int_bzp_procedure "
        "where notice_key[-3:] in ('100', '101', '102', '119', '500') order by all"
    )
    buyer = f"nip:{nip(70)}"
    assert _rows(data_dir, query) == [
        ("100", 1, 1, 0, buyer, "Services", "45", ANNOUNCED, 30),
        ("101", 1, 1, 0, buyer, "Services", "45", ANNOUNCED, 30),
        ("102", 1, 1, 0, buyer, "Services", "45", ANNOUNCED, 30),
        ("119", 1, 1, 0, buyer, "Services", "90", ANNOUNCED, 30),
        ("500", 1, 1, 0, None, None, None, None, None),
    ]


def _outcome(data_dir, buyer: int, columns: str) -> tuple:
    query = f"select {columns} from buyer_outcome where buyer_id = 'nip:{nip(buyer)}'"
    (row,) = _published(data_dir, query)
    return row


def test_buyer_outcomes_count_the_window_and_only_published_buyers(data_dir):
    query = "select buyer_id from buyer_outcome order by all"
    assert _published(data_dir, query) == [(f"nip:{nip(n)}",) for n in (70, 72, 75)]
    counts = (
        "procedures, lots, awarded_lots, offer_lots, single_offer_lots, cancelled_lots, "
        "no_offer_lots, over_budget_lots"
    )
    assert _outcome(data_dir, 70, counts) == (20, 20, 19, 19, 5, 1, 1, 0)
    assert _outcome(data_dir, 72, counts) == (20, 46, 46, 46, 27, 0, 0, 0)
    day = ANNOUNCED + timedelta(days=30)
    assert _outcome(data_dir, 70, "first_result_on, last_result_on") == (day, day)


def test_a_share_needs_20_procedures_and_counts_each_once(data_dir):
    columns = "single_offer_share, similar_single_offer_share"
    # One of the 20 procedures of buyer 70 has no lot with offers.
    assert _outcome(data_dir, 70, columns) == (None, None)
    # 19 halves and one procedure with eight single-offer lots; 5 of the 20 of buyer 73.
    assert _outcome(data_dir, 72, columns) == pytest.approx((10.5 / 20, 5 / 20))


def test_similar_values_leave_the_buyer_out_and_fall_back_to_the_order_type(data_dir):
    # Twelve procedures meet 20 of others in their group. The other eight meet 10 in theirs, so they
    # take the 30 of others in the order type: 6 cancelled, 4 without offers, 2 over budget.
    for name, own, group, order_type in (
        ("cancelled", 1 / 20, 6 / 20, 6 / 30),
        ("no_offer", 1 / 20, 4 / 20, 4 / 30),
        ("over_budget", 0, 2 / 20, 2 / 30),
    ):
        found = _outcome(data_dir, 70, f"{name}_share, similar_{name}_share")
        assert found == pytest.approx((own, (12 * group + 8 * order_type) / 20)), name
    # Medians include the buyer: 12 of 30 and 20 of 50 days in the group give 50; 20 of 30, 10 of
    # 40 and 20 of 50 over the order type give 40.
    expected = (30, (12 * 50 + 8 * 40) / 20)
    assert _outcome(data_dir, 70, "median_days, similar_median_days") == expected
    assert _outcome(data_dir, 72, "median_days, similar_median_days") == (40, 25)


def test_outcome_coverage_gives_every_lot_one_reason(data_dir):
    ((lots, *parts, used, unused),) = _published(data_dir, "select * from outcome_coverage")
    # No number, no notice, masked buyer, buyer 73 without an award, buyers 70, 72 and 75.
    assert parts == [2, 1, 1, 50, 69]
    assert lots == sum(parts)
    assert (used, unused) == pytest.approx((32 / 65, 7 / 46))


def test_returns_count_settled_procedures_and_list_the_open_ones(data_dir):
    # The newest result is of 2025-07-31, so a first result after 2025-05-02 is not settled.
    assert _published(data_dir, "select * from return_rate order by reason") == [
        ("awarded", 1, 0, 0),
        ("no_offers", 1, 1, 1),
        ("over_budget", 1, 0, 0),
    ]
    assert _published(data_dir, "select * from buyer_return") == [(f"nip:{nip(75)}", 2, 1)]
    # Buyer 73 failed too, but has no page. The number is that of the notice, with its version.
    ended = ANNOUNCED + timedelta(days=30)
    until = ended + timedelta(days=90)
    assert _published(data_dir, "select * from open_return") == [
        (
            *("2025/BZP 00000111/01", f"nip:{nip(70)}", "opolskie"),
            *("45000000-7", ended, "no_offers", until),
        )
    ]


def test_open_tenders_have_the_current_deadline_and_the_newest_version(data_dir):
    # 802 was moved to a day before the newest one. The other notices state no deadline.
    seat = ("Testowo", "opolskie")
    assert _published(data_dir, "select * from open_tender order by notice_number") == [
        (
            *("2025/BZP 00000800/02", f"nip:{nip(70)}", "Gmina Nowa", *seat),
            *("45000000-7", "Remont dachu szkoły", 2, Decimal("1234.5"), "PLN", date(2026, 1, 4)),
            *(date(2026, 1, 20), time(12, 30), DAY),
        ),
        (
            *("2025/BZP 00000801/01", None, "Gmina Inna", *seat),
            *(None, None, 1, None, None, DAY, DAY, None, None),
        ),
    ]


def test_the_seat_of_a_buyer_is_published_and_that_of_a_winner_not_even_staged(data_dir):
    query = (
        "select buyer_id, locality, voivodeship from buyer "
        f"where buyer_id in ('masked', 'nip:{nip(70)}', 'nip:{nip(72)}') order by all"
    )
    assert _published(data_dir, query) == [
        ("masked", None, None),
        (f"nip:{nip(70)}", "Testowo", "opolskie"),
        (f"nip:{nip(72)}", None, None),
    ]
    query = (
        "select distinct source, buyer_voivodeship from award "
        f"where buyer_id in ('masked', 'nip:{nip(70)}') order by all"
    )
    # The row of the masked buyer is of BZP. TED takes the value of the buyer.
    assert _published(data_dir, query) == [("bzp", "opolskie"), ("bzp", None), ("ted", "opolskie")]
    query = (
        "select column_name from duckdb_columns() "
        "where table_name in ('stg_bzp_award', 'stg_ted_award') "
        "and regexp_matches(column_name, '^winner_(locality|voivodeship)')"
    )
    assert _rows(data_dir, query) == []


def test_a_yearly_purchase_is_forecast_and_the_rule_tested_on_the_past(data_dir):
    # Days 70, 66 and 60 of the base years; the newest notice is of 2026-01-05.
    days = (date(2023, 3, 11), date(2024, 3, 6), date(2025, 3, 1), date(2026, 3, 7))
    assert _published(data_dir, "select * from purchase_calendar") == [
        (f"nip:{nip(75)}", "90910", *days)
    ]
    assert _published(data_dir, "select * from calendar_accuracy") == [(2025, 1, 1, 1)]


def _quality(data_dir) -> dict[tuple[str, str], dict]:
    with duckdb.connect(data_dir / PUBLISHED, read_only=True) as connection:
        cursor = connection.execute("select * from quality")
        names = [column[0] for column in cursor.description]
        rows = [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]
    return {(row["source"], f"{row['month']:%Y-%m}"): row for row in rows}


def test_quality_counts_reconcile_with_the_manifests(data_dir):
    rows = _quality(data_dir)
    landed = sorted((data_dir / "landing" / "bzp").glob("2026-01-*.gz"))
    totals = manifest.totals(manifest.partition_entry(data_dir, Source.BZP, p) for p in landed)
    january = rows["bzp", "2026-01"]

    for key in ("parsed", "kept", "masked", "errors"):
        assert january[key] == totals[key], key
    assert january["listed"] == totals["source"] == january["parsed"] + january["errors"] == 2
    assert january["dropped_malformed"] == totals["dropped"]["malformed"] == 1
    assert january["dropped_other"] == totals["dropped"]["sole_trader"] == 3
    # A file without a source count is named, not summed; a month of only such files has none.
    assert (january["files"], january["uncounted_files"]) == (2, 1)
    assert january["older_filter_files"] == 1
    assert totals["unverified"] == ["2026-01-04"]
    ted = rows["ted", "2026-01"]
    assert ted["uncounted_files"] == 2 and ted["listed"] is ted["kept"] is None
    assert ted["older_filter_files"] == 0
    published = _published(data_dir, "select count(*) from award where source = 'ted'")
    assert [(ted["records"],)] == published
    assert ted["out_of_range"] == 1 and 0 < ted["linked_share"] < 1
    assert rows["eu_funds", "2026-01"]["records"] == 2


def test_quality_shows_months_and_days_without_data(data_dir):
    rows = _quality(data_dir)
    months = ("2025-11", "2025-12", "2026-01", "2026-02")

    for source in ("ted", "bzp"):
        assert [m for s, m in sorted(rows) if s == source] == list(months), source
        # One range of days for both, the 4th to the 6th; nothing was due outside it.
        assert [rows[source, m]["missing_days"] for m in months] == [None, None, 1, None]
    assert rows["bzp", "2025-12"]["files"] == 0 and rows["bzp", "2025-12"]["records"] is None
    held = rows["bzp", "2025-11"]
    assert (held["month_check"], held["problems"]) == ("held", "only 1 awards in 200 notices")


def test_quality_page_and_command_show_the_same_months(data_dir, monkeypatch, capsys):
    status, body, _ = get(Portal(data_dir / PUBLISHED, contractors=True), "/jakosc")
    monkeypatch.setenv("PUBLIC_SPEND_DATA_DIR", str(data_dir))

    assert status == 200 and body.count('<details class="month') == len(_quality(data_dir))
    assert "Wstrzymane miesiące" in body and "brak danych" in body
    assert "Pliki ze starszym filtrem" in body
    assert main(["quality", "--source", "bzp"]) == 0
    printed = capsys.readouterr().out
    assert "older_filter" in printed
    assert "BZP month 2025-11 held" in printed and "only 1 awards" in printed
    assert "ted  2026" not in printed


def test_quality_command_says_when_nothing_is_published(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("PUBLIC_SPEND_DATA_DIR", str(tmp_path))
    assert main(["quality"]) == 1
    assert "build first" in capsys.readouterr().err


@pytest.mark.parametrize("failure", ["dbt", "column"])
def test_a_failed_build_keeps_the_old_files(tmp_path, monkeypatch, failure):
    def run(data_dir, database, *, quiet, **_):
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


def test_snapshot_tree_falls_back_to_copy_and_ignores_vanished_files(tmp_path, monkeypatch):
    import errno
    import os

    src = tmp_path / "landing"
    ted = src / "ted"
    ted.mkdir(parents=True)
    kept = ted / "2026-01-01.jsonl.gz"
    kept.write_bytes(b"data")
    vanished = ted / "2026-01-02.jsonl.gz"
    vanished.write_bytes(b"gone")
    (ted / ".2026-01-03.jsonl.gz.tmp").write_bytes(b"tmp")
    (ted / ".lock").write_bytes(b"")

    def fake_link(source, dest):
        if source == vanished:
            raise FileNotFoundError(source)
        raise OSError(errno.EXDEV, "cross-device link")

    monkeypatch.setattr(os, "link", fake_link)
    target = tmp_path / "snap"
    marts_build._snapshot_tree(src, target, ".jsonl.gz")

    copied = target / "ted" / "2026-01-01.jsonl.gz"
    assert copied.read_bytes() == b"data"
    assert copied.stat().st_mtime_ns == kept.stat().st_mtime_ns
    assert sorted(p.name for p in (target / "ted").iterdir()) == ["2026-01-01.jsonl.gz"]


def test_award_and_grant_ids_are_stable_across_reordered_and_newer_files(tmp_path):
    # Characters that mean something in SQL or a format string. No KRS file is landed.
    tmp_path = tmp_path / "it's {here}"
    ted_named = _contract_award(200, [("Alfa sp. z o.o.", 1)], value="100")
    ted_masked = [
        *_contract_award(201, [("Anna Testowa", 1)], value="50", tender_id="TEN-0001"),
        *_contract_award(201, [("Jan Testowy", 2)], value="50", tender_id="TEN-0002"),
    ]
    person = {"name": "Anna Testowa", "nip": nip(1), "regon": COMPANIES[1][3]}
    # Place 8 filler notices before two tied masked rows so they sit at lines 9 and 10;
    # prepending one row shifts them to lines 10 and 11 (crossing a power-of-10 boundary).
    bzp_filler = [
        privacy.bzp_award(
            {
                **AWARD,
                "notice_number": f"2026/BZP 0000002{i}",
                "contract_notice_number": f"2026/BZP 0000003{i}",
            }
        )
        for i in range(8)
    ]
    bzp_masked = [
        _bzp_copy(11, winner=person, value="40"),
        _bzp_copy(11, winner=person, value="40"),
    ]
    eu_filler = [_project(10 + i, "Alfa Testowa sp. z o.o.", "100") for i in range(8)]
    eu_existing = [
        privacy.eu_funds_project(
            {
                "contract_number": "TEST/0001",
                "beneficiary": {"name": "Alfa Testowa sp. z o.o.", "nip": nip(1)},
                "value": "500",
                "currency": "PLN",
            }
        ),
        privacy.eu_funds_project(
            {
                "contract_number": "TEST/0001",
                "beneficiary": {"name": "Alfa Testowa sp. z o.o.", "nip": nip(2)},
                "value": "500",
                "currency": "EUR",
            }
        ),
    ]

    _land(tmp_path, Source.TED, Partition.of_day(DAY), [*ted_named, *ted_masked])
    _land(tmp_path, Source.BZP, Partition.of_day(DAY), [*bzp_filler, *bzp_masked])
    _land(
        tmp_path,
        Source.EU_FUNDS,
        Partition.of_resource(3, 9, DAY),
        [*eu_filler, *eu_existing],
    )
    assert build(tmp_path, quiet=True)

    # No lot result is landed here: both tables exist, one without rows and one with zeros.
    assert _published(tmp_path, "select * from buyer_outcome") == []
    empty = (0, 0, 0, 0, 0, 0, None, None)
    assert _published(tmp_path, "select * from outcome_coverage") == [empty]
    # Nor is a contract notice.
    empty_tables = ("buyer_return", "open_return", "purchase_calendar", "calendar_accuracy")
    for table in (*empty_tables, "open_tender"):
        assert _published(tmp_path, f"select * from {table}") == [], table
    assert _published(tmp_path, "select * from return_rate order by reason") == [
        (reason, 0, 0, 0) for reason in ("awarded", "no_offers", "over_budget")
    ]

    before_awards = _published(
        tmp_path,
        "select source, notice_number, award_id from award "
        "where notice_number in ('200-2026', '201-2026', '2026/BZP 00000011') "
        "order by source, notice_number, award_id",
    )
    before_grants = _published(
        tmp_path,
        "select contract_number, currency, grant_id from \"grant\" "
        "where contract_number = 'TEST/0001' order by currency",
    )
    bzp_masked_ids = [
        aid for src, num, aid in before_awards if src == "bzp" and num == "2026/BZP 00000011"
    ]
    assert len(bzp_masked_ids) == 2 and len(set(bzp_masked_ids)) == 2
    assert len(before_grants) == 2 and len({g[2] for g in before_grants}) == 2

    # Prepend new rows in TED and BZP (shifting lines 9,10 -> 10,11) and add a newer EU Funds file.
    ted_extra = _contract_award(100, [("Beta sp. z o.o.", 2)], value="200")
    bzp_extra = privacy.bzp_award(
        {
            **AWARD,
            "notice_number": "2026/BZP 00000001",
            "contract_notice_number": "2026/BZP 00000009",
        }
    )
    eu_extra = _project(99, "Beta Testowa sp. z o.o.", "700")
    land(
        tmp_path,
        Source.TED,
        [Partition.of_day(DAY)],
        lambda _: [*ted_extra, *ted_named, *ted_masked],
        replace=True,
    )
    land(
        tmp_path,
        Source.BZP,
        [Partition.of_day(DAY)],
        lambda _: [bzp_extra, *bzp_filler, *bzp_masked],
        replace=True,
    )
    _land(
        tmp_path,
        Source.EU_FUNDS,
        Partition.of_resource(3, 10, date(2026, 4, 5)),
        [eu_extra, *eu_filler, *eu_existing],
    )
    assert build(tmp_path, quiet=True)

    after_awards = _published(
        tmp_path,
        "select source, notice_number, award_id from award "
        "where notice_number in ('200-2026', '201-2026', '2026/BZP 00000011') "
        "order by source, notice_number, award_id",
    )
    after_grants = _published(
        tmp_path,
        "select contract_number, currency, grant_id from \"grant\" "
        "where contract_number = 'TEST/0001' order by currency",
    )
    assert after_awards == before_awards
    assert after_grants == before_grants

    quality_rows = _quality(tmp_path)
    assert quality_rows["ted", "2026-01"]["records"] == 4
    assert quality_rows["bzp", "2026-01"]["records"] == 11
    assert quality_rows["eu_funds", "2026-04"]["records"] == 11


def test_manifest_refresh_snapshot_does_not_mix_or_overwrite_live_manifests(tmp_path):
    import os

    v1 = _contract_award(200, [("Alfa sp. z o.o.", 1)], value="100")
    v2 = [
        *_contract_award(200, [("Alfa sp. z o.o.", 1)], value="100"),
        *_contract_award(201, [("Beta sp. z o.o.", 2)], value="200"),
    ]
    _land(tmp_path, Source.TED, Partition.of_day(DAY), v1)
    live = tmp_path / "landing" / "ted" / f"{DAY}.jsonl.gz"

    snap_landing = tmp_path / ".build" / "landing"
    snap_manifests = tmp_path / ".build" / "manifests"
    marts_build._snapshot_tree(tmp_path / "landing", snap_landing, ".jsonl.gz")

    # Concurrent replacement of the live landing file and its live manifest to V2.
    land(tmp_path, Source.TED, [Partition.of_day(DAY)], lambda _: v2, replace=True)
    mtime = live.stat().st_mtime_ns + 1_000_000_000
    os.utime(live, ns=(mtime, mtime))
    live_entry = manifest.partition_entry(tmp_path, Source.TED, live)
    assert live_entry["kept"] == 2

    manifest.refresh(tmp_path, snap_landing, snap_manifests)

    snap_entry = json.loads((snap_manifests / "ted" / f"{DAY}.json").read_text(encoding="utf-8"))
    live_after = json.loads(
        (tmp_path / "pipeline" / "manifest" / "ted" / f"{DAY}.json").read_text(encoding="utf-8")
    )
    assert snap_entry["kept"] == 1
    assert live_after["kept"] == 2
