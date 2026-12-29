"""Decide from a party name and what its source says whether its data is personal data.

Data of legal entities and public bodies is not, so it is stored in full. The name of a person is
replaced by a marker. A party that is neither can be a sole trader under a trade name: the name is
stored, its numbers and seat are not.
"""

from __future__ import annotations

import re
from collections.abc import Container, Mapping
from enum import Enum

from public_spend.privacy.identifiers import has_pesel, normalise_nip, normalise_regon
from public_spend.privacy.person import (
    Person,
    find_person,
    may_name_miswritten_person,
    may_name_person,
)
from public_spend.privacy.records import Reason
from public_spend.privacy.text import clean, fold, squash
from public_spend.privacy.trade_words import TRADE_WORDS


class Standing(Enum):
    """What may be stored of a party."""

    ENTITY = "everything"
    UNPROVEN = "the name only"
    PERSON = "nothing"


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

# Openings that a trade name can copy ("Uniwersytet Malucha") count only before one of these words.
_UNIVERSITY = (
    r"(?:artystyczn|bielsk|dolnoslask|ekonomiczn|gdansk|humanistyczn|jagiellonsk|kalisk|lodzk|medyczn"
    r"|morsk|muzyczn|opolsk|papiesk|pedagogiczn|pomorsk|przyrodnicz|radomsk|rolnicz|rzeszowsk|slask"
    r"|szczecinsk|technologiczn|warminsk|warszawsk|wroclawsk|zielonogorsk)(?:i|y|o)"
    r"|adama mickiewicza|fryderyka chopina|ignatianum|im|jana (?:dlugosza|kochanowskiego)"
    r"|kardynala stefana|kazimierza wielkiego|komisji edukacji|marii curie|mikolaja kopernika"
    r"|dsw|swps|vizja|wsb|wsei|w"
)
_TECHNICAL_UNIVERSITY = (
    r"(?:bialostock|bydgosk|czestochowsk|gdansk|koszalinsk|krakowsk|lodzk|lubelsk|morsk|opolsk"
    r"|poznansk|rzeszowsk|slask|swietokrzysk|warszawsk|wroclawsk)a"
)
_MINISTRY = (
    r"administracji|aktywow|cyfryzacji|edukacji|energii|finansow|funduszy|gospodarki|infrastruktury"
    r"|inwestycji|klimatu|kultury|nauki|obrony|rodziny|rolnictwa|rozwoju|spraw|sportu"
    r"|sprawiedliwosci|srodowiska|zdrowia"
)
_OFFICE = (
    r"do|dozoru|gminy|komisji|komunikacji|kontroli|lotnictwa|m|marszalkowski|miasta|miejski|morski"
    r"|ochrony|panstwowej|patentowy|pracy|prokuratorii|regulacji|statystyczny|transportu|zamowien"
    r"|zeglugi"
)
_LOCAL_BODY = (
    r"osrodek(?= (?:administracyjny|dokumentacji|doskonalenia|edukacji|kultury|lecznictwa|medycyny"
    r"|metodyczny|obslugi|polityki|pomocy|profilaktyki|psychiatrii|rehabilitacji|rekreacji|rozwoju"
    r"|ruchu|sportu|terapii|upowszechniania|wspierania|zapobiegania|zdrowia)\b)"
    r"|zarzad(?= (?:budynkow|drog|drogowy|gospodarki|komunalny|lokalami|lokali|mienia"
    r"|nieruchomosci|oswiaty|placowek|ulic|uslug|zasobow)\b)"
    r"|zespol(?= (?:edukacji|ekonomiczno|gospodarki|komunalny|ksztalcenia|lecznictwa|nr|obslugi"
    r"|ochrony|opieki|osrodkow|oswiatowy|oswiaty|placowek|poradni|przychodni|specjalistyczn(?:y|ej)"
    r"|specjalnych|szkol|szpitali|uslug|zakladow|zlobkow)\b)"
    r"|instytut(?= (?:architektury|dziedzictwa|fryderyka chopina|geologiczny|geriatrii"
    r"|kardiologii|kultury|lekow|medyczny|muzeow|muzyki|onkologii|polskiego|weterynaryjny"
    r"|wolnosci|wydawniczy|zdrowia)\b)"
)

# Forms that open a name.
_OPENINGS = (
    r"gmina",
    r"miasto stoleczne",
    r"miasto i gmina",
    r"miasto(?= [\w-]+$)",
    r"powiat",
    r"wojewodztwo",
    r"skarb panstwa",
    rf"urzad(?= (?:{_OFFICE})\b)",
    rf"ministerstwo(?= (?:{_MINISTRY})\b)",
    r"starostwo",
    rf"uniwersytet(?= (?:{_UNIVERSITY})\b)",
    rf"politechnika(?= (?:{_TECHNICAL_UNIVERSITY})\b)",
    r"sad (?:rejonowy|okregowy|apelacyjny|najwyzszy)",
    r"prokuratura",
    r"komenda (?:glowna|stoleczna|wojewodzka|powiatowa|miejska)",
    r"nadlesnictwo",
    r"panstwowe gospodarstwo",
    r"generalna dyrekcja",
    r"samodzielny publiczny",
    r"spzoz",
    r"(?:gminny|miejski|powiatowy|wojewodzki|panstwowy|narodowy|regionalny) "
    rf"(?:{_LOCAL_BODY}|szpital|urzad|inspektorat|fundusz|dom pomocy"
    r"|zaklad (?:komunikacji|gospodarki|wodociagow|uslug komunalnych|opieki|komunalny))",
    r"szpital (?:powiatowy|wojewodzki|specjalistyczny|uniwersytecki|kliniczny)",
)

