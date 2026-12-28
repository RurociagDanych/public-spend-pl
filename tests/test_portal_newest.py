"""The page of the newest awards and failed tenders of all buyers."""

import re
from datetime import date, timedelta
from html import unescape
from urllib.parse import urlencode

import duckdb
import pytest
from test_portal import BUYER, KRS, ROWS, TODAY, _award, _publish, get
from test_portal_forecasts import _open

from public_spend.portal import text
from public_spend.portal.app import MAX_QUERY_STRING, Portal
from public_spend.portal.branches import BRANCHES
from public_spend.portal.cpv import cpv_name
from public_spend.portal.newest import MAX_TYPED
from public_spend.portal.regions import REGIONS, region
from public_spend.portal.search import _FOLDED
from public_spend.portal.style import CSS
from public_spend.portal.words import Words, fold
from public_spend.privacy import MASKED
from public_spend.privacy.values import voivodeship

PATH = "/najnowsze"
OTHER = "nip:0000000001"
LAST = date(2026, 1, 5)
ROADS, DESIGN, FOOD = "45233120-6", "71320000-7", "15000000-8"
BUYERS = [
    {"buyer_id": BUYER, "name": "Gmina Testowa", "awards": 5},
    {"buyer_id": OTHER, "name": "Szpital <Testowy>", "awards": 2},
    {"buyer_id": "masked", "name": MASKED, "awards": 9},
]
MARK = "ten urząd udzielił już potem zamówienia pod tym samym kodem ({}), więc ten zakup mógł się"


@pytest.fixture
def page(tmp_path):
    published = []

    def build(query: str = "", contractors: bool = False, path: str = PATH, **tables) -> str:
        # Writing a file is the slow part, so requests over the same tables share one.
        if tables not in published:
            published.append(tables)
            _publish(tmp_path / f"{len(published)}.duckdb", ROWS | {"buyer": BUYERS} | tables)
        database = tmp_path / f"{published.index(tables) + 1}.duckdb"
        app = Portal(database, today=lambda: TODAY, contractors=contractors)
        status, body, _ = get(app, path, query)
        assert status == 200
        return unescape(body)

    return build


def _lot(notice: int, lot: int, value: int, cpv: str | None = ROADS, **extra) -> dict:
    row = {"notice_number": f"{notice}-2026", "lot_number": lot, "cpv": cpv}
    return _award(notice * 100 + lot, value, value, **row) | extra


def _uncounted(notice: int, lot: int, status: str, value: int | None = 900) -> dict:
    changed = {"value": value, "summable_value": None, "value_status": status}
    return _lot(notice, lot, 0) | changed


def _numbers(body: str) -> list[int]:
    return [int(n) for n in re.findall(r"Ogłoszenie TED (\d+)-2026<", body)]


def _returned(body: str) -> list[int]:
    return [int(n) for n in re.findall(r"Ogłoszenie BZP 2025/BZP (\d+)/01<", body)]


def _headings(body: str) -> list[str]:
    return re.findall(r'<li class="record \w+"><div><h3>(.*?)</h3>', body)


def _amounts(body: str) -> list[str]:
    return re.findall(r'<p class="amount">(.*?)</p>', body)


def _counts(body: str, name: str = "b") -> dict[str, int]:
    found = re.findall(rf'name="{name}" value="([^"]+)"[^>]*>[^<]*<span>(\d+)</span>', body)
    return {value: int(count) for value, count in found if count != "0"}


def test_an_entry_is_a_whole_notice_of_a_buyer(page):
    awards = [
        _lot(1, 1, 100),
        _lot(1, 2, 250, DESIGN),
        _uncounted(1, 2, "joint_partner", None) | {"cpv": DESIGN},
        _lot(2, 1, 70, FOOD, buyer_id=OTHER, source="bzp"),
    ]
    body = page(award=awards)
    assert _headings(body) == [f"{cpv_name(DESIGN)} i inne", cpv_name(FOOD)]
    assert _amounts(body) == ["350,00 zł", "70,00 zł"]
    assert "<span>2 części</span>" in body and "1 część" not in body
    assert f'<a href="/zamawiajacy/{BUYER}">Gmina Testowa</a>' in body
    assert "<span>TED (duże przetargi ogłaszane w całej UE)</span>" in body
    assert "<span>BZP (krajowe przetargi)</span>" in body
    assert "https://ted.europa.eu/pl/notice/-/detail/1-2026" in body
    assert "2 ogłoszenia</h2>" in body and 'class="status"' not in body
    assert "Najnowszy dzień w danych: 05.01.2026" in body


