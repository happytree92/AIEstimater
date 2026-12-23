"""Whether the owner's words are a yes to what the chat showed (ADR-0044).

The model decides what a reply is about and quotes the words. This code says yes only to a
message that holds nothing but a yes. A word, a number or a question it doesn't know is no yes,
so that a new wording can't slip through. Then the quote is shown again, and the next yes counts.
"""

import re
from collections.abc import Set
from decimal import Decimal

_words = str.split

# One of these has to be there.
_YES = {
    *_words("""yes yep yeah yup yea ya ok okay sure good great perfect fine nice excellent awesome
    correct right works happy love accept accepted approve approved agree agreed confirm
    confirmed""")
}
_YES_PHRASE = re.compile(
    r"\b(?:go (?:ahead|for it)|(?:go with|use|do) (?:it|that|this|these|those)"
    r"|(?:send|print) (?:it|the quote)|make (?:the|a) pdf)\b"
)
# These may stand around it, and say neither yes nor no.
_AROUND = {
    *_words("""a about all am and are at do everything for i i'm im is it it's its let's lets look
    looks me now of on pdf please quote so sound sounds thank thanks that that's thats the them then
    these they this those to too total use very we we're with you his her name customer""")
}
# These speak of nothing left to do. "No" by itself is a no.
_ALL_WELL = re.compile(
    r"\bno (?:more |other |further )?(?:changes?|problems?|issues?|questions?|complaints?)\b"
    r"|^(?:no|nope|nah),? (?=(?:(?:it|that) )?(?:looks|sounds|all|it's|that's) "
    r"(?:good|great|fine|perfect)\b)"
)
_PDF = re.compile(r"\b(?:can|could|will|would) you (?:please )?(?:make|send|print)[^?.!]*\?")
_CLAUSE = re.compile(r"[;!?\n()\u2014]|[.,:](?!\d)|\s[-\u2013]\s|\bbut\b")
# "Is that right", "are the hours good": a question without its mark.
_ASKS = re.compile(
    r"(?:^|[.,;!\n]\s*|\b(?:ok|okay|so|and|yes|yeah) )"
    r"(?:is|are|am) (?:it|that|this|these|those|they|the|we|i)\b"
)
_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?|\.\d+")


def _plain(text: str) -> str:
    lines = text.casefold().replace("\u2019", "'").splitlines()
    return "\n".join(" ".join(line.split()) for line in lines).strip()


def _is_yes(text: str, names: Set[str], numbers: Set[Decimal]) -> bool:
    """Whether this holds nothing but a yes, and words and numbers of what it is about."""
    said = _ALL_WELL.sub(" ", text)
    if "?" in said or _ASKS.search(said):
        return False
    if any(Decimal(found.replace(",", "")) not in numbers for found in _NUMBER.findall(said)):
        return False
    rest = _NUMBER.sub(" ", said)
    if re.search(r"[^\w\s'.,;:!()\u2014\u2013-]", rest):  # $450 and 5 % change something
        return False
    words = re.findall(r"[\w']+", _YES_PHRASE.sub(" yes ", rest))
    # "Use 11 hours" is a yes where 11 hours are suggested.
    if re.search(r"\b(?:use|do) \d", said):
        words.append("yes")
    return any(word in _YES for word in words) and all(
        word in _YES or word in _AROUND or word in names for word in words
    )


def doubt(
    quoted: str,
    message: str,
    *,
    names: Set[str] = frozenset(),
    numbers: Set[Decimal] = frozenset(),
    whole: bool = True,
) -> str | None:
    """Why the latest message is no plain yes, or None if it is one.

    `whole` means a yes to the whole quote: then all of the message counts. Otherwise only the
    clause around the quoted words. `names` and `numbers` belong to what the yes is about, such as
    "hours" and 11 to a labor line. "The hours are fine" is no yes to a whole quote.
    """
    said, words = _plain(message), _plain(quoted).strip(" .,;:!?\"'\n")
    found = re.search(rf"(?<!\w){re.escape(words)}(?!\w)", said) if words else None
    if found is None:
        return "The user did not write those words in the latest message."
    if whole:
        about = _PDF.sub(" ", said)
    else:
        breaks = list(_CLAUSE.finditer(said))
        start = max((mark.end() for mark in breaks if mark.end() <= found.start()), default=0)
        end = min(
            (mark.start() for mark in breaks if mark.start() >= found.end()), default=len(said)
        )
        about = said[start:end] + ("?" if said[end : end + 1] == "?" else "")
    # "The bearing too" is a yes to a line, after a yes to another one.
    if _is_yes(about, names, numbers) or (
        not whole and _is_yes(about.replace(" too", " yes"), names, numbers)
    ):
        return None
    return "That is not a plain yes: it asks, changes or leaves out something."
