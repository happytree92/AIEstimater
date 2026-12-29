"""One number, one meaning: a markup of one line or of the quote, a cost, a price or a discount.

Written before running it. Each row has the message, the markup of each line, the markup of the
whole quote, and the lines and meanings that the other numbers may have. Invented sentences only.
"""

import pytest

from estimator.tools.line_markup import line_markups
from estimator.tools.owner_words import RefusedError, clash, read
from estimator.tools.price_words import What
from estimator.tools.rate_words import Known, read_rate
from estimator.workspace.documents import Entry

NAMES = {
    "S": ("service", "Machine shop"),
    "B": ("part", "Drive belt"),
    "A": ("part", "Alternator"),
    "W": ("service", "Welding"),
    "E": ("labour", "Assemble engine"),
}
LINES = [
    Entry.model_validate({"line_id": key, "kind": kind, "description": name, "taxable": True})
    for key, (kind, name) in NAMES.items()
]
ASKED = "What markup on the machine shop?"
FOR_ALL = "What markup should I use for this quote?"

# The markup of one line.
ONE_LINE = [
    ("the machine shop gets a 10% markup", "S10"),
    ("machine shop markup 10%", "S10"),
    ("machine shop: 10% markup", "S10"),
    ("markup for the machine shop is 12.5%", "S12.5"),
    ("use 10% markup for the machine shop", "S10"),
    ("just 10% on the machine shop", "S10"),
    ("only charge 10% markup on the machine shop", "S10"),
    ("set markup on the welding to 15%", "W15"),
    ("change the machine shop markup to 12%", "S12"),
    ("make the markup on the machine shop 12%", "S12"),
    ("mark the welding up 15 percent", "W15"),
    ("mark up the alternator 30%", "A30"),
    ("30% markup on the alternator please", "A30"),
    ("ok, 10% markup on the machine shop", "S10"),
    ("0% markup on the machine shop", "S0"),
    ("machine shop is my cost plus 10%", "S10"),
    ("cost plus 10% for the machine shop", "S10"),
    ("the belt gets 40% markup, the alternator 20% markup", "B40 A20"),
    ("10% markup on the machine shop and 15% markup on the welding", "S10 W15"),
    ("10% markup on the machine shop. 30% markup on the alternator.", "S10 A30"),
    ("the machine shop charges me 1400, mark it up 10%", "S10"),
    ("the machine shop costs me 1400, mark it up 10%", "S10"),
    ("welding 200, mark it up 15%", "W15"),
    ("the shop is 1400, 10% markup on the machine shop", "S10"),
    ("usual markup on the welding", "Wusual"),
    ("machine shop back to the usual markup", "Susual"),
    ("normal markup for the machine shop", "Susual"),
]
# The markup of the whole quote, and of no line.
WHOLE = [
    ("30% markup on all parts", "30"),
    ("30% markup on everything", "30"),
    ("30% markup for this quote", "30"),
    ("30% on all parts", None),  # of what? It counts as an answer to a question.
    ("markup on everything is 30%", "30"),
    ("mark everything up 30%", "30"),
    ("our markup is 30%", "30"),
    ("30% markup", "30"),
    ("usual markup on all parts", None),
]
# Two lines are possible, or it isn't one clear markup. Everything is asked about.
UNCLEAR = [
    "machine shop 1540, that has 10% markup",
    "machine shop 1540, it is 10% markup",
    "machine shop 1540 with the 10% markup",
    "machine shop 1540 including 10% markup",
    "sell the machine shop at 1400, mark it up 10%",
    "belt 20, machine shop 1400, mark it up 10%",
    "10% markup on the outside work",
    "10% markup on the machine shop or the welding",
    "10% markup on the machine shop, welding too",
    "10% markup on the machine shop, same for the welding",
    "10% markup on the machine shop and all parts",
    "10% markup on everything but the machine shop",
    "10% markup on everything except the welding",
    "10% markup on the rest",
    "10% markup on the other one",
    "mark them up 10%",
    "10% markup on both",
    "10% markup on the heads",
    "10% markup on the machine shop heads",
    "10% markup on the belt tensioner",
    "10% to 15% markup on the machine shop",
    "maybe 10% markup on the machine shop",
    "should I do 10% markup on the machine shop",
    "what if it's 10% markup on the machine shop",
    "can I do 10% markup on the machine shop?",
    "10% markup on the machine shop is too much",
    "10% markup on the machine shop was last time",
    "last time it was 10% markup on the machine shop",
    "he wants 10% markup on the machine shop",
    "he thinks 10% markup on the machine shop is a lot",
    "no 10% markup on the machine shop",
    "never 10% markup on the machine shop",
    "at least 10% markup on the machine shop",
    "up to 10% markup on the machine shop",
    "raise the markup on the machine shop by 10%",
    "lower the machine shop markup by 5%",
    "10% less markup on the machine shop",
    "5 points more markup on the machine shop",
    "machine shop markup is 10 bucks",
    "$100 markup on the machine shop",
    "markup of 140 on the machine shop",
    "machine shop markup is 1400",
    "double the markup on the machine shop",
    "half the usual markup on the machine shop",
    "usual markup on the machine shop and the welding or not",
    "not the usual markup on the machine shop",
    "is the usual markup on the machine shop ok?",
    "no markup on the machine shop",
    "10% markup on the engine assembly",
    "10% markup on labor",
    "10% markup on my hours",
]
# A percentage that is no markup.
DISCOUNTS = [
    "10% off the machine shop",
    "take 10% off the machine shop",
    "10% discount on the machine shop",
    "give him 10% off the machine shop",
    "knock 10% off the machine shop",
    "10% cheaper on the machine shop",
    "the machine shop gives me 10% off",
    "the machine shop gives me a 10% discount",
    "I get 10% off at the machine shop",
    "machine shop 1400 less 10%",
    "machine shop 1400 minus 10%",
    "machine shop 1400, 10% off",
    "take 10% off the markup on the machine shop",
    "10% off my markup on the machine shop",
    "reduce the machine shop by 10%",
    "10% margin on the machine shop",
    "10% profit on the machine shop",
    "10% tax on the machine shop",
    "10% card fee on the machine shop",
    "10% deposit on the machine shop",
    "10% of the machine shop",
    "add 10% to the machine shop",
    "machine shop went up 10%",
    "the machine shop raised prices 10%",
    "machine shop plus 10%",
]
ANSWERS = [
    ("10%", "S10"),
    ("10", "S10"),
    ("ten percent", "S10"),
    ("10% please", "S10"),
    ("10% markup", "S10"),
    ("make it 10%", "S10"),
    ("mark it up 10%", "S10"),
    ("the usual", "Susual"),
    ("10% markup on it", "S10"),
    ("10% on all parts", ""),
    ("10% on the welding", "W10"),
    ("10% off", ""),
    ("10% or 12%", ""),
    ("not 10%", ""),
    ("10%?", ""),
    ("$10", ""),
    ("1400", ""),
    ("1540", ""),
    ("10% and the belt is 40", ""),
    ("no idea, 10% maybe", ""),
    ("whatever you think", ""),
]


