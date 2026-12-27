"""The data and method page: sources, freshness, coverage, counting rules and known bias."""

from __future__ import annotations

from urllib.parse import unquote, urlsplit

from public_spend.portal import layout, outcomes, text
from public_spend.portal.data import Reader
from public_spend.portal.html import Html, join, tag

_SOURCES = {
    "krs": (
        "Ministerstwo Sprawiedliwości",
        "https://prs.ms.gov.pl/krs/openApi",
        "CC0 1.0",
    ),
    "eu_funds": (
        "Ministerstwo Funduszy i Polityki Regionalnej",
        "https://dane.gov.pl/pl/dataset/13939,lista-beneficjentow-projektow-funduszy-europejskich-2021-2027",
        "CC0 1.0",
    ),
    "bzp": (
        "Urząd Zamówień Publicznych",
        "https://ezamowienia.gov.pl/pl/integracja/",
        "dostęp bezpłatny; warunków ponownego wykorzystania wydawca nie określił",
    ),
    "ted": (
        "Urząd Publikacji Unii Europejskiej",
        "https://ted.europa.eu/en/legal-notice",
        "ogłoszenia można swobodnie wykorzystywać",
    ),
}
# docs/DATA_SOURCES.md, quoted in the language it is written in.
_REGISTERS = (
    "National Court Register (KRS) API, Ministry of Justice; lists of EU Funds projects, "
    "Ministry of Funds and Regional Policy; "
)
_ATTRIBUTION = (
    "Biuletyn Zamowien Publicznych, Public Procurement Office; TED, (c) European Union. The data "
    f"has been processed by {text.SITE} and is not an official register. None of these publishers "
    "endorses this project."
)


def _source(source: str, row: dict | None, contractors: bool) -> Html:
    publisher, url, terms = _SOURCES[source]
    facts = [
        ("Wydawca", tag("a", publisher, href=url, rel="noreferrer")),
        ("Warunki", terms),
    ]
    if row is None:
        facts.append(("Stan", "brak danych w tym wydaniu"))
    else:
        dated = source in ("ted", "bzp")
        facts += [
            (
                "Zakres dni" if dated else "Data danych",
                " - ".join(
                    dict.fromkeys([text.day(row["first_date"]), text.day(row["last_date"])])
                ),
            ),
            ("Brakujące dni", text.number(row["missing_days"]) if dated else None),
            ("Pobrane wiersze", text.number(row["landed_records"])),
            ("Opublikowane", text.number(row["published_records"])),
            ("Zastąpione lub powtórzone", text.number(row["superseded_or_repeated"])),
            ("Z nazwą ukrytą", text.number(row["masked_records"]) if contractors else None),
            ("Odrzucone przez filtr", text.number(row["dropped_by_filter"])),
            ("Nieczytelne", text.number(row["unreadable"])),
            ("Powyżej limitu kwoty", text.number(row["out_of_range_values"])),
        ]
    return tag(
        "div",
        tag("h3", text.SOURCES[source]),
        tag(
            "dl",
            [tag("div", tag("dt", k), tag("dd", v)) for k, v in facts if v is not None],
        ),
        class_=f"source {source}",
    )


def _share(part: int, whole: int) -> str:
    return text.number(100 * part / whole if whole else 0, 1) + "%"


def _links(reader: Reader) -> Html:
    awards = reader.one("select count(*) as n, count(winner_krs) as linked from award")
    grants = reader.one('select count(*) as n, count(beneficiary_krs) as linked from "grant"')
    companies = reader.one("select count(*) as n from company")["n"]
    return join(
        tag("h2", "Powiązania ze spółkami"),
        tag(
            "p",
            "Do spółki przypisujemy tylko wiersze z jej numerem NIP lub REGON. ",
            f"Takie powiązanie ma {_share(awards['linked'], awards['n'])} udzieleń "
            f"i {_share(grants['linked'], grants['n'])} projektów UE. "
            f"Rejestr w tym wydaniu liczy {text.number(companies)} podmiotów.",
        ),
    )


