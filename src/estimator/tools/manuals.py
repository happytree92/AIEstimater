"""The shop's own manuals in the chat: show a page's words, and give a number its source (ADR-0054).

The AI hears only which manuals have something. What they say is shown to the owner by the app and
taken out of the chat before the next request.
"""

import re
from collections.abc import Iterable, Sequence
from typing import NamedTuple

from estimator.tools.prose import NOT_CHECKED
from estimator.tools.shop_words import SMALL_WORDS
from estimator.workspace.vehicle import Car

MOST = 3  # pages shown below one reply
_TITLE = "From your own manuals"
_LAST = "End of what your manuals say."
START, END = f"**{_TITLE}**", f"_{_LAST}_"
SHOWN = "[Pages of the shop's own manuals were shown here.]"


class Manual(NamedTuple):
    key: int
    label: str
    pages: Sequence[str]


class Hit(NamedTuple):
    manual: Manual
    page: int
    excerpt: str


# The same unit in the ways that people write it.
_UNITS = (
    (
        "ft-lb",
        r"(?:ft|foot|feet)[ .\u00b7*/-]*(?:lbs?|pounds?)|(?:lbs?|pounds?)[ .\u00b7*/-]*"
        r"(?:ft|feet|foot)",
    ),
    ("in-lb", r"in(?:ch)?[ .\u00b7*/-]*(?:lbs?|pounds?)|(?:lbs?|pounds?)[ .\u00b7*/-]*in(?:ch)?"),
    ("nm", r"n[ .\u00b7*-]?m"),
    ("qt", r"qts?|quarts?"),
    ("l", r"l|liters?|litres?"),
    ("pt", r"pts?|pints?"),
    ("oz", r"oz|ounces?"),
    ("psi", r"psi"),
    ("mm", r"mm"),
    ("in", r"in(?:ch(?:es)?)?|\""),
    ("deg", r"degrees?|\u00b0"),
    ("rpm", r"rpm"),
)
_SPEC = re.compile(
    r"(?<![\w.])(?P<value>\d{1,5}(?:\.\d{1,4})?|\.\d{1,4})[ \t-]*(?:"
    + "|".join(f"(?P<u{at}>{pattern})" for at, (_, pattern) in enumerate(_UNITS))
    + r")(?![a-z])",
    re.I,
)
_WORD = re.compile(r"[a-z][a-z0-9]{2,}")
_ASKING_WORDS = (
    "torque spec specs specification specifications capacity size gap much many what manual manuals"
    " book says say page check checked tighten should usually about around quote job need needs"
    " takes uses call look find show"
)
_ASKING = frozenset(_ASKING_WORDS.split())
_STEPS = frozenset(("plus", "additional", "turn", "stage", "step", "first", "second", "final"))
_HALVES = frozenset(("grand", "model", "town", "crown", "monte", "santa", "land", "range", "el"))
_NEAR = 90  # characters between a number and the words that it is about


def _values(text: str) -> list[tuple[str, int]]:
    """Every number with a unit, as "18 ft-lb", and where it stands."""
    found = []
    for one in _SPEC.finditer(text):
        unit = next(name for at, (name, _) in enumerate(_UNITS) if one[f"u{at}"])
        value = one["value"]
        value = (value.rstrip("0").rstrip(".") if "." in value else value) or "0"
        found.append(
            (f"{value.removeprefix('0') if value.startswith('0.') else value} {unit}", one.start())
        )
    return found


def about(text: str, car: Car | None) -> set[str]:
    """The words that say which part is meant, without the vehicle and the small words."""
    of_car = set(_WORD.findall(car.text().casefold())) if car else set()
    words = {word.removesuffix("s") for word in _WORD.findall(text.casefold())}
    small = {word.removesuffix("s") for word in (*SMALL_WORDS, *_ASKING, *of_car)}
    return words - small


def fits(manual: Manual, car: Car | None) -> bool:
    """Whether the title or a page names this model, and no title says other years."""
    if car is None or not car.model:
        return False
    words = car.model.casefold().split()
    half = len(words[0]) == 1 or words[0] in _HALVES  # "3 Series" and "Grand Cherokee"
    model = re.escape(" ".join(words[: 1 + half])).replace(r"\-", "[ -]?")
    named = re.compile(rf"(?<!\w){model}(?!\w)")
    label = manual.label.casefold()
    if not named.search(label) and not any(named.search(page.casefold()) for page in manual.pages):
        return False
    years = re.findall(r"(?<!\d)((?:19|20)\d\d)(?:\s*[-\u2013]\s*((?:19|20)?\d\d))?(?!\d)", label)
    if not years or car.year is None:
        return True
    spans = [(int(a), int(b if len(b) == 4 else a[:2] + b) if b else int(a)) for a, b in years]
    return any(first <= car.year <= last for first, last in spans)


def _excerpt(page: str, at: int) -> str:
    start = max(0, at - 120)
    cut = page[start : start + 320]
    cut = cut if start == 0 else cut.split(" ", 1)[-1]
    return " ".join(cut.split())


