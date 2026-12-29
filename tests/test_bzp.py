import gzip
import json
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from urllib.parse import parse_qs, urlsplit

import pytest

from public_spend import __main__ as cli
from public_spend import privacy
from public_spend.bzp import collect, report
from public_spend.fetch import Client, FetchError, Response
from public_spend.landing import Partition, partition_path
from public_spend.privacy import MASKED, Drop, Reason, Record, Source

# Artificial identifiers with a valid checksum; the PESEL is assembled to pass the gates.
NIP = "0000000017"
REGON = "990000000"
PESEL = "4405140" + "1359"
DAY = date(2026, 1, 5)
COMPANY = "Testowa Spółka z o.o."
BUYER = "Gmina Testowo"
PERSON = "Anna Testowa"
RESULT = "2026/BZP 00000009/01"
CONTRACT = "2026/BZP 00000001/01"
AWARDED = "Postępowanie/cześć postępowania zakończyła się zawarciem umowy"
CANCELLED = "Postępowanie/cześć postępowania zakończyła się unieważnieniem"
UNRESOLVED = "Nie rozstrzygnięto"
PLANTED = (PERSON, "osoba" + "@" + "example.com", "000 111 222", "ul. Testowa 7", "Tytul testowy")


def h2(text):
    return f'<h2 class="bg-light p-3 mt-4">{text}</h2>'


def h3(label, value=None):
    span = "" if value is None else f' <span class="normal">{value}</span>'
    return f'<h3 class="mb-0">{label}{span}</h3>'


def paragraphs(*texts):
    return "".join(f'<p class="mb-0">{text}</p>' for text in texts)


def section(numeral, title, lot=None):
    return h2(f"SEKCJA {numeral} {title}" + (f" (dla części {lot})" if lot else ""))


def outcome(result, lot=None, basis="art. 255 pkt 3 ustawy"):
    body = section("V", "ZAKOŃCZENIE POSTĘPOWANIA", lot) + h3("5.1.) Postępowanie:", result)
    if result == CANCELLED:
        body += h3("5.2.) Podstawa prawna unieważnienia postępowania:", basis)
        body += h3("5.2.1.) Przyczyna unieważnienia postępowania:") + paragraphs(PERSON)
    return body + section("VI", "OFERTY", lot) + h3("6.1.) Liczba otrzymanych ofert:", 3)


def winners(lot=None, *parties, joint="Nie", value="1234,50 PLN"):
    body = section("VII", "WYKONAWCA", lot) + h3("7.1.) Czy wspólnie:", joint)
    for name, identifier in parties:
        body += h3("7.3.1) Nazwa (firma) wykonawcy:", name)
        body += h3("7.3.2) Krajowy Numer Identyfikacyjny:", identifier)
        body += h3("7.3.3) Ulica:", PLANTED[3])
    body += section("VIII", "UMOWA", lot) + h3("8.1.) Data zawarcia umowy:", "2025-12-30")
    return body + h3("8.2.) Wartość umowy:", value)


def contractor(name="", identifier=""):
    return {
        "contractorName": name,
        "contractorNationalId": identifier,
        "contractorCity": "Testowo" if name else "",
        "contractorProvince": "PL14" if name else "",
        "contractorCountry": "PL" if name else "",
    }


def notice(number, kind, body, **extra):
    return {
        "objectId": number,
        "noticeNumber": number,
        "noticeType": kind,
        "publicationDate": "2026-01-05T08:00:00.5Z",
        "organizationName": BUYER,
        "organizationNationalId": NIP,
        "organizationCity": "Testowo",
        "organizationProvince": "PL14",
        "organizationCountry": "PL",
        "clientType": "1.5",
        "orderType": "Delivery",
        "tenderType": "1.1.1",
        "cpvCode": "03114100-4 (Testowe),09000000-3 (Inne)",
        "submittingOffersDate": None,
        "orderObject": PLANTED[4],
        "contractors": None,
        "htmlBody": body,
    } | extra


def result_body(*lots, number=CONTRACT):
    head = section("II", "INFORMACJE")
    head += h3("2.3.) Nazwa zamówienia:", PLANTED[4])
    head += h3("2.14.) Numer ogłoszenia:", number) if number else ""
    head += section("IV", "PRZEDMIOT")
    return head + "".join(lots)


def part(number, cpv):
    return h3(f"Część {number}") + h3("4.5.3.) Główny kod CPV:", f"{cpv} - Testowe")


def single(result=AWARDED, party=(COMPANY, f"NIP: {NIP}"), **kwargs):
    body = h3("4.5.3.) Główny kod CPV:", "03114100-4 - Testowe") + outcome(result)
    if result != AWARDED:
        return notice(RESULT, "TenderResultNotice", result_body(body), contractors=[contractor()])
    return notice(
        RESULT,
        "TenderResultNotice",
        result_body(body + winners(None, party, **kwargs)),
        contractors=[contractor(*party)],
    )


