"""Read a number from the owner's own words, and refuse a clear contradiction (ADR-0042).

The AI says which line and which kind of number a reply is for, and quotes the owner's words.
`read` finds the one number in them. `clash` says why it can't be what the AI took it for. All
messages are invented.
"""

from collections.abc import Sequence
from decimal import Decimal
from typing import Literal

import pytest

from estimator.engine.preview import Kind
from estimator.tools.owner_words import clash, numbers, read
from estimator.workspace.documents import Entry

type What = Literal["hours", "supplier_cost", "selling_price"]


def value(quoted: str, *said: str) -> str | None:
    """The number in these words, with "each" behind it, or None if there is not exactly one."""
    try:
        found = read(quoted, said or (quoted,))
    except ValueError:
        return None
    return f"{found.value.normalize():f}" + (" each" if found.each else "")


# --- Numbers that are read ------------------------------------------------------------


@pytest.mark.parametrize(
    ("said", "number"),
    [
        # Digits, as people type them.
        ("450", "450"),
        ("12.50", "12.5"),
        (".8", "0.8"),
        ("$1,250.50 for the kit", "1250.5"),
        ("$ 450", "450"),
        ("450$", "450"),
        ("450 dollars", "450"),
        ("12 bucks", "12"),
        ("about 1.5 hrs", "1.5"),
        ("8hrs", "8"),
        ("1.5h on this one", "1.5"),
        ("12 horus", "12"),
        ("It is 450.", "450"),
        ("Kit: 450", "450"),
        ("kit=450", "450"),
        ("kit's 28.75", "28.75"),
        ("costs me ~40", "40"),
        ("The kit was $2015", "2015"),
        # Thousands.
        ("$2k", "2000"),
        ("1.4k", "1400"),
        ("1.4 K", "1400"),
        ("$1.5k for the heads", "1500"),
        ("a grand", "1000"),
        ("two grand", "2000"),
        ("1.2 grand", "1200"),
        ("a thousand", "1000"),
        # Number words.
        ("Ten hours", "10"),
        ("twelve", "12"),
        ("twenty dollars", "20"),
        ("forty five", "45"),
        ("forty-five bucks", "45"),
        ("a hundred", "100"),
        ("one hundred dollars", "100"),
        ("four hundred fifty", "450"),
        ("four hundred and fifty dollars", "450"),
        ("twelve hundred", "1200"),
        ("two thousand", "2000"),
        ("fourteen hundred and fifty", "1450"),
        ("one thousand two hundred fifty", "1250"),
        # Halves and quarters.
        ("two and a half hours", "2.5"),
        ("8 and a half", "8.5"),
        ("nine and half", "9.5"),
        ("half an hour", "0.5"),
        ("a half hour", "0.5"),
        ("an hour and a half", "1.5"),
        ("hour and a half", "1.5"),
        ("two hours and a half", "2.5"),
        ("8 1/2 hours", "8.5"),
        ("1 3/4 hrs", "1.75"),
        ("8\u00bd hours", "8.5"),
        ("an hour", "1"),
        # For each one.
        ("450ea", "450 each"),
        ("$450ea", "450 each"),
        ("$12 ea.", "12 each"),
        ("12 each", "12 each"),
        ("$12/ea", "12 each"),
        ("7.99 apiece", "7.99 each"),
        ("11.25 a piece", "11.25 each"),
        ("9 bucks a plug", "9 each"),
        ("10.40 per plug", "10.4 each"),
        ("9.60 a quart", "9.6 each"),
        ("$9.60/qt", "9.6 each"),
        ("12 for each", "12 each"),
        ("each one is 12", "12 each"),
        # The words around it don't get in the way.
        ("go with 11 to be safe", "11"),
        ("figure 10", "10"),
        ("Bump the clutch labor up to 13 hrs", "13"),
        ("drop the flywheel price to 425 for the customer", "425"),
        ("knock the rotors down to 99 each", "99 each"),
        ("no make it 11.5", "11.5"),
        ("not bad on these, 6 hours", "6"),
        ("I didn't check the book, 8 hours", "8"),
        ("last time it took 10 hours", "10"),
        ("I got it for 40 from the dealer", "40"),
        ("4 hours like last time", "4"),
        ("No, $45", "45"),
        ("add a flywheel at 300", "300"),
        ("$40 plus tax", "40"),
    ],
)
def test_a_number_that_is_read(said: str, number: str) -> None:
    assert value(said) == number


