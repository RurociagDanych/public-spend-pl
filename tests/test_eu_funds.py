import gzip
import io
import json
import tempfile
import zipfile
from datetime import date
from decimal import Decimal
from urllib.parse import urlsplit
from xml.sax.saxutils import escape

import pytest

from public_spend import privacy
from public_spend.eu_funds import collect
from public_spend.eu_funds.parse import ListError, parse_list
from public_spend.fetch import Client, Response
from public_spend.landing import Partition, land, partition_path
from public_spend.privacy import Source
from public_spend.tally import tally

NB = "\xa0"
HEADER = [
    "Tytuł projektu/ Project name",
    "Numer umowy/decyzji/ Contract number",
    "Nazwa beneficjenta/ Beneficiary name",
    "Fundusz/ Fund",
    "Program/ Programme",
    f"Wartość{NB}projektu (w{NB}zł, dla projektów EWT w euro)/ Total value",
    "Wartość unijnego dofinansowania (w zł, dla projektów EWT w euro)/ EU",
    f"Miejsce{NB}realizacji{NB}projektu/ Location",
    "Data rozpoczęcia realizacji projektu/ Start",
    "Data zakończenia projektu/ End",
]
TITLE = "Tajny tytuł"
PROGRAMME = "Regionalny Program Operacyjny Testowy"
PERSON = "Anna Testowa"


def row(name="Alfa Testowa Sp. z o.o.", number="RPŁD.01.01.00-10-0001/20", **over):
    cells = {
        "programme": PROGRAMME,
        "value": "12345.889999",
        "eu": f"1{NB}000,50",
        "location": "WOJ.: MAZOWIECKIE, POW.: Testowy| WOJ.: ŚLĄSKIE| WOJ.: MAZOWIECKIE",
        "start": "45000.9999",
        "end": "2023-10-31 00:00:00",
    } | over
    return [
        *(TITLE, number, name, "EFRR", cells["programme"], cells["value"], cells["eu"]),
        *(cells["location"], cells["start"], cells["end"]),
    ]


def csv_bytes(rows, encoding="utf-8-sig"):
    lines = [["Lista projektów"], HEADER, *rows]
    text = "".join(";".join(f'"{cell}"' for cell in line) + "\r\n" for line in lines)
    return text.encode(encoding)


def xlsx_bytes(rows):
    """Title and group rows above the header; text shared or inline, empty cells left out."""
    strings: list[str] = []
    sheet = []
    lines = [["Lista projektów"], ["Projekt", "", "Beneficjent"], HEADER, *rows]
    for number, line in enumerate(lines, 1):
        cells = []
        for column, text in enumerate(line):
            at = f'r="{chr(65 + column)}{number}"'
            if not text:
                continue
            if text[0].isdigit() and text.replace(".", "").isdigit():
                cells.append(f"<c {at}><v>{text}</v></c>")
            elif column == 2:
                cells.append(f'<c {at} t="inlineStr"><is><t>{escape(text)}</t></is></c>')
            else:
                strings.append(text)
                cells.append(f'<c {at} t="s"><v>{len(strings) - 1}</v></c>')
        sheet.append(f'<row r="{number}">{"".join(cells)}</row>')
    main = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    relations = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
    package = 'xmlns="http://schemas.openxmlformats.org/package/2006/relationships"'
    shared = "".join(f"<si><t>{escape(text)}</t></si>" for text in strings)
    members = {
        "xl/workbook.xml": f'<workbook {main} {relations}><sheets><sheet r:id="a"/></sheets>'
        "</workbook>",
        "xl/_rels/workbook.xml.rels": f'<Relationships {package}><Relationship Id="a" '
        'Target="worksheets/sheet7.xml"/></Relationships>',
        "xl/sharedStrings.xml": f"<sst {main}>{shared}</sst>",
        "xl/worksheets/sheet7.xml": f"<worksheet {main}><sheetData>{''.join(sheet)}</sheetData>"
        "</worksheet>",
    }
    body = io.BytesIO()
    with zipfile.ZipFile(body, "w") as archive:
        for name, text in members.items():
            archive.writestr(name, text)
    return body.getvalue()


