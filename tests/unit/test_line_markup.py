"""A markup for one line, in the owner's words (ADR-0050, change 3.2). Invented data only."""

from decimal import Decimal

import pytest

from estimator.tools.line_markup import LineMarkup, line_markups, read_line_markup
from estimator.tools.owner_words import RefusedError
from estimator.tools.rate_words import Known, read_rate
from estimator.workspace.documents import Entry
from tests.unit.test_rate_findings import ABOUT_ONE_LINE, FOR_ONE

NAMES = {
    "L1": ("service", "Machine shop"),
    "L2": ("part", "Drive belt"),
    "L3": ("part", "Alternator"),
    "L4": ("service", "Welding"),
    "L5": ("labour", "Assemble engine"),
}
LINES = [
    Entry.model_validate({"line_id": key, "kind": kind, "description": name, "taxable": True})
    for key, (kind, name) in NAMES.items()
]
KNOWN = Known()
SHOP = "What markup on the machine shop?"


def found(said: str, reply: str = "", taken: dict[int, str] | None = None) -> dict[str, str]:
    """What each line gets: "10", or "usual"."""
    return {
        one.line: "usual" if one.percent is None else f"{one.percent:f}"
        for one in line_markups(said, reply, LINES, taken or {})
    }


@pytest.mark.parametrize(
    "said",
    [
        "10% markup on the machine shop",
        "a 10 percent markup for the machine shop",
        "put a 10% markup on the machine shop",
        "put 10% on the machine shop",
        "only 10% on the machine shop please",
        "10 markup on the machine shop",
        "markup on the machine shop is 10%",
        "our markup on the machine shop is 10",
        "set the markup on the machine shop to 10%",
        "mark the machine shop up 10%",
        "mark up the machine shop by 10 percent",
        "the machine shop gets 10% markup",
        "machine shop markup is 10%",
        "machine shop at 10% markup",
        "cost plus 10% on the machine shop",
        "10% over my cost on the machine shop",
        "ten percent markup on the machine shop",
        "No, 10% markup on the machine shop.",
        "Actually, make the machine shop markup 10%",
        "Can you mark the machine shop up 10%?",
        "10% markup on the machining",
        # With its cost, as people write it.
        "machine shop 1400, mark it up 10%",
        "machine shop 1400 and mark it up 10%",
        "machine shop 1400 mark it up 10%",
        "machine shop charges me 1400, mark that up 10%",
        "The machine shop charges me 1400. Mark it up 10%.",
        "the machine shop costs me $1,400, 10% markup",
        "machine shop 1400 with a 10% markup",
        "Cam swap on a 2015 Mustang. Machine shop 1400, mark it up 10%, 18 hours out and in",
        "18 hours out and in, 14 to assemble, 10% markup on the machine shop",
        "belt costs me 20. Machine shop charges me 1400, mark it up 10%",
    ],
)
def test_a_markup_that_names_one_line_is_for_that_line(said: str) -> None:
    assert found(said) == {"L1": "10"}


@pytest.mark.parametrize("said", ["10%", "10", "10 percent", "yes, 10%", "say 10%", "10% markup"])
@pytest.mark.parametrize(
    "reply",
    [
        SHOP,
        "Added it. What markup should I use for the machine shop?",
        "What markup should I put on the machine shop on this quote?",
        "The machine shop still needs a markup.",
    ],
)
def test_an_answer_to_a_question_about_one_line_is_for_that_line(said: str, reply: str) -> None:
    assert found(said, reply) == {"L1": "10"}


@pytest.mark.parametrize(
    "said",
    ["our markup is 10%", "use my usual markup of 10%", "cost plus 10%", "mark it up 10%"],
)
def test_so_is_a_longer_answer(said: str) -> None:
    assert found(said, SHOP) == {"L1": "10"}


def test_each_line_can_get_its_own() -> None:
    said = "10% markup on the machine shop, 15% markup on the belt"
    assert found(said) == {"L1": "10", "L2": "15"}
    assert found("machine shop 10% markup and the alternator 30% markup") == {
        "L1": "10",
        "L3": "30",
    }


def test_a_price_that_a_line_has_taken_says_which_line_it_is() -> None:
    """ "What does the machine shop cost you?" "1400, mark it up 10%" """
    assert found("1400, mark it up 10%", taken={0: "L1"}) == {"L1": "10"}
    assert found("1400, mark it up 10%") == {}
    assert found("heads are 1400, mark it up 10%", taken={0: "L1"}) == {}, "heads are no line here"


