"""Read a tax rate, labor rate or markup for the whole quote from the owner's words (ADR-0046).

Closed by default. A rate is taken only if every statement in the message is one that this file
knows: a rate, a price or time that a line of the quote already has, or the job itself. One word
too many and nothing is taken, because it may turn the rate around: "8.25%, but he's exempt". The
chat then asks once more. A wrong rate would price the whole quote.

So a new wording is added here as a statement, never as an exception. No I/O.

When a rate counts for the whole quote
--------------------------------------
A markup or an hourly rate can be for one line. "My", "our" and "usual" don't say which: "our markup
is 10%" may answer "What markup on the machine shop?" So it counts only if one of these holds:

1. It is sales tax, by its name. A quote has one tax rate.
2. The statement itself says so: "for this quote", "on all parts", "for everything" (`_WHOLE`).
3. The last reply asked for this rate for the whole quote (`_for_quote`), and asked nothing else
   that an amount could answer (`_HARMLESS`).
4. The last reply said nothing that could be about one line: it was empty, or had only words that
   this file knows (`_SAYS`). Nor may a line in the table below it wait for its price. Then only
   "labor is 120 an hour" counts, and only if the table asks for a labor rate too, or if every such
   line is a part.

For 3 and 4 no item may stand beside the rate: "the alternator costs me $180, 30% markup". Only
"labor rate" may, because an item has none, and "markup is 30%" after a question for the markup of
"this quote". A bare number needs more than 3: the reply asked for
that one rate alone. `_is_for_all` decides it, and the table in test_rate_findings.py checks it.

A rate is always the whole rate. "Raise it to 140" names it, and "raise it by 10" doesn't. "Plus 10
an hour" may be 10 more, so no other word for more or less is known here, and "and" joins only rates
that each say which one they are. The one exception is "add 6% tax" on a quote that has no tax yet.
It counts only if no question about a line is open, and no item stands beside it.
"""

import re
from collections.abc import Sequence, Set
from decimal import Decimal
from typing import Literal, NamedTuple

from estimator.tools.items import known_as, names, word_set
from estimator.tools.owner_words import RefusedError, message_of, spelled, where
from estimator.tools.render import NOTHING_SIMILAR, START
from estimator.workspace.vehicle import Car, places_named

type Which = Literal["tax", "labor", "markup"]
RATES: tuple[Which, ...] = ("tax", "labor", "markup")

# --- Numbers ----------------------------------------------------------------------------------

_ONE = "(?:one|two|three|four|five|six|seven|eight|nine)"
_TEEN = "(?:ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen)"
_TENS = "(?:twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)"
_SPOKEN = rf"(?:{_TEEN}|{_TENS}|{_ONE}|hundred)"
_DIGITS = r"(?:\d{1,4}(?:\.\d{1,4})?|\.\d{1,4})"
_WORDS = rf"(?:a (?=hundred))?{_SPOKEN}(?:(?: and |[ -]){_SPOKEN})*"
_POINT = rf" point (?:\d{{1,4}}|(?:zero|oh|{_ONE})(?: {_ONE}){{0,2}})"
_PART = r"(?:1/2|1/4|3/4|half|quarter|three[ -]quarters?)"
# What stands right beside it must not belong to it: "6 to 7" is no word, but "6-7" and "6/7" are.
_NUMBER = re.compile(
    rf"(?<![\w.,/-])(?:{_DIGITS}|{_WORDS})(?:{_POINT}|[ -]\d/\d| and (?:a )?{_PART})?"
    r"(?![\w-]|/(?! ?h)|[.,]\d)"
)
_FRACTION = re.compile(rf"(?P<whole>.*?)(?: and (?:a )?|[ -])(?P<part>{_PART})")
_SHORT = re.compile(rf"(one|two)[ -]({_TEEN}|{_TENS}(?:[ -]{_ONE})?)")  # "one thirty five"
_PARTS = {"1/2": "0.5", "half": "0.5", "1/4": "0.25", "quarter": "0.25"}  # or else three quarters
_DIGIT = {"zero": "0", "oh": "0"} | {
    word: str(at) for at, word in enumerate(_ONE.strip("(?:)").split("|"), 1)
}


def _value(said: str) -> tuple[Decimal | None, bool]:
    """The number, and whether it is short for hundreds, as in "one thirty an hour"."""
    if " point " in said:
        whole, _, rest = said.partition(" point ")
        digits = "".join(_DIGIT.get(word, word) for word in rest.split())
        value = _value(whole)[0]
        fits = value is not None and value % 1 == 0 and "." not in whole
        return (Decimal(f"{value:f}.{digits}") if fits else None), False
    if fraction := _FRACTION.fullmatch(said):
        value, is_short = _value(fraction["whole"])
        if value is None or is_short or value % 1 or "." in fraction["whole"]:
            return None, False
        return value + Decimal(_PARTS.get(fraction["part"], "0.75")), False
    if re.fullmatch(_DIGITS, said):
        return Decimal(said), False
    if re.search(r"\d", said):
        return None, False
    if (value := spelled(said)) is None and (short := _SHORT.fullmatch(said)):
        hundreds = 100 if short[1] == "one" else 200
        return hundreds + (spelled(short[2]) or Decimal(0)), True
    return value, False


