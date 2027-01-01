"""Read what makes a job a big one from the owner's words (ADR-0050).

Work that is only "if needed", a markup for one line, and a budget. The AI says which line and which
kind. This only makes sure that the owner's words hold it, and reads the number. No I/O.
"""

import re
from collections.abc import Collection, Sequence
from decimal import Decimal
from typing import NamedTuple

from estimator.tools.items import called, names
from estimator.tools.owner_words import RefusedError, message_of, names_another, where
from estimator.workspace.documents import Entry

# The AI decides whether the work depends on something. One of these words has to be there.
_CONDITION = re.compile(
    r"\b(?:if|when|unless|optional(?:ly)?|maybe|depend(?:s|ing)|in case|as needed|option"
    r"|(?:might|may|could) (?:\w+ )?(?:need|want|have to)|not sure)\b"
)
_NOT_IF = re.compile(r"\b(?:if (?:you can|possible|that'?s ok(?:ay)?|you don'?t mind)|even if)\b")
_PART = re.compile(r",")


def condition(text: str, line: Entry | None = None, others: Sequence[Entry] = ()) -> str:
    """The owner's words that make work "if needed", or nothing.

    With a `line`, not if the sentence names only `others`.
    """
    for sentence in re.split(r"[;!?]|\.(?: |$)", _NOT_IF.sub(" ", message_of(text).text)):
        found = next(filter(_CONDITION.search, _PART.split(sentence)), "")
        if found and (line is None or not names_another(sentence, line, others)):
            return " ".join(found.split())[:160].strip()
    return ""


class OneNumber(NamedTuple):
    value: Decimal | None  # None takes the markup or the budget off
    place: int | None  # which number in the message
    clause: str


_PERCENT_AFTER = re.compile(r" ?(?:%|(?:percent|pct|per cent)\b)")
_MARKUP_AFTER = re.compile(r" ?(?:%|(?:percent|pct|per cent)\b)? (?:mark[ -]?up|over cost)\b")
_MARKUP_BEFORE = re.compile(r"\b(?:mark[ -]?up(?: is| of| at| to|:)?) $")
_TURNS = re.compile(r"\b(?:off|less|discount|more|another|extra|tax|fee|by)\b")
_NO_MARKUP = re.compile(
    r"\b(?:no|without(?: a| any)?|don'?t|zero) mark(?:ing)?(?: (?:it|that))?[ -]?up\b|\bat cost\b"
)
_ALL = re.compile(r"\b(?:everything|all|parts|quote|both)\b")
_USUAL = re.compile(r"\b(?:usual|normal|regular|standard|same) (?:parts )?mark[ -]?up\b")


def _places(words: str, text: str) -> list[int]:
    message = message_of(text)
    spots = where(words, message.text)
    if not spots:
        raise RefusedError("The user did not write those words. Quote their latest message.")
    start, end = spots[0]
    return [at for at, one in enumerate(message.amounts) if start <= one.start < end]


def _clause(text: str, start: int, end: int) -> str:
    """The statement around a number, from one full stop or new line to the next."""
    whole = message_of(text).text
    left = max((cut.end() for cut in re.finditer(r"[;!?]|\. ", whole[:start])), default=0)
    right = re.search(r"[;!?]|\.(?: |$)", whole[end:])
    return whole[left : end + right.start() if right else len(whole)].strip()


def _statement(text: str, at: int) -> str:
    """The smallest statement around a number, because the AI may quote less than it says."""
    one, whole = message_of(text).amounts[at], message_of(text).text
    cut = re.compile(r"[;!?\n]|\.(?: |$)|,(?!\d)|\b(?:and|but)\b")
    left = max((found.end() for found in cut.finditer(whole[: one.start])), default=0)
    right = cut.search(whole, one.end)
    return whole[left : right.start() if right else len(whole)].strip()


