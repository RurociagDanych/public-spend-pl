"""The only identity allowed to author and commit, and the commit message rules."""

from __future__ import annotations

import re

NAME = "RurociagDanych"
EMAIL = "98613664+RurociagDanych@users.noreply.github.com"

_SUBJECT = re.compile(
    r"(?:feat|fix|perf|docs|ci|refactor|chore|test|build)(?:\([\w./-]+\))?!?: \S.*"
)
_TRAILER = re.compile(
    r"(?i)^\W*(?:co-authored-by|co-developed-by|assisted-by|claude-session|made-with|"
    r"generated (?:with|by))\b"
)


def identity_problems(role: str, name: str, email: str) -> list[str]:
    """Return one problem when the ``role`` identity is not the approved one."""
    if (name, email) == (NAME, EMAIL):
        return []
    return [f"commit {role}:1: identity"]


def message_form_problems(message: str) -> list[str]:
    """Check the subject form and length and reject AI or co-author trailers."""
    lines = message.splitlines()
    number, subject = next(
        ((n, line) for n, line in enumerate(lines, 1) if line.strip() and line[0] != "#"), (1, "")
    )
    problems = []
    if not _SUBJECT.fullmatch(subject.rstrip()):
        problems.append(f"commit message:{number}: conventional-commit")
    if len(subject.rstrip()) > 72:
        problems.append(f"commit message:{number}: subject-length")
    problems += [
        f"commit message:{n}: trailer" for n, line in enumerate(lines, 1) if _TRAILER.match(line)
    ]
    return problems
