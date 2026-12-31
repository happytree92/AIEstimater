"""What the similar past job had and this quote doesn't (change 2.7, part b).

In the Owner's live test the AI saw the drive belt of the past water pump job and left it out. So
code says it below the quote, and the owner decides. The shop, its records and the scripted
model are those of `test_similar_jobs.py`. Invented data only.
"""

import json
from typing import Any

import pytest

from estimator.tools.quote import SCHEMAS
from tests.integration import test_similar_jobs as similar
from tests.integration.test_live_conversations import OUTBACK, listed, price
from tests.integration.test_missing_rates import as_0_11_0_reads_it, leave_unset, rate
from tests.integration.test_quote_chat import Call, add, new, noting
from tests.integration.test_similar_jobs import (
    CAMRY,
    F150,
    JOBS,
    MUSTANG,
    Garage,
    below,
    bill,
    job,
    labor,
    list_parts,
    newest,
    start,
    tell,
)
from tests.integration.test_suggested_quotes import accept, export

shop = similar.shop

ASK = "Water pump on a 2012 Camry"
WORK = "Water pump"
PUMP = listed("Water pump", "WPM-233")
COOLANT = listed("Engine coolant", "CLT-GAL", "2", kind="material")
BELT = listed("Drive belt", "SBT-88")
LABOR = labor("Replace water pump")
SHOW: Call = ("show_quote", {})
# 142.00 + 2 x 19.00 + 4 x 120.00 = 660.00. Sales tax is 39.60. The belt adds 46.00.
SHORT, WHOLE = "**Total $699.60**", "**Total $748.36**"


def leave_out(words: str, *items: str) -> Call:
    """The owner's no, and the parts it is about. No parts means every one that was named."""
    return "leave_out", {"items": list(items), "words": words}


def also_had(reply: str) -> str:
    """The sentence about what the past job had, or nothing."""
    said = [line for line in below(reply).splitlines() if "also had" in line]
    assert len(said) < 2, "it is one sentence"
    return said[0] if said else ""


def named(reply: str) -> str:
    """What that sentence names, without the past job that it comes from."""
    return also_had(reply).partition("also had")[2].casefold()


def pump(shop: Garage, *lines: dict[str, str], said: str = ASK) -> str:
    return start(shop, said, [job(CAMRY, WORK), add(*lines)])


def part(number: str, name: str, amount: str = "10.00", kind: str = "part") -> list[str]:
    return [number, name, "1", amount, kind]


def hours(description: str) -> list[str]:
    return ["Labor", description, "4", "480.00", "hours"]


# --- The missing part is named ----------------------------------------------------------


def test_a_part_that_the_past_job_had_is_named_below_the_quote(shop: Garage) -> None:
    """The water pump of docs/project/live-conversations.md, without its belt."""
    reply = pump(shop, PUMP, COOLANT, LABOR)
    assert "drive belt" in named(reply)
    assert JOBS["water pump"]["label"] in also_had(reply), "and where that comes from"
    for there in ("coolant", "water pump", "labor"):
        assert there not in named(reply), there
    assert "$" not in also_had(reply)
    assert "46" not in also_had(reply)
    assert SHORT in reply, "the app adds nothing by itself"
    assert len(newest(shop).saved()["document"]["lines"]) == 3


@pytest.mark.parametrize(
    "belt",
    [
        BELT,
        new("part", "Drive belt"),
        new("part", "Serpentine belt SBT-88"),
        new("part", "Drive belt, heavy duty", part_id="TEST-020"),  # another number
        new("customer_supplied", "Drive belt"),
    ],
    ids=["listed", "by name", "by number", "another one", "customer supplies it"],
)
def test_nothing_is_said_when_the_part_is_there(shop: Garage, belt: dict[str, str]) -> None:
    list_parts(shop, ("TEST-020", "SBT-99", "Drive belt, heavy duty", "61.00"))
    assert "drive belt" in named(pump(shop, PUMP, COOLANT, LABOR))
    assert also_had(pump(shop, PUMP, COOLANT, LABOR, belt)) == ""


