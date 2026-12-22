import random
from datetime import date
from decimal import Decimal

import pytest

from public_spend import privacy
from public_spend.privacy import Drop, DropCounter, Reason, Record, Source
from public_spend.privacy.identifiers import normalise_nip, normalise_regon
from public_spend.privacy.party import drop_reason
from public_spend.privacy.records import ALLOWED, PARTY_FIELDS, seal

# Artificial identifiers with a valid checksum; the PESEL is assembled to pass the gates.
NIP = "0000000017"
REGON = "990000000"
PESEL = "4405140" + "1359"
NUMBER = "2026/BZP 00000001"
RESULT_NUMBER = "2026/BZP 00000002"
COMPANY = "Testowa sp. z o.o."
PERSON = "Osoba Testowa Usługi"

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
    "Powiat Testowy",
    "Województwo Testowe",
    "Skarb Państwa - Testowa Jednostka",
    "Urząd Miejski w Testowie",
    "Ministerstwo Testów",
    "Starostwo Powiatowe w Testowie",
    "Uniwersytet Testowy",
    "Politechnika Testowa",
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
DROPPED = [
    (PERSON, Reason.NO_LEGAL_FORM),
    ("Osoba Testowa", Reason.NO_LEGAL_FORM),
    ("Zespół Szkół Osoba Testowa", Reason.NO_LEGAL_FORM),
    ("Szkoła Podstawowa nr 1 Osoba Testowa", Reason.NO_LEGAL_FORM),
    ("Firma Handlowa Osoba Testowa", Reason.NO_LEGAL_FORM),
    ("Osoba Testowa Sa", Reason.NO_LEGAL_FORM),
    ("Testowa sp. z o.o. Osoba Testowa", Reason.MIXED),
    ("Osoba Testowa Fundacja", Reason.NO_LEGAL_FORM),
    ("Miasto Kwiatów Osoba Testowa", Reason.NO_LEGAL_FORM),
    ("Fundacja", Reason.NO_LEGAL_FORM),
    ("sp. z o.o.", Reason.NO_LEGAL_FORM),
    ("prosta spółka akcyjna", Reason.NO_LEGAL_FORM),
    ("Testowasa", Reason.NO_LEGAL_FORM),
    ("Testowa s.c.", Reason.CIVIL_PARTNERSHIP),
    ("Testowa S. C.", Reason.CIVIL_PARTNERSHIP),
    ("Testowa SC", Reason.CIVIL_PARTNERSHIP),
    ("Testowa spółka cywilna", Reason.CIVIL_PARTNERSHIP),
    ("Wspólnicy spółki cywilnej Testowa sp. z o.o.", Reason.CIVIL_PARTNERSHIP),
    ("Osoba Testowa prowadząca firmę Testowa S.A.", Reason.SOLE_TRADER),
    ("Osoba Testowa działalność gospodarcza Test Ltd", Reason.SOLE_TRADER),
    ("Osoba Testowa działająca jako Test Ltd", Reason.SOLE_TRADER),
    ("Osoba Testowa pod firmą Testowa sp. z o.o.", Reason.SOLE_TRADER),
    ("Pani Osoba Testowa Fundacja Test Ltd", Reason.SOLE_TRADER),
    ("Właściciel Osoba Testowa Test Ltd", Reason.SOLE_TRADER),
    ("Testowa S.A. w spadku", Reason.SOLE_TRADER),
    ("Konsorcjum Testowa sp. z o.o.", Reason.MIXED),
    ("Test consortium Ltd", Reason.MIXED),
    ("Lider: Testowa sp. z o.o.", Reason.MIXED),
    ("Osoba Testowa oraz Testowa sp. z o.o.", Reason.MIXED),
    ("Osoba Testowa, Testowa sp. z o.o.", Reason.MIXED),
    ("Osoba Testowa; Testowa S.A.", Reason.MIXED),
    ("Osoba Testowa | Testowa S.A.", Reason.MIXED),
    ("Osoba Testowa + Testowa S.A.", Reason.MIXED),
    ("Osoba Testowa / Testowa S.A.", Reason.MIXED),
    ("Osoba Testowa\nTestowa S.A.", Reason.MIXED),
    ("Testowa sp. z o.o. i Przykładowa S.A.", Reason.MIXED),
    ("Fundacja Testowa, Osoba Testowa", Reason.MIXED),
    (f"Testowa sp. z o.o. {PESEL}", Reason.PESEL),
    (f"Testowa S.A. {PESEL[:6]} {PESEL[6:]}", Reason.PESEL),
    ("", Reason.MALFORMED),
    ("   ", Reason.MALFORMED),
    ("Testowa\u200b s.c. sp. z o.o.", Reason.MALFORMED),
    ("Testowa\x00 S.A.", Reason.MALFORMED),
    ("T" * 400 + " S.A.", Reason.MALFORMED),
]