def test_amounts_outside_the_totals_are_marked(page):
    awards = [
        _lot(1, 1, 100),
        _uncounted(1, 2, "framework"),
        _uncounted(2, 1, "no_value", None),
        _uncounted(3, 1, "framework"),
    ]
    body = page(award=awards)
    assert _numbers(body) == [1, 2, 3]
    assert _amounts(body) == ["100,00 zł", "bez kwoty", "bez kwoty"]
    assert re.findall(r'<p class="status">(.*?)</p>', body) == [
        "bez części kwot z ogłoszenia",
        "kwota jest w ogłoszeniu, ale może nie być wydatkiem",
    ]


def test_currencies_are_never_added(page):
    awards = [
        _lot(1, 1, 100),
        _lot(1, 2, 9000, DESIGN, currency="EUR"),
        _lot(2, 1, 2_000_000, currency="EUR"),
        _lot(2, 2, 1, currency="EUR"),
    ]
    body = page(award=awards)
    assert _amounts(body) == ["100,00 zł", "2 000 001,00 EUR"]
    assert _headings(body)[0] == f"{cpv_name(ROADS)} i inne"
    assert body.count("bez części kwot z ogłoszenia") == 1
    assert "Nic nie pasuje" in page("od=100000", award=awards)


def test_every_amount_enters_exactly_one_entry(page):
    awards = [
        # Two buyers of one notice, then lots without a number, then rows without a notice number.
        *(_lot(1, 1, 100), _lot(1, 2, 50, buyer_id=OTHER)),
        *(_lot(2, 1, 30, lot_number=None), _lot(2, 2, 40, lot_number=None)),
        *(_lot(3, 1, 20, notice_number=None), _lot(4, 1, 10, notice_number=None)),
    ]
    body = page(award=awards)
    assert _amounts(body) == ["100,00 zł", "70,00 zł", "50,00 zł", "20,00 zł", "10,00 zł"]
    assert _numbers(body) == [1, 2, 1] and body.count("Ogłoszenie bez numeru") == 2
    assert " części</span>" not in body


def test_days_have_headings_and_the_largest_amount_first(page):
    earlier = LAST - timedelta(days=1)
    awards = [_lot(1, 1, 5, published_on=earlier), _lot(2, 1, 10), _lot(3, 1, 20), _lot(4, 1, 10)]
    body = page(award=awards)
    assert _numbers(body) == [3, 2, 4, 1]
    days = re.findall(r'<h3 class="list">(.*?)</h3>', body)
    assert days == ["5 stycznia 2026, poniedziałek", "4 stycznia 2026, niedziela"]


@pytest.mark.parametrize(
    ("query", "found"), [("dni=3", [1, 2]), ("", [1, 2, 3, 4]), ("dni=30", [1, 2, 3, 4, 5, 6])]
)
def test_the_period_counts_back_from_the_newest_day_of_the_data(page, query, found):
    # The data ended long before the day of the visit.
    last = date(2025, 3, 10)
    ages = enumerate((0, 2, 3, 6, 7, 29, 30), start=1)
    awards = [_lot(n, 1, 10, published_on=last - timedelta(days=age)) for n, age in ages]
    assert _numbers(page(query, award=awards)) == found


@pytest.mark.parametrize(
    ("query", "found"),
    [("", [4, 3, 2, 1]), ("od=100000", [4, 3, 2]), ("od=1000000", [4, 3]), ("od=10000000", [4])],
)
def test_the_minimum_applies_to_the_whole_notice(page, query, found):
    awards = [
        _lot(1, 1, 99_999),
        *(_lot(2, lot, 50_000) for lot in (1, 2)),
        _lot(3, 1, 1_000_000),
        _lot(4, 1, 10_000_000),
    ]
    assert _numbers(page(query, award=awards)) == found


def test_several_categories_find_a_notice_by_any_with_its_whole_amount(page):
    awards = [
        *(_lot(1, 1, 100), _lot(1, 2, 250, DESIGN)),
        *(_lot(2, 1, 70, FOOD), _lot(3, 1, 60, "33000000-0"), _lot(4, 1, 50, None)),
    ]
    assert _numbers(page(award=awards)) == [1, 2, 3, 4]
    body = page("b=45&b=15", award=awards)
    assert _numbers(body) == [1, 2] and _amounts(body) == ["350,00 zł", "70,00 zł"]
    # The counts ignore the chosen categories, and only them.
    assert _counts(body) == {"45": 1, "71": 1, "15": 1, "33": 1}
    assert _counts(page("b=45&od=100000", award=awards)) == {}
    assert "</strong>Roboty budowlane i Żywność</summary>" in body and "<details>" in body
    assert f'<a href="{PATH}?b=15" aria-label="Usuń branżę: Roboty budowlane">' in body
    assert f'<a href="{PATH}">wyczyść</a>' in body
    assert f'<a href="{PATH}?widok=wroci&b=45&b=15">Może wrócić</a>' in body
    assert "</strong>wybrane: 3</summary>" in page("b=45&b=15&b=71", award=awards)
    plain = page(award=awards)
    assert "</strong>wszystkie</summary>" in plain and "wyczyść" not in plain