def test_a_part_that_only_shares_words_is_another_part(shop: Garage) -> None:
    reply = pump(shop, PUMP, COOLANT, LABOR, new("part", "Drive belt tensioner"))
    assert "drive belt" in named(reply)


def test_the_sentence_leaves_once_the_part_is_added(shop: Garage) -> None:
    assert "drive belt" in named(pump(shop, PUMP, COOLANT, LABOR))
    reply = tell(shop, "Add the belt too", [add(BELT)])
    assert also_had(reply) == ""
    assert WHOLE in reply


def test_the_owners_own_hours_change_nothing_about_the_parts(shop: Garage) -> None:
    """No hours are suggested here, and the job is still the similar one."""
    given = labor("Replace water pump", hours_words="5 hours")
    reply = pump(shop, PUMP, COOLANT, given, said=ASK + ", 5 hours")
    assert "uggested from" not in reply
    assert "drive belt" in named(reply)


def test_the_ai_is_told_too(shop: Garage) -> None:
    """It needs the name, to add the part or to pass on a no. It gets no price."""
    seen: list[dict[str, Any]] = []
    shop.history.clear()
    ask = noting(seen, "Do you want the belt on it?")
    shop.say(ASK, [job(CAMRY, WORK), add(PUMP, COOLANT, LABOR)], ask, chat="told")
    result = json.dumps(seen[0])
    assert "Drive belt" in result
    assert "46" not in result
    offered = [tool["name"] for tool in shop.script.requests[-1].tools]
    assert "leave_out" in offered, "the profile lists it"


# --- Only from a similar job ------------------------------------------------------------


def test_a_job_on_another_year_counts(shop: Garage) -> None:
    """The live brake job: the past one was a 2014."""
    lines = add(
        listed("Front brake pads", "BPD-410"),
        listed("Front brake rotor", "RTR-552", "2"),
        labor("Replace front pads and rotors"),
    )
    work = "Front pads and rotors"
    reply = start(shop, "2016 F-150, front pads and rotors", [job(F150, work), lines])
    assert "front brake hardware kit" in named(reply)


def test_nothing_of_an_unrelated_job_is_named(shop: Garage) -> None:
    """The head gasket job was on the same car, and had plugs, oil and a belt."""
    lines = add(listed("Clutch kit", "QVX-30110"), labor("Replace clutch"))
    reply = start(shop, "Clutch on a 2015 Mustang GT", [job(MUSTANG, "Clutch"), lines])
    assert "pilot bearing" in named(reply)
    assert "brake and clutch fluid" in named(reply)
    for other in ("plug", "oil", "belt", "gasket", "pads"):
        assert other not in named(reply), other
    for car, work in (
        (MUSTANG, "Replace spark plugs"),
        (F150, "Replace water pump"),
        (CAMRY, "Replace front brakes"),
        (CAMRY, "Replace drive belt"),  # a part of the pump job, and not that work
    ):
        assert also_had(start(shop, work, [job(car, work), add(labor(work))])) == "", work


def test_only_parts_and_materials_that_were_charged(shop: Garage) -> None:
    """At most five names, each once, and how many more there are."""
    phone = "-".join(["555", "010", "4477"])
    rows = [
        part("GSK-9", f"Gasket | call {phone}", kind="material"),
        *[part(f"THM-{number}", f"Example part {number}") for number in range(1, 8)],
        part("THM-1", "Example part 1"),
        part("Freebie", "Free sticker", "0.00"),
        part("Tow", "Towing", kind="service"),
        part("Shop supplies", "Shop supplies", kind="fee"),
        hours("Replace thermostat"),
    ]
    car = {"year": 2010, "make": "Honda", "model": "Accord", "engine": "2.4L"}
    bill(shop, "MANY", "Accord thermostat", car, rows)
    ours = {"year": "2010", "make": "Honda", "model": "Accord", "engine": ""}
    lines = add(labor("Replace thermostat"))
    said = "Thermostat on a 2010 Accord"
    reply = start(shop, said, [job(ours, "Thermostat"), lines])
    text = named(reply)
    assert "gasket" in text
    assert text.count("example part") == 4
    assert text.count("example part 1") == 1
    assert "and 3 more" in text
    assert phone not in reply
    for other in ("sticker", "tow", "supplies", "labor", "$"):
        assert other not in text, other


