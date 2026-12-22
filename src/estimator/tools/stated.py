"""Take a number from the user's own words, never from the model (ADR-0039).

The model points at the words. This code reads the user's whole message around them and
accepts only a few plain forms: `$40`, `40 dollars`, `10 hours`, `two and a half hours`, or
a short answer holding a single number. The words on both sides must also be on a short
list. Everything else is refused, so the model asks the user instead of the app guessing.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal, NamedTuple

type Kind = Literal["money", "hours", "bare", "odd"]

CURRENCY = "$€£¥"
_MONEY = {"dollar", "dollars", "buck", "bucks", "cad", "usd"}
_HOURS = {"hour", "hours", "hr", "hrs", "h"}
_SPELLED = {
    **{"one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6"},
    **{"seven": "7", "eight": "8", "nine": "9", "ten": "10", "eleven": "11", "twelve": "12"},
    **{"thirteen": "13", "fourteen": "14", "fifteen": "15", "sixteen": "16"},
    **{"seventeen": "17", "eighteen": "18", "nineteen": "19", "twenty": "20"},
}
# Number words this code does not work out. They also spoil a number next to them.
_ODD = {
    *("zero", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"),
    *("hundred", "thousand", "million", "grand", "k", "dozen", "couple", "few", "pair"),
    *("half", "halves", "quarter", "quarters", "third", "thirds", "point", "percent", "%"),
}
# Words that join numbers into a range, a sum or a longer amount.
_JOINS = {
    *("to", "or", "and", "a", "an", "of", "plus", "between", "from", "by", "x", "through"),
    *("about", "around", "maybe", "then", "now", "another", "-", "\u2013", "\u2014", "/", ",", "+"),
    *("&", "~", "(", ")", "cent", "cents", *CURRENCY, *_MONEY, *_HOURS),
}
# The words allowed right beside a number. Any other neighbour means "ask".
_STOPS = {".", "!", "?", ";", ":", ",", "(", ")"}
_BEFORE = _STOPS | {
    *(
        "is",
        "was",
        "are",
        "were",
        "it's",
        "its",
        "that's",
        "they're",
        "cost",
        "costs",
        "costing",
        "pay",
        "me",
        "us",
    ),
    *("so", "ok", "okay", "yes"),
    *("at", "use", "say", "charge", "charges", "about", "and", "price", "labour", "labor", "="),
}
_AFTER = _STOPS | {
    *(
        "each",
        "ea",
        "apiece",
        "please",
        "and",
        "of",
        "on",
        "for",
        "from",
        "to",
        "plus",
        "my",
        "cost",
    ),
    *("thanks", "ok", "okay"),
}
_AFTER_HOURS = (_AFTER - {"each", "ea", "apiece", "cost", "plus"}) | {"labour", "labor", "total"}
_AFTER_BARE = _AFTER | {"should", "sounds", "is", "it", "works", "will"}
# Anywhere in the same sentence, these turn a number into something else.
_NEGATED = {"not", "never", "without", "instead", "than", "cannot"}
_CHANGED = {
    *("remove", "subtract", "deduct", "decrease", "bump", "trim", "shave", "take", "change"),
    *("old", "previous", "last", "if"),
    *("add", "more", "extra", "another", "less", "lower", "off", "reduce", "cut", "drop", "knock"),
    *("raise", "increase", "minus", "under", "over", "below", "above", "least", "most", "max"),
}
# Anywhere in the message, these mean that a number in it may be out of date.
_REVISED = {
    *("actually", "correction", "sorry", "wait", "scratch", "rather", "instead", "old"),
    *("previous", "previously", "last", "used", "originally", "before", "was", "were", "now"),
}
_ASIDES = [["call"], ["let"], ["text"], ["send"], ["tell"], ["keep"], ["thanks"]]  # "and call me"
_SINGULAR = {"this", "his", "its", "gas", "thanks", "yes"}  # not plurals, despite the s
_NOT_A_PRICE = {
    *("total", "altogether", "budget", "deposit", "discount", "credit", "refund", "rate"),
    *("both", "all", "everything", "together", "set", "pair", "sides"),
    *("wants", "willing", "offer", "offered", "offers", "hoping"),  # not agreed
}
_AND = {"and", "&", "+", "then"}
_JOINERS = _AND | {",", "(", ")"}
_BREAKS = _JOINERS | {";", ".", "!", "?", "(", ")", "-", "\u2013", "\u2014", "but", "then", "plus"}
_TOKEN = re.compile(
    r"(?P<number>(?<![\w.,])(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?!\w|[.,]\d))"
    r"|(?P<word>[^\W_]+(?:'[a-z]+)?)|(?P<mark>\S)"
)
_ATTACHED = re.compile(r"(?<=\d)(?=(?:hours?|hrs?|h)\b)")
_ASK = "Ask the user to write it plainly, such as "


@dataclass(frozen=True)
class _Token:
    text: str
    start: int
    end: int
    value: Decimal | None
    odd: bool  # numeric, but not a form this code reads

    @property
    def numeric(self) -> bool:
        return self.value is not None or self.odd


@dataclass(frozen=True)
class _Stated:
    """One number in the message, with everything that belongs to it."""

    value: Decimal
    kind: Kind
    first: int
    last: int


def _plain(text: str) -> str:
    text = re.sub(r"\s*\n\s*", " ; ", text.strip())  # a new line is a new statement
    return _ATTACHED.sub(" ", " ".join(text.casefold().replace("\u2019", "'").split()))


def _tokens(message: str) -> list[_Token]:
    found = []
    for m in _TOKEN.finditer(message):
        text = m[0]
        value = None
        if m["number"]:
            value = Decimal(text.replace(",", ""))
        elif text in _SPELLED:
            value = Decimal(_SPELLED[text])
        # Such as 40k, 3rd, 5w30 or a fraction character.
        odd = value is None and (text in _ODD or any(c.isnumeric() for c in text))
        found.append(_Token(text, m.start(), m.end(), value, odd))
    return found


def _read(tokens: list[_Token], at: int) -> _Stated:
    """The number at `at`, with its currency sign or unit."""

    def word(index: int) -> str:
        return tokens[index].text if 0 <= index < len(tokens) else ""

    value = tokens[at].value
    if value is None:
        return _Stated(Decimal(0), "odd", at, at)
    last = at
    for half in (["and", "a", "half"], ["and", "half"]):
        if [word(at + 1 + i) for i in range(len(half))] == half:
            if value != value.to_integral_value():
                return _Stated(value, "odd", at, at)
            value, last = value + Decimal("0.5"), at + len(half)
            break
    signed = bool(word(at - 1)) and word(at - 1) in CURRENCY
    unit = word(last + 1)
    if unit and unit in CURRENCY:  # "40$"
        if signed or (last + 2 < len(tokens) and tokens[last + 2].numeric):
            return _Stated(value, "odd", at, at)
        return _Stated(value, "money", at, last + 1)
    kind: Kind = "bare"
    if signed or unit in _MONEY:
        kind = "odd" if unit in _HOURS else "money"
    elif unit in _HOURS:
        kind = "hours"
    elif unit in ("cent", "cents"):
        kind = "odd"
    return _Stated(
        value, kind, at - 1 if signed else at, last + 1 if unit in _MONEY | _HOURS else last
    )


def _spoiled(tokens: list[_Token], stated: _Stated) -> bool:
    """Whether another number belongs with this one: a range, a sum, minutes."""
    for index, step in ((stated.first - 1, -1), (stated.last + 1, 1)):
        while 0 <= index < len(tokens):
            token = tokens[index]
            if token.numeric:
                other = _read(tokens, index)
                # "$40 and 10 hours" are two separate facts. "$40 and $60" are not.
                if {other.kind, stated.kind} != {"money", "hours"}:
                    return True
                break
            if token.text not in _JOINS:
                break
            index += step
    return False


def _sentence(tokens: list[_Token], stated: _Stated) -> tuple[int, int]:
    ends = {".", "!", "?", ";"}
    first = next((i + 1 for i in range(stated.first - 1, -1, -1) if tokens[i].text in ends), 0)
    last = next(
        (i for i in range(stated.last + 1, len(tokens)) if tokens[i].text in ends), len(tokens)
    )
    return first, last


def _own_end(tokens: list[_Token], stated: _Stated, last: int) -> int:
    """Where the words about this number end: before the clause of the next price or hours."""
    for index in range(stated.last + 1, last):
        if tokens[index].numeric and _read(tokens, index).kind in ("money", "hours"):
            breaks = [i for i in range(stated.last + 1, index) if tokens[i].text in _BREAKS]
            return breaks[-1] if breaks else last
    return last


def _fits(tokens: list[_Token], stated: _Stated, names: frozenset[str]) -> bool:
    """Whether the sentence plainly states this number, and nothing else about it.

    `names` are the words of the line it is for, so "bearing $40" fits a bearing.
    """
    before = tokens[stated.first - 1].text if stated.first else "."
    after = tokens[stated.last + 1].text if stated.last + 1 < len(tokens) else "."
    allowed = {"hours": _AFTER_HOURS, "money": _AFTER, "bare": _AFTER_BARE}[str(stated.kind)]
    everything = [token.text for token in tokens]
    numbers = sum(token.numeric for token in tokens)
    if numbers > 1 and _REVISED & set(everything):
        return False  # "$450. Actually make that $425"
    if any(
        a == "plus" and b != "tax" for a, b in zip(everything, [*everything[1:], ""], strict=True)
    ):
        return False
    if before not in _BEFORE | names or after not in allowed or _spoiled(tokens, stated):
        return False
    first, last = _sentence(tokens, stated)
    if last < len(tokens) and tokens[last].text == "?":
        return False
    words = [token.text for token in tokens[first:last]]
    # "No, 10 hours" corrects a number. "no 10 hours" does not.
    refused = any(
        word in _NEGATED | _CHANGED
        or word.endswith("n't")
        or (word == "no" and words[index + 1 : index + 2] != [","])
        for index, word in enumerate(words)
    )
    if refused:
        return False
    if stated.kind == "hours":
        return not {"side", "sides", "per", "each", "every"} & set(words)
    each = after in ("each", "ea", "apiece")
    if before in ("are", "were", "they're") and not each:
        return False  # one price for several things
    rest = tokens[stated.last + 2 : _own_end(tokens, stated, last)]
    joined = any(
        token.text in ("and", "&", "+", "with")
        and [t.text for t in rest[i + 1 : i + 2]] not in _ASIDES
        for i, token in enumerate(rest)
    )
    # "$48 for the plugs" is a total, unless the line itself is "Brake pads".
    several = "for" in after and any(
        token.numeric or (token.text not in _SINGULAR | names and re.search(r"[^s]s$", token.text))
        for token in rest
    )
    return not (_NOT_A_PRICE & set(words) or several or (after == "for" and joined))


def _find(
    words: str, messages: Sequence[str]
) -> tuple[_Stated, list[_Token], tuple[str, ...], str]:
    """The number, its message as tokens and text, and the user's later messages."""
    quoted = _plain(words).strip(" .,;:!?\"'")
    if not quoted:
        raise ValueError("Quote the user's exact words.")
    pattern = re.compile(r"(?<![\w.,])" + re.escape(quoted) + r"(?!\w|[.,]\d)")
    plain = [_plain(message) for message in messages]
    for position, message in reversed(list(enumerate(plain))):
        match = pattern.search(message)
        if match is None:
            continue
        tokens = _tokens(message)
        inside = [
            index
            for index, token in enumerate(tokens)
            if token.numeric and token.start < match.end() and token.end > match.start()
        ]
        stated: list[_Stated] = []
        for index in inside:
            if not stated or index > stated[-1].last:  # the half in "8 and a half" is read
                stated.append(_read(tokens, index))
        if len(stated) != 1:
            raise ValueError("Quote the words around exactly one number.")
        return stated[0], tokens, tuple(plain[position + 1 :]), message
    raise ValueError("The user did not write those words. Ask them for the number.")


