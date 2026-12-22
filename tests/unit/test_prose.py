"""Numbers in the model's own sentences (ADR-0039). The quote shows amounts, the model doesn't."""

import pytest

from estimator.tools.prose import without_numbers

SAID = ["Clutch on a 2015 Mustang GT", "The bearing is 40 plus tax and use 10 hours, 8 spark plugs"]


def clean(text: str) -> str:
    return without_numbers(
        text,
        said=SAID,
        results=['{"part_number": "QVX-30110", "description": "Clutch kit"}'],
        hours={"10", "11", "2.5"},
        names=["2015 Ford Mustang GT", "DOT 4 brake fluid", "8.8 rear axle seals", "Spark plugs"],
        counts={("8", "spark"), ("8", "plug")},
    )[0]


@pytest.mark.parametrize(
    ("text", "numbers"),
    [
        ("The kit runs about 450 and the flywheel is another 380.", 2),
        ("The total is five hundred.", 1),
        ("I would put it at 1,850 all up.", 1),
        ("Expect fourteen hours of labour.", 1),
        ("Expect fourteen labour hours.", 1),
        ("Roughly eighteen fifty, maybe two grand.", 2),
        ("It is about \u00bd of that, or 25%.", 2),
        ("Allow half an hour more, or a couple of hours.", 2),
        ("The bearing is 40 plus tax.", 1),  # the user typed 40, but the quote may differ
        ("Somewhere in the $1.2k range.", 1),
        ("Figure twelve bucks a plug.", 1),
        ("Around \uff14\uff15\uff10 all in.", 1),
        ("Budget 40ish for it.", 1),
        ("Sell it for \u20ac 99.", 1),
        ("Expect 12-14 hours.", 1),
        ("2015 is the total.", 1),
        ("Order 9 spark plugs.", 1),
        ("Line 450 of the budget.", 1),
    ],
)
def test_unknown_numbers_are_removed(text: str, numbers: int) -> None:
    result = clean(text)
    assert result.count("(see the quote)") == numbers, result
    left = result.replace("(see the quote)", "")
    assert not any(c.isnumeric() for c in left), result
    for word in ("hundred", "fourteen", "eighteen", "fifty", "grand", "twelve", "hour"):
        assert word not in left, result


@pytest.mark.parametrize(
    "text",
    [
        "Two things I need from you: how many hours should I use, and what does the bearing cost?",
        "I added 8 spark plugs, DOT 4 brake fluid and the 8.8 rear axle seals.",
        "QVX-30110 fits the 2015 Mustang GT. Last time took 11 hours, and I used ten hours here.",
        "I used two and a half hours.",
        "1. Confirm the hours.\n2. Give me the bearing price.",
        "Line 2 still needs a price, and lines 3 and 4 need hours.",
        "One more question: is the customer paying by card?",
    ],
)
def test_known_numbers_and_plain_words_stay(text: str) -> None:
    assert clean(text) == text


def test_removed_numbers_are_counted() -> None:
    text = "It is 450 or 380."
    assert without_numbers(text, said=[], results=[], hours=[], names=[], counts=[])[1] == 2
