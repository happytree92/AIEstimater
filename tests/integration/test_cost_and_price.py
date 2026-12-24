"""The owner gives a selling price and a cost for the same part. Invented data only.

The price they said is the price the customer pays, whichever came first.
"""

import pytest

from tests.integration import test_quote_chat as chat
from tests.integration.test_quote_chat import Call, Shop, add, job, new, noting
from tests.integration.test_workspace import API

shop = chat.shop


def price(words: str, meaning: str) -> Call:
    return "set_price", {"line": "L1", "words": words, "meaning": meaning}


SELL, COST = price("$450", "selling_price"), price("$285", "supplier_cost")


OPEN = {"unit_price": None, "unit_cost": None, "markup_percent": None}


def saved(shop: Shop) -> dict[str, object]:
    (quote,) = shop.client.get(API + "/estimates").json()
    document = shop.client.get(f"{API}/estimates/{quote['id']}").json()["document"]
    return {key: document["lines"][0][key] for key in ("unit_price", "unit_cost", "markup_percent")}


def type_price(shop: Shop, value: str, **extra: str) -> None:
    """The way the workspace page does it: a typed price has no source."""
    path = f"{API}/estimates/{shop.client.get(API + '/estimates').json()[0]['id']}"
    opened = shop.client.get(path).json()
    opened["document"]["lines"][0]["unit_price"] = value
    opened["document"]["lines"][0].pop("source", None)
    opened["document"]["lines"][0].update(extra)
    body = {"generation": opened["generation"], "document": opened["document"]}
    shop.client.put(path, json=body).raise_for_status()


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


def test_selling_at_cost_is_the_same_in_either_order(shop: Shop) -> None:
    for number, order in enumerate([["selling_price", "supplier_cost"]] * 2):
        meanings = order if number else order[::-1]
        words = {"selling_price": "at $285", "supplier_cost": "me $285"}
        shop.history.clear()
        reply = shop.say(
            "Sell the clutch kit at $285. It costs me $285.",
            [job(), add(new("part", "Clutch kit"))],
            [price(words[meaning], meaning) for meaning in meanings],
            "Both are in.",
            chat=f"chat-{number}",
        )
        assert "| $285.00 | $285.00 |" in reply, meanings


@pytest.mark.parametrize(
    ("answer", "words", "meaning", "charged"),
    [
        ("Charge the cost plus markup", "$300", "cost_plus_markup", "$375.00"),
        ("Sell it at $285", "$285", "selling_price", "$285.00"),
    ],
)
def test_the_app_asks_when_it_is_not_clear_which_number_is_which(
    shop: Shop, answer: str, words: str, meaning: str, charged: str
) -> None:
    """ "The kit is $285" could have been the cost. Charging it could be below cost."""
    shop.say("Clutch kit, 2015 Mustang GT", [job(), add(new("part", "Clutch kit"))], "Added.")
    shop.say("Clutch kit is $285", [price("$285", "selling_price")], "Noted.")
    asked: list[dict[str, object]] = []
    shop.say(
        "My cost for the clutch kit is $300",
        [price("$300", "supplier_cost")],
        noting(asked, "Which should I charge?"),
    )
    assert "Ask which to charge" in str(asked[0]["error"])
    assert saved(shop) == OPEN, "whatever is refused holds the line"
    reply = shop.say(answer, [price(words, meaning)], "Done.")
    assert f"| {charged} | {charged} |" in reply


def test_a_cost_that_is_not_below_the_price_is_asked_about(shop: Shop) -> None:
    """ "They sell it at $285" was not the owner's price. Nobody wants to sell below cost."""
    shop.say("Clutch kit, 2015 Mustang GT", [job(), add(new("part", "Clutch kit"))], "Added.")
    shop.say("They sell the clutch kit at $285", [price("$285", "selling_price")], "Noted.")
    for cost in ("$285", "$300"):
        asked: list[dict[str, object]] = []
        words = f"My cost for the clutch kit is {cost}"
        shop.say(words, [price(cost, "supplier_cost")], noting(asked, "Which should I charge?"))
        assert "Ask which to charge" in str(asked[0]["error"])
    reply = shop.say("The cost plus markup", [price("$300", "cost_plus_markup")], "Done.")
    assert "| $375.00 | $375.00 |" in reply