def multi():
    """Lot 1 awarded to a company, lot 2 cancelled, lot 3 to a person, lot 4 unresolved."""
    person = (f"{PERSON}", "")
    body = result_body(
        part(1, "03114100-4"),
        part(2, "09000000-3"),
        part(3, "09100000-0"),
        part(4, "09200000-1"),
        section("V", "ZAKOŃCZENIE POSTĘPOWANIA"),
        outcome(AWARDED, 1) + winners(1, (COMPANY, f"REGON {REGON}")),
        outcome(CANCELLED, 2),
        outcome(AWARDED, 3) + winners(3, person),
        outcome(UNRESOLVED, 4),
    )
    listed = [contractor(COMPANY, f"REGON {REGON}"), contractor(), contractor(*person)]
    return notice(RESULT, "TenderResultNotice", body, contractors=[*listed, contractor()])


def criteria(*rows):
    body = h3("4.3.3.) Stosowane kryteria oceny ofert:", "Kryterium ceny oraz kryteria jakościowe")
    for index, (kind, name, weight) in enumerate(rows, 1):
        body += h3(f"Kryterium {index}")
        if kind:
            body += h3("4.3.4.) Rodzaj kryterium:", kind)
        body += h3("4.3.5.) Nazwa kryterium:", name) + h3("4.3.6.) Waga:", weight)
    return body


def contract_lot(number, period):
    body = h3(f"Część {number}") + h3("4.2.2.) Krótki opis") + paragraphs(PLANTED[4])
    body += h3("4.2.5.) Wartość części:", "1000,50 PLN")
    body += h3("4.2.6.) Główny kod CPV:", "03114100-4 - Testowe")
    body += h3("4.2.7.) Dodatkowy kod CPV:")
    body += paragraphs("09000000-3 - Inne", "09100000-0 - Inne")
    body += h3("4.2.8.) Zamówienie obejmuje opcje:", "Tak" if number == 2 else "Nie")
    body += h3("4.2.10.) Okres realizacji:", period)
    return body + criteria((None, "Cena", "60"), ("inne.", PERSON, "40,00"))


def contract(number=CONTRACT, **extra):
    body = section("I", "ZAMAWIAJĄCY") + h3("1.5.1.) Ulica:", PLANTED[3])
    body += section("IV", "PRZEDMIOT") + h3("4.1.5.) Wartość zamówienia:", "2001 PLN")
    body += h3("4.1.8.) Możliwe jest składanie ofert częściowych:", "Tak")
    body += h3("4.1.9.) Liczba części:", "2")
    body += contract_lot(1, "3 miesiące") + contract_lot(2, "od 2026-02-01 do 2026-03-01")
    body += section("VI", "WARUNKI") + h3("6.1.) Zamawiający dopuszcza oferty wariantowe:", "Nie")
    body += h3("6.4.) Zamawiający wymaga wadium:", "Tak")
    body += h3("6.4.1) Informacje dotyczące wadium:") + paragraphs(PLANTED[1], PLANTED[2])
    body += h3("6.5.) Zamawiający wymaga zabezpieczenia:", "Nie")
    extra = {"submittingOffersDate": "2026-01-19T23:30:00Z"} | extra
    return notice(number, "ContractNotice", body, **extra)


class Api:
    """The list and stats services over invented notices, two per page.

    As the real ones: ``stats`` counts whole days with both ends included, and the list takes
    everything before the end plus one day.
    """

    def __init__(self, *notices, stats=None, fail=None):
        self.notices = list(notices)
        self.stats = stats
        self.fail = fail
        self.requests = []

    def __call__(self, url, headers, timeout):
        split = urlsplit(url)
        query = {key: values[0] for key, values in parse_qs(split.query).items()}
        self.requests.append((split.path.rsplit("/", 1)[1], query))
        if self.fail:
            return Response(self.fail)
        start = datetime.fromisoformat(query["PublicationDateFrom"])
        end = datetime.fromisoformat(query["PublicationDateTo"])

        def published(n):
            return datetime.fromisoformat(n["publicationDate"]).replace(tzinfo=None)

        if split.path.endswith("stats"):
            counts = self.stats
            if counts is None:
                days = start.date(), end.date()
                kinds = [
                    n["noticeType"]
                    for n in self.notices
                    if days[0] <= published(n).date() <= days[1]
                ]
                counts = {kind: kinds.count(kind) for kind in set(kinds)}
            rows = [{"noticeType": k, "numberOfNotices": v} for k, v in counts.items()]
            return Response(200, json.dumps(rows).encode())
        found = [
            n
            for n in self.notices
            if n["noticeType"] == query["NoticeType"]
            and start <= published(n) < end + timedelta(days=1)
        ]
        if "SearchAfter" in query:
            found = found[[n["objectId"] for n in found].index(query["SearchAfter"]) + 1 :]
        return Response(200, json.dumps(found[:2]).encode())


class Clock:
    now = 0.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


@pytest.fixture(autouse=True)
def small_pages(monkeypatch):
    monkeypatch.setattr(collect, "PAGE_SIZE", 2)


