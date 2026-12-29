import random
from datetime import date
from decimal import Decimal

import pytest

from public_spend import privacy
from public_spend.privacy import MASKED, Drop, DropCounter, Reason, Record, Source
from public_spend.privacy.identifiers import has_pesel, normalise_nip, normalise_regon
from public_spend.privacy.party import Standing, judge
from public_spend.privacy.records import ALLOWED, PARTY_FIELDS, seal

# Artificial identifiers with a valid checksum; the PESEL is assembled to pass the gates.
NIP = "0000000017"
REGON = "990000000"
PESEL = "4405140" + "1359"
NUMBER = "2026/BZP 00000001"
RESULT_NUMBER = "2026/BZP 00000002"
COMPANY = "Testowa sp. z o.o."
PERSON = "Anna Testowa Usługi"
TRADE = "Usługi Testowe"

KEPT = [
    "Testowa sp. z o.o.",
    "Testowa Sp. z o.o",
    "Testowa SP.Z O.O.",
    "Testowa spółka z ograniczoną odpowiedzialnością",
    "TESTOWA SPÓŁKA Z OGRANICZONĄ ODPOWIEDZIALNOŚCIĄ",
    "Testowa spolka z ograniczona odpowiedzialnoscia",
    "Testowa spółka z o.o.",
    "Testowa S.A.",
    "Testowa s. a.",
    "Testowa SA",
    "Testowa Spółka Akcyjna",
    "Testowa P.S.A.",
    "Testowa PSA",
    "Testowa prosta spółka akcyjna",
    "Testowa sp.j.",
    "Testowa sp j",
    "Testowa spółka jawna",
    "Testowa sp.k.",
    "Testowa spółka komandytowa",
    "Testowa S.K.A.",
    "Testowa SKA",
    "Testowa spółka komandytowo-akcyjna",
    "Testowa sp. z o.o. sp.k.",
    "Testowa spółka z ograniczoną odpowiedzialnością, spółka komandytowa",
    "Testowa sp. z o.o. w likwidacji",
    "Testowa S.A. w upadłości likwidacyjnej",
    "Testowa sp. z o.o. w restrukturyzacji",
    '"Testowa" Spółka z o.o.',
    "Testowski sp. z o.o.",
    "Testowski i Syn sp.j.",
    "Żółć Łąka sp. z o.o.",
    "Spółdzielnia Testowa",
    "SPOLDZIELNIA TESTOWA",
    "Okręgowa Spółdzielnia Mleczarska w Testowie",
    "Gminna Spółdzielnia w Testowie",
    "Bank Spółdzielczy w Testowie",
    "Fundacja Testowa",
    "Stowarzyszenie Testowe",
    "Gmina Testowo",
    "Miasto Stołeczne Testów",
    "Miasto i Gmina Testów",
    "Miasto Testów",
    "Miasto Nowy Sącz",
    "Powiat Testowy",
    "Województwo Testowe",
    "Skarb Państwa - Testowa Jednostka",
    "Urząd Miejski w Testowie",
    "Ministerstwo Finansów",
    "Starostwo Powiatowe w Testowie",
    "Uniwersytet Przyrodniczy w Testowie",
    "Uniwersytet Jana Kochanowskiego",
    "Gmina Jarosław",
    "Fundacja Anny Testowej",
    "Fundacja Anna Testowa",
    'Fundacja "Jan Testowy"',
    "Stowarzyszenie Jan Testak",
    "Spółdzielnia Stanisława Testowska",
    "Polskie Stowarzyszenie Jana Testowego",
    "Testowa Fundacja Anna Testowa",
    "Gminna Spółdzielnia Jana Testowego",
    "Miejski Zespół Szkół im. Jana Testowego",
    "Miejski Zespół Szkół im. ks. Jana Pola",
    "Miejski Zespół Szkół im. Konstytucji 3 Maja Testowo",
    "Miejski Zespół Szkół św. Cyryla Testowego",
    "Gmina Kazimierz Dolny",
    "Politechnika Warszawska",
    "Sąd Rejonowy w Testowie",
    "Prokuratura Okręgowa w Testowie",
    "Komenda Powiatowa Policji w Testowie",
    "Nadleśnictwo Testów",
    "Państwowe Gospodarstwo Wodne Testy",
    "Generalna Dyrekcja Testów",
    "Zakład Ubezpieczeń Społecznych",
    "Samodzielny Publiczny Zakład Opieki Zdrowotnej w Testowie",
    "SPZOZ w Testowie",
    "Miejski Ośrodek Pomocy w Testowie",
    "Szpital Powiatowy w Testowie",
    "Test GmbH",
    "Test GmbH & Co. KG",
    "Test Ltd.",
    "Test Limited",
    "Test LLC",
    "Test Inc.",
    "Test PLC",
    "Test B.V.",
    "Test BV",
    "Test N.V.",
    "Test S.r.l.",
    "Test S.p.A.",
    "Test s.r.o.",
    "Test SARL",
    "Test Oy",
    "Test ApS",
    "Test UAB",
    "Test Kft.",
    "Test d.o.o.",
    "Test OÜ",
]
ABROAD_ONLY = ["Test AG", "Test AB", "Test AS", "Test a.s.", "Test SE", "Test KG", "Test SAS",
               "Test Sa", "Test SIA"]  # fmt: skip
