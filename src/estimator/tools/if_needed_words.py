"""Whether the owner's words make a line "if needed", or put it back in the total (ADR-0050).

The AI says which line and quotes the owner. This code decides, closed by default. A line that is
marked by mistake drops out of the total, and then the quote is too low.

So a line moves only if this file understands every word around it: the names and prices of lines,
hours, the vehicle, a plain yes, greetings, thanks, praise, a plain reason such as a small budget,
and the instructions in `_CLAUSES`. One word that is not
known here and the chat asks. A new wording is added as a pattern of a clause, never as an
exception. No I/O.

How a message is read
---------------------
1. Each name of a line on the quote becomes one sign, and so do each number and the vehicle.
2. A sentence is cut into clauses, and each clause has to fit one of `_CLAUSES` as a whole.
   One that fits none of them is unknown (kind "").
3. The whole message has to be known: "This is from the old quote" may be about all that follows.
4. `_marked` and `_put_in` say which clause moves which line. A condition alone, as in "the
   flywheel, 85, if needed", goes to the item beside it. Later words may turn it around.
"""

import re
from collections import Counter
from collections.abc import Iterator, Mapping, Sequence, Set
from functools import lru_cache
from types import MappingProxyType
from typing import NamedTuple

from estimator.tools.agreed import doubt
from estimator.tools.items import known_as, names, same_item, word_set
from estimator.tools.owner_words import plain

_LONGEST = 20_000  # of a message. A longer one is asked about.
_LONGEST_CLAUSE = 200
_LONGEST_NAME = 7  # words
_SENTENCES = re.compile(r"(?<=[.!?;])(?!\d)")
_WORD = re.compile(r"[a-z0-9]+(?:'[a-z]+)?")

# --- Names and numbers ------------------------------------------------------------------------

_ITEM = "[\ue000-\uf8ff]"  # one sign for each name in a message
_FIRST = 0xE000
_MOST = 0xF8FF - _FIRST
_N = "\0"
_CAR = "\1"
_NUMBER = re.compile(r"(?:\$ ?|(?<![\w.,/-]))\d+(?:,\d{3})*(?:\.\d+)?(?![\w%/-]|[.,]\d)")
_NUMBERED = re.compile(r"(?:\b(?:line|item|number|no\.?) ?#?|#)(\d{1,3})\b(?![.,]\d)")
_HOLDERS = {"kit", "set", "assembly", "pack"}  # a clutch kit is a clutch
_SAME = {"rear main": "rear main seal", "idler": "idler pulley"}  # said without its last word

# Work that is not simply "replace it". It has to be the line's own: to resurface a flywheel is
# not to replace it, and nobody asked for a line when they say "check the flywheel".
_WORK = word_set(
    "resurface resurfaced resurfacing machine machined machining turn turned turning grind clean "
    "cleaned cleaning inspect adjust adjusted tighten rebuild rebuilt bleed flush"
)

# --- Clauses ----------------------------------------------------------------------------------

_STATE = (
    r"(?:needed|necessary|required|worn(?: out)?|bad|shot|toast|leaking|damaged|cracked|broken"
    r"|scored|warped|glazed|failed|failing|seized|loose|noisy|rusted|rusty|burnt|out of spec"
    r"|rough|leaky|frayed|torn|split|bent|stretched|squeaky|squeaking|whining|dry rotted"
    r"|going bad|going out|on its way out)"
)
_VERY = r"(?:(?:actually|really|very|found|already|too) )*"
_IS = r"(?:is|are|looks?|sounds?|feels?|seems?)"
_NOT_GOOD = rf"{_IS} not (?:good|ok|okay|fine|usable|reusable|in spec)"
_NEEDS = r"(?:really )?needs? (?:it|one|replacing|doing|to be (?:done|replaced))"
_SO = rf"(?:{_IS} {_VERY}{_STATE}|leaks?|{_NEEDS})"
_THEY = r"(?:it|they)"
_WHEN = r"(?:(?:only|just) )*(?:if|when)"
_IF = (
    rf"(?:{_WHEN} (?:(?:we find )?{_THEY} (?:{_SO}|{_NOT_GOOD})|{_VERY}{_STATE}|need be"
    r"|(?:we|you|he|she|they) (?:really )?needs? (?:it|them|to)|we have to)"
    r"|as needed|(?:as )?(?:an option|optional))"
)
_AS_IF = rf"(?:(?:as )?{_IF})"
_OPTION = (
    r"(?:(?:(?:as|only|just|as only) )(?:if )?(?:needed|necessary|required)"
    r"|(?:as )?(?:an option|optional))"
)
_UNLESS = rf"unless (?:{_THEY} )?(?:{_SO}|{_STATE})"

