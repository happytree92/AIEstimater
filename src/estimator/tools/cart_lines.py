"""Put a cart that the reader understood on a quote (ADR-0049). No I/O.

Code adds every row, and the AI has no part in it. What this says names lines by their number only,
because the AI reads earlier replies, and names in a cart come from outside.
"""

import re
from collections.abc import Sequence
from datetime import date
from decimal import Decimal

from estimator.ingest.cart import Cart, CartError, CartLine
from estimator.tools.items import names, opposite, same_item
from estimator.tools.render import PLUS_MARKUP
from estimator.workspace.documents import Document, Entry, Suggested, bare_code, is_owners
from estimator.workspace.vehicle import Car, compare

FROM_THE_CART = "From the pasted cart"
SHIPPING = "Shipping"
MOST_LINES = 200
_CORE = "Core charge, "
_SIDES = {
    "front",
    "rear",
    "left",
    "right",
    "upper",
    "lower",
    "inner",
    "outer",
    "driver",
    "passenger",
}
_NOTHING = " Nothing was added."
_TWO_WORDS = ("alfa romeo", "aston martin", "land rover", "general motors")
_VEHICLE = re.compile(r"((?:19|20)\d\d) (.+?)(?: (\d\.\d+L\b.*|\d{2,4}cc\b.*|electric\b.*))?", re.I)


# --- The vehicle -----------------------------------------------------------------------


def _name(words: str) -> str:
    """CHEVROLET CAMARO as people write it. Short words, such as BMW or GT, stay."""
    return " ".join(w.capitalize() if len(w) > 3 and w.isalpha() else w for w in words.split())


def vehicle_of(cart: Cart) -> Car | None:
    """The cart's vehicle as fields, or None if it has no year, make and model."""
    found = _VEHICLE.fullmatch(" ".join(cart.vehicle.split()))
    if found is None:
        return None
    words = found[2].split()
    count = 2 if " ".join(words[:2]).casefold() in _TWO_WORDS else 1
    make, model, engine = " ".join(words[:count]), " ".join(words[count:]), found[3] or ""
    if not model or max(map(len, (make, model, engine))) > 50:
        return None
    return Car(year=int(found[1]), make=_name(make), model=_name(model), engine=engine)


def _first_word(car: Car) -> Car:
    return car.model_copy(update={"model": next(iter(car.model.split()), ""), "engine": ""})


def _classes(car: Car) -> set[str]:
    """The numbers behind the first word of a model: a Silverado 1500 is no 2500."""
    return {n for word in car.model.split()[1:] for n in re.findall(r"(?<![\d.])\d{4}\b", word)}


def check_vehicle(ours: Car | None, theirs: Car | None, shown: str) -> str:
    """What to check about the vehicle. A cart for another one is refused."""
    if ours is None or theirs is None:
        return "I can't compare the cart's vehicle with the quote's. Check that they are the same."
    match = compare(ours, theirs)
    if match == "other":
        # The owner says "Silverado", and the supplier "SILVERADO 1500".
        one, other = _classes(ours), _classes(theirs)
        clash = bool(one and other and one.isdisjoint(other))
        if clash or compare(_first_word(ours), _first_word(theirs)) in ("other", "other_year"):
            raise _other_vehicle(theirs, shown)
    if match == "other_year" or (ours.year and theirs.year and ours.year != theirs.year):
        raise _other_vehicle(theirs, shown)
    if match == "same" and ours.sizes():
        return ""
    return f"The cart is for a {theirs.text()}, and the quote says {shown}. Check that they match."


def _other_vehicle(theirs: Car, shown: str) -> CartError:
    return CartError(
        f"The cart is for a {theirs.text()}, and this quote is for a {shown}.{_NOTHING} "
        "Correct the vehicle on the quote, or start a new chat for the other one."
    )


# --- The lines -------------------------------------------------------------------------


def _part(row: CartLine) -> str:
    """The part itself: "Brake Pad" for "Brake & Wheel Hub : Brake Pad"."""
    return row.category.split(" : ")[-1].strip()


def _described(row: CartLine) -> str:
    more = " ".join(filter(None, (row.brand, row.name)))
    return ", ".join(filter(None, (_part(row), more)))[:480]


def _codes(text: str) -> set[str]:
    """The words of a copied name that can be its part number. There it isn't told apart."""
    bare = {bare_code(word) for word in text.split()}
    return {code for code in bare if len(code) > 3 and any(map(str.isdigit, code))}


def _has_short_code(line: Entry, row: CartLine) -> bool:
    """BP1 alone may be anything. With the same part and cost it is the same row."""
    words = {bare_code(word) for word in line.description.split()}
    same = line.unit_cost == row.price and line.description.startswith(_part(row))
    return same and bare_code(row.number) in words


def _is_known(line: Entry, row: CartLine) -> bool:
    """Whether the line already has this very part, also from a link before and a copy now."""
    code, ours = bare_code(row.number), bare_code(line.code)
    if code:
        return code == ours or (
            not ours
            and line.source.startswith(FROM_THE_CART)
            and (code in _codes(line.description) or _has_short_code(line, row))
        )
    if line.description == _described(row):
        return True
    return len(ours) > 3 and ours in _codes(row.name)


