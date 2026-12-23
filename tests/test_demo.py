from datetime import date

from public_spend import demo
from public_spend.privacy import Source
from public_spend.tally import tally


def test_demo_lands_every_source_and_never_writes_beside_other_data(tmp_path, monkeypatch, capsys):
    built = []
    monkeypatch.setattr(demo, "build", lambda data_dir, quiet: built.append(data_dir) or True)
    monkeypatch.setenv("PUBLIC_SPEND_DATA_DIR", str(tmp_path))
    assert demo.main() == 0 and built == [tmp_path]
    for source in Source:
        files = sorted((tmp_path / "landing" / source).glob("*.jsonl.gz"))
        assert files and all(tally(path, source).kept for path in files)
        assert not any(tally(path, source).dropped for path in files)
    assert demo.main() == 2 and "already holds data" in capsys.readouterr().err
    assert built == [tmp_path]


def test_demo_data_ends_the_day_before_the_run(tmp_path):
    demo.seed(tmp_path, date(2026, 3, 1))
    days = sorted(path.name[:10] for path in (tmp_path / "landing" / "ted").glob("*.gz"))
    assert len(days) == demo.DAYS and days[-1] == "2026-02-28"
