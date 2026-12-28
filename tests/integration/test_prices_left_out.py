"""A price or time that no line took is said, and never forgotten (roadmap 2.6, ADR-0042).

Each case is a mistake of the AI: it leaves a price out, or removes and adds the line that waits
for one. A finished total must not show the old price then. Invented data only.
"""

import pytest

from tests.integration import test_quote_chat as chat
from tests.integration.test_cost_and_price import OPEN, saved
from tests.integration.test_ordinary_answers import (
    CLUTCH,
    KIT,
    LISTED_KIT,
    PLUGS,
    REMOVE,
    WHEEL,
    cost,
    hours,
    quantity,
    row,
    sell,
    start,
    told,
    waits,
)
from tests.integration.test_quote_chat import Call, Shop, add, job, new
from tests.integration.test_suggested_quotes import accept
from tests.integration.test_workspace import API

shop = chat.shop

LISTED_PLUGS = PLUGS | {"part_id": "7008"}
SUPPLIED: Call = ("change_line", {"line": "L1", "action": "customer_supplies", "quantity": ""})


def note(reply: str) -> str:
    """What the app says that it didn't use."""
    start_of_it = "**Not used from your message:** "
    lines = [line for line in reply.splitlines() if line.startswith(start_of_it)]
    return lines[0].removeprefix(start_of_it) if lines else ""


# --- What no line took ------------------------------------------------------------------------


def test_a_price_beside_the_hours_is_said_and_holds_its_line(shop: Shop) -> None:
    """From the Owner's live test: the total looked finished, with the old list price."""
    start(shop, LISTED_PLUGS, new("labour", "Replace spark plugs", ""))
    refused, reply = told(shop, "the plugs are $48, 1 hour", hours("1 hour", "L2"))
    assert refused == [False]
    assert note(reply) == "the plugs are $48."
    assert "**needs your price**" in reply
    assert "**Total" not in reply
    assert note(shop.say("Show me", [("show_quote", {})], "Here.")) == "", "only once"
    refused, reply = told(shop, "$12 each is my cost", cost("$12 each"))
    assert refused == [False]
    assert "| 4 | $15.00 | $60.00 |" in reply


@pytest.mark.parametrize("message", ["sell the 4 plugs for $48", "give him 10% off the plugs"])
def test_a_price_that_the_ai_only_asks_about_holds_the_line(shop: Shop, message: str) -> None:
    """The AI calls no tool at all. This was one of the two known cases in 0.10.1 (D-099)."""
    start(shop, LISTED_PLUGS)
    reply = shop.say(message, "What would one of them be?")
    assert "**needs your price**" in reply
    assert note(reply)


def test_a_selling_price_that_was_left_out_is_not_replaced_by_the_cost(shop: Shop) -> None:
    start(shop, KIT)
    told(shop, "kit costs me 285, sell it for 450", cost("kit costs me 285"))
    assert waits(shop)
    refused, _ = told(shop, "the kit runs me 285", cost("runs me 285"))
    assert refused == [True]
    refused, reply = told(shop, "450 to the customer", sell("450 to the customer"))
    assert refused == [False]
    assert "| $450.00 | $450.00 |" in reply


def test_a_cost_that_was_left_out_leaves_the_owners_price(shop: Shop) -> None:
    start(shop, KIT)
    refused, reply = told(shop, "kit costs me 285, sell it for 450", sell("sell it for 450"))
    assert refused == [False]
    assert "| $450.00 | $450.00 |" in reply
    assert note(reply) == "kit costs me 285."


@pytest.mark.parametrize(
    "message",
    [
        "It has 90k miles and the clutch slips",
        "He paid cash for the clutch in 2019",
        "Is the kit still 680?",
        "The belt is a 6 rib",
        "$800 for the clutch labor",
    ],
)
def test_other_numbers_take_no_price_away(shop: Shop, message: str) -> None:
    start(shop, LISTED_KIT, CLUTCH)
    shop.say(message, "All right.")
    assert "$680.00" in row(shop)


