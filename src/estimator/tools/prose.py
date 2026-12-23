"""Take prices out of the AI's own sentences, and mark what nobody checked (ADR-0042).

The AI never states a dollar amount. The words beside a number say what it is: hours, a size, a
year, a count. A number that they don't explain could be a price, so it goes.

- Hours and percentages show only if a record, a setting, the quote or the owner gave them.
- Any other number that is explained shows. If nobody gave it, its sentence says so.
"""

import json
import re
import unicodedata
from bisect import bisect_right
from collections.abc import Iterable, Iterator
from decimal import Decimal
from typing import Any, Literal, NamedTuple


def _words(text: str) -> frozenset[str]:
    return frozenset(text.split())


# --- The words that decide -----------------------------------------------------------------
# These explain the number before them, with "/" between two units. A word that is missing here
# hides a number that could have been shown. It never shows an amount, because a number that
# nothing explains goes.
_UNITS = """foot feet ft / inch inches in-lb / mm / cm / cubic / square sq / quart quarts qt qts /
    gallon gallons / ounce ounces oz / liter l / liters / pound pounds lb lbs / psi / n·m nm / lph /
    horse horsepower hp / rpm / mph / mile miles / degree degrees ° / volt volts / amp amps / mix /
    gauge / octane / duration / lsa / week weeks / month months / year years / speed / door / lug /
    cylinder / bolt / spline splines / ton / wd / st nd rd th"""
_UNIT = {word: group.split()[0] for group in _UNITS.split("/") for word in group.split()}
_VEHICLE = _words("liter speed door cylinder bolt lug wd")
_PARTS = _words(
    "bolts studs plugs pads rotors calipers injectors valves springs lifters pistons rods bearings "
    "seals gaskets hoses clamps tires kits coats"
)
_THINGS = _words("things questions options items lines sections steps stops")  # need no check
_ENGINES = _words("stroker engine motor small big")  # "408 stroker", "350 small block"
# And these the number after them: "DOT 4", "RO 4471", "Silverado 1500", "the 5.3", "since 2014".
_LABELS = _words("dot size grade stage ro po silverado sierra ram")
_NAMING = _words("the a an your that this my")
_SINCE = _words("in from since before after until")

# These speak for a price.
_SIGN = "[$€£¥¢]"
_MONEY = "(?:dollars?|bucks?|cents?|usd|cad|euros?)"
_PRICES = _words("price prices cost costs total pay paid charge sell sells sold")
_LEADS = _words(  # "The total is five."
    "is are was it's that's at for to about around say figure run runs cost costs roughly only "
    "just under over another"
)
# These end the name of a thing: "8 spark plugs | and 2 rotors".
_SMALL = _words("a an the and or of for to in on at by is are was with plus per from each it you i")

_ONES = "one two three four five six seven eight nine ten eleven twelve"
_NUMERALS = {word: Decimal(number) for number, word in enumerate(_ONES.split(), 1)}
_BIG = _words(
    "thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty thirty forty fifty sixty "
    "seventy eighty ninety"
)
_SCALE = "(?:hundreds?|thousands?|grand|million)"

NOT_CHECKED = "(not checked)"
NO_HOURS = "(no hours on record)"

# --- Finding the numbers ----------------------------------------------------------------------

