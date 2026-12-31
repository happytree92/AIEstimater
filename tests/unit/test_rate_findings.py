"""What the first review and the first test of change 2.7 found in the words for a rate.

Each phrase is tried after each question that the chat can ask, because the first round read them
wrong only after one of these. Invented words only.
"""

import re
from collections.abc import Set
from decimal import Decimal

import pytest

from estimator.tools.owner_words import RefusedError
from estimator.tools.rate_words import RATES, Known, Which, is_said_as_rate, rate_places
from estimator.tools.render import START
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
        ("labor", "change the labor rate to 140 for this quote", COST, "140"),
        ("markup", "30%", MARKUP, "30"),
        ("markup", "thirty percent over cost", MARKUP, "30"),
        ("markup", "30% markup on all parts", COST, "30"),
        ("markup", "our usual markup is 30 on all parts", COST, "30"),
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
        "I added the welding. What is your usual markup for this quote?",
    ],
)
def test_a_question_about_the_whole_quote_is_answered_by_a_number(reply: str) -> None:
    assert rate("markup", "10 percent", reply=reply) == 10


@pytest.mark.parametrize("reply", ["Welding:\nWhat hourly rate should I use?"])
def test_an_answer_about_one_job_is_no_labor_rate(reply: str) -> None:
    with pytest.raises(RefusedError):
        rate("labor", "95 an hour", reply=reply)
    assert (
        rate("labor", "95", reply="Added the welding. What is your labor rate for this quote?")
        == 95
    )


# The third time that this was found, so here is every reply about one line with every wording of an
# answer. Only an answer that says "for the whole quote" itself may count.
OPEN_LINES = [
    "| 1 | Drive belt | 1 | | **needs your price** |",
    "| 1 | Drive belt | 1 | | **needs your price** |\n| 2 | Pump | 1 | | **needs a markup** |",
    "| 1 | Drive belt | 1 | | **needs your price and a quantity** |",
]
ABOUT_ONE_LINE = [
    "What do you want to charge for the alternator?",
    "What does the alternator cost you?",
    "What markup on the machine shop?",
    "What markup should I put on the belt?",
    "What do you charge for the welding?",
    "What is your labor rate for the welding?",
    "What is the machine shop's hourly rate?",
    "Is the belt a dealer part?",
    "Next is the machine shop. What is your usual markup?",
    "Next is the welding. What is your labor rate?",
    "What markup should I use for this quote? And what markup on the machine shop?",
    "What labor rate should I use for this quote? What is your labor rate for the welding?",
    "The machine shop line still needs your price.",
    "The machine shop line still needs a markup.",
    "The welding still needs a labor rate.",
    "I need the price of the alternator.",
    "Tell me what you charge for the welding.",
    "Tell me the markup on the belt.",
    "Machine shop:",
    f"The machine shop line still needs your price.\n\n{START}1\n\nthe quote needs a markup.",
    f"The welding is next.\n\n{START}1\n\nthe quote needs a labor rate.",
    # An open line counts wherever it is said, also in the table alone.
    *(f"{said}\n\n{START}1\n\n{table}" for said in ("Added.", "Done.", "") for table in OPEN_LINES),
]
OF_THE = ["", "the ", "my ", "our ", "the usual ", "my usual ", "our usual ", "our normal "]
OF_COST = ["cost", "my cost", "our cost"]
FOR_ONE: list[tuple[Which, str]] = [
    *(("markup", f"{whose}markup is 10%") for whose in OF_THE),
    *(("markup", f"10% is {whose}markup") for whose in OF_THE),
    *(("markup", f"use {whose}markup of 10%") for whose in OF_THE),
    *(("markup", f"put {whose}markup at 10%") for whose in OF_THE),
    *(("markup", f"10% over {cost}") for cost in OF_COST),
    *(("markup", f"The alternator costs me $180, 10% over {cost}") for cost in OF_COST),
    *(("markup", said) for said in ("10%", "10", "10 percent", "10% markup", "10 over cost")),
    *(("labor", f"{whose}labor rate is 90") for whose in OF_THE),
    *(("labor", f"{whose}shop rate is 90 an hour") for whose in OF_THE),
    *(("labor", f"{whose}labor is 90 an hour") for whose in OF_THE),
    *(("labor", f"change {whose}labor rate to 90") for whose in OF_THE),
    *(
        ("labor", said)
        for said in ("90", "90 an hour", "we charge 90 an hour", "$90/hr", "it's 90")
    ),
    *(("tax", said) for said in ("8", "8%", "it's 8 percent")),  # with its name it is the quote's
]


