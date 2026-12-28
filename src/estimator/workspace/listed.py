"""What a saved job list left on a quote, and what of it another vehicle can't have (ADR-0048).

Pure. The chat and the page both correct vehicles.
"""

import re
from collections.abc import Iterable, Sequence

from estimator.workspace.documents import Document, Entry, Listed, bare_code
from estimator.workspace.vehicle import Car, same_known_engine

PARTS_LIST = "Parts list"  # how the source of a price from there starts


def space(found: re.Match[str]) -> str:
    """One space for many, and none before a comma. For `re.sub`."""
    return "" if found.string[found.end() : found.end() + 1] in (*",.;)",) else " "


_GONE = "\0"
_PIECES = re.compile(r"[^\s()\[\],;]+")
_LABEL = r"(?:\bpart\s*(?:no\b\.?|numbers?\b|#)|\bp/n\b|\bpn\b|\bsku\b|\bno\.|#)[\s:.#]*"
_NO_NUMBER = re.compile(
    r"(?:19|20)\d\d-(?:(?:19|20)?\d\d)|\d+-?[a-z]{3,}|\d{1,2}w-?\d{2,3}"
    r"|(?:sae|api|dot|gen|stage|grade|type|size|ls|lt)-?\d+[a-z]*"
)


def _looks_like_number(word: str) -> bool:
    """Whether a word in a name is surely a part number, and no size, grade or year."""
    word = word.casefold().strip("#.:")
    if not re.fullmatch(r"[a-z\d-]+", word) or _NO_NUMBER.fullmatch(word):
        return False
    digits, letters = sum(map(str.isdigit, word)), sum(map(str.isalpha, word))
    if not letters or not digits:
        return digits >= 5
    if "-" in word:
        return (digits + letters >= 5 and digits >= 3) or bool(re.match(r"[a-z]{2,}-\d\d", word))
    return digits >= 4


def without_numbers(name: str, codes: Iterable[str], *, others: bool = True) -> str:
    """The name of a part without these part numbers, and without `others` that are surely one.

    If the others stay, a longer number such as QVX30110-B is one of them, and no QVX30110.
    """
    text = name
    before, after = r"(?<![^\W_])", r"(?![^\W_])"
    if not others:
        before, after = r"(?<![^\s()\[\],;:/#])", r"(?![^\s()\[\],;:/.]|\.\w)"
    for code in codes:
        pieces = re.findall(r"[^\W\d_]+|\d+", code)
        # A code without a digit, such as CAMSHAFT, is a word. A short one can be a count.
        if len("".join(pieces)) > 2 and any(piece.isdigit() for piece in pieces):
            number = r"[\W_]{0,3}".join(map(re.escape, pieces))
            text = re.sub(rf"{before}#?{number}{after}", _GONE, text, flags=re.I)
    if others:
        text = _PIECES.sub(lambda word: _GONE if _looks_like_number(word[0]) else word[0], text)
    if _GONE not in text:
        return name
    text = re.sub(rf"(?:{_LABEL})?{_GONE}", _GONE, text, flags=re.I)
    text = re.sub(rf"[(\[][\s,{_GONE}]*[)\]]|\s-\s*{_GONE}|{_GONE}", " ", text)
    text = re.sub(r"\s+", space, text).strip(" ,;:/#-")
    text = re.sub(r"(?:\s*\b(?:for|with|fits|replaces|and|or|to))+$", "", text, flags=re.I)
    return text.strip(" ,;:/#-") or "Part without a name"


def on_other_car(doc: Document) -> Document:
    """The quote without the part numbers of a list that was made for another vehicle.

    A price that the parts list has for such a number goes with it, and the line asks again. What
    the owner gave stays: their price, and a number that they put there instead.
    """
    car = doc.car or Car()
    codes = [line.listed.code for line in doc.lines if line.listed and line.listed.code]
    lines = tuple(
        _without_its_number(line, line.listed, codes)
        if line.listed and not line.listed.cleared and not same_known_engine(line.listed.car, car)
        else line
        for line in doc.lines
    )
    return doc.model_copy(update={"lines": lines})


def _without_its_number(line: Entry, listed: Listed, codes: Sequence[str]) -> Entry:
    if bare_code(line.code) != bare_code(listed.code):
        return line
    # A number that somebody typed into the name since then is theirs. Those of the list still go.
    changed = bool(listed.description) and line.description != listed.description
    words = _PIECES.findall(listed.description) if changed else []
    codes = [*codes, *(word.strip("#.:") for word in words if _looks_like_number(word))]
    values: dict[str, object] = {
        "code": "",
        "web_number": "",
        "description": without_numbers(line.description, codes, others=not changed),
        "listed": listed.model_copy(update={"code": "", "description": "", "cleared": True}),
    }
    if line.catalogue_id:
        values["catalogue_id"] = ""
        if line.source.startswith(PARTS_LIST):
            values |= dict.fromkeys(("unit_price", "unit_cost", "markup_percent", "said"))
            values |= {"cost_said": None, "source": ""}
        if line.held and line.held.kept and line.held.kept.source.startswith(PARTS_LIST):
            line = line.without_kept()
    return line.model_copy(update=values).tidied()


def cars_left(before: Document, after: Document) -> list[Car]:
    """The vehicles of the lists on this quote that fitted before it was corrected."""
    was, now = before.car or Car(), after.car or Car()
    cars = [line.listed.car for line in after.lines if line.listed]
    left = [car for car in cars if same_known_engine(car, was) and not same_known_engine(car, now)]
    return list({car.text(): car for car in left}.values())
