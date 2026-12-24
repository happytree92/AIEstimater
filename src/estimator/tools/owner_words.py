"""Read a number from the owner's own words, and refuse a clear contradiction (ADR-0042).

The AI says which line and which kind of number a reply is for, and quotes the owner's words.
`read` finds the one number in exactly those words. `clash` says why the words around it can't
mean what the AI took them for. Both read generously: words that say nothing about the line or
the kind are no reason to ask again, because the owner sees the quote before saying yes to it.
"""

import re
from bisect import bisect_left
from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Literal, NamedTuple

from estimator.tools.items import names, opposite, stem
from estimator.workspace.documents import Entry

type What = Literal["hours", "supplier_cost", "selling_price"]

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
      |\b(?P<half>half(?:\ an?)?\b)|\b(?P<vague>couple|dozen|few|several)\b)
    (?:\ and\ (?:a\ )?(?P<and>half|quarter)\b)?
    (?:(?P<money>\ ?\$(?!\d)|[ -]?(?:dollars?|bucks?|usd|cad)\b)|(?P<hours>[ -]?{_HOUR})
      |(?P<minutes>[ -]?min(?:ute)?s?\b))?
    (?:\ and\ (?:a\ )?(?P<later>half|quarter)\b)?
    (?P<each>\ ?(?:each|ea|apiece)\b|\ (?:for\ )?(?:per|each|every)\b
      |\ an?(?=\ (?:{_UNIT}|{_SHARED}))|\ ?/(?=\ ?(?:ea\b|each\b|{_UNIT}|{_SHARED})))?""",
    re.X,
)
_EACH_SHARED = re.compile(rf"\b(?:each|every|per) ?{_SHARED}")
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
_PRICED = re.compile(r"\b(?:cost|costs|sell|sells|charge|charges|bill|pay|paid|runs|price)\b")
_YEAR_ENDS = re.compile(r"$| ?[,;.!?)]| (?:and|to|for|please|but)\b")

# --- Words that change what a number means ---------------------------------------------------

_NO = (
    r"\b(?:not|never|without|instead|cannot|(?:do|does|did|is|was|wo|ca|should|would|ai)n'?t)\b"
    r"(?! (?:\w+ ){0,2}(?:sure|bad|know|remember|worry|mind|matter|forget|clue|idea)\b)"
)
_CHANGE = (
    r"\b(?:lower|raise|bump|drop|knock|cut|reduce|increase|decrease|trim|shave|deduct|subtract"
    r"|remove|add)"
)
_BARE = r"(?: (?:the|it|that|this|price|cost|labou?r|time|hours|by|about|up|down))*"
_CHANGED = "That is a change to a number, and not the new one."
_DENIED = "The owner says that it is not this number, or not any more."
_LIMIT = "That is a limit."
_OFFER = "The customer would like that price. The owner didn't agree to it."
_CLOCK = "That is a time of day."
# What the words before a number, with their last space, say against it.
_BEFORE = (
    (
        rf"\b(?:another|extra|additional|minus|less|more|from|plus) $|\+ $|{_CHANGE}{_BARE} $",
        _CHANGED,
    ),
    (rf"{_CHANGE}(?: \S+){{1,5}} (?:price|cost|by) $", _CHANGED),
    (rf"{_NO}|\bno $|\bused to\b|\b(?:previous|previously|originally)\b", _DENIED),
    (r"\bold (?:price|cost|one|quote|number|rate|hours)\b", _DENIED),
    (r"\b(?:under|over|below|above|least|most|than|within|max|maximum|minimum) $", _LIMIT),
    (r"\b(?:wants?|wanted|hoping|willing) to pay $|\boffer(?:s|ed)? (?:me |us )?$", _OFFER),
    (r"\bby $|\b(?:open|close|call|text|come|be|here)(?: \w+)? at $", _CLOCK),
    (rf"^(?!.*(?:{_CHANGE}|\b(?:mark|bring|move|round|go|get)\b)).*\bup to $", _LIMIT),
)
# "Drop the price $20" changes it. "Drop links $20" and "drop the pan, 2 hours" don't.
_BEFORE_MONEY = (
    (r"\b(?:up|down) $", _CHANGED),
    (rf"(?!\badd){_CHANGE} (?:the|it|that|this)\b(?!.*(?: to| at| is|:|=) $)", _CHANGED),
)
_AFTER = (
    (r" (?:more(?! or less)|less|extra|additional|minus|off|ago)\b", _CHANGED),
    (r" (?:over|above|on top of)\b(?: \w+)? cost\b", _CHANGED),
    (r" (?:is|was|does|wo|would|did)n'?t\b", _DENIED),
    (r" (?:is |was |'s |seems )?(?:way |just )*(?:not (?:right|enough|it)|wrong)\b", _DENIED),
    (r" (?:\w+ )?(?:way )?too (?:much|high|low|many|long|little|steep)\b", _DENIED),
    (r" (?:tops|max|maximum|minimum|or (?:less|more)|at (?:most|least))\b", _LIMIT),
    (rf".*\b(?:each|every|per) ?{_SHARED}", "That is not for one item or one job."),
)
_OFF = re.compile(r" ?(?:%|percent)? ?off\b")
_IF = (
    r"(?:if|unless|assuming|depends|depending)\b"
    r"(?! (?:\S+ ){0,3}(?:ok|okay|fine|good|possible|ask)\b)"
)
_ASKING = re.compile(
    r"(?:(?:so|and|ok|but) )?(?:is|are|was|do|does|did|should|what|how|why|which|who)\b"
)
# These ask even without a question mark.
_ASKS = re.compile(
    r"(?:what'?s|does|how(?! about)|is (?:it|that)|would (?:it|that)"
    r"|(?:should|can|could) (?:i|we))\b"
)
_REVISES = re.compile(
    r"\b(?:actually|scratch|correction|i mean|sorry|wait|oops|nvm|make (?:it|that))\b"
)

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
_SEVERAL = re.compile(
    r"\b(?:total|altogether|whole|entire|everything|together|combined|both|pair"
    r"|all (?:of|them|this|that)|for the (?:set|lot|bunch))\b"
)
_NO_PRICE = re.compile(
    r"\b(?:budget|deposit|rate|discount|credit|refund|core|profit|(?:i|we) make)\b"
)
_WHOLE_JOB = re.compile(r"\b(?:together|whole|entire|everything|altogether|total)\b")
# A clause with one of these speaks for itself: "and the flywheel is on order".
_VERB = re.compile(
    r"\b(?:(?:is|are|was|were)(?! (?:fine|good|ok|okay|fair|plenty|enough|right"
    r"|total|my|all|included)\b)"
    r"|went|needs?|brought|brings?|supplied|using|order(?:ed)?|reus(?:e|ing)|has|have|got|looks?"
    r"|came|goes|replace|keep|check|skip|leave|forget|not sure|warranty|don'?t|we're)\b|^ ?no\b"
)
_STATES = re.compile(r"'s\b|\b(?:is|are|was|were|costs?|costing|runs?|will)\b|:")
_INTO = re.compile(r" (?:in|inside|on|for|of|behind|from|under)(?: (?:the|this|that|my|his|a))? ")
_JOINED = re.compile(r"and|\bn\b|with|plus|[&+]")
_IT = re.compile(r"\b(?:it|its|it's|that|that's|em)\b")
_ABOUT_CAR = re.compile(
    r"\b(?:engine|motor|year|miles|mileage|odometer|trans(?:mission)?|automatic|manual|speed|model"
    r"|trim|vin|lit(?:er|re)s?|cylinders?|size|drivetrain|awd|vehicle|many)\b"
)
_ABOUT_QUOTE = re.compile(r"\b(?:hours?|labou?r|costs?|charge|prices?|pay|sell|quote)\b")

_BREAK = re.compile(r"[.!?;]+|[,()&+/]|(?<!\S)-(?!\S)|\b(?:and|n|but|then|plus|with|so)\b")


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


@dataclass(frozen=True)
class Number:
    """A number the owner wrote. `places` tell equal numbers in one message apart."""

    value: Decimal
    each: bool
    at: int  # which message
    places: tuple[int, ...]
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
        self.clauses: list[_Clause] = []
        self.asked: set[int] = set()
        self._split()

    def _amount(self, match: re.Match[str]) -> _Amount | None:
        said = {name: (text or "").strip(" -") for name, text in match.groupdict().items()}
        if said["words"] == "one" and not said["money"] + said["hours"] + said["and"]:
            return None  # "each one is 12"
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
        spoiled = shared or piece or _MEASURE.match(after) or (said["sign"] and said["hours"])
        spoiled = spoiled or before.endswith(
            ("buck ", "point ")
        )  # "a buck twenty", "one point six"
        if spoiled or (value and kind == "bare" and self._is_name(value, before, after)):
            value = None
        return _Amount(start, end, value, kind, bool(said["each"]))

    @staticmethod
    def _is_name(value: Decimal, before: str, after: str) -> bool:
        """Whether this is a model year, or an engine as in "the 5.0"."""
        called = re.search(r"\b(?:an?|the|my|his|in) $", before) is not None
        if not 1950 <= value <= 2050 or value % 1:
            return called and value < 9 and value.as_tuple().exponent == -1
        priced = value == 2000 or _PRICED.search(before)  # 2015 is a price only if they say so
        return called or not (priced and _YEAR_ENDS.match(after))

    def _split(self) -> None:
        """Cut the text at commas, "and" and the like, but not inside a number."""
        start = end = sentence = passed = 0
        breaks = [match.span() for match in _BREAK.finditer(self.text)]
        for left, right in [*breaks, (len(self.text), len(self.text))]:
            while passed < len(self.amounts) and self.amounts[passed].end <= left:
                passed += 1
            if passed < len(self.amounts) and self.amounts[passed].start <= left < len(self.text):
                continue
            if self.text[start:left].strip():
                self.clauses.append(_Clause(start, left, self.text[end:start], sentence))
                end = left
            if {*self.text[left:right]} & {*".!?;"}:
                if "?" in self.text[left:right]:
                    self.asked.add(sentence)
                sentence += 1
            start = right

    def clause_at(self, position: int) -> int:
        return next(i for i, clause in enumerate(self.clauses) if position < clause.end)

    def around(self, place: int) -> tuple[str, str]:
        """The words before and after a number in its clause, up to the next number."""
        amount = self.amounts[place]
        clause = self.clauses[self.clause_at(amount.start)]
        start = max(clause.start, self.amounts[place - 1].end if place else 0, amount.start - _NEAR)
        following = self.amounts[place + 1].start if place + 1 < len(self.amounts) else clause.end
        end = min(clause.end, following, amount.end + _NEAR)
        return self.text[start : amount.start], self.text[amount.end : end]


# --- Reading the number ----------------------------------------------------------------------


def read(quoted: str, messages: Sequence[str], item: str = "") -> Number:
    """The one number in these words of the owner. Raises ValueError, which says what to ask.

    `item` is the line's name: "9 a plug" is for each plug.
    """
    words = _plain(quoted).strip(" .,;:!?\"'\u201c\u201d")
    if not words:
        raise ValueError("Quote the owner's exact words.")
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
    raise ValueError("The owner did not write those words. Quote them exactly, or ask.")


def _number(message: _Message, at: int, spots: Sequence[tuple[int, int]], item: str) -> Number:
    found: dict[int, tuple[Decimal, bool]] = {}
    problem = ""
    for start, end in spots:
        inside = [
            (place, amount.value)
            for place, amount in enumerate(message.amounts)
            if amount.value is not None and amount.start < end and amount.end > start
        ]
        if len(inside) != 1:
            problem = "Quote words that hold exactly one plain price or number of hours, or ask."
            continue
        place, value = inside[0]
        if doubt := _doubt(message, place, value):
            problem = f"{doubt} {_ASK}"
        else:
            found[place] = value, _is_each(message, place, item)
    if not found:
        raise ValueError(problem)
    if len({*found.values()}) > 1:
        raise ValueError("The owner wrote that more than once. Quote more of the words around it.")
    value, each = next(iter(found.values()))
    return Number(value, each, at, tuple(found), message)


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


def _doubt(message: _Message, place: int, value: Decimal) -> str:
    """Why this is no plain number: a range, a change, a limit, a question, or out of date."""
    amount, (head, tail) = message.amounts[place], message.around(place)
    head = head if head.strip() else message.text[: amount.start][-6:]  # "cost plus 50"
    clause = message.clauses[message.clause_at(amount.start)]
    sentence = [other for other in message.clauses if other.sentence == clause.sentence]
    start, end = sentence[0].start, sentence[-1].end
    near = [
        other
        for other in message.amounts[max(place - 1, 0) : place + 2]
        if other is not amount and start <= other.start < end
    ]
    if not 0 < value < _TOO_MUCH or value != round(value, 2):
        return "That is no price and no number of hours."
    if any(_run_together(message.text, *sorted((amount, other))) for other in near):
        return "Those words give more than one number."
    if any(_OFF.match(message.text, other.end) for other in near):
        return _CHANGED  # "take 10% off the $450"
    before = _BEFORE if amount.kind == "hours" else _BEFORE + _BEFORE_MONEY
    for pattern, problem in before:
        if re.search(pattern, head):
            return problem
    for pattern, problem in _AFTER:
        if re.match(pattern, tail):
            return problem
    now = re.search(r"\bnow\b", message.text[amount.end : end][:_NEAR])
    if now and re.search(r"\b(?:was|were)\b", head):
        return _DENIED
    return _open(message, clause, sentence)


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
    unit = first.kind == "bare" != second.kind  # "8 and 10 hours"
    between_two = unit or text[: first.start].endswith("between ")
    return (gap == "and" and between_two) or (not gap and text[second.start] not in "$€£")


def _open(message: _Message, clause: _Clause, sentence: Sequence[_Clause]) -> str:
    """ "If it's $450 skip it" and "is it 10 hours?" state nothing. "Can you do 450?" is a wish."""
    for other in sentence:
        words = message.text[other.start : other.end].strip()[:_NEAR]
        if other is clause and re.search(rf"\b{_IF}", words):
            return "That depends on something."
        # "It's 87, but if we go OEM it's 143" depends only for the other number.
        if re.match(_IF, words) and not re.search(r"\d", words):
            return "That depends on something."
    words = message.text[sentence[0].start : sentence[-1].end].strip()[:_NEAR]
    if clause.sentence not in message.asked:
        return "The owner is asking." if _ASKS.match(words) else ""
    asked = clause is sentence[-1] and not re.match(r"(?:can|could|will|would) you\b", words)
    return "The owner is asking." if asked or _ASKING.match(words) else ""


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
    lines: tuple[str, ...]


def _mentions(text: str, lines: Sequence[Entry]) -> list[_Mention]:
    """Every place that names a line. "Serp" is the serpentine belt, and "cat" may be two parts."""
    known = {line.line_id: names(line.description) for line in lines}
    every = {word for words in known.values() for word in words}
    called: dict[str, set[str]] = {}
    found: list[_Mention] = []
    for match in re.finditer(r"[a-z0-9]+(?:'[a-z]+)?", text):
        word = stem(match[0])
        if match[0] not in called:
            short = word in every or len(match[0]) > 3
            called[match[0]] = {
                line
                for line, words in known.items()
                if short and any(name.startswith(word) for name in words)
            }
        joined = bool(found) and text[found[-1].end : match.start()] in (" ", "-")
        if not called[match[0]] or (word == "cover" and not joined):
            continue  # "5 hours should cover it" names no valve cover
        if joined and (both := called[match[0]].intersection(found[-1].lines)):
            found[-1] = _Mention(found[-1].start, match.end(), tuple(sorted(both)))
        else:
            found.append(_Mention(*match.span(), tuple(sorted(called[match[0]]))))
    return found


class _About:
    """Which of the owner's words go with one number, when others have words of their own."""

    def __init__(self, message: _Message, place: int, lines: Sequence[Entry], kind: What) -> None:
        self.message, self.amount = message, message.amounts[place]
        # Hours are only for work. A price can be mixed up with any other line.
        usable = [line for line in lines if kind != "hours" or line.kind == "labour"]
        self.mentions = _mentions(message.text, usable)
        self.any_line = _mentions(message.text, lines)
        counts = self._counts()
        clause = message.clauses[message.clause_at(self.amount.start)]
        self.is_count = self.amount in counts
        self.several = any(clause.start <= a.start < clause.end and a.value != 1 for a in counts)
        # "Four fifty" and "$88 a side" are prices too, only unclear. "2015" and "5.0L" are not.
        self.numbers = [
            a
            for a in message.amounts
            if a.value or a.each or a.kind != "bare" or message.text[a.start].isalpha()
            if a not in counts
        ]
        self.sentence = [c for c in message.clauses if c.sentence == clause.sentence]
        self.start, self.end = start, end = self._zone()
        self.own = clause._replace(start=max(clause.start, start), end=min(clause.end, end))
        self.beside = [
            c._replace(start=max(c.start, start), end=min(c.end, end))
            for c in self.sentence
            if c is not clause and c.end > start and c.start < end
        ]

    def _counts(self) -> set[_Amount]:
        """ "4 plugs", but not the 45 in "bearing 45 plugs 60 each"."""
        starts = {mention.start: mention.end for mention in self.any_line}
        ends = {*starts.values()}
        found, amounts = set[_Amount](), self.message.amounts
        for amount, following in zip(amounts, [*amounts[1:], None], strict=True):
            if amount.kind != "bare" or not amount.value or amount.value > _MANY or amount.each:
                continue
            end = starts.get(amount.end + 1)
            if end is None or (amount.value != 1 and self.message.text[end - 1] != "s"):
                continue
            if amount.start - 1 not in ends or (following and following.each):
                found.add(amount)
        return found

    def _zone(self) -> tuple[int, int]:
        """From the cut before our number to the cut behind it, in one sentence.

        Two numbers part at the comma between them, or else at the "and". If there is no such
        place or more than one, it matters whether the owner names an item before its number.
        """
        start, end = self.sentence[0].start, self.sentence[-1].end
        numbers = [a for a in self.numbers if start <= a.start < end]
        if self.amount not in numbers:
            return start, end
        at, first = numbers.index(self.amount), numbers[0].start
        named = any(start <= mention.start < first for mention in self.mentions)
        paid = bool(_kinds(self.message.text[start:first][-_NEAR:]))

        def cut(one: _Amount, two: _Amount) -> int:
            breaks = [c for c in self.sentence if one.end <= c.start <= two.start]
            loose = [c for c in breaks if not _JOINED.search(c.link)] or breaks
            inside = any(one.end <= mention.start < two.start for mention in self.mentions)
            leads = named or (paid and not inside)
            if loose:
                return loose[0 if leads else -1].start
            return one.end if leads else two.start

        left = cut(numbers[at - 1], self.amount) if at else start
        return left, cut(self.amount, numbers[at + 1]) if at + 1 < len(numbers) else end

    def words(self, clause: _Clause) -> str:
        """The words of a clause, at most a few hundred characters around our number."""
        start = max(clause.start, min(self.amount.start - _NEAR, clause.end - _NEAR))
        return self.message.text[start : clause.end][: 2 * _NEAR]

    def named(self) -> tuple[list[_Mention], bool]:
        """What the words name, and whether the number belongs to all of it."""
        found: list[_Mention] = []
        last = 0
        for mention in self.inside(self.own.start, self.own.end):
            # "The bearing in the flywheel" is about a bearing.
            if not found or not _INTO.fullmatch(self.message.text[last : mention.start]):
                found.append(mention)
            last = mention.end
        for clause in self.beside:
            # "Clutch and brakes need doing, 10 hours" is about both, whatever their verb.
            named = self.inside(clause.start, clause.end)
            leads = clause.start < self.own.start and not found
            if leads or not _VERB.search(self.words(clause)) or self._governs(clause, named):
                found += named
        if found:
            return found, True
        near = self.inside(self.sentence[0].start, self.amount.start)
        return near[-1:] or self._from_the_sentence_before(), False

    def _governs(self, clause: _Clause, named: Sequence[_Mention]) -> bool:
        """Whether its verb is about our words too: "got the radiator and fan for $265"."""
        verb = _VERB.search(self.message.text, clause.start, clause.end)
        joined = clause.end < self.own.start and _JOINED.search(self.own.link)
        first = verb is not None and bool(named) and verb.start() < named[0].start
        return bool(joined) and first and not _STATES.search(self.words(self.own))

    def inside(self, start: int, end: int) -> list[_Mention]:
        first, last = (bisect_left(self.mentions, (at,)) for at in (start, end))
        return self.mentions[first:last]

    def _from_the_sentence_before(self) -> list[_Mention]:
        """ "The flywheel is worn. It costs me $300"."""
        last = [c for c in self.message.clauses if c.sentence == self.sentence[0].sentence - 1]
        if not last:
            return []
        start, end = last[0].start, last[-1].end
        own_number = any(start <= number.start < end for number in self.numbers)
        apart = own_number or any(_VERB.search(self.words(clause)) for clause in last)
        return [] if apart and not _IT.search(self.words(self.own)) else self.inside(start, end)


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
) -> str | None:
    """Why the owner's words can't mean this number for this line, or None if they can.

    `question` is what the chat asked right before those words.
    """
    problem = None
    for place in number.places:
        problem = _problem(number, place, kind, target, others, _plain(question))
        if problem is None:
            return None
    return problem


