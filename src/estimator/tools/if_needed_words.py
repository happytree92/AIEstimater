"""Whether the owner's words make a line "if needed", or put it back in the total (ADR-0050).

The AI says which line and quotes the owner. This code decides, closed by default. A line that is
marked by mistake drops out of the total, and then the quote is too low. So the words must have a
condition that the app knows, and name this line and nothing else beside it. Anything else is a
reason to ask. No I/O.
"""

import re
from collections.abc import Iterator, Sequence
from itertools import pairwise
from typing import NamedTuple

from estimator.tools.agreed import doubt
from estimator.tools.items import names, same_item, word_set
from estimator.tools.owner_words import plain

_LONGEST = 20_000  # of a message. A longer one is asked about.
_SENTENCES = re.compile(r"(?<=[.!?;])(?!\d)")
_JOINS = re.compile(
    r"(?:\s*(?:[,()&+/:]|(?<!\S)-(?!\S)"
    r"|\b(?:and|but|then|plus|with|so|or|also|while|because|since)\b))+\s*"
)
_STATE = (
    r"(?:needed|necessary|required|worn(?: out)?|bad|shot|toast|leaking|leaks|damaged|cracked"
    r"|broken|scored|warped|glazed|failed|failing|seized|loose|noisy|rusted|burnt|out of spec)"
)
_BE = r"(?:'s|'re| is| are| looks?| was| were| has| have)?"
_NOT_GOOD = r"(?:not|isn't|aren't) (?:good|ok|okay|fine|usable|reusable|in spec)"
_CONDITION = re.compile(
    r"\b(?:(?:only|just) )*(?P<if>if|when|in case|unless) "
    r"(?:(?:it|they|that|those|we|you|i|(?:the|that) (?P<subject>[a-z]+(?: [a-z]+){0,3}?))"
    rf"{_BE} (?:(?:actually|really|very|still|found|already|too) )*)?"
    rf"(?:{_STATE}|need be|{_NOT_GOOD}|needs? (?:it|one|to(?: be \w+)?|replacing|doing))\b"
    r"|\b(?:as )?an option\b|\boptional\b"
)
# Beside a condition these can turn it around, or leave it open.
_UNSURE = re.compile(
    r"\b(?:not|never|\w+n't|cannot|no|whether|either|anyway|regardless|even|definitely|always"
    r"|what|why|how|maybe|might|may|without|leave|skip|forget|drop|remove|or)\b"
)
_DONT = re.compile(r"\b(?:don't|do not|not|no need|leave|skip)\b")  # before "unless it's worn"
_GROUP = re.compile(r"\b(?:both|all|each)\b")
_ASKS_US = re.compile(r"\b(?:can|could|would|will) you\b")  # "can you add it?" is no question
_PUTS_IN = re.compile(
    r"\b(?:include|add(?! \$?\d)|do|replace|put|needs?|needed|want|go ahead|definitely"
    rf"|(?:is|are|it's|was|were) {_STATE})\b"
)
_KEEPS_OUT = re.compile(
    r"\b(?:not|never|\w+n't|cannot|no|leave|out|skip|without|remove|drop|off|forget|instead)\b"
)
_OPEN = re.compile(
    r"\b(?:if|unless|when|should|maybe|might|may|whether|what|how|why|or|prices?|costs?|cheaper)\b"
)
_TAKES_BACK = re.compile(r"\b(?:wait|never ?mind|scratch that|on second thought)\b")

# What is done to an item. "Resurface flywheel" is the flywheel, and so is "flywheel resurfacing".
_WORK = word_set(
    "resurface resurfaced resurfacing machine machined machining turn turned turning grind clean "
    "cleaned cleaning inspect check adjust adjusted tighten loosen free rebuild swap bleed flush "
    "do done doing fit fitted"
)
# Words that name nothing. One that is missing here only makes the app ask.
_SAYS_NOTHING = word_set(
    "also too add added include included please want need needs needed put make only just both "
    "you can could would will should shall let lets then again back total quote estimate extra "
    "dollar dollars bucks about around them they there here okay yes yeah sure thanks ahead "
    "actually really still though however well was were been being have has had like get "
    "call said one ones old used worn bad shot definitely now when what which who how why "
    "but don't can't won't isn't it's that's while they're we'll i'll line under out leave into"
)


_HOLDERS = {"kit", "set", "assembly", "pack"}  # a clutch kit is a clutch


class _Piece(NamedTuple):
    text: str
    joined: str  # what stands before it
    items: tuple[str, ...]