# --- Statements -------------------------------------------------------------------------------

# In a statement each number is written as this sign, once for each letter of it.
_SIGN = "\0"
_N = rf"{_SIGN}+"
_PERCENT = r" ?(?:%|(?:percent|pct|per cent)\b)"
_HOUR = r"(?: ?/ ?| (?:an?|per) )(?:hour|hr|h)\b| hourly\b"
_MONEY = rf"(?:\$ ?)?{_N}(?: ?(?:bucks|dollars)\b)?"
_MY = r"(?:(?:the|my|our|your) )?(?:(?:usual|normal|regular|standard) )?"
_IS = r"(?: ?[:=] ?|'s | (?:(?:is|are|at|of|should be|will be) )?)"
_GIVE = (
    r"(?:(?:use|set|put|make|charge|say|go with|let's (?:use|do|say)|(?:we|i) (?:charge|use)"
    r"|it'?s|it is|should be)(?: (?:him|her|them|the customer))? )?"
)
_START = r"(?:(?:yes|yeah|yea|yep|ok|okay|sure|please|just|actually) )*"
_END = (
    r"(?: (?:for|on) (?:this|the) (?:(?:whole|entire) )?(?:quote|estimate))?"
    r"(?: (?:then|please|pls|thanks|thank you|thx))?"
)
_FOR_IT = r"(?: (?:on|for) everything)?"
_TAX = rf"{_MY}(?:sales )?tax(?:e?s)?(?: rate)?(?: here)?"
# On a quote without a tax this can only be the tax. On any other it may be more of it.
_ADDED_TAX = rf"(?:(?:add|plus) |\+ ?){_N}{_PERCENT} {_TAX}"
_LABOR = rf"{_MY}labou?r"
_LABOR_RATE = rf"{_MY}(?:(?:shop|labou?r|hourly)(?: labou?r)?|labou?r hourly) rate"
_PARTS_OF_IT = r"(?:all (?:of )?)?(?:the |my |our )?parts"
_ON_ALL = rf"(?: (?:on|for) (?:{_PARTS_OF_IT}|everything))?"
_MARKUP = rf"{_MY}(?:parts )?mark[ -]?up(?: rate)?"


def _changed(name: str) -> str:
    """ "Raise the labor rate to". The "to" names all of the new rate. "By" and nothing don't."""
    moves = r"(?:raise|increase|bump|lower|reduce|decrease|drop|cut|bring|take|move)"
    return (
        rf"(?:(?:change|set|put|make) {name} (?:back )?(?:to|at)"
        rf"|{moves} {name} (?:(?:up|down|back) )?to) "
    )


def _patterns(*patterns: str) -> re.Pattern[str]:
    return re.compile("|".join(f"(?:{_START}{pattern}{_END})" for pattern in patterns))


