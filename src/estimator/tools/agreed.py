"""Whether the owner's words are a yes to what the chat showed (ADR-0044), or a no to a part.

The model decides what a reply is about and quotes the words. This code says yes only to a
message that is built from nothing but the phrases below. Any other word, number, sign or
question is no yes, so that a new wording can't slip through. Then the quote is shown again, and
the next yes counts. Adding a phrase is safe only if it can mean nothing else.
"""

import re
from collections.abc import Collection, Iterable, Mapping, Set
from decimal import Decimal
from typing import NamedTuple

from estimator.tools.items import names as item_words
from estimator.tools.items import stem, word_set
from estimator.workspace.similar import part_numbers

_LONGEST = 300  # a plain yes is short

_GOOD = (
    r"(?:(?:all|really|very|pretty|about|just) )?"
    r"(?:good|great|fine|perfect|right|correct|ok|okay|nice|excellent|awesome)"
    r"(?: (?:(?:to|with|by|for) (?:me|us)|to go))?"
)
_IS = r"(?:is|are|looks?|sounds?|seems?)"
_THAT = r"(?:it|that|this|everything|(?:the |this )?quote|(?:the )?total|N)"
# "That look right" is a question without its "does".
_THAT_IS = rf"(?:{_THAT} (?:is|looks|sounds|seems)|(?:they|these|those) (?:are|look|sound|seem))"
_YES = "|".join(
    (
        r"yes|yep|yeah|yup|yea|ya|ok|okay|sure|good|great|perfect|fine|excellent|awesome|all good",
        r"agreed|accepted|approved|go ahead|go for it|yes,? sir|(?:all )?good to go",
        r"(?:fine|good|ok|okay) (?:by|with) (?:me|us)|\U0001f44d[\U0001f3fb-\U0001f3ff]?\ufe0f?",
        rf"(?:looks|sounds|seems) {_GOOD}",
        rf"{_THAT_IS} {_GOOD}",
        rf"(?:(?:{_THAT} )?works|(?:it|that|this) will work)(?: (?:for|with) (?:me|us))?",
        r"(?:let us )?(?:go with|use|do|send|print) (?:it|that|this|these|those|the quote)",
        r"(?:i|we) (?:accept|approve|like|love|agree with) (?:it|that|this|(?:the|this) quote)",
        r"(?:accept|approve) (?:it|that|this|(?:the|this) quote)|(?:i|we) (?:agree|accept|approve)",
        r"(?:i am|we are) (?:good to go|(?:happy|good|fine|ok|okay)(?: with (?:it|that|this))?)",
    )
)
_PDF = r"(?:make|send|print)(?: me)? (?:the|a) pdf"
# They may stand beside a yes, and are none themselves.
_BESIDE = "|".join(
    (
        rf"please|thanks|thank you|{_PDF}|(?:can|could|will|would) you (?:please )?{_PDF}\??",
        r"sweet|cool|nice|alright|all right",
        r"no (?:(?:more|other|further) )?(?:changes?|problems?|issues?|questions?|complaints?)",
        rf"(?:no|nope|nah)[ ,.]+(?:{_THAT_IS} |looks |sounds |all ){_GOOD}",
    )
)
_SIGNS = r"[ \n.,;:!()\u2014\u2013-]"
_SIGNS_HERE = re.compile(rf"{_SIGNS}*")
_SIGN = re.compile(_SIGNS)
_AND = re.compile(r"(?:and|so|then) ")
_CLAUSE = re.compile(r"[;!?\n()\u2014]|[.,:](?!\d)|\s[-\u2013]\s|\bbut\b")
_NUMBER = re.compile(r"(?<![\w$.,-])(?:\d[\d,]*(?:\.\d+)?|\.\d+)(?![\w%]|[.,]\d)")
_SHORT = {
    r"\b(that|it)'?s\b": r"\1 is",
    r"\bthey're\b": "they are",
    r"\bi'm\b": "i am",
    r"\bwe're\b": "we are",
    r"\blet'?s\b": "let us",
    r"\b(that|it)'ll\b": r"\1 will",
}


def _plain(text: str) -> str:
    lines = text.casefold().replace("\u2019", "'").splitlines()
    return "\n".join(" ".join(line.split()) for line in lines).strip()


