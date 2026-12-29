"""The portal over a tiny artificial published file."""

import re
import threading
import time
import urllib.request
from datetime import date
from decimal import Decimal
from pathlib import Path

import duckdb
import pytest

from public_spend.marts.publish import ALLOWED
from public_spend.portal import outcomes, text
from public_spend.portal.__main__ import serve
from public_spend.portal.app import SECURITY_HEADERS, Portal
from public_spend.portal.chart import _scale
from public_spend.portal.layout import METHOD
from public_spend.portal.style import CSS
from public_spend.privacy import MASKED

KRS = "0009000001"
BUYER = "nip:0000000000"
TODAY = date(2026, 1, 8)
_TYPED = {
    "int": "awards_won grants_received awards lot_number files records counted_records "
    "out_of_range_records missing_days landed_records published_records superseded_or_repeated "
    "masked_records dropped_by_filter unreadable out_of_range_values older_filter_files "
    "procedures lots awarded_lots offer_lots single_offer_lots cancelled_lots no_offer_lots "
    "over_budget_lots without_notice_number notice_not_found without_buyer buyer_without_award "
    "used returned_30 returned_90 failed_procedures test_year forecasts hit_30 returned "
    "unconfirmed_records listed parsed kept masked dropped_malformed dropped_pesel dropped_mixed "
    "dropped_no_legal_form dropped_other errors uncounted_files unreconciled_files out_of_range",
    "double": "value_empty_share party_empty_share cpv_empty_share date_empty_share linked_share "
    "single_offer_share similar_single_offer_share cancelled_share "
    "similar_cancelled_share no_offer_share similar_no_offer_share over_budget_share "
    "similar_over_budget_share median_days similar_median_days used_single_offer_share "
    "unused_single_offer_share",
    "decimal(20, 2)": "value eu_amount summable_value total_value total_eu_amount "
    "summable_eu_amount summable_company_value unconfirmed_value estimate",
    "date": "registered_on published_on awarded_on concluded_on started_on ended_on month "
    "first_date last_date first_result_on last_result_on cancelled_on return_until first_on_1 "
    "first_on_2 first_on_3 expected_on announced_on deadline_on deadline_moved_on",
    "time": "deadline_time",
    "boolean": "joint_bid framework value_repaired currency_assumed",
}
TYPES = {column: kind for kind, columns in _TYPED.items() for column in columns.split()}


def _award(number: int, value: int, counted: int | None, **extra) -> dict:
    return {
        "award_id": f"ted:{number}",
        "source": "ted",
        "notice_number": f"{number}-2026",
        "published_on": date(2026, 1, 5),
        "buyer_id": BUYER,
        "winner_name": "Alfa <Testowa> sp. z o.o.",
        "winner_krs": KRS,
        "joint_bid": False,
        "value": value,
        "currency": "PLN",
        "summable_value": counted,
        "summable_company_value": counted,
        "value_status": "counted",
        **extra,
    }


def _source(source: str, last: date) -> dict:
    zero = dict.fromkeys(ALLOWED["source_status"], 0)
    return zero | {"source": source, "first_date": date(2026, 1, 1), "last_date": last}


ROWS = {
    "company": [
        {"krs": KRS, "name": "ŁĄKA TESTOWA SPÓŁKA", "awards_won": 30, "grants_received": 0}
    ],
    "buyer": [{"buyer_id": BUYER, "name": "Gmina Testowa", "awards": 30}],
    "award": [
        *[_award(n, 100, 100) for n in range(1, 28)],
        _award(28, 5000, 5000, joint_bid=True, summable_company_value=None),
        _award(29, 7000, None, value_status="framework", summable_company_value=None),
        _award(
            30,
            9000,
            9000,
            winner_krs=None,
            summable_company_value=None,
            winner_probable_krs=KRS,
        ),
    ],
    "monthly_summary": [
        {
            "month": date(2026, 1, 1),
            "source": "ted",
            "currency": "PLN",
            "records": 30,
            "counted_records": 29,
            "total_value": 16700,
        }
    ],
    "source_status": [_source("ted", date(2026, 1, 7)), _source("bzp", date(2025, 12, 1))],
}