_OK = (
    r"(?:(?:yes|yeah|yep|ok|okay|sure|please|pls|actually|sorry|also|and|but|so|then|just|now|well|oh|hey|hi|hello"
    r"|awesome|great|perfect|cool)"
    r" )*"
)
_WE = r"(?:(?:we will|i will|we|let us|(?:can|could) you) )?"
_MAY_WE = r"(?:(?:can|could) we )?"  # only for `_PUT`: "can we do it if it's bad?" asks
_AH = r"(?:(?:please|pls|just|only|also|definitely) )*"
_ANY = r"(?:(?:the|a|an|his|her|their|my|that|new|both|all) )*"
_THE = rf"{_ANY}(?:{_N} (?:new )?)?"  # "4 bolts"
_ALL = rf"{_ANY}(?:(?:(?<=the )|(?<=all )){_N} )?"  # "2 rotors if needed" may leave two others
_WORKS = rf"(?:{'|'.join(sorted(_WORK))})"
_THING = rf"{_THE}{_ITEM}(?: {_WORKS})?"
_WHOLE = rf"{_ALL}{_ITEM}(?: {_WORKS})?"
_DO = rf"(?:do|replace|add|include|install|need|{_WORKS})"
_PUT = r"(?:make|keep|list|show|put|leave)"
_EACH = r"(?: (?:dollars|bucks|each|apiece))*"
_COST = rf"(?:(?:for|at|is|are) )?{_N}{_EACH}"
_HOURS = rf"{_N} (?:hours?|hrs?|h)"
_NICE = r"please|pls|and thank you|thanks|thx|for now|for him|for her|for them|though|tho|man"
_PLEASE = rf"(?: (?:{_NICE}))*"
_TOTAL = r"(?:the )?(?:total|quote|estimate)"
_IN = rf"(?: (?:in|back|back in|to {_TOTAL}|in {_TOTAL}))*"
_TOO = rf"(?: (?:too|also|then|now|after all|{_NICE}))*"
_HE = r"(?:(?:the )?customer|he|she|they)"

