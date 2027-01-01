"""The second review of a part that may not fit (change 2.7, part c). Invented data only.

A yes about something else settles no fit, and a yes to a fit agrees to nothing else. Whatever the
app tells the owner to say has to work. The shop is that of `test_similar_jobs.py`.
"""

import re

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
    press_accept,
    waits_for_the_fit,
)
from tests.integration.test_fit_words import REMOVE, two_doubts
from tests.integration.test_live_conversations import listed
from tests.integration.test_quote_chat import add, new
from tests.integration.test_similar_jobs import (
    F150,
    MUSTANG,
    Garage,
    bill,
    job,
    labor,
    list_parts,
    newest,
    start,
    tell,
)
from tests.integration.test_suggested_quotes import accept, export, refused, row

shop = similar.shop

ASKS_FIT = "Does the pilot bearing fit the 2014 Mustang GT?"
SAYS = re.compile(
    "(?:say|such as) \u201c([^\u201d]* fits?)\u201d"
)  # what the app tells the owner to say


def asked(shop: Garage, question: str) -> None:
    """The assistant shows the quote again and asks this."""
    shop.say("Show it", [SHOW], question, chat=shop.name)


# --- A yes to something else --------------------------------------------------------------


@pytest.mark.parametrize(
    "concern", ["Does it have heavy duty brakes?", "Check whether it has heavy duty brakes"]
)
def test_a_yes_to_the_concern_of_the_ai_is_none_to_the_quote(shop: Garage, concern: str) -> None:
    pads = listed("Front brake pads", "BPD-410") | {"concern": concern}
    known = job(F150, "Front pads", customer="Demo Customer")
    start(shop, "2016 F-150, front pads, parts only", [known, add(pads)])
    found, reply = answer(shop, "Yes", accept("Yes"))
    assert "error" in found
    assert "Front brake pads" in doubts(reply)
    waits_for_the_fit(newest(shop))
    assert "error" not in answer(shop, "looks good", YES)[0], "and this is about the quote"


@pytest.mark.parametrize(
    ("question", "words"),
    [
        ("Should I take the clutch kit off?", "Yes, the pilot bearing too"),
        ("Is $23 right for the pilot bearing?", "the pilot bearing is fine"),
        ("Should I take the clutch kit off?", "Yes, the pilot bearing is good"),
        ("All right.", "the pilot bearing is fine"),
        ("All right.", "Yes"),
    ],
)
def test_a_yes_or_a_fine_needs_a_question_about_the_fit(
    shop: Garage, question: str, words: str
) -> None:
    clutch(shop, OLDER)
    asked(shop, question)
    for lines in (("L2",), ("L1", "L2"), ("L1", "L2", "L3", "L4")):
        _, reply = answer(shop, words, accept(words, *lines))
        assert "Pilot bearing" in doubts(reply)


@pytest.mark.parametrize(
    "words", ["the pilot bearing is fine", "Yes", "Yes, the pilot bearing too"]
)
def test_it_counts_after_a_question_about_the_fit(shop: Garage, words: str) -> None:
    clutch(shop, OLDER)
    asked(shop, ASKS_FIT)
    assert doubts(answer(shop, words, accept(words, "L2"))[1]) == ""


# --- A yes to the fit is only that --------------------------------------------------------


@pytest.mark.parametrize(
    "words", ["Yes", "Yes, it fits", "the pilot bearing is fine", "the pilot bearing fits"]
)
def test_a_yes_to_the_fit_accepts_no_price_and_no_hours(shop: Garage, words: str) -> None:
    clutch(shop, OLDER)
    asked(shop, ASKS_FIT)
    _, reply = answer(shop, words, accept(words, "L1", "L2", "L3", "L4"))
    assert doubts(reply) == ""
    for position in (2, 4):
        assert "Suggested from" in row(reply, position)


def test_hours_that_the_owner_names_beside_the_fit_count(shop: Garage) -> None:
    clutch(shop, OLDER)
    words = "the pilot bearing fits and the hours are fine"
    _, reply = answer(shop, words, accept(words, "L2", "L4"))
    assert doubts(reply) == ""
    assert "Suggested from" in row(reply, 2)
    assert "Suggested from" not in row(reply, 4)


# --- The doubts are those that the owner had on screen ------------------------------------


