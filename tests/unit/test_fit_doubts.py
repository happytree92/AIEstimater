"""When the app doubts that a part fits, and what settles it (change 2.7, part c)."""

from decimal import Decimal
from time import perf_counter
from typing import Any

import pytest

from estimator.tools.agreed import (
    FitAnswer,
    called,
    doubt,
    fit_answer,
    is_about_it,
    is_for_something_else,
    no_doubt,
    numbers_chosen,
    part_asked,
    says_no_more,
)
from estimator.tools.fit import Records, after_a_change, noted, numbers_on, why
from estimator.workspace.documents import Document, Entry
from estimator.workspace.similar import PastJob
from estimator.workspace.vehicle import Car, only_adds

GT = Car(year=2015, make="Ford", model="Mustang GT")
V8 = GT.model_copy(update={"engine": "5.0L"})
OLDER = GT.model_copy(update={"year": 2014})


def had(number: str, car: Car, kind: str = "part") -> PastJob:
    row = {"item": number, "description": "Bearing", "quantity": "1", "amount": "23.00"}
    return PastJob("Some job", car, [row], [kind])


def records(jobs: list[PastJob], *numbers: str, name: str = "Bearing") -> Records:
    return Records(jobs, numbers, name, None)


def part(**values: Any) -> Entry:
    known = {"line_id": "L1", "kind": "part", "description": "Bearing", "taxable": True}
    return Entry.model_validate(known | values)


def on(car: Car, line: Entry) -> Document:
    return Document(vehicle=car.text(), car=car, lines=(line,))


# --- What counts as the same vehicle ------------------------------------------------------


@pytest.mark.parametrize(
    ("old", "new", "same"),
    [
        (GT, GT, True),
        (GT, V8, True),
        (V8, V8.model_copy(update={"engine": "5.0"}), True),
        (V8.model_copy(update={"engine": "5.0L V8"}), V8, True),
        (GT.model_copy(update={"year": None}), GT, True),
        (V8, GT, False),  # otherwise the 5.0L becomes a 5.2L in two steps
        (GT, GT.model_copy(update={"year": None}), False),
        (GT, GT.model_copy(update={"model": "Mustang"}), False),
        (GT, OLDER, False),
        (V8, V8.model_copy(update={"engine": "5.2L"}), False),
        (GT, Car(year=2015, make="Ford", model="F-150"), False),
    ],
)
def test_only_a_filled_gap_is_no_change(old: Car, new: Car, same: bool) -> None:
    assert only_adds(old, new) is same


# --- Past jobs ------------------------------------------------------------------------------


def test_one_job_on_this_vehicle_is_enough() -> None:
    jobs = [had("PB-77", OLDER), had("PB-77", V8)]
    assert records(jobs, "pb-77").other_vehicle(GT) == ""
    assert "2014 Ford Mustang GT" in records(jobs[:1], "pb-77").other_vehicle(GT)
    assert records(jobs, "pb-78").other_vehicle(GT) == "", "no job had it"


def test_each_number_on_the_line_has_to_be_known_here() -> None:
    jobs = [had("PB-76", V8), had("PB-77", OLDER)]
    assert not records(jobs, "pb-76", "pb-77").was_on(GT)
    assert "2014" in records(jobs, "pb-76", "pb-77").other_vehicle(GT)


def test_a_job_without_a_vehicle_proves_nothing() -> None:
    assert "nobody entered" in records([had("PB-77", Car())], "pb-77").other_vehicle(GT)


# --- A change of the vehicle ------------------------------------------------------------------

PRICED = {"unit_price": "23.00", "code": "PB-77"}


def after(old: Car, new: Car, *jobs: PastJob, found: str = "", **values: Any) -> str:
    line = part(**values)
    known = records([*jobs], *numbers_on(line))
    return after_a_change(line, line, on(old, line), on(new, line), known, found)


def test_a_part_that_stays_was_picked_for_the_old_vehicle() -> None:
    assert "2015 Ford Mustang GT" in after(GT, OLDER, **PRICED)
    assert "2015" in after(GT, OLDER, catalogue_id="TEST-1")
    assert "2015" in after(GT, OLDER, code="PB-77"), "a number without a price"
    assert after(GT, OLDER) == "", "a name alone was picked for no vehicle"
    assert after(GT, V8, **PRICED) == ""


def test_back_on_the_first_vehicle_the_doubt_goes() -> None:
    concern = after(GT, OLDER, **PRICED)
    assert after(OLDER, GT.model_copy(update={"year": 2016}), concern=concern, **PRICED) == concern
    assert after(OLDER, GT, concern=concern, **PRICED) == ""


def test_a_job_on_the_new_vehicle_had_the_part() -> None:
    assert after(OLDER, GT, had("PB-77", V8), **PRICED) == ""


def test_the_engine_can_show_that_the_job_was_on_another_one() -> None:
    """While the engine wasn't known, the 5.0L could be the same car."""
    other = GT.model_copy(update={"engine": "5.2L"})
    assert "5.0L" in after(GT, other, had("PB-77", V8), **PRICED)
    assert after(GT, V8, had("PB-77", V8), **PRICED) == ""


