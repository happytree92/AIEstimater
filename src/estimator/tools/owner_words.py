"""Read a number from the owner's own words, and refuse a clear contradiction (ADR-0042).

The AI says which line and which kind of number a reply is for, and quotes the owner's words.
`read` finds the one number in exactly those words. `clash` says why the words around it can't
mean what the AI took them for. Both read generously: words that say nothing about the line or
the kind are no reason to ask again, because the owner sees the quote before saying yes to it.
"""

import re
from bisect import bisect_left, bisect_right
from collections.abc import Mapping, Sequence, Set
from dataclasses import dataclass, field
from decimal import Decimal
from functools import cache, lru_cache
from itertools import pairwise
from operator import attrgetter
from typing import Literal, NamedTuple

from estimator.tools.items import WORD, called, known_as, names, opposite, stem
from estimator.workspace.documents import Entry

type What = Literal["hours", "supplier_cost", "selling_price"]

# Why the words can't be a price or time of this line. The first two are about something else.
type Code = Literal["count", "vehicle", "unclear"]

_ASK = "Ask the owner for one plain number, and quote their answer."
_TOO_MUCH = Decimal(100_000)
_LONGEST_JOB = Decimal(500)
_LONGEST_ANSWER = Decimal(100)  # to a question about hours, without the word itself
# Up to this, "4 plugs" says how many. More is a time only if the owner or the question says so.
_MANY = Decimal(24)
_NEAR = 200  # how many characters around a number count. It also keeps the patterns fast.
_SHOWN = 130  # of the owner's words, beside a price on the quote
_TAIL = 60  # of these, after the number. A correction comes there: "no, wait".
_MOST = 30  # prices and times in one message that are looked at when no line has used them

# --- Numbers --------------------------------------------------------------------------------

_SMALL = "one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen"
_SMALL += " sixteen seventeen eighteen nineteen"
_TENS = "twenty thirty forty fifty sixty seventy eighty ninety"
_WORTH = {word: at for at, word in enumerate(_SMALL.split(), 1)}
_WORTH |= {word: at * 10 for at, word in enumerate(_TENS.split(), 2)}
_TIMES = {"hundred": 100, "thousand": 1000, "grand": 1000, "k": 1000, "": 1}
_PARTS = {"half": Decimal("0.5"), "1/2": Decimal("0.5"), "quarter": Decimal("0.25")}
_PARTS |= {"1/4": Decimal("0.25"), "": Decimal(0)}
_PARTS |= dict.fromkeys(("3/4", "three quarter", "three quarters"), Decimal("0.75"))
_HALF = r"(?:half|quarter|three\ quarters?)\b"
# "And half the bolts", "and a half shaft 180" and "and half an hour" say nothing about the number.
_THING = r"an\ h(?:ou)?r|shafts?|moons?|panels?"
_PIECE = r"inch|dozen|turns?|ton|gallons?|quarts?|case|set|box"
_NO_PART = rf"(?!\ (?:of|off|the|my|{_THING})\b)"
_NO_TIME = rf"(?!\ (?:{_PIECE})\b)"
_WORD = rf"(?:{'|'.join([*_WORTH, 'hundred', 'thousand', 'grand'])})\b"
_HOUR = r"(?:hours?|hrs?|h)\b"
# "9 a quart" is for each. "48 a while back" isn't.
_UNIT = r"(?:qt|quart|gal|gallon|pc|piece|pop|unit|plug|wheel|tire|blade|can|bottle|jug|ft|foot)\b"
# "$40 a pair" is no price for one, and "2 hours a side" is no time for the job.
_SHARED = r"(?:hours?|hr|h|pair|set|side|day|week|month|axle|dozen|case|box|corner|bank)\b"
_AND_PART = rf"\ and\ (?:a\ )?{_HALF}"
# "Starter 189 hour and a half" is $189 and 1.5 hours. Only "1 hour and a half" is one number.
_ITS_HOUR = rf"(?:(?<=\b1)|(?<=\bone)|(?<=\ba)|(?<=\ban)|(?!\ (?:hour|hr|h){_AND_PART}))"
_NUMBER = re.compile(
    rf"""(?P<sign>[$€£]\ ?)?
    (?:(?P<over>\d+/\d+)
      |(?P<digits>(?:\d{{1,3}}(?:,\d{{3}})+(?!\d)|\d+)(?:\.\d+)?|(?<!\.)\.\d+)
       (?:[ -](?P<part>1/2|1/4|3/4)\b|\ ?(?P<times>k|\ hundred|\ thousand|\ grand)\b)?
      |\b(?P<words>(?:a\ (?=hundred|thousand|grand(?!\ total)))?{_WORD}(?:(?:\ and\ |[ -]){_WORD})*)
      |\b(?P<single>(?<!of\ )an?(?=\ (?:hour|hr)\b)|(?:hour|hr)(?={_AND_PART}))
      |\b(?P<half>half(?:\ an?)?\b))
    (?:\ and\ (?:a\ )?(?P<and>{_HALF}){_NO_PART})?
    (?:(?P<money>\ ?\$(?!\d)|[ -]?(?:dollars?|bucks?|usd|cad)\b)|(?P<hours>{_ITS_HOUR}[ -]?{_HOUR})
      |(?P<minutes>[ -]?min(?:ute)?s?\b))?
    (?:\ and\ (?:a\ )?(?P<later>{_HALF}){_NO_PART}{_NO_TIME})?
    (?P<each>\ ?(?:each|ea|apiece)\b|\ (?:for\ )?(?:per(?!\ (?:the\ )?book)|each|every)\b
      |\ an?(?=\ (?:{_UNIT}|{_SHARED}))(?!\ (?:hour|hr){_AND_PART})
      |\ ?/(?=\ ?(?:ea\b|each\b|{_UNIT}|{_SHARED})))?""",
    re.X,
)
# Pieces of a name, a date, a clock time or a number below zero: F-150, 5W-30, 1:30, -5.
_PIECE_BEFORE = re.compile(
    r"[a-z#/]$|(?:(?<![a-z])[a-z]{1,3}|^|\s)-$|\d[:,.]$"
    r"|\b(?:group|model|stage|size|line|invoice|sku|code|part (?:number|no))(?: is)? $"
)
_PIECE_AFTER = re.compile(r"[a-z]|[/:,]\d")
# "45 n 50 cents" and "7 & 3/4": the rest of the number would be lost.
_AND_A_HALF = re.compile(
    rf"(?<=\w) ?'?(?:[&+]|\b(?:and|anda|an|nda|nd|n)\b)'? ?(?:an? )?({_HALF}){_NO_PART}"
)
# However it is spelled, a half behind a number is not left out: "7 ana half", "450 half off".
_LOOSE_HALF = re.compile(
    r"(?:,(?= (?:and|n|&)\b))?(?:[ &+'-]+[a-z']+){0,3}?[ &+'-]+"
    r"(?P<half>half|quarters?|1/2|1/4|3/4)\b"
    rf"(?! (?:(?:of )?(?:the|my)|of them|{_THING}|{_PIECE})\b)"
)
_REST_AFTER = re.compile(
    r" ?(?:&|\b(?:an|n|and)\b)'? ?(?:an? )?(?:third\b|\d+/\d|\d+ ?cents?\b)"
    r"| ?(?:&|\bn\b)'? ?\$?\d+\b(?! \w)"
)
# These say that a bare number counts or measures something else.
_UNIT_OF_CAR = re.compile(
    r"[ -]?(?:seconds?|days?|weeks?|months?|years?|miles?|mi|km|mpg|psi|hp|horse(?:power)?|rpm|lbs?"
    r"|ft|cc|ci|l|lit(?:er|re)s?|volts?|v|cyl(?:inders?)?|speed|mm|cm|inch(?:es)?|of|[ap]m|engine"
    r"|motor|amps?)\b"
)
_PERCENT = re.compile(r" ?(?:%|(?:percent|pct)\b)")
# These go with a price or time, but the app can't read it.
_UNREAD_UNIT = re.compile(
    rf"{_PERCENT.pattern}|[ -]?(?:cents?|tenths?|quarters?|thirds?|point|something"
    r"|hun(?!dred)\w*|thou|bills?|g|fi[dt]+[iy])\b"  # "five hunnert"
)