_SPOKEN = rf"\b(?:{'|'.join([*_NUMERALS, *_BIG, _SCALE])})\b"
_VAGUE = r"(?:\b(?:half(?:\s+an?)?|(?:a\s+)?(?:couple|few)(?:\s+of)?|an?)\s+)"
_ONE = rf"""(?:
    \d+(?:\.\d+)?:1\b | (?:\d+[ -])?\d+/\d+                        # 10.7:1, 1 1/2
  | (?:\d{{1,3}}(?:[,\u00a0\u202f]\d{{3}})+(?!\d)|\d+)(?:\.\d+)?  # 1,850.00
  | \.\d+ | [¼-¾⅓-⅞]
  | (?:{_VAGUE}(?={_SCALE}))?{_SPOKEN}(?:(?:[\s-]+|(?<=d)\s+and\s+){_SPOKEN})*
    (?:\s+and\s+a\s+half\b)?
  | {_VAGUE}(?=(?:more\s+)?(?:hours?|hrs?)\b)                     # half an hour
)"""
_NUMBER = re.compile(
    rf"""(?P<sign>(?:\bUS|\bCA?)?{_SIGN}\s*|\b(?:USD|CAD)\s*)?
    (?P<all>(?:(?<=between\s){_ONE}\s+and\s+)?
      {_ONE}(?:k?(?:[\u2013+-]|\s+(?:to|or|then)\s+){_SIGN}?{_ONE})*)
    (?P<scale>\s?k\b|\s+{_SCALE}\b)?
    (?:ish\b|s\b|\+)?
    (?P<price>\s*{_SIGN}(?!\s*\d)|[\s-]*{_MONEY}\b)?
    (?P<per>(?:/|\s+per\s+)[a-z]+|\s+(?:each|ea|apiece|an?\s+(?:hour|day|foot|quart))\b)?""",
    re.X | re.I,
)
_EACH_ONE = re.compile(_ONE, re.X | re.I)
_HOURS = re.compile(
    rf"[\s-]*(?:(?!(?:{'|'.join(_SMALL)})\b)[a-z]+[\s-]+){{0,2}}"
    r"(?P<unit>hours?|hrs?|h|days?|minutes?|mins?)\b(?P<half>\s+and\s+a\s+half\b)?",
    re.I,
)
_PERCENT = re.compile(r"\s*(?:%|percent\b)(?P<sure>\s+sure\b)?", re.I)
_BESIDE = re.compile(r"([a-z]+)\s*[:(x\u00d7]\s*\Z", re.I)  # "Spark plugs: 8", "Spark plugs x 8"
_WORD = re.compile(r"[^\W_]+(?:['·-][^\W_]+)*|\S")
# F-150, LS3 and V8 are names. QVX-30110, 5W-30, 225/45R17 and 4L60E are looked up.
_NAME = re.compile(r"[A-Z]{1,3}\d{1,3}[A-Z]{0,2}|[A-Z]-\d{2,4}|\d[xX]\d")
_CODE = re.compile(
    r"""(?<![\w.]) (?!(?:USD|CAD|US|KIT|TAX|TOTAL|LABOR)-?\d)
    (?: \d{3}/\d\dZ?R\d\d | \dx\d | \d[A-Z]\d\d[A-Z] | \d{1,2}W-?\d\d | \d{5,}-[A-Z\d-]+
      | [A-Z]{1,9}(?:-[A-Z]{1,9}){0,2}-?\d[A-Z\d]*(?:-[A-Z\d]+)* )
    (?=s?\b)(?![.,]\d)""",
    re.X | re.I,
)
# "line 3", "lines 1, 2 and 4", "#12"
_PLACE = re.compile(
    r"(?:(?:\b(?:line|option|step|cylinder)\s+|(?<!&)#)\d{1,2}"
    r"|\b(?:lines|options|steps|cylinders)\s+\d{1,2}(?:(?:,|-|,?\s+(?:and|or|to))\s*\d{1,2})*)"
    rf"\b(?![.,]\d|\s*%|\s+(?:{_MONEY}|each|hours?|hrs?)\b)",
    re.I,
)
_ITEM = re.compile(r"(?m)^[ \t#>-]*(\d{1,2})[.)](?=\s)")
_SENTENCE = re.compile(r"\n|(?<=[.!?])[\"')\]]*\s+(?![a-z\s])")

# What is known of a number: (9, "quart"), (2015, "year"), (4, "after dot"), ("f150", "code").
type Fact = tuple[Decimal | str, str]
type Known = frozenset[Fact]
# "price" and "hours" show only if known. "spec" is marked if not known, and so is "vehicle",
# except in a question. "plain" needs no check.
type Kind = Literal["price", "hours", "spec", "vehicle", "plain"]


class Meaning(NamedTuple):
    kind: Kind
    names: set[str]  # it is known if a source calls the same number by one of these
    end: int


def _plain(text: str) -> str:
    """The text with ordinary digits and no markup, every character still in its place."""

    def ordinary(character: str) -> str:
        if character.isdecimal():
            return str(int(character))
        if character in "*_`\\~\u2019":
            return "'" if character == "\u2019" else " "
        same = unicodedata.normalize("NFKC", character)
        return same if len(same) == 1 and not character.isspace() else character

    text = re.sub(r"</?[a-zA-Z][^<>\d\n]*>", lambda tag: " " * len(tag[0]), text)
    return "".join(map(ordinary, text))


def _code(text: str) -> str:
    return text.casefold().replace("-", "")


def _stem(word: str) -> str:
    return word[:-1] if len(word) > 3 and word.endswith("s") else word


def _value(text: str) -> Decimal | str:
    """The same for "2.5" and "two and a half". What it can't work out stays as written."""
    text = re.sub(r"[,\s]", "", text.casefold())
    whole = text.removesuffix("andahalf")
    more = Decimal(0) if whole == text else Decimal("0.5")
    if spelled := (_NUMERALS | {"an": Decimal(1), "halfan": Decimal("0.5")}).get(whole):
        return spelled + more
    return Decimal(whole) + more if re.fullmatch(r"\d*\.?\d+", whole) else text


