"""Which words can be a yes to the quote (ADR-0044). Invented messages only.

Closed by default: a word, a number or a question that this code doesn't know is no yes. Then
the quote is shown again, which costs one more message. A wrong yes could cost real money.
"""

import time
from decimal import Decimal

import pytest

from estimator.tools.agreed import doubt

TOTAL = {Decimal("2162.40")}
CUSTOMER = "Demo Customer"  # the name on the quote

YES = [
    *("Yes", "yep", "Yeah", "ok", "Okay.", "Sure", "Perfect!", "yes please", "Go for it", "do it"),
    *("Looks good", "looks great, thanks", "Sounds good", "That works.", "yea thats good"),
    *(
        "they look good",
        "those are fine",
        "sure go with that",
        "yeah use that",
        "I'm happy with that",
        "that\u2019s fine",
        "All good",
    ),
    *("2,162.40 works", "The total is fine", "ok, that's right"),
    *("No changes, looks good", "No problem, go ahead", "No, looks good", "nope, all good"),
    *("I accept this quote", "accepted", "Approved, thank you", "send it", "yes, make the PDF"),
    *("Looks good. Can you make the PDF?", "Looks good, can you make the pdf?"),
    *("Yes\nIt is for Demo Customer", "It's for Demo Customer. Looks good"),
    *("I accept", "We accept.", "accept it", "Yes, accept the quote", "yes sir", "Yes, sir!"),
    *("good to go", "Looks good to go", "ok we're good to go", "It's all good to go"),
    *(
        "That will work",
        "that'll work for me",
        "it\u2019ll work",
        "fine by me",
        "That's fine by me",
    ),
    *("Sweet, let's do it", "alright let\u2019s do it", "cool, go ahead", "nice, looks good"),
    *("\U0001f44d", "\U0001f44d\U0001f3fd", "\U0001f44d\ufe0f", "Looks good \U0001f44d"),
]
NOT_YET = [
    # A no.
    *("Not yet", "Don\u2019t go with that", "Hold on, yes the kit", "no", "No good", "no go"),
    *("That is too high", "Nothing looks good", "looks wrong", "never mind"),
    # A question, with or without its mark.
    *("Looks good?", "Looks good, right?", "ok is that right", "does it look good", "Yes. Yes?"),
    *("is it good", "are the hours right", "Can you make the PDF?"),
    # A yes that takes a part back, before it, after it or in another sentence.
    *("Other than the hours, looks good", "If he agrees, go with that", "Looks good if he agrees"),
    *("Looks good. The hours are too high though", "Yes. Hold on, the hours are wrong"),
    *("Yes, but not the hours", "Looks good but the hours are high", "Yes... except the bearing"),
    *(
        "Only the hours look good",
        "The hours are fine but the kit price is wrong",
        "Yes for the kit",
    ),
    *("Looks good, make it 9 hours", "go with 10", "ok 10 it is", "Looks good at 5%", "yes, $450"),
    # A yes that names only a part.
    *("The hours are fine", "ok 11 it is", "yup 11 hours is fine", "Parts are good", "Price is ok"),
    # These mean yes. One more message is the price for the ones above.
    *("It\u2019s high but go with that", "Looks good, no flywheel needed", "Sure, why not"),
    *("What a day. Yes, go with that!", "Looks good, they pay by card"),
    # A correction in a question, and an order to go on working.
    *("Looks good, can you make it 9 hours?", "Ok, could you make it 2 bearings?"),
    *(
        "Looks good, can you make it 5% less?",
        "Please correct the total",
        "Please confirm the total",
    ),
    *("Let's confirm it with the customer", "Ok, let's look at the total", "ok now do the total"),
    # Questions made only of ordinary words.
    *("are you sure about that", "you sure", "do you agree", "is everything right"),
    *("is his name right", "ok is everything good", "looks good right", "everything right"),
    *("That look right", "this look ok", "everything look good", "it sound right"),
    # A sign that says something.
    *("\U0001f44e ok", "? yes", "~yes"),
    # Nothing in it says yes.
    *("make me a quote for this", "do the total", "send me the total", "use", "go", "I like the"),
    *("sweet", "Cool", "alright", "nice", "sir", "sir, the total", "accept", "accept the hours"),
    *("I accept the kit", "accept it if he agrees", "I accept 10 hours", "do you accept it"),
    # The new ways to say yes, as a question, a condition or a change.
    *("good to go?", "are we good to go", "everything good to go", "not good to go", "to go"),
    *("good to go with 10", "good to go once the bearing is in", "will that work", "that work"),
    *("that will work if he pays", "That won't work", "that will not work", "it will work better"),
    *("that will work for the kit", "is that fine by me", "fine by him", "not fine by me"),
    *("sweet, what about the kit", "sweet but make it 9 hours", "let's do it Friday"),
    *("\U0001f44d?", "\U0001f44d but not the hours", "\U0001f44d 10 hours", "\U0001f44d\U0001f44e"),
    *("", "?!", "the total", "That is the total", "11 hours", "Demo Customer", "thanks", "please"),
]


@pytest.mark.parametrize("message", YES)
def test_ordinary_ways_to_say_yes(message: str) -> None:
    assert doubt(message, message, customer=CUSTOMER, numbers=TOTAL) is None


@pytest.mark.parametrize("message", NOT_YET)
def test_anything_else_in_the_message_is_no_yes_to_the_whole_quote(message: str) -> None:
    """Whichever words of it the AI quotes."""
    words = message.split()
    quotes = {" ".join(words[a:b]) for a in range(len(words)) for b in range(a, len(words) + 1)}
    for quoted in quotes | {message}:
        assert doubt(quoted, message, customer=CUSTOMER, numbers=TOTAL), quoted


