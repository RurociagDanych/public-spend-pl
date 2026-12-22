"""Turn a project list, CSV or XLSX, into one mapping per row for the privacy filter.

The two published lists differ in their columns, so a column is found by how its title starts.
Columns that are not named here, such as the project title, are never read.
"""

from __future__ import annotations

import csv
import io
import itertools
import re
from collections.abc import Iterator
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from public_spend.eu_funds.xlsx import read_rows

_COLUMNS: dict[str, tuple[str, ...]] = {
    "name": ("nazwa beneficjenta",),
    "contract_number": ("numer umowy",),
    "programme": ("program",),
    "fund": ("fundusz",),
    "value": ("wartość projektu",),
    "eu_amount": ("wartość unijnego dofinansowania", "dofinansowanie z ue"),
    "started_on": ("data rozpoczęcia",),
    "ended_on": ("data zakończenia",),
    "location": ("miejsce realizacji",),
}
_HEADER_ROWS = 10
# Programmes of European Territorial Cooperation, whose 2014-2020 amounts are in euro.
_EURO_PROGRAMMES = ("interreg", "south baltic", "eni cross-border")
_EXCEL_EPOCH = date(1899, 12, 30)
_VOIVODESHIP = re.compile(r"WOJ\.:\s*([^,;|]+)")


class ListError(Exception):
    """The source gave no usable list. The message never quotes it."""


def parse_list(body: bytes, file_format: str) -> Iterator[dict[str, object] | None]:
    """Yield one mapping per data row, or None for a row that names no beneficiary.

    Raises ``ListError`` when the header lacks an expected column or currency, or no row follows.
    """
    rows = read_rows(body) if file_format == "xlsx" else _csv_rows(body)
    header: list[str] = []
    for cells in itertools.islice(rows, _HEADER_ROWS):
        header = [" ".join(cell.split()).lower() for cell in cells]
        if any(title.startswith(_COLUMNS["name"]) for title in header):
            break
    columns = {
        field: next((i for i, title in enumerate(header) if title.startswith(starts)), None)
        for field, starts in _COLUMNS.items()
    }
    if None in columns.values():
        raise ListError("the list lacks an expected column")
    unit = header[columns["value"]]
    if "w zł" not in unit and "(pln" not in unit:
        raise ListError("the list names no currency")
    euro = "ewt w euro" in unit
    empty = True
    for cells in rows:
        if not any(cell.strip() for cell in cells):
            continue
        empty = False
        row = {f: cells[i].strip() if i < len(cells) else "" for f, i in columns.items()}
        yield _row(row, euro) if row["name"] else None
    if empty:
        raise ListError("the list has no rows")


def _row(row: dict[str, str], euro: bool) -> dict[str, object]:
    programme = row["programme"].lower()
    in_euro = euro and any(part in programme for part in _EURO_PROGRAMMES)
    return {
        "beneficiary": {"name": row["name"]},
        "contract_number": row["contract_number"],
        "programme": row["programme"],
        "fund": row["fund"],
        "value": _amount(row["value"]),
        "eu_amount": _amount(row["eu_amount"]),
        "currency": "EUR" if in_euro else "PLN",
        "started_on": _date(row["started_on"]),
        "ended_on": _date(row["ended_on"]),
        "voivodeships": list(
            dict.fromkeys(name.strip() for name in _VOIVODESHIP.findall(row["location"]))
        ),
    }


def _csv_rows(body: bytes) -> Iterator[list[str]]:
    try:
        text = body.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = body.decode("cp1250")
    # A title row has no delimiter, so the first lines are read together.
    head = text[:10_000]
    delimiter = max((";", ",", "\t"), key=head.count)
    return csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)


def _amount(text: str) -> Decimal | None:
    text = "".join(text.split()).replace("zł", "")
    if "," in text:
        text = text.replace(".", "").replace(",", ".")
    try:
        # XLSX numbers carry binary float noise, so they are rounded to the grosz.
        return Decimal(text).quantize(Decimal("0.01"))
    except InvalidOperation:
        return None


def _date(text: str) -> date | None:
    try:
        if re.fullmatch(r"\d{5}(\.\d+)?", text, re.ASCII):
            # A fraction is the time of day.
            return _EXCEL_EPOCH + timedelta(days=int(text[:5]))
        dotted = re.match(r"(\d{2})\.(\d{2})\.(\d{4})", text, re.ASCII)
        if dotted:
            return date(int(dotted[3]), int(dotted[2]), int(dotted[1]))
        return date.fromisoformat(text[:10])
    except ValueError:
        return None
