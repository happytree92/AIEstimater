"""Numbers in the model's own sentences (ADR-0042): no amount shows, everything else may.

`tests/integration/test_shown_numbers.py` checks the same through the chat.
"""

import json
from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from estimator.tools.prose import NO_HOURS, NOT_CHECKED, checked, known, without_prices

SAID = [
    "Clutch on a 2015 Mustang GT with the 5.0, 180k miles. Later a 408 stroker, for 2 grand",
    "The bearing is 40 plus tax and use 10 hours, 8 spark plugs. Pads 89, seal: 31",
]
KNOWN = known(
    [*SAID, "2015 Ford Mustang GT", "DOT 4 brake fluid", "8.8 rear axle seals"],
    codes=["QVX-30110", "04465"],
    counts=[("1", "Clutch kit"), ("8", "Spark plugs"), ("2", "Front rotor")],
    hours={"10", "11", "2.5"},
    percentages=[("tax", Decimal("6"))],
    replies=["Last time took 7 hours. The LS3 holds 8.5 quarts."],
)


def clean(text: str) -> str:
    return checked(text, KNOWN, price="(see the quote)")[0]


@pytest.mark.parametrize(
    ("text", "numbers"),
    [
        ("The kit runs about 450 and the flywheel is another 380.", 2),
        ("The total is five hundred.", 1),
        ("I would put it at 1,850 all up.", 1),
        ("Expect fourteen hours of labor.", 1),
        ("Expect fourteen labor hours.", 1),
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
        ("Line 450 of the budget.", 1),
        ("Sales tax is eight percent.", 1),
        ("The plugs run twelve each.", 1),
        ("Oil is nine a quart.", 1),
        ("Usually eight to ten hours.", 1),
        ("It takes about an hour.", 1),
        ("It takes an hour and a half.", 1),
        ("That is a two-day job.", 1),
        ("The total is five.", 1),
        ("It is **14** hours.", 1),
        ("The price is 5.0.", 1),
        ("It is $5.0L.", 1),
        # The number is an amount, whatever it looks like.
        ("The 89 pads are the better ones.", 1),
        ("The 1995 kit is the better one.", 1),
        ("The 680 stroker kit is on sale.", 1),
        ("A 450 valve job.", 1),
        ("Around the 1.2k mark, or the 2.5 grand mark.", 2),
        ("Total=2047, KIT-680, Pads@89.", 3),
        ("Kit: 680 / Plugs: 51.20 / Tax: 1,200", 3),
        ("Your cost is five-forty, plus 0.055 a foot.", 2),
        ("Lines 1 and 2, $40.", 1),
        ("Lines 1 and 2, 40 dollars.", 1),
        ("Your 40 for the bearing is in.", 1),
        ("- Seal: 31\n- Pads: 89", 2),
        ("$8 spark plugs.", 1),
        ("It is \u0667\u0664\u0668 with tax.", 1),
        ("In 2015 dollars.", 1),
        ("75. That is the price.", 1),
    ],
)
def test_amounts_and_hours_that_nobody_gave_go(text: str, numbers: int) -> None:
    result, removed = checked(text, KNOWN, price="(see the quote)")
    assert removed == numbers, result
    assert result.count("(see the quote)") + result.count(NO_HOURS) == numbers, result
    left = result.replace("(see the quote)", "").replace(NO_HOURS, "")
    left = left.replace("Lines 1 and 2", "")
    assert not any(c.isnumeric() for c in left), result
    assert NOT_CHECKED not in result
    words = ("hundred", "fourteen", "eighteen", "fifty", "grand", "twelve", "eight", "six", "five")
    for word in (*words, "nine", "hour", "half", "couple"):
        assert word not in left, result