@pytest.mark.parametrize("reply", ABOUT_ONE_LINE)
def test_after_a_reply_about_one_line_only_the_answer_can_name_the_quote(reply: str) -> None:
    known = QUOTE._replace(places=frozenset({0}))
    taken = []
    for which, said in FOR_ONE:
        number = next(word for word in ("$90", "90", "10%", "10", "8%", "8") if word in said)
        for words in (said, number):
            try:
                rate(which, words, said, reply=reply, known=known)
            except RefusedError:
                continue
            taken.append((which, said))
    assert taken == []


@pytest.mark.parametrize("reply", ABOUT_ONE_LINE)
@pytest.mark.parametrize(
    ("which", "said", "value"),
    [
        ("markup", "10% markup for everything", 10),
        ("markup", "10% markup on everything", 10),
        ("markup", "10% markup on all parts", 10),
        ("markup", "our markup is 10% for this quote", 10),
        ("markup", "10% over our cost on all parts", 10),
        ("labor", "our labor rate is 90 for this quote", 90),
        ("labor", "90 an hour for the whole quote", 90),
        ("labor", "90 an hour for everything", 90),
        ("tax", "tax is 8%", 8),
        ("tax", "our sales tax rate is 8%", 8),
    ],
)
def test_an_answer_for_the_whole_quote_counts_after_any_reply(
    reply: str, which: Which, said: str, value: int
) -> None:
    assert rate(which, said, reply=reply) == value


@pytest.mark.parametrize(
    "reply",
    [
        "",
        "Done.",
        "Ok.",
        "What labor rate and markup should I use for this quote?",
        "Added the alternator. What labor rate and markup should I use for this quote?",
        f"{START}1\n\nthe quote needs a markup, and a labor rate.",
    ],
)
def test_after_a_reply_about_nothing_else_a_named_rate_counts(reply: str) -> None:
    assert rate("markup", "our markup is 10%", reply=reply) == 10
    assert rate("markup", "10% over my cost", reply=reply) == 10
    assert rate("labor", "our labor rate is 90", reply=reply) == 90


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


# --- The tester's findings on 07f8fdd ---------------------------------------------------------

EVERY_RATE = "What sales tax rate, labor rate and markup should I use for this quote?"


@pytest.mark.parametrize("is_set", [True, False])
@pytest.mark.parametrize("reply", ["", "Here it is.", TAX, LABOR, MARKUP, EVERY_RATE])
@pytest.mark.parametrize(
    "said",
    [
        *("plus 10 an hour", "+10 an hour", "and 10 an hour", "ok, plus 10 an hour"),
        *("tax is 7% plus 10 an hour", "charge 10 an hour plus", "& 5% markup", "plus 5% markup"),
        *("plus 2% tax", "+2% tax", "and 2% tax", "yes and 2% tax", "tax is 7%, plus 10 an hour"),
        *("10 more an hour", "an extra 5% markup", "5% markup on top", "2% less tax"),
        *("10 off the labor rate", "bump the labor rate up 10", "knock the tax down 1 percent"),
        *("raise the labor rate by 10", "another 5% markup", "add 2% tax", "add 10 an hour"),
        *("labor rate +10", "labor rate plus 10", "tax + 2%", "tax, plus 2%", "markup & 5%"),
        *("30% over cost plus 5%", "6% tax and 2% tax", "8.25% tax for him", "100 an hour for him"),
    ],
)
def test_more_or_less_of_a_rate_is_no_rate(said: str, reply: str, is_set: bool) -> None:
    taken = []
    for which in RATES:
        for words in (said, *re.findall(r"[\d.]+%?", said)):
            try:
                taken.append((which, rate(which, words, said, reply=reply, is_set=is_set)))
            except RefusedError:
                continue
    # On a quote without a tax this can only be the tax. See the end of this file.
    is_the_tax = said in ("plus 2% tax", "+2% tax", "add 2% tax") and not is_set
    assert {*taken} == ({("tax", Decimal(2))} if is_the_tax else set())


