"""How procedures end on the buyer page, and the buyer search."""

import re
from datetime import date
from html import unescape
from urllib.parse import urlencode

import pytest
from test_portal import BUYER, ROWS, TODAY, _award, _publish, get

from public_spend.portal import text
from public_spend.portal.app import Portal
from public_spend.portal.style import CSS
from public_spend.privacy import MASKED

PAGE = f"/zamawiajacy/{BUYER}"
OUTCOME = {
    "buyer_id": BUYER,
    "procedures": 89,
    "lots": 214,
    "awarded_lots": 170,
    "offer_lots": 165,
    "single_offer_lots": 40,
    "cancelled_lots": 44,
    "no_offer_lots": 9,
    "over_budget_lots": 20,
    "first_result_on": date(2024, 1, 5),
    "last_result_on": date(2025, 12, 18),
    "single_offer_share": 0.21,
    "similar_single_offer_share": 0.22,
    "cancelled_share": 0.164,
    "similar_cancelled_share": 0.205,
    "no_offer_share": 0.10,
    "similar_no_offer_share": 0.12,
    "over_budget_share": 0.104,
    "similar_over_budget_share": 0.116,
    "median_days": 43.0,
    "similar_median_days": 42.6,
}
NO_COMPARISON = {name: None for name in OUTCOME if name.endswith(("_share", "_days"))}
COVERAGE = {
    "lots": 10000,
    "used": 8800,
    "used_single_offer_share": 0.281,
    "unused_single_offer_share": 0.354,
}


@pytest.fixture
def publish(tmp_path):
    def build(**tables) -> Portal:
        path = tmp_path / "portal.duckdb"
        _publish(path, ROWS | tables)
        return Portal(path, today=lambda: TODAY)

    return build


def _cells(body: str) -> list[list[str]]:
    """Label, own figure, similar figure and difference of each row of the table."""
    table = re.split(r"<tbody[^>]*>", body)[1].split("</tbody>")[0]
    return [
        [re.sub(r"<small>.*?</small>|<[^>]+>", "", cell) for cell in re.split(r"</t[hd]>", row)[:4]]
        for row in table.split("</tr>")[:-1]
    ]


def test_the_full_table_compares_five_measures(publish):
    app = publish(buyer_outcome=[OUTCOME], outcome_coverage=[COVERAGE])
    _, body, _ = get(app, PAGE)
    assert _cells(body) == [
        ["Wpłynęła tylko jedna oferta", "21%", "22%", "podobnie"],
        ["Unieważniono", "16%", "21%", "mniej o 5 pkt proc."],
        # Both print 10% and 12%, so both say the same: 2.0 and 1.2 points before rounding.
        ["bo nikt nie złożył oferty", "10%", "12%", "podobnie"],
        ["bo oferty przekroczyły budżet", "10%", "12%", "podobnie"],
        ["Czas od ogłoszenia do wyniku", "43 dni", "43 dni", "podobnie"],
    ]
    assert "różnią się najwyżej o 2 punkty procentowe albo o 2 dni" in get(app, "/dane")[1]
    assert "Prawo zamówień publicznych, art. 255 pkt 1; " in body
    assert (
        "Na tle podobnych przetargów jedna oferta wpływa tu podobnie często, "
        "unieważnienia są rzadsze i na wynik czeka się podobnie długo."
    ) in body
    assert "89 (214 części)" in body and "Nieznany wynik" not in body
    period = "<dt>Okres wyników użytych w porównaniu</dt><dd>05.01.2024 - 18.12.2025</dd>"
    assert period in body
    assert "nie prognoza" in body and "bez TED" in body
    assert "Okres wyników wszystkich zamawiających: 05.01.2024 - 18.12.2025, " in body
    assert "jest średnią z ich median" in get(app, "/dane")[1]
    # How to read the sentence stands between it and the table.
    reading = body.index("Jak to czytać: jedna oferta znaczy, że nikt inny nie ubiegał się")
    assert body.index("Na tle podobnych") < reading < body.index("<table")
    assert '<a href="/dane#porownanie">Jak porównujemy zamawiających</a>' in body
    assert body.index("Jak kończą się tu przetargi") < body.index("Udzielone zamówienia")
    assert '<a href="/zamawiajacy" aria-current="page">' in body


def test_the_table_keeps_its_labels_and_roles_on_a_phone(publish):
    _, body, _ = get(publish(buyer_outcome=[OUTCOME]), PAGE)
    assert '<table class="cmp" role="table">' in body and '<tbody role="rowgroup">' in body
    rows = re.split(r"<tbody[^>]*>", body)[1].split("</tbody>")[0].split("</tr>")[:-1]
    for row in rows:
        assert re.findall(r'role="(\w+)"', row) == ["row", "rowheader", "cell", "cell", "cell"]
        labels = re.findall(r'data-label="([^"]+)"', row)
        assert labels == ["Tutaj", "Podobne przetargi", "Różnica"]
    phone = CSS.split("@media (max-width: 40rem)")[1]
    assert ".cmp thead { display: none; }" in phone and "content: attr(data-label)" in phone


