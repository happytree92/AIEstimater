"""Which words can be a yes to the quote (ADR-0044). Invented messages only."""

import pytest

from estimator.tools.agreed import doubt

YES = [
    ("Yes", "Yes"),
    ("yep", "yep"),
    ("Go for it", "Go for it"),
    ("do it", "do it"),
    ("ok 11 it is", "ok 11 it is"),
    ("Looks good at 2.5 hours", "Looks good"),
    ("No changes, looks good", "No changes, looks good"),
    ("No, looks good", "looks good"),
    ("It\u2019s high but go with that", "go with that"),
    ("Looks good. Can you make the PDF?", "Looks good"),
    ("Looks good, can you make the PDF?", "Looks good"),
    ("Yes\nIt is for Demo Customer", "Yes"),
]
NOT_YES = [
    ("Not yet", "Not yet"),
    ("Don\u2019t go with that", "go with that"),
    ("Hold on, yes the kit", "Hold on"),
    ("Yesterday was better", "yes"),
    ("Yes", "Looks good"),
    ("Yes", ""),
    ("Yes", "?!"),
    # A question, with or without its mark.
    ("Looks good?", "Looks good"),
    ("Looks good, right?", "Looks good"),
    ("ok is that right", "that right"),
    ("does it look good", "look good"),
    ("Yes. Yes?", "Yes"),
]
A_PART = [
    ("Yes, but not the hours", "Yes"),
    ("Looks good but the hours are high", "Looks good"),
    ("Looks good. But change the hours", "Looks good"),
    ("Yes... except the bearing", "Yes"),
    ("Yes, the hours are not right", "Yes"),
    ("Only the hours look good", "look good"),
    ("Looks good if he agrees", "Looks good"),
]


@pytest.mark.parametrize(("message", "words"), YES)
def test_ordinary_ways_to_say_yes(message: str, words: str) -> None:
    assert doubt(words, message, whole=True) is None


@pytest.mark.parametrize(("message", "words"), NOT_YES)
def test_a_no_a_question_or_other_words_are_no_yes(message: str, words: str) -> None:
    for whole in (True, False):
        assert doubt(words, message, whole=whole)


@pytest.mark.parametrize(("message", "words"), A_PART)
def test_a_yes_to_a_part_is_not_one_to_the_whole_quote(message: str, words: str) -> None:
    assert doubt(words, message, whole=True)


def test_a_yes_to_one_line_may_come_with_a_no_to_another() -> None:
    message = "The kit is fine but not the hours"
    assert doubt("The kit is fine", message, whole=False) is None
    assert doubt("not the hours", message, whole=False)
