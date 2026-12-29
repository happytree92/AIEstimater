"""Take prices out of the AI's own sentences, and mark what nobody checked (ADR-0042).

The AI never states a dollar amount. The words beside a number, on its own line, say what it is:
hours, a size, a year, a count. A number that they don't explain could be a price, so it goes.
- Hours and percentages show only if a record, a setting, the quote or the owner gave them.
- Any other number that is explained shows. If nobody gave it, its sentence says so.
- A bare number that the owner wrote shows, unless it stands where a price would.
"""

import json
import re
import unicodedata
from bisect import bisect_right
from collections.abc import Iterable, Iterator
from decimal import Decimal
from typing import Any, Literal

from estimator.tools.addresses import without_addresses

_words = str.split

# --- The words that decide -----------------------------------------------------------------
# These explain the number before them, with "/" between two units.
_UNITS = """foot feet ft / inch inches in-lb / mm / cm / cubic / square sq / quart quarts qt qts /
    gallon gallons / ounce ounces oz / liter l / liters / pound pounds lb lbs / psi / n·m nm / lph /
    horse horsepower hp / rpm / mph / mile miles / degree degrees ° / volt volts / amp amps / mix /
    gauge / octane / duration / lsa / week weeks / month months / year years / speed / door / lug /
    cylinder cylinders / bolt / spline splines / ton / wd / st nd rd th"""
_UNIT = {word: group.split()[0] for group in _UNITS.split("/") for word in group.split()}
_FEW = _words("speed door cylinder bolt lug wd")  # no car has 90 of these
_PARTS = _words("""bolts studs plugs pads rotors calipers injectors valves springs lifters pistons
    rods bearings seals gaskets hoses clamps tires kits coats""")
_KINDS = _words("""new used front rear left right upper lower inner outer spark head main brake cam
    valve lug wheel oil exhaust intake manifold flywheel more other""")  # "8 spark plugs"
_THINGS = _words("things questions options items lines sections steps stops")  # need no check
_ENGINES = _words("stroker engine motor small big")  # "408 stroker", "350 small block"
# And these the number after them: "the 5.3", "the other two".
_NAMING = _words("the a an your that this my")
_COUNTED = _words("all both other those these first last next")
# These speak for a price. "The total is five."
_SIGN = "[$€£¥¢]"
_MONEY = "(?:dollars?|bucks?|bills|cents?|usd|cad|euros?)"
_PRICED = re.compile(r"(?i)\b(?:prices?|costs?|total|pays?|paid|charge|sells?|sold|spend|budget)\b")
_LEADS = _words("""is are was be it's that's at for to about around say figure run runs cost costs
    roughly only just under over than another""")
# These end the name of a thing: "8 spark plugs | and 2 rotors", "1950 | shipped".
_SMALL = _words("a an the and or of for to in on at by is are was with plus per from each it you i")
_ENDS = _SMALL + _words("""before after all flat max shipped total job quote estimate budget deposit
    include includes including cover covers buy buys get gets installed delivered out even cash tops
    limit cap ceiling if should labor""")
_ONES = "one two three four five six seven eight nine ten eleven twelve"
_NUMERALS = {word: Decimal(number) for number, word in enumerate(_ONES.split(), 1)}
_SPELLED = _NUMERALS | {"an": Decimal(1), "halfan": Decimal("0.5")}
_BIG = "(?:thir|four|fif|six|seven|eigh|nine)teen|(?:twen|thir|for|fif|six|seven|eigh|nine)ty"
_SCALE = r"(?:hundreds?|thousands?|grand(?!\s+(?:total|cherokee|caravan|prix|am)\b)|million)"

NOT_CHECKED = "(not checked)"
NO_HOURS = "(no hours on record)"

# --- Finding the numbers ----------------------------------------------------------------------