_ONLY_RATE = (
    r"(?:my|our|the) (?:(?:usual|normal|regular|standard) )?rate"
    rf"{_IS}{_MONEY}(?:{_HOUR})?"
)
_ONLY_PERCENT = rf"{_GIVE}{_N}{_PERCENT} (?:on|for) (?:{_PARTS_OF_IT}|everything)"
_RATE: dict[Which, re.Pattern[str]] = {
    "tax": _patterns(
        rf"{_GIVE}{_TAX}{_IS}{_N}(?:{_PERCENT})?",  # "tax is 8.25", "tax 8.25%"
        rf"{_changed(_TAX)}{_N}(?:{_PERCENT})?",
        _ADDED_TAX,
        rf"{_GIVE}{_N}(?:{_PERCENT})? (?:for )?{_TAX}",  # "charge him 0 percent tax"
    ),
    # Only with "an hour" or "rate". "Labor is 400" is the price of a job.
    "labor": _patterns(
        rf"{_GIVE}{_LABOR_RATE}{_IS}{_MONEY}(?:{_HOUR})?{_FOR_IT}",
        rf"{_changed(_LABOR_RATE)}{_MONEY}(?:{_HOUR})?{_FOR_IT}",
        rf"{_GIVE}{_LABOR}{_IS}{_MONEY}(?:{_HOUR}){_FOR_IT}",
        rf"{_changed(_LABOR)}{_MONEY}(?:{_HOUR}){_FOR_IT}",
        rf"{_GIVE}{_MONEY}(?:{_HOUR})(?: (?:for )?{_LABOR})?{_FOR_IT}",
        _ONLY_RATE,
    ),
    "markup": _patterns(
        rf"{_GIVE}{_MARKUP}{_ON_ALL}{_IS}{_N}(?:{_PERCENT})?{_ON_ALL}",
        rf"{_changed(_MARKUP + _ON_ALL)}{_N}(?:{_PERCENT})?",
        rf"{_GIVE}{_N}(?:{_PERCENT})? {_MARKUP}{_ON_ALL}",
        rf"mark (?:{_PARTS_OF_IT}|everything) up {_N}{_PERCENT}",
        rf"mark up (?:{_PARTS_OF_IT}|everything) {_N}{_PERCENT}",
        rf"{_GIVE}{_N}(?:{_PERCENT})? over (?:my |our )?cost{_ON_ALL}",
        rf"{_GIVE}(?:my |our )?cost plus {_N}{_PERCENT}{_ON_ALL}",
        _ONLY_PERCENT,
    ),
}
# "Labor 130" in a list. It is about labor, and may be a price as well.
_LABOR_ONLY = _patterns(rf"{_LABOR}{_IS}{_MONEY}")
_ALONE = _patterns(
    rf"(?:(?:it'?s|it is|should be|use|say|go with) )?{_N}(?:{_PERCENT})?",
    rf"{_MONEY}(?:{_PERCENT})? is what (?:i|we) charge",
)
_IS_THE = r"(?: ?[:=] ?|'s | (?:(?:is|should be|will be) ))"
# With the name first. "6% tax" beside something else may be on top of it.
_TAX_IS = _patterns(rf"{_TAX}{_IS_THE}{_N}{_PERCENT}")
_LABOR_RATE_IS = _patterns(rf"{_LABOR_RATE}{_IS}{_MONEY}(?:{_HOUR})?")
_MARKUP_IS = _patterns(rf"{_MARKUP}{_IS}{_N}{_PERCENT}")
_UP = re.compile(r"\b(?:raise|increase|bump|up)\b")
_DOWN = re.compile(r"\b(?:lower|reduce|decrease|drop|cut|down)\b")
# "Tax 6 labor 130 markup 30" is a list too, if each number comes after its name.
_LISTED = rf"(?:{_TAX}|{_LABOR_RATE}|{_LABOR}|{_MARKUP}){_IS}{_MONEY}(?:{_PERCENT}|{_HOUR})?"
_LIST = re.compile(rf"{_LISTED}(?: {_LISTED}){{1,2}}")
_LIST_CUT = re.compile(rf"(?<=[{_SIGN}%a-z]) (?={_LISTED})")
_POLITE = re.compile(r"yes|yeah|yea|yep|ok|okay|sure|please|pls|thanks|thank you|thx")
_CORRECTS = re.compile(r"no|nope|actually|sorry|wait")  # only before a rate with its name
_OVER_COST = re.compile(r"over (?:my |our )?cost")
# Only these say that it is for the whole quote. "My", "our" and "usual" don't.
_WHOLE = re.compile(
    r"\b(?:everything|all (?:of )?(?:(?:the|my|our) )?parts|(?:on|for) parts|quote|estimate)\b"
)
_NAMES_LABOR = re.compile(r"\blabou?r\b|\brate\b")
_IS_ADDED = _patterns(_ADDED_TAX)
# These don't say which rate it is. So they count only if the last reply asked for this one alone.
_NEEDS_QUESTION = _patterns(_ONLY_RATE, _ONLY_PERCENT)
_CUT = re.compile(r"(?:[,;.!]+ *)?(?:\band\b|&)|[,;.!]+")
_NO_PART = re.compile(
    r"(?:no|skip|without|leave (?:out|off))(?: the)? (?P<part>[a-z' -]+?)(?: needed)?"
)

_LONGEST_TIME = 24  # hours, as in `owner_words`
_LARGEST: dict[Which, int] = {"tax": 28, "labor": 1000, "markup": 1000}
# Without a unit, "tax is 1.06" and "markup is 1.4" are factors, "labor rate" 1.5 can be hours, and
# 400 a price.
_BARE: dict[Which, tuple[int, int]] = {"tax": (2, 20), "labor": (10, 300), "markup": (10, 100)}


class Rate(NamedTuple):
    """A tax rate, labor rate or markup that the owner gave."""

    value: Decimal
    places: frozenset[int]  # which numbers in the latest message
    clause: str  # the whole statement around it, for the owner to see
    said: str = ""  # only the words for this rate

    def is_step_from(self, old: Decimal | None) -> bool:
        """Whether it goes from the `old` one the way that the owner said: "raise it to 140"."""
        if old is None:
            return True
        return not (
            (_UP.search(self.said) and self.value <= old)
            or (_DOWN.search(self.said) and self.value >= old)
        )


class Known(NamedTuple):
    """What the app has already understood of the message."""

    places: frozenset[int] = frozenset()  # the prices and times that lines of the quote have
    markups: frozenset[int] = frozenset()  # the markups that are for one line
    items: frozenset[str] = frozenset()  # the words that name those lines
    parts: frozenset[str] = frozenset()  # those of them that name a part, which has no labor rate
    work: frozenset[str] = frozenset()  # the words that name the work of the quote
    offered: frozenset[str] = frozenset()  # those for the parts that the last reply offered
    car: Car | None = None


class _Statement(NamedTuple):
    start: int
    end: int
    kind: Which | Literal["labor only", "alone", "an item", "known", "polite", "corrects"]
    is_joined: bool  # to the one before, by "and" or "&"


# --- What the chat asked ------------------------------------------------------------------------