@pytest.mark.parametrize("name", KEPT)
def test_legal_entity_is_kept(name):
    assert drop_reason({"name": name}, frozenset()) is None


@pytest.mark.parametrize("name", ABROAD_ONLY)
def test_ambiguous_form_needs_a_foreign_country(name):
    assert drop_reason({"name": name, "country": "DEU"}, frozenset()) is None
    for country in (None, "PL", "POL", "Polska"):
        assert drop_reason({"name": name, "country": country}, frozenset()) is Reason.NO_LEGAL_FORM


@pytest.mark.parametrize(("name", "reason"), DROPPED)
def test_other_party_is_dropped(name, reason):
    assert drop_reason({"name": name}, frozenset()) is reason


@pytest.mark.parametrize("party", [None, 5, "Testowa S.A.", [], {}, {"name": 5}, {"name": None}])
def test_hostile_party_is_dropped(party):
    assert drop_reason(party, frozenset()) is Reason.MALFORMED


@pytest.mark.parametrize(
    "extra", [{"nip": PESEL}, {"other": [{"x": PESEL}]}, {"pesel": "x"}, {"regon": int(PESEL)}]
)
def test_party_with_a_pesel_anywhere_is_dropped(extra):
    assert drop_reason({"name": COMPANY} | extra, {NIP}) is Reason.PESEL


@pytest.mark.parametrize("number", [{"nip": NIP}, {"nip": "PL 000-000-00-17"}, {"regon": REGON}])
def test_number_of_a_stored_company_replaces_only_the_legal_form(number):
    known = {NIP, REGON}
    assert drop_reason({"name": "Testowa"} | number, known) is None
    assert drop_reason({"name": "Testowa"} | number, frozenset()) is Reason.NO_LEGAL_FORM
    assert drop_reason({"name": "Testowa s.c."} | number, known) is Reason.CIVIL_PARTNERSHIP
    assert drop_reason({"name": "Osoba Testowa, Testowa"} | number, known) is Reason.MIXED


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


@pytest.mark.parametrize("role", ["buyer", "winner"])
def test_dropped_party_drops_the_whole_award(role):
    for build in (privacy.bzp_award, privacy.ted_award):
        result = build(INPUTS[privacy.ted_award] | {role: party(PERSON)})
        assert result == Drop(result.source, Reason.NO_LEGAL_FORM)


def test_every_record_kind_passes_and_drops_its_party():
    for build, parsed in INPUTS.items():
        assert isinstance(build(parsed), Record), build.__name__
        if build is privacy.bzp_lot_outcome:
            continue
        planted = {key: party(PERSON) for key in ("buyer", "winner", "beneficiary")}
        assert isinstance(build(parsed | planted | {"name": PERSON}), Drop), build.__name__


def test_lot_outcome_does_not_depend_on_who_won():
    company = privacy.bzp_lot_outcome(lot(party()))
    trader = party(f"{PERSON} {PESEL}", nip="0000000000", locality="Osobowo")
    person = privacy.bzp_lot_outcome(lot(trader))
    assert isinstance(privacy.bzp_award(lot(trader)), Drop)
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
            if isinstance(result, Record):
                records += 1
                assert set(result.fields) == ALLOWED[result.source, result.kind]
                assert not {"title", "email"} & set(result.fields)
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
        counter.add(privacy.bzp_award(lot(party(PERSON))), day)
    assert dict(counter.counts) == {(Source.BZP, day, Reason.NO_LEGAL_FORM): 2}


