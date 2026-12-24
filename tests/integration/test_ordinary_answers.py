"""Ordinary answers reach the right line, and never as a wrong price (roadmap 2.6, ADR-0042).

A scripted model plays the AI and says which line and which kind of number a reply is for.
Here it also makes mistakes, and the app must not turn them into a price. Invented data only.
"""

from typing import Any

import pytest

from estimator.tools.quote import SCHEMAS
from tests.integration import test_quote_chat as chat
from tests.integration.test_cost_and_price import OPEN, saved, type_price
from tests.integration.test_quote_chat import Call, Shop, add, job, new
from tests.integration.test_workspace import API

shop = chat.shop

KIT, WHEEL = new("part", "Clutch kit"), new("part", "Flywheel")
PLUGS, CLUTCH = new("part", "Spark plugs", "4"), new("labour", "Replace clutch", "")
LISTED_KIT = new("part", "Clutch kit", part_id="7001")  # $680.00 in the parts list


def cost(words: str, line: str = "L1") -> Call:
    return "set_price", {"line": line, "words": words, "meaning": "supplier_cost"}


def sell(words: str, line: str = "L1") -> Call:
    return "set_price", {"line": line, "words": words, "meaning": "selling_price"}


def markup(words: str, line: str = "L1") -> Call:
    return "set_price", {"line": line, "words": words, "meaning": "cost_plus_markup"}


def hours(words: str, line: str = "L1") -> Call:
    return "set_hours", {"line": line, "words": words}


def quantity(count: str, line: str = "L1") -> Call:
    return "change_line", {"line": line, "action": "set_quantity", "quantity": count}


REMOVE: Call = ("change_line", {"line": "L1", "action": "remove", "quantity": ""})


def start(shop: Shop, *lines: dict[str, str], said: str = "2015 Mustang GT") -> str:
    return shop.say(said, [job(), add(*lines)], "What do they cost?")


def told(shop: Shop, message: str, *calls: Call) -> tuple[list[bool], str]:
    """Say something that the AI answers with these calls. Which were refused, and the reply."""
    seen: list[dict[str, Any]] = []

    def then(following: Any) -> Any:
        def step(result: dict[str, Any]) -> Any:
            seen.append(result)
            return following

        return step

    steps: list[Any] = [[calls[0]], *(then([call]) for call in calls[1:]), then("All right.")]
    reply = shop.say(message, *steps)
    return ["error" in result for result in seen], reply


def row(shop: Shop, position: int = 1) -> str:
    """The line as the quote shows it now."""
    reply = shop.say("Show me the quote", [("show_quote", {})], "Here it is.")
    return next(line for line in reply.splitlines() if line.startswith(f"| {position} |"))


def waits(shop: Shop, position: int = 1) -> bool:
    return "**needs your price**" in row(shop, position)


# --- The sentences in acceptance.md ---------------------------------------------------------


@pytest.mark.parametrize(
    ("message", "words", "charged"),
    [
        ("2.5 hours, same parts as the 2014 one", "2.5 hours", "| 2.5 hr | $100.00/hr | $250.00 |"),
        ("2.5 hours, same parts as the 2014 one", "2.5", "| 2.5 hr | $100.00/hr | $250.00 |"),
        ("4 hours like last time", "4 hours like last time", "| 4 hr | $100.00/hr | $400.00 |"),
        ("4 hours like last time", "4 hours", "| 4 hr | $100.00/hr | $400.00 |"),
    ],
)
def test_hours_with_a_word_about_an_earlier_job(
    shop: Shop, message: str, words: str, charged: str
) -> None:
    start(shop, new("labour", "Replace front brakes", ""))
    refused, reply = told(shop, message, hours(words))
    assert refused == [False]
    assert charged in reply


def test_a_cost_for_each_with_the_kind_said_after_it(shop: Shop) -> None:
    start(shop, PLUGS)
    refused, reply = told(shop, "12 each, that's my cost", cost("12 each"))
    assert refused == [False]
    assert "| 4 | $15.00 | $60.00 |" in reply, "12 plus 25 %, four times"


def test_three_prices_in_one_message(shop: Shop) -> None:
    lines = [new("part", "Camshaft"), new("part", "Valve spring kit"), new("service", "Dyno tune")]
    start(shop, *lines, said="Cam swap, 2015 Mustang GT")
    message = "cam costs me 450, spring kit 380, tune is 600 to the customer"
    calls = [cost("cam costs me 450", "L1"), cost("spring kit 380", "L2")]
    refused, reply = told(shop, message, *calls, sell("tune is 600 to the customer", "L3"))
    assert refused == [False] * 3
    assert "| 1 | Camshaft | 1 | $562.50 |" in reply
    assert "| 2 | Valve spring kit | 1 | $475.00 |" in reply
    assert "| 3 | Dyno tune | 1 | $600.00 |" in reply
    # 1637.50 plus 10 % tax.
    assert "**Total $1,801.25**" in reply


