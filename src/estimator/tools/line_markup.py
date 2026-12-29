"""Read a markup for one line from the owner's words (ADR-0050, change 3.2).

The counterpart of `rate_words`, which reads one for the whole quote and refuses whatever may be
about one line. This takes it only if the words, or the question that they answer, name exactly one
line. Two possible lines, a condition or an unknown wording take nothing, and the chat asks. A new
wording is added as a statement, never as an exception. No I/O.
"""

import re
from collections.abc import Iterator, Mapping, Sequence
from decimal import Decimal
from functools import lru_cache
from typing import NamedTuple

from estimator.tools.items import WORD, known_as, word_set
from estimator.tools.owner_words import RefusedError, message_of, where
from estimator.tools.render import NOTHING_SIMILAR, START
from estimator.workspace.documents import Entry

_SIGN = "\0"  # each number is written as this sign, once for each letter of it
_N = rf"{_SIGN}+"
_P = r" ?(?:%|(?:percent|pct|per cent)\b)"
_BY = r"(?:(?:the|my|our|your|an?) )?"
_USUAL = r"(?:usual|normal|regular|standard)"
_MARKUP = r"mark[ -]?up"
_OWN = rf"{_BY}(?:{_USUAL} )?{_MARKUP}"
_SIZE = rf"(?:an? )?(?P<number>{_N})(?:{_P})?"  # beside the word "markup"
_PERCENT = rf"(?:an? )?(?P<number>{_N}){_P}"
_IS = r"(?: ?[:=] ?|'s | (?:(?:is|at|of|to|should be|will be) )?)"
_GIVE = (
    r"(?:(?:use|put|make|charge|say|do|go with|let's (?:use|do|say)|(?:we|i) (?:charge|use)"
    r"|it'?s|it is|should be|just|only) )*"
)
_CHANGE = r"(?:change|set|put|make) "
_ITEM = r"(?P<item>[a-z][a-z0-9' /-]*?)"
_ON = rf"(?: (?:on|for) {_ITEM})?"
_COST = r"(?:my |our )?cost"
_START = (
    r"(?:(?:yes|yeah|yea|yep|ok|okay|sure|please|just|actually|sorry"
    r"|(?:can|could|will|would) you) )*"
)
_END = r"(?: (?:please|pls|thanks|thank you|thx|then|too|instead))*"
_BACK = r"(?:(?:go |put it )?back to )?"


def _patterns(*patterns: str) -> tuple[re.Pattern[str], ...]:
    return tuple(re.compile(f"{_START}{pattern}{_END}") for pattern in patterns)


_WITH_MARKUP = _patterns(
    rf"{_GIVE}(?:{_BY}{_USUAL} )?{_SIZE} {_OWN}{_ON}",  # "10% markup on the machine shop"
    rf"{_GIVE}{_OWN}{_ON}{_IS}{_SIZE}",
    rf"{_CHANGE}{_OWN}{_ON} (?:to|at) {_SIZE}",
    rf"mark {_ITEM} up (?:by )?{_SIZE}",
    rf"mark up {_ITEM} (?:by )?{_SIZE}",
    rf"{_GIVE}{_ITEM}(?: ?:)? (?:(?:gets?|has|at|is|with|needs|takes) )?{_SIZE} {_OWN}",
    rf"(?:{_CHANGE})?{_ITEM} {_MARKUP}{_IS}{_SIZE}",
)
_WITH_PERCENT = _patterns(
    rf"{_GIVE}{_PERCENT} (?:on|for) {_ITEM}",  # "put 10% on the machine shop"
    rf"{_GIVE}{_PERCENT} over {_COST}{_ON}",
    rf"{_GIVE}{_COST} plus {_PERCENT}{_ON}",
    rf"{_ITEM} (?:is|at|gets) {_COST} plus {_PERCENT}",
)
_BACK_TO_USUAL = _patterns(
    rf"{_GIVE}{_BACK}{_BY}{_USUAL} {_MARKUP}{_ON}",
    rf"{_GIVE}{_BY}same {_MARKUP} as (?:the rest|everything else|the parts) (?:on|for) {_ITEM}",
    rf"(?:{_CHANGE})?{_ITEM} (?:gets|at|to|back to|back at) {_BY}{_USUAL} {_MARKUP}",
    rf"mark {_ITEM} up as usual",
)
# Only as the whole answer to a question about the markup of one line.
_ALONE = _patterns(
    rf"(?:(?:make|call) it )?{_GIVE}(?P<number>{_N})(?:{_P})?", rf"{_GIVE}{_BY}{_USUAL}(?: one)?"
)

