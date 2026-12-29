"""When the owner's words make a line "if needed", and when they put it in the total (ADR-0050).

Closed by default. A line that is wrongly marked drops out of the total, and the quote is too low.
Invented messages only.
"""

import pytest

from estimator.tools.if_needed_words import not_included, not_marked

KIT, WORK, FLYWHEEL, SEAL, TENSIONER, BOLTS = LINES = [
    "Clutch kit",
    "Replace clutch",
    "Resurface flywheel",
    "Rear main seal",
    "Drive belt tensioner",
    "Flywheel bolts",
]


def marked(message: str, words: str = "", reply: str = "") -> set[str]:
    """Every line that these words could mark, if the AI tried them all."""
    return {
        line
        for line in LINES
        if not_marked(words or message, message, line, [o for o in LINES if o != line], reply)
        is None
    }


def included(message: str, words: str = "", reply: str = "") -> set[str]:
    return {
        line
        for line in LINES
        if not_included(words or message, message, line, [o for o in LINES if o != line], reply)
        is None
    }


@pytest.mark.parametrize(
    ("message", "lines"),
    [
        ("if needed, resurface the flywheel, 85", {FLYWHEEL}),
        ("If needed resurface the flywheel, 85", {FLYWHEEL}),
        ("Clutch kit is 450. Resurface the flywheel if needed, 85.", {FLYWHEEL}),
        ("clutch kit 450, flywheel, if needed, 85", {FLYWHEEL}),
        ("clutch kit 450, and if needed, resurface the flywheel, 85", {FLYWHEEL}),
        ("Replace the clutch and resurface the flywheel if needed", {FLYWHEEL}),
        ("resurface the flywheel, 85, if needed", {FLYWHEEL}),
        ("the tensioner only if it's worn", {TENSIONER}),
        ("the tensioner only if it\u2019s worn", {TENSIONER}),
        ("belt tensioner only when it is really bad", {TENSIONER}),
        ("if the tensioner is worn, replace it, 45", {TENSIONER}),
        ("don't do the tensioner unless it's worn", {TENSIONER}),
        ("the tensioner if it isn't good", {TENSIONER}),
        ("make the rear main seal optional", {SEAL}),
        ("rear main seal as an option, 60", {SEAL}),
        ("flywheel and rear main seal, both only if needed", {FLYWHEEL, SEAL}),
        ("Resurface the flywheel, but only if needed", {FLYWHEEL}),
        ("can you add the rear main seal if needed?", {SEAL}),
        ("the clutch only if it's worn", {KIT, WORK}),  # the part and the work to fit it
        ("Do the clutch\nFlywheel if needed 85\nSeal 60", {FLYWHEEL}),
    ],
)
def test_the_line_that_the_words_name_is_marked(message: str, lines: set[str]) -> None:
    assert marked(message) == lines


@pytest.mark.parametrize(
    "message",
    [
        "Replace the clutch and resurface the flywheel",  # nothing about a condition
        "flywheel and rear main seal if needed kit 450, if needed, clutch",  # what for?
        "clutch kit 450, if needed, flywheel 85",
        "the flywheel isn't optional",
        "don't make the tensioner optional",
        "do the tensioner whether it's needed or not",
        "do the tensioner even if it's not worn",
        "should we do the tensioner if it's worn?",
        "would the tensioner be ok if it's worn?",
        "replace the tensioner if the flywheel is worn",  # one thing depends on another
        "if the tensioner is worn, replace the seal too",
        "clutch kit with new bearings if needed",  # an item that has no line
        "if needed, call me at home",
        "tensioner 45 if we use the cheap one",
        "the tensioner if the customer wants it",
        "put the tensioner in just in case",
        "maybe the tensioner",
        "it may need a tensioner",
        "the timing belt tensioner if needed",  # another one
        "the pressure plate if needed",
        "only if needed",
        "replace the tensioner unless it's worn",  # makes no sense, so ask
        "replace the tensioner unless it's still good",
        "if needed",
    ],
)
def test_any_other_words_mark_nothing(message: str) -> None:
    assert marked(message) == set()


def test_a_condition_after_a_list_is_for_the_last_one_only() -> None:
    """ "The flywheel and the seal if needed" may mean both. The app asks about the first."""
    assert marked("the flywheel and the rear main seal if needed") == {SEAL}


