"""Artificial notices in the schemas before eForms."""

from datetime import date
from decimal import Decimal

import pytest
from test_ted import NIP, PESEL, PLANTED, REGON, Ted, package, ref, tag

from public_spend.fetch import Client
from public_spend.landing import Partition
from public_spend.privacy import MASKED, Drop, Reason, Source
from public_spend.ted import collect
from public_spend.ted.award import UnknownFormat
from public_spend.ted.parse import parse_notice

EARLIER = "2020/S 001-000007"


def value(name, text, **attributes):
    return tag(name, text, **attributes)


def address(name, town, identifier, element="ADDRESS_CONTRACTOR"):
    return tag(
        element,
        tag("OFFICIALNAME", name),
        tag("NATIONALID", identifier),
        tag("ADDRESS", PLANTED[3]),
        tag("TOWN", town),
        '<COUNTRY VALUE="PL"/>',
        tag("CONTACT_POINT", PLANTED[0]),
        tag("E_MAIL", PLANTED[1]),
        tag("PHONE", PLANTED[2]),
    )


def export(form, authority="3", version="R2.0.9.S05.E01"):
    return tag(
        "TED_EXPORT",
        tag(
            "CODED_DATA_SECTION",
            tag("REF_OJS", tag("DATE_PUB", "20220316")),
            tag("CODIF_DATA", f'<AA_AUTHORITY_TYPE CODE="{authority}"/>'),
        ),
        tag("FORM_SECTION", form),
        DOC_ID="000123-2022",
        VERSION=version,
        xmlns=f"http://publications.europa.eu/resource/schema/ted/{version[:6]}/publication",
    ).encode()


def standard(element="F03_2014", lots="<LOT_DIVISION/>"):
    contractor = tag(
        "CONTRACTOR", address("Alfa Testowa sp. z o.o.", "Testowo", f"NIP {NIP}")
    )
    awarded = tag(
        "AWARDED_CONTRACT",
        tag("DATE_CONCLUSION_CONTRACT", "2022-03-01"),
        tag("CONTRACTORS", contractor),
        tag("VALUES", value("VAL_TOTAL", "100.50", CURRENCY="PLN")),
    )
    return export(
        tag(
            element,
            tag(
                "CONTRACTING_BODY",
                address("Gmina Testowo", "Testowo", REGON, "ADDRESS_CONTRACTING_BODY"),
            ),
            tag(
                "OBJECT_CONTRACT",
                tag("TITLE", "tytul"),
                tag("CPV_MAIN", '<CPV_CODE CODE="11111111"/>'),
                lots,
            ),
            tag("PROCEDURE", tag("NOTICE_NUMBER_OJ", EARLIER)),
            tag("AWARD_CONTRACT", tag("LOT_NO", "2") if "NO_" not in lots else "", awarded),
            tag("AWARD_CONTRACT", tag("NO_AWARDED_CONTRACT")),
            CATEGORY="ORIGINAL",
            FORM=element[:3],
        )
    )


def defence(vat=""):
    operator = tag(
        "ECONOMIC_OPERATOR_NAME_ADDRESS",
        tag(
            "CONTACT_DATA_WITHOUT_RESPONSIBLE_NAME",
            tag("ORGANISATION", tag("OFFICIALNAME", "Alfa Testowa sp. z o.o.")),
            '<COUNTRY VALUE="PL"/>',
        ),
    )
    award = tag(
        "AWARD_OF_CONTRACT_DEFENCE",
        tag("LOT_NUMBER", "3"),
        tag("CONTRACT_AWARD_DATE", tag("DAY", "1"), tag("MONTH", "3"), tag("YEAR", "2022")),
        operator,
        tag(
            "CONTRACT_VALUE_INFORMATION",
            tag("INITIAL_ESTIMATED_TOTAL_VALUE_CONTRACT", '<VALUE_COST FMTVAL="999.00"/>'),
            tag(
                "COSTS_RANGE_AND_CURRENCY_WITH_VAT_RATE",
                '<VALUE_COST FMTVAL="100.50">100,50</VALUE_COST>',
                vat,
                CURRENCY="PLN",
            ),
        ),
    )
    profile = tag(
        "CA_CE_CONCESSIONAIRE_PROFILE",
        tag("ORGANISATION", tag("OFFICIALNAME", "Gmina Testowo"), tag("NATIONALID", REGON)),
        '<COUNTRY VALUE="PL"/>',
    )
    authority = tag(
        "CONTRACTING_AUTHORITY_INFORMATION_CONTRACT_AWARD_DEFENCE",
        tag("NAME_ADDRESSES_CONTACT_CONTRACT_AWARD", profile),
    )
    form = tag("FD_CONTRACT_AWARD_DEFENCE", authority, award)
    return export(tag("CONTRACT_AWARD_DEFENCE", form, FORM="18"), version="R2.0.8.S05.E01")


def rows(body):
    return [i for award in parse_notice(body) for i in collect.filtered(award)]


