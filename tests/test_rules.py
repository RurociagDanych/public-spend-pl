import pytest
from conftest import DENIED, stage

from gates import checks, identity, personal, scanners
from gates.forbidden import DenylistError, load_patterns

# Values are assembled here so that this file passes the gates it tests.
SECRET = "ghp_" + "n4Qz8Lw2Rt6Yb1Vc9Xm3Kd7Pf5Hs0Ga2Je4U"[:36]
HOME = "/" + "home" + "/someone/project"
PESEL = "4405140" + "1359"
NIP = "526000" + "1246"
REGON = "12345" + "6785"
MAIL = "jan.testowy" + "@" + "firma.pl"


REAL_GITLEAKS = scanners.gitleaks


@pytest.fixture(autouse=True)
def no_gitleaks(monkeypatch):
    """Starting gitleaks takes half a second; only the secret test needs it."""
    monkeypatch.setattr(scanners, "gitleaks", lambda snapshot: [])


def test_secret_is_refused_in_a_file_and_in_a_message(repo, monkeypatch):
    monkeypatch.setattr(scanners, "gitleaks", REAL_GITLEAKS)
    stage(repo, "notes.md", f"fine\ntoken = '{SECRET}'\n")
    problems = checks.check_staged(repo)
    problems += checks.check_message(f"docs: x\n\n{SECRET}", load_patterns(repo))
    assert problems == ["notes.md:2: secret:github-pat", "commit message:3: secret:github-pat"]


def rules(problems):
    return {problem.rsplit(": ", 1)[1] for problem in problems}


@pytest.mark.parametrize(
    ("value", "rule"),
    [
        (f"see {HOME}", "home-path"),
        (f"host {DENIED}", "denylist"),
        ("10." + "1.2.3", "private-ip"),
        ("1234567" + "89013", "aws-account-id"),
        ("arn:" + "aws:iam::", "aws-arn"),
        ("s3:" + "//bucket", "s3-uri"),
        ("ssh " + "deploy@box", "ssh-target"),
        (PESEL, "pesel"),
        (f"PL{NIP}", "nip"),
        ("-".join([NIP[:3], NIP[3:6], NIP[6:8], NIP[8:]]), "nip"),
        (REGON, "regon"),
        (MAIL, "email"),
        ("+48 " + "601 " + "234 567", "phone"),
        ("601-" + "234-567", "phone"),
    ],
)
def test_bad_staged_value_is_refused_with_line_and_without_value(repo, value, rule):
    stage(repo, "notes.md", f"fine\n{value}\n")
    problems = checks.check_staged(repo)
    assert f"notes.md:2: {rule}" in problems
    assert not any(value in problem for problem in problems)


@pytest.mark.parametrize("name", ["rows.csv", "dump.sql", "a.ipynb", "a.zip", "data/a.py", ".env"])
def test_data_file_is_refused(repo, name):
    stage(repo, name, "x = 1\n")
    assert f"{name}:1: file-type" in checks.check_staged(repo)


def test_oversized_binary_and_symlink_are_refused(repo):
    stage(repo, "big.md", "a" * (checks.MAX_BYTES + 1))
    stage(repo, "blob.md", "\0")
    (repo / "link.md").symlink_to("big.md")
    stage_result = checks.git(repo, "add", "link.md")
    assert stage_result == ""
    assert {"file-size", "binary", "file-mode"} <= rules(checks.check_staged(repo))


def test_lint_error_is_refused(repo):
    stage(repo, "bad.py", "import os\n")
    assert "bad.py:1: ruff:F401" in checks.check_staged(repo)


def test_value_in_a_file_name_is_not_echoed(repo):
    stage(repo, f"{DENIED}.md", "fine\n")
    problems = checks.check_staged(repo)
    assert problems == ["<redacted path 1>:1: denylist"]


def test_artificial_values_and_partial_tokens_pass(repo):
    text = (
        "Osoba Testowa NIP 0000000000 KRS 0009000000 REGON 990000000\n"
        "osoba@example.com +48 000 000 000 tel: 000 000 000\n"
        f"abcdef xabc {identity.EMAIL}\n"
    )
    stage(repo, "ok.md", text)
    assert checks.check_staged(repo) == []


def test_artificial_regon_prefix_needs_no_allowlist():
    assert personal.is_valid_regon("99" + "0000000")
    assert personal.find("99" + "0000000") == set()


@pytest.mark.parametrize("role", ["AUTHOR", "COMMITTER"])
def test_wrong_identity_is_refused(repo, monkeypatch, role):
    monkeypatch.setenv(f"GIT_{role}_EMAIL", "other@example.com")
    assert checks.check_staged(repo) == [f"commit {role.lower()}:1: identity"]


@pytest.mark.parametrize(
    ("message", "rule"),
    [
        ("added things", "conventional-commit"),
        ("feat: " + "x" * 67, "subject-length"),
        ("feat: x\n\nCo-Authored-By: Osoba Testowa", "trailer"),
        ("feat: x\n\nGenerated with a tool", "trailer"),
        (f"feat: move to {DENIED}", "denylist"),
    ],
)
def test_bad_message_is_refused(repo, message, rule):
    assert rule in rules(checks.check_message(message, load_patterns(repo)))


@pytest.mark.parametrize("content", [None, "", "# only a comment\n"])
def test_unusable_denylist_fails_closed(repo, tmp_path, monkeypatch, content):
    path = tmp_path / "other"
    if content is not None:
        path.write_text(content)
    monkeypatch.setenv("PUBLIC_SPEND_DENYLIST", str(path))
    with pytest.raises(DenylistError):
        load_patterns(repo)


def test_only_ci_may_run_without_a_denylist(repo, monkeypatch, capsys):
    monkeypatch.delenv("PUBLIC_SPEND_DENYLIST")
    with pytest.raises(DenylistError):
        load_patterns(repo)
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    assert "denylist" not in load_patterns(repo)
    assert "generic forbidden patterns only" in capsys.readouterr().out
