"""The amounts that wait for a confirmation, on every page of the portal that shows them."""

import re
from datetime import date
from html import unescape

import pytest
from test_portal import BUYER, KRS, ROWS, TODAY, _award, _publish, get

from public_spend.portal import text
from public_spend.portal.app import Portal
from public_spend.portal.cpv import cpv_name
from public_spend.privacy import MASKED

PATH = "/weryfikacja"
PAGE = f"/zamawiajacy/{BUYER}"
MILLION = 10**6
CONTRACTOR = "Alfa Zwycięska"


def _waiting(number: int, value: int, **extra) -> dict:
    fields = {"winner_name": CONTRACTOR, "value_status": "unconfirmed"}
    return _award(number, value, None, **fields | extra)


@pytest.fixture(params=[False, True], ids=["hidden", "shown"])
def publish(request, tmp_path):
    """A portal over the usual rows with some tables replaced, in either mode."""

    def build(**tables) -> Portal:
        path = tmp_path / "portal.duckdb"
        _publish(path, ROWS | tables)
        return Portal(path, today=lambda: TODAY, contractors=request.param)

    return build


def _month(source: str, **extra) -> dict:
    return ROWS["monthly_summary"][0] | {"source": source, "unconfirmed_records": 0} | extra


def test_the_overview_says_beside_each_sum_what_waits(publish):
    months = [
        _month("ted", unconfirmed_records=2, unconfirmed_value=64_210 * MILLION),
        # Another currency is in no sum of this page.
        _month("ted", currency="EUR", unconfirmed_records=1, unconfirmed_value=5 * MILLION),
        _month("bzp"),
    ]
    body = get(publish(monthly_summary=months), "/")[1]
    ted, bzp = body.split('<div class="total ')[1:3]
    words = "Poza sumą: 64,2 mld zł czeka na weryfikację"
    assert f'<p class="detail"><a href="{PATH}">{words}</a></p>' in ted
    assert "weryfikacj" not in bzp.split("</section>")[0] and body.count(PATH) == 1


@pytest.mark.parametrize(
    ("month", "amount", "said"),
    [
        (date(2026, 1, 1), None, 0),
        (date(2026, 1, 1), 5 * MILLION, 1),
        (date(2021, 1, 1), 5 * MILLION, 0),
    ],
    ids=["nothing_waits", "in_a_drawn_month", "before_the_drawn_months"],
)
def test_the_monthly_charts_say_that_they_lack_what_waits(publish, month, amount, said):
    months = [_month("ted"), _month("bzp", month=month, unconfirmed_value=amount)]
    section = get(publish(monthly_summary=months), "/")[1].split("Miesiąc po miesiącu")[1]
    assert section.count("Bez kwot, które czekają na weryfikację.") == said


def test_the_list_holds_both_sources_from_the_largest_amount(publish):
    awards = [
        _award(1, 900 * MILLION, 900 * MILLION),
        _waiting(2, 300 * MILLION, cpv="45233120-6", published_on=date(2026, 3, 10)),
        _waiting(3, 5 * MILLION, source="bzp", notice_number="2022/BZP 00000003/01"),
        _waiting(4, 700 * MILLION, buyer_id="masked", winner_name=MASKED, lot_number=2),
    ]
    buyers = [*ROWS["buyer"], {"buyer_id": "masked", "name": MASKED, "awards": 1}]
    status, body, _ = get(publish(award=awards, buyer=buyers), PATH)
    assert status == 200 and "3 zamówienia</h2>" in body
    masked, road, bzp = body.split('<li class="record ')[1:]
    assert text.money(700 * MILLION).replace(text.NBSP, " ") in masked
    assert "/zamawiajacy/masked" not in masked
    assert "zamawiający, którego nazwy nie pokazujemy" in masked and "część 2" in masked
    assert f"<h3>{cpv_name('45233120-6')}</h3>" in road and "Opublikowano 10.03.2026" in road
    assert f'<a href="{PAGE}">Gmina Testowa</a>' in road
    assert text.money(300 * MILLION).replace(text.NBSP, " ") in road
    assert "https://ted.europa.eu/pl/notice/-/detail/2-2026" in road
    assert "5 000 000,00 zł" in bzp and "Ogłoszenie BZP 2022/BZP 00000003/01" in bzp
    assert body.count('<p class="status">czeka na weryfikację, poza sumą</p>') == 3
    assert body.count(text.UNCONFIRMED_CAVEAT) == 1
    # Not in the main menu.
    assert PATH not in body.split("</header>")[0]


