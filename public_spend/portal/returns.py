"""Failed BZP procedures that were, or may still be, announced again."""

from __future__ import annotations

from datetime import date
from urllib.parse import quote

from public_spend.portal import layout, records, text
from public_spend.portal.cpv import cpv_name
from public_spend.portal.data import Reader
from public_spend.portal.html import Html, tag

_MEASURED = "nowe ogłoszenie tego samego zamawiającego z tym samym kodem CPV"
_RATES = (
    (
        "over_budget",
        "Po przekroczeniu budżetu",
        f"wraca w {text.RETURN_DAYS} dni w całej Polsce: {_MEASURED}",
    ),
    (
        "no_offers",
        "Po braku ofert",
        f"wraca w {text.RETURN_DAYS} dni w całej Polsce: {_MEASURED}",
    ),
    (
        "awarded",
        "Dla porównania",
        f"tak często po zwykłym rozstrzygnięciu pojawia się w {text.RETURN_DAYS} dni {_MEASURED}",
    ),
)
_REASONS = {
    "no_offers": "nikt nie złożył oferty",
    "over_budget": "oferty przekroczyły budżet",
}


def _own_count(failed: int, returned: int) -> str:
    """The count of one buyer in words that agree with the numbers."""
    if failed == 1:
        # Not "there was one": newer ones, not counted yet, may stand in the list below.
        return f"Tutaj można ocenić jedno takie postępowanie: {'' if returned else 'nie '}wróciło"
    whole = f"z {text.number(failed)} takich postępowań"
    if not returned:
        return f"Tutaj nie wróciło żadne {whole}"
    few = returned % 10 in (2, 3, 4) and returned % 100 not in (12, 13, 14)
    return f"Tutaj {'wróciły' if few else 'wróciło'} {text.number(returned)} {whole}"


def _said(row: dict | None) -> Html:
    if row and row["failed_procedures"]:
        own = [
            tag("strong", _own_count(row["failed_procedures"], row["returned_90"])),
            f" w ciągu {text.RETURN_DAYS} dni.",
        ]
    else:
        own = [
            "W danych nie ma takiego postępowania tego zamawiającego, po którym widać pełne "
            f"{text.RETURN_DAYS} dni, więc nie da się ocenić, czy tu wracają."
        ]
    return tag(
        "p",
        "Gdy przetarg upada z braku ofert lub pieniędzy, urząd często ogłasza go jeszcze raz. ",
        own,
        class_="said",
    )


def _rates(reader: Reader) -> Html:
    found = {row["reason"]: row for row in reader.rows("select * from return_rate")}

    def share(reason: str) -> str:
        row = found.get(reason)
        if row is None or not row["procedures"]:
            return "brak danych"
        return f"{text.number(100 * row['returned_90'] / row['procedures'])}%"

    return tag(
        "div",
        [
            tag(
                "div",
                tag("h3", heading),
                tag("p", share(reason), class_="figure"),
                tag("p", detail, class_="detail"),
                class_="total bzp",
            )
            for reason, heading, detail in _RATES
        ],
        class_="totals",
    )


def _record(row: dict) -> Html:
    code, number = row["cpv"], row["notice_number"]
    if code:
        heading, status = cpv_name(code) or "Kod CPV spoza słownika", None
    else:
        heading = "Przedmiot nieznany"
        status = "bez kodu CPV nie da się sprawdzić, czy już wrócił"
    return layout.record(
        "bzp",
        heading,
        f"Może wrócić do {text.day(row['return_until'])}",
        status,
        f"Unieważniono {text.day(row['cancelled_on'])}",
        _REASONS[row["reason"]],
        f"CPV {code}" if code else "bez kodu CPV",
        tag("a", f"Ogłoszenie BZP {number}", href=text.notice_url("bzp", number), rel="noreferrer"),
    )


def _open(reader: Reader, buyer_id: str, parameters: dict, today: date) -> list[object]:
    waiting = "from open_return where buyer_id = ? and return_until >= ?"
    count = reader.one(f"select count(*) as n {waiting}", buyer_id, today)["n"]
    if not count:
        return [tag("p", "Nic teraz nie czeka na powtórkę.")]
    current, limit, offset = layout.page_slice(parameters["p"], count)
    rows = reader.rows(
        f"select * {waiting} order by cancelled_on desc, notice_number limit ? offset ?",
        buyer_id,
        today,
        limit,
        offset,
    )
    path = f"/zamawiajacy/{quote(buyer_id, safe=':')}"
    return [
        records.listing([_record(row) for row in rows]),
        layout.pages(path, parameters, "p", current, count),
    ]


def section(reader: Reader, buyer_id: str, parameters: dict, today: date) -> Html:
    """The section "Co może wrócić" of the buyer page."""
    own = reader.one("select * from buyer_return where buyer_id = ?", buyer_id)
    status = reader.one("select last_date from source_status where source = 'bzp'")
    return tag(
        "section",
        tag("h2", "Co może wrócić"),
        _said(own),
        _rates(reader),
        tag(
            "h3",
            f"Unieważnione w ostatnich {text.RETURN_DAYS} dniach, jeszcze bez powtórki",
            id="p",
            class_="list",
        ),
        _open(reader, buyer_id, parameters, today),
        layout.notes(
            *filter(
                None,
                [
                    status
                    and status["last_date"]
                    and f"Dane BZP sięgają {text.day(status['last_date'])}; nowsze ogłoszenie "
                    "mogło się już ukazać.",
                    "Ten sam zamawiający i kod CPV nie dowodzą, że to ten sam zakup.",
                    f"Odsetki i liczby obejmują postępowania z ostatnich {text.OUTCOME_MONTHS} "
                    "miesięcy danych, w których wszystkie części skończyły się tak samo i po "
                    f"których wyniku dane sięgają co najmniej {text.RETURN_DAYS} dni.",
                ],
            )
        ),
    )