@pytest.mark.parametrize(
    ("own", "similar", "difference"),
    [
        (50, 48.5, "podobnie"),
        (50, 47.5, "podobnie"),
        (50, 47.4, "dłużej o 3 dni"),
        (30.4, 41, "krócej o 11 dni"),
    ],
)
def test_the_days_differ_by_their_rounded_figures(publish, own, similar, difference):
    row = OUTCOME | {"median_days": own, "similar_median_days": similar}
    body = get(publish(buyer_outcome=[row]), PAGE)[1]
    assert _cells(body)[4][3] == difference
    assert ("czeka się podobnie długo" in body) == (difference == "podobnie")


@pytest.mark.parametrize(
    ("own", "similar", "difference"),
    [
        (0.07, 0.09, "podobnie"),
        (0.03, 0.05, "podobnie"),
        # 2.9 points apart, printed as 3% and 5%.
        (0.025, 0.054, "podobnie"),
        # 2.1 points apart, printed as 2% and 5%.
        (0.024, 0.045, "mniej o 3 pkt proc."),
        (0.08, 0.05, "więcej o 3 pkt proc."),
    ],
)
def test_shares_differ_by_their_rounded_figures(publish, own, similar, difference):
    row = OUTCOME | {"cancelled_share": own, "similar_cancelled_share": similar}
    body = get(publish(buyer_outcome=[row]), PAGE)[1]
    assert _cells(body)[1][3] == difference
    assert ("unieważnienia są podobnie częste" in body) == (difference == "podobnie")


def test_the_coverage_note_is_read_from_the_file(publish):
    app = publish(buyer_outcome=[OUTCOME], outcome_coverage=[COVERAGE])
    _, body, _ = get(app, "/dane")
    assert "Pomijamy 1 200 z 10 000 części" in body
    assert "Pominięte mają jedną ofertę częściej: 35,4% wobec 28,1%" in body
    assert "Pomijamy" not in get(app, PAGE)[1]


def test_the_coverage_note_follows_the_figures_when_they_turn(publish):
    turned = COVERAGE | {"unused_single_offer_share": 0.1}
    app = publish(buyer_outcome=[OUTCOME], outcome_coverage=[turned])
    assert "jedną ofertę rzadziej: 10,0% wobec 28,1%" in get(app, "/dane")[1]


def test_a_measure_under_its_limit_shows_its_count(publish):
    unknown = {
        "offer_lots": 11,
        "single_offer_lots": 4,
        "single_offer_share": None,
        "similar_single_offer_share": None,
    }
    _, body, _ = get(publish(buyer_outcome=[OUTCOME | unknown]), PAGE)
    first, second, *_ = _cells(body)
    assert first == ["Wpłynęła tylko jedna oferta", "4 z 11", "brak", "za mało przetargów"]
    assert second[3] == "mniej o 5 pkt proc."
    # The sentence speaks only of what the table compares.
    assert "Na tle podobnych przetargów unieważnienia są rzadsze i na wynik" in body


def test_a_small_buyer_gets_counts_instead_of_a_comparison(publish):
    small = {
        "procedures": 11,
        "lots": 11,
        "awarded_lots": 11,
        "offer_lots": 11,
        "single_offer_lots": 4,
        "cancelled_lots": 0,
    }
    row = OUTCOME | NO_COMPARISON | small
    _, body, _ = get(publish(buyer_outcome=[row]), PAGE)
    assert "Za mało przetargów, żeby porównywać." in body and "<table" not in body
    for figure in ("11 z 11", "4 z 11", "0 z 11"):
        assert f'<p class="figure">{figure}</p>' in body
    assert "Okres wyników policzonych niżej" in body and "Nieznany wynik" not in body


@pytest.mark.parametrize("compared", [False, True])
def test_lots_neither_awarded_nor_cancelled_are_counted(publish, compared):
    lots = {"lots": 42, "awarded_lots": 41, "cancelled_lots": 0}
    row = OUTCOME | ({} if compared else NO_COMPARISON | {"procedures": 11}) | lots
    assert "<p>Nieznany wynik: 1 z 42 części.</p>" in get(publish(buyer_outcome=[row]), PAGE)[1]


def test_a_buyer_without_similar_procedures_is_not_called_small(publish):
    alone = {name: None for name in OUTCOME if name.startswith("similar_")}
    # Exactly at the limit, so not too few.
    row = OUTCOME | alone | {"procedures": 20}
    _, body, _ = get(publish(buyer_outcome=[row]), PAGE)
    assert "Brak danych, z którymi można porównać." in body and "Za mało" not in body


def test_a_buyer_without_a_row_gets_one_sentence(publish):
    _, body, _ = get(publish(), PAGE)
    assert "Nie mamy wyników krajowych przetargów (BZP)" in body
    assert "<table" not in body and "Przetargi z wynikiem" not in body


BUYERS = [
    {"buyer_id": BUYER, "name": "GMINA ŁĄKA <b>", "nip": "0000000000", "awards": 5},
    {"buyer_id": "regon:990000000", "name": "Gmina Łąka", "regon": "990000000", "awards": 9},
    {"buyer_id": "name:ab", "name": "Gmina Łąka", "awards": 1},
    {"buyer_id": "masked", "name": MASKED, "awards": 99},
]


def _found(body: str) -> list[str]:
    return re.findall(r'<h3><a href="/zamawiajacy/([^"]+)"', body)


