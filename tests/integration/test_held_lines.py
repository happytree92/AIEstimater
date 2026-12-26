"""Every price or time that the app can't use holds its line, until the owner settles it.

Whatever the line had before, and whatever the AI does next (roadmap 2.6, D-098). A scripted model
plays the AI. Invented data only.
"""

import pytest

from tests.integration import test_quote_chat as chat
from tests.integration.test_cost_and_price import type_price
from tests.integration.test_ordinary_answers import (
    CLUTCH,
    KIT,
    LISTED_KIT,
    PLUGS,
    REMOVE,
    WHEEL,
    cost,
    hours,
    markup,
    quantity,
    row,
    sell,
    start,
    told,
    waits,
)
from tests.integration.test_quote_chat import Call, Shop, add, job, new

shop = chat.shop

NEEDS_HOURS = "**needs the hours**"
REMOVE_WORK: Call = ("change_line", {"line": "L2", "action": "remove", "quantity": ""})


def remove(line: str) -> Call:
    return "change_line", {"line": line, "action": "remove", "quantity": ""}


# --- A price that the line already had ----------------------------------------------------------


@pytest.mark.parametrize(
    ("message", "words"),
    [
        ("knock $50 off the kit", "$50 off"),
        ("a $50 discount on the kit", "$50 discount"),
        ("make the kit 440 to 460", "440 to 460"),
    ],
)
@pytest.mark.parametrize("before", ["go 450 on the kit", "sell the kit at 450"])
def test_a_change_to_an_accepted_price_is_never_forgotten(
    shop: Shop, message: str, words: str, before: str
) -> None:
    """The old price is still there to see, and the quote isn't finished with it."""
    start(shop, KIT)
    told(shop, before, sell(before))
    refused, reply = told(shop, message, sell(words))
    assert refused == [True]
    assert "**needs your price** | Was $450.00, until you wrote “" in reply
    assert "**Total" not in reply
    told(shop, "it runs me 285", cost("runs me 285"))
    assert waits(shop)
    refused, reply = told(shop, "ok 400 for the kit", sell("400 for the kit"))
    assert refused == [False]
    assert "| 1 | $400.00 | $400.00 |" in reply
    assert "Was $" not in reply


@pytest.mark.parametrize("message", ["knock $50 off the kit", "the kit is 440 to 460"])
def test_it_is_held_too_if_the_ai_leaves_the_change_out(shop: Shop, message: str) -> None:
    start(shop, KIT)
    told(shop, "sell the kit at 450", sell("sell the kit at 450"))
    assert "Was $450.00" in shop.say(message, "What should it be then?")
    assert waits(shop)


def test_the_words_before_the_change_dont_settle_it(shop: Shop) -> None:
    """The AI can't go back to the old price by quoting the old message."""
    start(shop, KIT)
    told(shop, "go 450 on the kit", sell("go 450 on the kit"))
    refused, _ = told(shop, "knock $50 off the kit", sell("$50 off"), sell("go 450 on the kit"))
    assert refused == [True, True]
    assert waits(shop)


def test_a_typed_price_is_held_too(shop: Shop) -> None:
    start(shop, LISTED_KIT)
    type_price(shop, "500")
    _, reply = told(shop, "knock $50 off the kit", sell("$50 off"))
    assert "Was $500.00" in reply


# --- Hours -------------------------------------------------------------------------------------


@pytest.mark.parametrize("asked", [True, False], ids=["refused", "left out"])
def test_an_unclear_time_holds_the_labor(shop: Shop, asked: bool) -> None:
    start(shop, KIT, CLUTCH)
    told(shop, "figure 8 hours", hours("figure 8 hours", "L2"))
    message = "make the clutch 10 to 12 hours"
    if asked:
        refused, reply = told(shop, message, hours("10 to 12 hours", "L2"))
        assert refused == [True]
    else:
        reply = shop.say(message, "Which one?")
    assert f"{NEEDS_HOURS} | Was 8 hr, until you wrote “make the clutch 10 to 12 hours”" in reply
    refused, reply = told(shop, "11 then", hours("11", "L2"))
    assert refused == [False]
    assert "| 11 hr |" in reply


@pytest.mark.parametrize("words", ["make it 10 to 12", "2 hours less than that"])
def test_hours_from_a_past_job_dont_come_back(shop: Shop, words: str) -> None:
    chat.past_clutch_job(shop)
    reply = start(shop, KIT, CLUTCH)
    assert "| 11 hr |" in reply
    told(shop, words, hours(words, "L2"))
    assert NEEDS_HOURS in row(shop, 2)
    told(shop, "Take it off and put it back", REMOVE_WORK, add(CLUTCH))
    assert NEEDS_HOURS in row(shop, 2)
    told(shop, "It's a 2016", job(year="2016"))
    assert NEEDS_HOURS in row(shop, 2)