_CLAUSES: tuple[tuple[str, re.Pattern[str]], ...] = tuple(
    (kind, re.compile(rf"{_OK}(?:{pattern})"))
    for kind, pattern in (
        # A line and its condition: "resurface the flywheel if needed 85".
        (
            "if",
            rf"(?:{_WE}{_AH}{_DO} )?{_WHOLE}(?: {_IS})?(?: both| all| each)? {_AS_IF}"
            rf"(?: {_COST})?{_PLEASE}",
        ),
        (
            "if",
            rf"(?:{_WE}{_AH}{_DO} )?{_WHOLE} {_COST}(?: {_IS})?(?: each)? {_AS_IF}{_PLEASE}",
        ),
        (
            "if",
            rf"{_WE}{_AH}(?:make|list|show|put) {_WHOLE}(?: down| on)?(?: both| all| each)?"
            rf" {_AS_IF}{_PLEASE}",
        ),
        # "Leave the rotors if they are worn" can mean not to do them.
        (
            "if",
            rf"{_MAY_WE}{_WE}{_AH}{_PUT} {_WHOLE}(?: down| on)?(?: both| all| each)?"
            rf" {_OPTION}{_PLEASE}",
        ),
        ("if", rf"{_MAY_WE}{_AH}(?:make|list|show|put) {_WHOLE} if needed{_PLEASE}"),
        ("if", rf"(?:i think )?{_WHOLE} should (?:just )?be (?:{_OPTION}|if needed){_PLEASE}"),
        ("if", rf"{_HE} {_AH}wants? {_WHOLE} {_AS_IF}{_PLEASE}"),
        ("if", rf"{_MAY_WE}{_WE}{_AH}(?:move|change|set|mark) {_WHOLE} (?:to|as) {_IF}{_PLEASE}"),
        ("if", rf"{_AS_IF} (?:(?:on|for) )?(?:{_WE}{_AH}{_DO} )?{_WHOLE}(?: {_COST})?"),
        (
            "if",
            rf"(?:{_WE}do not (?:do|replace|{_WORKS})|skip|hold|no) {_WHOLE} {_UNLESS}{_PLEASE}",
        ),
        ("if", rf"if {_WHOLE} (?:{_SO}|{_NOT_GOOD}) (?:do|replace|{_WORKS}) (?:it|them)"),
        (
            "if",
            rf"if {_WHOLE} (?:{_SO}|{_NOT_GOOD}) {_WE}(?:do|replace) (?:it|them|that){_TOO}",
        ),
        # "If the pump leaks" still needs "replace it".
        ("if it", rf"if {_WHOLE} (?:{_SO}|{_NOT_GOOD})"),
        # A condition alone.
        (
            "when",
            rf"(?:(?:it|they|that) {_IS} |make (?:it|them) )?(?:both |all |each )?{_AS_IF}"
            rf"(?: {_COST})?{_PLEASE}",
        ),
        # It goes in the total.
        (
            "in",
            rf"{_WE}{_AH}(?:include|add|do|need) {_THING}(?: (?:for|at) {_N}{_EACH})?{_IN}{_TOO}",
        ),
        (
            "in",
            rf"{_WE}{_AH}(?:install|replace|{_WORKS}|go ahead with|go ahead and do) {_THING}{_TOO}",
        ),
        (
            "in",
            rf"{_MAY_WE}{_WE}{_AH}(?:put|count) {_THING}(?: back)? (?:back )?in"
            rf"(?: {_TOTAL})?{_TOO}",
        ),
        ("it is in", rf"{_THING} (?:(?:is|are) needed|{_NEEDS}){_TOO}"),
        ("it is in", rf"{_THING} goe?s? (?:back )?in(?: {_TOTAL})?{_TOO}"),
        (
            "it is in",
            rf"{_THING} (?:is|are) not (?:(?:just|only) )?(?:optional|an option|if needed){_TOO}",
        ),
        (
            "it is in",
            rf"{_HE} (?:(?:approved|said yes to) {_THING}|wants {_THING} done){_TOO}",
        ),
        ("is bad", rf"{_THING} {_SO}"),
        (
            "do it",
            rf"{_WE}{_AH}(?:do|include|add|replace|{_WORKS}) (?:it|them){_IN}{_TOO}(?: {_COST})?",
        ),
        # The item alone, or with its price. Neither says whether it is in the total.
        ("item", rf"{_THING}"),
        ("item 1", rf"(?:{_WE}{_AH}{_DO} )?{_THING}(?: {_COST})?"),
        ("out", rf"(?:take|leave|keep) {_THING} out of (?:the )?total"),
        ("gone", rf"(?:take|leave|keep) {_THING} out of (?:the )?(?:quote|estimate)"),
        ("maybe", rf"(?:{_WE}{_AH})?(?:might|may) (?:also )?need {_THING}"),
        ("item 1", rf"{_WE}{_AH}keep {_THING}"),
        ("item 1", rf"(?:{_WE}{_AH}{_DO} )?{_THING} (?:(?:is|at|for|takes?) )?{_HOURS}"),
        ("item 1", rf"(?:{_N}{_EACH}|{_HOURS}) (?:for|on) {_THING}"),
        ("item 1", rf"(?:{_WE}{_AH}{_DO} )?{_THING}(?: {_COST})? (?:on|for) {_ANY}{_CAR}"),
        ("price", rf"(?:(?:it|they|that) )?{_COST}(?: for (?:it|them))?"),
        ("price", rf"(?:(?:it|they) )?costs?(?: me)? {_N}{_EACH}|my cost (?:is )?{_N}{_EACH}"),
        ("price", rf"{_N}{_EACH} my cost"),
        (
            "hours",
            rf"(?:(?:it|that) (?:is|takes) )?{_HOURS}(?: (?:for|on) (?:it|them)|(?: of)? labou?r)?",
        ),
        ("car", rf"(?:(?:it is|this is|for|on) )?{_ANY}{_CAR}"),
        ("car", rf"(?:i )?(?:need|want) {_ANY}(?:quote|estimate) (?:on|for) {_ANY}{_CAR}"),
        ("item", rf"{_ANY}{_CAR} (?:needs )?{_THING}"),
        ("item", rf"{_WE}quote {_THING} (?:on|for) {_ANY}{_CAR}"),
        ("hours", rf"{_HOURS} (?:on|for) {_ANY}{_CAR}"),
        ("rate", r"(?:sales )?tax (?:rate )?(?:is )?\d{1,2}(?:\.\d+)?%"),
        ("good", rf"{_THING} {_IS} (?:good|right|great|fine|ok|okay)"),
        (
            "fine",
            r"(?:(?:that|it|this|all|everything(?: else)?|the rest|(?:the )?quote) )?"
            r"(?:looks?|is|sounds?) "
            r"(?:all )?(?:good|right|great|fine|perfect|nice|ok|okay)",
        ),
        ("fine", r"(?:all |very )?good|(?:nice|good|great) (?:work|job)|awesome|cool"),
        ("fine", r"yes|yeah|yep|ok|okay|sure|actually|perfect|great"),
        (
            "thanks",
            r"(?:thanks|thank you)(?: (?:so much|very much|a lot|again))?|thx|please|cheers",
        ),
        (
            "thanks",
            r"(?:hi|hey|hello)(?: (?:there|man|guys))?|(?:good )?(?:morning|afternoon|evening)",
        ),
        (
            "bye",
            r"(?:call me|talk to you|see you|talk)(?: (?:later|soon|today|tomorrow))?"
            r"|let me know",
        ),
        ("thanks", r"no rush|have a (?:good|nice|great) (?:day|one|evening|weekend)"),
        # Why the customer is careful. It never puts a line in the total.
        (
            "reason",
            rf"{_HE} (?:is on {_ANY}(?:tight )?budget|called"
            rf"|is not sure(?: yet)?(?: about (?:it|{_THING}))?"
            r"|wants? to (?:think about it|keep it cheap|save (?:some )?money))"
            r"|(?:money|(?:the )?budget) is tight|otherwise (?:no|not|leave it|skip it)",
        ),
        ("not", rf"not {_THING}"),
        ("no", r"no|nope"),
    )
)
_ITEMS = {"item", "item 1", "in"}
_BESIDE = {*_ITEMS, "out", "maybe"}  # a condition beside it can be for it
_GOES_IN = {"in", "it is in"}
_JOINS = re.compile(
    r"(?:\s*(?:,(?!\d)|[()&+/:]|(?<!\S)-(?!\S)"
    r"|\b(?:and|but|then|plus|so(?! much)|because|cause|since)\b))+\s*"
)
# "Can you add it?" is no question. "Would you add it?" may be one.
_LEADS = re.compile(rf"{_OK}(?:can|could) (?:you|we {_AH}(?:{_PUT}|move|change|set|mark))\b")
_SHORT = (
    (re.compile(r"\blet's\b"), "let us"),
    (re.compile(r"\b(\w+)n't\b"), r"\1 not"),
    (re.compile(r"\b(\w+)'ll\b"), r"\1 will"),
    (re.compile(r"\b(\w+)'re\b"), r"\1 are"),
    (re.compile(r"\b(he|she|customer|everything|money|budget)'s\b"), r"\1 is"),
    (re.compile(r"\b(it|this|that)'s(?= (?:all )?(?:good|great|fine|perfect)\b)"), r"\1 is"),
    (re.compile(r"\b(it|this|that)'s(?= (?:\$|\d|an?\b))"), r"\1 is"),
    (
        re.compile(rf"\b(\w+)'s(?= (?:only|just|not|if|optional|an option|{_VERY}{_STATE})\b)"),
        r"\1 is",
    ),
)