def _may_take(line: Entry, row: CartLine) -> bool:
    """Whether a line that asks for a part, such as "Front brake pads", can be this row."""
    if line.source.startswith(FROM_THE_CART):
        return False
    asked, part = names(line.description), names(_part(row)) - _SIDES
    # "Pads" can be the brake pads. An air filter is no cabin air filter.
    if len(asked - _SIDES) > 1 and not part <= asked:
        return False
    whole = names(" ".join((_part(row), row.name, *row.notes)))
    return same_item(line.description, _part(row)) and not opposite(asked, whole)


def _is_open(line: Entry) -> bool:
    return line.kind in ("part", "material") and line.held is None


def _pairs(lines: Sequence[Entry], rows: Sequence[CartLine]) -> dict[int, int]:
    """The line for each row, by their places. A row that could be two lines gets its own."""
    pairs: dict[int, int] = {}
    for at, row in enumerate(rows):
        known = (
            place
            for place, line in enumerate(lines)
            if _is_open(line) and place not in pairs.values() and _is_known(line, row)
        )
        if (place := next(known, None)) is not None:
            pairs[at] = place
    could = {
        at: [
            place
            for place, line in enumerate(lines)
            if _is_open(line) and place not in pairs.values() and _may_take(line, row)
        ]
        for at, row in enumerate(rows)
        if at not in pairs
    }
    for at, places in could.items():
        if len(places) == 1 and sum(places[0] in other for other in could.values()) == 1:
            pairs[at] = places[0]
    return pairs


def _filled(line: Entry, row: CartLine, markup: Decimal | None, source: str) -> Entry:
    """The line with the part, cost and quantity of the cart. The owner's own price stays."""
    known = _is_known(line, row)
    own_price = line.unit_price is not None and is_owners(line.source)
    own_markup = line.markup_percent is not None and not line.usual_markup and not own_price
    own_percent = line.markup_percent
    if line.markup_said:  # it may have waited for this cost
        own_markup, own_percent = True, line.markup_said.percent
    likely = Suggested(quantity=row.quantity) if row.worked_out and row.quantity != 1 else None
    values: dict[str, object] = {
        # A copied cart doesn't say which word is the number. A line that has it keeps it.
        "code": row.number or (line.code if known else ""),
        "quantity": None if likely else row.quantity,
        "suggested": likely,
        "unit_cost": row.price,
        "one_set": False,
        "catalogue_id": "",
        "web_number": "",
        "concern": "",
        "decision": None,
        "listed": None,
        "cost_said": None,
    }
    if not row.number and not known:
        values["description"] = _described(row)
    if not own_price:
        usual = own_percent if own_markup else markup
        values |= {"unit_price": None, "said": None, "source": source}
        values |= {"markup_percent": usual, "usual_markup": usual is not None and not own_markup}
    return Entry.model_validate(line.model_dump() | values)


def _is_unchanged(line: Entry, row: CartLine) -> bool:
    return line.unit_cost == row.price and line.effective_quantity == row.quantity


def _core_name(part: Entry) -> str:
    return _CORE + ", ".join(filter(None, (part.description[:400], part.code)))


def passes_on(line: Entry) -> bool:
    """Whether the shop charges what it pays: a core charge, and the shipping of a cart."""
    return line.kind == "fee" and (
        line.description == SHIPPING or line.description.startswith(_CORE)
    )


def core_follows(doc: Document, part: Entry, quantity: Decimal | None) -> Document:
    """The core charge of a part gets its new quantity, or goes with it if there is none."""
    called = _core_name(part)
    lines: list[Entry] = []
    for line in doc.lines:
        if line.kind != "fee" or line.description != called:
            lines.append(line)
        elif quantity is not None:
            lines.append(line.model_copy(update={"quantity": quantity, "suggested": None}))
    return doc.model_copy(update={"lines": tuple(lines)})


def _with_core(
    lines: list[Entry],
    row: CartLine,
    was: Entry,
    part: Entry,
    source: str,
    new_id: str,
    used: set[int],
) -> tuple[int, str]:
    """Set the core charge of a part, at the page's price. Returns its place and what happened."""
    called, before = _core_name(part), _core_name(was)
    for at, old in enumerate(lines):
        if at in used or old.kind != "fee" or old.description not in (called, before):
            continue
        if old.unit_price == row.core and old.effective_quantity == row.quantity:
            return at, "same"
        fresh = {"unit_price": row.core, "quantity": row.quantity, "suggested": None}
        lines[at] = old.model_copy(
            update=fresh | {"source": source, "said": None, "held": None, "description": called}
        )
        return at, "changed"
    lines.append(
        Entry(
            line_id=new_id,
            kind="fee",
            description=called,
            quantity=row.quantity,
            unit_price=row.core,
            taxable=True,
            source=source,
        )
    )
    return len(lines) - 1, "added"


# --- All of it -------------------------------------------------------------------------