def _report(contact_url: str | None) -> str:
    if not contact_url:
        return "Adres do zgłaszania błędów nie został jeszcze podany dla tej instalacji."
    parts = urlsplit(contact_url)
    label = unquote(parts.path) if parts.scheme == "mailto" else contact_url
    return join(
        "Błędy w przetworzeniu danych i prośby o usunięcie danych zgłoś tutaj: ",
        tag("a", label, href=contact_url, rel="noreferrer"),
        ".",
    )


def _privacy() -> Html:
    """How names are treated while contractors are shown."""
    return join(
        tag(
            "p",
            "Dane spółek, innych osób prawnych i instytucji publicznych pokazujemy w całości, "
            "z NIP i REGON. Dane osób fizycznych, w tym jednoosobowych działalności i spółek "
            "cywilnych, ograniczamy. " + text.PRIVACY_NOTE,
        ),
        layout.notes(
            "Gdy nie da się odróżnić podmiotu od jednoosobowej działalności, zostaje sama nazwa: "
            "bez NIP, REGON i miejscowości.",
            "Imiona rozpoznaje lista z rejestru PESEL, więc rzadkie imię może nie zostać "
            "rozpoznane, a nazwa firmowa podobna do nazwiska może zostać ukryta.",
            "Samo nazwisko w nazwie firmy zostaje. Zostaje też osoba dopisana do nazwy spółki "
            "przed jej formą prawną.",
        ),
    )


def _buyer_privacy() -> Html:
    """How names are treated while only buyers are shown."""
    return join(
        tag(
            "p",
            "Z nazwy pokazujemy tylko zamawiających, z NIP, REGON i siedzibą, jeśli je znamy. "
            "Zamawiający, w którego nazwie rozpoznamy imię i nazwisko osoby, nie ma tu strony, "
            "a jego kwoty zostają w sumach. Oficjalne ogłoszenie, do którego prowadzi odnośnik, "
            "może podawać nazwiska.",
        ),
        layout.notes(
            "Imiona rozpoznaje lista z rejestru PESEL, więc rzadkie imię może nie zostać "
            "rozpoznane, a nazwa podobna do nazwiska może zostać pominięta.",
        ),
    )


