"""Lists of awards and grants, with a link to each official notice."""

from __future__ import annotations

from public_spend.portal import layout, text
from public_spend.portal.cpv import cpv_name
from public_spend.portal.html import Html, tag

# The page of the amounts that wait for a confirmation.
UNCONFIRMED = "/weryfikacja"
PROBABLE_STATUS = "powiązanie po nazwie, poza sumą"


def notice_link(source: str, notice_number: str | None) -> object:
    """The link to the official notice, or words when it has no number."""
    url = text.notice_url(source, notice_number)
    if url is None:
        return "Ogłoszenie bez numeru"
    return tag("a", f"Ogłoszenie {source.upper()} {notice_number}", href=url, rel="noreferrer")


def subject(code: str | None) -> str:
    """What is bought, by its CPV code."""
    if not code:
        return "Przedmiot nieznany"
    return cpv_name(code) or text.UNKNOWN_CODE


def _beside_a_sum(key: str) -> str:
    """The words of a status on a company page, where they also say what the sum lacks."""
    words = text.VALUE_STATUS[key]
    return words if key in ("counted", "joint_partner", "no_value") else f"{words}, poza sumą"


def award(
    row: dict,
    heading: object,
    *,
    company: bool,
    probable: bool = False,
    buyer: object = None,
) -> Html:
    """One award row, with a status when its amount needs a word of caution.

    ``company`` words the status for a company total. ``buyer`` is for the page of the amounts that
    wait, where a status does not link to the page itself.
    """
    key = text.value_status(row)
    words = _beside_a_sum(key) if company else text.VALUE_STATUS[key]
    status = None if key == "counted" else words
    if key == "unconfirmed" and buyer is None:
        status = tag("a", status, href=UNCONFIRMED)
    if probable:
        status = PROBABLE_STATUS
    elif company and row["joint_bid"] and row["value_status"] in ("counted", "joint_partner"):
        status = "oferta wspólna, poza sumą spółki"
    elif company and row["value_status"] == "counted" and row["summable_company_value"] is None:
        status = "kwota wspólna dla kilku wykonawców, poza sumą spółki"
    return layout.record(
        row["source"],
        heading,
        text.money(row["value"], row["currency"]),
        status,
        buyer,
        f"Opublikowano {text.day(row['published_on'])}",
        row["lot_number"] is not None and f"część {row['lot_number']}",
        row["cpv"] and f"{text.CODE} {row['cpv']}",
        row["joint_bid"] and "oferta wspólna",
        row["value_repaired"] and text.VALUE_REPAIRED,
        row["currency_assumed"] and text.CURRENCY_ASSUMED,
        notice_link(row["source"], row["notice_number"]),
    )


def grant(row: dict, *, probable: bool = False) -> Html:
    """One EU Funds project, identified by its contract number."""
    status = PROBABLE_STATUS if probable else _beside_a_sum(text.value_status(row))
    return layout.record(
        "eu_funds",
        row["programme"] or "Program nieznany",
        text.money(row["value"], row["currency"]),
        status,
        probable and f"Nazwa na liście: {row['beneficiary_name']}",
        f"Umowa {row['contract_number']}",
        f"od {text.day(row['started_on'])} do {text.day(row['ended_on'])}",
        row["fund"],
        f"w tym UE: {text.money(row['eu_amount'], row['currency'])}",
    )


def listing(items: list[Html]) -> Html:
    """The frame of a record list."""
    return tag("ul", items, class_="records")