def _problem(
    number: Number, place: int, kind: What, target: Entry, others: Sequence[Entry], question: str
) -> str | None:
    about = _About(number.message, place, [target, *others], kind)
    mentions, together = about.named()
    named = any(target.line_id in mention.lines for mention in mentions)
    own = about.words(about.own)
    said = _said_kinds(about, own)
    if about.is_count:
        return "That says how many, and is no price and no time."
    bare = about.amount.kind == "bare" and not number.each and not said and not named
    if bare and not _LABOR.search(own) and _is_about_the_car(question):
        return "That answers the question about the vehicle."
    if kind == "hours":
        problem = _no_hours(number, about, own, question)
    else:
        problem = _no_price(about, own, kind, said, target, named and together, number.each)
    if problem:
        return problem
    if _is_corrected(number.message, place, kind, target, others):
        return "The owner corrected that number. Use the later one, or ask."
    sides = names(" ".join([own, *map(about.words, about.beside)]))
    if (mentions and not named) or opposite(sides, names(target.description)):
        return "Those words are about another line. Use that line, or ask."
    work = {other.line_id for other in others if other.kind == "labour"}
    if together and not number.each and _is_shared(mentions, target, work):
        return "That is one number for more than one line. Ask for each line's own."
    if kind == "hours" and work and not named and _WHOLE_JOB.search(own):
        return "That is the time for the whole job. Ask for each line's own."
    if kind != "hours" and not number.each and target.effective_quantity not in (None, 1):
        return "Ask whether that is for each one or for all of them."
    return None