_NAMED: dict[Which, re.Pattern[str]] = {
    "tax": re.compile(r"\btax(?: rate)?\b"),
    "labor": re.compile(r"\b(?:labor|shop|hourly) rate\b|\bhourly\b|\b(?:an?|per) hour\b"),
    "markup": re.compile(r"\bmark[ -]?up\b"),
}
# A question from these words alone asks for a rate, and a number answers nothing else. "How many
# hours at your labor rate?" has other words.
_ASKS = word_set(
    "what what's whats which how much is are the your you i we should can do does use "
    "charge add put set apply for this quote estimate job on parts to here "
    "sales tax rate labor shop shop's hourly markup mark-up mark up percent percentage a an "
    "per hour usual normal regular standard please so also now current customer want would "
    "like"
)
# What the app or the AI may say beside the quote without asking for anything else.
_SAYS = _ASKS | word_set(
    "it all right ok okay noted done here's below see added updated still need needs missing"
)


_ASKS_COST = re.compile(
    r"(?:and )?(?:what|how much) (?:do|does|did) (?P<item>[a-z' -]{1,80}) cost"
    r"(?: (?:you|us|the shop))?\?"
)


_WORD = re.compile(r"[^\s,.:!?*\"]+")


class _Asked(NamedTuple):
    rates: frozenset[Which]  # the rates that the reply clearly asks for
    is_only: bool  # whether it surely asks for nothing else
    is_only_percent: bool  # the same, or else only what a part costs. That is no percentage.
    counts: frozenset[Which]  # the rates that count for the whole quote with their name or unit
    is_open: bool = False  # whether a line below waits for its price, and nothing else was asked
    is_for_quote: bool = False  # whether every question for a rate says "for this quote"


# A markup or an hourly rate can be asked for one line: "What markup on the machine shop?" These
# words say that the question is about the whole quote.
_FOR_QUOTE = re.compile(
    r"\b(?:for|on) (?:this|the) (?:quote|estimate|job)\b|\bon (?:all (?:the )?)?parts\b"
)
# No answer to these can be a markup or an hourly rate.
_HARMLESS = re.compile(
    rf"{_ASKS_COST.pattern}|(?:and )?how many hours (?:for|does|do|should|will) [a-z' -]{{1,80}}\?"
)
_OTHER_RATES = re.compile(r"\b(?:sales )?tax(?: rate)?\b|\b(?:shop )?(?:labor|shop|hourly) rate\b")
_ONE_LINE = re.compile(r"\b(?:shop|labor|hourly|sales|here)\b")


def _for_quote(question: str, beside: Sequence[str]) -> frozenset[Which]:
    """The rates that a question wants for the whole quote. `beside` is what else was said.

    Without words for the whole quote, nothing beside the question may name anything: "Next is
    the machine shop. What markup should I use?"
    """
    rates = _rates_named(question)
    is_plain = all({*_WORD.findall(text)} <= _SAYS for text in beside)
    is_whole = is_plain and not _ONE_LINE.search(_OTHER_RATES.sub(" ", question))
    if is_whole or _FOR_QUOTE.search(question):
        return rates
    return rates & {"tax"}  # always for the whole quote


def _rates_named(words: str) -> frozenset[Which]:
    return frozenset(which for which in RATES if _NAMED[which].search(words))


# "Do you want the belt?" No amount answers it. The last words must be names of offered parts.
_OFFER = re.compile(
    r"(?:and )?(?:do you want(?: me to (?:add|include))?|should i (?:add|include|put)) "
    r"(?P<part>[a-z' -]{1,120}?)(?: (?:on it|on (?:the|this) quote|too|as well)){0,2}"
)


def _parted(question: str, offered: Set[str]) -> list[str]:
    """ "Do you want the belt, and what labor rate should I use?" as two questions."""
    offer, link, rest = re.sub(r",? and (?=what|how|which)", "\0", question).partition("\0")
    return [f"{offer}?", rest] if link and _is_offer(f"{offer}?", offered) else [question]


def _is_offer(question: str, offered: Set[str]) -> bool:
    found = _OFFER.fullmatch(question.rstrip("? "))
    words = {*found["part"].split()} - {"the", "a", "an", "new", "and"} if found else set[str]()
    return bool(words) and _are_names(words, offered)


def _is_cost_of(question: str, parts: Set[str]) -> bool:
    """Whether it asks what a part costs: "What does the belt cost you?" """
    found = _ASKS_COST.fullmatch(question)
    words = {*found["item"].split()} - _OF_JOB if found else set[str]()
    return bool(words) and _are_names(words, parts)