@pytest.mark.parametrize(
    ("query", "found"),
    [
        ("q=laka+gmina", ["regon:990000000", BUYER, "name:ab"]),
        ("q=000-000-00-00", [BUYER]),
        ("q=990000000", ["regon:990000000"]),
        ("q=99000000", []),
        ("q=masked", []),
        ("q=gm%25na", []),
        ("q=gm_na", []),
        ("q=---------", []),
        ("q=a%00b", []),
        ("q=%27+or+1%3D1+--", []),
    ],
)
def test_the_search_takes_words_or_a_full_number_and_orders_by_awards(publish, query, found):
    app = publish(buyer=BUYERS)
    status, body, _ = get(app, "/zamawiajacy", query)
    assert status == 200 and _found(body) == found
    assert ("Brak wyników" in body) != bool(found)


def test_a_result_names_its_number_and_escapes_the_name(publish):
    app = publish(buyer=BUYERS, buyer_outcome=[OUTCOME])
    _, body, _ = get(app, "/zamawiajacy", "q=gmina")
    assert "GMINA ŁĄKA &lt;b&gt;" in body and "<b>" not in body
    assert "NIP 0000000000" in body and "REGON 990000000" in body
    assert "bez numeru w ogłoszeniu" in body
    facts = "<span>NIP 0000000000</span><span>przetargi z wynikiem: 89</span>"
    assert f'<p class="facts">{facts}<span>zamówienia: 5</span></p>' in body
    assert body.count("przetargi z wynikiem: 89") == 1 == body.count("przetargi z wynikiem")
    assert body.index("Nie łączymy ich po samej nazwie") < body.index('<ul class="records">')
    assert '<a href="/zamawiajacy" aria-current="page">' in body
    assert "&quot;&gt;&lt;i&gt;" in get(app, "/zamawiajacy", "q=%22%3E%3Ci%3E")[1]


@pytest.mark.parametrize("query", ["q=gmina", "q=990000000"])
def test_the_search_links_to_how_entries_are_joined(publish, query):
    app = publish(buyer=BUYERS)
    link = '<a href="/dane#laczenie">Jak łączymy wpisy zamawiających</a>'
    assert f"zgadzać się musi też miejscowość. {link}</p>" in get(app, "/zamawiajacy", query)[1]
    section = get(app, "/dane")[1].split('id="laczenie"')[1].split("<h2")[0]
    for part in ("może przez to trafić", "bez miejscowości", "kilku numerów NIP", "innym numerem"):
        assert part in section, part


@pytest.mark.parametrize(
    ("old", "buyer_id"),
    [
        ("990000001", "nip:0000000001"),
        # A local unit leads to its institution, and the institution to its only unit.
        ("99000000100012", "nip:0000000001"),
        ("990000002", "nip:0000000002"),
        # The very number goes before the first nine digits.
        ("990000003", "nip:0000000003"),
        ("99000000300099", None),
        ("990000005", None),
        ("990000006", None),
        ("990000009", None),
        ("99", None),
    ],
)
def test_an_old_regon_address_leads_to_the_one_buyer_with_it(publish, old, buyer_id):
    regons = {
        1: "990000001",
        2: "99000000200012",
        3: "990000003",
        4: "99000000300012",
        5: "990000005",
        6: "990000005",
    }
    buyers = [
        {"buyer_id": f"nip:00000000{n:02}", "name": "Szpital", "regon": regon, "awards": 1}
        for n, regon in regons.items()
    ]
    buyers.append({"buyer_id": "masked", "name": MASKED, "regon": "990000006", "awards": 1})
    app = publish(buyer=buyers)
    status, body, headers = get(app, f"/zamawiajacy/regon:{old}", "u=2")
    if buyer_id is None:
        assert status == 404 and "Location" not in headers
    else:
        assert (status, body) == (308, "")
        assert headers["Location"] == f"/zamawiajacy/{buyer_id}"
        assert headers["Cache-Control"] == "no-cache" and "Content-Security-Policy" in headers
        assert get(app, headers["Location"])[0] == 200


def test_an_existing_regon_page_stays_and_a_lost_name_offers_the_search(publish):
    app = publish(buyer=BUYERS)
    assert get(app, "/zamawiajacy/regon:990000000")[0] == 200
    status, body, headers = get(app, "/zamawiajacy/name:ff")
    assert status == 404 and "Location" not in headers
    assert '<form action="/zamawiajacy" method="get" role="search"' in body


PURDA = [
    {"buyer_id": "name:1", "name": "Gmina Purda", "awards": 9},
    {"buyer_id": "name:2", "name": "Szkoła w Purdzie", "locality": "Purda", "awards": 2},
    {"buyer_id": "name:3", "name": "Urząd Miejski w Łące", "awards": 3},
]


@pytest.mark.parametrize(
    ("query", "searched"),
    [
        ("Urzad Gminy Purda", "Purda"),
        ("URZĄD MIASTA I GMINY purda", "purda"),
        ("urzędu gminy Purda", "Purda"),
        ("Starostwo  Powiatowe Purda", "Purda"),
        ("Urząd Miejski Purda", "Purda"),
    ],
)
def test_a_search_without_results_is_repeated_without_the_office(publish, query, searched):
    body = get(publish(buyer=PURDA), "/zamawiajacy", urlencode({"q": query}))[1]
    assert sorted(_found(body)) == ["name:1", "name:2"]
    typed = " ".join(query.split())
    assert f"Nie ma „{typed}”. Pokazujemy wyniki dla „{searched}”." in body
    assert f'value="{typed}"' in body


