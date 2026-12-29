"""The reader of a copied cart: the shapes that the chat window makes of it. Carts are invented."""

import json
import re
import time
from collections.abc import Callable
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from estimator.ingest import cart as reader
from estimator.ingest.cart import Cart, CartError
from estimator.ingest.cart_text import read_text
from tests.cart_pages import LINK, PASTED, TEN, VEHICLE, Item, Page, cart, copied

SHAPES: dict[str, str] = json.loads(
    (Path(__file__).parents[1] / "fixtures" / "pasted_carts.json").read_text("utf-8")
)["shapes"]
TWO = Page((Item(), Item(number="ZZ9", price="1061.20", quantity="3")))
both = pytest.mark.parametrize("table", [True, False], ids=["table", "plain"])


def refusal(text: str) -> str:
    with pytest.raises(CartError) as refused:
        read_text(text)
    return str(refused.value)


def same(read: Cart, page: Page, *, worked_out: bool) -> None:
    assert read.vehicle == page.vehicles[0]
    assert len(read.lines) == len(page.items)
    for line, item in zip(read.lines, page.items, strict=True):
        assert line.category == item.category
        # Copied text doesn't tell where the brand ends, so code doesn't claim to know.
        assert (line.brand, line.number) == ("", "")
        assert line.name == " ".join(filter(None, (f"A{item.brand}", item.number, item.name)))
        assert line.notes == item.notes
        assert (line.price, line.core) == (Decimal(item.price), Decimal(item.core))
        assert line.quantity == Decimal(item.quantity)
        assert line.worked_out is worked_out
        assert line.total == Decimal(page.total_of(item).replace(",", ""))
    assert read.subtotal == Decimal(page.sum().replace(",", ""))


@pytest.mark.parametrize("shape", list(SHAPES))
def test_reads_what_the_chat_window_really_sends(shape: str) -> None:
    page, _, how = shape.split("/")
    same(read_text(SHAPES[shape]), PASTED[page], worked_out=how == "rich")


@pytest.mark.parametrize("name", list(PASTED))
def test_the_invented_copies_look_like_the_real_ones(name: str) -> None:
    def words(text: str) -> list[list[str]]:
        # The first cell of a heading can move to another column.
        lines = [re.sub(r"<br>|[|]", " ", line).split() for line in text.splitlines()]
        return [line for line in lines if line]

    assert words(copied(PASTED[name], table=True)) == words(SHAPES[f"{name}/cart/rich"])
    for how in ("rich-shift", "plain", "text"):
        assert words(copied(PASTED[name], table=False)) == words(SHAPES[f"{name}/cart/{how}"])


@both
@pytest.mark.parametrize("page", TEN, ids=lambda page: str(len(page.items)))
def test_reads_every_value_of_ten_carts(page: Page, table: bool) -> None:
    same(read_text(copied(page, table=table)), page, worked_out=table)


@both
@pytest.mark.parametrize("in_total", [True, False])
def test_reads_a_core_charge(in_total: bool, table: bool) -> None:
    page = replace(cart(9, cores=True), core_in_total=in_total)
    same(read_text(copied(page, table=table)), page, worked_out=table)


def test_amounts_on_the_line_of_the_part_and_no_quantity() -> None:
    text = copied(TWO, table=False)
    text = re.sub(r"\n(\$[\d.]+)\n\d\n(\$\S+) RemoveRemove", r"\t\t\1\t\t\2\t", text)
    read = read_text(text)
    assert [line.worked_out for line in read.lines] == [True, True]
    assert [line.quantity for line in read.lines] == [2, 3]
    assert read.lines[0].notes == ("Front; With Sport Package",)


def test_reads_links_and_escaped_signs() -> None:
    text = copied(PASTED["three"], table=True)
    text = text.replace("Cooling System : Water Pump", f"[Cooling System : Water Pump]({LINK})")
    text = text.replace("77-104", r"77\_104\*")
    line = read_text(text).lines[2]
    assert line.category == "Cooling System : Water Pump"
    assert line.name == "ADEMOCO 77_104* With Gasket".replace("*", "")
    assert "example" not in str(line)


# --- one changed digit ---


def test_no_changed_digit_is_accepted_when_the_quantities_are_there() -> None:
    text = copied(TWO, table=False)
    places = [
        at
        for found in re.finditer(r"\$[\d.,]+|(?m:^\d+$)", text)
        for at in range(*found.span())
        if text[at].isdigit()
    ]
    assert len(places) > 25
    for at in places:
        for digit in "0123456789":
            if digit != text[at]:
                refusal(text[:at] + digit + text[at + 1 :])


