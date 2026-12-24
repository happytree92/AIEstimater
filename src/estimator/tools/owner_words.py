"""Read a number from the owner's own words, and refuse a clear contradiction (ADR-0042).

The AI says which line and which kind of number a reply is for, and quotes the owner's words.
`read` finds the one number in exactly those words. `clash` says why the words around it can't
mean what the AI took them for. Both read generously: words that say nothing about the line or
the kind are no reason to ask again, because the owner sees the quote before saying yes to it.
"""

import re
from collections.abc import Sequence, Set
from dataclasses import dataclass, field
from decimal import Decimal
from itertools import pairwise
from typing import Literal, NamedTuple

from estimator.tools.items import names, opposite, stem
from estimator.workspace.documents import Entry

type What = Literal["hours", "supplier_cost", "selling_price"]

# Why a number is refused, so that `quote.py` knows which lines have to wait.
type Code = Literal[
    "not_said",
    "not_one",
    "change",
    "count",
    "vehicle",
    "money",
    "hours",
    "kind",
    "work",
    "line",
    "several",
]

_ASK = "Ask the owner for one plain number, and quote their answer."
_TOO_MUCH = Decimal(100_000)
_LONGEST_JOB = Decimal(500)
# Up to this, "4 plugs" says how many. More is a time only if the owner or the question says so.
_MANY = Decimal(24)
_NEAR = 200  # how many characters around a number count. It also keeps the patterns fast.

# --- Numbers --------------------------------------------------------------------------------

_SMALL = "one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen"
_SMALL += " sixteen seventeen eighteen nineteen"
_TENS = "twenty thirty forty fifty sixty seventy eighty ninety"
_WORTH = {word: at for at, word in enumerate(_SMALL.split(), 1)}
_WORTH |= {word: at * 10 for at, word in enumerate(_TENS.split(), 2)}
_TIMES = {"hundred": 100, "thousand": 1000, "grand": 1000, "k": 1000, "": 1}
_PARTS = {"half": Decimal("0.5"), "1/2": Decimal("0.5"), "quarter": Decimal("0.25")}
_PARTS |= {"1/4": Decimal("0.25"), "3/4": Decimal("0.75"), "": Decimal(0)}
_WORD = rf"(?:{'|'.join([*_WORTH, 'hundred', 'thousand', 'grand'])})\b"
_HOUR = r"(?:hours?|hrs?|h)\b"
# "9 a quart" is for each. "48 a while back" isn't.
_UNIT = r"(?:qt|quart|gal|gallon|pc|piece|pop|unit|plug|wheel|tire|blade|can|bottle|jug|ft|foot)\b"
# "$40 a pair" is no price for one, and "2 hours a side" is no time for the job.
_SHARED = r"(?:hours?|hr|h|pair|set|side|day|week|month|axle|dozen|case|box|corner|bank)\b"
_NUMBER = re.compile(
    rf"""(?P<sign>[$€£]\ ?)?
    (?:(?P<over>\d+/\d+)
      |(?P<digits>(?:\d{{1,3}}(?:,\d{{3}})+(?!\d)|\d+)(?:\.\d+)?|(?<!\.)\.\d+)
       (?:[ -](?P<part>1/2|1/4|3/4)\b|\ ?(?P<times>k|\ hundred|\ thousand|\ grand)\b)?
      |\b(?P<words>(?:a\ (?=hundred|thousand|grand(?!\ total)))?{_WORD}(?:(?:\ and\ |[ -]){_WORD})*)
      |\b(?P<single>(?<!of\ )an?(?=\ (?:hour|hr)\b)|hour(?=\ and\ a\ half))
      |\b(?P<half>half(?:\ an?)?\b))
    (?:\ and\ (?:a\ )?(?P<and>half|quarter)\b)?
    (?:(?P<money>\ ?\$(?!\d)|[ -]?(?:dollars?|bucks?|usd|cad)\b)|(?P<hours>[ -]?{_HOUR})
      |(?P<minutes>[ -]?min(?:ute)?s?\b))?
    (?:\ and\ (?:a\ )?(?P<later>half|quarter)\b)?
    (?P<each>\ ?(?:each|ea|apiece)\b|\ (?:for\ )?(?:per|each|every)\b
      |\ an?(?=\ (?:{_UNIT}|{_SHARED}))|\ ?/(?=\ ?(?:ea\b|each\b|{_UNIT}|{_SHARED})))?""",
    re.X,
)
# Pieces of a name, a date, a clock time or a number below zero: F-150, 5W-30, 1:30, -5.
_PIECE_BEFORE = re.compile(
    r"[a-z#/]$|(?:(?<![a-z])[a-z]{1,3}|^|\s)-$|\d[:,.]$"
    r"|\b(?:group|model|stage|size|line|invoice|sku|code|part (?:number|no))(?: is)? $"
)
_PIECE_AFTER = re.compile(r"[a-z]|[/:,]\d")
# These say that the number measures or counts something else.
_MEASURE = re.compile(
    r" ?%|[ -]?(?:percent|pct|cents?|seconds?|days?|weeks?|months?|years?|miles?|mi"
    r"|km|mpg|psi|hp|horse(?:power)?|rpm|lbs?|ft|cc|ci|l|lit(?:er|re)s?|volts?|v|cyl(?:inders?)?"
    r"|speed|mm|cm|inch(?:es)?|tenths?|quarters?|thirds?|point|of|[ap]m|engine|motor|amps?"
    r"|something)\b"
)

