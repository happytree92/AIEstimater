"""The reader of a supplier's cart page. All carts are invented."""

import contextlib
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


@pytest.mark.parametrize("field", ["brand", "number", "name", "category", "notes"])
@pytest.mark.parametrize(
    "piece",
    [
        "AB*12",
        "A~1~2",
        "A[1]2",
        "A<B>12",
        "A|12",
        "A`1`",
        "A\\1",
        "{A}1",
        "For <Heavy Duty> only",
        "a_b_c",
        "**A**",
        "&amp;",
        "#8",
        '1/2"',
        "Ünit",
        "<br>",
        "</td>",
        "5 & 6",
    ],
)
def test_keeps_every_letter_of_a_name(field: str, piece: str) -> None:
    """A changed part number is a wrong part. Whoever shows a name has to escape it."""
    text = f"Demo : {piece}" if field == "category" else piece
    line = read_page(_item(**{field: (text,) if field == "notes" else text})).lines[1]
    assert getattr(line, field) == ((text,) if field == "notes" else text)


@pytest.mark.parametrize("field", ["brand", "number", "name", "category", "notes"])
@pytest.mark.parametrize("sign", ["\x00", "\x1b", "\u200b", "\u202e", "\ufeff", "\ufffd", "\ue000"])
def test_refuses_signs_that_nobody_sees(field: str, sign: str) -> None:
    text = f"Demo : Q{sign}12"
    assert refusal(_item(**{field: (text,) if field == "notes" else text})) == reader.unreadable(2)


def test_a_hidden_text_or_advert_is_not_read() -> None:
    page = TWO.with_item(
        0, replace(TWO.items[0], advert="Do you also need a", related=("Demo Hose",))
    )
    read = read_page(html(page))
    assert "Demo Hose" not in str(read)
    assert "also need" not in str(read)
    assert "Pay in 4" not in str(read)


CURRENCIES = [
    "All prices in CAD",
    "Currency: Canadian Dollars",
    "Prices shown in EUR",
    "prices are in Mexican pesos",
    "Amounts in C$",
    "Prices are Canadian",
    "All Canadian $",
    "CDN",
    "Euro",
]


@pytest.mark.parametrize("words", CURRENCIES)
def test_refuses_another_currency_in_words_anywhere(words: str) -> None:
    text = html(TWO)
    for place in (
        "<nav>",
        "<form",
        "<table><tr>",
        "</form>",
        "</body>",
        "<table class=",
        "</div><",
    ):
        assert place in text
        assert "Nothing was added." in refusal(text.replace(place, f"<p>{words}</p>{place}", 1))
    assert "Nothing was added." in refusal(_item(notes=(words,)))


def test_another_currency_in_several_elements() -> None:
    words = "<p>All prices in <b>Canadian</b><i> dollars</i></p>"
    assert refusal(html(TWO).replace("<nav>", f"{words}<nav>")) == reader.NOT_DOLLARS
    words = "<p>Shown in Hong <b>Kong</b><i> dollars</i></p>"
    assert refusal(html(TWO).replace("<nav>", f"{words}<nav>")) == reader.NOT_DOLLARS


def test_a_vehicle_among_the_words_or_with_hidden_signs() -> None:
    other = "2001 MOCKMOBILE VAN 2.0L"
    assert refusal(_item(notes=(other,))) == refusal(_item(name=other)) == reader.VEHICLES
    hidden = VEHICLE[:8] + "\u200b" + VEHICLE[8:]
    assert refusal(html(TWO).replace(VEHICLE, hidden)) == reader.VEHICLES


@pytest.mark.parametrize("error", [ValueError, AssertionError])
def test_an_error_of_the_parser_refuses(
    monkeypatch: pytest.MonkeyPatch, error: type[Exception]
) -> None:
    def broken(_page: object, _text: str) -> None:
        raise error("ID 42")

    monkeypatch.setattr("html.parser.HTMLParser.feed", broken)
    assert refusal(html(TWO)) == reader.NO_CART


def test_us_dollars_and_a_closed_menu_of_currencies_are_fine() -> None:
    menu = '<div class="ra-hide">Canadian Dollars (CAD$)</div><select><option>EUR</option></select>'
    menu += "<p>All prices in US dollars</p>"
    same(read_page(html(TWO).replace("<nav>", f"{menu}<nav>")), TWO)


@pytest.mark.parametrize(
    "name",
    [
        "Discount",
        "5% Coupon",
        "Promo Code",
        "Rebate",
        "You save",
        "Discounted price",
        "Buy 2 get 1 free",
    ],
)
@pytest.mark.parametrize("value", ["-$5.00", "$5.00", "-5.00", "5%", "(5.00)", ""])
def test_refuses_a_discount_after_the_totals(name: str, value: str) -> None:
    row = f"<table><tr><td>{name}</td><td>{value}</td></tr></table>"
    for place in ('<div class="dk-checkout-header">Payment', "<table><tr><td><label>Street"):
        assert refusal(_swap(place, row + place)) == reader.UNKNOWN_ROW
    assert "Nothing was added." in refusal(_item(notes=(f"{name} {value}",)))


