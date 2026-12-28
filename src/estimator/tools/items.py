"""Whether two names are the same item, so that a price never lands on another part (ADR-0042).

The AI picks a record from the parts list or a past job. `same_item` can only reject the pick.
"""

import re

from estimator.workspace.terms import ALIASES


def word_set(words: str) -> frozenset[str]:
    return frozenset(words.split())


# Words that say what is done or paid, not which item it is.
_PLAIN = word_set(
    "the and for from with new our your this that each per one all any some job jobs labor "
    "work service replace replacing replacement install installed installation remove removal "
    "repair change price cost part parts item shop hour hours not sold his her its are was"
) | {"labour"}
WORD = re.compile(r"long tubes?\b|[a-z0-9]+(?:'[a-z]+)?")
_HOLDERS = {"kit", "set", "assembly", "pack"}  # a clutch kit is a clutch, not a kind of kit
_OTHER_NAMES = (("throwout", "release"), ("throw out", "release"), ("input shaft", "pilot"))
_SIDES = (
    *(("front", "rear"), ("left", "right"), ("upper", "lower"), ("inner", "outer")),
    *(("driver", "passenger"), ("intake", "exhaust")),
)


def stem(word: str) -> str:
    """The word without its plural or "'s", so that "pads" is "pad"."""
    word = word.removesuffix("'s")
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 4 and word.endswith(("ches", "shes", "sses", "xes")):
        return word[:-2]
    return word[:-1] if len(word) > 3 and word.endswith("s") and not word.endswith("ss") else word


def known_as(word: str) -> str:
    """The word that names an item, however it is said: "cams" is the camshaft."""
    return stem(ALIASES.get(word, word))


def _in_order(text: str) -> list[str]:
    words = WORD.findall(text.casefold())
    named = (word for word in words if len(word) > 2 and not word[0].isdigit())
    return [known_as(word) for word in named if word not in _PLAIN]


def names(text: str) -> set[str]:
    """The words that name an item, such as {"clutch", "kit"}."""
    return set(_in_order(text))


def opposite(one: set[str], other: set[str]) -> bool:
    """Whether one is for the front and the other for the rear, or the like."""
    sides = [({*pair} & one, {*pair} & other) for pair in _SIDES]
    return any(here and there and not here & there for here, there in sides)


def _phrases(text: str) -> list[list[str]]:
    """The items in a name. "Clutch kit with release bearing" is a clutch, and a bearing."""
    text = " ".join(text.casefold().split())
    for name, usual in _OTHER_NAMES:
        text = text.replace(name, usual)
    found = [_in_order(part) for part in re.split(r"[,;()]|\b(?:with|includes|for|sold)\b", text)]
    return [[w for w in words if w not in _HOLDERS] or words for words in found if words]


def called(words: set[str], description: str) -> int:
    """How well these words fit the item itself: 2 for its own noun, 1 for another word of it.

    "Bearing" is the pilot bearing, and not the clutch kit with one in the box.
    """
    first = next(iter(_phrases(description)), [])
    if first and (first[-1] in words or any(len(w) > 4 and first[-1].endswith(w) for w in words)):
        return 2  # "cooler" is the intercooler too
    return int(not words.isdisjoint(first))


def _code(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.casefold())


def _noun(phrase: list[str]) -> str:
    """The last word, which says what it is. A type behind it doesn't: "Headlight bulb H11"."""
    named = [word for word in phrase if not any(c.isdigit() for c in word)]
    return (named or phrase)[-1]


def noun(text: str) -> str:
    """The word that says what an item is, or nothing: "belt" for "Drive belt, heavy duty"."""
    return next((_noun(phrase) for phrase in _phrases(text)), "")


def every_word(text: str) -> set[str]:
    """All words of a name, also the short ones and the numbers: "Headlight bulb H7"."""
    words = {known_as(word) for word in WORD.findall(text.casefold())}
    return words - _PLAIN - _HOLDERS - {"a", "an", "of", "x"}


def same_noun(one: str, other: str) -> bool:
    """Whether both names end in the same word: a belt is no belt clip. An empty name can be all."""
    nouns = [_noun(phrases[0]) for phrases in map(_phrases, (one, other)) if phrases]
    return len(set(nouns)) < 2


def same_item(called: str, *record: str) -> bool:
    """Whether the shop's record, its name and its part numbers, can be the item called this.

    English names an item last: a clutch cable is a cable, and flywheel bolts are bolts. So the
    last word must be the same, and a word before it too if both have one: a drive belt is no
    timing belt.
    """
    codes = {_code(text) for text in record if any(c.isdigit() for c in text)}
    if any(len(code) > 3 and code in _code(called) for code in codes):
        return True
    wanted = next(iter(_phrases(called)), None)
    if wanted is None or opposite(names(called), names(" ".join(record))):
        return False
    for phrase in (phrase for text in record for phrase in _phrases(text)):
        shared = set(wanted) & set(phrase)
        enough = min(2, len(set(wanted)), len(set(phrase)))
        if _noun(wanted) == _noun(phrase) and len(shared) >= enough:
            return True
    return False