def _is_shared(mentions: Sequence[_Mention], target: Entry, work: set[str]) -> bool:
    """Whether something else is named too. In "belt and tensioner", "belt" is another belt.

    "Clutch" can be the kit or the work on it, so for a price the work is no other line.
    """
    alone = any({*mention.lines} - work == {target.line_id} for mention in mentions)
    return any(
        target.line_id not in mention.lines or (alone and len({*mention.lines} - work) > 1)
        for mention in mentions
    )


def _said_kinds(about: _About, own: str) -> set[What]:
    """The kinds of price right around the number, or else in a remark such as "my cost"."""
    remarks = [about.words(clause) for clause in about.beside]
    after = [c for c in about.message.clauses if c.sentence == about.sentence[0].sentence + 1]
    if after and re.match(r" ?(?:that's|thats|that is) (?:my|our|what)\b", about.words(after[0])):
        remarks.append(about.words(after[0]))
    return _kinds(own) or {kind for remark in remarks for kind in _kinds(remark)}


def _is_about_the_car(question: str) -> bool:
    *questions, _ = question.split("?")
    asked = " ".join(re.split(r"[.!;]", text)[-1] for text in questions)
    return bool(_ABOUT_CAR.search(asked)) and not _ABOUT_QUOTE.search(asked)