@pytest.mark.parametrize(
    ("query", "found"),
    [
        # The first search finds something.
        ("Urząd Miejski", ["name:3"]),
        ("Gminy", []),
        # Nothing, or too little, would be left.
        ("Urząd Miasta i Gminy", []),
        ("Urząd Gminy Pu", []),
        # Only whole words at the start are the office.
        ("Purda Urząd Gminy", []),
        ("Urzędowo Purda", []),
        ("Urząd Gminy Nigdzie", []),
    ],
)
def test_other_searches_are_not_repeated(publish, query, found):
    body = get(publish(buyer=PURDA), "/zamawiajacy", urlencode({"q": query}))[1]
    assert _found(body) == found and "Pokazujemy wyniki dla" not in body
    assert ("Wpisz część nazwy, miejscowość albo jedno i drugie." in body) != bool(found)
    address = f"/najnowsze?widok=udzielone&amp;{urlencode({'q': query})}"
    link = f'na stronie <a href="{address}">Najnowsze</a>'
    assert (link in body) != bool(found)


def test_a_search_without_results_hands_its_words_to_the_newest_page(publish):
    award = _award(1, 5, 5, cpv="45233120-6")
    buyer = {"buyer_id": BUYER, "name": "Zarząd Dróg w Olsztynie", "awards": 1}
    app = publish(buyer=[buyer], award=[award])
    body = get(app, "/zamawiajacy", urlencode({"q": " roboty  drogowe Olsztyn"}))[1]
    query = re.search(r'<a href="/najnowsze\?([^"]+)">Najnowsze</a>', unescape(body))[1]
    assert query == "widok=udzielone&q=roboty+drogowe+Olsztyn"
    assert "Link przenosi tam wpisane słowa, ale one też mogą nic nie znaleźć." in body
    assert "Ogłoszenie TED 1-2026" in get(app, "/najnowsze", query)[1]
    # A register number is no word of a name.
    number = get(app, "/zamawiajacy", "q=0000000009")[1]
    assert '<a href="/najnowsze?widok=udzielone">Najnowsze</a>.</p>' in number
    assert "Link przenosi" not in number
    # The newest page takes a shorter text, and the link is already the address it will show.
    long = get(app, "/zamawiajacy", "q=" + "x" * 100)[1]
    assert f'<a href="/najnowsze?widok=udzielone&amp;q={"x" * 50}">' in long


TOWNS = [
    {"name": "Centrum Usług Wspólnych Olsztyna", "locality": "Olsztyn", "awards": 5},
    {"name": "Szpital Testowy", "locality": "Olsztyn", "awards": 90},
    {"name": "Szkoła Miasteczko", "locality": "Olsztyn", "awards": 80},
    {"name": "GMINA OLSZTYN", "locality": "OLSZTYN", "awards": 7},
    {"name": "Miasto Olsztynek", "locality": "Olsztynek", "awards": 99},
    {"name": "Gmina Olsza", "locality": "Olsza", "awards": 99},
    {"name": "Szpital w Opolu", "locality": "Opole", "awards": 70},
    {"name": "Gmina Opole", "locality": "Opole", "awards": 60},
    {"name": "Powiat Opolski", "locality": "Opole", "awards": 3},
    {"name": "Miasto Łódź", "locality": "Łódź", "awards": 1},
    {"name": "Związek Gmin Testowych", "locality": "Łódź", "awards": 50},
    {"name": "Gmina Stara Łąka", "locality": "Stara Łąka", "awards": 1},
    {"name": "Gmina bez siedziby", "awards": 1},
    {"name": MASKED, "locality": "Olsztyn", "awards": 999},
]
OLSZTYN = [
    "GMINA OLSZTYN",
    "Szpital Testowy",
    "Szkoła Miasteczko",
    "Centrum Usług Wspólnych Olsztyna",
]


@pytest.mark.parametrize(
    ("query", "names", "by_town"),
    [
        ("Urząd Miasta Olsztyna", OLSZTYN, True),
        ("urzad miejski w olsztynie", OLSZTYN, True),
        ("Starostwo Powiatowe w Opolu", ["Powiat Opolski", "Szpital w Opolu", "Gmina Opole"], True),
        ("Urząd Miasta w Opolu", ["Gmina Opole", "Szpital w Opolu", "Powiat Opolski"], True),
        ("Urząd Miasta Łodzi", ["Miasto Łódź", "Związek Gmin Testowych"], True),
        ("Urząd Gminy Stara Łąka", ["Gmina Stara Łąka"], True),
        # Without the words of an office those with the name stand before those with the town.
        ("Olsztyna", [OLSZTYN[3], OLSZTYN[1], OLSZTYN[2], OLSZTYN[0]], True),
        # Olsztynek is found by its name, and stands behind the names in the very town.
        ("Olsztyn", ["GMINA OLSZTYN", OLSZTYN[3], "Miasto Olsztynek", *OLSZTYN[1:3]], True),
        ("w Opolu", ["Szpital w Opolu"], True),
    ],
)
def test_an_office_is_also_found_by_its_inflected_town(publish, query, names, by_town):
    buyers = [row | {"buyer_id": f"name:{n:02x}"} for n, row in enumerate(TOWNS)]
    body = get(publish(buyer=buyers), "/zamawiajacy", urlencode({"q": query}))[1]
    shown = {row["buyer_id"]: row["name"] for row in buyers}
    assert [shown[buyer_id] for buyer_id in _found(body)] == names
    assert f"Wyniki: {len(names)}<" in body
    assert ("w nazwach zamawiających i w ich miejscowościach" in body) == by_town