def test_the_newest_of_several_jobs_counts(shop: Garage) -> None:
    pump_row = JOBS["water pump"]["billed"][0]
    rows = [pump_row, part("THM-1", "Thermostat"), hours("Replace water pump")]
    # "Second car" in the title would be more work, and then the job lends no hours either.
    bill(shop, "NEWER", "Camry water pump B", JOBS["water pump"]["car"], rows)
    reply = pump(shop, PUMP, LABOR)
    assert "thermostat" in named(reply)
    assert "belt" not in named(reply)
    assert "Camry water pump B" in also_had(reply)


# --- The owner says no ------------------------------------------------------------------


def test_a_no_takes_the_sentence_away_for_good(shop: Garage) -> None:
    pump(shop, PUMP, COOLANT, LABOR)
    reply = tell(shop, "no belt", [leave_out("no belt", "Drive belt")])
    assert SHORT in reply, "the quote is shown, so the next yes is about it"
    assert also_had(reply) == ""
    for said, call in (
        ("Show it", SHOW),
        ("It is a 2013", job(CAMRY | {"year": "2013"}, WORK)),
        ("the pump costs me $100", price("L1", "the pump costs me $100")),
    ):
        reply = tell(shop, said, [call])
        assert "| Water pump" in reply
        assert also_had(reply) == "", said
    assert "drive belt" in named(pump(shop, PUMP, COOLANT, LABOR)), "another chat asks again"


def test_after_a_no_the_quote_can_be_accepted(shop: Garage) -> None:
    pump(shop, PUMP, COOLANT, LABOR)
    tell(shop, "no belt", [leave_out("no belt", "Drive belt")])
    assert SHORT in tell(shop, "looks good", [accept("looks good")])
    assert "needs_acceptance" not in newest(shop).saved()["document"]


def test_a_no_to_one_part_keeps_the_others(shop: Garage) -> None:
    reply = pump(shop, PUMP, LABOR)
    assert "engine coolant" in named(reply)
    assert "drive belt" in named(reply)
    reply = tell(shop, "no belt", [leave_out("no belt", "Drive belt")])
    assert "engine coolant" in named(reply)
    assert "belt" not in named(reply)
    assert also_had(tell(shop, "no, just the pump", [leave_out("no, just the pump")])) == ""


@pytest.mark.parametrize(
    "call",
    [
        leave_out("no belt", "Drive belt"),  # the owner never wrote that
        leave_out("Show it", "Timing chain"),  # the past job had none
    ],
)
def test_the_ai_cannot_say_no_for_the_owner(shop: Garage, call: Call) -> None:
    pump(shop, PUMP, COOLANT, LABOR)
    seen: list[dict[str, Any]] = []
    shop.say("Show it", [call, SHOW], noting(seen, "Here it is."), chat=shop.name)
    answers = shop.script.requests[-1].messages[-1]["content"]
    assert answers[0]["is_error"] is True
    assert "does not exist" not in answers[0]["content"]
    assert "drive belt" in named(shop.history[-1]["content"])


def test_a_line_that_the_owner_took_off_is_not_named_again(shop: Garage) -> None:
    """Taking it off was the no. The coolant was never on the quote, so that one still counts."""
    assert "engine coolant" in named(pump(shop, PUMP, BELT, LABOR))
    drop = {"line": "L2", "action": "remove", "quantity": ""}
    reply = tell(shop, "Take the belt off", [("change_line", drop)])
    assert "| Drive belt" not in reply
    assert "engine coolant" in named(reply)
    assert "belt" not in named(reply)


def remove(line: str) -> Call:
    return "change_line", {"line": line, "action": "remove", "quantity": ""}


