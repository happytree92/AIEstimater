"""How a line that waits is free again (roadmap 2.6): by the owner's words, not by the AI's.

A scripted model plays the AI. Invented data only.
"""

import pytest

from tests.integration import test_quote_chat as chat
from tests.integration.test_held_lines import NEEDS_HOURS
from tests.integration.test_ordinary_answers import (
    CLUTCH,
    KIT,
    LISTED_KIT,
    PLUGS,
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
from tests.integration.test_prices_left_out import note
from tests.integration.test_quote_chat import Call, Shop

shop = chat.shop


def discount(shop: Shop, *lines: dict[str, str]) -> None:
    """The kit is $450, and then the owner wants something else for it."""
    start(shop, KIT, *lines)
    told(shop, "go 450 on the kit", sell("go 450 on the kit"))
    told(shop, "knock $50 off the kit", sell("$50 off"))
    assert waits(shop)


# --- The old price stays --------------------------------------------------------------------------

STAYS = [
    *("never mind", "Nevermind, leave it", "leave it", "leave the kit as it was", "as it was"),
    *("keep the old price", "never mind keep the old price", "keep it", "same as before"),
    *("nah leave the kit alone", "never mind the $50 off, keep the old price", "yes, keep it"),
    "never mind the discount. he pays by card",
]


@pytest.mark.parametrize("message", STAYS)
def test_the_owner_takes_the_change_back(shop: Shop, message: str) -> None:
    discount(shop, WHEEL)
    refused, reply = told(shop, message, sell(message))
    assert refused == [False]
    assert "| 1 | $450.00 | $450.00 | You wrote “go 450 on the kit” |" in reply
    assert note(reply) == ""
    told(shop, "it runs me 285", cost("runs me 285"))
    assert "| $450.00 | $450.00 |" in row(shop), "it is the owner's price as before"


@pytest.mark.parametrize(
    "message",
    [
        *("don't keep the old price", "leave it, but take 20 off", "keep it under 400"),
        *("leave it open", "never mind the old price", "should we keep the old price?"),
        *("leave the flywheel as it was", "not the same as before", "keep it cheap"),
    ],
)
def test_other_words_dont_take_it_back(shop: Shop, message: str) -> None:
    discount(shop, WHEEL)
    refused, _ = told(shop, message, sell(message))
    assert refused == [True]
    assert waits(shop)


@pytest.mark.parametrize(
    ("question", "free"),
    [
        ("Should the old price stay?", True),
        ("Ok. Do you want to keep the kit as it was?", True),
        ("Keep the old price, or a new one?", False),
        ("Should I keep the discount?", False),
        ("Should the flywheel stay at the old price?", False),
        ("Anything else?", False),
    ],
)
def test_a_yes_counts_for_the_question_before_it(shop: Shop, question: str, free: bool) -> None:
    discount(shop, WHEEL)
    shop.say("hm", question)
    refused, _ = told(shop, "yep", sell("yep"))
    assert refused == [not free]
    assert waits(shop) is not free


def test_a_list_price_and_hours_come_back_too(shop: Shop) -> None:
    start(shop, LISTED_KIT, CLUTCH)
    told(shop, "figure 8 hours", hours("figure 8 hours", "L2"))
    calls = [sell("the kit is 600 to 650"), hours("9 or 10 hours", "L2")]
    told(shop, "the kit is 600 to 650, 9 or 10 hours", *calls)
    assert waits(shop)
    assert NEEDS_HOURS in row(shop, 2)
    calls = [sell("leave both as they were"), hours("leave both as they were", "L2")]
    refused, reply = told(shop, "leave both as they were", *calls)
    assert refused == [False, False]
    assert "| $680.00 | $680.00 | Parts list |" in reply
    assert "| 8 hr |" in reply


def test_words_that_change_nothing_hold_nothing(shop: Shop) -> None:
    start(shop, LISTED_KIT)
    told(shop, "leave it as it is", sell("leave it as it is"))
    assert "$680.00" in row(shop)


def test_the_price_for_another_quantity_doesnt_come_back(shop: Shop) -> None:
    discount(shop)
    told(shop, "make it 2", quantity("2"))
    refused, _ = told(shop, "keep the old price", sell("keep the old price"))
    assert refused == [True]
    assert waits(shop)


# --- Cost plus markup -----------------------------------------------------------------------------


@pytest.mark.parametrize("words", ["cost plus markup", "runs me 285"])
def test_cost_plus_markup_uses_the_cost_from_before(shop: Shop, words: str) -> None:
    start(shop, KIT)
    told(shop, "kit runs me 285", cost("runs me 285"))
    told(shop, "sell it for four fifty", sell("four fifty"))
    refused, reply = told(shop, "just do my cost plus markup", markup(words))
    assert refused == [False]
    assert "| $356.25 | $356.25 |" in reply


def test_a_cost_that_changed_since_is_not_used(shop: Shop) -> None:
    start(shop, KIT)
    told(shop, "kit runs me 285", cost("runs me 285"))
    told(shop, "my cost went up 20", cost("went up 20"))
    refused, _ = told(shop, "cost plus markup", markup("cost plus markup"))
    assert refused == [True]
    assert waits(shop)


# --- The number finds another line ---------------------------------------------------------------


def test_the_line_that_was_tried_first_is_free_in_the_next_message(shop: Shop) -> None:
    start(shop, LISTED_KIT, WHEEL)
    refused, _ = told(shop, "we get 320 for that installed", sell("320"))
    assert refused == [True]
    assert waits(shop)
    refused, reply = told(shop, "the flywheel is 320", sell("flywheel is 320", "L2"))
    assert refused == [False]
    assert "$680.00" in row(shop, 1)
    assert "**Total $1,100.00**" in reply


@pytest.mark.parametrize("message", ["knock 50 off the kit", "sell the kit for 50 with labor"])
def test_the_same_number_on_another_line_frees_no_line_that_was_named(
    shop: Shop, message: str
) -> None:
    start(shop, LISTED_KIT, WHEEL)
    told(shop, message, sell("50"))
    told(shop, "the flywheel is 50", sell("flywheel is 50", "L2"))
    assert waits(shop)


# --- What the owner sees -------------------------------------------------------------------------


def test_the_quote_says_why_a_line_waits(shop: Shop) -> None:
    start(shop, LISTED_KIT, WHEEL)
    _, reply = told(shop, "give me 10% off the kit", sell("10% off the kit"))
    assert "| **needs your price** | Because you wrote “give me 10% off the kit” |" in reply
    assert "| 2 | Flywheel | 1 |  | **needs your price** |  |" in reply


def test_a_cost_is_easy_to_see(shop: Shop) -> None:
    start(shop, KIT)
    _, reply = told(shop, "kit runs me 285", cost("runs me 285"))
    assert "| You wrote “kit runs me 285”, your cost $285.00, plus 25 % markup |" in reply
    _, reply = told(shop, "sell it for 450", sell("sell it for 450"))
    assert "markup" not in reply


def test_a_price_for_something_else_is_only_said(shop: Shop) -> None:
    start(shop, KIT)
    message = "Kit 240, stat 22"
    refused, reply = told(shop, message, sell("Kit 240"))
    assert refused == [False]
    assert "| $240.00 | $240.00 |" in reply
    assert note(reply) == "stat 22."


@pytest.mark.parametrize("message", ["4 plugs at 48", "4 plugs at 48, that's for all 4"])
def test_a_price_for_several_is_asked_about(shop: Shop, message: str) -> None:
    calls: list[Call] = [sell("4 plugs at 48"), sell("48")]
    start(shop, PLUGS)
    assert told(shop, message, *calls)[0] == [True, True]
    assert waits(shop)
    refused, reply = told(shop, "12 each", sell("12 each"))
    assert refused == [False]
    assert "| 4 | $12.00 | $48.00 |" in reply
