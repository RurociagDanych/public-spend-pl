import pytest

from public_spend.privacy.party import Standing, judge
from public_spend.privacy.trade_words import ORDINARY_WORDS
from public_spend.privacy.values import title

PLACES = [
    "Przebudowa drogi w m. Testowo",
    "Przebudowa drogi we m. Testowo",
    "Budowa sieci na terenie m. Testowo",
    "Przebudowa drogi od m. Testowo do m. Próbna",
    "Przebudowa drogi z m. Testowo przez m. Próbna",
    "Budowa mostu na granicy m. Testowo",
    "Budowa mostu w granicach m.Testowo",
    "Scalenie gruntów w obrębie m. Testowo",
    "Plan ogólny dla m. Testowo",
    "Budowa studni k. m. Testowo",
    "Budowa sieci, gm. Testowo, m. Próbna",
    # A capital "M." only where no person can stand.
    "PRZEBUDOWA DROGI W M. TESTOWO",
    "BUDOWA SIECI NA TERENIE M. TESTOWO",
]
INITIALS = [
    "Remont ul. M. Testowej",
    "Remont ul. m. Testowej",
    "Remont dachu, M. Testowy",
    "Wykład prof. M. Testowy",
    "Opieka dla M. Testowej",
    "Dowóz przez M. Testowego",
    "USŁUGI DLA M. TESTOWEJ",
    "DOWÓZ OD M. TESTOWEJ",
    "PRZEBUDOWA DROGI W M. J. TESTOWY",
    "Budowa studni K. M. Testowy",
    "Budowa sieci, gm. Testowo, M. Testowy",
    # Other initials after the same words, and a word that only ends like one of them.
    "Przebudowa drogi w j. Testowo",
    "Remont nad m. Testowo",
    # A place and a person in one title.
    "Przebudowa drogi w m. Testowo, Jan Testowy",
    "Przebudowa drogi w m. Testowo, M. Testowy",
    "Przebudowa drogi w m. Testowo, J. Testowy",
    "Przebudowa drogi w m. Jana Testowego",
    "Przebudowa drogi od m. M. Testowy",
]
YEARS = [
    "Utrzymanie dróg w 2027 r. Testowo",
    "Utrzymanie dróg w 2027r. Testowo",
    "Utrzymanie dróg do 31.12.2027 r. Testowo",
    "Utrzymanie dróg 2026/2027 r. w m. Testowo",
]
NO_YEARS = [
    "Utrzymanie dróg, r. Testowy",
    "Utrzymanie dróg 27 r. Testowy",
    "Utrzymanie dróg 12027 r. Testowy",
    "Utrzymanie dróg w 2027, r. Testowy",
    "Utrzymanie dróg 2027 R. Testowy",
    "Utrzymanie dróg w 2027 r. J. Testowy",
    "Utrzymanie dróg w 2027 r. Anna Testowa",
]
CASE_NUMBERS = [
    "Dostawa leków WT-DE-zp.25.612.2026",
    "Dostawa leków, WTzT.DEZ.26.081.2026",
    "WT.DEZ.26.081.2039.AB Dostawa leków",
    "Dostawa leków (zp.25.612.2026).",
    # An office that only ends like a word for a phone.
    "Dostawa leków GKOM.25.612.2026",
]
PHONES = [
    "Dostawa leków 00.111.22.33",
    "Dostawa leków 000.111.222",
    "Dostawa leków tel. 00.111.2026",
    "Dostawa leków tel.00.111.2026",
    "Dostawa leków TEL.00.111.2026",
    "Dostawa leków fax.00.111.2026",
    # No letter with a dot directly before the digits, no year at the end, or more digits after it.
    "Dostawa leków 00.111.2026",
    "Dostawa leków zp. 00.111.2026",
    "Dostawa leków zp 00.111.2026",
    "Dostawa leków zp.00.111.2019",
    "Dostawa leków zp.00.111.2040",
    "Dostawa leków zp.00.111.20.26",
    "Dostawa leków zp.000.111.222.2026",
    "Dostawa leków zp.00.111.3344.2026",
    # Other words before a phone number.
    "Dostawa leków, kontakt nr.00.111.2026",
    "Dostawa leków tel.nr.00.111.2026",
    "Dostawa leków tel.kom.00.111.2026",
    "Dostawa leków p.00.111.2026",
    "Dostawa leków t.00.111.2026",
    "Dostawa leków wew.00.111.2026",
    "Dostawa leków zp.00 111 20 26",
    # A case number and a phone number in one title.
    "Dostawa leków zp.25.612.2026, 000 111 222",
    "Dostawa leków zp.25.612.2026 tel. 00.111.22.33",
    "Dostawa leków zp.25.612.2026-000-111-222",
]


