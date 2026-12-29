"""The data and method page: sources, freshness, coverage, counting rules and known bias."""

from __future__ import annotations

from urllib.parse import unquote, urlsplit

from public_spend.portal import layout, outcomes, tenders, text, unconfirmed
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
# The Polish wording of the attribution in docs/DATA_SOURCES.md.
_REGISTERS = (
    "Krajowy Rejestr Sądowy (API KRS), Ministerstwo Sprawiedliwości; listy projektów Funduszy "
    "Europejskich, Ministerstwo Funduszy i Polityki Regionalnej; "
)
_ATTRIBUTION = (
    "Biuletyn Zamówień Publicznych, Urząd Zamówień Publicznych; TED, © Unia Europejska. Dane "
    f"przetworzył {text.SITE} i nie są one urzędowym rejestrem. Żaden z tych wydawców nie firmuje "
    "tego projektu."
)
_GLOSSARY = (
    ("Przetarg", "procedura, w której zamawiający zbiera oferty i wybiera wykonawcę."),
    (
        "Część",
        "fragment przetargu z osobnymi ofertami i osobnym wynikiem. Przetarg bez podziału to jedna "
        "część.",
    ),
    (
        "Zamówienie",
        "to, co zostało udzielone: jedna część u jednego wykonawcy. Jedno ogłoszenie może dać "
        "kilka zamówień. W TED i BZP są też zamówienia udzielone bez przetargu.",
    ),
    ("Ogłoszenie", "oficjalny dokument w BZP lub TED, na przykład o przetargu albo o wyniku."),
    ("BZP", "Biuletyn Zamówień Publicznych, krajowy dziennik ogłoszeń, głównie o przetargach."),
    (
        "TED",
        "unijny dziennik ogłoszeń, głównie o dużych przetargach ogłaszanych w całej UE. Nie "
        "znaczy to, że płaci za nie Unia.",
    ),
    (
        "Kod branży (CPV)",
        "numer z unijnego słownika, który mówi, co się kupuje. Dwie pierwsze cyfry to branża.",
    ),
    (
        "Umowa ramowa",
        "ustala warunki przyszłych zakupów i ich pułap, czyli najwyższą kwotę, a nie wydatek.",
    ),
)


def _heading(anchor: str) -> Html:
    return tag("h2", layout.METHOD[anchor], id=anchor)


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
            ("Pobrane", text.number(row["landed_records"])),
            ("Opublikowane", text.number(row["published_records"])),
            ("Zastąpione lub powtórzone", text.number(row["superseded_or_repeated"])),
            ("Z nazwą ukrytą", text.number(row["masked_records"]) if contractors else None),
            ("Odrzucone przez filtr", text.number(row["dropped_by_filter"])),
            ("Nieczytelne", text.number(row["unreadable"])),
            ("Kwoty nietypowe, często pomyłki", text.number(row["out_of_range_values"])),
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
            "Do spółki przypisujemy tylko zamówienia i projekty z jej numerem NIP lub REGON. ",
            f"Takie powiązanie ma {_share(awards['linked'], awards['n'])} zamówień "
            f"i {_share(grants['linked'], grants['n'])} projektów UE. "
            f"Rejestr w tym wydaniu liczy {text.number(companies)} podmiotów.",
        ),
    )


def _amounts() -> Html:
    """What helps to read the amount of one award; the rules of the sums are on ``/jakosc``."""
    return layout.notes(
        "Kwota nietypowa, czyli powyżej 1 mld zł (250 mln w innej walucie) lub ujemna, to często "
        "pomyłka w ogłoszeniu. Na stronie zamawiającego pokazujemy ją z dopiskiem.",
        "Umowa ramowa podaje pułap, a nie wydatek. Jeśli nie odczytaliśmy jej oznaczenia, "
        "dopisku może brakować.",
        "W części wyników BZP z okresu od 1 października do 31 grudnia 2022 r. kwota straciła "
        "przecinek. Gdy to dokładnie 100 razy cena wybranej oferty, pokazujemy tę cenę, "
        "z dopiskiem przy zamówieniu.",
        join(
            "Wątpliwe kwoty z TED z wiosny 2026 r. i z BZP z jesieni 2022 r. mają dopisek „czeka "
            f"na weryfikację”. {text.UNCONFIRMED_CAVEAT} Lista i zasady: ",
            tag("a", unconfirmed.HEADING, href=unconfirmed.PATH),
            ".",
        ),
        "Wyniki BZP z okresu od 1 stycznia do 11 czerwca 2021 r. zwykle nie podają waluty. "
        "Przyjmujemy złote, z dopiskiem przy zamówieniu. Wyjątek to 15 ogłoszeń, w których "
        "waluta jest niepewna.",
        "Kwota oferty wspólnej stoi tylko przy jednym zamówieniu z danej części. Przy pozostałych "
        "jest o tym dopisek.",
        "Lista najnowszych zamówień nie podaje kwot nietypowych, pułapów oznaczonych umów "
        "ramowych ani kwot, które czekają na weryfikację.",
        "Inne kwoty też mogą być błędne. Zanim użyjesz kwoty, sprawdź ogłoszenie.",
    )


