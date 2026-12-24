"""Which labor rows of an imported invoice lend their hours. A wrong number of hours looks right.

A shop also bills labor as one price: "Replace clutch, 1 x 1,100.00" is not one hour.
"""

import pytest

from tests.integration import test_quote_chat as chat
from tests.integration.test_past_invoices_in_quotes import (
    CLUTCH,
    MUSTANG,
    NO_HOURS,
    ask,
    billed,
    labor,
    load,
    newest,
)
from tests.integration.test_quote_chat import Shop
from tests.integration.test_suggested_quotes import row
from tests.integration.test_workspace import API
from tests.unit.test_quickbooks import Line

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


def test_without_a_rate_a_quantity_of_one_lends_nothing(shop: Shop) -> None:
    no_rate(shop)
    load(shop, billed("T-1", at("1", "100", "100"), **MUSTANG))
    assert NO_HOURS in row(ask(shop, CLUTCH), 1)
    load(shop, billed("T-2", at("11", "90", "990"), day="2026-03-05", **MUSTANG))
    assert "| 11 hr |" in row(ask(shop, CLUTCH), 1)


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
