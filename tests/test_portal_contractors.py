"""The switch that hides contractors, the name of the site and the contact address."""

import re
from datetime import date
from html import unescape

import pytest
from test_portal import BUYER, KRS, ROWS, TODAY, _award, _publish, _source, get

from public_spend.portal import __main__ as command
from public_spend.portal import text
from public_spend.portal.app import Portal
from public_spend.portal.cpv import cpv_name
from public_spend.privacy import MASKED

PAGE = f"/zamawiajacy/{BUYER}"
# Each stands in one table only, so a leak names its column.
CONTRACTOR = ("Alfa Zwycięska", "Beta Rejestrowa", "Gamma Dotowana", "TESTOWO", KRS)
FORBIDDEN = (
    *CONTRACTOR,
    *("/firmy", "KRS", "spółk", "Fundusz", "Rejestr Sądowy", "projekty UE"),
    *(MASKED, text.MASKED_NAME, text.MASKED_GROUP, "nazwa ukryta", "nazwą ukrytą"),
)


def _quality(source: str, **extra) -> dict:
    counts = dict.fromkeys(("files", "listed", "parsed", "kept", "masked", "records"), 5)
    shares = dict.fromkeys(("party_empty_share", "linked_share", "value_empty_share"), 0.5)
    month = {"source": source, "month": date(2026, 1, 1), "month_check": "held"}
    return month | counts | shares | {"dropped_mixed": 2, "dropped_malformed": 1} | extra


TABLES = ROWS | {
    "company": [
        {
            "krs": KRS,
            "name": "Beta Rejestrowa",
            "locality": "TESTOWO",
            "awards_won": 3,
            "grants_received": 1,
        }
    ],
    "buyer": [
        {"buyer_id": BUYER, "name": "Gmina Testowa", "nip": "0000000000", "krs": KRS, "awards": 30},
        {"buyer_id": "regon:990000000", "name": "Szpital Testowy", "awards": 1},
        {"buyer_id": "name:ab", "name": "Muzeum Testowe", "awards": 0},
        {"buyer_id": "masked", "name": MASKED, "awards": 99},
    ],
    "award": [
        *[_award(n, 100, 100, winner_name="Alfa Zwycięska") for n in range(1, 28)],
        _award(28, 100, 100, winner_name=MASKED, winner_krs=None, cpv="45233120-6"),
        _award(29, 100, 100, winner_name=MASKED, winner_krs=None, cpv="99999999-9"),
        _award(30, 100, 100, winner_name="Alfa Zwycięska", winner_krs=None, joint_bid=True)
        | {"winner_probable_krs": KRS, "buyer_id": "regon:990000000"},
    ],
    "grant": [
        {
            "grant_id": "1",
            "contract_number": "TEST/1",
            "beneficiary_name": "Gamma Dotowana",
            "beneficiary_krs": KRS,
            "value": 100,
            "currency": "PLN",
            "value_status": "counted",
        },
        {
            "grant_id": "2",
            "contract_number": "TEST/2",
            "beneficiary_name": "Gamma Dotowana",
            "beneficiary_probable_krs": KRS,
            "value": 100,
            "currency": "PLN",
            "value_status": "counted",
        },
    ],
    "monthly_summary": [
        ROWS["monthly_summary"][0] | {"source": source} for source in ("ted", "bzp", "eu_funds")
    ],
    # Every source is out of date, so each one shown is named in a warning.
    "source_status": [
        _source(source, date(2025, 1, 1)) for source in ("ted", "bzp", "krs", "eu_funds")
    ],
    "quality": [_quality(source) for source in ("ted", "bzp", "krs", "eu_funds")],
}


@pytest.fixture(scope="module")
def database(tmp_path_factory):
    path = tmp_path_factory.mktemp("contractors") / "portal.duckdb"
    _publish(path, TABLES)
    return path


@pytest.fixture(scope="module")
def hidden(database) -> Portal:
    return Portal(database, today=lambda: TODAY)


@pytest.fixture(scope="module")
def shown(database) -> Portal:
    return Portal(database, today=lambda: TODAY, contractors=True)