# --- Words that change what a number means ---------------------------------------------------

_CHANGE = (
    r"\b(?:lower|raise|bump|drop|knock|cut|reduce|increase|decrease|trim|shave|deduct|subtract"
    r"|remove|add)"
)
_BARE = r"(?: (?:the|it|that|this|price|cost|labou?r|time|hours|by|about|up|down))*"
_CHANGED_BEFORE = re.compile(
    rf"\b(?:another|extra|additional|minus|less|more|from|plus) $|\+ $|{_CHANGE}{_BARE} $"
    rf"|{_CHANGE}(?: \S+){{1,5}} (?:price|cost|by) $"
)
# "Drop the price $20" changes it. "Drop links $20" and "drop the pan, 2 hours" don't.
_CHANGED_MONEY = re.compile(
    rf"\b(?:up|down) $|(?!\badd){_CHANGE} (?:the|it|that|this)\b(?!.*(?: to| at| is|:|=) $)"
)
_CHANGED_AFTER = re.compile(
    r" (?:more(?! or less)|less|extra|additional|minus|off|ago)\b"
    r"| (?:over|above|on top of)\b(?: \w+){0,4} costs?\b"
)
_OFF = re.compile(r" ?(?:%|percent)? ?off\b")

# --- Words that say what a number is for ----------------------------------------------------