def _short_answer(tokens: list[_Token], stated: _Stated) -> bool:
    """Such as "10", "The kit was 450" or "12 should do it"."""
    numbers = sum(token.numeric for token in tokens)
    return len(tokens) <= 8 and numbers == 1 + (stated.last > stated.first)


def _context(message: str, tokens: list[_Token], stated: _Stated) -> str:
    """The number with a few of the user's words around it, for the quote to show."""
    start, end = _sentence(tokens, stated)
    first, last = max(start, stated.first - 4), min(max(end, stated.last + 1) - 1, stated.last + 3)
    # Never cut "and the brakes" off "10 hours for the clutch and the brakes".
    if {"and", "&", "+"} & {token.text for token in tokens[stated.last + 1 : last + 2]}:
        last = min(_own_end(tokens, stated, max(end, last + 1)) - 1, last + 5)
    return message[tokens[first].start : tokens[last].end]


class About(NamedTuple):
    """What the user was talking about. Text about another price or hours is left out."""

    beside: str  # the words right around the number, with # in its place
    before: tuple[str, ...]  # joined in front, as in "the flywheel and the kit cost $900"
    after: tuple[str, ...]  # joined behind, as in "10 hours for the clutch and brakes"
    sentence: str
    message: str
    coupled: tuple[str, ...]  # those of `before` and `after` joined right to ours by "and"
    replies: tuple[str, ...]  # the user's later messages