def _values(number: re.Match[str]) -> list[Decimal | str]:
    """Each number in "12-14" or "1.2 to 1.5k"."""
    values = [_value(one[0]) for one in _EACH_ONE.finditer(number["all"])] or [number["all"]]
    if (number["scale"] or "").strip().casefold() == "k":
        return [value * 1000 if isinstance(value, Decimal) else value for value in values]
    return values


# --- What a number is ---------------------------------------------------------------------------


def _around(text: str, start: int, end: int) -> tuple[str, list[str], list[str]]:
    """The word before a number, what comes after it, and only the name in that."""
    before = _WORD.findall(text[max(0, start - 30) : start].casefold()) or [""]
    after = _WORD.findall(text[end : end + 60].casefold().removeprefix("-")) or [""]
    stop = (at for at, word in enumerate(after) if word in _SMALL or not word[:1].isalnum())
    return before[-1], after, after[: min(next(stop, 4), 4)]


def _meaning(text: str, number: re.Match[str], sentence: str, *, source: bool) -> Meaning:
    """The first rule that explains the number. A `source` is what the owner or a record says."""
    start, end = number.span()
    written = [one[0].casefold() for one in _EACH_ONE.finditer(number["all"])] or [number["all"]]
    before, after, words = _around(text, start, end)

    def looks(pattern: str) -> bool:
        return not number["scale"] and all(re.fullmatch(pattern, one) for one in written)

    # An amount: $40, 40 dollars, 40 each, 40/hr. But "They take one each."
    each = written == ["one"] and (number["per"] or "").strip() == "each"
    if number["sign"] or number["price"] or (number["per"] and not each):
        return Meaning("price", set(), end)

    # What the next word says: 10 hours, 6% tax, 22 ft-lb.
    if hours := _HOURS.match(text, end):
        unit = hours["unit"][0].casefold()
        return Meaning("hours", set() if hours["half"] else {unit}, hours.end())
    if percent := _PERCENT.match(text, end):
        near = re.findall(r"[a-z]+", text[max(0, start - 30) : end + 30].casefold())
        kind: Kind = "plain" if percent["sure"] else "price"
        return Meaning(kind, {"percent", *(f"% {word}" for word in near)}, percent.end())
    first = after[0]
    if first == '"' and len(re.findall(r'(?<!\d)"', text[:start])) % 2 == 0:
        first = "inch"  # 3" pipe, and not "it is 680"
    if unit := _UNIT.get(first) or _UNIT.get(first.split("-")[0], ""):
        kind = "plain" if unit == "st" else "vehicle" if unit in _VEHICLE else "spec"
        return Meaning(kind, {unit, "engine"} if unit == "liter" else {unit}, end)

    # What the word before it says, or how it is written.
    if before in _LABELS:
        return Meaning("vehicle", {f"after {before}"}, end)
    if looks(r".*:1|\d*\.\d{3,}|\d{7,}") or len(written) > 3:  # .040, 1-8-7-2-6-5-4-3
        return Meaning("spec", {"as written"}, end)
    named, since = source or before in _NAMING, before in _SINCE
    if looks(r"(?:19|20)\d\d"):
        names = {_stem(word) for word in words} | ({"year"} if named or since else set())
        clear = since or (named and words and f"{words[0]}s" not in _PARTS)
        priced = _PRICES & set(re.findall(r"[a-z]+", sentence.casefold()))
        return Meaning("vehicle" if clear and not priced else "price", names, end)
    if looks(r"\d\.\d") and (named or (words and before not in _LEADS)):
        return Meaning("vehicle", {"engine"}, end)
    if looks(r"\d{3}") and (_ENGINES & set(words[:1]) if source else named):
        return Meaning("price", {"engine"}, end)  # "408 stroker", and then "the 408"

    # What it counts. Nobody counts to 40 on a car, so "the 89 pads" is a price.
    spoken = all(word in _NUMERALS for word in written)
    if spoken or looks(r"[1-3]?\d"):
        thing = next((word for word in words if word.endswith("s")), "")
        names = {_stem(word) for word in words[: words.index(thing) + 1]} if thing else set()
        beside = _BESIDE.search(text, max(0, start - 30), start)
        if beside and not source:  # "Seal: 31" from the owner is a price
            names.add(_stem(beside[1].casefold()))
        if thing in _PARTS or after[:2] == ["of", "them"]:
            return Meaning("spec", names, end)
        one = written == ["one"] or (written == ["1"] and words)
        counted = spoken and (words or not (before in _LEADS or first in ("a", "an")))
        if thing in _THINGS or one or before == "all" or counted:
            return Meaning("plain", names, end)  # "two to go", and not "the total is two"
        return Meaning("price", names, end)
    far = not source and re.fullmatch(r"\d{2,3}(?:k|,\d{3})|\d{5,}", number[0], re.I)
    return Meaning("price", {"mile", "part"} if far else set(), end)  # "with 180k on it"