@pytest.mark.parametrize(
    ("quoted", "said", "number"),
    [
        # The AI may quote fewer or more words. The number and "each" stay the same.
        ("450", "sell the kit for $450 please", "450"),
        ("12", "plugs are 12 each", "12 each"),
        ("$12", "plugs are $12 a piece", "12 each"),
        ("SELL THE KIT", "sell the kit 450", None),
        ("Sell The Kit  450", "sell the kit 450", "450"),
        ("its 450", "it\u2019s 450, its 450", "450"),
        ("that\u2019s 450", "that's 450", "450"),
        ("\u201c450\u201d", "450", "450"),
        ("costs $40", "The bearing costs $40, the seal is $25", "40"),
        ("seal is $25", "The bearing costs $40, the seal is $25", "25"),
        ("10 hours", "$40 and 10 hours", "10"),
        ("8.5 hours", "clutch should be 8.5 hours not 10", "8.5"),
        ("do 8", "10 is too much, do 8", "8"),
        ("the belt was 38", "sorry the belt was 38 not 28", "38"),
        ("9.25 each now", "plugs are costing me 9.25 each now not 8.50", "9.25 each"),
        ("$45", "the kit was $40 now $45", "45"),
        # A number is read whole, even if the quoted words leave a part of it out.
        ("two", "two and a half hours", "2.5"),
        ("a half hours", "two and a half hours", "2.5"),
        ("four hundred", "four hundred fifty dollars", "450"),
        ("8", "8 1/2 hours", "8.5"),
        ("$2", "$2 grand", "2000"),
        ("an hour", "an hour and a half", "1.5"),
    ],
)
def test_the_quoted_words_only_point_at_the_number(
    quoted: str, said: str, number: str | None
) -> None:
    assert value(quoted, said) == number


def test_the_latest_message_with_those_words_counts() -> None:
    assert value("the kit", "the kit is 300", "the kit is 450") is None, "no number in the words"
    assert read("it is 450", ["it is 450", "it is 450 each"]).each is True
    assert read("it is 450", ["it is 450 each", "it is 450"]).each is False
    assert [read("450", said).at for said in (["450", "ok"], ["450", "450"])] == [0, 1]


# --- Words that hold no such number -----------------------------------------------------


@pytest.mark.parametrize(
    ("quoted", "said"),
    [
        # The words must be the owner's, and hold the whole number.
        ("12 hours", "Use 10 hours"),
        ("$45", "It is $450"),
        ("45", "It is 450"),
        ("50", "It is 450"),
        ("4", "It is $4.50"),
        (".50", "It is $4.50"),
        ("250", "It is $1,250"),
        ("1", "It is $1,250"),
        ("10 hours", "Use 110 hours"),
        ("$2", "Sell it for $2k"),
        ("$2000", "Sell it for $2k"),
        ("450", "Sell it for four hundred fifty"),
        ("2.5", "two and a half"),
        ("eight", "It weighs eighty"),
        ("the kit is 450", "the clutch kit is about 450"),
        ("", "450"),
        (" . ", "450"),
        # Exactly one number.
        ("yes", "yes"),
        ("Cost 40, sell 60", "Cost 40, sell 60"),
        ("38 not 28", "sorry the belt was 38 not 28"),
        ("8 or 9 hours", "8 or 9 hours"),
        ("$40-$60", "$40-$60"),
    ],
)
def test_the_words_must_be_the_owners_and_hold_one_number(quoted: str, said: str) -> None:
    assert value(quoted, said) is None