# A person is named: first name and surname in either order, inflected, foreign or as an initial.
PERSONS = [
    PERSON,
    "Anna Testowa",
    "Testowa Anna",
    "ANNA TESTOWA",
    "Jan i Anna Testowi",
    "Anna Maria",
    "Testowska Usługi Budowlane Anna",
    "Zakład Jana Testowego",
    "Zakład Marka Testowego",
    "Firma Anny Testowej",
    "Usługi z Janem Testowym",
    "Sklep Jerzego Testowego",
    "Oleksandr Testowy",
    "Usługi J. Testowy",
    # A rarer registered first name, told by the ending of the surname beside it.
    "Dobrogost Testowski",
    "Testowska Dobrogost",
    "Szkoła im. Jana Testowego Anna Testowa",
    "Gmina Jan Testowy",
    "Uniwersytet Malucha Anna Testowa",
    "Ministerstwo Dobrej Kawy Jan Testowy",
    "Zespół Szkół Anna Testowa",
    "Firma Handlowa Spółdzielnia Jan Testowy",
    "PHU Spółdzielnia Jan Testowy",
    "Usługi Stowarzyszenie Jan Testowy",
    "Testak Fundacja Jan",
    "PHU Fundacja Testak J.",
    "Testowa sp. z o.o. Anna Testowa",
    "Anna Testowa, Testowa sp. z o.o.",
    "Anna Testowa; Testowa S.A.",
    "Anna Testowa\nTestowa S.A.",
    "Anna Testowa / Testowa S.A.",
    "1. Anna Testowa 2. Testowa sp. z o.o.",
    "Anna Testowa oraz Testowa sp. z o.o.",
    "Fundacja Testowa, Anna Testowa",
    "Testowa s.c. Anna Testowa",
    "Wspólnicy spółki cywilnej Anna Testowa Test Ltd",
    "Anna Testowa tel. 000 000 000",
    # Joined words, a surname far from the first name, trailing or double initials.
    "Usługi Budowlane-Jan Testowy",
    "Jan Testak-Transport",
    "PHU-Anna Testak",
    "Testex-Jan Testak",
    "Testak Usługi Budowlane Jan",
    "Jan Usługi Transportowe Testak",
    "Góra Usługi Transportowe Jan",
    "Jan Góra",
    "Testak J.",
    "Usługi Testak J.",
    "Testak A., Wzorek B. s.c.",
    "J.K. Testak",
    "J Testak",
    "Jan T.",
    "Natan Testak",
    # Another alphabet, whole or as one look-alike letter.
    "\u0406\u0432\u0430\u043d \u0422\u0435\u0441\u0442\u0435\u043d\u043a\u043e",
    "\u0410nna Testak",
    # Partners and a form do not make one partnership of two parties.
    "Anna Testak Usługi, Testowa Usługi sp.j.",
    "Testowa sp.j., Anna Testak",
    "Testowa sp.j. Usługi Anna Testak",
    "Anna Testak, Testowa sp. z o.o. sp.k.",
    # The words around the name say so, whatever the name is.
    "Osoba Testowa prowadząca firmę Testowa S.A.",
    "Osoba Testowa działalność gospodarcza Test Ltd",
    "Osoba Testowa działająca jako Test Ltd",
    "Osoba Testowa pod firmą Testowa sp. z o.o.",
    "Przedszkole prowadzone przez Osoba Testowa",
    "Pani Osoba Testowa Test Ltd",
    "Właściciel Osoba Testowa Test Ltd",
    "Testowa S.A. w spadku",
    "Osoba Testowa JDG Test Ltd",
    "Osoba Testowa CEIDG Test Ltd",
    "Osoba Testowa jednoosobowa firma Test Ltd",
    "Osoba Testowa osoba fizyczna Test Ltd",
    # Unusable or too long to be a name.
    f"Testowa sp. z o.o. {PESEL}",
    f"Testowa S.A. {PESEL[:6]} {PESEL[6:]}",
    "Testowa\u200b s.c. sp. z o.o.",
    "Testowa\x00 S.A.",
    "T" * 400 + " S.A.",
    "Testowa " * 20,
    "ul. Testowa 1",
]
# No person is named, but nothing shows a legal entity either.
UNPROVEN = [
    TRADE,
    "Uniwersytet Malucha",
    "Ministerstwo Dobrej Kawy",
    "Politechnika Smaku",
    "Urząd Dobrej Zabawy",
    "Regionalny Ośrodek Dobrej Zabawy",
    "Salon Fryzjerski Anna",
    "Jan-Pol",
    "Auto-Naprawa Testowski",
    # No first name and no initial: a surname ending alone names nobody.
    "Testownia Przykładowska",
    "Testowski Przykładowski",
    "Zdzich Testowski",
    "Dobrogost Testowy",
    "P.H.U. Testex",
    "Szkoła Językowa im. Jana Testowego",
    "Testowa s.c.",
    "Testowa S. C.",
    "Testowa SC",
    "Testowa s c",
    "Testowa spółka cywilna",
    "Konsorcjum Testowa sp. z o.o.",
    "Test consortium Ltd",
    "Lider: Testowa sp. z o.o.",
    "Testowa sp. z o.o. i Przykładowa S.A.",
    "Testowa sp. z o.o., Przykładowa S.A.",
    "Testowa | Przykładowa S.A.",
    "Testowa wraz z Przykładowa sp. z o.o.",
    "Miejski Zakład Pogrzebowy Testowy",
    "Regionalny Zakład Kominiarski Testak",
    "Miasto Kwiatów Testowych",
    "Fundacja",
    "sp. z o.o.",
    "Testowasa",
    "Testowa w Testowie",
]


