"""How people really write about an "if needed" line, and what must still be asked (ADR-0050)."""

import re

import pytest

from estimator.tools.if_needed_words import Shown, not_included, not_marked, to_ask

ALTERNATOR, LABOR, BELT = "Alternator", "Replace alternator", "Drive belt"
TENSIONER, FLYWHEEL, ROTORS = "Tensioner", "Resurface flywheel", "Front brake rotors"
PUMP, PADS = "Water pump", "Front brake pads"
LINES = (ALTERNATOR, LABOR, BELT, TENSIONER, FLYWHEEL, ROTORS, PUMP, PADS)
SHOWN = Shown(dict(enumerate(LINES, 1)), car=frozenset({"2010", "subaru", "outback"}))


def moved(message: str, *, marks: bool, reply: str = "") -> set[str]:
    """The lines that the message moves, whichever words of it the AI quotes."""
    check = not_marked if marks else not_included
    return {
        line
        for line in LINES
        if check(message, message, line, [x for x in LINES if x != line], reply, SHOWN) is None
    }


FRIENDLY = [
    (
        "Hey, need a quote on a 2010 Outback. Alternator is 450, 2 hours. If the belt looks worn "
        "we'll do that too, it's 46",
        BELT,
    ),
    (
        "Alternator on a 2010 Outback, 450 for it, 2 hours. Drive belt if needed, 46",
        BELT,
    ),
    (
        "2010 Outback needs an alternator, 450, 2 hours labor. Belt 46 only if it's cracked. "
        "Thanks!",
        BELT,
    ),
    (
        "Can you quote an alternator for a 2010 Outback? 450 for the alternator, 2 hours. Belt is "
        "optional, 46",
        BELT,
    ),
    (
        "Hi there, 2010 Outback, alternator 450, 2 hours. Put the belt on as an option please, 46",
        BELT,
    ),
    (
        "Alternator on a 2010 Outback, 450, 2 hours. Might need a tensioner, 60, only if it's "
        "noisy",
        TENSIONER,
    ),
    ("2010 Outback alternator, 450, 2 hours. And if needed a new belt, 46. Thanks a lot", BELT),
    (
        "Alternator 450 and 2 hours on a 2010 Outback. If the tensioner is bad replace it, 60",
        TENSIONER,
    ),
    ("Alternator 450 and 2 hours on a 2010 Outback. Only do the belt if it's worn, 46 bucks", BELT),
    ("Alternator 450, 2 hours, 2010 Outback, belt if needed 46", BELT),
    ("the drive belt only if it's worn please", BELT),
    ("make the belt optional please, he's on a budget", BELT),
    ("Looks good! Can you make the belt only if needed though?", BELT),
    ("hey can we put the belt as if needed", BELT),
    ("Actually let's only do the belt if it's cracked", BELT),
    ("He called, he only wants the belt if it really needs it", BELT),
    ("Ok great. Belt only if needed, everything else is good", BELT),
    ("belt just if needed, thanks", BELT),
    # My own.
    ("Good morning! Belt only if needed please. Call me tomorrow", BELT),
    ("Perfect, thank you! Just make the tensioner optional", TENSIONER),
    ("water pump only if it's leaking, he's not sure yet", PUMP),
    ("Nice work. Could we make the rotors if needed?", ROTORS),
    ("only do the rotors if they look rough", ROTORS),
    ("Hi, can you leave the belt as optional? Thanks so much", BELT),
    ("the customer is on a tight budget, so belt only if needed", BELT),
    ("tensioner if it's seized, otherwise no", TENSIONER),
    ("Hello! Tensioner only if it sounds bad. No rush", TENSIONER),
    ("belt only if it's shot, because he's on a budget", BELT),
    ("Everything looks great, just put the belt as optional", BELT),
    ("Could you mark the water pump as if needed? Let me know", PUMP),
    ("Rotors if they're warped, money is tight", ROTORS),
    ("can we leave the belt as if needed for now", BELT),
    ("Awesome. The flywheel only if needed though", FLYWHEEL),
    ("Belt's optional, he wants to think about it", BELT),
    ("Morning, the pump only if it's leaky please and thank you", PUMP),
    ("Hey man, belt only if it's cracked, thanks", BELT),
    ("Quote looks good, make the tensioner optional though", TENSIONER),
    ("Could you put the flywheel as optional for him?", FLYWHEEL),
    ("Sounds good. Belt if needed", BELT),
    ("I think the belt should be optional", BELT),
    ("Rotors only if they look really rough, have a good one", ROTORS),
    ("a drive belt for 46, but only if he needs it", BELT),
    ("pls make the rotors optional, thx", ROTORS),
    ("That's perfect, but the tensioner only if it's noisy", TENSIONER),
    ("She wants to save some money, so make the belt only if needed. Talk to you later", BELT),
]


@pytest.mark.parametrize(("message", "line"), FRIENDLY)
def test_a_friendly_message_needs_no_question(message: str, line: str) -> None:
    assert moved(message, marks=True) == {line}