_SENTENCE = re.compile(r"[.!?;]+")
_CUT = re.compile(
    r"[,;.!?]+(?: *(?:and|but|then)\b)?|\b(?:and|but|then|also)\b|&"
    # "Machine shop 1400 mark it up 10%", "machine shop 1400 with a 10% markup"
    rf"|(?<={_SIGN}) (?=mark )|(?<={_SIGN}) (?:with|w/|at) (?=(?:an? )?{_SIGN})"
)
_POLITE = re.compile(
    r"(?:yes|yeah|yea|yep|ok|okay|sure|please|pls|thanks|thank you|thx|no|nope|actually|sorry)"
)
_ASKS_US = re.compile(r"\s*(?:can|could|will|would) you\b")
# Anywhere in the sentence these may turn the markup around, or leave it open.
_TURNS = re.compile(
    r"\b(?:if|unless|until|when|not|never|\w+n'?t|cannot|no|nope|or|except|maybe|might|may|whether"
    r"|wait|sorry|actually|scratch|forget|instead|without|skip|less|more|another|extra|both|them)\b"
)
_CORRECTED = re.compile(
    r"\s*(?:no|nope|wait|actually|sorry|scratch|never|unless|only if|if|but|make that|or|i mean)\b"
)
# "Machine shop 1540, that has 10% markup" says that it is in there already.
_HAS_IT = re.compile(r"(?:it|that|this)(?:'s| is| has| was| comes)\b")
_IT = {"it", "that", "this", "that one", "this one", "that line", "this line"}
# Beside an item: what it costs. They name no other item.
_OF_PRICE = word_set(
    "a an the my our is are it it's its for of at to will be should was came takes take cost costs "
    "charge charges charged charging wants want asks quoted bill billed bills price pay paid i me "
    "us we runs run them they do did"
)
# In "the machine shop bill" these name nothing. A quote for a shop is full of "shop" and "work".
_FILLS = word_set("the my our his her their a an for shop work job line bill invoice part outside")


class LineMarkup(NamedTuple):
    """The markup that the owner gave for one line. No percentage means the usual one again."""

    line: str
    percent: Decimal | None
    places: frozenset[int]  # which number in the message
    words: str  # the whole sentence around it, for the owner to see
    start: int
    end: int


class _Statement(NamedTuple):
    start: int
    end: int
    sentence: int
    is_joined: bool  # to the one before, by "and"


class _Found(NamedTuple):
    item: str  # what it names, or empty
    number: tuple[int, int] | None
    has_unit: bool
    is_alone: bool


def read_line_markup(
    words: str,
    said: str,
    reply: str,
    line: Entry,
    lines: Sequence[Entry],
    taken: Mapping[int, str],
) -> LineMarkup:
    """The markup for this line in the owner's latest message. Raises RefusedError.

    `words` are those that the AI quotes from it. `reply` is what the chat said before.
    """
    if not (spots := where(words, message_of(said).text)):
        raise RefusedError(
            "The user did not write those words in the latest message. Quote them exactly, or ask."
        )
    for one in line_markups(said, reply, lines, taken):
        if one.line == line.line_id and any(one.start < e and one.end > s for s, e in spots):
            return one
    raise RefusedError(
        "The user's words don't say plainly that one markup is for this line. If the same message "
        "has its cost, set that first and try again. Otherwise ask, as your only question: "
        f"\u201cWhat markup on {line.description}?\u201d"
    )


def line_markups(
    said: str, reply: str, lines: Sequence[Entry], taken: Mapping[int, str]
) -> list[LineMarkup]:
    """Every markup for one line in a message. `taken` has the line that uses each number."""
    message = message_of(said)
    if not re.search(rf"{_MARKUP}|%|percent|pct|\bmark\b|{_USUAL}", f"{message.text} {reply}"):
        return []
    can_have = [line for line in lines if line.kind not in ("labour", "customer_supplied")]
    return _Reader(said, reply, can_have, taken).found()