def find(asked: str, manuals: Iterable[Manual], car: Car | None) -> list[Hit]:
    """The pages that say the most of these words close together, for this vehicle."""
    words = about(asked, car)
    hits: list[tuple[int, int, Hit]] = []
    for manual in manuals:
        if not words or not fits(manual, car):
            continue
        for number, page in enumerate(manual.pages, 1):
            low = page.casefold()
            places = sorted(
                (one.start(), word)
                for word in words
                for one in re.finditer(rf"(?<![a-z]){re.escape(word)}", low)
            )
            best = max(
                (
                    (len({word for at, word in places if start <= at <= start + 200}), -start)
                    for start, _ in places
                ),
                default=(0, 0),
            )
            if best[0] * 3 >= len(words) * 2:  # two of three words, or both of two
                hits.append((best[0], -number, Hit(manual, number, _excerpt(page, -best[1]))))
    hits.sort(key=lambda one: one[:2], reverse=True)
    return [hit for _, _, hit in hits[:MOST]]


def _literal(text: str) -> str:
    return re.sub(r"(?i)([\\`*_\[\]<>|#~!$&@]|(?<=www)\.|:(?=//))", r"\\\1", text)


def link(hit: Hit, base: str) -> str:
    return f"{base}/workspace/api/references/{hit.manual.key}#page={hit.page}"


def _named(hit: Hit, base: str) -> str:
    return f"[{_literal(hit.manual.label)}, page {hit.page}]({link(hit, base)})"


def block(hits: Sequence[Hit], base: str) -> str:
    rows = [f"- {_named(hit, base)}: {_literal(hit.excerpt)}" for hit in hits]
    note = "Open the page to check it. You need to be signed in to the workspace."
    return "\n".join([START, "", note, "", *rows, "", END])


def sourced(text: str, manuals: Sequence[Manual], car: Car | None, base: str) -> str:
    """The reply with a link in place of "(not checked)", where a manual says the same.

    Each number of the sentence has to stand on one page, beside the words that it is about.
    """
    fitting = [manual for manual in manuals if fits(manual, car)]
    pieces = text.split(NOT_CHECKED)
    for at, piece in enumerate(pieces[:-1]):
        sentence = re.split(r"(?<=[.!?:])\s+(?=[A-Z*-])|\n", piece)[-1]
        if hit := _source(sentence, fitting, car):
            pieces[at] = f"{piece}({_named(hit, base)})"
        else:
            pieces[at] = piece + NOT_CHECKED
    return "".join(pieces)


def _source(sentence: str, manuals: Iterable[Manual], car: Car | None) -> Hit | None:
    for size in car.sizes() if car else ():  # "5.0L" is the engine, and no amount of oil
        sentence = re.sub(
            rf"(?<![\d.]){re.escape(size)} ?l(?:iters?)?\b", " ", sentence, flags=re.I
        )
    values = {value for value, _ in _values(sentence)}
    words = about(_SPEC.sub(" ", sentence), car)
    of_car = set(re.findall(r"\d+(?:\.\d+)?", car.text())) if car else set()
    others = set(re.findall(r"(?<![\w.])\d+(?:\.\d+)?", _SPEC.sub(" ", sentence))) - of_car
    if not values or not words or others:
        return None  # a number without a unit can't be told apart on a page
    for manual in manuals:
        for number, page in enumerate(manual.pages, 1):
            low = page.casefold()
            spots = [
                spot
                for value, spot in _values(low)
                if value in values and _is_about(low, spot, words)
            ]
            there = {value for value, spot in _values(low) if spot in spots}
            if there == values:
                return Hit(manual, number, "")
    return None


def _is_about(page: str, spot: int, words: set[str]) -> bool:
    """Whether the words stand before the number, with no other number of a unit between."""
    start = max(0, spot - _NEAR)
    for last in [*(at for _, at in reversed(_values(page[start:spot]))), 0]:
        between = _SPEC.sub(" ", page[start + last : spot])
        if near := about(between, None) - _STEPS:
            return len(words & near) * 2 > len(words)
    return False  # only "18 ft-lb, then 90 degrees" goes on to the words before the 18


_WHOLE = re.compile(
    rf"[*_]{{0,4}}{re.escape(_TITLE)}[*_]*.*?^[ \t>]*[*_]*{re.escape(_LAST)}[*_]*[ \t\r]*$",
    re.S | re.M,
)


def hide(text: str, *, by_user: bool, instead: str = SHOWN) -> str:
    """Take the block out of an earlier message. Without its end, the rest of a reply goes too."""
    text = _WHOLE.sub(instead, text)
    if by_user or _TITLE not in text:
        return text
    return text[: text.index(_TITLE)].rstrip("*_ \n") + "\n\n" + instead


def no_imitations(text: str) -> str:
    kept = [line for line in text.splitlines() if _TITLE not in line and _LAST not in line]
    return "\n".join(kept).strip()