def run(api, day=DAY):
    clock = Clock()
    client = Client(Source.BZP, transport=api, clock=clock, sleep=clock.sleep)
    return list(collect.collect(client, Partition.of_day(day)))


def records(items, kind):
    return [dict(i.fields) for i in items if isinstance(i, Record) and i.kind == kind]


def counters(items):
    return {row["counter"]: row["count"] for row in records(items, "counter")}


def test_requests_use_day_windows_without_offset_and_search_after():
    api = Api(*(contract(f"2026/BZP 0000000{i}/01") for i in (1, 2, 3)))

    run(api)

    window = {
        "PublicationDateFrom": "2026-01-05T00:00:00",
        "PublicationDateTo": "2026-01-05T00:00:00",
    }
    lists = [query for path, query in api.requests if path == "notice"]
    assert lists[0] == {"NoticeType": "TenderResultNotice", "PageSize": "2", **window}
    assert lists[2]["SearchAfter"] == "2026/BZP 00000002/01"
    assert api.requests[-1] == ("stats", window)


def test_a_count_below_the_stats_is_not_a_finished_day():
    api = Api(single(), stats={"TenderResultNotice": 2})

    with pytest.raises(collect.Incomplete):
        run(api)

    assert [path for path, _ in api.requests].count("stats") == 2


def test_a_day_holds_only_the_notices_published_on_it():
    next_day = {"publicationDate": "2026-01-06T00:00:00.5Z"}
    api = Api(single(), contract(), single() | next_day | {"objectId": "next"})

    items = run(api)

    assert len(records(items, "award")) == 1


@pytest.mark.parametrize("published", ["2026-01-06T08:00:00Z", None])
def test_a_listed_notice_of_another_day_stops_the_day(published):
    api = Api(contract())

    def transport(url, headers, timeout):
        if "NoticeType=ContractNotice" not in url:
            return api(url, headers, timeout)
        return Response(200, json.dumps([contract(publicationDate=published)]).encode())

    with pytest.raises(collect.Incomplete, match="another day"):
        run(transport)


def test_a_count_above_the_stats_is_not_a_finished_day():
    with pytest.raises(collect.Incomplete):
        run(Api(single(), contract(), stats={"ContractNotice": 1}))


def test_a_missing_page_is_empty_but_the_stats_still_decide():
    api = Api(stats={}, fail=None)

    def transport(url, headers, timeout):
        return Response(404) if "NoticeType" in url else api(url, headers, timeout)

    assert records(run(transport), "lot_outcome") == []


def test_a_refusal_stops_the_source():
    with pytest.raises(FetchError):
        run(Api(fail=403))


def test_single_lot_gives_one_award_and_one_outcome():
    items = run(Api(single()))

    (award,) = records(items, "award")
    assert award["winner_name"] == COMPANY
    assert award["winner_nip"] == NIP
    assert award["winner_voivodeship"] == "mazowieckie"
    assert award["buyer_name"] == BUYER
    assert award["lot_number"] == 1
    assert award["value"] == Decimal("1234.50")
    assert award["currency"] == "PLN"
    assert award["concluded_on"] == date(2025, 12, 30)
    assert award["joint_bid"] is False
    assert award["contract_notice_number"] == CONTRACT
    assert records(items, "lot_outcome") == [
        {
            "contract_notice_number": CONTRACT,
            "lot_number": 1,
            "cpv": "03114100-4",
            "outcome": "awarded",
            "cancellation_basis": None,
            "offers": 3,
            "published_on": DAY,
        }
    ]
    assert counters(items)["section7_blocks"] == counters(items)["section7_parsed"] == 1


def test_every_lot_has_one_outcome_and_a_masked_winner_leaves_no_party():
    items = run(Api(multi()))

    assert [(a["lot_number"], a["cpv"], a["winner_name"]) for a in records(items, "award")] == [
        (1, "03114100-4", COMPANY),
        (3, "09100000-0", MASKED),
    ]
    assert records(items, "award")[0]["winner_regon"] == REGON
    rows = records(items, "lot_outcome")
    assert [(r["lot_number"], r["outcome"], r["cancellation_basis"], r["cpv"]) for r in rows] == [
        (1, "awarded", None, "03114100-4"),
        (2, "cancelled", "art. 255 pkt 3", "09000000-3"),
        (3, "awarded", None, "09100000-0"),
        (4, "unresolved", None, "09200000-1"),
    ]
    assert PERSON not in str([dict(i.fields) for i in items if isinstance(i, Record)])
    found = counters(items)
    assert found["lots"] == found["lots_awarded"] + found["lots_cancelled"] + 1 == 4


def concerns(value, numeral="II"):
    return section(numeral, "INFORMACJE") + h3("2.1.) Ogłoszenie dotyczy:", value)


