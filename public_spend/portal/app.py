"""The WSGI application: routes, designed error states and security headers."""

from __future__ import annotations

import re
import sys
import traceback
from collections.abc import Callable, Iterable
from datetime import date, datetime
from pathlib import Path
from urllib.parse import parse_qs
from zoneinfo import ZoneInfo

from public_spend.portal import layout
from public_spend.portal.data import Database, Reader, Unavailable
from public_spend.portal.html import Html, join, tag
from public_spend.portal.method import method
from public_spend.portal.newest import PATH as NEWEST
from public_spend.portal.newest import newest
from public_spend.portal.overview import overview
from public_spend.portal.profiles import buyer, company
from public_spend.portal.quality import quality
from public_spend.portal.search import MAX_PAGE, search, search_buyers
from public_spend.portal.style import CSS
from public_spend.portal.unconfirmed import PATH as UNCONFIRMED
from public_spend.portal.unconfirmed import unconfirmed
from public_spend.privacy import MASKED

MAX_QUERY_STRING = 1000
_LIST_PAGES = 100_000
_COMPANY = re.compile(r"/firmy/(\d{10})")
_BUYER = re.compile(r"/zamawiajacy/((?:nip|regon|name):[0-9a-f]{1,32})")
SECURITY_HEADERS = [
    (
        "Content-Security-Policy",
        "default-src 'none'; style-src 'self'; img-src data:; form-action 'self'; "
        "base-uri 'none'; frame-ancestors 'none'",
    ),
    ("X-Content-Type-Options", "nosniff"),
    ("X-Frame-Options", "DENY"),
    ("Referrer-Policy", "no-referrer"),
    ("Permissions-Policy", "camera=(), microphone=(), geolocation=()"),
    ("Cross-Origin-Opener-Policy", "same-origin"),
]
_STATUS = {
    200: "200 OK",
    308: "308 Permanent Redirect",
    400: "400 Bad Request",
    404: "404 Not Found",
    405: "405 Method Not Allowed",
    500: "500 Internal Server Error",
    503: "503 Service Unavailable",
}
_HTML = "text/html; charset=utf-8"


def _page_number(parameters: dict[str, list[str]], name: str, last: int) -> int:
    value = parameters.get(name, ["1"])[0]
    return min(max(int(value), 1), last) if re.fullmatch(r"\d{1,7}", value) else 1


def _sources(reader: Reader, column: str, value: str) -> set[str]:
    query = f"select distinct source from award where {column} = ?"
    return {row["source"] for row in reader.rows(query, value)}


def _name(reader: Reader, table: str, key: str, value: str) -> str | None:
    """The name of a company or buyer for the title; None when there is none or it is masked."""
    row = reader.one(f"select name from {table} where {key} = ? and name <> ?", value, MASKED)
    return row and row["name"]


def _warsaw_now() -> datetime:
    # Deadlines are in Warsaw time, and the server can run in another zone.
    return datetime.now(ZoneInfo("Europe/Warsaw"))


class _Moved(Exception):
    """The page has another address now, given as the only argument."""


def _joined_buyer(reader: Reader, buyer_id: str) -> str | None:
    """The one buyer that holds the REGON of an old ``regon:`` id, else None."""
    kind, _, regon = buyer_id.partition(":")
    if kind != "regon":
        return None
    # A buyer shows one REGON, which can be that of the institution or of one of its local units.
    rows = reader.rows(
        "select buyer_id, regon from buyer where left(regon, 9) = left(?, 9) and name <> ?",
        regon,
        MASKED,
    )
    found = [row for row in rows if row["regon"] == regon] or rows
    return found[0]["buyer_id"] if len(found) == 1 else None


