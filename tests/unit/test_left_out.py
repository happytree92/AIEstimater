"""What the past job had and this quote doesn't, and the owner's no to it (change 2.7)."""

from collections.abc import Sequence
from typing import Any

import pytest

from estimator.tools.agreed import no_doubt
from estimator.tools.left_out import (
    AlsoHad,
    NotNamedError,
    PastPart,
    also_had,
    work_on_record,
)
from estimator.tools.left_out import turned_down as turned_down_parts
from estimator.tools.render import ALSO_HAD
from estimator.workspace.documents import Document
from estimator.workspace.similar import PastJob
from estimator.workspace.vehicle import Car

CAMRY = Car(year=2012, make="Toyota", model="Camry")


def row(item: str, description: str, amount: str = "10.00") -> dict[str, Any]:
    return {"item": item, "description": description, "quantity": "1", "amount": amount}


def past(*parts: dict[str, Any], car: Car = CAMRY, work: str = "water pump") -> PastJob:
    labor = row("Labor", f"Replace {work}")
    return PastJob(f"Camry {work}", car, [*parts, labor], ["part"] * len(parts) + ["hours"])


def quote(*lines: tuple[str, str, str], **values: Any) -> Document:
    made = [
        {"line_id": f"L{at}", "kind": kind, "code": code, "description": name, "taxable": True}
        for at, (kind, code, name) in enumerate(lines, 1)
    ]
    known = {"brief": "Water pump", "vehicle": CAMRY.text(), "car": CAMRY}
    return Document.model_validate(known | {"needs_acceptance": True, "lines": made} | values)


PUMP = ("part", "WPM-233", "Water pump")
WORK = ("labour", "", "Replace water pump")


def names(doc: Document, *jobs: PastJob) -> list[str]:
    had = also_had(doc, jobs)
    return had.names() if had else []


@pytest.mark.parametrize(
    ("described", "line", "is_there"),
    [
        (("SBT-88", "Drive belt"), "Belt", True),
        (("SBT-88", "Drive belt"), "Serpentine belt SBT-88", True),
        (("SBT-88", "SBT-88"), "Drive belt (SBT-88)", True),
        (("SBT-88", "Drive belt"), "Tensioner for SBT-88 drive belt", False),
        (("SBT-88", "Drive belt"), "Belt clips for SBT-88", False),
        (("SBT-88", "Drive belt"), "Drive belt tensioner", False),
        (("SBT-88", "Drive belt"), "Timing belt", False),
        (("SBT-88", "Drive belt"), "Bolt, SBT-88", False),  # the number, for something else
        (("", "Front brake pads"), "Rear brake pads", False),
        (("", "Front brake pads"), "Brake pads", True),
        (("", "O2"), "o2", True),
        # F3. One name has every word of the other, or they are two parts.
        (("", "Valve cover gasket"), "Timing cover gasket", False),
        (("", "Valve cover gasket"), "Valve cover gasket set", True),
        (("", "Valve cover gasket"), "Gasket, valve cover", True),
        (("", "Upper radiator hose"), "Radiator hose, molded", False),
        (("", "Headlight bulb H7"), "Headlight bulb H4", False),
        (("", "Headlight bulb H7"), "Headlight bulb", True),
        (("", "Engine oil 5W-30"), "Engine oil 0W-20", False),
        (("", "Oil filter"), "Oil filter housing", False),
    ],
)
def test_the_number_or_the_name_says_whether_it_is_there(
    described: tuple[str, str], line: str, is_there: bool
) -> None:
    doc = quote(PUMP, ("part", "", line), WORK)
    assert (names(doc, past(row(*described))) == []) is is_there


def test_work_is_no_part() -> None:
    doc = quote(PUMP, WORK, ("service", "", "Drive belt"))
    assert names(doc, past(row("SBT-88", "Drive belt"))) == ["Drive belt"]


def test_an_amount_or_a_phone_number_in_a_name_is_left_out() -> None:
    phone = "-".join(["555", "010", "4477"])
    (name,) = names(quote(PUMP, WORK), past(row("", f"Drive belt $46.00 core, call {phone}")))
    assert name.startswith("Drive belt core")
    assert "46" not in name
    assert phone not in name