def standing(name, known=(), buyer=False, **extra):
    return judge({"name": name} | extra, known, buyer)[0]


@pytest.mark.parametrize("name", KEPT)
def test_legal_entity_is_kept(name):
    assert judge({"name": name}) == (Standing.ENTITY, name)


@pytest.mark.parametrize("name", ABROAD_ONLY)
def test_ambiguous_form_needs_a_foreign_country(name):
    assert standing(name, country="DEU") is Standing.ENTITY
    for country in (None, "PL", "POL", "Polska"):
        assert standing(name, country=country) is Standing.UNPROVEN


@pytest.mark.parametrize("name", PERSONS)
def test_a_person_is_masked_as_any_party(name):
    for buyer in (False, True):
        assert judge({"name": name}, (), buyer) == (Standing.PERSON, "")


@pytest.mark.parametrize("name", UNPROVEN)
def test_a_name_without_a_person_is_shown_but_proves_nothing(name):
    assert judge({"name": name}) == (Standing.UNPROVEN, name)


@pytest.mark.parametrize(
    "name",
    [
        *("Anna Testowska sp. z o.o.", "Usługi Jan Testowy S.A."),
        # A partnership bears the names of its partners.
        "Testex A. Testak, B. Wzorek spółka jawna",
        "Jan Testak, Anna Wzorek sp.j.",
        "Testex sp.j. Jan Testak, Anna Wzorek",
        "Testex spółka jawna A. Testak i wspólnicy",
    ],
)
def test_a_company_keeps_a_name_that_holds_a_person(name):
    assert judge({"name": name}) == (Standing.ENTITY, name)


@pytest.mark.parametrize("party", [None, 5, "Testowa S.A.", [], {}, {"name": 5}, {"name": " "}])
def test_party_without_a_name_is_nothing_to_store(party):
    assert judge(party) is None


@pytest.mark.parametrize(
    "extra",
    [
        *({"nip": PESEL}, {"other": [{"x": PESEL}]}, {"pesel": "x"}, {"regon": int(PESEL)}),
        {"natural_person": True},
    ],
)
def test_party_with_a_pesel_or_the_flag_of_a_person_is_masked(extra):
    assert judge({"name": COMPANY} | extra, {NIP}) == (Standing.PERSON, "")


@pytest.mark.parametrize("number", [{"nip": NIP}, {"nip": "PL 000-000-00-17"}, {"regon": REGON}])
def test_number_of_a_stored_company_replaces_only_the_legal_form(number):
    known = {NIP, REGON}
    assert standing(TRADE, known, **number) is Standing.ENTITY
    assert standing(TRADE, **number) is Standing.UNPROVEN
    assert standing("Testowa s.c.", known, **number) is Standing.UNPROVEN
    assert standing("Zakład Jana Testowego", known, **number) is Standing.PERSON


