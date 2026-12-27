"""What may come back and what a buyer purchases every year, on the buyer page."""

import re
from datetime import date, timedelta
from urllib.parse import quote

import pytest
from test_portal import BUYER, ROWS, TODAY, _publish, get

from public_spend.portal.app import Portal
from public_spend.portal.cpv import cpv_name

PAGE = f"/zamawiajacy/{BUYER}"
RATES = [
    {"reason": "over_budget", "procedures": 1000, "returned_30": 500, "returned_90": 770},
    {"reason": "no_offers", "procedures": 200, "returned_30": 80, "returned_90": 128},
    {"reason": "awarded", "procedures": 4, "returned_30": 0, "returned_90": 1},
]
ACCURACY = [
    {"test_year": 2024, "forecasts": 100, "hit_30": 50, "returned": 60},
    {"test_year": 2025, "forecasts": 300, "hit_30": 199, "returned": 250},
]
NOTHING_WAITS = "Nic teraz nie czeka na powtórkę."
NO_PURCHASES = "Nie widać tu zakupów"
NOT_ENOUGH = "Dane krajowe (BZP) nie wystarczają"
NONE_SETTLED = "W danych nie ma takiego przetargu tego zamawiającego"
SETTLED = [{"buyer_id": BUYER, "failed_procedures": 6, "returned_90": 5}]


def _open(number: int, cancelled_on: date = date(2025, 12, 2), **extra) -> dict:
    return {
        "notice_number": f"2025/BZP {number:08}/01",
        "buyer_id": BUYER,
        "cpv": "45233120-6",
        "cancelled_on": cancelled_on,
        "reason": "over_budget",
        "return_until": cancelled_on + timedelta(days=90),
        **extra,
    }


def _yearly(expected_on: date, cpv_class: str = "14210", **extra) -> dict:
    return {
        "buyer_id": BUYER,
        "cpv_class": cpv_class,
        "first_on_1": date(2023, 1, 3),
        "first_on_2": date(2024, 1, 9),
        "first_on_3": date(2025, 2, 3),
        "expected_on": expected_on,
        **extra,
    }


@pytest.fixture
def page(tmp_path):
    def build(path: str = PAGE, query: str = "", **tables) -> str:
        database = tmp_path / "portal.duckdb"
        _publish(database, ROWS | tables)
        status, body, _ = get(Portal(database, today=lambda: TODAY), path, query)
        assert status == 200
        return body

    return build


def _returns(body: str) -> str:
    return body.split("<h2>Co może wrócić</h2>")[1].split("</section>")[0]


def _purchases(body: str) -> str:
    return body.split("<h2>Kiedy ten urząd zwykle kupuje</h2>")[1].split("</section>")[0]


def _headings(section: str) -> list[str]:
    return re.findall(r'<li class="record bzp"><div><h3>(.*?)</h3>', section)


def test_the_sections_follow_the_outcomes(page):
    body = page(open_return=[_open(1)], purchase_calendar=[_yearly(date(2026, 1, 9))])
    headings = re.findall(r"<h2[^>]*>(.*?)</h2>", body)
    assert headings == [
        "Jak kończą się tu przetargi",
        "Co może wrócić",
        "Kiedy ten urząd zwykle kupuje",
        "Udzielone zamówienia",
    ]
    assert " style=" not in body and "<script" not in body


def test_the_rates_are_those_of_the_table(page):
    section = _returns(page(return_rate=RATES, buyer_return=SETTLED))
    own, national = section.split('<h3 class="list">W całej Polsce</h3>')
    # The buyer has the only large figure, and it is a count.
    assert re.findall(r'class="figure">(.*?)<', section) == ["5 z 6 wróciło w 90 dni"]
    assert "%" not in own and re.findall("<dd>(.*?)</dd>", national) == ["77%", "64%", "25%"]
    for part in (own, national):
        assert part.count("tego samego zamawiającego z tym samym kodem branży (CPV)") == 1
    assert "nie dowodzą, że to ten sam zakup" in section


@pytest.mark.parametrize("rates", [[], [row | {"procedures": 0} for row in RATES]])
def test_a_rate_without_procedures_is_missing_not_zero(page, rates):
    section = _returns(page(return_rate=rates, buyer_return=SETTLED))
    assert re.findall("<dd>(.*?)</dd>", section) == ["brak danych"] * 3


@pytest.mark.parametrize(
    ("failed", "returned", "words"),
    [
        (1, 1, "1 z 1 wrócił"),
        (1, 0, "0 z 1 wróciło"),
        (6, 3, "3 z 6 wróciły"),
        (6, 5, "5 z 6 wróciło"),
        (21, 12, "12 z 21 wróciło"),
        (30, 22, "22 z 30 wróciły"),
    ],
)
def test_the_count_of_the_buyer_agrees_in_number(page, failed, returned, words):
    row = {"buyer_id": BUYER, "failed_procedures": failed, "returned_90": returned}
    section = _returns(page(buyer_return=[row]))
    assert f'<p class="figure">{words} w 90 dni</p>' in section and NONE_SETTLED not in section


