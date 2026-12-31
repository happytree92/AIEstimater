"""Read a supplier's cart from copied text (ADR-0049). No I/O.

The chat window sends a copied cart as a Markdown table (without the quantities, which stand in
input boxes) or as plain lines. Both give the rows that `cart.check` decides on. The shapes seen are
in `tests/fixtures/pasted_carts.json`. Other words around the
cart are fine, but no amount, no discount and no piece of another cart.
"""

import re
from collections.abc import Iterator

from estimator.ingest.cart import (
    AROUND,
    CATEGORY,
    COLUMNS,
    CUT_SHORT,
    MOST_CHARACTERS,
    MOST_IN_THE_NOTES,
    MOST_ROWS,
    NO_CART,
    NOT_DOLLARS,
    TOO_LONG,
    TOO_MANY,
    UNKNOWN_ROW,
    VEHICLE,
    VEHICLES,
    Cart,
    RawCart,
    RawRow,
    changes_the_sum,
    check,
    has_currency,
    is_advert,
    is_vehicle,
    other_money,
    refuse,
    squeeze,
    unreadable,
)

_HEADINGS = frozenset({"shopping", "cart", "part", "price", "core", "quantity", "total"})
_YEAR = re.compile(r"(?:19|20)\d\d [A-Za-z]", re.ASCII)
_ENGINE = re.compile(r"[^a-z]{1,100}\d\.\dL\b", re.ASCII)
_ORDER = re.compile(r"(?:shopping cart )?(?:part )?price (?:core )?quantity total")
_MENU = "Related Parts"
_CELL = re.compile(r"(?<!\\)\|")
_LINK = re.compile(r"\[([^\[\]()]{1,300})\]\([^\[\]()\s]{1,2000}\)")
_ESCAPED = re.compile(r"\\([!-/:-@\[-`{-~])")
_REMOVE = re.compile(r"(?:Remove){1,4}")
_NUMBER = re.compile(r"[\d.,]+", re.ASCII)
_RULE = re.compile(r":?-{3,}:?")


def read_text(text: str) -> Cart:
    """The cart in copied text, or CartError."""
    if len(text) > MOST_CHARACTERS:
        refuse(TOO_LONG)
    lines = (line for line in map(squeeze, text.splitlines()) if line)
    above: list[str] = []
    for line in lines:
        words = _headings(line)
        if {"price", "total"} <= set(words):
            break
        above.append(line)
    else:
        refuse(CUT_SHORT if any(map(_is_subtotal, above)) else NO_CART)
    if any(map(other_money, above)):
        refuse(NOT_DOLLARS)
    if not _ORDER.fullmatch(" ".join(words)):
        refuse(COLUMNS)
    if above and above[-1] == "Shopping Cart":
        above.pop()
    raw = RawCart()
    if line.startswith("|"):
        _table(raw, line, lines)
    else:
        _lines(raw, lines, core="core" in words)
    below = list(lines)
    if any(map(other_money, below)):
        refuse(NOT_DOLLARS)
    if any(map(_belongs_to_a_cart, (*above, *below))):
        refuse(AROUND)
    return check(raw)


def _headings(line: str) -> list[str]:
    """The words of a line that holds only headings of the cart, else nothing."""
    words = re.sub(r"<br>|\|", " ", line[:300]).lower().split()
    if other_money(" ".join(words)) and {"price", "total"} <= set(words):
        refuse(NOT_DOLLARS)
    return words if set(words) <= _HEADINGS else []


def _belongs_to_a_cart(line: str) -> bool:
    """Whether a line outside the part that was read is a piece of a cart, or changes its sum."""
    cells = [_words(cell) for cell in _cells(line) if cell] if line.startswith("|") else [line]
    return changes_the_sum(line) or any(
        CATEGORY.fullmatch(cell)
        or _is_a_heading(cell)
        or cell in (_MENU, "Shopping Cart")
        or re.search(r"\bInfo(?:<br>|$)|RemoveRemove$", cell)
        or len(_headings(cell)) > 1
        for cell in cells
    )


def _is_a_heading(line: str) -> bool:
    """Whether a vehicle stands here as the site writes it. The owner types "2015 GMC Sierra".

    The site writes capitals, or an engine right after them.
    """
    return is_vehicle(line) and (line == line.upper() or bool(_ENGINE.match(line)))


def _is_subtotal(line: str) -> bool:
    return line.strip("| ").startswith("Subtotal")


def _subtotal(line: str) -> str | None:
    """The amount beside "Subtotal", None if the line is another one."""
    if not _is_subtotal(line):
        return None
    return line[:200].replace("|", " ").strip().removeprefix("Subtotal").lstrip(":").strip()


def _start(raw: RawCart, category: str) -> RawRow:
    if len(raw.rows) >= MOST_ROWS:
        refuse(TOO_MANY)
    raw.rows.append(RawRow(category=category))
    return raw.rows[-1]


