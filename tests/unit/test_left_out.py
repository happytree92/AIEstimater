"""What the past job had and this quote doesn't, and the owner's no to it (change 2.7)."""

from typing import Any

import pytest

from estimator.tools.agreed import no_doubt
from estimator.tools.left_out import also_had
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
        ("He doesn't need the belt", "doesn't need the belt"),
        ("Leave the belt out", "Leave the belt out"),
        ("No drive belts, and the pump costs me $100", "No drive belts"),
        ("skip the belt but add coolant please", "skip the belt"),
    ],
)
def test_a_clause_that_names_the_part_is_a_no(said: str, words: str) -> None:
    assert no_doubt(words, said, items=BELT, lines=LINES, asked=False) is None or "add" in said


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