@pytest.mark.parametrize(
    "said",
    [
        # Two lines are possible, or none.
        "belt 20, machine shop 1400, mark it up 10%",
        "the machine shop and the welding 1400, mark it up 10%",
        "machine shop and grinding 1400, mark it up 10%",
        "10% markup on the machine shop and the welding",
        "mark them both up 10%",
        "10% markup on that one",
        "mark it up 10%",
        "10% markup",
        "10% markup on the starter",
        "the machine shop, belt and alternator get 10% markup",
        # For the whole quote.
        "10% markup on all parts",
        "10% markup on everything",
        "machine shop 1400, 10% markup on parts",
        "machine shop 1400, mark everything up 10%",
        "10% markup for this quote",
        # Not one clear markup.
        "10% markup on the machine shop, no, 12",
        "10% markup on the machine shop. Wait, make that 12",
        "10% markup on the machine shop, 12% markup on the machine shop",
        "10 or 12% markup on the machine shop",
        "10-12% markup on the machine shop",
        "about 10% markup on the machine shop",
        "10% markup on the machine shop if he pays cash",
        "10% markup on the machine shop unless he complains",
        "don't put 10% markup on the machine shop",
        "not 10% markup on the machine shop",
        "10% markup on the machine shop?",
        "is 10% markup on the machine shop too much",
        "10% more markup on the machine shop",
        "add 10% markup on the machine shop",
        "another 10% markup on the machine shop",
        # Something else than a markup.
        "10% off the machine shop",
        "10% discount on the machine shop",
        "10% tax on the machine shop",
        "machine shop 1400 plus 10%",
        "machine shop markup is $10",
        "machine shop markup is 1.4",
        "machine shop markup is 5000%",
        "10 over cost on the machine shop",
        # Labor and what the customer brings have no markup.
        "10% markup on the assembly",
        "10% markup on the labor",
    ],
)
def test_anything_else_is_asked_about(said: str) -> None:
    assert found(said) == {}


@pytest.mark.parametrize(
    "reply",
    [
        "What markup should I use for this quote?",
        "What markup on the machine shop? And what markup on the belt?",
        "What markup on the machine shop and the belt?",
        "What markup and what labor rate for the machine shop?",
        "Is the machine shop marked up by 10%?",
        "What does the machine shop cost you?",
        "Next is the machine shop. What is your usual markup?",
        "What markup on the machine shop, or is that your price?",
        "The belt still needs a markup. What markup on the machine shop?",
        "What markup on the starter?",
        "",
    ],
)
@pytest.mark.parametrize("said", ["10%", "10", "our markup is 10%"])
def test_an_answer_to_another_question_is_for_no_line(said: str, reply: str) -> None:
    assert found(said, reply) == {}


def test_a_bare_answer_that_may_be_a_price_is_no_markup() -> None:
    reply = f"The belt still needs your price. {SHOP}"
    assert found("10", reply) == {}
    assert found("10%", reply) == {"L1": "10"}


@pytest.mark.parametrize("said", ["130%", "5", "150", "$10", "10 bucks", "10 hours"])
def test_an_unlikely_answer_is_asked_about(said: str) -> None:
    assert found(said, SHOP) == {}


@pytest.mark.parametrize(
    "said",
    [
        "usual markup on the machine shop",
        "use our normal markup on the machine shop",
        "the machine shop gets the usual markup",
        "put the machine shop back to the usual markup",
        "back to the regular markup on the machine shop",
        "the same markup as the rest on the machine shop",
        "mark the machine shop up as usual",
    ],
)
def test_the_owner_can_take_it_back(said: str) -> None:
    assert found(said) == {"L1": "usual"}


def test_the_usual_markup_can_be_an_answer_too() -> None:
    assert found("the usual", SHOP) == {"L1": "usual"}
    assert found("usual markup", SHOP) == {"L1": "usual"}
    assert found("the usual") == {}
    assert found("not the usual markup on the machine shop") == {}
    assert found("the usual 25% markup on the machine shop") == {"L1": "25"}


def read(words: str, said: str, line: int = 0, reply: str = "") -> LineMarkup:
    return read_line_markup(words, said, reply, LINES[line], LINES, {})


def test_the_ai_has_to_pick_the_line_that_the_owner_named() -> None:
    said = "machine shop 1400, mark it up 10%"
    own = read("mark it up 10%", said)
    assert (own.percent, own.places) == (Decimal(10), frozenset({1}))
    assert own.words == "machine shop 1400, mark it up 10%"
    for words, line in (("mark it up 10%", 1), ("machine shop 1400", 0), ("mark it up 12%", 0)):
        with pytest.raises(RefusedError):
            read(words, said, line)


def test_a_refusal_says_what_to_ask() -> None:
    with pytest.raises(RefusedError, match="What markup on Machine shop"):
        read("10% markup", "10% markup")


# --- The other half of the rule for the whole quote -------------------------------------------


@pytest.mark.parametrize("reply", [*ABOUT_ONE_LINE, SHOP, "", "What markup for this quote?"])
def test_no_number_is_for_a_line_and_for_the_quote(reply: str) -> None:
    whole = ["10% markup on all parts", "10% markup for everything", "10% over cost on all parts"]
    named = ["10% markup on the machine shop", "mark it up 10%", "machine shop markup is 10%"]
    for said in [*(said for which, said in FOR_ONE if which == "markup"), *whole, *named]:
        try:
            read_rate(said, [said], "markup", [reply], is_set=False, known=KNOWN)
        except RefusedError:
            continue
        assert found(said, reply) == {}, said


def test_what_is_refused_for_the_quote_is_read_for_the_line() -> None:
    """The question names one line, and these wordings are no markup of the quote then."""
    taken = [
        said
        for which, said in FOR_ONE
        if which == "markup" and "alternator" not in said and found(said, SHOP) == {"L1": "10"}
    ]
    assert len(taken) > 30


def test_a_long_message_is_read_quickly() -> None:
    said = ", ".join(["machine shop 1400, mark it up 10%"] * 300)
    lines = [LINES[0].model_copy(update={"line_id": f"x{at}"}) for at in range(500)]
    assert line_markups(said, "", lines, {}) == []