def _about(message: str, tokens: list[_Token], stated: _Stated, replies: tuple[str, ...]) -> About:
    clauses: list[tuple[int, int]] = []  # the first and last token of each
    start = 0
    for index in range(len(tokens) + 1):
        inside = stated.first <= index <= stated.last
        if index < len(tokens) and (tokens[index].text not in _BREAKS or inside):
            continue
        if index > start:
            clauses.append((start, index - 1))
        start = index + 1
    ours = next(i for i, (left, right) in enumerate(clauses) if left <= stated.first <= right)
    first, last = _sentence(tokens, stated)

    def text(left: int, right: int) -> str:
        return message[tokens[left].start : tokens[right].end] if left <= right else ""

    def counted(clause: tuple[int, int]) -> bool:
        """Whether a clause has its own price or hours."""
        span = range(clause[0], clause[1] + 1)
        return any(_read(tokens, i).kind in ("money", "hours") for i in span if tokens[i].numeric)

    def joined(step: int, joiners: set[str]) -> tuple[str, ...]:
        """Clauses without a number of their own, joined to ours by "and" or a comma."""
        found, at = [], ours
        while 0 <= at + step < len(clauses) and not counted(clauses[at + step]):
            near, far = sorted((clauses[at], clauses[at + step]))
            between = {token.text for token in tokens[near[1] + 1 : far[0]]}
            if not between <= joiners:
                break
            at += step
            found.append(text(*clauses[at]))
        return tuple(found[::step])

    def coupled(step: int) -> tuple[str, ...]:
        """The next clause, if "and" joins it, as in "the hose, and the kit"."""
        if not joined(step, _JOINERS):
            return ()
        near, far = sorted((clauses[ours], clauses[ours + step]))
        between = {token.text for token in tokens[near[1] + 1 : far[0]]}
        return (text(*clauses[ours + step]),) if between & _AND else ()

    left, right = clauses[ours]
    alone = left == stated.first and right == stated.last  # "Clutch kit and labour, $900"
    others = [c for i, c in enumerate(clauses) if i != ours and not counted(c)]
    beside = f"{text(left, stated.first - 1)} # {text(stated.last + 1, right)}".strip()
    return About(
        beside,
        joined(-1, _JOINERS),
        joined(1, _JOINERS),
        " , ".join([beside, *(text(*c) for c in others if first <= c[0] < last)]),
        " , ".join([beside, *(text(*c) for c in others)]),
        joined(-1, _JOINERS) if alone else (*coupled(-1), *coupled(1)),
        replies,
    )


