"""Open tenders: the first view of the newest page and the first section of a buyer page."""

import re
from datetime import date, datetime, time, timedelta
from html import unescape
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

import duckdb
import pytest
from test_portal import BUYER, ROWS, TODAY, _award, _publish, get
from test_portal_buyers import NO_COMPARISON, OUTCOME
from test_portal_forecasts import _open

from public_spend.portal import tenders, text
from public_spend.portal.app import Portal
from public_spend.portal.cpv import cpv_name

PATH = "/najnowsze"
PAGE = f"/zamawiajacy/{BUYER}"
NOW = datetime(2026, 1, 8, 12, 0, tzinfo=ZoneInfo("Europe/Warsaw"))
ROADS, FOOD = "45233120-6", "15000000-8"
PLACES = "w tytule, nazwie zamawiającego, miejscowości lub branży"
APART = OUTCOME | {"single_offer_share": 0.4, "cancelled_share": 0.3}


def _tender(number: int, **extra) -> dict:
    return {
        "notice_number": f"2026/BZP {number:08}/01",
        "buyer_id": BUYER,
        "buyer_name": "Gmina Testowa",
        "cpv": ROADS,
        "title": f"Zadanie {number}",
        "lots": 1,
        "announced_on": date(2026, 1, 7),
        "deadline_on": date(2026, 1, 20),
        "deadline_time": time(10),
        **extra,
    }


@pytest.fixture
def page(tmp_path):
    published = []

    def build(query: str = "", path: str = PATH, raw: bool = False, **tables) -> str:
        if tables not in published:
            published.append(tables)
            _publish(tmp_path / f"{len(published)}.duckdb", ROWS | tables)
        database = tmp_path / f"{published.index(tables) + 1}.duckdb"
        status, body, _ = get(Portal(database, today=lambda: TODAY, now=lambda: NOW), path, query)
        assert status == 200
        return body if raw else unescape(body)

    return build


def _numbers(body: str) -> list[int]:
    return [int(n) for n in re.findall(r"Ogłoszenie BZP 2026/BZP (\d+)/01<", body)]


def _amounts(body: str) -> list[str]:
    return re.findall(r'<p class="amount">(.*?)</p>', body)


def _statuses(body: str) -> list[str]:
    return re.findall(r'<p class="status">(.*?)</p>', body)


def _view(body: str) -> str:
    return re.search(r'aria-current="page">(.*?)</a>', body.split('class="tabs"')[1])[1]


def _counts(body: str, name: str) -> dict[str, int]:
    found = re.findall(rf'name="{name}" value="([^"]+)"[^>]*>[^<]*<span>(\d+)</span>', body)
    return {value: int(count) for value, count in found if count != "0"}


def test_an_entry_says_what_who_where_and_until_when(page):
    row = _tender(
        1,
        **{"buyer_locality": "Testowo", "buyer_voivodeship": "opolskie", "lots": 3},
        **{"estimate": 1234567, "currency": "PLN", "deadline_moved_on": date(2026, 1, 6)},
    )
    body = page(open_tender=[row])
    url = text.notice_url("bzp", row["notice_number"])
    assert f'<h3><a href="{url}" rel="noreferrer">Zadanie 1</a></h3>' in body
    facts = re.search(r'<p class="facts">(.*?)</p>', body)[1]
    assert re.findall(r"<span>(.*?)</span>", facts) == [
        f'<a href="{PAGE}">Gmina Testowa</a>, Testowo',
        "woj. opolskie",
        "Roboty budowlane",
        "3 części",
        "ogłoszony 07.01.2026",
        "szacunek 1 234 567,00 zł bez VAT",
        f'<a href="{url}" rel="noreferrer">Ogłoszenie BZP 2026/BZP 00000001/01</a>',
    ]
    assert _amounts(body) == ["za 12 dni"]
    assert _statuses(body) == ["Oferty do 20.01.2026, 10:00<br>termin zmieniony 06.01.2026"]
    assert tenders.NOTE in body and _view(body) == "Otwarte przetargi"


@pytest.mark.parametrize("query", ["", "q=zadanie", "q=muzeum"])
def test_the_day_of_the_newest_award_is_not_said_of_open_tenders(page, query):
    rows = [_tender(1)]
    assert "Najnowszy dzień w danych" not in page(query, open_tender=rows)
    assert "Najnowszy dzień w danych" in page(f"widok=udzielone&{query}", open_tender=rows)


