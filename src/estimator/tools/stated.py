"""Take a number from the user's own words, never from the model.

The model points at the words. This code checks that the user really wrote them, that
nothing around them changes the number, and reads the number itself. Anything unusual is
refused, so the model asks the user for digits instead of the app guessing.
"""

import re
from collections.abc import Sequence
from decimal import Decimal

NUMBER = re.compile(r"(?<![\w.,/])(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?![\w%/]|[.,]\d)")
MONEY = re.compile(r"[$€£¥]|\b(?:dollars?|bucks?|cad|usd|cents?)\b")
HOURS = re.compile(r"\b(?:hours?|hrs?|h)\b")
_OTHER_TIME = re.compile(r"\b(?:minutes?|mins?|days?|weeks?|seconds?)\b")
_SPELLED = {
    **{"one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6"},
    **{"seven": "7", "eight": "8", "nine": "9", "ten": "10", "eleven": "11", "twelve": "12"},
    **{"thirteen": "13", "fourteen": "14", "fifteen": "15", "sixteen": "16"},
    **{"seventeen": "17", "eighteen": "18", "nineteen": "19", "twenty": "20"},
}
# Words that change a number in ways this code does not work out.
_CHANGES = {
    *("zero", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"),
    *("hundred", "thousand", "million", "grand", "k", "dozen", "couple", "few", "pair"),
    *("half", "halves", "quarter", "quarters", "third", "thirds", "point", "percent"),
}
_HALF = re.compile(r"\s+and\s+(?:a\s+)?half\b")
_TOKEN = re.compile(r"[a-z]+|\d[\d,.]*|[^\w\s]")
_DIGITS = "Ask the user to write the number in digits, such as 8.5."


def _plain(text: str) -> str:
    return " ".join(text.casefold().replace("\u2019", "'").split())


def _numeric(token: str) -> bool:
    return token[0].isdigit() or token in _SPELLED or token in _CHANGES or token.isnumeric()


def _continues(before: str, after: str) -> bool:
    """Whether the user's sentence carries the number on beyond the quoted words."""
    left, right = _TOKEN.findall(before)[-2:], _TOKEN.findall(after)[:3]
    joins = {"to", "or", "-", "\u2013", "/", "x"}
    return bool(
        (left and (_numeric(left[-1]) or (left[-1] in joins and _numeric(left[0]))))
        or (right and (_numeric(right[0]) or right[0] == "%"))
        or (len(right) > 1 and right[0] in joins and _numeric(right[1]))
        or (right[:1] == ["and"] and {"half", "quarter"} & set(right[1:]))
    )


def _find(quoted: str, message: str) -> re.Match[str] | None:
    # Whole words only, so that "45" is never found inside "450" or "4.45".
    pattern = r"(?<![\w.,])" + re.escape(quoted) + r"(?!\w|[.,]\d)"
    return re.search(pattern, message)


def _read(quoted: str) -> Decimal:
    half = _HALF.search(quoted)
    text = quoted[: half.start()] + quoted[half.end() :] if half else quoted
    words = re.findall(r"[a-z]+", text)
    digits = NUMBER.findall(text)
    spelled = [_SPELLED[word] for word in words if word in _SPELLED]
    odd = any(c.isnumeric() and not c.isdecimal() for c in text) or _CHANGES & set(words)
    # Every digit must belong to the one number, so "8-10" and "8 1/2" are refused.
    stray = re.search(r"\d", NUMBER.sub("", text))
    if odd or stray or len(digits) + len(spelled) != 1:
        raise ValueError("Quote only the few words around one number. " + _DIGITS)
    value = Decimal((digits or spelled)[0].replace(",", ""))
    if half:
        if value != value.to_integral_value():
            raise ValueError(_DIGITS)
        value += Decimal("0.5")
    return value


def _stated(words: str, messages: Sequence[str]) -> tuple[Decimal, str, str, bool]:
    """The value, the user's words, those words with the ones beside them, and whether this
    is the only number in the latest message."""
    quoted = _plain(words).strip(" .,;:!?\"'")
    if not quoted:
        raise ValueError("Quote the user's exact words.")
    for position, message in reversed(list(enumerate(map(_plain, messages)))):
        if match := _find(quoted, message):
            before, after = message[: match.start()], message[match.end() :]
            if _continues(before, after):
                raise ValueError("Quote the whole number the user wrote. " + _DIGITS)
            alone = position == len(messages) - 1 and len(NUMBER.findall(message)) <= 1
            # "30" means something else in "30 minutes" and in "$30".
            beside = " ".join([*_TOKEN.findall(before)[-1:], quoted, *_TOKEN.findall(after)[:1]])
            return _read(quoted), quoted, beside, alone
    raise ValueError("The user did not write those words. Ask them for the number.")


def stated_price(words: str, messages: Sequence[str]) -> tuple[Decimal, str]:
    """A price the user wrote, with their words. Raises ValueError."""
    value, quoted, beside, alone = _stated(words, messages)
    money = MONEY.search(beside) is not None
    if HOURS.search(beside) or _OTHER_TIME.search(beside):
        raise ValueError("Those words are about time, not a price.")
    # "2015" in "2015 Mustang" is a model year. A price like that needs a currency sign.
    if not money and (not alone or (1950 <= value <= 2050 and value == value.to_integral_value())):
        raise ValueError("It is not clear that this is a price. Quote it with its $ sign, or ask.")
    return value, quoted


def stated_hours(words: str, messages: Sequence[str]) -> tuple[Decimal, str]:
    """Labour hours the user wrote, with their words. Raises ValueError."""
    value, quoted, beside, alone = _stated(words, messages)
    if MONEY.search(beside) or _OTHER_TIME.search(beside):
        raise ValueError("Ask the user for the time in hours, such as 1.5 hours.")
    if not HOURS.search(beside) and not (alone and value <= 200):
        raise ValueError("Quote the number together with the word hours, or ask.")
    return value, quoted
