import gzip
import json
from datetime import date

import pytest

from public_spend import privacy
from public_spend.fetch import FetchError, Response, SourceStopped
from public_spend.krs import __main__ as cli
from public_spend.krs import collect, full
from public_spend.krs.api import Register, Throttled
from public_spend.krs.extract import parse_extract
from public_spend.krs.report import sample_report
from public_spend.landing import Partition, partition_path
from public_spend.privacy import Drop, Reason, Source
from public_spend.privacy.records import ALLOWED
from public_spend.tally import QualityError

TODAY = date(2026, 12, 20)
KRS = "0009000000"
PERSON = "Osoba Testowa"
PLANTED = (PERSON, "ul. Testowa", "example.com", "AE:PL-", "99-999", "000 111 222")


def regon(stem="99000000"):
    weights = (8, 9, 2, 3, 4, 5, 6, 7)
    return stem + str(sum(int(d) * w for d, w in zip(stem, weights, strict=True)) % 11 % 10)


def extract(krs=KRS, name="TESTOWA SPÓŁDZIELNIA PRACY", form="SPÓŁDZIELNIA", dzial6=None):
    person = {"nazwisko": PERSON, "imiona": PERSON}
    return json.dumps(
        {
            "odpis": {
                "naglowekA": {
                    "rejestr": "RejP",
                    "numerKRS": krs,
                    "dataRejestracjiWKRS": "09.05.2011",
                    "dataOstatniegoWpisu": "23.07.2026",
                },
                "dane": {
                    "dzial1": {
                        "danePodmiotu": {
                            "nazwa": name,
                            "formaPrawna": form,
                            "identyfikatory": {"nip": "0000000000", "regon": regon() + "00000"},
                        },
                        "siedzibaIAdres": {
                            "siedziba": {
                                "kraj": "POLSKA",
                                "wojewodztwo": "MAZOWIECKIE",
                                "miejscowosc": "TESTOWO",
                            },
                            "adres": {"ulica": "ul. Testowa", "kodPocztowy": "99-999"},
                            "adresPocztyElektronicznej": "biuro" + "@" + "example.com",
                            "adresDoDoreczenElektronicznychWpisanyDoBAE": "AE:PL-00000",
                        },
                        "wspolnicySpzoo": [person],
                    },
                    "dzial2": {"reprezentacja": {"sklad": [person]}, "prokurenci": [person]},
                    "dzial3": {
                        "przedmiotDzialalnosci": {
                            "przedmiotPrzewazajacejDzialalnosci": [
                                {"kodDzial": "96", "kodKlasa": "09", "kodPodklasa": "Z"}
                            ]
                        }
                    },
                    "dzial6": dzial6 or {},
                },
            }
        }
    ).encode()


class Service:
    """A clock and a transport; ``answer`` maps a URL to a response."""

    def __init__(self, answer):
        self.answer = answer
        self.now = 0.0
        self.urls = []
        self.starts = []

    def sleep(self, seconds):
        self.now += seconds

    def send(self, url, headers, timeout):
        self.urls.append(url)
        self.starts.append(self.now)
        return self.answer(url)

    def register(self):
        return Register(transport=self.send, clock=lambda: self.now, sleep=self.sleep)


def number_of(url):
    return url.split("?")[0].rsplit("/", 1)[1]


def found(url):
    return Response(200, extract(number_of(url)))


def rows(path):
    with gzip.open(path, "rt", encoding="utf-8") as text:
        return [json.loads(line) for line in text]


def test_only_allowlisted_fields_leave_the_extract():
    record = privacy.krs_company(parse_extract(extract(), KRS))
    assert set(record.fields) == ALLOWED[Source.KRS, "company"]
    assert {name: str(value) for name, value in record.fields.items()} == {
        "krs": KRS,
        "nip": "0000000000",
        "regon": regon(),
        "name": "TESTOWA SPÓŁDZIELNIA PRACY",
        "legal_form": "SPÓŁDZIELNIA",
        "registered_on": "2011-05-09",
        "locality": "TESTOWO",
        "voivodeship": "mazowieckie",
        "pkd_main": "96.09.Z",
        "status": "active",
        "last_entry_on": "2026-07-23",
    }