@pytest.mark.parametrize(
    ("query", "towns"),
    [
        ("Olsztyn", ["Olsztyn"]),
        ("Olszy", ["Olsza"]),
        ("Rybno", ["Rybno"]),
        ("Rynie", ["Ryn"]),
        ("Wolin", ["Wolin"]),
        ("Woli", ["Wola"]),
        ("Brzezie", ["Brzezie"]),
        ("Brzegu", ["Brzeg"]),
        ("Purdzie", ["Purda"]),
        ("Zakopanego", ["Zakopane"]),
        ("Kielcach", ["Kielce"]),
        ("Poznaniu", ["Poznań"]),
        ("Sopocie", ["Sopot"]),
        ("Białymstoku", ["Białystok"]),
        ("Bialegostoku", ["Białystok"]),
        # A town of one or two letters, and signs with a meaning in patterns.
        ("Xyz", []),
        ("Ulic", []),
        ("Ry%", []),
        ("Ry.*", []),
    ],
)
def test_a_town_differs_from_the_typed_one_only_by_an_ending(publish, query, towns):
    places = ["Olsztyn", "Olsza", "Rybno", "Ryn", "Wolin", "Wola", "Brzezie", "Brzeg", "Purda"]
    places += ["Zakopane", "Kielce", "Poznań", "Sopot", "Białystok", "Ul", "X", None]
    buyers = [
        {"buyer_id": f"name:{n:02x}", "name": "Szkoła", "locality": place, "awards": 1}
        for n, place in enumerate(places)
    ]
    body = get(publish(buyer=buyers), "/zamawiajacy", urlencode({"q": f"Urząd Gminy {query}"}))[1]
    assert [places[int(found.removeprefix("name:"), 16)] for found in _found(body)] == towns


def test_the_town_alone_finds_what_the_office_in_it_finds(publish):
    school = {"buyer_id": "name:4", "name": "Szkoła", "locality": "Olsztynek", "awards": 1}
    app = publish(buyer=[*PURDA, school])
    plain, office = (
        _found(get(app, "/zamawiajacy", urlencode({"q": query}))[1])
        for query in ("Purda", "Urząd Gminy Purda")
    )
    assert plain == ["name:1", "name:2"] and set(plain) == set(office)
    assert _found(get(app, "/zamawiajacy", "q=Olsztyn")[1]) == []
    assert _found(get(app, "/zamawiajacy", "q=Olsztynku")[1]) == []
    assert _found(get(app, "/zamawiajacy", "q=Olsztynek")[1]) == ["name:4"]


HOSPITALS = [
    {"name": "Szpital Testowy", "locality": "Białystok", "awards": 90},
    {"name": "Szkoła Testowa", "locality": "Białystok", "awards": 80},
    {"name": "Szpital w Białymstoku", "locality": "Białystok", "awards": 2},
    {"name": "Szpital Miejski", "locality": "Nowy Sącz", "awards": 5},
    {"name": "Nowy Szpital", "locality": "Sącz", "awards": 4},
    {"name": "Szpital Łąkowy", "locality": "Stary Sącz", "awards": 3},
    {"name": "Szpital bez siedziby", "awards": 99},
    {"name": "Urząd Miasta", "locality": "Olsztyn", "awards": 1},
    {"name": "Szkoła Purda", "locality": "Olsztyn", "awards": 70},
    {"name": MASKED, "locality": "Białystok", "awards": 999},
]


@pytest.mark.parametrize(
    ("query", "found"),
    [
        ("szpital białystok", [0, 2]),
        ("BIALYSTOK Szpital", [0, 2]),
        # A name that holds every word goes before a name beside its town.
        ("szpital bialymstoku", [2, 0]),
        ("szpital w Białymstoku", [2, 0]),
        ("testowy szpital białegostoku", [0]),
        ("szpital nowy sącz", [3, 4]),
        ("Nowy Sącz szpital", [3, 4]),
        ("miejski nowy sacz szpital", [3]),
        ("szpital nowy sączu", [3, 4]),
        ("lakowy Stary Sącz", [5]),
        # The words of a town stand together and in their order.
        ("sącz miejski nowy", []),
        ("szpital nigdzie", []),
        ("szpital białystok nigdzie", []),
        ("szpital białys", []),
        ("masked białystok", []),
        # An office with its town still means the town, not only a buyer of that name in it.
        ("Urząd Miasta Olsztyna", [7, 8]),
        ("Urząd Miasta szkoła Olsztyn", [8]),
    ],
)
def test_a_name_is_found_together_with_its_town(publish, query, found):
    buyers = [row | {"buyer_id": f"name:{n:02x}"} for n, row in enumerate(HOSPITALS)]
    body = get(publish(buyer=buyers), "/zamawiajacy", urlencode({"q": query}))[1]
    assert [int(buyer_id.removeprefix("name:"), 16) for buyer_id in _found(body)] == found