_THEM = r"(?:cust(?:omers?)?|client|he|she|they|him|her|them)"
_TO_THEM = r"(?:to |the |my |a )*(?:cust(?:omer)?|client|him|her|them)\b"
_THEIRS = r"(?<!customer )(?<!customer's )(?<!his )(?<!her )"
_COSTS = re.compile(
    r"\b(?:costs?|costing|charg(?:e|es|ed|ing)|r[ua]ns?|running|bill(?:s|ed)?|sells?) (?:me|us)\b"
    rf"|{_THEIRS}\bcost(?:s|ing)?\b(?! {_TO_THEM})|\b(?:they|he|she|dealer) charged?\b"
    r"|\b(?:charges|supplier|vendor|dealer|wholesale|markup)\b"
)
_SELLS = re.compile(
    r"\b(?:sell|sells|selling|retails?|bill)\b(?! (?:me|us|was|is|came)\b)"
    r"|(?<!they )(?<!he )(?<!dealer )\bcharg(?:e|ed|ing)\b(?! (?:me|us)\b)"
    rf"|\b(?:cost|costs|price) {_TO_THEM}|\bcustomer(?:'s)? (?:cost|price)\b"
    rf"|\bto (?:the |my )?(?:cust(?:omer)?|client)\b|\b{_THEM} gets?\b"
)
_PAYS = re.compile(r"\b(?:pay|pays|paying|paid)\b")
_THEY_PAY = re.compile(
    rf"{_PAYS.pattern} (?:me|us)\b|\b{_THEM} paid\b"
    rf"|\b{_THEM}(?: (?!i |we |me )\S+){{0,3}} pay(?:s|ing)?\b"
)
_LABOR = re.compile(r"\blabou?r\b")
_WORK = re.compile(r"\b(?:labou?r|jobs?|install(?:ed|ation|ing)?|replacement|fitted)\b")
_AND_WORK = re.compile(r" ?(?:and|[&+]|with|plus) (?:the )?(?:labou?r|install)")
_TOTAL = re.compile(
    r"\b(?:total|altogether|whole|entire|everything|together|combined|both|pair"
    r"|all (?:of|them|this|that)|for the (?:set|lot|bunch))\b"
)
# What joins two names, so that one number is for both.
_JOIN = re.compile(r" ?(?:,|and|n|[&+]|w/|with|plus)(?: and)?(?: (?:the|an?|both|new|my))* ?")
_NOT_THIS = re.compile(r"\b(?:skip|no|not|leave|forget|brought|supplied|reus\w+)\b")
_IT = re.compile(r"\b(?:it|its|it's|that|that's|em)\b")
_ABOUT_CAR = re.compile(
    r"\b(?:engine|motor|year|miles|mileage|odometer|trans(?:mission)?|automatic|manual|speed|model"
    r"|trim|vin|lit(?:er|re)s?|cylinders?|size|vehicle|many)\b"
)
_ABOUT_QUOTE = re.compile(r"\b(?:hours?|labou?r|costs?|charge|prices?|pay|sell|quote)\b")

_BREAK = re.compile(r"[.!?;]+|[,()&+/]|(?<!\S)-(?!\S)|\b(?:and|n|but|then|plus|with|so)\b")
_TIGHT = re.compile(r"and|\bn\b|with|plus|[&+]")


class _Amount(NamedTuple):
    """A number with its sign and unit. One that is no price and no hours has no value."""

    start: int
    end: int
    value: Decimal | None
    kind: Literal["money", "hours", "bare"]
    each: bool


class _Clause(NamedTuple):
    start: int
    end: int
    link: str  # what stands between it and the one before
    sentence: int


class Refusal(str):
    """A sentence for the AI that says what to ask, and a code for the app."""

    __slots__ = ("code",)
    code: Code

    def __new__(cls, code: Code, sentence: str) -> Refusal:
        made = super().__new__(cls, sentence)
        made.code = code
        return made


class RefusedError(ValueError):
    """`read` found no number that can be used."""

    def __init__(self, code: Code, sentence: str) -> None:
        super().__init__(sentence)
        self.code = code


@dataclass(frozen=True)
class Number:
    """A number the owner wrote."""

    value: Decimal
    each: bool
    at: int  # which message
    place: int  # which number in it
    clause: str  # the whole statement around it, for the owner to see
    message: _Message = field(repr=False)


def _plain(text: str) -> str:
    signs = (("\u2019", "'"), ("\u2013", "-"), ("\u2014", " , "))
    fractions = (("\u00bd", " 1/2"), ("\u00bc", " 1/4"), ("\u00be", " 3/4"))
    for sign, plain in signs + fractions:
        text = text.replace(sign, plain)
    lines = (" ".join(line.split()) for line in text.casefold().splitlines())
    text = " ; ".join(line for line in lines if line)  # a new line is a new statement
    text = re.sub(rf"(?<=\d)(?=(?:{_HOUR}|(?:each|ea|ish)\b))", " ", text)  # 8hrs, 450ea
    return re.sub(r"\b(hrs?|ea)\. (?=[a-z])", r"\1 ", text)  # "8 hrs. for the clutch"


