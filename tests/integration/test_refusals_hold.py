"""Whatever the app refuses for a line holds that line, readable or not (roadmap 2.6, D-098).

The list of forms that the app can read never ends. So a refusal holds its line without asking
what was refused. A scripted model plays the AI. Invented data only.
"""

import pytest

from tests.integration import test_quote_chat as chat
from tests.integration.test_held_lines import NEEDS_HOURS, REMOVE_WORK
from tests.integration.test_ordinary_answers import (
    CLUTCH,
    KIT,
    LISTED_KIT,
    PLUGS,
    REMOVE,
    WHEEL,
    cost,
    hours,
    row,
    sell,
    start,
    told,
    waits,
)
from tests.integration.test_prices_left_out import note
from tests.integration.test_quote_chat import Call, Shop, add, new

shop = chat.shop

SHOW: Call = ("show_quote", {})

# What the owner says about the kit, and the words that the AI quotes. The app can use none of it.
REFUSED = [
    ("10% discount on the kit", "10% discount"),
    ("15% less", "15% less"),
    ("10% cheaper", "10% cheaper"),
    ("sell the kit for 1995", "1995"),
    ("kit is 1.200", "1.200"),
    ("45 n 50 cents", "45 n 50 cents"),
    ("the kit goes for five hunnert", "five hunnert"),  # nobody planned for these
    ("make it a C-note and change", "a C-note and change"),
    ("sell the kit for 709 with labor", "709"),
    ("now its 520 the dealer went up", "now its 520"),
    ("was 185 now its 205, supplier went up", "now its 205"),
    ("bump the kit 5 percent", "5 percent"),
]
BEFORE: dict[str, tuple[dict[str, str], str, list[Call]]] = {
    "a listed price": (LISTED_KIT, "", []),
    "an earlier price": (KIT, "go 185 on the kit", [sell("go 185 on the kit")]),
    "a cost": (KIT, "kit runs me 150", [cost("kit runs me 150")]),
}


@pytest.mark.parametrize(("message", "words"), REFUSED)
@pytest.mark.parametrize("before", BEFORE)
@pytest.mark.parametrize("labor", [True, False], ids=["with labor", "without"])
def test_what_is_refused_holds_the_line(
    shop: Shop, message: str, words: str, before: str, labor: bool
) -> None:
    """Also after other topics, and after the line is removed and added again."""
    line, said, calls = BEFORE[before]
    start(shop, line, *([CLUTCH] if labor else []))
    if labor:
        told(shop, "figure 9 hours", hours("figure 9 hours", "L2"))
    if said:
        assert told(shop, said, *calls)[0] == [False]
    refused, reply = told(shop, message, sell(words))
    assert refused == [True]
    assert "**Total" not in reply
    assert "you wrote “" in row(shop)
    assert waits(shop)
    if labor:
        assert "| 9 hr |" in row(shop, 2), "never the labor instead"
    told(shop, "He pays by card", ("set_card_payment", {"by_card": True}))
    assert waits(shop)
    told(shop, "Take it off and put it back", REMOVE, add(LISTED_KIT))
    assert "680" not in shop.say("Show me", [SHOW], "Here.")
    kit = "L3" if labor else "L1"
    refused, reply = told(shop, "ok 400 for the kit", sell("400 for the kit", kit))
    assert refused == [False]
    assert "| $400.00 | $400.00 |" in reply


@pytest.mark.parametrize("words", ["2 days", "a day n change", "10% less"])
def test_a_time_that_is_refused_holds_the_labor(shop: Shop, words: str) -> None:
    start(shop, KIT, CLUTCH)
    told(shop, "figure 8 hours", hours("figure 8 hours", "L2"))
    refused, reply = told(shop, f"more like {words}", hours(words, "L2"))
    assert refused == [True]
    assert f"{NEEDS_HOURS} | Was 8 hr, until you wrote “more like {words}”" in reply


@pytest.mark.parametrize(
    ("message", "calls"),
    [
        ("Put 4 plugs on it", [sell("4 plugs")]),
        ("ok thanks", [sell("$450")]),  # the owner never wrote it
        ("yep", [sell("yep")]),
    ],
    ids=["how many", "not the owner's words", "a yes"],
)
def test_the_exceptions_hold_nothing(shop: Shop, message: str, calls: list[Call]) -> None:
    start(shop, PLUGS | {"part_id": "7008"})
    refused, _ = told(shop, message, *calls)
    assert refused == [True]
    assert not waits(shop)


@pytest.mark.parametrize(
    "words", ["go 300 to 320 on it", "kit costs me 700"], ids=["unclear", "above the price"]
)
def test_a_cost_that_is_refused_holds_an_accepted_price(shop: Shop, words: str) -> None:
    start(shop, KIT)
    told(shop, "go 450 on the kit", sell("go 450 on the kit"))
    refused, reply = told(shop, words, cost(words))
    assert refused == [True]
    assert f"Was $450.00, until you wrote “{words}”" in reply


# --- A price in the same message doesn't excuse the rest ------------------------------------------


