"""What the second test of change 2.7 found (U1 to U4). Invented words."""

import re
from decimal import Decimal

import pytest

from estimator.tools.agreed import is_for_something_else
from estimator.tools.owner_words import RefusedError, read
from estimator.tools.rate_words import RATES, Which, may_be_labor_rate, read_rate
from estimator.tools.render import START
from tests.unit.test_go_ahead import GO_AHEAD, NAMES
from tests.unit.test_rate_findings import ABOUT_ONE_LINE, EVERY_RATE, QUOTE
from tests.unit.test_rate_words import rate

LABOR = "What labor rate should I use?"
BELT_AND_LABOR = f"What does the belt cost you? {LABOR}"
BELT = QUOTE._replace(items=frozenset({"alternator", "belt"}), parts=frozenset({"belt"}))


# --- U1: a factor or a size is no price ---------------------------------------------------------


@pytest.mark.parametrize(
    "said",
    [
        *("1.3 times cost", "1.4 times my cost", "cost times 1.3", "cost x 1.3", "cost * 1.3"),
        *("1.3 x cost", "1.3x cost", "2X cost", "1.3 * cost", "cost multiplied by 1.3"),
        *("1.3 multiplied by cost", "30 points over cost", "30 points", "30 pts over", "30 over"),
        *("5 points more markup", "30 over my cost", "30 above cost", "30 above what I pay"),
        *("30 on top of cost", "$30 on top of my cost", "30 on top", "$30 over", "over 30"),
        *(
            "above 30",
            "on top of 30",
            "30 percent",
            "30 per cent over cost",
            "30 percentage points",
        ),
        *("the belt is 1.3 times cost", "one point three times cost", "thirty points over cost"),
        *("cost divided by .7", "divide cost by 0.7", "divide my cost by 0.7", "1.3 markup"),
        *("1.3 my cost", "1.35 multiplier on cost", "1.25 on cost", "belt x 1.3", "cost x 45"),
        *("cost / .7", "cost/.7", "my cost / 0.7", "markup 1.4", "markup is 1.4", "mark up 1.4"),
        *("plugs x 4", "plugs x 8", "bolts x 12", "x 24"),
        *("1.5 times", "2 times cost", "two times my cost", "three x cost", "30 bucks over cost"),
    ],
)
def test_a_number_beside_times_or_over_is_no_price(said: str) -> None:
    for words in {said, *re.findall(r"\$?[\d.]+", said)}:
        with pytest.raises(RefusedError):
            read(words, [said], "Belt")


@pytest.mark.parametrize(
    ("said", "words", "value"),
    [
        ("points 45", "45", 45),
        ("45 over the counter", "45", 45),
        ("45 over at the parts house", "45", 45),
        ("belt x 45", "45", 45),
        ("belt x $4", "$4", 4),
        ("belt / 45", "45", 45),
        ("45 my cost", "45", 45),
        ("$1.30 my cost", "$1.30", Decimal("1.30")),
        ("4 plugs x $12 each", "$12 each", 12),
        ("$12 each times 4", "$12 each", 12),
        ("4 plugs at 12 each", "12 each", 12),
        ("the overhaul kit is 450", "450", 450),
        ("valve cover 45", "45", 45),
        ("2 hours over the weekend", "2 hours", 2),
    ],
)
def test_other_prices_still_count(said: str, words: str, value: int) -> None:
    assert read(words, [said], "Belt").value == value


# --- U2: an offer without a question mark -------------------------------------------------------

YES = ["yes", "Yes please", "sure", "ok", "go ahead", "do it", "yeah", "perfect"]


@pytest.mark.parametrize("said", YES)
@pytest.mark.parametrize(
    "reply",
    [
        "Let me know if you want the belt.",
        "Let me know if you want the belt",
        "The quote is ready. Let me know if you'd like a drive belt too.",
        "Tell me if I should add the belt.",
        "I can add the belt.",
        "I can also add the belt if you want.",
        "I could put a belt on it",
        "If you want the belt, let me know.",
        "It looks right, let me know if you want the belt.",
        "Just say so if you want the belt.",
        "You may want a new belt with it.",
        "Happy to add the belt.",
        "Want the belt, just tell me.",
        "Say the word and I'll add the belt.",
        "I'd add the belt.",
        "We should add the belt.",
        "Let me know if you want to change anything.",
    ],
)
def test_a_yes_to_an_offer_accepts_nothing(said: str, reply: str) -> None:
    assert is_for_something_else(said, reply, names=NAMES)


