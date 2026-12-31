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
    page, part, how = shape.split("/")
    text = SHAPES[shape]
    if part == "all":
        # The invented page shows an amount above the cart. The real one doesn't.
        assert refusal(text) == reader.AROUND
        text = re.sub(r"Your last order: \S+", "", text)
    same(read_text(text), PASTED[page], worked_out=how == "rich")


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


@pytest.mark.parametrize("in_total", [True, False])
def test_reads_a_core_charge(in_total: bool) -> None:
    page = replace(cart(9, cores=True), core_in_total=in_total)
    same(read_text(copied(page, table=False)), page, worked_out=False)


def test_a_core_charge_without_a_quantity_must_leave_one_reading() -> None:
    """45 + 15 fits 3 times into 180, and 45 fits 4 times. No page shows which one is meant."""
    page = Page((Item(price="45.00", core="15.00", quantity="4", total="180.00"),))
    text = copied(replace(page, subtotal="180.00"), table=True)
    assert refusal(text) == reader.no_quantity(1)
    # 50 + 7 fits into 114. 50 doesn't.
    clear = Page((Item(price="50.00", core="7.00", quantity="2"),))
    same(read_text(copied(clear, table=True)), clear, worked_out=True)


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
    assert line.name == "ADEMOCO 77_104* With Gasket"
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
    ("a discount", lambda t: _page(t, totals=(("Discount", "-$5.00"),)), reader.AROUND),
    ("shipping", lambda t: _page(t, totals=(("Shipping", "$12.99"),)), reader.AROUND),
    ("two carts", lambda t: "\n\n".join([copied(TWO, table=t)] * 2), reader.AROUND),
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


@both
@pytest.mark.parametrize(
    "heads",
    [
        "Core Price Quantity Total",
        "Quantity Price Total",
        "Total Quantity Price",
        "Price Total Quantity",
        "Price Price Quantity Total",
        "Price Total",
        "Price Core Total Quantity",
    ],
)
def test_refuses_columns_in_another_order(heads: str, table: bool) -> None:
    page = Page((Item(core="15.00"),)) if "Core" in heads else TWO
    old = "Price Core Quantity Total" if "Core" in heads else "Price Quantity Total"
    if table:
        old, heads = old.replace(" ", " | "), heads.replace(" ", " | ")
    text = copied(page, table=table)
    assert old in text
    assert refusal(text.replace(old, heads)) == reader.COLUMNS


COUNTS = [
    "3",
    "Quantity: 3",
    "Qty 3",
    "Quantity 3 only",
    "3 pcs",
    "x3",
    "3 x",
    "Pieces: 3",
    "-5.00",
    "Need 3 of these",
    "need three",
    "Three",
    "two of them",
    "I want 4",
    "A pair",
    "Both",
]


@pytest.mark.parametrize("note", COUNTS)
def test_refuses_a_quantity_that_it_does_not_use(note: str) -> None:
    assert refusal(_item(True, notes=("Front", note))) == reader.no_quantity(2)
    lost = copied(TWO, table=False).replace("\n2\n", "\n").replace("Front;", f"{note}\nFront;", 1)
    assert refusal(lost) == reader.no_quantity(1)


def test_a_count_among_the_words_is_fine_beside_a_quantity() -> None:
    for note in ("2 Piece", "4 Pieces", "Qty 2 Required"):
        assert read_text(_item(False, notes=(note,))).lines[1].notes == (note,)


@pytest.mark.parametrize("other", ["2001 Other Van 2.0L", "1998 Mock"])
def test_a_vehicle_between_category_and_part(other: str) -> None:
    part = "ASAMPLEBRAND ZZ9"
    plain, table = copied(TWO, table=False), copied(TWO, table=True)
    assert part in plain
    assert refusal(plain.replace(part, f"{other}\n{part}")) == reader.VEHICLES
    assert refusal(table.replace(part, f"{other}<br>{part}")) == reader.VEHICLES


CURRENCIES = [
    "All prices in CAD",
    "Currency: Canadian Dollars",
    "Prices shown in EUR",
    "prices are in Mexican pesos",
    "Prices are Canadian",
    "CDN",
    "Euro",
]


