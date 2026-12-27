"""How procedures end on the buyer page, and the buyer search."""

import re
from datetime import date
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
    assert "z wynikiem z okresu 05.01.2024 - 18.12.2025." in body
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
    assert ("Wpisz samą miejscowość albo część nazwy." in body) != bool(found)
    assert ('na stronie <a href="/najnowsze">Najnowsze</a>' in body) != bool(found)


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
        # Without the words of an office only names are searched.
        ("Olsztyna", ["Centrum Usług Wspólnych Olsztyna"], False),
        ("w Opolu", ["Szpital w Opolu"], False),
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


def test_an_entry_without_a_number_links_the_same_name_with_a_nip(publish):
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
    ]
    app = publish(buyer=buyers)
    line = get(app, "/zamawiajacy/name:ab")[1].split("Ten sam zapis nazwy ma też: ")[1]
    assert re.findall(r'<a href="/zamawiajacy/([^"]+)">(.*?)</a>', line.split("</p>")[0]) == [
        ("nip:0000000004", "Gmina Laka, NIP 0000000004"),
        ("nip:0000000003", "GMINA ŁĄKA, Łąka &lt;i&gt;, woj. śląskie"),
        ("nip:0000000002", "GMINA ŁĄKA, NIP 0000000002"),
    ]
    assert "To nie musi być ten sam urząd." in line
    for other in ("regon:990000000", "nip:0000000001", "name:ef"):
        assert "Ten sam zapis" not in get(app, f"/zamawiajacy/{other}")[1]


@pytest.mark.parametrize("contractors", [False, True])
def test_the_counts_of_the_awards_add_up_with_rows_of_every_kind(tmp_path, contractors):
    left_out = [
        *[(status, 10, "PLN") for status in ("framework", "out_of_range", "repeated")],
        *[(status, 10, "PLN") for status in ("also_in_ted", "same_amount")],
        *[("joint_partner", None, "PLN"), ("no_value", None, "PLN"), ("no_value", None, None)],
        *[("no_value", 9948, None)] * 3,
    ]
    counted = [
        _award(1, 100, 100, published_on=date(2020, 2, 3)),
        _award(2, 100, 100, published_on=date(2025, 12, 4)),
        _award(3, 100, 100, currency="EUR", published_on=date(2024, 5, 6)),
        _award(4, 100, 100, source="bzp"),
    ]
    # Older than every counted row, so a period that covers them would show.
    uncounted = [
        _award(n, value, None, value_status=status, currency=currency, source="bzp")
        | {"published_on": date(2019, 1, 1)}
        for n, (status, value, currency) in enumerate(left_out, 5)
    ]
    path = tmp_path / "portal.duckdb"
    _publish(path, ROWS | {"award": counted + uncounted})
    body = get(Portal(path, today=lambda: TODAY, contractors=contractors), PAGE)[1]
    awards = body.split("Udzielone zamówienia</h2>")[1]
    sums = [int(n) for n in re.findall(r"W sumie: (\d+) z \d+ zamówie", awards)]
    total, summed, missing = map(
        int,
        re.search(r"na liście: (\d+)\. W sumach: (\d+)\. Poza sumami: (\d+) \(", awards).groups(),
    )
    reasons = re.search(r"Poza sumami: \d+ \((.*)\)\.</p>", awards)[1].split("; ")
    assert (total, summed, missing) == (15, sum(sums), len(left_out)) == (15, 4, 11)
    assert awards.count('<li class="record ') == total
    assert sum(int(reason.rsplit(": ")[1]) for reason in reasons) == missing
    assert reasons[:2] == ["brak waluty: 3", "brak kwoty: 2"] and len(reasons) == 8
    assert "umowa ramowa (pułap): 1" in reasons
    periods = re.findall(r"Ogłoszenia: ([\d.]+ - [\d.]+)<", awards)
    assert sorted(periods) == [
        "03.02.2020 - 04.12.2025",
        "05.01.2026 - 05.01.2026",
        "06.05.2024 - 06.05.2024",
    ]
    assert awards.count('<p class="status">brak waluty, poza sumą</p>') == 3
    assert awards.count('<p class="status">brak kwoty</p>') == 2


def test_nothing_is_said_of_missing_rows_when_all_are_in_the_sums(publish):
    assert "Poza sumami" not in get(publish(award=[_award(1, 100, 100)]), PAGE)[1]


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
