"""Take prices out of the AI's own sentences, and mark what nobody checked (ADR-0042).

The AI never states a dollar amount. This works out what each number in its text is, from the
words beside it: hours, a percentage, a size, a year, a part number, a count. A number that
nothing explains could be a price, so it goes.

- Hours and percentages show only if a record, a setting, the quote or the owner gave them.
- Any other number that the words explain shows. If nobody gave it, its sentence says so.
"""

import json
import re
import unicodedata
from collections.abc import Iterable, Iterator, Sequence
from decimal import Decimal
from typing import Any, Literal, NamedTuple

# --- The words that decide -----------------------------------------------------------------
# These explain the number beside them. A word that is missing here hides a number that could
# have been shown. It never shows an amount, because a number with no explanation goes.


def _words(text: str) -> frozenset[str]:
    return frozenset(text.split())


_UNITS = {
    word: words.split()[0]
    for words in (
        *("foot feet ft", "inch inches in-lb in-lbs", "mm", "cm", "thou", "square sq"),
        *("quart quarts qt qts", "gallon gallons gal", "ounce ounces oz", "cc ml", "cubic ci cid"),
        *("liter liters litre litres l", "pound pounds lb lbs", "kg", "nm n·m", "psi", "bar"),
        *(
            "horse horsepower hp whp",
            "rpm",
            "mile miles mi",
            "mph",
            "mpg",
            "lph",
            "degree degrees deg °",
        ),
        *("volt volts v", "amp amps", "ohm ohms", "octane", "ton", "mix", "duration"),
        *("lsa", "gears", "ratio", "week weeks", "month months", "year years", "am pm"),
    )
    for word in words.split()
}
_TIME = {
    **dict.fromkeys(("hour", "hours", "hr", "hrs", "h"), "hour"),
    **dict.fromkeys(("day", "days"), "day"),
    **dict.fromkeys(("minute", "minutes", "min", "mins"), "minute"),
}
# "6-speed", "8-bolt", and "the 2nd one", which needs no check.
_BUILD = _words("speed door cylinder cyl valve lug bolt row pin spline gauge wd")
_ORDER = _words("st nd rd th")
# What people count, and the words that may stand in between: "8 new spark plugs".
_PARTS = _words(
    """bolts nuts studs washers screws clips pins plugs pads rotors calipers shoes drums hoses
    clamps belts tires wheels lugs injectors coils wires valves springs lifters pushrods rockers
    pistons rings rods bearings seals gaskets filters bushings struts shocks joints sensors bulbs
    fuses hubs axles cylinders heads caps kits sets pairs bottles cans tubes coats"""
)
_THINGS = _words("things questions options items lines jobs versions sections steps passes stops")
_BETWEEN = _words("spark head main rod valve brake wheel fuel oil front rear new more other x")
# "DOT 4", "Stage 2", "RO 4471", "Silverado 1500". "All 4" needs no check.
_LABELS = _words("dot size grade stage phase type gen cylinder bank sensor")
_LONG_LABELS = _words("ro po silverado sierra ram")
_ALL = _words("all qty")
# "The 5.3", "since 2014", "2014 and newer"
_NAMING = _words("the a an your that this my our his her their these those any every not")
_SINCE = _words("in from since before after until early late")
_NEWER = _words("newer later older earlier")
_SURE = _words("sure certain positive confident")  # "I'm 100% sure."
_MOST = 40  # Nobody counts more of one part on a car. "The 89 pads" is a price.

# These speak for a price.
_SIGNS = "$€£¥¢"
_MONEY = _words("dollar dollars buck bucks cent cents usd cad eur euro euros gbp")
_PRICES = _words("price prices cost costs total subtotal pay paid charge sell sells sold tax labor")
# Before a number that nothing else explains: "The total is five."
_LEADS = _words(
    """is are was be it's that's at for to about around roughly nearly almost only just say
    figure run runs cost costs pay paid under over another"""
)

# These end the name of a thing: "8 spark plugs | and 2 rotors".
_SMALL_WORDS = _words(
    """a an the and or but of for to in on at by is are was were be it if as so with plus per
    from than then that this you your we i me my not no only each apiece ea"""
)

