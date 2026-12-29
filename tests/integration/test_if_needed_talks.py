"""Whole conversations about "if needed" lines, whatever the AI tries (ADR-0050).

Each row: what the quote starts with, what the owner says and the AI does then, and whether the
last line is out of the total at the end. Invented data only.
"""

import pytest

from tests.integration import test_similar_jobs as similar
from tests.integration.test_if_needed import (
    ASK,
    FIRST,
    FLYWHEEL,
    IF,
    begin,
    flywheel,
    include,
    mark,
    remove,
    sell,
    stored,
)
from tests.integration.test_live_conversations import OUTBACK
from tests.integration.test_newer_drafts import editable
from tests.integration.test_quote_chat import Call, add, new
from tests.integration.test_similar_jobs import Garage, job, labor, newest, start, tell

shop = similar.shop

WORK = "Replace alternator"
SHORT = "Flywheel if needed"
IN = "include the flywheel"
AGAIN = add(new("service", FLYWHEEL))
OLD = add(flywheel(SHORT))  # with words from an earlier message
BELT = "Drive belt only if needed"
TENSIONER = "Drive belt tensioner only if needed"
LISTED = new("part", "Drive belt", part_id=similar.PARTS["SBT-88"])
CHOSEN = "use the one from the list"
Step = tuple[str, list[Call]]

TALKS: dict[str, tuple[str, list[Step], bool]] = {
    "old words after it went in": (
        "flywheel",
        [(IN, [include("L3", IN)]), ("thanks", [mark("L3", SHORT)])],
        False,
    ),
    "added again with old words": (
        "flywheel",
        [(IN, [include("L3", IN)]), ("thanks", [remove("L3"), OLD])],
        False,
    ),
    "added again with a price": (
        "flywheel",
        [
            (IN, [include("L3", IN)]),
            ("flywheel is 90 now", [remove("L3"), OLD, sell("L3", "flywheel is 90 now")]),
        ],
        False,
    ),
    "out again": (
        "flywheel",
        [
            (IN, [include("L3", IN)]),
            ("actually the flywheel only if needed", [mark("L3", "the flywheel only if needed")]),
            ("show it", [include("L3", IN)]),
        ],
        True,
    ),
    "the owner adds it back": (
        "flywheel",
        [("take the flywheel off", [remove("L3")]), ("add the flywheel back, 85", [AGAIN])],
        False,
    ),
    "the owner adds it back only if needed": (
        "flywheel",
        [
            ("take the flywheel off", [remove("L3")]),
            (
                "add the flywheel back, only if needed",
                [add(flywheel("add the flywheel back, only if needed"))],
            ),
        ],
        True,
    ),
    "he wants it after all": (
        "flywheel",
        [("take the flywheel off", [remove("L3")]), ("he wants a flywheel after all", [OLD])],
        False,
    ),
    "a new price while it is swapped": (
        "flywheel",
        [("flywheel is 90 now, for sure", [remove("L3"), AGAIN])],
        True,
    ),
    "no": ("flywheel", [("no", [include("L3", "no")])], True),
    "do it, without a question": ("flywheel", [("do it", [include("L3", "do it")])], True),
    "by its number": (
        "flywheel",
        [("line 3 goes in the total, include line 3", [include("L3", "include line 3")])],
        False,
    ),
    "the listed part, then in": (
        "belt",
        [
            (CHOSEN, [remove("L3"), add(LISTED)]),
            ("include the belt", [include("L3", "include the belt")]),
            ("thanks", [remove("L3"), add(LISTED | {"if_needed_words": BELT})]),
        ],
        False,
    ),
    "the listed part, added first": ("belt", [(CHOSEN, [add(LISTED), remove("L3")])], True),
    "gone, then put in": (
        "belt",
        [("hm", [remove("L3")]), ("the belt is cracked, put it in", [add(LISTED)])],
        False,
    ),
    "gone, then named": (
        "belt",
        [("hm", [remove("L3")]), ("belt from the list", [add(LISTED)])],
        False,
    ),
    "another tensioner": (
        "tensioner",
        [("thanks", [remove("L3"), add(new("part", "Timing belt tensioner"))])],
        False,
    ),
    "the labor for it": (
        "tensioner",
        [("thanks", [remove("L3"), add(new("labour", "Replace drive belt tensioner", ""))])],
        False,
    ),
}


@pytest.mark.parametrize("talk", TALKS)
def test_where_the_line_is_at_the_end(shop: Garage, talk: str) -> None:
    item, steps, is_out = TALKS[talk]
    if item == "flywheel":
        begin(shop, f"{ASK}. {SHORT}")
    else:
        words = BELT if item == "belt" else TENSIONER
        name = words.partition(" only")[0]
        line = new("part", name, if_needed_words=words)
        begin(shop, f"{FIRST} {words}", line, priced=False)
    assert "if_needed" in stored(shop)["lines"][2]
    for said, calls in steps:
        tell(shop, said, calls)
    lines = stored(shop)["lines"]
    assert len(lines) == 3
    assert ("if_needed" in lines[2]) is is_out


@pytest.mark.parametrize(
    ("question", "answer", "is_out"),
    [
        ("Should I include the flywheel?", "no", True),
        ("Should I include the flywheel?", "yes", False),
        ("Is the alternator only if needed?", "yes", True),
    ],
)
def test_an_answer_to_the_question_of_the_chat(
    shop: Garage, question: str, answer: str, is_out: bool
) -> None:
    begin(shop)
    shop.say("and the pads?", question, chat=shop.name)
    tell(shop, answer, [include("L3", answer), mark("L1", "Is the alternator only if needed")])
    assert ["if_needed" in line for line in stored(shop)["lines"]] == [False, False, is_out]


@pytest.mark.parametrize("is_out", [True, False])
@pytest.mark.parametrize("calls", [[remove("L3"), AGAIN], [mark("L3", IF)], [remove("L3"), OLD]])
def test_the_tick_on_the_page_counts(shop: Garage, is_out: bool, calls: list[Call]) -> None:
    begin(shop)
    if is_out:
        tell(shop, IN, [include("L3", IN)])
    quote = newest(shop)
    opened = quote.send("GET", quote.path)
    opened["document"]["lines"][2]["if_needed"] = {} if is_out else None
    quote.send("PUT", quote.path, editable(opened))
    tell(shop, "thanks", calls)
    assert ("if_needed" in stored(shop)["lines"][2]) is is_out


@pytest.mark.parametrize(
    "said",
    [
        "flywheel is not optional",
        "forget the if needed on the flywheel, he wants it done",
        "the flywheel no longer only if needed",
        "he approved the flywheel",
        "and a flywheel resurface",
        "the flywheel too, 60",
        "thanks",
    ],
)
def test_words_from_before_the_quote_mark_no_later_line(shop: Garage, said: str) -> None:
    lines = add(new("part", "Alternator"), labor(WORK, hours_words="2 hours"))
    start(shop, f"{FIRST} {SHORT}", [job(OUTBACK, WORK), lines, sell("L1", "450 for it")])
    tell(shop, said, [OLD])
    assert "if_needed" not in stored(shop)["lines"][2]