def test_the_assistant_cannot_drop_a_price_from_the_same_message(shop: Shop) -> None:
    shop.say("Clutch kit, 2015 Mustang GT", [job(), add(new("part", "Clutch kit"))], "Added.")
    refused: list[dict[str, object]] = []
    reply = shop.say(
        "Sell the clutch kit at $450. It costs me $285.",
        [SELL],
        [price("$285", "cost_plus_markup")],
        noting(refused, "Noted."),
    )
    assert "so it stays" in str(refused[0]["error"])
    assert "**Total $495.00**" in reply


def test_a_price_typed_in_the_workspace_is_not_dropped(shop: Shop) -> None:
    """It is the owner's own, so a cost in the chat only goes beside it."""
    shop.say("Clutch kit, 2015 Mustang GT", [job(), add(new("part", "Clutch kit"))], "Added.")
    type_price(shop, "450")
    shop.say("The clutch kit costs me $285", [COST], "Noted.")
    assert saved(shop) == {"unit_price": "450", "unit_cost": "285", "markup_percent": None}
    reply = shop.say("Sell the clutch kit at $450", [SELL], "Noted.")
    assert "**Total $495.00**" in reply


def test_a_cost_beside_a_price_cannot_price_another_line(shop: Shop) -> None:
    lines = add(new("part", "Clutch kit"), new("part", "Flywheel"))
    shop.say("Clutch kit and flywheel, 2015 Mustang GT", [job(), lines], "Added.")
    asked: list[dict[str, object]] = []
    other: Call = ("set_price", {"line": "L2", "words": "$285", "meaning": "supplier_cost"})
    reply = shop.say(
        "Sell the clutch kit at $450. It costs me $285.",
        [SELL, COST],
        [other],
        noting(asked, "What does the flywheel cost?"),
    )
    assert "error" in asked[0]
    assert "| 2 | Flywheel | 1 |  | **needs your price** |" in reply


def test_a_new_quantity_asks_for_the_price_again(shop: Shop) -> None:
    """The cost was for each, the price wasn't. $450 must not become $900."""
    shop.say("Clutch kit, 2015 Mustang GT", [job(), add(new("part", "Clutch kit"))], "Added.")
    shop.say("Sell the clutch kit at $450", [SELL], "Noted.")
    shop.say("The clutch kit costs me $285 each", [price("$285 each", "supplier_cost")], "Noted.")
    two: Call = ("change_line", {"line": "L1", "action": "set_quantity", "quantity": "2"})
    assert "**needs your price**" in shop.say("Make it 2 clutch kits", [two], "What for each?")


# --- A selling price that the app can't read -------------------------------------------

UNCLEAR = price("four fifty", "selling_price")  # $450, or $4.50 for each of something small
UNREAD = [
    "Sell the clutch kit for four fifty, it costs me $285",
    "The customer pays four fifty for the clutch kit, it costs me $285",
    "It costs me $285, charge them four fifty",
    "For the clutch kit charge four fifty, it costs me $285",
    "They pay four fifty for the clutch kit, it costs me $285",
    "Clutch kit: they pay four fifty, I pay $285",
    "They pay me four fifty for the clutch kit, it costs me $285",
    "Sell the clutch kit for four fifty and it costs me $285",
]


@pytest.mark.parametrize("message", UNREAD)
@pytest.mark.parametrize(
    "order", [[UNCLEAR, COST], [COST, UNCLEAR]], ids=["price first", "cost first"]
)
@pytest.mark.parametrize("steps", ["one step", "two steps"])
def test_a_price_that_was_not_read_leaves_the_line_open(
    shop: Shop, message: str, order: list[Call], steps: str
) -> None:
    """The quote must never look finished at another price than the owner's."""
    shop.say("Clutch kit, 2015 Mustang GT", [job(), add(new("part", "Clutch kit"))], "Added.")
    calls = [order] if steps == "one step" else [[call] for call in order]
    reply = shop.say(message, *calls, "What do you want to charge for the clutch kit?")
    assert "356.25" not in reply
    assert saved(shop) == OPEN
    reply = shop.say("Sell the clutch kit at $450", [SELL], "Noted.")
    assert "**Total $495.00**" in reply


