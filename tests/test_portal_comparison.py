"""Numbers instead of sums, the words of every status, and the comparison with UZP."""

import re
from datetime import date

import pytest
from test_portal import BUYER, KRS, ROWS, TODAY, _award, _publish, get

from public_spend.portal import text
from public_spend.portal.app import Portal
from public_spend.portal.style import CSS

PAGE = f"/zamawiajacy/{BUYER}"
BILLION = 10**9
STATUSES = {
    "counted": None,
    "framework": "umowa ramowa: pułap, nie wydatek",
    "out_of_range": "kwota nietypowa, może być pomyłką",
    "joint_partner": "oferta wspólna, kwota przy innym zamówieniu tej samej części",
    "repeated": "powtórzone w nowszym ogłoszeniu",
    "also_in_ted": "ta sama umowa jest też w TED",
    "same_amount": "ta sama kwota części także przy innej umowie",
    "unconfirmed": '<a href="/weryfikacja">czeka na weryfikację</a>',
    "no_value": "brak kwoty",
    "no_currency": "brak waluty",
}
LABELS = ("Nasza suma", "UZP", "Różnica")


@pytest.fixture(params=[False, True], ids=["hidden", "shown"])
def publish(request, tmp_path):
    """A portal over the usual rows with some tables replaced, in either mode."""

    def build(**tables) -> Portal:
        path = tmp_path / f"{len(list(tmp_path.iterdir()))}.duckdb"
        _publish(path, ROWS | tables)
        return Portal(path, today=lambda: TODAY, contractors=request.param)

    return build


def _of_status(number: int, status: str) -> dict:
    counted = 100 if status == "counted" else None
    row = _award(number, 100, counted, value_status=status)
    if status == "no_value":
        row["value"] = None
    if status == "no_currency":
        row |= {"value_status": "no_value", "currency": None}
    return row


def _month(source: str, year: int, total: float | None, **extra) -> dict:
    month = {"source": source, "month": date(year, 3, 1), "total_value": total}
    return ROWS["monthly_summary"][0] | month | extra


def _table(body: str, source: str) -> dict[str, list[str]]:
    """The cells of each year in the table of ``source``."""
    tables = re.findall(r'<table class="cmp" role="table".*?</table>', body)
    rows = re.findall(
        r'<tr role="row"><th[^>]*>(\d+)</th>(.*?)</tr>', tables[["bzp", "ted"].index(source)]
    )
    for _, cells in rows:
        assert tuple(re.findall(r'data-label="(.*?)"', cells)) == LABELS
    return {year: re.findall(r"<td[^>]*>(.*?)</td>", cells) for year, cells in rows}


def test_the_overview_and_the_buyer_page_show_no_sum(publish):
    awards = [_of_status(number, status) for number, status in enumerate(STATUSES)]
    waiting = _month("bzp", 2026, 5 * BILLION, unconfirmed_records=1, unconfirmed_value=BILLION)
    app = publish(award=awards, monthly_summary=[*ROWS["monthly_summary"], waiting])
    front, buyer = (get(app, path)[1].split('id="tresc"')[1] for path in ("/", PAGE))
    for body in (front, buyer):
        # The words only: the old anchor of the data page is still called "sumy".
        assert not re.search(r"\bsum|limit", re.sub("<[^>]*>", " ", body), re.IGNORECASE)
        assert all("zł" not in found for found in re.findall(r'class="figure">(.*?)<', body))
    assert not re.search(r"zł\b|mln|mld|PLN|weryfikac", front)
    # The amounts of single awards are the only ones left.
    amounts = re.findall(r'class="amount">(.*?)</p>', buyer)
    assert len(amounts) == len(STATUSES) and len(re.findall(r"\bzł\b", buyer)) == 8


def test_every_status_has_words_that_need_no_sum(publish):
    assert set(text.VALUE_STATUS) == set(STATUSES)
    for number, (status, words) in enumerate(STATUSES.items()):
        body = get(publish(award=[_of_status(number, status)]), PAGE)[1]
        assert re.findall(r'<p class="status">(.*?)</p>', body) == ([words] if words else [])


