"""Command line entry: setup, the two commit hooks and the full check."""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from gates import checks, scanners
from gates.forbidden import DENYLIST_KEY, DenylistError, load_patterns
from gates.git import git, pushed_tips


def _report(problems: list[str]) -> int:
    for problem in problems:
        print(problem.encode("utf-8", "replace").decode(), file=sys.stderr)
    if problems:
        print(f"gates: refused, {len(problems)} problem(s)", file=sys.stderr)
    return 1 if problems else 0


def _setup(root: Path, denylist: str | None) -> int:
    git(root, "config", "core.hooksPath", ".githooks")
    if denylist:
        git(root, "config", DENYLIST_KEY, str(Path(denylist).expanduser().resolve()))
    scanners.install_gitleaks()
    load_patterns(root)
    print("gates: hooks enabled")
    return 0


def _check(root: Path, pre_push: bool) -> int:
    """Run lint, tests and the history check; as pre-push, check the commits being pushed."""
    if pre_push:
        tips, refused = pushed_tips(root, sys.stdin)
        if refused:
            return _report(refused)
    else:
        tips = git(root, "rev-parse", "--verify", "--quiet", "HEAD", check=False).split()
    # Hooks export GIT_DIR and friends, which would redirect the tests' temporary repositories.
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    # Fetched here once: the tests and the history check would otherwise both download it.
    scanners.install_gitleaks()
    # The history check runs beside the tests, on the core they leave free.
    with ThreadPoolExecutor(1) as pool:
        history = pool.submit(checks.check_commits, root, tips)
        for command in (["ruff", "check", "--output-format", "concise", "."], ["pytest", "-q"]):
            if subprocess.run([sys.executable, "-m", *command], cwd=root, env=env).returncode:
                print(f"gates: {command[0]} failed", file=sys.stderr)
                return 1
        status = _report(history.result())
    if not status:
        print("gates: all checks passed")
    return status


def main(argv: list[str] | None = None) -> int:
    """Run one gate command in the current repository and return its exit status."""
    parser = argparse.ArgumentParser(prog="gates")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("setup").add_argument("--denylist", help="private denylist file")
    commands.add_parser("pre-commit")
    commands.add_parser("commit-msg").add_argument("file")
    commands.add_parser("check").add_argument("--pre-push", action="store_true")
    args = parser.parse_args(argv)
    root = Path(git(Path.cwd(), "rev-parse", "--show-toplevel").strip())
    try:
        if args.command == "setup":
            return _setup(root, args.denylist)
        if args.command == "pre-commit":
            return _report(checks.check_staged(root))
        if args.command == "commit-msg":
            message = Path(args.file).read_text(encoding="utf-8", errors="replace")
            # Verbose mode puts the diff below the scissors line and git drops it. Other modes
            # keep that text, which the history check then reads verbatim.
            message = re.split(r"(?m)^# -+ >8 -+$", message)[0]
            return _report(checks.check_message(message, load_patterns(root)))
        return _check(root, args.pre_push)
    except (DenylistError, RuntimeError, OSError) as error:
        print(f"gates: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