def test_a_category_without_entries_can_still_be_chosen(page):
    # The same form can change the period or the amount, and then the category may have entries.
    body = page("b=03", award=[_lot(1, 1, 5)])
    assert 'value="03" checked="">' in body and 'value="45">' in body
    assert 'value="15">Żywność<span>0</span>' in body and "disabled" not in body
    assert "Nic nie pasuje do tych filtrów." in body and "mniejszą liczbą filtrów" in body


def test_categories_follow_the_polish_alphabet():
    names = list(BRANCHES.names.values())
    assert len(names) == 45 and names[0] == "Administracja publiczna"
    assert names[-2:] == ["Zieleń i usługi leśne", "Żywność"]
    assert names.index("Sprzęt telekomunikacyjny") < names.index("Szkolenia i edukacja")
    # A division without a name could be neither chosen nor counted.
    known = {f"{number:02}" for number in range(100) if cpv_name(f"{number:02}000000")}
    assert set(BRANCHES.names) == known


def test_voivodeships_follow_the_polish_alphabet_with_the_unknown_last():
    names = list(REGIONS.names.values())
    assert len(names) == 17 and names[-1] == "nieznane"
    assert names[2:7] == ["lubelskie", "lubuskie", "łódzkie", "małopolskie", "mazowieckie"]
    assert names[10:13] == ["pomorskie", "śląskie", "świętokrzyskie"]
    # The spelling is that of the filter, whose values the marts hold.
    assert [voivodeship(name) for name in names[:-1]] == names[:-1]
    assert [region(name) for name in names[:-1]] == list(REGIONS.names)[:-1]
    assert all(re.fullmatch("[a-z-]+", value) for value in REGIONS.names)
    assert region(None) == "brak"


REGIONAL = [
    _lot(1, 1, 90, buyer_voivodeship="śląskie"),
    _lot(2, 1, 80, FOOD, buyer_voivodeship="śląskie"),
    _lot(3, 1, 70, FOOD, buyer_voivodeship="łódzkie", buyer_id=OTHER),
    _lot(4, 1, 60, DESIGN),
]


@pytest.mark.parametrize("contractors", [False, True])
def test_several_voivodeships_find_entries_of_any(page, contractors):
    def numbers(query: str) -> list[int]:
        return _numbers(page(query, contractors, award=REGIONAL))

    assert numbers("w=slaskie") == [1, 2] and numbers("w=slaskie&w=lodzkie") == [1, 2, 3]
    assert numbers("w=brak") == [4] and numbers("w=brak&w=lodzkie") == [3, 4]
    assert numbers("w=slaskie&b=15") == [2] and numbers("w=opolskie") == []


def test_each_count_follows_the_other_filters_only(page):
    plain = page(award=REGIONAL)
    assert _counts(plain, "w") == {"lodzkie": 1, "slaskie": 2, "brak": 1}
    body = page("w=slaskie&b=15", award=REGIONAL)
    assert _counts(body, "w") == {"lodzkie": 1, "slaskie": 1}
    assert _counts(body) == {"45": 1, "15": 1}
    assert _counts(page("w=slaskie&od=100000", award=REGIONAL), "w") == {}


def test_chosen_voivodeships_are_named_linked_and_kept_by_the_views(page):
    body = page("w=brak&w=lodzkie&b=15", award=REGIONAL)
    assert "<strong>Województwo: </strong>łódzkie i nieznane</summary>" in body
    assert f'<a href="{PATH}?b=15&w=brak" aria-label="Usuń województwo: łódzkie">' in body
    assert ">woj. łódzkie ×</a>" in body and ">woj. nieznane ×</a>" in body
    assert f'<a href="{PATH}?w=lodzkie&w=brak" aria-label="Usuń branżę: Żywność">' in body
    assert f'<a href="{PATH}">wyczyść</a>' in body
    assert f'<a href="{PATH}?widok=wroci&b=15&w=lodzkie&w=brak">Może wrócić</a>' in body
    assert "bez branży, województwa lub kwoty" in page("w=opolskie", award=REGIONAL)