_SPOKEN = rf"\b(?:{'|'.join([*_NUMERALS, _BIG, _SCALE])})\b"
_VAGUE = r"(?:\b(?:half(?:\s+an?)?|(?:a\s+)?(?:couple|few|dozen)(?:\s+of)?|another|an?)\s+)"
_ONE = rf"""(?:
    \d+(?:\.\d+)?:1\b | (?:\d+[ -])?\d+/\d+                        # 10.7:1, 1 1/2
  | (?:\d{{1,3}}(?:[,\u00a0\u202f]\d{{3}})+(?!\d)|\d+)(?:\.\d+)?  # 1,850.00
  | \.\d+ | [¼-¾⅐-⅟]
  | (?:{_VAGUE}(?={_SCALE}))?{_SPOKEN}(?:(?:[\s-]+|(?<=d)\s+and\s+){_SPOKEN})*
    (?:\s+and\s+a\s+half\b)?
  | {_VAGUE}(?=(?:more\s+)?(?:hours?|hrs?)\b|{_MONEY}\b(?!\s+(?:amount|figure)))  # half an hour
)"""
_NUMBER = re.compile(rf"""(?xi)(?P<sign>(?:\bUS|\bCA?)?{_SIGN}\s*|\b(?:USD|CAD)\s*)?
    (?P<all>(?:(?<=between\s){_ONE}\s+and\s+)?
      {_ONE}(?:k?(?:[\u2013+-]|\s+(?:to|or|then|through)\s+){_SIGN}?{_ONE})*)
    (?P<scale>\s?k\b|\s+{_SCALE}\b)? (?:ish\b|s\b|\+)?
    (?P<price>\s*{_SIGN}(?!\s*\d)|[\s-]*{_MONEY}\b)?
    (?P<per>(?:/|\s+per\s+)[a-z]+|\s+(?:each|ea|apiece|an?\s+(?:hour|day|foot|quart))\b)?""")
_EACH_ONE = re.compile(f"(?xi){_ONE}")
_HOURS = re.compile(
    rf"(?i)[\s-]*(?:(?!(?:{'|'.join(_SMALL)})\b)[a-z]+[\s-]+){{0,2}}"
    r"(?P<unit>hours?|hrs?|h|days?|minutes?|mins?)\b(?P<half>\s+and\s+a\s+half\b)?"
)
# Working time without a number: "a day and a half of work", "takes all weekend".
_SPENT = re.compile(
    r"(?i)\b(?:(?:all|(?:most|half) of an?|half(?: an?)?|the (?:whole|entire|better part of an?)"
    r"|an?|(?:an? )?(?:couple|few)(?: of)?|another|several)[\s-]+"
    r"(?:(?:whole|full|good|solid|long|more|extra)\s+)*(?:(?:work|working|shop|labou?r)[\s-]*)?"
    r"(?:days?|weekends?|mornings?|afternoons?|evenings?|nights?"
    r"|weeks?(?=(?:'s?)?(?: of)? (?:work|labou?r)\b))(?:'s?(?!\w))?"
    r"(?:\s+and (?:an? )?(?:half|quarter|bit)|\s+or (?:so|two|more))?)\b"
)
_WORKING = re.compile(
    r"(?i)\b(?:takes?|took|taking|work|working|labou?r|jobs?|allow|figure|plan|expect|spend|needs?"
    r"|book|be|is|it's|that's|about|around|roughly)\b"
)
_PERCENT = re.compile(r"\s*(?:%|percent\b)(?P<sure>\s+sure\b)?", re.I)
# The words before a number: "the hours would be 11", "wait 30 minutes", "since 2014", "built
# from 2008 to 2017", "a Mazda 3", "2012 Porsche 911", "Spark plugs: 8", "Spark plugs x 8".
_HOURS_ARE = re.compile(r"\b(?:hours|hrs)(?::|(?:\s+(?:would|will|be|are|were|to))*)\s+\Z", re.I)
_WAIT = re.compile(r"""(?ix)\b(?:(?:wait|sit|cool|cure|idle|soak)(?:\s+(?:for|about|it))*
    |check(?:\s+(?:it|again))*\s+in)\s+\Z""")
_DATED = re.compile(r"""(?ix)\b(?:since|before|until|years?
    |(?:built|made|used|ran|came\s+out|changed)\b[^\d.]*(?:from|in))\s+\Z""")