@pytest.mark.parametrize(
    "tail",
    [
        *(", Testowa 5", ", Testowa 5, 00-000 Testów", " Testowa 5/3", " Testowa 5 00-000 Testów"),
        *(" ul Testowa 5", " pl. Testowy 3", " adres: Testowa 5"),
    ],
)
def test_an_unproven_party_loses_an_address_in_any_spelling(tail):
    assert judge({"name": "Testex" + tail}) == (Standing.UNPROVEN, "Testex")
    assert judge({"name": "Szkolenia 24"}) == (Standing.UNPROVEN, "Szkolenia 24")


def test_eleven_digits_without_a_birth_date_are_no_pesel():
    # The checksum of a PESEL alone fits one in ten foreign tax numbers.
    number = "4413141" + "1353"
    assert not has_pesel(number) and has_pesel(PESEL)
    assert standing("Test GmbH", identifiers=[number]) is Standing.ENTITY


def test_identifiers_need_a_valid_checksum():
    assert (normalise_nip("NIP: " + NIP), normalise_regon(REGON)) == (NIP, REGON)
    padded = NIP + " " * 40 + "-"
    for value in (None, 17, "0000000018", "990000003", "abcdefghij", "²" * 10, padded):
        assert normalise_nip(value) is None
        assert normalise_regon(value) is None


def party(name=COMPANY, **extra):
    return {"name": name, "nip": NIP, "locality": "Testów", "voivodeship": "ŚLĄSKIE"} | extra


def lot(winner):
    return {
        "contract_notice_number": NUMBER,
        "notice_number": RESULT_NUMBER,
        "lot_number": 1,
        "cpv": "45000000-7",
        "outcome": "awarded",
        "offers": "3",
        "value": "123.45",
        "currency": "PLN",
        "published_on": "2026-12-01T10:00:00Z",
        "buyer": party("Gmina Testowo"),
        "winner": winner,
    }


INPUTS = {
    privacy.krs_company: party(krs="0009000000"),
    privacy.eu_funds_project: {"contract_number": "FE.01-00/26", "beneficiary": party()},
    privacy.bzp_notice: {
        "notice_number": NUMBER,
        "notice_type": "ContractNotice",
        "published_on": "2026-12-01",
        "buyer": party(),
    },
    privacy.bzp_deadline_change: {
        "changed_notice_number": NUMBER,
        "published_at": "2026-12-01T09:00:00.5",
        "offer_deadline_at": "2026-12-22T10:00:00",
    },
    privacy.bzp_award: lot(party()),
    privacy.bzp_lot_outcome: lot(party()),
    privacy.ted_award: lot(party()) | {"publication_number": "1-2026"},
}


def test_award_keeps_normalised_allowlisted_values():
    record = privacy.bzp_award(lot(party(street="ul. Testowa 1", email="x@example.com")))
    assert record.fields["winner_name"] == COMPANY
    assert record.fields["winner_voivodeship"] == "śląskie"
    assert record.fields["value"] == Decimal("123.45")
    assert record.fields["published_on"] == date(2026, 12, 1)
    assert set(record.fields) == ALLOWED[Source.BZP, "award"]


@pytest.mark.parametrize(
    "title",
    [
        "Remont dachu szkoły podstawowej w Testowie",
        "Przebudowa szkoły im. Jana Testowego",
        # Dates, case numbers, CPV codes and amounts are no phone numbers.
        "Dostawa energii 01.01.2027-31.12.2027",
        "Dostawa energii w latach 2027-2028, ZP.271.12.2026",
        "Usługi sprzątania 90910000-9, etap 2",
    ],
)
def test_a_title_without_a_person_or_contact_data_is_kept(title):
    record = privacy.bzp_notice(INPUTS[privacy.bzp_notice] | {"title": title})
    assert record.fields["title"] == title


@pytest.mark.parametrize(
    "title",
    [
        "Remont dachu: Anna Testowa",
        "Usługi opieki dla Anny Testowej",
        "Remont dachu, osoba" + "@" + "example.com",
        "Remont dachu, 000 111 222",
        "Remont dachu, 000111222",
        "Remont dachu, (00) 111 22 33",
        "Remont dachu, 000-11-22-33",
        "Remont dachu, +48 000\u00a0111\u2013222",
        "Remont dachu, tel. 111 22 33",
        f"Remont dachu {PESEL}",
        "Remont dachu " * 30,
        "Remont\x00dachu",
        " ",
        7,
        None,
    ],
)
def test_a_title_that_may_name_a_person_or_holds_contact_data_is_not_stored(title):
    record = privacy.bzp_notice(INPUTS[privacy.bzp_notice] | {"title": title})
    assert record.fields["title"] is None