@pytest.mark.parametrize(
    "element", ["F03_2014", "F06_2014", "F21_2014", "F22_2014", "F25_2014", "MOVE"]
)
def test_a_standard_form_gives_its_awards(element):
    (item,) = rows(standard(element))
    f = item.fields
    assert (f["publication_number"], f["published_on"]) == ("123-2022", date(2022, 3, 16))
    assert (f["lot_number"], f["tender_id"], f["cpv"]) == (2, "ITEM-1", "11111111")
    assert (f["value"], f["currency"]) == (Decimal("100.50"), "PLN")
    assert (f["buyer_name"], f["buyer_regon"]) == ("Gmina Testowo", REGON)
    assert (f["winner_name"], f["winner_nip"]) == ("Alfa Testowa sp. z o.o.", NIP)
    assert (f["procedure_id"], f["concluded_on"]) == (EARLIER, date(2022, 3, 1))
    assert f["winner_country"] == "POL"
    assert not any(text in str(dict(f)) for text in (*PLANTED, "tytul"))


def test_an_undivided_contract_is_lot_one():
    assert rows(standard(lots="<NO_LOT_DIVISION/>"))[0].fields["lot_number"] == 1


def test_a_defence_award_takes_the_final_value():
    (item,) = rows(defence())
    f = item.fields
    assert (f["lot_number"], f["value"], f["currency"]) == (3, Decimal("100.50"), "PLN")
    assert (f["buyer_name"], f["winner_name"]) == ("Gmina Testowo", "Alfa Testowa sp. z o.o.")
    assert f["concluded_on"] == date(2022, 3, 1)


@pytest.mark.parametrize(
    ("vat", "net"),
    [
        ("<EXCLUDING_VAT/>", Decimal("100.50")),
        (tag("INCLUDING_VAT", tag("VAT_PRCT", "23,00")), Decimal("81.71")),
        ("<INCLUDING_VAT/>", None),
    ],
)
def test_a_defence_value_is_stored_without_vat(vat, net):
    assert rows(defence(vat))[0].fields["value"] == net


def test_a_standard_form_gives_the_stated_total():
    total = value("VAL_TOTAL", "300.50", CURRENCY="EUR")
    body = standard().replace(b"<OBJECT_CONTRACT>", f"<OBJECT_CONTRACT>{total}".encode())
    (item,) = rows(body)
    assert (item.fields["notice_value"], item.fields["notice_currency"]) == (
        Decimal("300.50"),
        "EUR",
    )
    assert rows(standard())[0].fields["notice_value"] is None


def test_a_defence_form_gives_the_stated_total_without_vat():
    final = tag(
        "COSTS_RANGE_AND_CURRENCY_WITH_VAT_RATE",
        '<VALUE_COST FMTVAL="123.00">123,00</VALUE_COST>',
        tag("INCLUDING_VAT", tag("VAT_PRCT", "23")),
        CURRENCY="PLN",
    )
    section = tag(
        "OBJECT_CONTRACT_INFORMATION_CONTRACT_AWARD_NOTICE_DEFENCE",
        tag("TOTAL_FINAL_VALUE", final),
    )
    end = b"</FD_CONTRACT_AWARD_DEFENCE>"
    (item,) = rows(defence().replace(end, section.encode() + end))
    assert (item.fields["notice_value"], item.fields["notice_currency"]) == (
        Decimal("100.00"),
        "PLN",
    )


def test_a_pesel_in_an_old_notice_masks_the_winner():
    body = standard().replace(f"NIP {NIP}".encode(), PESEL.encode())
    assert {item.fields["winner_name"] for item in rows(body)} == {MASKED}
    assert PESEL not in str([dict(item.fields) for item in rows(body)])


def test_a_design_contest_awards_no_contract():
    assert parse_notice(export(tag("F13_2014", ref("RESULTS", "x"), FORM="F13"))) == []


def without_contractor(element="F06_2014", *extra):
    body = standard(element).decode()
    start = body.index("<CONTRACTORS>")
    end = body.index("</AWARDED_CONTRACT>")
    return (body[:start] + "".join(extra) + body[end:]).encode()


def test_a_utility_award_without_a_contractor_is_counted_as_dropped():
    (item,) = rows(without_contractor())
    assert item == Drop(Source.TED, Reason.MALFORMED)


@pytest.mark.parametrize(
    "body",
    [
        without_contractor("F03_2014"),
        without_contractor("F06_2014", "<CONTRACTORS/>"),
        without_contractor("F06_2014", tag("WINNER", tag("OFFICIALNAME", "Alfa Testowa"))),
    ],
)
def test_any_other_award_without_a_contractor_is_unreadable(body):
    with pytest.raises(ValueError, match="without a contractor"):
        parse_notice(body)


@pytest.mark.parametrize(
    "body", [export(tag("F99_2014", FORM="F99")), b'<NewNotice xmlns="urn:x"/>']
)
def test_an_unknown_format_fails_the_whole_day(body):
    with pytest.raises(UnknownFormat):
        parse_notice(body)
    # Older packages do not pad the number in a file name.
    ted = Ted("123-2022", packed=package(("123_2022.xml", body)))
    client = Client(Source.TED, transport=ted.send, sleep=lambda seconds: None)
    with pytest.raises(collect.Incomplete, match="unknown notice format"):
        list(collect.collect(client, Partition.of_day(date(2022, 3, 16))))


def test_a_number_listed_twice_does_not_stand_for_a_missing_one():
    ted = Ted("123-2022", "123-2022", packed=package())
    client = Client(Source.TED, transport=ted.send, sleep=lambda seconds: None)
    with pytest.raises(collect.Incomplete, match="fewer"):
        collect.list_notices(client, date(2022, 3, 16))