def test_what_another_shop_charges(shop: Shop) -> None:
    start(shop, new("service", "Machine shop work"), said="Rebuild, 2015 Mustang GT")
    refused, reply = told(shop, "the machine shop costs me $1400", cost("costs me $1400"))
    assert refused == [False]
    assert "| $1,750.00 | $1,750.00 |" in reply


# --- A cost and a selling price for one line --------------------------------------------------

SELLS = [
    ("sell the clutch kit for 450", "450"),
    ("charge them 450 for the clutch kit", "charge them 450"),
    ("the customer pays $450 for the kit", "$450"),
    ("kit is four hundred fifty to the customer", "four hundred fifty to the customer"),
]
COSTS = [
    ("it costs me 285", "costs me 285"),
    ("the kit runs me $285", "runs me $285"),
    ("I pay 285 for the kit", "285"),
]


@pytest.mark.parametrize("cost_said", COSTS, ids=[said for said, _ in COSTS])
@pytest.mark.parametrize("sell_said", SELLS, ids=[said for said, _ in SELLS])
@pytest.mark.parametrize("first", ["price", "cost"])
def test_both_are_kept_and_the_selling_price_is_charged(
    shop: Shop, sell_said: tuple[str, str], cost_said: tuple[str, str], first: str
) -> None:
    """In one message and in two, whichever is said first, and whichever call comes first."""
    both = [(sell_said[0], sell(sell_said[1])), (cost_said[0], cost(cost_said[1]))]
    both = both if first == "price" else both[::-1]
    (one, call), (two, other) = both
    for number, calls in enumerate(([call, other], [other, call])):
        shop.history.clear()
        shop.say("2015 Mustang GT", [job(), add(KIT)], "Ok.", chat=f"one-{number}")
        reply = shop.say(f"{one}, {two}", calls, "Noted.", chat=f"one-{number}")
        assert "| 1 | Clutch kit | 1 | $450.00 | $450.00 |" in reply
        assert "**Total $495.00**" in reply
    shop.history.clear()
    shop.say("2015 Mustang GT", [job(), add(KIT)], "Ok.", chat="two")
    shop.say(one, [call], "Noted.", chat="two")
    reply = shop.say(two, [other], "Noted.", chat="two")
    assert "| 1 | Clutch kit | 1 | $450.00 | $450.00 |" in reply
    for listed in shop.client.get(API + "/estimates").json():
        document = shop.client.get(f"{API}/estimates/{listed['id']}").json()["document"]
        line = document["lines"][0]
        assert (line["unit_price"], line["unit_cost"]) == ("450", "285"), listed["id"]


def test_a_lower_cost_joins_a_price_in_any_words(shop: Shop) -> None:
    """ "Kit is 450" says neither. The AI said that the customer pays it, and 285 fits below."""
    start(shop, KIT)
    told(shop, "go 450 on the kit", sell("go 450 on the kit"))
    refused, reply = told(shop, "I get it for 285", cost("I get it for 285"))
    assert refused == [False]
    assert "| $450.00 | $450.00 |" in reply
    assert saved(shop) == {"unit_price": "450", "unit_cost": "285", "markup_percent": None}


def test_the_price_and_the_cost_may_be_the_same_number(shop: Shop) -> None:
    start(shop, KIT)
    told(shop, "kit runs me 285", cost("kit runs me 285"))
    refused, reply = told(shop, "sell the kit at my cost, 285", sell("at my cost, 285"))
    assert refused == [False]
    assert "| $285.00 | $285.00 |" in reply


# --- A selling price that can't be used holds the line -----------------------------------------

# What the owner says, the words the AI quotes, and why it is no price for one.
UNUSABLE = [
    ("Sell the clutch kit for four fifty", "four fifty"),  # $450 or $4.50
    ("Sell the clutch kit for 440 to 460", "440 to 460"),
    ("Sell the clutch kit for 440 to 460", "460"),
    ("knock $50 off the clutch kit", "$50 off"),
    ("knock $50 off the clutch kit", "$50"),
    ("give him 10% off the clutch kit", "10% off"),
    ("Clutch kit and flywheel for $900 to the customer", "$900"),
    ("He can do 900 for the whole job", "900"),
    ("Sell the clutch kit for $450", "$540"),  # the AI quotes it wrong
]