@pytest.mark.parametrize("said", YES)
@pytest.mark.parametrize(
    "reply",
    [
        "Let me know if this looks good.",
        "Let me know if this looks good",
        "Tell me if it looks right.",
        "If it looks good, I can make the PDF.",
        "If everything looks right, let me know and I'll make the PDF.",
        "Let me know if you want the PDF.",
        "Say yes to accept it.",
        "If it is right, just say \u201clooks good\u201d.",
        "I can make the PDF now.",
        "Let me know when you are ready to send it.",
        # No offers.
        "All right.",
        "I set the hours from the past job.",
        "I added the pump and the labor.",
        "I used the price that you gave me for the pump.",
        "The past job had a belt.",
        "The kit is $680.00 from your parts list. You said 2 hours.",
    ],
)
def test_a_yes_after_a_reply_without_an_offer_is_one_to_the_quote(said: str, reply: str) -> None:
    assert not is_for_something_else(said, reply, names=NAMES)


@pytest.mark.parametrize("asked", GO_AHEAD)
def test_the_usual_question_after_a_statement(asked: str) -> None:
    assert not is_for_something_else("yes", f"You said 2 hours. {asked}", names=NAMES)


# --- U3: more plain answers ---------------------------------------------------------------------


@pytest.mark.parametrize("is_set", [True, False])
@pytest.mark.parametrize(
    ("which", "said", "value"),
    [
        ("labor", "raise the labor rate to 140", 140),
        ("labor", "bring the labor rate up to 140", 140),
        ("labor", "increase labor to 140 an hour", 140),
        ("labor", "drop labor to 100 an hour", 100),
        ("labor", "cut my labor rate to $95", 95),
        ("tax", "take the tax down to 5%", 5),
        ("tax", "lower the sales tax to 5 percent", 5),
        ("markup", "lower markup to 15%", 15),
        ("markup", "bump the markup up to 45%", 45),
    ],
)
def test_to_names_the_new_rate(which: Which, said: str, value: int, is_set: bool) -> None:
    assert rate(which, said, reply="All right.", is_set=is_set) == value


@pytest.mark.parametrize(
    "said",
    [
        *("raise the labor rate by 10", "raise the labor rate 10", "raise it by 10", "raise it 10"),
        *("raise the labor rate at 10", "drop labor to 100", "raise the labor rate up 10"),
        *("take 5% off the tax to 3%", "lower the markup 15%", "raise labor 10 an hour"),
        *("raise the labor rate to 10 more", "raise it to 140", "lower markup to 15% on the belt"),
    ],
)
def test_a_step_is_asked_about(said: str) -> None:
    for which in RATES:
        for words in {said, *re.findall(r"[\d.]+%?", said)}:
            with pytest.raises(RefusedError):
                rate(which, words, said, reply="All right.", is_set=True)


@pytest.mark.parametrize("reply", ABOUT_ONE_LINE)
def test_to_says_nothing_about_one_line_or_all(reply: str) -> None:
    for which, said in (("markup", "lower markup to 15%"), ("labor", "raise labor to 90 an hour")):
        with pytest.raises(RefusedError):
            rate("markup" if which == "markup" else "labor", said, reply=reply)


@pytest.mark.parametrize(
    ("said", "old"),
    [
        ("raise the labor rate to 14", 120),
        ("raise the labor rate to 120", 120),
        ("drop the labor rate to 140", 120),
        ("bring the labor rate down to 140", 120),
        ("bring the labor rate up to 100", 120),
    ],
)
def test_a_rate_that_moves_the_other_way_is_asked_about(said: str, old: int) -> None:
    read = read_rate(said, [said], "labor", [""], is_set=True, known=QUOTE)
    assert not read.is_step_from(Decimal(old))
    assert read.is_step_from(None)


@pytest.mark.parametrize(
    ("which", "said", "reply", "place", "value"),
    [
        ("labor", "the belt costs me 40, labor rate is 130", BELT_AND_LABOR, 0, 130),
        ("labor", "labor rate is 130, belt costs me 40", BELT_AND_LABOR, 1, 130),
        ("labor", "labor rate is 120 and the belt costs me 120", "All right.", 1, 120),
        ("labor", "the belt costs me 120 and the labor rate is 120", "All right.", 0, 120),
        ("labor", "labor rate 120, the belt costs me 120 too", EVERY_RATE, 1, 120),
        ("markup", "the belt costs me 30, markup is 30%", EVERY_RATE, 0, 30),
        ("markup", "tax 6%, labor rate 120, markup 30%, the belt costs me 120", EVERY_RATE, 3, 30),
    ],
)
def test_a_price_and_a_rate_with_its_name(
    which: Which, said: str, reply: str, place: int, value: int
) -> None:
    known = BELT._replace(places=frozenset({place}))
    named = next(part for part in re.split(", | and ", said) if which in part)
    assert rate(which, named, said, reply=reply, known=known) == value