def _publish(path: Path, rows: dict) -> None:
    with duckdb.connect(path) as connection:
        for table, columns in ALLOWED.items():
            listed = ", ".join(f'"{c}" {TYPES.get(c, "varchar")}' for c in columns)
            connection.execute(f'create table "{table}" ({listed})')
            for row in rows.get(table, []):
                assert set(row) <= set(columns), table
                marks = ", ".join("?" * len(columns))
                connection.execute(
                    f'insert into "{table}" values ({marks})', [row.get(c) for c in columns]
                )


@pytest.fixture(scope="module")
def portal(tmp_path_factory) -> Portal:
    path = tmp_path_factory.mktemp("portal") / "portal.duckdb"
    _publish(path, ROWS)
    return Portal(path, today=lambda: TODAY, contractors=True)


def get(app: Portal, path: str, query: str = "", method: str = "GET") -> tuple[int, str, dict]:
    seen = {}

    def start(status, headers):
        seen.update(status=int(status.split()[0]), headers=dict(headers))

    environ = {
        "REQUEST_METHOD": method,
        "PATH_INFO": path.encode().decode("latin-1"),
        "QUERY_STRING": query,
    }
    body = b"".join(app(environ, start)).decode()
    return seen["status"], body.replace(text.NBSP, " "), seen["headers"]


@pytest.mark.parametrize(
    "path",
    [
        *("/", "/firmy", "/zamawiajacy", "/dane", "/jakosc", "/weryfikacja"),
        *(f"/firmy/{KRS}", f"/zamawiajacy/{BUYER}"),
    ],
)
def test_every_page_is_polish_secured_and_needs_no_script(portal, path):
    status, body, headers = get(portal, path)
    assert status == 200
    assert '<html lang="pl">' in body and body.count("<h1") == 1
    assert "<script" not in body and " style=" not in body
    assert dict(SECURITY_HEADERS).items() <= headers.items()
    assert "Set-Cookie" not in headers
    assert 'src="' not in body and 'href="/style.css"' in body


def test_the_age_warning_names_only_the_sources_the_page_shows(portal):
    _, front, _ = get(portal, "/")
    assert "BZP (krajowe przetargi): dane tylko do 01.12.2025" in front
    assert "Fundusze Europejskie: brak danych" in front
    # The company has TED rows only, and the data page lists every date itself.
    assert "dane tylko do" not in get(portal, f"/firmy/{KRS}")[1]
    assert 'class="banner"' not in get(portal, "/dane")[1]


def test_caveats_appear_once_and_nothing_to_add_up_is_said_in_words(tmp_path):
    path = tmp_path / "portal.duckdb"
    joint = _award(1, 90, 90, joint_bid=True, summable_company_value=None)
    _publish(path, ROWS | {"award": [joint]})
    _, body, _ = get(Portal(path, contractors=True), f"/firmy/{KRS}")
    assert "brak kwoty do sumy" in body and 'class="figure"' not in body
    assert body.count(text.SUM_NOTES[0]) == 1 and "w tym z ofert wspólnych: 1." in body
    assert body.index("Zamówienia publiczne</h2>") < body.index("Fundusze Europejskie: nie wiadomo")


def test_company_totals_leave_out_joint_bids_frameworks_and_links_by_name(portal):
    _, body, _ = get(portal, f"/firmy/{KRS}")
    assert "2 700,00 zł" in body and "W sumie: 27 z 29 zamówień" in body
    assert "zamówienia z ofert wspólnych: 1" in body
    assert text.JOINT_NOTE in get(portal, "/jakosc")[1]
    assert "https://ted.europa.eu/pl/notice/-/detail/29-2026" in body
    assert "Alfa <" not in body