@pytest.mark.parametrize("words", ["The pilot bearing fits, yes it fits", "it fits", "Yes"])
def test_it_never_moves_on_to_the_next_part(shop: Garage, words: str) -> None:
    """Two calls for one message. After the first, only the kit is in doubt."""
    two_doubts(shop)
    every = accept(words, "L1", "L2")
    _, reply = answer(shop, words, accept(words, "L2"), accept(words, "L1"), every, every)
    assert "Clutch kit" in doubts(reply)


def test_a_line_that_goes_leaves_no_it_for_the_other(shop: Garage) -> None:
    two_doubts(shop)
    _, reply = answer(shop, "it fits", REMOVE, accept("it fits", "L2"))
    assert "Pilot bearing" in doubts(reply)


# --- What the app tells the owner to say --------------------------------------------------

CALIPERS = ("Brake caliper, left", "Brake caliper, right")


@pytest.mark.parametrize(
    "names",
    [
        CALIPERS,
        ("Brake caliper", "Brake caliper, rear"),
        ("Brake caliper", "Brake caliper"),
        ("Bearing, if not included", "Seal, only when needed"),
        ("U-joint 1/2", "Fuel line"),
        ("Clips (2), don't reuse", "7.3L hose"),
        ("Pilot bearing",),
        ("Water pump", "Water pump gasket", "Water pump pulley"),
        ("\u00d6l-Filter & O-Ring", "12345", "???"),
    ],
)
def test_every_suggestion_works(shop: Garage, names: tuple[str, ...]) -> None:
    """The app says it, the owner writes it, and one doubt less is open. Until none is."""
    parts = [
        new("part", name) | {"concern": f"Check the {word}"}
        for name, word in zip(names, ("seat", "splines", "thread"), strict=False)
    ]
    reply = start(shop, "Repair a 2016 F-150", [job(F150, "Repair"), add(*parts)])
    keys = [f"L{position}" for position in range(1, len(names) + 1)]
    left = doubts(reply).count("(line ")
    assert left == len(names)
    while left:
        words = SAYS.findall(reply)[0]
        found, reply = answer(shop, words, accept(words, *keys))
        assert "error" not in found, words
        now = doubts(reply).count("(line ")
        assert now < left, words
        left = now


def test_a_line_number_names_a_line(shop: Garage) -> None:
    two_doubts(shop)
    _, reply = answer(shop, "line 2 fits", accept("line 2 fits", "L1", "L2"))
    assert "Pilot bearing" not in doubts(reply)
    assert "Clutch kit" in doubts(reply)
    assert "Not used" not in reply
    _, reply = answer(shop, "line 3 fits", accept("line 3 fits", "L1", "L2", "L3"))
    assert "Clutch kit" in doubts(reply)


# --- Taken off and added again ------------------------------------------------------------


def test_a_doubt_comes_back_after_the_engine_is_filled_in(shop: Garage) -> None:
    pads = listed("Front brake pads", "BPD-410")
    start(shop, "2016 F-150", [job(F150, "Pads"), add(pads | {"concern": "Heavy duty brakes"})])
    tell(shop, "Start over", [REMOVE])
    tell(shop, "It has the 5.0", [job(F150 | {"engine": "5.0L"}, "Pads")])
    assert "Heavy duty brakes" in doubts(tell(shop, "Go on", [add(pads)]))


# --- Past jobs without a vehicle ----------------------------------------------------------

BOOT = new("part", "Fork boot CFB-2")
ARM = new("part", "Control arm CA-31")
TIE = new("part", "Tie rod end TR-8")


def unknown_cars(shop: Garage) -> None:
    """Imported invoices that say nothing about the vehicle, and one that does."""
    rows = [
        ["CFB-2", "Fork boot", "1", "12.00", "part"],
        ["CA-31", "Control arm", "1", "90.00", "part"],
    ]
    bill(shop, "OLD", "Old work", None, rows)
    known = {"year": 2009, "make": "Ford", "model": "Ranger", "engine": ""}
    bill(shop, "TIE", "Tie rods", known, [["TR-8", "Tie rod end", "1", "40.00", "part"]])


def front_end(shop: Garage) -> str:
    unknown_cars(shop)
    known = job(F150, "Front end", customer="Demo Customer")
    return start(shop, "Front end on a 2016 F-150", [known, add(BOOT, ARM, TIE)])