# --- Words that change what a number means ---------------------------------------------------

_CHANGE = (
    r"\b(?:lower|raise|bump|drop|knock|cut|reduce|increase|decrease|trim|shave|deduct|subtract"
    r"|remove|add)"
)
_BARE = r"(?: (?:another|the|it|that|this|price|cost|labou?r|time|hours|by|about|up|down))*"
_CHANGED_BEFORE = re.compile(
    rf"\b(?:another|extra|additional|minus|less|more|from|plus) $|\+ $"
    rf"|(?:{_CHANGE}|\boff){_BARE} $"
    rf"|{_CHANGE}(?: \S+){{1,5}} (?:price|cost|by) $"
    r"|\bbreak of $"
    r"|\b(?:discount|rebate|save|credit|deposit)(?: is)?(?: (?!(?:to|is|now)\b)\w+){0,3} $"
)
# "Drop the price $20" changes it. "Drop links $20" and "drop the pan, 2 hours" don't.
_CHANGED_MONEY = re.compile(
    rf"\b(?:up|down|under|below|over|above) $"
    rf"|(?:(?!\badd){_CHANGE} (?:the|it|that|this)|\b(?:bump(?! ?(?:stop|steer))|raise|reduce))\b"
    r"(?!.*(?: to| at| is|:|=) $)"
)
_CHANGED_PERCENT = re.compile(rf"{_CHANGE}\b|\b(?:give|gets?|went|goes|mark)\b")
_CHANGED_AFTER = re.compile(
    r" (?:more(?! or less)|less|extra|additional|minus|(?:(?:knocked|taken|shaved|cut) )?off|ago)\b"
    # A "break" is often a brake.
    r"| (?:price )?break\b(?! (?:pads?|rotors?|jobs?|lines?|fluid|shoes?|clean|cal|kit))"
    r"|(?: \w+){0,3} (?:discount|rebate|credit|deposit)\b"
    r"|(?: \w+)? (?:cheaper\b|(?:lower|higher)\b(?! \w+ ?\w*$))"
    r"| (?:over|under|above|below|on top of)\b(?: \w+){0,4}"
    r" (?:costs?|pay|paid|invoice|wholesale|list|retail|book|quote|usual)\b"
)
_HALF_PRICE = re.compile(r" (?:off|price)\b")
_OFF = re.compile(rf"(?:{_PERCENT.pattern})? ?off\b")
_CORRECTED = re.compile(r"[\s.!?;,]*(?:no|nope|wait|actually|make that)\b")
_DENIED = re.compile(r"(?<!why )\b(?:not|instead of) $")  # "8.5 hours, not 10"
_MARKUP = re.compile(r"\bmark(?:ed)?(?: (?:it|that|them))?[ -]?up\b|\bcost plus\b(?! ?[$\d])")
_NONE = re.compile(r"(?:\b(?:no|not|without|skip|forget)|n't)(?: \w+){0,3} $")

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
# These speak of a selling price too, but not so clearly that they could contradict the AI.
_PRICE = re.compile(
    r"\bpric(?:e|es|ed|ing)\b|% ?off\b|\bdiscount"
    r"|\b(?:he|she|customer|client)(?:'ll| can| could| will) (?:do|go)\b"
)
_PAYS = re.compile(r"\b(?:pay|pays|paying|paid)\b")
_THEY_PAY = re.compile(
    rf"{_PAYS.pattern} (?:me|us)\b|\b{_THEM} paid\b"
    rf"|\b{_THEM}(?: (?!i |we |me )\S+){{0,3}} pay(?:s|ing)?\b"
)
_LABOR = re.compile(r"\blabou?r\b")
_WORK = re.compile(r"\b(?:labou?r|jobs?|install(?:ed|ation|ing)?|replacement|fitted)\b")
_AND_WORK = re.compile(
    r",? ?(?:(?:and|[&+]|with|plus|incl\w*) (?:the )?(?:labou?r|install)|labou?r incl\w*)"
)
# The shop's rate for an hour is no price of a line, and no time.
_RATE = re.compile(r"(?<!flat )(?<!book )\brate\b")
_PER_HOUR = re.compile(r" ?h(?:ou)?rs?\b")
_TOTAL = re.compile(
    r"\b(?:total|altogether|whole|entire|everything|together|combined|both|pair"
    r"|all (?:of|them|this|that)|for the (?:set|lot|bunch))\b"
)
# What joins two names, so that one number is for both.
_JOIN = re.compile(r" ?(?:,|and|n|[&+]|w/|with|plus)(?: and)?(?: (?:the|an?|both|new|my))* ?")
_NOT_THIS = re.compile(r"\b(?:skip|no|not|leave|forget|brought|supplied|reus\w+)\b")
# What may stand between an item and its price: "kit is 450", "go 450 on the kit".
_ITS_PRICE = re.compile(r"(?:'s|[ :=@-]|\b(?:is|are|was|be|should|at|for|to|about|around|now)\b)*")
_FOR_ITEM = re.compile(r" ?\b(?:for|on)(?: (?:the|that|this|his|her|my|an?|each|new|both))* ")
_IT = re.compile(r"\b(?:it|its|it's|that|that's|em)\b")
_ABOUT_CAR = re.compile(
    r"\b(?:engine|motor|year|miles|mileage|odometer|trans(?:mission)?|automatic|manual|speed|model"
    r"|trim|vin|lit(?:er|re)s?|cylinders?|size|vehicle|many)\b"
)
_ABOUT_QUOTE = re.compile(r"\b(?:hours?|labou?r|costs?|charge|prices?|pay|sell|quote)\b")