def _written_out(text: str, numbers: Set[Decimal]) -> str:
    """Without short forms, and with N for each of these numbers."""
    for short, written in _SHORT.items():
        text = re.sub(short, written, text)
    return _NUMBER.sub(
        lambda found: "N" if Decimal(found[0].replace(",", "")) in numbers else found[0], text
    )


def _phrases(text: str, phrase: str) -> list[re.Match[str]] | None:
    """The text as a row of phrases with signs between them, or None if it is none.

    A plain pattern for the whole row tries each way to split it, and "it fits fine" said twenty
    times has millions. This looks at each stretch of words once. The longest phrase comes first.
    """
    if len(text) > _LONGEST:
        return None
    one = re.compile(phrase)
    ends = [at for at in range(1, len(text) + 1) if at == len(text) or _SIGN.match(text, at)]
    rows: dict[int, list[re.Match[str]] | None] = {len(text): []}

    def after(end: int) -> list[re.Match[str]] | None:
        """The rest of the row, if a phrase ends here."""
        signs = _SIGNS_HERE.match(text, end)
        start = signs.end() if signs else end
        if rows.get(start) is None and (word := _AND.match(text, start)):
            start = word.end()
        return rows.get(start)

    first = _SIGNS_HERE.match(text)
    start = first.end() if first else 0
    starts = [at for at in range(start, len(text)) if at == start or _SIGN.match(text, at - 1)]
    for at in reversed(starts):
        for end in reversed(ends):
            if (
                end > at
                and (rest := after(end)) is not None
                and (found := one.fullmatch(text, at, end))
            ):
                rows[at] = [found, *rest]
                break
    return rows.get(start) or None


def _is_yes(text: str, *, beside: str, more: str, numbers: Set[Decimal]) -> bool:
    """Whether the text is a row of phrases, and one of them is a yes."""
    if len(text) > _LONGEST:
        return False
    text = _written_out(text, numbers)
    yes = "|".join(filter(None, (more, _YES)))
    if _phrases(text, "|".join(filter(None, (yes, beside, _BESIDE)))) is None:
        return False
    spoken = re.sub(beside, " ", text) if beside else text  # "OK Example" is a name, not an ok
    return re.search(rf"(?<!\w)(?:{yes})(?!\w)", spoken) is not None


def _line(names: Set[str]) -> str:
    """The yes phrases that name one line: "the hours are fine", "11 works", "bearing too"."""
    words = "|".join(sorted(map(re.escape, names | {"N"}), key=len, reverse=True))
    line = rf"(?:(?:the|these|those|that|your) )?(?:{words})(?: (?:{words})){{0,9}}"
    return (
        rf"{line} (?:{_IS} {_GOOD}|works|too|also)|{line} it is"
        rf"|(?:use|do|go with) (?:the )?N(?: (?:{words}))?"
    )


def _clause_of(said: str, found: re.Match[str]) -> tuple[str, str]:
    """The clause around these words, with its question mark, and what comes after it."""
    breaks = list(_CLAUSE.finditer(said))
    start = max((mark.end() for mark in breaks if mark.end() <= found.start()), default=0)
    after = (mark.start() for mark in breaks if mark.start() >= found.end())
    end = min(after, default=len(said))
    return said[start:end].strip() + ("?" if said[end : end + 1] == "?" else ""), said[end:]


_FITS = r"(?:(?:will|both|all|do|does) )?fits?(?: (?:too|also|fine|well))?"
_IT_FITS = rf"(?:it|they|that|this|these|those) {_FITS}"
_DOES = r"(?:it|they|that|this|these|those) (?:does|do|will)"  # a yes to "Does it fit?"
_ALL_FIT = (
    r"(?:everything|(?:all|both)(?: of)? (?:(?:the|these|those|your|my) )?parts|they (?:all|both)"
    r"|(?:all|both) of (?:them|these|those)|all|both) (?:will )?fits?(?: (?:fine|well))?"
)