@pytest.mark.parametrize(
    "tables", [{"purchase_calendar": [_yearly(date(2026, 1, 9))]}, {"open_return": [_open(1)]}]
)
def test_a_buyer_without_settled_failures_is_told_so(page, tables):
    other = SETTLED[0] | {"buyer_id": "nip:0000000001"}
    section = _returns(page(buyer_return=[other], return_rate=RATES, **tables))
    assert 'class="figure"' not in section and section.count(NONE_SETTLED) == 1
    assert "W całej Polsce" in section and "<dd>77%</dd>" in section
    assert (NOTHING_WAITS in section) == ("open_return" not in tables)


def test_a_buyer_with_a_nip_but_no_rows_gets_one_sentence_for_both(page):
    others = {
        "buyer_return": [SETTLED[0] | {"buyer_id": "nip:0000000001"}],
        "open_return": [_open(1, buyer_id="nip:0000000001")],
        "purchase_calendar": [_yearly(date(2026, 1, 9), buyer_id="nip:0000000001")],
    }
    body = page(return_rate=RATES, calendar_accuracy=ACCURACY, **others)
    assert body.count(NOT_ENOUGH) == 1 and "nie podają numeru NIP" not in body
    assert "Co może wrócić" not in body and "Kiedy ten urząd" not in body


def test_an_open_return_names_its_purchase_reason_and_end(page):
    section = _returns(page(open_return=[_open(1), _open(2, reason="no_offers")]))
    assert _headings(section) == [cpv_name("45233120")] * 2
    assert "Unieważniono 02.12.2025" in section and "Może wrócić do 02.03.2026" in section
    assert "oferty przekroczyły budżet" in section and "nikt nie złożył oferty" in section
    assert "kod branży (CPV) 45233120-6" in section
    assert "notice-details/" + quote("2025/BZP 00000001/01", safe="") in section
    assert "To opis przeszłości: dane BZP sięgają 01.12.2025" in section
    assert NOTHING_WAITS not in section


def test_open_returns_past_their_end_or_of_others_are_left_out(page):
    rows = [
        _open(1, return_until=TODAY),
        _open(2, return_until=TODAY - timedelta(days=1)),
        _open(3, buyer_id="nip:0000000001"),
    ]
    section = _returns(page(open_return=rows))
    assert re.findall(r"Ogłoszenie BZP 2025/BZP (\d+)", section) == ["00000001"]


def test_only_passed_open_returns_read_as_nothing_waiting(page):
    section = _returns(page(open_return=[_open(1, return_until=TODAY - timedelta(days=1))]))
    assert NOTHING_WAITS in section and "record" not in section
    assert "dane BZP sięgają 01.12.2025" in section


def test_open_returns_are_paged_newest_first(page):
    rows = [_open(n, date(2025, 12, 1) + timedelta(days=n)) for n in range(1, 28)]
    first = _returns(page(open_return=rows))
    numbers = re.findall(r"Ogłoszenie BZP 2025/BZP (\d+)", first)
    assert [int(n) for n in numbers] == list(range(27, 2, -1))
    assert "Strona 1 z 2" in first and "p=2#p" in first and 'id="p"' in first


def test_the_pages_of_one_list_keep_those_of_the_others(page):
    rows = [_open(n) for n in range(1, 28)]
    last = page(query="u=2&d=3&p=2", open_return=rows)
    assert _returns(last).count('class="record bzp"') == 2
    assert "?u=2&amp;d=3&amp;p=1#p" in last and "?u=1&amp;d=3&amp;p=2#u" in last


def test_unknown_and_missing_codes_are_said_and_escaped(page):
    rows = [_open(1, cpv="<b>9"), _open(2, cpv=None)]
    calendar = [_yearly(date(2026, 1, 9), "<i>")]
    body = page(open_return=rows, purchase_calendar=calendar)
    assert _headings(_returns(body)) == ["Kod branży spoza słownika", "Przedmiot nieznany"]
    assert "kod branży (CPV) &lt;b&gt;9" in body
    assert "bez kodu branży (CPV) nie da się sprawdzić" in body
    assert _headings(_purchases(body)) == ["Kod branży (CPV) &lt;i&gt;"]
    assert "<b>" not in body and "<i>" not in body