def _open_tenders() -> Html:
    """Which tenders the list of open ones holds, how titles are hidden and deadlines followed."""
    return join(
        tag(
            "p",
            f"Zakładka „{tenders.HEADING}” na stronie „Najnowsze” i strony zamawiających pokazują "
            "krajowe przetargi (BZP), w których można jeszcze złożyć ofertę. Przetarg znika "
            "z listy najwyżej kilkanaście minut po terminie według czasu w Polsce, a gdy nie "
            "podano godziny, po końcu dnia. Dane odświeżamy raz dziennie, w nocy.",
        ),
        layout.notes(
            "Nie ma tam przetargów z TED ani takich, których wszystkie części są już "
            "rozstrzygnięte.",
            "Tytuł pokazujemy tylko, dopóki przetarg jest otwarty. Gdy może zawierać nazwisko "
            "osoby albo dane kontaktowe, ukrywamy go i w jego miejscu podajemy branżę. Reguła bywa "
            "zawodna: czasem ukrywa nazwę ulicy lub patrona, a samo nazwisko może przepuścić.",
            "O zmianie terminu urząd publikuje osobne ogłoszenie. Czytamy takie ogłoszenia od "
            "1 grudnia 2026 r. i podajemy termin z najnowszego oraz dzień, w którym się ukazało. "
            "Gdy nie uda się go pobrać lub odczytać, na liście może zostać poprzedni termin.",
            "Dopisek „Ten urząd” używa tych samych liczb co porównanie na stronie zamawiającego i "
            "pomija różnice do 2 punktów procentowych.",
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
            "a jego zamówienia zostają w liczbach. Oficjalne ogłoszenie, do którego prowadzi "
            "odnośnik, może podawać nazwiska.",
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
        gaps = (
            "Podmiot bez formy prawnej w nazwie, którego źródło nie wskazuje jako publiczny, "
            "pokazujemy bez NIP i REGON, więc nie powiążemy go ze spółką.",
            "Tytuły mają tylko otwarte przetargi. Przy udzielonych zamówieniach, unieważnionych "
            "przetargach i projektach ich nie pokazujemy; treść zamówienia jest w oficjalnym "
            "ogłoszeniu.",
        )
    else:
        sources = text.TENDER_SOURCES
        gaps = (
            text.CONTRACTORS_LEFT_OUT,
            "Tytuły mają tylko otwarte przetargi. Przy udzielonych zamówieniach i unieważnionych "
            "przetargach ich nie pokazujemy; treść jest w oficjalnym ogłoszeniu.",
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
        layout.notes(
            "Odrzucone przez filtr: wiersze, których nie zapisaliśmy, bo brakowało w nich ważnego "
            "pola, na przykład nazwy, albo nie przepuścił ich filtr danych osób; kilka to nic "
            "złego, ale może ich brakować w liczbach.",
        ),
        contractors and _links(reader),
        _heading("slowniczek"),
        layout.notes(*(join(tag("strong", term), f": {words}") for term, words in _GLOSSARY)),
        _heading("sumy"),
        tag(
            "p",
            "Kwota przy zamówieniu pochodzi z ogłoszenia. Podajemy ją w walucie ogłoszenia, bez "
            "przeliczania.",
        ),
        _amounts(),
        contractors
        and tag(
            "p",
            "Sumy są tylko na stronach spółek i w porównaniu z UZP: ",
            layout.rules_link(),
            ".",
        ),
        _heading("laczenie"),
        tag(
            "p",
            "Wiele ogłoszeń, głównie w TED, nie podaje numeru NIP zamawiającego. Zamówienie bez "
            "NIP dopisujemy do zamawiającego z tym samym numerem REGON, a jeśli to się nie uda, "
            "z tą samą nazwą i miejscowością. Robimy to tylko wtedy, gdy ogłoszenia, które podają "
            "NIP przy tym numerze REGON albo przy tej nazwie i miejscowości, podają zawsze ten "
            "sam. Wielkość liter i zapis formy prawnej, na przykład „sp. z o.o.”, nie mają "
            "znaczenia. Pojedyncze zamówienie może przez to trafić do niewłaściwego zamawiającego.",
        ),
        layout.notes(
            "Osobno zostają wpisy bez miejscowości, wpisy, których nazwa i miejscowość pasują do "
            "kilku numerów NIP albo kilku województw, oraz wpisy z innym numerem REGON. Dlatego "
            "jeden urząd nadal może mieć kilka wpisów.",
        ),
        _heading(tenders.ANCHOR),
        _open_tenders(),
        _heading("porownanie"),
        tag(
            "p",
            "Na stronie zamawiającego pokazujemy, jak kończyły się jego krajowe przetargi (BZP), "
            f"bez TED, z {text.OUTCOME_MONTHS} miesięcy do najnowszego wyniku w danych. "
            f"{outcomes.SIMILAR_NOTE} "
            f"Porównanie pokazujemy od {text.OUTCOME_MIN_PROCEDURES} przetargów zamawiającego, "
            "osobno dla każdej miary. ",
            outcomes.left_out(reader),
        ),
        tag(
            "p",
            f"{outcomes.AVERAGE_NOTE} {outcomes.PAST_NOTE} Różnica nie świadczy o błędzie "
            "zamawiającego.",
        ),
        _heading("powtorki"),
        tag(
            "p",
            "Powtórka to nowe ogłoszenie BZP tego samego zamawiającego (po NIP) z tym samym kodem "
            f"branży (CPV), od {text.RETURN_DAYS_BEFORE} dni przed wynikiem do {text.RETURN_DAYS} "
            "dni po nim. Nie dowodzi to, że chodzi o ten sam zakup, dlatego obok pokazujemy, jak "
            "często takie ogłoszenie pojawia się po zwykłym rozstrzygnięciu. Odsetki i liczby "
            f"powtórek obejmują przetargi z ostatnich {text.OUTCOME_MONTHS} miesięcy danych, "
            "w których wszystkie części skończyły się tak samo i po których wyniku dane sięgają co "
            f"najmniej {text.RETURN_DAYS} dni.",
        ),
        tag(
            "p",
            "Stały zakup to grupa zakupów o tych samych 5 pierwszych cyfrach kodu branży (CPV), "
            "ogłaszana przez zamawiającego w każdym z trzech kolejnych lat, łącznie najwyżej "
            f"{text.STEADY_MAX_NOTICES} razy, z pierwszymi ogłoszeniami roku odległymi o najwyżej "
            f"{text.STEADY_DAYS_APART} dni. Przewidywany dzień to środkowy z trzech, z zapasem "
            f"{text.FORECAST_DAYS} dni w obie strony. To dzień pierwszego w roku ogłoszenia dla "
            "całej grupy zakupów, a nie termin konkretnej umowy ani zapowiedź urzędu. Dopóki dane "
            "nie obejmują całego roku, wynik sprawdzianu za ten rok może jeszcze wzrosnąć.",
        ),
        tag(
            "p",
            "Te progi wybraliśmy, patrząc na te same dane, na których mierzymy wyniki, więc "
            "podane odsetki mogą być trochę za dobre. Nie znajdziemy powtórki pod innym kodem "
            "ani zakupu ogłaszanego raz pod koniec grudnia, a raz na początku stycznia.",
        ),
        tag("h2", "Znane braki i skrzywienia"),
        layout.notes(
            f"{text.SEAT_NOTE} Na stronie zamawiającego pokazujemy wartość, którą podaje co "
            "najmniej 90% jego zamówień z siedzibą, a gdy takiej nie ma, żadnej.",
            *gaps,
        ),
        tag("h2", "Zgłoś błąd"),
        tag(
            "p",
            f"Jeśli błąd jest w ogłoszeniu{' lub rejestrze' if contractors else ''}, poprawić może "
            "go tylko wydawca źródła. ",
            _report(contact_url),
        ),
        _heading("prywatnosc"),
        _privacy() if contractors else _buyer_privacy(),
        tag(
            "p",
            "Bez logowania, ciasteczek, śledzenia i skryptów. Aplikacja nie zapisuje adresów "
            "IP ani wyszukiwanych haseł, ale serwery pośredniczące mogą je zachować w swoich "
            "dziennikach technicznych.",
        ),
        tag("h2", "Atrybucja"),
        tag("blockquote", "Źródła: ", contractors and _REGISTERS, _ATTRIBUTION),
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