@pytest.mark.parametrize(
    ("form", "name"),
    [
        ("SPÓŁKA PARTNERSKA", "Testowa i Wspólnicy"),
        ("INNA", "Testowska, Testowa"),
        ("SPÓŁKA JAWNA", "Testowa www.example.com"),
        ("SPÓŁKA JAWNA", "Testowa ul. Testowa"),
        ("SPÓŁKA JAWNA", "Testowa 44051" + "401359"),
    ],
)
def test_register_form_does_not_override_contact_data_or_pesel(form, name):
    parsed = parse_extract(extract(name=name, form=form), KRS)
    assert isinstance(privacy.krs_company(parsed), privacy.Drop)


@pytest.mark.parametrize(
    "name",
    [
        "TESTOWSKA, TESTOWA SPÓŁKA JAWNA",
        "A. TESTOWSKA ORAZ B. TESTOWA SPÓŁKA JAWNA",
        "TEST S.C. TESTOWSKA SPÓŁKA JAWNA",
        "TEST/TESTOWA + PAN TEST SPÓŁKA JAWNA",
        "TEL-KOM SPÓŁKA JAWNA",
    ],
)
def test_register_name_of_a_proven_entity_is_kept(name):
    record = privacy.krs_company(parse_extract(extract(name=name, form="SPÓŁKA JAWNA"), KRS))
    assert record.fields["name"] == name


@pytest.mark.parametrize(
    ("dzial6", "status"),
    [
        ({"postepowanieUpadlosciowe": [{}], "likwidacja": [{}]}, "bankrupt"),
        ({"likwidacja": [{"likwidatorzy": []}]}, "liquidation"),
        ({"postepowanieRestrukturyzacyjne": {"a": "b"}}, "restructuring"),
        ({"zawieszenieWznowienie": [{"dataZawieszenia": "01.02.2025"}]}, "suspended"),
        (
            {"zawieszenieWznowienie": [{"dataZawieszenia": "1", "dataWznowienia": "2"}]},
            "active",
        ),
    ],
)
def test_status_follows_dzial6(dzial6, status):
    assert parse_extract(extract(dzial6=dzial6), KRS)["status"] == status


def test_extract_of_another_number_is_refused():
    with pytest.raises(ValueError):
        parse_extract(extract(), "0009000001")


@pytest.mark.parametrize(
    ("answers", "outcome", "requests"),
    [
        ([Response(204)], "empty", 1),
        ([Response(404)], "not_found", 1),
        ([Response(400)], "error", 1),
        ([Response(500), Response(500)], "error", 2),
        ([Response(500), Response(200, b"x")], "found", 2),
    ],
)
def test_each_answer_is_named_and_404_is_not_retried(answers, outcome, requests):
    service = Service(lambda url: answers.pop(0))
    register = service.register()
    assert register.extract(KRS)[0] == outcome
    assert register.requests == requests


@pytest.mark.parametrize("status", [403, 429])
def test_throttle_or_block_ends_the_run_at_once(status):
    service = Service(lambda url: Response(status))
    with pytest.raises(Throttled):
        service.register().extract(KRS)
    assert len(service.urls) == 1


def test_not_found_between_errors_keeps_the_source_running():
    service = Service(lambda url: Response(500 if number_of(url) == KRS else 404))
    register = service.register()
    for _ in range(4):
        register.extract(KRS)
        register.extract("0009000001")
    assert register.requests == 12


@pytest.mark.parametrize("answer", [Response(500), Response(400), Response(200, b"<html>")])
def test_errors_in_a_row_stop_the_run(answer):
    collector = collect.Collector(Service(lambda url: answer).register(), TODAY)
    with pytest.raises(SourceStopped):
        list(collector.collect([f"000900000{n}" for n in range(9)]))


@pytest.fixture
def small_sample(monkeypatch):
    monkeypatch.setattr(collect, "SAMPLE_SIZE", 6)
    monkeypatch.setattr(collect, "BATCH", 3)


def test_sample_is_fixed():
    batches = collect.sample_batches(TODAY)
    assert batches == collect.sample_batches(TODAY)
    numbers = [int(number) for _, batch in batches for number in batch]
    assert len(set(numbers)) == 10_000
    assert numbers == sorted(numbers)
    assert 1 <= numbers[0] and numbers[-1] <= 1_300_000


