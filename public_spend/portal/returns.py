"""Failed BZP procedures that were, or may still be, announced again."""

from __future__ import annotations

from datetime import date
from urllib.parse import quote

from public_spend.portal import layout, records, text
from public_spend.portal.cpv import cpv_name
from public_spend.portal.data import Reader
from public_spend.portal.html import Html, join, tag
from public_spend.privacy import MASKED

ANCHOR = "powroty"
_MEASURED = "nowe ogłoszenie tego samego zamawiającego z tym samym kodem CPV"
_RATES = (
    ("over_budget", "Po przekroczeniu budżetu"),
    ("no_offers", "Po braku ofert"),
    ("awarded", "Dla porównania: po zwykłym rozstrzygnięciu"),
)
REASONS = {
    "no_offers": "nikt nie złożył oferty",
    "over_budget": "oferty przekroczyły budżet",
}
NO_CODE = "bez kodu CPV nie da się sprawdzić, czy już wrócił"


def waiting(reader: Reader, today: date, buyer_id: str | None = None) -> list[dict]:
    """Failed procedures that may still come back, of one buyer or of all, newest first.

    ``awarded_since`` is the day of the first later award of the same buyer under the same code.
    Rows that have one stand last: their purchase may already have been made.
    """
    return reader.rows(
        "with waiting as materialized ("
        "select o.*, b.name as buyer_name, b.locality as buyer_locality from open_return as o "
        "join buyer as b on b.buyer_id = o.buyer_id where o.return_until >= ? and b.name <> ?"
        f"{'' if buyer_id is None else ' and o.buyer_id = ?'}), "
        "later as ("
        "select w.notice_number, min(a.published_on) as awarded_since "
        "from waiting as w join award as a on a.buyer_id = w.buyer_id "
        "and left(a.cpv, 8) = left(w.cpv, 8) and a.published_on > w.cancelled_on "
        "group by w.notice_number) "
        "select w.*, l.awarded_since from waiting as w "
        "left join later as l on l.notice_number = w.notice_number "
        "order by l.awarded_since is not null, w.cancelled_on desc, w.notice_number",
        today,
        MASKED,
        *([] if buyer_id is None else [buyer_id]),
    )


def awarded_since(row: dict) -> str | None:
    """What a later award under the same code may mean, without saying that it is the same."""
    if row["awarded_since"] is None:
        return None
    return (
        "ten urząd udzielił już potem zamówienia pod tym samym kodem "
        f"({text.day(row['awarded_since'])}), więc ten zakup mógł się już odbyć"
    )


def _own_count(failed: int, returned: int) -> Html:
    """The count of one buyer; never a percentage, as most buyers have only a few procedures."""
    came = text.plural(returned, "wróciło", "wróciły", "wróciło")
    count = f"{text.number(returned)} z {text.number(failed)}"
    return tag(
        "div",
        tag("h3", "U tego zamawiającego"),
        tag("p", f"{count} {came} w {text.RETURN_DAYS} dni", class_="figure"),
        tag(
            "p",
            # Not "there were": newer ones, not counted yet, may stand in the list below.
            "Postępowania unieważnione z braku ofert lub po przekroczeniu budżetu, które można już "
            f"ocenić. Wróciło znaczy: jest {_MEASURED}.",
            class_="detail",
        ),
        class_="total bzp",
    )


def _said(row: dict | None) -> Html:
    known = row is not None and row["failed_procedures"] > 0
    return join(
        tag(
            "p",
            "Gdy przetarg upada z braku ofert lub pieniędzy, urząd często ogłasza go jeszcze raz.",
            not known
            and " W danych nie ma takiego postępowania tego zamawiającego, po którym widać pełne "
            f"{text.RETURN_DAYS} dni, więc nie da się ocenić, czy tu wracają.",
            class_="said",
        ),
        known and _own_count(row["failed_procedures"], row["returned_90"]),
    )


def _rates(reader: Reader) -> Html:
    found = {row["reason"]: row for row in reader.rows("select * from return_rate")}

    def share(reason: str) -> str:
        row = found.get(reason)
        if row is None or not row["procedures"]:
            return "brak danych"
        return f"{text.number(100 * row['returned_90'] / row['procedures'])}%"

    return join(
        tag("h3", "W całej Polsce", class_="list"),
        tag("p", f"Jak często w {text.RETURN_DAYS} dni pojawia się {_MEASURED}.", class_="detail"),
        tag(
            "dl",
            [tag("div", tag("dt", label), tag("dd", share(reason))) for reason, label in _RATES],
            class_="register",
        ),
    )


def _record(row: dict) -> Html:
    code = row["cpv"]
    if code:
        heading, status = cpv_name(code) or "Kod CPV spoza słownika", None
    else:
        heading = "Przedmiot nieznany"
        status = NO_CODE
    return layout.record(
        "bzp",
        heading,
        f"Może wrócić do {text.day(row['return_until'])}",
        status,
        f"Unieważniono {text.day(row['cancelled_on'])}",
        REASONS[row["reason"]],
        f"CPV {code}" if code else "bez kodu CPV",
        records.notice_link("bzp", row["notice_number"]),
        awarded_since(row),
    )


def _open(reader: Reader, buyer_id: str, parameters: dict, today: date) -> list[object]:
    rows = waiting(reader, today, buyer_id)
    if not rows:
        return [tag("p", "Nic teraz nie czeka na powtórkę.")]
    current, limit, offset = layout.page_slice(parameters["p"], len(rows))
    path = f"/zamawiajacy/{quote(buyer_id, safe=':')}"
    return [
        records.listing([_record(row) for row in rows[offset : offset + limit]]),
        layout.pages(path, parameters, "p", current, len(rows)),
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
        id=ANCHOR,
    )
