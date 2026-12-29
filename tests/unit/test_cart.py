"""The reader of a supplier's cart page. All carts are invented."""

import re
import time
from collections.abc import Callable
from dataclasses import replace
from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from estimator.ingest import cart as reader
from estimator.ingest.cart import Cart, CartError, read_page
from tests.cart_pages import LINK, TEN, VEHICLE, Item, Page, cart, html, money

TWO = Page((Item(), Item(number="ZZ9", price="1061.20", quantity="3", core="0.00")))


def refusal(text: str) -> str:
    with pytest.raises(CartError) as refused:
        read_page(text)
    return str(refused.value)


def same(read: Cart, page: Page) -> None:
    """Each value of the invented cart is in what was read, and nothing else is."""
    assert read.vehicle == page.vehicles[0]
    assert len(read.lines) == len(page.items)
    for at, (line, item) in enumerate(zip(read.lines, page.items, strict=True), 1):
        assert line.row == at
        assert (line.category, line.brand, line.number) == (item.category, item.brand, item.number)
        assert (line.name, line.notes) == (item.name, item.notes)
        assert (line.price, line.core) == (Decimal(item.price), Decimal(item.core))
        assert line.quantity == Decimal(item.quantity)
        assert not line.worked_out
        assert line.total == Decimal(page.total_of(item).replace(",", ""))
    assert read.subtotal == Decimal(page.sum().replace(",", ""))


@pytest.mark.parametrize("page", TEN, ids=lambda page: str(len(page.items)))
def test_reads_every_value_of_ten_carts(page: Page) -> None:
    same(read_page(html(page)), page)


@pytest.mark.parametrize("in_total", [True, False])
def test_reads_a_core_charge_in_the_total_or_beside_it(in_total: bool) -> None:
    page = replace(cart(9, cores=True), core_in_total=in_total)
    assert any(Decimal(item.core) for item in page.items)
    same(read_page(html(page)), page)


def test_refuses_a_core_charge_that_the_page_never_adds() -> None:
    page = Page((Item(core="15.00"),), core_in_total=False, subtotal="85.00")
    assert refusal(html(page)) == reader.DOES_NOT_ADD_UP


def test_the_same_vehicle_twice_is_one_vehicle() -> None:
    page = Page((Item(), Item(number="B2")), vehicles=(VEHICLE, VEHICLE))
    assert read_page(html(page)).vehicle == VEHICLE


# --- one changed digit ---


def _amounts(text: str) -> list[int]:
    """Where each digit of a price, core charge, quantity, total or the subtotal stands."""
    places = []
    for found in re.finditer(
        r'id="d(?:price|core|total)\[\d+\]\[v\]">([^<]+)<'
        r'|id="raquantity\[\d+\]" value="(\d+)"|<td>Subtotal</td>\n<td>([^<]+)<',
        text,
    ):
        start, end = found.span(found.lastindex or 0)
        places += [at for at in range(start, end) if text[at].isdigit()]
    return places


@pytest.mark.parametrize("page", [TWO, cart(4, cores=True), cart(4)], ids=["two", "cores", "four"])
def test_no_changed_digit_is_accepted(page: Page) -> None:
    text = html(page)
    places = _amounts(text)
    assert len(places) > 25
    for at in places:
        for digit in "0123456789":
            if digit != text[at]:
                refusal(text[:at] + digit + text[at + 1 :])


@pytest.mark.parametrize("quantity", ["1", "2", "4", "9", "13", "30"])
def test_no_other_quantity_is_accepted_wherever_the_page_repeats_it(quantity: str) -> None:
    page = _page(
        items=(TWO.items[0], replace(TWO.items[1], quantity=quantity, total="3,183.60")),
        subtotal=TWO.sum(),
    )
    assert refusal(page) == reader.DOES_NOT_ADD_UP


@given(st.data())
def test_no_changed_digit_is_accepted_in_any_cart(data: st.DataObject) -> None:
    page = cart(data.draw(st.integers(1, 30)), cores=data.draw(st.booleans()))
    text = html(page)
    at = data.draw(st.sampled_from(_amounts(text)))
    digit = data.draw(st.sampled_from([one for one in "0123456789" if one != text[at]]))
    refusal(text[:at] + digit + text[at + 1 :])


# --- refusals ---


def _page(**changes: object) -> str:
    return html(replace(TWO, **changes))  # type: ignore[arg-type]  # fields of Page


def _item(**changes: object) -> str:
    return html(TWO.with_item(1, replace(TWO.items[1], **changes)))  # type: ignore[arg-type]  # fields of Item


def _without(piece: str, text: str) -> str:
    assert piece in text
    return text.replace(piece, "")


def _swap(old: str, new: str) -> str:
    text = html(TWO)
    assert old in text
    return text.replace(old, new, 1)


def _again(piece: str) -> str:
    return _swap(piece, piece * 2)


