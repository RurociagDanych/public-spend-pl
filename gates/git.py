"""Read staged and committed content from git."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import NamedTuple


class Entry(NamedTuple):
    """One file in the index or in a commit tree."""

    mode: str
    blob: str
    path: str


def _environment() -> dict[str, str]:
    return os.environ | {"GIT_NO_REPLACE_OBJECTS": "1"}


def git(root: Path, *args: str, check: bool = True) -> str:
    """Run git in ``root`` and return its output, ignoring replace refs."""
    return subprocess.run(
        ["git", *args],
        cwd=root,
        check=check,
        capture_output=True,
        env=_environment(),
    ).stdout.decode("utf-8", errors="surrogateescape")


def staged_entries(root: Path) -> list[Entry]:
    """Return every file in the index, which is what the next commit will contain."""
    entries = []
    for record in filter(None, git(root, "ls-files", "--stage", "-z").split("\0")):
        meta, path = record.split("\t", 1)
        mode, blob, _stage = meta.split()
        entries.append(Entry(mode, blob, path))
    return entries


def commit_entries(root: Path, commit: str) -> list[Entry]:
    """Return every file in the tree of ``commit``."""
    entries = []
    for record in filter(None, git(root, "ls-tree", "-r", "-z", "--full-tree", commit).split("\0")):
        meta, path = record.split("\t", 1)
        mode, _kind, blob = meta.split()
        entries.append(Entry(mode, blob, path))
    return entries


def read_blob(root: Path, blob: str) -> bytes:
    """Return the raw content of one blob."""
    return subprocess.run(
        ["git", "cat-file", "blob", blob],
        cwd=root,
        check=True,
        capture_output=True,
        env=_environment(),
    ).stdout