class _Clause(NamedTuple):
    text: str
    joined: str  # what stands before it
    kind: str  # of `_CLAUSES`, or nothing
    lines: tuple[frozenset[str], ...]  # what each name in it can be
    is_plural: bool = False  # its last name, such as "motor mounts"


class _Sentence(NamedTuple):
    start: int
    end: int
    is_question: bool
    clauses: tuple[_Clause, ...]

    @property
    def is_known(self) -> bool:
        kinds = {one.kind for one in self.clauses}
        # "The belt, if needed, call me tomorrow": when to call, and not when to replace it.
        may_be_when = "bye" in kinds and not kinds.isdisjoint({"if", "if it", "when"})
        return not self.is_question and all(kinds) and not may_be_when


class Shown(NamedTuple):
    """What the words may be about beside the names of the lines."""

    lines: Mapping[int, str] = MappingProxyType({})  # by their number, as the owner last saw them
    number: int | None = None  # of the line that is asked about
    car: Set[str] = frozenset()  # the words of the quote's vehicle


def _all_names(sentence: _Sentence) -> list[frozenset[str]]:
    return [name for one in sentence.clauses for name in one.lines]


# --- The two questions ------------------------------------------------------------------------


def not_marked(
    words: str,
    message: str,
    line: str,
    others: Sequence[str],
    reply: str = "",
    shown: Shown = Shown(),  # noqa: B008  # it never changes
) -> str | None:
    """Why the words don't make this line "if needed", or None if they do.

    `line` and `others` are the names on the quote. `reply` is what the chat said before the
    message, without a quote in it.
    """
    no = (
        f"The user's words don't say plainly that \u201c{line}\u201d is only if needed, so it is "
        f"in the total. Ask only this, in these words: {to_ask('marks', line, others, shown)}"
    )
    return None if _moves("marks", words, message, (line, *others), reply, shown) else no


def not_included(
    words: str,
    message: str,
    line: str,
    others: Sequence[str],
    reply: str = "",
    shown: Shown = Shown(),  # noqa: B008  # it never changes
) -> str | None:
    """Why the words don't put this "if needed" line in the total, or None if they do."""
    no = (
        f"The user's words don't say plainly that \u201c{line}\u201d goes in the total, so nothing "
        f"changed. Ask only this, in these words: {to_ask('includes', line, others, shown)}"
    )
    return None if _moves("includes", words, message, (line, *others), reply, shown) else no


def to_ask(way: str, line: str, others: Sequence[str], shown: Shown) -> str:
    """The question with the name of the line that a plain yes settles.

    Another line may have the name too, or the app can't read it. Then its number is asked about.
    """
    asks = "Is {} only if needed?" if way == "marks" else "Should I include {} in the total?"
    name = " ".join(re.sub(r"[?!;\u201c\u201d]|\.(?!\d)", " ", line).split())
    question = asks.format(f"\u201c{name}\u201d")
    lines = _Lines(line, others, shown)
    if shown.number and _asked(way, _only_question(question), lines.names()) != {lines.key}:
        at = f"line {shown.number}"
        return f"\u201c{name}\u201d is {at}. {asks.format(at)}"
    return question


def speaks_of(message: str, line: str, others: Sequence[str], reply: str = "") -> bool:
    """Whether a message names this line, or answers a question that does."""
    lines = _Lines(line, others, Shown())
    return any(
        _names_it(one, lines.key)
        for text in (message, _only_question(reply))
        for sentence in lines.read(text)
        for one in sentence.clauses
    )


def leaves_alone(
    message: str,
    line: str,
    others: Sequence[str],
    reply: str,
    shown: Shown = Shown(),  # noqa: B008  # it never changes
) -> bool:
    """Whether a later message surely says nothing about an earlier "if needed" on this line."""
    lines = _Lines(line, others, shown)
    if speaks_of(message, line, others, reply):
        return False
    known = {"thanks", "bye", "price", "hours", "car", "rate", "good", "reason", *_BESIDE} - {"in"}
    if "?" not in reply:
        known.add("fine")  # otherwise it is a yes to something
    read = lines.read(message)
    return bool(read) and all(
        one.is_known and all(clause.kind in known for clause in one.clauses) for one in read
    )


