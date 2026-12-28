import io

import pytest
from conftest import DENIED, SECRET, run, stage

from gates import checks, identity, personal, scanners
from gates.__main__ import main
from gates.forbidden import DenylistError, load_patterns
from gates.git import pushed_tips

# Values are assembled here so that this file passes the gates it tests.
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


@pytest.mark.parametrize(
    ("value", "rule"),
    [
        ("NIP" + NIP, "nip"),
        ("pl" + NIP, "nip"),
        ("pl" + "-".join([NIP[:3], NIP[3:6], NIP[6:8], NIP[8:]]), "nip"),
        ("PESEL" + PESEL, "pesel"),
        ("REGON" + REGON, "regon"),
        ("tel. 22 " + "123 45 67", "phone"),
        ("tel. (22) " + "123 45 67", "phone"),
        ("tel. 601 " + "234567", "phone"),
    ],
)
def test_other_spellings_of_personal_data_are_found(value, rule):
    assert personal.find(value) == {rule}


@pytest.mark.parametrize("separator", ["-", "_", " "])
def test_denylist_matches_any_name_separator(repo, separator):
    assert load_patterns(repo)["denylist"].search(DENIED.replace("-", separator))


def allow(tmp_path, monkeypatch, *lines):
    path = tmp_path / "allowing"
    path.write_text("\n".join(lines) + "\n")
    monkeypatch.setenv("PUBLIC_SPEND_DENYLIST", str(path))


@pytest.mark.parametrize(
    ("value", "refused"),
    [
        ("portal.example.org", False),
        ("PORTAL.Example.org", False),
        ("see <https://portal.example.org/dane>, or portal.example.org.", False),
        ("https://PORTAL.example.org:8443/a/b?x=1", False),
        ("https://portal.example.org/?next=other.example.org", True),
        ("*.portal.example.org", True),
        ("example.org", True),
        ("other.example.org", True),
        ("xportal.example.org", True),
        ("my-portal.example.org", True),
        ("my_portal.example.org", True),
        ("a.portal.example.org", True),
        ("portal.example.org.other.example.org", True),
        ("portal.example.org.test", True),
        ("portal.example.org-old", True),
        ("portal.example.org_old", True),
        ("portal-example.org", True),
        ("portal.example.org and example.org", True),
        ("example.org and portal.example.org", True),
        (f"portal.example.org {DENIED}", True),
    ],
)
def test_an_allowed_name_passes_only_as_it_is(repo, tmp_path, monkeypatch, value, refused):
    allow(tmp_path, monkeypatch, "!portal.example.org", "example.org", DENIED)
    assert bool(load_patterns(repo)["denylist"].search(value)) == refused


@pytest.mark.parametrize("separator", ["-", "_", " "])
def test_an_allowed_name_matches_any_name_separator(repo, tmp_path, monkeypatch, separator):
    allow(tmp_path, monkeypatch, "my-host.org", "!the_portal.my host.org")
    denylist = load_patterns(repo)["denylist"]
    assert not denylist.search(f"the{separator}portal.my{separator}host.org")
    assert denylist.search(f"a{separator}portal.my{separator}host.org")


@pytest.mark.parametrize("other", ["portal", "example", "portal.example", "portal.example.org"])
def test_an_allowed_name_keeps_every_other_entry(repo, tmp_path, monkeypatch, other):
    allow(tmp_path, monkeypatch, "example.org", other, "!portal.example.org")
    assert load_patterns(repo)["denylist"].search("portal.example.org")


def test_every_shorter_ending_of_an_allowed_name_is_lifted(repo, tmp_path, monkeypatch):
    allow(tmp_path, monkeypatch, "org", "example.org", "!portal.example.org", "!wiki.example.org")
    denylist = load_patterns(repo)["denylist"]
    assert not denylist.search("portal.example.org wiki.example.org")
    assert denylist.search("example.org") and denylist.search("portal.org")


def test_an_allowed_name_keeps_generic_patterns(repo, tmp_path, monkeypatch):
    allow(tmp_path, monkeypatch, "example.org", "!portal.example.org")
    stage(repo, "notes.md", "ssh deploy" + "@" + "portal.example.org\n")
    problems = checks.check_staged(repo)
    assert "notes.md:1: ssh-target" in problems and "notes.md:1: denylist" not in problems


@pytest.mark.parametrize(
    "allowed",
    [
        "!portal.example.com",
        "!example.org",
        "!-example.org",
        "!*.example.org",
        "!myexample.org",
        "!example.org.pl",
        "!",
    ],
)
def test_an_allowed_name_without_an_entry_is_an_error(repo, tmp_path, monkeypatch, allowed):
    allow(tmp_path, monkeypatch, "example.org", allowed)
    with pytest.raises(DenylistError, match="no entry forbids") as error:
        load_patterns(repo)
    assert "example" not in str(error.value)


@pytest.mark.parametrize("name", ["poetry.lock", "other/yarn.lock"])
def test_only_the_uv_lock_file_is_allowed(repo, name):
    stage(repo, name, "x\n")
    stage(repo, "uv.lock", "x\n")
    assert checks.check_staged(repo) == [f"{name}:1: file-type"]