def test_a_total_for_several_is_not_replaced_by_the_cost(shop: Shop) -> None:
    plugs = add(new("part", "Spark plugs", "4"))
    shop.say("4 spark plugs, 2015 Mustang GT", [job(), plugs], "Added.")
    calls = [price("$48", "selling_price"), price("$9 each", "supplier_cost")]
    shop.say("Sell the plugs at $48, they cost me $9 each", calls, "Is that for all four?")
    assert saved(shop) == OPEN


def test_the_assistant_can_correct_its_own_mistake(shop: Shop) -> None:
    """It took a cost for a selling price, was refused, and tries again with the same number."""
    shop.say("Clutch kit, 2015 Mustang GT", [job(), add(new("part", "Clutch kit"))], "Added.")
    wrong = price("$285", "selling_price")
    reply = shop.say("The clutch kit costs me $285", [wrong], [COST], "Noted.")
    assert "| $356.25 | $356.25 |" in reply
    # Too many words at first, then the right ones.
    long = price("Sell the clutch kit at $450. It costs me $285", "selling_price")
    reply = shop.say("Sell the clutch kit at $450. It costs me $285.", [long], [SELL, COST], "OK.")
    assert "**Total $495.00**" in reply


@pytest.mark.parametrize("before", ["a cost", "the parts list"])
def test_no_other_price_stands_in_for_one_that_was_not_read(shop: Shop, before: str) -> None:
    listed = "7001" if before == "the parts list" else ""
    kit = add(new("part", "Clutch kit", part_id=listed))
    shop.say("Clutch kit, 2015 Mustang GT", [job(), kit], "Added.")
    if before == "a cost":
        shop.say("The clutch kit costs me $285", [COST], "Noted.")
    assert saved(shop) != OPEN
    reply = shop.say("Sell the clutch kit for four fifty", [UNCLEAR], "What do you want to charge?")
    assert saved(shop) == OPEN
    assert "**needs your price**" in reply
    assert "**Total $495.00**" in shop.say("Sell the clutch kit at $450", [SELL], "Noted.")


@pytest.mark.parametrize("where", ["chat", "workspace"])
def test_the_owners_earlier_price_is_not_lost(shop: Shop, where: str) -> None:
    """The assistant asks about the new one. Until then the old one shows, and doesn't count."""
    shop.say("Clutch kit, 2015 Mustang GT", [job(), add(new("part", "Clutch kit"))], "Added.")
    if where == "chat":
        shop.say("Sell the clutch kit at $500", [price("$500", "selling_price")], "Noted.")
    else:
        type_price(shop, "500")
    reply = shop.say("Sell the clutch kit for four fifty", [UNCLEAR], "Is that a new price?")
    assert saved(shop) == OPEN
    assert "**needs your price** | Was $500.00, until you wrote" in reply
    assert "**Total $495.00**" in shop.say("Sell the clutch kit at $450", [SELL], "Noted.")


def test_a_price_just_taken_survives_a_bad_retry(shop: Shop) -> None:
    shop.say("Clutch kit, 2015 Mustang GT", [job(), add(new("part", "Clutch kit"))], "Added.")
    said = "Sell the clutch kit at $450. It costs me $285."
    reply = shop.say(said, [COST, SELL], [price(said, "selling_price")], [COST], "Noted.")
    assert "**Total $495.00**" in reply


def test_very_long_words_count_as_a_price_too(shop: Shop) -> None:
    shop.say("Clutch kit, 2015 Mustang GT", [job(), add(new("part", "Clutch kit"))], "Added.")
    said = "Sell the clutch kit for $450, it costs me $285. " + "He drives it to work. " * 12
    shop.say(said, [price(said.strip(), "selling_price"), COST], "What do you want to charge?")
    assert saved(shop) == OPEN