@pytest.mark.parametrize("value", PLACES + YEARS + CASE_NUMBERS)
def test_a_place_a_year_and_a_case_number_do_not_hide_a_title(value):
    assert title(value) == value


@pytest.mark.parametrize(
    "value",
    [
        "Droga w\u00a0m.\u2009Testowo",
        "Droga w obre\u0328bie m. Testowo",
        "DROGA W OBRĘBIE M. TESTOWO",
        "Droga w 2027\u00a0r. Testowo",
    ],
)
def test_other_spaces_and_letter_forms_are_read_alike(value):
    assert title(value) is not None


@pytest.mark.parametrize("value", INITIALS + NO_YEARS)
def test_an_initial_or_a_name_still_hides_a_title(value):
    assert title(value) is None


@pytest.mark.parametrize("value", PHONES)
def test_a_phone_number_still_hides_a_title(value):
    assert title(value) is None


@pytest.mark.parametrize("word", sorted(ORDINARY_WORDS))
def test_an_ordinary_word_is_a_first_name_only_when_written_like_one(word):
    for written in (word, word.upper()):
        assert title(f"Zakup, {written} testowa") == f"Zakup, {written} testowa"
        # In a title only: a party keeps the stricter reading.
        assert judge({"name": f"{written} Testowy"}) == (Standing.PERSON, "")
    assert title(f"Zakup, {word.capitalize()} Testowy") is None


@pytest.mark.parametrize(
    "value", ["Remont sali wiejskiej", "REMONT SALI WIEJSKIEJ", "SALA WIEJSKA"]
)
def test_a_hall_is_no_person(value):
    assert title(value) == value


@pytest.mark.parametrize(
    "value",
    [
        "Remont sali, Jan Testowy",
        "Remont sali Jan Testowy",
        "REMONT SALI, JAN TESTOWY",
        "REMONT SALI JAN TESTOWY",
        "Remont sali, J. Testowy",
        "Remont sali w m. Testowo, Anna Testowa",
        # The ordinary word can be the surname, or part of a double first name.
        "Remont dachu, Jan Buraka",
        "REMONT DACHU, JAN BURAKA",
        "REMONT DACHU, A. LEWA",
        "REMONT DACHU, ANNA-LADY TESTOWA",
        "TESTOWY JAN SALI",
        "SALI TESTOWY JAN",
        "sali testowy jan",
        "JAN STAN",
        "STAN I JAN TESTOWY",
    ],
)
def test_a_person_beside_an_ordinary_word_is_found(value):
    assert title(value) is None


@pytest.mark.parametrize(
    "value", ["Remont ul. Jana Testowego","Remont pl. Anny Testowej", "Skwer Jana Testowego"]
)
def test_a_street_or_square_named_after_a_person_stays_hidden(value):
    assert title(value) is None


@pytest.mark.parametrize("name", ["Usługi w m. Testowo", "Usługi 2027 r. Testowo"])
def test_a_party_keeps_the_stricter_reading_of_an_initial(name):
    assert judge({"name": name}) == (Standing.PERSON, "")