def test_probable_links_are_labelled_apart_and_absent_without_data(portal, tmp_path):
    _, body, _ = get(portal, f"/firmy/{KRS}")
    confirmed, probable = body.split("Prawdopodobne powiązania")
    assert "30-2026" in probable and "30-2026" not in confirmed and "niewliczane" in probable
    path = tmp_path / "portal.duckdb"
    _publish(path, ROWS | {"award": ROWS["award"][:1]})
    assert "Prawdopodobne" not in get(Portal(path, contractors=True), f"/firmy/{KRS}")[1]


def test_figures_say_what_they_cover_and_never_invent_a_zero(portal):
    _, front, _ = get(portal, "/")
    assert "Ogłoszenia: 01.01.2026 - 07.01.2026" in front
    assert '<p class="figure">30 zamówień</p>' in front
    assert text.short_money(None) == "brak kwoty"
    probable = get(portal, f"/firmy/{KRS}")[1].split("Prawdopodobne powiązania")[1]
    assert "liczone do sumy" not in probable and "po nazwie, poza sumą" in probable


def test_charts_share_their_months_and_have_an_axis(tmp_path):
    path = tmp_path / "portal.duckdb"
    month = ROWS["monthly_summary"][0]
    early = month | {"source": "bzp", "month": date(2025, 11, 1), "records": 1250}
    # An award counts whatever its currency, also without one.
    other = [month | {"currency": currency, "records": 2} for currency in ("EUR", None)]
    _publish(path, ROWS | {"monthly_summary": [month, *other, early]})
    _, front, _ = get(Portal(path, today=lambda: TODAY, contractors=True), "/")
    assert front.count('class="yaxis"') == 2 and "brak danych" in front
    # Each chart: first and last month on the axis and in its list.
    assert front.count("lis 2025</span>") == 4 and front.count("sty 2026</span>") == 4
    # One switch opens both lists, each under the name of its source.
    assert front.count("<details") == 1
    charts, lists = front.split("<details><summary>Liczby miesięczne</summary>")
    lists = lists.split("</details>")[0]
    assert charts.count("Liczby niżej, w części „Liczby miesięczne”.") == 2
    assert lists.startswith('<div class="charts">') and lists.count("<ul>") == 2
    for source in ("ted", "bzp"):
        assert f'<div class="chart {source}"><h3>{text.SOURCES[source]}</h3><ul>' in lists
    # Each list holds the figures of its own source.
    ted, bzp = lists.split('<div class="chart bzp">')
    for own, month_name, value in ((ted, "sty 2026", "34"), (bzp, "lis 2025", "1 250")):
        assert f"<span>{month_name}</span><span>{value}</span>" in own
        assert own.count("<span>brak danych</span>") == own.count("<li>") - 1


@pytest.mark.parametrize(
    ("value", "top"),
    [
        *((0, 2), (1, 2), (2, 2), (3, 4), (5, 6), (7, 8), (9, 10), (10, 10), (11, 20), (21, 30)),
        *((101, 150), (201, 250), (15_001, 20_000), (24_000, 25_000), (81_000, 100_000)),
    ],
)
def test_the_axis_ends_at_a_round_number_near_the_highest_bar(value, top):
    assert _scale(value) == top


def test_the_axis_never_has_half_an_award():
    tops = {n: _scale(n) for n in range(30_000)}
    assert all(top >= n and top % 2 == 0 for n, top in tops.items())
    # Small numbers have fewer round tops with a whole middle.
    assert all(n / top > 0.66 for n, top in tops.items() if n > 20)


def test_a_chart_of_one_award_has_whole_labels(tmp_path):
    path = tmp_path / "portal.duckdb"
    _publish(path, ROWS | {"monthly_summary": [ROWS["monthly_summary"][0] | {"records": 1}]})
    front = get(Portal(path, today=lambda: TODAY), "/")[1]
    axis = '<div class="yaxis"><span>2</span><span>1</span><span>0</span></div>'
    assert axis in front and 'height="60"' in front
    assert '<p class="figure">1 zamówienie</p>' in front


