"""Fetch KRS numbers into landing files: the fixed sample and the bulletin refresh."""

from __future__ import annotations

import json
import random
from collections.abc import Callable, Iterator, Sequence
from datetime import date, timedelta
from functools import partial
from pathlib import Path

from public_spend import privacy
from public_spend.fetch import FetchError, SourceStopped
from public_spend.krs.api import EARLIEST_BULLETIN, Register
from public_spend.krs.extract import parse_extract
from public_spend.landing import (
    Partition,
    land,
    partition_path,
    source_lock,
    write_partition,
)
from public_spend.privacy import Drop, Record, Source
from public_spend.tally import QualityError, check_filter

FULL_RANGE = 1_300_000
SAMPLE_SIZE = 10_000
SEED = 20261222
BATCH = 100
CHECK = partial(check_filter, Source.KRS)
_ERRORS_IN_A_ROW = 5
# After this many broken bulletin days in a row an extract shows whether the service works.
BROKEN_IN_A_ROW = 5
_PROBE = "0000000001"
# A bulletin missing this recently may only be late, so the day is asked for again.
UNSETTLED_DAYS = 3


class Collector:
    """Turn KRS numbers into filtered items; stops the run when errors come in a row."""

    def __init__(self, register: Register, today: date, canary: str | None = None) -> None:
        self._register = register
        self.today = today
        self._errors = 0
        # A number known to answer: it tells a broken number from a broken service.
        self.canary = canary
        self.broken = 0

    def bulletin(self, day: date) -> list[str] | None:
        """The numbers of the bulletin of ``day``, or None when there is none.

        Raises ``FetchError`` or ``ValueError`` for a broken day and ``SourceStopped`` when
        extracts fail too, which is an outage.
        """
        try:
            body = self._register.bulletin(day)
            numbers = None if body is None else bulletin_numbers(body)
        except SourceStopped:
            raise
        except (FetchError, ValueError):
            self.broken += 1
            if self.broken % BROKEN_IN_A_ROW == 0:
                if self._register.extract(self.canary or _PROBE)[0] == "error":
                    raise SourceStopped(Source.KRS, None, "bulletins and extracts fail") from None
            raise
        self.broken = 0
        return numbers

    def collect(self, numbers: Sequence[str]) -> Iterator[Record | Drop]:
        """One item per number, then the batch record with what the numbers cost."""
        started, requests = self._register.clock(), self._register.requests
        for krs in numbers:
            yield self._one(krs)
        yield privacy.krs_batch(
            {
                "retrieved_on": self.today,
                "requests": self._register.requests - requests,
                "seconds": round(self._register.clock() - started),
                "numbers": len(numbers),
            }
        )

    def _one(self, krs: str) -> Record | Drop:
        outcome, parsed = self._ask(krs)
        if outcome != "error":
            self._errors = 0
            if parsed and self.canary:
                self.canary = krs
        elif self.canary and self._ask(self.canary)[1]:
            self._errors = 0
        else:
            self._errors += 1
        if self._errors >= _ERRORS_IN_A_ROW:
            raise SourceStopped(Source.KRS, None, "stopped after errors in a row")
        if parsed is None:
            return privacy.krs_lookup({"krs": krs, "outcome": outcome})
        return privacy.krs_company(parsed)

    def _ask(self, krs: str) -> tuple[str, dict[str, object] | None]:
        outcome, body = self._register.extract(krs)
        if outcome != "found":
            return outcome, None
        try:
            return outcome, parse_extract(body, krs)
        except Exception:
            # The message could quote the body.
            return "error", None


def sample_batches(today: date) -> list[tuple[Partition, list[str]]]:
    """The sampled numbers, the same on every run, cut into partitions."""
    picked = sorted(random.Random(SEED).sample(range(1, FULL_RANGE + 1), SAMPLE_SIZE))
    batches = [picked[start : start + BATCH] for start in range(0, len(picked), BATCH)]
    return [
        (
            Partition.of_numbers(batch[0], batch[-1], today),
            [f"{number:010d}" for number in batch],
        )
        for batch in batches
    ]


def run_sample(
    data_dir: Path, register: Register, today: date, report: Callable[[str], None]
) -> None:
    """Fetch every unfinished sample partition."""
    batches = sample_batches(today)
    numbers = {partition.name: batch for partition, batch in batches}
    collector = Collector(register, today)
    land(
        data_dir,
        Source.KRS,
        [partition for partition, _ in batches],
        lambda partition: collector.collect(numbers[partition.name]),
        report=report,
        check=CHECK,
    )


def bulletin_numbers(body: bytes) -> list[str]:
    """The distinct numbers of a bulletin, in ten digits. Raises ``ValueError`` otherwise."""
    listed = json.loads(body)
    if not isinstance(listed, list):
        raise ValueError("a bulletin is a list of numbers")
    numbers = [str(item) for item in listed]
    if not all(number.isascii() and number.isdigit() and len(number) <= 10 for number in numbers):
        raise ValueError("a bulletin is a list of numbers")
    return list(dict.fromkeys(number.zfill(10) for number in numbers))


def refresh(
    data_dir: Path,
    register: Register,
    first: date,
    last: date,
    today: date,
    report: Callable[[str], None],
) -> None:
    """Refetch the numbers changed on each finished day from ``first`` to ``last``."""
    with source_lock(data_dir, Source.KRS):
        refresh_days(data_dir, Collector(register, today), first, last, today, report)


def refresh_days(
    data_dir: Path,
    collector: Collector,
    first: date,
    last: date,
    today: date,
    report: Callable[[str], None],
    seen: Callable[[int], None] = lambda highest: None,
    check: Callable[[Path, Path], None] = CHECK,
) -> None:
    """``refresh`` for a caller that holds the lock.

    ``seen`` gets the highest number of a bulletin before its file exists, so a kill cannot lose
    it. A broken bulletin does not hold up the later days; they are all tried, then it raises.
    """
    day, failed, status = max(first, EARLIEST_BULLETIN), [], None
    while day <= min(last, today - timedelta(days=1)):
        partition = Partition.of_day(day)
        path = partition_path(data_dir, Source.KRS, partition)
        if path.exists():
            report(f"krs {partition.name}: already finished")
        else:
            try:
                numbers = collector.bulletin(day)
            except SourceStopped:
                raise
            except (FetchError, ValueError) as error:
                failed.append(partition.name)
                # A ValueError is a 200 or 204 that is not a list.
                status = getattr(error, "status", 200)
            else:
                if numbers is None and today - day <= timedelta(days=UNSETTLED_DAYS):
                    report(f"krs {partition.name}: no bulletin yet")
                else:
                    numbers = numbers or []
                    seen(max(map(int, numbers), default=0))
                    items = collector.collect(numbers)
                    try:
                        write_partition(path, Source.KRS, partition, items, check)
                    except QualityError:
                        failed.append(partition.name)
                        status = 200
                        report(f"krs {partition.name}: failed its checks, not written")
                    else:
                        report(f"krs {partition.name}: written")
        day += timedelta(days=1)
    if failed:
        raise FetchError(Source.KRS, status, f"bulletins failed: {', '.join(failed)}")
