"""Decide from a party name and identifiers whether a party is a legal entity.

The default is to drop: a wrong decision should hide a company rather than show a person.
"""

from __future__ import annotations

import re
from collections.abc import Container, Mapping

from public_spend.privacy.identifiers import has_pesel, normalise_nip, normalise_regon
from public_spend.privacy.records import Reason
from public_spend.privacy.text import clean, fold, squash

_POLISH_FORMS = (
    r"sp\.? ?z\.? ?o\.? ?o\.?",
    r"spolka z ograniczona odpowiedzialnoscia",
    r"spolka z o\.? ?o\.?",
    r"s\. ?a\.?",
    r"spolka akcyjna",
    r"p\. ?s\. ?a\.?",
    r"prosta spolka akcyjna",
    r"sp(?:\. ?| )j\.?",
    r"spolka jawna",
    r"sp(?:\. ?| )k\.?",
    r"sp\.? ?k\. ?a\.?",
    r"sp\.? jawna",
    r"sp\.? komandytowa",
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
    r"(?:osrodek|zarzad|zespol|szpital|urzad|inspektorat|fundusz|instytut|dom pomocy"
    r"|zaklad (?:komunikacji|gospodarki|wodociagow|uslug komunalnych|opieki|komunalny))",
    r"szpital (?:powiatowy|wojewodzki|specjalistyczny|uniwersytecki|kliniczny)",
)

# Contracting authorities only: a winner with such a name can be a sole trader.
_BUYER_ADJECTIVE = (
    r"(?:(?:\d+|(?:samodzieln|publiczn|miejsk|gminn|miejsko-gminn|powiatow|wojewodzk|panstwow|narodow"
    r"|krajow|regionaln|centraln|specjalistyczn|uniwersyteck|kliniczn|wojskow|samorzadow|specjaln"
    r"|integracyjn|mlodziezow|komunaln|akademick|dolnoslask|kujawsko-pomorsk|lubelsk|lubusk|lodzk"
    r"|malopolsk|mazowieck|opolsk|podkarpack|podlask|pomorsk|slask|swietokrzysk|warminsko-mazursk"
    r"|wielkopolsk|zachodniopomorsk)(?:i|y|a|e|ie)) ){0,3}"
)
_BUYER_OPENINGS = (
    r"szpital",
    r"zespol (?:szkol|szkolno|opieki|placowek|zlobkow|przedszkoli|skladnic)",
    r"zarzad (?:drog|budynkow|zasobu|zieleni|infrastruktury|transportu|nieruchomosci|inwestycji)",
    r"zaklad (?:karny|gospodarowania|gospodarki|wodociagow|uslug komunalnych|opieki)",
    r"dom (?:pomocy|kultury|dziecka)",
    r"osrodek (?:pomocy|kultury|sportu|szkolenia|szkolno|wsparcia|rehabilitacji|doradztwa)",
    r"centrum (?:uslug|kultury|opiekunczo|ksztalcenia|sportu|rekreacji|zdrowia|onkologii|pomocy"
    r"|badan)",
    r"szkola (?:podstawowa|glowna|wyzsza|policji)",
    r"przedszkole (?:nr|miejskie|publiczne|samorzadowe)",
    r"akademia",
    r"izba administracji",
    r"agencja (?:mienia|restrukturyzacji|rozwoju)",
    r"kancelaria (?:sejmu|senatu|prezesa|prezydenta)",
    r"(?:filharmonia|muzeum|teatr|biblioteka|opera|instytut|inspektorat|oddzial)",
    r"stacja (?:sanitarno|pogotowia)",
    r"(?:regionalna )?baza (?:logistyczna|lotnictwa|morska)",
    r"(?:zlobek|zlobki|bursa|miasto)",
)


def _ending(forms: tuple[str, ...], flags: int = 0) -> re.Pattern[str]:
    return re.compile(rf"(?<![\w.])(?:{'|'.join(forms)})$", flags)