def _spelled(words: str) -> Decimal | None:
    """ "Four hundred and fifty". "Four fifty" can be two prices, so it is none."""
    total, part, last = 0, 0, ""
    for word in re.findall(r"[a-z]+", words):
        if word == "and" and last not in _TIMES:
            return None
        if word in ("thousand", "grand"):
            total, part = total + (part or 1) * 1000, 0
        elif word == "hundred":
            part = (part or 1) * 100
        elif worth := _WORTH.get(word):
            if part % 100 and not (last in _TENS.split() and worth < 10):
                return None
            part += worth
        last = last if word == "and" else word
    return Decimal(total + part)


class _Message:
    """The owner's words, with the numbers in them and the clauses they stand in."""

    def __init__(self, text: str) -> None:
        self.text = _plain(text)
        found = (self._amount(match) for match in _NUMBER.finditer(self.text))
        self.amounts = [amount for amount in found if amount]
        self.clauses = self._split()

    def _amount(self, match: re.Match[str]) -> _Amount | None:
        said = {name: (text or "").strip(" -") for name, text in match.groupdict().items()}
        if said["words"] == "one" and not said["money"] + said["hours"] + said["and"]:
            return None  # "each one is 12"
        if said["half"] and not said["hours"]:
            return None  # "half the bolts"
        value: Decimal | None = None
        if len(said["digits"]) > 12:
            value = None
        elif said["digits"]:
            value = Decimal(said["digits"].replace(",", "")) * _TIMES[said["times"]]
        elif said["words"]:
            value = _spelled(said["words"])
        elif said["single"]:
            value = Decimal(1)
        elif said["hours"] and (said["half"] or said["over"]):  # not the 1/2 bolt
            value = _PARTS.get("half" if said["half"] else said["over"])
        if value is not None and (part := said["part"] or said["and"] or said["later"]):
            round_one = said["times"] or re.search(r"(?:hundred|thousand|grand)$", said["words"])
            # "A grand and a half" is 1,500 or 1,000.50.
            value = None if round_one or value % 1 else value + _PARTS[part]
        if value is not None and said["minutes"]:
            value /= 60
        kind: Literal["money", "hours", "bare"] = "bare"
        if said["sign"] or said["money"]:
            kind = "money"
        elif said["hours"] or said["single"] or said["minutes"]:
            kind = "hours"
        start, end = match.span()
        before, after = self.text[max(0, start - 60) : start], self.text[end : end + 20]
        shared = said["each"] and re.match(rf" ?{_SHARED}", after)
        piece = said["digits"] and (
            _PIECE_BEFORE.search(before) or (said["each"] != "/" and _PIECE_AFTER.match(after))
        )
        cut = before.endswith(("buck ", "point "))  # "a buck twenty", "one point six"
        spoiled = (
            shared or piece or cut or _MEASURE.match(after) or (said["sign"] and said["hours"])
        )
        # A bare 2015 is a model year, and "the 5.0" an engine.
        year = value is not None and 1950 <= value <= 2050 and value not in (1950, 2000, 2050)
        engine = re.search(r"\b(?:an?|the) $", before) and re.fullmatch(r"\d\.\d", said["digits"])
        if spoiled or (kind == "bare" and (year or engine)):
            value = None
        return _Amount(start, end, value, kind, bool(said["each"]))

    def _split(self) -> list[_Clause]:
        """Cut the text at commas, "and" and the like, but not inside a number."""
        found: list[_Clause] = []
        inside = {at for amount in self.amounts for at in range(amount.start, amount.end)}
        start = end = sentence = 0
        breaks = [match.span() for match in _BREAK.finditer(self.text)]
        for left, right in [*breaks, (len(self.text), len(self.text))]:
            if left in inside:
                continue
            if self.text[start:left].strip():
                found.append(_Clause(start, left, self.text[end:start], sentence))
                end = left
            sentence += bool({*self.text[left:right]} & {*".!?;"})
            start = right
        return found

    def clause(self, amount: _Amount) -> _Clause:
        return next(clause for clause in self.clauses if amount.start < clause.end)

    def sentence(self, number: int) -> tuple[int, int]:
        clauses = [clause for clause in self.clauses if clause.sentence == number]
        return (clauses[0].start, clauses[-1].end) if clauses else (0, 0)

    def around(self, place: int) -> tuple[str, str]:
        """The words before and after a number in its clause, up to the next number."""
        amount = self.amounts[place]
        clause = self.clause(amount)
        start = max(clause.start, self.amounts[place - 1].end if place else 0, amount.start - _NEAR)
        following = self.amounts[place + 1].start if place + 1 < len(self.amounts) else clause.end
        end = min(clause.end, following, amount.end + _NEAR)
        return self.text[start : amount.start], self.text[amount.end : end]