def test_the_calendar_lists_days_in_order_with_their_range(page):
    rows = [_yearly(date(2026, 8, 21), "09110"), _yearly(date(2026, 1, 9))]
    section = _purchases(page(purchase_calendar=rows, calendar_accuracy=ACCURACY))
    assert _headings(section) == [cpv_name("14210"), cpv_name("09110")]
    assert "około 9 stycznia 2026" in section and "między 10 grudnia a 8 lutego" in section
    days = "<span>03.01.2023</span><span>09.01.2024</span><span>03.02.2025</span>"
    assert days in section
    assert "W 2025 r. takie przewidywanie trafiło w 66 przypadkach na 100" in section
    assert "To nie jest zapowiedź urzędu." in section
    assert "Trzy daty to pierwsze ogłoszenia" in section
    assert "nie dowodzi, że to ten sam zakup" in section


@pytest.mark.parametrize(
    ("expected_on", "around", "between"),
    [
        (date(2026, 12, 15), "15 grudnia 2026", "15 listopada a 14 stycznia"),
        (date(2028, 2, 29), "29 lutego 2028", "30 stycznia a 30 marca"),
    ],
)
def test_a_range_crosses_a_year_and_a_leap_day(page, expected_on, around, between):
    section = _purchases(page(purchase_calendar=[_yearly(expected_on)]))
    assert f"około {around}<" in section and f"między {between}<" in section


def test_a_forecast_is_dropped_the_day_after_its_range(page):
    last, passed = (TODAY - timedelta(days=n) for n in (30, 31))
    section = _purchases(page(purchase_calendar=[_yearly(last), _yearly(passed, "09110")]))
    assert _headings(section) == [cpv_name("14210")]


def test_a_buyer_without_yearly_purchases_gets_one_sentence(page):
    section = _purchases(page(calendar_accuracy=ACCURACY, buyer_return=SETTLED))
    assert NO_PURCHASES in section and section.count("<p") == 1 and "2025" not in section


@pytest.mark.parametrize(
    ("last_date", "unfinished"), [(date(2025, 12, 1), True), (date(2025, 12, 31), False)]
)
def test_the_accuracy_of_an_unfinished_year_is_marked(page, last_date, unfinished):
    status = [row | {"last_date": last_date} for row in ROWS["source_status"]]
    tables = {"calendar_accuracy": ACCURACY, "purchase_calendar": [_yearly(date(2026, 1, 9))]}
    section = _purchases(page(source_status=status, **tables))
    caveat = ", więc wynik za 2025 r. może jeszcze wzrosnąć" if unfinished else ""
    assert f"<li>Dane BZP sięgają {last_date:%d.%m.%Y}{caveat}.</li>" in section


@pytest.mark.parametrize(
    "accuracy", [[], [{"test_year": 2025, "forecasts": 0, "hit_30": 0, "returned": 0}]]
)
def test_the_calendar_stands_without_a_measured_accuracy(page, accuracy):
    rows = [_yearly(date(2026, 1, 9))]
    section = _purchases(page(purchase_calendar=rows, calendar_accuracy=accuracy))
    assert "przewidywanie trafiło" not in section and len(_headings(section)) == 1


def test_a_single_hit_in_a_hundred_is_singular(page):
    accuracy = [{"test_year": 2025, "forecasts": 100, "hit_30": 1, "returned": 1}]
    rows = [_yearly(date(2026, 1, 9))]
    assert "trafiło w 1 przypadku na 100" in page(
        purchase_calendar=rows, calendar_accuracy=accuracy
    )


@pytest.mark.parametrize("buyer_id", ["regon:990000000", "name:ab"])
def test_a_buyer_without_a_nip_gets_one_sentence_for_both(page, buyer_id):
    buyers = [{"buyer_id": buyer_id, "name": "Gmina Testowa", "awards": 0}]
    body = page(f"/zamawiajacy/{buyer_id}", buyer=buyers, return_rate=RATES)
    assert body.count("Ogłoszenia nie podają numeru NIP tego zamawiającego") == 1
    assert "Co może wrócić" not in body and "Kiedy ten urząd" not in body
    assert NOT_ENOUGH not in body


def test_an_empty_database_has_no_buyer_page_and_a_data_page(tmp_path):
    path = tmp_path / "portal.duckdb"
    _publish(path, {})
    app = Portal(path, today=lambda: TODAY)
    assert get(app, PAGE)[0] == 404
    assert get(app, "/dane")[0] == 200


def test_the_data_page_explains_the_rules_and_names_the_cpv_source(page):
    body = page("/dane")
    assert "od 7 dni przed wynikiem do 90 dni po nim" in body
    assert "mogą być trochę za dobre" in body
    assert "Nazwy kodów CPV: Urząd Publikacji Unii Europejskiej, eForms SDK, CC BY 4.0" in body
    assert 'href="https://github.com/OP-TED/eForms-SDK"' in body


def test_cpv_names_cover_codes_and_classes():
    assert cpv_name("45233120-6") == cpv_name("45233120") is not None
    assert cpv_name("14210") == cpv_name("14210000-6") is not None
    assert cpv_name(None) is None and cpv_name("") is None and cpv_name("99999999-9") is None
