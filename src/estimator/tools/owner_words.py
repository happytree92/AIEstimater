"""Read a number from the owner's own words, and refuse a clear contradiction (ADR-0042).

The AI says which line and which kind of number a reply is for, and quotes the owner's words.
`read` finds the one number in exactly those words. `clash` says why the words around it can't
mean what the AI took them for. Both read generously: words that say nothing about the line or
the kind are no reason to ask again, because the owner sees the quote before saying yes to it.
"""

import re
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
_LIKELY_HOURS = Decimal(100)  # more must say "hours", or answer a question about them
_MANY = Decimal(24)  # up to this, "4 plugs" says how many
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
_NUMBER = re.compile(
    rf"""(?P<sign>[$€£]\ ?)?
    (?:(?P<over>\d+/\d+)
      |(?P<digits>(?:\d{{1,3}}(?:,\d{{3}})+(?!\d)|\d+)(?:\.\d+)?|\.\d+)
       (?:[ -](?P<part>1/2|1/4|3/4)\b|\ ?(?P<times>k|\ hundred|\ thousand|\ grand)\b)?
      |\b(?P<words>(?:a\ (?=hundred|thousand|grand(?!\ total)))?{_WORD}(?:(?:\ and\ |[ -]){_WORD})*)
      |\b(?P<single>(?<!of\ )an?(?=\ (?:hour|hr)\b)|hour(?=\ and\ a\ half))
      |\b(?P<half>half(?:\ an?)?\b)|\b(?P<vague>couple|dozen|few|several)\b)
    (?:\ and\ (?:a\ )?(?P<and>half|quarter)\b)?
    (?:(?P<money>\ ?\$(?!\d)|[ -]?(?:dollars?|bucks?|usd|cad)\b)|(?P<hours>[ -]?{_HOUR}))?
    (?:\ and\ (?:a\ )?(?P<later>half|quarter)\b)?
    (?P<each>\ ?(?:each|ea|apiece)\b|\ (?:for\ )?(?:per|each|every|an?)\b|\ ?/(?=\ ?[a-z]))?""",
    re.X,
)
# "$40 a pair" is no price for one, and "2 hours a side" is no time for the job.
_SHARED = re.compile(
    r" ?(?:hours?|hr|h|pair|set|side|day|week|month|axle|dozen|case|box|corner|bank)\b"
)
_EACH_SHARED = re.compile(rf"\b(?:each|every|per){_SHARED.pattern}")
_MINUTES = re.compile(r"[ -]?min(?:ute)?s?\b")
# Pieces of a name, a date, a clock time or a number below zero: F-150, 5W-30, 1:30, -5.
_PIECE_BEFORE = re.compile(r"[a-z#/]$|(?:[a-z]|^|\s)-$|\d[:,.]$")
_PIECE_AFTER = re.compile(r"[a-z]|[/:,]\d")
# These say that the number measures or counts something else.
_MEASURE = re.compile(
    r" ?%|[ -]?(?:min(?:ute)?s?|percent|pct|cents?|seconds?|days?|weeks?|months?|years?|miles?|mi"
    r"|km|mpg|psi|hp|horse(?:power)?|rpm|lbs?|ft|cc|ci|l|lit(?:er|re)s?|volts?|v|cyl(?:inders?)?"
    r"|speed|mm|cm|inch(?:es)?|tenths?|quarters?|thirds?|point|of|[ap]m|engine|motor)\b"
)
_PRICED = re.compile(r"\b(?:cost|costs|sell|sells|charge|charges|bill|pay|paid|runs|price)\b")
_YEAR_ENDS = re.compile(r"$| ?[,;.!?)]| (?:and|to|for|please|but)\b")

# --- Words that change what a number means ---------------------------------------------------