def test_a_new_quote_starts_clean(shop: Shop) -> None:
    shop.say("Clutch kit, 2015 Mustang GT", [job(), add(new("part", "Clutch kit"))], "Added.")
    said = "Sell the clutch kit for four fifty. Then a new quote. That clutch kit costs me $285."
    again = [job(new_quote=True), add(new("part", "Clutch kit"))]
    reply = shop.say(said, [UNCLEAR], again, [COST], "Done.")
    assert "| $356.25 | $356.25 |" in reply


def test_other_lines_are_not_held_up(shop: Shop) -> None:
    lines = add(new("part", "Clutch kit"), new("part", "Flywheel"))
    shop.say("Clutch kit and flywheel, 2015 Mustang GT", [job(), lines], "Added.")
    other: Call = ("set_price", {"line": "L2", "words": "$300", "meaning": "supplier_cost"})
    said = "Sell the clutch kit for four fifty. The flywheel costs me $300."
    reply = shop.say(said, [UNCLEAR, other], "What do you want to charge for the clutch kit?")
    assert "| 1 | Clutch kit | 1 |  | **needs your price** |" in reply
    assert "| 2 | Flywheel | 1 | $375.00 | $375.00 |" in reply


# --- The line remembers it in the next message ---------------------------------------------


def test_a_cost_in_the_next_message_does_not_finish_the_line(shop: Shop) -> None:
    shop.say("Clutch kit, 2015 Mustang GT", [job(), add(new("part", "Clutch kit"))], "Added.")
    shop.say("Sell the clutch kit for four fifty", [UNCLEAR], "What do you want to charge?")
    asked: list[dict[str, object]] = []
    shop.say("The clutch kit costs me $285", [COST], noting(asked, "And what do you charge?"))
    assert "what to charge" in str(asked[0]["error"])
    assert saved(shop) == OPEN
    # A card payment, another line or a new look at the quote changes nothing about it.
    more = [("set_card_payment", {"by_card": True}), add(new("part", "Flywheel"))]
    reply = shop.say("Add a flywheel, he pays by card", more, "Here it is.")
    because = "Because you wrote “sell the clutch kit for four fifty”"
    assert f"| 1 | Clutch kit | 1 |  | **needs your price** | {because} |" in reply
    shop.say("The clutch kit costs me $285", [COST], "And what do you charge?")
    assert saved(shop) == OPEN


@pytest.mark.parametrize(
    ("answer", "call", "charged"),
    [
        ("Sell the clutch kit at $450", SELL, "$450.00"),
        ("$450", SELL, "$450.00"),
        ("My cost plus markup", price("$285", "cost_plus_markup"), "$356.25"),
    ],
)
def test_every_plain_answer_finishes_the_line(
    shop: Shop, answer: str, call: Call, charged: str
) -> None:
    shop.say("Clutch kit, 2015 Mustang GT", [job(), add(new("part", "Clutch kit"))], "Added.")
    shop.say("Sell the clutch kit for four fifty", [UNCLEAR], "What do you want to charge?")
    shop.say("The clutch kit costs me $285", [COST], "That price, or your cost plus markup?")
    reply = shop.say(answer, [call], "Done.")
    assert f"| {charged} | {charged} |" in reply


def test_a_price_typed_in_the_workspace_finishes_the_line(shop: Shop) -> None:
    shop.say("Clutch kit, 2015 Mustang GT", [job(), add(new("part", "Clutch kit"))], "Added.")
    shop.say("Sell the clutch kit for four fifty", [UNCLEAR], "What do you want to charge?")
    type_price(shop, "450")
    reply = shop.say("Show me the quote", [("show_quote", {})], "Here it is.")
    assert "**Total $495.00**" in reply


def test_a_part_that_the_customer_supplies_waits_for_nothing(shop: Shop) -> None:
    shop.say("Clutch kit, 2015 Mustang GT", [job(), add(new("part", "Clutch kit"))], "Added.")
    shop.say("Sell the clutch kit for four fifty", [UNCLEAR], "What do you want to charge?")
    his: Call = ("change_line", {"line": "L1", "action": "customer_supplies", "quantity": ""})
    assert "Customer supplies it" in shop.say("He brings his own", [his], "Done.")