@pytest.mark.parametrize("contractors", [False, True])
@pytest.mark.parametrize("view", ["udzielone", "wroci"])
def test_an_entry_shows_its_voivodeship_and_the_town_of_its_buyer(page, contractors, view):
    buyers = [
        BUYERS[0] | {"locality": "Miasto <Testowe>", "voivodeship": "opolskie"},
        *BUYERS[1:],
    ]
    # The first notice is of a branch in another voivodeship than its buyer.
    awards = [_lot(1, 1, 9, buyer_voivodeship="lubuskie"), _lot(2, 1, 8, buyer_id=OTHER)]
    returns = [_open(1, buyer_voivodeship="lubuskie"), _open(2, buyer_id=OTHER)]
    tables = {"buyer": buyers, "award": awards, "open_return": returns}
    body = page(f"widok={view}", contractors, **tables)
    assert "Gmina Testowa</a>, Miasto <Testowe></span><span>woj. lubuskie</span>" in body
    # An unknown one is left out of the entry; the filter still finds it.
    assert "Szpital <Testowy></a></span><span>" in body and "województwo nieznane" not in body
    assert "woj. opolskie" not in body and body.count(text.SEAT_NOTE) == 1
    one = page(f"widok={view}&w=lubuskie", contractors, **tables)
    assert (_numbers(one), _returned(one)) == (([1], []) if view == "udzielone" else ([], [1]))
    assert _counts(one, "w") == {"lubuskie": 1, "brak": 1}


@pytest.mark.parametrize("contractors", [False, True])
@pytest.mark.parametrize("view", ["udzielone", "wroci"])
def test_neither_contractors_nor_masked_buyers_are_shown(page, contractors, view):
    awards = [
        _lot(1, 1, 5, winner_name="Alfa Zwycięska"),
        _lot(2, 1, 6, FOOD, buyer_id="masked"),
        _lot(3, 1, 7, winner_name=MASKED, winner_krs=None),
    ]
    returns = [_open(1), _open(2, buyer_id="masked", cpv=FOOD)]
    body = page(f"widok={view}", contractors, award=awards, open_return=returns)
    assert (_numbers(body), _returned(body)) == (([3, 1], []) if view == "udzielone" else ([], [1]))
    for word in ("Alfa", KRS, MASKED, text.MASKED_NAME, "/zamawiajacy/masked"):
        assert word not in body
    assert _counts(body) == {"45": 2 if view == "udzielone" else 1}
    links = re.findall(r'<a href="([^"]+)"', body.split("<nav")[1])
    assert links[:2] == ["/", PATH]


def test_open_returns_of_all_buyers_newest_first(page):
    rows = [
        _open(1, date(2025, 12, 1)),
        _open(2, date(2025, 12, 3), reason="no_offers", buyer_id=OTHER),
        _open(3, date(2025, 12, 2), cpv=None),
        _open(4, return_until=TODAY - timedelta(days=1)),
        _open(5, date(2025, 11, 1), return_until=TODAY),
    ]
    body = page("widok=wroci", award=[], open_return=rows)
    assert _returned(body) == [2, 3, 1, 5]
    assert _headings(body)[:2] == [cpv_name(ROADS), "Przedmiot nieznany"]
    assert "unieważniony 03.12.2025" in body and "4 unieważnione przetargi</h2>" in body
    assert "Może wrócić do 03.03.2026" in body and "zwykle" not in body
    assert "Szpital <Testowy>" in body and "nikt nie złożył oferty" in body
    one = page("widok=wroci&powod=no_offers", open_return=rows)
    assert _returned(one) == [2] and "1 unieważniony przetarg</h2>" in one
    many = page("widok=wroci", open_return=[_open(n) for n in range(1, 6)])
    assert "5 unieważnionych przetargów</h2>" in many
    assert _returned(page("widok=wroci&powod=over_budget", open_return=rows)) == [3, 1, 5]
    assert _returned(page("widok=wroci&b=45", open_return=rows)) == [2, 1, 5]


@pytest.mark.parametrize("path", [PATH, f"/zamawiajacy/{BUYER}"])
def test_a_later_award_under_the_same_code_is_marked_and_stands_last(page, path):
    day = date(2025, 12, 2)
    returns = [
        _open(1, date(2025, 12, 4)),
        *(_open(2, day, cpv=DESIGN), _open(3, day, cpv=FOOD), _open(4, day, cpv="33000000-0")),
        _open(5, day, cpv=None),
    ]
    awards = [
        # The code without its check digit is the same code; the first later day is named.
        _lot(1, 1, 5, "45233120", published_on=date(2025, 12, 9)),
        _lot(2, 1, 5, published_on=date(2025, 12, 6)),
        _lot(3, 1, 5, published_on=date(2025, 12, 1)),
        # The same day, an earlier day, another code, another buyer and no code.
        _lot(4, 1, 5, DESIGN, published_on=day),
        _lot(5, 1, 5, FOOD, published_on=day - timedelta(days=1)),
        _lot(6, 1, 5, "33100000-1", published_on=date(2025, 12, 9)),
        _lot(7, 1, 5, "33000000-0", published_on=date(2025, 12, 9), buyer_id=OTHER),
        _lot(8, 1, 5, None, published_on=date(2025, 12, 9)),
    ]
    body = page("widok=wroci", path=path, award=awards, open_return=returns)
    assert _returned(body) == [2, 3, 4, 5, 1]
    assert body.count("udzielił już potem") == 1 and MARK.format("06.12.2025") in body


