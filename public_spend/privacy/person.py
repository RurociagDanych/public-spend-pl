"""Find the first name and surname of a person in a party name.

A first name counts when a word beside it can be a surname, in either order. Which words are
surnames is not known here, so every word that is not a trade word counts: when unsure, a name is
taken for a person's. A surname alone or a nickname is not found, and a rarer first name only
beside a word with the ending of a surname.
"""

from __future__ import annotations

import re
import unicodedata
from enum import Enum
from itertools import pairwise
from string import ascii_lowercase

from public_spend.privacy.first_names import ALSO_GENITIVE, FEMALE, MALE
from public_spend.privacy.rare_names import RARE_NAMES
from public_spend.privacy.text import fold
from public_spend.privacy.trade_words import ORDINARY_WORDS, TRADE_WORDS


class Person(Enum):
    """How a person is named. An institution named after a person has the inflected form."""

    NOMINATIVE = 1
    INFLECTED = 2


def _male_cases(name: str) -> set[str]:
    """The genitive and instrumental, which cover the accusative."""
    if name.endswith(("i", "y")):
        stem = name if name.endswith("i") else name[:-1]
        return {f"{stem}ego", f"{name}m"}
    if name.endswith(("a", "e", "o", "u")):
        return set()
    cases = {f"{name}a", f"{name}{'i' if name.endswith(('k', 'g')) else ''}em"}
    if name.endswith("ek"):
        cases |= {f"{name[:-2]}ka", f"{name[:-2]}kiem"}
    if name.endswith("el"):
        cases |= {f"{name[:-2]}la", f"{name[:-2]}lem"}
    return cases


def _female_cases(name: str) -> set[str]:
    """The genitive and accusative; the instrumental folds to the nominative."""
    if not name.endswith("a"):
        return set()
    stem = name[:-1]
    if stem.endswith("i"):
        return {stem, f"{stem}i", f"{stem}e"}
    return {f"{stem}{'i' if stem.endswith(('j', 'k', 'g', 'l')) else 'y'}", f"{stem}e"}


_NOMINATIVE = (FEMALE | MALE) - TRADE_WORDS
_INFLECTED = (
    frozenset().union(*map(_male_cases, MALE), *map(_female_cases, FEMALE)) - TRADE_WORDS
)
_NAMES = _NOMINATIVE | _INFLECTED
# "Stanislawa" is a woman or the genitive of a man, told apart by the surname after it.
_GENITIVE_SURNAME = re.compile(r"(?:ego|i|y|ich|ych|(?<!sk)(?<!ck)(?<!dzk)a)$")
_SURNAME = re.compile(r"(?:sk|ck|dzk)[ia]$|(?:wicz|czyk|czuk|czak|enko|iuk)$")
_WORD = re.compile(r"[^\W\d_]+(?:-[^\W\d_]+)*")
_INITIAL = re.compile(r"(?<![\w.])[a-z]\. ?([^\W\d_]{3,})")
_PATRON = frozenset({"im", "imienia"})
_SAINT = frozenset({"sw", "swietego", "swietej"})
# "Trzeciego Maja" is a date, not a woman.
_MAY = re.compile(r"\b(?:\d+(?:-?go)?|i{1,3}|pierwszego|trzeciego) maja\b")
_TITLES = frozenset({"sw", "swietego", "swietej", "bl", "ks", "gen", "prof", "dr", "kpt", "mjr"})
_LINKS = frozenset({"i"})
# Trade words that are also common surnames.
_ALSO_SURNAME = frozenset(
    "czarna dolna dolny duza duzy gora mala maluch maly mechanik nowa nowy raj rolnik sad stara"
    " stary wola zielony".split()
)
_JOINED = re.compile(r"[^\W\d_]+(?:-[^\W\d_]+)+")
# "J.K. Testowy", but not "P.H. Testex" or "S.C. Testex".
_TWO_INITIALS = re.compile(
    r"(?<![\w.])(?![fpsz]\. ?[abchkoptuw]\.)[a-z]\. ?[a-z]\. ?([^\W\d_]{3,})"
)
# "Testowy J.", but not "Testex s.c." or "Testowo k. Testowa".
_LAST_INITIAL = re.compile(
    r"([^\W\d_]{3,}),? (?!s\. ?[ack]\b|a\. ?s\b)[a-z]\.(?: ?[a-z]\.)?(?: ?([^\W\d_]{2,}))?"
)
_BARE_INITIAL = re.compile(r"(?:[a-z] ([^\W\d_]{3,})|([^\W\d_]{3,}) [a-z])")
# Where a capital follows a small letter: "UslugiJan".
_GLUED = re.compile(r"(?<=[a-zß-öø-ÿąćęłńśźż])(?=[A-ZÀ-ÖØ-ÞĄĆĘŁŃŚŹŻ])")
# Beside a misspelled first name only these endings make a surname, or trade names would match.
_LIKELY_SURNAME = re.compile(r"(?:(?:s|c|dz)k[ia]|wicz|czyk|iak|czak|ek|uk)$")
# Countries and words of trades and consortia, no surname for this search only: in TRADE_WORDS they
# would unmask names. Adjectives such as "wloska" are left out: they are surnames too.
_NEVER_SURNAME = re.compile(
    r"\b(?:polsk[ai]|europejsk[ai]|austria|czechy|deutschland|espana|france|germany|italia|niemcy"
    r"|slowacja|ukraina|inzyniersk[ai]|multimedia|lider(?:a|em)?|konsorcj\w+)\b"
)
# The trade word that stands in for them, so that the words around it do not become neighbours.
_NO_SURNAME = "firma"
# "dla m. Testowo" is a place, "dla M. Testowej" a person: a capital "M." is a place only after the
# words that no person follows.
_PLACE = re.compile(
    r"(?<!\w)((?:(?i:w|we|z|ze|do|od|na|przez|dla|terenie|granicy|granicach|obr[ęe]bie) |k\. ?"
    r"|(?i:gm)\. ?[^\W\d_]+(?:[ -][^\W\d_]+)?, ?)(?=m)"
    r"|(?i:w|we|terenie|granicy|granicach|obr[ęe]bie) )([mM])\."
)
# "w 2027 r. Testowo"; a capital "R." can be the initial of a person.
_YEAR = re.compile(r"(?<!\d)(\d{4} ?r)\.")
# Stands in for an ordinary word: no first name, but still a possible surname beside one.
_NO_FIRST_NAME = "slowo"