def test_replace_ref_does_not_hide_committed_content(repo):
    stage(repo, "notes.md", f"{DENIED}\n")
    run(repo, "commit", "-qm", "docs: add notes")
    bad = run(repo, "rev-parse", "HEAD:notes.md").stdout.strip()
    (repo / "good.md").write_text("fine\n")
    good = run(repo, "hash-object", "-w", "good.md").stdout.strip()
    assert run(repo, "replace", bad, good).returncode == 0
    assert any("notes.md:1: denylist" in p for p in checks.check_commits(repo, ["HEAD"]))


def test_text_below_a_scissors_line_is_checked_in_history(repo, monkeypatch):
    message = f"docs: add n\n\n# {'-' * 24} >8 {'-' * 24}\n{DENIED}"
    stage(repo, "notes.md", "fine\n")
    assert run(repo, "commit", "-q", "-m", message).returncode == 0
    problems = checks.check_commits(repo, ["HEAD"])
    assert [p.split(" ", 1)[1] for p in problems] == ["commit message:4: denylist"]
    # The hook still ignores that part, where verbose mode puts the diff.
    (repo / "message").write_text(message)
    monkeypatch.chdir(repo)
    assert main(["commit-msg", "message"]) == 0


def test_only_commits_may_be_pushed(repo, monkeypatch, capsys):
    stage(repo, "notes.md", "fine\n")
    run(repo, "commit", "-qm", "docs: add notes")
    run(repo, "tag", "light")
    run(repo, "tag", "-a", "-m", "release", "annotated")
    names = ["HEAD", "light", "annotated", "HEAD^{tree}", "HEAD:notes.md"]
    head, light, *others = [run(repo, "rev-parse", name).stdout.strip() for name in names]
    zero = "0" * 40
    lines = [f"ref {sha} ref {zero}\n" for sha in (head, light, zero, *others)]
    tips, problems = pushed_tips(repo, lines)
    assert tips == [head, head]
    assert problems == [f"pushed ref:{n}: not-a-commit" for n in (4, 5, 6)]
    monkeypatch.chdir(repo)
    monkeypatch.setattr("sys.stdin", io.StringIO(lines[3]))
    assert main(["check", "--pre-push"]) == 1
    assert "not-a-commit" in capsys.readouterr().err


def test_full_check_reports_lint_without_source_lines(repo, monkeypatch, capfd):
    (repo / "bad.py").write_text("x = undefined_name  # source-marker\n")
    monkeypatch.chdir(repo)
    assert main(["check"]) == 1
    output = "".join(capfd.readouterr())
    assert "F821" in output
    assert "source-marker" not in output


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


ORIGINALS = "originals/bzp/2026-01-05.jsonl"


@pytest.mark.parametrize(
    "name",
    [
        "rows.csv", "dump.sql", "a.ipynb", "a.zip", "data/a.py", ".env",
        ORIGINALS, f"{ORIGINALS}.gz", "tests/2026-01-05.jsonl.gz",
    ],
)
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


def test_sql_is_allowed_in_the_dbt_project_only(repo):
    stage(repo, "transform/models/one.sql", "select 1\n")
    assert checks.check_staged(repo) == []
    stage(repo, "dump.sql", "select 1\n")
    assert checks.check_staged(repo) == ["dump.sql:1: file-type"]


def test_value_in_a_file_name_is_not_echoed(repo):
    stage(repo, f"{DENIED}.md", "fine\n")
    problems = checks.check_staged(repo)
    assert problems == ["<redacted path 1>:1: denylist"]


def test_artificial_values_and_partial_tokens_pass(repo):
    text = (
        "Osoba Testowa NIP 0000000000 KRS 0009000000 REGON 990000000\n"
        "osoba@example.com +48 000 000 000 tel: 000 000 000 tel: +48 000 00 00 00\n"
        f"zzqdef xzzq {identity.EMAIL}\n"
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
        ("feat: x\n\nMade-with: Cursor", "trailer"),
        (f"feat: move to {DENIED}", "denylist"),
    ],
)
def test_bad_message_is_refused(repo, message, rule):
    assert rule in rules(checks.check_message(message, load_patterns(repo)))


@pytest.mark.parametrize(
    "content",
    [None, "", "# only a comment\n", "  # indented\n", "!portal.example.org\n"],
)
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


def test_ci_skips_owner_identity_in_commits_but_keeps_other_rules(repo, monkeypatch):
    github_email = "noreply" + "@" + "github.com"
    monkeypatch.setenv("GIT_AUTHOR_NAME", "Osoba Testowa")
    monkeypatch.setenv("GIT_AUTHOR_EMAIL", "osoba@example.com")
    monkeypatch.setenv("GIT_COMMITTER_NAME", "GitHub")
    monkeypatch.setenv("GIT_COMMITTER_EMAIL", github_email)
    stage(repo, "notes.md", "fine\n")
    assert run(repo, "commit", "-qm", "docs: add contributor note").returncode == 0

    local_problems = checks.check_commits(repo, ["HEAD"])
    assert any("commit author:1: identity" in p for p in local_problems)
    assert any("commit committer:1: identity" in p for p in local_problems)

    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    assert checks.check_commits(repo, ["HEAD"]) == []

    stage(repo, "bad.md", f"see {HOME}\n{MAIL}\n")
    assert run(repo, "commit", "-qm", "not conventional").returncode == 0
    ci_problems = checks.check_commits(repo, ["HEAD"])
    assert {"conventional-commit", "home-path", "email"} <= rules(ci_problems)