# Foundations, associations and cooperatives are legal persons, whomever they are named after.
_LEGAL_PERSON = re.compile(
    r"(?<![\w.-])(?:fundacja|stowarzyszenie|spoldzielnia|bank spoldzielczy)(?![\w-])"
)

# What can stand before that word in a registered name: "Polskie", "Gminna", "Regionalna".
_ADJECTIVES = re.compile(r"(?:[\w-]+(?:(?:sk|ck|dzk)(?:a|ie|i|y)|(?:n|w|cz|l|j)(?:a|e|y)) )+")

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
# Without a word naming an institution a buyer called a public body must not look like a person.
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
    r"|prowadzon[aey] przez|pod firma|\bwlasciciel(?:ka|em)?\b|w spadku|\bpan(?:i|a)?\b(?!$)"
)
_MIXED = re.compile(r"konsorcj|consorti|\blider|\boraz\b|wraz z|reprezent|(?:^| )\d ?[.)] |[;|+/]")
# Where contact data, an address, a number or a representative starts; the rest is cut off.
_NOT_A_NAME = re.compile(
    r"[\s,;:(-]*(?:\S*@|https?:|www\.|(?<!\w)(?:tel|fax|kom)\b[.:]* ?[+(]?\d"
    r"|(?<!\w)(?:ul|al|os)\.|\bulica\b|\d{2}-\d{3}(?!\d)|\bpesel\b|\breprezentowan"
    r"|(?:\b(?:nip|regon|krs)\b\W*)?\+?\d(?:[ .-]?\d){8})",
    re.IGNORECASE,
)
# Longer texts are descriptions, not names.
_MAX_UNPROVEN = 150
# An address without "ul.". Only an unproven party loses it: the cut can take a legal form along.
_HOUSE = re.compile(
    r",[^,]*\d.*$|[\s,;(-]+(?:ul\b|pl\.|adres\b.*\d).*$| [\w.-]+ \d+[a-z]?/\d+[a-z]?$",
    re.IGNORECASE,
)
_STREET_END = re.compile(r" [\w.-]+ \d+[a-z]?$", re.IGNORECASE)
_POSTCODE = re.compile(r"[\s,;(-]*\d{2}-\d{3}(?!\d)")
# A partnership is named after its partners: "Testex A. Testowy, B. Testowy sp.j.".
_PARTNERSHIP = re.compile(
    r"(?<![\w.])(?:sp(?:\. ?| )[jk]\.?|sp\.? (?:jawna|komandytowa)"
    r"|spolka (?:jawna|komandytowa))(?!\w)"
)
# What is left of a form in "Spóła Jawna" or "Testowski i Wspólnicy". No proof of an entity.
_PARTNERSHIP_WORD = re.compile(r"\b(?:jawna|komandytowa|wspolnicy)\b")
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


def _names_partners(text: str) -> bool:
    """True when folded ``text`` can only be surnames, first names, initials and "i"."""
    words = set(re.findall(r"[^\W\d_]+", text)) - {"wspolnicy"}
    return bool(words) and not re.search(r"\d", text) and TRADE_WORDS.isdisjoint(words)


def _is_partnership(folded: str) -> bool:
    """True for one registered partnership that lists its partners before or after its form.

    A comma right after the form, a trade word among the partners or a second form means that the
    text names another party too.
    """
    forms = list(_PARTNERSHIP.finditer(folded))
    if len(forms) != 1:
        return False
    before, after = folded[: forms[0].start()].strip(), folded[forms[0].end() :].strip()
    if not before or _ANY_POLISH.search(before) or _ANY_POLISH.search(after):
        return False
    if after:
        return "," not in before and _names_partners(after) and after[0].isalpha()
    return all(map(_names_partners, before.rstrip(" ,").split(",")[1:]))


def _without_address(kept: str, rest: str) -> str:
    """Cut a street that stands before a house number or, with ``rest``, before a postcode."""
    if _POSTCODE.match(rest):
        kept = _STREET_END.sub("", kept)
    return _HOUSE.sub("", kept).rstrip(" ,")