def method(reader: Reader, contact_url: str | None, contractors: bool) -> Html:
    """The body of ``/dane``."""
    status = {row["source"]: row for row in reader.rows("select * from source_status")}
    if contractors:
        sources = tuple(_SOURCES)
        joint = text.JOINT_NOTE + " W sumie zamawiającego i miesiąca liczą się raz."
        gaps = (
            "Podmiot bez formy prawnej w nazwie, którego źródło nie wskazuje jako publiczny, "
            "pokazujemy bez NIP i REGON, więc nie powiążemy go ze spółką.",
            "Nie pokazujemy tytułów zamówień ani projektów; treść jest w oficjalnym ogłoszeniu.",
        )
    else:
        sources = text.TENDER_SOURCES
        joint = "Oferta wspólna liczy się w sumie zamawiającego i miesiąca raz."
        gaps = (
            text.CONTRACTORS_LEFT_OUT,
            "Nie pokazujemy tytułów zamówień; treść jest w oficjalnym ogłoszeniu.",
        )
    return join(
        tag("h1", "Dane i metoda"),
        tag(
            "p",
            "Dane są przetworzone: odfiltrowane, ograniczone do wybranych pól i połączone. "
            "Mogą być opóźnione lub niepełne. To nie jest urzędowy rejestr i nie ma mocy prawnej.",
            class_="lead",
        ),
        tag("h2", "Źródła, świeżość i pokrycie"),
        tag("div", [_source(s, status.get(s), contractors) for s in sources], class_="sources"),
        contractors and _links(reader),
        tag("h2", "Jak liczymy sumy"),
        layout.notes(
            *text.AWARD_NOTES,
            *(["Projekty UE: " + text.GRANT_LIMIT_NOTE] if contractors else []),
            "Błędne kwoty poniżej limitu pozostają w sumach.",
            joint,
            "Umowa ramowa podaje pułap, nie wydatek.",
            "Ta sama umowa w TED i BZP liczy się w TED, o ile zgadzają się zamawiający, "
            "wykonawca, kwota i data. Różnie opisane kopie zostają w obu źródłach.",
            "Nie przeliczamy walut.",
        ),
        tag("h2", "Jak porównujemy zamawiających"),
        tag(
            "p",
            "Na stronie zamawiającego pokazujemy, jak kończyły się jego przetargi krajowe (BZP) "
            f"z {text.OUTCOME_MONTHS} miesięcy do najnowszego wyniku w danych. Każde postępowanie "
            f"liczy się raz, bez względu na liczbę części. {outcomes.SIMILAR_NOTE} "
            f"Porównanie pokazujemy od {text.OUTCOME_MIN_PROCEDURES} postępowań zamawiającego, "
            "osobno dla każdej miary. ",
            outcomes.left_out(reader),
        ),
        tag("h2", "Jak szukamy powtórek i stałych zakupów"),
        tag(
            "p",
            "Powtórka to nowe ogłoszenie BZP tego samego zamawiającego (po NIP) z tym samym kodem "
            f"CPV, od {text.RETURN_DAYS_BEFORE} dni przed wynikiem do {text.RETURN_DAYS} dni po "
            "nim. Nie dowodzi to, że chodzi o ten sam zakup, dlatego obok pokazujemy, jak często "
            "takie ogłoszenie pojawia się po zwykłym rozstrzygnięciu. Stały zakup to klasa CPV "
            "(5 pierwszych cyfr kodu) ogłaszana przez zamawiającego w każdym z trzech kolejnych "
            f"lat, łącznie najwyżej {text.STEADY_MAX_NOTICES} razy, z pierwszymi ogłoszeniami "
            f"roku odległymi o najwyżej {text.STEADY_DAYS_APART} dni. Przewidywany dzień to "
            f"środkowy z trzech, z zapasem {text.FORECAST_DAYS} dni w obie strony.",
        ),
        tag(
            "p",
            "Te progi wybraliśmy, patrząc na te same dane, na których mierzymy wyniki, więc "
            "podane odsetki mogą być trochę za dobre. Nie znajdziemy powtórki pod innym kodem CPV "
            "ani zakupu ogłaszanego raz pod koniec grudnia, a raz na początku stycznia.",
        ),
        tag("h2", "Znane braki i skrzywienia"),
        layout.notes(
            "Wynik z BZP pobrany, zanim zaczęliśmy czytać oznaczenie umowy ramowej, może do czasu "
            "ponownego pobrania wnosić do sum pułap zamiast wydatku.",
            f"{text.SEAT_NOTE} Na stronie zamawiającego pokazujemy wartość, którą podaje co "
            "najmniej 90% jego pozycji z siedzibą, a gdy takiej nie ma, żadnej.",
            *gaps,
        ),
        tag("h2", "Zgłoś błąd"),
        tag(
            "p",
            f"Jeśli błąd jest w ogłoszeniu{' lub rejestrze' if contractors else ''}, poprawić może "
            "go tylko wydawca źródła. ",
            _report(contact_url),
        ),
        tag("h2", "Prywatność"),
        _privacy() if contractors else _buyer_privacy(),
        tag(
            "p",
            "Bez logowania, ciasteczek, śledzenia i skryptów. Aplikacja nie zapisuje adresów "
            "IP ani wyszukiwanych haseł, ale serwery pośredniczące mogą je zachować w swoich "
            "dziennikach technicznych.",
        ),
        tag("h2", "Atrybucja"),
        tag("blockquote", "Sources: ", contractors and _REGISTERS, _ATTRIBUTION, lang="en"),
        tag(
            "p",
            tag(
                "a",
                "Nazwy kodów CPV: Urząd Publikacji Unii Europejskiej, eForms SDK, CC BY 4.0",
                href="https://github.com/OP-TED/eForms-SDK",
                rel="noreferrer",
            ),
            " (",
            tag(
                "a",
                "treść licencji",
                href="https://creativecommons.org/licenses/by/4.0/",
                rel="noreferrer",
            ),
            "). Wybraliśmy same polskie nazwy kodów. Wydawca nie firmuje tego projektu.",
        ),
    )