_ONE_OF = re.compile(r"(?i)\b(?:is|was|on|not|from)\s+an?\s+\Z")  # "that one was a 2014."
_NAMED = re.compile(r"\b(?:[Aa]n?|[Tt]he|[Mm]y|[Tt]his|(?:19|20)\d\d)\s+[A-Z][A-Za-z]+\s+\Z")
_AS_WRITTEN = (  # 10.7:1, .040, 12611384, and 5/8, but not 89 1/2
    r".*:1|\d*\.\d{3,}|\d{7,}|\d?[13579]/(?:2|4|8|16|32)"
)
_BESIDE = re.compile(r"([a-z]+)\s*[:(x\u00d7]\s*\Z", re.I)
_MANY = re.compile(r"[a-z-]{3,}(?<![si])s")  # "clips", and not "this", "less" or "has"
_CODED = re.compile(r"\s+(?:(?:[a-z]+\s+)?of\s+)?N{4}")  # "2 QVX-30110", "2 jugs of CLT-GAL"
_WORD = re.compile(r"[^\W_]+(?:['·-][^\W_]+)*|\S")
# F-150, LS3 and V8 are names. QVX-30110, 5W-30, 225/45R17 and 4L60E are looked up. Digits
# alone, letters alone, and 328i in small letters must be known.
_TRUCK = r"(?:silverado|sierra|ram)\s[1-6]500"
_NAME = re.compile(rf"[A-Z]{{1,3}}\d{{1,3}}[A-Z]{{0,2}}|[A-Z]-\d{{2,4}}|4[xX][24]|(?i:{_TRUCK})")
_CODE = re.compile(rf"""(?xi)(?<![\w.$]) (?!(?:USD|CAD|US|KIT|TAX|TOTAL|LABOR)-?\d)
    (?: \d{{3}}/\d\dZ?R\d\d | 4x[24] | \d[A-Z]\d\d[A-Z] | \d{{1,2}}W-?\d\d | \d{{5,}}-[A-Z\d-]+
      | \d{{3,4}}(?:x?i|HD|SS|Z) | {_TRUCK} | \d[\d-]{{3,}}\d
      | [A-Z]{{1,9}}(?:-[A-Z]{{1,9}}){{0,2}}-?\d[A-Z\d]*(?:-[A-Z\d]+)* | [A-Z]+(?:-[A-Z]+)+ )
    (?=s?\b)(?![.,]\d)""")
# "line 3", "lines 1, 2 and 4", "#12"
_PLACE = re.compile(
    r"(?i)(?:(?:\b(?:line|option|step|cylinder)\s+|(?<!&)#)\d{1,2}|\b(?:line|option|step|cylinder)s"
    r"\s+\d{1,2}(?:-\d{1,2}|(?:,\s*\d{1,2})*,?\s+(?:and|or|to|through)\s+\d{1,2})?)"
    rf"\b(?![.,]\d|\s*%|\s+(?:{_MONEY}|each|hours?|hrs?)\b)"
)
_ITEM = re.compile(r"(?m)^[ \t#>-]*(\d{1,2})[.)](?=\s)")
_SENTENCE = re.compile(r"\n|(?<=[.!?])[\"')\]]*\s+(?![a-z\s])")
_ESCAPE = re.compile(r"(?<!\\)\\++(?:u([0-9a-fA-F]{4})|/)")
_CLAUSE = re.compile(r"[\n;]|[,.!?]\s")

# What is known of a number: (9, "quart"), (4, "after dot"), ("f150", "code"), (408, "own"),
# (5.0, "size"), ("2010 Subaru Outback 2.5", "vehicle"). And (5, "lines") if the quote has five.
type Fact = tuple[Decimal | str, str]
type Known = frozenset[Fact]
# "price" and "hours" show only if known. "spec" is marked if not known, and so is "vehicle",
# except in a question. "plain" needs no check.
type Kind = Literal["price", "hours", "spec", "vehicle", "plain"]
# With the names that a source would have to give the same number, and where it ends.
type Meaning = tuple[Kind, set[str], int]