def _blank_names(text: str, known: Known | None = None) -> tuple[str, list[re.Match[str]]]:
    """The text with N for each name, part number, line and list number, and the first two.

    Without `known` it is a source, where a name may be in lower case.
    """
    found: list[re.Match[str]] = []
    listed = {0}

    def name(match: re.Match[str]) -> str:
        new = known is None or match[0].isupper() or _NAME.fullmatch(match[0])
        if not new and (_code(match[0]), "code") not in (known or ()):
            return match[0]
        found.append(match)
        return "N" * len(match[0])

    def item(match: re.Match[str]) -> str:
        number = int(match[1])
        if not listed & {number - 1, number - 2}:  # "75. That is the price."
            return match[0]
        listed.add(number)
        return match[0].replace(match[1], "N" * len(match[1]))

    text = _PLACE.sub(lambda place: "N" * len(place[0]), _ITEM.sub(item, text))
    return _CODE.sub(name, text), found


# --- Sources ------------------------------------------------------------------------------------


def _facts(text: str) -> Iterator[Fact]:
    """What the owner or a record says each number is. A price gives nothing."""
    text, codes = _blank_names(_plain(text))
    yield from ((_code(code[0]), "code") for code in codes)
    for number in _NUMBER.finditer(text):
        names = _meaning(text, number, "", source=True).names
        yield from ((value, name) for value in _values(number) for name in names)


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
    for code in codes:
        facts.add((_code(code), "code"))
        facts.add((_value(code), "part"))
    facts |= {
        (Decimal(quantity), _stem(word))
        for quantity, name in counts
        for word in _WORD.findall(name.casefold())
    }
    facts |= {(Decimal(value), "h") for value in hours}
    facts |= {(value, f"% {word}") for word, value in percentages}
    facts |= {fact for text in replies for fact in _facts(text) if fact[1] == "h"}
    return frozenset(facts)


# --- What the owner sees --------------------------------------------------------------------------


def _whole(text: str, start: int, end: int) -> tuple[int, int]:
    """The span, with the bold marks around it if one is inside: "**14** hours"."""
    if mark := re.search(r"[*_`]+", text[start:end]):
        if text[:start].endswith(mark[0]):
            start -= len(mark[0])
        elif text.startswith(mark[0], end):
            end += len(mark[0])
    return start, end


def _edit(text: str, known: Known, *, price: str, hours: str, mark: str) -> tuple[str, int]:
    """The text with `price` and `hours` in place of what may not show, and how many went."""
    text = re.sub(rf"\s?{re.escape(NOT_CHECKED)}", "", text, flags=re.I)
    plain, names = _blank_names(_plain(text), known)
    ends = [*(match.start() for match in _SENTENCE.finditer(plain)), len(plain)]
    doubtful = {
        bisect_right(ends, name.start())
        for name in names
        if (_code(name[0]), "code") not in known and not _NAME.fullmatch(name[0])
    }
    edits: list[tuple[int, int, str]] = []
    for number in _NUMBER.finditer(plain):
        at = bisect_right(ends, number.start())
        sentence = plain[ends[at - 1] if at else 0 : ends[at]].rstrip()
        kind, called, end = _meaning(plain, number, sentence, source=False)
        given = all(any((value, name) in known for name in called) for value in _values(number))
        if kind == "plain" or given:
            continue
        if kind in ("price", "hours"):
            edits.append((*_whole(text, number.start(), end), hours if kind == "hours" else price))
        elif kind == "spec" or not sentence.endswith("?"):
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


def checked(text: str, known: Known, *, price: str) -> tuple[str, int]:
    """A reply as the owner may see it, with `price` where an amount was, and how many went."""
    return _edit(text, known, price=price, hours=NO_HOURS, mark=NOT_CHECKED)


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
        text, count = _edit(str(value), known, price="", hours="", mark="")
        removed += count
        return _tidy(text) if count else value

    whole = re.fullmatch(r"\s*(?:```\w*\s*)?(\{.*\})\s*(?:```)?\s*", text, re.S)
    try:
        answer = json.loads(whole[1]) if whole else text
    except ValueError:
        answer = text
    shown = cut(answer)
    return shown if isinstance(shown, str) else json.dumps(shown, ensure_ascii=False), removed


def _tidy(text: str) -> str:
    """Close the gap that an amount left: "Brakes for (588)" becomes "Brakes"."""
    text = re.sub(r"[ \t]{2,}", " ", text.replace("()", ""))
    dangling = r" (?:for|at|under|over|about|around|of|to|is|from)"
    text = re.sub(rf"(?im)(?:{dangling})? ?(?=[.,;:!?]|$)", "", text)
    return text.strip(" \n,;:\u2013-")
