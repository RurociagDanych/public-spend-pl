"""The original notices of a BZP or TED day, kept privately when the operator asks for it.

One gzipped JSON line per notice, as the ``day_notices`` of the source gives it. The files name
natural persons: they are never published, logged or quoted, and only a rebuild reads them.
"""

from __future__ import annotations

import gzip
import json
import os
import shutil
import zlib
from collections.abc import Callable, Iterable, Iterator
from datetime import date
from pathlib import Path

from public_spend.fetch import Client
from public_spend.landing import originals_dir, replacing
from public_spend.privacy import Source

ORIGINALS_ENV = "PUBLIC_SPEND_ORIGINALS"
MIN_FREE_BYTES = 5e9


class Unreadable(Exception):
    """A stored file is damaged. The message quotes nothing of it."""


def wanted() -> bool:
    """True when the operator asked to keep originals; any value but ``keep`` means no."""
    return os.environ.get(ORIGINALS_ENV) == "keep"


def originals_path(data_dir: Path, source: Source, day: date) -> Path:
    """Where the originals of one day are."""
    return originals_dir(data_dir, source) / f"{day.isoformat()}.jsonl.gz"


def _private_directory(directory: Path) -> None:
    for level in (directory.parent, directory):
        level.mkdir(mode=0o700, exist_ok=True)
        # The umask cuts the mode of mkdir, and an existing directory keeps its own.
        level.chmod(0o700)


def fetch_and_keep(
    data_dir: Path,
    source: Source,
    fetch: Callable[[Client, date], Iterable[dict]],
    report: Callable[[str], None],
    client: Client,
    day: date,
) -> list[dict]:
    """The notices that ``fetch`` gives for ``day``, stored before anything parses them.

    A day that cannot be stored is reported and still returned: landing matters more. The caller
    holds the ``source_lock`` of ``data_dir``.
    """
    # The whole day first: an incomplete one raises here and leaves the older file.
    notices = list(fetch(client, day))
    path = originals_path(data_dir, source, day)
    try:
        _private_directory(path.parent)
        if shutil.disk_usage(path.parent).free < MIN_FREE_BYTES:
            report(f"{source} {day}: originals not kept: less than 5 GB free")
            return notices
        with replacing(path, private=True) as text:
            for notice in notices:
                # ASCII escapes also carry a lone surrogate, which UTF-8 cannot.
                print(json.dumps(notice), file=text)
    except OSError as error:
        report(f"{source} {day}: originals not kept: {type(error).__name__}")
    return notices


def read(data_dir: Path, source: Source, client: None, day: date) -> Iterator[dict]:
    """The stored notices of ``day``, in place of the ``day_notices`` of the source."""
    path = originals_path(data_dir, source, day)
    try:
        # gzip reads a file of no bytes as an empty day; a stored empty day has a header.
        if not path.stat().st_size:
            raise EOFError
        with gzip.open(path, "rt", encoding="utf-8") as text:
            for line in text:
                yield json.loads(line)
    except (OSError, EOFError, ValueError, zlib.error):
        raise Unreadable("the stored originals cannot be read") from None