def test_the_sums_of_a_company_carry_two_short_notes_and_lead_to_every_rule(portal):
    _, body, _ = get(portal, f"/firmy/{KRS}")
    short = "".join(f"<li>{note}</li>" for note in text.SUM_NOTES)
    rules = '<li><a href="/jakosc#zasady">Zasady liczenia sum</a></li>'
    link = '<li><a href="/dane#sumy">Jak traktujemy kwoty</a></li>'
    assert body.count(f'<ul class="notes">{short}{rules}{link}</ul>') == 1
    assert not any(note in body for note in text.AWARD_NOTES)
    _, quality, _ = get(portal, "/jakosc")
    assert [quality.count(f"<li>{note}</li>") for note in text.AWARD_NOTES] == [1] * 5
    assert quality.count(' id="zasady"') == quality.count(' id="uzp"') == 1


@pytest.mark.parametrize("contractors", [False, True])
def test_the_data_page_keeps_every_caveat_moved_there(tmp_path, contractors):
    path = tmp_path / "portal.duckdb"
    _publish(path, ROWS)
    body = get(Portal(path, contractors=contractors), "/dane")[1]
    for caveat in (
        "w walucie ogłoszenia, bez przeliczania",
        "Kwota oferty wspólnej stoi tylko przy jednym zamówieniu z danej części",
        "pułap, czyli najwyższą kwotę, a nie wydatek",
        outcomes.SIMILAR_NOTE,
        outcomes.AVERAGE_NOTE,
        outcomes.PAST_NOTE,
        "Różnica nie świadczy o błędzie zamawiającego",
        "z 36 miesięcy do najnowszego wyniku w danych",
        "Nie dowodzi to, że chodzi o ten sam zakup",
        "wszystkie części skończyły się tak samo",
        "pierwszego w roku ogłoszenia dla całej grupy zakupów, a nie termin konkretnej umowy",
        "może jeszcze wzrosnąć",
    ):
        assert body.count(caveat) == 1, caveat
    assert (text.PRIVACY_NOTE in body) == contractors


@pytest.mark.parametrize("contractors", [False, True])
def test_links_to_the_data_page_lead_to_a_section(tmp_path, contractors):
    path = tmp_path / "portal.duckdb"
    outlook = {"buyer_return": [{"buyer_id": BUYER, "failed_procedures": 6, "returned_90": 5}]}
    _publish(path, ROWS | outlook)
    app = Portal(path, today=lambda: TODAY, contractors=contractors)
    awards = ("/najnowsze", "widok=udzielone")
    pages = [get(app, *page)[1] for page in (("/",), awards, (f"/zamawiajacy/{BUYER}",))]
    front, newest, buyer = (set(re.findall(r'href="/dane#(\w+)"', page)) for page in pages)
    assert front == {"slowniczek"} and newest == {"sumy", "slowniczek"}
    assert buyer == {"sumy", "slowniczek", "powtorki"}
    data = get(app, "/dane")[1]
    assert [data.count(f' id="{anchor}"') for anchor in METHOD] == [1] * len(METHOD)
    # Addresses that were given out before stay valid.
    assert {"slowniczek", "sumy", "laczenie", "porownanie", "powtorki", "prywatnosc"} <= set(METHOD)
    glossary = data.split('id="slowniczek"')[1].split("</ul>")[0]
    assert 0 < glossary.count("<li>") <= 8


@pytest.mark.parametrize("contractors", [False, True])
def test_the_attribution_is_polish_and_keeps_the_licence_facts(tmp_path, contractors):
    path = tmp_path / "portal.duckdb"
    _publish(path, ROWS)
    body = get(Portal(path, contractors=contractors), "/dane")[1]
    quote = body.split("<blockquote>")[1].split("</blockquote>")[0]
    for fact in (
        "Biuletyn Zamówień Publicznych, Urząd Zamówień Publicznych",
        "TED, © Unia Europejska",
        "przetworzył Przetargownik",
        "nie są one urzędowym rejestrem",
        "Żaden z tych wydawców nie firmuje",
    ):
        assert fact in quote
    assert ("Krajowy Rejestr Sądowy" in quote) == ("Funduszy" in quote) == contractors