def doubt(
    quoted: str,
    message: str,
    *,
    customer: str = "",
    names: Set[str] = frozenset(),
    numbers: Set[Decimal] = frozenset(),
    whole: bool = True,
    parts_only: bool = False,
) -> str | None:
    """Why the latest message is no plain yes, or None if it is one.

    `whole` means a yes to the whole quote. Then all of the message counts, and it may name the
    `customer`. Otherwise only the clause around the quoted words counts, and it may use the
    `names` of the lines. If it uses none of them, all of the message counts here too.
    `numbers` are the total, or the quantities of those lines. With `parts_only` the quote has no
    labor, and a yes may say that this is right.
    """
    said, words = _plain(message), _plain(quoted).strip(" .,;:!?\"'\n")
    found = re.search(rf"(?<!\w){re.escape(words)}(?!\w)", said) if words else None
    if found is None:
        return "The user did not write those words in the latest message."
    beside = more = ""
    about = said
    if customer:
        beside = rf"(?:(?:it|that|this|the quote) is )?for {re.escape(_plain(customer))}"
    if whole and _names_quote(said):  # "It fits. Looks good"
        beside = "|".join(filter(None, (beside, _ALL_FIT, _IT_FITS)))
    if whole and parts_only:
        beside = "|".join(filter(None, (beside, _PARTS_ONLY)))
    if not whole:
        clause, _ = _clause_of(said, found)
        more = _line(names)
        # The AI chose the lines. A bare "yes" doesn't say which, so then nothing else may follow.
        if re.search(rf"(?<!\w)(?:{more})(?!\w)", _written_out(clause, numbers)):
            about, beside = clause, ""
    if _is_yes(about, beside=beside, more=more, numbers=numbers):
        return None
    return "That is not a plain yes: it asks, changes or leaves out something."


_PARTS_ONLY = r"(?:it's )?(?:parts? only|(?:just|only) (?:the )?parts?|(?:no|without) labor)"

# A yes that says itself what it is about. "Sounds good" can answer anything.
_NAMES_QUOTE = re.compile(
    r"\b(?:quote|total|pdf|everything|accept(?:ed)?|approved?)\b|\bN\b|\blooks? (?!like)"
)


def _names_quote(said: str) -> bool:
    return bool(_NAMES_QUOTE.search(re.sub(_ALL_FIT, " ", said)))  # "everything fits" does not


# A question about the quote has only these words, and the names of the lines that wait for a yes.
_OF_QUOTE = word_set(
    "do does is are was be been has have would will can could may might shall should want "
    "wants like you we i me us let know if it its it's that that's this these those they all "
    "both everything each one the your my a an of for on in to at with by from and as how "
    "what when whether here now so then ok okay alright yes please just still about up out "
    "over any far check look looks looking sound sounds seem seems see good great right "
    "correct fine perfect work works working happy comfortable agree accept accepted "
    "accepting approve approved approval confirm ready set go going ahead proceed continue "
    "move forward done complete final finalize finalise finish finished call wrap make create "
    "generate prepare produce get give send sent print export save pdf document customer "
    "client quote estimate mark lock total totals number numbers amount amounts "
    "suggested suggestion "
    "suggestions value values line lines hour hours time price prices quantity quantities "
    "labor say tell i'll we'll i'd we'd you'd you're "
)
# "Let me know if you want the belt." It waits for an answer without a question mark.
_OFFERS = re.compile(
    r"\b(?:(?:let|tell) (?:me|us)|if (?:you|i|we|it|they|this|that|these|those|all|everything)|want"
    r"|happy to|(?:just|please) say|say (?:the|so|yes)|you (?:may|might|could)"
    r"|(?:i|we) (?:can|could|will|would|should|may|might)(?!'t| not\b)|(?:i|we)'(?:ll|d)"
    r"|(?:would|should|shall|can|could|do) (?:i|we|you))\b"
)
# Those that offer to do something. Others don't count before a last question about the quote.
_ACTS = re.compile(
    r"\b(?:(?<!may )(?<!might )want|happy to|say (?:the|so|yes)"
    r"|(?:i|we) (?:can|could|will|would|should|may|might)(?!'t| not\b)"
    r"|(?:i|we)'(?:ll|d)|if you (?:like|need|prefer)"
    r"|(?:would|should|shall|can|could|do) (?:i|we|you))\b"
)
# From the start of its sentence. Trying each word as the start takes long with a long reply.
_QUESTION = re.compile(r"(?<![^.!?\n])(?:[^.!?\n]|\.(?=\d))*+\?")
_SENTENCE = re.compile(r"[.!?\n;:](?!\d)|\s[-\u2013\u2014]\s")
_CLAUSES = re.compile(
    r"[.!?\n](?!\d)|[,;:()\u2014\u2013]|\band (?=(?:i|we|you|let|tell|say|just)\b)"
)
# These only say how to answer. What they are about stands beside them.
_ONLY_SAY = word_set("let tell me us know just please say so yes the word then")
# Without one of these it is a question about something else: "Do you want labor on it?"
_JUDGES = re.compile(
    r"\b(?:good|great|right|correct|fine|perfect|ok|okay|alright"
    r"|works?(?! (?:out|up|on)\b)|happy|comfortable|agree"
    r"|accept(?:ed|ing)?|approv(?:e|ed|al)|confirm|ready|all set"
    r"|go(?! (?:up|over|at|for|into)\b)"
    r"|proceed|forward|done|finali[sz]e"
    r"|finish(?:ed)?|complete|final|send|sent|print|export|pdf|(?:sound|seem)s?"
    r"|looks?(?! (?:up|over|at|for|into)\b)|(?:lock|wrap) (?:it|this) (?:in|up)"
    r"|what you want)\b"
)