def _asked(reply: str, known: Known) -> _Asked:
    """What a reply asks for. The quote below it counts only if the reply itself asks nothing."""
    text = reply.replace("\u2019", "'").replace(NOTHING_SIMILAR, "").casefold()
    prose, _, quote = text.partition(START.casefold())
    needs = set(re.findall(r"\bneeds ([^*.|]+)", quote))
    # A markup or an hourly rate may be for a line that waits for its price, wherever that is said.
    # An hourly rate is no answer to "needs the hours".
    is_open = any("price" in need for need in needs)
    said = [one.strip() for one in re.split(r"(?<=[.!?\n])", prose) if one.strip()]
    sentences = [part for one in said for part in _parted(one, known.offered)]
    questions = [one for one in sentences if one.endswith("?")]

    def is_from(text: str, words: Set[str]) -> bool:
        return {*_WORD.findall(text)} <= words

    if questions:
        others = [one for one in questions if not is_from(one, {*_ASKS, "and"})]
        clear = [one for one in questions if one not in others]
        only = len(questions) == 1 and not others and sentences[-1] == questions[0]
        percent = only or (len(questions) > 1 and all(map(_ASKS_COST.fullmatch, others)))
        offers = [one for one in others if _is_offer(one, known.offered)]
        beside = [one for one in sentences if one not in clear]
        # A part has no labor rate, so "What labor rate should I use?" is not about one that was
        # offered, or whose cost was asked. It can have a markup.
        named = [one for one in beside if one not in offers and not _is_cost_of(one, known.parts)]

        def for_quote(one: str) -> frozenset[Which]:
            return _for_quote(one, beside) | (_for_quote(one, named) - {"markup"})

        rates = frozenset[Which]().union(*map(for_quote, clear))
        is_sure = all(for_quote(one) == _rates_named(one) for one in clear) and all(
            one in offers or (_HARMLESS.fullmatch(one) and not _rates_named(one)) for one in others
        )
        is_for_quote = is_sure and all(map(_FOR_QUOTE.search, clear))
        counts = rates if is_sure else frozenset[Which]()
        return _Asked(rates, only, percent, counts, is_for_quote=is_for_quote)
    rates = _rates_named(" ; ".join(needs))
    is_plain = is_from(prose, _SAYS)
    only = len(needs) == len(rates) and is_plain
    # "Labor is 120 an hour" answers "needs a labor rate", whatever else is open. And a part has no
    # labor rate, so it also counts if only parts are open.
    waiting = re.findall(r"^\|[^|\n]*\|([^|\n]*)\|.*\bneeds [^|\n]*price", quote, re.M)
    are_parts = all(names(one) and _are_names({*one.split()}, known.parts) for one in waiting)
    counts = frozenset[Which](RATES)
    if is_open:
        counts = frozenset({"labor"}) if waiting and are_parts else rates & {"labor"}
    return _Asked(rates, only, only, counts if is_plain else frozenset(), is_open)


# --- Reading the message ------------------------------------------------------------------------

# Beside a price that a line has: "the alternator costs me $180", "sell it at 300".
_OF_PRICE = word_set(
    "a an the my is are it it's for of at to will be should takes take cost costs price "
    "charge sell pay paid i me us we him her them each hour hours labor too"
) | {"labour"}
_OF_JOB = word_set("a an the my his her their for on need needs i we he she it's is")
_NEVER_PRICE = re.compile(r"%|\b(?:percent|pct|per|an|hours?|hrs?|h|labou?r|tax)\b|/")
_TIME = re.compile(r"\b(?:hours?|hrs?|h|min\w*)\b")


def _job(text: str, start: int, end: int, known: Known) -> bool:
    """Whether this only names the job of the quote: "alternator on a 2010 Outback"."""
    spans = places_named(text, known.car) if known.car else []
    inside = [span for span in spans if start <= span[0] and span[1] <= end]
    if not inside:
        return False
    for left, right in inside:
        text = f"{text[:left]}{' ' * (right - left)}{text[right:]}"
    rest = text[start:end]
    others = {word for word in re.findall(r"\S+", rest) if word not in _OF_JOB}
    return bool(known.work) and names(rest) == known.work and _are_names(others, known.work)


def _are_names(words: Set[str], items: Set[str]) -> bool:
    return all(names(word) <= items and (names(word) or known_as(word) in items) for word in words)


def _known(text: str, start: int, end: int, known: Known, spans: Sequence[tuple[int, int]]) -> str:
    """What the app knows of this statement: "an item", or only a time. Empty if it doesn't."""
    if _job(text, start, end, known):
        return "an item"
    no = _NO_PART.fullmatch(text[start:end])
    if no and _are_names({*no["part"].split()}, known.offered):
        return "known"
    places = {at for at, (left, right) in enumerate(spans) if left < end and right > start}
    if not places or not places <= known.places | known.markups:
        return ""
    if places <= known.markups:
        return "an item"
    is_time = all(_TIME.search(text[slice(*spans[at])]) for at in places)
    for left, right in (spans[at] for at in places):
        text = f"{text[:left]}{' ' * (right - left)}{text[right:]}"
    words = {word for word in re.findall(r"\S+", text[start:end]) if word not in _OF_PRICE}
    if not _are_names(words, known.items):
        return ""
    return "known" if is_time and not words else "an item"