def _words(folded: str) -> list[str]:
    words = []
    for word in _WORD.findall(folded):
        parts = word.split("-")
        # "Anna-Maria" is two first names, "Jan-Pol" is one invented word.
        words += parts if all(part in _NAMES for part in parts) else [word]
    return words


def _is_free(word: str) -> bool:
    """True when the word can be a surname."""
    return len(word) > 2 and word not in _NAMES and TRADE_WORDS.isdisjoint(word.split("-"))


def _has_surname(words: list[str], at: int) -> bool:
    """Look left and right over further first names and "and"; two first names are enough."""
    for step in (-1, 1):
        place = at + step
        while 0 <= place < len(words) and (words[place] in _LINKS or words[place] in _NAMES):
            if words[place] in _NAMES:
                return True
            place += step
        if 0 <= place < len(words) and _is_free(words[place]):
            return True
    return any(_SURNAME.search(word) and _is_free(word) for word in words)


def find_person(folded: str) -> Person | None:
    """How folded text names a person, or None.

    A patron written after "im." is no person of the party. Without "im." the caller decides what
    the inflected form means.
    """
    folded = _MAY.sub(" ", folded)
    words = _words(folded)
    found = None
    patron = False
    for at, word in enumerate(words):
        if word in _PATRON:
            patron = True
            continue
        if word not in _NAMES or (at and words[at - 1] in _SAINT):
            continue
        before = [w for w in words[:at] if w not in _TITLES][-1:]
        after = words[at + 1] if at + 1 < len(words) else ""
        # The surname of a patron can be spelled like a first name: "im. Wincentego Pola".
        if patron and (word in _INFLECTED or before[0] in _PATRON | _INFLECTED):
            continue
        if not _has_surname(words, at):
            continue
        if word in _NOMINATIVE and not (word in ALSO_GENITIVE and _GENITIVE_SURNAME.search(after)):
            return Person.NOMINATIVE
        found = Person.INFLECTED
    initials = [match[1] for match in _INITIAL.finditer(folded)]
    if not patron and any(_is_free(word) or word in _NAMES for word in initials):
        return Person.INFLECTED
    if _rare_name_and_surname(words):
        return Person.INFLECTED
    return found


def _without_ordinary(match: re.Match[str]) -> str:
    """Replace "sali" and "SALI"; "Stan" is written like a first name and stays."""
    word = match[0]
    ordinary = fold(word) in ORDINARY_WORDS and (word.islower() or word.isupper())
    return _NO_FIRST_NAME if ordinary else word


def title_names_person(title: str) -> bool:
    """The search for the title of an order.

    Takes the text before folding: capitals tell a name from an ordinary word.
    """
    # Without its dot a letter is no initial, but still parts the words around it.
    text = _YEAR.sub(r"\1 ", _PLACE.sub(r"\1\2 ", title))
    return find_person(fold(_WORD.sub(_without_ordinary, text))) is not None