def test_what_is_not_known_is_left_out(page):
    bare = {"title": None, "cpv": None, "buyer_id": None, "lots": None, "deadline_time": None}
    body = page(open_tender=[_tender(1, title=None), _tender(2, **bare)])
    assert re.findall(r"<h3><a [^>]+>(.*?)</a></h3>", body) == [
        "Przedmiot nieznany",
        cpv_name(ROADS),
    ]
    assert "<span>Gmina Testowa</span>" in body and "/zamawiajacy/None" not in body
    assert _statuses(body) == ["Oferty do 20.01.2026", "Oferty do 20.01.2026, 10:00"]
    assert "szacunek" not in body and "zmieniony" not in body and "Ten urząd" not in body


def test_a_title_is_escaped(page):
    rows = [_tender(1, title='Dostawa <script>"x"</script> & montaż', buyer_name="A <b>")]
    for path in (PATH, PAGE):
        body = page(path=path, raw=True, open_tender=rows)
        assert "Dostawa &lt;script&gt;&quot;x&quot;&lt;/script&gt; &amp; montaż" in body
        assert "<script" not in body and "<b>" not in body


@pytest.mark.parametrize("path", [PATH, PAGE])
@pytest.mark.parametrize(
    ("day", "hour", "left"),
    [
        (8, time(11, 59), []),
        (8, time(12, 1), ["dziś"]),
        (8, None, ["dziś"]),
        (7, None, []),
        (7, time(23, 59), []),
        (9, time(0, 0), ["jutro"]),
        (10, time(8), ["za 2 dni"]),
    ],
)
def test_a_tender_is_listed_until_its_deadline(page, path, day, hour, left):
    row = _tender(1, deadline_on=date(2026, 1, day), deadline_time=hour)
    body = page(path=path, award=[], open_tender=[row])
    assert _amounts(body) == left


def test_the_deadline_is_compared_again_on_every_request_in_warsaw_time(tmp_path):
    path = tmp_path / "portal.duckdb"
    _publish(path, {"open_tender": [_tender(1, deadline_on=date(2026, 1, 8))]})
    clock = iter([NOW.replace(hour=9, minute=59), NOW.replace(hour=10, minute=1)])
    app = Portal(path, today=lambda: TODAY, now=lambda: next(clock))
    answers = [get(app, PATH) for _ in range(2)]
    assert [_numbers(body) for _, body, _ in answers] == [[1], []]
    assert {headers["Cache-Control"] for *_, headers in answers} == {"no-cache"}
    assert str(Portal(path).now().tzinfo) == "Europe/Warsaw"


@pytest.mark.parametrize(
    ("count", "heading"),
    [
        (1, "1 otwarty przetarg"),
        (2, "2 otwarte przetargi"),
        (5, "5 otwartych przetargów"),
        (12, "12 otwartych przetargów"),
        (22, "22 otwarte przetargi"),
    ],
)
def test_the_heading_agrees_with_the_number(page, count, heading):
    body = page(open_tender=[_tender(n) for n in range(count)])
    assert f'<h2 id="s">{heading}</h2>' in body


def test_the_order_is_the_newest_notice_or_the_nearest_deadline(page):
    rows = [
        _tender(1, announced_on=date(2026, 1, 5), deadline_on=date(2026, 1, 12)),
        _tender(2, announced_on=date(2026, 1, 7), deadline_time=None),
        _tender(3, announced_on=date(2026, 1, 6)),
    ]
    assert _numbers(page(open_tender=rows)) == [2, 3, 1]
    body = page("sort=termin", open_tender=rows)
    assert _numbers(body) == [1, 3, 2]
    assert '<option value="termin" selected="">najbliższy termin</option>' in body


def test_the_time_left_for_an_offer_counts_whole_days(page):
    days = enumerate((6, 7, 13, 14), start=1)
    rows = [_tender(n, deadline_on=TODAY + timedelta(days=left)) for n, left in days]
    found = {query: sorted(_numbers(page(query, open_tender=rows))) for query in ("", "czas=7")}
    assert found == {"": [1, 2, 3, 4], "czas=7": [2, 3, 4]}
    assert _numbers(page("czas=14", open_tender=rows)) == [4]