@pytest.mark.parametrize("said", ["Show it", "That is wrong", "Take 10% off the belt"])
def test_a_line_that_only_the_ai_took_off_is_named_again(shop: Garage, said: str) -> None:
    """F4. Nobody said no to the belt."""
    pump(shop, PUMP, COOLANT, BELT, LABOR)
    reply = tell(shop, said, [remove("L3")])
    assert "| Drive belt" not in reply
    assert "drive belt" in named(reply)


def test_a_no_leaves_the_parts_that_were_only_counted(shop: Garage) -> None:
    """F4. Seven parts, five names. After the no the other two are named, and then a yes ends it
    for these two alone."""
    names = [f"{name} hose" for name in ("Red", "Blue", "Green", "Black", "White", "Pink", "Gold")]
    rows = [part(f"HOS-{at}", name) for at, name in enumerate(names)]
    bill(shop, "MANY", "Camry water pump B", JOBS["water pump"]["car"], [*rows, hours(WORK)])
    reply = pump(shop, PUMP, LABOR)
    assert "and 2 more" in named(reply)
    reply = tell(shop, "no", [leave_out("no")])
    assert "pink hose, gold hose" in named(reply)
    assert "red" not in named(reply)
    tell(shop, "looks good", [accept("looks good")])
    off = newest(shop).saved()["document"]["declined"]
    assert [one["description"] for one in off] == names


def test_a_yes_is_only_about_the_parts_that_were_shown(shop: Garage) -> None:
    names = [f"{name} hose" for name in ("Red", "Blue", "Green", "Black", "White", "Pink", "Gold")]
    rows = [part(f"HOS-{at}", name) for at, name in enumerate(names)]
    bill(shop, "MANY", "Camry water pump B", JOBS["water pump"]["car"], [*rows, hours(WORK)])
    pump(shop, PUMP, LABOR)
    tell(shop, "looks good", [accept("looks good")])
    off = newest(shop).saved()["document"]["declined"]
    assert [one["description"] for one in off] == names[:5]


def test_a_yes_to_the_quote_ends_it_and_the_customer_never_sees_it(shop: Garage) -> None:
    """The owner read the sentence, and said yes to the quote without the belt."""
    known = job(CAMRY, WORK, customer="Demo Customer")
    reply = start(shop, ASK, [known, add(PUMP, COOLANT, LABOR)])
    assert "drive belt" in named(reply)
    reply = tell(shop, "looks good", [accept("looks good")])
    assert also_had(reply) == ""
    pdf = export(newest(shop))
    assert "$699.60" in pdf
    assert "also had" not in pdf
    assert "belt" not in pdf


@pytest.mark.parametrize("no", ["no belt", "no belt needed"])
@pytest.mark.parametrize("is_first", [True, False])
def test_a_no_and_the_rates_in_one_message(shop: Garage, no: str, is_first: bool) -> None:
    leave_unset(shop, ["tax", "labor"])
    shop.history.clear()
    shop.name = "belt-and-rates"
    question = "Do you want the drive belt? What tax rate and labor rate should I use for the job?"
    shop.say(ASK, [job(CAMRY, WORK), add(PUMP, COOLANT, LABOR)], question, chat=shop.name)
    said = f"{no}, tax is 6%, labor rate 120"
    calls = [rate("tax", "tax is 6%"), rate("labor", "labor rate 120")]
    off = leave_out(no, "Drive belt")
    reply = tell(shop, said, [off, *calls] if is_first else [*calls, off])
    assert SHORT in reply
    assert also_had(reply) == ""


ADD_BELT = "Do you want me to add the drive belt?"


def asked(shop: Garage, question: str) -> None:
    """A finished quote without the belt, and this question above it."""
    shop.history.clear()
    shop.name = "chat-asked"
    calls = [job(CAMRY, WORK, customer="Demo Customer"), add(PUMP, COOLANT, LABOR)]
    reply = shop.say(f"{ASK} for Demo Customer", calls[:1], calls[1:], question, chat=shop.name)
    assert SHORT in reply
    assert "drive belt" in named(reply)