def _is_price(text: str, reply_asks: Set[str], known: Known) -> bool:
    """Whether this can only be the price of a line, before the app has put it there.

    "$45" and "belt 45" in an answer to "The belt needs your price. What sales tax rate?" It can be
    no tax: it has a dollar sign, names a line, or is too large.
    """
    numbers = [*_NUMBER.finditer(text)]
    if len(numbers) != 1 or _NEVER_PRICE.search(text) or reply_asks & {"labor", "markup"}:
        return False
    value = _value(numbers[0][0])[0]
    left = f"{text[: numbers[0].start()]} {text[numbers[0].end() :]}".replace("$", " $ ").split()
    words = {word for word in left if word not in _OF_PRICE and word != "$"}
    is_sure = "$" in left or bool(words) or (value is not None and value > _LARGEST["tax"])
    return is_sure and value is not None and _are_names(words, known.items)


def _signs(text: str) -> str:
    return _NUMBER.sub(lambda found: _SIGN * len(found[0]), text)


def _statements(
    text: str, known: Known, spans: Sequence[tuple[int, int]], asked: Set[Which]
) -> list[_Statement]:
    """Every statement of the message. Raises RefusedError if one of them is not understood."""
    signs = _signs(text)
    cut = _LIST_CUT if _LIST.fullmatch(signs) else _CUT
    cuts = [found.span() for found in cut.finditer(signs)]
    found, start, link = list[_Statement](), 0, False
    for left, right in [*cuts, (len(signs), len(signs))]:
        part = signs[start:left]
        begin, stop = start + len(part) - len(part.lstrip()), start + len(part.rstrip())
        start = right
        ends_joined = signs[left:right].endswith(("and", "&"))
        if begin >= stop:
            link = link or ends_joined  # "and 10 an hour" has nothing before it
            continue
        kind = _kind(signs[begin:stop]) or _known(text, begin, stop, known, spans)
        may_be_price = not kind or (kind == "alone" and _CUT.search(signs))
        if may_be_price and _is_price(text[begin:stop], asked, known):
            kind = "an item"
        is_joined, link = link, ends_joined
        if not kind:
            raise RefusedError(
                "The app takes a rate only from a message that says nothing else, or beside "
                "prices and hours that are on the quote already. If the message has a price or "
                "hours, set those first and try again. Otherwise ask what the rate is."
            )
        found.append(_Statement(begin, stop, kind, is_joined))  # type: ignore[arg-type]  # one of its literals
    return found


def _kind(statement: str) -> str:
    rates = [which for which in RATES if _RATE[which].fullmatch(statement)]
    if rates:
        return rates[0] if len(rates) == 1 else ""
    kinds = {"labor only": _LABOR_ONLY, "alone": _ALONE, "polite": _POLITE, "corrects": _CORRECTS}
    return next((kind for kind, pattern in kinds.items() if pattern.fullmatch(statement)), "")


_CALLED: dict[Which, str] = {"tax": "sales tax rate", "labor": "labor rate", "markup": "markup"}


class _Found(NamedTuple):
    """A number of the message, in a statement that may be for a rate."""

    start: int
    end: int
    which: Which | None  # None if it is no rate
    value: Decimal
    problem: str  # why it can't count for the quote, or empty
    may_be_more: bool  # of a rate that the quote has: it says "add", or has no name
    said: str  # the statement


def _all_rates(
    text: str, reply: str, known: Known, spans: Sequence[tuple[int, int]]
) -> list[_Found]:
    """Every number of a message, and what it is. Raises RefusedError if any words are unclear."""
    if "?" in text:
        raise RefusedError("The user asks something there. Answer it, or ask what the rate is.")
    asked = _asked(reply, known)
    statements = _statements(text, known, spans, asked.rates)
    kinds = [one.kind for one in statements if one.kind != "polite"]
    given = ["labor" if kind == "labor only" else kind for kind in kinds]
    rates = {which for which in RATES if which in given}
    is_twice = any(given.count(which) > 1 for which in rates)
    is_corrected = "corrects" in kinds[1:]  # "6 percent tax, no, 7"
    # "45 and 6%" after "The belt needs your price. What sales tax rate should I use?"
    is_beside_price = asked.rates == {"tax"} and sorted({*kinds}) == ["alone", "an item"]
    if is_beside_price:  # "6, 60 for the belt" may be two numbers for the belt
        one = next(one for one in statements if one.kind == "alone")
        is_beside_price = re.search(_PERCENT, text[one.start : one.end]) is not None
    is_mixed = "alone" in kinds and len(kinds) > 1 and not is_beside_price
    if is_twice or is_corrected or is_mixed or given.count("alone") > 1:
        raise RefusedError("That is more than one number for a rate. Ask what the rate is.")
    for at, one in enumerate(statements):
        if not one.is_joined or _is_after_yes(text, statements[: at + 1]):
            continue
        if not (at and _says_which(text, statements[at - 1 : at + 1], asked, known.parts)):
            raise RefusedError("That may be more of a rate, and not all of it. Ask what it is.")
    found = list[_Found]()
    for own in statements:
        said = text[own.start : own.end]
        which: Which | None = None
        if own.kind == "alone":
            only = asked.is_only_percent if re.search(_PERCENT, said) else asked.is_only
            which = next(iter(asked.rates)) if only and len(asked.rates) == 1 else None
            clear = which is not None and not (which == "labor" and re.search(_PERCENT, said))
        elif own.kind == "labor only":
            # "Tax 8.25, labor 130, markup 30" answers a question for just these rates.
            which = "labor"
            clear = asked.is_only and 1 < len(rates) == len(given) and rates <= asked.rates
        elif own.kind in RATES:
            which = own.kind
            clear = _is_for_all(statements, own, said, which, asked)
        else:
            continue
        for number in _NUMBER.finditer(text, own.start, own.end):
            value = _checked(number[0], text[number.end() : own.end], said, which)
            if own.kind in RATES and value is None:  # "tax is 30%, markup 6%" is mixed up
                raise RefusedError(f"That number can't be the {_CALLED[own.kind]}. Ask what it is.")
            if own.kind == "alone" and which == "markup" and value and value > 100:
                value = None  # "130%" can be 130% of the cost
            problem = ""
            if which is None or not clear:
                problem = "That is not one clear rate for the whole quote. Ask what it is."
            elif value is None:
                problem = f"That number can't be the {_CALLED[which]}. Ask what it is."
            may_be_more = (
                (own.is_joined and statements[0].kind == "polite")
                or _IS_ADDED.fullmatch(_signs(said)) is not None
                or (which not in asked.rates and not _is_named(own.kind, said))
            )
            found.append(
                _Found(*number.span(), which, value or Decimal(0), problem, may_be_more, said)
            )
    return found


