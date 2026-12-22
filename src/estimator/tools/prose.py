"""Take numbers out of the model's own sentences in a quote chat (ADR-0039).

The quote shows amounts. The model's words must not, in digits or in words. Every number
goes unless the app knows what it is: a part number, a model year, a number inside a name on
the quote or in the records, a quantity on the quote, hours the user or the records gave, or
a specification such as a 5.0L V8 or a 6-speed.
"""

import re
from collections.abc import Iterable
from decimal import Decimal
from itertools import pairwise

from estimator.orchestrator.numbers_guard import PLACEHOLDER, scrub
from estimator.tools.meant import names as item_words
from estimator.tools.render import no_imitations
from estimator.tools.stated import CURRENCY

_NUMBER = r"\d+(?:,\d{3})*(?:\.\d+)?"
# "14 hours", "12-14 hours", "14 labour hours", "12 to 14 hrs"
_HOURS = re.compile(
    rf"(?<![\w.,])(?:{_NUMBER}[*_]*\s*(?:-|\u2013|to|or)\s*[*_]*)?{_NUMBER}"
    r"[*_]*[ \t-]*(?:(?!(?:per|an|a)\b)[a-z]+[ \t-]+){0,2}(?:hours?|hrs?|h)\b",
    re.I,
)
_EACH = re.compile(_NUMBER)
# A comma stays inside a number such as 1,850 and ends any other word.
_TOKEN = re.compile(r"(?:[^\s|*_`()\[\]{}\":,;\u201c\u201d]|(?<=\d),(?=\d))+")
_AMOUNT = re.compile(r"\d[\d.,]*(?:k|ish|each|ea|hours?|hrs?|h|bucks?|usd|cad|%)")
_LISTING = re.compile(r"(?m)^([ \t]*)(\d{1,2}[.)])(?=[ \t])")
_LINE = re.compile(r"\blines? \d{1,2}(?:(?:,| and|, and) \d{1,2})*\b(?![.,]?\d)", re.I)

