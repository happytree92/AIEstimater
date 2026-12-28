"""What the first review and the first test of change 2.7 found in the words for a rate.

Each phrase is tried after each question that the chat can ask, because the first round read them
wrong only after one of these. Invented words only.
"""

from collections.abc import Set
from decimal import Decimal

import pytest

from estimator.tools.owner_words import RefusedError
from estimator.tools.rate_words import RATES, Known, Which, rate_places
from estimator.workspace.vehicle import Car
from tests.unit.test_rate_words import rate

TAX = "What sales tax rate should I use?"
LABOR = "What is your labor rate?"
MARKUP = "What markup should I use?"
ALL = "What sales tax rate, labor rate and markup should I use?"
REPLIES = ("", TAX, LABOR, MARKUP, ALL)

# What the whole message says, and the words that the AI may quote from it.
NO_RATE = [
    # F1: a markup or a rate for one part or one job.
    ("costs me $180 plus 30% markup", "30% markup"),
    ("The alternator costs me $180 plus 30% markup", "30% markup"),
    ("30% markup on that one", "30% markup"),
    ("mark it up 30%", "mark it up 30%"),
    ("mark that up 30%", "30%"),
    ("For the welding, $90 an hour", "$90 an hour"),
    # F6: a question, and a correction.
    ("is the tax 6 percent", "tax 6 percent"),
    ("is the tax 6 percent", "6 percent"),
    ("tax is 6, sorry 7", "tax is 6"),
    ("tax is 6, sorry 7", "7"),
    # The first test: a price for the job is no rate for an hour.
    ("400 for labor", "400 for labor"),
    ("labor is 400", "labor is 400"),
    ("make the labor 400", "make the labor 400"),
    ("charge him 400 for the job", "400"),
    ("$900", "$900"),
    ("8.25%, but he's exempt", "8.25%"),
    ("he's a senior, 10%", "10%"),
    ("card fee, 3%", "3%"),
    ("shop supplies, 5%", "5%"),
    ("30%, except the belt", "30%"),
    ("8 and an eighth", "8"),
    ("8 and an eighth", "8 and an eighth"),
    ("the guy across the street, 95 an hour", "95 an hour"),
    ("6% state plus 1.5% county", "6% state"),
    ("6% state plus 1.5% county", "6%"),
    ("6% state plus 1.5% county", "1.5%"),
    ("130, but 120 for him", "130"),
    ("130, but 120 for him", "120"),
    ("give the military discount, 5%", "5%"),
]


@pytest.mark.parametrize(("message", "words"), NO_RATE)
def test_a_phrase_that_was_misread_is_asked_again(message: str, words: str) -> None:
    for reply in REPLIES:
        for which in RATES:
            for is_set in (False, True):
                with pytest.raises(RefusedError):
                    rate(which, words, message, reply=reply, is_set=is_set)


@pytest.mark.parametrize(
    ("which", "message", "reply", "value"),
    [
        ("tax", "8 and 3/4 percent", TAX, "8.75"),
        ("tax", "8 3/4%", TAX, "8.75"),
        ("tax", "8\u00be%", TAX, "8.75"),
        ("tax", "7 point 5", TAX, "7.5"),
        ("tax", "seven point two five percent", TAX, "7.25"),
        ("labor", "one thirty an hour", LABOR, "130"),
        ("labor", "one thirty five an hour", "", "135"),
        ("markup", "30 over cost", MARKUP, "30"),
        ("tax", "tax 8.25, labor 130, markup 30", ALL, "8.25"),
        ("labor", "tax 8.25, labor 130, markup 30", ALL, "130"),
        ("markup", "tax 8.25, labor 130, markup 30", ALL, "30"),
    ],
)
def test_a_phrase_that_was_asked_needlessly_is_read(
    which: Which, message: str, reply: str, value: str
) -> None:
    words = message
    if message.startswith("tax 8.25"):
        words = {"tax": "tax 8.25", "labor": "labor 130", "markup": "markup 30"}[which]
    assert rate(which, words, message, reply=reply) == Decimal(value)


# --- Closed by default ----------------------------------------------------------------------------

COST = "What does the alternator cost you?"
BELT = "Should I put 30% markup on the belt?"
WELDING = "What do you charge for the welding?"