def test_a_new_quantity_remembers_that_there_was_a_price(shop: Shop) -> None:
    shop.say("Clutch kit, 2015 Mustang GT", [job(), add(new("part", "Clutch kit"))], "Added.")
    shop.say("Sell the clutch kit at $450", [SELL], "Noted.")
    two: Call = ("change_line", {"line": "L1", "action": "set_quantity", "quantity": "2"})
    shop.say("Make it 2 clutch kits", [two], "What do you charge for each?")
    cost = price("$285 each", "supplier_cost")
    shop.say("The clutch kits cost me $285 each", [cost], "And what do you charge?")
    assert saved(shop) == OPEN
    each = price("$450 each", "selling_price")
    assert "**Total $990.00**" in shop.say("$450 each", [each], "Noted.")


def test_a_new_quantity_after_only_a_cost_asks_for_that(shop: Shop) -> None:
    shop.say("Clutch kit, 2015 Mustang GT", [job(), add(new("part", "Clutch kit"))], "Added.")
    shop.say("The clutch kit costs me $285", [COST], "Noted.")
    two: Call = ("change_line", {"line": "L1", "action": "set_quantity", "quantity": "2"})
    shop.say("Make it 2 clutch kits", [two], "What does each cost you?")
    cost = price("$285 each", "supplier_cost")
    reply = shop.say("The clutch kits cost me $285 each", [cost], "Noted.")
    assert "| $356.25 | $712.50 |" in reply


def test_an_unclear_price_does_not_stand_in_for_a_clear_one(shop: Shop) -> None:
    """ "The kit is $285" was the cost. The $450 after it could not be read."""
    shop.say("Clutch kit, 2015 Mustang GT", [job(), add(new("part", "Clutch kit"))], "Added.")
    shop.say("The clutch kit is $285", [price("$285", "selling_price")], "Noted.")
    shop.say("Sell the clutch kit for four fifty", [UNCLEAR], "What do you want to charge?")
    shop.say("No, my cost for the clutch kit is $285", [COST], "And what do you charge?")
    assert saved(shop) == OPEN


@pytest.mark.parametrize(
    ("message", "words"),
    [
        ("They pay me four fifty for the clutch kit", "four fifty"),
        ("Sell the clutch kit at $450ea", "$450"),
        ("Sell the clutch kit for $2k", "$2000"),
        ("Sell the clutch kit for 440 to 460", "460"),
        ("Knock $50 off the clutch kit", "$50 off"),
        ("Sell it at $450 with the flywheel reused", "Sell it at $450"),
    ],
)
def test_any_way_to_name_a_price_is_remembered(shop: Shop, message: str, words: str) -> None:
    lines = add(new("part", "Clutch kit"), new("part", "Flywheel"))
    shop.say("Clutch kit and flywheel, 2015 Mustang GT", [job(), lines], "Added.")
    shop.say(message, [price(words, "selling_price")], "What do you want to charge?")
    shop.say("The clutch kit costs me $285", [COST], "And what do you charge?")
    assert saved(shop) == OPEN


def test_a_mix_up_does_not_forget_an_earlier_price(shop: Shop) -> None:
    """The assistant takes the cost for a price, and corrects itself. The $450 still counts."""
    shop.say("Clutch kit, 2015 Mustang GT", [job(), add(new("part", "Clutch kit"))], "Added.")
    shop.say("Sell the clutch kit for four fifty", [UNCLEAR], "What do you want to charge?")
    wrong = price("$285", "selling_price")
    shop.say("The clutch kit costs me $285", [wrong], [COST], "And what do you charge?")
    assert saved(shop) == OPEN


def test_a_list_price_from_the_workspace_does_not_stand_in(shop: Shop) -> None:
    """The page adds a part from the inventory with its price, and with no source."""
    shop.say("Clutch kit, 2015 Mustang GT", [job(), add(new("part", "Clutch kit"))], "Added.")
    type_price(shop, "680", catalogue_id="7001")
    shop.say("Sell the clutch kit for four fifty", [UNCLEAR], "What do you want to charge?")
    assert saved(shop) == OPEN
