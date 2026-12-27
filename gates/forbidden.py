"""Forbidden strings: committed generic patterns and a private denylist."""

from __future__ import annotations

import os
import re
from pathlib import Path

from gates.git import git

GENERIC = {
    "home-path": re.compile(
        r"(?<![\w.-])/(?:home|Users)/[A-Za-z_]|(?<![\w.-])/(?:root)/|[A-Za-z]:\\{1,2}Users\\"
    ),
    "private-ip": re.compile(
        r"(?<![\d.])(?:10\.\d{1,3}|192\.168|172\.(?:1[6-9]|2\d|3[01])|"
        r"100\.(?:6[4-9]|[7-9]\d|1[01]\d|12[0-7]))(?:\.\d{1,3}){2}(?!\.?\d)"
    ),
    "aws-account-id": re.compile(r"(?<![A-Za-z0-9])\d{12}(?![A-Za-z0-9])"),
    "aws-arn": re.compile(r"\barn:aws[a-z-]*:"),
    "s3-uri": re.compile(r"\bs3[an]?://[A-Za-z0-9]"),
    "ssh-target": re.compile(
        r"\bssh://|(?<![\w.-])[\w.-]+@[A-Za-z][\w.-]*:(?:~|/|[\w.-]+/)|"
        r"\bssh\s+(?:-\w+\s+\S+\s+)*[\w.-]+@[\w.-]+"
    ),
}
DENYLIST_ENV = "PUBLIC_SPEND_DENYLIST"
DENYLIST_KEY = "gates.denylist"
_TOKEN_START = r"(?<![^\W_])"
_TOKEN_END = r"(?![^\W_])"
# An allowed name is exact: it is no part of a longer host name on either side.
_NAME_START = r"(?<![\w.-])"
_NAME_END = r"(?![\w-]|\.[\w-])"


class DenylistError(Exception):
    """Raised when the private denylist is required but cannot be used."""


def _spelled(name: str) -> str:
    # Names are written with hyphens, underscores or spaces depending on where they appear.
    return re.sub(r"\\[- ]|_", "[-_ ]", re.escape(name))


def _denylist(entries: list[str], allowed: list[str]) -> re.Pattern[str]:
    # An entry matches everywhere except as the ending of a longer name that is allowed.
    guards = dict.fromkeys(entries, "")
    for name in allowed:
        covered = False
        for entry in guards:
            ending = re.search(rf"{_TOKEN_START}{_spelled(entry)}\Z", name, re.IGNORECASE)
            # Separators alone in front would allow the entry itself after a space.
            if ending and re.search(r"[^\W_]", name[: ending.start()]):
                covered = True
                before = _NAME_START + _spelled(name[: ending.start()])
                guards[entry] += rf"(?!(?<={before}){_spelled(entry)}{_NAME_END})"
        if not covered:
            raise DenylistError("denylist allows a name (a line with !) that no entry forbids")
    # An entry matches only as a whole token, so a short one does not hit inside longer words.
    joined = "|".join(guard + _spelled(entry) for entry, guard in guards.items())
    return re.compile(rf"{_TOKEN_START}(?:{joined}){_TOKEN_END}", re.IGNORECASE)


def load_patterns(root: Path) -> dict[str, re.Pattern[str]]:
    """Return generic patterns plus the denylist; only GitHub Actions may run without it."""
    configured = os.environ.get(DENYLIST_ENV) or git(
        root, "config", "--get", DENYLIST_KEY, check=False
    ).strip()
    if not configured:
        if os.environ.get("GITHUB_ACTIONS") == "true":
            print("gates: CI run, generic forbidden patterns only, private denylist not checked")
            return dict(GENERIC)
        raise DenylistError(f"denylist not configured: set {DENYLIST_ENV} or run setup")
    try:
        lines = Path(configured).expanduser().read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError):
        raise DenylistError("denylist is missing or unreadable") from None
    names = [name for line in lines if (name := line.strip()) and not name.startswith("#")]
    entries = [name for name in names if not name.startswith("!")]
    if not entries:
        raise DenylistError("denylist is empty")
    allowed = [name[1:].strip() for name in names if name.startswith("!")]
    return GENERIC | {"denylist": _denylist(entries, allowed)}