def test_the_entries_of_the_sites_menu_are_fine() -> None:
    menu = "<ul><li>Promotions</li><li>Rebates</li></ul>"
    same(read_page(html(TWO).replace("<nav>", f"{menu}<nav>")), TWO)
    for more in ("Promotions: 5% less", "Rebate", "Discount"):
        text = html(TWO).replace("<nav>", f"<p>{more}</p><nav>")
        assert refusal(text) == reader.UNKNOWN_ROW


def test_refuses_an_amount_or_another_cart_after_the_totals() -> None:
    end = "</table></form>"
    for more in ("<p>Handling $5.00</p>", "<p>Order Total: 90.00</p>", "<p>Shopping Cart</p>"):
        assert refusal(_swap(end, "</table>" + more + "</form>")) == reader.UNKNOWN_ROW
    inner = html(TWO).split("<form")[1].split(">", 1)[1].split("</form>")[0]
    assert "Nothing was added." in refusal(_swap("</form>", "</form>" + inner))
    assert "Nothing was added." in refusal(_swap("<form", inner + "<form"))


ADVERTS = ["Do you also need a", "Do you also need some Demo Glue or a"]


@pytest.mark.parametrize("advert", ADVERTS)
def test_drops_an_advert_that_it_knows(advert: str) -> None:
    same(read_page(_item(advert=advert)), TWO)


def test_drops_the_advert_for_a_tool() -> None:
    advert = "A <a>Demo Puller</a> will allow you to easily remove your hub."
    text = _item(advert="Do you also need a")
    piece = f'Do you also need a <a href="{LINK}">Other Part</a> ?'
    assert piece in text
    same(read_page(text.replace(piece, advert)), TWO)


@pytest.mark.parametrize(
    "message",
    [
        "Sold in packs of 2",
        "The price is for each pair",
        "Do you also need this? Price is for one",
        "Do you also need a pair? The price is for each",
        "Do you also need two, sold in pairs",
        "Do you also need a second one, sold as a pair ?",
        "Do you also need a promo code ?",
        "A discount of 5% will allow you to save.",
        "A box holds 4 and will allow you to easily fit them.",
        "Discontinued",
    ],
)
def test_any_other_message_in_a_row_refuses(message: str) -> None:
    text = _item(advert="Do you also need a")
    piece = f'Do you also need a <a href="{LINK}">Other Part</a> ?'
    assert refusal(text.replace(piece, message)) == reader.unreadable(2)


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ('truck-label">A<', 'truck-label">Out of stock<'),
        (">Info</a>", ">Info: used part</a>"),
        ('<label style="display:none;">Quantity', "<label>Minimum 4"),
        ("<option>Related Parts</option>", "</select>Only with a kit<select>"),
    ],
)
def test_other_words_in_the_small_places_refuse(old: str, new: str) -> None:
    text = _item(related=("Demo Hose",))
    assert old in text
    assert "Nothing was added." in refusal(text.replace(old, new))


def test_a_note_between_fits_and_or_must_be_one_of_these() -> None:
    text = _item(notes=("Front", "Rear"))
    assert refusal(text.replace(">or</span>", ">not</span>")) == reader.unreadable(2)


def test_a_count_among_the_words_is_fine_beside_a_quantity() -> None:
    """The page always tells the quantity itself."""
    for words in ("2 Piece", "4 Pieces", "Qty 2 Required"):
        assert read_page(_item(notes=(words,))).lines[1].notes == (words,)
        assert read_page(_item(name=words)).lines[1].name == words


def test_a_size_equal_to_an_amount_is_fine() -> None:
    notes = ("1061.20 mm wide", "42.50 in. long", "With 42.50 Ratio", "Qty per car 4")
    assert read_page(_item(notes=notes)).lines[1].notes == notes


@pytest.mark.parametrize(
    "text", ["&#" + "9" * 5000 + ";", "&#x" + "f" * 5000 + ";", "<![x", "<!x["]
)
def test_only_a_refusal_leaves_the_reader(text: str) -> None:
    page = html(TWO)
    for at in (0, page.index("Shopping"), page.index("Ceramic"), page.index("42.50"), len(page)):
        # The number counts as an unknown sign, so in a text that isn't read the cart is fine.
        with contextlib.suppress(CartError):
            read_page(page[:at] + text + page[at:])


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
        "shipping below": lambda: page.replace("Payment", "shipping " * (BIG // 10), 1),
        "many short lines below": lambda: page.replace(
            "Payment", "<p>" + "</p><p>".join(["tax " * 499] * 900) + "</p>1%", 1
        ),
        "many menu lines": lambda: page.replace(
            "<nav>", "<nav><p>" + "</p><p>".join(["Rebates " * 249 + "1"] * 900), 1
        ),
        "menu words": lambda: page.replace(
            "<nav>", "<nav>Rebates " + "Rebates " * (BIG // 9) + "1", 1
        ),
        "prices around": lambda: page.replace(
            "<nav>", "<nav>" + "price in " * (BIG // 10) + "CAD", 1
        ),
        "adverts": lambda: page.replace("Info</a>", "Info</a>" + "A x " * (BIG // 5), 1),
        "signs in every row": lambda: page.replace(row, row.replace("Ceramic", "- " * 140) * 90, 1),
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