def _walk(app: Portal) -> dict[tuple[str, str], tuple[int, str]]:
    """Every page a visitor can reach by a link, and those reached by typing."""
    waiting = [
        ("/", ""),
        ("/zamawiajacy", "q=test"),
        ("/zamawiajacy", "q=nikogo"),
        ("/zamawiajacy/name:ab", ""),
        ("/zamawiajacy/masked", ""),
        ("/firmy", ""),
        ("/firmy", "q=test"),
        (f"/firmy/{KRS}", ""),
        ("/brak", ""),
    ]
    found = {}
    while waiting:
        page = waiting.pop()
        if page in found:
            continue
        status, body, _ = get(app, *page)
        found[page] = status, unescape(body)
        for href in re.findall(r'href="(/[^"#]*)', body):
            path, _, query = unescape(href).partition("?")
            if path != "/style.css":
                waiting.append((path, query))
    return found


def test_no_page_names_a_contractor_while_they_are_hidden(hidden):
    pages = _walk(hidden)
    assert {path for (path, _), (status, _) in pages.items() if status == 200} == {
        *("/", "/najnowsze", "/zamawiajacy", "/dane", "/jakosc", "/weryfikacja"),
        *(PAGE, "/zamawiajacy/regon:990000000", "/zamawiajacy/name:ab"),
    }
    assert (PAGE, "u=2&d=1&p=1") in pages
    for page, (_, body) in pages.items():
        for word in (*FORBIDDEN, "Public Spend"):
            assert word.lower() not in body.lower(), (page, word)


def test_the_walk_would_find_every_forbidden_word(shown):
    pages = _walk(shown).values()
    assert not any("Public Spend" in body for _, body in pages)
    everything = " ".join(body for _, body in pages).lower()
    # The masked value itself is never printed in either mode.
    assert [word for word in FORBIDDEN if word.lower() not in everything] == [MASKED]


@pytest.mark.parametrize("path", ["/firmy", f"/firmy/{KRS}"])
def test_company_pages_look_like_any_unknown_page(hidden, shown, path):
    status, body, _ = get(hidden, path)
    assert (status, body) == get(hidden, "/brak")[:2] and status == 404
    assert get(shown, path)[0] == 200


def test_the_award_list_names_the_purchase_and_keeps_the_rest(hidden):
    first = get(hidden, PAGE)[1].split("Udzielone zamówienia</h2>")[1]
    headings = re.findall(r'<li class="record ted"><div><h3>(.*?)</h3>', first)
    # Ordered by identifier within a day; most rows of the fixture have no code.
    assert len(headings) == 25 and set(headings) == {
        cpv_name("45233120-6"),
        "Przedmiot nieznany",
    }
    assert "100,00 zł" in first and "Opublikowano 05.01.2026" in first
    assert 'class="status"' not in first and "kod branży (CPV) 45233120-6" in first
    assert "https://ted.europa.eu/pl/notice/-/detail/28-2026" in first
    assert first.count(text.CONTRACTORS_LEFT_OUT) == 1


def test_the_overview_searches_buyers_and_counts_tenders_only(hidden, shown):
    _, body, _ = get(hidden, "/")
    assert 'action="/zamawiajacy"' in body and body.count('class="figure"') == 2
    assert "Jak publiczni zamawiający prowadzą przetargi</h1>" in body
    _, body, _ = get(shown, "/")
    assert 'action="/firmy"' in body and body.count('class="figure"') == 3
    assert '<p class="figure">30 projektów</p><p class="detail">Lista z 01.01.2025</p>' in body
    assert "Jak publiczni zamawiający prowadzą przetargi</h1>" in body


def test_grants_alone_are_no_data_while_contractors_are_hidden(tmp_path):
    path = tmp_path / "portal.duckdb"
    _publish(path, {"monthly_summary": [TABLES["monthly_summary"][2]]})
    assert "Nie ma jeszcze danych" in get(Portal(path), "/")[1]


def test_the_data_and_quality_pages_say_once_that_contractors_are_left_out(hidden, shown):
    for path in ("/dane", "/jakosc"):
        assert get(hidden, path)[1].count(text.CONTRACTORS_LEFT_OUT) == 1
        assert text.CONTRACTORS_LEFT_OUT not in get(shown, path)[1]


def test_the_terms_of_the_checks_are_explained_once(hidden, shown):
    for app in (hidden, shown):
        body = get(app, "/jakosc")[1]
        for term in ("Kontrola miesiąca", "Wiersze zachowane", "Pliki ze starszym filtrem"):
            assert body.count(f"<li>{term}: ") == 1, term
        assert ("bez wierszy z nazwą ukrytą" in body) == (app is shown)
        assert get(app, "/dane")[1].count("<li>Odrzucone przez filtr: ") == 1