@pytest.mark.parametrize("said", ["and 10 an hour", "tax is 7% and 10 an hour", "10 an hour"])
def test_and_joins_only_rates_that_say_which_one_they_are(said: str) -> None:
    with pytest.raises(RefusedError):
        rate("labor", "10 an hour", said, reply="Here it is.", is_set=True)
    named = "tax is 7% and the labor rate is 120"
    assert rate("labor", "120", named, reply="Here it is.", is_set=True) == 120
    assert rate("labor", "130/hr", "6% tax and 130/hr and 25% markup", reply=EVERY_RATE) == 130


@pytest.mark.parametrize(
    ("which", "said", "reply", "value"),
    [
        ("tax", "ok 8.25% then", TAX, "8.25"),
        ("tax", "should be 8.25%", TAX, "8.25"),
        ("tax", "go with 7.25%", TAX, "7.25"),
        ("tax", "tax rate's 7%", TAX, "7"),
        ("tax", "yea 6%", TAX, "6"),
        ("tax", "6% tax pls", TAX, "6"),
        ("labor", "my rate is 135", LABOR, "135"),
        ("labor", "shop rate's 140", LABOR, "140"),
        ("labor", "130/h", LABOR, "130"),
        ("labor", "actually the labor rate is 135", LABOR, "135"),
        ("labor", "change the labor rate back to 130", "Here it is.", "130"),
        ("markup", "30% on everything", MARKUP, "30"),
        ("markup", "30 percent on parts", MARKUP, "30"),
        ("markup", "cost plus 30%", MARKUP, "30"),
        ("markup", "my markup's 30%", MARKUP, "30"),
        ("tax", "tax 6 labor 130 markup 30", EVERY_RATE, "6"),
        ("labor", "tax 6 labor 130 markup 30", EVERY_RATE, "130"),
        ("markup", "tax 6 labor 130 markup 30", EVERY_RATE, "30"),
    ],
)
def test_more_plain_answers_are_read(which: Which, said: str, reply: str, value: str) -> None:
    number = value + "%" if value + "%" in said else value
    assert rate(which, number, said, reply=reply) == Decimal(value)


@pytest.mark.parametrize("reply", ABOUT_ONE_LINE)
@pytest.mark.parametrize(
    ("which", "said"),
    [
        ("labor", "my rate is 90"),
        ("labor", "shop rate's 90"),
        ("labor", "90/h"),
        ("markup", "30% on parts"),
        ("markup", "30% on everything"),
        ("markup", "cost plus 30%"),
        ("tax", "8% on everything"),
    ],
)
def test_the_new_wordings_need_a_question_about_the_quote(
    which: Which, said: str, reply: str
) -> None:
    with pytest.raises(RefusedError):
        rate(which, said, reply=reply)


@pytest.mark.parametrize("said", ["tax is 30%, markup 6%", "tax is 60"])
def test_a_rate_that_nobody_has_spoils_the_message(said: str) -> None:
    with pytest.raises(RefusedError):
        rate("markup", "6", said, reply=EVERY_RATE)
    with pytest.raises(RefusedError):
        rate("tax", "is", said, reply=EVERY_RATE)
    with pytest.raises(RefusedError):
        rate("markup", "130%", reply=MARKUP)  # 130% of the cost?


OFFERED = Known(offered=frozenset({"belt"}))


@pytest.mark.parametrize("no", ["no belt", "no belt needed", "skip the belt", "leave out the belt"])
@pytest.mark.parametrize(
    "reply",
    [
        f"Do you want the belt? {EVERY_RATE}",
        "Do you want the belt? What sales tax rate and labor rate should I use?",
        "Do you want the belt, and what labor rate should I use for this quote?",
        "Here it is.",
    ],
)
def test_a_no_to_an_offered_part_may_stand_beside_a_rate(no: str, reply: str) -> None:
    said = f"{no}, tax is 6%, labor rate 120"
    assert rate("tax", "6%", said, reply=reply, known=OFFERED) == 6
    assert rate("labor", "120", said, reply=reply, known=OFFERED) == 120
    for other in ("no tax, labor rate 120", "no discount, labor rate 120"):
        with pytest.raises(RefusedError):
            rate("labor", "120", other, reply=reply, known=OFFERED)


def test_a_markup_asked_beside_an_offered_part_may_be_for_that_part() -> None:
    reply = "Do you want the belt? What markup should I use?"
    with pytest.raises(RefusedError):
        rate("markup", "our markup is 30%", reply=reply, known=OFFERED)