class _Lines:
    """The lines of the quote. Two with the same name are told apart by their number only."""

    def __init__(self, line: str, others: Sequence[str], shown: Shown) -> None:
        names = tuple(sorted((line, *others)))  # the same for each line, so it is read once
        self._is_twin = _twins(names)
        self.key = _numbered(line, shown.number) if line in self._is_twin else line
        self._given = names, tuple(shown.lines.items()), frozenset(shown.car)

    def read(self, text: str) -> tuple[_Sentence, ...]:
        return _read(text, *self._given)

    def names(self) -> _Names:
        return _names_of(*self._given)


def _numbered(line: str, number: int | None) -> str:
    return f"{line}{_N}{number or ''}"


def _twins(lines: Sequence[str]) -> frozenset[str]:
    """The lines whose name another one has too."""
    called = {line: frozenset(_words(line)) for line in lines}
    count = Counter(called[line] for line in lines)
    return frozenset(line for line in lines if count[called[line]] > 1)


def _moves(
    way: str, words: str, message: str, every: tuple[str, ...], reply: str, shown: Shown
) -> bool:
    lines = _Lines(every[0], every[1:], shown)
    if (found := _quoted(words, plain(message))) is None:
        return False
    question = _only_question(reply)
    if doubt(words, message) is None:  # a plain yes
        return lines.key in _asked(way, question, lines.names())
    read = lines.read(message)
    about: tuple[frozenset[str], ...] = ()
    if not any(_all_names(one) for one in read):
        # "Do it" is a yes to what the chat asked. "Only if needed" is about the line in it.
        asks = _asked(way, question, lines.names()) if way == "includes" else frozenset()
        about = (asks,) if asks else _asked_about(question, lines.names()) if way == "marks" else ()
    return any(
        _says(way, read, at, lines.key, about)
        for at, one in enumerate(read)
        if one.start < found[1] and one.end > found[0]
    )


def _says(
    way: str,
    read: Sequence[_Sentence],
    at: int,
    line: str,
    about: tuple[frozenset[str], ...],
) -> bool:
    """Whether this sentence moves the line, and nothing around it may mean something else."""
    if not all(one.is_known for one in read):
        return False
    said = [clause for one in read for clause in one.clauses]
    if any(one.kind == "gone" and _names_it(one, line) for one in said):
        return False
    if way == "includes" and any(
        one.kind == "reason" or (one.kind == "out" and _names_it(one, line)) for one in said
    ):
        return False
    if any(_may_undo(one.clauses, line, way) for one in read[at + 1 :]):
        return False
    clauses, after = read[at].clauses, read[at + 1].clauses if at + 1 < len(read) else ()
    if way == "marks":
        return _marked(clauses, after, line, about)
    return _put_in(clauses, line, about)


def _quoted(words: str, said: str) -> tuple[int, int] | None:
    """Where the owner wrote these words."""
    wanted = plain(words).strip(" .,;:!?\"'\u201c\u201d")
    if not wanted or len(said) > _LONGEST:
        return None
    found = re.search(rf"(?<!\w){re.escape(wanted)}(?!\w)", said)
    return found.span() if found else None


def is_listed_choice(message: str, code: str) -> bool:
    """Whether the whole message chooses the part from the shop's list: "use the listed one"."""
    which = r"one (?:from|in|on) (?:the|our) (?:parts )?list|listed (?:one|part)"
    if code:
        which = rf"{which}|{re.escape(code.casefold())}"
    choice = rf"{_OK}(?:use|take|go with) (?:the )?(?:{which}){_PLEASE}[ .!]*"
    return re.fullmatch(choice, plain(message).replace(",", "")) is not None


# --- Reading ----------------------------------------------------------------------------------


def _split(said: str) -> Iterator[tuple[int, str]]:
    start = 0
    for sentence in _SENTENCES.split(said):
        yield start, sentence
        start += len(sentence)


@lru_cache(maxsize=64)
def _read(
    message: str,
    lines: tuple[str, ...],
    shown: tuple[tuple[int, str], ...],
    car: frozenset[str],
) -> tuple[_Sentence, ...]:
    said = plain(message)
    if len(said) > _LONGEST:
        return ()
    read = []
    names_of = _names_of(lines, shown, car)
    for start, sentence in _split(said):
        text, found = names_of.encoded(sentence)
        if not (text := text.strip(" .!?;")):
            continue
        clauses = tuple(_clauses(text, found))
        is_question = sentence.rstrip().endswith("?") and not _LEADS.match(text.replace(",", ""))
        read.append(_Sentence(start, start + len(sentence), is_question, clauses))
    return tuple(read)


@lru_cache(maxsize=64)
def _names_of(
    lines: tuple[str, ...], shown: tuple[tuple[int, str], ...], car: frozenset[str]
) -> _Names:
    return _Names(lines, dict(shown), car)