def _numbered(places: Sequence[int]) -> str:
    shown = [str(place + 1) for place in sorted(set(places))]
    if len(shown) == 1:
        return f"Line {shown[0]}"
    return f"Lines {', '.join(shown[:-1])} and {shown[-1]}"


def put_on(
    doc: Document, cart: Cart, markup: Decimal | None, day: date
) -> tuple[Document, list[str]]:
    """The quote with every row of the cart, and what to tell the owner. The same cart again
    changes nothing, and then the document is the one that came in."""
    source = f"{FROM_THE_CART}, {day.isoformat()}{PLUS_MARKUP}"
    fee_source = f"{FROM_THE_CART}, {day.isoformat()}"
    lines = list(doc.lines)
    was_there = any(line.source.startswith(FROM_THE_CART) for line in lines)
    pairs = _pairs(lines, cart.lines)
    taken = [int(m[1]) for line in lines if (m := re.fullmatch(r"L(\d+)", line.line_id))]
    last = max(taken, default=0)

    def new_id() -> str:
        nonlocal last
        last += 1
        return f"L{last}"

    added, changed, kept_price, same = list[int](), list[int](), list[int](), set[int]()
    counts: list[str] = []
    for_each: list[int] = []  # an own price that was for another quantity, or for all
    for at, row in enumerate(cart.lines):
        place = pairs.get(at)
        before = None if place is None else lines[place]
        if place is None:
            blank = Entry(line_id=new_id(), kind="part", description=_described(row), taxable=True)
            lines.append(_filled(blank, row, markup, source))
            place = len(lines) - 1
            added.append(place)
        elif _is_known(lines[place], row) and _is_unchanged(lines[place], row):
            same.add(place)
        else:
            was = lines[place].effective_quantity
            lines[place] = _filled(lines[place], row, markup, source)
            changed.append(place)
            if was is not None and was != row.quantity:
                now = f"{row.quantity.normalize():f}"
                counts.append(
                    f"The quantity on line {place + 1} was {was.normalize():f}, now {now}."
                )
            if lines[place].unit_price is not None:
                kept_price.append(place)
                spot = lines[place].said
                if row.quantity != was and not (spot and spot.each):
                    for_each.append(place)
        if row.core:
            core, done = _with_core(
                lines,
                row,
                before or lines[place],
                lines[place],
                fee_source,
                new_id(),
                {*added, *changed, *same},
            )
            {"added": added.append, "changed": changed.append, "same": same.add}[done](core)
    if len(lines) > MOST_LINES:
        raise CartError(f"This quote would have more than {MOST_LINES} lines.{_NOTHING}")
    if not added and not changed:
        return doc, ["This cart is already on the quote. Nothing changed."]
    notes = []
    if not was_there and not any(line.description.casefold() == "shipping" for line in lines):
        one = Decimal(1)
        lines.append(
            Entry(line_id=new_id(), kind="fee", description=SHIPPING, quantity=one, taxable=True)
        )
        notes = [
            "**What does shipping cost?** The cart doesn't say. If there is none, say "
            "\u201cno shipping\u201d."
        ]
    said = []
    if added:
        said.append(f"{_numbered(added)} came from the cart.")
    if changed:
        has = "has" if len(set(changed)) == 1 else "have"
        said.append(f"{_numbered(changed)} now {has} the cart's cost and quantity.")
        said += counts
    if kept_price:
        keep = "keeps" if len(kept_price) == 1 else "keep"
        said.append(f"{_numbered(kept_price)} {keep} your own selling price.")
    if for_each:
        said.append(
            f"**{_numbered(for_each)} now {'charges' if len(for_each) == 1 else 'charge'} that "
            "price for each one.** If it was for all of them, say the price again."
        )
    if guessed := [at for at in (*added, *changed) if lines[at].suggested]:
        where = _numbered(guessed)
        said.append(
            f"**Check the quantity on {where[0].lower()}{where[1:]}.** The copied text had none, "
            "so I worked it out from the total."
        )
    touched = {*added, *changed, *same}
    gone = [
        place
        for place, line in enumerate(lines)
        if line.source.startswith(FROM_THE_CART) and place not in touched
    ]
    if gone:
        are = "is" if len(gone) == 1 else "are"
        said.append(f"{_numbered(gone)} {are} not in this cart, but still on the quote.")
    return doc.model_copy(update={"lines": tuple(lines)}), [" ".join(said), *notes]


def may_be_twice(doc: Document) -> list[str]:
    """Which lines of a cart may stand there under another name too."""
    parts = [(at, line) for at, line in enumerate(doc.lines) if line.kind in ("part", "material")]
    found = []
    for at, line in parts:
        if not line.source.startswith(FROM_THE_CART):
            continue
        for other_at, other in parts:
            name = line.description.partition(",")[0]
            if other.source.startswith(FROM_THE_CART) or not same_item(other.description, name):
                continue
            found.append(
                f"Lines {other_at + 1} and {at + 1} may be the same part. Say which to take off."
            )
    return list(dict.fromkeys(found))[:5]