_ONES = "one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen"
_TENS = "ten twenty thirty forty fifty sixty seventy eighty ninety"
_NUMERALS = {word: number for number, word in enumerate(_ONES.split(), 1)}
_NUMERALS |= {word: 10 * number for number, word in enumerate(_TENS.split(), 1)}
_NUMERALS |= {"sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19}
_SCALES = {"hundred": 100, "hundreds": 100, "thousand": 1000, "thousands": 1000}
_SCALES |= {"grand": 1000, "million": 1000000, "k": 1000}

NOT_CHECKED = "(not checked)"
NO_HOURS = "(no hours on record)"

# What is known of a number: (9, "quart"), (2015, "year"), (4, "after dot"), ("f150", "code").
type Fact = tuple[Decimal | str, str]
type Known = frozenset[Fact]
# "price", "hours" and "percent" hide the number. "spec" shows it as not checked, and so does
# "vehicle" unless the sentence is a question. "plain" just shows it.
type Kind = Literal["price", "hours", "percent", "spec", "vehicle", "plain"]


class Token(NamedTuple):
    kind: str  # "number", "code", "place", "word" or "sign"
    text: str  # in lower case
    start: int
    end: int
    raw: tuple[str, ...] = ()  # each number as written: ("12", "14") for "12-14"
    values: tuple[Decimal | None, ...] = ()  # None if the words don't say how many


# --- Words and numbers ------------------------------------------------------------------------

_VAGUE = r"half(?:\s+of)?(?:\s+an?)?|(?:an?\s+)?(?:couple|few)(?:\s+of)?|several|an?"
_SCALE = "(?:" + "|".join(word for word in _SCALES if word != "k") + ")"
_NUMERAL = "(?:" + "|".join([*_NUMERALS, _SCALE]) + ")"
_FRACTION = "[¼-¾⅓-⅞]"
_ONE = rf"""(?:(?:
    \d+(?:\.\d+)?:1(?![\d.]*\d)                                                 # 10.7:1
  | (?:\d{{1,2}}[ -])?\d{{1,2}}/[1-9]\d?(?![\d/])                               # 1 1/2
  | \d{{1,3}}(?:\.\d{{3}})*,\d\d(?!\d)                                          # 1.200,00
  | (?:\d{{1,3}}(?:[,\u00a0\u2009\u202f]\d{{3}})+(?!\d)|\d+)(?:\.\d+)?{_FRACTION}?
  | \.\d+ | {_FRACTION}
  | (?:\b(?:{_VAGUE})\s+(?={_SCALE}\b))?                                        # half a grand
    \b{_NUMERAL}\b(?:(?:(?<=d)\s+and\s+|[\s-]+){_NUMERAL}\b)*                   # a hundred and ten
  )(?:\s+and\s+a\s+(?:half|quarter)\b)?
  | \b(?:{_VAGUE})\s+(?:more\s+)?(?=(?:hours?|hrs?)\b)                         # half an hour
)"""
_COUNTS = "|".join({*_UNITS, *_TIME, *_MONEY, *_SCALES, *_PARTS, "each", "ea", "per", "percent"})
_TOKEN = re.compile(
    rf"""
    (?P<place> (?:\b(?:line|option|step|version)\s+|(?<!&)\#)\d{{1,2}}(?![.,]?\d)
      | \b(?:lines|options|steps|cylinders)\s+\d{{1,2}}\b
        (?:(?:\s*(?:,|&|-|\u2013|\band\b|\bor\b|\bto\b))+\s*\d{{1,2}}\b)*
        (?![.,]?\d|\s*%|\s*-?(?:{_COUNTS})\b) )
    | (?P<number> (?:(?<=between\s){_ONE}\s+and\s+{_ONE}|{_ONE})
        (?:\s?k?(?:[-\u2013/+]|\s+(?:to|or|then|through)\s+)[{_SIGNS}]?\s*{_ONE}(?!\d*[a-z]+-?\d))*
        (?:\s*k\b|\s+{_SCALE}\b)* \+? )
    | (?P<word> (?:(?<=\w)-)?[^\W\d_]+(?:['\u2019·-][^\W\d_]+)* )
    | (?P<sign> \S )
    """,
    re.X | re.I,
)
_NUMBER = re.compile(_ONE, re.X | re.I)
_CODE = re.compile(
    r"(?<![\w.])(?:\d{3}/\d\dZ?R\d\d|[A-Za-z\d]++(?:-[A-Za-z\d]++)*+(?:(?<=x\d)\.\d+)?)(?![.,]\d)"
)
_MODEL = re.compile(r"[A-Z]{1,3}\d{1,3}[A-Z]{0,2}|[A-Z]-\d{2,4}|[A-Z]{2}-\d|\d[xX]\d")
_PART = re.compile(
    r"([A-Z]+)(?:-[A-Z]+)*-?\d[\w.-]*"  # QVX-30110, OIL-5W30-Q, M12x1.5
    r"|\d[\d-]*([A-Z]+)(?:-[A-Z]+)*-?\d[\w-]*"  # 5W-30, 15400-PLM-A02
    r"|\d{3}/\d\dZ?R\d\d"  # 225/45R17
)
_NOT_NAMES = {*_MONEY, *_PRICES, *(word[:-1] for word in _PARTS), "us", "x"}  # "USD748", "KIT-680"
_NOT_MIDDLES = {*_UNITS, *_TIME, *_SCALES}  # "2k-3k", "10hr-12hr"
_YEAR = r"^(?:19|20)\d\d$"
_SIZE = r"^\d\.\d$"
_AND_A_HALF = re.compile(r"\s+and\s+a\s+(?:half|quarter)\b", re.I)
_NUMBERED = re.compile(r"(?m)^[ \t#>-]*(\d{1,2})[.)](?=\s)")
_SENTENCE = re.compile(r"\n|(?<=[.!?])[\"')\]]*\s+(?![a-z\s])")
_EACH = "|".join({*_UNITS, *_TIME, *(word[:-1] for word in _PARTS), "piece", "pop", "side"})
_PRICE_START = re.compile(rf"(?:(?:\bUS|\bCA?)?[{_SIGNS}]|\b(?:{'|'.join(_MONEY)}))\s*\Z", re.I)
_PRICE_END = re.compile(
    rf"(?:ish\b|s\b)?(?P<money>\s*[{_SIGNS}](?!\s*\d)|\s*-?(?:{'|'.join(_MONEY)})\b)?"
    rf"(?P<per>\s*(?:/\s*|per\s+)[a-z]+|\s+(?:each|ea|apiece)\b|\s+an?\s+(?:{_EACH})\b)?",
    re.I,
)


def _plain(text: str) -> str:
    """The text with ordinary digits and no markup, every character still in its place."""

    def ordinary(character: str) -> str:
        if character in "*_`\\~":
            return " "
        if character.isdecimal():
            return str(int(character))
        same = "x" if character == "\u00d7" else unicodedata.normalize("NFKC", character)
        return same if len(same) == 1 and not character.isspace() else character

    text = re.sub(r"</?[a-zA-Z][^<>\d\n]*>", lambda tag: " " * len(tag[0]), text)
    return "".join(map(ordinary, text))


def _stem(word: str) -> str:
    return word[:-1] if len(word) > 3 and word.endswith("s") else word


def _code(text: str) -> str:
    return text.casefold().replace("-", "")


def _is_code(raw: str, known: Known) -> bool:
    """Whether this is a name such as F-150 or a part number."""
    if (_code(raw), "code") in known and (not raw.isdigit() or len(raw) > 4):
        return True
    part = _PART.fullmatch(raw)
    if part and (part[1] or "").casefold() in _NOT_NAMES:
        return False
    middle = (part[2] or "").casefold() if part else ""
    if middle == "x" or ("-" in raw and middle in _NOT_MIDDLES):
        return False
    return bool(part or _MODEL.fullmatch(raw))


def _value(text: str) -> Decimal | None:
    """The number that digits or words spell, or None if they don't say exactly."""
    text, _, extra = re.sub(r"[,\u00a0\u2009\u202f]", "", text).partition(" and a ")
    total = {"half": Decimal("0.5"), "quarter": Decimal("0.25")}.get(extra, Decimal(0))
    for number in re.findall(rf"\d+/\d+|\d*\.?\d+|{_FRACTION}", text.removesuffix(":1")):
        top, _, bottom = number.partition("/")
        value = top if top.isascii() else str(unicodedata.numeric(top))
        total += Decimal(value) / Decimal(bottom or 1)
    spoken = 0
    for word in re.findall(r"[a-z]+", text):
        if word in ("couple", "few", "several"):
            return None
        if word == "half":
            total += Decimal("0.5")
        elif word in _SCALES:
            spoken = (spoken or 1) * _SCALES[word]
        else:
            spoken += _NUMERALS.get(word, word in ("a", "an") and not total)
    return total + spoken


def _numbers(text: str) -> tuple[tuple[str, ...], tuple[Decimal | None, ...]]:
    """Each number in "12-14" or "1.2 to 1.5k", as written and as a value."""
    each = tuple(number[0] for number in _NUMBER.finditer(text)) or (text,)
    scale = text[text.rindex(each[-1]) + len(each[-1]) :]
    times = 1
    for word in re.findall(r"[a-z]+", scale):
        times *= _SCALES.get(word, 1)
    values = tuple(value and value * times for value in map(_value, each))
    return tuple(number + scale.rstrip("+") for number in each), values


def _tokens(text: str, known: Known | None = None) -> list[Token]:
    """The words and numbers of a plain text. Without `known` it is a source.

    An owner types "ls3" and "qvx-30110". In the AI's text, only capitals make a new name.
    """
    found: list[Token] = []
    at = 0
    while match := _TOKEN.search(text, at):
        code = _CODE.match(text, match.start())
        name = re.sub(r"(?<=\d)s$", "", code[0]) if code else ""  # "F-150s"
        if known is None:
            name = name.upper()
        if code and re.search(r"\d", name) and _is_code(name, known or frozenset()):
            found.append(Token("code", _code(name), *code.span(), (name,)))
        else:
            kind, words = str(match.lastgroup), match[0].casefold().replace("\u2019", "'")
            raw, values = _numbers(words) if kind == "number" else ((), ())
            found.append(Token(kind, words.lstrip("-"), *match.span(), raw, values))
        at = found[-1].end
    return found


# --- What a number is ---------------------------------------------------------------------------


def _amount(text: str, number: Token) -> tuple[bool, int, int]:
    """Whether a number is money or the price of one, and where the whole amount stands."""
    before = _PRICE_START.search(text, max(0, number.start - 8), number.start)
    after = _PRICE_END.match(text, number.end)
    per = (after["per"] or "").strip() if after else ""
    if per == "each" and number.text in ("one", "two"):  # "They take one each."
        per = ""
    start = before.start() if before else number.start
    money = before or per or (after and after["money"])
    return bool(money), start, after.end() if after else number.end


class Sentence(NamedTuple):
    """Where a sentence, a list item or a line stands."""

    start: int
    end: int
    priced: bool = False  # it has a word for a price
    asked: bool = False  # it is a question


class Place(NamedTuple):
    """A number and the words around it."""

    number: Token
    name: list[str]  # the words after it, up to a small word, a number or a comma
    thing: list[str]  # the words before it, past a colon, a bracket or an "x"
    after: list[str]  # the next two words or signs, whatever they are
    before: list[str]  # the last two, nearest first
    near: set[str]  # the words within reach on both sides
    sentence: Sentence

    @property
    def few(self) -> bool:
        """A count of something, and not a price like the 89 in "the 89 pads"."""
        values = self.number.values
        return all(value is not None and value <= _MOST and value % 1 == 0 for value in values)

    @property
    def label(self) -> str:
        return self.before[self.before[0] == ":"]

    def looks(self, pattern: str) -> bool:
        return all(re.search(pattern, number) for number in self.number.raw)

    @property
    def odd(self) -> bool:
        """Written as no price is: 1-8-7-2-6-5-4-3, 10.7 to 1, 10.7:1, .040, 7/16, 12611384."""
        order = self.few and len(self.number.raw) > 3
        ratio = self.number.text.endswith((" to 1", ":1"))
        return order or ratio or self.looks(r"\.\d{3,}$|/(?:2|4|8|16|32|64)$|^\d{7,}$")


def _place(tokens: Sequence[Token], at: int, sentence: Sentence) -> Place:
    def words(near: Iterable[Token], *, past: str = "") -> list[str]:
        found: list[str] = []
        for token in near:
            if token.text in past:
                continue
            if token.kind not in ("word", "code") or token.text in _SMALL_WORDS:
                break
            found.append(token.text)
        return found

    after, before = tokens[at + 1 : at + 5], tokens[max(at - 6, 0) : at][::-1]
    return Place(
        number=tokens[at],
        name=words(after),
        thing=words(before, past="():x"),
        after=[*(token.text for token in after[:2]), "", ""],
        before=[*(token.text for token in before[:2]), "", ""],
        near={_stem(token.text) for token in (*before[:4], *after)},
        sentence=sentence,
    )


def _is_part(word: str) -> bool:
    return f"{_stem(word)}s" in _PARTS


def _outright(place: Place) -> tuple[Kind, set[str], int] | None:
    """What the next words say it is, such as 10 "hours", and how many of them say so."""
    for count, word in enumerate(place.name[:3], 1):
        if word in _TIME:
            return "hours", {_TIME[word]}, count
    if place.after[0] in ("%", "percent"):
        kind: Kind = "plain" if place.after[1] in _SURE else "percent"
        return kind, {"percent", *(f"% {word}" for word in place.near)}, 1
    word = place.after[place.after[0] == "more"]  # "90 more degrees"
    if word in _ORDER:
        return "plain", {"order"}, 1
    if place.few and _stem(word) in _BUILD and word not in _PARTS:
        return "vehicle", {_stem(word)}, 1
    unit = _UNITS.get(word) or _UNITS.get(word.split("-")[0])
    if unit == "liter" and place.looks(_SIZE) and not word.endswith("s"):
        return "vehicle", {"engine"}, 1  # "the 5.0L", not "5.0 liters of coolant"
    return ("spec", {unit}, 1) if unit else None


def _block(place: Place) -> bool:
    """ "408 stroker", "350 small block", and not "the 680 stroker kit"."""
    return place.looks(r"^\d{3}$") and (
        place.name[:2] in (["small", "block"], ["big", "block"])
        or (place.name[:1] == ["stroker"] and not any(map(_is_part, place.name[1:2])))
    )


def _given_as(place: Place) -> set[str]:
    """What a number is to the owner or to a record. An amount is nothing but a price."""
    if outright := _outright(place):
        return outright[1]
    units: set[str] = set()
    if place.label in _LABELS | _LONG_LABELS or re.search(_YEAR, place.before[1]):
        units.add(f"after {place.label}")  # "DOT 4", "a 2010 Mazda 3"
    if place.odd:
        units.add("as written")
    if place.looks(_YEAR):
        units |= {"year", *map(_stem, place.name)}
    if place.looks(_SIZE) or _block(place) or (place.looks(r"^\d{3}$") and place.before[0] == "a"):
        units.add("engine")
    if place.few:
        plural = [at for at, word in enumerate(place.name, 1) if word.endswith("s")]
        units |= {_stem(word) for word in place.name[: min(plural, default=0)]}
    return units


def _said_as(place: Place) -> set[str]:
    """What the AI may mean by a number that somebody gave."""
    units = {f"after {place.label}", "as written", *map(_stem, place.name)}
    if place.before[0] in _NAMING | _SINCE:
        units |= {"year", "engine"}  # "the 5.0", "since 2015"
    if place.looks(_SIZE) and place.before[0] not in _LEADS:
        units.add("engine")
    if place.few and place.before[0] in (":", "(", "x"):
        units |= set(map(_stem, place.thing))  # "Spark plugs: 8"
    if all(value is not None and value >= 10000 for value in place.number.values):
        units.add("mile")  # "with 180k on it"
    return units


def _judge(place: Place, known: Known) -> tuple[Kind, int]:
    """What a number is, and how many words after it belong to it. If nothing says, a price."""
    kind, units, words = _outright(place) or ("price", _said_as(place), 0)
    if all(any((value, unit) in known for unit in units) for value in place.number.values):
        return "plain", 0
    return (kind, words) if words else (_explained(place), 0)


def _counted(place: Place) -> Kind | None:
    """What a small number counts: "8 spark plugs", "Spark plugs x 8", "two things"."""
    spoken = not re.search(rf"\d|{_FRACTION}", place.number.text)
    one = place.number.values == (Decimal(1),)
    if place.label in _ALL or (spoken and one):  # "all 4", "one more bottle"
        return "plain"
    for word in place.name:
        if word in _THINGS or (one and _is_part(word)):
            return "plain"
        if word in _PARTS:
            return "spec"
        if word not in _BETWEEN and not _is_part(word):
            break
    of_them = place.after[0] == "of" and place.after[1] in ("them", "these", "those")
    if of_them or (place.before[0] == "x" and place.thing):
        return "spec"
    small = all(value and value <= 12 for value in place.number.values)
    more = place.after[0].isalpha() and place.after[0] not in _SMALL_WORDS
    if spoken and small and (more or place.before[0] not in _LEADS):
        return "plain"  # "two rotors", and not "the total is five"
    return None


def _explained(place: Place) -> Kind:
    """What the words around a number that nobody gave say it is. If they say nothing, a price."""
    if place.label in _LONG_LABELS or (place.few and place.label in _LABELS):
        return "vehicle"
    if place.few and (counted := _counted(place)):
        return counted
    named, lead = place.before[0] in _NAMING, place.before[0] in _LEADS
    if lead and place.sentence.priced:  # "The total is 1.850"
        return "price"
    if place.odd:
        return "spec"
    sold = place.after[0] == "for" or any(map(_is_part, place.name[:1]))  # "the 1995 kit"
    if place.looks(_YEAR) and not place.sentence.priced:
        newer = place.after[1] in _NEWER or (place.name and place.number.text.endswith("+"))
        since = place.before[0] in _SINCE or newer  # "2014 and newer", "the 2014+ trucks"
        return "vehicle" if since or (named and place.name and not sold) else "price"
    if place.looks(_SIZE) and not sold:
        said = (place.name or place.sentence.asked) and not lead and not place.sentence.priced
        return "vehicle" if named or said else "price"
    return "vehicle" if _block(place) else "price"


# --- Sources ------------------------------------------------------------------------------------


def _facts(text: str) -> Iterator[Fact]:
    """What the owner, a record or a setting says each number is."""
    text = _plain(text)
    tokens = _tokens(text)
    for at, token in enumerate(tokens):
        if token.kind == "code":
            yield token.text, "code"
        elif token.kind == "number" and not _amount(text, token)[0]:
            units = _given_as(_place(tokens, at, Sentence(0, len(text))))
            yield from ((v, unit) for v in token.values if v is not None for unit in units)


def known(
    texts: Iterable[str],
    *,
    codes: Iterable[str] = (),
    counts: Iterable[tuple[str, str]] = (),
    hours: Iterable[str] = (),
    percentages: Iterable[tuple[str, Decimal]] = (),
    replies: Iterable[str] = (),
) -> Known:
    """Every number that somebody gave, with what it is.

    `texts` are the owner's messages and the names in the records, `counts` hold a quantity and
    a name, and `percentages` a word such as "tax" and its rate. Of the app's earlier `replies`
    only the hours count, because hours that nobody gave were never shown.
    """
    facts = {fact for text in texts for fact in _facts(text)}
    facts |= {(_code(code), "code") for code in codes}
    for quantity, name in counts:
        words = _tokens(_plain(name))
        facts |= {(Decimal(quantity), _stem(word.text)) for word in words}
    facts |= {(Decimal(value), "hour") for value in hours}
    facts |= {(value, f"% {word}") for word, value in percentages}
    facts |= {fact for text in replies for fact in _facts(text) if fact[1] == "hour"}
    return frozenset(facts)


# --- What the owner sees --------------------------------------------------------------------------


def _sentences(text: str) -> Iterator[Sentence]:
    start = 0
    ends = [match.span() for match in _SENTENCE.finditer(text)]
    for end, after in [*ends, (len(text), len(text))]:
        words = text[start:end].casefold()
        priced = not _PRICES.isdisjoint(re.findall(r"[a-z]+", words))
        yield Sentence(start, end, priced, words.rstrip().endswith("?"))
        start = after


def _numbering(text: str) -> set[int]:
    """Where a list has its own numbers. In "75. That is the price", the 75 is not one."""
    starts, last = set(), 0
    for match in _NUMBERED.finditer(text):
        number = int(match[1])
        if number == 1 or (last and 0 < number - last <= 2):
            starts.add(match.start(1))
            last = number
    return starts


def _findings(text: str, known: Known) -> Iterator[tuple[Sentence, Kind, int, int]]:
    """Each number in a plain text: its sentence, what it is, and where all of it stands."""
    tokens, listed, done = _tokens(text, known), _numbering(text), 0
    sentences = _sentences(text)
    sentence = next(sentences)
    for at, token in enumerate(tokens):
        while token.start >= sentence.end:
            sentence = next(sentences)
        if token.kind == "code":
            fine = (token.text, "code") in known or _MODEL.fullmatch(token.raw[0])
            yield sentence, "plain" if fine else "spec", token.start, token.end
        elif token.kind == "number" and token.start >= done and token.start not in listed:
            money, start, done = _amount(text, token)
            kind: Kind = "price"
            words = 0
            if not money:
                kind, words = _judge(_place(tokens, at, sentence), known)
            if words:  # "14 labor hours", "an hour and a half"
                start, done = token.start, tokens[at + words].end
                done = half.end() if (half := _AND_A_HALF.match(text, done)) else done
            yield sentence, kind, start, done


def _with_markup(text: str, start: int, end: int) -> tuple[int, int]:
    """The span, and the markup around it if that opens or closes inside: "**14** hours"."""
    while start and text[start - 1] in "\\~":
        start -= 1
    if re.search(r"[*_`]", text[start:end]):
        while start and text[start - 1] in "*_`":
            start -= 1
        while text[end : end + 1] and text[end] in "*_`":
            end += 1
    return start, end


def _edit(text: str, known: Known, *, price: str, hours: str) -> tuple[str, int]:
    """The text with `price` and `hours` in place of what may not show, marked if `price` is set."""
    text = re.sub(rf"\s?{re.escape(NOT_CHECKED)}", "", text, flags=re.I)
    edits: list[tuple[int, int, str]] = []
    doubtful: set[Sentence] = set()
    for sentence, kind, start, end in _findings(_plain(text), known):
        if kind in ("price", "hours", "percent"):
            edits.append((*_with_markup(text, start, end), hours if kind == "hours" else price))
        elif kind == "spec" or (kind == "vehicle" and not sentence.asked):
            doubtful.add(sentence)
    removed = len(edits)
    if price:
        for sentence in doubtful:
            words = text[sentence.start : sentence.end].rstrip().rstrip(".!?:")
            stop = sentence.start + len(words)
            edits.append((stop, stop, f" {NOT_CHECKED}"))
    for start, end, instead in sorted(edits, reverse=True):
        text = text[:start] + instead + text[end:]
    for note in filter(None, (price, hours)):
        again = rf"(?:(?:[ \t,/+=~\u2013-]|\b(?:to|or|and)\b)+{re.escape(note)})+"
        text = re.sub(re.escape(note) + again, note, text).replace(f"({note})", note)
    return text, removed


def checked(text: str, known: Known, *, price: str) -> tuple[str, int]:
    """A reply as the owner may see it, and how many numbers were taken out.

    `price` stands where an amount was.
    """
    return _edit(text, known, price=price, hours=NO_HOURS)


def _tidy(text: str) -> str:
    """Close the gap that an amount left: "Brakes for (588)" becomes "Brakes"."""
    text = re.sub(r"[ \t]{2,}", " ", re.sub(r"\([ \t]*\)", "", text))
    dangling = r" (?:for|at|under|over|about|around|of|to|is|from)"
    text = re.sub(rf"(?im)(?:{dangling})? ?(?=[.,;:!?]|$)", "", text)
    return text.strip(" \n,;:\u2013-")


def without_prices(text: str, known: Known) -> tuple[str, int]:
    """A title, tags or suggested replies with every amount cut out, and how many there were.

    Open WebUI asks for these as JSON, so only the texts inside it change.
    """
    removed = 0

    def cut(value: Any) -> Any:
        nonlocal removed
        if isinstance(value, dict):
            return {key: cut(item) for key, item in value.items()}
        if isinstance(value, list):
            return [kept for item in value if (kept := cut(item)) != ""]
        if value is None or isinstance(value, bool):
            return value
        words, count = _edit(str(value), known, price="", hours="")
        removed += count
        return _tidy(words) if count else words

    whole = re.fullmatch(r"\s*(?:```\w*\s*)?(\{.*\})\s*(?:```)?\s*", text, re.S)
    try:
        answer = json.loads(whole[1]) if whole else text
    except ValueError:
        answer = text
    shown = cut(answer)
    return shown if isinstance(shown, str) else json.dumps(shown, ensure_ascii=False), removed