@pytest.mark.parametrize(
    ("query", "found"),
    [
        # Whole words, also after a sign, then the town, then letters inside "Młodzieszyn".
        ("dom pomocy łódź", [3, 2, 1, 0]),
        ("łódź dom pomocy", [3, 2, 1, 0]),
        ('"dom pomocy', [3]),
        # Signs with a meaning in patterns are only letters of a name.
        ("dom % łódź", []),
        ("dom .* łódź", []),
        ("dom (pomocy łódź", []),
        ("dom \\ łódź", []),
        ("dom ' łódź", []),
    ],
)
def test_a_name_beside_a_town_goes_before_letters_inside_a_word(publish, query, found):
    rows = [
        {"name": "Dom Pomocy w Młodzieszynie", "locality": "Młodzieszyn", "awards": 99},
        {"name": "Dom Pomocy", "locality": "Łódź", "awards": 1},
        {"name": "Dom Pomocy nr 2", "locality": "Łódź", "awards": 2},
        {"name": 'Zespół "Dom Pomocy" (Łódź)', "locality": "Zgierz", "awards": 1},
    ]
    buyers = [row | {"buyer_id": f"name:{n}"} for n, row in enumerate(rows)]
    body = get(publish(buyer=buyers), "/zamawiajacy", urlencode({"q": query}))[1]
    assert _found(body) == [f"name:{n}" for n in found]


@pytest.mark.parametrize("query", ["Olsztyn", "olsztyn"])
def test_a_plain_town_starts_with_its_own_offices(publish, query):
    rows = [
        ("Szpital Olsztyn", "Olsztyn", 900),
        ("Miasto Olsztynek", "Olsztynek", 800),
        ("Szkoła Miasteczko", "Olsztyn", 700),
        ("Urząd Miasta", "Olsztyn", 6),
        ("Gmina Olsztyn", "Olsztyn", 5),
    ]
    buyers = [
        {"buyer_id": f"name:{n}", "name": name, "locality": town, "awards": awards}
        for n, (name, town, awards) in enumerate(rows)
    ]
    body = get(publish(buyer=buyers), "/zamawiajacy", urlencode({"q": query}))[1]
    # Then names before towns, as in every other search; the office of Olsztynek is not its own.
    assert _found(body) == [f"name:{n}" for n in (4, 3, 0, 1, 2)]


def test_a_word_that_is_no_town_does_not_prefer_offices(publish):
    buyers = [
        {"buyer_id": "name:1", "name": "Szkoła Gminy Purda", "locality": "Purda", "awards": 1},
        {"buyer_id": "name:2", "name": "Szkoła Testowa", "locality": "Purda", "awards": 9},
    ]
    body = get(publish(buyer=buyers), "/zamawiajacy", urlencode({"q": "szkoła"}))[1]
    assert _found(body) == ["name:2", "name:1"]


def test_a_number_after_the_office_is_not_called_a_name_or_a_town(publish):
    buyer = {"buyer_id": "nip:0000000001", "name": "Gmina Purda", "nip": "0000000001", "awards": 1}
    query = urlencode({"q": "Urząd Gminy 0000000001"})
    body = get(publish(buyer=[buyer]), "/zamawiajacy", query)[1]
    assert _found(body) == ["nip:0000000001"]
    assert "Pokazujemy wyniki dla „0000000001”." in body and "Szukaliśmy w nazwach" not in body


def test_the_repeated_search_is_said_on_each_of_its_pages(publish):
    many = [{"buyer_id": f"name:{n:02x}", "name": "Purda <b>", "awards": 1} for n in range(30)]
    app = publish(buyer=many)
    first = get(app, "/zamawiajacy", "q=urzad+gminy+purda")[1]
    assert "/zamawiajacy?q=urzad+gminy+purda&amp;s=2#s" in first
    last = get(app, "/zamawiajacy", "q=urzad+gminy+purda&s=2")[1]
    assert len(_found(last)) == 5 and "Pokazujemy wyniki dla „purda”" in last
    assert "<b>" not in last


