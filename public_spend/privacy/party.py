"""Decide from a party name and identifiers whether a party is a legal entity.

The default is to drop: a wrong decision should hide a company rather than show a person.
"""

from __future__ import annotations

import re
from collections.abc import Container, Mapping

from public_spend.privacy.identifiers import has_pesel, normalise_nip, normalise_regon
from public_spend.privacy.records import Reason
from public_spend.privacy.text import clean, fold

_POLISH_FORMS = (
    r"sp\.? ?z ?o\.? ?o\.?",
    r"spolka z ograniczona odpowiedzialnoscia",
    r"spolka z o\.? ?o\.?",
    r"s\. ?a\.?",
    r"spolka akcyjna",
    r"p\. ?s\. ?a\.?",
    r"prosta spolka akcyjna",
    r"sp(?:\. ?| )j\.?",
    r"spolka jawna",
    r"sp(?:\. ?| )k\.?",
    r"spolka komandytowa",
    r"s\. ?k\. ?a\.?",
    r"spolka komandytowo ?- ?akcyjna",
)
# Without dots these are ordinary syllables, so only the capital spelling counts.
_CAPITAL_FORMS = ("SA", "PSA", "SKA", "BV", "OÜ")
_FOREIGN_FORMS = (
    r"gmbh(?: ?& ?co\.? ?kg)?",
    r"ltd\.?",
    r"limited",
    r"llc",
    r"inc\.?",
    r"plc",
    r"b\.v\.?",
    r"n\.v\.?",
    r"s\.r\.l\.?",
    r"s\.p\.a\.?",
    r"s\.r\.o\.?",
    r"s\.?a\.?r\.?l\.?",
    r"oy",
    r"aps",
    r"uab",
    r"kft\.?",
    r"d\.o\.o\.?",
)
# Short forms that double as Polish words or initials count only for a party from abroad.
_ABROAD_FORMS = (r"ag", r"ab", r"as", r"a\.s\.?", r"se", r"kg", r"sas", r"sa", r"sia")

# Forms that open a name.
_OPENINGS = (
    r"fundacja",
    r"stowarzyszenie",
    r"(?:(?:okregowa|gminna|powszechna|rolnicza|wojewodzka|regionalna) )?spoldzielnia",
    r"bank spoldzielczy",
    r"gmina",
    r"miasto stoleczne",
    r"miasto i gmina",
    r"miasto(?= [\w-]+$)",
    r"powiat",
    r"wojewodztwo",
    r"skarb panstwa",
    r"urzad",
    r"ministerstwo",
    r"starostwo",
    r"uniwersytet",
    r"politechnika",
    r"sad (?:rejonowy|okregowy|apelacyjny|najwyzszy)",
    r"prokuratura",
    r"komenda (?:glowna|stoleczna|wojewodzka|powiatowa|miejska)",
    r"nadlesnictwo",
    r"panstwowe gospodarstwo",
    r"generalna dyrekcja",
    r"samodzielny publiczny",
    r"spzoz",
    r"(?:gminny|miejski|powiatowy|wojewodzki|panstwowy|narodowy|regionalny) "
    r"(?:osrodek|zaklad|zarzad|zespol|szpital|urzad|inspektorat|fundusz|instytut|dom pomocy)",
    r"szpital (?:powiatowy|wojewodzki|specjalistyczny|uniwersytecki|kliniczny)",
    r"zespol szkol",
    r"szkola podstawowa nr",
)


def _ending(forms: tuple[str, ...], flags: int = 0) -> re.Pattern[str]:
    return re.compile(rf"(?<![\w.])(?:{'|'.join(forms)})$", flags)


_POLISH = _ending(_POLISH_FORMS)
_ANY_POLISH = re.compile(rf"(?<![\w.])(?:{'|'.join(_POLISH_FORMS)})(?!\w)")
_CAPITAL = _ending(_CAPITAL_FORMS)
_FOREIGN = _ending(_FOREIGN_FORMS)
_ABROAD = _ending(_ABROAD_FORMS)
_OPENING = re.compile(rf"(?:{'|'.join(_OPENINGS)})(?= \S)")
_WHOLE_NAMES = ("zaklad ubezpieczen spolecznych",)
_STATUS = re.compile(r" w (?:likwidacji|upadlosci(?: likwidacyjnej)?|restrukturyzacji)$")

_CIVIL = re.compile(r"(?<!\w)(?:s\. ?c\.?|sc)(?!\w)|spolk[ai] cywiln")
_SOLE_TRADER = re.compile(
    r"prowadzac|dzialalnosc gospodarcz|dzialajac|pod firma|wlasciciel|w spadku|\bpan(?:i|a)?\b"
)
_MIXED = re.compile(r"konsorcj|consorti|\blider|\boraz\b|[;|+/]")


def _split_forms(name: str, abroad: bool) -> tuple[str, bool]:
    """Cut every legal form off the end of ``name``; return the rest and whether one was there."""
    head, found = name, False
    while True:
        folded = fold(head)
        status = _STATUS.search(folded)
        if status:
            head = head[: status.start()]
            continue
        match = (
            _POLISH.search(folded)
            or _FOREIGN.search(folded)
            or _CAPITAL.search(head)
            or (abroad and _ABROAD.search(folded))
        )
        if not match:
            return head, found
        head, found = head[: match.start()].rstrip(" ,-"), True


def _values(value: object, depth: int = 0) -> list[str]:
    if isinstance(value, Mapping):
        value = list(value.values())
    if isinstance(value, list | tuple) and depth < 3:
        return [text for item in value for text in _values(item, depth + 1)]
    return [str(value)[:1000]] if isinstance(value, str | int) else []


def is_abroad(country: object) -> bool:
    """True when the source names a country and it is not Poland."""
    text = clean(country)
    return bool(text) and text.upper() not in ("PL", "POL", "POLSKA", "POLAND")


def drop_reason(party: object, known_ids: Container[str]) -> Reason | None:
    """Return why ``party`` must be dropped, or None when it is a legal entity.

    ``known_ids`` holds the NIP and REGON numbers of companies already stored from KRS. A known
    number replaces only the legal form in the name, never an always-drop rule.
    """
    if not isinstance(party, Mapping):
        return Reason.MALFORMED
    if party.get("pesel") or any(has_pesel(value) for value in _values(party)):
        return Reason.PESEL
    name = clean(party.get("name"))
    if not name:
        return Reason.MALFORMED
    # Quotes are stripped so that a quoted form or marker is read like a bare one.
    name = " ".join(re.sub(r"[\"'„”“«»]", " ", name).split())
    folded = fold(name)
    if _CIVIL.search(folded):
        return Reason.CIVIL_PARTNERSHIP
    if _SOLE_TRADER.search(folded):
        return Reason.SOLE_TRADER
    head, has_form = _split_forms(name, is_abroad(party.get("country")))
    if _MIXED.search(folded) or "," in head:
        return Reason.MIXED
    # A legal form left before the end means two entities in one text.
    if _ANY_POLISH.search(fold(head)):
        return Reason.MIXED
    ids = (normalise_nip(party.get("nip")), normalise_regon(party.get("regon")))
    if any(number and number in known_ids for number in ids):
        return None
    if has_form and re.search(r"\w", head):
        return None
    if _OPENING.match(fold(head)) or fold(head) in _WHOLE_NAMES:
        return None
    return Reason.NO_LEGAL_FORM
