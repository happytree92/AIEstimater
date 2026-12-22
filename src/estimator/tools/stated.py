"""Take a number from the user's own words, never from the model (ADR-0039).

The model points at the words. This code reads the user's whole message around them and
accepts only a few plain forms: `$40`, `40 dollars`, `10 hours`, `two and a half hours`, or
a short answer holding a single number. Everything else is refused, so the model asks the
user instead of the app guessing. New wording is refused until it is added on purpose.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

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
_BEFORE = {  # "not 10 hours", "under $40", "at least 8 hours"
    *("not", "never", "no", "isn't", "wasn't", "don't", "doesn't", "can't", "won't", "than"),
    *("under", "over", "below", "above", "least", "most", "max", "minus", "without"),
}
_AFTER = {"off", "less", "more", "extra", "discount", "discounted", "total", "altogether", "each"}
_ANSWER = {  # what may follow a lone number in a short answer
    *(".", "!", ",", "please", "each", "for", "should", "sounds", "is", "it", "ok", "okay"),
    *("thanks", "works", "will"),
}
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
    """Whether other words change the number: a range, a sum, minutes, "not", "off"."""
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
    before = {token.text for token in tokens[max(0, stated.first - 3) : stated.first]}
    after = [token.text for token in tokens[stated.last + 1 : stated.last + 4]]
    if before & _BEFORE or (after and after[0] in _AFTER - {"each"}):
        return True
    if stated.kind == "money" and after:
        # An hourly rate, or one price for several.
        rate = after[0] in ("per", "/", "an", "a") and bool(set(after[1:2]) & _HOURS)
        several = after[0] == "for" and bool({"both", "all", "set", "two", "pair"} & set(after))
        counted = after[0] == "for" and any(t.numeric for t in tokens[stated.last + 2 :][:1])
        return rate or several or counted
    return False


def _find(words: str, messages: Sequence[str]) -> tuple[_Stated, list[_Token], bool, str]:
    quoted = _plain(words).strip(" .,;:!?\"'")
    if not quoted:
        raise ValueError("Quote the user's exact words.")
    pattern = re.compile(r"(?<![\w.,])" + re.escape(quoted) + r"(?!\w|[.,]\d)")
    for position, message in reversed(list(enumerate(map(_plain, messages)))):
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
        return stated[0], tokens, position == len(messages) - 1, message
    raise ValueError("The user did not write those words. Ask them for the number.")


def _short_answer(tokens: list[_Token], stated: _Stated) -> bool:
    """Such as "10", "The kit was 450" or "12 should do it"."""
    after = tokens[stated.last + 1].text if stated.last + 1 < len(tokens) else "."
    before = tokens[stated.first - 1].text if stated.first else ""
    return (
        len(tokens) <= 8
        and sum(token.numeric for token in tokens) == 1 + (stated.last > stated.first)
        and after in _ANSWER
        and before not in ("-", "/", "#", ".", ",")
    )


def _context(message: str, tokens: list[_Token], stated: _Stated) -> str:
    """The number with a few of the user's words around it, for the quote to show."""
    first, last = max(0, stated.first - 4), min(len(tokens) - 1, stated.last + 3)
    return message[tokens[first].start : tokens[last].end]


def stated_price(words: str, messages: Sequence[str]) -> tuple[Decimal, str]:
    """A price the user wrote, with their words. Raises ValueError."""
    stated, tokens, latest, message = _find(words, messages)
    # "2015" is a model year. A price like that needs a currency sign.
    year = 1950 <= stated.value <= 2050 and stated.value == stated.value.to_integral_value()
    plain = stated.kind == "money" or (
        stated.kind == "bare" and latest and not year and _short_answer(tokens, stated)
    )
    if not plain or _spoiled(tokens, stated):
        raise ValueError(f"That is not one clear price for one item. {_ASK}$45.50 each.")
    return stated.value, _context(message, tokens, stated)


def stated_hours(words: str, messages: Sequence[str]) -> tuple[Decimal, str]:
    """Labour hours the user wrote, with their words. Raises ValueError."""
    stated, tokens, latest, message = _find(words, messages)
    plain = stated.kind == "hours" or (
        stated.kind == "bare" and latest and _short_answer(tokens, stated)
    )
    if not plain or stated.value > 500 or _spoiled(tokens, stated):
        raise ValueError(f"That is not one clear number of hours. {_ASK}8.5 hours.")
    return stated.value, _context(message, tokens, stated)