@pytest.mark.parametrize(
    ("which", "words", "message", "reply"),
    [
        ("tax", "tax is 6", "tax is 6, 7", TAX),
        ("tax", "one percent tax", "one percent tax", TAX),
        ("tax", "6", "6, 7", TAX),
        ("tax", "8", "8,25", TAX),
        ("tax", "8.25% tax", "8.25% tax, 10%", ""),
        ("tax", "6% tax", "6% tax, 7% tax", ""),
        ("tax", "8.25%", "no, 8.25%", TAX),
        ("tax", "8.25%", "8.25%?", TAX),
        ("tax", "8.25%", "8.25% on parts only", TAX),
        ("tax", "8.25%", "8.25% unless he pays cash", TAX),
        ("tax", "2.5", "2.5", f"{TAX} Which engine does it have?"),
        ("tax", "10%", "10%", f"{TAX} What discount do you want to give?"),
        ("tax", "2.5", "2.5", "Tell me the engine size."),
        ("tax", "45", "tax is 45", ""),
        ("labor", "10", "10", "How many hours at your labor rate?"),
        ("labor", "400", "400", LABOR),  # more likely the price of the job
        ("labor", "$130", "$130", LABOR),
        ("labor", "130%", "130%", LABOR),
        ("labor", "labor 130", "labor 130", LABOR),
        ("labor", "labor 400", "tax 8.25, labor 400, markup 30", ALL),
        ("labor", "labor 130", "tax 8.25, labor 130, markup 30", TAX),
        ("labor", "labor 130", "tax 8.25, labor 130", ""),
        ("labor", "one thirty", "one thirty", LABOR),
        ("labor", "95 an hour", "95 an hour", WELDING),
        ("labor", "95 an hour", "we charge 95 an hour", WELDING),
        ("labor", "95 an hour", "95 an hour for welding", LABOR),
        ("labor", "flat rate 400", "flat rate 400", LABOR),
        ("markup", "30% markup", "yes, 30% markup", BELT),
        ("markup", "markup is 30", "markup is 30", COST),
        ("markup", "30%", "30%", BELT),
        ("markup", "$30 over cost", "$30 over cost", MARKUP),
        ("markup", "30 over cost", "30 over cost", COST),
        ("markup", "30 over cost", "30 over cost", ""),
        ("markup", "30% over cost", "30% over cost", COST),
        ("markup", "180", "180", MARKUP),  # it can be the price of the part
        ("markup", "30", "no markup, 30", MARKUP),
    ],
)
def test_what_is_not_surely_the_rate_is_asked(
    which: Which, words: str, message: str, reply: str
) -> None:
    with pytest.raises(RefusedError):
        rate(which, words, message, reply=reply)


@pytest.mark.parametrize(
    ("which", "message", "reply", "value"),
    [
        ("tax", "8.25", TAX, "8.25"),
        ("tax", "8.25%, thanks", TAX, "8.25"),
        ("tax", "yes, 8.25%", TAX, "8.25"),
        ("tax", "0", TAX, "0"),
        ("tax", "no, the tax is 7%", "", "7"),
        ("tax", "8.25", f"Added the belt. {TAX}", "8.25"),
        ("tax", "8.25% for this quote", TAX, "8.25"),
        ("labor", "130", LABOR, "130"),
        ("labor", "a hundred and thirty", LABOR, "130"),
        ("labor", "ninety five an hour", LABOR, "95"),
        ("labor", "change the labor rate to 140", COST, "140"),
        ("markup", "30%", MARKUP, "30"),
        ("markup", "thirty percent over cost", MARKUP, "30"),
        ("markup", "30% markup on all parts", COST, "30"),
        ("markup", "our usual markup is 30", COST, "30"),
    ],
)
def test_a_plain_answer_is_read(which: Which, message: str, reply: str, value: str) -> None:
    words = message.removesuffix(", thanks").removeprefix("no, ")
    assert rate(which, words, message, reply=reply) == Decimal(value)


UNKNOWN = ("exempt", "except the belt", "for him", "maybe", "county", "or so", "not", "off", "7/8")


@pytest.mark.parametrize("which", RATES)
def test_one_word_that_the_app_does_not_know_is_enough_to_ask(which: Which) -> None:
    said = {"tax": "tax is 8 percent", "labor": "labor is 95 an hour", "markup": "30% markup"}
    question = {"tax": TAX, "labor": LABOR, "markup": MARKUP}[which]
    whole = said[which]
    assert rate(which, whole, whole, reply=question)
    words = whole.split()
    for more in UNKNOWN:
        for at in range(len(words) + 1):
            for cut in ("", ",", ".", " and"):
                message = " ".join([*words[:at], more + cut, *words[at:]])
                number = next(word for word in words if word[0].isdigit())
                with pytest.raises(RefusedError):
                    rate(which, number, message, reply=question)