@pytest.mark.parametrize(
    ("stated", "mark"),
    [
        (concerns("Umowy ramowej"), True),
        (concerns("Zamówienia publicznego"), False),
        (concerns(" UMOWY  ramowej . "), True),
        (concerns("zamówienia publicznego."), False),
        (concerns("Coś innego"), None),
        (concerns(""), None),
        ("", None),
        (concerns("Umowy ramowej", "III"), None),
        (concerns("Umowy ramowej", "III") + concerns("Zamówienia publicznego"), False),
    ],
)
def test_the_framework_mark_is_item_2_1_of_section_ii_only(stated, mark):
    result, announced = single(), contract()
    for item in (result, announced):
        item["htmlBody"] = stated + item["htmlBody"]

    items = run(Api(result, announced))

    assert [row["framework"] for row in records(items, "award")] == [mark]
    assert [row["framework"] for row in records(items, "contract_notice")] == [mark]
    assert not any(name.startswith("fail_") for name in counters(items))


def test_joint_bid_is_flagged_and_counts_the_value_once():
    parties = ((COMPANY, NIP), ("Druga Spółka z o.o.", f"REGON: {REGON}"))
    body = result_body(outcome(AWARDED), winners(None, *parties, joint="Tak"))
    listed = [contractor(*party) for party in parties]

    items = run(Api(notice(RESULT, "TenderResultNotice", body, contractors=listed)))

    awards = records(items, "award")
    assert [a["joint_bid"] for a in awards] == [True, True]
    assert [a["value"] for a in awards] == [Decimal("1234.50"), None]
    assert len(records(items, "lot_outcome")) == 1


def price(value):
    return h3("6.4.) Cena lub koszt wybranej oferty:", value)


def test_the_price_of_the_chosen_offer_is_read_for_each_lot():
    party = (COMPANY, NIP)
    body = result_body(
        *(outcome(AWARDED, 1), price("8098537,77 PLN")),
        *(outcome(AWARDED, 2), price("10,50 EUR")),
        outcome(AWARDED, 3),
        winners(1, party, value="809853777 PLN"),
        # The same number in another section is not the price.
        *(winners(2, party), price("7,00 PLN")),
        winners(3, party),
    )
    listed = [contractor(*party)] * 3

    items = run(Api(notice(RESULT, "TenderResultNotice", body, contractors=listed)))

    fields = ("lot_number", "value", "offer_price", "offer_currency")
    assert [tuple(row[f] for f in fields) for row in records(items, "award")] == [
        (1, Decimal("809853777"), Decimal("8098537.77"), "PLN"),
        (2, Decimal("1234.50"), Decimal("10.50"), "EUR"),
        (3, Decimal("1234.50"), None, None),
    ]


def test_the_offer_price_of_a_joint_bid_stands_beside_its_value_only():
    parties = ((COMPANY, NIP), ("Druga Spółka z o.o.", f"REGON: {REGON}"))
    body = result_body(outcome(AWARDED), price("12,34 PLN"), winners(None, *parties, joint="Tak"))
    listed = [contractor(*party) for party in parties]

    items = run(Api(notice(RESULT, "TenderResultNotice", body, contractors=listed)))

    assert [(a["offer_price"], a["offer_currency"]) for a in records(items, "award")] == [
        (Decimal("12.34"), "PLN"),
        (None, None),
    ]


def test_the_free_text_of_other_joint_bidders_never_becomes_an_award():
    # A person and a company with no separator the name rules see.
    text = f"{PERSON} Trzecia Spółka z o.o."
    bidders = f"Nazwy (firmy) pozostałych wykonawców: <span>{text}</span>"
    body = winners(None, (COMPANY, NIP), joint="Tak")
    marker = h3("7.3.1) Nazwa (firma) wykonawcy:", COMPANY)
    body = body.replace(marker, marker + paragraphs(bidders))
    result = notice(
        RESULT,
        "TenderResultNotice",
        result_body(outcome(AWARDED), body),
        contractors=[contractor(COMPANY, NIP)],
    )

    items = run(Api(result))

    (award,) = records(items, "award")
    assert (award["winner_name"], award["joint_bid"]) == (COMPANY, True)
    assert PERSON not in repr([dict(item.fields) for item in items if isinstance(item, Record)])


def test_one_named_party_of_a_joint_bid_is_not_a_sole_winner():
    (award,) = records(run(Api(single(joint="Tak"))), "award")

    assert award["joint_bid"] is True


@pytest.mark.parametrize(
    ("raw", "nip", "regon"),
    [
        (f"NIP: {NIP}", NIP, None),
        ("000-000-00-17", NIP, None),
        ("000 – 000 – 00 – 17", NIP, None),
        (f"NIP {NIP} REGON {REGON}", NIP, REGON),
        (f"KRS: {NIP}", None, None),
        ("brak", None, None),
    ],
)
def test_identifier_prefixes_are_cleaned_before_the_checksum(raw, nip, regon):
    (award,) = records(run(Api(single(party=(COMPANY, raw)))), "award")

    assert (award["winner_nip"], award["winner_regon"]) == (nip, regon)