@pytest.mark.parametrize("contractors", [False, True])
def test_the_title_starts_with_the_name_and_never_holds_the_query(tmp_path, contractors):
    path = tmp_path / "portal.duckdb"
    buyers = [
        {"buyer_id": BUYER, "name": "Gmina <b> & Testowa", "awards": 1},
        {"buyer_id": "name:ab", "name": MASKED, "awards": 1},
    ]
    _publish(path, TABLES | {"buyer": buyers})
    app = Portal(path, today=lambda: TODAY, contractors=contractors)

    def title(path: str, query: str = "") -> str:
        return re.search("<title>(.*?)</title>", get(app, path, query)[1])[1]

    assert title(PAGE) == "Gmina &lt;b&gt; &amp; Testowa | Przetargownik"
    assert title("/zamawiajacy/name:ab") == "Zamawiający | Przetargownik"
    assert title("/zamawiajacy", "q=tajemnica") == "Zamawiający | Przetargownik"
    company = "Beta Rejestrowa" if contractors else "Nie ma takiej strony"
    assert title(f"/firmy/{KRS}") == f"{company} | Przetargownik"


@pytest.mark.parametrize("contractors", [False, True])
def test_a_shared_link_describes_its_page(tmp_path, contractors):
    path = tmp_path / "portal.duckdb"
    buyers = [
        {"buyer_id": BUYER, "name": 'Gmina "<b>" & Testowa', "awards": 1},
        {"buyer_id": "name:ab", "name": MASKED, "awards": 1},
    ]
    _publish(path, TABLES | {"buyer": buyers})
    app = Portal(path, today=lambda: TODAY, contractors=contractors)

    def described(path: str, query: str = "") -> str:
        head = get(app, path, query)[1].split("</head>")[0]
        title = re.search("<title>(.*?)</title>", head)[1]
        description = re.search('<meta name="description" content="([^"]+)">', head)[1]
        assert re.findall('<meta property="og:([a-z_]+)" content="([^"]*)">', head) == [
            ("title", title),
            ("description", description),
            ("type", "website"),
            ("site_name", "Przetargownik"),
            ("locale", "pl_PL"),
        ]
        assert "http" not in head and not re.search(r"\d", description)
        return description

    own = described(PAGE)
    assert own.startswith("Gmina &quot;&lt;b&gt;&quot; &amp; Testowa: ")
    assert described("/zamawiajacy/name:ab").startswith("Zamawiający: ")
    assert "tajemnica" not in described("/zamawiajacy", "q=tajemnica")
    fixed = ["/", "/najnowsze", "/weryfikacja", "/zamawiajacy", "/dane", "/jakosc"]
    fixed += ["/firmy", f"/firmy/{KRS}"] if contractors else []
    descriptions = [described(page) for page in fixed]
    assert len(set(descriptions)) == len(fixed) and max(map(len, descriptions)) <= 160


def test_an_error_page_has_no_description(shown, tmp_path):
    missing = Portal(tmp_path / "none")
    answers = [get(shown, "/brak"), get(shown, "/", method="POST"), get(missing, "/")]
    assert [status for status, *_ in answers] == [404, 405, 503]
    assert not any("og:" in body or 'name="description"' in body for _, body, _ in answers)


def test_quality_counts_still_add_up_without_the_masked_line(hidden, shown):
    kept = "<dt>Wiersze zachowane</dt><dd>{}</dd>"
    _, body, _ = get(hidden, "/jakosc")
    assert body.count(kept.format(10)) == 2 and body.count("<dt>Odrzucone</dt><dd>3</dd>") == 2
    assert get(shown, "/jakosc")[1].count(kept.format(5)) == 4


@pytest.mark.parametrize("contractors", [False, True])
def test_quality_opens_the_newest_year_and_marks_a_closed_one(tmp_path, contractors):
    clean = {"month_check": "passed"}
    months = [
        _quality("ted", month=date(2026, 1, 1), **clean),
        _quality("ted", month=date(2025, 12, 1), **clean),
        _quality("ted", month=date(2025, 11, 1), **clean, missing_days=2),
        _quality("ted", month=date(2025, 10, 1)),
        _quality("ted", month=date(2024, 5, 1), **clean, files=0),
        _quality("ted", month=date(2023, 5, 1), **clean),
        # The newest year of a source counts, not the newest of the page.
        _quality("bzp", month=date(2025, 3, 1), **clean),
    ]
    path = tmp_path / "portal.duckdb"
    _publish(path, TABLES | {"quality": months})
    _, body, _ = get(Portal(path, contractors=contractors), "/jakosc")
    assert '<div class="sources"><section class="quality ted">' in body
    assert body.count('<section class="quality ') == (4 if contractors else 2)
    years = re.findall(
        r'<details class="(year[ a-z]*)"( open="")?><summary><strong>(\d+)</strong>(.*?)</summary>',
        body,
    )
    assert [(*found[:3], re.findall("<span>(.*?)</span>", found[3])) for found in years] == [
        ("year", ' open=""', "2026", ["miesiące: 1"]),
        ("year bad", "", "2025", ["miesiące: 3", "z brakami danych: 1", "wstrzymane: 1"]),
        ("year bad", "", "2024", ["miesiące: 1", "z brakami danych: 1"]),
        ("year", "", "2023", ["miesiące: 1"]),
        ("year", ' open=""', "2025", ["miesiące: 1"]),
    ]