def test_an_older_record_without_fields_is_compared_as_text() -> None:
    line = part(**PRICED)
    for vehicle, asks in (("", False), (GT.text(), False), ("2015 Mustang", True)):
        old = Document(vehicle=vehicle, lines=(line,))
        assert bool(after_a_change(line, line, old, on(GT, line), records([]), "")) is asks, vehicle


def test_the_words_of_others_stay_beside_the_apps_own() -> None:
    first = noted("Count the splines", "It comes from a job on another vehicle: A.")
    second = noted(first, "It was picked for another vehicle: B.")
    assert second == "It was picked for another vehicle: B.\nCount the splines"
    assert noted(second, "") == "Count the splines"
    line = part(concern=second, code="A-1", expected_code="A-2")
    assert why(line) == (
        "The reference has part number A-2. It was picked for another vehicle: B. "
        "Count the splines."
    )


# --- The owner's yes ----------------------------------------------------------------------


def test_a_yes_from_the_page_does_not_settle_the_fit() -> None:
    doc = on(GT, part(concern="Count the splines", quantity="1", **PRICED))
    doc = doc.model_copy(update={"tax_percent": Decimal(6)})
    with pytest.raises(ValueError, match="Line 1: check that this part fits"):
        doc.accept()
    settled = doc.accept(words="looks good").lines[0]
    assert not settled.needs_review(GT.text())
    assert settled.needs_review(OLDER.text())


LINES = {"L1": called("Pilot bearing"), "L2": called("Clutch kit")}


def said_of_the_fit(said: str) -> FitAnswer | None:
    return fit_answer(said, LINES, {"L1"})


@pytest.mark.parametrize(
    "said",
    ["it fits", "Yes, it fits.", "the pilot bearing fits", "they fit, thanks", "it will fit"],
)
def test_a_plain_yes_to_the_fit(said: str) -> None:
    answer = said_of_the_fit(said)
    assert answer
    assert answer.is_it or answer.fits == {"L1"}
    assert not answer.is_bare


def test_a_bare_yes_is_known_as_one() -> None:
    answer = said_of_the_fit("Yes")
    assert answer
    assert answer.is_bare
    assert not answer.is_it
    assert not answer.fits


@pytest.mark.parametrize(
    "said",
    [
        "If it has the 5.0, it fits",
        "Not sure. It fits the 2015",
        "the bearing is fine if the year matches",
        "the bearing is fine, but does the kit fit?",
        "it fits?",
        "it doesn't fit",
        "nothing fits",
    ],
)
def test_all_of_the_message_counts_for_the_fit(said: str) -> None:
    assert said_of_the_fit(said) is None


@pytest.mark.parametrize("said", ["the clutch kit fits", "the clutch kit is fine"])
def test_the_name_of_another_line_settles_nothing(said: str) -> None:
    answer = said_of_the_fit(said)
    assert answer
    assert not answer.fits
    assert not answer.is_it


def test_the_same_part_on_two_lines_has_one_name() -> None:
    """Otherwise no name could settle either of them. Two different bearings stay in doubt."""
    twice = {"L1": called("Pilot bearing", "PB-77"), "L2": called("Pilot bearing", "PB-77")}
    answer = fit_answer("the pilot bearing fits", twice, {"L1", "L2"})
    assert answer
    assert answer.fits == {"L1", "L2"}
    other = twice | {"L2": called("Pilot bearing", "PB-78")}
    answer = fit_answer("the pilot bearing fits", other, {"L1", "L2"})
    assert answer
    assert not answer.fits


LONG = 299
ROWS = (
    *("it fits fine ", "yes ", "no thanks ", "good ", "ok ", "the pilot bearing fits fine "),
    *("pilot ", "pilot bearing ", "the pilot, ", "pilot and ", "the ", "line 1 and ", "all parts "),
    *("sell the bearing at $30 ", "it is $30 ", "take the belt off ", "no belt ", "belt and "),
    *("looks good to me ", "no, looks good ", "please ", ".", "- ", "PB-77 ", "1,", "make it "),
    *("fits ", "the pilot bearing is fine too ", "they all fit ", "leave the belt out "),
)


@pytest.mark.parametrize("row", ROWS)
@pytest.mark.parametrize("end", ["", "x", "?", "fits"])
def test_a_long_message_takes_no_time(row: str, end: str) -> None:
    """One plain row of phrases can be split in many ways. It used to try them all."""
    said = (row * LONG)[: LONG - len(end)] + end
    long = (row * 9999)[:20_000] + end
    began = perf_counter()
    for text in (said, long):
        fit_answer(text, LINES, {"L1", "L2"})
        doubt(text, text)
        doubt(row, text, names={"pilot", "bearing"}, whole=False)
        no_doubt(row, text, items={"belt"}, lines={"pilot", "bearing"}, asked=True)
        is_for_something_else("Yes", text, names={"pilot"})
        is_about_it(text, names={"pilot"})
        says_no_more(text, names={"pilot"}, vehicle=set())
        part_asked(text + "?", LINES, {"L1", "L2"}, set())
        numbers_chosen(text, {"pilot"})
    assert perf_counter() - began < 1


def test_a_yes_to_the_fit_is_none_to_the_quote() -> None:
    assert doubt("Yes, it fits", "Yes, it fits")
    assert doubt("it fits", "it fits", names={"pilot", "bearing"}, whole=False)
    assert doubt("looks good", "looks good") is None
