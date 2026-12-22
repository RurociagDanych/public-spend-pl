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


class DenylistError(Exception):
    """Raised when the private denylist is required but cannot be used."""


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
    entries = [line.strip() for line in lines if line.strip() and not line.startswith("#")]
    if not entries:
        raise DenylistError("denylist is empty")
    # An entry matches only as a whole token, so a short one does not hit inside longer words.
    # Names are written with hyphens, underscores or spaces depending on where they appear.
    joined = "|".join(re.sub(r"\\[- ]|_", "[-_ ]", re.escape(entry)) for entry in entries)
    return GENERIC | {"denylist": re.compile(rf"(?<![^\W_])(?:{joined})(?![^\W_])", re.IGNORECASE)}