def not_marked(
    words: str, message: str, line: str, others: Sequence[str], reply: str = ""
) -> str | None:
    """Why the words don't make this line "if needed", or None if they do.

    `line` and `others` are the names on the quote. `reply` is what the chat said before the
    message, without a quote in it.
    """
    no = (
        f"The user's words don't say plainly that \u201c{line}\u201d is only if needed, so it is "
        "in the total. Ask that as your only question, with the name of the line: \u201cIs it "
        "only if needed?\u201d"
    )
    said = plain(message)
    found = _quoted(words, said)
    if found is None:
        return no
    question = _only_question(reply)
    if doubt(words, message) is None:
        return None if question and _marks(question, line, others, asked=True) else no
    after = False
    about = question if not _items(said) else ""
    for start, sentence in _sentences(said):
        this = line if after and not _items(sentence) else ""  # "Actually, do it"
        if after and (_TAKES_BACK.search(sentence) or _puts_in(sentence, line, others, about=this)):
            return no  # "Flywheel if needed. Actually, include the flywheel"
        if start < found[1] and start + len(sentence) > found[0]:
            after = _marks(sentence, line, others, about=about) or after
    return None if after else no


def not_included(
    words: str, message: str, line: str, others: Sequence[str], reply: str = ""
) -> str | None:
    """Why the words don't put this "if needed" line in the total, or None if they do."""
    no = (
        f"The user's words don't say plainly that \u201c{line}\u201d goes in the total, so nothing "
        "changed. Ask that as your only question, with the name of the line."
    )
    said = plain(message)
    if (found := _quoted(words, said)) is None:
        return no
    question = _only_question(reply)
    if doubt(words, message) is None:
        return None if question and _puts_in(question, line, others, asked=True) else no
    about = question if not _items(said) else ""
    is_in = any(
        _puts_in(sentence, line, others, about=about)
        for start, sentence in _sentences(said)
        if start < found[1] and start + len(sentence) > found[0]
    )
    return None if is_in else no


def _quoted(words: str, said: str) -> tuple[int, int] | None:
    """Where the owner wrote these words."""
    wanted = plain(words).strip(" .,;:!?\"'\u201c\u201d")
    if not wanted or len(said) > _LONGEST:
        return None
    found = re.search(rf"(?<!\w){re.escape(wanted)}(?!\w)", said)
    return found.span() if found else None


def _sentences(said: str) -> Iterator[tuple[int, str]]:
    start = 0
    for sentence in _SENTENCES.split(said):
        yield start, sentence
        start += len(sentence)


def _only_question(reply: str) -> str:
    """The question that a short answer is for. Nothing if the reply asks two."""
    asked = [text for _, text in _sentences(plain(reply)) if text.endswith("?")]
    return asked[0] if len(asked) == 1 else ""


# --- What the words name -----------------------------------------------------------------------


def _items(text: str) -> tuple[str, ...]:
    """The things that a text names: "resurface the flywheel, 85" names the flywheel."""
    found: list[list[str]] = [[]]
    for word in re.findall(r"[a-z0-9]+(?:'[a-z]+)?|[^\sa-z0-9]", text.casefold()):
        if word in _WORK:
            continue
        if word in _SAYS_NOTHING or not names(word):
            found.append([])
        else:
            found[-1].append(word)
    return tuple(" ".join(run) for run in found if run)


def _pieces(sentence: str) -> list[_Piece]:
    breaks = [(0, 0), *(match.span() for match in _JOINS.finditer(sentence))]
    breaks.append((len(sentence), len(sentence)))
    found = [
        (sentence[before[1] : after[0]], sentence[before[0] : before[1]])
        for before, after in pairwise(breaks)
    ]
    return [_Piece(text, joined, _items(text)) for text, joined in found if text.strip()]


def _own_name(line: str) -> str:
    """The item itself. "Clutch kit with release bearing" is no bearing."""
    first = re.split(r"[,;()]|\b(?:with|includes|for)\b", line.casefold())[0]
    return " ".join(_items(first))


def _fits(item: str, said: str, line: str, others: Sequence[str]) -> bool:
    """Whether the item is this line, and not as well another one of the quote."""

    def is_it(name: str) -> bool:
        if not (own := _own_name(name)) or not same_item(item, own):
            return False
        # A timing belt tensioner is no drive belt tensioner.
        called = names(item) - _HOLDERS
        return called <= own_words(name) or own_words(name) <= called

    def work(text: str) -> set[str]:
        return {word[:6] for word in re.findall(r"[a-z]+", text.casefold()) if word in _WORK}

    def own_words(name: str) -> set[str]:
        return names(_own_name(name)) - _HOLDERS

    def is_other(name: str) -> bool:
        """Whether the words may mean that line. "New flywheel if needed" is no resurfacing."""
        return own_words(name) != own_words(line) or (
            work(name) != work(line)
            and (not work(line) <= work(said) or bool(work(said) & work(name) - work(line)))
        )

    return is_it(line) and not any(is_it(other) and is_other(other) for other in others)