_NO = (
    r"\b(?:not|never|without|instead|cannot|(?:do|does|did|is|was|wo|ca|should|would|ai)n'?t)\b"
    r"(?! (?:\w+ ){0,2}(?:sure|bad|know|remember|worry|mind|matter|forget|clue|idea)\b)"
)
_PRICE = r"(?:price|cost|one|quote|number|rate|hours)"
_DENIED = re.compile(
    rf"{_NO}|\bno$|\bold {_PRICE}|\bused to\b|\b(?:previous|previously|originally)\b"
)
_DENIED_AFTER = re.compile(
    r"^ (?:(?:is|was|does|wo|would|did)n'?t\b|(?:is |was |'s |seems )?(?:way |just )*"
    r"(?:not (?:right|enough|it|ok)|wrong|too (?:much|high|low|many|long|little|steep))\b)"
)
_LIMIT = re.compile(r"\b(?:under|over|below|above|least|most|than|within|max|maximum|minimum) ?$")
_LIMIT_AFTER = re.compile(r"^ (?:tops|max|maximum|minimum|or (?:less|more)|at (?:most|least))\b")
_CHANGE = (
    r"\b(?:lower|raise|bump|drop|knock|cut|reduce|increase|decrease|trim|shave|deduct|subtract"
    r"|remove|add|take)"
)
_BARE = r"(?: (?:the|it|that|this|price|cost|labou?r|time|hours|by|about|up|down))*"
# "Drop the price $20" changes it. "Drop links $20" and "drop the pan, 2 hours" don't.
_CHANGED = re.compile(
    rf"\b(?:another|extra|additional|minus|less|more|from) ?$|{_CHANGE}{_BARE} ?$"
    rf"|{_CHANGE}(?: \S+){{1,5}} (?:price|cost|by) ?$"
)
_CHANGED_MONEY = re.compile(
    rf"(?!\badd){_CHANGE} (?:the|it|that|this)\b(?!.*(?: to| at| is|:|=) ?$)"
)
_CHANGED_AFTER = re.compile(r"^ (?:more(?! or less)|less|extra|additional|minus|off|ago)\b")
_OFF = re.compile(r" ?(?:%|percent)? ?off\b")
_IF = (
    r"(?:if|unless|assuming|depends|depending)\b"
    r"(?! (?:\S+ ){0,3}(?:ok|okay|fine|good|possible|ask)\b)"
)
_ASKING = re.compile(
    r"(?:(?:so|and|ok|but) )?(?:is|are|was|do|does|did|should|what|how|why|which|who)\b"
)
_REVISES = re.compile(
    r"\b(?:actually|scratch|correction|i mean|sorry|wait|oops|nvm|make (?:it|that))\b"
)

# --- Words that say what a number is for ----------------------------------------------------

_THEM = r"(?:customer|customers|client|he|she|they|him|her|them)"
_TO_THEM = r"(?:to |the |my |a )*(?:customer|client|him|her|them)\b"
_THEIRS = r"(?<!customer )(?<!customer's )(?<!his )(?<!her )"
_COSTS = re.compile(
    r"\b(?:costs?|costing|charg(?:e|es|ed|ing)|r[ua]ns?|running|bill(?:s|ed)?|sells?) (?:me|us)\b"
    rf"|{_THEIRS}\bcost(?:s|ing)?\b(?! {_TO_THEM})|\b(?:they|he|she|dealer) charged?\b"
    r"|\b(?:charges|supplier|vendor|dealer|wholesale|markup)\b"
)
_SELLS = re.compile(
    r"\b(?:sell|sells|selling|retail|bill)\b(?! (?:me|us)\b)"
    r"|(?<!they )(?<!he )(?<!dealer )\bcharg(?:e|ed|ing)\b(?! (?:me|us)\b)"
    rf"|\b(?:cost|costs|price) {_TO_THEM}|\bcustomer(?:'s)? (?:cost|price)\b"
    r"|\bto (?:the |my )?(?:customer|client)\b"
)
_PAYS = re.compile(r"\b(?:pay|pays|paying|paid)\b")
_THEY_PAY = re.compile(
    rf"{_PAYS.pattern} (?:me|us)\b|\b{_THEM} paid\b"
    rf"|\b{_THEM}(?: (?!i |we |me )\S+){{0,3}} pay(?:s|ing)?\b"
)
_LABOR = re.compile(r"\blabou?r\b")
_WORK = re.compile(r"\b(?:labou?r|jobs?|install(?:ed|ation|ing)?|replacement|fitted)\b")
_SEVERAL = re.compile(
    r"\b(?:total|altogether|budget|deposit|rate|whole|entire|everything|together|combined|both|pair"
    r"|discount|credit|refund|core|all (?:of|them|this|that))\b"
)
_WHOLE_JOB = re.compile(r"\b(?:whole|entire|everything|altogether|total)\b")
# A clause with one of these speaks for itself: "and the flywheel is on order".
_VERB = re.compile(
    r"\b(?:(?:is|are|was|were)(?! (?:fine|good|ok|okay|fair|plenty|enough|right|total|my|all)\b)"
    r"|went|needs?|order(?:ed)?|reus(?:e|ing)|has|have|got|looks?|came|goes|replace|keep|check|we're)\b"
)
_INTO = re.compile(r" (?:in|inside|on|for|of|behind|from|under)(?: (?:the|this|that|my|his|a))? ")
_JOINED = re.compile(r"and|with|plus|[&+]")
_IT = re.compile(r"\b(?:it|its|it's|that|that's|em)\b")
_ABOUT_CAR = re.compile(
    r"\b(?:engine|motor|year|miles|mileage|odometer|trans(?:mission)?|automatic|manual|speed|model"
    r"|trim|vin|lit(?:er|re)s?|cylinders?|size|drivetrain|awd|vehicle|many)\b"
)
_ABOUT_QUOTE = re.compile(r"\b(?:hours?|labou?r|costs?|charge|prices?|pay|sell|quote)\b")