@pytest.mark.parametrize(
    ("quoted", "said"),
    [
        # A range or a guess between two numbers, whichever one is quoted.
        ("9 hours", "8 or 9 hours"),
        ("8", "8 to ten hours"),
        ("10 hours", "8-10 hours"),
        ("8", "8-10 hours"),
        ("$40", "$40-60"),
        ("10 hours", "between 8 and 10 hours"),
        ("$40", "$40 to $60"),
        ("1.2", "change it from 1 to 1.2"),
        # Said two ways.
        ("four fifty", "Sell it for four fifty"),
        ("forty eight fifty", "my cost is forty eight fifty"),
        # A part of a longer time, or a unit that is not hours.
        ("10 hours", "10 hours 30 minutes"),
        ("1 hour", "1 hour and 30 minutes"),
        ("30 minutes", "30 minutes"),
        ("45 min", "45 min on the belt"),
        ("2 days", "2 days"),
        ("1:30", "1:30 for the brakes"),
        # Fractions that are not halves or quarters of one number.
        ("8 tenths", "8 tenths for the belt"),
        ("three quarters of an hour", "three quarters of an hour"),
        ("5/8", "the 5/8 bolt"),
        ("12/22", "he needs it 12/22"),
        ("a couple hours", "a couple hours"),
        ("a dozen", "a dozen hours"),
        # Something else is counted or measured.
        ("3", "I have 3 of them"),
        ("4 cyl", "easy on the 4 cyl"),
        ("5.0L", "it's the 5.0L"),
        ("350 hp", "it makes 350 hp"),
        ("142k miles", "142k miles on it"),
        ("6 months", "same as 6 months ago"),
        ("10%", "take 10% off"),
        ("40 percent", "40 percent"),
        ("45 cents", "The clips are 45 cents each"),
        ("2015", "Replace the clutch on a 2015 Mustang GT"),
        ("30110", "part QVX-30110"),
        ("150", "It's an F-150"),
        ("#4", "line #4"),
        # A change to a number, and not the new one.
        ("$20", "lower the price by $20"),
        ("$20", "knock $20 off the kit"),
        ("$20 more", "$20 more"),
        ("$20", "Bump the price $20"),
        ("2 hours", "add 2 hours for the rusted bolts"),
        ("2 more hours", "2 more hours"),
        ("2 hours", "Remove 2 hours from the labor"),
        ("another 2 hours", "another 2 hours"),
        ("10 hours less", "10 hours less"),
        ("$450", "$450 minus 10%"),
        ("450", "450 less 10%"),
        ("$450", "take 10% off the $450"),
        # A limit.
        ("10 hours", "keep it under 10 hours"),
        ("$400", "at least $400"),
        # Said to be wrong, or out of date.
        ("10", "clutch should be 8.5 hours not 10"),
        ("not $40", "not $40"),
        ("10 hours", "it shouldn't take 10 hours"),
        ("full 10 hours", "don't charge the full 10 hours"),
        ("10", "10 is too much, do 8"),
        ("$40", "the kit was $40 now $45"),
        ("$450", "the old price was $450"),
        # Only if something else is so.
        ("10 hours", "10 hours if the bolts are rusted"),
        ("$450", "if it's $450 skip it"),
        # A question.
        ("10 hours", "is it 10 hours?"),
        ("$40", "is $40 ok?"),
        # A rate, a pair, or a price for the hour.
        ("$120", "$120 per hour"),
        ("$120", "$120/hr"),
        ("$120", "we get $120 an hour"),
        ("$40", "$40 a pair"),
        ("$80", "$80 per set"),
        # Nothing that anyone charges or takes.
        ("$0", "It is $0"),
        ("-5", "-5"),
        ("12.345", "12.345"),
        ("99999999", "99999999"),
    ],
)
def test_a_number_that_is_not_plain(quoted: str, said: str) -> None:
    assert value(quoted, said) is None


