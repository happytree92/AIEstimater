"""Rows of a pasted cart on a quote (ADR-0049). Invented data only."""

from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from estimator.ingest.cart import Cart, CartError, read_page
from estimator.ingest.cart_text import read_text
from estimator.tools import cart_lines
from estimator.tools.cart_lines import SHIPPING, check_vehicle, may_be_twice, put_on, vehicle_of
from estimator.workspace.documents import Document, Entry
from estimator.workspace.vehicle import Car
from tests.cart_pages import TEN, Item, Page, copied, html

DAY = date(2030, 1, 2)
PADS = Item(price="40.00", quantity="2")
PUMP = Item("Cooling System : Water Pump", "MOCK", "WP77", "With Gasket", "80.00", "1", "15.00")


def read(*items: Item) -> Cart:
    return read_page(html(Page(items)))


def line(number: int, name: str, **more: object) -> Entry:
    values = {"line_id": f"L{number}", "kind": "part", "description": name, "taxable": True}
    return Entry.model_validate(values | more)


def quote(*lines: Entry) -> Document:
    return Document(vehicle="2015 Democar Roadster 5.0L", lines=lines)


def put(doc: Document, cart: Cart) -> tuple[Document, str]:
    after, notes = put_on(doc, cart, Decimal(25), DAY)
    return after, " ".join(notes)


@pytest.mark.parametrize("page", TEN, ids=lambda page: str(len(page.items)))
@pytest.mark.parametrize("way", ["page", "table", "plain"])
def test_every_row_arrives_once(page: Page, way: str) -> None:
    cart = read_page(html(page)) if way == "page" else read_text(copied(page, table=way == "table"))
    doc, _ = put(quote(), cart)
    parts = [one for one in doc.lines if one.kind == "part"]
    assert [(one.unit_cost, one.effective_quantity) for one in parts] == [
        (Decimal(item.price.replace(",", "")), Decimal(item.quantity)) for item in page.items
    ]
    assert all(one.markup_percent == 25 and one.usual_markup for one in parts)
    assert put(doc, cart)[0] is doc, "the same cart again changes nothing"
    # A link after a copy, or a copy after a link, is the same cart.
    assert put(doc, read_text(copied(page, table=False)))[0] is doc
    assert put(doc, read_page(html(page)))[0] is doc


def test_a_part_that_is_there_gets_the_cost() -> None:
    doc, said = put(quote(line(1, "Front brake pads", quantity=Decimal(1))), read(PADS))
    assert [one.description for one in doc.lines] == ["Front brake pads", SHIPPING]
    pads = doc.lines[0]
    assert (pads.code, pads.unit_cost, pads.quantity) == ("SB1234", Decimal(40), Decimal(2))
    assert "The quantity on line 1 was 1, now 2." in said


def test_the_owners_own_price_and_markup_stay() -> None:
    priced = line(1, "Brake pads", unit_price=Decimal(99), source="You wrote \u201c$99\u201d")
    doc, said = put(quote(priced), read(PADS))
    pads = doc.lines[0]
    assert (pads.unit_price, pads.unit_cost, pads.source) == (
        Decimal(99),
        Decimal(40),
        priced.source,
    )
    assert "Line 1 keeps your own selling price." in said
    marked = line(1, "Brake pads", unit_cost=Decimal(9), markup_percent=Decimal(60))
    assert put(quote(marked), read(PADS))[0].lines[0].markup_percent == 60


def test_a_markup_for_one_line_waits_for_the_cost_of_the_cart() -> None:
    own = {"percent": Decimal(10), "words": "10% markup on the pads"}
    pads = put(quote(line(1, "Brake pads", markup_said=own)), read(PADS))[0].tidied().lines[0]
    assert (pads.unit_cost, pads.markup_percent, pads.usual_markup) == (
        Decimal(40),
        Decimal(10),
        False,
    )
    assert pads.markup_said is not None


def test_a_row_that_fits_two_lines_gets_its_own() -> None:
    doc, _ = put(quote(line(1, "Brake pads"), line(2, "Brake pad")), read(PADS))
    assert [one.unit_cost for one in doc.lines] == [None, None, Decimal("40.00"), None]
    assert "Lines 1 and 3 may be the same part." in may_be_twice(doc)[0]
    rear = quote(line(1, "Rear brake pads"))
    assert put(rear, read(PADS))[0].lines[0].unit_cost is None, "the cart has the front ones"


def test_a_core_charge_has_no_markup_and_follows_its_part() -> None:
    doc, _ = put(quote(), read(PUMP))
    pump, core, shipping = doc.lines
    assert (core.kind, core.unit_price, core.markup_percent) == ("fee", Decimal(15), None)
    assert core.quantity == pump.quantity
    assert shipping.unit_price is None
    more = Item(PUMP.category, "MOCK", "WP77", "With Gasket", "85.00", "3", "15.00")
    doc, said = put(doc, read(more))
    assert [one.quantity for one in doc.lines] == [3, 3, 1]
    assert doc.lines[0].unit_cost == 85
    assert "was 1, now 3" in said