@pytest.mark.parametrize("path", [PATH, f"/zamawiajacy/{BUYER}"])
def test_what_may_be_bought_already_has_a_heading_on_each_of_its_pages(page, path):
    heading = '<h3 class="list">Ten zakup mógł się już odbyć</h3>'
    name = "s" if path == PATH else "p"

    def pages(waiting: int, bought: int) -> list[str]:
        returns = [_open(n, cpv=DESIGN) for n in range(waiting)]
        returns += [_open(100 + n) for n in range(bought)]
        award = _lot(1, 1, 5, published_on=date(2025, 12, 9))
        tables = {"award": [award], "open_return": returns}
        return [page(f"widok=wroci&{name}={n}", path=path, **tables) for n in (1, 2)]

    first, second = pages(24, 27)
    assert first.count(heading) == second.count(heading) == 1
    # The last row of the first page is the first one of the group.
    assert len(_returned(first.split(heading)[1])) == 1 and len(_returned(first)) == 25
    assert _returned(second.split(heading)[0]) == [] and len(_returned(second)) == 25
    first, second = pages(25, 1)
    assert heading not in first and _returned(second.split(heading)[1]) == [100]


def test_entries_without_a_voivodeship_are_counted_and_linked(page):
    awards = [*REGIONAL, *(_lot(n, 1, 5, DESIGN) for n in range(5, 9))]
    body = page("w=slaskie&dni=30", award=awards)
    link = f'<a href="{PATH}?dni=30&w=slaskie&w=brak">Pokaż także te</a>'
    assert f"Kolejne 5 ogłoszeń nie ma województwa. {link}</p>" in body
    assert body.index("2 ogłoszenia</h2>") < body.index("Kolejne 5") < body.index("<h3")
    # The other filters apply, also when nothing else is left.
    one = page("w=slaskie&b=71&od=100000", award=[*awards, _lot(9, 1, 100_000, DESIGN)])
    assert "Kolejne 1 ogłoszenie nie ma województwa. " in one and "Pokaż także to</a>" in one
    assert "Nic nie pasuje do tych filtrów." in one
    for query in ("", "b=71", "w=slaskie&w=brak", "w=slaskie&b=15"):
        assert "Pokaż także" not in page(query, award=awards)


@pytest.mark.parametrize(
    ("count", "words"),
    [
        (1, "Kolejny 1 unieważniony przetarg nie ma województwa. "),
        (2, "Kolejne 2 unieważnione przetargi nie mają województwa. "),
        (5, "Kolejne 5 unieważnionych przetargów nie ma województwa. "),
    ],
)
def test_returns_without_a_voivodeship_are_counted_too(page, count, words):
    body = page("widok=wroci&w=slaskie", open_return=[_open(n) for n in range(count)])
    shown = "ten" if count == 1 else "te"
    link = f'<a href="{PATH}?widok=wroci&w=slaskie&w=brak">Pokaż także {shown}</a>'
    assert words + link in body


def test_the_other_view_carries_the_filters_without_using_them(page):
    tables = {"award": [_lot(1, 1, 5)], "open_return": [_open(1)]}
    awards = page("dni=30&od=100000&powod=no_offers", **tables)
    there = f"{PATH}?widok=wroci&dni=30&od=100000&powod=no_offers"
    assert f'<a href="{there}">Może wrócić</a>' in awards
    assert '<input type="hidden" name="powod" value="no_offers">' in awards
    assert "Nic nie pasuje" in awards
    returns = page("widok=wroci&dni=30&od=100000", **tables)
    assert _returned(returns) == [1] and 'class="chips"' not in returns
    assert f'<a href="{PATH}?dni=30&od=100000">Udzielone zamówienia</a>' in returns
    # The form keeps them as well.
    for name, value in (("widok", "wroci"), ("dni", "30"), ("od", "100000")):
        assert returns.count(f'<input type="hidden" name="{name}" value="{value}">') == 1
    assert _numbers(page("powod=no_offers", **tables)) == [1]


def test_clearing_drops_the_carried_filters_and_keeps_the_visible_ones(page):
    query = "b=45&w=slaskie&dni=30&od=100000&powod=no_offers"
    assert f'<a href="{PATH}?dni=30&od=100000">wyczyść</a>' in page(query)
    returns = page(f"widok=wroci&{query}")
    assert f'<a href="{PATH}?widok=wroci&powod=no_offers">wyczyść</a>' in returns


def test_the_town_follows_the_name_of_its_buyer_as_one_text():
    # An inline block of two lines would push the comma and the town to a line of their own.
    rules = re.findall(r"\.facts a \{([^}]*)\}", CSS)
    assert rules and not any("inline-block" in rule for rule in rules)