def test_a_pesel_as_identifier_masks_the_winner():
    items = run(Api(single(party=(COMPANY, f"NIP: {PESEL}"))))

    (award,) = records(items, "award")
    assert (award["winner_name"], award["winner_nip"]) == (MASKED, None)
    assert len(records(items, "lot_outcome")) == 1


def broken_contractors():
    return single() | {"contractors": [contractor("Inna Spółka z o.o.", NIP)]}


def broken_outcome():
    body = result_body(outcome("Coś innego"))
    return notice(RESULT, "TenderResultNotice", body, contractors=[contractor()])


def broken_blocks():
    body = result_body(outcome(AWARDED))
    return notice(RESULT, "TenderResultNotice", body, contractors=[contractor()])


def broken_lot():
    body = result_body(outcome(AWARDED, 1), winners(2, (COMPANY, NIP)), outcome(CANCELLED, 2))
    listed = [contractor(COMPANY, NIP), contractor()]
    return notice(RESULT, "TenderResultNotice", body, contractors=listed)


@pytest.mark.parametrize(
    ("broken", "reason"),
    [
        (broken_contractors, "fail_result_contractors"),
        (broken_outcome, "fail_result_outcome"),
        (broken_blocks, "fail_result_block"),
        (broken_lot, "fail_result_block"),
        (lambda: single() | {"htmlBody": None}, "fail_result_notice"),
    ],
)
def test_a_bad_notice_fails_alone_and_is_counted_by_reason(broken, reason):
    bad = broken() | {"objectId": "bad"}

    items = run(Api(bad, single()))

    assert len(records(items, "award")) == 1
    assert len(records(items, "lot_outcome")) == 1
    assert counters(items)[reason] == 1


def test_a_value_that_cannot_be_read_is_counted():
    items = run(Api(single(value="brak")))

    assert records(items, "award")[0]["value"] is None
    assert counters(items)["section7_blocks"] == 1
    assert counters(items)["block_no_value"] == 1
    assert "section7_parsed" not in counters(items)


def test_unknown_cancellation_form_is_counted_not_guessed():
    body = result_body(outcome(CANCELLED, basis="przepisy ogólne"))
    bad = notice(RESULT, "TenderResultNotice", body, contractors=[contractor()])

    items = run(Api(bad))

    assert records(items, "lot_outcome")[0]["cancellation_basis"] is None
    assert counters(items)["unknown_basis"] == 1


def test_result_without_a_contract_number_keeps_its_outcome():
    body = result_body(outcome(CANCELLED), number=None)

    items = run(Api(notice(RESULT, "TenderResultNotice", body, contractors=[contractor()])))

    assert records(items, "lot_outcome")[0]["contract_notice_number"] is None


def test_contract_notice_keeps_the_listed_fields_only():
    items = run(Api(contract()))

    (row,) = records(items, "contract_notice")
    lot = {
        "lot_number": 1,
        "cpv": "03114100-4",
        "cpv_additional": ["09000000-3", "09100000-0"],
        "value": Decimal("1000.50"),
        "currency": "PLN",
        "options": False,
        "period": {"amount": Decimal("3"), "unit": "months", "from": None, "to": None},
        "criteria": [
            {"kind": "price", "weight": Decimal("60")},
            {"kind": "other", "weight": Decimal("40.00")},
        ],
    }
    second = lot | {
        "lot_number": 2,
        "options": True,
        "period": {"amount": None, "unit": None, "from": date(2026, 2, 1), "to": date(2026, 3, 1)},
    }
    assert row == {
        "notice_number": CONTRACT,
        "notice_type": "ContractNotice",
        "published_on": DAY,
        "cpv": "03114100-4",
        "cpv_additional": ["09000000-3"],
        "order_type": "Delivery",
        "procedure_type": "1.1.1",
        "buyer_type": "1.5",
        "buyer_name": BUYER,
        "buyer_nip": NIP,
        "buyer_regon": None,
        "buyer_country": "PL",
        "buyer_locality": "Testowo",
        "buyer_voivodeship": "mazowieckie",
        "lot_count": 2,
        "lots": [lot, second],
        "offer_deadline": date(2026, 1, 20),
        "offer_deadline_at": datetime(2026, 1, 20, 0, 30),
        "title": PLANTED[4],
        "deposit_required": True,
        "performance_bond_required": False,
        "variants_allowed": False,
        "framework": None,
        "value": Decimal("2001"),
        "currency": "PLN",
    }
    assert not any(text in str(row | {"title": None}) for text in PLANTED)


@pytest.mark.parametrize(
    ("stated", "day", "at"),
    [
        ("2026-12-22T09:00:00Z", date(2026, 12, 22), datetime(2026, 12, 22, 10)),
        ("2026-07-01T08:00:00Z", date(2026, 7, 1), datetime(2026, 7, 1, 10)),
        ("2026-12-21T23:00:00Z", date(2026, 12, 22), datetime(2026, 12, 22)),
        ("2026-07-01T22:00:00Z", date(2026, 7, 2), datetime(2026, 7, 2)),
        # Without an offset the day is taken as written, but the hour could be of either clock.
        ("2026-07-01T08:00:00", date(2026, 7, 1), None),
        (None, None, None),
    ],
)
def test_the_deadline_is_landed_with_its_hour_in_warsaw(stated, day, at):
    (row,) = records(run(Api(contract(submittingOffersDate=stated))), "contract_notice")

    assert (row["offer_deadline"], row["offer_deadline_at"]) == (day, at)