@pytest.mark.parametrize(("message", "words"), UNUSABLE)
@pytest.mark.parametrize("before", ["nothing", "a listed price", "a cost"])
def test_a_price_that_cannot_be_used_holds_the_line(
    shop: Shop, message: str, words: str, before: str
) -> None:
    """Not the list price, not a cost plus markup, and nothing that comes next, finishes it."""
    start(shop, LISTED_KIT if before == "a listed price" else KIT, WHEEL)
    if before == "a cost":
        told(shop, "kit runs me 300", cost("kit runs me 300"))
    refused, _ = told(shop, message, sell(words))
    assert refused == [True]
    assert waits(shop)
    told(shop, "the kit runs me 285", cost("runs me 285"))
    assert waits(shop), "their cost says nothing about the price"
    told(shop, "He pays by card", ("set_card_payment", {"by_card": True}))
    told(shop, "Flywheel is 300, my cost", cost("Flywheel is 300", "L2"))
    assert waits(shop)
    assert "$375.00" in row(shop, 2), "the other line goes on"
    refused, reply = told(shop, "go 450 on the kit", sell("go 450 on the kit"))
    assert refused == [False]
    assert "| 1 | $450.00 | $450.00 |" in reply


@pytest.mark.parametrize("listed", [False, True])
def test_a_total_for_several_is_remembered_while_the_chat_asks(shop: Shop, listed: bool) -> None:
    start(shop, PLUGS | {"part_id": "7008"} if listed else PLUGS)
    refused, _ = told(shop, "sell the 4 plugs for $48", sell("$48"))
    assert refused == [True]
    assert waits(shop)
    told(shop, "they run me 9 a plug", cost("9 a plug"))
    assert waits(shop), "9 plus markup is not what the owner said"
    refused, reply = told(shop, "12 a plug", sell("12 a plug"))
    assert refused == [False]
    assert "| 4 | $12.00 | $48.00 |" in reply


def test_the_ai_is_told_to_pass_on_a_total_and_a_discount() -> None:
    """If it only asks, the app never hears the price, and the list price stays on the quote."""
    told_ai = SCHEMAS["set_price"]["description"].casefold()
    assert "ask for the price of one instead" not in told_ai
    assert "total" in told_ai
    assert "discount" in told_ai


def test_markup_needs_the_owners_word(shop: Shop) -> None:
    """The AI can't end the wait by itself with "cost plus markup"."""
    start(shop, KIT)
    told(shop, "Sell the clutch kit for four fifty", sell("four fifty"))
    refused, _ = told(shop, "the kit runs me 285", markup("runs me 285"))
    assert refused == [True]
    assert waits(shop)
    refused, reply = told(shop, "just do my cost plus markup", markup("runs me 285"))
    assert refused == [False]
    assert "| $356.25 | $356.25 |" in reply


def test_markup_never_replaces_a_price_without_the_owners_word(shop: Shop) -> None:
    start(shop, KIT)
    told(shop, "go 450 on the kit", sell("go 450 on the kit"))
    refused, _ = told(shop, "the kit runs me 285", markup("runs me 285"))
    assert refused == [True]
    assert saved(shop)["unit_price"] == "450"


def test_a_price_taken_for_a_cost_is_not_lost(shop: Shop) -> None:
    """The AI passes the selling price as a cost. Neither that nor the list price is charged."""
    start(shop, LISTED_KIT)
    refused, _ = told(shop, "charge him 450 for the kit", cost("charge him 450"))
    assert refused == [True]
    assert waits(shop)
    refused, reply = told(shop, "I said 450 for the kit", sell("450 for the kit"))
    assert refused == [False]
    assert "| $450.00 | $450.00 |" in reply


def test_a_held_line_cannot_come_back_with_the_list_price(shop: Shop) -> None:
    start(shop, KIT)
    calls = [sell("four fifty"), REMOVE, add(LISTED_KIT)]
    refused, _ = told(shop, "Sell the clutch kit for four fifty", *calls)
    assert refused == [True, False, False]
    assert "680" not in row(shop)
    assert waits(shop)
    refused, reply = told(shop, "go 450 on it", sell("go 450 on it"))
    assert refused == [False]
    assert "**Total $495.00**" in reply


def test_a_price_equal_to_the_cost_on_the_line_is_not_lost(shop: Shop) -> None:
    """The number is the cost, and the owner wants to charge no more. That is not the markup."""
    start(shop, KIT)
    told(shop, "kit runs me 285", cost("kit runs me 285"))
    told(shop, "it costs me $285, sell it at that", sell("costs me $285"))
    assert "356.25" not in row(shop)


