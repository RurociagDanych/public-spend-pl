import pytest

from public_spend.privacy.party import Standing, judge

NIP = "0000000017"

GLUED = [
    "JanTestowy",
    "TestowyJan",
    "BudowlanaJan Testowy",
    "Testowy JanUsługi",
    "Usługi TestowaAnna",
    "UsługiJanTestowyTransport",
    "ŻwirowniaŁucja Testowa",
    "JanTESTOWY",
    "Auto-NaprawaJan Testowy",
    "DrJan Testowy",
    "Zakład JanaTestowego",
    "JanTestowy Polska",
]
# One letter doubled, left out, swapped with the next one, or too many.
MISSPELLED = [
    *("Annna Testowska", "Piiotr Testowski"),
    *("Andzej Testowski", "Tomsz Testowicz"),
    *("Ryszrad Testowski", "Piort Testowczyk"),
    *("Barabara Testowska", "Szxymon Testowski"),
]
MISSPELLED_PERSONS = [
    *MISSPELLED,
    *(" ".join(reversed(name.split())) for name in MISSPELLED),
    *map(str.upper, MISSPELLED),
    *map(str.lower, MISSPELLED),
    *(f"Usługi Budowlane {name} Transport" for name in MISSPELLED),
    "Usługi-Andzej Testowski",
    "Andzej Testowska-Testowa",
    "UsługiAndzej Testowski",
    # When unsure, a name is taken for a person's: "Karma" can be Karima.
    "Sklep Karma Testowska",
    # A company in the same text does not hide a person.
    "Lider konsorcjum: JanTestowy, Testex sp. z o.o.",
    "KONSORCJUM: Testex sp. z o.o., UsługiJan Testowy",
    "Testex sp. z o.o. (lider), Andzej Testowski",
]
NO_PERSON = [
    # Brands with inner capitals.
    *("iTestex", "eTestex", "UsługiMax", "TestoweLab", "iTestex Polska", "McKarol"),
    # A first name glued to a trade or country word has no surname.
    *("SalonAnna", "AnnaSerwis", "StudioAnna Polska", "AnnaSerwis Deutschland"),
    # Nor do the words of a consortium or of a trade make one.
    *("Lider konsorcjum KarolLab Sp. z o.o.", "SerwisKarol sp. z o.o. - Lider Konsorcjum"),
    *("KarolSerwis - Kraków Sp. z o.o. (lider)", "KarolMultimedia"),
    "Firma Inżynierska Karma Sp. z o.o.. Sp.k.",
    "Szkoła im. JanaTestowego",
    # A misspelled first name without a likely surname directly beside it.
    *("Salon Annna", "Usługi Andzej", "Andzej Transport", "Andzej Usługi Testowska"),
    "Andzej Testowy",
    # Country words are no surnames. The trade word keeps the rule for rare names out.
    *("Sklep Karma Polska", "Sklep Karma Polski", "SKLEP KARMA POLSKA"),
    "Sklep Karma Europejska",
    # Ordinary words one letter away from a first name.
    *("Karma Testowa", "Oliwa Usługi", "Sklep Karma"),
    # Too short for a guess.
    "Usługi Ewwa Testowska",
]
ENTITIES = [
    *("JanTestowy sp. z o.o.", "UsługiJan Testowy S.A.", "Andzej Testowski sp. z o.o."),
    *("Fundacja JanTestowy", "Fundacja Andzej Testowski", "Polskie Stowarzyszenie JanaTestowego"),
    "Usługi Andzej Testowski Spółdzielnia",
    "Gmina Andzej Testowski",
]


@pytest.mark.parametrize("name", GLUED + MISSPELLED_PERSONS)
def test_a_glued_or_misspelled_first_name_is_masked_as_any_party(name):
    for buyer in (False, True):
        assert judge({"name": name}, (), buyer) == (Standing.PERSON, "")


@pytest.mark.parametrize("name", NO_PERSON)
def test_a_guess_needs_a_first_name_and_a_surname(name):
    assert judge({"name": name}) == (Standing.UNPROVEN, name)


