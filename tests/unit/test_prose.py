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
        # The words that explain a number stand on its own line.
        ("- Filter: 12\n\nTwo questions:", 1),
        ("Flywheel 350\nBolt kit 25", 2),
        ("The filter is 12\nSpark plugs are in.", 1),
        ("That comes to 14\n- Hours are set.", 1),
        ("Kit 1950\nFord wants it back.", 1),
        ("Kit\n680", 1),
        # An amount that looks like a year.
        ("All in 2000.", 1),
        ("You're all in 2000 on this one.", 1),
        ("Parts alone come in 1950.", 1),
        ("Your 1950 estimate is ready.", 1),
        ("The 2000 budget is fine.", 1),
        ("I'd stay with the 1900 quote.", 1),
        ("That's a 2000 job.", 1),
        ("A 2000 deposit.", 1),
        ("The 2020 one is better.", 1),
        ("Figure 1900 to 2000 for it.", 1),
        ("It lands between 1900 and 2000.", 1),
        ("It goes from 1900 to 2000.", 1),
        ("Your 1950 Estimate is ready.", 1),
        # What it counts stands right behind it, and not behind a verb.
        ("Does the 35 include gaskets?", 1),
        ("Does the 35 cover both items?", 1),
        ("35 buys new gaskets.", 1),
        ("The seal is eight before tax.", 1),
        ("The seal is nine with new gaskets.", 1),
        ("Quote it at five.", 1),
        ("Nine and change.", 1),
        ("Kit six, plugs nine.", 2),
        ("Eight covers the gaskets.", 1),
        ("A five covers it, and a ten the rest.", 2),
        ("The five you gave me for the washer is in.", 1),
        # A line of the quote, a firing order, or a price.
        ("Clutch line 45, bearing 40.", 2),
        ("Lines 1 and 2, or line 13.", 1),
        ("Lines 1 and 2, 9 for the washer.", 1),
        ("That is 680+40+1200+115.", 1),
        ("It is 10+20+30+40.", 1),
        ("10-$15 plugs.", 1),
        ("Figure 90 door to door.", 1),
        ("The 680 bolt-on kit.", 1),
        ("The 35 bolt-on kit.", 1),
        ("A 45 speed shop part.", 1),
        ("The '680' kit, or the \"680\" kit.", 2),
        ("The Silverado 680.", 1),
        ("Plugs, 8x6.", 2),
        # Small amounts in words.
        ("Add a buck.", 1),
        ("It's a buck a quart.", 1),
        ("They are about a buck each.", 1),
        ("Fluid is a dollar a quart.", 1),
        ("Three bills should do it.", 1),
        ("Another buck would do.", 1),
        ("A few dollars more.", 1),
        ("Pads are 89 1/2.", 1),
        ("That's 450 1/2 off.", 1),
        ("The clips come to 5 1/2.", 1),
        ("The long block is 1950 OEM.", 1),
        ("For the long block, it's 1950 OEM.", 1),
        ("Check 14 hours against your book.", 1),
        ("The washer at nine has tax in it.", 1),
        ("It's a 2000 job.", 1),
        ("Parts alone came in 1950.", 1),
        ("You asked for 450.", 1),
        ("Pads and rotors, 380/250.", 1),
        ("The clamp is five this time.", 1),
        ("That is twelve less than the dealer.", 1),
        # Any other character that is a number.
        ("The kit is \u246b.", 1),
        ("The kit is \u32bf.", 1),
        ("The kit is \u2167.", 1),
        ("The kit is \u767e.", 1),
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
    for word in (*words, "nine", "hour ", "half", "couple", "buck", "dollar", "bills", "three"):
        assert word not in left.casefold(), result


@pytest.mark.parametrize(
    "text",
    [
        *("A day and a half of work.", "Figure a full day.", "It takes all weekend."),
        *("Plan on half a day.", "That is a day's work.", "It's a couple of days in the shop."),
        *("Allow a day or two.", "It takes a good afternoon.", "About a week of labor."),
        *("The job is a weekend job.", "It needs the whole day.", "Expect **a day and a half**."),
    ],
)
def test_working_time_in_words_goes(text: str) -> None:
    result, removed = checked(text, KNOWN, price="(see the quote)")
    assert (removed, result.count(NO_HOURS)) == (1, 1), result
    left = result.casefold()
    for word in ("day", "week", "half", "afternoon", "two"):
        assert word not in left, result