def test_a_refusal_says_what_to_ask() -> None:
    """The sentence goes to the AI. It never holds a number that the owner didn't write."""
    for quoted, said in (("12 hours", "Use 10 hours"), ("$40", "$40 to $60"), ("yes", "yes")):
        with pytest.raises(ValueError, match=r"[Aa]sk|[Qq]uote"):
            read(quoted, [said])


# --- What the number is for ---------------------------------------------------------------

KIT, PILOT, WHEEL = "Clutch kit with release bearing", "Pilot bearing", "Flywheel"
FRONT, REAR, PLUGS = "Front brake pads", "Rear brake pads", "Spark plugs"
CLUTCH, BRAKES, TUNE = "Replace clutch", "Front brake job", "Dyno tune"


def entry(kind: Kind, description: str, quantity: int | None = 1) -> Entry:
    count = None if quantity is None else Decimal(quantity)
    return Entry(
        line_id=description, kind=kind, description=description, quantity=count, taxable=True
    )


QUOTE = [entry("part", name) for name in (KIT, PILOT, WHEEL, FRONT, REAR)]
QUOTE += [entry("part", PLUGS, 4), entry("service", TUNE)]
QUOTE += [entry("labour", CLUTCH, None), entry("labour", BRAKES, None)]


def fits(quoted: str, said: str, line: str, kind: What, question: str = "") -> bool:
    """Whether the app takes these words for this line. `question` is what the chat asked.

    Which of the two functions refuses a number is up to them.
    """
    (target,) = [entry for entry in QUOTE if entry.description == line]
    others = [entry for entry in QUOTE if entry is not target]
    try:
        number = read(quoted, [said])
    except ValueError:
        return False
    problem = clash(number, kind, target, others, question)
    assert problem != "", "a refusal says why"
    return problem is None


COST: What = "supplier_cost"
SELL: What = "selling_price"
HOURS: What = "hours"


