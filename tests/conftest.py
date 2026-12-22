import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from gates import identity, scanners

ROOT = Path(__file__).resolve().parents[1]
DENIED = "tajny" + "-host"
SECRET = "ghp_" + "n4Qz8Lw2Rt6Yb1Vc9Xm3Kd7Pf5Hs0Ga2Je4U"[:36]


@pytest.fixture(autouse=True)
def isolated_environment(monkeypatch, tmp_path):
    for key in list(os.environ):
        if key.startswith("GIT_") or key == "GITHUB_ACTIONS":
            monkeypatch.delenv(key)
    denylist = tmp_path / "denylist"
    denylist.write_text(f"# invented\n{DENIED}\nzzq\n", encoding="utf-8")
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


@pytest.fixture(scope="session")
def template(tmp_path_factory) -> Path:
    """The real gates and hooks, committed once per test session."""
    path = tmp_path_factory.mktemp("template") / "repo"
    path.mkdir()
    for name in ("gates", ".githooks"):
        shutil.copytree(ROOT / name, path / name, ignore=shutil.ignore_patterns("__pycache__"))
    for name in (".gitignore", ".python-version", "pyproject.toml", "uv.lock", "README.md"):
        shutil.copy(ROOT / name, path / name)
    (path / ".tools").symlink_to(scanners.install_gitleaks().parent)
    run(path, "init", "-q", "-b", "main")
    run(path, "config", "user.name", identity.NAME)
    run(path, "config", "user.email", identity.EMAIL)
    run(path, "add", "-A")
    # The hooks are enabled afterwards: the tests below exercise them.
    assert run(path, "commit", "-qm", "chore: add gates").returncode == 0
    run(path, "config", "core.hooksPath", ".githooks")
    return path


@pytest.fixture
def hooked(template: Path, tmp_path: Path, monkeypatch) -> Path:
    """A private copy of the template repository."""
    monkeypatch.setenv("UV_PROJECT_ENVIRONMENT", sys.prefix)
    return shutil.copytree(template, tmp_path / "hooked", symlinks=True)