def test_sample_resumes_after_a_stop_and_reports(small_sample, tmp_path):
    numbers = [number for _, batch in collect.sample_batches(TODAY) for number in batch]
    special = {
        numbers[1]: Response(204),
        numbers[2]: Response(404),
        numbers[4]: Response(400),
        numbers[5]: Response(200, extract(numbers[5], name=PERSON, form="INNA")),
    }
    blocked = {numbers[4]: Response(429)}
    service = Service(lambda url: (special | blocked).get(number_of(url)) or found(url))
    with pytest.raises(Throttled):
        collect.run_sample(tmp_path, service.register(), TODAY, lambda line: None)
    assert "1 of 2 partitions, 3 numbers" in sample_report(tmp_path)[0]

    blocked.clear()
    service.urls.clear()
    collect.run_sample(tmp_path, service.register(), TODAY, lambda line: None)
    assert [number_of(url) for url in service.urls] == numbers[3:]
    assert min(b - a for a, b in zip(service.starts[-3:], service.starts[-2:], strict=False)) >= 1
    text, clean = sample_report(tmp_path)
    assert clean
    for line in (
        "2 of 2 partitions, 6 numbers",
        "200 (extract): 3 (50.0%)",
        "204 (empty): 1 (16.7%)",
        "404 (not found): 1 (16.7%)",
        "error rate: 1 (16.7%)",
        "requests: 6, retries: 0",
        "stored companies: 2 (33.3%)",
        "NIP coverage: 2 (100.0%)",
        "REGON coverage: 2 (100.0%)",
        "main PKD coverage: 2 (100.0%)",
        "SPÓŁDZIELNIA: 2",
        "no_legal_form: 1",
        "0 outside the field allowlist, 0 with contact or personal data",
    ):
        assert line in text
    stored = b"".join(
        gzip.decompress(path.read_bytes()) for path in tmp_path.rglob("*.gz")
    ).decode()
    for value in PLANTED:
        assert value not in stored


def test_report_flags_a_field_outside_the_allowlist(small_sample, tmp_path):
    partition = collect.sample_batches(TODAY)[0][0]
    path = partition_path(tmp_path, Source.KRS, partition)
    path.parent.mkdir(parents=True)
    with gzip.open(path, "wt", encoding="utf-8") as text:
        print(json.dumps({"kind": "company", "fields": {"street": "x"}}), file=text)
    assert not sample_report(tmp_path)[1]


def test_refresh_refetches_listed_numbers_of_finished_days(tmp_path):
    def answer(url):
        if url.endswith("2026-12-17"):
            return Response(200, b'["9000000", "9000000", "9000001"]')
        if "Biuletyn" in url:
            return Response(404)
        return found(url)

    service = Service(answer)
    lines = []
    for _ in range(2):
        collect.refresh(
            tmp_path, service.register(), date(2026, 12, 16), TODAY, TODAY, lines.append
        )
    written = sorted(path.name for path in (tmp_path / "landing" / "krs").glob("*.gz"))
    assert written == ["2026-12-16.jsonl.gz", "2026-12-17.jsonl.gz"]
    day = partition_path(tmp_path, Source.KRS, Partition.of_day(date(2026, 12, 17)))
    assert [row["fields"].get("krs") for row in rows(day) if row["kind"] != "meta"] == [
        "0009000000",
        "0009000001",
        None,
    ]
    assert "krs 2026-12-19: no bulletin yet" in lines
    assert not any("2026-12-20" in url for url in service.urls)
    assert sum("OdpisAktualny" in url for url in service.urls) == 2


@pytest.mark.parametrize("body", [b"{}", b'["x"]', b'["12345678901"]'])
def test_bulletin_of_another_shape_is_refused(body):
    with pytest.raises(ValueError):
        collect.bulletin_numbers(body)


def test_commands_need_a_data_directory_and_hide_messages(monkeypatch, tmp_path, capsys):
    monkeypatch.delenv(cli.DATA_DIR_ENV, raising=False)
    assert cli.main(["report"]) == 2
    monkeypatch.setenv(cli.DATA_DIR_ENV, str(tmp_path))
    assert cli.main(["report"]) == 0

    def fail(*args):
        raise KeyError(PERSON)

    monkeypatch.setattr(cli, "run_sample", fail)
    assert cli.main(["sample"]) == 1
    output = "".join(capsys.readouterr())
    assert "KeyError" in output
    assert PERSON not in output

    for error, code in (
        (Throttled(429), 3),
        (full.DiskFull("x"), 5),
        (cli.AlreadyRunning(), 6),
        (QualityError("krs: filter error on 1 records"), 1),
    ):

        def stop(*args, error=error):
            raise error

        monkeypatch.setattr(cli, "run", stop)
        monkeypatch.setattr(cli.signal, "signal", lambda *args: None)
        assert cli.main(["run"]) == code
    assert "filter error on 1 records" in capsys.readouterr().err