def test_the_newest_page_marks_what_its_amount_lacks(publish):
    lot = {"notice_number": "1-2026"}
    awards = [
        _award(1, 100, 100, **lot),
        _award(2, 900, None, value_status="framework", **lot),
        _award(3, 900, None, value_status="framework"),
    ]
    body = get(publish(award=awards), "/najnowsze", "widok=udzielone")[1]
    assert re.findall(r'<p class="status">(.*?)</p>', body) == [
        "bez części kwot z ogłoszenia",
        "kwota jest w ogłoszeniu, ale może nie być wydatkiem",
    ]


@pytest.mark.parametrize(
    "status", ["framework", "out_of_range", "repeated", "also_in_ted", "same_amount", "no_currency"]
)
def test_a_company_page_says_what_is_not_in_its_sum(tmp_path, status):
    path = tmp_path / "portal.duckdb"
    _publish(path, ROWS | {"award": [_of_status(1, "counted"), _of_status(2, status)]})
    body = get(Portal(path, today=lambda: TODAY, contractors=True), f"/firmy/{KRS}")[1]
    assert re.findall(r'<p class="status">(.*?)</p>', body) == [f"{STATUSES[status]}, poza sumą"]


def test_a_company_page_marks_an_amount_that_waits_and_a_grant_above_the_limit(tmp_path):
    path = tmp_path / "portal.duckdb"
    grant = {"grant_id": "1", "beneficiary_krs": KRS, "currency": "PLN", "value": 11 * BILLION}
    grant["value_status"] = "out_of_range"
    _publish(path, ROWS | {"award": [_of_status(1, "unconfirmed")], "grant": [grant]})
    body = get(Portal(path, today=lambda: TODAY, contractors=True), f"/firmy/{KRS}")[1]
    assert sorted(re.findall(r'<p class="status">(.*?)</p>', body)) == [
        '<a href="/weryfikacja">czeka na weryfikację, poza sumą</a>',
        "kwota nietypowa, może być pomyłką, poza sumą",
    ]


def test_the_comparison_adds_the_months_of_a_year_in_pln(publish):
    months = [
        _month("bzp", 2022, 90 * BILLION),
        _month("bzp", 2022, 7.92 * BILLION, month=date(2022, 12, 1)),
        # Neither another currency nor a grant nor a year without a report belongs to it.
        _month("bzp", 2022, 5 * BILLION, currency="EUR"),
        _month("eu_funds", 2022, 5 * BILLION),
        _month("bzp", 2026, 5 * BILLION),
        _month("ted", 2023, 206.2 * BILLION),
        _month("ted", 2025, 134.1 * BILLION),
    ]
    body = get(publish(monthly_summary=months), "/jakosc")[1]
    assert _table(body, "bzp") == {
        "2021": ["-", "49,1", "-"],
        "2022": ["97,9", "74,6", "+31%"],
        "2023": ["-", "73,6", "-"],
        "2024": ["-", "75,6", "-"],
        "2025": ["-", "82,0", "-"],
    }
    assert _table(body, "ted") == {
        "2021": ["-", "134,8", "-"],
        "2022": ["-", "200,2", "-"],
        "2023": ["206,2", "206,2", "0%"],
        "2024": ["-", "254,8", "-"],
        "2025": ["134,1", "268,2", "\N{MINUS SIGN}50%"],
    }


def test_a_zero_or_an_empty_sum_does_not_break_the_comparison(publish):
    months = [_month("bzp", 2021, 0), _month("bzp", 2022, None)]
    bzp = _table(get(publish(monthly_summary=months), "/jakosc")[1], "bzp")
    assert bzp["2021"] == ["0,0", "49,1", "\N{MINUS SIGN}100%"]
    assert bzp["2022"] == ["-", "74,6", "-"]


def test_without_any_data_the_comparison_shows_dashes(publish):
    status, body, _ = get(publish(monthly_summary=[]), "/jakosc")
    assert status == 200
    for source in ("bzp", "ted"):
        cells = _table(body, source).values()
        assert [(own, change) for own, _, change in cells] == [("-", "-")] * 5