_BREAK = re.compile(r"[.!?;,()&+]|(?<!\S)-(?!\S)|\b(?:and|but|then|plus|with|so)\b")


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
    text = re.sub(rf"(?<=\d)(?=(?:{_HOUR}|(?:each|ea)\b))", " ", text)  # 8hrs, 450ea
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
        if said["digits"]:
            value = Decimal(said["digits"].replace(",", "")) * _TIMES[said["times"]]
        elif said["words"]:
            value = _spelled(said["words"])
        elif said["single"]:
            value = Decimal(1)
        elif said["hours"] and (said["half"] or said["over"]):  # not the 1/2 bolt
            value = _PARTS.get("half" if said["half"] else said["over"])
        if value is not None and (part := said["part"] or said["and"] or said["later"]):
            value = value + _PARTS[part] if value % 1 == 0 else None
        kind: Literal["money", "hours", "bare"] = "bare"
        if said["sign"] or said["money"]:
            kind = "money"
        elif said["hours"] or said["single"]:
            kind = "hours"
        start, end = match.span()
        before, after = self.text[max(0, start - 60) : start], self.text[end : end + 20]
        shared = said["each"] and _SHARED.match(after)
        piece = said["digits"] and (
            _PIECE_BEFORE.search(before) or (said["each"] != "/" and _PIECE_AFTER.match(after))
        )
        spoiled = shared or piece or _MEASURE.match(after) or (said["sign"] and said["hours"])
        if spoiled or (kind == "bare" and self._is_year(value, before, after)):
            value = None
        return _Amount(start, end, value, kind, bool(said["each"]))

    @staticmethod
    def _is_year(value: Decimal | None, before: str, after: str) -> bool:
        """Whether "2015" is a model year. As a price it needs a word that says so."""
        if value is None or not 1950 <= value <= 2050 or value % 1:
            return False
        priced = value == 2000 or _PRICED.search(before)
        counted = re.search(r"\b(?:an?|the|my|his|in) $", before)
        return not (priced and _YEAR_ENDS.match(after)) or bool(counted)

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
            if self.text[left:right] in {*".!?;"}:
                if self.text[left:right] == "?":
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


def read(quoted: str, messages: Sequence[str]) -> Number:
    """The one number in these words of the owner. Raises ValueError, which says what to ask."""
    words = _plain(quoted).strip(" .,;:!?\"'\u201c\u201d")
    if not words:
        raise ValueError("Quote the owner's exact words.")
    for at in reversed(range(len(messages))):
        text = _plain(messages[at])
        spots = list[tuple[int, int]]()
        spot = text.find(words)
        while spot >= 0 and len(spots) < 20:  # more is no answer
            whole = not (words[0].isalnum() and re.search(r"\w$|\d[.,]$", text[:spot][-2:]))
            if whole and not re.match(r"\w|[.,]\d", text[spot + len(words) :][:2]):
                spots.append((spot, spot + len(words)))
            spot = text.find(words, spot + 1)
        if spots:
            return _number(_Message(messages[at]), at, spots)
    raise ValueError("The owner did not write those words. Quote them exactly, or ask.")