ALL = ["they all fit", "all parts fit", "everything fits", "Yes, all the parts fit, thanks"]


@pytest.mark.parametrize("words", ALL)
@pytest.mark.parametrize("lines", [("L1",), ("L1", "L2", "L3"), ()])
def test_one_sentence_for_all_parts_of_jobs_without_a_vehicle(
    shop: Garage, words: str, lines: tuple[str, ...]
) -> None:
    """Also after a reply about something else, for the words that name the parts."""
    reply = front_end(shop)
    first, second = doubts(reply).splitlines()
    assert "Fork boot" in first
    assert "Control arm" in first, "one question for both"
    assert "Tie rod end" in second
    assert "all parts fit" in reply
    asked(shop, "I found a flywheel. Let me know if it fits.")
    _, reply = answer(shop, words, accept(words, *lines))
    if words == "they all fit":
        assert "Fork boot" in doubts(reply), "the flywheel may be one of them"
        return
    assert "Tie rod end" in doubts(reply), "a real reason needs its name after such a reply"
    assert "Fork boot" not in doubts(reply)
    assert "Control arm" not in doubts(reply)
    assert "Suggested from" in row(reply, 1), "the price is another question"
    waits_for_the_fit(newest(shop))


@pytest.mark.parametrize(
    "words",
    [
        "Do they all fit?",
        "they don't all fit",
        "all parts fit if it has the 5.0",
        "they fit",
    ],
)
def test_less_than_that_settles_none(shop: Garage, words: str) -> None:
    reply = front_end(shop)
    before = doubts(reply)
    for lines in (("L1", "L2", "L3"), ()):
        assert doubts(answer(shop, words, accept(words, *lines))[1]) == before


@pytest.mark.parametrize("words", [*ALL, "both fit", "they both fit", "both parts fit"])
def test_all_of_them_right_after_the_app_showed_them(shop: Garage, words: str) -> None:
    two_doubts(shop)
    _, reply = answer(shop, words, accept(words, "L1", "L2"))
    assert doubts(reply) == ""
    assert "Not accepted yet" in reply


def test_both_are_never_three(shop: Garage) -> None:
    before = doubts(front_end(shop))
    assert doubts(answer(shop, "both fit", accept("both fit", "L1", "L2"))[1]) == before


# --- What the last reply asked ------------------------------------------------------------


@pytest.mark.parametrize("words", ["yes", "it fits", "looks good"])
def test_a_question_about_one_part_settles_that_one(shop: Garage, words: str) -> None:
    two_doubts(shop)
    asked(shop, "Does the clutch kit fit the 2016 Mustang GT?")
    _, reply = answer(shop, words, accept(words, "L1", "L2"))
    assert "Clutch kit" not in doubts(reply)
    assert "Pilot bearing" in doubts(reply)


@pytest.mark.parametrize(
    "question",
    [
        *("Do the clutch kit and the pilot bearing fit?", "Do they both fit?", "Do all parts fit?"),
        "Does the clutch kit fit? Does the pilot bearing fit?",
    ],
)
def test_a_question_about_both_settles_both(shop: Garage, question: str) -> None:
    two_doubts(shop)
    asked(shop, question)
    assert doubts(answer(shop, "yes", accept("yes", "L1", "L2"))[1]) == ""


def test_an_unfinished_line_does_not_stop_a_yes_to_the_fit(shop: Garage) -> None:
    lines = add(new("part", "Pilot bearing"), new("part", "Flywheel"))
    start(shop, "Bearing and flywheel", [job(OLDER, "Clutch"), lines])
    asked(shop, ASKS_FIT)
    _, reply = answer(shop, "yes", accept("yes", "L1"))
    assert doubts(reply) == ""
    assert "needs your price" in row(reply, 2)


@pytest.mark.parametrize("words", ["it fits", "they fit", "they all fit", "yes"])
def test_it_may_be_another_part_of_the_reply(shop: Garage, words: str) -> None:
    clutch(shop, OLDER)
    for lines in (("L2",), ()):
        asked(shop, "I found a flywheel. Let me know if it fits.")
        assert "Pilot bearing" in doubts(answer(shop, words, accept(words, *lines))[1])


