"""How procedures end on the buyer page, and the buyer search."""

import re
from datetime import date

import pytest
from test_portal import BUYER, ROWS, TODAY, _publish, get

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
        # Exactly 2 points apart, which binary floats put just below 2.
        ["bo nikt nie złożył oferty", "10%", "12%", "mniej o 2 pkt proc."],
        # 1.2 points apart, although the rounded figures are 2 apart.
        ["bo oferty przekroczyły budżet", "10%", "12%", "podobnie"],
        ["Czas od ogłoszenia do wyniku", "43 dni", "43 dni", "tak samo"],
    ]
    assert (
        "Na tle podobnych przetargów jedna oferta wpływa tu podobnie często, "
        "unieważnienia są rzadsze i na wynik czeka się tak samo długo."
    ) in body
    assert "89 (214 części)" in body and "05.01.2024 - 18.12.2025" in body
    assert "nie prognoza" in body and "bez TED" in body
    assert "jest średnią z ich median" in body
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
    [(50, 48.5, "dłużej o 1 dzień"), (30.4, 41, "krócej o 11 dni")],
)
def test_the_days_differ_by_their_rounded_figures(publish, own, similar, difference):
    row = OUTCOME | {"median_days": own, "similar_median_days": similar}
    assert _cells(get(publish(buyer_outcome=[row]), PAGE)[1])[4][3] == difference


def test_the_coverage_note_is_read_from_the_file(publish):
    app = publish(buyer_outcome=[OUTCOME], outcome_coverage=[COVERAGE])
    for page in (PAGE, "/dane"):
        _, body, _ = get(app, page)
        assert "Pomijamy 1 200 z 10 000 części" in body
        assert "Pominięte mają jedną ofertę częściej: 35,4% wobec 28,1%" in body


def test_the_coverage_note_follows_the_figures_when_they_turn(publish):
    turned = COVERAGE | {"unused_single_offer_share": 0.1}
    app = publish(buyer_outcome=[OUTCOME], outcome_coverage=[turned])
    assert "jedną ofertę rzadziej: 10,0% wobec 28,1%" in get(app, PAGE)[1]


def test_a_measure_under_its_limit_shows_its_count(publish):
    unknown = {
        "offer_lots": 11,
        "single_offer_lots": 4,
        "single_offer_share": None,
        "similar_single_offer_share": None,
    }
    _, body, _ = get(publish(buyer_outcome=[OUTCOME | unknown]), PAGE)
    first, second, *_ = _cells(body)
    assert first == ["Wpłynęła tylko jedna oferta", "4 z 11", "brak", "za mało postępowań"]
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
    assert "Za mało postępowań, żeby porównywać." in body and "<table" not in body
    for figure in ("11 z 11", "4 z 11", "0 z 11"):
        assert f'<p class="figure">{figure}</p>' in body


def test_a_buyer_without_similar_procedures_is_not_called_small(publish):
    alone = {name: None for name in OUTCOME if name.startswith("similar_")}
    # Exactly at the limit, so not too few.
    row = OUTCOME | alone | {"procedures": 20}
    _, body, _ = get(publish(buyer_outcome=[row]), PAGE)
    assert "Brak danych, z którymi można porównać." in body and "Za mało" not in body


def test_a_buyer_without_a_row_gets_one_sentence(publish):
    _, body, _ = get(publish(), PAGE)
    assert "Nie mamy wyników przetargów krajowych (BZP)" in body
    assert "<table" not in body and "Postępowania z wynikiem" not in body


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
    assert body.count("postępowania z wynikiem: 89") == 1 == body.count("postępowania z wynikiem")
    assert "Nie łączymy ich po samej nazwie" in body
    assert '<a href="/zamawiajacy" aria-current="page">' in body
    assert "&quot;&gt;&lt;i&gt;" in get(app, "/zamawiajacy", "q=%22%3E%3Ci%3E")[1]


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
    assert body.count(text.SEAT_NOTE) == 1 and "co najmniej 90% jego pozycji" in body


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