def test_the_words_have_to_be_the_owners() -> None:
    assert marked("Replace the clutch", words="flywheel if needed") == set()
    assert marked("Flywheel if needed", words="") == {FLYWHEEL}
    # The AI quotes the condition alone. The sentence around it says what it is for.
    assert marked("Clutch kit 450. Flywheel if needed.", words="if needed") == {FLYWHEEL}
    assert marked("Clutch kit 450. Flywheel if needed.", words="Clutch kit 450") == set()


@pytest.mark.parametrize(
    "message",
    [
        "Flywheel if needed. Actually, just include the flywheel",
        "Flywheel if needed. Actually, do it",
        "Flywheel if needed, no wait, it's needed",
        "Flywheel if needed. Never mind, it's fine",
    ],
)
def test_later_words_in_the_message_take_it_back(message: str) -> None:
    assert marked(message) == set()


def test_a_new_part_is_not_the_work_on_the_old_one() -> None:
    def fits(message: str, line: str, other: str) -> bool:
        return not_marked(message, message, line, [other]) is None

    part = "Flywheel"
    assert fits("new flywheel 400 if needed", part, FLYWHEEL)
    assert not fits("new flywheel 400 if needed", FLYWHEEL, part)
    assert fits("resurface the flywheel if needed", FLYWHEEL, part)
    assert not fits("resurface the flywheel if needed", part, FLYWHEEL)


@pytest.mark.parametrize(
    ("reply", "message", "lines"),
    [
        ("Is the flywheel only if needed?", "yes", {FLYWHEEL}),
        ("Should the flywheel be in the total, or only if needed?", "only if needed", {FLYWHEEL}),
        ("Should the flywheel be in the total, or only if needed?", "yes", set()),
        ("Are the flywheel and the rear main seal both only if needed?", "yes", {FLYWHEEL, SEAL}),
        ("Is the flywheel only if needed? What tax rate should I use?", "yes", set()),
        ("Is the flywheel only if needed?", "no", set()),
        ("Does that look right?", "yes", set()),
        ("Does that look right?", "only if needed", set()),
    ],
)
def test_an_answer_counts_for_the_line_that_was_asked_about(
    reply: str, message: str, lines: set[str]
) -> None:
    assert marked(message, reply=reply) == lines


@pytest.mark.parametrize(
    ("message", "lines"),
    [
        ("include the flywheel", {FLYWHEEL}),
        ("Include the flywheel.", {FLYWHEEL}),
        ("ok add the flywheel to the total", {FLYWHEEL}),
        ("include the flywheel and the tensioner", {FLYWHEEL, TENSIONER}),
        ("include the flywheel but not the tensioner", {FLYWHEEL}),
        ("the flywheel is worn, so do it", {FLYWHEEL}),
        ("the tensioner needs to be done", {TENSIONER}),
        ("we need the tensioner", {TENSIONER}),
        ("can you include the flywheel?", {FLYWHEEL}),
    ],
)
def test_the_owner_puts_a_line_in_the_total(message: str, lines: set[str]) -> None:
    assert included(message) == lines


@pytest.mark.parametrize(
    "message",
    [
        "should we include the flywheel?",
        "what is it if we include the flywheel?",
        "don't include the flywheel",
        "leave the flywheel out",
        "the flywheel is 85",
        "include the flywheel if needed",
        "looks good",
        "include it",
        "include the flywheel bearing",
        "no flywheel",
        "the flywheel needs a price",
    ],
)
def test_any_other_words_put_nothing_in_the_total(message: str) -> None:
    assert included(message) == set()


@pytest.mark.parametrize(
    ("reply", "message", "lines"),
    [
        ("Should I include the flywheel?", "yes", {FLYWHEEL}),
        ("Should I include the flywheel?", "yes, include it", {FLYWHEEL}),
        ("Should I include the flywheel?", "no", set()),
        ("Should I leave the flywheel out?", "yes", set()),
        ("Do you accept the quote?", "yes", set()),
        ("Should I include the flywheel? Is the quote right?", "yes", set()),
    ],
)
def test_a_yes_to_a_question_about_a_line_puts_it_in(
    reply: str, message: str, lines: set[str]
) -> None:
    assert included(message, reply=reply) == lines


def test_a_long_message_is_read_quickly() -> None:
    assert marked("the flywheel, and if it's " * 4000) == set()
    assert marked("if " * 20000 + "needed") == set()
