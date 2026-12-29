"""Whether the owner's words make a line "if needed", or put it back in the total (ADR-0050).

The AI says which line and quotes the owner. This code decides, closed by default. A line that is
marked by mistake drops out of the total, and then the quote is too low.

So a line moves only if this file understands the whole clause: the item, its own work, its price
and the condition, and nothing else. One word that is not known here and the chat asks. A new
wording is added as a pattern of a clause, never as an exception. No I/O.

How a message is read
---------------------
1. Each name of a line on the quote becomes one sign, and each number another (`_encoded`).
2. A sentence is cut into clauses, and each clause has to fit one of `_CLAUSES` as a whole.
   One that fits none of them is unknown (kind "").
3. `_marked` and `_put_in` say which clause moves which line. A condition alone, as in "the
   flywheel, 85, if needed", goes to the item beside it. An unknown clause beside it, or later
   words on the same line, may turn it around. Then nothing moves.
"""

import re
from collections.abc import Iterator, Mapping, Sequence
from functools import lru_cache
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
_NUMBER = re.compile(r"(?:\$ ?|(?<![\w.,/-]))\d+(?:,\d{3})*(?:\.\d+)?(?![\w%/-]|[.,]\d)")
_NUMBERED = re.compile(r"(?:\b(?:line|item|number|no\.?) ?#?|#)(\d{1,3})\b(?![.,]\d)")
_HOLDERS = {"kit", "set", "assembly", "pack"}  # a clutch kit is a clutch
_SAME = {"rear main": "rear main seal"}  # said without its last word

# Work that is not simply "replace it". It has to be the line's own: to resurface a flywheel is
# not to replace it, and nobody asked for a line when they say "check the flywheel".
_WORK = word_set(
    "resurface resurfaced resurfacing machine machined machining turn turned turning grind clean "
    "cleaned cleaning inspect adjust adjusted tighten rebuild rebuilt bleed flush"
)

# --- Clauses ----------------------------------------------------------------------------------

_STATE = (
    r"(?:needed|necessary|required|worn(?: out)?|bad|shot|toast|leaking|damaged|cracked|broken"
    r"|scored|warped|glazed|failed|failing|seized|loose|noisy|rusted|burnt|out of spec)"
)
_VERY = r"(?:(?:actually|really|very|found|already|too) )*"
_IS = r"(?:is|are|looks?)"
_NOT_GOOD = rf"{_IS} not (?:good|ok|okay|fine|usable|reusable|in spec)"
_NEEDS = r"needs? (?:it|one|replacing|doing|to be (?:done|replaced))"
_SO = rf"(?:{_IS} {_VERY}{_STATE}|leaks?|{_NEEDS})"
_THEY = r"(?:it|they)"
_WHEN = r"(?:(?:only|just) )*(?:if|when)"
_IF = (
    rf"(?:{_WHEN} (?:(?:we find )?{_THEY} (?:{_SO}|{_NOT_GOOD})|{_VERY}{_STATE}|need be"
    r"|(?:we|you) (?:need|have) (?:it|them|to))"
    r"|as needed|(?:as )?(?:an option|optional))"
)
_AS_IF = rf"(?:(?:as )?{_IF})"
_UNLESS = rf"unless (?:{_THEY} )?(?:{_SO}|{_STATE})"

_OK = r"(?:(?:yes|yeah|yep|ok|okay|sure|please|actually|also|and|but|so|then|just|now|well) )*"
_WE = r"(?:(?:we will|i will|we|let us|(?:can|could|would|will) you) )?"
_AH = r"(?:(?:please|just|only|also|definitely) )*"
_THE = rf"(?:(?:the|a|an|his|her|their|my|that|new|both|all|{_N}) )*"
_WORKS = rf"(?:{'|'.join(sorted(_WORK))})"
_THING = rf"{_THE}{_ITEM}(?: {_WORKS})?"
_DO = rf"(?:do|replace|add|include|install|need|{_WORKS})"
_PUT = r"(?:make|keep|list|show|put)"
_EACH = r"(?: (?:dollars|bucks|each|apiece|hours?|hrs?|h))*"
_COST = rf"(?:(?:for|at|is) )?{_N}{_EACH}"
_PLEASE = r"(?: (?:please|pls|thanks|for now))*"
_TOTAL = r"(?:the )?(?:total|quote|estimate)"
_IN = rf"(?: (?:in|back|back in|to {_TOTAL}|in {_TOTAL}))*"
_TOO = r"(?: (?:too|also|please|pls|then|now|after all|thanks))*"