def test_hours_refused_with_a_new_line_are_not_forgotten(shop: Shop) -> None:
    chat.past_clutch_job(shop)
    start(shop, KIT)
    work = new("labour", "Replace clutch", "", hours_words="10 to 12 hours")
    refused, reply = told(shop, "clutch is 10 to 12 hours", add(work), add(CLUTCH))
    assert refused == [True, False]
    assert "11 hr" not in reply
    assert NEEDS_HOURS in reply


def test_a_fixed_price_for_labor_is_said_on_its_line(shop: Shop) -> None:
    """The app can't charge that. It was one of the two known cases in 0.10.1 (D-099)."""
    start(shop, KIT, CLUTCH)
    told(shop, "figure 8 hours", hours("figure 8 hours", "L2"))
    refused, reply = told(shop, "charge $800 for the labor", sell("$800", "L2"))
    assert refused == [True]
    assert f"{NEEDS_HOURS} | Was 8 hr, until you wrote “charge $800 for the labor”" in reply


# --- Taking the line off and putting it back -----------------------------------------------------


@pytest.mark.parametrize("before", ["", "sell the kit at 450", "kit runs me 300"])
@pytest.mark.parametrize("message", ["knock $50 off the kit", "the kit is $48 or $58"])
def test_the_hold_survives_remove_and_add(shop: Shop, before: str, message: str) -> None:
    start(shop, KIT)
    if before:
        told(shop, before, (cost if "runs" in before else sell)(before))
    told(shop, message, sell(message))
    told(shop, "Take it off", REMOVE)
    told(shop, "Put it back", add(LISTED_KIT))
    assert "680" not in row(shop)
    assert waits(shop)


def test_a_hold_that_a_cost_can_settle_survives_it_too(shop: Shop) -> None:
    listed = PLUGS | {"part_id": "7008"}
    start(shop, listed)
    told(shop, "the plugs are $48", cost("$48"))
    told(shop, "Again", REMOVE, add(listed))
    assert "**needs your price**" in row(shop)
    refused, reply = told(shop, "$12 each, my cost", cost("$12 each"))
    assert refused == [False]
    assert "| 4 | $15.00 | $60.00 |" in reply


def test_another_quantity_keeps_the_hold(shop: Shop) -> None:
    start(shop, KIT)
    told(shop, "knock $50 off the kit", sell("$50 off"))
    told(shop, "Make it 2", quantity("2"))
    refused, _ = told(shop, "they run me 285 each", cost("285 each"))
    assert refused == [True]
    assert waits(shop)


# --- What the AI left out, or put on the wrong line ----------------------------------------------


@pytest.mark.parametrize(
    ("message", "words"),
    [
        ("450 for the kit, my cost is 285", "my cost is 285"),
        ("kit 450, runs me 285", "runs me 285"),
        ("my cost is 285, 450 for the kit", "my cost is 285"),
    ],
)
def test_a_cost_doesnt_settle_a_price_beside_it(shop: Shop, message: str, words: str) -> None:
    start(shop, LISTED_KIT)
    _, reply = told(shop, message, cost(words))
    assert "356.25" not in reply
    assert waits(shop)


@pytest.mark.parametrize("kind", [sell, cost])
def test_a_price_that_is_neither_settles_with_a_later_cost(shop: Shop, kind: object) -> None:
    """ "The plugs are $48" calls it nothing, whatever the AI passed it as."""
    assert callable(kind)
    start(shop, PLUGS)
    refused, _ = told(shop, "The plugs are $48", kind("$48"))
    assert refused == [True]
    refused, reply = told(shop, "$12 each, my cost", cost("$12 each"))
    assert refused == [False]
    assert "| 4 | $15.00 | $60.00 |" in reply


def test_a_price_for_another_line_holds_that_line(shop: Shop) -> None:
    """The AI picked the wrong one. The kit waits too, until the number finds its place."""
    start(shop, LISTED_KIT, new("part", "Flywheel", part_id="7001") | {"part_id": ""})
    refused, _ = told(shop, "The flywheel is 300 to 320", sell("300 to 320", "L2"))
    assert refused == [True]
    told(shop, "The flywheel costs me $300", cost("$300", "L1"))
    assert waits(shop, 1)
    assert waits(shop, 2)
    refused, _ = told(shop, "yes, the flywheel is 300", cost("flywheel is 300", "L2"))
    assert refused == [False]
    assert "$680.00" in row(shop, 1)
    assert "$375.00" in row(shop, 2)


