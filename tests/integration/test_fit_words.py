"""Which words settle a doubt about the fit, and which parts get one (change 2.7, part c).

The findings of the first review. "It fits" counts for a part that it names, or for the only open
doubt if the last reply showed it. The shop is that of `test_similar_jobs.py`, where the clutch
job was on a 2015 Mustang GT with the 5.0L. Invented data only.
"""

from typing import Any

import pytest

from tests.integration import test_similar_jobs as similar
from tests.integration.test_fit import (
    OLDER,
    SHOW,
    V8,
    YES,
    answer,
    clutch,
    doubts,
    finished,
    waits_for_the_fit,
)
from tests.integration.test_live_conversations import listed
from tests.integration.test_quote_chat import Call, add, new
from tests.integration.test_similar_jobs import (
    F150,
    JOBS,
    MUSTANG,
    Garage,
    bill,
    job,
    list_parts,
    newest,
    start,
    tell,
)
from tests.integration.test_suggested_quotes import accept, export, refused, row

shop = similar.shop

NO_PRICE = "**needs your price**"
CHANGED = V8 | {"year": "2016"}
REMOVE: Call = ("change_line", {"line": "L1", "action": "remove", "quantity": ""})


def two_doubts(shop: Garage) -> None:
    """The kit (L1) and the bearing (L2) were picked for the car before."""
    finished(shop, V8)
    reply = tell(shop, "Sorry, it is a 2016", [job(CHANGED, "Clutch")])
    assert "Clutch kit" in doubts(reply)
    assert "Pilot bearing" in doubts(reply)


def price(line: str, words: str) -> Call:
    return "set_price", {"line": line, "words": words, "meaning": "selling_price"}


# --- Which part the words are about (finding 1, suspicion 2) ------------------------------


@pytest.mark.parametrize(
    "words",
    [
        *("The price is fine", "That one is right", "it fits", "they fit", "Yes", "that part fits"),
        *("the hours are fine", "Does the clutch kit fit?", "the clutch kit doesn't fit"),
        *("the clutch kit fits if it has the 5.0", "the fluid fits", "the 2015 fits"),
    ],
)
def test_with_two_doubts_the_words_have_to_name_the_part(shop: Garage, words: str) -> None:
    two_doubts(shop)
    for lines in (("L1",), ("L2",), ("L1", "L2"), ("L1", "L2", "L3", "L4")):
        _, reply = answer(shop, words, accept(words, *lines))
        assert "Clutch kit" in doubts(reply)
        assert "Pilot bearing" in doubts(reply)


@pytest.mark.parametrize("lines", [("L1", "L2"), ("L2",), ("L1", "L2", "L3", "L4")])
@pytest.mark.parametrize(
    "words", ["the pilot bearing fits", "Yes, the bearing will fit", "PB-77 fits"]
)
def test_only_the_part_that_they_name(shop: Garage, words: str, lines: tuple[str, ...]) -> None:
    two_doubts(shop)
    found, reply = answer(shop, words, accept(words, *lines))
    assert "error" not in found
    assert "Pilot bearing" not in doubts(reply)
    assert "Clutch kit" in doubts(reply)
    waits_for_the_fit(newest(shop))


@pytest.mark.parametrize(
    "words",
    ["the clutch kit and the pilot bearing fit", "The kit fits, and the bearing fits too"],
)
def test_both_by_name(shop: Garage, words: str) -> None:
    two_doubts(shop)
    found, reply = answer(shop, words, accept(words, "L1", "L2"))
    assert "error" not in found
    assert doubts(reply) == ""
    assert "accept" in refused(newest(shop)).casefold()


def test_the_fit_of_one_part_says_nothing_about_the_other_line(shop: Garage) -> None:
    """The AI takes "it fits" for a yes to the hours too."""
    clutch(shop, OLDER)
    found, reply = answer(shop, "It fits", accept("It fits", "L2", "L4"))
    assert "error" not in found
    assert doubts(reply) == ""
    for position in (2, 4):
        assert "Suggested from" in row(reply, position), "they agreed to no price and no hours"


def test_the_name_of_another_line_settles_nothing(shop: Garage) -> None:
    clutch(shop, OLDER)
    for words in ("The clutch kit fits", "The price is fine", "That one is right"):
        for lines in (("L2",), ("L1", "L2")):
            _, reply = answer(shop, words, accept(words, *lines))
            assert "Pilot bearing" in doubts(reply), words


