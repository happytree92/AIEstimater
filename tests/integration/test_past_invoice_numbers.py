"""Part numbers on imported invoices that an attack with 300 invented invoices found unclear.

Money that looks right and belongs to another part is worse than a question.
"""

from datetime import date, timedelta

import pytest

from tests.integration import test_quote_chat as chat
from tests.integration.test_past_invoices_in_quotes import (
    BEARING,
    MUSTANG,
    NO_PRICE,
    PAIR,
    PIN,
    agreed,
    ask,
    billed,
    clutch,
    load,
    named,
    source,
)
from tests.integration.test_quote_chat import Shop, new, past_clutch_job
from tests.integration.test_suggested_quotes import row
from tests.integration.test_workspace import API

shop = chat.shop

REPLACES = ("PB-77", "Pilot bearing, replaces PB-76", "1", "31.00", "31.00")


def test_a_part_never_gets_the_price_of_the_one_it_replaces(shop: Shop) -> None:
    """The old part was sold later, for less."""
    load(
        shop,
        billed("T-1", REPLACES, **MUSTANG),
        billed("T-2", ("PB-76", "Pilot bearing", "1", "19.00", "19.00"), day="2026-03-05"),
    )
    reply = ask(shop, BEARING)
    assert "| $31.00 | $31.00 |" in row(reply, 1)
    assert source(reply, 1) == named("T-1")


def test_the_parts_list_is_not_asked_for_the_part_it_replaces(shop: Shop) -> None:
    listed = "QuickBooks Item ID,Item Name,Description,Sales Price,Taxable\n"
    listed += "9001,PB-76,Pilot bearing,19.00,Yes\n"
    body = {"content": listed, "confirm": True}
    shop.client.post(API + "/inventory", json=body).raise_for_status()
    load(shop, billed("T-1", REPLACES, **MUSTANG))
    assert "(PB-77) | 1 | $31.00 | $31.00 |" in row(ask(shop, BEARING), 1)


@pytest.mark.parametrize("text", ["", "spx-9"], ids=["empty", "the number again"])
def test_a_row_without_a_name_may_be_a_set(shop: Shop, text: str) -> None:
    """Nobody can tell from it whether 48.00 was for one plug or for eight."""
    load(shop, billed("T-1", ("SPX-9", text, "1", "48.00", "48.00")))
    one, eight = (new("part", "SPX-9", count) for count in ("1", "8"))
    reply = ask(shop, one, eight, new("part", "Spark plug SPX-9"))
    assert "| $48.00 | $48.00 |" in row(reply, 1)
    assert NO_PRICE in row(reply, 2)
    assert NO_PRICE in row(reply, 3), "the invoice doesn't say that it is a spark plug"


def test_a_name_that_grows_when_it_is_cleaned_does_not_stop_the_line(shop: Shop) -> None:
    text = "Pilot bearing" + " @" * 240
    load(shop, billed("T-1", ("PB-77", text, "1", "23.00", "23.00")))
    assert "| $23.00 | $23.00 |" in row(ask(shop, BEARING), 1)


def test_a_copy_stays_out_when_the_invoice_of_the_pair_is_left_out(shop: Shop) -> None:
    """The pair has the invoice 7 already, and T-2 says the same as that one."""
    imports = load(shop, clutch("I-7"), clutch("T-2"))
    past_clutch_job(shop, "7")
    imports.leave_out("I-7")
    assert agreed(shop) == (PAIR, 1)


def test_thousands_of_parts_on_the_same_model_are_no_problem(shop: Shop) -> None:
    """More part numbers than one statement can hold as single values."""
    start = date(2020, 1, 1)
    invoices = []
    for n in range(80):
        lines = [(f"QVX-{n}-{k}", "Gasket", "1", "5.00", "5.00") for k in range(450)]
        day = (start + timedelta(days=n)).isoformat()
        invoices.append(billed(f"T-{n}", *lines, day=day, **MUSTANG))
    load(shop, *invoices)
    assert "| $5.00 | $5.00 |" in row(ask(shop, new("part", "Gasket QVX-7-7")), 1)


@pytest.mark.parametrize("line", [BEARING, PIN], ids=["by number", "by name"])
@pytest.mark.parametrize("price", ["31.00", "0.00"])
def test_another_name_for_the_same_number_is_asked_about(
    shop: Shop, line: dict[str, str], price: str
) -> None:
    """The older 23.00 would look right. As for a pair of PDFs, see `test_own_part_number.py`."""
    renamed = ("PB-77", "Input shaft brg", "1", price, price)
    old = ("PB-77", "Pilot bearing", "1", "23.00", "23.00")
    load(shop, billed("T-1", old, **MUSTANG))
    assert "| $23.00 | $23.00 |" in row(ask(shop, line), 1)
    load(shop, billed("T-2", renamed, ("Belt", "", "1", "9", "9"), day="2026-03-05"))
    assert NO_PRICE in row(ask(shop, line), 1)


def test_a_line_that_names_two_numbers_hides_no_other_line(shop: Shop) -> None:
    fork = ("QVX-9", "Clutch fork", "1", "57.00", "57.00")
    load(shop, billed("T-1", REPLACES, fork))
    names = "Pilot bearing PB-77, replaces PB-76", "Pilot bearing PB-77 PB-76", "Clutch fork QVX-9"
    reply = ask(shop, *(new("part", name) for name in names))
    assert "| $31.00 | $31.00 |" in row(reply, 1), "the invoice has the second number there too"
    assert NO_PRICE in row(reply, 2), "either could be the part's own"
    assert "| $57.00 | $57.00 |" in row(reply, 3)


def test_a_number_of_another_part_in_the_line_lends_no_price(shop: Shop) -> None:
    pads = ("BP-501", "Brake pads", "1", "89.00", "89.00")
    clips = ("CL-9", "Clips, fits BP-777", "1", "14.00", "14.00")
    load(shop, billed("T-1", pads, clips, **MUSTANG))
    names = "Pad clips, fits BP-501", "Brake pads BP-777", "Brake pads BP-501"
    reply = ask(shop, *(new("part", name) for name in names))
    assert NO_PRICE in row(reply, 1)
    assert NO_PRICE in row(reply, 2), "the number stands in the name of the clips"
    assert "| $89.00 | $89.00 |" in row(reply, 3)


@pytest.mark.parametrize("item", ["Oil", "MO-1", "5W-30"])
def test_oil_of_another_grade_lends_no_price(shop: Shop, item: str) -> None:
    load(shop, billed("T-1", (item, "Engine oil 5W-30", "6", "9.00", "54.00"), **MUSTANG))
    names = "Engine oil 0W-20", "Engine oil 0W-20 MO-1", "Engine oil 5W-30"
    reply = ask(shop, *(new("part", name) for name in names))
    assert NO_PRICE in row(reply, 1)
    assert NO_PRICE in row(reply, 2)
    assert "| $9.00 | $9.00 |" in row(reply, 3)