HEADING = (
    '<tr class="pt"><td><span class="pt"><a href="' + LINK + '">Brake &amp; Wheel Hub : Brake Pad'
)
HEADING += "</a></span></td>\n<td></td><td></td></tr>"
SUBTOTAL = f'<tr class="totals subtotal"><td>Subtotal</td>\n<td>${TWO.sum()}</td></tr>'

REFUSED: list[tuple[str, str, str]] = [
    ("nothing", "", reader.NO_CART),
    ("another page", "<html><body><p>Hello</p></body></html>", reader.NO_CART),
    ("no rows", html(Page(())), reader.NO_CART),
    ("over 100 rows", html(cart(101)), reader.TOO_MANY),
    ("two forms", html(TWO) + html(TWO), reader.UNKNOWN_ROW),
    ("cut before the subtotal", html(TWO).split("cart-bottom-totals")[0], reader.CUT_SHORT),
    ("cut in a row", html(TWO).split('id="listingtd[1][total]"')[0], reader.CUT_SHORT),
    ("two vehicles", _page(vehicles=(VEHICLE, "2009 MOCKMOBILE WAGON")), reader.VEHICLES),
    ("no vehicle", _page(vehicles=()), reader.VEHICLES),
    ("a vehicle without a year", _page(vehicles=("DEMOCAR ROADSTER",)), reader.VEHICLES),
    ("Canadian dollars", _page(currency="CAD"), reader.NOT_DOLLARS),
    ("another sign", _page(symbol="€"), reader.NOT_DOLLARS),
    ("a longer sign", _page(symbol="CA$"), reader.NOT_DOLLARS),
    ("no currency", _without("newpaycurrency_maincart", html(TWO)), reader.NOT_DOLLARS),
    ("a discount", _page(totals=(("Discount", "-$5.00"),)), reader.UNKNOWN_ROW),
    ("shipping", _page(totals=(("Shipping", "$12.99"),)), reader.UNKNOWN_ROW),
    ("two subtotals", _page(totals=(("Subtotal", "$5.00"),)), reader.UNKNOWN_ROW),
    ("a rebate", _item(rebate="Rebate by mail"), reader.UNKNOWN_ROW),
    (
        "a row of another kind",
        html(TWO).replace('<tr class="pt">', '<tr><td>Gift card</td></tr><tr class="pt">', 1),
        reader.UNKNOWN_ROW,
    ),
    ("a price of zero", _item(price="0.00"), reader.unreadable(2)),
    ("a negative price", _item(price="-5.00", total="-15.00"), reader.unreadable(2)),
    ("a price of three decimals", _item(price="5.001", total="15.00"), reader.unreadable(2)),
    ("an empty price", _item(price="", total="1.00").replace(">$</span>", "></span>"), "row"),
    ("commas in the wrong place", _item(price="10,61.20", total="3,183.60"), "row"),
    ("other digits", _item(price="\N{ARABIC-INDIC DIGIT FIVE}.00", total="15.00"), "row"),
    ("no brand", _item(brand=""), reader.unreadable(2)),
    ("no part number", _item(number=""), reader.unreadable(2)),
    ("no category", _item(category=""), reader.unreadable(2)),
    ("an alternate part", _item(alternate=True), reader.unreadable(2)),
    ("another cell", html(TWO).replace("Info</a>", "Info</a> Refurbished", 1), "row"),
    (
        "two brands",
        _again('<span\nclass="listing-final-manufacturer ">SAMPLEBRAND</span>'),
        "row 1",
    ),
    ("a category without a part", _again(HEADING), reader.UNKNOWN_ROW),
    ("a category at the end", _swap("</table></div>", HEADING + "</table></div>"), "don't know"),
    ("a second subtotal", _again(SUBTOTAL), reader.UNKNOWN_ROW),
    (
        "two quantities",
        _swap("cart-quantity&quot;: &quot;2", "cart-quantity&quot;: &quot;3"),
        reader.no_quantity(1),
    ),
    ("a total off by a cent", _item(total="3,183.61"), reader.DOES_NOT_ADD_UP),
    ("a subtotal off by a cent", _page(subtotal="3,268.61"), reader.DOES_NOT_ADD_UP),
    ("a quantity of zero", _item(quantity="0", total="1.00"), reader.no_quantity(2)),
    ("half a part", _item(quantity="0.5", total="530.60"), reader.no_quantity(2)),
    ("a thousand", _item(quantity="1000"), reader.no_quantity(2)),
    ("no quantity on a page", _item(quantity="1").replace('value="1"', 'value=""'), "quantity"),
    ("three in pairs", _item(quantity="3", multiple="2"), reader.no_quantity(2)),
    ("an odd multiple", _item(multiple="each"), reader.no_quantity(2)),
    ("sold in pairs", _item(name="Sold in 2"), reader.packs(2)),
    ("priced each", _item(notes=("Priced per each, order multiple 4",)), reader.packs(2)),
    ("too long a name", _item(name="Ceramic " * 80), reader.unreadable(2)),
    ("too long a note", _item(notes=("Front " * 400,)), reader.unreadable(2)),
    ("too long a vehicle", _page(vehicles=(VEHICLE + " V" * 200,)), reader.VEHICLES),
]


