import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from gates import identity, scanners

ROOT = Path(__file__).resolve().parents[1]
DENIED = "tajny" + "-host"


@pytest.fixture(autouse=True)
def isolated_environment(monkeypatch, tmp_path):
    for key in list(os.environ):
        if key.startswith("GIT_") or key == "GITHUB_ACTIONS":
            monkeypatch.delenv(key)
    denylist = tmp_path / "denylist"
    denylist.write_text(f"# invented\n{DENIED}\nabc\n", encoding="utf-8")
    monkeypatch.setenv("PUBLIC_SPEND_DENYLIST", str(denylist))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")


def run(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True)


def stage(repo: Path, name: str, text: str) -> None:
    (repo / name).parent.mkdir(parents=True, exist_ok=True)
    (repo / name).write_text(text, encoding="utf-8")
    assert run(repo, "add", "-f", name).returncode == 0


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    path = tmp_path / "repo"
    path.mkdir()
    run(path, "init", "-q", "-b", "main")
    run(path, "config", "user.name", identity.NAME)
    run(path, "config", "user.email", identity.EMAIL)
    return path


@pytest.fixture
def hooked(repo: Path, monkeypatch) -> Path:
    """A repository holding the real gates and hooks."""
    for name in ("gates", ".githooks"):
        shutil.copytree(ROOT / name, repo / name, ignore=shutil.ignore_patterns("__pycache__"))
    for name in (".gitignore", ".python-version", "pyproject.toml", "uv.lock", "README.md"):
        shutil.copy(ROOT / name, repo / name)
    (repo / ".tools").symlink_to(scanners.install_gitleaks().parent)
    monkeypatch.setenv("UV_PROJECT_ENVIRONMENT", sys.prefix)
    run(repo, "config", "core.hooksPath", ".githooks")
    run(repo, "add", "-A")
    result = run(repo, "commit", "-qm", "chore: add gates")
    assert result.returncode == 0, result.stderr
    return repo