def _number(message: _Message, at: int, spots: Sequence[tuple[int, int]]) -> Number:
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
            found[place] = value, _is_each(message, place)
    if not found:
        raise ValueError(problem)
    if len({*found.values()}) > 1:
        raise ValueError("The owner wrote that more than once. Quote more of the words around it.")
    value, each = next(iter(found.values()))
    return Number(value, each, at, tuple(found), message)


def _is_each(message: _Message, place: int) -> bool:
    """Whether the price is for each one, said right behind it or elsewhere in its clause."""
    head, tail = message.around(place)
    count = message.amounts[place - 1].value if place else None
    each = r"\b(?:each|ea|apiece)\b"
    counted = head.endswith("@ ") and count is not None and count <= _MANY  # "4 plugs @ 12"
    return message.amounts[place].each or bool(re.search(each, f"{head} {tail}")) or counted


def _doubt(message: _Message, place: int, value: Decimal) -> str:
    """Why this is no plain number: a range, a change, a limit, a question, or out of date."""
    amount, (head, tail) = message.amounts[place], message.around(place)
    clause = message.clauses[message.clause_at(amount.start)]
    sentence = [other for other in message.clauses if other.sentence == clause.sentence]
    near = [
        other
        for other in message.amounts[max(place - 1, 0) : place + 2]
        if other is not amount and sentence[0].start <= other.start < sentence[-1].end
    ]
    rest = message.text[amount.end : sentence[-1].end][:_NEAR]
    if not 0 < value < _TOO_MUCH or value != round(value, 2):
        return "That is no price and no number of hours."
    if any(_run_together(message.text, *sorted((amount, other))) for other in near):
        return "Those words give more than one number."
    off = any(_OFF.match(message.text, other.end) for other in near)
    if off or _CHANGED.search(head) or _CHANGED_AFTER.match(tail):
        return "That is a change to a number, and not the new one."
    if amount.kind != "hours" and _CHANGED_MONEY.search(head):
        return "That is a change to a number, and not the new one."
    past = re.search(r"\b(?:was|were)\b", head) and re.search(r"\bnow\b", rest)
    if past or _DENIED.search(head.rstrip()) or _DENIED_AFTER.match(tail):
        return "The owner says that it is not this number, or not any more."
    raised = re.search(r"\bup to $", head) and not re.search(_CHANGE, head)
    if raised or _LIMIT.search(head) or _LIMIT_AFTER.match(tail):
        return "That is a limit."
    if _EACH_SHARED.search(tail):
        return "That is not for one item or one job."
    return _open(message, clause, sentence)


def _run_together(text: str, first: _Amount, second: _Amount) -> bool:
    """Whether two numbers next to each other belong together: "8 to 10", "2 for $80"."""
    between = re.sub(r"\b(?:about|maybe|like|all|the)\b", " ", text[first.end : second.start][:40])
    gap = " ".join(between.split())
    if gap in ("minus", "less", "to", "or", "-", "/", "plus", "+", "x"):
        return {first.kind, second.kind} != {"money", "hours"}
    if second.value is None:  # "10 hours 30 minutes"
        return gap in ("", "and") and _MINUTES.match(text, second.end) is not None
    if gap in ("for", "at", "@"):  # "2 for $80" and "10 hours at $120", but not "12 each for 4"
        return not (first.each or second.each) and (gap == "for" or first.kind == "hours")
    if {first.kind, second.kind} == {"money", "hours"}:
        return False
    between_two = first.kind == "bare" or text[: first.start].endswith("between ")
    return (gap == "and" and between_two) or (not gap and text[second.start] not in "$€£")