class _Reader:
    def __init__(
        self, said: str, reply: str, lines: Sequence[Entry], taken: Mapping[int, str]
    ) -> None:
        self.message = message_of(said)
        self.text = self.message.text
        self.signs = self.text
        for one in self.message.amounts:
            size = one.end - one.start
            self.signs = f"{self.signs[: one.start]}{_SIGN * size}{self.signs[one.end :]}"
        self.names = tuple((line.line_id, line.description) for line in lines)
        self.taken = taken
        self.statements = list(self._statements())
        self.reply = reply

    def found(self) -> list[LineMarkup]:
        by_line: dict[str, list[LineMarkup]] = {}
        for at, own in enumerate(self.statements):
            if (what := _read(self.signs[own.start : own.end])) is None:
                continue
            line = self._line(at, what)
            percent, places = self._percent(own, what)
            if line and (places or what.number is None) and self._is_plain(own):
                words = self._sentence(own)
                one = LineMarkup(line, percent, places, words, own.start, own.end)
                by_line.setdefault(line, []).append(one)
        # "10% on the machine shop, 12% on the machine shop" is asked about.
        return [several[0] for several in by_line.values() if len(several) == 1]

    # --- The message ---------------------------------------------------------------

    def _statements(self) -> Iterator[_Statement]:
        start = sentence = 0
        is_joined = False
        cuts = [found.span() for found in _CUT.finditer(self.signs)]
        for left, right in [*cuts, (len(self.signs), len(self.signs))]:
            part, link = self.signs[start:left], self.signs[left:right]
            begin, end = start + len(part) - len(part.lstrip()), start + len(part.rstrip())
            if begin < end:
                yield _Statement(begin, end, sentence, is_joined)
                is_joined = False
            is_joined = is_joined or link.endswith(("and", "&"))
            sentence += bool(_SENTENCE.search(link))
            start = right

    def _sentence(self, own: _Statement) -> str:
        start, end = self._span(own.sentence)
        return self.text[start:end].strip()

    def _span(self, sentence: int) -> tuple[int, int]:
        inside = [one for one in self.statements if one.sentence == sentence]
        return (inside[0].start, inside[-1].end) if inside else (0, 0)

    def _is_plain(self, own: _Statement) -> bool:
        """Whether nothing around the statement may turn it around."""
        start, end = self._span(own.sentence)
        inside = [one for one in self.statements if one.sentence == own.sentence]
        for one in inside:  # "No, 10% on the machine shop"
            if one is own or not _POLITE.fullmatch(self.signs[one.start : one.end]):
                break
            start = one.end
        around = f"{self.signs[start : own.start]} , {self.signs[own.end : end]}"
        asks = self.text[end:].lstrip().startswith("?")
        if _TURNS.search(around) or (asks and not _ASKS_US.match(self.text, own.start)):
            return False
        after = self._span(own.sentence + 1)
        return not (after[1] and _CORRECTED.match(self.text, after[0]))

    def _percent(self, own: _Statement, what: _Found) -> tuple[Decimal | None, frozenset[int]]:
        """The percentage and its place. No place if it can't be a markup."""
        if what.number is None:
            return None, frozenset()
        start = own.start + what.number[0]
        place = self.message.place.get(start)
        amount = None if place is None else self.message.amounts[place]
        if amount is None or place is None or amount.end != own.start + what.number[1]:
            return None, frozenset()
        value = amount.written
        # Without a unit, 1.4 is a factor and 1400 a price. An answer of 130 % may be 130 % of cost.
        most = 100 if what.is_alone or not what.has_unit else 1000
        fits = (
            value is not None
            and amount.kind == "bare"
            and not amount.each
            and value == round(value, 4)
            and (0 if what.has_unit else 10) <= value <= most
        )
        return (value, frozenset({place})) if fits else (None, frozenset())

    # --- Which line ------------------------------------------------------------------

    def _line(self, at: int, what: _Found) -> str | None:
        """The one line that this statement is for."""
        if what.item and what.item not in _IT:
            line = _named(what.item, self.names)
            return None if line is None or self._is_listed(at) else line
        if not what.is_alone and (line := self._line_before(at, is_it=bool(what.item))):
            return line
        others = [one for one in self.statements if one is not self.statements[at]]
        if any(not _POLITE.fullmatch(self.signs[one.start : one.end]) for one in others):
            return None
        asked, only_percent = _asked_line(self.reply, self.names)
        return None if only_percent and what.number and not what.has_unit else asked

    def _is_listed(self, at: int) -> bool:
        """Whether other items share the number: "10% on the machine shop and the welding"."""
        own = self.statements[at]
        for other, link in (
            *((self.statements[at - 1], own) for _ in range(at > 0)),
            *((one, one) for one in self.statements[at + 1 : at + 2]),
        ):
            said = self.signs[other.start : other.end]
            if other.sentence != own.sentence or _SIGN in said or _POLITE.fullmatch(said):
                continue
            if link.is_joined or self._lines_in(other):
                return True
        return False

    def _line_before(self, at: int, *, is_it: bool) -> str | None:
        """The line of "machine shop 1400, mark it up 10%".

        "It" may also reach into the sentence before. The sentence must name no other line.
        """
        before = [
            one
            for one in self.statements[:at]
            if not _POLITE.fullmatch(self.signs[one.start : one.end])
        ]
        if not before:
            return None
        own, last = self.statements[at], before[-1]
        if _HAS_IT.match(self.signs, own.start, own.end):
            return None
        if own.sentence - last.sentence > (1 if is_it else 0):
            return None
        if not is_it and re.search(rf"\b{_MARKUP}\b", self.reply.casefold()):
            return None  # it may be the answer to that
        if (line := self._line_of(last)) is None:
            return None
        named = {
            found
            for one in before
            if one.sentence == last.sentence
            for found in (self._lines_in(one) | {self._line_of(one)}) - {None}
        }
        return line if named == {line} else None

    def _line_of(self, statement: _Statement) -> str | None:
        """The line whose price this is: by its name, or because it uses the number."""
        said = self.signs[statement.start : statement.end]
        words = [word for word in re.findall(r"[a-z0-9']+", said) if word not in _OF_PRICE]
        if words:
            return _named(" ".join(words), self.names)
        users = {
            self.taken[place]
            for place, one in enumerate(self.message.amounts)
            if place in self.taken and statement.start <= one.start < statement.end
        }
        return next(iter(users)) if len(users) == 1 else None

    def _lines_in(self, statement: _Statement) -> set[str | None]:
        """Every line that any of these words may name."""
        said = self.signs[statement.start : statement.end]
        found: set[str | None] = set()
        for word in WORD.findall(said):
            if word not in _FILLS and word not in _OF_PRICE:
                found |= _fitting(word, self.names)
        return found