def is_for_something_else(
    message: str, prose: str, *, names: Set[str], concerns: bool = False
) -> bool:
    """Whether a plain yes may answer another question of the last reply than one about the quote.

    `prose` is that reply without the quote, and `names` are the words for the lines that the yes
    may be about. A yes to "Do you want me to add the drive belt?" accepts nothing. Closed by
    default: every question of the reply, and every offer, must be one about the quote. `concerns`
    means that the quote shows something that the AI wants checked. A yes may answer that.
    """
    said = _written_out(_plain(message), frozenset())
    if _names_quote(said):
        return False
    return concerns or not _asks_only(prose, _JUDGES, _OF_QUOTE | names)


def _asks_only(prose: str, about: re.Pattern[str], words: Set[str]) -> bool:
    """Whether every question and offer here is about this, and has no other word than these."""
    text = _plain(prose)
    questions = _QUESTION.findall(text)

    def is_known(one: str) -> bool:
        return bool(about.search(one)) and _words(one) <= words

    closes = text.rstrip("*_ ").endswith("?") and is_known(questions[-1])
    offer = _ACTS if closes else _OFFERS
    offers = [one for one in _CLAUSES.split(_QUESTION.sub("\n", text)) if offer.search(one)]
    said_so = [one for one in offers if not _words(one) <= _ONLY_SAY]
    return all(map(is_known, [*questions, *said_so]))


def _words(text: str) -> set[str]:
    found = re.findall(r"[^\s,;:?*\"()\u201c\u201d]+", text)
    return {word for word in found if re.search(r"\w", word)}


# --- A yes to the fit of a part ----------------------------------------------------------------

LABOR_WORDS = frozenset(["hour", "hours", "hr", "hrs", "labor", "time"])
_POINTS = frozenset(["the", "these", "those", "that", "this", "your", "my", "and"])
_GENERIC = frozenset(["part", "parts", "price", "number", "one", "ones"])
# They never name a line, whatever its description says: "Gasket, if not included".
_NO_NAMES = word_set(
    "it they fit fits if unless when only maybe no not never without or but than don't "
    "doesn't won't isn't"
)
# "Will you confirm that it fits?" asks for work, and "OK" is no answer to whether it does.
_ASKS_FIT = re.compile(r"^(?!.*\bwill you\b).*\bfits?\b")
_OF_ALL_PARTS = frozenset(["all", "both", "everything", "of", "these", "those", "parts", "them"])
_OF_FIT = word_set(
    "fit fits does do will it they that this the a an on part your his her car truck vehicle "
    "can you confirm and"
)
_MONEY = r"\d[\d,]*(?:\.\d\d?)?(?: each)?"