@pytest.mark.parametrize(
    "value", ["2026-12-22", "2026-12-22T10:00:00Z", "2026-02-30T10:00:00", PERSON, 7, None]
)
def test_a_moved_deadline_needs_a_day_and_time_without_an_offset(value):
    parsed = INPUTS[privacy.bzp_deadline_change] | {"offer_deadline_at": value}
    assert privacy.bzp_deadline_change(parsed) == Drop(Source.BZP, Reason.MALFORMED)


@pytest.mark.parametrize("build", [privacy.bzp_award, privacy.bzp_notice])
@pytest.mark.parametrize(("given", "kept"), [(True, True), (False, False), (PERSON, None)])
def test_the_framework_mark_of_bzp_is_a_flag_and_nothing_else(build, given, kept):
    assert build(INPUTS[build] | {"framework": given}).fields["framework"] is kept
    assert build(INPUTS[build]).fields["framework"] is None


@pytest.mark.parametrize(
    ("given", "kept"),
    [
        (("8098537.77", "PLN"), (Decimal("8098537.77"), "PLN")),
        ((PERSON, PERSON), (None, None)),
        ((None, None), (None, None)),
    ],
)
def test_the_offer_price_of_bzp_is_an_amount_with_its_currency_and_nothing_else(given, kept):
    stated = dict(zip(("offer_price", "offer_currency"), given, strict=True))
    fields = privacy.bzp_award(lot(party()) | stated).fields
    assert (fields["offer_price"], fields["offer_currency"]) == kept


@pytest.mark.parametrize("role", ["buyer", "winner", "beneficiary"])
@pytest.mark.parametrize("name", [PERSON, TRADE])
def test_award_keeps_all_but_the_personal_data_of_its_party(role, name):
    builds = [privacy.bzp_award, privacy.ted_award]
    for build in builds if role != "beneficiary" else [privacy.eu_funds_project]:
        planted = party(name, regon=REGON, country="POL", street="ul. Testowa 1")
        whole = build(INPUTS[build] | {role: party(country="POL")}).fields
        fields = build(INPUTS[build] | {role: planted}).fields
        shown = name == TRADE
        assert {key: value for key, value in fields.items() if key.startswith(role)} == {
            f"{role}_name": TRADE if shown else MASKED,
            f"{role}_country": "POL" if shown else None,
            **{f"{role}_{key}": None for key in ("nip", "regon", "locality", "voivodeship")},
        }
        assert all(fields[key] == whole[key] for key in fields if not key.startswith(role))


def test_every_record_kind_passes_and_never_stores_a_person():
    for build, parsed in INPUTS.items():
        assert isinstance(build(parsed), Record), build.__name__
        planted = {key: party(PERSON, nip=NIP) for key in ("buyer", "winner", "beneficiary")}
        result = build(parsed | planted | {"name": PERSON})
        if build is privacy.krs_company:
            assert result == Drop(Source.KRS, Reason.NO_LEGAL_FORM)
            continue
        assert "Anna" not in str(dict(result.fields)) and NIP not in str(dict(result.fields))


def test_award_without_a_party_name_is_dropped():
    for role in ("buyer", "winner"):
        result = privacy.bzp_award(INPUTS[privacy.bzp_award] | {role: party(None)})
        assert result == Drop(Source.BZP, Reason.MALFORMED)


def test_lot_outcome_does_not_depend_on_who_won():
    company = privacy.bzp_lot_outcome(lot(party()))
    trader = party(f"{PERSON} {PESEL}", nip="0000000000", locality="Osobowo")
    person = privacy.bzp_lot_outcome(lot(trader))
    assert dict(person.fields) == dict(company.fields)
    assert set(person.fields) == ALLOWED[Source.BZP, "lot_outcome"]
    planted = " ".join(map(str, person.fields.values()))
    for value in (PERSON, PESEL, "Osobowo", RESULT_NUMBER, "123.45", "Testowo"):
        assert value not in planted


@pytest.mark.parametrize(
    ("outcome", "text", "basis"),
    [
        ("cancelled", "Art. 255 pkt 1 ustawy, bo Osoba Testowa", "art. 255 pkt 1"),
        ("cancelled", "na podstawie art. 255 ust. 1 pkt. 3", "art. 255 pkt 3"),
        ("cancelled", "art 256", "art. 256"),
        ("cancelled", "Osoba Testowa zrezygnowała", None),
        ("awarded", "art. 255 pkt 1", None),
    ],
)
def test_cancellation_reason_keeps_only_the_citation(outcome, text, basis):
    parsed = lot(None) | {"outcome": outcome, "cancellation_basis": text}
    assert privacy.bzp_lot_outcome(parsed).fields["cancellation_basis"] == basis