def test_krs_count_and_sample_report_accept_legacy_and_meta_files(tmp_path):
    partition, numbers = collect.sample_batches(TODAY)[0]
    path = partition_path(tmp_path, Source.KRS, partition)
    path.parent.mkdir(parents=True, exist_ok=True)
    base_rows = [
        {"kind": "lookup", "fields": {"krs": n, "outcome": "not_found"}} for n in numbers
    ] + [
        {
            "kind": "batch",
            "fields": {
                "retrieved_on": TODAY.isoformat(),
                "requests": len(numbers),
                "seconds": 1,
                "numbers": len(numbers),
            },
        }
    ]
    meta_row = {"kind": "meta", "filter_version": 1, "parser_version": "public-spend-pl/0.1.0"}
    for file_rows in (base_rows, [*base_rows, meta_row]):
        with gzip.open(path, "wt", encoding="utf-8") as handle:
            for row in file_rows:
                handle.write(json.dumps(row) + "\n")
        entry = full._count(path, partition.name, "sample", numbers)
        assert entry["numbers"] == len(numbers)
        assert entry["requests"] == len(numbers)
        report_text, ok = sample_report(tmp_path)
        assert ok and f"404 (not found): {len(numbers)}" in report_text


def test_full_run_reuses_the_sample_retries_errors_and_resumes(small_sample, monkeypatch, tmp_path):
    for module in (collect, full):
        monkeypatch.setattr(module, "FULL_RANGE", 20)
    monkeypatch.setattr(full, "BLOCK", 10)
    monkeypatch.setattr(full, "EARLIEST_BULLETIN", date(2026, 12, 19))
    sample = [number for _, batch in collect.sample_batches(TODAY) for number in batch]
    rest = [f"{n:010d}" for n in range(1, 21) if f"{n:010d}" not in sample]
    listed, bad, stop = rest[0], rest[1], rest[-1]
    answers = {
        bad: Response(500),
        "2026-12-19": Response(200, f'["{listed}", "{bad}"]'.encode()),
    }
    service = Service(lambda url: answers.get(number_of(url)) or found(url))
    collect.run_sample(tmp_path, service.register(), TODAY, lambda line: None)

    def go(floor=0):
        full.run(tmp_path, service.register(), lambda: TODAY, lambda line: None, floor)

    service.urls.clear()
    answers[stop] = Response(429)
    with pytest.raises(Throttled):
        go()
    count = len(service.urls)
    with pytest.raises(full.Paused):
        go()
    assert len(service.urls) == count

    del answers[stop]
    monkeypatch.setattr(full.time, "time", lambda: 1e12)
    go()
    asked = [number_of(url) for url in service.urls if "OdpisAktualny" in url]
    assert asked.count(bad) == 4  # two attempts in each pass
    assert set(rest) <= set(asked)
    text = full.status(tmp_path)
    assert "20 of 20 numbers (100.0%)" in text
    assert f"numbers in error: 1\n  {bad}" in text
    with pytest.raises(full.DiskFull):
        go(1e12)


def test_a_failing_filter_leaves_no_krs_file_and_a_rerun_asks_again(
    small_sample, monkeypatch, tmp_path
):
    for module in (collect, full):
        monkeypatch.setattr(module, "FULL_RANGE", 20)
    monkeypatch.setattr(full, "BLOCK", 10)
    monkeypatch.setattr(full, "EARLIEST_BULLETIN", TODAY)
    day = date(2026, 12, 17)
    service = Service(
        lambda url: Response(200, b'["9000000"]') if "Biuletyn" in url else found(url)
    )
    commands = {
        "sample": lambda: collect.run_sample(tmp_path, service.register(), TODAY, print),
        "run": lambda: full.run(tmp_path, service.register(), lambda: TODAY, print, 0),
        "refresh": lambda: collect.refresh(tmp_path, service.register(), day, day, TODAY, print),
    }
    company = privacy.krs_company
    for name, command in commands.items():
        before = set(tmp_path.rglob("*.jsonl.gz"))
        monkeypatch.setattr(
            privacy, "krs_company", lambda parsed: Drop(Source.KRS, Reason.FILTER_ERROR)
        )
        with pytest.raises(FetchError if name == "refresh" else QualityError):
            command()
        assert set(tmp_path.rglob("*.jsonl.gz")) == before

        monkeypatch.setattr(privacy, "krs_company", company)
        command()
        assert set(tmp_path.rglob("*.jsonl.gz")) > before