@pytest.mark.parametrize("contractors", [False, True])
def test_every_kind_of_page_carries_the_name(database, tmp_path, contractors):
    app = Portal(database, contractors=contractors)
    missing = Portal(tmp_path / "none", contractors=contractors)
    answers = [
        *(get(app, path) for path in ("/", "/zamawiajacy", PAGE, "/dane", "/jakosc", "/brak")),
        get(app, "/", method="POST"),
        get(app, "/", "q=" + "x" * 2000),
        get(missing, "/"),
    ]
    assert [status for status, *_ in answers] == [200] * 5 + [404, 405, 400, 503]
    for _, body, _ in answers:
        assert " | Przetargownik</title>" in body
        assert 'class="brand">Przetargownik</a>' in body
        assert "Public Spend" not in body
        assert ('href="/firmy"' in body) == contractors


@pytest.mark.parametrize(
    ("address", "label"),
    [
        ("mailto:kontakt@example.com?subject=Portal", "kontakt@example.com"),
        ("https://example.com/kontakt", "https://example.com/kontakt"),
    ],
)
def test_the_contact_is_for_errors_and_removal(database, address, label):
    _, body, _ = get(Portal(database, address), "/dane")
    assert f'<a href="{address}" rel="noreferrer">{label}</a>' in body
    assert "Błędy w przetworzeniu danych i prośby o usunięcie danych" in body


@pytest.fixture
def start(monkeypatch, tmp_path):
    """Run the command with an environment; gives its exit status and the portals it served."""

    def run(**environment) -> tuple[int, list[Portal]]:
        class Served(Exception):
            pass

        served = []

        def serve(app, host, port):
            served.append(app)
            raise Served

        monkeypatch.setattr(command, "serve", serve)
        monkeypatch.setenv("PUBLIC_SPEND_DATA_DIR", str(tmp_path))
        for name in ("PUBLIC_SPEND_CONTACT_URL", "PUBLIC_SPEND_CONTRACTORS"):
            monkeypatch.delenv(name, raising=False)
        for name, value in environment.items():
            monkeypatch.setenv(name, value)
        try:
            return command.main([]), served
        except Served:
            return 0, served

    return run


@pytest.mark.parametrize(
    ("value", "contractors"),
    [(None, False), ("", False), ("1", False), ("true", False), ("SHOW", False), ("show", True)],
)
def test_only_the_exact_word_shows_contractors(start, value, contractors):
    environment = {} if value is None else {"PUBLIC_SPEND_CONTRACTORS": value}
    _, [app] = start(**environment)
    assert app.contractors is contractors


@pytest.mark.parametrize(
    "address",
    [
        *("http://example.com", "javascript:alert(1)", "data:text/html,x", "example.com"),
        *("kontakt@example.com", "//example.com", "https:", "https://[", "mailto:"),
        *("mailto:kontakt@example.com\nx", "https://example.com/\r\nx", "java\nscript:alert(1)"),
        *(" mailto:kontakt@example.com", "mailto:a b@example.com", "https://example.com/a b"),
        *("mailto:<script>alert(1)</script>", "mailto:kontakt"),
    ],
)
def test_another_contact_address_stops_the_start(start, capsys, address):
    assert start(PUBLIC_SPEND_CONTACT_URL=address) == (2, [])
    printed = capsys.readouterr().err
    assert printed == "PUBLIC_SPEND_CONTACT_URL must be an https: or mailto: address\n"


@pytest.mark.parametrize(
    ("address", "contact"),
    [
        ("", None),
        ("mailto:kontakt@example.com", "mailto:kontakt@example.com"),
        ("https://example.com/kontakt", "https://example.com/kontakt"),
    ],
)
def test_an_empty_https_or_mail_address_is_accepted(start, address, contact):
    _, [app] = start(PUBLIC_SPEND_CONTACT_URL=address)
    assert app.contact_url == contact