def test_without_quantities_a_changed_price_can_still_add_up() -> None:
    """Why the owner confirms each quantity that code worked out: this is a wrong one."""
    text = copied(Page((Item(price="25.00", quantity="4"),)), table=True)
    line = read_text(text.replace("$25.00", "$20.00")).lines[0]
    assert (line.quantity, line.worked_out) == (Decimal(5), True)


# --- refusals ---


def _item(table: bool, **changes: object) -> str:
    item = replace(TWO.items[1], **changes)  # type: ignore[arg-type]  # fields of Item
    return copied(TWO.with_item(1, item), table=table)


def _page(table: bool, **changes: object) -> str:
    return copied(replace(TWO, **changes), table=table)  # type: ignore[arg-type]  # fields of Page


def _second_vehicle(table: bool) -> str:
    other = "| 2009 MOCKMOBILE WAGON | | | | | |" if table else "2009 MOCKMOBILE WAGON"
    lines = copied(TWO, table=table).splitlines()
    at = [n for n, line in enumerate(lines) if "Brake Pad" in line][1]
    return "\n".join([*lines[:at], other, *lines[at:]])


def _less(table: bool, gone: str) -> str:
    return "\n".join(x for x in copied(TWO, table=table).splitlines() if gone not in x)


REFUSED: list[tuple[str, Callable[[bool], str], str]] = [
    ("nothing", lambda t: "", reader.NO_CART),
    ("other words", lambda t: "Brakes on a 2015 roadster, pads $89", reader.NO_CART),
    ("no rows", lambda t: copied(Page(()), table=t), reader.NO_CART),
    ("over 100 rows", lambda t: copied(cart(101), table=t), reader.TOO_MANY),
    ("no headings", lambda t: _less(t, "Price"), reader.CUT_SHORT),
    ("no subtotal", lambda t: _less(t, "Subtotal"), reader.CUT_SHORT),
    ("cut in a row", lambda t: copied(TWO, table=t).split("$3,183")[0], reader.CUT_SHORT),
    ("two vehicles", _second_vehicle, reader.VEHICLES),
    ("no vehicle", lambda t: _less(t, "2015 DEMO"), reader.VEHICLES),
    ("another sign", lambda t: _page(t, symbol="€"), reader.NOT_DOLLARS),
    ("a longer sign", lambda t: _page(t, symbol="CA$"), reader.NOT_DOLLARS),
    ("named dollars", lambda t: copied(TWO, table=t).replace("Price", "Price CAD"), "US dollars"),
    ("a discount", lambda t: _page(t, totals=(("Discount", "-$5.00"),)), reader.UNKNOWN_ROW),
    ("shipping", lambda t: _page(t, totals=(("Shipping", "$12.99"),)), reader.UNKNOWN_ROW),
    ("two carts", lambda t: "\n\n".join([copied(TWO, table=t)] * 2), reader.UNKNOWN_ROW),
    ("a price of zero", lambda t: _item(t, price="0.00", total="5.00"), reader.unreadable(2)),
    ("a negative price", lambda t: _item(t, price="-5.00", total="-5.00"), "row 2"),
    ("three decimals", lambda t: _item(t, price="5.001", total="15.00"), "row 2"),
    ("no category", lambda t: _item(t, category="Nothing"), "row"),
    ("a total off by a cent", lambda t: _item(t, total="3,183.61"), " "),
    ("a subtotal off by a cent", lambda t: _page(t, subtotal="3,268.61"), reader.DOES_NOT_ADD_UP),
    ("a thousand", lambda t: _item(t, quantity="1000"), reader.no_quantity(2)),
    ("sold in pairs", lambda t: _item(t, name="Sold in 2"), reader.packs(2)),
    ("too long a name", lambda t: _item(t, name="Ceramic " * 80), reader.unreadable(2)),
    ("an amount in the name", lambda t: _item(t, name="$5.00 back"), "row 2"),
    ("an amount in a note", lambda t: _item(t, notes=("Save 5 USD",)), "row 2"),
    ("a price in a note", lambda t: _item(t, notes=("was 1061.20",)), "row 2"),
    ("a link in a note", lambda t: _item(t, notes=(LINK,)), "row 2"),
]


@both
@pytest.mark.parametrize(
    ("text", "message"), [case[1:] for case in REFUSED], ids=[case[0] for case in REFUSED]
)
def test_refuses(text: Callable[[bool], str], message: str, table: bool) -> None:
    said = refusal(text(table))
    assert message in said
    assert said.endswith("Nothing was added.")
    assert not re.search(r"[$€]|\d[.,]\d|http|www", said)
    for word in ("SAMPLEBRAND", "SB1234", "ZZ9", "Ceramic", "DEMOCAR", "MOCKMOBILE"):
        assert word not in said