def _names_legal_person(folded: str) -> bool:
    """True for a foundation, association or cooperative by name.

    The word can open the name or follow adjectives. Elsewhere it can be part of a sole trader's
    trade name, so then no person may be named anywhere.
    """
    found = _LEGAL_PERSON.search(folded)
    if not found or found[0] == folded:
        return False
    before = folded[: found.start()]
    if not before:
        return True
    if may_name_person(before.strip()):
        return False
    return bool(_ADJECTIVES.fullmatch(before)) or not may_name_person(folded)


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
    if "/" in unit or _SOLE_TRADER.search(unit):
        return None
    if not _LOCAL_UNIT.match(unit) or not _LOCAL_GOVERNMENT.fullmatch(fold(head)):
        return None
    return head


def _is_entity(name: str, party: Mapping, known_ids: Container[str], buyer: bool) -> bool:
    """True when the source, a legal form, a known number or the opening proves no person."""
    # Quotes are stripped so that a quoted form or marker is read like a bare one.
    name = " ".join(re.sub(r"[\"'„”“«»]", " ", name).split())
    # A stray closing comma, and a second form glued to the first one.
    name = re.sub(r"(?i)(?<=o\.o\.)(?=sp)", " ", name.rstrip(" ,"))
    number = _UNIT_NUMBER.match(fold(name)) if buyer else None
    if number:
        name = name[number.end() :]
    folded = fold(name)
    if _CIVIL.search(folded):
        return False
    person = find_person(folded)
    if buyer and party.get("public_body") is True:
        if not person or (person is Person.INFLECTED and _PUBLIC_WORD.search(folded)):
            return True
    if _SOLE_TRADER.search(folded):
        return False
    seat = _SEAT.search(folded)
    if seat and _split_forms(name[: seat.start()], False)[1]:
        name = name[: seat.start()]
    head, has_form = _split_forms(name, is_abroad(party.get("country")))
    if not _MIXED.search(folded) and _is_partnership(folded):
        return True
    # A comma or a legal form left before the end means two entities in one text.
    if _MIXED.search(folded) or "," in head or _ANY_POLISH.search(fold(head)):
        return False
    if has_form and re.search(r"\w", head):
        return True
    if _names_legal_person(fold(head)):
        return True
    # An institution can have a patron, so only the nominative speaks against it from here on.
    if person is Person.NOMINATIVE:
        return False
    ids = (normalise_nip(party.get("nip")), normalise_regon(party.get("regon")))
    # Every number given must be a company's: another one can be a sole trader's own. A local
    # unit's REGON opens with the nine digits of its company.
    numbers = [number for number in (ids[0], ids[1] and ids[1][:9]) if number]
    if numbers and all(number in known_ids for number in numbers):
        return not may_name_person(fold(head))
    opening = _OPENING.match(fold(head)) or (buyer and _BUYER.match(fold(head)))
    return bool(opening) or fold(head) in _WHOLE_NAMES


def judge(
    party: object, known_ids: Container[str] = (), buyer: bool = False
) -> tuple[Standing, str] | None:
    """What may be stored of ``party`` and its name without contact data; None without a name.

    ``known_ids`` holds the NIP and REGON numbers of companies already stored from KRS.
    """
    if not isinstance(party, Mapping):
        return None
    raw = party.get("name")
    if not isinstance(raw, str) or not raw.strip():
        return None
    name = clean(raw)
    if party.get("natural_person") or party.get("pesel") or not name:
        return Standing.PERSON, ""
    if any(has_pesel(squash(value)) for value in _values(party)):
        return Standing.PERSON, ""
    contact = _NOT_A_NAME.search(name)
    kept = name[: contact.start()] if contact else name
    if not re.search(r"\w", kept):
        return Standing.PERSON, ""
    if _is_entity(kept, party, known_ids, buyer):
        return Standing.ENTITY, kept
    folded = fold(name)
    if _SOLE_TRADER.search(folded) or may_name_person(folded) or len(kept) > _MAX_UNPROVEN:
        return Standing.PERSON, ""
    # Only here, not in _is_entity: a guess at a spelling does not outweigh the proof of an entity,
    # nor take the page from a buyer that opens like an institution.
    institution = buyer and (_OPENING.match(folded) or _BUYER.match(folded))
    # A legal form that proves no single entity above still outweighs the weakest guess, any letter
    # too many.
    has_form = _ANY_POLISH.search(folded) or _PARTNERSHIP_WORD.search(folded)
    if not institution and may_name_miswritten_person(name, extra_letter=not has_form):
        return Standing.PERSON, ""
    kept = _without_address(kept, name[len(kept) :])
    if not re.search(r"\w", kept):
        return Standing.PERSON, ""
    return Standing.UNPROVEN, kept


def register_drop_reason(party: object, registered: bool) -> Reason | None:
    """Why a KRS record is dropped, or None. ``registered``: its legal form is of one entity."""
    if not isinstance(party, Mapping):
        return Reason.MALFORMED
    if party.get("pesel") or any(has_pesel(squash(value)) for value in _values(party)):
        return Reason.PESEL
    name = clean(party.get("name"))
    if not name:
        return Reason.MALFORMED
    if _CONTACT.search(fold(name)):
        return Reason.MIXED
    if registered or _is_entity(name, party, (), False):
        return None
    return Reason.NO_LEGAL_FORM