def test_result_notice_is_not_stored_as_a_notice():
    parsed = INPUTS[privacy.bzp_notice] | {"notice_type": "TenderResultNotice"}
    assert privacy.bzp_notice(parsed) == Drop(Source.BZP, Reason.MALFORMED)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("locality", "ul. Testowa 1"),
        ("locality", "Testów, Testowa"),
        ("locality", "Aleja Testowa"),
        ("voivodeship", "Osoba Testowa"),
        ("nip", PERSON),
        ("locality", "Testów " * 9),
        ("locality", None),
    ],
)
def test_field_of_the_wrong_shape_is_blanked(field, value):
    record = privacy.krs_company(INPUTS[privacy.krs_company] | {field: value})
    assert record.fields[field] is None


def test_country_of_the_wrong_shape_is_blanked():
    record = privacy.bzp_award(lot(party()) | {"winner": party() | {"country": PERSON}})
    assert record.fields["winner_country"] is None


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("programme", PERSON),
        ("fund", PERSON),
        ("contract_number", PERSON),
        ("value", "-1"),
        ("value", "NaN"),
        ("value", True),
        ("value", PERSON),
        ("started_on", "2026-13-40"),
        ("ended_on", PERSON),
        ("ended_on", "2026-12-01 Osoba"[:10] + "x"),
        ("programme", "Program " + "x" * 150),
        ("programme", f"Program {PESEL}"),
        ("programme", "Program x@example.com"),
        ("contract_number", f"FE.{PESEL}"),
    ],
)
def test_project_field_of_the_wrong_shape_never_passes(field, value):
    result = privacy.eu_funds_project(INPUTS[privacy.eu_funds_project] | {field: value})
    if field == "contract_number":
        assert result == Drop(Source.EU_FUNDS, Reason.MALFORMED)
    else:
        assert result.fields[field] is None


def _hostile(rng, depth=0):
    leaves = [None, True, -1, 10**30, float("nan"), "", PERSON, PESEL, NUMBER, COMPANY, "\x00",
              "a" * 10_000, "2026-12-01", "1", "cancelled", b"x", object()]  # fmt: skip
    keys = [*sorted(set().union(*ALLOWED.values())), *PARTY_FIELDS]
    keys += ["buyer", "winner", "beneficiary", "title", "street", "contact", "persons"]
    if depth < 2 and rng.random() < 0.3:
        return {rng.choice(keys): _hostile(rng, depth + 1) for _ in range(8)}
    return rng.choice(leaves)


def test_no_output_holds_a_key_outside_the_allowlist():
    rng = random.Random(0)
    records = 0
    for _ in range(300):
        for build, parsed in INPUTS.items():
            noise = {key: _hostile(rng) for key in rng.sample(sorted(ALLOWED[Source.BZP, "award"]
                     | {"title", "email", "buyer", "winner", "beneficiary"}), 2)}  # fmt: skip
            result = build(parsed | noise if rng.random() < 0.9 else _hostile(rng))
            assert result != Drop(result.source, Reason.FILTER_ERROR)
            if isinstance(result, Record):
                records += 1
                assert set(result.fields) == ALLOWED[result.source, result.kind]
                assert "email" not in result.fields
                # Only a contract notice has a title, and none that names a person.
                assert result.fields.get("title") in (None, NUMBER, COMPANY, "1", "cancelled",
                                                      "2026-12-01")  # fmt: skip
    assert records > 100


def test_records_cannot_be_forged_or_changed_and_show_no_values():
    record = privacy.krs_company(INPUTS[privacy.krs_company])
    with pytest.raises(TypeError):
        Record(object(), Source.KRS, "company", {})
    with pytest.raises(TypeError):
        type("Forged", (Record,), {})
    with pytest.raises(TypeError):
        record.fields["name"] = PERSON
    assert repr(record) == "Record(krs, company)"
    with pytest.raises(ValueError):
        seal(Source.KRS, "company", {"title": "x"})


def test_a_drop_leaves_only_a_counter():
    counter = DropCounter()
    day = date(2026, 12, 1)
    for _ in range(2):
        counter.add(privacy.bzp_award(lot(None)), day)
    assert dict(counter.counts) == {(Source.BZP, day, Reason.MALFORMED): 2}


# Review round: each row fails without the rule it names.
P1, P2 = PESEL[:6], PESEL[6:]


@pytest.mark.parametrize("gap", ["\u00a0", "  ", "\u2013", "\u2212"])
def test_pesel_is_found_behind_unusual_separators(gap):
    assert standing(f"Testowa {P1}{gap}{P2} sp. z o.o.") is Standing.PERSON