# The owner takes a new price back: "never mind", "leave it", "keep the old price".
_ENDS = r"(?= *(?:$|[.,;!]|(?:then|please|thanks)\b))"
_KEEP = re.compile(
    r"(?<!n't )(?<!dont )(?<!not )(?<!not the )(?:"
    r"\bnever ?mind\b(?: (?:that|it|about (?:it|that)|the (?:discount|change|break|new price)))?"
    rf"{_ENDS}|\b(?:leave|keep) (?:it|that|them){_ENDS}"
    r"|\b(?:leave|keep)(?: \w+){1,4} (?:as (?:it|is|they|was)|the same|alone)\b"
    r"|\b(?:leave|keep|use|stick with|go with|go back to)(?: \w+){0,4}"
    r" (?:old|previous|original|earlier) (?:price|hours|time|number)\b"
    r"|\b(?:just )?as (?:it|they) (?:was|were)\b|\bsame as (?:before|it was)\b"
    r"|\bold (?:price|hours) (?:stays?|stands?|(?:is|are) (?:fine|good|ok|okay|right))\b)"
    r"(?![^.,;!]*\?)"
)
_OLD = re.compile(
    r"(?=.*\b(?:keep|leave|stays?|stick|back|use)\b)"
    r".*\b(?:old|previous|original|earlier|before|as (?:it|they) (?:was|were))\b"
)
_OR_NEW = re.compile(r"\b(?:or|not|new|change|instead|discount)\b")

_BREAK = re.compile(r"[.!?;]+|[,()&+/]|(?<!\S)-(?!\S)|\b(?:and|n|but|then|plus|with|so)\b")
_TIGHT = re.compile(r"and|\bn\b|with|plus|[&+]")


class _Amount(NamedTuple):
    """A number with its sign and unit. No value: it is no price and no hours, or it is unclear."""

    start: int
    end: int
    value: Decimal | None
    kind: Literal["money", "hours", "bare"]
    each: bool
    written: Decimal | None  # what the digits say, also in "5 liters", unless they are in a name
    other: bool  # surely no price and no time, such as "90k miles" or "F-150"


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


@dataclass(frozen=True)
class Number:
    """A number the owner wrote."""

    value: Decimal
    each: bool
    at: int  # which message
    place: int  # which number in it
    clause: str  # the whole statement around it, for the owner to see
    message: _Message = field(repr=False)

    def says_selling(self) -> bool:
        """Whether the words beside it say that the customer pays it, as in "sell it at 450"."""
        about = _About(self.message, self.place, (), "selling_price")
        return "selling_price" in _called(about.own, about.zone)


