from datetime import date

import pytest

from public_spend import demo
from public_spend.privacy import Source
from public_spend.tally import tally


def test_demo_lands_every_source_and_never_writes_beside_other_data(tmp_path, monkeypatch, capsys):
    built = []
    monkeypatch.setattr(demo, "build", lambda data_dir, quiet: built.append(data_dir) or True)
    data = tmp_path / "data"
    monkeypatch.setenv("PUBLIC_SPEND_DATA_DIR", str(data))
    assert demo.main() == 0 and built == [data]
    for source in Source:
        files = sorted((data / "landing" / source).glob("*.jsonl.gz"))
        assert files and sum(tally(path, source).kept for path in files)
        assert not any(tally(path, source).dropped for path in files)
        # A first look shows a masked winner too.
        masked = sum(tally(path, source).masked for path in files)
        assert bool(masked) == (source in (Source.TED, Source.BZP))
    assert demo.main() == 2 and "already holds data" in capsys.readouterr().err
    assert built == [data]


@pytest.mark.parametrize("name", ["krs_run", "backfill", "public_spend.duckdb"])
def test_demo_refuses_any_non_empty_directory(tmp_path, monkeypatch, name):
    data = tmp_path / "data"
    (data / name).mkdir(parents=True)
    monkeypatch.setenv("PUBLIC_SPEND_DATA_DIR", str(data))
    assert demo.main() == 2 and [path.name for path in data.iterdir()] == [name]


def test_demo_data_ends_the_day_before_the_run(tmp_path):
    demo.seed(tmp_path, date(2026, 3, 1))
    days = sorted(path.name[:10] for path in (tmp_path / "landing" / "ted").glob("*.gz"))
    assert len(days) == demo.DAYS and days[-1] == "2026-02-28"