@pytest.mark.parametrize("contractors", [False, True])
def test_the_overview_leads_from_the_search_to_the_numbers(tmp_path, contractors):
    path = tmp_path / "portal.duckdb"
    _publish(path, ROWS)
    body = get(Portal(path, today=lambda: TODAY, contractors=contractors), "/")[1]
    order = [
        "Sprawdź",
        'role="search"',
        '<li><a href="/najnowsze">Otwarte przetargi: ',
        '<li><a href="/najnowsze?widok=udzielone">Najnowsze zamówienia</a></li>',
        "mogą wrócić</a>",
        "Kiedy urząd zwykle kupuje",
        "na tle podobnych",
        "Udzielone zamówienia</h2>",
    ]
    places = [body.index(part) for part in order]
    assert places == sorted(places)
    # No list of buyers: it would add TED and BZP.
    assert "Gmina Testowa" not in body and "<ol" not in body and "/zamawiajacy/" not in body


def test_the_menu_and_long_words_fit_a_phone():
    phone = CSS.split("@media (max-width: 40rem)")[1]
    assert "header nav ul { display: grid; grid-template-columns: repeat(3, auto); }" in phone
    rule = re.search(r"\n([^\n]+) \{ overflow-wrap: anywhere; \}", CSS)[1]
    assert rule.split(", ") == [".record h3", ".facts", ".register dd", ".chips a"]


@pytest.mark.parametrize("contractors", [False, True])
def test_a_repaired_amount_says_so_at_its_award_only(tmp_path, contractors):
    path = tmp_path / "portal.duckdb"
    awards = [_award(1, 100, 100, value_repaired=True), _award(2, 200, 200, value_repaired=False)]
    _publish(path, ROWS | {"award": awards})
    app = Portal(path, contractors=contractors)

    pages = [f"/zamawiajacy/{BUYER}", *([f"/firmy/{KRS}"] if contractors else [])]
    for page in pages:
        rows = get(app, page)[1].split('<li class="record ted">')[1:]
        marked = [text.VALUE_REPAIRED in row for row in rows if "Ogłoszenie TED" in row]
        assert sorted(marked) == [False, True], page
        assert all(("100,00 zł" in row) == (text.VALUE_REPAIRED in row) for row in rows), page
    method = get(app, "/dane")[1]
    assert method.count("dokładnie 100 razy cena wybranej oferty") == 1
    assert "od 1 października do 31 grudnia 2022 r." in method


def test_an_amount_above_the_limit_is_shown_at_the_award_with_a_caution(tmp_path):
    path = tmp_path / "portal.duckdb"
    huge = _award(2, 2 * 10**9, None, value_status="out_of_range", summable_company_value=None)
    _publish(path, ROWS | {"award": [_award(1, 100, 100), huge]})
    _, body, _ = get(Portal(path), f"/zamawiajacy/{BUYER}")
    amount = text.money(Decimal(2 * 10**9)).replace(text.NBSP, " ")
    assert amount in body and body.count("kwota nietypowa, może być pomyłką") == 1
    assert '<p class="figure">2 zamówienia</p>' in body


def test_the_buyer_page_counts_all_awards_and_pages_the_list(portal):
    _, body, _ = get(portal, f"/zamawiajacy/{BUYER}")
    assert '<p class="figure">30 zamówień</p>' in body and body.count(text.ENTRY_NOTE) == 1
    assert "Strona 1 z 2" in body and "Alfa &lt;Testowa&gt;" in body
    _, last, _ = get(portal, f"/zamawiajacy/{BUYER}", "u=999999")
    assert "Strona 2 z 2" in last and last.count('class="record ted"') == 5


@pytest.mark.parametrize(
    ("query", "found"),
    [
        ("q=łąka+testowa", True),
        ("q=LAKA", True),
        (f"q={KRS}", True),
        ("q=%27+or+1%3D1+--", False),
        ("q=%25%25%25", False),
    ],
)
def test_search_folds_polish_letters_and_takes_input_as_text(portal, query, found):
    status, body, _ = get(portal, "/firmy", query)
    assert status == 200
    assert (f"/firmy/{KRS}" in body) == found
    assert (f"<span>KRS {KRS}</span><span>zamówienia: 30</span></p>" in body) == found
    assert ("Brak wyników" in body) != found