class Unused(str):
    """The words around a price or time that no line has taken."""

    __slots__ = (
        *("changes", "corrects", "is_price", "is_rate", "is_time", "kinds", "lines"),
        *("named", "places", "value"),
    )
    places: frozenset[int]  # which numbers in the message: two for "8 to 10"
    value: Decimal | None  # None if it is unclear, as in "four fifty"
    is_time: bool | None  # None if the words don't say
    kinds: frozenset[What]  # what the words call it
    is_price: bool  # the owner's own words call it what the customer pays
    changes: bool  # "$20 off"
    is_rate: bool  # what the shop charges for an hour
    corrects: bool  # "no, make it 8"
    named: frozenset[str]  # the lines that the words name
    lines: frozenset[str]  # those right beside it, as in "the plugs are $48"


class Quoted(NamedTuple):
    """The owner's words that the AI quoted, whether or not the app can read them."""

    at: int  # which message
    clause: str
    prices: list[Unused]  # the prices and times in these words, or else in their clause
    is_price: bool


def _plain(text: str) -> str:
    signs = (("\u2019", "'"), ("\u2013", "-"), ("\u2014", " , "))
    fractions = (("\u00bd", " 1/2"), ("\u00bc", " 1/4"), ("\u00be", " 3/4"))
    for sign, plain in signs + fractions:
        text = text.replace(sign, plain)
    lines = (" ".join(line.split()) for line in text.casefold().splitlines())
    lines = (_AND_A_HALF.sub(r" and a \1", line) for line in lines)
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


def _between[T: (_Amount, _Clause, _Mention)](found: Sequence[T], start: int, end: int) -> list[T]:
    """Those that begin here. They are in order, so a long message stays fast."""
    begin = attrgetter("start")
    return list(found[bisect_left(found, start, key=begin) : bisect_left(found, end, key=begin)])


class _Message:
    """The owner's words, with the numbers in them and the clauses they stand in."""

    def __init__(self, text: str) -> None:
        self.text = _plain(text)
        found = (self._amount(match) for match in _NUMBER.finditer(self.text))
        self.amounts = [amount for amount in found if amount]
        for at, one in enumerate(self.amounts):
            following = self.amounts[at + 1] if at + 1 < len(self.amounts) else None
            if _REST_AFTER.match(self.text, one.end) or self._loses_a_half(one, following):
                # Neither number is one of its own.
                both = self.amounts[at : at + 2]
                self.amounts[at : at + 2] = [amount._replace(value=None) for amount in both]
        self.place = {amount.start: at for at, amount in enumerate(self.amounts)}
        self.sentences: dict[int, tuple[int, int]] = {}
        self.clauses = self._split()

    def _loses_a_half(self, one: _Amount, following: _Amount | None) -> bool:
        """Whether a half or a quarter stands behind the number, and was not read with it."""
        loose = _LOOSE_HALF.match(self.text, one.end)
        if loose is None or re.search(r"half|quarter|/", self.text[one.start : one.end]):
            return False
        if following is None or not following.start <= loose.start("half") < following.end:
            return True
        # "Kit 450 two and a half hours" and "kit 450 half an hour", but not "7 ana half hours".
        half = self.text.startswith(("half", "a half"), following.start)
        return half and one.kind != "money" and one.value is not None and one.value <= _MANY

    def _amount(self, match: re.Match[str]) -> _Amount | None:
        said = {name: (text or "").strip(" -") for name, text in match.groupdict().items()}
        if said["words"] == "one" and not said["money"] + said["hours"] + said["and"]:
            return None  # "each one is 12"
        if said["half"] and not said["hours"] and not _HALF_PRICE.match(self.text, match.end()):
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
        counted = value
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
        thousands = re.search(r"\.\d{3,}$", said["digits"])  # 1.200 can be 1,200
        bare = kind == "bare"
        unit = bare and _UNIT_OF_CAR.match(after)
        unread = shared or cut or thousands or (bare and _UNREAD_UNIT.match(after))
        # A bare 2015 is a model year, and "the 5.0" an engine.
        year = (
            bare and value is not None and 1950 <= value <= 2050 and value not in (1950, 2000, 2050)
        )
        engine = re.search(r"\b(?:an?|the) $", before) and re.fullmatch(r"\d\.\d", said["digits"])
        other = bool(piece or unit or year or (bare and engine) or len(said["digits"]) > 12)
        if other or unread or (said["sign"] and said["hours"]):
            value = None
        count = None if piece or year else counted
        # " -50" is a change, and no piece of a name.
        other = other and bare and not re.search(r"(?:^|\s)-$", before)
        return _Amount(start, end, value, kind, bool(said["each"]), count, other)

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
                self.sentences[sentence] = self.sentences.get(sentence, (start, left))[0], left
                end = left
            sentence += bool({*self.text[left:right]} & {*".!?;"})
            start = right
        return found

    def clause(self, amount: _Amount) -> _Clause:
        return self.clauses[bisect_right(self.clauses, amount.start, key=attrgetter("end"))]

    def sentence(self, number: int) -> tuple[int, int]:
        return self.sentences.get(number, (0, 0))

    def statement(self, place: int) -> str:
        """The owner's sentence with this number, and the next one if it may change the number.

        So a condition or a "no, wait" beside it can be seen. A long one is cut at a word.
        """
        amount = self.amounts[place]
        at = self.clause(amount).sentence
        start, end = self.sentence(at)
        after = self.sentence(at + 1)
        if _between(self.amounts, *after) or (after[1] and _CORRECTED.match(self.text, after[0])):
            end = after[1]
        if end - start > _SHOWN:
            first = max(start, min(amount.end + _TAIL, end) - _SHOWN)
            if first > start:
                space = self.text.find(" ", first, amount.start)
                start = space + 1 if space >= 0 else amount.start
            if end > start + _SHOWN:
                space = self.text.rfind(" ", amount.end, start + _SHOWN)
                end = space if space >= 0 else start + _SHOWN
        return re.sub(r" (?=[;,])", "", self.text[start:end].strip())

    def around(self, place: int) -> tuple[str, str]:
        """The words before and after a number in its clause, up to the next number."""
        amount = self.amounts[place]
        clause = self.clause(amount)
        start = max(clause.start, self.amounts[place - 1].end if place else 0, amount.start - _NEAR)
        following = self.amounts[place + 1].start if place + 1 < len(self.amounts) else clause.end
        end = min(clause.end, following, amount.end + _NEAR)
        return self.text[start : amount.start], self.text[amount.end : end]


