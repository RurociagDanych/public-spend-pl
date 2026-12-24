import gzip
import io
import json
import tarfile
from datetime import date
from decimal import Decimal

import pytest

from public_spend import __main__ as cli
from public_spend import privacy
from public_spend.fetch import Client, Response
from public_spend.landing import Partition, partition_path
from public_spend.privacy import MASKED, Record, Source
from public_spend.privacy.party import Standing, judge
from public_spend.ted import collect
from public_spend.ted.identifiers import polish_identifiers
from public_spend.ted.parse import parse_notice

# Artificial identifiers with a valid checksum; the PESEL is assembled to pass the gates.
NIP = "0000000017"
REGON = "990000000"
PESEL = "4405140" + "1359"
DAY = date(2026, 1, 5)
UUID = "-".join(("0" * 8, "0000", "4000", "8000", "0" * 11 + "1"))
PLANTED = ("Anna Testowa", "osoba" + "@" + "example.com", "000 111 222", "ul. Testowa 7", PESEL)
UBL = "urn:oasis:names:specification:ubl:schema:xsd"


def tag(name, *children, **attributes):
    extra = "".join(f' {key}="{value}"' for key, value in attributes.items())
    return f"<{name}{extra}>{''.join(children)}</{name}>"


def ref(name, identifier):
    return tag(name, tag("ID", identifier))


def organisation(number, name, identifier=f"NIP: {NIP}", natural=None):
    company = tag(
        "Company",
        tag("PartyIdentification", tag("ID", f"ORG-{number:04d}")),
        tag("PartyName", tag("Name", name, languageID="POL")),
        tag(
            "PostalAddress",
            tag("StreetName", PLANTED[3]),
            tag("CityName", "Testowo"),
            tag("Country", tag("IdentificationCode", "POL")),
        ),
        tag("PartyLegalEntity", tag("CompanyID", identifier)),
        tag("Contact", tag("Name", PLANTED[0]), tag("ElectronicMail", PLANTED[1])),
        tag("Contact", tag("Telephone", PLANTED[2])),
    )
    flags = "" if natural is None else tag("NaturalPersonIndicator", natural)
    return tag("Organization", flags, company)


def tender(number, lot, party, value, currency="PLN"):
    amount = tag("PayableAmount", value, currencyID=currency) if value else ""
    return tag(
        "LotTender",
        tag("ID", f"TEN-{number:04d}"),
        tag("LegalMonetaryTotal", amount),
        ref("TenderingParty", f"TPA-{party:04d}"),
        ref("TenderLot", f"LOT-{lot:04d}"),
    )


def contract(number, *tenders, signatory=None):
    signed = ""
    if signatory:
        signed = tag("SignatoryParty", tag("PartyIdentification", tag("ID", signatory)))
    return tag(
        "SettledContract",
        tag("ID", f"CON-{number:04d}"),
        tag("AwardDate", "2025-12-01+01:00"),
        tag("IssueDate", "2025-12-09+01:00"),
        signed,
        *(ref("LotTender", f"TEN-{t:04d}") for t in tenders),
    )


def lot_result(lot, contracts=(), tenders=(), code="selec-w"):
    return tag(
        "LotResult",
        tag("TenderResultCode", code),
        *(ref("LotTender", f"TEN-{t:04d}") for t in tenders),
        *(ref("SettledContract", f"CON-{c:04d}") for c in contracts),
        ref("TenderLot", f"LOT-{lot:04d}"),
    )


def party(number, *members, lead=None):
    return tag(
        "TenderingParty",
        tag("ID", f"TPA-{number:04d}"),
        *(
            tag(
                "Tenderer",
                tag("ID", f"ORG-{member:04d}"),
                tag("GroupLeadIndicator", "true") if member == lead else "",
            )
            for member in members
        ),
    )