def test_a_wrong_try_is_free_again_when_the_number_finds_its_line(shop: Shop) -> None:
    start(shop, LISTED_KIT, WHEEL)
    refused, _ = told(shop, "go 320 on that", sell("$320", "L1"), sell("320", "L2"))
    assert refused == [True, False]
    assert "$680.00" in row(shop, 1)
    assert "$320.00" in row(shop, 2)


# --- A price typed in the workspace ---------------------------------------------------------------


@pytest.mark.parametrize("line", [KIT, LISTED_KIT], ids=["by name", "from the parts list"])
@pytest.mark.parametrize("words", ["the kit runs me 285", "the kit costs me 600"])
def test_a_cost_never_removes_a_typed_price(shop: Shop, line: dict[str, str], words: str) -> None:
    start(shop, line)
    type_price(shop, "500")
    refused, reply = told(shop, words, cost(words))
    assert refused == [False]
    assert "| $500.00 | $500.00 |" in reply
    told(shop, "And now?", cost(words))
    refused, _ = told(shop, "it runs me 290 now", markup("runs me 290"))
    assert refused == [True]
    assert "| $500.00 | $500.00 |" in row(shop)


# --- Naming a line -----------------------------------------------------------------------------


@pytest.mark.parametrize("labor", ["Cam swap", "Replace camshaft"])
def test_the_first_price_of_the_cam_conversation(shop: Shop, labor: str) -> None:
    lines = [new("part", "Camshaft"), new("part", "Oil pump"), new("labour", labor, "")]
    start(shop, *lines, said="Cam swap, 2015 Mustang GT")
    calls = [cost("cam costs me 450", "L2"), cost("cam costs me 450", "L1")]
    refused, reply = told(shop, "cam costs me 450", *calls)
    assert refused == [True, False]
    assert "| 1 | Camshaft | 1 | $562.50 | $562.50 |" in reply
    assert "| 2 | Oil pump | 1 |  | **needs your price** |" in reply


def test_a_name_for_two_lines_asks_and_only_one_waits(shop: Shop) -> None:
    pads = [new("part", "Front brake pads"), new("part", "Rear brake pads")]
    start(shop, *pads)
    refused, _ = told(shop, "pads are 89", sell("89", "L1"))
    assert refused == [True]
    refused, reply = told(shop, "front pads 89, rear pads 79", sell("89", "L1"), sell("79", "L2"))
    assert refused == [False, False]
    assert "**Total $184.80**" in reply


def test_a_short_message_without_commas(shop: Shop) -> None:
    lines = [new("part", "Front rotors", "2"), new("part", "Front pads")]
    start(shop, *lines, new("labour", "Front brakes", ""), said="2 front rotors, 2015 Mustang GT")
    message = "rotors 78 each pads 65 1.5 hrs"
    calls = [sell("rotors 78 each"), sell("pads 65", "L2"), hours("1.5 hrs", "L3")]
    refused, reply = told(shop, message, *calls)
    assert refused == [False] * 3
    # 156 + 65 + 150, plus 10 % tax.
    assert "**Total $408.10**" in reply
    assert "Not used" not in reply


def test_a_size_is_not_a_quantity_that_the_owner_gave(shop: Shop) -> None:
    oil = new("material", "Engine oil 5W-30", "5")
    reply = shop.say("Oil change with 5W-30, 2015 Mustang GT", [job(), add(oil)], "Added.")
    assert "uantity suggested" in reply
    reply = shop.say("5 liters", [quantity("5")], "Done.")
    assert "uantity suggested" not in reply


def test_a_price_equal_to_a_size_on_the_quote_counts(shop: Shop) -> None:
    start(shop, new("material", "Engine oil 5W-30", "1", part_id="7004"))
    assert "$" in row(shop)
    reply = shop.say("the oil is 30", "Each?")
    assert "**needs your price**" in reply


def test_a_wrong_try_later_doesnt_end_an_older_hold(shop: Shop) -> None:
    """The second number finds its line. The discount on the kit is still open."""
    start(shop, KIT, WHEEL)
    told(shop, "go 450 on the kit", sell("go 450 on the kit"))
    told(shop, "knock $50 off the kit", sell("$50 off"))
    refused, _ = told(shop, "go 320 on that", sell("$320", "L1"), sell("320", "L2"))
    assert refused == [True, False]
    assert waits(shop)