# --- Reading the number ----------------------------------------------------------------------


@lru_cache(maxsize=64)  # the same few messages are read for every line
def _message(text: str) -> _Message:
    return _Message(text)


def _spots(quoted: str, text: str) -> list[tuple[int, int]]:
    """Where these words stand in a message, as whole words."""
    words = _plain(quoted).strip(" .,;:!?\"'\u201c\u201d")
    spots = list[tuple[int, int]]()
    spot = text.find(words) if words else -1
    while spot >= 0 and len(spots) < 5:  # more is no answer
        whole = not (words[0].isalnum() and re.search(r"\w$|\d[.,]$", text[:spot][-2:]))
        if whole and not re.match(r"\w|[.,]\d", text[spot + len(words) :][:2]):
            spots.append((spot, spot + len(words)))
        spot = text.find(words, spot + 1)
    return spots


def _leaves_out_each(quoted: str, text: str) -> bool:
    """ "$450" is not the whole word if the owner wrote "$450ea"."""
    words, whole = (" ".join(each.casefold().split()) for each in (quoted, text))
    return re.search(rf"(?<=\d)(?<={re.escape(words)})ea(?:ch)?\b", whole) is not None


def read(quoted: str, messages: Sequence[str], item: str = "", *, since: int = 0) -> Number:
    """The one number in these words of the owner. Raises RefusedError.

    `item` is the line's name: "9 a plug" is for each plug. Messages before `since` don't count.
    """
    for at in reversed(range(since, len(messages))):
        message = _message(messages[at])
        if spots := _spots(quoted, message.text):
            if _leaves_out_each(quoted, messages[at]):
                break
            return _number(message, at, spots, item)
    raise RefusedError("The owner did not write those words. Quote them exactly, or ask.")


def number_at(messages: Sequence[str], at: int, place: int, *, each: bool) -> Number | None:
    """A number that was read before. None if the message is another one by now."""
    message = _message(messages[at]) if at < len(messages) else None
    if message is None or place >= len(message.amounts):
        return None
    value = message.amounts[place].value
    if value is None:
        return None
    return Number(value, each, at, place, message.statement(place), message)


def quoted(
    words: str, messages: Sequence[str], lines: Sequence[Entry], *, since: int = 0
) -> Quoted | None:
    """What the owner says in the clause of these words, in the latest message with them."""
    for at in reversed(range(since, len(messages))):
        message = _message(messages[at])
        if spots := _spots(words, message.text):
            break
    else:
        return None
    clauses = [c for c in message.clauses if c.start < spots[0][1] and c.end > spots[0][0]]
    left, right = (clauses[0].start, clauses[-1].end) if clauses else spots[0]
    clause = message.text[left:right].strip()
    found = unused(messages[at], set(), lines, within=spots[0])
    found = found or unused(messages[at], set(), lines, within=(left, right))
    # "It costs me $285, sell it at that": the number of the cost is the price too.
    others = [c for c in message.clauses if not _between(message.amounts, c.start, c.end)]
    at_that = found and all(one.kinds == {"supplier_cost"} for one in found)
    is_price = (
        any(one.is_price for one in found)
        or _is_price(clause, _kinds(clause))
        or (
            at_that
            and any("selling_price" in _kinds(message.text[c.start : c.end]) for c in others)
        )
    )
    return Quoted(at, clause, found, bool(is_price))


def wants_markup(message: str) -> bool:
    """Whether the owner says to charge the cost plus the shop's markup."""
    text = _plain(message)
    return any(not _NONE.search(text[: said.start()][-60:]) for said in _MARKUP.finditer(text))


def calls_it_cost(words: str) -> bool:
    return "supplier_cost" in _kinds(_plain(words))


def stays(words: str, said: str, question: str, line: Entry, others: Sequence[Entry]) -> bool:
    """Whether the owner says that the old price stays, as in "never mind" or "leave it".

    If they only said yes, `question` is what the chat asked before.
    """
    known = _known([line, *others])
    if question:  # only the last one counts, and only if it leaves no choice
        asked = re.split(r"[.!;?]", _plain(question).rpartition("?")[0])[-1]
        found = [asked] if _OLD.search(asked) and not _OR_NEW.search(asked) else []
    else:
        message = _message(said)
        spoken = [message.text[start : end + 1] for start, end in message.sentences.values()]
        found = [text for text in spoken if _KEEP.search(text) and _spots(words, message.text)]
    named = [{*mention.lines} for text in found for mention in _mentions(text, known)]
    return bool(found) and (not named or any(line.line_id in lines for lines in named))