def test_broken_bulletins_neither_stop_the_run_nor_hide_later_days(
    small_sample, monkeypatch, tmp_path
):
    for module in (collect, full):
        monkeypatch.setattr(module, "FULL_RANGE", 20)
    monkeypatch.setattr(full, "BLOCK", 10)
    monkeypatch.setattr(full, "EARLIEST_BULLETIN", date(2026, 12, 18))
    days = [date(2026, 12, day) for day in (18, 19, 20, 21)]
    answers = {days[0].isoformat(): Response(204), days[1].isoformat(): Response(200, b"[]")}
    service = Service(lambda url: answers.get(number_of(url)) or found(url))
    now = [days[2]]

    def go():
        full.run(tmp_path, service.register(), lambda: now[0], lambda line: None, 0)

    go()  # the empty answer of the 18th is not a list
    # The next day: the 18th is still broken, the 20th lists a number above the bound.
    now[0] = days[3]
    answers[days[2].isoformat()] = Response(200, b"[35]")
    go()
    assert partition_path(tmp_path, Source.KRS, Partition.of_day(days[2])).exists()
    assert not partition_path(tmp_path, Source.KRS, Partition.of_day(days[0])).exists()
    assert "of 40 numbers" in full.status(tmp_path)


# Five broken days in a row, as the service showed them.
BROKEN = [f"2026-11-{day}" for day in (21, 22, 23, 24, 25)]


def bulletin_days(service):
    return [number_of(url) for url in service.urls if "Biuletyn" in url]


def test_broken_bulletin_days_are_passed_over_and_the_reading_resumes(monkeypatch, tmp_path):
    for module in (collect, full):
        monkeypatch.setattr(module, "FULL_RANGE", 20)
    monkeypatch.setattr(collect, "SAMPLE_SIZE", 0)
    monkeypatch.setattr(full, "BLOCK", 20)
    monkeypatch.setattr(full, "EARLIEST_BULLETIN", date(2026, 10, 1))
    outage, blocked = [], {"2026-12-10": Response(429)}

    def answer(url):
        day = number_of(url)
        if outage and ("Biuletyn" not in url or day >= outage[0]):
            return Response(500)
        if "Biuletyn" not in url:
            return found(url)
        return blocked.get(day) or Response(500 if day in BROKEN else 200, b"[]")

    service = Service(answer)

    def go():
        full.run(tmp_path, service.register(), lambda: TODAY, lambda line: None, 0)

    now = [0.0]
    monkeypatch.setattr(full.time, "time", lambda: now[0])
    outage.append("2026-11-05")
    with pytest.raises(SourceStopped):
        go()
    outage.clear()
    now[0] += 1e6
    service.urls.clear()
    with pytest.raises(Throttled):
        go()
    # Nothing of the outage was saved as read.
    assert bulletin_days(service)[0] == "2026-10-31"

    blocked.clear()
    now[0] += 1e6
    service.urls.clear()
    go()
    assert bulletin_days(service)[0] == "2026-11-30"
    text = full.status(tmp_path)
    assert f"bulletin days not read: 5: {', '.join(BROKEN)}" in text
    assert "20 of 20 numbers" in text


def test_daily_refresh_passes_broken_days_but_stops_on_an_outage(tmp_path):
    service = Service(lambda url: Response(500 if number_of(url) in BROKEN else 200, b"[]"))
    service.answer = lambda url, ok=service.answer: found(url) if "Odpis" in url else ok(url)

    def go():
        collect.refresh(
            tmp_path, service.register(), date(2026, 11, 20), date(2026, 11, 27), TODAY, str
        )

    for asked in (8, 5):
        service.urls.clear()
        with pytest.raises(FetchError) as caught:
            go()
        assert not isinstance(caught.value, SourceStopped)
        assert len(set(bulletin_days(service))) == asked
    assert len(list((tmp_path / "landing" / "krs").glob("*.gz"))) == 3

    service.answer = lambda url: Response(500)
    with pytest.raises(SourceStopped):
        go()


@pytest.mark.parametrize("status", [403, 429])
def test_throttle_or_block_of_a_bulletin_still_stops(status):
    service = Service(lambda url: Response(status))
    with pytest.raises((Throttled, SourceStopped)):
        service.register().bulletin(TODAY)
    assert len(service.urls) == 1