def test_a_cost_that_the_ai_also_calls_a_price_stays_a_cost(shop: Shop) -> None:
    """The other side of the test above: nobody said to sell it at that."""
    start(shop, KIT)
    refused, reply = told(shop, "kit runs me 285", cost("runs me 285"), sell("runs me 285"))
    assert refused == [False, True]
    assert "| $356.25 | $356.25 |" in reply


# --- One written price, one line -------------------------------------------------------------


@pytest.mark.parametrize(
    ("first", "again"),
    [("450", "450"), ("go 450", "450 on that"), ("go 450 on that", "go 450")],
)
def test_one_written_price_prices_one_line(shop: Shop, first: str, again: str) -> None:
    """Whichever of the owner's words the AI quotes the second time, or in a later message."""
    start(shop, KIT, WHEEL)
    refused, _ = told(shop, "go 450 on that", sell(first), sell(again, "L2"))
    assert refused == [False, True]
    refused, _ = told(shop, "And the other one?", sell(again, "L2"))
    assert refused == [True]
    assert waits(shop, 2)
    refused, reply = told(shop, "go 450 on that", sell(again, "L2"))
    assert refused == [False], "now it is written twice"
    assert reply.count("| $450.00 | $450.00 |") == 2


def test_a_price_for_each_goes_on_every_line_it_names(shop: Shop) -> None:
    pads = [new("part", "Front brake pads"), new("part", "Rear brake pads")]
    start(shop, *pads, WHEEL)
    calls = [sell("89 each", line) for line in ("L1", "L2", "L3")]
    refused, _ = told(shop, "charge 89 each for the front and rear pads", *calls)
    assert refused == [False, False, True]


def test_one_number_is_not_a_price_and_hours_too(shop: Shop) -> None:
    start(shop, KIT, CLUTCH)
    refused, _ = told(shop, "go 10 on that", sell("10"), hours("10", "L2"))
    assert refused == [False, True]


def test_hours_go_on_one_line(shop: Shop) -> None:
    start(shop, CLUTCH, new("labour", "Replace front brakes", ""))
    refused, _ = told(shop, "figure 10 on that", hours("figure 10"), hours("10 on that", "L2"))
    assert refused == [False, True]


def test_a_total_for_two_lines_goes_on_neither(shop: Shop) -> None:
    start(shop, KIT, WHEEL)
    message = "kit and flywheel are 900 to the customer"
    refused, _ = told(shop, message, sell("900"), sell("900 to the customer", "L2"))
    assert refused == [True, True]
    assert waits(shop, 1)
    assert waits(shop, 2)
    message = "ok 600 for the kit and 300 for the flywheel"
    refused, reply = told(shop, message, sell("600 for the kit"), sell("300", "L2"))
    assert refused == [False, False]
    assert "**Total $990.00**" in reply


@pytest.mark.parametrize("words", ["$45", "45", "50", "$4"])
def test_a_part_of_a_number_is_not_the_number(shop: Shop, words: str) -> None:
    start(shop, KIT)
    refused, reply = told(shop, "charge him $450 for it", sell(words), sell("charge him $450"))
    assert refused == [True, False]
    assert "| $450.00 | $450.00 |" in reply


@pytest.mark.parametrize(
    ("called", "part_id"),
    [("Clutch cable", "7001"), ("Front main seal", "7003"), ("Oil pump", "7006")],
)
def test_a_listed_price_never_lands_on_a_different_part(
    shop: Shop, called: str, part_id: str
) -> None:
    refused, _ = told(shop, f"{called}, 2015 Mustang GT", job(), add(new("part", called)))
    assert refused == [False, False]
    refused, _ = told(shop, "Look up the price", add(new("part", called, part_id=part_id)))
    assert refused == [True]


# --- Only the words since this quote began ----------------------------------------------------


def second_quote(shop: Shop) -> None:
    """A finished car, and then another one in the same chat."""
    start(shop, KIT, CLUTCH)
    calls = [sell("go 450 on the kit"), hours("figure 9 hours", "L2")]
    refused, _ = told(shop, "go 450 on the kit and figure 9 hours", *calls)
    assert refused == [False, False]
    other = job(year="2012", make="Honda", model="Civic", new_quote=True)
    told(shop, "Now a clutch for a 2012 Civic", other, add(KIT, CLUTCH))


def test_words_about_the_car_before_give_no_price_and_no_hours(shop: Shop) -> None:
    second_quote(shop)
    wrong = [sell("go 450 on the kit"), cost("450"), hours("figure 9 hours", "L2")]
    late = add(new("labour", "Bleed clutch", "", hours_words="9 hours"))
    refused, _ = told(shop, "What do you still need?", *wrong, late)
    assert refused == [True] * 4
    assert waits(shop)
    assert "**needs the hours**" in row(shop, 2)
    calls = [sell("go 450 on the kit"), hours("figure 9 hours", "L2")]
    refused, reply = told(shop, "same, go 450 on the kit and figure 9 hours", *calls)
    assert refused == [False, False], "said again, for this car"
    assert "**Total $1,485.00**" in reply