@pytest.mark.parametrize(
    "message",
    [
        "Would you replace the water pump if it's leaking?",
        "Will you replace the water pump if it's leaking?",
        "Would you do the water pump only if needed?",
        "This is from the old quote. Pads 80. Rotors only if needed",
        "For the other car I want this. Pads 35. Rotors only if needed",
        "He never asked for this. Pads are fine. Rotors only if needed",
        "Forget what I say next. Ok. Rotors only if needed",
        "Rotors only if needed. Leave the rotors in the quote",
        "Rotors only if needed. Take the rotors out of the quote",
        "Rotors only if needed. Not the rotors",
        "Looks good!",
        "he's on a budget, belt 46",
        "might need a tensioner, 60",
        "he's not sure yet about the belt",
        "should we make the belt optional?",
        "can we do the belt if it's cracked or not?",
        "is the belt optional?",
        "he's on a budget. Which ones are optional?",
        "He called about the belt if needed on his other car",
        "call me tomorrow about the belt if needed",
        "the belt looks rough",
        "leave the rotors if they're worn",
        "keep the rotors if they're rough",
        "can we leave the rotors if they're worn?",
        "can I leave the belt as if needed?",
        "the belt, if needed, call me tomorrow",
        "the belt 46, if needed let me know",
    ],
)
def test_what_is_not_plain_marks_nothing(message: str) -> None:
    assert moved(message, marks=True) == set()


@pytest.mark.parametrize(
    "message",
    [
        "Will you need the flywheel?",
        "Would you do the flywheel?",
        "would you include the rotors",
        "Will you do the flywheel",
        "Include the rotors. Take the rotors out of the total",
        "Include the rotors. Leave the rotors out of the quote",
        "Take the rotors out of the total. Include the rotors",
        "take the rotors out of the total, do it",
        "include the flywheel, he's not sure yet",
        "might need the rotors",
        "Looks good! The rotors look rough",
        "can we do the flywheel?",
        "he's on a budget, do it",
    ],
)
def test_what_is_not_plain_puts_nothing_in(message: str) -> None:
    assert moved(message, marks=False) == set()


@pytest.mark.parametrize(
    ("message", "line"),
    [
        ("include the pads, might need the rotors", PADS),
        ("Can you include the flywheel?", FLYWHEEL),
        ("could you do the rotors?", ROTORS),
        ("Hey, looks good! Include the belt please. Thanks a lot", BELT),
        ("can we put the belt back in?", BELT),
        ("Good morning, the belt is cracked, do it", BELT),
    ],
)
def test_a_friendly_request_puts_a_line_in(message: str, line: str) -> None:
    assert moved(message, marks=False) == {line}


DO_IT = ["yes, do it then", "do it", "ok do it please", "yeah add it"]


@pytest.mark.parametrize("message", DO_IT)
def test_do_it_means_what_the_chat_asked(message: str) -> None:
    out = "Should I leave the flywheel out of the total?"
    assert moved(message, marks=False, reply=out) == set()
    assert moved(message, marks=True, reply=out) == set()
    into = "Should I include the flywheel in the total?"
    assert moved(message, marks=False, reply=into) == {FLYWHEEL}
    assert moved("only if needed", marks=True, reply=into) == {FLYWHEEL}
    assert moved("only if needed", marks=True, reply=out) == set()
    asks = "Is the flywheel only if needed?"
    assert moved(message, marks=False, reply=asks) == set()


@pytest.mark.parametrize("marks", [True, False])
@pytest.mark.parametrize(
    "line",
    [
        *LINES,
        "Oil 5W-30, 6 qt",
        "Hose, upper radiator",
        "Clutch kit with release bearing",
        "Resurface flywheel (outside shop)",
        "What? A part.",
        "Remove & replace A/C belt",
        "The",
        'Bolt "M8"',
        "\u0416",
    ],
)
def test_a_plain_yes_to_the_question_settles_it(line: str, marks: bool) -> None:
    lines = [*LINES, line] if line not in LINES else [*LINES]
    others = [one for one in lines if one != line]
    shown = Shown(dict(enumerate(lines, 1)), lines.index(line) + 1)
    check = not_marked if marks else not_included
    asked = check("hm", "hm", line, others, "", shown)
    assert asked is not None
    question = to_ask("marks" if marks else "includes", line, others, shown)
    assert question in asked
    assert set(re.findall(r"\w+", line)) <= set(re.findall(r"\w+", question))
    for answer in ("yes", "Yes please", "yeah"):
        assert check(answer, answer, line, others, question, shown) is None
        for other in others:
            rest = [one for one in lines if one != other]
            mine = shown._replace(number=lines.index(other) + 1)
            assert check(answer, answer, other, rest, question, mine) is not None


def test_two_lines_with_one_name_are_asked_about_by_their_number() -> None:
    shown = Shown({1: PUMP, 2: BELT, 3: BELT}, 3)
    question = to_ask("marks", BELT, [PUMP, BELT], shown)
    assert "line 3" in question
    assert not_marked("yes", "yes", BELT, [PUMP, BELT], question, shown) is None
    twin = shown._replace(number=2)
    assert not_marked("yes", "yes", BELT, [PUMP, BELT], question, twin) is not None