SAYS_IT_DOES_NOT = [
    "So the pilot bearing doesn't fit. Correct?",
    "The pilot bearing is the wrong one for a 2014. Is that right?",
    "PB-77 is for a 2015 only. Is that correct?",
    "The pilot bearing won't fit this car. Do you agree?",
    "The pilot bearing doesn't fit. Should I take it off?",
    "The pilot bearing may not fit. Let me know if that is right.",
    "The pilot bearing is for a 2015. Does the quote look right?",
]


@pytest.mark.parametrize("words", ["yes", "ok", "that's right", "looks good"])
def test_a_yes_never_covers_a_reply_that_says_it_does_not_fit(shop: Garage, words: str) -> None:
    clutch(shop, OLDER)
    for question in SAYS_IT_DOES_NOT:
        for lines in ((), ("L2",)):
            asked(shop, question)
            _, reply = answer(shop, words, accept(words, *lines))
            assert "Pilot bearing" in doubts(reply), question
    waits_for_the_fit(newest(shop))


@pytest.mark.parametrize(
    "said",
    [
        "Does this look good?",
        "I added the clutch kit and the pilot bearing. Does the quote look good?",
        "Here is the quote for the 2014 Mustang GT. Let me know if the total looks right.",
    ],
)
def test_a_yes_covers_the_fit_after_a_reply_about_the_quote(shop: Garage, said: str) -> None:
    for words in ("yes", "looks good"):
        clutch(shop, OLDER)
        asked(shop, said)
        found, reply = answer(shop, words, accept(words))
        assert "error" not in found
        assert doubts(reply) == ""
        assert export(newest(shop))


@pytest.mark.parametrize(
    ("car", "model"), [(MUSTANG, "Mustang GT Premium"), (F150, "F-150 XLT")], ids=["GT", "F-150"]
)
def test_a_trim_that_only_adds_raises_no_doubt(
    shop: Garage, car: dict[str, str], model: str
) -> None:
    parts = add(listed("Clutch kit", "QVX-30110"), listed("Front brake pads", "BPD-410"))
    known = {"customer": "Demo Customer"}
    before = doubts(start(shop, "Two parts", [job(car, "Clutch", **known), parts]))
    assert before == ""
    tell(shop, "looks good", [YES])
    trim = car | {"model": model}
    assert doubts(tell(shop, "it has that trim", [job(trim, "Clutch", **known)])) == ""


def test_a_job_on_a_known_car_is_the_better_reason(shop: Garage) -> None:
    """The newest job has no vehicle. An older one shows that the part was for a Ranger."""
    unknown_cars(shop)
    bill(shop, "NEW", "Tie rods again", None, [["TR-8", "Tie rod end", "1", "41.00", "part"]])
    reply = start(shop, "Tie rod on a 2016 F-150", [job(F150, "Tie rod"), add(TIE)])
    assert "2009 Ford Ranger" in doubts(reply)


def test_a_new_vehicle_makes_it_a_real_reason(shop: Garage) -> None:
    """Going back to the first one asks the first question again, and no less."""
    unknown_cars(shop)
    words = "sell the fork boot at $20"
    price = "set_price", {"line": "L1", "words": words, "meaning": "selling_price"}
    lines = [job(F150, "Fork boot"), add(BOOT, labor("Replace fork boot"))]
    first = doubts(start(shop, "2016 F-150", lines))
    tell(shop, words, [price])
    reply = tell(shop, "It is a 2014", [job(F150 | {"year": "2014"}, "Fork boot")])
    assert "2016 Ford F-150" in doubts(reply)
    assert doubts(tell(shop, "No, a 2016", [job(F150, "Fork boot")])) == first


def test_the_quote_can_still_be_accepted_in_one_word(shop: Garage) -> None:
    front_end(shop)
    tell(shop, "parts only", [("show_quote", {})])
    tell(shop, "looks good", [YES])
    assert export(newest(shop))


def test_a_part_from_the_list_asks_nothing(shop: Garage) -> None:
    list_parts(shop, ("TEST-1", "CFB-2", "Fork boot", "12.00"))
    unknown_cars(shop)
    known = [job(F150, "Fork boot"), add(new("part", "Fork boot", part_id="TEST-1"))]
    assert doubts(start(shop, "Fork boot, 2016 F-150", known)) == ""