def _number(message: _Message, at: int, spots: Sequence[tuple[int, int]], item: str) -> Number:
    inside = {
        place: amount
        for start, end in spots
        for place, amount in enumerate(message.amounts)
        if amount.start < end and amount.end > start
    }
    # A number that begins before the quoted words is not in them, but its "$" may be left out.
    found = {
        place: amount.value
        for start, _ in spots
        for place, amount in inside.items()
        if amount.value is not None and not message.text[amount.start : start].strip("$€£ .")
    }
    if len(found) != 1:
        raise RefusedError(
            "Quote words that hold exactly one number, a plain price or time, or ask."
        )
    place, value = found.popitem()
    _check(message, place, value)
    each = _is_each(message, place, item)
    return Number(value, each, at, place, message.statement(place), message)


def _is_each(message: _Message, place: int, item: str) -> bool:
    """Whether the price is for each one: "12 each", or "9 a plug" for a plug."""
    head, tail = message.around(place)
    named = re.match(r" an? ([a-z]+)", tail)
    return (
        message.amounts[place].each
        or re.search(r"\b(?:each|ea|apiece)\b", f"{head} {tail}") is not None
        or (named is not None and stem(named[1]) in names(item))
    )


def is_change(message: _Message, place: int) -> bool:
    """Whether the number changes a price or time, and is none: "$20 off", "5 percent less"."""
    amount, (head, tail) = message.amounts[place], message.around(place)
    head = head if head.strip() else message.text[: amount.start][-6:]  # "cost plus 50"
    if percent := _PERCENT.match(tail):
        tail = tail[percent.end() :]
    raised = amount.kind != "hours" and _CHANGED_MONEY.search(head)
    return bool(
        raised
        or head.endswith((" -", "- $"))
        or (percent and _CHANGED_PERCENT.search(head))
        or _CHANGED_BEFORE.search(head)
        or _CHANGED_AFTER.match(tail)
        or (message.text.startswith("half", amount.start) and _HALF_PRICE.match(tail))
    )


def _check(message: _Message, place: int, value: Decimal) -> None:
    """Refuse what is no plain number: no amount, one of several, or a change to one."""
    amount = message.amounts[place]
    start, end = message.sentence(message.clause(amount).sentence)
    near = [
        other
        for other in message.amounts[max(place - 1, 0) : place + 2]
        if other is not amount and start <= other.start < end
    ]
    if not 0 < value < _TOO_MUCH or value != round(value, 2):
        raise RefusedError(f"A price or time is above zero with at most two decimals. {_ASK}")
    if any(_run_together(message.text, *sorted((amount, other))) for other in near):
        raise RefusedError(f"Those words give more than one number. {_ASK}")
    off = any(_OFF.match(message.text, other.end) for other in near)  # "take 10% off the $450"
    if off or is_change(message, place):
        raise RefusedError(f"That is a change, and not one clear number of hours or price. {_ASK}")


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
    if first.kind == "bare" and second.kind == "hours" and gap in ("", "and"):
        # "8 and 10 hours" is, and "pads 65 1.5 hrs" is a price and a time.
        return not first.each and first.value is not None and first.value <= _MANY
    if first.kind == "hours" and gap == "and" and second.kind == "bare":  # "an hour and 20"
        return second.value < 60 and not text.startswith(" for ", second.end)
    unit = first.kind == "bare" != second.kind and not first.each  # "8 and 10 hours"
    between_two = unit or text.endswith("between ", 0, first.start)
    return (gap == "and" and between_two) or (not gap and text[second.start] not in "$€£")


def numbers(messages: Sequence[str]) -> set[Decimal]:
    """Every number the owner wrote, to tell which quantities they never mentioned."""
    counts = {"pair": 2, "couple": 2, "both": 2, "dozen": 12}
    texts = [_message(message) for message in messages]
    found = {amount.written for text in texts for amount in text.amounts}
    words = {word for text in texts for word in re.findall(r"[a-z]+", text.text)}
    return {value for value in found if value is not None} | {
        Decimal(count) for word, count in counts.items() if word in words
    }


# --- What the number is for ------------------------------------------------------------------


class _Mention(NamedTuple):
    """Words that name a line of the quote. "Clutch" can name the kit and the work."""

    start: int
    end: int
    lines: frozenset[str]


# What a line is called, by its ID. Names are looked up once for each message.
type _Known = tuple[tuple[str, str], ...]


def _known(lines: Sequence[Entry]) -> _Known:
    return tuple((line.line_id, line.description) for line in lines)


@lru_cache(maxsize=64)
def _mentions(text: str, lines: _Known) -> Sequence[_Mention]:
    """Every place that names a line. "Serp" is the serpentine belt, and "cat" may be two parts."""
    known = {line_id: names(description) for line_id, description in lines}

    @cache
    def called(written: str) -> frozenset[str]:
        word, size = known_as(written), len(written)
        return frozenset(
            line
            for line, words in known.items()
            if word in words
            or (size > 3 and any(name.startswith(word) for name in words))
            or (size > 4 and any(name.endswith(word) for name in words))  # "cooler"
        )

    found: list[_Mention] = []
    for match in WORD.finditer(text):
        lines_named = called(match[0])
        joined = bool(found) and text[found[-1].end : match.start()] in (" ", "-")
        if not lines_named or (match[0] == "cover" and not joined):
            continue  # "5 hours should cover it" names no valve cover
        if joined and (both := lines_named & found[-1].lines):
            found[-1] = _Mention(found[-1].start, match.end(), both)
        else:
            found.append(_Mention(*match.span(), lines_named))
    return found


