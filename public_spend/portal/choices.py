"""A filter that takes several values at once: its address, its matches and its checkboxes."""

from __future__ import annotations

from collections import Counter
from collections.abc import Collection
from dataclasses import dataclass

from public_spend.portal import text
from public_spend.portal.html import Html, tag

# Sorting by code point would put every Polish letter after "z"; "{" and "|" are the next two.
_ALPHABET = str.maketrans(
    {
        **{"ą": "a{", "ć": "c{", "ę": "e{", "ł": "l{", "ń": "n{"},
        **{"ó": "o{", "ś": "s{", "ź": "z{", "ż": "z|"},
    }
)


def alphabetical(names: dict[str, str]) -> dict[str, str]:
    """``names`` in the order of the Polish alphabet."""
    return dict(sorted(names.items(), key=lambda item: item[1].lower().translate(_ALPHABET)))


@dataclass(frozen=True)
class Choice:
    """One such filter. ``names`` maps each value of the address to its label, in display order."""

    parameter: str
    label: str
    # What a link that takes one value away says to a screen reader.
    removal: str
    names: dict[str, str]
    # Put before a label that stands alone and would not say what it is.
    prefix: str = ""

    def read(self, parameters: dict[str, list[str]]) -> tuple[str, ...]:
        """The known values of a parsed query string, in display order."""
        asked = parameters.get(self.parameter, [])
        return tuple(value for value in self.names if value in asked)

    def field(self, chosen: Collection[str], counts: Counter) -> Html:
        """The checkboxes with their counts, closed under a line that says what is chosen."""
        names = [self.names[value] for value in chosen]
        if len(names) > 2:
            summary = f"wybrane: {len(names)}"
        else:
            summary = " i ".join(names) or "wszystkie"
        # Always closed: the summary and the links above the list tell what is chosen.
        return tag(
            "details",
            tag("summary", tag("strong", f"{self.label}: "), summary),
            tag("ul", [self._box(value, value in chosen, counts[value]) for value in self.names]),
        )

    def _box(self, value: str, chosen: bool, count: int) -> Html:
        box = tag(
            "input",
            type="checkbox",
            name=self.parameter,
            value=value,
            checked="" if chosen else None,
        )
        return tag("li", tag("label", box, self.names[value], tag("span", text.number(count))))

    def removal_link(self, value: str, href: str) -> Html:
        """The link to ``href``, the same page without ``value``."""
        name = self.names[value]
        return tag("a", f"{self.prefix}{name} ×", href=href, aria_label=f"{self.removal}: {name}")