_POLISH = _ending(_POLISH_FORMS)
_ANY_POLISH = re.compile(rf"(?<![\w.])(?:{'|'.join(_POLISH_FORMS)})(?!\w)")
_CAPITAL = _ending(_CAPITAL_FORMS)
_FOREIGN = _ending(_FOREIGN_FORMS)
_ABROAD = _ending(_ABROAD_FORMS)
_OPENING = re.compile(rf"(?:{'|'.join(_OPENINGS)})(?= \S)")
_BUYER = re.compile(rf"{_BUYER_ADJECTIVE}(?:{'|'.join(_BUYER_OPENINGS)})(?!\w)")
# A buyer that its source calls a public body still needs a word naming an institution.
_PUBLIC_WORD = re.compile(
    r"\b(?:szpital|centrum|zespol|osrodek|zaklad|instytut|agencja|dyrekcja|komenda|baza|oddzial"
    r"|biuro|nadlesnictwo|uniwersytet|akademia|politechnika|gmina|urzad|wojskowy|strazy"
    r"|narodowy bank)\b"
)
# The number that opens the name of a military unit is not a list of parties.
_UNIT_NUMBER = re.compile(r"\d{1,3} ?\. ?(?=wojskow|regionaln|baza )")
# Closed lists: a looser rule for several words after "miasto" would also pass a trade name.
_TOWNS = (
    *("bielsk podlaski", "dabrowa gornicza", "gorzow wielkopolski", "jelenia gora"),
    *("laziska gorne", "makow mazowiecki", "miedzyrzec podlaski", "minsk mazowiecki"),
    *("mszana dolna", "nowy dwor mazowiecki", "nowy sacz", "piotrkow trybunalski"),
    *("radzyn podlaski", "ruda slaska", "szklarska poreba", "tomaszow lubelski"),
    *("wodzislaw slaski", "zdunska wola", "zielona gora"),
)
_REGIONS = (
    *("dolnoslaskiego", "kujawsko-pomorskiego", "lubelskiego", "lubuskiego", "lodzkiego"),
    *("malopolskiego", "mazowieckiego", "opolskiego", "podkarpackiego", "podlaskiego"),
    *("pomorskiego", "slaskiego", "swietokrzyskiego", "warminsko-mazurskiego"),
    *("wielkopolskiego", "zachodniopomorskiego"),
)
_WHOLE_NAMES = frozenset(
    {
        "zaklad ubezpieczen spolecznych",
        *(f"miasto {town}" for town in _TOWNS),
        *(f"samorzad wojewodztwa {region}" for region in _REGIONS),
    }
)
# "Local government / its unit", the way the EU Funds lists name a unit without legal personality.
_LOCAL_GOVERNMENT = re.compile(
    r"(?:gmina|powiat|wojewodztwo|miasto|samorzad wojewodztwa)(?: [\w.-]+){1,4}"
)
_LOCAL_UNIT = re.compile(
    r"(?:(?:powiatowy|miejski|grodzki|wojewodzki|sadecki|gdanski) )?urzad (?:pracy|miejski)\b"
    r"|urzad marszalkowski\b|starostwo powiatowe\b|powiatowe centrum pomocy\b"
    r"|(?:(?:gminny|miejski|miejsko ?- ?gminny) )?osrodek pomocy spolecznej\b"
    r"|regionalny osrodek polityki\b|centrum uslug spolecznych\b|zarzad drog\b"
    r"|zespol (?:szkol|placowek)\b|(?:publiczna )?szkola podstawowa\b"
    r"|departament\b|dzielnica\b"
)
_STATUS = re.compile(r" w (?:likwidacji|upadlosci(?: likwidacyjnej)?|restrukturyzacji)$")
_SEAT = re.compile(r" (?:z siedziba )?we? [\w-]+(?: [\w-]+)?$")

_CIVIL = re.compile(r"(?<!\w)(?:s[. ] ?c\.?|sc)(?!\w)|spolk[ai] cywiln")
_SOLE_TRADER = re.compile(
    r"prowadzac|jednoosobow|osoba fizyczna|\bceidg\b|\bjdg\b|dzialalnosc gospodarcz|dzialajac"
    r"|pod firma|wlasciciel|w spadku|\bpan(?:i|a)?\b(?!$)"
)
_MIXED = re.compile(r"konsorcj|consorti|\blider|\boraz\b|wraz z|reprezent|(?:^| )\d ?[.)] |[;|+/]")
_NOT_A_NAME = re.compile(
    r"@|www\.|(?<!\w)(?:tel|fax|kom)\b|(?<!\w)(?:ul|al|os)\.|\bulica\b|\d{2}-\d{3}(?!\d)"
    r"|\bpesel\b"
    r"|\d(?:[ .-]?\d){8}"
)
_CONTACT = re.compile(r"@|www\.|https?:|(?<!\w)ul\.")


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


def local_government(name: object) -> str | None:
    """The local government of a "Gmina X / its unit" name, else None. The unit is not returned."""
    head, _, unit = (clean(name) or "").partition("/")
    head, unit = head.strip(), fold(unit).strip()
    if "/" in unit or not _LOCAL_UNIT.match(unit) or not _LOCAL_GOVERNMENT.fullmatch(fold(head)):
        return None
    return head


def drop_reason(
    party: object, known_ids: Container[str], buyer: bool = False, registered: bool = False
) -> Reason | None:
    """Return why ``party`` must be dropped, or None when it is a legal entity.

    ``known_ids`` holds the NIP and REGON numbers of companies already stored from KRS. A known
    number replaces only the legal form in the name, never an always-drop rule. ``registered``
    marks a KRS record whose register legal form proves one legal entity: the name rules, which
    read free text of other sources, do not apply to it.
    """
    if not isinstance(party, Mapping):
        return Reason.MALFORMED
    if party.get("pesel") or any(has_pesel(squash(value)) for value in _values(party)):
        return Reason.PESEL
    name = clean(party.get("name"))
    if not name:
        return Reason.MALFORMED
    if registered:
        # A register name belongs to one proven entity; only contact data is still refused.
        return Reason.MIXED if _CONTACT.search(fold(name)) else None
    # Quotes are stripped so that a quoted form or marker is read like a bare one.
    name = " ".join(re.sub(r"[\"'„”“«»]", " ", name).split())
    # A stray closing comma, and a second form glued to the first one.
    name = re.sub(r"(?i)(?<=o\.o\.)(?=sp)", " ", name.rstrip(" ,"))
    number = _UNIT_NUMBER.match(fold(name)) if buyer else None
    if number:
        name = name[number.end() :]
    folded = fold(name)
    if _CIVIL.search(folded):
        return Reason.CIVIL_PARTNERSHIP
    if _SOLE_TRADER.search(folded):
        return Reason.SOLE_TRADER
    if _NOT_A_NAME.search(folded):
        return Reason.MIXED
    if buyer and party.get("public_body") is True and _PUBLIC_WORD.search(folded):
        return None
    seat = _SEAT.search(folded)
    if seat and _split_forms(name[: seat.start()], False)[1]:
        name = name[: seat.start()]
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
    if buyer and _BUYER.match(fold(head)):
        return None
    if _OPENING.match(fold(head)) or fold(head) in _WHOLE_NAMES:
        return None
    return Reason.NO_LEGAL_FORM