def own_markup(words: str, text: str, line: Entry, others: Sequence[Entry]) -> OneNumber:
    """The markup for this line. No value means the usual one again. Raises RefusedError."""
    message, places = message_of(text), _places(words, text)
    said = " ".join(words.casefold().split())
    around = [words, *(_statement(text, at) for at in places)]
    if any(_CONDITION.search(part.casefold()) or _ALL.search(part.casefold()) for part in around):
        raise RefusedError("That may be for the whole quote, or depend on something. Ask.")
    for part in around:
        both = any(called(names(part), other.description) == 2 for other in others)
        if both or names_another(part, line, others):
            raise RefusedError("Those words name another line. Ask which line that markup is for.")
    if not places and _USUAL.search(said):
        return OneNumber(None, None, said)
    if not places and _NO_MARKUP.search(said):
        return OneNumber(Decimal(0), None, said)
    found = []
    for at in places:
        one = message.amounts[at]
        before, after = message.text[: one.start], message.text[one.end :]
        # "20 %" has no value of its own, as it is no price.
        size = one.written if one.value is None else one.value
        sure = _PERCENT_AFTER.match(after)
        if size is not None and (
            sure or ((_MARKUP_AFTER.match(after) or _MARKUP_BEFORE.search(before)) and size >= 5)
        ):
            found.append(OneNumber(size, at, _clause(text, one.start, one.end)))
    if len(found) != 1:
        raise RefusedError("Ask for the markup on this line, as one percentage.")
    turns = any(_TURNS.search(part.casefold()) for part in around)
    if turns or found[0].value is None or found[0].value > 1000:
        raise RefusedError("That may be a discount or a change. Ask for the whole markup.")
    return found[0]


_BUDGET = r"budget(?:'s)?"
_LINK = (
    r"(?:[ :=-]|\b(?:is|of|for|this|the|it|job|quote|around|about|max|at|only|like|set to|to)\b)*"
)
_BUDGET_BEFORE = re.compile(rf"\b{_BUDGET}{_LINK}$")
# "Budget" behind it is the customer's, and "a 40 budget pad" is a part.
_BUDGET_AFTER = re.compile(rf" ?(?:dollars |bucks )?(?:max )?{_BUDGET}(?! [a-z])")
_BUDGET_AND = re.compile(rf" ?(?:dollars |bucks )?{_BUDGET} (?:for|on|and|max|total|tops)\b")
_SAYS = re.compile(
    r"\b(?:budget|spend|under|no more than|not more than|at most|max(?:imum)?|cap|up to|tops"
    r"|stay within|keep it (?:to|below))\b"
)
_MOVES = re.compile(r"\b(?:another|extra|by|up it|(?<!no )(?<!not )more)\b")
_OFF = re.compile(
    r"\b(?:no|drop|forget|remove|without|scrap|never mind|ignore)\b[a-z' ]*\bbudget\b"
)
_SMALLEST, _LARGEST = Decimal(50), Decimal(10_000_000)


def budget_places(text: str) -> frozenset[int]:
    """Which numbers of a message are a budget, so that no line takes one for its price."""
    message = message_of(text)
    return frozenset(
        at
        for at, one in enumerate(message.amounts)
        if _BUDGET_BEFORE.search(message.text[max(0, one.start - 60) : one.start])
        or _BUDGET_AFTER.match(message.text, one.end)
        or _BUDGET_AND.match(message.text, one.end)
    )


def budget(words: str, text: str) -> OneNumber:
    """What the customer wants to spend, in the owner's words. Raises RefusedError."""
    message, places = message_of(text), _places(words, text)
    said = " ".join(words.casefold().split())
    if not places and _OFF.search(said):
        return OneNumber(None, None, said)
    if not places or not _SAYS.search(said):
        raise RefusedError("Quote the user's words for the budget, with the word and the amount.")
    one = message.amounts[places[0]]
    if len(places) > 1 or one.value is None or one.kind == "hours" or _MOVES.search(said):
        raise RefusedError("Ask what the whole budget is, as one amount.")
    if not _SMALLEST <= one.value <= _LARGEST:
        raise RefusedError("That is too small or too large for a budget. Ask again.")
    return OneNumber(one.value, places[0], said)


def without(text: str, places: Collection[int]) -> tuple[str, list[int]]:
    """A message without the statements around these numbers, and which numbers are left.

    So that "10% on the machine shop, 30% on all parts" still has a markup for the whole quote.
    """
    message = message_of(text)
    gone = []
    for at in places:
        one = message.amounts[at]
        left = max(message.text.rfind(cut, 0, one.start) for cut in (",", ";", ". "))
        ends = [message.text.find(cut, one.end) for cut in (",", ";", ". ")]
        gone.append((left + 1, min([end for end in ends if end >= 0], default=len(message.text))))
    kept = [
        at
        for at, one in enumerate(message.amounts)
        if not any(start <= one.start < end for start, end in gone)
    ]
    plain = message.text
    for start, end in sorted(gone, reverse=True):
        plain = plain[:start] + plain[end:]
    return plain.strip(" ,;."), kept