_SMALL = {
    **{"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8},
    **{"nine": 9, "ten": 10, "eleven": 11, "twelve": 12},
}
_TEENS = {
    **{"thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17},
    **{"eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50},
    **{"sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90},
}
_BIG = {*_TEENS, "hundred", "hundreds", "thousand", "thousands", "million", "grand"}
_WORD = "(?:" + "|".join(sorted({*_SMALL, *_BIG}, key=len, reverse=True)) + ")"
_SPELLED = re.compile(
    rf"\b{_WORD}(?:(?:[ -]| and | to | or )(?:{_WORD}|a half)\b)*"
    r"(?P<unit>[ -]+(?:(?:labou?r|book|shop)[ -])?(?:hours?|hrs?|days?|dollars?|bucks?|cents?"
    r"|percent|per cent|each|apiece"
    r"|an? (?:quart|gallon|litre|liter|foot|bottle|piece|plug|set|pair)))?\b",
    re.I,
)
_VAGUE_HOURS = re.compile(
    r"\bhalf (?:of )?an hour\b|\ban hour and a (?:half|quarter)\b"
    r"|\b(?:a )?(?:couple|few)(?: of)?(?: more)? hours\b|(?P<one>\ban hour\b)",
    re.I,
)
# "The total is five." A small number at the end of a statement about size.
_BARE = re.compile(
    r"\b((?:is|are|at|about|around|roughly|runs?|costs?|nearly|almost|only|just) )("
    + "|".join(_SMALL)
    + r")(?=[.,;!?]|\s*$)",
    re.I | re.M,
)
# Letters first is a name (F-150, V8, LS3), never an amount. Digits first needs a known unit.
_SPEC = re.compile(
    r"(?!(?:cad|usd|us|eur|gbp|rs))[a-z]{1,4}-?\d{1,4}[a-z]{0,3}"
    r"|\d{1,2}(?:\.\d)?-?(?:l|liters?|litres?|speeds?|doors?|cyl|cylinders?|valves?|v|mm|in|inch|ton)"
    r"|\dwd|\dx\d|\d{1,2}w-?\d{2}",
    re.I,
)
_SPEC_NEXT = {
    *("l", "liter", "litre", "engine", "motor", "speed", "door", "cylinder", "cyl", "valve"),
    *("ecoboost", "coyote", "hemi", "turbo", "diesel", "v6", "v8", "v10", "i4", "i6"),
}
_MASK = 0xE000  # private-use characters stand in for text that must survive


def _words(text: str) -> list[str]:
    found = (word.strip(".!?'").casefold() for word in _TOKEN.findall(text))
    return [word for word in found if word]


def _numeric(word: str) -> bool:
    return any(c.isnumeric() for c in word)


def _is_year(word: str) -> bool:
    return re.fullmatch(r"(?:19|20)\d\d", word) is not None


def without_numbers(
    text: str,
    *,
    said: Iterable[str],
    results: Iterable[str],
    hours: Iterable[str],
    names: Iterable[str],
    counts: Iterable[tuple[str, str]],
    instead: str = "(see the quote)",
) -> tuple[str, int]:
    """The model's text with unknown numbers replaced by `instead`, and how many were."""
    said = list(said)
    known = [_words(source) for source in (*said, *results)]
    codes = {
        word
        for words in known
        for word in words
        if re.search(r"[a-z]", word) and not _AMOUNT.fullmatch(word)
    }
    said_years = {word for source in said for word in _words(source) if _is_year(word)}
    years = {pair for words in known for pair in pairwise(words) if _is_year(pair[0])}
    named = {pair for name in names for pair in pairwise(_words(name)) if any(map(_numeric, pair))}
    counted = set(counts)
    given = {Decimal(value) for value in hours} | {
        Decimal(found.replace(",", ""))
        for message in said
        for match in _HOURS.finditer(message)
        for found in _EACH.findall(match[0])
    }
    kept: list[str] = []

    def keep(value: str) -> str:
        kept.append(value)
        return chr(_MASK + len(kept) - 1)

    def hour(match: re.Match[str]) -> str:
        signed = set(CURRENCY) & set(match.string[: match.start()].rstrip()[-1:])
        stated = all(Decimal(n.replace(",", "")) in given for n in _EACH.findall(match[0]))
        return keep(match[0]) if stated and not signed else PLACEHOLDER

    def spelled(match: re.Match[str]) -> str:
        words = re.findall(r"[a-z]+", match[0].casefold())
        unit = match["unit"] or ""
        number = [word for word in words if word in _SMALL or word in _BIG]
        if not unit and not _BIG & set(number):
            return match[0]  # "Two questions", "one more thing"
        if unit.strip().casefold() in ("each", "apiece") and set(number) <= {"one", "two"}:
            return match[0]  # "They take one each"
        range_ = {"to", "or"} & set(words)
        if re.search(r"h(?:ou)?rs?\b", unit, re.I) and (len(number) == 1 or range_):
            half = Decimal("0.5") if "half" in words else Decimal(0)
            if all(Decimal((_SMALL | _TEENS).get(n, 0)) + half in given for n in number):
                return keep(match[0])
        after = _words(match.string[match.end() :][:80])[:1]
        if not unit and after and (words[-1], after[0]) in named:
            return keep(match[0])
        return PLACEHOLDER

    def digits(match: re.Match[str]) -> str:
        raw = match[0]
        if not _numeric(raw):
            return raw
        source = match.string
        core = raw.rstrip(".!?'")
        word = core.strip(".!?'").casefold()
        before = _words(source[max(0, match.start() - 80) : match.start()])[-1:] or [""]
        after = _words(source[match.end() :][:80])[:1] or [""]
        signed = set(CURRENCY) & set(raw + source[: match.start()].rstrip()[-1:])
        coded = re.search(r"[a-z]", word) and word in codes
        in_name = (before[0], word) in named or (word, after[0]) in named
        count = any((word, stem) in counted for stem in item_words(after[0]))
        spec = _SPEC.fullmatch(word) or (
            re.fullmatch(r"\d{1,2}(?:\.\d)?", word) and after[0].split("-")[0] in _SPEC_NEXT
        )
        spec = spec or (before[0] == "dot" and re.fullmatch(r"[345](?:\.1)?", word))
        if not signed and (coded or (word, after[0]) in years or in_name or count or spec):
            return keep(raw)
        if not signed and word in said_years:
            return raw  # kept, unless its paragraph is about money
        return PLACEHOLDER + raw[len(core) :]

    text = no_imitations(text)
    already = text.count(PLACEHOLDER)
    text = _LISTING.sub(lambda m: m[1] + keep(m[2]), text)
    text = _LINE.sub(lambda m: keep(m[0]), text)
    text = _VAGUE_HOURS.sub(
        lambda m: m[0] if m["one"] and Decimal(1) in given else PLACEHOLDER, _HOURS.sub(hour, text)
    )
    # The placeholder itself holds no number, so later steps leave it alone.
    text = _BARE.sub(lambda m: m[1] + PLACEHOLDER, _SPELLED.sub(spelled, text))
    text = _TOKEN.sub(digits, text)
    text, _ = scrub(text)
    removed = text.count(PLACEHOLDER) - already
    text = re.sub(rf"[{re.escape(CURRENCY)}][ \t]*(?={re.escape(PLACEHOLDER)})", "", text)
    for index, value in enumerate(kept):
        text = text.replace(chr(_MASK + index), value)
    return text.replace(PLACEHOLDER, instead).strip(), removed
