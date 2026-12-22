from conftest import DENIED, SECRET, run, stage

from gates import checks


def test_staged_content_is_checked_after_the_working_tree_is_fixed(hooked):
    stage(hooked, "notes.md", f"{DENIED}\n")
    (hooked / "notes.md").write_text("fine\n")
    result = run(hooked, "commit", "-m", "docs: add notes")
    assert result.returncode != 0
    assert "notes.md:1: denylist" in result.stderr
    assert DENIED not in result.stderr


def test_author_override_is_refused_by_the_hook(hooked):
    stage(hooked, "notes.md", "fine\n")
    result = run(hooked, "commit", "--author", "A <a@example.com>", "-m", "docs: add notes")
    assert result.returncode != 0
    assert "commit author:1: identity" in result.stderr


def test_commit_msg_hook_refuses_bad_subject(hooked):
    stage(hooked, "notes.md", "fine\n")
    result = run(hooked, "commit", "-m", "added notes")
    assert result.returncode != 0
    assert "conventional-commit" in result.stderr


def test_range_check_catches_a_commit_made_without_hooks(hooked, monkeypatch):
    stage(hooked, "rows.csv", f"{DENIED}\ntoken = '{SECRET}'\n")
    with monkeypatch.context() as wrong:
        for role in ("AUTHOR", "COMMITTER"):
            wrong.setenv(f"GIT_{role}_EMAIL", "other@example.com")
        message = f"added rows\n\n{SECRET}"
        assert run(hooked, "commit", "--no-verify", "-m", message).returncode == 0
    run(hooked, "rm", "-q", "rows.csv")
    assert run(hooked, "commit", "-qm", "chore: drop rows").returncode == 0
    problems = checks.check_commits(hooked, ["HEAD"])
    rules = {problem.split(" ", 1)[1] for problem in problems}
    assert rules == {
        "commit author:1: identity",
        "commit committer:1: identity",
        "rows.csv:1: denylist",
        "rows.csv:1: file-type",
        "rows.csv:2: secret:github-pat",
        "commit message:1: conventional-commit",
        "commit message:3: secret:github-pat",
    }