CHANGE_DAY = date(2026, 12, 18)
MOVED = "8.1. Termin składania ofert Przed zmianą: 2026-12-18 10:00 Po zmianie: 2027-01-05 10:00"
OTHER_FIELD = "5.4. Nazwa i opis warunków Przed zmianą: 8.1. nic Po zmianie: " + PERSON


def change(*texts, kind="Ogłoszenie o zamówieniu", number=CONTRACT[:17], own=1, **extra):
    """A notice that changes another one, with one item per change."""
    body = section("I", "ZAMAWIAJĄCY") + section("III", "ZMIANA OGŁOSZENIA")
    body += h3("3.1.) Rodzaj zmienianego ogłoszenia:", kind)
    body += h3("3.2.) Numer zmienianego ogłoszenia w BZP:", number)
    for text in texts:
        body += h3("3.4.) Identyfikator zmienianej sekcji:", "SEKCJA VIII")
        body += h3("3.4.1.) Opis zmiany:") + paragraphs(text)
    name = f"2026/BZP 0000050{own}/01"
    published = {"publicationDate": "2026-12-18T08:00:00.5Z"}
    return notice(name, "NoticeUpdateNotice", body, **published | extra)


def announced(**extra):
    return contract(publicationDate="2026-12-18T07:00:00Z", **extra)


def test_a_moved_deadline_lands_the_number_and_two_times_only():
    items = run(Api(announced(), change(OTHER_FIELD, MOVED)), CHANGE_DAY)

    assert records(items, "deadline_change") == [
        {
            "changed_notice_number": "2026/BZP 00000001",
            "published_at": datetime(2026, 12, 18, 9, 0, 0, 500000),
            "offer_deadline_at": datetime(2027, 1, 5, 10),
        }
    ]
    assert PERSON not in str([dict(i.fields) for i in items if isinstance(i, Record)])
    assert counters(items)["change_notices"] == 1
    assert "unread_deadline_change" not in counters(items)


def test_every_move_is_landed_also_one_to_an_earlier_time():
    earlier = MOVED.replace("2027-01-05 10:00", "2026-12-17 08:30")
    later = {"publicationDate": "2026-12-18T12:00:00Z"}

    items = run(Api(change(MOVED), change(earlier, own=2, **later)), CHANGE_DAY)

    assert [row["offer_deadline_at"] for row in records(items, "deadline_change")] == [
        datetime(2027, 1, 5, 10),
        datetime(2026, 12, 17, 8, 30),
    ]


@pytest.mark.parametrize(
    "other",
    [
        change(OTHER_FIELD),
        change(),
        change("8.10. Inne Przed zmianą: a Po zmianie: b"),
        change("8.1.1. Inne Przed zmianą: a Po zmianie: b"),
        change(MOVED, kind="Ogłoszenie o wyniku postępowania"),
        change("8.1. Data zawarcia umowy: nic", kind="Ogłoszenie o wyniku postępowania"),
    ],
)
def test_a_change_of_anything_else_is_counted_and_not_landed(other):
    items = run(Api(other), CHANGE_DAY)

    assert records(items, "deadline_change") == []
    assert counters(items) == {"listed_notices": 0, "change_notices": 1}


@pytest.mark.parametrize(
    "unread",
    [
        change("8.1. Termin składania ofert: wkrótce"),
        change(MOVED + " " + PERSON),
        change(MOVED.replace("2027-01-05", "2027-02-30")),
        change(MOVED, MOVED.replace("2027-01-05", "2027-01-06")),
        change(MOVED, number=PERSON),
        change(MOVED) | {"htmlBody": None},
        change(MOVED) | {"htmlBody": "<p>nic</p>"},
    ],
)
def test_a_moved_deadline_that_cannot_be_read_is_counted_and_not_guessed(unread):
    items = run(Api(unread), CHANGE_DAY)

    assert records(items, "deadline_change") == []
    assert counters(items)["unread_deadline_change"] == 1
    assert not any(name.startswith("fail_") for name in counters(items))


def test_the_changes_must_agree_with_the_statistics_too():
    stats = {"ContractNotice": 1, "NoticeUpdateNotice": 2}

    with pytest.raises(collect.Incomplete):
        run(Api(announced(), change(MOVED), stats=stats), CHANGE_DAY)


def test_the_month_check_counts_a_day_with_changes_as_one_without():
    api = Api(announced(), change(MOVED))
    client = Client(Source.BZP, transport=api, sleep=lambda seconds: None)

    listed = counters(run(api, CHANGE_DAY))["listed_notices"]

    assert listed == collect.count_notices(client, CHANGE_DAY, CHANGE_DAY) == 1