def test_the_list_names_no_contractor(publish):
    body = unescape(get(publish(award=[_waiting(1, 100 * MILLION, joint_bid=True)]), PATH)[1])
    content = body.split('id="tresc"')[1].split("<footer>")[0]
    for word in (CONTRACTOR, KRS, "/firmy", MASKED, text.MASKED_NAME):
        assert word not in content, word
    assert "oferta wspólna" in content


def test_the_list_has_pages(publish):
    app = publish(award=[_waiting(n, n * MILLION) for n in range(1, 31)])
    first, last = get(app, PATH)[1], get(app, PATH, "s=99")[1]
    assert "Strona 1 z 2" in first and f'href="{PATH}?s=2#s"' in first and ' id="s"' in first
    assert "Strona 2 z 2" in last
    shown = [re.findall(r"detail/(\d+)-2026", body) for body in (first, last)]
    assert [int(n) for n in shown[0] + shown[1]] == [*range(30, 0, -1)]
    assert [len(numbers) for numbers in shown] == [25, 5]


def test_without_such_awards_the_list_is_empty_and_nothing_leads_to_it(publish):
    app = publish()
    status, body, _ = get(app, PATH)
    assert status == 200 and "Żadna kwota nie czeka teraz na weryfikację." in body
    assert "<li class=\"record" not in body and text.UNCONFIRMED_NOTES[0] in body
    assert all(PATH not in get(app, page)[1] for page in ("/", PAGE))


def test_a_buyer_page_says_what_its_sums_lack(publish):
    awards = [
        _award(1, 100, 100),
        _waiting(2, 300 * MILLION),
        # A source and a currency without any sum have no card.
        _waiting(3, 5 * MILLION, source="bzp"),
        _waiting(4, 7 * MILLION, currency="EUR"),
    ]
    body = get(publish(award=awards), PAGE)[1]
    link = f'<a href="{PATH}">Poza sumą: {{}} czeka na weryfikację</a>'
    (card,) = body.split('<div class="total ted">')[1:]
    assert link.format("300,0 mln zł") in card.split("</div>")[0]
    assert f"<p>{text.SOURCES['bzp']}. {link.format('5,0 mln zł')}</p>" in body
    assert f"<p>{text.SOURCES['ted']}. {link.format('7,0 mln EUR')}</p>" in body
    assert "Poza sumami: 3 (czeka na weryfikację: 3)." in body
    assert body.count('<p class="status">czeka na weryfikację, poza sumą</p>') == 3


def test_an_assumed_currency_is_said_at_its_award_only(publish):
    awards = [_award(1, 100, 100, currency_assumed=True), _award(2, 200, 200)]
    rows = get(publish(award=awards), PAGE)[1].split('<li class="record ted">')[1:]
    assert len(rows) == 2
    assert all((text.CURRENCY_ASSUMED in row) == ("100,00 zł" in row) for row in rows)


def test_the_data_page_states_both_rules_and_what_stays_in_the_sums(publish):
    body = get(publish(), "/dane")[1]
    for words in (
        *text.UNCONFIRMED_NOTES,
        text.UNCONFIRMED_CAVEAT,
        "od 1 stycznia do 11 czerwca 2021 r. liczymy jako złote",
        "Inne błędne kwoty poniżej limitu pozostają w sumach.",
    ):
        assert body.count(words) == 1, words
    assert f'<a href="{PATH}">' in body
