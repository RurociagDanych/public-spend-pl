"""Polish wording for numbers, amounts, dates and the codes of the marts."""

from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from urllib.parse import quote

from public_spend.privacy import MASKED

NBSP = "\N{NO-BREAK SPACE}"

# The limits of transform/dbt_project.yml; a test keeps the two equal.
AWARD_LIMITS = (1_000_000_000, 250_000_000)
GRANT_LIMITS = (10_000_000_000, 2_500_000_000)
OUTCOME_MONTHS = 36
OUTCOME_MIN_PROCEDURES = 20
RETURN_DAYS_BEFORE = 7
RETURN_DAYS = 90
STEADY_DAYS_APART = 45
STEADY_MAX_NOTICES = 6
FORECAST_DAYS = 30

# What the sums of awards leave out, one rule per line; the quality page holds them all.
AWARD_NOTES = (
    "Bez kwot powyżej limitu: 1 mld zł, a w innej walucie 250 mln. Często to pomyłka w ogłoszeniu, "
    "a jedna taka kwota może przeważyć wszystkie pozostałe. Jeśli umowa na taką kwotę jest "
    "prawdziwa, w sumie jej brakuje.",
    "Bez umów ramowych, bo podają pułap, a nie wydatek. W BZP pomijamy tylko te, których "
    "oznaczenie odczytaliśmy. Wynik z BZP pobrany, zanim zaczęliśmy je czytać, może do czasu "
    "ponownego pobrania wnosić do sum pułap.",
    "W TED tę samą kwotę podaną przy kilku wykonawcach jednej części liczymy raz, chyba że suma "
    "podana w ogłoszeniu wskazuje inaczej.",
    "Umowę z TED podaną ponownie w późniejszym ogłoszeniu tego samego postępowania liczymy raz.",
    "Ta sama umowa w TED i BZP liczy się w TED, o ile zgadzają się zamawiający, wykonawca, kwota "
    "i data. Różnie opisane kopie zostają w obu źródłach, dlatego sum TED i BZP nie należy "
    "dodawać do siebie.",
)
# What stands beside the sums themselves.
SUM_NOTES = (
    "Kwot zamówień powyżej 1 mld zł (250 mln w innej walucie) nie dodajemy, bo często są pomyłką.",
    "Sum TED i BZP nie należy dodawać do siebie: ta sama umowa może być w obu.",
)
ENTRY_NOTE = (
    "Jedno ogłoszenie może dać kilka zamówień: każdą część i każdego wykonawcę liczymy osobno."
)
BOTH_NOTE = "Ta sama umowa może być w TED i w BZP, więc tych liczb nie należy dodawać do siebie."
GRANT_LIMIT_NOTE = "Bez projektów powyżej 10 mld zł (2,5 mld w innej walucie)."
PRIVACY_NOTE = (
    "Nazwę z imieniem i nazwiskiem osoby zastępujemy napisem „nazwa ukryta”; kwota zostaje "
    "przy zamówieniu. Oficjalne ogłoszenie może tę nazwę podawać."
)
MASKED_NAME = "Osoba fizyczna lub jej firma (nazwa ukryta)"
MASKED_GROUP = "Podmioty z nazwą ukrytą"
JOINT_NOTE = "Oferty wspólne nie są wliczane do sum spółek: ogłoszenia nie podają udziałów."
CONTRACTORS_LEFT_OUT = "Na razie celowo nie pokazujemy, kto wykonuje zamówienia."
SEAT_NOTE = (
    "Miejscowość i województwo to siedziba zamawiającego podana w jego ogłoszeniach, a nie miejsce "
    "wykonania zamówienia. Duże instytucje z oddziałami mogą podawać różne. Zamawiający znany "
    "tylko z TED nie ma województwa."
)

SITE = "Przetargownik"
SOURCES = {
    "ted": "TED (duże przetargi ogłaszane w całej UE)",
    "bzp": "BZP (krajowe przetargi)",
    "eu_funds": "Fundusze Europejskie",
    "krs": "Rejestr KRS",
}
CODE = "kod branży (CPV)"
UNKNOWN_CODE = "Kod branży spoza słownika"
# All that is shown while contractors are hidden.
TENDER_SOURCES = ("ted", "bzp")
VALUE_STATUS = {
    "counted": "liczone do sumy",
    "framework": "umowa ramowa: pułap, nie wydatek",
    "out_of_range": "kwota nietypowa, może być pomyłką",
    "joint_partner": "oferta wspólna, kwota przy innym zamówieniu tej samej części",
    "repeated": "powtórzone w nowszym ogłoszeniu",
    "also_in_ted": "ta sama umowa jest też w TED",
    "same_amount": "ta sama kwota części także przy innej umowie",
    "unconfirmed": "czeka na weryfikację",
    "no_value": "brak kwoty",
    "no_currency": "brak waluty",
}
VALUE_REPAIRED = "cena wybranej oferty; ogłoszenie podaje inną kwotę, pewnie bez przecinka"
CURRENCY_ASSUMED = "waluta przyjęta: wyniki z tego okresu zwykle jej nie podają"
# Why an amount is unconfirmed, one rule per line; the dates and limits are those of the marts.
UNCONFIRMED_NOTES = (
    "W TED część kwot z ogłoszeń od 24 lutego do 30 kwietnia 2026 r. jest zawyżona, nawet 100 lub "
    "1000 razy, a z ogłoszenia zwykle nie wynika, które. Dlatego kwota z tego okresu, która wynosi "
    "co najmniej 100 mln zł i nie ma groszy, czeka na weryfikację.",
    "W BZP część kwot z ogłoszeń od 1 października do 31 grudnia 2022 r. straciła przecinek. Gdy "
    "wartość umowy to od 90 do 110 razy cena wybranej oferty w tej samej walucie, ale nie równo "
    "100 razy, nie wiemy, czy to ten błąd. Taka kwota też czeka na weryfikację.",
)
UNCONFIRMED_CAVEAT = (
    "Są wśród nich także prawdziwe umowy na takie kwoty. Nie twierdzimy, że zamawiający popełnił "
    "błąd."
)
COMPANY_STATUS = {
    "active": "aktywna",
    "liquidation": "w likwidacji",
    "suspended": "działalność zawieszona",
    "bankrupt": "w upadłości",
}
_MONTHS = "sty lut mar kwi maj cze lip sie wrz paź lis gru".split()
_MONTHS_OF_DAYS = (
    "stycznia lutego marca kwietnia maja czerwca lipca sierpnia września października listopada "
    "grudnia"
).split()
_WEEKDAYS = "poniedziałek wtorek środa czwartek piątek sobota niedziela".split()