# --- Reading the number ----------------------------------------------------------------------


def read(quoted: str, messages: Sequence[str], item: str = "") -> Number:
    """The one number in these words of the owner. Raises RefusedError.

    `item` is the line's name: "9 a plug" is for each plug.
    """
    words = _plain(quoted).strip(" .,;:!?\"'\u201c\u201d")
    if not words:
        raise RefusedError("not_said", "Quote the owner's exact words.")
    for at in reversed(range(len(messages))):
        text = _plain(messages[at])
        spots = list[tuple[int, int]]()
        spot = text.find(words)
        while spot >= 0 and len(spots) < 5:  # more is no answer
            whole = not (words[0].isalnum() and re.search(r"\w$|\d[.,]$", text[:spot][-2:]))
            if whole and not re.match(r"\w|[.,]\d", text[spot + len(words) :][:2]):
                spots.append((spot, spot + len(words)))
            spot = text.find(words, spot + 1)
        if spots:
            return _number(_Message(messages[at]), at, spots, item)
    raise RefusedError(
        "not_said", "The owner did not write those words. Quote them exactly, or ask."
    )


def _number(message: _Message, at: int, spots: Sequence[tuple[int, int]], item: str) -> Number:
    found = {
        place: amount.value
        for start, end in spots
        for place, amount in enumerate(message.amounts)
        if amount.value is not None and amount.start < end and amount.end > start
    }
    if len(found) != 1:
        raise RefusedError(
            "not_one", "Quote words that hold exactly one plain price or time, or ask."
        )
    place, value = found.popitem()
    _check(message, place, value)
    amount = message.amounts[place]
    start, end = message.sentence(message.clause(amount).sentence)
    clause = message.text[max(start, amount.start - _NEAR) : min(end, amount.end + _NEAR)].strip()
    return Number(value, _is_each(message, place, item), at, place, clause, message)


def _is_each(message: _Message, place: int, item: str) -> bool:
    """Whether the price is for each one: "12 each", "4 plugs at 12", or "9 a plug" for a plug."""
    head, tail = message.around(place)
    count = message.amounts[place - 1].value if place else None
    between = message.text[message.amounts[place - 1].end :] if place else ""
    counted = between.startswith(head) and re.fullmatch(r"(?: \w+){0,3} ?(?:@|at) ", head)
    named = re.match(r" an? ([a-z]+)", tail)
    return (
        message.amounts[place].each
        or re.search(r"\b(?:each|ea|apiece)\b", f"{head} {tail}") is not None
        or bool(counted and count is not None and 1 < count <= _MANY)
        or (named is not None and stem(named[1]) in names(item))
    )


def _check(message: _Message, place: int, value: Decimal) -> None:
    """Refuse what is no plain number: no amount, one of several, or a change to one."""
    amount, (head, tail) = message.amounts[place], message.around(place)
    head = head if head.strip() else message.text[: amount.start][-6:]  # "cost plus 50"
    start, end = message.sentence(message.clause(amount).sentence)
    near = [
        other
        for other in message.amounts[max(place - 1, 0) : place + 2]
        if other is not amount and start <= other.start < end
    ]
    if not 0 < value < _TOO_MUCH or value != round(value, 2):
        raise RefusedError("not_one", f"That is no price and no number of hours. {_ASK}")
    if any(_run_together(message.text, *sorted((amount, other))) for other in near):
        raise RefusedError("not_one", f"Those words give more than one number. {_ASK}")
    off = any(_OFF.match(message.text, other.end) for other in near)  # "take 10% off the $450"
    raised = amount.kind != "hours" and _CHANGED_MONEY.search(head)
    if off or raised or _CHANGED_BEFORE.search(head) or _CHANGED_AFTER.match(tail):
        raise RefusedError("change", f"That is a change to a number, and not the new one. {_ASK}")