@pytest.mark.parametrize(
    "text",
    [
        *("Have a good day.", "Let it sit for half a day.", "Wait a day before you drive it."),
        *("Bring it in the other day you mentioned.", "It is a daily driver.", "What a day!"),
    ],
)
def test_other_days_stay(text: str) -> None:
    assert clean(text) == text


def test_working_time_that_the_owner_gave_stays() -> None:
    told = known(["It takes a day and a half"])
    text = "You said a day and a half of work."
    assert checked(text, told, price="") == (text, 0)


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
        "- Vehicle: 2015 Mustang\n- Hours: 10",
        "Two new rotors, or both of the other two?",
        "Two of the lines need a price, and lines 1 through 3 are done.",
        "I put in all eight, and four of the plugs are new.",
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
        "Wait 30 minutes",
        "Let it cool for 2 hours",
        "It has 4 cylinders",
        "In 2011 Ford changed the pattern",
        "I added 2 QVX-30110 kits, and one ZRB-90417",
        "It has 8 exhaust manifold bolts",
        "Those came out in 2011",
        "The past job was a 2014",
        "The job I found was on a 2014, not a 2016",
        "It takes 8 plugs, but you asked for 4",
        "I added 2 of RTR-552",
        "Use a 5/8 socket",
        "The clearance is 0.002-0.003",
        "Check it again in 15 minutes",
    ],
)
def test_the_rest_is_marked(text: str) -> None:
    assert clean(f"{text}.") == f"{text} {NOT_CHECKED}."


# What the owner said, and what the AI may repeat.
OWN = [
    ("Build me a 408 stroker for a 2004 GTO", "408 Stroker Build"),
    ("Build me a 408 stroker for a 2004 GTO", "The 408 needs new pistons."),
    ("Rebuild the Chevy 350", "Chevy 350 Rebuild"),
    ("Rebuild the Chevy 350", "The Chevy 350 is an easy one."),
    ("Water pump on a BMW 328i", "BMW 328i Water Pump"),
    ("Clutch on a 2012 Porsche 911", "2012 Porsche 911 Clutch"),
    ("Brakes on a Mazda 3", "Mazda 3 Brakes"),
    ("Exhaust on a Charger 392", "Charger 392 Exhaust"),
    ("180k miles, 18 hours out and in, 14 to assemble", "18 hours out and in, 14 to assemble."),
    ("180k miles, 18 hours out and in, 14 to assemble", "That is 14 hours to assemble it."),
    ("2014 Silverado 5.3, maybe 3 grand", "2014 Silverado"),
    ("2014 Silverado 5.3, maybe 3 grand", "5.3"),
    ("2015 mustang clutch, the kit costs me 680", "The 2015 Mustang needs a clutch."),
    ("Lift for a Sierra 2500HD", "2500HD"),
    ("Brakes on a 2014 Grand Cherokee", "2014 Grand Cherokee Brakes"),
    ("clutch for 2015 mustang gt", "What does the 2015 Mustang kit cost you?"),
]


@pytest.mark.parametrize(("said", "text"), OWN)
def test_the_owners_own_numbers_stay(said: str, text: str) -> None:
    facts = known([said])
    assert checked(text, facts, price="(gone)") == (text, 0)
    assert without_prices(text, facts) == (text, 0)


@pytest.mark.parametrize("said", sorted({said for said, _ in OWN}))
def test_the_owners_own_numbers_are_not_a_price(said: str) -> None:
    facts = known([said])
    for number in (408, 2004, 350, 2012, 911, 392, 14, 2014, "5.3", 680, 2015, 2500):
        for amount in (
            "The total is {}.",
            "It costs {} more.",
            "{} for the kit.",
            "It's {} all in.",
        ):
            result, removed = checked(amount.format(number), facts, price="(gone)")
            assert removed == 1, result


@pytest.mark.parametrize(
    "said",
    [
        "cam costs me 450, spring kit 380, tune is 600 to the customer",
        "Kit 680 bearing 40 labor 1200",
        "Clutch Kit 680. Flywheel 350. Bearing 40.",
        "680",
        "the 40 for the bearing",
        "3 hours, bearing 40, tune 600",
    ],
)
def test_the_owners_prices_do_not_show(said: str) -> None:
    facts = known([said])
    for price in ("450", "380", "600", "680", "40", "1200", "350"):
        for text in ("The {} is in.", "Kit {}", "{} Clutch Kit", "Use your {} for it."):
            assert checked(text.format(price), facts, price="(gone)")[1] == 1, text