def test_branches_and_voivodeships_filter_and_count(page):
    rows = [
        _tender(1, buyer_voivodeship="śląskie"),
        _tender(2, buyer_voivodeship="śląskie", cpv=FOOD),
        _tender(3, buyer_voivodeship="łódzkie", cpv=FOOD),
        _tender(4, cpv=None),
    ]
    body = page("b=15&w=slaskie", open_tender=rows)
    assert _numbers(body) == [2]
    assert _counts(body, "b") == {"45": 1, "15": 1}
    assert _counts(body, "w") == {"slaskie": 1, "lodzkie": 1}
    one = page("w=slaskie", open_tender=rows)
    assert "Kolejny 1 otwarty przetarg nie ma województwa. " in one
    assert f'<a href="{PATH}?w=slaskie&w=brak">Pokaż także ten</a>' in one


def test_a_word_is_looked_for_in_the_title_too(page):
    rows = [
        _tender(1, title="Zakup karetki"),
        _tender(2, title=None, buyer_locality="Karetkowo"),
        _tender(3, title="Odśnieżanie"),
    ]
    assert _numbers(page("q=karetki", open_tender=rows)) == [2, 1]
    # One word in the title and the other in the branch.
    assert _numbers(page("q=odsniezanie+roboty", open_tender=rows)) == [3]
    empty = page("q=muzeum", open_tender=rows)
    assert f"<label>Słowo {PLACES}<input" in empty
    assert f"Szukaliśmy „muzeum” tylko {PLACES}. Spróbuj krótszej formy słowa." in empty
    assert "województwa lub czasu na ofertę." in empty
    for view in ("udzielone", "wroci"):
        other = page(f"widok={view}&q=karetki", open_tender=rows)
        assert "Nic nie pasuje" in other and "bo ta lista ich nie ma" in other
        assert "w tytule" not in other


@pytest.mark.parametrize(
    ("query", "view"),
    [
        *(("", "Otwarte przetargi"), ("widok=x&czas=8&sort=x&dni=8", "Otwarte przetargi")),
        ("widok=udzielone", "Udzielone zamówienia"),
        *(("widok=wroci", "Może wrócić"), ("widok=wroci&dni=30&od=100000", "Może wrócić")),
        # Given out while the awards were the default.
        *(("dni=30", "Udzielone zamówienia"), ("od=100000&b=45", "Udzielone zamówienia")),
        # The form of that time always sent the period, also the default one.
        ("dni=7&od=&q=&b=45", "Udzielone zamówienia"),
        *(("widok=otwarte&dni=30", "Otwarte przetargi"), ("b=45&s=2", "Otwarte przetargi")),
    ],
)
def test_each_address_leads_to_its_view(page, query, view):
    assert _view(page(query, open_tender=[_tender(1)])) == view


def test_the_filters_of_every_view_are_carried_by_the_others(page):
    tables = {"open_tender": [_tender(1)], "open_return": [_open(1)], "award": [_award(1, 5, 5)]}
    query = "widok=otwarte&czas=7&sort=termin&dni=30&powod=no_offers&b=45"
    body = page(query, **tables)
    rest = query.removeprefix("widok=otwarte&")
    assert _numbers(body) == [1]
    for view, label in (("udzielone", "Udzielone zamówienia"), ("wroci", "Może wrócić")):
        assert f'<a href="{PATH}?widok={view}&{rest}">{label}</a>' in body
        back = page(f"widok={view}&{rest}", **tables)
        assert f'<a href="{PATH}?{query}">Otwarte przetargi</a>' in back
        assert '<input type="hidden" name="czas" value="7">' in back
    for name, value in (("widok", "otwarte"), ("dni", "30"), ("powod", "no_offers")):
        assert body.count(f'<input type="hidden" name="{name}" value="{value}">') == 1
    assert f'<a href="{PATH}?czas=7&sort=termin">wyczyść</a>' in body


def test_paging_keeps_the_filters(page):
    rows = [_tender(n) for n in range(1, 31)]
    first = page("czas=7&sort=termin&q=zadanie", open_tender=rows)
    link = re.search(r'<a href="/najnowsze\?([^"#]+)#s">Następna', first)[1]
    assert link == "czas=7&sort=termin&q=zadanie&s=2"
    assert _numbers(first) + _numbers(page(link, open_tender=rows)) == list(range(1, 31))