def _open(message: _Message, clause: _Clause, sentence: Sequence[_Clause]) -> str:
    """ "If it's $450 skip it" and "is it 10 hours?" state nothing. "Can you do 450?" is a wish."""
    for other in sentence:
        words = message.text[other.start : other.end].strip()[:_NEAR]
        if re.search(rf"\b{_IF}", words) if other is clause else re.match(_IF, words):
            return "That depends on something."
    if clause.sentence not in message.asked:
        return ""
    words = message.text[sentence[0].start : sentence[-1].end].strip()[:_NEAR]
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
    known = {line.line_id: names(line.description) for line in lines}
    every = {word for words in known.values() for word in words}
    found: list[_Mention] = []
    run: set[str] = set()
    for match in re.finditer(r"[a-z0-9]+(?:'[a-z]+)?", text):
        if (word := stem(match[0])) not in every:
            continue
        joined = bool(found) and text[found[-1].end : match.start()] in (" ", "-")
        if joined and (fit := tuple(id_ for id_, all_ in known.items() if run | {word} <= all_)):
            run.add(word)
            found[-1] = _Mention(found[-1].start, match.end(), fit)
        else:
            run = {word}
            fit = tuple(id_ for id_, words in known.items() if word in words)
            found.append(_Mention(*match.span(), fit))
    return found


class _About:
    """Which of the owner's words go with one number, when others have words of their own."""

    def __init__(self, message: _Message, place: int, lines: Sequence[Entry]) -> None:
        self.message, self.amount = message, message.amounts[place]
        self.mentions = _mentions(message.text, lines)
        counts = [a for at, a in enumerate(message.amounts) if self._is_count(at)]
        clause = message.clauses[message.clause_at(self.amount.start)]
        self.is_count = self.amount in counts
        self.several = any(
            clause.start <= count.start < clause.end and count.value != 1 for count in counts
        )
        self.numbers = [a for a in message.amounts if a.value is not None and a not in counts]
        self.sentence = [c for c in message.clauses if c.sentence == clause.sentence]
        start, end = self._zone()
        self.own = self._cut(clause, start, end)
        others = [c for c in self.sentence if c is not clause and c.end > start and c.start < end]
        self.beside = [self._cut(other, start, end) for other in others]

    def _cut(self, clause: _Clause, start: int, end: int) -> _Clause:
        return clause._replace(start=max(clause.start, start), end=min(clause.end, end))

    def _is_count(self, place: int) -> bool:
        """ "4 plugs", but not the 45 in "bearing 45 plugs 60 each"."""
        amount, text = self.message.amounts[place], self.message.text
        if amount.kind != "bare" or amount.value is None or amount.value > _MANY or amount.each:
            return False
        named = next((m for m in self.mentions if m.start == amount.end + 1), None)
        if named is None or not (amount.value == 1 or text[named.end - 1] == "s"):
            return False
        own_name = any(mention.end == amount.start - 1 for mention in self.mentions)
        return not own_name or any(o.each for o in self.message.amounts[place + 1 : place + 2])

    def _zone(self) -> tuple[int, int]:
        """The words from the cut before our number to the cut behind it, in one sentence."""
        start, end = self.sentence[0].start, self.sentence[-1].end
        numbers = [a for a in self.numbers if start <= a.start < end]
        at = next((i for i, a in enumerate(numbers) if a is self.amount), None)
        if at is None:
            return start, end
        first = numbers[0].start
        named = any(start <= mention.start < first for mention in self.mentions)
        paid = bool(_kinds(self.message.text[start:first]))
        left = self._between(numbers[at - 1], self.amount, named, paid) if at else start
        last = self.amount is numbers[-1]
        return left, end if last else self._between(self.amount, numbers[at + 1], named, paid)

    def _between(self, one: _Amount, two: _Amount, named: bool, paid: bool) -> int:
        """Where the words of one number end and those of the next begin.

        At the comma between them, or else at the "and". If there is no such place or more than
        one, it matters whether the owner names an item before its number or after it.
        """
        breaks = [c for c in self.sentence if one.end <= c.start <= two.start and c.link]
        loose = [clause for clause in breaks if not _JOINED.search(clause.link)] or breaks
        inside = any(one.end <= mention.start < two.start for mention in self.mentions)
        leads = named or (paid and not inside)
        if loose:
            return loose[0 if leads else -1].start
        return one.end if leads else two.start

    def _named(self, clause: _Clause) -> list[_Mention]:
        return [m for m in self.mentions if clause.start <= m.start < clause.end]

    def _speaks_for_itself(self, clause: _Clause) -> bool:
        return _VERB.search(self.words(clause)) is not None

    def words(self, clause: _Clause) -> str:
        """The words of a clause, at most a few hundred characters around our number."""
        start = max(clause.start, min(self.amount.start - _NEAR, clause.end - _NEAR))
        return self.message.text[start : clause.end][: 2 * _NEAR]

    def named(self) -> tuple[list[_Mention], bool]:
        """What the words name, and whether the number belongs to all of it."""
        own = self._named(self.own)
        text = self.message.text
        own = [  # "The bearing in the flywheel" is about a bearing
            mention
            for at, mention in enumerate(own)
            if not at or not _INTO.fullmatch(text[own[at - 1].end : mention.start])
        ]
        for clause in self.beside:
            # "Clutch and brakes need doing, 10 hours" is about both, whatever their verb.
            leads = clause.start < self.own.start and not own
            if leads or not self._speaks_for_itself(clause):
                own = [*own, *self._named(clause)]
        if own:
            return own, True
        before = [m for m in self.mentions if m.start < self.amount.start]
        near = [m for m in before if m.start >= self.sentence[0].start]
        return (near[-1:] or self._from_the_sentence_before(before)), False

    def _from_the_sentence_before(self, before: list[_Mention]) -> list[_Mention]:
        """ "The flywheel is worn. It costs me $300"."""
        last = [c for c in self.message.clauses if c.sentence == self.sentence[0].sentence - 1]
        if not last:
            return []
        start, end = last[0].start, last[-1].end
        counted = any(start <= number.start < end for number in self.numbers)
        if not _IT.search(self.words(self.own)) and (
            counted or any(self._speaks_for_itself(clause) for clause in last)
        ):
            return []
        return [mention for mention in before if mention.start >= start]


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
    # Hours are only for work. A price for something can be mixed up with any other line.
    rivals = [o for o in others if kind != "hours" or o.kind == "labour"]
    about = _About(number.message, place, [target, *rivals])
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
        problem = _no_hours(number, about.amount, own, question)
    else:
        problem = _no_price(about, own, kind, said, target, named, number.each)
    if problem:
        return problem
    sides = " ".join([own, *(about.words(clause) for clause in about.beside)])
    if (mentions and not named) or opposite(names(sides), names(target.description)):
        return "Those words are about another line. Use that line, or ask."
    if together and not number.each and any(target.line_id not in m.lines for m in mentions):
        return "That is one number for more than one line. Ask for each line's own."
    if kind == "hours" and rivals and not named and _WHOLE_JOB.search(own):
        return "That is the time for the whole job. Ask for each line's own."
    if kind != "hours" and not number.each and target.effective_quantity not in (None, 1):
        return "Ask whether that is for each one or for all of them."
    return None