def lot(number, cpv):
    classification = tag("MainCommodityClassification", tag("ItemClassificationCode", cpv))
    return tag(
        "ProcurementProjectLot",
        tag("ID", f"LOT-{number:04d}"),
        tag("ProcurementProject", tag("Name", "tytul"), classification),
    )


def notice():
    """Two lots listed against their tender numbers, a losing tender and a joint one."""
    organisations = [
        organisation(1, "Gmina Testowo", f"REGON {REGON}"),
        organisation(2, "Alfa Testowa sp. z o.o."),
        organisation(3, "Beta Testowa S.A.", natural="false"),
        organisation(4, "Gamma Testowa sp.k.", "brak"),
        organisation(5, "Delta Testowa sp. z o.o.", natural="true"),
    ]
    result = tag(
        "NoticeResult",
        lot_result(2, contracts=[2], tenders=[1, 3]),
        lot_result(1, contracts=[1], tenders=[2]),
        lot_result(3, code="clos-nw"),
        tender(1, 2, 1, "999.00"),
        tender(2, 1, 2, "100.50"),
        tender(3, 2, 3, "200.00", "EUR"),
        contract(1, 2),
        contract(2, 3),
        party(1, 2),
        party(2, 2),
        # The leader is listed second.
        party(3, 3, 4, 5, lead=4),
    )
    publication = tag(
        "Publication",
        tag("NoticePublicationID", "00000123-2026"),
        tag("PublicationDate", "2026-01-05+01:00"),
    )
    extension = tag("EformsExtension", result, tag("Organizations", *organisations), publication)
    criteria = tag("EformsExtension", tag("AwardCriterionParameter"))
    buyer = tag("Party", tag("PartyIdentification", tag("ID", "ORG-0001")))
    return tag(
        "ContractAwardNotice",
        tag("UBLExtensions", extension),
        tag("ID", UUID),
        tag("ContractFolderID", UUID),
        tag("VersionID", "01"),
        tag("ContractingParty", buyer),
        tag("ProcurementProjectLot", criteria),
        lot(1, "11111111"),
        lot(2, "22222222"),
        xmlns=f"{UBL}:ContractAwardNotice-2",
    ).encode()


def records(body):
    return [item for award in parse_notice(body) for item in collect.filtered(award)]


def test_winners_are_joined_by_identifier_and_a_joint_value_counts_once():
    items = records(notice())
    kept = [item.fields for item in items if isinstance(item, Record)]
    rows = [
        (f["lot_number"], f["cpv"], f["winner_name"], f["value"], f["currency"], f["tenderers"])
        for f in kept
    ]
    assert rows == [
        (2, "22222222", "Gamma Testowa sp.k.", Decimal("200.00"), "EUR", 3),
        (2, "22222222", "Beta Testowa S.A.", None, None, 3),
        # The source flags it as a natural person.
        (2, "22222222", MASKED, None, None, 3),
        (1, "11111111", "Alfa Testowa sp. z o.o.", Decimal("100.50"), "PLN", 1),
    ]
    assert len(kept) == len(items)
    first = kept[0]
    assert (first["publication_number"], first["notice_id"]) == ("123-2026", f"{UUID}-01")
    assert (first["buyer_name"], first["buyer_regon"]) == ("Gmina Testowo", REGON)
    assert (first["winner_nip"], first["changes_notice"]) == (None, None)
    assert first["procedure_id"] == UUID
    assert first["published_on"] == DAY
    assert (first["awarded_on"], first["concluded_on"]) == (date(2025, 12, 1), date(2025, 12, 9))


def test_each_row_carries_the_total_that_the_notice_states():
    total = tag("TotalAmount", "300.50", currencyID="PLN")
    body = notice().replace(b"<NoticeResult>", f"<NoticeResult>{total}".encode())
    assert {(i.fields["notice_value"], i.fields["notice_currency"]) for i in records(body)} == {
        (Decimal("300.50"), "PLN")
    }
    assert records(notice())[0].fields["notice_value"] is None


