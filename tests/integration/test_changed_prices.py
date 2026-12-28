"""After "knock 40 off", a new number may be the price or the amount off. The app asks (D-098).

A scripted model plays the AI, and quotes what it likes. Invented data only.
"""

import re
from typing import Any

import pytest

from tests.integration import test_quote_chat as chat
from tests.integration.test_ordinary_answers import CLUTCH, KIT, hours, row, sell, start, told
from tests.integration.test_quote_chat import Call, Shop, noting

shop = chat.shop
OFF, TIME = ("knock 40 off the kit", "40 off"), ("knock an hour off", "knock an hour off")


def begin(shop: Shop, *steps: tuple[str, Call], labor: str = "6 hours") -> None:
    """The kit is $508 and the clutch has hours. Then the owner says more."""
    start(shop, KIT, CLUTCH)
    told(shop, f"kit is 508, {labor}", sell("kit is 508"), hours(labor, "L2"))
    for step in steps:
        told(shop, *step)


def is_open(shop: Shop, position: int = 1) -> bool:
    return "you wrote “" in row(shop, position)


@pytest.mark.parametrize(
    "change", [OFF, ("10% off the kit", "10% off"), ("add 40 to it", "add 40")]
)
@pytest.mark.parametrize(
    ("message", "words"),
    [
        *(("make it 30", "make it 30"), ("make it 30", "30"), ("30", "30"), ("no, 30", "30")),
        *(("forget the 40 core", "40"), ("make it 30 instead of 40", "make it 30")),
        *(("30 on the kit", "30 on the kit"), ("make it 15 then", "make it 15"), ("60", "60")),
        *(("actually 100", "100"), ("it's 30", "it's 30"), ("make it 30, not 40", "30")),
    ],
)
def test_a_bare_number_after_a_change_is_asked_about(
    shop: Shop, change: tuple[str, str], message: str, words: str
) -> None:
    begin(shop, (change[0], sell(change[1])))
    for _ in range(2):
        refused, reply = told(shop, message, sell(words))
        assert refused == [True]
        assert "**Total" not in reply
        assert is_open(shop)
    assert told(shop, "the kit is 420", sell("the kit is 420"))[0] == [False]
    assert "| $420.00 |" in row(shop)


@pytest.mark.parametrize("message", ["make it 2", "2 hours", "make it 2 hours", "half an hour"])
def test_the_same_for_hours(shop: Shop, message: str) -> None:
    begin(shop, (TIME[0], hours(TIME[1], "L2")))
    assert told(shop, message, hours(message, "L2"))[0] == [True]
    assert is_open(shop, 2)
    assert told(shop, "5 hours total", hours("5 hours", "L2"))[0] == [False]
    assert "| 5 hr |" in row(shop, 2)


@pytest.mark.parametrize(
    "settled", [("so 468", sell("468")), ("never mind", sell("never mind"))], ids=["new", "old"]
)
def test_right_after_a_change_was_settled(shop: Shop, settled: tuple[str, Call]) -> None:
    begin(shop, (OFF[0], sell(OFF[1])), settled)
    assert not is_open(shop)
    assert told(shop, "make it 30", sell("make it 30"))[0] == [True]
    assert is_open(shop)


@pytest.mark.parametrize(
    ("message", "charged"),
    [
        *(("the kit is 30", "30"), ("30 for the kit", "30")),
        *(("the new price is 30", "30"), ("sell it for 30", "30"), ("so 468", "468")),
        *(("460", "460"), ("make it 520", "520")),
    ],
)
def test_words_for_the_whole_price_count(shop: Shop, message: str, charged: str) -> None:
    begin(shop, (OFF[0], sell(OFF[1])))
    assert told(shop, message, sell(message))[0] == [False]
    assert f"| ${charged}.00 |" in row(shop)


