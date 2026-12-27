"""Monthly bars as inline SVG, and the same figures as a list."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from public_spend.portal import text
from public_spend.portal.html import Html, tag

# The label of each chart sends the reader to this heading.
AMOUNTS = "Kwoty miesięczne"
_HEIGHT = 120
_STEP = 30
# Close enough for the highest bar to fill at least two thirds of the chart.
_TOPS = [Decimal(step) for step in ("1", "1.5", "2", "2.5", "3", "4", "5", "6", "8", "10")]


def _scale(value: Decimal) -> Decimal:
    """The next round figure at or above ``value``, for the top of the axis."""
    if value <= 0:
        return Decimal(1)
    unit = Decimal(1).scaleb(value.adjusted())
    return next(unit * step for step in _TOPS if unit * step >= value)


def _tick(value: Decimal) -> str:
    """The exact figure of the axis: half of 2.5 must not read as 1.3."""
    size = next((size for size in (10**9, 10**6) if value >= size), 1)
    places = max(0, -(value / size).normalize().as_tuple().exponent)
    return text.short_money(value, places=places)


def bars(source: str, months: list[date], values: dict[date, Decimal | None]) -> Html:
    """One bar per month of ``months``; a month without a value stays empty."""
    top = _scale(max((values.get(month) or Decimal(0) for month in months), default=Decimal(0)))
    width = _STEP * len(months)
    shapes = [
        tag("line", x1=0, x2=width, y1=y, y2=y, vector_effect="non-scaling-stroke")
        for y in (0, _HEIGHT // 2)
    ]
    for index, month in enumerate(months):
        if values.get(month):
            height = max(1, round(float(values[month] / top) * _HEIGHT))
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
                tag("span", _tick(top)),
                tag("span", _tick(top / 2)),
                tag("span", "0"),
                class_="yaxis",
            ),
            tag(
                "svg",
                shapes,
                viewBox=f"0 0 {width} {_HEIGHT}",
                preserveAspectRatio="none",
                role="img",
                aria_label=f"{title}, kwoty miesięczne. Liczby niżej, w części „{AMOUNTS}”.",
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


def amounts(source: str, months: list[date], values: dict[date, Decimal | None]) -> Html:
    """The figures behind ``bars``, headed by the name of the source."""
    items = [
        tag(
            "li",
            tag("span", text.month(month)),
            tag("span", text.short_money(values[month]) if month in values else "brak danych"),
        )
        for month in months
    ]
    return tag("div", tag("h3", text.SOURCES[source]), tag("ul", items), class_=f"chart {source}")