@pytest.mark.parametrize(
    ("changed", "hint"),
    [
        (
            {},
            "Ten urząd: jedna oferta w 40% przetargów (podobne: 22%); "
            "unieważnione 30% (podobne: 21%)",
        ),
        ({"single_offer_share": 0.24}, "Ten urząd: unieważnione 30% (podobne: 21%)"),
        (
            {"similar_cancelled_share": None},
            "Ten urząd: jedna oferta w 40% przetargów (podobne: 22%)",
        ),
        (
            {"single_offer_share": None, "cancelled_share": 0.19},
            "Ten urząd: podobnie jak inni w podobnych przetargach",
        ),
        ({"procedures": 20, "single_offer_share": 0.25}, "Ten urząd: jedna oferta w 25%"),
        ({"procedures": 19}, None),
        (NO_COMPARISON, None),
    ],
)
def test_the_hint_names_only_what_differs(page, changed, hint):
    tables = {"open_tender": [_tender(1), _tender(2)], "buyer_outcome": [APART | changed]}
    # Each entry of the list has it, the page of the buyer once.
    for path, times in ((PATH, 2), (PAGE, 1)):
        body = page(path=path, **tables)
        assert body.count("Ten urząd: ") == (times if hint else 0)
        assert hint is None or body.count(hint) == times


def test_a_buyer_page_without_open_tenders_does_not_mention_them(page):
    past = _tender(1, deadline_on=date(2026, 1, 7))
    for rows in ([], [past], [_tender(2, buyer_id=None)]):
        assert "Otwarte przetargi" not in page(path=PAGE, open_tender=rows)


def test_a_buyer_page_starts_with_its_open_tenders(page):
    body = page(path=PAGE, open_tender=[_tender(1), _tender(2, buyer_id=None)])
    assert "<h2>Otwarte przetargi (1)</h2>" in body and _numbers(body) == [1]
    contents = body.split('aria-label="Na tej stronie"')[1].split("</nav>")[0]
    assert re.findall(r'href="#(\w+)"', contents)[:2] == ["otwarte", "wyniki"]
    assert body.index('<section id="otwarte">') < body.index('<section id="wyniki">')
    assert "<details>" not in body


def test_a_buyer_page_folds_what_is_after_the_ten_nearest(page):
    rows = [_tender(n, deadline_on=date(2026, 1, 30 - n)) for n in range(1, 13)]
    body = page(path=PAGE, open_tender=rows)
    shown, folded = body.split("<details><summary>Pokaż pozostałe (2)</summary>")
    assert "<h2>Otwarte przetargi (12)</h2>" in shown
    assert _numbers(shown) == list(range(12, 2, -1))
    assert _numbers(folded.split("</details>")[0]) == [2, 1]


def test_the_data_page_explains_titles_deadlines_and_missing_sources(page):
    body = page(path="/dane")
    part = body.split('id="otwarte"')[1].split("<h2")[0]
    for words in ("Nie ma tam przetargów z TED", "ukrywamy go i w jego miejscu", "1 grudnia 2026"):
        assert words in part
    assert "Tytuły mają tylko otwarte przetargi." in body
    assert "Nie pokazujemy tytułów" not in body
    assert '<a href="/dane#otwarte">' in page(open_tender=[_tender(1)])


@pytest.fixture
def many(tmp_path):
    path = tmp_path / "portal.duckdb"
    _publish(path, ROWS | {"open_tender": [_tender(0)], "buyer_outcome": [APART]})
    with duckdb.connect(path) as connection:
        connection.execute(
            "insert into open_tender select t.* replace ("
            "'2026/BZP ' || lpad(n::varchar, 8, '0') || '/01' as notice_number, "
            "'Przebudowa drogi gminnej, odcinek ' || n as title) "
            "from open_tender as t, range(1, 3000) as numbers(n)"
        )
    return Portal(path, today=lambda: TODAY, now=lambda: NOW)


def test_thousands_of_tenders_are_searched_and_paged(many):
    query = urlencode({"q": "przebudowa drogi gminnej", "sort": "termin", "s": 2})
    body = get(many, PATH, query)[1]
    assert "2 999 otwartych przetargów</h2>" in body and len(_numbers(body)) == 25