def test_no_linked_grant_is_unknown_and_never_shown_as_zero(portal):
    _, found, _ = get(portal, "/firmy", f"q={KRS}")
    assert f"/firmy/{KRS}" in found and "projekty UE" not in found
    _, company, _ = get(portal, f"/firmy/{KRS}")
    assert "nie wiadomo, czy ta spółka ma projekty UE" in company
    assert "Listy projektów nie podają NIP" in company


def test_the_list_shows_the_count_of_linked_grants(tmp_path):
    path = tmp_path / "portal.duckdb"
    _publish(path, ROWS | {"company": [ROWS["company"][0] | {"grants_received": 1}]})
    assert "projekty UE: 1" in get(Portal(path, contractors=True), "/firmy", f"q={KRS}")[1]


def test_search_is_bounded(portal):
    assert "co najmniej 3 znaki" in get(portal, "/firmy", "q=ab")[1]
    assert 'value="' + "x" * 100 + '"' in get(portal, "/firmy", "q=" + "x" * 500)[1]
    assert get(portal, "/firmy", "q=" + "x" * 2000)[0] == 400


@pytest.mark.parametrize(
    ("path", "method", "status"),
    [
        ("/brak", "GET", 404),
        ("/firmy/0009999999", "GET", 404),
        ("/zamawiajacy/name:ff", "GET", 404),
        ("/", "POST", 405),
    ],
)
def test_refusals_are_designed_pages(portal, path, method, status):
    found, body, headers = get(portal, path, method=method)
    assert found == status and "<h1" in body and "Content-Security-Policy" in headers


@pytest.mark.parametrize("content", [None, "not a database", "old schema"])
def test_a_missing_broken_or_old_file_is_a_designed_503(tmp_path, content):
    path = tmp_path / "portal.duckdb"
    if content == "old schema":
        with duckdb.connect(path) as connection:
            connection.execute("create table company (krs varchar)")
    elif content:
        path.write_text(content)
    status, body, _ = get(Portal(path, contractors=True), "/")
    assert status == 503 and "Dane chwilowo niedostępne" in body


def test_masked_parties_are_one_group_without_a_page(tmp_path):
    path = tmp_path / "portal.duckdb"
    masked = {"winner_name": MASKED, "winner_krs": None}
    awards = [
        *(_award(number, 100, 100, **masked) for number in (1, 2)),
        _award(3, 50, 50, buyer_id="masked"),
    ]
    buyers = [*ROWS["buyer"], {"buyer_id": "masked", "name": MASKED, "awards": 99}]
    _publish(path, ROWS | {"award": awards, "buyer": buyers})
    app = Portal(path, today=lambda: TODAY, contractors=True)
    group = f"Podmioty z nazwą ukrytą, wliczone wyżej: {text.SOURCES['ted']}: 2. Kiedy ukrywamy"
    for page in ("/", f"/zamawiajacy/{BUYER}"):
        body = get(app, page)[1]
        assert body.count(group) == 1
        assert '<a href="/dane#prywatnosc">Prywatność</a>' in body
    assert get(app, f"/zamawiajacy/{BUYER}")[1].count(text.MASKED_NAME) == 2
    # The company search does not hold them, and there is no page to open.
    assert get(app, "/zamawiajacy/masked")[0] == 404
    _, company, _ = get(app, f"/firmy/{KRS}")
    assert text.MASKED_NAME in company and "/zamawiajacy/masked" not in company
    assert "Brak wyników" in get(app, "/firmy", "q=masked")[1]
    assert all(MASKED not in get(app, page)[1] for page in ("/", "/dane", f"/firmy/{KRS}"))


def test_an_empty_file_has_empty_states_and_a_rebuild_is_picked_up(tmp_path):
    path = tmp_path / "portal.duckdb"
    _publish(path, {})
    app = Portal(path, contractors=True)
    assert "Nie ma jeszcze danych" in get(app, "/")[1]
    assert "Rejestr spółek jest jeszcze pusty" in get(app, "/firmy")[1]
    assert "brak danych w tym wydaniu" in get(app, "/dane")[1]
    _publish(tmp_path / "new", ROWS)
    (tmp_path / "new").replace(path)
    assert "30 zamówień" in get(app, "/")[1]