def _plain(text: str) -> str:
    """The text with ordinary digits and no markup, every character still in its place."""

    def ordinary(character: str) -> str:
        if character in "*_`\\~\u2019":
            return "'" if character == "\u2019" else " "
        same = unicodedata.normalize("NFKC", character)
        same = same if len(same) == 1 and not character.isspace() else character
        if same.isdecimal():
            return str(int(same))
        # Any other number in one character, such as a twelve in a circle, explains nothing.
        return "⅟" if same.isnumeric() and same not in "¼½¾" else same

    text = re.sub(r"</?[a-zA-Z][^<>\d\n]*>", lambda tag: " " * len(tag[0]), text)
    return "".join(map(ordinary, text))


def _code(text: str) -> str:
    return text.casefold().replace("-", "")


def _values(number: re.Match[str]) -> list[Decimal | str]:
    """Each number in "12-14", "two and a half" or "1.2 to 1.5k". A strange one stays as written."""
    values: list[Decimal | str] = []
    times = 1000 if (number["scale"] or "").strip().casefold() == "k" else 1
    for one in _EACH_ONE.findall(number["all"]) or [number["all"]]:
        text = re.sub(r"[,\s]", "", one.casefold())
        whole, half, _ = text.partition("andahalf")
        value = Decimal(whole) if re.fullmatch(r"\d*\.?\d+", whole) else _SPELLED.get(whole)
        values.append(text if value is None else (value + Decimal("0.5") * bool(half)) * times)
    return values


