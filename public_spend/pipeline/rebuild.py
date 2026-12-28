"""Write landing files again from the stored original notices, without any request.

The parser, privacy filter, writer and checks are those of a fetched day; only the source of the
notices differs.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from datetime import date, timedelta
from functools import partial
from pathlib import Path

from public_spend import originals
from public_spend.__main__ import JOBS, skipped_errors
from public_spend.krs.known import known_ids
from public_spend.landing import AlreadyRunning, Partition, land, partition_path
from public_spend.privacy import Source
from public_spend.tally import check


def rebuild(
    data_dir: Path, source: Source, first: date, last: date, report: Callable[[str], None]
) -> bool:
    """Rebuild the days from ``first`` to ``last`` that have originals; False when one failed.

    Raises ``AlreadyRunning`` when another command holds the source.
    """

    def stored() -> Iterator[Partition]:
        # ``land`` reads this under the source lock, so no fetch changes the answer meanwhile.
        for number in range((last - first).days + 1):
            day = Partition.of_day(first + timedelta(days=number))
            if not originals.originals_path(data_dir, source, day.day).exists():
                report(f"{source} {day.name}: no originals, left alone")
            elif partition_path(data_dir / "backfill", source, day).exists():
                # Landing it here would publish a day whose month has not passed its checks.
                report(f"{source} {day.name}: waits in the backfill, left alone")
            else:
                yield day

    job = JOBS[source]
    notices = partial(originals.read, data_dir, source)
    try:
        failed = land(
            data_dir,
            source,
            stored(),
            partial(job.collect, None, known_ids=known_ids(data_dir), notices=notices),
            replace=True,
            report=report,
            skip=(*skipped_errors(job), originals.Unreadable),
            check=partial(check, source),
        )
    except AlreadyRunning:
        raise
    except Exception as error:
        # A message or traceback can quote a notice.
        report(f"{source}: rebuild failed with {type(error).__name__}")
        return False
    return not failed