@pytest.mark.parametrize(
    ("question", "message", "works"),
    [
        ("What is the whole price of the kit now?", "30", False),
        ("What is the whole price of the kit now?", "460", True),
        ("What is the whole price of the kit now?", "the kit is 30", True),
        ("Is that the new price?", "yes", True),
        ("Is that the new price?", "no", False),
        ("Is that the new price or the amount off?", "the new price", True),
        ("Is that the new price or the amount off?", "yes", False),
        ("What is the new price?", "yes", False),
        ("Is 30 the new price or the amount off?", "30", False),
        ("Is 30 the new price or the amount off?", "the new price", True),
        ("Is 30 the new price or the amount off?", "the amount off", False),
        ("Is 30 the new price or the amount off?", "not the price", False),
        ("Anything else?", "good price", False),
    ],
)
def test_the_answer_to_the_question_counts(
    shop: Shop, question: str, message: str, works: bool
) -> None:
    begin(shop, (OFF[0], sell(OFF[1])))
    shop.say("make it 30", [sell("make it 30")], question)
    quote = message if re.search(r"\d", message) else "30"
    assert told(shop, message, sell(quote))[0] == [not works]
    assert is_open(shop) is not works


def test_what_is_left_of_two_hours(shop: Shop) -> None:
    begin(shop, (TIME[0], hours(TIME[1], "L2")), labor="2 hours")
    assert told(shop, "1 hour", hours("1 hour", "L2"))[0] == [False]
    assert "| 1 hr |" in row(shop, 2)


def test_an_hour_more_is_not_one_hour(shop: Shop) -> None:
    begin(shop, ("add an hour", hours("add an hour", "L2")), labor="2 hours")
    assert told(shop, "1 hour", hours("1 hour", "L2"))[0] == [True]
    assert is_open(shop, 2)


@pytest.mark.parametrize(
    "message",
    [
        *("never mind the 450", "forget the 450", "skip the 450, keep the old price"),
        *("scratch the 450", "drop the 450", "no 450", "not 450", "450 is too much"),
        *("450 is way too high", "450 was wrong", "450 is out", "the 450 is too low"),
    ],
)
@pytest.mark.parametrize("before", [(), (("kit is 450 with a $50 discount", sell("450")),)])
@pytest.mark.parametrize("whole", [True, False])
def test_a_number_that_its_message_rejects_is_no_price(
    shop: Shop, message: str, before: tuple[tuple[str, Call], ...], whole: bool
) -> None:
    begin(shop, *before)
    for later in (message, "ok thanks"):
        refused, _ = told(shop, later, sell(message if whole else "450"))
        assert refused == [True] or "$508.00" in row(shop)
        assert "| $450.00 |" not in row(shop)


@pytest.mark.parametrize("chatter", ["call me at 5", "he paid 70 already", "it has 90 on it"])
@pytest.mark.parametrize("first", [True, False])
def test_a_number_for_something_else_is_not_the_old_price(
    shop: Shop, chatter: str, first: bool
) -> None:
    begin(shop)
    steps: list[tuple[str, list[Call]]] = [(chatter, []), (OFF[0], [sell(OFF[1])])]
    for message, calls in steps if first else reversed(steps):
        shop.say(message, calls or "All right.", *(["All right."] if calls else []))
    for message in ("actually 100", "make it 30"):
        assert told(shop, message, sell(message))[0] == [True], message
        assert is_open(shop)


@pytest.mark.parametrize("message", ["actually 100", "make it 30", "so 450"])
def test_an_unknown_old_price_is_asked_about(shop: Shop, message: str) -> None:
    start(shop, KIT, CLUTCH)
    for before in ("he paid 70 already", "knock 40 off the kit, call me at 60"):
        shop.say(before, "All right.")
    assert told(shop, message, sell(message))[0] == [True]
    assert "$" not in row(shop)


@pytest.mark.parametrize("change", [OFF, ("10% off the kit", "10% off")])
@pytest.mark.parametrize(
    "message",
    [
        *("30 bucks on the kit", "thirty on the kit", "30 dollars on the kit", "$30 on the kit"),
        *("make it 30 bucks even on the kit", "45 on the kit", "30 from the kit"),
    ],
)
def test_an_amount_on_the_kit_is_asked_about(
    shop: Shop, change: tuple[str, str], message: str
) -> None:
    begin(shop, (change[0], sell(change[1])))
    assert told(shop, message, sell(message))[0] == [True]
    assert is_open(shop)