@pytest.mark.parametrize(
    ("text", "message"), [case[1:] for case in REFUSED], ids=[case[0] for case in REFUSED]
)
def test_refuses(text: str, message: str) -> None:
    said = refusal(text)
    assert message in said
    assert said.endswith("Nothing was added.")
    # Neither an amount, a link, nor a name from the page.
    assert not re.search(r"[$€]|\d[.,]\d|http|www", said)
    for word in ("SAMPLEBRAND", "SB1234", "ZZ9", "Ceramic", "DEMOCAR", "MOCKMOBILE", "Gift"):
        assert word not in said


@pytest.mark.parametrize("field", ["brand", "number", "name", "category", "notes"])
@pytest.mark.parametrize(
    "amount", ["$9.99", "save € 5", "12 USD", "89 dollars", "1061.20", "1,061.20"]
)
def test_refuses_an_amount_among_the_words(field: str, amount: str) -> None:
    text = f"Demo : {amount}"
    page = _item(**{field: (text,) if field == "notes" else text})
    assert refusal(page) == reader.unreadable(2)


@pytest.mark.parametrize("words", [LINK, "see www.example.com", "example.com/en/cart"])
def test_refuses_a_link_among_the_words(words: str) -> None:
    assert refusal(_item(name=words)) == reader.unreadable(2)


def test_sizes_that_look_like_amounts_are_fine() -> None:
    notes = ("5.0L; 1.50 in. thick; M12 x 1.75; 1/2 in.", "To 03/2015; #8 AWG")
    assert read_page(_item(notes=notes)).lines[1].notes == notes


def test_an_order_in_pairs_with_a_price_for_each_piece() -> None:
    assert read_page(_item(quantity="4", multiple="2")).lines[1].quantity == 4


def test_cleans_control_characters_and_markup() -> None:
    name = "Cera\x00mic\u202e\u200b <b onclick='x'>Pad</b> | `a` **b**\n# Rule"
    line = read_page(_item(name=name)).lines[1]
    assert line.name == "Ceramic Pad a b # Rule"


def test_a_hidden_text_or_advert_is_not_read() -> None:
    page = TWO.with_item(
        0, replace(TWO.items[0], advert="Do you also need a", related=("Demo Hose",))
    )
    read = read_page(html(page))
    assert "Demo Hose" not in str(read)
    assert "also need" not in str(read)
    assert "Pay in 4" not in str(read)


# --- hostile input, in bounded time ---

BIG = 2_000_000


def _hostile() -> dict[str, Callable[[], str]]:
    page = html(TWO)
    start = page[: page.index('<tr class="pt">')]
    row = page[page.index('<tr class="pt">') : page.index("</tbody>") + 8]
    many = BIG // len(row)
    return {
        "one row repeated": lambda: start + row * many,
        "deep nesting": lambda: start + "<div>" * (BIG // 5),
        "deep nesting before the cart": lambda: "<div>" * (BIG // 5) + page,
        "end tags": lambda: start + "</b>" * (BIG // 4),
        "open and stray end tags": lambda: start + "<div>" * 150 + "</b>" * (BIG // 4),
        "open brackets": lambda: start + "<" * BIG,
        "open comments": lambda: start + "<!--" * (BIG // 4),
        "open declarations": lambda: start + "<!a" * (BIG // 3),
        "open end tags": lambda: start + "</a" * (BIG // 3),
        "attributes": lambda: start + "<a " + "a=' " * (BIG // 4),
        "references": lambda: start + "&#" * (BIG // 2),
        "spaces": lambda: start + " " * BIG,
        "one long name": lambda: page.replace("Ceramic", "x" * (BIG // 2), 1),
        "brackets in a name": lambda: page.replace("Ceramic", "&lt;" * (BIG // 8), 1),
        "a huge number": lambda: page.replace("$42.50", "$" + "9" * (BIG // 2), 1),
        "a huge quantity": lambda: page.replace('value="2"', f'value="{"9" * (BIG // 2)}"', 1),
        "a huge currency": lambda: page.replace("USD", "U" * (BIG // 2), 1),
        "a huge line number": lambda: page.replace("&quot;1&quot;", "[" * (BIG // 2), 1),
    }


@pytest.mark.parametrize("name", list(_hostile()))
def test_hostile_pages_end_soon(name: str) -> None:
    text = _hostile()[name]()[:BIG]
    began = time.perf_counter()
    refusal(text)
    assert time.perf_counter() - began < 5


def test_refuses_a_text_over_the_limit_without_reading_it() -> None:
    assert refusal(html(TWO) + " " * BIG) == reader.TOO_LONG


@given(st.text(max_size=200), st.integers(0, 6000))
def test_any_text_in_a_page_is_read_or_refused(junk: str, at: int) -> None:
    text = html(TWO)
    try:
        read = read_page(text[:at] + junk + text[at:])
    except CartError:
        return
    assert money(read.subtotal) == TWO.sum()