def test_the_server_logs_neither_addresses_nor_search_terms(portal, capfd):
    with serve(portal, "127.0.0.1", 0) as server:
        threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
        url = f"http://127.0.0.1:{server.server_port}/firmy?q=tajemnica"
        with urllib.request.urlopen(url) as response:
            assert response.headers["Server"] == "portal"
        server.shutdown()
    assert capfd.readouterr() == ("", "")


def test_the_printed_limits_and_the_switch_are_those_of_the_marts():
    from public_spend.privacy import FILTER_VERSION

    project = (Path(__file__).parents[1] / "transform" / "dbt_project.yml").read_text()
    limits = dict(re.findall(r"(\w+_max_\w+): (\d+)", project))
    assert text.AWARD_LIMITS == (int(limits["award_max_pln"]), int(limits["award_max_other"]))
    assert text.GRANT_LIMITS == (int(limits["grant_max_pln"]), int(limits["grant_max_other"]))
    outcomes = dict(re.findall(r"(outcome_\w+): (\d+)", project))
    assert text.OUTCOME_MONTHS == int(outcomes["outcome_months"])
    assert text.OUTCOME_MIN_PROCEDURES == int(outcomes["outcome_min_procedures"])
    rules = dict(re.findall(r"((?:return|steady|forecast)_\w+): (\d+)", project))
    assert text.RETURN_DAYS_BEFORE == int(rules["return_days_before"])
    assert text.RETURN_DAYS == int(rules["return_days"])
    assert text.STEADY_DAYS_APART == int(rules["steady_max_days_apart"])
    assert text.STEADY_MAX_NOTICES == int(rules["steady_max_notices"])
    assert text.FORECAST_DAYS == int(rules["forecast_tolerance_days"])
    assert text.number(Decimal("1234.5"), 2) == f"1{text.NBSP}234,50"
    assert "show_probable_links: false" in project
    match = re.search(r"^\s*filter_version:\s*(\d+)\s*$", project, re.MULTILINE)
    assert match and int(match[1]) == FILTER_VERSION


def test_server_returns_503_when_worker_limit_is_reached_and_releases_slots():
    import http.client
    import urllib.error

    entered = threading.Event()
    release = threading.Event()

    def app(environ, start_response):
        path = environ["PATH_INFO"]
        if path == "/slow":
            entered.set()
            release.wait(timeout=5)
        elif path == "/boom":
            raise RuntimeError("boom")
        start_response("200 OK", [("Content-Type", "text/plain; charset=utf-8")])
        return [b"ok"]

    def freed() -> bool:
        # The client has its answer a moment before the worker gives its slot back.
        end = time.monotonic() + 2
        while time.monotonic() < end:
            try:
                with urllib.request.urlopen(f"{base}/ok", timeout=2) as response:
                    return response.status == 200
            except urllib.error.HTTPError as error:
                assert error.code == 503
                time.sleep(0.01)
        return False

    with serve(app, "127.0.0.1", 0, max_workers=1) as server:
        threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
        base = f"http://127.0.0.1:{server.server_port}"
        holder = threading.Thread(
            target=lambda: urllib.request.urlopen(f"{base}/slow", timeout=5).read()
        )
        holder.start()
        assert entered.wait(timeout=2)
        with pytest.raises(urllib.error.HTTPError) as busy:
            urllib.request.urlopen(f"{base}/ok", timeout=2)
        assert busy.value.code == 503
        assert busy.value.headers["Retry-After"]
        assert busy.value.headers["Content-Security-Policy"]
        release.set()
        holder.join(timeout=5)

        assert freed()

        with pytest.raises((urllib.error.URLError, http.client.HTTPException)):
            urllib.request.urlopen(f"{base}/boom", timeout=2)

        assert freed()
        server.shutdown()
