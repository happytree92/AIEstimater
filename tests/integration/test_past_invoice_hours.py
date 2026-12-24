"""Which labor rows of an imported invoice lend their hours. A wrong number of hours looks right.

A shop also bills labor as one price: "Replace clutch, 1 x 1,100.00" is not one hour.
"""

import pytest

from tests.integration import test_quote_chat as chat
from tests.integration.test_past_invoices_in_quotes import (
    BEARING,
    CLUTCH,
    MUSTANG,
    NO_HOURS,
    ask,
    bearing,
    billed,
    labor,
    load,
    newest,
)
from tests.integration.test_quote_chat import CAR, Shop
from tests.integration.test_suggested_quotes import row
from tests.integration.test_workspace import API
from tests.unit.test_quickbooks import Cells, Line

shop = chat.shop  # labor is 100.00 an hour


def at(hours: str, rate: str, amount: str) -> Line:
    return "Labor", "Replace clutch", hours, rate, amount


def no_rate(shop: Shop) -> None:
    values = {"hourly_rate": None, "tax_percent": "10", "markup_percent": "25"}
    shop.client.put(API + "/settings", json=values).raise_for_status()


@pytest.mark.parametrize(
    "line",
    [
        pytest.param(at("1", "1100", "1100"), id="one price"),
        pytest.param(at("2", "600", "1200"), id="two prices"),
        pytest.param(at("11", "150.01", "1650.11"), id="too high"),
        pytest.param(at("11", "49.99", "549.89"), id="too low"),
    ],
)
def test_a_price_for_the_job_is_no_number_of_hours(shop: Shop, line: Line) -> None:
    load(shop, billed("T-1", line, **MUSTANG))
    assert NO_HOURS in row(ask(shop, CLUTCH), 1)


@pytest.mark.parametrize(
    ("line", "hours"),
    [
        pytest.param(at("1", "100", "100"), "1", id="one hour"),
        pytest.param(at("11", "60", "660"), "11", id="an older rate"),
        pytest.param(at("11", "50", "550"), "11", id="half"),
        pytest.param(at("11", "150", "1650"), "11", id="one and a half"),
    ],
)
def test_hours_near_the_rate_of_the_shop_count(shop: Shop, line: Line, hours: str) -> None:
    """The quote has the rate of today."""
    load(shop, billed("T-1", line, **MUSTANG))
    assert f"| {hours} hr | $100.00/hr |" in row(ask(shop, CLUTCH), 1)


@pytest.mark.parametrize("line", [at("1", "100", "100"), at("2", "600", "1200"), labor("11")])
def test_without_a_rate_in_the_settings_no_row_lends_hours(shop: Shop, line: Line) -> None:
    """Nothing says then whether a rate is for an hour or for the job."""
    no_rate(shop)
    load(shop, billed("T-1", line, **MUSTANG))
    assert NO_HOURS in row(ask(shop, CLUTCH), 1)


def test_a_price_for_the_job_does_not_change_the_middle(shop: Shop) -> None:
    """One and eleven hours would make six."""
    flat = billed("T-1", at("1", "1100", "1100"), day="2026-03-05", **MUSTANG)
    load(shop, flat, billed("T-2", labor("11"), **MUSTANG))
    assert "| 11 hr |" in row(ask(shop, CLUTCH), 1)
    (line,) = newest(shop).saved()["document"]["lines"]
    assert line["suggested"]["jobs"] == 1


def test_a_price_for_the_job_is_still_a_second_labor_row(shop: Shop) -> None:
    """What the 11 hours were for is not clear then."""
    price = ("Labor", "Fit flywheel", "1", "400", "400")
    load(shop, billed("T-1", labor("11"), price, **MUSTANG))
    assert NO_HOURS in row(ask(shop, CLUTCH), 1)


ELEVEN = labor("11", "Clutch")


def noted(*notes: str, line: Line = ELEVEN) -> list[Cells]:
    """An invoice with this line, and these rows without numbers."""
    found = billed("T-1", line, **MUSTANG)
    empty = dict.fromkeys(("product_service", "quantity", "rate", "amount"), "")
    rows = [
        found[0] | empty | {"description": note, "line_number": str(9 + place)}
        for place, note in enumerate(notes)
    ]
    return [*found, *rows]


@pytest.mark.parametrize(
    "note",
    [
        "Replace clutch and flywheel",
        "Flywheel",
        "Front and rear",
        "Both sides",
        "Clutches",
        "Clutch, customer waits",
    ],
)
def test_notes_that_name_more_than_the_labor_row_lend_no_hours(shop: Shop, note: str) -> None:
    load(shop, noted("Replace clutch", note))
    assert NO_HOURS in row(ask(shop, CLUTCH), 1)


def test_a_note_does_not_name_the_work_alone(shop: Shop) -> None:
    load(shop, noted("Replace clutch", line=labor("11", "")))
    assert NO_HOURS in row(ask(shop, CLUTCH), 1)


def test_notes_that_say_the_same_change_nothing(shop: Shop) -> None:
    load(shop, noted("Replaced the clutch", "Labor", f"{CAR} clutch"))
    assert "| 11 hr |" in row(ask(shop, CLUTCH), 1)


def test_notes_do_not_change_a_price(shop: Shop) -> None:
    load(shop, noted("Flywheel", line=bearing("23.00")))
    assert "| $23.00 | $23.00 |" in row(ask(shop, BEARING), 1)