class FitAnswer(NamedTuple):
    """What a message says about the lines of a quote, if it is nothing but plain phrases."""

    fits: frozenset[str]  # the open doubts that it names with "fits"
    fine: frozenset[str]  # those that it only calls good. That can answer any question
    good: frozenset[str]  # the lines that it calls good, by name or by "the hours"
    is_it: bool  # "it fits", without a name
    is_bare: bool  # only a yes, which may answer anything
    is_all: bool  # "all parts fit"
    is_they: bool  # "they all fit", which may be about what the last reply asked
    is_both: bool  # "both fit": only if there are two


def called(*texts: str) -> frozenset[str]:
    """The words that may name a line, one or several of it: "bearing" and "bearings"."""
    text = " ".join(texts).casefold()
    words = {*re.findall(r"[\w']+", text), *(word.strip("()[],.;:#") for word in text.split())}
    words = {word for word in words if word}
    return frozenset(words | {stem(word) for word in words} | {f"{stem(word)}s" for word in words})


# Beside one of these a "fits" may be taken back, asked or about something else.
_MAY_DOUBT = re.compile(
    r"\?|n't\b|\b(?:fits?|fitting|fitment|no|not|nope|never|but|if|unless|except|only|without|maybe"
    r"|might|probably|think|guess|hope|unsure|sure|wait|hold|check|verify|ask|until|though|however"
    r"|wrong|dont|doesnt|wont|isnt)\b"
)


def fit_answer(
    message: str, lines: Mapping[str, Set[str]], open_ones: Set[str]
) -> FitAnswer | None:
    """What the owner's message says about the fit, also beside other plain news.

    "Skip the coolant. The thermostat fits": one part of the message says that it fits, and the
    rest asks, doubts and takes back nothing. Other words that could be about the fit say nothing.
    """
    if (said := _fit_answer(message, lines, open_ones)) is not None:
        return said
    parts = [part for part in re.split(r"[.;!\n,](?!\d)", message) if part.strip()]
    answers = [(part, _fit_answer(part, lines, open_ones)) for part in parts]
    clear = [said for _, said in answers if said and (said.fits or said.is_it or said.is_all)]
    rest = [part for part, said in answers if not (said and said in clear)]
    if len(clear) != 1 or any(_MAY_DOUBT.search(_plain(part)) for part in rest):
        return None
    return clear[0]


def _fit_answer(
    message: str, lines: Mapping[str, Set[str]], open_ones: Set[str]
) -> FitAnswer | None:
    """What the owner's message says about the fit, or None if it has any other phrase.

    `lines` are the words that name each line, `open_ones` the lines in doubt. A name
    counts only if it is that of one line in doubt. "Line 2" is the second of `lines`. "The price is
    fine" and "that one is right" say nothing about a fit.
    """
    said = _written_out(_plain(message), frozenset())
    known = frozenset[str]().union(*lines.values(), _GENERIC) - _NO_NAMES
    word = "|".join(sorted(map(re.escape, known), key=len, reverse=True))
    item = rf"(?:(?:the|these|those|that|this|your|my) )?(?:{word})(?: (?:{word})){{0,9}}"
    item = rf"(?:(?:the )?line \d{{1,3}}|{item})"
    several = rf"{item}(?:(?:,? and |, ){item}){{0,5}}"
    fit = rf"(?P<fit>{several}) {_FITS}"
    good = rf"(?P<good>{item}) (?:{_IS} {_GOOD}|works)|(?P<too>{item}) (?:too|also)"
    money = (
        rf"(?:sell|charge|price|make) (?:(?:him|her|them) )?(?:(?:for )?(?:{item}|it|them|that) )?"
        rf"(?:(?:at|for) )?\$?{_MONEY}"
        rf"|(?:{item}|it|they|that) (?:costs?(?: me| us)? \$?|(?:is|are) \$){_MONEY}"
    )
    row = _phrases(
        said,
        rf"(?P<all>{_ALL_FIT})|{fit}|(?P<it>{_IT_FITS})|{good}|(?P<money>{money})|{_DOES}|{_YES}"
        rf"|{_BESIDE}",
    )
    if row is None:
        return None
    fits, fine, called_good = set[str](), set[str](), set[str]()
    is_it = is_after_fits = is_all = is_they = is_both = False
    for found in row:
        is_it = is_it or bool(found["it"])
        if text := found["all"]:
            is_all = True
            is_they = is_they or not re.search(r"\bparts\b|everything", text)
            is_both = is_both or "both" in text.split()
        # "The kit fits, the bearing too", or "yes, take it off, the bearing too".
        if text := found["too"]:
            (fits if is_after_fits else fine).update(_named(text, lines, open_ones))
        is_after_fits = bool(found["fit"] or (is_after_fits and found["too"]))
        if text := found["fit"]:
            which = _named(text, lines, open_ones)
            parts = [text] if which else re.split(r",? and |, ", text)
            for part in parts:
                fits |= _named(part, lines, open_ones)
                is_it = is_it or {*part.split()} <= _POINTS | _GENERIC
        if text := found["good"]:
            fine |= _named(text, lines, open_ones)
            words = {*text.split()} - _POINTS
            called_good |= {key for key, own in lines.items() if words <= own}
    # With a name in the message, "it" is that part.
    is_it = is_it and not (fits or fine)
    is_bare = not any(found.lastgroup for found in row)
    named = frozenset(fits), frozenset(fine), frozenset(called_good)
    return FitAnswer(*named, is_it, is_bare, is_all, is_they, is_both)