@pytest.mark.parametrize("name", ENTITIES)
def test_a_proven_entity_keeps_a_glued_or_misspelled_name(name):
    assert judge({"name": name}) == (Standing.ENTITY, name)


@pytest.mark.parametrize("name", ["UsługiJan Testowy", "Usługi Andzej Testowski"])
def test_a_known_number_or_public_class_outweighs_a_guess(name):
    assert judge({"name": name, "nip": NIP}, {NIP}) == (Standing.ENTITY, name)
    assert judge({"name": name, "public_body": True}, (), True) == (Standing.ENTITY, name)
    assert judge({"name": name, "nip": NIP}) == (Standing.PERSON, "")


def test_a_buyer_that_opens_like_an_institution_is_not_masked_by_a_guess():
    name = "Szpital Testowski Karma Sp. z o.o. z siedzibą w Testowie Wlkp."
    assert judge({"name": name}, (), True) == (Standing.UNPROVEN, name)
    assert judge({"name": name}) == (Standing.PERSON, "")


def test_a_buyer_that_opens_like_an_institution_keeps_a_glued_patron():
    name = "Szpital im. JanaTestowego"
    assert judge({"name": name}, (), True) == (Standing.ENTITY, name)
    assert judge({"name": name}) == (Standing.UNPROVEN, name)


@pytest.mark.parametrize(
    "name",
    [
        "Gmina Majdan Testowski",
        "Urząd Gminy Majdan Testowski",
        "Gminny Ośrodek Kultury Majdan Testowski",
        "Barabara Testowska sp. z o.o.",
        "Majdan & Testowski sp.j.",
        "Majdan Testowski Spółka jawna",
        "Majdan, Testowski Spółka jawna",
        "Dolina Testowska S.A.",
    ],
)
def test_an_institution_or_legal_form_outweighs_an_extra_letter(name):
    for buyer in (False, True):
        assert judge({"name": name}, (), buyer) == (Standing.ENTITY, name)


def test_an_extra_letter_masks_a_place_only_where_nothing_proves_an_entity():
    name = "Majdan Testowski"
    assert judge({"name": name}) == (Standing.PERSON, "")
    assert judge({"name": name, "public_body": True}, (), True) == (Standing.ENTITY, name)
    school = f"Szkoła Podstawowa {name}"
    assert judge({"name": school}, (), True) == (Standing.ENTITY, school)


@pytest.mark.parametrize(
    "name",
    [
        "Spółka jawna Majdan Testowski",
        "Majdan Testowski, Próbny Sp. z o.o.",
        'PHU "MAJDAN" Testowicz Spółka Jawna',
        "Firma Handlowa Majdan Testowski Sp. Jawna – Testniak",
        "MAJDAN-BUD spółka jawna, Majdan Testowski, Próbna",
        "Lider Konsorcjum: Majdan Testowski i Wspólnicy Testex Spółka Komandytowa",
        # A misspelled form, and partners without one.
        "Majdan Testowicz Spóła Jawna",
        "Majdan Testowski i Wspólnicy",
    ],
)
def test_a_legal_form_anywhere_in_the_name_outweighs_an_extra_letter(name):
    assert judge({"name": name})[0] is not Standing.PERSON


@pytest.mark.parametrize(
    "name",
    [
        "Spółka jawna Andzej Testowski",
        "Spółka jawna Annna Testowska",
        "Testex sp. z o.o. (lider), Andzej Testowski",
        # A civil partnership is no legal form of an entity.
        "Barabara Testowska s.c.",
        "Testex, Barabara Testowska",
    ],
)
def test_a_legal_form_does_not_outweigh_the_older_guesses(name):
    assert judge({"name": name}) == (Standing.PERSON, "")


@pytest.mark.parametrize(
    "name",
    ["Barabara Testowa", "Usługi Barabara", "Annxa Usługi Testowska", "Barxabxara Testowska"],
)
def test_an_extra_letter_needs_a_likely_surname_beside_it_and_no_second_mistake(name):
    assert judge({"name": name}) == (Standing.UNPROVEN, name)
