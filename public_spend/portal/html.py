"""Build HTML in which every string is escaped unless it was built here."""

from __future__ import annotations

from collections.abc import Iterable
from html import escape

_VOID = frozenset({"br", "input", "link", "meta"})


class Html(str):
    """Markup that is safe to insert as it is."""


def join(*children: object) -> Html:
    """Concatenate children; lists are flattened, None and False are skipped, text is escaped."""
    parts = []
    for child in children:
        if child is None or child is False:
            continue
        if isinstance(child, Html):
            parts.append(child)
        elif isinstance(child, Iterable) and not isinstance(child, str):
            parts.append(join(*child))
        else:
            parts.append(escape(str(child)))
    return Html("".join(parts))


def tag(name: str, /, *children: object, **attributes: object) -> Html:
    """One element. ``class_`` becomes ``class``, ``aria_label`` becomes ``aria-label``."""
    rendered = "".join(
        f' {key.rstrip("_").replace("_", "-")}="{escape(str(value))}"'
        for key, value in attributes.items()
        if value is not None and value is not False
    )
    if name in _VOID:
        return Html(f"<{name}{rendered}>")
    return Html(f"<{name}{rendered}>{join(*children)}</{name}>")