def _meaning(text: str, number: re.Match[str], *, priced: bool, source: bool) -> Meaning:
    """The first rule that explains the number. `priced` says that its sentence speaks of a price.

    Of a `source`, the owner or a record, only the names count, and a price gives none.
    """
    start, end = number.span()
    written = [one[0].casefold() for one in _EACH_ONE.finditer(number["all"])] or [number["all"]]
    left = text[max(0, start - 40) : start].rpartition("\n")[2]
    right = text[end : end + 60].partition("\n")[0]
    last = (_WORD.findall(left.lstrip(" \t#>-")) or [""])[-1]
    before = "" if last in (".", "!", "?") else last.casefold()
    follow = _WORD.findall(right.casefold().removeprefix("-")) or [""]
    first = follow[0]
    stop = (at for at, word in enumerate(follow) if word in _ENDS or not word[:1].isalnum())
    words = follow[: min(next(stop, 4), 4)]  # only the name of the thing

    def looks(pattern: str) -> bool:
        return not number["scale"] and all(re.fullmatch(pattern, one) for one in written)

    # An amount: $40, 40 dollars, 40 each, 40/hr. But "They take one each."
    amount = number["sign"] or number["price"] or number["per"] or re.search(_SIGN, number["all"])
    if amount and number[0].casefold() != "one each":
        return ("price", set(), end)

    # What the next word says: 10 hours, 6% tax, 22 ft-lb.
    if hours := _HOURS.match(right):
        names = set() if hours["half"] else {hours["unit"][0].casefold()}
        return ("spec" if _WAIT.search(left) else "hours", names, end + hours.end())
    if percent := _PERCENT.match(right):
        near = re.findall(r"[a-z]+", (left[-30:] + right[:30]).casefold())
        names = {"percent", *(f"% {word}" for word in near)}
        return ("plain" if percent["sure"] else "price", names, end + percent.end())
    if first == '"' and looks(r"[1-9]?\d(?:\.\d+)?|(?:\d[ -])?\d+/\d+|\.\d+"):
        line = text[text.rfind("\n", 0, start) + 1 : start]
        first = "" if len(re.findall(r'(?<!\d)"', line)) % 2 else "inch"  # not "it is 80"
    unit = _UNIT.get(first) or _UNIT.get(first.split("-")[0], "")
    spoken = all(word in _NUMERALS for word in written)
    few = first in _UNIT and (spoken or looks(r"1?\d")) and follow[:2] != ["door", "to"]
    if unit and (few or unit not in _FEW):
        kind: Kind = "plain" if unit == "st" else "vehicle" if unit in (*_FEW, "liter") else "spec"
        return (kind, {unit, "size"} if unit == "liter" else {unit}, end)

    # What the word before it says, or how it is written: RO 4471, .040, 1-8-7-2-6-5-4-3.
    if before in ("ro", "po") or (before in ("dot", "size", "grade", "stage") and looks(r"\d\d?")):
        return ("vehicle", {f"after {before}"}, end)
    if looks(_AS_WRITTEN) or re.fullmatch(r"\d\d?(?:-\d\d?){3,}", number["all"]):
        return ("spec", {"as written"}, end)

    # It is bare. The owner's own number shows, unless it stands where a price would.
    year, size = looks(r"(?:19|20)\d\d"), looks(r"\d\.\d")
    named = before in _NAMING
    dated = bool(_DATED.search(left) or (_ONE_OF.search(left) and not first.isalnum()))
    lead = before in _LEADS or first == "for" or not (before.isalnum() or before in ("", ","))
    engine = first in _ENGINES
    # "a 2015 Mustang", "2015 trucks", and not "Kit 1950 Flywheel 350" or "the 1950 kit".
    part = engine or first in _PARTS or f"{first}s" in _PARTS
    title = last[:1].isupper() and before not in _SMALL + _NAMING
    capital = bool(words) and right.lstrip(" -")[0].isupper()
    car = first in ("cars", "trucks", "models") or (capital and not part and not title)
    sized = named or (bool(words) and before not in _LEADS)
    if not source:
        own = named or engine or car or dated or (size and sized) or not (priced or lead)
    elif year:  # "2015 mustang clutch", and not "1950 for the kit" or "2000 max"
        starts = named or before in ("", "on", "for")
        own = car or (starts and bool(words) and not (part or priced))
    elif size:
        own = named or car or not (priced or lead)
    else:
        own = (engine and looks(r"\d{3}")) or not (priced or part or not _NAMED.search(left))
    names = {"size" if size else "own"} if own and not spoken else set()
    # "The hours would be 11", "18 hours out and in, 14 to assemble".
    if _HOURS_ARE.search(left) or (first == "to" and "hours" in left and looks(r"[12]?\d")):
        names.add("h")

    # What it counts. Nobody counts to 40 on a car, so "the 89 pads" is a price.
    kind = "price"
    model = car and (before in ("for", "to") or before not in _LEADS)
    if (size and sized) or (year and (model or dated) and not priced):
        kind = "vehicle"
    elif spoken or looks(r"[1-3]?\d"):
        thing = next((at for at, word in enumerate(words) if _MANY.fullmatch(word)), -1)
        coded = _CODED.match(right) is not None
        names |= {word.removesuffix("s") for word in (words if coded else words[: thing + 1])}
        if (beside := _BESIDE.search(left)) and not source:  # "Seal: 31" from the owner is a price
            names.add(beside[1].casefold().removesuffix("s"))
        direct = thing >= 0 and all(word in _KINDS or set(word) == {"n"} for word in words[:thing])
        what = words[thing] if direct else ""
        one = before == "all" or written == ["one"] or (written == ["1"] and bool(words))
        many = before in _COUNTED or (named and words) or (first == "of" and not lead)
        asked = left.casefold().endswith("asked for ") and looks(r"\d")
        if what in _PARTS or (coded and not lead) or asked or follow[:2] == ["of", "them"]:
            kind = "spec"
        elif what in _THINGS or one or (spoken and (direct or many or (thing >= 0 and not lead))):
            kind = "plain"
    elif re.fullmatch(r"(?i)\d{2,3}(?:k|,\d{3})|\d{5,}", number[0]):
        names.add("mile")  # "with 180k on it"
    return (kind, names, end)


