"""Read the first worksheet of an XLSX workbook held in memory, one row at a time.

Styles are ignored, so a date comes back as its serial number. Nothing is written to disk.
"""

from __future__ import annotations

import io
import re
import zipfile
from collections.abc import Iterator
from typing import IO
from xml.etree import ElementTree

_MAIN = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_PACKAGE_REL = "{http://schemas.openxmlformats.org/package/2006/relationships}"
_COLUMN = re.compile(r"[A-Z]{1,3}")
# Declared sizes bound what the zip reader inflates.
MAX_MEMBER_BYTES = 256 * 1024 * 1024
MAX_TOTAL_BYTES = 512 * 1024 * 1024


def read_rows(body: bytes) -> Iterator[list[str]]:
    """Yield the rows as lists of text, with ``""`` for a skipped cell."""
    with zipfile.ZipFile(io.BytesIO(body)) as archive:
        sizes = [info.file_size for info in archive.infolist()]
        if max(sizes, default=0) > MAX_MEMBER_BYTES or sum(sizes) > MAX_TOTAL_BYTES:
            raise ValueError("the workbook is too large")
        strings = _shared_strings(archive)
        with archive.open(_first_sheet(archive)) as sheet:
            for row in _elements(sheet, "row"):
                yield _cells(row, strings)


def _elements(handle: IO[bytes], tag: str) -> Iterator[ElementTree.Element]:
    for _, element in ElementTree.iterparse(handle):
        if element.tag == _MAIN + tag:
            yield element
            element.clear()


def _text(element: ElementTree.Element) -> str:
    return "".join(part.text or "" for part in element.iter(f"{_MAIN}t"))


def _shared_strings(archive: zipfile.ZipFile) -> list[str]:
    if "xl/sharedStrings.xml" not in archive.namelist():
        return []
    with archive.open("xl/sharedStrings.xml") as handle:
        return [_text(item) for item in _elements(handle, "si")]


def _first_sheet(archive: zipfile.ZipFile) -> str:
    workbook = ElementTree.fromstring(archive.read("xl/workbook.xml"))
    relation_id = workbook.find(f"{_MAIN}sheets/{_MAIN}sheet").get(f"{_REL}id")
    relations = ElementTree.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
    for relation in relations.iter(f"{_PACKAGE_REL}Relationship"):
        if relation.get("Id") == relation_id:
            target = relation.get("Target", "")
            return target.lstrip("/") if target.startswith("/") else f"xl/{target}"
    raise ValueError("the workbook has no worksheet")


def _cells(row: ElementTree.Element, strings: list[str]) -> list[str]:
    cells: list[str] = []
    for cell in row.iter(f"{_MAIN}c"):
        letters = _COLUMN.match(cell.get("r", ""))
        if letters:
            column = 0
            for letter in letters[0]:
                column = column * 26 + ord(letter) - 64
            cells.extend([""] * (column - 1 - len(cells)))
        kind = cell.get("t")
        value = cell.findtext(f"{_MAIN}v") or ""
        if kind == "inlineStr":
            value = _text(cell)
        elif kind == "s":
            value = strings[int(value)]
        cells.append(value)
    return cells