# Review round: each row fails without the rule it names.
P1, P2 = PESEL[:6], PESEL[6:]


@pytest.mark.parametrize("gap", ["\u00a0", "  ", "\u2013", "\u2212"])
def test_pesel_is_found_behind_unusual_separators(gap):
    assert drop_reason({"name": f"Testowa {P1}{gap}{P2} sp. z o.o."}, ()) is Reason.PESEL


NOT_A_COMPANY = [
    "Fundacja Testowa biuro@",
    "Fundacja Testowa www.example.com",
    "Fundacja Testowa tel 1",
    "Fundacja Testowa fax 1",
    "Fundacja Testowa kom 1",
    "Fundacja Testowa ul. Testowa 1",
    "Fundacja Testowa al. Testowa 1",
    "Fundacja Testowa os. Testowe 1",
    "Testowa ulica Testowa sp. z o.o.",
    "Fundacja Testowa 00-000 Testów",
    "Fundacja Testowa PESEL",
    "Fundacja Testowa 000 000 000",
    "Gmina Testowo reprezentowana przez Osoba Testowa",
    "1. Osoba Testowa 2. Testowa sp. z o.o.",
    "1) Osoba Testowa Test Ltd",
    "Osoba Testowa wraz z Testowa sp. z o.o.",
]
PERSONS = [
    "Osoba Testowa JDG Test Ltd",
    "Osoba Testowa CEIDG Test Ltd",
    "Osoba Testowa jednoosobowa firma Test Ltd",
    "Osoba Testowa osoba fizyczna Test Ltd",
    "Pan Osoba Testowa Test Ltd",
]


@pytest.mark.parametrize("name", NOT_A_COMPANY)
def test_contact_address_and_person_text_is_dropped(name):
    for buyer in (False, True):
        assert drop_reason({"name": name}, (), buyer) is Reason.MIXED


@pytest.mark.parametrize("name", PERSONS)
def test_sole_trader_markers(name):
    assert drop_reason({"name": name}, ()) is Reason.SOLE_TRADER


def test_civil_partnership_written_without_dots():
    assert drop_reason({"name": "Osoba Testowa s c Testowa S.A."}, ()) is Reason.CIVIL_PARTNERSHIP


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
    assert drop_reason({"name": name}, ()) is None


@pytest.mark.parametrize(
    "name",
    [
        "Miejski Zakład Pogrzebowy Osoba Testowa",
        "Regionalny Zakład Kominiarski Osoba Testowa",
        "Testowa w Testowie",
    ],
)
def test_trade_workshop_is_not_a_public_body(name):
    assert drop_reason({"name": name}, ()) is Reason.NO_LEGAL_FORM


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
    assert drop_reason({"name": name}, (), True) is None


@pytest.mark.parametrize(
    "name",
    [
        "Szpital w Testowie",
        "Akademia Testowa",
        "Centrum Usług Testowych",
        "Niepubliczne Przedszkole Osoba Testowa",
        "Szkoła Językowa Osoba Testowa",
        "Centrum Medyczne Osoba Testowa",
    ],
)
def test_wide_buyer_rules_do_not_cover_these(name):
    buyer = "Osoba" not in name
    assert drop_reason({"name": name}, (), not buyer) is Reason.NO_LEGAL_FORM


def test_buyer_rules_apply_to_the_buyer_role_in_a_record():
    school = party("Akademia Testowa")
    assert privacy.bzp_award(lot(party()) | {"buyer": school}).fields["buyer_name"]
    assert privacy.bzp_award(lot(school)) == Drop(Source.BZP, Reason.NO_LEGAL_FORM)


def test_name_kept_by_number_only_is_blanked():
    for role, name in (("winner", PERSON), ("buyer", PERSON)):
        record = privacy.bzp_award(lot(party()) | {role: party(name)}, {NIP})
        assert (record.fields[f"{role}_name"], record.fields[f"{role}_nip"]) == (None, NIP)
    company = INPUTS[privacy.krs_company] | {"name": PERSON}
    assert privacy.krs_company(company, {NIP}).fields["name"] is None
    assert privacy.bzp_award(lot(party()), {NIP}).fields["winner_name"] == COMPANY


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