def _said_kinds(about: _About, own: str) -> set[What]:
    """The kinds of price right around the number, or else in a remark such as "my cost"."""
    remarks = [about.words(clause) for clause in about.beside]
    after = [c for c in about.message.clauses if c.sentence == about.sentence[0].sentence + 1]
    if after and re.match(r" ?(?:that's|thats|that is) (?:my|our|what)\b", about.words(after[0])):
        remarks.append(about.words(after[0]))
    return _kinds(own) or {kind for remark in remarks for kind in _kinds(remark)}


def _is_about_the_car(question: str) -> bool:
    asked = " ".join(re.findall(r"[^.!?;]+(?=\?)", question))
    return bool(_ABOUT_CAR.search(asked)) and not _ABOUT_QUOTE.search(asked)


def _no_hours(number: Number, amount: _Amount, own: str, question: str) -> str | None:
    if amount.kind == "money" or number.each or (amount.kind == "bare" and _kinds(own)):
        return "That is a price, and no number of hours."
    likely = amount.kind == "hours" or "hour" in question or number.value <= _LIKELY_HOURS
    if number.value > _LONGEST_JOB or not likely:
        return "That is too long for one job. Ask what the number is."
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
    if not each and (about.several or _SEVERAL.search(words)):
        return "That is a total, or no price for one item. Ask for the price of this one."
    return None