def _clauses(text: str, found: Sequence[tuple[str, frozenset[str]]]) -> Iterator[_Clause]:
    at, joined = 0, ""
    for match in [*_JOINS.finditer(text), None]:
        clause = text[at : match.start() if match else len(text)].strip()
        if clause:
            named = [found[ord(sign) - _FIRST] for sign in re.findall(_ITEM, clause)]
            lines = tuple(fits for _, fits in named)
            if kind := _kind(clause):
                own = tuple(_with_its_work(clause, name, fits) for name, fits in named)
                # If the work on it is not the line's, the clause is about something else.
                kind, lines = (kind, own) if all(own) else ("", lines)
            is_plural = bool(named) and re.search(r"[^s]s$", named[-1][0]) is not None
            yield _Clause(clause, joined, kind, lines, is_plural)
        if match:
            joined = match[0].strip() if clause else f"{joined} {match[0].strip()}"
            at = match.end()


@lru_cache(maxsize=1024)
def _kind(clause: str) -> str:
    if len(clause) > _LONGEST_CLAUSE:
        return ""
    return next((kind for kind, pattern in _CLAUSES if pattern.fullmatch(clause)), "")


def _with_its_work(clause: str, name: str, fits: frozenset[str]) -> frozenset[str]:
    """Of the lines with this name, those that the work in the clause is for. None if unclear."""

    def works(text: str) -> set[str]:
        return {word[:5] for word in _WORD.findall(text) if word in _WORK}

    said = works(f"{clause} {name}")
    if said:
        return frozenset(line for line in fits if said <= works(line.casefold()))
    simple = frozenset(line for line in fits if not works(line.casefold()))
    if re.search(r"\b(?:new|replace|install)\b", clause):  # that is not to resurface it
        return simple
    return simple or fits


class _Names:
    """Finds the lines of the quote in a sentence."""

    def __init__(self, lines: Sequence[str], shown: Mapping[int, str], car: frozenset[str]) -> None:
        self._twins = _twins(lines)
        self._shown = {
            at: _numbered(name, at) if name in self._twins else name
            for at, name in shown.items()
            if name in lines
        }
        self._item = {line: _own_part(line) for line in lines}
        self._own = {line: _called(item) for line, item in self._item.items()}
        self._words = {line: _words(item) for line, item in self._item.items()}
        self._any = set().union(*self._words.values()) if lines else set()
        self._found: dict[str, frozenset[str]] = {}
        self._car = _car_pattern({word for word in car if known_as(word) not in self._any})

    def encoded(self, text: str) -> tuple[str, list[tuple[str, frozenset[str]]]]:
        """The text with a sign for each name, and what each of them can be."""
        text = re.sub(r"[\0\1\ue000-\uf8ff\"\u201c\u201d]", " ", text)
        text = re.sub(r"^[; ]*sorry *, *", "sorry ", text)
        text = self._car.sub(_CAR, text)
        for pattern, long in _SHORT:
            text = pattern.sub(long, text)
        found: list[tuple[str, frozenset[str]]] = []

        def sign(name: str, fits: frozenset[str]) -> str:
            found.append((name, fits))
            return f" {chr(_FIRST + len(found) - 1)} "

        words = list(_WORD.finditer(text))
        numbered = {
            m.start(): (m.end(), self._shown.get(int(m[1]))) for m in _NUMBERED.finditer(text)
        }
        out, at, index = [], 0, 0
        while index < len(words) and len(found) < _MOST:
            begin = words[index].start()
            if numbered and (hit := numbered.get(begin) or numbered.get(begin - 1)):
                end, line = hit
                if line:
                    out += [text[at : min(begin, end)].rstrip("#"), sign("", frozenset({line}))]
                    at = end
                while index < len(words) and words[index].start() < end:
                    index += 1
                continue
            size, fits = self._at(text, words, index)
            if size:
                end = words[index + size - 1].end()
                out += [text[at:begin], sign(text[begin:end], fits)]
                at = end
            index += size or 1
        text = "".join([*out, text[at:]])
        text = re.sub(rf"(?<!\S)1(?= +{_ITEM})", "one", text)  # not all of them
        text = _NUMBER.sub(_N, text)
        return " ".join(text.split()), found

    def _at(
        self, text: str, words: Sequence[re.Match[str]], first: int
    ) -> tuple[int, frozenset[str]]:
        """The longest name that begins here, and the lines that it can be."""
        size = 0
        for word in words[first : first + _LONGEST_NAME]:
            gap = text[words[first + size - 1].end() : word.start()] if size else " "
            if gap not in (" ", "-") or not self._can_be_in_a_name(word[0], size):
                break
            size += 1
        for length in range(size, 0, -1):
            name = text[words[first].start() : words[first + length - 1].end()]
            if name not in self._found:
                self._found[name] = self._lines(name)
            if fits := self._found[name]:
                return length, fits
        return 0, frozenset()

    def _can_be_in_a_name(self, word: str, at: int) -> bool:
        return known_as(word) in self._any or (at > 0 and word in ("for", "of", "the"))

    def _lines(self, name: str) -> frozenset[str]:
        if re.search(r"^(?:replace|install)\b|\b(?:for|of|the)$", name):
            return frozenset()  # that is a verb of `_CLAUSES`, for the part and the labor alike
        verb, _, rest = name.partition(" ")
        if verb in _WORK and rest and self._lines(rest.removeprefix("the ")):
            return frozenset()  # the work is read by `_CLAUSES` too. "Machine shop" is no work.
        if whole := _SAME.get(name):
            # "The idler" is the pulley, unless there is an idler arm too.
            called_so = [ln for ln, own in self._words.items() if _words(name) <= own]
            if all(same_item(whole, self._item[line]) for line in called_so):
                name = whole
        said, called = _words(name) - {"for", "of", "the"}, _called(name)
        # "Free up the bolts" is the whole name of a line. Otherwise a "the" begins another one.
        is_whole = re.search(r"(?<!for )(?<!of )\bthe\b", name) is not None
        fits = {
            line
            for line, own in self._own.items()
            if (said == self._words[line] if is_whole else said <= self._words[line])
            and same_item(name, self._item[line])
            # "Machine shop" has no word but its work. Then all of it has to be there.
            if _names_more(self._item[line]) or called == own
        }
        exact = {line for line in fits if self._own[line] == called}
        if self._twins & (exact or fits):
            return frozenset({""})  # the name says nothing here
        # Two lines with other names, such as two tensioners: it can be either.
        if not exact and len({frozenset(self._own[line]) for line in fits}) > 1:
            return frozenset({""})
        return frozenset(exact or fits)