@pytest.mark.parametrize(("build", "kind"), [(csv_bytes, "csv"), (xlsx_bytes, "xlsx")])
def test_both_formats_give_the_listed_fields(build, kind):
    blank_name = row(name="")
    first, unreadable = parse_list(build([row(), blank_name]), kind)
    assert unreadable is None
    assert first == {
        "beneficiary": {"name": "Alfa Testowa Sp. z o.o."},
        "contract_number": "RPŁD.01.01.00-10-0001/20",
        "programme": PROGRAMME,
        "fund": "EFRR",
        "value": Decimal("12345.89"),
        "eu_amount": Decimal("1000.50"),
        "currency": "PLN",
        "started_on": date(2023, 3, 15),
        "ended_on": date(2023, 10, 31),
        "voivodeships": ["MAZOWIECKIE", "ŚLĄSKIE"],
    }
    record = privacy.eu_funds_project(first)
    assert record.fields["voivodeships"] == ["mazowieckie", "śląskie"]
    assert record.fields["contract_number"] == "RPŁD.01.01.00-10-0001/20"
    assert TITLE not in str(dict(record.fields))


@pytest.mark.parametrize(
    "programme",
    [
        "Program Współpracy Interreg V-A Polska – Słowacja",
        "South Baltic Cross-border Co-operation Programme 2014-2020",
        "The ENI Cross-border Cooperation Programme Poland-Russia 2014-2020",
    ],
)
def test_territorial_cooperation_amounts_are_euro(programme):
    (parsed,) = parse_list(csv_bytes([row(programme=programme)], "cp1250"), "csv")
    assert parsed["currency"] == "EUR"
    assert privacy.eu_funds_project(parsed).fields["programme"] == programme


@pytest.mark.parametrize(
    "programme",
    [
        "Pobrexitowa Rezerwa Dostosowawcza",
        "Wielkopolski Regionalny Program Operacyjny na lata 2014 – 2020",
        "Fundusz Azylu, Migracji i Integracji",
        "Interreg South Baltic Programme 2021-2027",
    ],
)
def test_published_programme_names_pass_the_filter(programme):
    (parsed,) = parse_list(csv_bytes([row(programme=programme)]), "csv")
    assert privacy.eu_funds_project(parsed).fields["programme"] == programme


@pytest.mark.parametrize(
    "body",
    [
        b"",
        b"a;b\n1;2\n",
        csv_bytes([]),
        csv_bytes([row()]).replace(b"Numer umowy", b"Numer"),
        csv_bytes([row()]).replace("zł".encode(), b"x"),
    ],
)
def test_changed_or_empty_list_is_refused(body):
    with pytest.raises(ListError):
        list(parse_list(body, "csv"))


def test_programme_code_with_a_chance_pesel_checksum_is_kept():
    number = "RPSL.44.05." + "14-01-" + "359A/19"
    (parsed,) = parse_list(csv_bytes([row(number=number)]), "csv")
    assert privacy.eu_funds_project(parsed).fields["contract_number"] == number


def beneficiary(name):
    (parsed,) = parse_list(csv_bytes([row(name=name)]), "csv")
    result = privacy.eu_funds_project(parsed)
    return result.fields["beneficiary_name"] if isinstance(result, privacy.Record) else None


@pytest.mark.parametrize(
    ("name", "stored"),
    [
        ("Powiat Testowy/Powiatowy Urząd Pracy w Testowie", "Powiat Testowy"),
        ("GMINA TESTOWA / Gminny Ośrodek Pomocy Społecznej", "GMINA TESTOWA"),
        (f"Gmina Testowa / Szkoła Podstawowa {PERSON}", "Gmina Testowa"),
        ("Miasto Nowy Sącz / Zespół Szkół nr 1", "Miasto Nowy Sącz"),
        ("Miasto Zielona Góra", "Miasto Zielona Góra"),
        ("Samorząd Województwa Śląskiego", "Samorząd Województwa Śląskiego"),
    ],
)
def test_local_government_is_kept_without_the_name_of_its_unit(name, stored):
    assert beneficiary(name) == stored