def _run_together(text: str, first: _Amount, second: _Amount) -> bool:
    """Whether two numbers next to each other belong together: "8 to 10", "2 for $80"."""
    vague = r"\b(?:about|maybe|like|all|the|could be|might be)\b"
    gap = " ".join(re.sub(vague, " ", text[first.end : second.start][:_NEAR]).split())
    if gap.endswith(("minus", "less")) or gap in ("to", "or", "-", "/", "plus", "+", "x"):
        return {first.kind, second.kind} != {"money", "hours"}
    if second.value is None:
        return False
    if gap in ("for", "at", "@"):  # "2 for $80" and "10 hours at $120", but not "12 each for 4"
        return not (first.each or second.each) and (gap == "for" or first.kind == "hours")
    if {first.kind, second.kind} == {"money", "hours"}:
        return False
    if first.kind == second.kind == "hours" and gap == "and":  # "2 hours and 15 min"
        return True
    unit = first.kind == "bare" != second.kind and not first.each  # "8 and 10 hours"
    between_two = unit or text[: first.start].endswith("between ")
    return (gap == "and" and between_two) or (not gap and text[second.start] not in "$€£")


def numbers(messages: Sequence[str]) -> set[Decimal]:
    """Every number the owner wrote, to tell which quantities they never mentioned."""
    counts = {"pair": 2, "couple": 2, "both": 2, "dozen": 12}
    texts = [_Message(message) for message in messages]
    found = {amount.value for text in texts for amount in text.amounts}
    words = {word for text in texts for word in re.findall(r"[a-z]+", text.text)}
    return {value for value in found if value is not None} | {
        Decimal(count) for word, count in counts.items() if word in words
    }


# --- What the number is for ------------------------------------------------------------------


class _Mention(NamedTuple):
    """Words that name a line of the quote. "Clutch" can name the kit and the work."""

    start: int
    end: int
    lines: set[str]


def _mentions(text: str, lines: Sequence[Entry]) -> list[_Mention]:
    """Every place that names a line. "Serp" is the serpentine belt, and "cat" may be two parts."""
    known = {line.line_id: names(line.description) for line in lines}
    found: list[_Mention] = []
    for match in re.finditer(r"[a-z0-9]+(?:'[a-z]+)?", text):
        word, long = stem(match[0]), len(match[0]) > 3
        called = {
            line
            for line, words in known.items()
            if word in words or (long and any(name.startswith(word) for name in words))
        }
        joined = bool(found) and text[found[-1].end : match.start()] in (" ", "-")
        if not called or (word == "cover" and not joined):
            continue  # "5 hours should cover it" names no valve cover
        if joined and (both := called.intersection(found[-1].lines)):
            found[-1] = _Mention(found[-1].start, match.end(), both)
        else:
            found.append(_Mention(*match.span(), called))
    return found


def _sorted(message: _Message, lines: Sequence[Entry]) -> tuple[list[_Amount], set[_Amount]]:
    """The prices and times in a message, and the numbers that say how many.

    "4 plugs" says how many, but not the 45 in "bearing 45 plugs 60 each". "Four fifty" and "$88 a
    side" are prices too, only unclear. "2015" and "5.0L" are neither.
    """
    text, amounts = message.text, message.amounts
    starts = {mention.start: mention.end for mention in _mentions(text, lines)}
    ends = {*starts.values()}
    prices, counts = list[_Amount](), set[_Amount]()
    for at, amount in enumerate(amounts):
        end = starts.get(amount.end + 1)
        few = amount.kind == "bare" and not amount.each and 0 < (amount.value or 0) <= _MANY
        several = end is not None and (amount.value == 1 or text[end - 1] == "s")
        if (
            few
            and several
            and (
                amount.start - 1 not in ends
                or any(after.each for after in amounts[at + 1 : at + 2])
            )
        ):
            counts.add(amount)
            continue
        unclear = text[amount.start].isalpha() and not _MEASURE.match(text, amount.end)
        if amount.value or amount.each or amount.kind != "bare" or unclear:
            prices.append(amount)
    return prices, counts