def test_results_of_one_lot_that_share_a_contract_give_each_tender_once():
    result = lot_result(1, contracts=[1], tenders=[2])
    body = notice().replace(result.encode(), result.encode() * 2)
    rows = [dict(i.fields) for i in records(body) if isinstance(i, Record)]
    assert rows == [dict(i.fields) for i in records(notice()) if isinstance(i, Record)]


def test_a_tenderer_repeated_in_a_party_is_one_winner():
    once = party(1, 2)
    awards = parse_notice(notice().replace(once.encode(), party(1, 2, 2).encode()))
    assert [(len(a.winners), a.fields["tenderers"]) for a in awards] == [(3, 3), (1, 1)]


def test_a_masked_leader_keeps_the_value_of_a_joint_tender():
    body = notice().replace(b"Gamma Testowa sp.k.", b"Anna Testowa")
    kept = [item.fields for item in records(body) if isinstance(item, Record)]
    assert [(row["winner_name"], row["value"]) for row in kept[:2]] == [
        (MASKED, Decimal("200.00")),
        ("Beta Testowa S.A.", None),
    ]


def test_a_missing_value_is_null_and_a_pesel_identifier_masks():
    body = notice().replace(b'<PayableAmount currencyID="PLN">100.50</PayableAmount>', b"")
    last = records(body)[-1]
    assert (last.fields["value"], last.fields["currency"]) == (None, None)
    first = records(notice().replace(b"brak", PESEL.encode()))[0]
    assert first.fields["winner_name"] == MASKED and PESEL not in str(dict(first.fields))


@pytest.mark.parametrize(
    ("text", "country", "expected"),
    [
        (NIP, "POL", (NIP, None)),
        ("PL" + NIP, "DEU", (NIP, None)),
        (NIP, "DEU", (None, None)),
        ("000-000-00-17", "POL", (NIP, None)),
        (f"REGON: {REGON}", "POL", (None, REGON)),
        (f"NIP:{NIP} REGON:{REGON}", "POL", (NIP, REGON)),
        (f"KRS {NIP}", "POL", (None, None)),
        ("brak", "POL", (None, None)),
    ],
)
def test_identifiers(text, country, expected):
    assert polish_identifiers([text], country) == expected


def package(*members):
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
        for name, body in members:
            info = tarfile.TarInfo(f"20260105_2/{name}")
            info.size = len(body)
            archive.addfile(info, io.BytesIO(body))
    return buffer.getvalue()


class Ted:
    """A search that gives one notice per page, and a daily package."""

    def __init__(self, *numbers, packed):
        self.numbers, self.packed, self.sent = numbers, packed, []

    def send(self, url, headers, timeout, data=None):
        self.sent.append((url, data))
        if url != collect.SEARCH_URL:
            return Response(200, self.packed)
        page = json.loads(data)["page"]
        notices = [
            {"publication-number": number, "ojs-number": "2/2026"}
            for number in self.numbers[page - 1 : page]
        ]
        answer = {"notices": notices, "totalNoticeCount": len(self.numbers)}
        return Response(200, json.dumps(answer).encode())


