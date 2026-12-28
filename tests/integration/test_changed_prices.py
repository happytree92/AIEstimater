"""After "knock 40 off", a new number may be the price or the amount off. The app asks (D-098).

A scripted model plays the AI, and quotes what it likes. Invented data only.
"""

import pytest

from tests.integration import test_quote_chat as chat
from tests.integration.test_ordinary_answers import CLUTCH, KIT, hours, row, sell, start, told
from tests.integration.test_quote_chat import Call, Shop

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
        ("What is the whole price of the kit now?", "30", True),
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
    assert told(shop, message, sell("30"))[0] == [not works]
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
