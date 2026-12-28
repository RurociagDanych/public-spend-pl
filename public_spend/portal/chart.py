"""Monthly bars as inline SVG, and the same numbers as a list."""

from __future__ import annotations

from datetime import date

from public_spend.portal import text
from public_spend.portal.html import Html, tag

# The label of each chart sends the reader to this heading.
COUNTS = "Liczby miesięczne"
_HEIGHT = 120
_STEP = 30
# Tenths of a power of ten, close enough for a high bar to fill at least two thirds of the chart.
_TOPS = (10, 15, 20, 25, 30, 40, 50, 60, 80, 100)


def _scale(value: int) -> int:
    """The next round number at or above ``value`` whose half, the middle label, is whole too."""
    unit = 10 ** (len(str(value)) - 1)
    return next(
        unit * step // 10
        for step in _TOPS
        if unit * step >= 10 * value and unit * step % 20 == 0
    )


def bars(source: str, months: list[date], values: dict[date, int]) -> Html:
    """One bar per month of ``months``; a month without a value stays empty."""
    top = _scale(max((values.get(month, 0) for month in months), default=0))
    width = _STEP * len(months)
    shapes = [
        tag("line", x1=0, x2=width, y1=y, y2=y, vector_effect="non-scaling-stroke")
        for y in (0, _HEIGHT // 2)
    ]
    for index, month in enumerate(months):
        if values.get(month):
            height = max(1, round(values[month] / top * _HEIGHT))
            shapes.append(
                tag("rect", x=index * _STEP + 3, y=_HEIGHT - height, width=_STEP - 6, height=height)
            )
    title = text.SOURCES[source]
    return tag(
        "figure",
        tag("figcaption", title),
        tag(
            "div",
            tag(
                "div",
                tag("span", text.number(top)),
                tag("span", text.number(top // 2)),
                tag("span", "0"),
                class_="yaxis",
            ),
            tag(
                "svg",
                shapes,
                viewBox=f"0 0 {width} {_HEIGHT}",
                preserveAspectRatio="none",
                role="img",
                aria_label=f"{title}, zamówienia w miesiącach. Liczby niżej, w części „{COUNTS}”.",
            ),
            tag(
                "p",
                tag("span", text.month(months[0])),
                tag("span", text.month(months[-1])),
                class_="axis",
            ),
            class_="plot",
        ),
        class_=f"chart {source}",
    )


def counts(source: str, months: list[date], values: dict[date, int]) -> Html:
    """The numbers behind ``bars``, headed by the name of the source."""
    items = [
        tag(
            "li",
            tag("span", text.month(month)),
            tag("span", text.number(values[month]) if month in values else "brak danych"),
        )
        for month in months
    ]
    return tag("div", tag("h3", text.SOURCES[source]), tag("ul", items), class_=f"chart {source}")