@pytest.mark.parametrize(
    ("quoted", "said", "line", "kind"),
    [
        # The line is named, in full or in part, before or after the number.
        ("$450", "The clutch kit is $450", KIT, SELL),
        ("$450", "$450 for the clutch", KIT, COST),
        ("$450", "LUK clutch kit, $450", KIT, SELL),
        ("$22", "bearing $22", PILOT, COST),
        ("300", "Flywheel costs me 300, use 10 hours", WHEEL, COST),
        ("10 hours", "Flywheel costs me 300, use 10 hours", CLUTCH, HOURS),
        ("$450", "Flywheel: $300\nClutch kit: $450", KIT, SELL),
        ("$300", "Flywheel: $300\nClutch kit: $450", WHEEL, SELL),
        ("320", "Kit is 455 and the flywheel is 320", WHEEL, COST),
        ("455", "Kit is 455 and the flywheel is 320", KIT, COST),
        ("289", "11 hrs for the clutch adn the flywheel costs me 289", WHEEL, COST),
        ("45", "pilot bearing 45 plugs 60 each flywheel 28", PILOT, COST),
        ("60 each", "pilot bearing 45 plugs 60 each flywheel 28", PLUGS, COST),
        ("89", "charge 89 for pads", FRONT, SELL),
        ("9", "charge 12 each on the plugs and 9 labor on the clutch", CLUTCH, HOURS),
        ("28", "pilot bearing 45 plugs 60 each flywheel 28 thats what i pay", WHEEL, COST),
        # Nothing names a line, so the AI's word counts.
        ("425", "425", KIT, COST),
        ("$40", "It costs me $40", WHEEL, COST),
        ("$450", "just called the parts house, $450", KIT, COST),
        ("10 hours", "10 hours on the Mustang", CLUTCH, HOURS),
        ("$30", "The freon is $30", WHEEL, COST),
        # Another line is only mentioned.
        ("$450", "The clutch kit costs me $450 and the flywheel is on order", KIT, COST),
        ("$450", "Sell it at $450. We're reusing the flywheel", KIT, SELL),
        ("10 hours", "10 hours for the clutch and the flywheel", CLUTCH, HOURS),
        ("9 hours", "9 hours for the clutch, and order the brake pads", CLUTCH, HOURS),
        ("2 hours", "10 hours for the clutch and 2 hours for the brakes", BRAKES, HOURS),
        # One price for each of several.
        ("$80 each", "The front and rear brake pads are $80 each", FRONT, COST),
        ("$80 each", "The front and rear brake pads are $80 each", REAR, COST),
        ("$12 each", "$12 each", PLUGS, COST),
        ("9 a plug", "I pay 9 a plug, sell em for 17 each", PLUGS, COST),
        # Both kinds of price for one line.
        ("285", "flywheel costs me 285, charge them 425", WHEEL, COST),
        ("425", "flywheel costs me 285, charge them 425", WHEEL, SELL),
        ("$285", "Sell it at my cost, $285", WHEEL, SELL),
        # The kinds of price in other words.
        ("265", "They charge me 265 for it.", WHEEL, COST),
        ("$300", "The dealer charges me $300 for the flywheel", WHEEL, COST),
        ("540", "540 my cost", KIT, COST),
        ("389", "kit runs me 389", KIT, COST),
        ("$40", "It costs me $40 for this customer", WHEEL, COST),
        ("$40", "The cost to the customer is $40", WHEEL, SELL),
        ("$450", "They pay me $450 for the clutch kit", KIT, SELL),
        ("520", "bill the flywheel at 520", WHEEL, SELL),
        # A service has a price, and may be work by name.
        ("600", "tune is 600 to the customer", TUNE, SELL),
        ("$90", "the tune job is $90", TUNE, SELL),
        # Work on a part is no reason to refuse its hours.
        ("3 hours", "about 3 hours all in for the brakes", BRAKES, HOURS),
        ("2 hours", "2 hours for both brakes", BRAKES, HOURS),
    ],
)
def test_words_that_fit_the_line(quoted: str, said: str, line: str, kind: What) -> None:
    assert fits(quoted, said, line, kind)


@pytest.mark.parametrize(
    ("quoted", "said", "line", "kind"),
    [
        ("$300", "The flywheel costs me $300", KIT, COST),
        ("$300", "The flywheel is worn. It costs me $300", KIT, COST),
        ("455", "flywheel went up, its costing me 455 now", KIT, COST),
        ("455", "Kit is 455 and the flywheel is 320", WHEEL, COST),
        ("320", "Kit is 455 and the flywheel is 320", KIT, COST),
        ("$300", "Flywheel: $300\nClutch kit: $450", KIT, SELL),
        ("$450", "Flywheel: $300\nClutch kit: $450", WHEEL, SELL),
        ("$22", "The pilot bearing is $22", KIT, COST),
        ("$80", "The rear pads are $80", FRONT, COST),
        ("10 hours", "Use 10 hours for the clutch", BRAKES, HOURS),
        ("10 hours", "10 hours for the clutch and 2 hours for the brakes", BRAKES, HOURS),
        ("2 hours", "10 hours for the clutch and 2 hours for the brakes", CLUTCH, HOURS),
        ("60 each", "pilot bearing 45 plugs 60 each flywheel 28", PILOT, COST),
    ],
)
def test_words_that_name_another_line_and_not_this_one(
    quoted: str, said: str, line: str, kind: What
) -> None:
    assert not fits(quoted, said, line, kind)