def test_the_comparison_explains_itself_before_the_monthly_checks(publish):
    body = get(publish(), "/jakosc")[1]
    order = [
        'id="uzp">Sumy a sprawozdania UZP</h2>',
        'href="https://www.gov.pl/web/uzp/sprawozdania-o-funkcjonowaniu-systemu-zamowien',
        'id="zasady" class="list">Zasady liczenia sum</h3>',
        "bez VAT, według roku umowy",
        "z 248,7 do 97,9 mld",
        "Początek 2021: zamówienia bez waluty",
        "BZP w 2024 r. jest dużo powyżej UZP",
        "nie pokazuje innych sum.",
        "Kontrola miesiąc po miesiącu</h2>",
        "<li>Kontrola miesiąca: ",
    ]
    places = [body.index(part) for part in order]
    assert places == sorted(places)


def test_each_rule_of_the_sums_stands_once_and_on_the_quality_page_only(publish):
    app = publish()
    quality, data = get(app, "/jakosc")[1], get(app, "/dane")[1]
    contractors = text.CONTRACTORS_LEFT_OUT not in data
    rules = quality.split('id="zasady"')[1].split("</ul>")[0]
    for rule in (
        *text.AWARD_NOTES,
        "Umowę z TED podaną ponownie w późniejszym ogłoszeniu",
        "Kwotę oferty wspólnej liczymy raz.",
        "Wątpliwych kwot (0) nie dodajemy: ",
        "Porównanie z UZP obejmuje tylko kwoty w złotych.",
        "Inne błędne kwoty poniżej limitu pozostają w sumach.",
    ):
        assert rules.count(rule) == quality.count(rule) == 1 and rule not in data, rule
    for rule in (text.JOINT_NOTE, text.GRANT_LIMIT_NOTE):
        assert rules.count(rule) == quality.count(rule) == int(contractors), rule
        assert rule not in data, rule
    assert data.count('<a href="/jakosc#zasady">Zasady liczenia sum</a>') == int(contractors)


def test_the_data_page_has_no_word_on_sums_while_contractors_are_hidden(tmp_path):
    path = tmp_path / "portal.duckdb"
    _publish(path, ROWS)
    body = get(Portal(path, contractors=False), "/dane")[1]
    words = " ".join(re.sub("<[^>]*>", " ", body).split())
    assert "Jak traktujemy kwoty" in words
    # The first note explains the label of the source facts.
    assert "Kwoty nietypowe, często pomyłki" in words and "Kwota nietypowa, czyli" in words
    assert not re.search(r"\bsum|dodajemy|liczymy raz|limit", words, re.IGNORECASE)


def test_the_numbers_of_the_explanation_come_from_the_data(publish):
    awards = [
        *[_award(n, 100, 100, value_repaired=True) for n in range(2)],
        *[_award(n, 100, 100, currency_assumed=True) for n in range(2, 5)],
        *[_of_status(n, "unconfirmed") for n in range(5, 9)],
    ]
    months = [
        _month("bzp", 2022, 93.9 * BILLION, unconfirmed_value=4 * BILLION),
        # In no row of the table for BZP 2022.
        _month("bzp", 2022, 0, currency="EUR", unconfirmed_value=BILLION),
        _month("ted", 2026, 0, unconfirmed_value=64 * BILLION),
    ]
    body = re.sub("<[^>]*>", "", get(publish(award=awards, monthly_summary=months), "/jakosc")[1])
    assert "100 razy za wysokie (2) zastąpiliśmy" in body and "bez waluty (3) liczymy" in body
    waiting = "Wątpliwych kwot (4) nie dodajemy: lista."
    assert f"{waiting} W BZP za 2022 r. brakuje przez to 4,0 mld zł." in body
    assert "brakuje przez to" not in get(publish(), "/jakosc")[1]


def test_the_three_figures_of_a_year_fit_a_phone():
    phone = CSS.split("@media (max-width: 40rem)")[1]
    assert "grid-template-columns: minmax(0, 3fr) repeat(2, minmax(0, 4fr))" in phone
    assert ".cmp tr > th:first-child { grid-column: 1 / -1; }" in phone
