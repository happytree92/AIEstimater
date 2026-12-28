"""Reading the tax, labor rate or markup from the owner's words (change 2.7). Invented words."""

import re
from decimal import Decimal

import pytest

from estimator.tools.owner_words import RefusedError
from estimator.tools.rate_words import Known, Which, read_rate
from estimator.tools.render import START

TAX_ASKED = "What sales tax rate should I use?"
BOTH_ASKED = "What sales tax rate and markup should I use?"


def rate(
    which: Which,
    words: str,
    *messages: str,
    reply: str = "",
    is_set: bool = False,
    known: Known | None = None,
) -> Decimal:
    said = messages or (words,)
    replies = [reply] * len(said)
    return read_rate(words, said, which, replies, is_set=is_set, known=known or Known()).value


@pytest.mark.parametrize(
    ("which", "words", "value"),
    [
        ("tax", "sales tax is 6.25%", "6.25"),
        ("tax", "tax is 8.875", "8.875"),
        ("tax", "six and a quarter percent tax", "6.25"),
        ("tax", "charge him 0 percent tax", "0"),
        ("tax", "change the tax to 7 percent", "7"),
        ("tax", "tax: 6%", "6"),
        ("tax", "add 6% tax", "6"),
        ("markup", "mark everything up 25 percent", "25"),
        ("markup", "my usual markup is 40", "40"),
        ("markup", "25% markup on parts", "25"),
        ("labor", "120/hr", "120"),
        ("labor", "we charge $119.50 an hour", "119.50"),
        ("labor", "labor rate should be 130", "130"),
        ("labor", "shop rate is a hundred", "100"),
    ],
)
def test_a_plain_statement_is_read(which: Which, words: str, value: str) -> None:
    assert rate(which, words) == Decimal(value)


@pytest.mark.parametrize(
    ("which", "words"),
    [
        ("tax", "not 6 percent tax"),
        ("tax", "tax was 6 percent"),
        ("tax", "is the tax 6 percent?"),
        ("tax", "6 percent tax on parts"),
        ("tax", "tax is about 6 percent"),
        ("tax", "6 or 7 percent tax"),
        ("tax", "tax is 6 & 3/4 percent"),
        ("tax", "tax is 6 and 7/8 percent"),
        ("tax", "tax is .06"),
        ("tax", "tax is 1.06"),
        ("tax", "tax is $6"),
        ("tax", "tax is -6%"),
        ("tax", "raise the tax 2 percent"),
        ("tax", "6 percent"),
        ("tax", "101 percent tax"),
        ("tax", "the discount is 10 percent"),
        ("tax", "markup is 25 percent"),
        ("tax", "no tax"),
        ("markup", "30% markup on the alternator"),
        ("markup", "mark it up 25 percent"),  # "it" can be one part
        ("markup", "markup is 1.4"),
        ("markup", "10% off"),
        ("labor", "labor is $120"),
        ("labor", "labor is 1.5 hours"),
        ("labor", "labor is $120 an hour for the clutch"),
        ("labor", "$20 off the labor rate"),
        ("labor", "labor rate is 6 percent"),
        ("labor", "labor is $0 an hour"),
        ("labor", "the machine shop bills $90 an hour"),
    ],
)
def test_anything_else_is_asked(which: Which, words: str) -> None:
    with pytest.raises(RefusedError):
        rate(which, words)


def test_a_percentage_added_to_a_known_rate_may_mean_more() -> None:
    assert rate("tax", "add 2 percent tax") == 2
    with pytest.raises(RefusedError):
        rate("tax", "add 2 percent tax", is_set=True)


@pytest.mark.parametrize("message", ["6 percent tax, no, 7", "6 percent tax. Actually 7"])
def test_a_correction_right_after_it_counts(message: str) -> None:
    with pytest.raises(RefusedError):
        rate("tax", "6 percent tax", message)


def test_the_last_word_on_a_rate_counts() -> None:
    for messages in (["tax is 6 percent, make that tax 7"], ["tax is 6 percent", "tax is 7"]):
        with pytest.raises(RefusedError):
            rate("tax", "tax is 6 percent", *messages)
    assert rate("tax", "tax is 7", "tax is 6 percent", "tax is 7") == 7


def test_rates_in_one_message_keep_apart() -> None:
    said = "Kit is $285, 6% tax, 25% markup and labor is $120 an hour, 1.5 hours"
    known = Known(places=frozenset({0, 4}), items=frozenset({"clutch", "kit"}))
    assert rate("tax", "6%", said, known=known) == 6
    assert rate("markup", "25%", said, known=known) == 25
    assert rate("labor", "$120 an hour", said, known=known) == 120
    with pytest.raises(RefusedError):  # the price of the kit is not on the quote yet
        rate("tax", "6%", said, known=Known(places=frozenset({4})))
    for which, words in (("tax", "25%"), ("markup", "6%"), ("labor", "$285")):
        with pytest.raises(RefusedError):
            rate(which, words, said, known=known)  # type: ignore[arg-type]  # the literals above


@pytest.mark.parametrize(
    ("which", "words", "reply", "is_read"),
    [
        ("tax", "6", TAX_ASKED, True),
        ("tax", "it's 6 percent", TAX_ASKED, True),
        ("markup", "25", TAX_ASKED, False),
        ("tax", "6", BOTH_ASKED, False),
        ("tax", "6%", BOTH_ASKED, False),
        ("tax", "6", TAX_ASKED + " What does the alternator cost you?", False),
        ("tax", "6%", TAX_ASKED + " What does the alternator cost you?", True),
        ("tax", "10% off", TAX_ASKED, False),
        ("labor", "120", "What do you charge per hour?", True),
        ("labor", "1.5", "What do you charge per hour?", False),
        ("tax", "6", f"Here it is.\n\n{START}1\n\nthe quote needs a sales tax rate.", True),
        ("tax", "6", f"Is it the 2.5?\n\n{START}1\n\nthe quote needs a sales tax rate.", False),
        ("tax", "6", f"{START}1\n| **needs a markup** |\nneeds a sales tax rate.", False),
    ],
)
def test_a_number_alone_answers_only_a_question_for_it(
    which: Which, words: str, reply: str, is_read: bool
) -> None:
    if is_read:
        assert rate(which, words, reply=reply) == Decimal(re.sub(r"[^\d.]", "", words))
    else:
        with pytest.raises(RefusedError):
            rate(which, words, reply=reply)