def test_paging_keeps_every_filter(page):
    awards = [_lot(n, 1, 200_000 + n, (ROADS, FOOD)[n % 2]) for n in range(1, 31)]
    first = page("w=brak&w=slaskie&b=45&b=15&dni=30&od=100000", award=awards)
    assert "30 ogłoszeń</h2>" in first and "Strona 1 z 2" in first
    link = re.search(r'<a href="/najnowsze\?([^"#]+)#s">Następna', first)[1]
    assert link == "dni=30&od=100000&b=45&b=15&w=slaskie&w=brak&s=2" and 'id="s"' in first
    second = page(link, award=awards)
    assert _numbers(first) + _numbers(second) == list(range(30, 0, -1))
    assert "Strona 2 z 2" in page(link.replace("s=2", "s=999"), award=awards)


@pytest.mark.parametrize(
    "query",
    [
        "widok=x&dni=8&od=5&powod=y&b=99&s=0",
        "dni=-3&od=1e9&b=4&b=455&b=ab&s=-1",
        "dni=%00&od=%27+or+1%3D1+--&b=%27&b=%D9%A4%D9%A5&s=x",
        "dni=&od=&b=&w=&widok=&s=&%FF=%FF&&&=",
        "w=%C5%9Bl%C4%85skie&w=SLASKIE&w=nieznane&w=slaskie%00&w=%27",
    ],
)
def test_malformed_parameters_fall_back_to_the_defaults(page, query):
    awards = [_lot(1, 1, 5), _lot(2, 1, 9, published_on=LAST - timedelta(days=8))]
    assert page(query, award=awards) == page(award=awards)