def test_entries_of_one_name_link_each_other(publish):
    def numbered(n: int, name: str = "GMINA ŁĄKA", **extra) -> dict:
        nip = f"00000000{n:02}"
        return {"buyer_id": f"nip:{nip}", "name": name, "nip": nip, "awards": n} | extra

    buyers = [
        {"buyer_id": "name:ab", "name": "Gmina Łąka", "awards": 1},
        {"buyer_id": "name:cd", "name": "gmina laka", "awards": 50},
        {"buyer_id": "regon:990000000", "name": "Gmina Łąka", "regon": "990000000", "awards": 60},
        numbered(1),
        numbered(2),
        numbered(3, locality="Łąka <i>", voivodeship="śląskie"),
        numbered(4, "Gmina Laka"),
        numbered(5, "Gmina Łąka Wielka"),
        {"buyer_id": "name:ef", "name": "Muzeum", "awards": 1},
        *({"buyer_id": f"name:{n}", "name": MASKED, "awards": 99} for n in (1, 2)),
    ]
    app = publish(buyer=buyers)

    def linked(buyer_id: str) -> list[tuple[str, str, str]]:
        line = get(app, f"/zamawiajacy/{buyer_id}")[1].split("Ten sam zapis nazwy ma też: ")[1]
        line, rest = line.split("</p>")[0], ". To nie musi być ten sam urząd."
        assert line.endswith(rest)
        return re.findall(r'<a href="/zamawiajacy/([^"]+)">(.*?)</a> \((.*?)\)', line)

    without = ("name:cd", "gmina laka, bez numeru", "50 zamówień")
    regon = ("regon:990000000", "Gmina Łąka, REGON 990000000", "60 zamówień")
    fourth = ("nip:0000000004", "Gmina Laka, NIP 0000000004", "4 zamówienia")
    third = "GMINA ŁĄKA, Łąka &lt;i&gt;, woj. śląskie, NIP 0000000003"
    assert linked("name:ab") == linked("nip:0000000001") == [regon, without, fourth]
    # Never itself, and the next one takes its place.
    last = ("nip:0000000003", third, "3 zamówienia")
    assert linked("name:cd") == [regon, fourth, last]
    assert linked("regon:990000000") == [without, fourth, last]
    for other in ("name:ef", "nip:0000000005", "name:1"):
        assert "Ten sam zapis" not in get(app, f"/zamawiajacy/{other}")[1]


def test_an_amount_can_wrap_before_its_unit_and_never_inside_a_word(publish):
    app = publish(award=[_award(1, 37094, 37094, currency="EUR")])
    raw = b"".join(
        app({"REQUEST_METHOD": "GET", "PATH_INFO": PAGE}, lambda status, headers: None)
    ).decode()
    assert f'<p class="amount">37{text.NBSP}094,00 EUR</p>' in raw
    assert ".figure, .amount, .charts li { overflow-wrap: normal; }" in CSS


@pytest.mark.parametrize("known", [{}, {"locality": "Łąka"}, {"regon": "990000000"}])
def test_a_buyer_without_seat_and_number_is_told_so(publish, known):
    buyers = [{"buyer_id": "name:ab", "name": "Gmina Łąka", "awards": 0} | known]
    body = get(publish(buyer=buyers), "/zamawiajacy/name:ab")[1]
    assert ("Ogłoszenia nie podają numeru ani siedziby." in body) != bool(known)
    assert '<dl class="register"></dl>' not in body


@pytest.mark.parametrize("contractors", [False, True])
def test_lots_of_a_notice_follow_their_numbers_over_the_pages(tmp_path, contractors):
    def lot(number: int, notice: str, lot_number: int | None, **extra) -> dict:
        return _award(number, 5, 5, notice_number=notice, lot_number=lot_number, **extra)

    # Identifiers run against the numbers of the lots.
    awards = [lot(100 - n, "7-2026", n) for n in range(1, 31)]
    awards += [lot(200, "7-2026", None), lot(201, "7-2026", 3)]
    awards.append(lot(1, "9-2026", 1, published_on=date(2026, 1, 6)))
    awards += [lot(2, "8-2026", 1), lot(3, None, 2), lot(4, None, 1)]
    path = tmp_path / "portal.duckdb"
    _publish(path, ROWS | {"award": awards})
    app = Portal(path, today=lambda: TODAY, contractors=contractors)
    first, second = (get(app, PAGE, f"u={n}")[1] for n in (1, 2))
    lots = [re.findall(r"<span>część (\d+)</span>", body) for body in (first, second)]
    numbers = [1, 1, 2, 3, *range(3, 31), 1, 2, 1]
    assert [int(n) for n in lots[0] + lots[1]] == numbers
    assert first.count('class="record ted"') == 25 and second.count('class="record ted"') == 11
    assert "Ogłoszenie TED 9-2026" in first and "liczone do sumy" not in first + second


@pytest.mark.parametrize("contractors", [False, True])
def test_a_card_per_source_counts_every_award_and_names_its_period(tmp_path, contractors):
    awards = [
        _award(1, 100, 100, published_on=date(2020, 2, 3)),
        # Whatever the currency or the status of the amount.
        _award(2, 100, 100, currency="EUR", published_on=date(2025, 12, 4)),
        _award(3, 9948, None, value_status="no_value", currency=None, source="bzp"),
        _award(4, 10, None, value_status="framework", source="bzp"),
        _award(5, None, None, value_status="no_value", source="bzp")
        | {"published_on": date(2019, 1, 1)},
    ]
    path = tmp_path / "portal.duckdb"
    _publish(path, ROWS | {"award": awards})
    body = get(Portal(path, today=lambda: TODAY, contractors=contractors), PAGE)[1]
    section = body.split("Udzielone zamówienia</h2>")[1]
    cards = re.findall(
        r'<div class="total (\w+)">.*?class="figure">(.*?)</p><p class="detail">(.*?)</p></div>',
        section,
    )
    assert cards == [
        ("ted", "2 zamówienia", "Ogłoszenia: 03.02.2020 - 04.12.2025"),
        ("bzp", "3 zamówienia", "Ogłoszenia: 01.01.2019 - 05.01.2026"),
    ]
    assert section.count('<li class="record ') == 5
    assert section.count(text.BOTH_NOTE) == 1