@pytest.mark.parametrize("said", ["yes", "Yes please", "ok", "sure", "go ahead", "sounds good"])
@pytest.mark.parametrize(
    "question",
    [
        ADD_BELT,
        "Should I note that the customer waits?",
        f"Does the quote look right? {ADD_BELT}",
        "Is that a 2.5L?",
        "Are the hours right, and is it a 2.5L?",
    ],
)
def test_a_yes_to_another_question_accepts_no_quote(shop: Garage, question: str, said: str) -> None:
    asked(shop, question)
    seen: list[dict[str, Any]] = []
    reply = shop.say(said, [accept(said)], noting(seen, "Right."), chat=shop.name)
    assert "error" in seen[0]
    assert "drive belt" in named(reply), "nobody turned it down"
    assert newest(shop).saved()["document"]["needs_acceptance"] is True


@pytest.mark.parametrize(
    ("question", "said"),
    [
        (ADD_BELT, "The quote looks good"),
        (ADD_BELT, "looks good"),
        ("Do you accept this quote?", "yes"),
        ("Does the quote look right?", "Yes"),
        ("Are the hours right?", "yes"),
    ],
)
def test_a_yes_to_the_quote_still_counts(shop: Garage, question: str, said: str) -> None:
    asked(shop, question)
    tell(shop, said, [accept(said)])
    assert "needs_acceptance" not in newest(shop).saved()["document"]


# --- Nothing similar ----------------------------------------------------------------------


@pytest.mark.parametrize("lines_first", [True, False])
def test_nothing_similar_is_said_once(shop: Garage, lines_first: bool) -> None:
    """By code, so that the owner knows why everything is asked. Not on every reply.

    The model never says it here, so where it stands in the reply is open. No later reply that
    only shows the quote may store that it was said: showing a quote changes nothing.
    """
    work = "Replace alternator"
    known, lines = job(OUTBACK, work), add(new("part", "Alternator"), labor(work))
    replies = [start(shop, "Alternator on a 2010 Outback", [known, *([lines] * lines_first)])]
    if not lines_first:
        replies.append(tell(shop, "A new one", [lines]))
    cost = "the alternator costs me $180"
    replies.append(tell(shop, cost, [price("L1", cost)]))
    set_hours: Call = ("set_hours", {"line": "L2", "words": "1.5 hours"})
    replies.append(tell(shop, "1.5 hours", [set_hours]))
    replies.append(tell(shop, "Show it", [SHOW]))
    said = ["nothing similar" in reply.casefold() for reply in replies]
    assert sum(said) == 1, said
    assert any(said[: 1 if lines_first else 2]), "right away"
    assert "**Total $429.30**" in replies[-1]


def test_nothing_similar_is_not_said_when_there_is_a_job(shop: Garage) -> None:
    """Guard. Also when that job has nothing more to name."""
    reply = pump(shop, PUMP, COOLANT, BELT, LABOR)
    assert "nothing similar" not in reply.casefold()
    assert also_had(reply) == ""


# --- The tool, and 0.11.0 -----------------------------------------------------------------


def test_the_tool_takes_names_and_the_owners_words() -> None:
    schema = SCHEMAS["leave_out"]["input_schema"]
    assert set(schema["properties"]) == {"items", "words"}


def test_a_quote_with_a_no_opens_in_0_11_0(shop: Garage) -> None:
    assert "drive belt" in named(pump(shop, PUMP, COOLANT, LABOR))
    tell(shop, "no belt", [leave_out("no belt", "Drive belt")])
    tell(shop, "looks good", [accept("looks good")])
    quote = newest(shop)
    old = as_0_11_0_reads_it(quote.saved()["document"])
    assert quote.send("POST", "/calculate", old)["totals"]["total"] == "699.60"
    # What 0.11.0 doesn't know is gone after a visit there. Then the app may say it again.
    quote.replace_document(old)
    assert SHORT in tell(shop, "Show it", [SHOW])
