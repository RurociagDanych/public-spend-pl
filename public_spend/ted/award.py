"""What one TED notice gives, whatever its XML format."""

from __future__ import annotations

from dataclasses import dataclass

# Buyer legal types that no natural person can have. Undertakings, subsidised entities and
# holders of special rights are left out.
PUBLIC_TYPES = frozenset(
    {"cga", "ra", "la", "body-pl", "body-pl-cga", "body-pl-ra", "body-pl-la", "grp-p-aut"}
)


@dataclass(frozen=True)
class Award:
    """One winning tender of one lot: what its winners share, and the winners."""

    fields: dict[str, object]
    buyer: dict[str, object] | None
    winners: list[dict[str, object]]
    """One party per tenderer, the group leader first; more than one for a joint tender."""


class UnknownFormat(Exception):
    """A readable XML document of a kind that no parser knows. Names the XML element only."""