def _car_pattern(words: Set[str]) -> re.Pattern[str]:
    """The vehicle, as in "2010 Outback". A year or an engine alone may be another number."""
    named = [re.escape(word) for word in words if re.match(r"[a-z]", word)]
    if not named:
        return re.compile(r"(?!)")
    other = "|".join(sorted(map(re.escape, words), key=len, reverse=True))
    name = "|".join(sorted(named, key=len, reverse=True))
    more = rf"(?: (?:{other})(?![\w.%-]))*"
    return re.compile(rf"(?<![\w.$-])(?:(?:{other}) )*?(?:{name})(?![\w'-]){more}")


def _own_part(line: str) -> str:
    """The item itself. "Clutch kit with release bearing" is no bearing."""
    return re.split(r"\b(?:with|includes|for)\b", line.casefold())[0]


def _words(text: str) -> set[str]:
    return {known_as(word) for word in _WORD.findall(text)}


def _names_more(text: str) -> set[str]:
    """The words of a name but for the work on it."""
    return names(text) - _WORK - _HOLDERS


def _called(text: str) -> set[str]:
    return _names_more(text) or _words(text)


# --- What the clauses say ---------------------------------------------------------------------


def _marked(
    clauses: Sequence[_Clause],
    after: Sequence[_Clause],
    line: str,
    about: tuple[frozenset[str], ...],
) -> bool:
    """Whether this sentence says that the line is only "if needed"."""
    for at in range(len(clauses)):
        items, first, last = _target(clauses, at, about)
        if _is_one_of(line, items) and _has_one_price(clauses, first, last, after):
            return not _may_undo(clauses[last + 1 :], line, "marks")
    return False


_Target = tuple[tuple[frozenset[str], ...], int, int]


def _target(clauses: Sequence[_Clause], at: int, about: tuple[frozenset[str], ...]) -> _Target:
    """What the condition in this clause is for, and the first and last clause that say so."""
    clause, nothing = clauses[at], ((), at, at)
    if clause.kind == "if it":
        is_done = at + 1 < len(clauses) and clauses[at + 1].kind == "do it"
        return (clause.lines, at, at + 1) if is_done else nothing
    if clause.kind == "if":
        return _together(clauses, at) or (clause.lines, at, at)
    if clause.kind != "when":
        return nothing
    if re.search(r"\b(?:both|all)\b", clause.text):
        return _together(clauses, at) or nothing
    # The item beside it, with its price or hours between them.
    before = at - 1
    if before > 0 and clauses[before].kind in ("price", "hours"):
        before -= 1
    left = clauses[before] if before >= 0 and clauses[before].kind in _BESIDE else None
    right = clauses[at + 1] if at + 1 < len(clauses) else None
    if right and (right.kind not in _BESIDE or clause.text.startswith(("it ", "they ", "that "))):
        right = None
    if left and right:
        if re.search(r"\b(?:and|plus)\b", clause.joined) and not clause.text.startswith("only"):
            left = None  # "kit 450, and if needed, the flywheel"
        elif "but" in clause.joined.split() and clause.text.startswith("only"):
            right = None  # "flywheel 85 but only if needed, and the seal"
        else:
            return nothing
    if left:
        return left.lines, before, at
    if right:
        return right.lines, at, at + 1
    is_alone = not any(other.lines for other in clauses)
    return (about, at, at) if about and is_alone else nothing


def _together(clauses: Sequence[_Clause], at: int) -> _Target | None:
    """The lines of "the pump and the seal, both if needed" or "both the pump and the seal ..."

    "The kit, both motor mounts if needed" is about the mounts. So "both" and "all" count for
    more than their own name only if that is a single thing, and if nothing else is in the list.
    """
    clause, own = clauses[at], clauses[at].kind == "if"
    first = at
    while first and clauses[first - 1].kind == "item":
        first -= 1
    listed = clauses[first : at + 1 if own else at]
    word = re.search(
        rf"{_ITEM}[^{_ITEM[1:-1]}]*\b(both|all)\b" if own else r"\b(both|all)\b", clause.text
    )
    beside = listed[-1] if listed else None
    if own and not word and at and clauses[at - 1].kind == "item" and "and" in clause.joined:
        # "Both the flywheel and the seal if needed"
        first, listed, beside = at - 1, clauses[at - 1 : at + 1], clauses[at - 1]
        word = re.match(rf"{_OK}(both) ", beside.text)
    elif first:
        return None
    if word is None or beside is None or beside.is_plural:
        return None
    is_enough = len(listed) == 2 if word[1] == "both" else len(listed) > 2
    return (tuple(name for one in listed for name in one.lines), first, at) if is_enough else None