def test_the_words_must_be_in_the_latest_message() -> None:
    for quoted, message in (("Looks good", "Yes"), ("yes", "Yesterday was good"), ("", "Yes")):
        assert doubt(quoted, message, customer=CUSTOMER, numbers=TOTAL)


KIT = {"clutch", "kit", "price"}
LABOR = {"replace", "clutch", "hours", "hrs"}
HOURS = {Decimal(11)}


@pytest.mark.parametrize(
    ("message", "quoted", "names", "numbers"),
    [
        ("The kit is fine but not the hours", "The kit is fine", KIT, set()),
        ("The hours are fine but the kit price is wrong", "hours are fine", LABOR, HOURS),
        ("11 hours is good. What does the kit cost?", "11 hours is good", LABOR, HOURS),
        ("Kit is good, flywheel no", "Kit is good", KIT, set()),
        ("Hours are fine, clutch kit too", "Hours are fine", LABOR, HOURS),
        ("Hours are fine, clutch kit too", "clutch kit too", KIT, set()),
        # The ways to answer "Use 11 hours for replacing the clutch?"
        ("ok 11 it is", "ok 11 it is", LABOR, HOURS),
        ("11 works", "11 works", LABOR, HOURS),
        ("yeah use 11", "yeah use 11", LABOR, HOURS),
        ("yup 11 hours is fine", "yup 11 hours is fine", LABOR, HOURS),
        ("ya do 11 hrs", "ya do 11 hrs", LABOR, HOURS),
        ("use 11 hours", "use 11 hours", LABOR, HOURS),
        ("yeah 11 sounds about right", "yeah 11 sounds about right", LABOR, HOURS),
    ],
)
def test_a_yes_to_one_line_stands_in_its_own_clause(
    message: str, quoted: str, names: set[str], numbers: set[Decimal]
) -> None:
    assert doubt(quoted, message, names=names, numbers=numbers, whole=False) is None
    assert doubt(quoted, message, customer=CUSTOMER, numbers=TOTAL), "and never to the whole quote"


@pytest.mark.parametrize(
    ("message", "quoted", "names"),
    [
        ("The kit is fine but not the hours", "not the hours", LABOR),
        ("The kit is fine", "The kit is fine", LABOR),  # another line
        ("The kit is fine?", "The kit is fine", KIT),
        ("The kit is not fine", "fine", KIT),  # the words around it count
        ("The kit is fine if he pays", "The kit is fine", KIT),
        ("10 hours is good", "10 hours is good", LABOR),
        ("The clutch kit", "The clutch kit", KIT),
        ("The kit is too high", "The kit is too high", KIT),
        ("The price is too high", "The price is too high", {"high", "pressure", "hose", "price"}),
    ],
)
def test_other_words_are_no_yes_to_a_line(message: str, quoted: str, names: set[str]) -> None:
    assert doubt(quoted, message, names=names, numbers=HOURS, whole=False)


@pytest.mark.parametrize(
    "message",
    [
        "yes but make it 9 hours",
        "Yes. The hours are too high though",
        "ok, what does the kit cost?",
        "sure, and add a flywheel",
        "Go with that; the kit price is wrong",
    ],
)
def test_a_yes_that_names_no_line_counts_only_if_nothing_else_is_said(message: str) -> None:
    """The AI chose the lines, and the rest of the message may be about them."""
    quoted = message.split(" but ")[0].split(",")[0].split(".")[0].split(";")[0]
    for names, numbers in ((LABOR, HOURS), (KIT, set()), (KIT | LABOR, HOURS)):
        assert doubt(quoted, message, names=names, numbers=numbers, whole=False), names


@pytest.mark.parametrize(
    ("message", "quoted"),
    [
        ("yes", "yes"),
        ("Yes, go with that", "Yes"),
        ("Yes, the hours are fine", "Yes"),  # the rest of it names the line
        ("Yes. It's for Demo Customer", "Yes"),
        ("\U0001f44d", "\U0001f44d"),
    ],
)
def test_a_plain_yes_can_be_for_the_lines_that_were_asked_about(message: str, quoted: str) -> None:
    given = {"customer": CUSTOMER, "names": LABOR, "numbers": HOURS}
    assert doubt(quoted, message, **given, whole=False) is None  # type: ignore[arg-type]


@pytest.mark.parametrize("customer", ["OK Example", "Great Example Towing", "Good"])
def test_the_customers_name_is_never_the_yes(customer: str) -> None:
    message = f"It's for {customer}"
    assert doubt(message, message, customer=customer, numbers=TOTAL)
    assert doubt("Yes", f"Yes. {message}", customer=customer, numbers=TOTAL) is None


def test_the_name_on_the_quote_allows_no_other_words() -> None:
    """The AI writes that name."""
    for message in ("Not just yes", "Looks good if he agrees"):
        assert doubt(message, message, customer="Not Just If He Agrees", numbers=TOTAL)


@pytest.mark.parametrize("part", ["looks good and ", "clutch kit ", "yes ", "the ", "go with "])
def test_a_long_message_is_no_plain_yes_and_is_read_quickly(part: str) -> None:
    for size in (290, 40_000):
        message = (part * size)[:size] + " no"
        for whole in (True, False):
            started = time.perf_counter()
            assert doubt("no", message, names=KIT, numbers=TOTAL, whole=whole)
            assert time.perf_counter() - started < 1
