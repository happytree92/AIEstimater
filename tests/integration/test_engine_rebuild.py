"""A whole big job in one chat, as in the testing kit of 0.15.0. Invented data only.

The shop charges $120 an hour, 6 % tax and 25 % markup.
"""

from typing import Any

import pytest

from tests.integration import test_similar_jobs as similar
from tests.integration.test_look_up import RATES
from tests.integration.test_quote_chat import Call, add, new
from tests.integration.test_similar_jobs import Garage, job, labor, newest, start, tell
from tests.integration.test_suggested_quotes import accept, export, row, try_export
from tests.integration.test_workspace import API

shop = similar.shop

SILVERADO = {"year": "2008", "make": "Chevrolet", "model": "Silverado", "engine": "5.3"}
LINES = (
    "Rebuild the 5.3 in a 2008 Silverado. Just a gasket set, 8 pistons, the machine shop, "
    "18 hours out and in, 14 to assemble"
)
PRICES = (
    "gasket set costs me 210, pistons cost me 45 each, machine shop charges me 1400 "
    "with 10% markup on the machine shop"
)


def price(line: str, words: str, meaning: str) -> Call:
    return "set_price", {"line": line, "words": words, "meaning": meaning}


def change(line: str, action: str) -> Call:
    return "change_line", {"line": line, "action": action, "quantity": ""}


@pytest.fixture
def garage(shop: Garage) -> Garage:
    body = RATES | {"hourly_rate": "120", "tax_percent": "6", "markup_percent": "25"}
    shop.client.put(API + "/settings", json=body).raise_for_status()
    return shop


def test_a_rebuild_from_the_first_message_to_two_versions(garage: Garage) -> None:
    shop = garage
    start(
        shop,
        LINES,
        [
            job(SILVERADO, "Rebuild the 5.3", customer="Demo Customer"),
            add(
                new("part", "Gasket set"),
                new("part", "Pistons", "8"),
                new("service", "Machine shop"),
                labor("Engine out and in", hours_words="18 hours out and in"),
                labor("Assemble engine", hours_words="14 to assemble"),
            ),
        ],
    )
    reply = tell(
        shop,
        PRICES,
        [
            price("L1", "gasket set costs me 210", "supplier_cost"),
            price("L2", "pistons cost me 45 each", "supplier_cost"),
            price("L3", "machine shop charges me 1400", "supplier_cost"),
            (
                "set_rate",
                {"which": "markup", "line": "L3", "words": "10% markup on the machine shop"},
            ),
        ],
    )
    # 262.50 + 8 x 56.25 + 1540.00 + 32 x 120.00 = 6092.50. Tax 365.55.
    assert "$262.50" in row(reply, 1)
    assert "$450.00" in row(reply, 2)
    assert "$1,540.00" in row(reply, 3)
    assert "**Total $6,458.05**" in reply

    said = "put it in sections: parts, machine shop and labor"
    reply = tell(
        shop,
        said,
        [
            ("set_section", {"lines": ["L1", "L2"], "section": "Parts"}),
            ("set_section", {"lines": ["L3"], "section": "Machine shop"}),
            ("set_section", {"lines": ["L4", "L5"], "section": "Labor"}),
        ],
    )
    for subtotal in ("$712.50", "$1,540.00", "$3,840.00", "**Total $6,458.05**"):
        assert subtotal in reply

    said = "if the crank is bad he needs a crankshaft, 380 to the customer"
    reply = tell(
        shop,
        said,
        [
            add(dict[str, Any](new("part", "Crankshaft"), if_needed=True, section="Parts")),
            price("L6", "crankshaft, 380 to the customer", "selling_price"),
        ],
    )
    assert "$380.00" in reply
    assert "**Total $6,458.05**" in reply

    said = "his budget is 7 grand"
    reply = tell(shop, said, [("set_budget", {"words": said})])
    assert "**Budget $7,000.00.** $541.95 left." in reply
    reply = tell(shop, "looks good", [accept("looks good")])
    first = newest(shop)
    pdf = export(first)
    assert "$6,458.05" in pdf
    assert "If needed, not in the total" in pdf
    assert "budget" not in pdf.lower()

    # 6472.50 + 388.35 = 6860.85
    reply = tell(shop, "the crank is bad, include the crankshaft", [change("L6", "include")])
    assert "**Total $6,860.85**" in reply
    assert "$139.15 left" in reply
    assert try_export(first).status_code == 409
    tell(shop, "looks good", [accept("looks good")])

    # 6022.50 + 361.35 = 6383.85
    said = "make a second version without the pistons"
    reply = tell(
        shop, said, [("copy_quote", {"version": "Without pistons"}), change("L2", "remove")]
    )
    assert "**Total $6,383.85**" in reply
    assert "**Not accepted yet.**" in reply
    assert newest(shop).number != first.number
    assert "$6,860.85" in export(first)