@pytest.mark.parametrize(
    "tail",
    [
        *(" biuro@", " www.example.com", " tel 1", " fax: 1", " kom. 1", " (tel. 000)"),
        *(" ul. Testowa 1", ", al. Testowa 1", " os. Testowe 1", " ulica Testowa", " PESEL"),
        *(" 00-000 Testów", " 000 000 000", ", NIP: 000-000-00-17", " +00" + " 000" * 2 + " 001"),
        " reprezentowana przez Osoba Testowa",
    ],
)
def test_contact_data_and_what_follows_it_is_cut_off(tail):
    assert judge({"name": "Fundacja Testowa" + tail}) == (Standing.ENTITY, "Fundacja Testowa")
    assert judge({"name": TRADE + tail}) == (Standing.UNPROVEN, TRADE)


@pytest.mark.parametrize(
    "name",
    [
        "Testowa S.A. w Testowie",
        "Testowa sp. z o.o. we Wrocławiu",
        "Testowa S.A. z siedzibą w Testowie Dolnym",
        "Miejski Zakład Komunikacji w Testowie",
        "Miejski Zakład Gospodarki Testowej",
        "Gminny Zakład Wodociągów w Testowie",
        "Gminny Zakład Usług Komunalnych w Testowie",
        "Powiatowy Zakład Opieki Zdrowotnej",
        "Gminny Zakład Komunalny w Testowie",
    ],
)
def test_seat_suffix_institute_and_public_service_are_kept(name):
    assert standing(name) is Standing.ENTITY


def _cases(template, words):
    return [template.format(word) for word in words.split(",")]


BUYERS = [
    "Szpital w Testowie",
    *_cases(
        "Zespół {} w Testowie",
        "Szkół,Szkolno-Przedszkolny,Opieki Zdrowotnej,Placówek,Żłobków,Przedszkoli,Składnic",
    ),
    *_cases(
        "Zarząd {} w Testowie",
        "Dróg,Budynków,Zasobu,Zieleni,Infrastruktury,Transportu,Nieruchomości,Inwestycji",
    ),
    *_cases(
        "Zakład {} w Testowie",
        "Karny,Gospodarowania,Gospodarki,Wodociągów,Usług Komunalnych,Opieki",
    ),
    *_cases("Dom {} w Testowie", "Pomocy,Kultury,Dziecka"),
    *_cases(
        "Ośrodek {} w Testowie",
        "Pomocy,Kultury,Sportu,Szkolenia,Szkolno-Wychowawczy,Wsparcia,Rehabilitacji,Doradztwa",
    ),
    *_cases(
        "Centrum {} w Testowie",
        "Usług,Kultury,Opiekuńczo-Mieszkalne,Kształcenia,Sportu,Rekreacji,Zdrowia,Onkologii,"
        "Pomocy,Badań",
    ),
    *_cases("Szkoła {} w Testowie", "Podstawowa,Główna,Wyższa,Policji"),
    *_cases("Przedszkole {} w Testowie", "nr 1,Miejskie,Publiczne,Samorządowe"),
    "Akademia Testowa",
    "Szkoła Podstawowa nr 1 w Testowie",
    "Izba Administracji Skarbowej",
    *_cases("Agencja {} Testowa", "Mienia,Restrukturyzacji,Rozwoju"),
    *_cases("Kancelaria {}", "Sejmu,Senatu,Prezesa,Prezydenta"),
    *_cases(
        "{} w Testowie", "Filharmonia,Muzeum,Teatr,Biblioteka,Opera,Instytut,Inspektorat,Oddział"
    ),
    *_cases("Stacja {} w Testowie", "Sanitarno-Epidemiologiczna,Pogotowia Ratunkowego"),
    *_cases("{} w Testowie", "Żłobek,Żłobki,Bursa"),
    "Miasto Testów Nad Testem",
    "1 Akademia Testowa",
    "Samodzielna Miejska Akademia Testowa",
    *_cases(
        "{} Akademia Testowa",
        "Publiczna,Miejska,Gminna,Miejsko-Gminna,Powiatowa,Wojewódzka,Państwowa,Narodowa,"
        "Krajowa,Regionalna,Centralna,Specjalistyczna,Uniwersytecka,Kliniczna,Wojskowa,"
        "Samorządowa,Specjalna,Integracyjna,Młodzieżowa,Komunalna,Akademicka,Dolnośląska,"
        "Kujawsko-Pomorska,Lubelska,Lubuska,Łódzka,Małopolska,Mazowiecka,Opolska,Podkarpacka,"
        "Podlaska,Pomorska,Śląska,Świętokrzyska,Warmińsko-Mazurska,Wielkopolska,"
        "Zachodniopomorska",
    ),
    *_cases("{} Teatr Testowy", "Miejski,Miejskie,Publiczny,Publiczne"),
    "Instytut Testowy PAN",
]