@pytest.mark.parametrize(
    ("description", "amount", "shown"),
    [
        ("Drive belt 46.00", "46.00", "Drive belt"),
        ("Drive belt 46", "46.00", "Drive belt"),
        ("Drive belt @ 46", "92.00", "Drive belt"),
        ("Drive belt at 46", "92.00", "Drive belt"),
        ("Drive belt 46 ea", "92.00", "Drive belt"),
        ("Drive belt 46 each", "92.00", "Drive belt"),
        ("Drive belt, 46 dollars", "92.00", "Drive belt"),
        ("Drive belt 46 bucks", "92.00", "Drive belt"),
        ("Drive belt 46 USD", "92.00", "Drive belt"),
        ("Drive belt 1,046.00", "92.00", "Drive belt"),
        ("Drive belt USD 46", "92.00", "Drive belt"),
        ("46.00", "46.00", "A part without a name"),
        # Numbers that are no price stay.
        ("Example part 1", "10.00", "Example part 1"),
        ("Engine oil 5W-30", "30.00", "Engine oil 5W-30"),
        ("Drive belt SBT-88", "88.00", "Drive belt SBT-88"),
        ("Hose for the 5.0L", "5.00", "Hose for the 5.0L"),
        ("1.25 inch hose", "10.00", "1.25 inch hose"),
        ("Hose 010", "10.00", "Hose 010"),
    ],
)
def test_a_price_without_a_sign_is_left_out_of_a_name(
    description: str, amount: str, shown: str
) -> None:
    """F7. The name goes to the AI, and below the quote. No price may."""
    assert names(quote(PUMP, WORK), past(row("", description, amount))) == [shown]


def test_the_price_of_one_of_several_is_left_out_too() -> None:
    several = row("", "Spark plug 12", "48.00") | {"quantity": "4"}
    assert names(quote(PUMP, WORK), past(several)) == ["Spark plug"]


@pytest.mark.parametrize(
    ("title", "rows", "is_known"),
    [
        ("Water pump", ["Replace water pump"], True),
        ("Water pump", ["Replace water pump", "Bleed the coolant"], True),
        ("Invoice 12", ["Replace water pump", "Rotate tires"], True),
        ("Water pump", ["Labor", "Labor"], True),
        ("Water pump and drive belt", ["Labor"], True),
        ("Invoice 12", ["Rotate tires", "Replace alternator"], False),
        ("Oil pan", ["Replace oil pan"], False),
    ],
)
def test_a_job_with_several_labor_rows_is_on_record(
    title: str, rows: list[str], is_known: bool
) -> None:
    """F8. It lends no hours, as nobody knows which row holds what. "Nothing similar" is untrue."""
    job = PastJob(title, CAMRY, [row("Labor", text) for text in rows], ["hours"] * len(rows))
    assert work_on_record(quote(WORK), [job]).is_known is is_known
    other = job._replace(car=Car(year=2012, make="Honda", model="Accord"))
    assert not work_on_record(quote(WORK), [other]).is_known


def test_different_engines_name_nothing() -> None:
    """The quote doesn't say which engine it has, and the past jobs had different ones."""
    jobs = [
        past(row("SBT-88", "Drive belt"), car=CAMRY.model_copy(update={"engine": engine}))
        for engine in ("2.5L", "3.5L")
    ]
    assert names(quote(PUMP, WORK), jobs[0]) == ["Drive belt"]
    assert names(quote(PUMP, WORK), *jobs) == []


def test_each_work_has_its_own_past_job() -> None:
    """Once nothing of the first one is left, the second one is named."""
    jobs = [
        past(row("SBT-88", "Drive belt")),
        past(row("GSK-1", "Pan gasket"), work="oil pan"),
    ]
    works = (WORK, ("labour", "", "Replace oil pan"))
    assert names(quote(PUMP, *works), *jobs) == ["Drive belt"]
    assert names(quote(PUMP, ("part", "", "Drive belt"), *works), *jobs) == ["Pan gasket"]


BELT, LINES = {"drive", "belt"}, {"water", "pump"}


@pytest.mark.parametrize(
    ("said", "words"),
    [
        ("No belt", "No belt"),
        ("no belt, thanks", "no belt"),
        ("no belt needed", "no belt needed"),
        ("He doesn't need the belt", "doesn't need the belt"),
        ("Leave the belt out", "Leave the belt out"),
        ("No drive belts, and the pump costs me $100", "No drive belts"),
        ("skip the belt but add coolant please", "skip the belt"),
        ("Skip the belt. Add one gallon of coolant", "Skip the belt"),
        ("take the belt off", "take the belt off"),
        ("Take off the belt please", "Take off the belt"),
        ("remove the belt from the quote", "remove the belt from the quote"),
        ("drop the belt", "drop the belt"),
    ],
)
def test_a_clause_that_names_the_part_is_a_no(said: str, words: str) -> None:
    assert no_doubt(words, said, items=BELT, lines=LINES, asked=False) is None


@pytest.mark.parametrize("said", ["no", "Nope.", "No, just the pump", "skip it", "no thanks"])
def test_a_no_without_a_name_needs_the_question(said: str) -> None:
    assert no_doubt(said, said, items=BELT, lines=LINES, asked=True) is None
    assert no_doubt(said, said, items=BELT, lines=LINES, asked=False) is not None