@pytest.mark.parametrize(
    "message",
    [
        *("450 is high", "450 is too steep", "450 is a lot for a kit", "450 seems high"),
        *("450 would be too much", "450 for the kit is too high", "kit at 450 is too much"),
        *("450 is crazy", "450 is a rip off", "450 is not right", "450 was a mistake"),
        *("450 wont work", "450 no way", "no way 450", "not doing 450", "dont do 450"),
        *("can't charge 450", "nix the 450", "scrap the 450", "cancel the 450", "ignore the 450"),
    ],
)
def test_more_ways_to_reject_a_price(shop: Shop, message: str) -> None:
    begin(shop)
    assert told(shop, message, sell("450"))[0] == [True]
    assert "| $450.00 |" not in row(shop)


@pytest.mark.parametrize(
    ("message", "words"),
    [
        ("450 is out the door", "450 is out the door"),
        ("450 is out the door", "450"),
        ("no 450, leave the rest the same", "no 450"),
        *((m, m) for m in ("450 isn't too much", "450 would be good")),
        *(
            (m, "450")
            for m in (
                "508 is too much, 450",
                "kit is 450, 480 is too much",
                "cant do 508, do 450",
                "drop it to 450",
            )
        ),
        ("no 450, leave the rest the same", "450"),
    ],
)
def test_no_rejection(shop: Shop, message: str, words: str) -> None:
    begin(shop)
    shop.say("450 or 460 for the kit", "Which one?")
    assert told(shop, message, sell(words))[0] == [False]
    assert "| $450.00 |" in row(shop)


@pytest.mark.parametrize(
    "question",
    [
        *("What is the new price for the clutch kit?", "What is the full price of the kit now?"),
        *("What final price do you want for the clutch kit?", "What is the new price?"),
    ],
)
def test_a_question_for_the_price_does_not_make_a_small_number_one(
    shop: Shop, question: str
) -> None:
    begin(shop)
    shop.say(OFF[0], [sell(OFF[1])], question)
    either = "Is that the new price or the amount off?"
    seen: list[dict[str, Any]] = []
    calls = [sell("make it 30")]
    reply = shop.say("make it 30", calls, noting(seen, either))
    assert either in str(seen[0]), "the AI is told what to ask"
    assert either in reply, "nothing is taken out of the question"
    assert told(shop, "the new price", sell("30"))[0] == [False]
    assert "| $30.00 |" in row(shop)


@pytest.mark.parametrize(
    ("answer", "works"),
    [
        *((a, True) for a in ("The new price.", "yes the new price", "new price", "price")),
        *((a, True) for a in ("the whole price", "it's the full price", "that's the new price")),
        *((a, False) for a in ("less than the price", "take it from the price", "the old price")),
        *((a, False) for a in ("whats the price now", "is that the price", "the price is wrong")),
    ],
)
def test_only_a_clear_answer_makes_it_the_price(shop: Shop, answer: str, works: bool) -> None:
    begin(shop, (OFF[0], sell(OFF[1])))
    shop.say("make it 30", [sell("make it 30")], "Is that the new price or the amount off?")
    assert told(shop, answer, sell("30"))[0] == [not works]
    assert is_open(shop) is not works


@pytest.mark.parametrize("message", ["labor is 4 hours", "labor 2 hours", "5 hours on the clutch"])
def test_hours_for_the_labor_count(shop: Shop, message: str) -> None:
    begin(shop, ("knock an hour off the labor", hours("knock an hour off the labor", "L2")))
    assert told(shop, message, hours(message, "L2"))[0] == [False]
    assert "Was 6 hr" not in row(shop, 2)


@pytest.mark.parametrize("message", ["9 hours seems like a lot", "9 hours is too much"])
def test_rejected_hours_do_not_count(shop: Shop, message: str) -> None:
    begin(shop)
    assert told(shop, message, hours(message, "L2"))[0] == [True]
    assert "| 9 hr |" not in row(shop, 2)


@pytest.mark.parametrize("message", ["30 below the price", "30 under the old price"])
def test_an_amount_below_the_price_is_none(shop: Shop, message: str) -> None:
    begin(shop, (OFF[0], sell(OFF[1])))
    assert told(shop, message, sell(message))[0] == [True]