def _names(line: str) -> frozenset[str]:
    return frozenset(re.findall(r"[a-z]{3,}", line.casefold()))


def stated_price(
    words: str, messages: Sequence[str], line: str = ""
) -> tuple[Decimal, str, bool, About]:
    """A price the user wrote for `line`, their words, whether it is for each, and the topic."""
    stated, tokens, replies, message = _find(words, messages)
    # "2015" is a model year. A price like that needs a currency sign.
    year = 1950 <= stated.value <= 2050 and stated.value == stated.value.to_integral_value()
    plain = stated.kind == "money" or (
        stated.kind == "bare" and not replies and not year and _short_answer(tokens, stated)
    )
    if not plain or not _fits(tokens, stated, _names(line)):
        raise ValueError(f"That is not one clear price for one item. {_ASK}$45.50 each.")
    each = [token.text for token in tokens[stated.last + 1 : stated.last + 2]]
    return (
        stated.value,
        _context(message, tokens, stated),
        each in (["each"], ["ea"], ["apiece"]),
        _about(message, tokens, stated, replies),
    )


def stated_hours(words: str, messages: Sequence[str], line: str = "") -> tuple[Decimal, str, About]:
    """Labour hours the user wrote for `line`, with their words and the topic."""
    stated, tokens, replies, message = _find(words, messages)
    plain = stated.kind == "hours" or (
        stated.kind == "bare" and not replies and _short_answer(tokens, stated)
    )
    if not plain or stated.value > 500 or not _fits(tokens, stated, _names(line)):
        raise ValueError(f"That is not one clear number of hours. {_ASK}8.5 hours.")
    return (
        stated.value,
        _context(message, tokens, stated),
        _about(message, tokens, stated, replies),
    )


def numbers(messages: Sequence[str]) -> set[Decimal]:
    """Every number the user wrote, to tell which quantities they never mentioned."""
    counts = {"pair": Decimal(2), "couple": Decimal(2), "both": Decimal(2), "dozen": Decimal(12)}
    return {
        value
        for message in messages
        for token in _tokens(_plain(message))
        if (value := token.value or counts.get(token.text)) is not None
    }


def times_said(quoted: str, messages: Sequence[str]) -> int:
    """How many messages state this number in these words. "$40" twice can price two lines."""

    def states(message: str) -> bool:
        tokens = _tokens(message)
        spots = [index for index, token in enumerate(tokens) if token.numeric]
        return any(_context(message, tokens, _read(tokens, index)) == quoted for index in spots)

    return sum(states(_plain(message)) for message in messages)
