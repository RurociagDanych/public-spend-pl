"""Monthly bars as inline SVG, with the same figures as a list."""

from __future__ import annotations

from public_spend.portal import text
from public_spend.portal.html import Html, tag

_HEIGHT = 120
_STEP = 30


def bars(source: str, rows: list[dict]) -> Html:
    """One bar per row of ``month`` and ``total_value``."""
    values = [row["total_value"] or 0 for row in rows]
    top = max(values) or 1
    shapes = []
    for index, value in enumerate(values):
        height = max(1, round(float(value / top) * _HEIGHT))
        shapes.append(
            tag("rect", x=index * _STEP + 3, y=_HEIGHT - height, width=_STEP - 6, height=height)
        )
    title = f"{text.SOURCES[source]}: od {text.month(rows[0]['month'])}"
    items = [
        tag(
            "li",
            tag("span", text.month(row["month"])),
            tag("span", text.short_money(row["total_value"])),
        )
        for row in rows
    ]
    return tag(
        "figure",
        tag("figcaption", title),
        tag("p", f"najwyższy słupek: {text.short_money(top)}", class_="detail"),
        tag(
            "svg",
            shapes,
            viewBox=f"0 0 {_STEP * len(rows)} {_HEIGHT}",
            preserveAspectRatio="none",
            role="img",
            aria_label=f"{title}. Kwoty w tabeli poniżej.",
        ),
        tag(
            "p",
            tag("span", text.month(rows[0]["month"])),
            tag("span", text.month(rows[-1]["month"])),
            class_="axis",
        ),
        tag("details", tag("summary", "Kwoty miesięczne"), tag("ul", items)),
        class_=f"chart {source}",
    )