def party(name: str | None, missing: str) -> str:
    """A party name as shown; a masked person has the same words everywhere."""
    return MASKED_NAME if name == MASKED else name or missing


def value_status(row: dict) -> str:
    """The key of ``VALUE_STATUS``: the marts call an amount without a currency ``no_value`` too."""
    status = row["value_status"]
    return "no_currency" if status == "no_value" and row["value"] is not None else status


def seat(locality: str | None, voivodeship: str | None) -> str | None:
    """Where a buyer has its seat, as in ``Testowo, woj. opolskie``; None when nothing is known."""
    return ", ".join(filter(None, [locality, voivodeship and f"woj. {voivodeship}"])) or None


def whole(value: Decimal) -> int:
    """The whole number that ``number`` prints."""
    return int(value.quantize(Decimal(1), ROUND_HALF_UP))


def number(value: int | Decimal, places: int = 0) -> str:
    """Group thousands with spaces and use a decimal comma."""
    rounded = Decimal(value).quantize(Decimal(1).scaleb(-places), ROUND_HALF_UP)
    return f"{rounded:,}".replace(",", NBSP).replace(".", ",")


def money(value: Decimal | None, currency: str | None = "PLN") -> str:
    """The exact amount with its currency, or a dash."""
    if value is None:
        return "brak"
    unit = "zł" if currency == "PLN" else currency or "(brak waluty)"
    return f"{number(value, 2)}{NBSP}{unit}"


def short_money(value: Decimal | None, currency: str = "PLN") -> str:
    """A headline amount rounded to millions or billions."""
    if value is None:
        return "brak kwoty"
    unit = "zł" if currency == "PLN" else currency
    for size, name in ((10**9, "mld"), (10**6, "mln")):
        if abs(value) >= size:
            return f"{number(value / size, 1)}{NBSP}{name}{NBSP}{unit}"
    return money(value, currency)


def day(value: date | None) -> str:
    """A date as DD.MM.YYYY, or a dash."""
    return "brak" if value is None else f"{value:%d.%m.%Y}"


def month(value: date) -> str:
    """A short month name with its year."""
    return f"{_MONTHS[value.month - 1]}{NBSP}{value.year}"


def day_and_month(value: date) -> str:
    """A day of the year in words, as in ``9 stycznia``."""
    return f"{value.day}{NBSP}{_MONTHS_OF_DAYS[value.month - 1]}"


def day_in_words(value: date) -> str:
    """A whole date with its weekday, as in ``5 stycznia 2026, poniedziałek``."""
    return f"{day_and_month(value)} {value.year}, {_WEEKDAYS[value.weekday()]}"


def plural(count: int, one: str, few: str, many: str) -> str:
    """The form that agrees with ``count``: 1 zamówienie, 2 zamówienia, 5 or 12 zamówień."""
    if count == 1:
        return one
    return few if count % 10 in (2, 3, 4) and count % 100 not in (12, 13, 14) else many


def awards(count: int) -> str:
    """A number of awards with its noun."""
    return f"{number(count)} {plural(count, 'zamówienie', 'zamówienia', 'zamówień')}"


def in_sum(counted: int, records: int, one: str = "zamówienia", many: str = "zamówień") -> str:
    """How many of the ``records`` a sum holds; the nouns are in the genitive."""
    return f"W sumie: {number(counted)} z {number(records)} {plural(records, one, many, many)}"


def notice_url(source: str, notice_number: str | None) -> str | None:
    """The address of the official notice."""
    if not notice_number:
        return None
    if source == "ted":
        return f"https://ted.europa.eu/pl/notice/-/detail/{quote(notice_number, safe='')}"
    return (
        "https://ezamowienia.gov.pl/mo-client-board/bzp/notice-details/"
        f"{quote(notice_number, safe='')}"
    )