ONE_LINE = [
    "What markup on the machine shop?",
    "What markup on the shop?",
    "What markup on the labor?",
    "What markup should I add to the labor?",
    "What markup should I put on it?",
    "What markup here?",
    "The machine shop bill has no markup yet. What markup should I use?",
    "Machine shop:\nWhat markup should I use?",
    "**Machine shop**\n\nWhat markup should I use?",
    "Next is the machine shop. What markup should I use?",
    "What is your labor rate? What markup on the shop?",
]


@pytest.mark.parametrize("reply", ONE_LINE)
@pytest.mark.parametrize("said", ["10 percent", "10", "markup is 10 percent", "10% markup"])
def test_an_answer_about_one_line_is_no_markup_for_the_quote(reply: str, said: str) -> None:
    """S1, found after the first test. The markup of one line comes with a later change."""
    with pytest.raises(RefusedError):
        rate("markup", said, said, reply=reply)
    whole = "10% markup on all parts"  # the owner can always name the whole quote
    assert rate("markup", whole, reply=reply) == 10


@pytest.mark.parametrize(
    "reply",
    [
        "What markup should I use?",
        "Done. What markup should I use?",
        "The machine shop is on it. What markup should I use for this quote?",
        "Added the alternator.\n\nWhat markup should I use on parts?",
        "I added the welding. What is your usual markup?",
    ],
)
def test_a_question_about_the_whole_quote_is_answered_by_a_number(reply: str) -> None:
    assert rate("markup", "10 percent", reply=reply) == 10


@pytest.mark.parametrize("reply", ["Welding:\nWhat hourly rate should I use?"])
def test_an_answer_about_one_job_is_no_labor_rate(reply: str) -> None:
    with pytest.raises(RefusedError):
        rate("labor", "95 an hour", reply=reply)
    assert rate("labor", "95", reply="Added the welding. What is your labor rate?") == 95


OUTBACK = Car(year=2010, make="Subaru", model="Outback")
QUOTE = Known(
    items=frozenset({"alternator", "tensioner"}), work=frozenset({"alternator"}), car=OUTBACK
)


@pytest.mark.parametrize(
    ("which", "words", "message", "places", "is_read"),
    [
        # A price or time that a line has, and nothing more in those words.
        ("tax", "tax 6%", "The alternator costs me $180, tax 6%", {0}, True),
        ("tax", "tax 6%", "The alternator costs me $180, tax 6%", {}, False),
        ("tax", "tax 6%", "The alternator costs me $180 without tax, tax 6%", {0}, False),
        ("tax", "tax 6%", "The starter costs me $180, tax 6%", {0}, False),
        ("labor", "130 an hour", "1.5 hours, 130 an hour", {0}, True),
        ("labor", "90 an hour", "alternator 1.5 hours, 90 an hour", {0}, False),
        ("markup", "30% markup", "costs me $180 plus 30% markup", {0}, False),
        ("markup", "30% markup", "It costs me $180. 30% markup", {0}, False),
        ("markup", "30% markup", "30% markup, the alternator costs me $180", {1}, False),
        ("markup", "markup is 30%", "alternator $180, markup is 30%", {0}, False),
        ("markup", "30% markup on parts", "costs me $180, 30% markup on parts", {0}, True),
        # The job of the quote, by its vehicle and its work.
        ("tax", "8% tax", "Alternator on a 2010 Outback, 8% tax", {}, True),
        ("tax", "8% tax", "Alternator for a tax exempt 2010 Outback, 8% tax", {}, False),
        ("tax", "8% tax", "Alternator and starter on a 2010 Outback, 8% tax", {}, False),
        ("tax", "8% tax", "Starter on a 2010 Outback, 8% tax", {}, False),
        ("markup", "30% markup", "Alternator on a 2010 Outback, 30% markup", {}, False),
    ],
)
def test_what_the_app_has_understood_may_stand_beside_a_rate(
    which: Which, words: str, message: str, places: Set[int], is_read: bool
) -> None:
    known = QUOTE._replace(places=frozenset(places))
    if is_read:
        assert rate(which, words, message, reply=ALL, known=known)
    else:
        with pytest.raises(RefusedError):
            rate(which, words, message, reply=ALL, known=known)


def test_an_answer_about_a_rate_is_no_price_later() -> None:
    assert rate_places("30", MARKUP) == {0}
    assert rate_places("7 point 5", TAX) == {0, 1}
    assert rate_places("30", COST) == frozenset()
    assert rate_places("the alternator costs me 180, tax 6%", TAX) == frozenset()