def test_a_part_that_left_the_cart_is_named_and_stays() -> None:
    doc, _ = put(quote(), read(PADS, PUMP))
    after, said = put(doc, read(PADS, Item(number="ZZ9", name="Other")))
    assert after.lines[1] == doc.lines[1]
    assert "Lines 2 and 3 are not in this cart" in said


def test_too_many_lines_add_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cart_lines, "MOST_LINES", 2)
    with pytest.raises(CartError, match="Nothing was added"):
        put(quote(line(1, "Oil")), read(PADS, PUMP))


def car(year: int, make: str, model: str, engine: str = "") -> Car:
    return Car(year=year, make=make, model=model, engine=engine)


@pytest.mark.parametrize(
    ("written", "want"),
    [
        ("2010 CHEVROLET CAMARO 6.2L V8", car(2010, "Chevrolet", "Camaro", "6.2L V8")),
        ("2008 ALFA ROMEO SPIDER 3.2L V6", car(2008, "Alfa Romeo", "Spider", "3.2L V6")),
        ("2012 FORD F-150 5.0L V8", car(2012, "Ford", "F-150", "5.0L V8")),
        ("CAMARO", None),
        ("", None),
    ],
)
def test_the_vehicle_of_a_cart(written: str, want: Car | None) -> None:
    assert vehicle_of(read(PADS).model_copy(update={"vehicle": written})) == want


SILVERADO = car(2012, "Chevrolet", "Silverado 1500", "5.3L V8")


@pytest.mark.parametrize(
    ("ours", "theirs", "text"),
    [
        (car(2012, "Chevy", "Silverado 1500", "5.3L"), SILVERADO, ""),
        (car(2012, "Chevy", "Silverado"), SILVERADO, "Check that they match"),
        (car(2012, "Chevy", "Silverado 1500", "6.2L"), SILVERADO, "Check that they match"),
        (None, SILVERADO, "I can't compare"),
        (SILVERADO, None, "I can't compare"),
    ],
)
def test_what_to_check_about_the_vehicle(ours: Car | None, theirs: Car | None, text: str) -> None:
    said = check_vehicle(ours, theirs, "2012 Chevy")
    assert text in said
    assert bool(said) is bool(text)


@pytest.mark.parametrize(
    "ours",
    [
        car(2011, "Chevrolet", "Silverado 1500", "5.3L"),
        car(2012, "Chevrolet", "Silverado 2500", "5.3L"),
        car(2011, "Chevrolet", "Silverado"),
        car(2012, "Chevrolet", "Tahoe"),
        car(2012, "Ford", "F-150"),
    ],
)
def test_a_cart_for_another_vehicle_is_refused(ours: Car) -> None:
    with pytest.raises(CartError, match="Nothing was added"):
        check_vehicle(ours, SILVERADO, ours.text())


def filters(part: str, *notes: str) -> Cart:
    return read(Item(f"Engine : {part}", "MOCK", "CF9", "", "12.00", "1", notes=notes))


@pytest.mark.parametrize(
    ("asked", "row"),
    [
        ("Engine air filter", filters("Cabin Air Filter")),
        ("Air filter", filters("Cabin Air Filter")),
        ("Camshaft position sensor", filters("Crankshaft Position Sensor")),
        ("Front brake pads", filters("Brake Pad", "With Sport Package", "Rear")),
    ],
)
def test_a_row_never_lands_on_another_part(asked: str, row: Cart) -> None:
    doc, _ = put(quote(line(1, asked)), row)
    assert doc.lines[0].unit_cost is None
    assert doc.lines[1].unit_cost == 12


@pytest.mark.parametrize(
    ("asked", "part"),
    [
        ("Pads", "Brake Pad"),
        ("Front brake rotors", "Rotor"),
        ("Water pump", "Water Pump"),
        ("Engine air filter", "Air Filter"),
    ],
)
def test_a_row_lands_on_the_part_that_was_asked_for(asked: str, part: str) -> None:
    assert put(quote(line(1, asked)), filters(part))[0].lines[0].unit_cost == 12


def test_an_own_price_for_another_quantity_is_asked_about() -> None:
    priced = line(1, "Pads", unit_price=Decimal(240), source="You wrote \u201c$240\u201d")
    assert "If it was for all of them, say the price again." in put(quote(priced), read(PADS))[1]


@pytest.mark.parametrize("own", [False, True])
def test_a_link_after_a_copy_doubles_nothing(own: bool) -> None:
    short = Item("Cooling System : Water Pump", "MOCK", "WP7", "", "80.00", "1", "15.00")
    page = Page((short,))
    doc, _ = put(quote(), read_text(copied(page, table=False)))
    if own:
        mine = {"unit_price": Decimal(130), "source": "You wrote \u201c$130\u201d"}
        priced = doc.lines[0].model_copy(update=mine)
        doc = doc.model_copy(update={"lines": (priced, *doc.lines[1:])})
    after, _ = put(doc, read_page(html(Page((replace(short, quantity="2"),)))))
    assert [one.kind for one in after.lines] == ["part", "fee", "fee"]
    assert [one.quantity for one in after.lines] == [2, 2, 1]