def _read(statement: str) -> _Found | None:
    """What a statement says of a markup, or None if this file doesn't know it."""
    for pattern in (*_WITH_MARKUP, *_WITH_PERCENT, *_BACK_TO_USUAL, *_ALONE):
        if match := pattern.fullmatch(statement):
            groups = match.groupdict()
            number = match.span("number") if groups.get("number") else None
            has_unit = number is not None and bool(re.match(_P, statement[number[1] :]))
            return _Found(groups.get("item") or "", number, has_unit, pattern in _ALONE)
    return None


# --- What the chat asked --------------------------------------------------------------------------

_ASKS = word_set(
    "what what's which how much percent percentage is are should would do does you want i we me "
    "use charge put add apply set on for to at the your a an of with this quote estimate still "
    "needs need please so now have"
)
_OTHER_RATE = re.compile(r"\b(?:tax|rate|hourly|labou?r)\b")
_ASKS_MORE = re.compile(r"\b(?:needs?|price|costs?|hours?|charge|tell)\b")


def _asked_line(reply: str, names: _Names) -> tuple[str | None, bool]:
    """The line whose markup the reply asks for, and whether a bare number may answer more.

    It must be the last thing that the reply says, and the only question.
    """
    prose = reply.replace("\u2019", "'").replace(NOTHING_SIMILAR, "")
    prose = prose.casefold().partition(START.casefold())[0]
    said = [one.strip() for one in re.split(r"(?<=[.!?])\s|\n", prose) if one.strip()]
    if not said:
        return None, False
    *others, last = said
    asks = re.search(rf"\b{_MARKUP}\b", last) and (last.endswith("?") or "need" in last)
    beside = " ".join(others)
    if not asks or "?" in beside or _OTHER_RATE.search(last):
        return None, False
    if re.search(rf"\b{_MARKUP}\b|\d", beside) or _OTHER_RATE.search(beside):
        return None, False
    if re.search(r"\band\b", last):  # it may ask for two
        return None, False
    rest = re.findall(r"[a-z0-9']+", re.sub(rf"\b{_MARKUP}\b", " ", last))
    item = " ".join(word for word in rest if word not in _ASKS)
    return _named(item, names), bool(_ASKS_MORE.search(beside))


# --- Names --------------------------------------------------------------------------------

type _Names = tuple[tuple[str, str], ...]


def _root(word: str) -> str:
    """ "Machine" for "machining", "weld" for "welding"."""
    root = re.sub(r"(?:ing|ed|es|e|s)$", "", word)
    return root if len(root) > 2 else word


@lru_cache(maxsize=1024)
def _words(description: str) -> frozenset[str]:
    words = WORD.findall(description.casefold())
    return frozenset(_root(form) for word in words for form in (word, known_as(word)))


@lru_cache(maxsize=1024)
def _fitting(word: str, names: _Names) -> frozenset[str]:
    """The lines with this word in their name."""
    forms = {_root(word), _root(known_as(word))}
    return frozenset(line for line, name in names if forms & _words(name))


def _named(item: str, names: _Names) -> str | None:
    """The one line that has every word of the item in its name."""
    words = [word for word in WORD.findall(item) if word not in _FILLS]
    if not words:
        return None
    lines = frozenset.intersection(*(_fitting(word, names) for word in words))
    return next(iter(lines)) if len(lines) == 1 else None