def _describe(row: RawRow, pieces: list[str]) -> None:
    """Put the lines that stand above the amounts into the row.

    The names come first and end with the page's "Info" button. Brand and part number aren't told
    apart: the copy has no border between them, and the letter of the shipping place can stand
    right before the brand.
    """
    pieces = [piece for piece in pieces if piece and not is_advert(piece.strip("*"))]
    # Bold words are a message of the site, and only its adverts are known.
    row.known = not any("**" in piece for piece in pieces)
    ends = [at for at, piece in enumerate(pieces) if piece.split()[-1] == "Info"]
    last = ends[0] if ends else 0
    if any(map(_YEAR.match, pieces[: last or len(pieces) - 1][: last or 1])):
        refuse(VEHICLES)  # a vehicle between the category and the part's own name
    row.name = " ".join(pieces[: last + 1]).removesuffix("Info").strip()
    notes = pieces[last + 1 :]
    if len(notes) > 1 and all(note.startswith("or ") for note in notes[1:]):
        notes = [notes[0].removeprefix("Fits "), *(note.removeprefix("or ") for note in notes[1:])]
    row.notes = notes


# --- a Markdown table ---


def _cells(line: str) -> list[str]:
    if len(line) > 4 * MOST_IN_THE_NOTES:
        refuse(UNKNOWN_ROW)
    return [cell.strip() for cell in _CELL.split(line.strip().removeprefix("|"))]


def _words(cell: str) -> str:
    return squeeze(_ESCAPED.sub(r"\1", _LINK.sub(r"\1", cell)))


def _table(raw: RawCart, headings: str, lines: Iterator[str]) -> None:
    heads = [cell.lower() for cell in _cells(headings)]
    if any(heads.count(name) != 1 for name in ("price", "quantity", "total")):
        refuse(COLUMNS)
    column = {
        name: heads.index(name) for name in ("price", "core", "quantity", "total") if name in heads
    }
    category = ""
    for line in lines:
        subtotal = _subtotal(line)
        if subtotal is not None:
            raw.subtotal = subtotal
            break
        cells = _cells(line)
        full = [cell for cell in cells if cell]
        if all(_RULE.fullmatch(cell) for cell in full):
            continue
        if len(full) == 1:
            only = _words(full[0]).split(_MENU)[0].strip()
            if CATEGORY.fullmatch(only) and not category:
                category = only
            elif VEHICLE.fullmatch(only) and not category:
                raw.vehicles.append(only)
            else:
                refuse(UNKNOWN_ROW)
            continue
        row = _start(raw, category)
        category = ""
        cells += [""] * (len(heads) - len(cells))
        _describe(row, [_words(piece) for piece in cells[0].split("<br>")])
        row.price, row.total = cells[column["price"]], cells[column["total"]]
        row.core = cells[column["core"]] if "core" in column else None
        row.quantity = cells[column["quantity"]] or None
        row.known &= not any(
            cell and not _REMOVE.fullmatch(cell)
            for at, cell in enumerate(cells)
            if at and at not in column.values()
        )
    if category:
        refuse(CUT_SHORT if not raw.subtotal else UNKNOWN_ROW)


# --- plain lines ---


def _split(line: str) -> tuple[str, list[str]]:
    """The words of a line, and the amounts and quantity at its end, if it has any."""
    parts = line.split(" ")
    for at, part in enumerate(parts):
        if has_currency(part) and all(map(_is_cell, parts[at:])):
            return " ".join(parts[:at]), parts[at:]
    return line, []


def _is_cell(part: str) -> bool:
    return bool(has_currency(part) or _NUMBER.fullmatch(part) or _REMOVE.fullmatch(part))


def _lines(raw: RawCart, lines: Iterator[str], *, core: bool) -> None:
    category = ""
    above: list[str] = []
    for line in lines:
        subtotal = _subtotal(line)
        if subtotal is not None:
            raw.subtotal = subtotal
            break
        if line == _MENU:
            continue
        if len(line) + sum(map(len, above)) > MOST_IN_THE_NOTES:
            refuse(unreadable(len(raw.rows) + 1))
        words, cells = _split(line)
        if cells:
            row = _start(raw, category)
            _describe(row, [*above, words])
            _amounts(row, cells, lines, core=core)
            category, above = "", []
        elif not category and not above and VEHICLE.fullmatch(line):
            raw.vehicles.append(line)
        elif CATEGORY.fullmatch(line):
            if category or above:
                refuse(unreadable(len(raw.rows) + 1))
            category = line
        else:
            if _ESCAPED.search(line):
                refuse(unreadable(len(raw.rows) + 1))
            above.append(line)
    if category or above:
        refuse(CUT_SHORT if not raw.subtotal else UNKNOWN_ROW)


def _amounts(row: RawRow, cells: list[str], lines: Iterator[str], *, core: bool) -> None:
    """Price, core charge if the cart has that column, quantity or nothing, and total."""
    due = 3 if core else 2
    while sum(map(has_currency, cells)) < due and len(cells) < 6:
        more = next(lines, "").split(" ")
        if not all(map(_is_cell, more)):
            refuse(CUT_SHORT if more == [""] else UNKNOWN_ROW)
        cells = [*cells, *more]
    while cells and _REMOVE.fullmatch(cells[-1]):
        cells = cells[:-1]
    row.price, row.total = cells[0], cells[-1]
    row.core = cells[1] if core else None
    middle = cells[due - 1 : -1]
    row.quantity = middle[0] if middle else None
    row.known &= len(middle) < 2