@pytest.mark.parametrize(
    ("which", "said", "reply", "place"),
    [
        # The alternator is no part here, and work can have a rate of its own.
        ("labor", "the alternator costs me 40 and the labor rate is 130", "All right.", 0),
        ("labor", "the belt costs me 40 and 130 an hour", "All right.", 0),
        ("labor", "the belt costs me 40 and 10 an hour labor", "All right.", 0),
        ("labor", "40, 130 an hour", BELT_AND_LABOR, 0),
        ("labor", "the belt costs me 40, labor rate is 130", "What does the welding cost you?", 0),
        ("markup", "the belt costs me 30, 30% markup", EVERY_RATE, 0),
        ("markup", "the belt costs me 30 and markup is 30%", EVERY_RATE, 0),
        ("markup", "the belt costs me 30, markup is 30%", "All right.", 0),
        ("markup", "the belt costs me 30, markup is 30%", "What markup should I use?", 0),
        ("markup", "the belt costs me 30, markup is 30%", f"What markup on it? {EVERY_RATE}", 0),
    ],
)
def test_a_rate_that_may_be_for_the_line_beside_it(
    which: Which, said: str, reply: str, place: int
) -> None:
    known = BELT._replace(places=frozenset({place}))
    named = re.split(", | and ", said)[1]
    with pytest.raises(RefusedError):
        rate(which, named, said, reply=reply, known=known)


def test_the_welding_and_the_labor_rate() -> None:
    """The welding is no part, so the labor rate that is asked beside it may be its own."""
    reply = f"What does the welding cost you? {LABOR}"
    with pytest.raises(RefusedError):
        rate("labor", "labor rate is 130", reply=reply, known=BELT)
    assert rate("labor", "labor rate is 130", reply=BELT_AND_LABOR, known=BELT) == 130


def test_a_yes_and_the_tax() -> None:
    reply = "Do you want me to add the pulley?"
    assert rate("tax", "tax is 6%", "yes, and tax is 6%", reply=reply) == 6
    for said, is_set in (
        ("yes, and tax is 6%", True),  # 6 % more, on a quote with a tax?
        ("yes, and 6% tax", False),
        ("and tax is 6%", False),
        ("yes, and our markup is 6%", False),
    ):
        with pytest.raises(RefusedError):
            rate("tax" if "tax" in said else "markup", "6%", said, reply=reply, is_set=is_set)


@pytest.mark.parametrize("said", ["130 is what I charge", "$130 is what we charge"])
def test_what_i_charge_answers_the_question(said: str) -> None:
    assert rate("labor", said, reply=LABOR) == 130
    for reply in ("All right.", "What do you charge for the welding?", BELT_AND_LABOR):
        with pytest.raises(RefusedError):
            rate("labor", said, reply=reply, known=BELT)


# --- U4: a labor rate that is asked about is no time --------------------------------------------


@pytest.mark.parametrize(
    ("said", "reply", "places"),
    [
        ("labor 120, the belt is 120 too", EVERY_RATE, {0}),
        ("the belt is 45, labor is $120", LABOR, {1}),
        ("labor 12, the belt is 120 too", EVERY_RATE, set()),  # 12 can be hours
        ("labor 800, the belt is 120 too", EVERY_RATE, set()),  # the price of the whole job
        ("labor is 120, the belt is 120 too", "All right.", set()),
        ("labor for the belt is 120", EVERY_RATE, set()),
    ],
)
def test_which_number_may_be_the_labor_rate(said: str, reply: str, places: set[int]) -> None:
    assert may_be_labor_rate(said, reply) == places


# --- An open line in the table ------------------------------------------------------------------


def test_an_open_part_has_no_labor_rate() -> None:
    """Welding that waits for its price may have a rate of its own. A belt can't."""

    def reply(item: str) -> str:
        return f"Added.\n\n{START}1\n\n| 1 | {item} | 1 | | **needs your price** |"

    said = "raise the labor rate to 140"
    assert rate("labor", said, reply=reply("Belt"), known=BELT) == 140
    both = reply("Belt") + "\n| 2 | Welding | 1 | | **needs your price** |"
    for asked, words in (
        (reply("Welding"), said),
        (both, said),
        (reply("Belt"), "140 an hour"),
        (reply("Belt"), "markup is 30%"),
    ):
        with pytest.raises(RefusedError):
            rate("markup" if "markup" in words else "labor", words, reply=asked, known=BELT)


@pytest.mark.parametrize("said", ["6, 60 for the belt", "6, the belt is 6", "the belt is 60, 6"])
def test_two_plain_numbers_after_a_question_for_the_tax(said: str) -> None:
    for words in {said, "6"}:
        with pytest.raises(RefusedError):
            rate("tax", words, said, reply="What sales tax rate should I use?", known=BELT)