def test_changes_are_not_asked_for_on_days_before_they_are_needed():
    day = collect.CHANGES_FROM - timedelta(days=1)
    api = Api(stats={"NoticeUpdateNotice": 5})

    assert counters(run(api, day)) == {"listed_notices": 0}


def test_contract_notice_without_lots_is_one_lot():
    body = section("IV", "PRZEDMIOT") + h3("4.2.6.) Główny kod CPV:", "03114100-4 - Testowe")
    body += h3("4.2.10.) Okres realizacji:", "kiedyś")

    items = run(Api(notice(CONTRACT, "ContractNotice", body)))

    (row,) = records(items, "contract_notice")
    assert (row["lot_count"], row["lots"][0]["lot_number"], row["value"]) == (1, 1, None)
    assert counters(items)["unknown_period"] == 1


def test_a_contract_notice_without_a_buyer_name_is_dropped_and_counted():
    items = run(Api(contract(organizationName="")))

    assert records(items, "contract_notice") == []
    assert Drop(Source.BZP, Reason.MALFORMED) in items
    assert counters(items)["contract_notices_dropped"] == 1


def test_bad_contract_notice_fails_alone():
    items = run(Api(contract() | {"htmlBody": "<p>nic</p>"}))

    assert records(items, "contract_notice") == []
    assert counters(items)["fail_contract_notice"] == 1


def test_free_text_in_a_nested_contract_field_never_passes():
    lot = {
        "lot_number": PERSON,
        "cpv": PERSON,
        "cpv_additional": [PERSON],
        "value": PERSON,
        "options": PERSON,
        "period": {"amount": PERSON, "unit": PERSON, "from": PERSON, "to": PERSON},
        "criteria": [{"kind": PERSON, "weight": PERSON}],
    }
    record = privacy.bzp_notice(
        {
            "notice_number": CONTRACT,
            "notice_type": "ContractNotice",
            "published_on": "2026-01-05",
            "order_type": PERSON,
            "cpv_additional": [PERSON],
            "lots": [lot],
            "buyer": {"name": BUYER},
        }
    )

    assert PERSON not in str(dict(record.fields))


def test_the_utc_day_in_progress_is_not_a_finished_day(monkeypatch):
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 1, 5, 23, 30, tzinfo=UTC).astimezone(tz)

    monkeypatch.setattr(collect, "datetime", Clock)
    assert collect.history_days()[-1].day == date(2026, 1, 4)


def test_history_is_the_last_twelve_months_of_finished_days():
    days = collect.history_days(date(2026, 1, 5))

    assert (len(days), days[0].name, days[-1].name) == (365, "2025-01-05", "2026-01-04")


def test_command_skips_a_short_day_and_reports_linking(tmp_path, monkeypatch, capsys):
    days = [Partition.of_day(date(2026, 1, n)) for n in (3, 4, 5)]
    api = Api(single(), contract())

    def collect_day(client, partition, known_ids):
        if partition == days[1]:
            raise collect.Incomplete("short")
        return iter(run(api, partition.day))

    monkeypatch.setenv("PUBLIC_SPEND_DATA_DIR", str(tmp_path))
    job = cli.Job(lambda: days, collect_day, collect.Incomplete)
    monkeypatch.setitem(cli.JOBS, Source.BZP, job)

    assert cli.main(["bzp", "--last", "2"]) == 1

    assert not partition_path(tmp_path, Source.BZP, days[0]).exists()
    assert not partition_path(tmp_path, Source.BZP, days[1]).exists()
    with gzip.open(partition_path(tmp_path, Source.BZP, days[2]), "rt") as file:
        kinds = [json.loads(line)["kind"] for line in file]
    assert {"contract_notice", "award", "lot_outcome", "counter"} <= set(kinds)

    capsys.readouterr()
    assert report.main() == 0
    out = capsys.readouterr().out
    assert "linked: 1" in out
    assert "link rate in range: 100.0%" in out
    assert "2026 award link rate in range: 100.0%" in out and "2026 no_number: 0 of" in out
    assert COMPANY not in out


def test_report_names_why_an_outcome_is_not_linked():
    rows = [None, "2025/BZP 00000001", "2026/BZP 00000003", "2026/BZP 00000005/01"]
    fetched = {"2026/BZP 00000002", "2026/BZP 00000005", "2026/BZP 00000007"}

    assert report.link_counts(rows, fetched) == {
        "no_number": 1,
        "outside_range": 1,
        "not_collected": 1,
        "linked": 1,
    }


PUBLIC_BUYER = "Testowe Centrum Danych"


