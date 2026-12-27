"""Everyday Polish names of the CPV divisions, the categories a reader can choose."""

from __future__ import annotations

import re

from public_spend.portal.cpv import cpv_name

_SHORT = {
    "03": "Rolnictwo i leśnictwo",
    "09": "Paliwa i energia",
    "14": "Górnictwo i metale",
    "15": "Żywność",
    "16": "Maszyny rolnicze",
    "18": "Odzież i obuwie",
    "19": "Tkaniny, tworzywa, guma",
    "22": "Druki",
    "24": "Chemia",
    "30": "Komputery i sprzęt biurowy",
    "31": "Sprzęt elektryczny i oświetlenie",
    "32": "Sprzęt telekomunikacyjny",
    "33": "Sprzęt medyczny i leki",
    "34": "Pojazdy i części",
    "35": "Bezpieczeństwo i obrona",
    "37": "Sport, zabawki, instrumenty",
    "38": "Sprzęt laboratoryjny",
    "39": "Meble i wyposażenie",
    "41": "Woda",
    "42": "Maszyny przemysłowe",
    "43": "Maszyny budowlane",
    "44": "Materiały budowlane",
    "45": "Roboty budowlane",
    "48": "Oprogramowanie",
    "50": "Naprawy i konserwacja",
    "51": "Instalowanie sprzętu",
    "55": "Hotele i gastronomia",
    "60": "Usługi transportowe",
    "63": "Usługi okołotransportowe i podróże",
    "64": "Poczta i telekomunikacja",
    "65": "Media komunalne",
    "66": "Finanse i ubezpieczenia",
    "70": "Nieruchomości",
    "71": "Projekty, nadzór, inżynieria",
    "72": "Usługi informatyczne",
    "73": "Badania i rozwój",
    "75": "Administracja publiczna",
    "76": "Usługi dla nafty i gazu",
    "77": "Zieleń i usługi leśne",
    "79": "Usługi dla firm",
    "80": "Szkolenia i edukacja",
    "85": "Zdrowie i opieka",
    "90": "Odpady, sprzątanie, środowisko",
    "92": "Kultura, sport, rekreacja",
    "98": "Inne usługi",
}
# Sorting by code point would put every Polish letter after "z"; "{" and "|" are the next two.
_ALPHABET = str.maketrans(
    {
        **{"ą": "a{", "ć": "c{", "ę": "e{", "ł": "l{", "ń": "n{"},
        **{"ó": "o{", "ś": "s{", "ź": "z{", "ż": "z|"},
    }
)


def branch_name(division: str) -> str | None:
    """The everyday name of a division, else its CPV name, None when there is no such division."""
    if not re.fullmatch("[0-9]{2}", division):
        return None
    return _SHORT.get(division) or cpv_name(division)


def by_name(divisions: set[str]) -> list[str]:
    """Known divisions in the order of the Polish alphabet."""
    names = {division: name for division in divisions if (name := branch_name(division))}
    return sorted(names, key=lambda division: names[division].lower().translate(_ALPHABET))


BRANCHES = tuple(by_name(set(_SHORT)))
