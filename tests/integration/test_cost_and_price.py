"""The owner gives a selling price and a cost for the same part. Invented data only.

The price they said is the price the customer pays, whichever came first.
"""

import pytest

from tests.integration import test_quote_chat as chat
from tests.integration.test_quote_chat import Call, Shop, add, job, new
from tests.integration.test_workspace import API

shop = chat.shop


def price(words: str, meaning: str) -> Call:
    return "set_price", {"line": "L1", "words": words, "meaning": meaning}


SELL, COST = price("$450", "selling_price"), price("$285", "supplier_cost")


def saved(shop: Shop) -> dict[str, object]:
    (quote,) = shop.client.get(API + "/estimates").json()
    document = shop.client.get(f"{API}/estimates/{quote['id']}").json()["document"]
    return {key: document["lines"][0][key] for key in ("unit_price", "unit_cost", "markup_percent")}


@pytest.mark.parametrize("order", [[SELL, COST], [COST, SELL]], ids=["price first", "cost first"])
@pytest.mark.parametrize("messages", ["one message", "two messages"])
def test_the_owners_price_stays_whatever_the_cost(
    shop: Shop, order: list[Call], messages: str
) -> None:
    shop.say("Clutch kit, 2015 Mustang GT", [job(), add(new("part", "Clutch kit"))], "Added.")
    if messages == "one message":
        reply = shop.say("Sell the clutch kit at $450. It costs me $285.", order, "Both are in.")
    else:
        said = {"$450": "Sell the clutch kit at $450", "$285": "The clutch kit costs me $285"}
        for call in order:
            reply = shop.say(said[str(call[1]["words"])], [call], "Noted.")
    assert "| 1 | Clutch kit | 1 | $450.00 | $450.00 | You wrote" in reply
    assert "$356.25" not in reply
    assert "**Total $495.00**" in reply
    assert saved(shop) == {"unit_price": "450", "unit_cost": "285", "markup_percent": None}


def test_a_new_price_or_cost_replaces_the_old_one(shop: Shop) -> None:
    shop.say("Clutch kit, 2015 Mustang GT", [job(), add(new("part", "Clutch kit"))], "Added.")
    shop.say("The clutch kit costs me $285", [COST], "Noted.")
    reply = shop.say("The clutch kit costs me $300", [price("$300", "supplier_cost")], "Noted.")
    assert "$375.00" in reply, "cost plus 25 %, as before"
    shop.say("Sell the clutch kit at $450", [SELL], "Noted.")
    reply = shop.say("Sell the clutch kit at $475", [price("$475", "selling_price")], "Noted.")
    assert "| $475.00 | $475.00 |" in reply
    assert saved(shop) == {"unit_price": "475", "unit_cost": "300", "markup_percent": None}


def test_the_owners_cost_still_beats_the_parts_list(shop: Shop) -> None:
    """Only a price in the owner's own words stays. A listed one gives way, as before."""
    listed = add(new("part", "Clutch kit", part_id="7001"))
    shop.say("Clutch kit, 2015 Mustang GT", [job(), listed], "Added.")
    reply = shop.say("The clutch kit costs me $285", [COST], "Noted.")
    assert "| $356.25 | $356.25 | You wrote" in reply


def test_the_same_number_again_corrects_which_price_it_was(shop: Shop) -> None:
    shop.say("Clutch kit, 2015 Mustang GT", [job(), add(new("part", "Clutch kit"))], "Added.")
    reply = shop.say("Clutch kit is $285", [price("$285", "selling_price")], "Noted.")
    assert "| $285.00 | $285.00 |" in reply
    reply = shop.say("No, my cost for the clutch kit is $285", [COST], "Noted.")
    assert "| $356.25 | $356.25 |" in reply
    assert saved(shop) == {"unit_price": None, "unit_cost": "285", "markup_percent": "25"}


def test_a_dropped_price_can_be_given_up(shop: Shop) -> None:
    """The way back to cost plus markup that the tool's description names."""
    kit = add(new("part", "Clutch kit"))
    shop.say("Clutch kit, 2015 Mustang GT", [job(), kit], "Added.")
    shop.say("Sell the clutch kit at $450", [SELL], "Noted.")
    remove: Call = ("change_line", {"line": "L1", "action": "remove", "quantity": ""})
    again: Call = ("set_price", {"line": "L1", "words": "$285", "meaning": "supplier_cost"})
    reply = shop.say("Forget that. The clutch kit costs me $285", [remove, kit, again], "Done.")
    assert "| $356.25 | $356.25 |" in reply