@pytest.mark.parametrize(
    ("said", "words"),
    [
        ("Add the belt", "Add the belt"),
        ("no, add the belt", "no"),
        ("No, just the belt", "No, just the belt"),
        ("no belt?", "no belt"),
        ("No belt. Actually, add it", "No belt"),
        ("skip the belt but add it back tomorrow", "skip the belt"),
        ("skip the belt. Wait, add the belt", "skip the belt"),
        ("skip the belt. No, add belt and coolant", "skip the belt"),
        ("take 10% off the belt", "off the belt"),
        ("take the belt off?", "take the belt off"),
        ("don't take the belt off", "take the belt off"),
        ("don't drop the belt", "drop the belt"),
        ("there is no belt on the quote", "no belt"),
        ("don't forget the belt", "don't forget the belt"),
        ("don't skip the belt", "skip the belt"),
        ("don't leave the belt out", "leave the belt out"),
        ("no belt tensioner", "no belt"),
        ("no problem", "no"),
        ("yes", "yes"),
        ("the belt", "the belt"),
        ("Show it", "no belt"),
    ],
)
def test_anything_else_keeps_the_part_named(said: str, words: str) -> None:
    assert no_doubt(words, said, items=BELT, lines=LINES, asked=True) is not None


# --- Which parts a no is about (F4) ----------------------------------------------------------

BELTS = ("Drive belt", "Timing belt", "Engine coolant", "Thermostat")
SAID = f"Camry water pump {ALSO_HAD} {', '.join(BELTS)}. Say which to add."


def turned_down(
    said: str, *items: str, words: str = "", reply: str = SAID, parts: Sequence[str] = BELTS
) -> list[str]:
    """The parts that the owner's words leave out, or nothing if the app has to ask."""
    had = AlsoHad("Camry water pump", [PastPart(name, name, "") for name in parts])
    return [
        part.name
        for part in turned_down_parts(
            had, items, words or said, said, reply, on_quote={"water", "pump"}
        )
    ]


@pytest.mark.parametrize(
    ("said", "items", "expected"),
    [
        ("no thermostat", ["Thermostat"], ["Thermostat"]),
        ("no thermostat", [], ["Thermostat"]),
        ("no thermostat", ["Thermostat", "Engine coolant"], ["Thermostat"]),
        ("no drive belt", ["Drive belt", "Timing belt"], ["Drive belt"]),
        ("no drive belt or coolant", [*BELTS], ["Drive belt", "Engine coolant"]),
        ("no belts", ["Drive belt", "Timing belt"], ["Drive belt", "Timing belt"]),
        ("no", [], [*BELTS]),
        ("no, just the pump", [], [*BELTS]),
        ("no", ["Thermostat"], ["Thermostat"]),
    ],
)
def test_only_what_the_owner_named_is_left_out(
    said: str, items: list[str], expected: list[str]
) -> None:
    assert turned_down(said, *items) == expected


@pytest.mark.parametrize(
    ("said", "items"),
    [
        ("no belt", ["Drive belt"]),  # which of the two?
        ("no thermostat", ["Engine coolant"]),
        ("no engine", ["Engine coolant"]),  # a word of it, and not the part
    ],
)
def test_a_no_to_another_part_is_asked(said: str, items: list[str]) -> None:
    with pytest.raises(NotNamedError):
        turned_down(said, *items)


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("Do you want the thermostat?", ["Thermostat"]),
        ("Should I add the drive belt and the coolant?", ["Drive belt", "Engine coolant"]),
        ("Do you want me to add any of these?", [*BELTS]),
    ],
)
def test_a_no_alone_answers_the_question(question: str, expected: list[str]) -> None:
    assert turned_down("no", *BELTS, reply=f"{question}\n\n{SAID}") == expected


@pytest.mark.parametrize(
    "question",
    [
        "Should I leave the thermostat off?",  # then a no wants it
        "Should I skip the thermostat?",
        "Is it for the 2.5L?",
        "Do you want a discount on it?",
        "Should I add the drive belt? What is your labor rate?",
    ],
)
def test_a_no_to_another_question_keeps_the_parts_named(question: str) -> None:
    with pytest.raises(NotNamedError):
        turned_down("no", reply=f"{question}\n\n{SAID}")


def test_a_part_that_was_only_counted_is_named_next() -> None:
    """The reply names five and says "and 2 more". A no is about the five."""
    parts = [f"{name} hose" for name in ("Red", "Blue", "Green", "Black", "White", "Pink", "Gold")]
    reply = f"A job {ALSO_HAD} {', '.join(parts[:5])} and 2 more. Say which to add."
    assert turned_down("no", reply=reply, parts=parts) == parts[:5]