@lru_cache(maxsize=64)
def _sorted(message: _Message, lines: _Known) -> tuple[Sequence[_Amount], Set[_Amount]]:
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
        after = any(following.each for following in amounts[at + 1 : at + 2])
        if few and several and (amount.start - 1 not in ends or after):
            counts.add(amount)
        elif not amount.other and amount.value != 0:
            prices.append(amount)
    return prices, counts


def _ranges(message: _Message, prices: Sequence[_Amount]) -> list[list[_Amount]]:
    """The prices and times, with "8 to 10 hours" as one."""
    found = list[list[_Amount]]()
    for amount in prices:
        last = found[-1][-1] if found else None
        near = last is not None and amount.start - last.end < _NEAR
        if last and near and _run_together(message.text, last, amount):
            found[-1].append(amount)
        else:
            found.append([amount])
    return found


def unused(
    said: str,
    used: Set[int],
    lines: Sequence[Entry],
    question: str = "",
    within: tuple[int, int] | None = None,
) -> list[Unused]:
    """The prices and times in a message that no line has used. `used` has their places.

    A bare number without a name may answer the `question` that came before, about the vehicle.
    """
    message = _message(said)
    about_car = _is_about_the_car(question)
    found = list[Unused]()
    for group in _ranges(message, _sorted(message, _known(lines))[0]):
        amount, places = group[0], frozenset(message.place[one.start] for one in group)
        inside = within is None or (amount.start < within[1] and group[-1].end > within[0])
        if places <= used or not inside or len(found) == _MOST:
            continue
        about = _About(message, min(places), lines, "selling_price")
        kind = next((one.kind for one in group if one.kind != "bare"), "bare")
        if about_car and kind == "bare" and not about.named:
            continue
        if _DENIED.search(message.text[: amount.start][-20:]):
            continue
        clause = message.clause(amount)
        whole = message.text[clause.start : clause.end]
        # "Kit 450 flywheel 320" is one clause, and the 450 may be on the quote.
        one = Unused((about.own if len(group) == 1 else whole).strip()[:_SHOWN])
        one.places, one.value = places, amount.value if len(group) == 1 else None
        one.is_time = kind == "hours" or (None if kind == "bare" else False)
        one.kinds = _called(about.own, about.zone)
        one.is_price = _is_price(about.own, one.kinds)
        one.changes = is_change(message, min(places))
        rate = _RATE.search(about.own) or (
            amount.each and _PER_HOUR.match(message.text, amount.end)
        )
        one.is_rate = rate is not None and rate is not False and not one.is_time
        one.corrects = _CORRECTED.match(one) is not None
        one.named, one.lines = _lines_named(about, one, lines)
        found.append(one)
    return found


def _best(words: set[str], lines: Set[str], *kinds: Mapping[str, str]) -> set[str]:
    """Which of these lines the words fit best. Each of `kinds` has names by line ID.

    A later kind counts only if the words name nothing of the first. So for a price, the work is
    no better match for "cam" than the camshaft.
    """
    known = next((names for names in kinds if lines & {*names}), {})
    fits = {line: called(words, known[line]) for line in lines if line in known}
    return {line for line, fit in fits.items() if fit == max(fits.values())}


def _lines_named(
    about: _About, price: Unused, lines: Sequence[Entry]
) -> tuple[frozenset[str], frozenset[str]]:
    """The lines whose item the words name, and those of them right beside the number.

    A time is for labor, and "$800 for the clutch labor" says nothing about the clutch kit. "The
    belt is a 6 rib" names the belt, and is no price for it.
    """
    text, amount = about.message.text, about.amount
    if price.is_rate:
        return frozenset(), frozenset()
    labor = {line.line_id: line.description for line in lines if line.kind == "labour"}
    others = {line.line_id: line.description for line in lines if line.line_id not in labor}
    # "The kit for 709 with labor" is about the kit.
    is_work = price.is_time or _LABOR.search(_AND_WORK.sub(" ", about.own)) is not None
    kinds = [labor] if is_work else [others] if price.is_time is False else [others, labor]
    named, beside = set[str](), set[str]()
    for mention in about.named:
        words = names(text[mention.start : mention.end])
        best = _best(words, mention.lines, *kinds)
        named |= best
        after: object = _ITS_PRICE.fullmatch(text[mention.end : amount.start][:_NEAR])
        before: object = _FOR_ITEM.fullmatch(text[amount.end : mention.start][:_NEAR])
        surely = price.is_time is not None or amount.each or price.kinds or price.value is None
        surely = bool(surely or price.changes)
        if _PERCENT.match(text, amount.end) and not price.changes:
            surely = after = before = False  # "the pads are at 10 percent"
        # "Kit costs me 285, sell it for 450" names the kit too.
        if (about.is_own or _IT.search(about.own)) and (
            surely or (after if mention.end <= amount.start else before)
        ):
            beside |= best
    if is_work and not price.is_time and not named and len(labor) == 1:
        named = beside = {*labor}  # "labor is 800"
    return frozenset(named), frozenset(beside)