def _rare_name_and_surname(words: list[str]) -> bool:
    """Two or three words that say nothing of a trade: a rarer first name and a likely surname."""
    if not 2 <= len(words) <= 3 or not all(map(_is_free, words)):
        return False
    surnames = [at for at, word in enumerate(words) if _SURNAME.search(word)]
    return any(word in RARE_NAMES and surnames not in ([], [at]) for at, word in enumerate(words))


def _split_joined(match: re.Match[str]) -> str:
    """Split "Budowlane-Jan" and "Testowy-Uslugi"; "Jan-Pol" and double surnames stay whole."""
    parts = match[0].split("-")
    if not TRADE_WORDS.isdisjoint(parts):
        return " ".join(parts)
    return match[0]


def _beside_joined(folded: str) -> bool:
    """True for "Testex-Jan Testowy": a first name at the edge of a joined word, then a surname."""
    words = _WORD.findall(folded)
    for at, word in enumerate(words):
        parts = word.split("-")
        if len(parts) < 2 or not TRADE_WORDS.isdisjoint(parts):
            continue
        after = words[at + 1] if at + 1 < len(words) else ""
        before = words[at - 1] if at else ""
        if (parts[-1] in _NOMINATIVE and _is_free(after)) or (
            parts[0] in _NOMINATIVE and _is_free(before)
        ):
            return True
    return False


def may_name_person(folded: str) -> bool:
    """The wider search, for a party that nothing proves to be an entity: when unsure, True."""
    letters = filter(str.isalpha, folded)
    if not all(unicodedata.name(letter, "").startswith("LATIN") for letter in letters):
        # The name lists are in Latin letters, and a look-alike letter hides a name from them.
        return True
    if _BARE_INITIAL.fullmatch(folded) and any(map(_is_free, folded.split())):
        return True
    if any(_is_free(match[1]) for match in _TWO_INITIALS.finditer(folded)):
        return True
    for match in _LAST_INITIAL.finditer(folded):
        known = _is_free(match[1]) or match[1] in _NAMES
        if known and (match[2] is None or not _is_free(match[2])):
            return True
    if _beside_joined(folded):
        return True
    text = _JOINED.sub(_split_joined, _MAY.sub(" ", folded))
    if find_person(folded) or find_person(text):
        return True
    words = _words(text)
    if not _PATRON.isdisjoint(words):
        return False
    for at, word in enumerate(words):
        if word not in _NOMINATIVE or (at and words[at - 1] in _SAINT):
            continue
        # The surname can stand apart from the first name: "Testak Uslugi Budowlane Jan".
        if any(_is_free(other) for other in words):
            return True
        near = {words[0], words[-1], *words[max(at - 1, 0) : at + 2]}
        if near & _ALSO_SURNAME:
            return True
    return False


def _unglue(match: re.Match[str]) -> str:
    """Split "UslugiJan" and drop parts under three letters: the "i" of "iTestex" is no initial."""
    parts = _GLUED.split(match[0])
    if len(parts) == 1 or fold(match[0]) in TRADE_WORDS:
        return match[0]
    return " ".join(part for part in parts if len(part) > 2)


def _is_misspelled_name(word: str, extra_letter: bool) -> bool:
    """True when one letter doubled, left out or swapped with the next one hides a first name.

    With ``extra_letter`` any one letter too many counts, not only a doubled one.
    """
    if len(word) < 5 or not _is_free(word):
        return False
    if extra_letter and any(word[:at] + word[at + 1 :] in _NOMINATIVE for at in range(len(word))):
        return True
    pairs = [(word[:at], word[at], word[at + 1], word[at + 2 :]) for at in range(len(word) - 1)]
    return (
        any(a == b and head + a + tail in _NOMINATIVE for head, a, b, tail in pairs)
        or any(head + b + a + tail in _NOMINATIVE for head, a, b, tail in pairs)
        or any(
            word[:at] + letter + word[at:] in _NOMINATIVE
            for at in range(len(word) + 1)
            for letter in ascii_lowercase
        )
    )


def _is_likely_surname(word: str) -> bool:
    return _is_free(word) and any(
        len(part) > 5 and _LIKELY_SURNAME.search(part) for part in word.split("-")
    )


def may_name_miswritten_person(name: str, extra_letter: bool) -> bool:
    """The wider search for a first name glued to another word or with one letter wrong.

    Takes the text before folding: only a capital after a small letter shows where words are glued.
    """
    apart = _WORD.sub(_unglue, name)
    folded = _NEVER_SURNAME.sub(_NO_SURNAME, fold(apart))
    if apart != name and may_name_person(folded):
        return True
    words = _words(_JOINED.sub(_split_joined, folded))
    return any(
        (_is_likely_surname(right) and _is_misspelled_name(left, extra_letter))
        or (_is_likely_surname(left) and _is_misspelled_name(right, extra_letter))
        for left, right in pairwise(words)
    )