class Portal:
    """The application over one published file."""

    def __init__(
        self,
        database: Path,
        contact_url: str | None = None,
        today: Callable[[], date] = date.today,
        *,
        contractors: bool = False,
        now: Callable[[], datetime] = _warsaw_now,
    ) -> None:
        self.database = Database(database)
        self.contact_url = contact_url
        self.today = today
        self.now = now
        self.contractors = contractors

    def __call__(self, environ: dict, start_response: Callable) -> Iterable[bytes]:
        """Answer one request. Nothing about the visitor or the query is logged."""
        location = None
        try:
            status, kind, text = self._answer(environ)
        except _Moved as moved:
            location = moved.args[0]
            status, kind, text = 308, _HTML, ""
        except Unavailable:
            status, kind, text = self._error(
                503,
                "Dane chwilowo niedostępne",
                "Nie możemy teraz odczytać bazy. Spróbuj ponownie za kilka minut.",
            )
        except Exception as error:
            # The message can quote a search term, so only the type and the place are written.
            frame = traceback.extract_tb(error.__traceback__)[-1]
            print(
                f"portal: {type(error).__name__} at {Path(frame.filename).name}:{frame.lineno}",
                file=sys.stderr,
            )
            status, kind, text = self._error(
                500, "Coś poszło nie tak", "Nie udało się przygotować tej strony."
            )
        body = text.encode()
        cache = "public, max-age=3600" if kind != _HTML else "no-cache"
        headers = [
            ("Content-Type", kind),
            ("Content-Length", str(len(body))),
            ("Cache-Control", cache),
            *SECURITY_HEADERS,
        ]
        if status == 405:
            headers.append(("Allow", "GET, HEAD"))
        if location:
            headers.append(("Location", location))
        start_response(_STATUS[status], headers)
        return [] if environ["REQUEST_METHOD"] == "HEAD" else [body]

    def _answer(self, environ: dict) -> tuple[int, str, str]:
        if environ["REQUEST_METHOD"] not in ("GET", "HEAD"):
            return self._error(405, "Tylko odczyt", "Ten serwis przyjmuje wyłącznie odczyty.")
        # PEP 3333 hands the path over as latin-1.
        path = environ.get("PATH_INFO", "/").encode("latin-1").decode("utf-8", "replace")
        if path == "/style.css":
            return 200, "text/css; charset=utf-8", CSS
        query = environ.get("QUERY_STRING", "")
        if len(query) > MAX_QUERY_STRING:
            return self._error(400, "Zbyt długie zapytanie", "Skróć wyszukiwane hasło.")
        parameters = parse_qs(query)
        company_id, buyer_id = _COMPANY.fullmatch(path), _BUYER.fullmatch(path)
        fixed = ("/", NEWEST, UNCONFIRMED, "/firmy", "/zamawiajacy", "/dane", "/jakosc")
        if not (path in fixed or company_id or buyer_id):
            return self._not_found()
        if not self.contractors and (path == "/firmy" or company_id):
            return self._not_found()
        lists = {name: _page_number(parameters, name, _LIST_PAGES) for name in ("u", "d", "p")}
        with self.database.read() as reader:
            status = reader.rows("select source, last_date from source_status")
            body: Html | None
            # The sources whose age matters here; the data page lists every date itself.
            shown: set[str] = set()
            if path == "/":
                shown = {"ted", "bzp"} | ({"eu_funds"} if self.contractors else set())
                title, section = "Przegląd", "/"
                description = (
                    "Jak polskie urzędy prowadzą przetargi: najnowsze zamówienia, wyniki "
                    "przetargów i wyszukiwarka zamawiających, na podstawie ogłoszeń z BZP i TED."
                )
                body = overview(reader, self.today(), self.contractors)
            elif path == NEWEST:
                title, section, shown = "Najnowsze", NEWEST, {"ted", "bzp"}
                description = (
                    "Otwarte przetargi, ostatnio udzielone zamówienia i nieudane przetargi, które "
                    "mogą wrócić, z całej Polski. Do wyboru branża i województwo."
                )
                current = _page_number(parameters, "s", _LIST_PAGES)
                body = newest(reader, parameters, current, self.today(), self.now())
            elif path == UNCONFIRMED:
                title, section, shown = "Kwoty do weryfikacji", "", {"ted", "bzp"}
                description = (
                    "Kwoty zamówień, które czekają na weryfikację, bo pasują do znanych błędów w "
                    "ogłoszeniach, i wyjaśnienie, skąd ta wątpliwość."
                )
                body = unconfirmed(reader, _page_number(parameters, "s", _LIST_PAGES))
            elif path in ("/firmy", "/zamawiajacy"):
                if path == "/firmy":
                    title, shown, find = "Spółki", {"krs"}, search
                    description = (
                        "Znajdź spółkę z KRS po nazwie lub numerze i zobacz jej zamówienia "
                        "publiczne i projekty unijne."
                    )
                else:
                    title, shown, find = "Zamawiający", {"ted", "bzp"}, search_buyers
                    description = (
                        "Znajdź urząd, szkołę lub szpital po nazwie, miejscowości albo numerze i "
                        "zobacz, co kupują i jak kończą się ich przetargi."
                    )
                section = path
                body = find(
                    reader,
                    parameters.get("q", [""])[0],
                    _page_number(parameters, "s", MAX_PAGE),
                )
            elif path == "/dane":
                title, section = "Dane i metoda", "/dane"
                description = (
                    "Skąd pochodzą dane, jak je przetwarzamy i łączymy, czego w nich brakuje i "
                    "gdzie zgłosić błąd."
                )
                body = method(reader, self.contact_url, self.contractors)
            elif path == "/jakosc":
                title, section = "Jakość danych", "/jakosc"
                description = (
                    "Jak nasze sumy mają się do sprawozdań Urzędu Zamówień Publicznych i czego "
                    "brakuje w danych."
                )
                body = quality(reader, self.contractors)
            elif company_id:
                title, section = _name(reader, "company", "krs", company_id[1]) or "Spółka", ""
                description = "Zamówienia publiczne i projekty unijne jednej spółki z rejestru KRS."
                body = company(reader, company_id[1], lists)
                shown = {"krs"} | _sources(reader, "winner_krs", company_id[1])
            else:
                title = _name(reader, "buyer", "buyer_id", buyer_id[1]) or "Zamawiający"
                section = "/zamawiajacy"
                description = (
                    f"{title}: przetargi i zamówienia tego zamawiającego według ogłoszeń z BZP "
                    "i TED."
                )
                body = buyer(
                    reader, buyer_id[1], lists, self.today(), self.now(), self.contractors
                )
                if body is None and (joined := _joined_buyer(reader, buyer_id[1])):
                    raise _Moved(f"/zamawiajacy/{joined}")
                # How procedures end is always about BZP, also when there is nothing to show.
                shown = {"bzp"} | _sources(reader, "buyer_id", buyer_id[1])
        if body is None:
            return self._not_found()
        stale = layout.stale_sources(status, self.today(), shown)
        document = layout.page(
            title,
            section,
            body,
            contractors=self.contractors,
            stale=stale,
            description=description,
        )
        return 200, _HTML, document

    def _error(
        self, status: int, heading: str, explanation: str, search_form: Html | None = None
    ) -> tuple[int, str, str]:
        body = join(
            tag("h1", heading),
            layout.empty(explanation),
            search_form,
            tag("p", tag("a", "Wróć na stronę główną", href="/")),
        )
        return status, _HTML, layout.page(heading, "", body, contractors=self.contractors)

    def _not_found(self) -> tuple[int, str, str]:
        missing = "tej spółki lub zamawiającego" if self.contractors else "tego zamawiającego"
        return self._error(
            404,
            "Nie ma takiej strony",
            f"Adres jest błędny albo {missing} nie ma w bieżącym wydaniu danych.",
            layout.buyer_search_form(),
        )