@pytest.mark.parametrize(
    "calls",
    [
        [sell("450"), sell("$50 discount")],
        [sell("$50 discount"), sell("450")],
        [sell("450")],
    ],
    ids=["price first", "change first", "only the price"],
)
@pytest.mark.parametrize(
    "message", ["kit is 450 with a $50 discount", "with a $50 discount the kit is 450"]
)
def test_a_fresh_price_doesnt_excuse_a_change(shop: Shop, message: str, calls: list[Call]) -> None:
    start(shop, KIT, WHEEL)
    _, reply = told(shop, message, *calls)
    assert "Was $450.00, until you wrote" in reply
    assert waits(shop)


@pytest.mark.parametrize("words", ["1.200", "twelve hunnert"])
def test_a_fresh_cost_doesnt_excuse_a_price_that_was_refused(shop: Shop, words: str) -> None:
    start(shop, KIT)
    message = f"kit is {words}, runs me 900"
    refused, _ = told(shop, message, sell(words), cost("runs me 900"))
    assert refused == [True, False]
    assert waits(shop)


def test_a_price_to_him_is_not_settled_by_a_later_cost(shop: Shop) -> None:
    start(shop, KIT)
    told(shop, "five hunnert to him", sell("five hunnert"))
    refused, _ = told(shop, "it runs me 285", cost("runs me 285"))
    assert refused == [True]
    assert waits(shop)


def test_a_clumsy_first_try_is_forgotten(shop: Shop) -> None:
    """The AI quoted too few or too many words, and then the right ones."""
    start(shop, KIT, WHEEL)
    message = "sell the kit for 450, the wheel is 320"
    calls = [sell("sell the kit"), sell(message), sell("450"), sell("320", "L2")]
    refused, reply = told(shop, message, *calls)
    assert refused == [True, True, False, False]
    assert "| 1 | $450.00 | $450.00 |" in reply
    assert "**Total" in reply


# --- The AI calls no tool ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("message", "held"),
    [
        ("knock 40 off the kit", [True, False]),
        ("knock 1 hour off the clutch", [False, True]),
        ("take 10% off the kit", [True, False]),
        ("bump the kit 5 percent", [True, False]),
        ("kit is half off", [True, False]),
        ("kit goes up by 20", [True, False]),
        ("kit 4,50", [True, False]),
        ("knock an hour off", [False, True]),
        ("kit is 1.200", [True, False]),
        ("sell the kit for 709 with labor", [True, False]),
        ("sell the kit for 709, labor included", [True, False]),
        ("the clutch took 10 hours", [False, True]),
        ("the kit has a 2 day wait", [False, False]),
        ("the pads are at 10 percent", [False, False]),
    ],
)
def test_nothing_is_passed_over_in_silence(shop: Shop, message: str, held: list[bool]) -> None:
    start(shop, LISTED_KIT, CLUTCH, new("part", "Front pads"))
    told(shop, "figure 9 hours", hours("figure 9 hours", "L2"))
    reply = shop.say(message, "All right.")
    if any(held):
        assert "you wrote “" in reply, "the quote is drawn"
        assert note(reply)
    assert [waits(shop), NEEDS_HOURS in row(shop, 2)] == held


def test_a_question_about_the_price_itself_holds_nothing(shop: Shop) -> None:
    start(shop, KIT)
    told(shop, "go 450 on the kit", sell("go 450 on the kit"))
    shop.say("is 450 too much for the kit?", "No.")
    assert "| $450.00 | $450.00 |" in row(shop)
    shop.say("the kit is 50 too much", "Lower it?")
    assert waits(shop)


def test_a_change_that_the_ai_puts_on_the_wrong_line_is_still_said(shop: Shop) -> None:
    start(shop, KIT, WHEEL)
    told(shop, "go 450 on the kit", sell("go 450 on the kit"))
    _, reply = told(shop, "knock 40 off the kit", sell("knock 40 off", "L2"))
    assert note(reply) == "knock 40 off the kit."
    assert waits(shop, 1)
    assert waits(shop, 2)
    reply = shop.say("another 20 off then", "Off what?")
    assert note(reply) == "another 20 off."


# --- Labor -------------------------------------------------------------------------------------


def test_hours_from_before_the_hold_dont_end_it(shop: Shop) -> None:
    start(shop, KIT, CLUTCH)
    told(shop, "figure 8 hours", hours("figure 8 hours", "L2"))
    told(shop, "make it 10 to 12", hours("10 to 12", "L2"))
    again = new("labour", "Replace clutch", "", hours_words="figure 8 hours")
    told(shop, "Take it off and put it back", REMOVE_WORK, add(again))
    assert NEEDS_HOURS in row(shop, 2)
    told(shop, "11 then", REMOVE_WORK, add(again | {"hours_words": "11"}))
    assert "| 11 hr |" in row(shop, 2)


def test_the_labor_rate_doesnt_hold_the_hours(shop: Shop) -> None:
    start(shop, KIT, CLUTCH)
    told(shop, "figure 8 hours", hours("figure 8 hours", "L2"))
    message = "Labor rate should be 130"
    for calls in ([SHOW], [sell("130", "L2")], [hours("130", "L2"), SHOW]):
        _, reply = told(shop, message, *calls)
        assert "| 8 hr |" in row(shop, 2)
    assert note(reply) == "labor rate should be 130."
