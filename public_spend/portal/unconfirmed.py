"""The page of the amounts that wait for a confirmation; it never reads a contractor."""

from __future__ import annotations

from decimal import Decimal
from urllib.parse import quote

from public_spend.portal import layout, records, text
from public_spend.portal.cpv import cpv_name
from public_spend.portal.data import Reader
from public_spend.portal.html import Html, join, tag
from public_spend.privacy import MASKED

PATH = "/weryfikacja"
HEADING = "Kwoty, które czekają na weryfikację"
_ORDER = "order by value desc, award_id"


def link(amount: Decimal | None, currency: str = "PLN") -> Html | None:
    """What a sum lacks, linked to the list; None when no amount waits."""
    if amount is None:
        return None
    words = f"Poza sumą: {text.short_money(amount, currency)} czeka na weryfikację"
    return tag("a", words, href=PATH)


def _buyer(row: dict) -> object:
    if row["buyer_name"] == MASKED:
        return "zamawiający, którego nazwy nie pokazujemy"
    return tag("a", row["buyer_name"], href=f"/zamawiajacy/{quote(row['buyer_id'], safe=':')}")


def _list(reader: Reader, current: int) -> Html:
    count = reader.one("select count(*) as n from award where value_status = 'unconfirmed'")["n"]
    if not count:
        return layout.empty(
            "Żadna kwota nie czeka teraz na weryfikację.",
            "W tym wydaniu danych nie ma zamówień, których dotyczą zasady opisane niżej.",
        )
    current, limit, offset = layout.page_slice(current, count)
    rows = reader.rows(
        "select a.*, b.name as buyer_name from ("
        "select award_id, source, notice_number, lot_number, cpv, published_on, buyer_id, "
        "joint_bid, value, currency, value_repaired, currency_assumed, value_status "
        f"from award where value_status = 'unconfirmed' {_ORDER} limit ? offset ?"
        f") as a join buyer as b using (buyer_id) {_ORDER}",
        limit,
        offset,
    )
    noun = text.plural(count, "zamówienie", "zamówienia", "zamówień")
    items = [
        records.award(
            row,
            cpv_name(row["cpv"]) or "Przedmiot nieznany",
            company=False,
            buyer=_buyer(row),
        )
        for row in rows
    ]
    return tag(
        "section",
        tag("h2", f"{text.number(count)} {noun}", id="s"),
        records.listing(items),
        layout.pages(PATH, {}, "s", current, count),
    )


def unconfirmed(reader: Reader, current: int) -> Html:
    """The body of ``/weryfikacja``."""
    return join(
        tag("h1", HEADING),
        tag(
            "p",
            "Te kwoty mogą być zawyżone, bo pasują do znanych błędów w ogłoszeniach z tych samych "
            "okresów, a samo ogłoszenie zwykle tego nie rozstrzyga. Dlatego pokazujemy je tutaj "
            "i nie dodajemy do sum.",
            class_="lead",
        ),
        tag("p", text.UNCONFIRMED_CAVEAT),
        _list(reader, current),
        layout.notes(
            *text.UNCONFIRMED_NOTES,
            "Od największej kwoty; walut nie przeliczamy.",
            layout.method_link("sumy"),
        ),
    )
