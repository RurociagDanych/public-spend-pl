"""Artificial data for a first look: ``python -m public_spend.demo``.

Lands invented rows of every source through the privacy filter, then builds the marts, so the
portal can be run without any request to a source.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from public_spend import privacy
from public_spend.__main__ import DATA_DIR_ENV
from public_spend.landing import Partition, land
from public_spend.marts.build import build
from public_spend.privacy import Record, Source

DAYS = 90
_ZOO = "SPÓŁKA Z OGRANICZONĄ ODPOWIEDZIALNOŚCIĄ"
_COMPANIES = ("ALFA", "BETA", "GAMMA", "DELTA")
_BUYERS = ("Gmina Testowa", "Szpital Testowy", "Muzeum Testowe")


def _checked(stem: str, weights: tuple[int, ...]) -> str:
    """``stem`` or the next number after it that has a check digit, followed by that digit."""
    number = int(stem)
    while True:
        digits = f"{number:0{len(stem)}d}"
        check = sum(int(d) * w for d, w in zip(digits, weights, strict=True)) % 11
        if check < 10:
            return f"{digits}{check}"
        number += 1


def _nip(number: int) -> str:
    # No office issues a NIP starting with 000, so none of these belongs to anyone.
    return _checked(f"000{number:04d}00", (6, 5, 7, 2, 3, 4, 5, 6, 7))


def _winner(index: int) -> dict[str, object]:
    if index % 9 == 8:
        return {"name": "Usługi Testowe Anna Testowa", "country": "POL"}
    company = index % len(_COMPANIES)
    name = f"{_COMPANIES[company].title()} Testowa sp. z o.o."
    return {"name": name, "nip": _nip(company + 1), "country": "POL"}


def _buyer(index: int) -> dict[str, object]:
    number = index % len(_BUYERS)
    return {"name": _BUYERS[number], "nip": _nip(number + 100), "country": "POL"}


def _register(today: date) -> Iterator[Record]:
    for number, name in enumerate(_COMPANIES, 1):
        yield privacy.krs_company(
            {
                "krs": f"{9000000 + number:010d}",
                "name": f"{name} TESTOWA {_ZOO}",
                "legal_form": _ZOO,
                "nip": _nip(number),
                "registered_on": today - timedelta(days=2000),
                "locality": "TESTOWO",
                "status": "active",
            }
        )
    yield privacy.krs_batch({"retrieved_on": today, "requests": 4, "seconds": 4})


def _ted(day: date, index: int) -> Record:
    return privacy.ted_award(
        {
            "publication_number": f"{index + 1}-{day.year}",
            "published_on": day,
            "concluded_on": day - timedelta(days=10),
            "lot_number": 1,
            "cpv": "45000000",
            "value": str(250_000 + 1000 * index),
            "currency": "PLN",
            "buyer": _buyer(index),
            "winner": _winner(index),
        }
    )


def _bzp(day: date, index: int) -> Record:
    return privacy.bzp_award(
        {
            "notice_number": f"{day.year}/BZP {index + 1:08d}",
            "published_on": day,
            "concluded_on": day - timedelta(days=5),
            "lot_number": 1,
            "cpv": "33000000",
            "value": str(40_000 + 500 * index),
            "currency": "PLN",
            "buyer": _buyer(index + 1),
            "winner": _winner(index + 2),
        }
    )


def _project(today: date, index: int) -> Record:
    return privacy.eu_funds_project(
        {
            "contract_number": f"TEST/{index:04d}",
            "beneficiary": {"name": f"{_COMPANIES[index % len(_COMPANIES)]} Testowa sp. z o.o."},
            "value": str(1_000_000 + 100_000 * index),
            "eu_amount": str(600_000),
            "currency": "PLN",
            "started_on": today - timedelta(days=30 * index),
        }
    )


def _land(data_dir: Path, source: Source, partition: Partition, items: list) -> None:
    if not all(type(item) is Record for item in items):
        raise RuntimeError("the privacy filter dropped an artificial row")
    land(data_dir, source, [partition], lambda _: items)


def seed(data_dir: Path, today: date) -> None:
    """Write artificial landing files whose newest day is the day before ``today``."""
    _land(data_dir, Source.KRS, Partition.of_day(today), list(_register(today)))
    for index in range(DAYS):
        day = today - timedelta(days=DAYS - index)
        _land(data_dir, Source.TED, Partition.of_day(day), [_ted(day, index)])
        _land(data_dir, Source.BZP, Partition.of_day(day), [_bzp(day, index)])
    projects = [_project(today, index) for index in range(1, 9)]
    _land(data_dir, Source.EU_FUNDS, Partition.of_resource(1, 1, today), projects)


def main() -> int:
    """Seed an empty data directory, build the marts and return the exit status."""
    directory = os.environ.get(DATA_DIR_ENV)
    if not directory:
        print(f"set {DATA_DIR_ENV}", file=sys.stderr)
        return 2
    data_dir = Path(directory)
    # Artificial rows must never mix with fetched ones.
    if data_dir.exists() and any(data_dir.iterdir()):
        print(f"demo: {data_dir} already holds data, use an empty directory", file=sys.stderr)
        return 2
    seed(data_dir, datetime.now(UTC).date())
    if not build(data_dir, quiet=True):
        return 1
    print(f"demo: artificial data published in {data_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