def _blank_names(text: str, known: Known | None = None) -> tuple[str, list[re.Match[str]]]:
    """The text with N for each name, part number, line and list number, and what names nobody gave.

    Without `known` it is a source, where a name may be in lower case.
    """
    found: list[re.Match[str]] = []
    listed = {0}
    lines = max((int(value) for value, name in known or () if name == "lines"), default=12)

    def name(match: re.Match[str]) -> str:
        code = match[0]
        given = (_code(code), "code") in (known or ())
        mixed = re.search(r"\d", code) and re.search(r"[A-Za-z]", code)
        common = _NAME.fullmatch(code)
        if not given and not common and not (mixed and (known is None or code.isupper())):
            return code
        if known is None or not (given or common):
            found.append(match)
        return "N" * len(code)

    for vehicle in (str(value) for value, kind in known or () if kind == "vehicle"):
        # "The price for the 2010 Subaru Outback 2.5 is below": the 2.5 is no price.
        whole = re.compile(rf"(?i)(?<!\w){re.escape(vehicle)}(?![\w]|[.,]\d)")
        text = whole.sub(lambda match: "N" * len(match[0]), text)

    def item(match: re.Match[str]) -> str:
        number = int(match[1])
        if not listed & {number - 1, number - 2}:  # "75. That is the price."
            return match[0]
        listed.add(number)
        return match[0].replace(match[1], "N" * len(match[1]))

    def place(match: re.Match[str]) -> str:
        most = lines if "line" in match[0].casefold() else 99 if "#" in match[0] else 12
        there = all(int(number) <= most for number in re.findall(r"\d+", match[0]))
        return "N" * len(match[0]) if there else match[0]  # a quote with 5 lines has no line 45

    return _CODE.sub(name, _PLACE.sub(place, _ITEM.sub(item, text))), found


def _facts(text: str) -> Iterator[Fact]:
    """What the owner or a record says each number is. A price gives nothing."""
    text, codes = _blank_names(_plain(text))
    yield from ((_code(code[0]), "code") for code in codes)
    yield from ((_code(time[0]), "spent") for time in _SPENT.finditer(text))
    for number in _NUMBER.finditer(text):
        start, end = number.span()
        clause = _CLAUSE.split(text[max(0, start - 80) : start])[-1]
        clause += _CLAUSE.split(text[end : end + 80])[0]
        names = _meaning(text, number, priced=bool(_PRICED.search(clause)), source=True)[1]
        yield from ((value, name) for value in _values(number) for name in names)


def known(
    texts: Iterable[str],
    *,
    codes: Iterable[str] = (),
    counts: Iterable[tuple[str, str]] = (),
    hours: Iterable[str] = (),
    percentages: Iterable[tuple[str, Decimal]] = (),
    replies: Iterable[str] = (),
    vehicles: Iterable[str] = (),
    lines: int = 0,
) -> Known:
    """Every number that somebody gave, with what it is.

    `texts` are the owner's messages and the names in the records, `counts` hold a quantity and a
    name, and `percentages` a word such as "tax" and its rate. The quote has so many `lines`. Of
    the app's own `replies` only the hours count, because hours that nobody gave never showed. The
    `vehicles` always show as they are written here.
    """
    facts = {fact for text in texts for fact in _facts(text)}
    facts |= {(_code(code), "code") for code in codes}
    for quantity, name in counts:
        facts |= {
            (Decimal(quantity), word.removesuffix("s")) for word in _WORD.findall(name.casefold())
        }
    facts |= {(Decimal(value), "h") for value in hours}
    facts |= {(value, f"% {word}") for word, value in percentages}
    facts |= {(text, "vehicle") for text in vehicles if text}
    facts |= {fact for text in replies for fact in _facts(text) if fact[1] == "h"}
    return frozenset(facts | ({(Decimal(lines), "lines")} if lines else set()))


def _whole(text: str, start: int, end: int) -> tuple[int, int]:
    """The span, with the bold marks around it if one is inside: "**14** hours"."""
    mark = re.search(r"[*_`]+", text[start:end])
    if mark and text[:start].endswith(mark[0]):
        return start - len(mark[0]), end
    if mark and text.startswith(mark[0], end):
        return start, end + len(mark[0])
    return start, end