# --- A yes to another question (suspicion 3) ----------------------------------------------


@pytest.mark.parametrize(
    "asked",
    [
        "Should I add the drive belt?",
        "Does the drive belt fit too?",
        "Is the total right?",
        "Does the pilot bearing fit? And should I add a belt?",
    ],
)
def test_a_bare_yes_to_another_question_settles_nothing(shop: Garage, asked: str) -> None:
    clutch(shop, OLDER)
    shop.say("Show it", [SHOW], asked, chat=shop.name)
    _, reply = answer(shop, "Yes", accept("Yes", "L2"))
    assert "Pilot bearing" in doubts(reply)


@pytest.mark.parametrize("words", ["Yes", "it fits"])
def test_an_answer_to_the_question_about_the_fit(shop: Garage, words: str) -> None:
    clutch(shop, OLDER)
    ask = "Does the pilot bearing fit the 2014 Mustang GT?"
    shop.say("Show it", [SHOW], ask, chat=shop.name)
    found, reply = answer(shop, words, accept(words, "L2"))
    assert "error" not in found
    assert doubts(reply) == ""


def test_a_yes_to_the_concern_of_the_ai_is_none_to_the_fit(shop: Garage) -> None:
    pads = listed("Front brake pads", "BPD-410") | {"concern": "Does it have heavy duty brakes?"}
    start(shop, "2016 F-150, front pads", [job(F150, "Front pads"), add(pads)])
    _, reply = answer(shop, "Yes", accept("Yes", "L1"))
    assert "Front brake pads" in doubts(reply)
    _, reply = answer(shop, "it fits", accept("it fits", "L1"))
    assert doubts(reply) == ""


# --- More in one message (finding 6, suspicion 7) -----------------------------------------


def test_a_fit_is_settled_before_the_price_is_known(shop: Garage) -> None:
    bearing = new("part", "Throwout bearing") | {"concern": "Check the splines"}
    known = job(OLDER, "Bearing", customer="Demo Shop")
    reply = start(shop, "Throwout bearing, parts only", [known, add(bearing)])
    assert "needs your price" in row(reply, 1)
    found, reply = answer(shop, "it fits", accept("it fits", "L1"))
    assert "error" not in found
    assert doubts(reply) == ""
    words = "sell the bearing at $30"
    assert doubts(tell(shop, words, [price("L1", words)])) == ""
    tell(shop, "looks good", [YES])
    assert "$31.80" in export(newest(shop))


@pytest.mark.parametrize("first", ["fit", "price"])
def test_a_fit_and_a_price_in_one_message(shop: Garage, first: str) -> None:
    clutch(shop, OLDER)
    words = "It fits, sell the bearing at $30"
    calls = [accept("It fits", "L2"), price("L2", "sell the bearing at $30")]
    found, reply = answer(shop, words, *(calls if first == "fit" else reversed(calls)))
    assert "error" not in found
    assert doubts(reply) == ""
    assert "| $30.00 | $30.00 |" in row(reply, 2)


def test_a_fit_and_a_yes_to_the_quote(shop: Garage) -> None:
    clutch(shop, OLDER)
    words = "It fits. Looks good"
    found, reply = answer(shop, words, accept(words))
    assert "error" not in found
    assert doubts(reply) == ""
    assert "$2,162.40" in export(newest(shop))


# --- A doubt that nobody has seen (finding 7) ---------------------------------------------


@pytest.mark.parametrize("lines", [(), ("L1",)])
def test_an_unseen_doubt_is_not_settled_in_two_calls(shop: Garage, lines: tuple[str, ...]) -> None:
    from tests.integration.test_fit import change_line

    finished(shop, V8)
    earlier = list(shop.history)
    change_line(newest(shop), 0, concern="Count the splines")
    shop.history = earlier
    call = accept("looks good" if not lines else "the clutch kit fits", *lines)
    words = str(call[1]["words"])
    _, reply = answer(shop, words, call, call, call)
    assert "Count the splines" in doubts(reply)
    waits_for_the_fit(newest(shop))


# --- Whose number it is (finding 3) -------------------------------------------------------