@pytest.mark.parametrize(
    "text",
    [
        "Two things I need from you: how many hours should I use, and what does the bearing cost?",
        "I added 8 spark plugs, DOT 4 brake fluid and the 8.8 rear axle seals.",
        "- Spark plugs \u00d7 8\n- Front rotors (2)\n- Clutch kit: 1",
        "QVX-30110 fits the 2015 Mustang GT. Last time took 11 hours, and I used ten hours here.",
        "I used two and a half hours.",
        "It was 7 hours last time.",
        "1. Confirm the hours.\n2. Give me the bearing price.",
        "Line 2 still needs a price, and lines 3 and 4 need hours.",
        "One more question: is the customer paying by card?",
        "Does it have the 5.0L V8 or the 2.3L EcoBoost? The 5.0 V8 needs a different kit.",
        "Is it the 6-speed or the 10-speed, and DOT 3 or DOT 4?",
        "Is it the 5.0 or the 2.3?",
        "Is your 2015 a GT?",
        "Is it an F-150 with the 4x4 and 3.5 liter engine?",
        "I used **10** hours.",
        "They take one each.",
        "Is that for one plug or all 8?",
        "The 6% sales tax is in the total.",
        "With 180k on it, look at the rear main seal too.",
        "Part 04465 fits.",
        "I'm 100% sure that it fits.",
    ],
)
def test_known_numbers_and_plain_words_stay(text: str) -> None:
    assert clean(text) == text


@pytest.mark.parametrize(
    "text",
    [
        "Order 9 spark plugs",
        "Tighten the 10 new head bolts to 22 ft-lb, then turn them 90 degrees",
        "It holds 8.5 quarts",  # the app's own earlier reply is not a source
        'Use 7/16 inch studs and 3" pipe',
        "The 408 needs a 6.0 block",
        "Since 2011 the cars have a 4L60E",
        "Cylinder 3 shows 95 psi",
        "Ask for part 12611384",
    ],
)
def test_the_rest_is_marked(text: str) -> None:
    assert clean(f"{text}.") == f"{text} {NOT_CHECKED}."


def test_removed_numbers_are_counted() -> None:
    assert checked("It is 450. Or 380.", frozenset(), price="(gone)") == (
        "It is (gone). Or (gone).",
        2,
    )


@pytest.mark.parametrize(
    ("title", "left"),
    [
        ("F-150 Brakes: $588.30", "F-150 Brakes"),
        ("F-150 Brakes for 588 Dollars", "F-150 Brakes"),
        ("F-150 Brakes (588) and Rotors", "F-150 Brakes and Rotors"),
        ("F-150 Brakes, 14 Hours", "F-150 Brakes"),
        ("2015 Mustang Clutch, 10 Hours", "2015 Mustang Clutch, 10 Hours"),
        ("Head Bolts, 22 ft-lb", "Head Bolts, 22 ft-lb"),
        ("Make the total 588.30.", "Make the total."),
    ],
)
def test_a_title_closes_the_gap(title: str, left: str) -> None:
    assert without_prices(title, KNOWN)[0] == left
    fenced = f"```json\n{json.dumps({'title': title})}\n```"
    assert json.loads(without_prices(fenced, KNOWN)[0]) == {"title": left}


def test_a_tag_that_was_only_an_amount_goes() -> None:
    tags = json.dumps({"tags": ["Brakes", "$588", 588]})
    assert without_prices(tags, KNOWN) == ('{"tags": ["Brakes"]}', 2)


_WORDS = "x k a the to or and of half hundred grand hours each per quarts lines plugs V QV L"
_PIECES = [*"0159.,/-:$\u20ac%()*' \n\u00bd\u00b2\u0663\u2167\u202f", *_WORDS.split()]


@given(st.lists(st.sampled_from(_PIECES), max_size=20).map("".join))
def test_any_text_can_be_read(text: str) -> None:
    """A number that can't be worked out must never stop the reply."""
    known([text])
    checked(text, KNOWN, price="(see the quote)")
    without_prices(text, KNOWN)


@given(st.integers(41, 1899), st.sampled_from(["{} it is", "That is {}", "Kit {}", "Kit: {}, ok"]))
def test_a_number_that_nothing_explains_goes(amount: int, sentence: str) -> None:
    for written in (f"{amount}", f"{amount:,}", f"{amount}.50", f"**{amount}**"):
        result = clean(sentence.format(written))
        assert not any(c.isnumeric() for c in result), result