@pytest.mark.parametrize(
    ("quoted", "said", "lines", "kind"),
    [
        ("$900", "Flywheel and clutch kit cost me $900", (WHEEL, KIT), COST),
        ("$900", "Flywheel and kit $900", (WHEEL, KIT), SELL),
        ("$900", "$900 for the kit and flywheel", (WHEEL, KIT), SELL),
        ("$900", "Clutch kit & flywheel: $900", (WHEEL, KIT), SELL),
        ("$900", "pilot bearing, flywheel, $900", (PILOT, WHEEL), COST),
        ("$900", "The clutch kit with the flywheel is $900", (WHEEL, KIT), SELL),
        ("$900", "The clutch kit is $900, that's with the flywheel", (WHEEL, KIT), SELL),
        ("10 hours", "Clutch and front brakes, 10 hours", (CLUTCH, BRAKES), HOURS),
        ("10 hours", "10 hours for the clutch and brakes", (CLUTCH, BRAKES), HOURS),
        ("10", "Clutch and front brakes, 2015 Mustang GT, 10 hours", (CLUTCH, BRAKES), HOURS),
        # The parts and the work on them.
        ("$900", "The clutch job is $900", (KIT,), SELL),
        ("$900", "The clutch kit and labor is $900", (KIT,), SELL),
        ("$900", "$900 for the clutch kit installed", (KIT,), SELL),
        # The whole job.
        ("500", "he can do 500 tops for the whole job", (KIT, WHEEL, TUNE), SELL),
        ("$450", "The total is $450", (KIT, WHEEL), SELL),
        ("$450", "My budget is $450", (KIT, WHEEL), SELL),
        ("$100", "The deposit was $100", (KIT, WHEEL), SELL),
        ("$120", "Our rate is $120", (KIT, TUNE), SELL),
        # Several of one item.
        ("$48", "I got 4 plugs for $48", (PLUGS,), COST),
        ("$48", "$48 for the plugs", (PLUGS,), COST),
        ("$48", "$48", (PLUGS,), SELL),
        ("60", "all 4 plugs for 60 to the customer", (PLUGS,), SELL),
        ("$160", "$160 for both", (FRONT, REAR, WHEEL), COST),
        ("$80", "rotors, 2 for $80", (WHEEL, PILOT), COST),
        ("2", "rotors, 2 for $80", (WHEEL, PILOT), COST),
        ("$80", "$80 for 2", (WHEEL,), COST),
        # Hours for each of several say nothing about the total.
        ("1.5 hours", "1.5 hours per side", (BRAKES,), HOURS),
        ("2 hours", "2 hours each side", (BRAKES,), HOURS),
        ("1 hour", "1 hour for each wheel", (BRAKES,), HOURS),
    ],
)
def test_a_total_for_several_is_no_ones_price(
    quoted: str, said: str, lines: Sequence[str], kind: What
) -> None:
    """Not the first one's either. The other lines would look as if they were still open."""
    for line in lines:
        assert not fits(quoted, said, line, kind), line


@pytest.mark.parametrize("quoted", ["4", "4 spark plugs", "Add 4 spark plugs"])
def test_how_many_is_no_price(quoted: str) -> None:
    for line in (PLUGS, WHEEL):
        assert not fits(quoted, "Add 4 spark plugs", line, COST)


@pytest.mark.parametrize(
    ("quoted", "said", "wrong"),
    [
        ("$40", "It costs me $40", SELL),
        ("$40", "My cost is $40", SELL),
        ("$40", "It is $40, that's my cost", SELL),
        ("$40", "$40 from the supplier", SELL),
        ("$40", "I pay $40", SELL),
        ("$40", "They charge me $40", SELL),
        ("389", "it runs me 389", SELL),
        ("$40", "The flywheel costs $40", SELL),  # a cost taken for a price loses the markup
        ("$40", "Sell it at $40", COST),
        ("sell it for $40", "sell it for $40", COST),
        ("$40", "Charge $40", COST),
        ("$40", "charge them $40", COST),
        ("$40", "The customer will pay $40", COST),
        ("$40", "It is $40 to the customer", COST),
        ("$40", "The customer is paying me $40", COST),
        ("$40", "They pay me $40", COST),
        ("$40", "$40, that's the selling price", COST),
        ("520", "bill the flywheel at 520", COST),
    ],
)
def test_a_cost_is_not_a_selling_price(quoted: str, said: str, wrong: What) -> None:
    right: What = "supplier_cost" if wrong == "selling_price" else "selling_price"
    assert not fits(quoted, said, WHEEL, wrong)
    if said != "The flywheel costs $40":
        assert fits(quoted, said, WHEEL, right)