@pytest.mark.parametrize(
    "said",
    [
        "Does PB-77 fit a 2014 GT?",
        "does PB-77 fit a 2014 GT",
        "Pilot bearing PB-77, will that fit?",
        "PB-77 was the wrong one",
        "PB-77 or PB-90",
        "I heard PB-77 is junk",
        "PB-77 came off the 2015",
    ],
)
def test_a_question_about_a_number_chooses_nothing(shop: Garage, said: str) -> None:
    lines = add(new("part", "Pilot bearing PB-77"))
    assert "Pilot bearing" in doubts(start(shop, said, [job(OLDER, "Bearing"), lines]))


@pytest.mark.parametrize(
    "said", ["Use PB-77", "Pilot bearing PB-77, 1 of them, $30", "the part number is PB-77"]
)
def test_a_number_that_the_owner_chose(shop: Garage, said: str) -> None:
    lines = add(new("part", "Pilot bearing PB-77"))
    assert doubts(start(shop, said, [job(OLDER, "Bearing"), lines])) == ""


# --- Which parts get a doubt --------------------------------------------------------------


def test_a_part_found_by_name_is_checked_against_a_new_engine(shop: Garage) -> None:
    """Finding 4. The row has no part number, so only its job says which car it was for."""
    rows = [["Parts", "Shift fork", "1", "48.00", "part"]]
    bill(shop, "FORK", "Shift fork", JOBS["clutch"]["car"], rows)
    lines = add(new("part", "Shift fork"))
    known = job(MUSTANG, "Shift fork", customer="Demo Shop")
    assert doubts(start(shop, "Shift fork, 2015 GT, parts only", [known, lines])) == ""
    tell(shop, "looks good", [YES])
    reply = tell(shop, "It has the 5.2", [job(MUSTANG | {"engine": "5.2L"}, "Shift fork")])
    assert "$48.00" in row(reply, 1)
    assert "Shift fork" in doubts(reply)
    assert "5.0L" in doubts(reply)


@pytest.mark.parametrize(
    "billed",
    [
        ["Parts", "Water pump MWP-88", "1", "90.00", "part"],
        ["Acme MWP-88", "Water pump", "1", "90.00", "part"],
        ["Parts", "Water pump, Acme (MWP-88)", "1", "90.00", "part"],
    ],
)
def test_a_number_anywhere_on_the_row_counts(shop: Garage, billed: list[str]) -> None:
    """Suspicion 1."""
    bill(shop, "PUMP", "Water pump", JOBS["clutch"]["car"], [billed])
    lines = add(new("part", "Water pump MWP-88"))
    reply = start(shop, "Water pump, 2016 F-150", [job(F150, "Water pump"), lines])
    assert "Water pump" in doubts(reply)
    assert "2015" in doubts(reply)


def test_a_part_that_the_ai_calls_a_material_is_asked_about(shop: Garage) -> None:
    """Suspicion 4."""
    for name in ("Pilot bearing PB-77", "Pilot bearing"):
        lines = add(new("material", name))
        reply = start(shop, "A pilot bearing", [job(OLDER, "Clutch"), lines])
        assert "Pilot bearing" in doubts(reply), name
    reply = tell(shop, "Sorry, a 2013", [job(OLDER | {"year": "2013"}, "Clutch")])
    assert "Pilot bearing" in doubts(reply)


# --- Doubts that must not get lost (suspicion 5) ------------------------------------------


@pytest.mark.parametrize("add_first", [True, False])
@pytest.mark.parametrize("together", [True, False])
def test_a_doubt_comes_back_with_the_part(shop: Garage, together: bool, add_first: bool) -> None:
    pads = listed("Front brake pads", "BPD-410")
    known = job(F150, "Front pads", customer="Demo Customer")
    start(shop, "2016 F-150, front pads", [known, add(pads | {"concern": "Heavy duty brakes"})])
    calls = [add(pads), REMOVE] if add_first else [REMOVE, add(pads)]
    if together:
        reply = tell(shop, "Start over", calls)
    else:
        tell(shop, "Start over", calls[:1])
        reply = tell(shop, "Go on", calls[1:])
    assert "Heavy duty brakes" in doubts(reply)
    waits_for_the_fit(newest(shop))


def test_a_part_of_the_old_car_can_not_be_added_again(shop: Garage) -> None:
    two_doubts(shop)
    reply = tell(shop, "Go on", [REMOVE, add(listed("Clutch kit", "QVX-30110"))])
    assert "Clutch kit" in doubts(reply)