@pytest.mark.parametrize(("name", "kind"), [(PUBLIC_BUYER, "1.1.1"), ("4. Wojskowy Test", "1.1.6")])
def test_a_public_body_buyer_is_kept_on_notices_and_awards(name, kind):
    extra = {"organizationName": name, "clientType": kind}

    items = run(Api(contract(**extra), single() | extra))

    assert records(items, "contract_notice")[0]["buyer_name"] == name
    assert records(items, "award")[0]["buyer_name"] == name
    assert "public_body" not in str([dict(i.fields) for i in items if isinstance(i, Record)])


@pytest.mark.parametrize(
    ("name", "kind", "stored"),
    [
        (PERSON, "1.1.1", MASKED),
        (PUBLIC_BUYER, "1.5", PUBLIC_BUYER),
        (PUBLIC_BUYER, None, PUBLIC_BUYER),
        (f"Centrum Testowe {PERSON} s.c.", "1.1.1", MASKED),
        (f"Centrum Testowe prowadzone: {PERSON}, jednoosobowo", "1.1.1", MASKED),
        (f"Centrum Testowe {PESEL}", "1.1.1", MASKED),
    ],
)
def test_the_public_body_class_keeps_no_person_and_no_contact_data(name, kind, stored):
    extra = {"organizationName": name, "clientType": kind}

    items = run(Api(contract(**extra), single() | extra))

    for row in records(items, "contract_notice") + records(items, "award"):
        assert (row["buyer_name"], row["buyer_nip"], row["buyer_regon"]) == (stored, None, None)


def test_contact_data_in_the_name_of_a_public_buyer_is_cut_off():
    extra = {"organizationName": f"{PUBLIC_BUYER} {PLANTED[1]}", "clientType": "1.1.1"}
    (award,) = records(run(Api(single() | extra)), "award")
    assert award["buyer_name"] == PUBLIC_BUYER


def test_a_known_number_makes_a_company_without_legal_form_an_entity():
    api = Api(single(party=("Testex", f"NIP: {NIP}")))
    client = Client(Source.BZP, transport=api, sleep=lambda seconds: None)
    for known, stored in ((set(), None), ({NIP}, NIP)):
        items = list(collect.collect(client, Partition.of_day(DAY), known_ids=known))
        (award,) = records(items, "award")
        assert (award["winner_name"], award["winner_nip"]) == ("Testex", stored)


def without_outcome(**extra):
    """A result notice as BZP publishes some: section V is a bare heading."""
    body = result_body(section("V", "ZAKOŃCZENIE POSTĘPOWANIA"))
    fields = {"contractors": [contractor()], "procedureResult": ";;"} | extra
    return notice(RESULT, "TenderResultNotice", body, **fields) | {"objectId": "empty"}


def test_a_result_that_states_no_outcome_is_counted_and_gives_no_lot():
    items = run(Api(without_outcome(), single()))

    assert len(records(items, "lot_outcome")) == len(records(items, "award")) == 1
    found = counters(items)
    assert (found["result_no_outcome"], found["result_notices"]) == (1, 2)
    assert not any(name.startswith("fail_") for name in found)


@pytest.mark.parametrize(
    "broken",
    [
        without_outcome(procedureResult="zawarcieUmowy"),
        without_outcome(procedureResult=None),
        without_outcome(contractors=[contractor(COMPANY, NIP)]),
        without_outcome(htmlBody=result_body()),
        without_outcome(htmlBody=result_body(section("V", "Z"), section("VI", "OFERTY"))),
        without_outcome(htmlBody=result_body(section("V", "Z"), h3("5.3.) Inne:", "x"))),
    ],
)
def test_any_other_result_without_an_outcome_stays_unreadable(broken):
    found = counters(run(Api(broken)))

    assert found["fail_result_outcome"] == 1
    assert "result_no_outcome" not in found


def known_error(monkeypatch, listed, counted):
    kinds = {"TenderResultNotice": (listed, counted), "ContractNotice": (1, 1)}
    monkeypatch.setattr(collect, "KNOWN_COUNT_ERRORS", {DAY: kinds})


def test_a_recorded_count_error_of_the_source_is_accepted_and_counted(monkeypatch):
    known_error(monkeypatch, 1, 3)
    stats = {"TenderResultNotice": 3, "ContractNotice": 1}
    api = Api(single(), contract(), stats=stats)

    assert counters(run(api))["source_count_excess"] == 2
    client = Client(Source.BZP, transport=api, sleep=lambda seconds: None)
    assert collect.count_notices(client, DAY, DAY) == 2
    other = DAY + timedelta(days=1)
    assert collect.count_notices(client, other, other) == 4


@pytest.mark.parametrize(("listed", "counted"), [(1, 4), (2, 3)])
def test_a_recorded_count_error_allows_no_other_numbers(monkeypatch, listed, counted):
    known_error(monkeypatch, listed, counted)
    stats = {"TenderResultNotice": 3, "ContractNotice": 1}

    with pytest.raises(collect.Incomplete):
        run(Api(single(), contract(), stats=stats))


def test_a_day_the_source_has_repaired_records_no_excess(monkeypatch):
    known_error(monkeypatch, 1, 3)

    assert "source_count_excess" not in counters(run(Api(single(), contract())))