@both
@pytest.mark.parametrize("words", CURRENCIES)
def test_refuses_another_currency_in_words_anywhere(words: str, table: bool) -> None:
    text = copied(TWO, table=table)
    assert refusal(f"{words}\n{text}") == reader.NOT_DOLLARS
    assert refusal(f"{text}\n{words}") == reader.NOT_DOLLARS
    assert "Nothing was added." in refusal(text.replace("Front;", f"{words} Front;", 1))
    assert "Nothing was added." in refusal(text.replace("Shopping Cart", f"Shopping Cart {words}"))
    subtotal = next(line for line in text.splitlines() if "Subtotal" in line)
    assert "Nothing was added." in refusal(text.replace(subtotal, f"{words}\n{subtotal}"))
    beside = subtotal.replace(TWO.sum(), f"{TWO.sum()} CAD")
    assert "Nothing was added." in refusal(text.replace(subtotal, beside))


@both
def test_other_words_around_the_cart_are_fine(table: bool) -> None:
    text = copied(TWO, table=table)
    around = (
        "Cart for Jane\nHelp\nPromotions\nRebates\nAll prices in US dollars\n{}\n"
        "Street Address\n1 Sample Street\nThanks"
    )
    same(read_text(around.format(text)), TWO, worked_out=table)


@both
@pytest.mark.parametrize(
    "typed",
    [
        "clutch job, 2015 Ford F-150:",
        "2015 Ford F-150 clutch job",
        "2015 ford f-150",
        "2015 GMC Sierra, front brakes",
        "2012 BMW 328i",
        "Here is the cart for the 2015 Ford F-150 5.0L:",
        "2015 Ford F-150 5.0L V8 brakes, 3 hours",
        "can you quote this?",
        "clutch job - 2009 Civic",
        "- 2009",
        "Brakes - 2012 Civic",
        "Labour 2.50 hours",
    ],
)
def test_a_request_typed_above_the_cart_is_fine(typed: str, table: bool) -> None:
    text = copied(TWO, table=table)
    same(read_text(f"{typed}\n{text}"), TWO, worked_out=table)
    same(read_text(f"{typed}\n\n{text}\n\nthanks"), TWO, worked_out=table)


@both
@pytest.mark.parametrize("other", ["2001 MOCKMOBILE VAN", "2001 MOCKMOBILE VAN 2.0L L4 Diesel"])
def test_another_vehicle_heading_around_the_cart_refuses(other: str, table: bool) -> None:
    assert refusal(f"{other}\n{copied(TWO, table=table)}") == reader.AROUND


@both
@pytest.mark.parametrize(
    "line",
    [
        "Discount -5.00",
        "Coupon 5%",
        "Discount",
        "Promo Code DEMO",
        "You save 5",
        "Rebate by mail",
        "Shipping 12",
        "Tax: 8",
        "Order Total 90",
        "Handling (5.00)",
        "5% off",
        "Gift card 20",
        "Discounted by 5",
        "Buy 2 get 1 free",
        "Save 5",
    ],
)
def test_refuses_a_discount_or_a_sum_outside_the_rows(line: str, table: bool) -> None:
    text = copied(TWO, table=table)
    for changed in (f"{text}\n{line}", f"{text}\n\nStreet Address\n{line}", f"{line}\n{text}"):
        assert refusal(changed) == reader.AROUND
    assert "Nothing was added." in refusal(text.replace("Front;", f"{line}; Front;", 1))
    if not table:
        assert "Nothing was added." in refusal(text.replace("Front;", f"{line}\nFront;", 1))


@both
def test_two_carts_are_never_read_as_one(table: bool) -> None:
    first, second = copied(cart(3), table=table), copied(TWO, table=table)
    lines = first.splitlines()
    rows = lines[2:]  # without its headings
    for above in (rows, rows[:-1], lines[:-1], rows[1:], rows[:2]):
        assert "Nothing was added." in refusal("\n".join([*above, second]))
    for cut in range(1, len(lines)):
        assert "Nothing was added." in refusal("\n".join([second, *lines[:cut]])), lines[:cut]
        if any(re.search(r"\w", line) for line in lines[cut:]):
            assert "Nothing was added." in refusal("\n".join([second, *lines[cut:]])), lines[cut:]


