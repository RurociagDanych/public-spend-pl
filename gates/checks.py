"""Apply every rule to staged content, commit messages and commits."""

from __future__ import annotations

import os
import re
import tempfile
from pathlib import Path, PurePosixPath

from gates import images, personal, scanners
from gates.forbidden import load_patterns
from gates.git import Entry, commit_entries, git, read_blob, staged_entries
from gates.identity import identity_problems, message_form_problems

# Allowed file types. Everything else (data, dumps, notebooks, archives, env files) is refused.
ALLOWED_SUFFIXES = {".py", ".md", ".toml", ".yml", ".yaml"}
HOOKS = {"pre-commit", "commit-msg", "pre-push"}
# SQL is allowed for the dbt project only, so a database dump elsewhere stays refused.
SQL_DIR = "transform"
# The image of the portal and of the daily run.
CONTAINER_FILES = {"Dockerfile", ".dockerignore"}
ALLOWED_NAMES = HOOKS | CONTAINER_FILES | {".gitignore", ".python-version", "LICENSE", "uv.lock"}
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
        or not (
            path.name in ALLOWED_NAMES
            or path.suffix in ALLOWED_SUFFIXES
            or (path.suffix == ".sql" and path.parts[0] == SQL_DIR)
            or images.is_screenshot(entry.path)
        )
    ):
        rules.append("file-type")
    if len(data) > MAX_BYTES:
        rules.append("file-size")
    if images.is_screenshot(entry.path):
        return rules + images.png_problems(data)
    try:
        if "\0" in data.decode("utf-8"):
            rules.append("binary")
    except UnicodeDecodeError:
        rules.append("binary")
    return rules


def _check_files(
    root: Path, entries: list[Entry], patterns: dict[str, re.Pattern[str]], snapshot: Path
) -> tuple[list[str], dict[str, str]]:
    """Check files exactly as git stores them and write them to ``snapshot`` for the scanners."""
    problems = []
    hidden = {}
    for number, entry in enumerate(entries, 1):
        name = entry.path
        path_rules = _text_rules(name, patterns)
        if path_rules:
            name = hidden[entry.path] = f"<redacted path {number}>"
            problems += [f"{name}:1: {rule}" for rule in path_rules]
        # A submodule entry has no blob to read.
        data = b"" if entry.mode == "160000" else read_blob(root, entry.blob)
        problems += [f"{name}:1: {rule}" for rule in _file_rules(entry, data)]
        # Compressed pixels match text rules by chance; the image rules allow no text in them.
        text = "" if images.is_screenshot(entry.path) else data.decode("utf-8", errors="replace")
        for row, line in enumerate(text.splitlines(), 1):
            problems += [f"{name}:{row}: {rule}" for rule in _text_rules(line, patterns)]
        target = snapshot / entry.path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    return problems, hidden


def check_snapshot(
    root: Path, entries: list[Entry], patterns: dict[str, re.Pattern[str]]
) -> list[str]:
    """Check one set of files, never the working tree."""
    with tempfile.TemporaryDirectory() as temporary:
        snapshot = Path(temporary).resolve()
        problems, hidden = _check_files(root, entries, patterns, snapshot)
        for path, row, rule in scanners.gitleaks(snapshot) + scanners.ruff(snapshot):
            problems.append(f"{hidden.get(path, path)}:{row}: {rule}")
    return problems


def _message_rules(message: str, patterns: dict[str, re.Pattern[str]]) -> list[str]:
    problems = message_form_problems(message)
    for row, line in enumerate(message.splitlines(), 1):
        problems += [f"commit message:{row}: {rule}" for rule in _text_rules(line, patterns)]
    return problems


def check_message(message: str, patterns: dict[str, re.Pattern[str]]) -> list[str]:
    """Check one commit message: form, trailers, forbidden strings, personal data, secrets."""
    problems = _message_rules(message, patterns)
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
    """Check files, message and identity of every commit reachable from ``tips``.

    Each file version is checked once, so a problem is reported at the first commit that has it.
    Ruff is not run on old commits: a newer ruff must not block history that cannot change.
    """
    if not tips:
        return []
    patterns = load_patterns(root)
    problems = []
    seen: set[Entry] = set()
    hidden = {}
    # One scanner run for the whole history: starting gitleaks costs far more than scanning.
    with tempfile.TemporaryDirectory() as temporary:
        history = Path(temporary).resolve()
        for commit in git(root, "rev-list", "--reverse", *tips).split():
            author, author_email, committer, committer_email, message = git(
                root, "show", "-s", "--format=%an%x00%ae%x00%cn%x00%ce%x00%B", commit
            ).split("\0", 4)
            found = []
            # External PR authors and GitHub merge commits use their own git identities.
            if os.environ.get("GITHUB_ACTIONS") != "true":
                found += identity_problems("author", author, author_email)
                found += identity_problems("committer", committer, committer_email)
            found += _message_rules(message, patterns)
            # A file is checked in the first commit that holds it with this content and path.
            new = [entry for entry in commit_entries(root, commit) if entry not in seen]
            seen.update(new)
            snapshot = history / commit
            (snapshot / "tree").mkdir(parents=True)
            (snapshot / "message").write_text(message, encoding="utf-8", errors="replace")
            file_problems, names = _check_files(root, new, patterns, snapshot / "tree")
            hidden |= {f"{commit}/tree/{path}": name for path, name in names.items()}
            problems += [f"{commit[:12]} {problem}" for problem in found + file_problems]
        for path, row, rule in scanners.gitleaks(history):
            commit, _, name = path.partition("/")
            name = "commit message" if name == "message" else name.removeprefix("tree/")
            problems.append(f"{commit[:12]} {hidden.get(path, name)}:{row}: {rule}")
    return problems