def _is_corrected(
    message: _Message, place: int, kind: What, target: Entry, others: Sequence[Entry]
) -> bool:
    """Whether the next number replaces this one, as in "10 hours. Actually make it 9"."""
    amount, later = message.amounts[place], message.amounts[place + 1 : place + 2]
    if not later or later[0].value is None:
        return False
    if not _REVISES.search(message.text[amount.end : later[0].start][:_NEAR]):
        return False
    after = _About(message, place + 1, [target, *others], kind)
    another = any(target.line_id not in mention.lines for mention in after.named()[0])
    return not another and kind in (_kinds(after.words(after.own)) or {kind})


def _no_hours(number: Number, about: _About, own: str, question: str) -> str | None:
    bare = about.amount.kind == "bare"
    if about.amount.kind == "money" or number.each or (bare and _kinds(own)):
        return "That is a price, and no number of hours."
    timed = not bare or "hour" in question or _LABOR.search(own)
    if number.value > _LONGEST_JOB or not (timed or number.value <= _MANY):
        return "That is too long for one job. Ask what the number is."
    for start, end in ((about.own.start, about.own.end), (about.start, about.end)):
        named = any(start <= mention.start < end for mention in about.any_line)
        if named and not timed and not about.inside(start, end):  # "thermostat 18"
            return "Those words are about another line, and don't speak of hours. Ask."
        if named:
            break
    return None


def _no_price(
    about: _About, own: str, kind: What, said: set[What], target: Entry, named: bool, each: bool
) -> str | None:
    if about.amount.kind == "hours" or (about.amount.kind == "bare" and _LABOR.search(own)):
        return "That is a time, and no price."
    if said and kind not in said:
        return "The owner says that it is the other kind of price: their cost, or what they charge."
    quiet = [w for c in about.beside if not _VERB.search(w := about.words(c))]
    words = " ".join([own, *quiet])
    if named:  # "The kit for this job"
        words = re.sub(r"\b(?:for|on) (?:this|the|that) job\b", "", words)
    works = {match[0] for match in _WORK.finditer(words)}
    if target.kind in ("part", "material") and works - {*target.description.casefold().split()}:
        return "That includes the work. Ask what this item costs on its own."
    if named and target.effective_quantity in (None, 1):  # "$450 total for the kit"
        words = re.sub(r"(?<=\d) (?:total|altogether)\b", "", words)
    if _NO_PRICE.search(words) or (not each and (about.several or _SEVERAL.search(words))):
        return "That is a total, or no price for one item. Ask for the price of this one."
    return None