class _About:
    """Which of the owner's words go with one number, when others have words of their own."""

    def __init__(self, message: _Message, place: int, lines: Sequence[Entry], kind: What) -> None:
        self.message, self.place, self.amount = message, place, message.amounts[place]
        # Hours are only for work. A price can be mixed up with any other line.
        usable = [line for line in lines if kind != "hours" or line.kind == "labour"]
        self.mentions = _mentions(message.text, _known(usable))
        self.numbers, counts = _sorted(message, _known(lines))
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
        numbers = _between(self.numbers, start, end)
        if self.amount not in numbers:
            return start, end
        at, first = numbers.index(self.amount), numbers[0].start
        paid = bool(_kinds(self.message.text[start:first][-_NEAR:]))

        def cut(one: _Amount, two: _Amount) -> int:
            breaks = _between(self.message.clauses, one.end, two.start + 1)
            loose = [c for c in breaks if not _TIGHT.search(c.link)] or breaks
            named = self._inside(start, first) or (paid and not self._inside(one.end, two.start))
            if loose:
                return loose[0 if named else -1].start
            # "Cam 425 springs 310" ends with a number, so each name comes before its own.
            ends = not re.search(r"[a-z]{3,}", self.message.text[numbers[-1].end : end])
            return one.end if named or ends else two.start

        left = cut(numbers[at - 1], self.amount) if at else start
        return left, cut(self.amount, numbers[at + 1]) if at + 1 < len(numbers) else end

    def _inside(self, start: int, end: int) -> list[_Mention]:
        return _between(self.mentions, start, end)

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


def _called(own: str, zone: str) -> frozenset[What]:
    """What the words beside a number call it, or else those a little further away."""
    return frozenset(_kinds(own) or _kinds(zone))


def _is_price(own: str, kinds: Set[What]) -> bool:
    """Whether the owner's own words call it what the customer pays."""
    return "selling_price" in kinds or bool(_PRICE.search(own) and "supplier_cost" not in kinds)


def clash(
    number: Number, kind: What, target: Entry, others: Sequence[Entry], question: str = ""
) -> Refusal | None:
    """Why the owner's words can't mean this number for this line, or None if they can.

    `question` is what the chat asked right before those words.
    """
    about = _About(number.message, number.place, [target, *others], kind)
    own, amount, each = about.own, about.amount, number.each
    bare, hours = amount.kind == "bare", kind == "hours"
    fits = _fitting(about, [target, *others], question, hours=hours)
    named = any(target.line_id in lines for lines in fits)
    said = _called(own, about.zone)
    work = {other.line_id for other in others if other.kind == "labour"}
    if about.is_count:
        return Refusal("count", "That says how many, and is no price and no time.")
    if _RATE.search(own) and amount.kind != "hours":
        return Refusal("unclear", "That is the shop's rate. Only an administrator can change it.")
    if bare and not (each or said or named or _LABOR.search(own)) and _is_about_the_car(question):
        return Refusal("vehicle", "That answers the question about the vehicle.")
    if hours:
        if amount.kind == "money" or each or (bare and _kinds(own)):
            return Refusal("unclear", "That is a price, and no number of hours.")
        most = _LONGEST_ANSWER if "hour" in question.casefold() else _MANY
        if number.value > (most if bare else _LONGEST_JOB):
            return Refusal("unclear", "That is too long for one job. Ask what the number is.")
    else:
        if amount.kind == "hours" or (bare and _LABOR.search(own)):
            return Refusal("unclear", "That is a time, and no price.")
        if said and kind not in said:
            return Refusal(
                "unclear",
                "The owner's words say the other kind: what the shop pays or what the customer "
                "pays. Use that one, or ask.",
            )
        works = {*_WORK.findall(own)} - {*target.description.casefold().split()}
        if works and target.kind in ("part", "material"):
            return Refusal(
                "unclear", "That includes the work. Ask what this item costs on its own."
            )
    if (fits and not named) or opposite(names(about.zone), names(target.description)):
        return Refusal("unclear", "Those words may be about another item. Ask which one is meant.")
    if not each and all(len(lines) > 1 for lines in fits if target.line_id in lines) and named:
        return Refusal("unclear", "Those words fit more than one line. Ask which one is meant.")
    if not each and about.is_shared(target, set() if hours else work):
        return Refusal("unclear", "That is one number for more than one line. Ask how to split it.")
    if not each and _TOTAL.search(own) and not about.is_own and (work or not hours):
        return Refusal("unclear", "That is a total. Ask for the number for this line.")
    if not (hours or each) and (about.several or target.effective_quantity not in (None, 1)):
        return Refusal(
            "unclear", "Ask for the price of one. That may be for each or for all of them."
        )
    return None


def _fitting(
    about: _About, lines: Sequence[Entry], question: str, *, hours: bool
) -> list[set[str]]:
    """For each name in the owner's words, the lines that it fits best.

    A question that names only one of them settles it: "What do the rear pads cost?"
    """
    labor = {line.line_id: line.description for line in lines if line.kind == "labour"}
    others = {line.line_id: line.description for line in lines if line.line_id not in labor}
    mentions, text = about.named, about.message.text
    if hours and not mentions and about.amount.kind == "bare":
        other = _About(about.message, about.place, lines, "selling_price")
        mentions = other.named if other.is_own else []  # "belt 9" is no time for the brakes
    kinds = (labor, others) if hours else (others, labor)
    asked = " ".join(re.split(r"[.!;]", part)[-1] for part in question.casefold().split("?")[:-1])
    found = list[set[str]]()
    for mention in mentions:
        best = _best(names(text[mention.start : mention.end]), mention.lines, *kinds)
        of_these = [line for line in lines if line.line_id in best]
        told = {
            line
            for one in _mentions(asked, _known(of_these))
            if len(one.lines) == 1
            for line in one.lines
        }
        found.append(told if len(best) > 1 == len(told) else best)
    return found


def _is_about_the_car(question: str) -> bool:
    *questions, _ = question.casefold().split("?")
    asked = " ".join(re.split(r"[.!;]", text)[-1] for text in questions)
    return bool(_ABOUT_CAR.search(asked)) and not _ABOUT_QUOTE.search(asked)