def on_lines(said: str, reply: str = "") -> str:
    found = line_markups(said, reply, LINES, {})
    order = [line.line_id for line in LINES]
    said_so = sorted(found, key=lambda one: one.start if one.start else order.index(one.line))
    return " ".join(
        one.line + ("usual" if one.percent is None else f"{one.percent.normalize():f}")
        for one in said_so
    )


def on_quote(said: str, reply: str = "") -> str | None:
    known = Known(items=frozenset({"machine", "shop", "belt", "alternator", "welding"}))
    try:
        return f"{read_rate(said, [said], 'markup', [reply], is_set=False, known=known).value:f}"
    except RefusedError:
        return None


def as_amount(said: str, words: str, line: str, kind: What) -> str | None:
    """The number that the app would take for this line, if the AI says that it is this kind."""
    target = next(one for one in LINES if one.line_id == line)
    try:
        number = read(words, [said], target.description, since=0)
    except RefusedError:
        return None
    problem = clash(number, kind, target, [one for one in LINES if one is not target])
    return None if problem else f"{number.value:f}"


@pytest.mark.parametrize(("said", "lines"), ONE_LINE)
def test_a_markup_for_one_line(said: str, lines: str) -> None:
    assert on_lines(said) == lines
    assert on_quote(said) is None


@pytest.mark.parametrize(("said", "percent"), WHOLE)
def test_a_markup_for_the_quote(said: str, percent: str | None) -> None:
    assert on_quote(said) == percent
    assert on_lines(said) == ""


@pytest.mark.parametrize("said", [*UNCLEAR, *DISCOUNTS])
@pytest.mark.parametrize("reply", ["", ASKED])
def test_what_is_unclear_or_no_markup_changes_nothing(said: str, reply: str) -> None:
    assert on_lines(said, reply) == ""
    assert on_quote(said, reply) is None


@pytest.mark.parametrize(("said", "lines"), ANSWERS)
def test_an_answer_to_the_question_about_one_line(said: str, lines: str) -> None:
    assert on_lines(said, ASKED) == lines
    if lines:
        assert on_quote(said, ASKED) is None


@pytest.mark.parametrize("said", ["10%", "10% markup"])
def test_the_same_answer_to_the_question_about_the_quote(said: str) -> None:
    assert on_lines(said, FOR_ALL) == ""
    assert on_quote(said, FOR_ALL) == "10"


@pytest.mark.parametrize(
    ("said", "words", "kind", "value"),
    [
        ("the machine shop charges me 1400", "charges me 1400", "supplier_cost", "1400"),
        ("the machine shop charges me 1400", "charges me 1400", "selling_price", None),
        ("machine shop costs me 1400", "costs me 1400", "supplier_cost", "1400"),
        ("machine shop costs me 1400", "costs me 1400", "selling_price", None),
        ("bill him 1400 for the machine shop", "bill him 1400", "selling_price", "1400"),
        ("bill him 1400 for the machine shop", "bill him 1400", "supplier_cost", None),
        # Ambiguous as ever: the chat has to ask which one, and the app takes either.
        ("machine shop 1400", "machine shop 1400", "supplier_cost", "1400"),
        ("machine shop 1400", "machine shop 1400", "selling_price", "1400"),
        # A percentage is never an amount.
        ("mark the machine shop up 10%", "10%", "selling_price", None),
        ("mark the machine shop up 10%", "10%", "supplier_cost", None),
        ("10% markup on the machine shop", "10% markup", "selling_price", None),
        ("10% off the machine shop", "10% off", "selling_price", None),
        ("machine shop 1400, mark it up 10%", "mark it up 10%", "supplier_cost", None),
        ("machine shop 1400, mark it up 10%", "machine shop 1400", "supplier_cost", "1400"),
    ],
)
def test_a_cost_is_no_price_and_a_percentage_is_neither(
    said: str, words: str, kind: What, value: str | None
) -> None:
    assert as_amount(said, words, "S", kind) == value