def test_the_note_doesnt_repeat_what_the_quote_already_has(shop: Shop) -> None:
    lines = [new("material", "Engine oil 5W-30", "5"), new("part", "Spark plugs", "4")]
    message = "2015 Mustang GT, the 5.0L, 5 quarts of oil and 4 plugs, 90k miles, figure 2 hours"
    work = new("labour", "Tune up", "", hours_words="figure 2 hours")
    reply = shop.say(message, [job(engine="5.0"), add(*lines, work)], "Added.")
    assert note(reply) == ""
    assert "Check the engine" not in reply, "5.0L is the 5.0"


# --- How many, or a price ------------------------------------------------------------------------

EACH = sell("12 each", "L2")


@pytest.mark.parametrize(
    "calls",
    [[EACH], [quantity("20", "L2"), EACH], [sell("kit"), EACH], [sell("20"), EACH]],
    ids=["left out", "as how many", "no number", "as the price"],
)
@pytest.mark.parametrize(
    "message",
    [
        "Kit is 20 plugs are 12 each",
        "kit 20 plugs 12 each",
        "sell the kit to him for 20 plugs are 12 each",
        "kit goes for twenty plugs 12 each",
    ],
)
def test_how_many_never_swallows_the_price_before_it(
    shop: Shop, message: str, calls: list[Call]
) -> None:
    """The 20 can be the price of the kit. So the kit waits, and doesn't keep the list price."""
    start(shop, LISTED_KIT, PLUGS)
    _, reply = told(shop, message, *calls)
    assert waits(shop)
    assert "$12.00" in row(shop, 2)
    assert "**Total" not in reply
    refused, reply = told(shop, "the kit is 20", sell("kit is 20"))
    assert refused == [False]
    assert "| 1 | $20.00 | $20.00 |" in reply


def test_how_many_never_swallows_the_hours_before_it(shop: Shop) -> None:
    start(shop, CLUTCH, PLUGS)
    told(shop, "figure 8 hours", hours("figure 8 hours"))
    told(shop, "clutch is 9 plugs are 12 each", EACH)
    assert "**needs the hours**" in row(shop)


@pytest.mark.parametrize(
    ("message", "calls", "kit", "plugs"),
    [
        ("Kit 20, 4 plugs 12 each", [sell("Kit 20"), EACH], "$20.00", "$12.00"),
        ("kit 20 4 plugs, 12 each", [EACH], "**needs your price**", "$12.00"),
        ("swap the kit, 4 plugs 12 each", [EACH], "$680.00", "$12.00"),
        ("4 plugs 12 each and the kit", [EACH], "$680.00", "$12.00"),
        ("kit and 4 plugs", [("show_quote", {})], "$680.00", "needs your price"),
        ("swap the kit 4 plugs and the coil", [("show_quote", {})], "$680.00", "needs your price"),
        ("the clutch job needs 4 plugs", [("show_quote", {})], "$680.00", "needs your price"),
    ],
)
def test_how_many_still_is(
    shop: Shop, message: str, calls: list[Call], kit: str, plugs: str
) -> None:
    """In the first message and in a later one."""
    lines = [LISTED_KIT, PLUGS, new("part", "Ignition coil")]
    start(shop, *lines)
    told(shop, message, *calls)
    assert kit in row(shop, 1)
    assert plugs in row(shop, 2)
    shop.history.clear()
    shop.say(f"2015 Mustang GT, {message}", [job(), add(*lines)], calls, "Ok.", chat="new")
    reply = shop.say("Show me", [("show_quote", {})], "Here.", chat="new")
    first, second = (ln for ln in reply.splitlines() if ln.startswith(("| 1 |", "| 2 |")))
    assert kit in first
    assert plugs in second


# --- What the quote shows ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("message", "words", "shown"),
    [
        ("go 450 on the kit if he waits", "450", "go 450 on the kit if he waits"),
        ("Kit is 450. No wait, ask me tomorrow", "Kit is 450", "kit is 450. no wait, ask me"),
        ("Kit is 450. Flywheel is 320", "Kit is 450", "kit is 450. flywheel is 320"),
        ("Kit is 450. He pays by card", "450", "kit is 450”"),
    ],
)
def test_the_whole_sentence_stands_beside_the_price(
    shop: Shop, message: str, words: str, shown: str
) -> None:
    """The AI quotes a piece. The owner sees the "if" and the "no, wait" as well."""
    start(shop, KIT)
    assert f"You wrote “{shown}" in told(shop, message, sell(words))[1]