def _is_after_yes(text: str, statements: Sequence[_Statement]) -> bool:
    """ "Yes, and tax is 6%", after "Do you want the belt?" """
    *before, last = statements
    said = _signs(text[last.start : last.end])
    is_yes = bool(before) and all(one.kind == "polite" for one in before)
    return is_yes and _TAX_IS.fullmatch(said) is not None


def _says_which(text: str, joined: Sequence[_Statement], asked: _Asked, parts: Set[str]) -> bool:
    """Whether each of these is a rate with its name, or one that the last reply asked for."""
    kinds = [one.kind for one in joined]
    if sorted(kinds) == ["an item", "labor"]:
        # "The belt costs me 40 and the labor rate is 130": a part has no labor rate.
        item, rate = (
            text[joined[kinds.index(k)].start : joined[kinds.index(k)].end]
            for k in ("an item", "labor")
        )
        words = {
            *re.findall(r"\S+", _signs(item).replace("$", " ").replace(_SIGN, " "))
        } - _OF_PRICE
        is_part = bool(words) and _are_names(words, parts)
        return is_part and _LABOR_RATE_IS.fullmatch(_signs(rate)) is not None
    if joined[0].kind == "an item" or joined[-1].kind == "an item":
        # "$45 and tax 6%": a tax is never more of a price. A markup or a labor rate can be.
        return {one.kind for one in joined} <= {"an item", "tax"} | (
            {"alone"} if asked.rates == {"tax"} else set()
        )
    return all(
        one.kind == "labor only"
        or (one.kind in RATES and _is_named(one.kind, text[one.start : one.end]))
        or one.kind in asked.rates & asked.counts
        for one in joined
    )


def _is_named(which: str, said: str) -> bool:
    """Whether a rate has its name. "10 an hour" and "30% on parts" have none."""
    return not _NEEDS_QUESTION.fullmatch(_signs(said)) and (
        which != "labor" or _NAMES_LABOR.search(said) is not None
    )


def _checked(number: str, after: str, said: str, which: Which | None) -> Decimal | None:
    """The value, if it can be this rate."""
    value, is_short = _value(number)
    if value is None or which is None:
        return None
    unit = _HOUR if which == "labor" else _PERCENT
    is_bare = re.match(rf"(?: ?(?:bucks|dollars))?(?:{unit})", after) is None
    least, most = _BARE[which]
    if which == "labor" and " rate" in said:
        most = _LARGEST[which]
    fits = (
        value <= _LARGEST[which]
        and value == round(value, 2 if which == "labor" else 4)
        and (which != "labor" or value > 0)
        and not (is_short and (which != "labor" or is_bare))
        and (not is_bare or not value or least <= value <= most)
    )
    return value if fits else None


def rate_places(message: str, reply: str, known: Known = Known()) -> frozenset[int]:  # noqa: B008
    """Which numbers of a message are a rate, so that no line takes them for a price."""
    read = message_of(message)
    spans = [(amount.start, amount.end) for amount in read.amounts]
    try:
        found = _all_rates(read.text, reply, known, spans)
    except RefusedError:
        return frozenset()
    return frozenset().union(*(_places(one, spans) for one in found if not one.problem))


def may_be_labor_rate(message: str, reply: str) -> frozenset[int]:
    """Which numbers may answer a question for the labor rate, if the app can't be sure.

    "Labor 120, the belt is 120 too": 120 is too much for hours, so the hours of the line stay.
    """
    read = message_of(message)
    if "labor" not in _asked(reply, Known()).rates:
        return frozenset()
    signs, start = _signs(read.text), 0
    found = set[int]()
    for left, right in [*(cut.span() for cut in _CUT.finditer(signs)), (len(signs), len(signs))]:
        if _LABOR_ONLY.fullmatch(signs[start:left].strip()):
            found |= {
                at
                for at, one in enumerate(read.amounts)
                if start <= one.start < left
                and one.value is not None
                and _LONGEST_TIME < one.value <= _BARE["labor"][1]
            }
        start = right
    return frozenset(found)


