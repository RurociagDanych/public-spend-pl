"""Split the HTML of one notice into its numbered labels and their values.

The value of a label is the ``span`` inside its heading, or the text up to the next heading.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from html.parser import HTMLParser

_HEADINGS = ("h1", "h2", "h3")
_SECTION = re.compile(r"SEKCJA ([IVX]+)\b")
_LOT = re.compile(r"dla części (\d+)")
_NUMBER = re.compile(r"(\d+(?:\.\d+)+)")


@dataclass
class Item:
    """One heading of a notice, with where it stands and what follows it."""

    section: str | None = None
    section_lot: int | None = None
    """The lot named by the heading of the section, for results with several lots."""
    label: str = ""
    number: str | None = None
    span: list[str] = field(default_factory=list)
    """The value written inside the heading."""
    below: list[str] = field(default_factory=list)
    """The text between this heading and the next."""

    @property
    def value(self) -> str:
        """The value in the heading, else the text below it, with single spaces."""
        return _joined(self.span) or _joined(self.below)


def _joined(parts: list[str]) -> str:
    return " ".join(" ".join(parts).split())


class _Page(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.items: list[Item] = []
        self._section: tuple[str | None, int | None] = (None, None)
        self._heading: list[str] | None = None
        self._in_value = False
        self._done = False

    def handle_starttag(self, tag: str, attrs: list) -> None:
        if tag in _HEADINGS:
            self._heading = []
            self.items.append(Item(*self._section))
            self._in_value = False
        elif tag == "span" and self._heading is not None:
            self._in_value = True
        elif tag == "footer":
            self._done = True

    def handle_endtag(self, tag: str) -> None:
        if tag not in _HEADINGS or self._heading is None:
            return
        item = self.items[-1]
        item.label = " ".join(" ".join(self._heading).split())
        number = _NUMBER.match(item.label)
        item.number = number[1] if number else None
        section = _SECTION.match(item.label)
        if section:
            lot = _LOT.search(item.label)
            self._section = (section[1], int(lot[1]) if lot else None)
            item.section, item.section_lot = self._section
        self._heading = None
        self._in_value = False

    def handle_data(self, data: str) -> None:
        if self._done or not self.items:
            return
        if self._heading is None:
            self.items[-1].below.append(data)
        elif self._in_value:
            self.items[-1].span.append(data)
        else:
            self._heading.append(data)


def read_items(body: str) -> list[Item]:
    """The headings of ``body`` in document order."""
    page = _Page()
    page.feed(body)
    page.close()
    return page.items