@pytest.mark.parametrize("contractors", [False, True])
@pytest.mark.parametrize("settled", [False, True])
def test_the_links_lead_to_the_sections_of_the_page(tmp_path, contractors, settled):
    path = tmp_path / "portal.duckdb"
    returned = [{"buyer_id": BUYER, "failed_procedures": 6, "returned_90": 5}]
    _publish(path, ROWS | ({"buyer_return": returned} if settled else {}))
    body = get(Portal(path, today=lambda: TODAY, contractors=contractors), PAGE)[1]
    links = body.split('</dl><nav aria-label="Na tej stronie">')[1].split("</nav>")[0]
    anchors = re.findall(r'<a href="#(\w+)">', links)
    outlook = ["powroty", "zakupy"] if settled else []
    assert anchors == ["wyniki", *outlook, "u"]
    assert [body.count(f' id="{anchor}"') for anchor in anchors] == [1] * len(anchors)


@pytest.mark.parametrize("contractors", [False, True])
def test_the_seat_tells_buyers_of_one_name_apart(tmp_path, contractors):
    path = tmp_path / "portal.duckdb"
    seats = [
        {"locality": "Łąka <i>", "voivodeship": "śląskie"},
        {"locality": "Łąka"},
        {"voivodeship": "opolskie"},
        {},
    ]
    buyers = [
        {"buyer_id": f"name:{n}", "name": "Gmina Łąka", "awards": 9 - n} | seat
        for n, seat in enumerate(seats)
    ]
    _publish(path, ROWS | {"buyer": buyers})
    app = Portal(path, today=lambda: TODAY, contractors=contractors)
    shown = ["Łąka &lt;i&gt;, woj. śląskie", "Łąka", "woj. opolskie"]
    found = get(app, "/zamawiajacy", "q=laka")[1]
    facts = re.findall(r'<p class="facts"><span>(.*?)</span>', found)
    # The second one is the only one whose town is the whole query.
    assert facts == [shown[1], shown[0], shown[2], "bez numeru w ogłoszeniu"]
    pages = [get(app, f"/zamawiajacy/name:{n}")[1] for n in range(4)]
    assert [re.findall(r"<dt>Siedziba</dt><dd>(.*?)</dd>", page) for page in pages] == [
        *([seat] for seat in shown),
        [],
    ]


@pytest.mark.parametrize(
    ("query", "found"),
    [
        ("q=laka", ["name:3", "name:2", "name:1", "name:4"]),
        ("q=GMINA++%C5%81%C4%85ka", ["name:4", "name:1"]),
        ("q=gmina", ["name:1", "name:4"]),
    ],
)
def test_a_whole_name_or_town_stands_first(publish, query, found):
    buyers = [
        {"buyer_id": "name:1", "name": "Gmina Łąka Wielka", "awards": 9},
        {"buyer_id": "name:2", "name": "Szkoła Łąka", "locality": "ŁĄKA", "awards": 2},
        {"buyer_id": "name:3", "name": "Łąka", "awards": 3},
        {"buyer_id": "name:4", "name": "Gmina Łąka", "locality": "Inna", "awards": 1},
    ]
    assert _found(get(publish(buyer=buyers), "/zamawiajacy", query)[1]) == found


@pytest.mark.parametrize("contractors", [False, True])
def test_the_data_page_says_once_what_the_seat_is(tmp_path, contractors):
    path = tmp_path / "portal.duckdb"
    _publish(path, ROWS)
    body = get(Portal(path, today=lambda: TODAY, contractors=contractors), "/dane")[1]
    assert body.count(text.SEAT_NOTE) == 1 and "co najmniej 90% jego zamówień" in body


def test_the_search_pages_and_asks_for_three_characters(publish):
    many = [{"buyer_id": f"name:{n:02x}", "name": "Szkoła", "awards": 1} for n in range(30)]
    app = publish(buyer=[*many, BUYERS[-1]])
    _, first, _ = get(app, "/zamawiajacy", "q=szkola")
    assert "Strona 1 z 2" in first and "/zamawiajacy?q=szkola&amp;s=2#s" in first
    _, last, _ = get(app, "/zamawiajacy", "q=szkola&s=99")
    assert "Strona 2 z 2" in last
    assert _found(first) + _found(last) == [row["buyer_id"] for row in many]
    # The masked group is not counted either.
    short = get(app, "/zamawiajacy", "q=sz")[1]
    assert "co najmniej 3 znaki" in short and "wydaniu danych: 30." in short


def test_an_empty_file_has_an_empty_buyer_search(tmp_path):
    path = tmp_path / "portal.duckdb"
    _publish(path, {})
    app = Portal(path)
    assert "Lista zamawiających jest jeszcze pusta" in get(app, "/zamawiajacy")[1]
    assert "Brak wyników" in get(app, "/zamawiajacy", "q=gmina")[1]
    status, body, _ = get(app, "/dane")
    assert status == 200 and "Pomijamy" not in body