_CLAUSES: tuple[tuple[str, re.Pattern[str]], ...] = tuple(
    (kind, re.compile(rf"{_OK}(?:{pattern})"))
    for kind, pattern in (
        # A line and its condition: "resurface the flywheel if needed 85".
        (
            "if",
            rf"(?:{_WE}{_AH}{_DO} )?{_THING}(?: {_COST})?(?: {_IS})?(?: both| all| each)?"
            rf" {_AS_IF}(?: {_COST})?{_PLEASE}",
        ),
        ("if", rf"{_WE}{_AH}{_PUT} {_THING}(?: down)?(?: both| all| each)? {_AS_IF}{_PLEASE}"),
        ("if", rf"{_AS_IF} (?:(?:on|for) )?(?:{_WE}{_AH}{_DO} )?{_THING}(?: {_COST})?"),
        (
            "if",
            rf"(?:{_WE}do not (?:do|replace|{_WORKS})|skip|hold|no) {_THING} {_UNLESS}{_PLEASE}",
        ),
        ("if", rf"if {_THING} (?:{_SO}|{_NOT_GOOD}) (?:do|replace|{_WORKS}) (?:it|them)"),
        # "If the pump leaks" still needs "replace it".
        ("if it", rf"if {_THING} (?:{_SO}|{_NOT_GOOD})"),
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
        ("in", rf"{_WE}{_AH}(?:put|count) {_THING}(?: back)? (?:back )?in(?: {_TOTAL})?{_TOO}"),
        ("it is in", rf"{_THING} (?:(?:is|are) needed|{_NEEDS}){_TOO}"),
        (
            "it is in",
            rf"{_THING} (?:is|are) not (?:(?:just|only) )?(?:optional|an option|if needed){_TOO}",
        ),
        (
            "it is in",
            r"(?:(?:the )?customer|he|she|they) "
            rf"(?:(?:approved|said yes to) {_THING}|wants {_THING} done){_TOO}",
        ),
        ("is bad", rf"{_THING} {_SO}"),
        (
            "do it",
            rf"{_WE}{_AH}(?:do|include|add|replace|{_WORKS}) (?:it|them){_IN}{_TOO}(?: {_COST})?",
        ),
        # The item alone, or with its price. Neither says whether it is in the total.
        ("item", rf"{_THING}"),
        ("item 1", rf"(?:{_WE}{_AH}{_DO} )?{_THING}(?: {_COST})?"),
        ("item 1", rf"(?:take|leave|keep) {_THING} out of {_TOTAL}"),
        ("item 1", rf"{_WE}{_AH}keep {_THING}"),
        ("price", _COST),
        ("fine", r"(?:(?:that|it|this) )?(?:looks?|is) (?:good|right|great|fine)|thanks|thank you"),
        ("fine", r"yes|yeah|yep|ok|okay|sure|please|actually|perfect|great"),
        ("no", r"no|nope"),
    )
)
_ITEMS = {"item", "item 1", "in"}  # a condition beside it can be for it
_GOES_IN = {"in", "it is in"}
_KNOWN_ALONE = {"price", "fine"}
_JOINS = re.compile(r"(?:\s*(?:,(?!\d)|[()&+/:]|(?<!\S)-(?!\S)|\b(?:and|but|then|plus|so)\b))+\s*")
_OTHER_ITEM = re.compile(rf"(?:[a-z]{{3,}} ){{1,4}}(?:for |at )?{_N}{_EACH}")  # "brake fluid 12"
_LEADS = re.compile(rf"{_OK}(?:can|could|would|will) you\b")  # "can you add it?" is no question
# In a later sentence without a name these may be about the line, whatever they say.
_BACK = re.compile(
    r"\b(?:it|its|them|that|this|those|these|no|not|never|wait|actually|instead|scratch|forget|cancel"
    r"|hold|skip|leave|total|changed?|mind|thought|everything|all|both|included?|add|do|done|ahead"
    rf"|approved?|agreed?|wants?|needs?|replace|{_STATE})\b"
)
_SHORT = (
    (re.compile(r"\blet's\b"), "let us"),
    (re.compile(r"\b(\w+)n't\b"), r"\1 not"),
    (re.compile(r"\b(\w+)'ll\b"), r"\1 will"),
    (re.compile(r"\b(\w+)'re\b"), r"\1 are"),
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


class _Sentence(NamedTuple):
    start: int
    end: int
    is_question: bool
    clauses: tuple[_Clause, ...]


def _all_names(sentence: _Sentence) -> list[frozenset[str]]:
    return [name for one in sentence.clauses for name in one.lines]


# --- The two questions ------------------------------------------------------------------------


def not_marked(
    words: str,
    message: str,
    line: str,
    others: Sequence[str],
    reply: str = "",
    shown: Mapping[int, str] | None = None,
) -> str | None:
    """Why the words don't make this line "if needed", or None if they do.

    `line` and `others` are the names on the quote. `reply` is what the chat said before the
    message, without a quote in it, and `shown` has the names by their number in that quote.
    """
    no = (
        f"The user's words don't say plainly that \u201c{line}\u201d is only if needed, so it is "
        "in the total. Ask that as your only question, with the name of the line: \u201cIs it "
        "only if needed?\u201d"
    )
    is_so = _moves("marks", words, message, (line, *others), reply, shown)
    return None if is_so else no


def not_included(
    words: str,
    message: str,
    line: str,
    others: Sequence[str],
    reply: str = "",
    shown: Mapping[int, str] | None = None,
) -> str | None:
    """Why the words don't put this "if needed" line in the total, or None if they do."""
    no = (
        f"The user's words don't say plainly that \u201c{line}\u201d goes in the total, so nothing "
        "changed. Ask that as your only question, with the name of the line."
    )
    is_so = _moves("includes", words, message, (line, *others), reply, shown)
    return None if is_so else no


def speaks_of(message: str, line: str, others: Sequence[str], reply: str = "") -> bool:
    """Whether a message names this line, or answers a question that does."""
    lines = _sorted(line, *others)
    return any(
        line in found
        for text in (message, _only_question(reply))
        for sentence in _read(text, lines, ())
        for found in _all_names(sentence)
    )


def _moves(
    way: str,
    words: str,
    message: str,
    every: tuple[str, ...],
    reply: str,
    shown: Mapping[int, str] | None,
) -> bool:
    line, lines = every[0], _sorted(*every)
    if (found := _quoted(words, plain(message))) is None:
        return False
    numbers = tuple((shown or {}).items())
    question = _only_question(reply)
    if doubt(words, message) is None:  # a plain yes
        return line in _asked(way, question, lines, numbers)
    sentences = _read(message, lines, numbers)
    about: tuple[frozenset[str], ...] = ()
    if not any(_all_names(one) for one in sentences):
        about = _asked_about(question, lines, numbers)
    is_so = False
    for one in sentences:
        if is_so and _may_undo(one.clauses, line, way):
            return False
        if one.start < found[1] and one.end > found[0] and not one.is_question:
            decide = _marked if way == "marks" else _put_in
            is_so = decide(one.clauses, line, about) or is_so
    return is_so


def _sorted(*lines: str) -> tuple[str, ...]:
    return tuple(sorted(set(lines)))  # the same for each line, so that a message is read once


def _quoted(words: str, said: str) -> tuple[int, int] | None:
    """Where the owner wrote these words."""
    wanted = plain(words).strip(" .,;:!?\"'\u201c\u201d")
    if not wanted or len(said) > _LONGEST:
        return None
    found = re.search(rf"(?<!\w){re.escape(wanted)}(?!\w)", said)
    return found.span() if found else None


# --- Reading ----------------------------------------------------------------------------------


def _split(said: str) -> Iterator[tuple[int, str]]:
    start = 0
    for sentence in _SENTENCES.split(said):
        yield start, sentence
        start += len(sentence)


@lru_cache(maxsize=64)
def _read(
    message: str, lines: tuple[str, ...], shown: tuple[tuple[int, str], ...]
) -> tuple[_Sentence, ...]:
    said = plain(message)
    if len(said) > _LONGEST:
        return ()
    read = []
    names_of = _Names(lines, dict(shown))
    for start, sentence in _split(said):
        text, found = names_of.encoded(sentence)
        text = text.strip(" .!?;")
        clauses = tuple(_clauses(text, found))
        is_question = sentence.rstrip().endswith("?") and not _LEADS.match(text)
        read.append(_Sentence(start, start + len(sentence), is_question, clauses))
    return tuple(read)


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
            yield _Clause(clause, joined, kind, lines)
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

    def __init__(self, lines: Sequence[str], shown: Mapping[int, str]) -> None:
        self._shown = {at: name for at, name in shown.items() if name in lines}
        self._item = {line: _own_part(line) for line in lines}
        self._own = {line: _called(item) for line, item in self._item.items()}
        self._words = {line: _words(item) for line, item in self._item.items()}
        self._any = set().union(*self._words.values()) if lines else set()
        self._found: dict[str, frozenset[str]] = {}

    def encoded(self, text: str) -> tuple[str, list[tuple[str, frozenset[str]]]]:
        """The text with a sign for each name, and what each of them can be."""
        text = re.sub(r"[\0\ue000-\uf8ff\"\u201c\u201d]", " ", text)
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
        text = _NUMBER.sub(_N, "".join([*out, text[at:]]))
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
        name = _SAME.get(name, name)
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
        # Two lines with other names, such as two tensioners: it can be either.
        if not exact and len({frozenset(self._own[line]) for line in fits}) > 1:
            return frozenset({""})
        return frozenset(exact or fits)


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


def _marked(clauses: Sequence[_Clause], line: str, about: tuple[frozenset[str], ...]) -> bool:
    """Whether this sentence says that the line is only "if needed"."""
    for at in range(len(clauses)):
        target = _target(clauses, at, about)
        if target and _is_one_of(line, target[0]) and _stands(clauses, *target[1:], line):
            return True
    return False


def _target(
    clauses: Sequence[_Clause], at: int, about: tuple[frozenset[str], ...]
) -> tuple[tuple[frozenset[str], ...], int, int] | None:
    """What the condition in this clause is for, and the first and last clause that say so."""
    clause = clauses[at]
    before, after = clauses[:at], clauses[at + 1 : at + 2]
    if clause.kind == "if it":
        return (clause.lines, at, at + 1) if after and after[0].kind == "do it" else None
    if clause.kind not in ("if", "when"):
        return None
    run = 0
    while run < at and clauses[at - run - 1].kind in _ITEMS | {"price"}:
        run += 1
    group = re.search(r"\b(both|all)\b", clause.text)
    if clause.kind == "if" and at and clauses[at - 1].kind in _ITEMS:
        # "Both the flywheel and the seal if needed"
        group = group or re.match(rf"{_OK}(both)\b", clauses[at - 1].text)
    if group:
        items = [found for one in clauses[at - run : at + 1] for found in one.lines]
        is_enough = len(items) == 2 if group[1] == "both" else len(items) > 1
        return (tuple(items), at - run, at) if is_enough else None
    if clause.kind == "if":
        return clause.lines, at, at
    if any(not one.kind for one in (*before[-1:], *after)):
        return None
    left = next((one for one in reversed(before[at - run :]) if one.kind in _ITEMS), None)
    right = after[0] if after and after[0].kind in _ITEMS else None
    if left and right:
        if re.search(r"\b(?:and|plus)\b", clause.joined) and not clause.text.startswith("only"):
            left = None  # "kit 450, and if needed, the flywheel"
        elif "but" in clause.joined.split() and clause.text.startswith("only"):
            right = None  # "flywheel 85 but only if needed, and the seal"
        else:
            return None
    if left and clause.text.startswith(("it ", "they ", "that ")):
        right = None
    if one := left or right:
        return (one.lines, at - run, at) if one is left else (one.lines, at, at + 1)
    is_alone = all(other.kind in {"when", "price", "fine", "no"} for other in clauses)
    return (about, at, at) if about and is_alone else None


def _put_in(clauses: Sequence[_Clause], line: str, about: tuple[frozenset[str], ...]) -> bool:
    """Whether this sentence puts the line in the total: "include the flywheel"."""
    if any(one.kind in ("if", "if it", "when") for one in clauses):
        return False
    goes_in = False
    for at, clause in enumerate(clauses):
        items = clause.lines
        first = at
        if clause.kind == "do it":
            before = clauses[at - 1] if at else None
            if before and before.kind in ("is bad", *_ITEMS):
                items, first = before.lines, at - 1
            elif not any(one.lines for one in clauses):
                items = about
            goes_in = True
        elif clause.kind in _GOES_IN:
            goes_in = True
        elif clause.kind != "item" or "but" in clause.joined.split():
            goes_in = False
        if goes_in and _is_one_of(line, items) and _stands(clauses, first, at, line):
            return True
    return False


def _is_one_of(line: str, items: Sequence[frozenset[str]]) -> bool:
    return any(line in item for item in items) and all("" not in item for item in items)


def _stands(clauses: Sequence[_Clause], first: int, last: int, line: str) -> bool:
    """Whether nothing around these clauses in the sentence may turn them around."""
    if first and not clauses[first - 1].kind and not clauses[first - 1].lines:
        return False  # "he said, flywheel if needed"
    if any(not one.kind and _names_it(one, line) for one in clauses):
        return False
    return not any(
        _names_it(one, line) if one.lines else not _is_harmless(one) for one in clauses[last + 1 :]
    )


def _is_harmless(clause: _Clause) -> bool:
    """Whether a clause without a line of the quote takes nothing back: "brake fluid 12"."""
    if clause.kind:
        return clause.kind in _KNOWN_ALONE
    is_other = _OTHER_ITEM.fullmatch(clause.text) is not None
    return is_other and not _BACK.search(clause.text)


def _names_it(clause: _Clause, line: str) -> bool:
    return any(line in item or "" in item for item in clause.lines)


def _may_undo(clauses: Sequence[_Clause], line: str, way: str) -> bool:
    """Whether a later sentence may take it back: "Actually, do it"."""
    same = {"if", "when", "item", "item 1"} if way == "marks" else {*_GOES_IN, *_ITEMS}
    for one in clauses:
        if one.lines:
            undoes = _names_it(one, line) and one.kind not in same
        elif one.kind:
            undoes = one.kind in ("do it", "no") or (way != "marks" and one.kind == "when")
        else:
            undoes = _BACK.search(one.text) is not None
        if undoes:
            return True
    return False


# --- What the chat asked ----------------------------------------------------------------------

_LIST = rf"(?:{_THING}(?:(?: ?, ?| and | ?, and ){_THING})*)"
_ASKS = {
    "marks": re.compile(
        rf"{_OK}(?:is|are|should) {_LIST}(?: both| all| each)?(?: be)? {_AS_IF}(?: now)?"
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


def _asked(
    way: str, question: str, lines: tuple[str, ...], shown: tuple[tuple[int, str], ...]
) -> frozenset[str]:
    """The lines that a yes to this question moves."""
    text, found = _Names(lines, dict(shown)).encoded(question)
    text = text.strip(" ?")
    if len(text) > _LONGEST_CLAUSE or _ASKS[way].fullmatch(text) is None:
        return frozenset()
    items = [_with_its_work(text, name, fits) for name, fits in found]
    if not all(items) or any("" in item for item in items):
        return frozenset()
    return frozenset().union(*items)


def _asked_about(
    question: str, lines: tuple[str, ...], shown: tuple[tuple[int, str], ...]
) -> tuple[frozenset[str], ...]:
    """The one line that the question is about, for an answer such as "only if needed"."""
    text, found = _Names(lines, dict(shown)).encoded(question)
    if len(found) != 1 or not re.search(rf"\b(?:include|{_TOTAL}|if needed|optional)\b", text):
        return ()
    fits = _with_its_work(text, *found[0])
    return (fits,) if fits and "" not in fits else ()