# --- What the words say -----------------------------------------------------------------------


def _marks(
    sentence: str, line: str, others: Sequence[str], *, asked: bool = False, about: str = ""
) -> bool:
    """Whether this sentence says that the line is only "if needed".

    `asked` is for a question of the chat that got a yes. `about` is a question that this sentence
    answers without a name.
    """
    if sentence.endswith("?") and not (asked or _ASKS_US.search(sentence)):
        return False
    if asked and re.search(r"\bor\b", sentence):
        return False
    pieces = _pieces(sentence)
    for at, piece in enumerate(pieces):
        if condition := _CONDITION.search(piece.text):
            tail = [piece.text[condition.end() :], *(one.text for one in pieces[at + 1 :])]
            if any(_TAKES_BACK.search(text) for text in tail):
                return False
            target = _target(pieces, at, condition, about)
            if target is None:
                continue
            items, said, is_group = target
            every = [line, *others]
            known = all(
                any(_fits(item, said, one, [o for o in every if o != one]) for one in every)
                for item in items
            )
            own = [_fits(item, said, line, others) for item in items]
            if items and known and (any(own) if is_group else all(own)):
                return True
    return False


def _target(
    pieces: Sequence[_Piece], at: int, condition: re.Match[str], about: str
) -> tuple[list[str], str, bool] | None:
    """What a condition is for: the items, the words around them, and whether it is for several."""
    piece = pieces[at]
    rest = f"{piece.text[: condition.start()]} , {piece.text[condition.end() :]}"
    if condition["if"] == "unless":
        if not _DONT.search(rest) or re.search(_NOT_GOOD, condition[0]):
            return None
        rest = _DONT.sub(" ", rest)
    subject = list(_items(condition["subject"] or ""))
    items, said = list(_items(rest)), rest
    is_group = False
    if group := _GROUP.search(rest):
        items = [item for one in pieces for item in (one.items if one is not piece else items)]
        said, is_group = " , ".join(one.text for one in pieces if one is not piece) + rest, True
        if group[0] == "both" and len(items) != 2:
            return None
    elif not items:
        beside = _beside(pieces, at, has_subject=bool(subject))
        if beside is None:
            return None
        items, said = list(beside.items), f"{rest} , {beside.text}"
        if not items and not subject:
            items, said = list(_items(about)), rest
    if _UNSURE.search(said):
        return None
    return items + subject, f"{said} {condition[0]}", is_group


_NOTHING = _Piece("", "", ())


def _beside(pieces: Sequence[_Piece], at: int, *, has_subject: bool) -> _Piece | None:
    """The piece that a condition on its own belongs to. None if that can be either of two."""
    piece = pieces[at]
    if has_subject:  # "if the tensioner is worn, replace it, belt 60"
        return pieces[at + 1] if at + 1 < len(pieces) else _NOTHING
    after = next((one for one in pieces[at + 1 :] if one.items), None)
    before = next((one for one in reversed(pieces[:at]) if one.items), None)
    if after is None or before is None:
        return after or before or _NOTHING
    if re.search(r"\b(?:and|also|plus)\b", piece.joined) and not piece.text.startswith("only"):
        return after  # "kit 450, and if needed, the flywheel"
    if re.search(r"\bbut\b", piece.joined) and piece.text.startswith("only"):
        return before  # "flywheel 85 but only if needed, and the seal"
    return None


def _puts_in(
    sentence: str, line: str, others: Sequence[str], *, asked: bool = False, about: str = ""
) -> bool:
    """Whether this sentence puts the line in the total: "include the flywheel"."""
    is_question = sentence.endswith("?") and not _ASKS_US.search(sentence)
    if _CONDITION.search(sentence) or (is_question and not asked):
        return False
    if _OPEN.search(re.sub(r"\bshould\b", "", sentence) if asked else sentence):
        return False
    says = False
    for piece in _pieces(sentence):
        if _KEEPS_OUT.search(piece.text):
            says = False
            continue
        says = says or bool(_PUTS_IN.search(piece.text))
        items = piece.items or _items(about)
        fits = [_fits(item, piece.text, line, others) for item in items]
        if says and (any(fits) if piece.items else bool(fits) and all(fits)):
            return True
    return False