def unused(said: str, used: Set[int], lines: Sequence[Entry]) -> list[str]:
    """The prices and times in a message that no line has used. `used` has their places."""
    message = _Message(said)
    taken = [message.amounts[place] for place in used]
    left = [message.clause(a) for a in _sorted(message, lines)[0] if a not in taken]
    return list(dict.fromkeys(message.text[clause.start : clause.end].strip() for clause in left))


class _About:
    """Which of the owner's words go with one number, when others have words of their own."""

    def __init__(self, message: _Message, place: int, lines: Sequence[Entry], kind: What) -> None:
        self.message, self.amount = message, message.amounts[place]
        # Hours are only for work. A price can be mixed up with any other line.
        usable = [line for line in lines if kind != "hours" or line.kind == "labour"]
        self.mentions = _mentions(message.text, usable)
        self.numbers, counts = _sorted(message, lines)
        clause = message.clause(self.amount)
        self.is_count = self.amount in counts
        self.several = any(clause.start <= a.start < clause.end and a.value != 1 for a in counts)
        start, end = self._zone(clause.sentence)
        near = max(start, self.amount.start - _NEAR), min(end, self.amount.end + _NEAR)
        self.zone = message.text[near[0] : near[1]]
        left, right = max(clause.start, near[0]), min(clause.end, near[1])
        beside = message.text[left : self.amount.start] + message.text[self.amount.end : right]
        if not re.search(r"\w", beside):  # "Kit and labor, $900"
            left, right = near
        elif more := _AND_WORK.match(message.text, right, near[1]):
            right = more.end()
        self.own = message.text[left:right]
        self.named, self.is_own = self._find((left, right), (start, end), clause.sentence)

    def _zone(self, sentence: int) -> tuple[int, int]:
        """From the cut before our number to the cut behind it, in one sentence.

        Two numbers part at the comma between them, or else at the "and". If there is no such
        place or more than one, it matters whether the owner names an item before its number.
        """
        start, end = self.message.sentence(sentence)
        numbers = [a for a in self.numbers if start <= a.start < end]
        if self.amount not in numbers:
            return start, end
        at, first = numbers.index(self.amount), numbers[0].start
        paid = bool(_kinds(self.message.text[start:first][-_NEAR:]))

        def cut(one: _Amount, two: _Amount) -> int:
            breaks = [c for c in self.message.clauses if one.end <= c.start <= two.start]
            loose = [c for c in breaks if not _TIGHT.search(c.link)] or breaks
            named = self._inside(start, first) or (paid and not self._inside(one.end, two.start))
            if loose:
                return loose[0 if named else -1].start
            return one.end if named else two.start

        left = cut(numbers[at - 1], self.amount) if at else start
        return left, cut(self.amount, numbers[at + 1]) if at + 1 < len(numbers) else end

    def _inside(self, start: int, end: int) -> list[_Mention]:
        return [mention for mention in self.mentions if start <= mention.start < end]

    def _find(
        self, own: tuple[int, int], zone: tuple[int, int], sentence: int
    ) -> tuple[list[_Mention], bool]:
        """What the words name, nearest first, and whether that is in the number's own clause."""
        found, near = self._inside(*own), self._inside(*zone)
        if found:
            at, last = near.index(found[0]), near.index(found[-1])
            while at and self._joined(near[at - 1], near[at]):
                at -= 1
            while last + 1 < len(near) and self._joined(near[last], near[last + 1]):
                last += 1
            return near[at : last + 1], True
        if not near:
            near = self._inside(self.message.sentence(sentence)[0], self.amount.start)[-1:]
        if not near and _IT.search(self.own):  # "The flywheel is worn. It costs me $300"
            near = self._inside(*self.message.sentence(sentence - 1))
        return near, False

    def _joined(self, one: _Mention, two: _Mention) -> bool:
        """Whether one number is for both. "Skip the battery, alternator $212" is only for one."""
        text = self.message.text
        before = text[max(0, one.start - 20) : one.start]
        between = text[one.end : two.start][:_NEAR]
        apart = "," in between and re.split(r"[.!?;,]", before)[-1]
        return bool(_JOIN.fullmatch(between)) and not (apart and _NOT_THIS.search(apart))

    def is_shared(self, target: Entry, work: set[str]) -> bool:
        """Whether the number is for another line too, as in "belt and tensioner $102".

        "Clutch" can be the kit or the work on it, so for a price the work is no other line.
        """
        ours = {target.line_id}
        alone = any(mention.lines - work == ours for mention in self.named)
        other = [
            not ours & mention.lines or (alone and len(mention.lines - work) > 1)
            for mention in self.named
        ]
        return any(
            self._joined(*pair) and any(other[at : at + 2])
            for at, pair in enumerate(pairwise(self.named))
        )


