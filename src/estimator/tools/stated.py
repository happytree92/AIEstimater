"""Take a number from the user's own words, never from the model.

The model points at the words. This code checks that the user really wrote them and
reads the number itself, so a price or an hour count can't be invented or changed.
"""

import re
from collections.abc import Sequence
from decimal import Decimal

NUMBER = re.compile(r"(?<![\w.,])(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?![\w%]|[.,]\d)")
_SPELLED = {
    **{"one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6"},
    **{"seven": "7", "eight": "8", "nine": "9", "ten": "10", "eleven": "11", "twelve": "12"},
    **{"thirteen": "13", "fourteen": "14", "fifteen": "15", "sixteen": "16"},
    **{"seventeen": "17", "eighteen": "18", "nineteen": "19", "twenty": "20"},
}


def _plain(text: str) -> str:
    return " ".join(text.casefold().replace("\u2019", "'").split())


def stated_number(words: str, messages: Sequence[str]) -> Decimal:
    """The one number in `words`, if the user wrote exactly that. Raises ValueError."""
    quoted = _plain(words).strip(" .,;:!?\"'")
    if not quoted:
        raise ValueError("Quote the user's exact words.")
    # Whole words only, so that "45" is never found inside "450" or "4.45".
    pattern = re.compile(r"(?<![\w.,])" + re.escape(quoted) + r"(?![\w%]|[.,]\d)")
    if not any(pattern.search(_plain(message)) for message in messages):
        raise ValueError("The user did not write those words. Ask them for the number.")
    found = NUMBER.findall(quoted) or [
        _SPELLED[word] for word in re.findall(r"[a-z]+", quoted) if word in _SPELLED
    ]
    if len(found) != 1:
        raise ValueError("Quote only the few words around one number.")
    return Decimal(found[0].replace(",", ""))