def checked(
    text: str, known: Known, *, price: str, hours: str = NO_HOURS, mark: str = NOT_CHECKED
) -> tuple[str, int]:
    """A reply as the owner may see it, with `price` where an amount was, and how many went."""
    text = re.sub(rf"\s?{re.escape(NOT_CHECKED)}", "", text, flags=re.I)
    plain, names = _blank_names(_plain(text), known)
    ends = [*(match.start() for match in _SENTENCE.finditer(plain)), len(plain)]
    sentences = _SENTENCE.split(plain)
    priced = [bool(_PRICED.search(sentence)) for sentence in sentences]
    doubtful = {bisect_right(ends, name.start()) for name in names}
    edits: list[tuple[int, int, str]] = []
    working = [bool(_WORKING.search(sentence)) for sentence in sentences]
    spent: set[int] = set()
    for time in _SPENT.finditer(plain):
        at = bisect_right(ends, time.start())
        waits = _WAIT.search(plain[max(0, time.start() - 40) : time.start()])
        given = (_code(time[0]), "spent") in known
        if working[at] and not waits and not given:
            spent.update(range(*time.span()))
            edits.append((*_whole(text, *time.span()), hours))
    for number in _NUMBER.finditer(plain):
        at = bisect_right(ends, number.start())
        if number.start() in spent:
            continue
        kind, called, end = _meaning(plain, number, priced=priced[at], source=False)
        given = all(any((value, name) in known for name in called) for value in _values(number))
        if kind == "plain" or given:
            continue
        if kind in ("price", "hours"):
            edits.append((*_whole(text, number.start(), end), hours if kind == "hours" else price))
        elif kind == "spec" or not sentences[at].endswith("?"):
            doubtful.add(at)
    removed = len(edits)
    for at in doubtful if mark else ():
        stop = len(text[: ends[at]].rstrip().rstrip(".!?:"))
        edits.append((stop, stop, f" {mark}"))
    for start, end, instead in sorted(edits, reverse=True):
        text = text[:start] + instead + text[end:]
    for note in filter(None, (price, hours)):  # "680 + 40 = 720" leaves one note
        again = rf"(?:[ \t,/+=\u2013-]*(?:\b(?:to|or|and)\b[ ]*)?{re.escape(note)})+"
        text = re.sub(re.escape(note) + again, note, text).replace(f"({note})", note)
    return text, removed


def without_prices(text: str, known: Known) -> tuple[str, int]:
    """A title, tags or suggested replies without amounts and addresses, and how many amounts went.

    Open WebUI asks for these as JSON, so only the texts inside it change. Suggested replies come
    from a fixed list by now. If one still held an amount, it goes as a whole.
    """
    removed = 0

    def cut(value: Any, *, whole: bool = False) -> Any:
        nonlocal removed
        if isinstance(value, dict):
            return {key: cut(item, whole=key == "follow_ups") for key, item in value.items()}
        if isinstance(value, list):
            return [kept for item in value if (kept := cut(item, whole=whole)) != ""]
        clean = without_addresses(str(value), instead="")
        text, count = checked(clean, known, price="", hours="", mark="")
        removed += count
        if clean == value and not count:
            return value
        return "" if whole else _tidy(without_addresses(text, instead=""))

    whole = re.fullmatch(r"\s*(?:```\w*\s*)?(\{.*\})\s*(?:```)?\s*", text, re.S)
    try:
        shown = cut(json.loads(whole[1]) if whole else text)
    except ValueError:
        # JSON with something around it. An address could be written in its escapes.
        shown = cut(_ESCAPE.sub(_letter, text) if "{" in text else text)
    return shown if isinstance(shown, str) else json.dumps(shown, ensure_ascii=False), removed


def _letter(escape: re.Match[str]) -> str:
    letter = chr(int(escape[1], 16)) if escape[1] else "/"
    return escape[0] if letter in '"\\' or not letter.isprintable() else letter


def _tidy(text: str) -> str:
    """Close the gap that an amount left: "Brakes for (588)" becomes "Brakes"."""
    text = re.sub(r"[ \t]{2,}", " ", text.replace("()", ""))
    dangling = r" (?:for|at|under|over|about|around|of|to|is|from)"
    text = re.sub(rf"(?im)(?:{dangling})? ?(?=[.,;:!?]|$)", "", text)
    return text.strip(" \n,;:\u2013-")