def test_known_part_numbers_made_of_digits_stay() -> None:
    facts = known(["Coolant"], codes=["601-1234", "12611384", "CLT-GAL"], hours=["11"])
    for text in (
        "Part 601-1234 fits.",
        "12611384 is the bolt set.",
        "The hours would be 11, same as last time.",
        "- Hours: 11",
        "The grand total is on the quote.",
        "I can't give you a dollar amount.",
    ):
        assert checked(text, facts, price="(gone)") == (text, 0)
    coolant = known([], codes=["CLT-GAL"], counts=[("2", "Coolant")])
    assert checked("I added 2 CLT-GAL coolant.", coolant, price="") == (
        "I added 2 CLT-GAL coolant.",
        0,
    )
    assert checked("I added 2 jugs of CLT-GAL.", coolant, price="")[1] == 0
    for text in ("The hours would be 14.", "10 hours at 11 is a lot.", "Say 600-1200."):
        assert checked(text, known([], hours=["10", "11"]), price="(gone)")[1] == 1, text


def test_a_line_number_ends_with_the_quote() -> None:
    three = known([], lines=3)
    assert checked("Line 3 is priced.", three, price="(gone)")[1] == 0
    assert checked("Line 4 is priced.", three, price="(gone)")[1] == 1
    assert checked("Option 4, step 5.", three, price="(gone)")[1] == 0


@pytest.mark.parametrize(
    "said",
    [
        "Stay under 2000",
        "The kit costs me 1950",
        "Kit 1950",
        "1950 for the kit, 2000 shipped",
        "The kit is 1950 and he pays 2000",
        "Kit 1950 flywheel 2000",
        "The budget is 2000, kit is 1950",
        "1950",
        "keep it around 2000 on this",
        "1950 installed",
        "1950 out the door",
        "2000 tops",
        "he has a 2000 limit",
    ],
)
def test_an_amount_from_the_owner_is_not_a_year(said: str) -> None:
    facts = known([said])
    for written in ("The 1950 kit is in.", "It's a 2000 job.", "Kit 1950", "A 2000", "1950 it is"):
        result, removed = checked(written, facts, price="(gone)")
        assert removed == 1, result
    for written in ("Your 1950 is on the engine line.", "That is under your 2,000 limit."):
        result, removed = checked(written, facts, price="(gone)")
        assert removed == 1, result


def test_a_price_in_shorthand_is_not_a_model_number() -> None:
    facts = known(["2015 Mustang 680 kit 40 bearing"])
    assert checked("Your 680 kit is on.", facts, price="(gone)")[1] == 1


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


def test_a_suggested_reply_that_held_an_amount_goes() -> None:
    offers = ["Use 10 hours.", "Make it $588.", "Is 14 hours enough?", "Do the 2015 Mustang too."]
    kept = json.dumps({"follow_ups": [offers[0], offers[3]]})
    assert without_prices(json.dumps({"follow_ups": offers}), KNOWN) == (kept, 2)


_WORDS = "x k a the to or and of half hundred grand hours each per quarts lines plugs V QV L"
_PIECES = [*"0159.,/-:$\u20ac%()*' \n\u00bd\u00b2\u0663\u2167\u202f", *_WORDS.split()]


@given(st.lists(st.sampled_from(_PIECES), max_size=20).map("".join))
def test_any_text_can_be_read(text: str) -> None:
    """A number that can't be worked out must never stop the reply."""
    known([text])
    checked(text, KNOWN, price="(see the quote)")
    without_prices(text, KNOWN)


_BARE = ["{} it is", "That is {}", "Hose {}", "Hose: {}, ok", "All in {}", "A {}"]
_NEXT = ["", ".", "\nSpark plugs are in", "\n\nHours are set", "\nFord wants it", "\n- L, V8"]


@given(
    st.integers(1, 2099).filter(lambda amount: amount not in (408, 2015)),  # the owner's own
    st.sampled_from(_BARE),
    st.sampled_from(_NEXT),
)
def test_a_number_that_nothing_explains_goes(amount: int, sentence: str, after: str) -> None:
    for written in (f"{amount}", f"{amount:,}", f"{amount}.50", f"**{amount}**"):
        result = clean(sentence.format(written) + after).replace("V8", "")
        assert not any(c.isnumeric() for c in result), result


def test_the_vehicle_shows_as_the_app_returned_it() -> None:
    """The engine size in it is no price, also in a sentence about the price."""
    car = "2010 Subaru Outback 2.5"
    text = f"The price for the {car} is below, not 2.5."
    assert checked(text, known([car], vehicles=[car]), price="(gone)") == (
        f"The price for the {car} is below, not (gone).",
        1,
    )