@pytest.mark.parametrize("name", BUYERS)
def test_public_buyer_is_kept_as_a_buyer_only(name):
    assert standing(name, buyer=True) is Standing.ENTITY


@pytest.mark.parametrize(
    "name", ["Szpital w Testowie", "Akademia Testowa", "Centrum Usług Testowych"]
)
def test_wide_buyer_rules_do_not_cover_a_winner(name):
    assert standing(name) is Standing.UNPROVEN


def test_buyer_rules_apply_to_the_buyer_role_in_a_record():
    school = party("Akademia Testowa")
    assert privacy.bzp_award(lot(party()) | {"buyer": school}).fields["buyer_nip"] == NIP
    assert privacy.bzp_award(lot(school)).fields["winner_nip"] is None


def test_the_public_class_of_the_source_proves_a_buyer_that_names_no_person():
    public = {"buyer": True, "public_body": True}
    for name in ("Testowe Liceum", "Biuro im. Jana Testowego", "Centrum Jana Testowego"):
        assert standing(name, **public) is Standing.ENTITY
        assert standing(name, buyer=True, public_body=False) is not Standing.ENTITY
    for name in ("Anna Testowa", "Centrum Testowe Anna Testowa", "Dobrogost Testowski"):
        assert standing(name, **public) is Standing.PERSON
    # The class is a statement about buyers.
    assert standing("Testowe Liceum", public_body=True) is Standing.UNPROVEN


def test_a_name_kept_by_a_known_number_has_its_numbers():
    record = privacy.bzp_award(lot(party()) | {"winner": party(TRADE)}, {NIP})
    assert (record.fields["winner_name"], record.fields["winner_nip"]) == (TRADE, NIP)


@pytest.mark.parametrize(
    ("name", "reason"),
    [
        (PERSON, Reason.NO_LEGAL_FORM),
        (TRADE, Reason.NO_LEGAL_FORM),
        (f"Testowa S.A. {PESEL}", Reason.PESEL),
        ("Testowa S.A. www.example.com", Reason.MIXED),
        (None, Reason.MALFORMED),
    ],
)
def test_register_record_without_a_proven_entity_is_dropped(name, reason):
    record = INPUTS[privacy.krs_company] | {"name": name}
    assert privacy.krs_company(record) == Drop(Source.KRS, reason)


@pytest.mark.parametrize(
    "street",
    [
        "ul Testowa",
        "Testów al Testowa",
        "os Testowe",
        "pl Testowy",
        "plac Testowy",
        "ulica Testowa",
        "osiedle Testowe",
    ],
)
def test_street_without_a_dot_is_not_a_locality(street):
    record = privacy.krs_company(INPUTS[privacy.krs_company] | {"locality": street})
    assert record.fields["locality"] is None


@pytest.mark.parametrize(
    ("contract", "own"),
    [
        (RESULT_NUMBER, RESULT_NUMBER),
        (RESULT_NUMBER, RESULT_NUMBER + "/01"),
        (RESULT_NUMBER + "/01", RESULT_NUMBER),
    ],
)
def test_lot_outcome_refuses_the_result_number_as_the_contract_number(contract, own):
    parsed = lot(None) | {"contract_notice_number": contract, "notice_number": own}
    assert privacy.bzp_lot_outcome(parsed) == Drop(Source.BZP, Reason.MALFORMED)


@pytest.mark.parametrize(
    "name", ["Testak Usługi Transportowe Jan", "PHU-Jan Testowy", "Testak J.", "J.K. Testowy"]
)
def test_a_known_number_does_not_show_a_person(name):
    assert judge({"name": name, "nip": "0000000017"}, {"0000000017"}) == (Standing.PERSON, "")


def test_every_given_number_must_be_known():
    party = {"name": "Testex", "nip": "0000000017", "regon": "990000000"}
    for known, standing in (
        ({"0000000017"}, Standing.UNPROVEN),
        ({"990000000"}, Standing.UNPROVEN),
        ({"0000000017", "990000000"}, Standing.ENTITY),
    ):
        assert judge(party, known) == (standing, "Testex")


def test_unexpected_filter_exception_becomes_filter_error_without_leaking(monkeypatch):
    def boom(_value):
        raise RuntimeError("Osoba Testowa")

    monkeypatch.setattr("public_spend.privacy.values.bzp_notice_number", boom)
    result = privacy.bzp_award(lot(party()))
    assert result == Drop(Source.BZP, Reason.FILTER_ERROR)
