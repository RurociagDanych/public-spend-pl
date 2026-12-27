"""The voivodeships a reader can choose, by the seat of the buyer."""

from __future__ import annotations

from public_spend.portal.choices import Choice, alphabetical
from public_spend.privacy.text import fold

_UNKNOWN = "brak"
_NAMES = (
    "dolnośląskie kujawsko-pomorskie lubelskie lubuskie łódzkie małopolskie mazowieckie opolskie "
    "podkarpackie podlaskie pomorskie śląskie świętokrzyskie warmińsko-mazurskie wielkopolskie "
    "zachodniopomorskie"
).split()

# Addresses hold the names without Polish letters: encoded ones would be three times as long.
REGIONS = Choice(
    parameter="w",
    label="Województwo",
    removal="Usuń województwo",
    names=alphabetical({fold(name): name for name in _NAMES}) | {_UNKNOWN: "nieznane"},
    prefix="woj. ",
)


def region(voivodeship: str | None) -> str:
    """The value of ``REGIONS`` for a voivodeship of the marts."""
    return fold(voivodeship) if voivodeship else _UNKNOWN