@pytest.mark.parametrize("said", ["add 6% tax", "plus 6% tax", "+6% tax", "add 6 percent tax"])
def test_an_added_tax_is_the_tax_of_a_quote_that_has_none(said: str) -> None:
    for reply in ("", "Here it is.", TAX, MARKUP, EVERY_RATE):
        assert rate("tax", said, reply=reply) == 6
        with pytest.raises(RefusedError):
            rate("tax", said, reply=reply, is_set=True)
    # A part may be open, or the tax that the shop paid on it.
    for reply in ABOUT_ONE_LINE:
        with pytest.raises(RefusedError):
            rate("tax", said, reply=reply)
    beside = QUOTE._replace(places=frozenset({0}))
    with pytest.raises(RefusedError):
        rate("tax", "6", f"The alternator costs me $180, {said}", known=beside)


@pytest.mark.parametrize("said", ["add 10 an hour", "add 5% markup", "plus 10% markup"])
def test_an_added_labor_rate_or_markup_is_always_asked_about(said: str) -> None:
    for which in RATES:
        with pytest.raises(RefusedError):
            rate(which, said)


@pytest.mark.parametrize("said", ["sales tax here is 7.75%", "taxs is 7.75%", "taxes are 7.75%"])
def test_other_names_for_the_tax_are_read(said: str) -> None:
    assert rate("tax", said, reply=TAX) == Decimal("7.75")


@pytest.mark.parametrize("table", OPEN_LINES)
def test_an_answer_to_the_question_itself_counts_beside_an_open_line(table: str) -> None:
    """Otherwise the chat would ask for the markup again and again."""
    below = f"\n\n{START}1\n\n{table}"
    assert rate("labor", "90 an hour", reply=LABOR + below) == 90
    for said in ("30% over my cost", "30%"):
        assert rate("markup", said, reply=MARKUP + below) == 30
        with pytest.raises(RefusedError):
            rate("markup", said, reply=TAX + below)


def test_the_labor_rate_answers_the_line_that_needs_it() -> None:
    table = "| 1 | Pump | 1 | | **needs your price** |\n| 2 | Labor | | | **needs a labor rate** |"
    for prose in ("Added.", ""):
        reply = f"{prose}\n\n{START}1\n\n{table}"
        assert rate("labor", "labor is $120 an hour", reply=reply) == 120
        for which, said in (("labor", "120 an hour"), ("markup", "markup is 30%")):
            with pytest.raises(RefusedError):
                rate("labor" if which == "labor" else "markup", said, reply=reply)


BELT_AND_TAX = "The belt still needs your price. What sales tax rate should I use?"


@pytest.mark.parametrize(
    ("said", "place"),
    [
        ("$45, tax 6%", 0),
        ("$45 and tax 6%", 0),
        ("$45 and 6%", 0),
        ("45 and 6%", 0),
        ("45, 6%", 0),
        ("tax 6%, belt 45", 1),
        ("belt is 45, tax is 6%", 0),
        ("6% and the belt is $45", 1),
        ("tax 6%, $45", 1),
    ],
)
def test_a_price_and_the_tax_in_one_answer(said: str, place: int) -> None:
    known = Known(items=frozenset({"drive", "belt"}))
    assert rate("tax", said, reply=BELT_AND_TAX, known=known) == 6
    assert rate_places(said, BELT_AND_TAX, known) == {1 - place}
    assert not is_said_as_rate(said, BELT_AND_TAX, place, items=known.items)


@pytest.mark.parametrize(
    "said",
    ["tax 6, 7", "8 and 6%", "tax 6%, belt 45%", "6% and belt", "45 and 6% markup", "6% and 45%"],
)
def test_two_numbers_that_may_both_be_the_tax_are_asked_about(said: str) -> None:
    known = Known(items=frozenset({"drive", "belt"}))
    with pytest.raises(RefusedError):
        rate("tax", said, reply=BELT_AND_TAX, known=known)


def test_money_answers_a_question_about_the_labor_rate_only() -> None:
    assert not is_said_as_rate("$45", BELT_AND_TAX, 0)
    assert is_said_as_rate("$45", "What is your labor rate?", 0)
    assert is_said_as_rate("45", TAX, 0)