@pytest.mark.parametrize(
    ("quoted", "said", "kind"),
    [
        ("$40", "$40", HOURS),
        ("40 dollars", "40 dollars", HOURS),
        ("two grand", "two grand", HOURS),
        ("12", "it costs me 12", HOURS),
        ("12", "charge them 12 for it", HOURS),
        ("12 each", "12 each", HOURS),
        ("10 hours", "10 hours", COST),
        ("10 hours", "10 hours", SELL),
        ("8hrs", "8hrs", SELL),
        ("half an hour", "half an hour", COST),
        ("1.6", "1.6 labor", COST),
        ("600", "600", HOURS),  # nobody takes that long
    ],
)
def test_money_is_not_hours(quoted: str, said: str, kind: What) -> None:
    assert not fits(quoted, said, CLUTCH if kind == HOURS else WHEEL, kind)


ENGINE, YEAR = "Which engine does it have?", "What year is the truck?"
MILES = "Added the clutch at your cost. How many miles are on it?"


@pytest.mark.parametrize(
    ("question", "quoted", "said"),
    [
        (ENGINE, "it's 350", "it's 350"),
        (ENGINE, "5.0", "it's 5.0"),
        (ENGINE, "its the 2.4", "its the 2.4"),
        (ENGINE, "350", "350"),
        (YEAR, "14", "it's a 14"),
        (MILES, "142k", "142k on it"),
        (MILES, "90", "about 90"),
        ("Is it the automatic or the 6-speed?", "6", "6"),
    ],
)
def test_an_answer_about_the_vehicle_is_no_price_and_no_hours(
    question: str, quoted: str, said: str
) -> None:
    assert not fits(quoted, said, KIT, SELL, question)
    assert not fits(quoted, said, KIT, COST, question)
    assert not fits(quoted, said, CLUTCH, HOURS, question)


@pytest.mark.parametrize(
    ("question", "quoted", "said", "line", "kind"),
    [
        # The same words, after a question about the quote or none.
        ("What does the clutch kit cost you?", "it's 350", "it's 350", KIT, COST),
        ("How many hours for the engine mount?", "5.0", "it's 5.0", CLUTCH, HOURS),
        ("", "it's 350", "it's 350", KIT, SELL),
        ("I added the kit for the 5.0 engine. What do you charge for it?", "350", "350", KIT, SELL),
        ("Which engine is it, and what does the kit cost you?", "350", "5.0, 350", KIT, COST),
        # The answer goes on about the quote, and says so.
        (ENGINE, "$350", "it's the 5.0. $350", KIT, COST),
        (ENGINE, "10 hours", "the 5.0, and figure 10 hours", CLUTCH, HOURS),
        (ENGINE, "350", "5.0, and the kit is 350", KIT, COST),
        (ENGINE, "350", "5.0, sell it for 350", KIT, SELL),
        (ENGINE, "12 each", "5.0. 12 each", PLUGS, COST),
    ],
)
def test_other_answers_still_count(
    question: str, quoted: str, said: str, line: str, kind: What
) -> None:
    assert fits(quoted, said, line, kind, question)


# --- Quantities ------------------------------------------------------------------------------


def test_numbers_the_owner_wrote() -> None:
    """They tell which quantities the owner gave. `quote.py` marks any other as suggested."""
    assert numbers(["Make it two", "4 plugs at $1,250.50"]) == {2, 4, Decimal("1250.50")}
    assert numbers(["a pair of rotors and a dozen bolts"]) == {2, 12}
    assert numbers(["both rotors, a couple clamps"]) == {2}
    assert numbers(["5W-30 for the F-150"]) == set()