def is_said_as_rate(message: str, reply: str, place: int, *, items: Set[str] = frozenset()) -> bool:
    """Whether a number that is no price can only be a rate, also if the app takes it for none.

    "Tax is 60" is no price of a part. Nor is any number, by itself, an answer to a question that
    asked only for rates: "around 8".
    """
    read = message_of(message)
    amount = read.amounts[place]
    signs = _signs(read.text)
    start = max((cut.end() for cut in _CUT.finditer(signs) if cut.end() <= amount.start), default=0)
    ends = (cut.start() for cut in _CUT.finditer(signs) if cut.start() >= amount.end)
    end = min(ends, default=len(signs))
    start += len(signs[start:end]) - len(signs[start:end].lstrip())
    kind = _kind(signs[start:end].strip())
    if kind in RATES and _is_named(kind, read.text[start:end].strip()):
        return True
    asked = _asked(reply, Known())
    if "labor" not in asked.rates and "$" in read.text[max(amount.start - 2, 0) : amount.end]:
        return False
    known = Known(items=frozenset(items))
    others = rate_places(message, reply, known)
    # "45 and 6%": the 6 has answered that question.
    return bool(asked.rates) and asked.is_only and (place in others or not others)


def _places(found: _Found, spans: Sequence[tuple[int, int]]) -> frozenset[int]:
    """The same number as `owner_words` counts it. "7 point 5" is two of them there."""
    return frozenset(
        at for at, (start, end) in enumerate(spans) if start < found.end and end > found.start
    )


def read_rate(
    words: str,
    messages: Sequence[str],
    which: Which,
    replies: Sequence[str],
    *,
    is_set: bool,
    known: Known,
) -> Rate:
    """The rate in the owner's latest message, for the whole quote. Raises RefusedError.

    `words` are those that the AI quotes from it. The whole message counts, and never only these.
    `replies` has the reply before each message, which may have asked for the rate. If one
    `is_set` already, "10 an hour" could mean ten more.
    """
    message = message_of(messages[-1]) if messages else None
    if message is None or not (spots := where(words, message.text)):
        raise RefusedError(
            "The user did not write those words in the latest message. Quote them exactly, or ask."
        )
    spans = [(amount.start, amount.end) for amount in message.amounts]
    found = [
        one
        for one in _all_rates(message.text, replies[-1], known, spans)
        if any(one.start < end and one.end > start for start, end in spots)
    ]
    if len(found) != 1:
        raise RefusedError("Quote words that hold exactly one number, or ask for the rate.")
    own = found[0]
    if own.which not in (None, which):
        raise RefusedError(f"That is not one clear {_CALLED[which]}. Ask what it is.")
    if own.problem:
        raise RefusedError(own.problem)
    if is_set and own.may_be_more:  # "10 an hour", with 120 on the quote, may be 10 more
        raise RefusedError("The quote has a rate already. Ask whether this is the whole new one.")
    if not (places := _places(own, spans)):  # "one percent tax": "one" is no number elsewhere
        raise RefusedError(f"That number can't be the {_CALLED[which]}. Ask what it is.")
    return Rate(own.value, places, _sentence(message.text, own), own.said)


def _sentence(text: str, own: _Found) -> str:
    """All that the owner wrote around the number, so that the reply never shows only half of it."""
    ends = [one.end() for one in re.finditer(r"[;!?]|\.(?!\d)", text)]
    start = max((end for end in ends if end <= own.start), default=0)
    end = min((end for end in ends if end >= own.end), default=len(text))
    return text[start:end].strip(" .;")


def _is_for_all(
    statements: Sequence[_Statement], own: _Statement, said: str, which: Which, asked: _Asked
) -> bool:
    """Whether a rate with its name or unit counts for the whole quote. See the top of the file."""
    if _OVER_COST.search(said) and "%" not in said and "percent" not in said:
        return asked.is_only and asked.rates == {"markup"}  # else it can be $30 over cost
    if _NEEDS_QUESTION.fullmatch(_signs(said)):
        return asked.is_only_percent and asked.rates == {which}
    at = statements.index(own)
    is_beside_item = any(one.kind == "an item" for one in statements[max(at - 1, 0) : at + 2])
    if _IS_ADDED.fullmatch(_signs(said)):
        return bool(asked.counts) and not (is_beside_item or asked.is_open)
    if which == "tax" or _WHOLE.search(said):
        return True
    if is_beside_item and which == "markup":
        # "The belt costs me 30, markup is 30%", after "What markup should I use for this quote?"
        return asked.is_for_quote and _MARKUP_IS.fullmatch(_signs(said)) is not None
    if (is_beside_item or asked.is_open) and not (which == "labor" and _NAMES_LABOR.search(said)):
        return False
    return which in asked.counts