def test_a_long_sentence_is_cut_around_the_number(shop: Shop) -> None:
    """The versions before this one take 160 characters, and refuse the quote if it is more."""
    start(shop, KIT)
    clutter = "he drives it to work and back every day " * 5
    message = f"{clutter}so go 450 on the kit {clutter}"
    told(shop, message, sell("go 450 on the kit"))
    told(shop, f"{clutter}it costs me 285 {clutter}", cost("it costs me 285"))
    (quote,) = shop.client.get(API + "/estimates").json()
    (line,) = shop.client.get(f"{API}/estimates/{quote['id']}").json()["document"]["lines"]
    assert len(line["source"]) <= 160
    assert "go 450 on the kit" in line["source"]


# --- A line that waits, whatever the AI does with it --------------------------------------------


@pytest.mark.parametrize(
    "steps",
    [
        [REMOVE, add(LISTED_KIT)],
        [add(LISTED_KIT), REMOVE],
        [SUPPLIED, REMOVE, add(LISTED_KIT)],
        [quantity("2"), REMOVE, add(LISTED_KIT)],
    ],
    ids=["removed and added", "added and removed", "supplied", "another quantity"],
)
@pytest.mark.parametrize("when", ["at once", "later"])
def test_a_line_that_waits_still_does(shop: Shop, steps: list[Call], when: str) -> None:
    start(shop, KIT)
    refused, _ = told(shop, "Sell the clutch kit for four fifty", sell("four fifty"))
    assert refused == [True]
    if when == "at once":
        told(shop, "Take it off and put it back", *steps)
    else:
        for step in steps:
            told(shop, "And now?", step)
    assert "680" not in row(shop)
    assert waits(shop)


def test_another_item_is_not_held(shop: Shop) -> None:
    start(shop, WHEEL)
    told(shop, "Sell the flywheel for four fifty", sell("four fifty"), REMOVE, add(LISTED_KIT))
    assert "$680.00" in row(shop)


@pytest.mark.parametrize("second", ["no, make it four fifty", "no, 440 to 460"])
def test_a_second_price_in_the_message_that_cannot_be_used(shop: Shop, second: str) -> None:
    """The first one was read. It is not what the owner wants to charge."""
    start(shop, KIT)
    message = f"sell the kit for 300, {second}"
    refused, _ = told(shop, message, sell("sell the kit for 300"), sell(second))
    assert refused == [False, True]
    assert saved(shop) == OPEN


def test_a_bad_quote_of_the_same_words_keeps_the_price(shop: Shop) -> None:
    start(shop, KIT)
    message = "go 450 on the kit, it runs me 285"
    refused, _ = told(shop, message, sell("go 450 on the kit"), sell(message))
    assert refused == [False, True]
    assert saved(shop)["unit_price"] == "450"


# --- Other answers in the same message ----------------------------------------------------------


def test_a_yes_to_the_hours_with_a_price_for_the_kit(shop: Shop) -> None:
    chat.past_clutch_job(shop)
    reply = start(shop, KIT, new("labour", "Replace clutch", ""))
    assert "Suggested from" in reply
    calls = [sell("the kit is 450"), accept("the hours are fine", "L2")]
    refused, reply = told(shop, "the hours are fine, the kit is 450", *calls)
    assert refused == [False, False]
    assert "uggested" not in reply
    assert note(reply) == ""


def test_a_line_that_changed_meanwhile_needs_to_be_seen_first(shop: Shop) -> None:
    chat.past_clutch_job(shop)
    start(shop, KIT, new("labour", "Replace clutch", ""))
    calls = [job(work="Front brakes"), accept("the hours are fine", "L2")]
    refused, _ = told(shop, "it's for the brakes. the hours are fine", *calls)
    assert refused == [False, True]