_AMOUNT = re.compile(rf"{_N}(?! (?:new )?{_ITEM})")  # "the 2 rotors" is no price


def _has_one_price(
    clauses: Sequence[_Clause], first: int, last: int, after: Sequence[_Clause]
) -> bool:
    """Whether at most one number stands with the condition. A second one, or hours: who knows?"""
    if first == 1 and clauses[0].kind == "price":
        first = 0
    said = [one.text for one in clauses[first : last + 1]]
    for one in (*clauses[last + 1 :], *after):
        if one.kind not in ("price", "hours"):
            break
        said.append(one.text)
    text = " , ".join(said)
    return len(_AMOUNT.findall(text)) <= 1 and re.search(_HOURS, text) is None


def _put_in(clauses: Sequence[_Clause], line: str, about: tuple[frozenset[str], ...]) -> bool:
    """Whether this sentence puts the line in the total: "include the flywheel"."""
    if any(one.kind in ("if", "if it", "when") for one in clauses):
        return False
    goes_in = False
    for at, clause in enumerate(clauses):
        items = clause.lines
        if clause.kind == "do it":
            before = clauses[at - 1] if at else None
            if before and before.kind in ("is bad", *_ITEMS):
                items = before.lines
            elif not any(one.lines for one in clauses):
                items = about
            goes_in = True
        elif clause.kind in _GOES_IN:
            goes_in = True
        elif clause.kind != "item" or "but" in clause.joined.split():
            goes_in = False
        if goes_in and _is_one_of(line, items):
            return not _may_undo(clauses[at + 1 :], line, "includes")
    return False


def _is_one_of(line: str, items: Sequence[frozenset[str]]) -> bool:
    return any(line in item for item in items) and all("" not in item for item in items)


def _names_it(clause: _Clause, line: str) -> bool:
    return any(line in item or "" in item for item in clause.lines)


def _may_undo(clauses: Sequence[_Clause], line: str, way: str) -> bool:
    """Whether later words may take it back: "Actually, do it"."""
    same = {"if", "when", "item", "item 1", "out"} if way == "marks" else {*_GOES_IN, *_ITEMS}
    for one in clauses:
        if re.search(r"\b(?:actually|sorry)\b", one.text):
            undoes = True  # "Sorry, the seal" can mean that one instead
        elif one.lines:
            undoes = _names_it(one, line) and one.kind not in same
        else:
            undoes = one.kind in ("", "do it", "no") or (way != "marks" and one.kind == "when")
        if undoes:
            return True
    return False


# --- What the chat asked ----------------------------------------------------------------------

_LIST = rf"(?:{_THING}(?:(?: ?, ?| and | ?, and ){_THING})*)"
_ASKS = {
    "marks": re.compile(
        rf"{_OK}(?:(?:is|are|should) {_LIST}(?: both| all| each)?(?: be)?|should i make {_LIST})"
        rf" {_AS_IF}(?: now)?"
    ),
    "includes": re.compile(
        rf"{_OK}(?:(?:should|shall) i|do you want me to) (?:include|add|put|do) {_LIST}{_IN}"
        r"(?: now)?"
        rf"|{_OK}(?:should|does|do) {_LIST}(?: be| go)? "
        rf"(?:included|in {_TOTAL})(?: now)?"
    ),
}


def _only_question(reply: str) -> str:
    """The question that a short answer is for. Nothing if the reply asks two."""
    asked = [text for _, text in _split(plain(reply)) if text.endswith("?")]
    return asked[0].strip() if len(asked) == 1 else ""


def _asked(way: str, question: str, names_of: _Names) -> frozenset[str]:
    """The lines that a yes to this question moves."""
    text, found = names_of.encoded(question)
    text = text.strip(" ?")
    if len(text) > _LONGEST_CLAUSE or _ASKS[way].fullmatch(text) is None:
        return frozenset()
    items = [_with_its_work(text, name, fits) for name, fits in found]
    if not all(items) or any("" in item for item in items):
        return frozenset()
    return frozenset().union(*items)


def _asked_about(question: str, names_of: _Names) -> tuple[frozenset[str], ...]:
    """The one line that the question is about, for an answer such as "only if needed"."""
    text, found = names_of.encoded(question)
    if re.search(r"\b(?:out|off|remove|drop|skip|without)\b", text):
        return ()  # "leave it out only if needed"?
    if len(found) != 1 or not re.search(rf"\b(?:include|{_TOTAL}|if needed|optional)\b", text):
        return ()
    fits = _with_its_work(text, *found[0])
    return (fits,) if fits and "" not in fits else ()