def test_a_change_in_the_workspace_does_not_bring_them_back(shop: Shop) -> None:
    second_quote(shop)
    newest = max(shop.client.get(API + "/estimates").json(), key=lambda quote: quote["id"])
    path = f"{API}/estimates/{newest['id']}"
    opened = shop.client.get(path).json()
    document = {
        key: value
        for key, value in opened["document"].items()
        if key in {"brief", "customer", "vehicle", "car", "tax_percent", "hourly_rate", "lines"}
    }
    body = {"generation": opened["generation"], "document": document | {"notes": "Call first"}}
    shop.client.put(path, json=body).raise_for_status()
    refused, _ = told(shop, "What do you still need?", hours("figure 9 hours", "L2"))
    assert refused == [True]


def test_the_message_that_starts_a_quote_counts_for_it(shop: Shop) -> None:
    start(shop, KIT)
    other = job(year="2012", make="Honda", model="Civic", new_quote=True)
    message = "New one: 2012 Civic, clutch kit runs me 210, figure 5 hours"
    refused, reply = told(shop, message, other, add(KIT, CLUTCH), cost("210"), hours("5", "L2"))
    assert refused == [False] * 4
    assert "| $262.50 | $262.50 |" in reply


def test_words_before_the_first_quote_count(shop: Shop) -> None:
    """The chat had to ask for the car first. The owner shouldn't have to say it all again."""
    shop.say("Need a clutch, kit runs me 285, figure 9 hours", "Which car is it for?")
    calls = [job(), add(KIT, CLUTCH), cost("runs me 285"), hours("figure 9 hours", "L2")]
    refused, _ = told(shop, "2015 Mustang GT", *calls)
    assert refused == [False] * 4
    told(shop, "Sorry, it's a 2016", job(year="2016"))
    refused, _ = told(shop, "and the hours?", hours("figure 9 hours", "L2"))
    assert refused == [False], "a corrected vehicle is still the same quote"


# --- An answer about the vehicle --------------------------------------------------------------


@pytest.mark.parametrize(
    ("question", "answer"),
    [
        ("Which engine does it have?", "it's 350"),
        ("Added both. Which engine does it have?", "it's 5.0"),
        ("How many miles are on it?", "about 90"),
    ],
)
def test_an_answer_about_the_vehicle_is_no_price(shop: Shop, question: str, answer: str) -> None:
    """The AI mixes it up at once, or in a later message."""
    shop.say("Clutch, 2015 Mustang GT", [job(), add(LISTED_KIT, CLUTCH)], question)
    words = answer.split()[-1]
    refused, _ = told(shop, answer, cost(words), hours(words, "L2"))
    assert refused == [True, True]
    refused, _ = told(shop, "What is still open?", cost(answer), hours(answer, "L2"))
    assert refused == [True, True]
    assert "$680.00" in row(shop), "a cost that the owner never gave changes nothing"
    shop.say("And now?", "How many hours for the clutch?")
    refused, _ = told(shop, answer, hours(words, "L2"))
    # The same words answer another question. But 350 is no time unless the owner says "hours".
    assert refused == [words == "350"]


def test_a_price_beside_the_answer_about_the_vehicle(shop: Shop) -> None:
    shop.say("Clutch, 2015 Mustang GT", [job(), add(KIT, CLUTCH)], "Which engine does it have?")
    message = "the 5.0. kit runs me 285 and figure 9 hours"
    refused, _ = told(shop, message, cost("runs me 285"), hours("figure 9 hours", "L2"))
    assert refused == [False, False]


# --- A price typed in the workspace -------------------------------------------------------------


def test_a_typed_price_ends_the_wait_and_an_ordinary_answer_replaces_it(shop: Shop) -> None:
    start(shop, KIT)
    told(shop, "Sell the clutch kit for four fifty", sell("four fifty"))
    type_price(shop, "500")
    assert "$500.00" in row(shop)
    told(shop, "knock $50 off the kit", sell("$50 off"))
    assert saved(shop) == OPEN, "a price that changes is no price"
    assert "Was $500.00" in row(shop)
    refused, _ = told(shop, "go 450 on the kit", sell("go 450 on the kit"))
    assert refused == [False]
    assert saved(shop) == OPEN | {"unit_price": "450"}