@pytest.mark.parametrize("letter", ["a", "ż", "€", "\N{GRINNING FACE}"])
def test_every_choice_fits_in_one_address(page, letter):
    # A field counts its length in UTF-16 units.
    typed = letter * (MAX_TYPED * 2 // len(letter.encode("utf-16-le")))
    ticked = [f"{c.parameter}={value}" for c in (BRANCHES, REGIONS) for value in c.names]
    chosen = ["widok=udzielone&dni=30&od=10000000&powod=over_budget", *ticked]
    query = "&".join([*chosen, urlencode({"q": typed})])
    assert len(query) + len("&s=100000") < MAX_QUERY_STRING
    body = page(query, award=[_lot(1, 1, 5)])
    assert "wybrane: 45" in body and "wybrane: 17" in body and f'value="{typed}"' in body


NAMED = {
    "buyer": [
        {"buyer_id": BUYER, "name": "Zarząd Dróg w Olsztynie", "awards": 1},
        {
            **{"buyer_id": OTHER, "name": "Szkoła Podstawowa <nr 5>", "awards": 1},
            "locality": "Olsztyn",
        },
        {"buyer_id": "masked", "name": MASKED, "awards": 9},
    ],
    "award": [
        _lot(1, 1, 90, FOOD, buyer_voivodeship="śląskie"),
        *(_lot(2, 1, 80, buyer_id=OTHER), _lot(2, 2, 70, DESIGN, buyer_id=OTHER)),
        _lot(3, 1, 60, None, buyer_id=OTHER, buyer_voivodeship="łódzkie"),
        _lot(4, 1, 50, buyer_id="masked"),
    ],
    "open_return": [
        _open(1, cpv=FOOD, buyer_voivodeship="śląskie"),
        _open(2, buyer_id=OTHER),
        _open(3, cpv=None, buyer_id=OTHER, buyer_voivodeship="łódzkie"),
        _open(4, buyer_id="masked"),
    ],
}


@pytest.mark.parametrize("contractors", [False, True])
@pytest.mark.parametrize("view", ["udzielone", "wroci"])
def test_every_word_stands_in_the_buyer_its_town_or_the_branch(page, contractors, view):
    cases = [
        *(("SZKOLA", [2, 3]), ("szko", [2, 3]), ("  dróg ", [1, 2]), ("drogi", [1, 2])),
        # One word in the buyer and the other in the code, in any order and with signs around.
        *(("żywność, dróg", [1]), ("dróg szkoła", [2]), ("nr szkoła", [2, 3])),
        # The town stands beside the buyer, so it counts as well, inflected too.
        *(("olsztyn", [1, 2, 3]), ("szkoła Olsztynie", [2, 3]), ("drogi w Olsztynie", [1, 2])),
        *(("szkoła muzeum", []), ("Olsztyn muzeum", [])),
        # Neither patterns nor masked buyers nor contractors are found.
        *(("s.koła", []), ("sz%oła", []), (MASKED, []), ("Alfa", []), ("Testowa", [])),
        # Nothing long enough is no filter.
        *(("", [1, 2, 3]), ("sz", [1, 2, 3]), ("-- . ()", [1, 2, 3])),
    ]
    for typed, found in cases:
        body = page(urlencode({"widok": view, "q": typed}), contractors, **NAMED)
        shown = _numbers(body) if view == "udzielone" else _returned(body)
        assert sorted(shown) == found and "/zamawiajacy/masked" not in body, typed


def test_a_word_finds_a_notice_by_any_of_its_codes(page):
    for typed in ("inzynier", "dróg", "dróg inżynier"):
        body = page(urlencode({"q": typed, "b": "71"}), **NAMED)
        assert _numbers(body) == [2] and _amounts(body) == ["150,00 zł"]


@pytest.mark.parametrize(
    ("typed", "name", "found"),
    [
        *(("drogi", "Budowa dróg", True), ("drogi", "Roboty drogowe", True)),
        *(("drogowe", "Budowa dróg", True), ("drogi", "Znaków drogowych", True)),
        *(("szkoły", "SZKOŁA", True), ("szkoły", "Zespół Szkół", True)),
        *(("Olsztynie", "Gmina Olsztyn", True), ("mosty", "Budowa mostów", True)),
        *(("szpitala", "Szpital", True), ("budowlane", "robót budowlanych", True)),
        # The shorter form starts a word, and only a short ending may follow.
        *(("porty", "Usługi transportowe", False), ("szyny", "Maszyny", True)),
        *(("farmy", "Produkty farmaceutyczne", False), ("windy", "Windsurfing", False)),
        ("szkoły", "Szkolenia", False),
        # What the rule misses: a changed stem, a consonant at the end, a word of four letters.
        *(("drogach", "Budowa dróg", False), ("budynki", "Budynek", False)),
        *(("wody", "Woda", False), ("remontów", "Remont", False)),
        # Digits, signs inside a word and other alphabets.
        *(("bielsko-biała", "BIELSKO-BIAŁA", True), ("3-maja", "Szkoła im. 3-Maja", True)),
        *(("o'neill", "O'Neill", True), ("a.b", "axb", False), ("київ", "КИЇВ", True)),
    ],
)
def test_a_word_also_finds_its_other_short_endings(typed, name, found):
    assert Words.read(typed).matcher()([name]) is found


def test_names_are_folded_as_in_the_tables():
    letters = "ĄĆĘŁŃÓŚŹŻ ąćęłńóśźż Üé"
    found = duckdb.execute(f"select {_FOLDED.format('?')}", [letters]).fetchone()[0]
    assert fold(letters) == found == "acelnoszz acelnoszz ue"


def test_a_repeated_word_counts_once():
    words = Words.read("Szkoła szkola, SZKOŁA a A, aaa bbb ccc ddd eee fff")
    assert words.used == ("Szkoła", "aaa", "bbb", "ccc", "ddd", "eee")
    assert (words.short, words.extra) == (("a",), ("fff",))


def test_the_word_works_with_the_other_filters(page):
    body = page("q=szko%C5%82a&w=lodzkie", **NAMED)
    assert _numbers(body) == [3]
    assert _counts(body, "w") == {"lodzkie": 1, "brak": 1} and _counts(body) == {}
    assert "Kolejne 1 ogłoszenie nie ma województwa. " in body
    assert f'<a href="{PATH}?w=lodzkie&w=brak&q=szko%C5%82a">Pokaż także to</a>' in body
    assert f'<a href="{PATH}?widok=wroci&w=lodzkie&q=szko%C5%82a">Może wrócić</a>' in body
    assert f'<a href="{PATH}?w=lodzkie" aria-label="Usuń słowo: szkoła">słowo: szkoła ×</a>' in body
    assert f'<a href="{PATH}?q=szko%C5%82a" aria-label="Usuń województwo: łódzkie">' in body
    assert f'<a href="{PATH}">wyczyść</a>' in body
    assert _counts(page("q=szko%C5%82a", **NAMED)) == {"45": 1, "71": 1}
    # Unlike the period, the word is a filter of both views, so it is no hidden field.
    returns = page("widok=wroci&q=szko%C5%82a&w=lodzkie", **NAMED)
    assert _returned(returns) == [3] and 'type="hidden" name="q"' not in returns
    assert "Kolejny 1 unieważniony przetarg nie ma województwa. " in returns
    assert "słowa: dróg szkoła ×</a>" in page(urlencode({"q": "dróg, szkoła"}), **NAMED)


def test_paging_keeps_the_word(page):
    awards = [_lot(n, 1, n) for n in range(1, 31)]
    first = page("q=+drogi++testowa", award=awards)
    link = re.search(r'<a href="/najnowsze\?([^"#]+)#s">Następna', first)[1]
    assert link == "q=drogi+testowa&s=2"
    assert len(_numbers(page(link, award=awards))) == 5


@pytest.mark.parametrize("view", ["udzielone", "wroci"])
def test_the_word_field_explains_itself_and_what_it_leaves_out(page, view):
    plain = page(f"widok={view}", **NAMED)
    places = "w nazwie zamawiającego, miejscowości lub branży"
    assert f"<label>Słowo {places}<input" in plain
    assert "Na przykład „szkoła” albo „dróg”. Wystarczy część słowa" in plain
    assert "Nie szukamy" not in plain and "pomijamy: " not in plain
    assert "Lista nie jest" not in plain
    query = urlencode({"widok": view, "q": "w dróg 1 aaa bbb ccc ddd eee fff"})
    body = page(query, **NAMED)
    assert "Nie szukamy słów krótszych niż 3 znaki: „w”, „1”." in body
    assert "Szukamy najwyżej 6 słów, więc pomijamy: „fff”." in body
    assert f"Szukaliśmy „dróg”, „aaa”, „bbb”, „ccc”, „ddd”, „eee” tylko {places}, " in body
    assert "a nie w tytułach zamówień, bo portal ich nie ma." in body
    assert "Lista nie jest" not in body
    assert "tytułach" not in page(f"widok={view}&w=opolskie", **NAMED)
    # Too short to filter is said, and there is nothing to take away.
    short = page(f"widok={view}&q=sz", **NAMED)
    assert "3 znaki: „sz”." in short and 'class="chips"' not in short
    # Said again right above the list, as the form fills the first screen of a phone.
    note = '<p class="said">Lista nie jest zawężona słowem: wpisz co najmniej 3 znaki.</p>'
    assert f'</form>{note}<section><h2 id="s">' in short
    assert f'</nav>{note}<div class="empty">' in page(f"widok={view}&q=sz&w=opolskie", **NAMED)


def test_a_long_word_is_cut_and_escaped(tmp_path):
    path = tmp_path / "portal.duckdb"
    _publish(path, ROWS | NAMED)
    app = Portal(path, today=lambda: TODAY)
    body = get(app, PATH, urlencode({"q": 'x"><i>' + "y" * 90}))[1]
    typed = "x&quot;&gt;&lt;i&gt;" + "y" * (MAX_TYPED - 6)
    assert f'value="{typed}"' in body and f"słowo: {typed} ×" in body and "<i>" not in body


def test_the_typed_word_is_not_logged(page, capfd):
    page("q=tajemnica", **NAMED)
    assert capfd.readouterr() == ("", "")


def test_the_word_field_takes_its_own_line():
    assert ".filters .word input { display: block; width: 100%; }" in CSS


@pytest.mark.parametrize("query", ["", "widok=wroci"])
def test_an_empty_file_has_an_empty_page(tmp_path, query):
    path = tmp_path / "portal.duckdb"
    _publish(path, {})
    status, body, _ = get(Portal(path, today=lambda: TODAY), PATH, query)
    assert status == 200 and "Nic nie pasuje do tych filtrów." in body


def test_the_page_is_plain_warned_and_linked_from_the_overview(page):
    body = page("b=45")
    assert body.count("<h1") == 1 and "<script" not in body and " style=" not in body
    assert "BZP (krajowe przetargi): dane tylko do 01.12.2025" in body
    assert f'<a href="{PATH}" aria-current="page">Najnowsze</a>' in body
    front = page(path="/")
    assert re.search(r'</form><ul><li><a href="/najnowsze">', front)


@pytest.mark.parametrize(
    ("count", "word"),
    [
        *((0, "zamówień"), (1, "zamówienie"), (2, "zamówienia"), (4, "zamówienia")),
        *((5, "zamówień"), (12, "zamówień"), (14, "zamówień"), (21, "zamówień")),
        *((22, "zamówienia"), (112, "zamówień"), (9203, "zamówienia")),
    ],
)
def test_nouns_agree_with_their_number(count, word):
    assert text.plural(count, "zamówienie", "zamówienia", "zamówień") == word


def test_the_nouns_of_a_sum_are_in_the_genitive():
    assert text.in_sum(1, 1) == "W sumie: 1 z 1 zamówienia"
    assert text.in_sum(2, 3) == "W sumie: 2 z 3 zamówień"
    assert text.in_sum(0, 22, "projektu", "projektów") == "W sumie: 0 z 22 projektów"


def test_the_ranking_of_the_overview_agrees_with_its_numbers(page):
    front = page(path="/", buyer=[BUYERS[0] | {"awards": 9203}, BUYERS[1] | {"awards": 1}])
    assert "<span>9 203 zamówienia</span>" in front and "<span>1 zamówienie</span>" in front
    note = "Lista liczy wpisy, a jedna instytucja może mieć ich kilka."
    assert front.index("</ol>") < front.index(note)
    assert "jak często wpływa tam tylko jedna oferta" in front and "ile firm" not in front