@both
@pytest.mark.parametrize(
    "piece",
    [
        "Brake & Wheel Hub : Brake Pad",
        "2001 MOCKMOBILE VAN 2.0L",
        "Related Parts",
        "Shopping Cart",
        "MOCKBRAND QQ7 Info",
        "RemoveRemove",
        "Part Quantity",
        "| MOCKBRAND QQ7 Info<br>Front |  |",
        "x" * 2_001,
    ],
)
def test_any_piece_of_another_cart_refuses(piece: str, table: bool) -> None:
    text = copied(TWO, table=table)
    assert refusal(f"{piece}\nHelp\n{text}") == reader.AROUND
    assert refusal(f"{text}\n{piece}") == reader.AROUND


def test_refuses_headings_that_share_a_cell() -> None:
    text = copied(TWO, table=True)
    assert refusal(text.replace("Price | Quantity", "Price Quantity | ")) == reader.COLUMNS


def test_drops_only_an_advert_that_it_knows() -> None:
    table, plain = copied(TWO, table=True), copied(TWO, table=False)
    for advert in (
        "Do you also need a Demo Hose ?",
        "A Demo Puller will allow you to easily fit it.",
    ):
        same(
            read_text(table.replace("<br>Front", f"<br>**{advert}**<br>Front")),
            TWO,
            worked_out=True,
        )
        same(read_text(plain.replace("Front;", f"{advert}\nFront;")), TWO, worked_out=False)
    for other in ("Sold in packs of 2", "The price is for each pair", "Now 2 for one", "Used part"):
        said = refusal(table.replace("<br>Front", f"<br>**{other}**<br>Front"))
        assert said in (reader.unreadable(1), reader.packs(1))
    for other in ("Sold in packs of 2", "The price is for each pair"):
        assert refusal(plain.replace("Front;", f"{other}\nFront;", 1)) == reader.packs(1)
    asked = "Do you also need this? Price is for one?"
    assert refusal(plain.replace("Front;", f"{asked}\nFront;", 1)) == reader.packs(1)


@pytest.mark.parametrize(
    "piece",
    ["AB*12", "A~1~2", "A[1]2", "A<B>12", "A`1`", "A\\1", "{A}1", "For <Heavy Duty> only", "a_b_c"],
)
def test_keeps_every_letter_of_a_name(piece: str) -> None:
    page = TWO.with_item(1, replace(TWO.items[1], number=piece, notes=(piece,)))
    for table in (True, False):
        same(read_text(copied(page, table=table)), page, worked_out=table)
    escaped = re.sub(r"([*~\[\]<>`\\{}_|])", r"\\\1", piece)
    text = copied(TWO, table=True).replace("ZZ9", escaped)
    assert read_text(text).lines[1].name == f"ASAMPLEBRAND {piece} Ceramic"


def test_refuses_an_escaped_sign_in_plain_lines() -> None:
    """The window escapes signs in some copies. In plain lines nobody can tell which are its own."""
    assert refusal(_item(False, number=r"AB\*12")) == reader.unreadable(2)


@both
def test_a_second_vehicle_inside_a_row(table: bool) -> None:
    lines = copied(TWO, table=table).splitlines()
    at = next(n for n, line in enumerate(lines) if "Brake Pad" in line)
    other = "2001 MOCKMOBILE VAN 2.0L"
    if table:
        lines.insert(at + 1, f"| {other} |  |  |  |  |  |")
        assert "Nothing was added." in refusal("\n".join(lines))
    else:
        for where in (at + 1, at + 2, at + 3):
            changed = "\n".join([*lines[:where], other, *lines[where:]])
            assert refusal(changed) == reader.VEHICLES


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
    "many lines above": lambda: ("tax " * 499 + "\n") * 950 + copied(TWO, table=False) + "\n1%",
    "many menu lines": lambda: ("Rebates " * 249 + "\n") * 950 + copied(TWO, table=False) + "\n1%",
    "shipping above": lambda: "shipping " * (BIG // 10) + "\n" + copied(TWO, table=False),
    "short lines above": lambda: "tax price in x\n" * (BIG // 16) + "$1\n" + HEAD,
    "minus signs": lambda: "- " * (BIG // 3) + "\n" + copied(TWO, table=False),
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