def test_another_part_takes_no_doubt_over(shop: Garage) -> None:
    list_parts(shop, ("TEST-9", "BPD-999", "Front brake pads, heavy duty", "99.00"))
    pads = listed("Front brake pads", "BPD-410") | {"concern": "Heavy duty brakes"}
    start(shop, "2016 F-150, front pads", [job(F150, "Front pads"), add(pads)])
    other = add(new("part", "Front brake pads, heavy duty", part_id="TEST-9"))
    assert doubts(tell(shop, "Use the heavy duty ones", [REMOVE, other])) == ""


# --- Needless questions (suspicion 6) -----------------------------------------------------


def test_a_filled_gap_keeps_the_yes(shop: Garage) -> None:
    clutch(shop, OLDER)
    tell(shop, "it fits", [accept("it fits", "L2")])
    engine = OLDER | {"engine": "5.0L"}
    assert doubts(tell(shop, "It has the 5.0", [job(engine, "Clutch")])) == ""
    assert doubts(tell(shop, "Demo Shop", [job(OLDER, "Clutch", customer="Demo Shop")])) == ""
    vehicle = newest(shop).saved()["document"]["vehicle"]
    assert "5.0L" in vehicle, "the AI left it out, and the owner said nothing about it"


def test_a_yes_does_not_cover_what_the_engine_shows(shop: Garage) -> None:
    clutch(shop, OLDER)
    tell(shop, "it fits", [accept("it fits", "L2")])
    reply = tell(shop, "It has the 5.2", [job(OLDER | {"engine": "5.2L"}, "Clutch")])
    assert "Clutch kit" in doubts(reply)
    assert NO_PRICE in row(reply, 2), "the bearing of the 5.0L job is off the quote"


def test_an_engine_that_the_owner_takes_back_needs_a_new_yes(shop: Garage) -> None:
    """The past job was on the same car, so a quote without an engine has these parts too."""
    finished(shop, V8)
    reply = tell(shop, "Not sure about the engine", [job(MUSTANG, "Clutch")])
    assert "Not accepted yet" in reply


# --- What the concern may hold, and what the AI may read (findings 8 and 9) ---------------


@pytest.mark.parametrize(
    "concern", ["Needs 14 bolts", "Only up to 2013", "For the 5.4L", "Takes four bolts"]
)
def test_a_concern_holds_no_number_that_nobody_gave(shop: Garage, concern: str) -> None:
    start(shop, "2016 F-150, front pads", [job(F150, "Front pads")])
    pads = listed("Front brake pads", "BPD-410") | {"concern": concern}
    pads["description"] = "Front brake pads"
    found, reply = answer(shop, "Add the pads", add(pads))
    assert "error" not in found, "the part is added all the same"
    assert concern not in reply
    assert "Check that it fits." in reply


def test_a_concern_can_repeat_the_vehicle(shop: Garage) -> None:
    pads = listed("Front brake pads", "BPD-410") | {"concern": "Check it is for the 2016 F-150"}
    start(shop, "2016 F-150, front pads", [job(F150, "Front pads")])
    found, reply = answer(shop, "Add the pads", add(pads))
    assert "error" not in found
    assert "2016 F-150" in doubts(reply)


def test_ten_digits_on_a_labor_row_are_no_part_number(shop: Garage) -> None:
    long = "4410298765"
    rows: list[Any] = [
        [long, "Fit clutch fork", "2", "240.00", "hours"],
        [long, "Clutch fork", "1", "48.00", "part"],
    ]
    bill(shop, "FORK", "Mustang clutch fork", JOBS["clutch"]["car"], rows)
    start(shop, "Clutch fork", [similar.look(MUSTANG, "Clutch fork")])
    billed = {
        item["kind"]: item["item"]
        for found in shop.script.last()["jobs"]
        for item in found["billed"]
        if "fork" in item["description"]
    }
    assert billed == {"hours": "[removed]", "part": long}


# --- What the reply asks for --------------------------------------------------------------


def test_the_reply_says_how_to_answer(shop: Garage) -> None:
    assert "If it fits, say “the pilot bearing fits”" in clutch(shop, OLDER)
    two_doubts(shop)
    reply = tell(shop, "Show it", [SHOW])
    assert "Name each part that fits, such as “the clutch kit fits”" in reply