def _kinds(words: str) -> set[What]:
    """The kinds of price that these words speak of."""
    found: set[What] = set()
    they_pay = _THEY_PAY.search(words)
    if _COSTS.search(words) or (_PAYS.search(words) and not they_pay):
        found.add("supplier_cost")
    if _SELLS.search(words) or they_pay:
        found.add("selling_price")
    return found


def clash(
    number: Number, kind: What, target: Entry, others: Sequence[Entry], question: str = ""
) -> Refusal | None:
    """Why the owner's words can't mean this number for this line, or None if they can.

    `question` is what the chat asked right before those words.
    """
    about = _About(number.message, number.place, [target, *others], kind)
    own, amount, each = about.own, about.amount, number.each
    bare, hours = amount.kind == "bare", kind == "hours"
    named = any(target.line_id in mention.lines for mention in about.named)
    said = _kinds(own) or _kinds(about.zone)
    work = {other.line_id for other in others if other.kind == "labour"}
    if about.is_count:
        return Refusal("count", "That says how many, and is no price and no time.")
    if bare and not (each or said or named or _LABOR.search(own)) and _is_about_the_car(question):
        return Refusal("vehicle", "That answers the question about the vehicle.")
    if hours:
        if amount.kind == "money" or each or (bare and _kinds(own)):
            return Refusal("money", "That is a price, and no number of hours.")
        timed = not bare or "hour" in question.casefold()
        if number.value > (_LONGEST_JOB if timed else _MANY):
            return Refusal("hours", "That is too long for one job. Ask what the number is.")
    else:
        if amount.kind == "hours" or (bare and _LABOR.search(own)):
            return Refusal("hours", "That is a time, and no price.")
        if said and kind not in said:
            return Refusal(
                "kind", "The owner says that it is the other kind: their cost, or what they charge."
            )
        works = {*_WORK.findall(own)} - {*target.description.casefold().split()}
        if works and target.kind in ("part", "material"):
            return Refusal("work", "That includes the work. Ask what this item costs on its own.")
    if (about.named and not named) or opposite(names(about.zone), names(target.description)):
        return Refusal("line", "Those words are about another line. Use that line, or ask.")
    if not each and about.is_shared(target, set() if hours else work):
        return Refusal(
            "several", "That is one number for more than one line. Ask for each line's own."
        )
    if not each and _TOTAL.search(own) and not about.is_own and (work or not hours):
        return Refusal("several", "That is a total. Ask for the number for this line.")
    if not (hours or each) and (about.several or target.effective_quantity not in (None, 1)):
        return Refusal("several", "Ask whether that is for each one or for all of them.")
    return None


def _is_about_the_car(question: str) -> bool:
    *questions, _ = question.casefold().split("?")
    asked = " ".join(re.split(r"[.!;]", text)[-1] for text in questions)
    return bool(_ABOUT_CAR.search(asked)) and not _ABOUT_QUOTE.search(asked)