@both
def test_a_missing_row_is_noticed(table: bool) -> None:
    lines = copied(cart(5), table=table).splitlines()
    categories = [at for at, line in enumerate(lines) if " : " in line]
    cut = [*lines[: categories[1]], *lines[categories[2] :]]
    assert refusal("\n".join(cut)) == reader.DOES_NOT_ADD_UP


@both
def test_a_row_without_its_own_category_is_not_guessed(table: bool) -> None:
    lines = copied(TWO, table=table).splitlines()
    second = [at for at, line in enumerate(lines) if "Brake Pad" in line][1]
    del lines[second]
    assert refusal("\n".join(lines)) == reader.unreadable(2)


def test_a_cell_that_the_reader_does_not_know() -> None:
    table = copied(TWO, table=True).replace("| $85.00 |  |", "| $85.00 | Used |")
    assert "Used" in table
    assert refusal(table) == reader.unreadable(1)
    plain = copied(TWO, table=False).replace("$42.50\n2\n", "$42.50\n2\n2\n")
    assert refusal(plain) == reader.unreadable(1)
    assert refusal(plain.replace("2\n2\n", "2\nUsed\n")) == reader.UNKNOWN_ROW


@both
def test_a_category_without_a_part(table: bool) -> None:
    text = copied(TWO, table=table)
    line = next(line for line in text.splitlines() if "Brake Pad" in line)
    assert "Nothing was added." in refusal(text.replace(line, f"{line}\n{line}", 1))
    end = refusal(re.sub(r"\n+(\| )?Subtotal", lambda found: f"\n{line}{found[0]}", text))
    assert end == reader.UNKNOWN_ROW


def test_a_total_that_no_whole_quantity_gives() -> None:
    assert refusal(_item(True, total="1,061.21")) == reader.no_quantity(2)


# --- hostile input, in bounded time ---

BIG = 2_000_000
HEAD = f"Part Price Quantity Total\n{VEHICLE}\n"
TABLE = f"| Part | | Price | Quantity | Total | |\n| --- |\n| {VEHICLE} |\n"
HOSTILE: dict[str, Callable[[], str]] = {
    "one row repeated": lambda: HEAD + "A : B\nDEMO 1\n$1.00\n1\n$1.00\n" * (BIG // 30),
    "one table row repeated": lambda: TABLE + "| A : B |\n| X |  | $1.00 | | $1.00 | |\n" * 50_000,
    "headings": lambda: "Price Quantity Total\n" * (BIG // 21),
    "words": lambda: HEAD + "A : B\n" + "x\n" * (BIG // 2),
    "one line": lambda: HEAD + "A : B\n" + "x" * BIG,
    "dollars": lambda: HEAD + "A : B\n" + "$" * BIG,
    "amounts": lambda: HEAD + "A : B\nx " + "$1.00 " * (BIG // 6),
    "a huge number": lambda: HEAD + "A : B\nx\n$" + "9" * BIG,
    "bars": lambda: TABLE + "|" * BIG,
    "slashes": lambda: TABLE + "| " + "\\" * BIG,
    "open brackets": lambda: TABLE + "| " + "[" * BIG + " |",
    "open links": lambda: TABLE + "| " + "[a](" * (BIG // 4) + " |",
    "breaks": lambda: TABLE + "| A : B |\n| " + "<br>" * (BIG // 4) + " |",
    "spaces": lambda: HEAD + "A : B\nx" + " " * BIG + "y",
    "stars": lambda: HEAD + "A : B\n" + "*" * BIG,
    "adverts": lambda: HEAD + "A : B\n" + "Do you also need " * (BIG // 17),
}


@pytest.mark.parametrize("name", list(HOSTILE))
def test_hostile_text_ends_soon(name: str) -> None:
    text = HOSTILE[name]()[:BIG]
    began = time.perf_counter()
    refusal(text)
    assert time.perf_counter() - began < 5


def test_refuses_a_text_over_the_limit_without_reading_it() -> None:
    assert refusal(copied(TWO, table=True) + " " * BIG) == reader.TOO_LONG


@given(st.booleans(), st.text(max_size=60), st.integers(0, 600))
def test_any_text_in_a_copy_is_read_or_refused(table: bool, junk: str, at: int) -> None:
    text = copied(TWO, table=table)
    try:
        read = read_text(text[:at] + junk + text[at:])
    except CartError:
        return
    assert sum(line.total for line in read.lines) == read.subtotal
