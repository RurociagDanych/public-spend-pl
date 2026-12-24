"""Lists of awards and grants, with a link to each official notice."""

from __future__ import annotations

from public_spend.portal import layout, text
from public_spend.portal.html import Html, tag

PROBABLE_STATUS = "powiązanie po nazwie, poza sumą"


def award(row: dict, heading: object, *, company: bool, probable: bool = False) -> Html:
    """One award row; ``company`` words the status for a company total."""
    url = text.notice_url(row["source"], row["notice_number"])
    status = text.VALUE_STATUS[row["value_status"]]
    if probable:
        status = PROBABLE_STATUS
    elif company and row["joint_bid"] and row["value_status"] in ("counted", "joint_partner"):
        status = "oferta wspólna, poza sumą spółki"
    elif company and row["value_status"] == "counted" and row["summable_company_value"] is None:
        status = "kwota wspólna dla kilku wykonawców, poza sumą spółki"
    label = f"Ogłoszenie {row['source'].upper()} {row['notice_number']}"
    return layout.record(
        row["source"],
        heading,
        text.money(row["value"], row["currency"]),
        status,
        f"Opublikowano {text.day(row['published_on'])}",
        row["lot_number"] is not None and f"część {row['lot_number']}",
        row["cpv"] and f"CPV {row['cpv']}",
        row["joint_bid"] and "oferta wspólna",
        tag("a", label, href=url, rel="noreferrer") if url else "Ogłoszenie bez numeru",
    )


def grant(row: dict, *, probable: bool = False) -> Html:
    """One EU Funds project, identified by its contract number."""
    status = PROBABLE_STATUS if probable else text.VALUE_STATUS[row["value_status"]]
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
