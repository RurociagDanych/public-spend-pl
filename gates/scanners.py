"""Run the external scanners, pinned gitleaks and ruff, over a materialized snapshot."""

from __future__ import annotations

import hashlib
import io
import json
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path

GITLEAKS_VERSION = "8.30.1"
# Checksum of the linux x64 release archive.
GITLEAKS_SHA256 = "551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb"
GITLEAKS = Path(__file__).resolve().parents[1] / ".tools" / f"gitleaks-{GITLEAKS_VERSION}"


def install_gitleaks() -> Path:
    """Return the pinned gitleaks binary, downloading and verifying it when absent."""
    if GITLEAKS.is_file():
        return GITLEAKS
    url = (
        "https://github.com/gitleaks/gitleaks/releases/download/"
        f"v{GITLEAKS_VERSION}/gitleaks_{GITLEAKS_VERSION}_linux_x64.tar.gz"
    )
    with urllib.request.urlopen(url, timeout=60) as response:
        archive = response.read()
    if hashlib.sha256(archive).hexdigest() != GITLEAKS_SHA256:
        raise RuntimeError("gitleaks archive checksum mismatch")
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        binary = tar.extractfile("gitleaks").read()
    GITLEAKS.parent.mkdir(exist_ok=True)
    partial = GITLEAKS.with_suffix(".part")
    partial.write_bytes(binary)
    partial.chmod(0o755)
    partial.replace(GITLEAKS)
    return GITLEAKS


def gitleaks(snapshot: Path) -> list[tuple[str, int, str]]:
    """Return (path, line, rule) for each secret found; values never leave the report file."""
    with tempfile.TemporaryDirectory() as work:
        config, report = Path(work, "config.toml"), Path(work, "report.json")
        # An explicit config stops a committed one from weakening the scan.
        config.write_text("[extend]\nuseDefault = true\n", encoding="utf-8")
        result = subprocess.run(
            [
                install_gitleaks(), "dir", snapshot, "--config", config, "--redact",
                "--ignore-gitleaks-allow", "--no-banner", "--log-level", "error",
                "--report-format", "json", "--report-path", report, "--exit-code", "2",
            ],
            cwd=work,
            capture_output=True,
        )  # fmt: skip
        if result.returncode not in (0, 2):
            raise RuntimeError("gitleaks failed to run")
        return [
            (str(Path(f["File"]).relative_to(snapshot)), f["StartLine"], f"secret:{f['RuleID']}")
            for f in json.loads(report.read_text(encoding="utf-8"))
        ]


def ruff(snapshot: Path) -> list[tuple[str, int, str]]:
    """Return (path, line, rule) for each ruff finding, without messages that quote code."""
    result = subprocess.run(
        [sys.executable, "-m", "ruff", "check", "--no-cache", "--no-respect-gitignore",
         "--output-format", "json", "."],
        cwd=snapshot,
        capture_output=True,
    )  # fmt: skip
    if result.returncode not in (0, 1):
        raise RuntimeError("ruff failed to run")
    return [
        (
            str(Path(f["filename"]).relative_to(snapshot.resolve())),
            f["location"]["row"],
            f"ruff:{f['code']}",
        )
        for f in json.loads(result.stdout)
    ]