# --- Another vehicle, in the chat and on the page -----------------------------------------


@pytest.mark.parametrize("model", ["Mustang GT", "Mustang 4WD", "Mustang GT Premium"])
def test_a_trim_that_can_mean_another_engine_is_checked(shop: Garage, model: str) -> None:
    small = {"year": 2015, "make": "Ford", "model": "Mustang", "engine": "2.3L"}
    bill(shop, "ECO", "Clutch", small, [["CK-23", "Clutch disc", "1", "210.00", "part"]])
    plain = MUSTANG | {"model": "Mustang"}
    known = job(plain, "Clutch", customer="Demo Customer")
    before = start(shop, "2015 Mustang, parts only", [known, add(new("part", "Clutch disc"))])
    assert doubts(before) == ""
    tell(shop, "looks good", [YES])
    reply = tell(shop, "It's the GT", [job(plain | {"model": model}, "Clutch")])
    assert "Clutch disc" in doubts(reply)


@pytest.mark.parametrize(
    ("car", "keeps"),
    [
        (V8 | {"make": "ford", "engine": "5.0"}, True),
        (V8 | {"model": "Mustang GT Premium"}, True),
        (V8 | {"year": "2016"}, False),
        (V8 | {"make": "Lincoln"}, False),
        (V8 | {"model": "Fusion"}, False),
        (V8 | {"engine": "5.2L"}, False),
        (V8 | {"engine": ""}, False),
        (None, False),
    ],
    ids=["spelling", "trim", "year", "make", "model", "engine", "less", "text"],
)
def test_another_vehicle_on_the_page_needs_a_new_yes(
    shop: Garage, car: dict[str, str] | None, keeps: bool
) -> None:
    quote = finished(shop, V8)
    saved = quote.saved()
    text = " ".join(filter(None, car.values())) if car else "2013 Ford Focus"
    document = saved["document"] | {"vehicle": text, "car": car}
    after = quote.send("PUT", quote.path, {"generation": saved["generation"], "document": document})
    assert after["document"].get("needs_acceptance", False) is not keeps
    if keeps:
        assert export(quote)
        return
    assert "accept" in refused(quote).casefold()
    press_accept(quote).raise_for_status()
    assert export(quote)


# --- The third review ---------------------------------------------------------------------


@pytest.mark.parametrize("words", ["yes", "looks good"])
def test_a_yes_that_it_does_not_fit_accepts_no_hours(shop: Garage, words: str) -> None:
    clutch(shop, OLDER)
    for question in SAYS_IT_DOES_NOT:
        asked(shop, question)
        _, reply = answer(shop, words, accept(words, "L4"))
        assert "Suggested from" in row(reply, 4), question


def test_a_yes_to_the_hours_still_counts(shop: Garage) -> None:
    clutch(shop, OLDER)
    asked(shop, "I added the clutch kit. Are the hours right?")
    _, reply = answer(shop, "yes", accept("yes", "L4"))
    assert "Suggested from" not in row(reply, 4)
    assert "Pilot bearing" in doubts(reply)


@pytest.mark.parametrize("words", ["Yes it does", "it does", "Yes, it does."])
def test_it_does_is_a_yes(shop: Garage, words: str) -> None:
    two_doubts(shop)
    asked(shop, "Does the clutch kit look right?")
    assert "Clutch kit" in doubts(answer(shop, words, accept(words, "L1", "L2"))[1])
    asked(shop, "Does the clutch kit fit?")
    _, reply = answer(shop, words, accept(words, "L1", "L2"))
    assert "Clutch kit" not in doubts(reply)
    assert "Pilot bearing" in doubts(reply)


def test_a_yes_settles_the_concern_of_the_ai_if_the_question_names_the_part(shop: Garage) -> None:
    pads = listed("Front brake pads", "BPD-410") | {"concern": "Does it have heavy duty brakes?"}
    start(shop, "2016 F-150, front pads", [job(F150, "Front pads"), add(pads)])
    for question in ("Does it have heavy duty brakes?", "Does it fit?"):
        asked(shop, question)
        assert "Front brake pads" in doubts(answer(shop, "yes", accept("yes", "L1"))[1])
    asked(shop, "Do the pads fit?")
    assert doubts(answer(shop, "yes", accept("yes", "L1"))[1]) == ""
