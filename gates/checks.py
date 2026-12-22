"""Apply every rule to staged content, commit messages and commits."""

from __future__ import annotations

import re
import tempfile
from pathlib import Path, PurePosixPath

from gates import personal, scanners
from gates.forbidden import load_patterns
from gates.git import Entry, commit_entries, git, read_blob, staged_entries
from gates.identity import identity_problems, message_form_problems

# Allowed file types. Everything else (data, dumps, notebooks, archives, env files) is refused.
ALLOWED_SUFFIXES = {".py", ".md", ".toml", ".yml", ".yaml", ".lock"}
ALLOWED_NAMES = {".gitignore", ".python-version", "LICENSE", "pre-commit", "commit-msg", "pre-push"}
MAX_BYTES = 200_000
MESSAGE_FILE = ".commit-message"


def _text_rules(line: str, patterns: dict[str, re.Pattern[str]]) -> list[str]:
    return [rule for rule, pattern in patterns.items() if pattern.search(line)] + sorted(
        personal.find(line)
    )


def _file_rules(entry: Entry, data: bytes) -> list[str]:
    path = PurePosixPath(entry.path)
    rules = []
    if entry.mode not in ("100644", "100755"):
        rules.append("file-mode")
    if (
        path.parts[0] == "data"
        or (path.name not in ALLOWED_NAMES and path.suffix not in ALLOWED_SUFFIXES)
    ):
        rules.append("file-type")
    if len(data) > MAX_BYTES:
        rules.append("file-size")
    try:
        if "\0" in data.decode("utf-8"):
            rules.append("binary")
    except UnicodeDecodeError:
        rules.append("binary")
    return rules


def check_snapshot(
    root: Path, entries: list[Entry], patterns: dict[str, re.Pattern[str]]
) -> list[str]:
    """Check one set of files exactly as git stores them, never the working tree."""
    problems = []
    hidden = {}
    with tempfile.TemporaryDirectory() as temporary:
        snapshot = Path(temporary).resolve()
        for number, entry in enumerate(entries, 1):
            name = entry.path
            path_rules = _text_rules(name, patterns)
            if path_rules:
                name = hidden[entry.path] = f"<redacted path {number}>"
                problems += [f"{name}:1: {rule}" for rule in path_rules]
            # A submodule entry has no blob to read.
            data = b"" if entry.mode == "160000" else read_blob(root, entry.blob)
            problems += [f"{name}:1: {rule}" for rule in _file_rules(entry, data)]
            text = data.decode("utf-8", errors="replace")
            for row, line in enumerate(text.splitlines(), 1):
                problems += [f"{name}:{row}: {rule}" for rule in _text_rules(line, patterns)]
            target = snapshot / entry.path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        for path, row, rule in scanners.gitleaks(snapshot) + scanners.ruff(snapshot):
            problems.append(f"{hidden.get(path, path)}:{row}: {rule}")
    return problems


def check_message(message: str, patterns: dict[str, re.Pattern[str]]) -> list[str]:
    """Check one commit message: form, trailers, forbidden strings, personal data, secrets."""
    # Git drops everything below the scissors line, which holds the diff in verbose mode.
    message = re.split(r"(?m)^# -+ >8 -+$", message)[0]
    problems = message_form_problems(message)
    for row, line in enumerate(message.splitlines(), 1):
        problems += [f"commit message:{row}: {rule}" for rule in _text_rules(line, patterns)]
    with tempfile.TemporaryDirectory() as temporary:
        snapshot = Path(temporary).resolve()
        (snapshot / MESSAGE_FILE).write_text(message, encoding="utf-8", errors="replace")
        found = scanners.gitleaks(snapshot)
    problems += [f"commit message:{row}: {rule}" for _, row, rule in found]
    return problems


def check_staged(root: Path) -> list[str]:
    """Check the index and the identity the next commit would get."""
    problems = []
    for role in ("author", "committer"):
        ident = git(root, "var", f"GIT_{role.upper()}_IDENT")
        match = re.match(r"(.*) <(.*)> ", ident)
        problems += identity_problems(role, match[1], match[2])
    return problems + check_snapshot(root, staged_entries(root), load_patterns(root))


def check_commits(root: Path, tips: list[str]) -> list[str]:
    """Check tree, message and identity of every commit reachable from ``tips``."""
    if not tips:
        return []
    patterns = load_patterns(root)
    problems = []
    trees: dict[str, list[str]] = {}
    for commit in git(root, "rev-list", "--reverse", *tips).split():
        tree, author, author_email, committer, committer_email, message = git(
            root, "show", "-s", "--format=%T%x00%an%x00%ae%x00%cn%x00%ce%x00%B", commit
        ).split("\0", 5)
        found = identity_problems("author", author, author_email)
        found += identity_problems("committer", committer, committer_email)
        found += check_message(message, patterns)
        if tree not in trees:
            trees[tree] = check_snapshot(root, commit_entries(root, commit), patterns)
        problems += [f"{commit[:12]} {problem}" for problem in found + trees[tree]]
    return problems