def test_the_command_lands_a_day_from_search_and_package(tmp_path, monkeypatch, capsys):
    packed = package(
        ("00000123_2026.xml", notice()),
        ("00000124_2026.xml", b"<broken Osoba Testowa"),
        ("00000999_2026.xml", b"not listed"),
    )
    ted = Ted("123-2026", "124-2026", packed=packed)
    monkeypatch.setenv(cli.DATA_DIR_ENV, str(tmp_path))
    monkeypatch.setattr(
        cli, "Client", lambda s: Client(s, transport=ted.send, sleep=lambda seconds: None)
    )
    partition = Partition.of_day(DAY)
    monkeypatch.setitem(cli.JOBS, Source.TED, cli.Job(lambda: [partition], collect.collect))

    assert cli.main(["ted"]) == 0

    path = partition_path(tmp_path, Source.TED, partition)
    text = gzip.decompress(path.read_bytes()).decode()
    rows = [json.loads(line) for line in text.splitlines()]
    assert [row["kind"] for row in rows] == ["award"] * 4 + ["counter"] * 2 + ["meta"]
    assert [row["fields"]["count"] for row in rows[4:6]] == [2, 1]
    assert [row.get("fields", {}).get("winner_name") for row in rows].count(MASKED) == 1
    output = "".join(capsys.readouterr())
    for value in (*PLANTED, "tytul"):
        assert value not in text + output
    assert [url for url, _ in ted.sent] == [collect.SEARCH_URL] * 2 + [
        f"{collect.PACKAGE_URL}/202600002"
    ]
    assert "publication-date=20260105" in json.loads(ted.sent[0][1])["query"]


def test_a_listed_notice_missing_from_the_package_leaves_the_day_unfinished():
    ted = Ted("123-2026", packed=package(("00000999_2026.xml", b"x")))
    client = Client(Source.TED, transport=ted.send, sleep=lambda seconds: None)
    with pytest.raises(collect.Incomplete):
        list(collect.collect(client, Partition.of_day(DAY)))


def test_history_is_the_finished_days_of_twelve_months():
    days = collect.history_days(date(2026, 12, 22))
    assert (days[0].day, days[-1].day, len(days)) == (date(2025, 12, 22), date(2026, 12, 21), 365)


@pytest.mark.parametrize(
    "name",
    ["Testowe Centrum Danych", "4. Wojskowy Szpital Testowy", "Gmina Testowo, Urzad Testowy"],
)
def test_a_public_body_buyer_is_kept(name):
    buyer = {"name": name, "public_body": True}
    assert judge(buyer, (), True)[0] is Standing.ENTITY


@pytest.mark.parametrize(
    "buyer",
    [
        {"name": "Anna Testowa", "public_body": True},
        {"name": "Centrum Testowe Anna Testowa", "public_body": False},
        {"name": "Centrum Testowe Anna Testowa s.c.", "public_body": True},
        {"name": "2. Anna Testowa", "public_body": False},
    ],
)
def test_a_person_is_masked_as_a_buyer(buyer):
    assert judge(buyer, (), True)[0] is Standing.PERSON


@pytest.mark.parametrize(
    "name",
    [
        "Test sp. z o.o.,",
        "Test sp. z.o.o",
        "Test sp.z o.o.sp.k.",
        "Test sp. z o. o. sp. k. a.",
        "Test sp. komandytowa",
    ],
)
def test_common_legal_form_spellings_keep_a_company(name):
    assert judge({"name": name})[0] is Standing.ENTITY


def test_a_framework_agreement_is_marked():
    plain = records(notice())
    assert not any(r.fields["framework"] for r in plain if isinstance(r, privacy.Record))
    code = tag("ContractingSystemTypeCode", "fa-wo-rc", listName="framework-agreement")
    marked = records(
        notice().replace(b"</ProcurementProjectLot>", code.encode() + b"</ProcurementProjectLot>")
    )
    assert all(r.fields["framework"] for r in marked if isinstance(r, privacy.Record))


def test_a_known_number_makes_a_company_without_legal_form_an_entity():
    body = notice().replace(b"Alfa Testowa sp. z o.o.", b"Testex")
    ted = Ted("123-2026", packed=package(("00000123_2026.xml", body)))
    client = Client(Source.TED, transport=ted.send, sleep=lambda seconds: None)
    for known, stored in ((set(), None), ({NIP}, NIP)):
        items = collect.collect(client, Partition.of_day(DAY), known_ids=known)
        awards = [i.fields for i in items if isinstance(i, Record) and i.kind == "award"]
        assert [a["winner_nip"] for a in awards if a["winner_name"] == "Testex"] == [stored]