def _named(text: str, lines: Mapping[str, Set[str]], open_ones: Set[str]) -> set[str]:
    """The one part in doubt with every word of this name, or nothing. It can be on two lines."""
    words = {*text.split()} - _POINTS
    by_name = {key for key in open_ones if words <= lines[key]}
    if number := re.fullmatch(r"(?:the )?line (\d+)", text):
        keys = [*lines]
        here = {*keys[int(number[1]) - 1 : int(number[1])]} & open_ones
        return here if by_name <= here else set()
    if not item_words(" ".join(words)) and not part_numbers(" ".join(words)):
        return set()  # such as "the price" or "that one"
    return by_name if len({frozenset(lines[key]) for key in by_name}) == 1 else set()


def how_to_name(key: str, lines: Mapping[str, Set[str]], open_ones: Set[str], name: str) -> str:
    """What the owner can write to say that this part fits. It is tried first, so it works."""
    first = re.split(r"[,(]", _plain(name))[0]
    for text in (first, _plain(name)):
        said = f"the {' '.join(re.findall(r"[\w'/-]+", text))} fits"
        answer = fit_answer(said, lines, open_ones)
        if answer and key in answer.fits and re.search(r"[^\W\d_]{3}", text):
            return said
    return f"line {[*lines].index(key) + 1} fits"


# What a reply may say beside the quote. The first set is for a sentence that names a part, so that
# "the bearing is only for a 2015" is none of them. Any other word means that the app asks again.
_LISTS = word_set(
    "the a an and i i've we we've have has added add put set updated is are on in to for with your "
    "you this it here here's now also new quote estimate line lines part parts labor hours price"
)
_REPORTS = _LISTS | word_set(
    "all right alright ok okay done got great perfect good thanks thank please yes sure ready "
    "finished complete look looks check below above that that's it's its these them they "
    "everything "
    "total tax rate pdf customer changed made up at of let me know if so say when"
)
# These say nothing about which part "it" is.
_ABOUT_IT = word_set(
    "fit fits doubt sure unsure whether may might could not doesn't don't won't isn't think comes "
    "come came from past job another other vehicle car truck year engine model picked was were "
    "before but because only by one make see does do will can tell want until need"
)
_OF_ALL = re.compile(r"\b(?:quote|estimate|total|everything|pdf)\b")


def _own(names: Set[str]) -> set[str]:
    """The words that name a part, without its years and sizes: they may be of another vehicle."""
    risky = _NO_NAMES | {"wrong", "other", "another", "out", "off"}
    return {word for word in names - risky if not word.isdigit()}


def says_no_more(
    prose: str, *, names: Set[str], vehicle: Set[str], about: Set[str] = frozenset()
) -> bool:
    """Whether a yes to the whole quote can also settle a doubt about the fit, after this reply.

    With the words for some lines in `about`, whether a yes to those lines can't be about the doubt.

    The reply may list what is on the quote and ask whether that is right. If it says anything else
    of a part, a yes may be to that: "So the bearing doesn't fit. Correct?"
    """
    if not _asks_only(prose, _JUDGES, _OF_QUOTE | about):
        return False
    text = _plain(prose)
    own = _own(names)
    questions = _QUESTION.findall(text)
    says = _SENTENCE.split(_QUESTION.sub("\n", text))
    names_part = False
    for one in says:
        words = _words(one)
        if words <= _REPORTS:
            continue
        if not words <= _LISTS | own | vehicle:
            return False
        names_part = True
    offers = [one for one in says if _OFFERS.search(one)]
    return not names_part or all(
        _OF_ALL.search(one) or _words(one) & about for one in [*questions, *offers]
    )


def asks_another(prose: str, *, names: Set[str]) -> bool:
    """Whether the reply speaks of a fit, and not by one of these names."""
    said = _plain(prose)
    return bool(re.search(r"\bfit", said)) and _words(said).isdisjoint(names)


def is_about_it(prose: str, *, names: Set[str]) -> bool:
    """Whether "it" or "they" can only be what has these `names`, after a reply with this prose.

    "I found a flywheel. Let me know if it fits" is about the flywheel. A question may be about the
    fit, or about the quote.
    """
    asks = re.compile(rf"{_JUDGES.pattern}|{_ASKS_FIT.pattern}")
    known = _REPORTS | _ABOUT_IT | _OF_FIT | _OF_QUOTE | names
    about = _OF_FIT | _OF_ALL_PARTS | _OF_QUOTE | names
    said = " ".join(_SENTENCE.split(_plain(prose)))
    return _words(said) <= known and _asks_only(prose, asks, about)


def part_asked(
    prose: str, lines: Mapping[str, Set[str]], open_ones: Set[str], vehicle: Set[str]
) -> set[str]:
    """The parts in doubt that a plain yes says fit: those that the reply asked about.

    Every question has to be about the fit and nothing else. "Do they all fit?" is about all of
    them, and "does it fit?" about the only one, if the reply names no other part.
    """
    names = frozenset[str]().union(*(lines[key] for key in open_ones))
    questions = _QUESTION.findall(_plain(prose))
    if not questions or not _asks_only(prose, _ASKS_FIT, _OF_FIT | _OF_ALL_PARTS | names | vehicle):
        return set()
    found = set[str]()
    for one in questions:
        clear = _words(one) - (_OF_FIT | _OF_ALL_PARTS | vehicle)
        both = (
            re.search(rf"(?:do|does|will|that) (.+) (?:and|or) (.+?) {_FITS}", one)
            if clear
            else None
        )
        for part in both.groups() if both else (" ".join(clear),) if clear else ():
            here = _named(" ".join(_words(part) - _OF_FIT - vehicle), lines, open_ones)
            if not here:
                return set()
            found |= here
        if clear:
            continue
        words = _words(one)
        if not is_about_it(prose, names=names | vehicle):
            return set()
        if (
            len(open_ones) == 1
            or words & {"all", "everything"}
            or ("both" in words and len(open_ones) == 2)
        ):
            found |= open_ones
        else:
            return set()
    return found


def asks_by_name(prose: str, names: Set[str], vehicle: Set[str]) -> bool:
    """Whether every question of the reply names this part, unlike "Does it fit?"."""
    own = names - _OF_FIT - _OF_ALL_PARTS - vehicle
    return all(_words(one) & own for one in _QUESTION.findall(_plain(prose)))


# --- A part number that the owner chose -----------------------------------------------------------

_NO = re.compile(r"\b(?:no|not|never|without)\b|n't\b")
_CHOOSES = word_set(
    "a an the and with for on in to of them it is i we my his her this that use put get "
    "order want need needs please part number one go replace install new quote yes ok p/n pn "
    "at each hour hours just thanks sell add costs me"
)
_COUNT = re.compile(r"\$?\d{1,3}(?:\.\d\d?)?x?|\$[\d,]+(?:\.\d\d?)?")


def without_nos(message: str) -> str:
    """The clauses of a message that have no "not" or the like: "not PB-77" gives nothing."""
    return "\n".join(part for part in _CLAUSE.split(_plain(message)) if not _NO.search(part))


def numbers_chosen(message: str, words: Collection[str]) -> set[str]:
    """The part numbers that a message chooses, and doesn't only talk about.

    Closed by default: beside the number, its clause has only `words` for the vehicle and the work,
    and those for ordering a part. A message with a question chooses nothing.
    """
    if "?" in message:
        return set()
    known = _CHOOSES | {*words}

    def is_plain(clause: str, numbers: Iterable[str]) -> bool:
        said = (word.strip("()[],.;:#") for word in clause.split())
        return all(
            word in known or word in numbers or not word or _COUNT.fullmatch(word) for word in said
        )

    clauses = [(part, part_numbers(part)) for part in without_nos(message).splitlines()]
    return {number for part, found in clauses if is_plain(part, found) for number in found}


# --- A no to a part ------------------------------------------------------------------------

_BESIDE_NO = r"please|thanks|thank you|ok|okay|yes|yeah|for now|today"
_NOT = re.compile(r"\b(do|does|did)n'?t\b")
# "No belt. Actually, add it". So does the name of the part, when it comes again.
_TURNS = re.compile(
    r"\b(?:wait|actually|again|back|never ?mind|it|that|this|them|those|these|both)\b"
)
_FROM = r"(?: (?:from|of) (?:the|this) (?:quote|estimate))?"


def clause_with(quoted: str, message: str) -> str:
    """The clause of the message that holds these words, or nothing."""
    said, words = _plain(message), _plain(quoted).strip(" .,;:!?\"'\n")
    found = re.search(rf"(?<!\w){re.escape(words)}(?!\w)", said) if words else None
    return _clause_of(said, found)[0] if found else ""


def clauses(message: str) -> list[str]:
    return [one for part in _CLAUSE.split(_plain(message)) if (one := part.strip())]


def no_doubt(
    quoted: str, message: str, *, items: Set[str], lines: Set[str], asked: bool
) -> str | None:
    """Why the latest message is no plain no to these parts, or None if it is one.

    `items` are the words that name the parts, and `lines` those that name what is on the quote.
    A clause that names a part is enough. Otherwise all of the message counts, and only if the
    chat `asked` about these parts.
    """
    said, words = (_NOT.sub(r"\1 not", _plain(text)) for text in (message, quoted))
    words = words.strip(" .,;:!?\"'\n")
    found = re.search(rf"(?<!\w){re.escape(words)}(?!\w)", said) if words else None
    if found is None:
        return "The user did not write those words in the latest message."

    def named(words: Set[str]) -> str:
        some = "|".join(sorted(map(re.escape, words), key=len, reverse=True)) or r"(?!)"
        one = rf"(?:(?:the|a|an|any|that|those|these|new) )?(?:{some})(?:e?s)?"
        return rf"{one}(?:(?: (?:and|or))? {one}){{0,6}}"

    def is_no(text: str, what: str) -> bool:
        no = "|".join(
            (
                rf"(?:no|not|skip|without|leave (?:out|off)) (?:{what})|no (?:{what}) needed",
                rf"leave (?:{what}) (?:out|off)|(?:{what}) (?:is|are) not needed",
                rf"take (?:{what}) (?:off|out){_FROM}|take (?:off|out) (?:{what})",
                rf"(?:remove|drop|delete) (?:{what}){_FROM}",
                rf"(?:(?:i|we|he|she|they|you) )?(?:do|does|did) not (?:need|want) (?:{what})",
                r"no thanks|no thank you|not needed|not this time|no|nope|nah|none",
            )
        )
        phrase = rf"(?:{no}|(?:just|only) {named(lines)}|{_BESIDE_NO})"
        return bool(_phrases(text, phrase) and re.search(rf"(?<!\w)(?:{no})(?!\w)", text))

    if len(said) <= _LONGEST:
        clause, after = _clause_of(said, found)
        if about := re.compile(rf"(?<!\w){named(items)}(?!\w)").search(clause):
            is_turned = _TURNS.search(after) or about.re.search(after)
            if is_no(clause, named(items)) and not is_turned:
                return None
        elif asked and is_no(said, r"it|that|them|those|these|any|either"):
            return None
    return "That is not a plain no to these parts."