@pytest.mark.parametrize(
    "name",
    [
        f"Gmina Testowa / {PERSON}",
        f"Gmina Testowa / Niepubliczne Przedszkole {PERSON}",
        f"Gmina Testowa / Zespół Szkół / {PERSON}",
        f"Gmina Testowa, {PERSON} / Zespół Szkół",
        f"Gmina Testowa / Zespół Szkół, {PERSON} prowadząca działalność",
        f"{PERSON} / Zespół Szkół",
        f"Miasto {PERSON}",
        f"Miasto {PERSON} / Zespół Szkół",
        f"Miasto Nowy Sącz {PERSON}",
        f"Samorząd Województwa Śląskiego {PERSON}",
        f"Przedszkole Publiczne {PERSON}",
    ],
)
def test_a_person_beside_a_local_government_is_masked(name):
    assert beneficiary(name) == privacy.MASKED


def listing(*resources):
    data = [
        {
            "id": number,
            "attributes": {
                "format": "xlsx",
                "data_date": day,
                "file_url": f"https://api.dane.gov.pl/media/{number}.xlsx",
            },
        }
        for number, day in resources
    ]
    return json.dumps({"data": data}).encode()


class Portal:
    def __init__(self, listed, file=b""):
        self.listed, self.file, self.downloads = listed, file, 0

    def __call__(self, url, headers, timeout):
        if urlsplit(url).path.endswith("/resources"):
            return Response(200, self.listed)
        self.downloads += 1
        return Response(200, self.file)

    def client(self):
        return Client(Source.EU_FUNDS, transport=self, clock=lambda: 0.0, sleep=lambda _: None)


def test_newest_file_of_each_dataset_is_one_partition():
    portal = Portal(listing(("9", "2026-10-02"), ("12", "2026-11-02"), ("11", "2026-11-02")))
    assert [p.name for p in collect.newest_files(portal.client())] == [
        "1176-2026-11-02-12",
        "13939-2026-11-02-12",
    ]


def test_file_outside_gov_pl_is_refused():
    bad = listing(("9", "2026-10-02")).replace(b"api.dane.gov.pl/", b"example.com/")
    with pytest.raises(ListError):
        collect.newest_files(Portal(bad).client())


def test_rows_add_up_and_nothing_else_is_stored(tmp_path, monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("a temporary file was opened")

    for name in ("TemporaryFile", "NamedTemporaryFile", "SpooledTemporaryFile", "mkstemp"):
        monkeypatch.setattr(tempfile, name, refuse)
    file = xlsx_bytes([row(), row(name=PERSON), row(name=""), row(number="x")])
    portal = Portal(listing(("12", "2026-11-02")), file)
    client = portal.client()
    partition = Partition.of_resource(1176, 12, date(2026, 11, 2))
    for _ in range(2):
        land(tmp_path / "data", Source.EU_FUNDS, [partition], lambda p: collect.collect(client, p))
    assert portal.downloads == 1
    path = partition_path(tmp_path / "data", Source.EU_FUNDS, partition)
    stored = gzip.decompress(path.read_bytes()).decode()
    rows = [json.loads(line) for line in stored.splitlines()]
    assert PERSON not in stored and TITLE not in stored
    assert [r["fields"] for r in rows if r["kind"] == "counter"] == [
        {"counter": "rows", "count": 4},
        {"counter": "rows_unreadable", "count": 1},
    ]
    assert sum(r["count"] for r in rows if r["kind"] == "drops") == 1
    found = tally(path, Source.EU_FUNDS)
    assert (found.kept, found.masked, found.errors, found.reconciles) == (1, 1, 1, True)
    assert sorted(p.name for p in (tmp_path / "data").rglob("*") if p.is_file()) == [
        ".lock",
        path.name,
    ]
