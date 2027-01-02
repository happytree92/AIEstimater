"""Hours and part numbers from a page of repair information (ADR-0053)."""

import re

import pytest

from estimator.ingest.repair_page import Page, PageError, includes, name_words, read, twice
from estimator.workspace.extract import extract
from estimator.workspace.vehicle import Car
from tests.unit.repair_pages import CIVIC, CLUTCH, MUSTANG, PAGES, TRUCK, Sample, as_pdf


def opened(text: str, car: Car | None) -> Page:
    return read(extract(as_pdf(text), "repair")["pages"], car)


@pytest.mark.parametrize("name", PAGES)
def test_ten_pages_give_the_right_hours_and_parts(name: str) -> None:
    sample: Sample = PAGES[name]
    page = opened(sample.text, sample.car)
    hours = {row.name: str(row.hours) for row in page.rows if row.kind == "labour"}
    parts = {
        row.name: (row.code, str(row.quantity or "")) for row in page.rows if row.kind == "part"
    }
    fluids = {row.name: f"{row.quantity} {row.unit}" for row in page.rows if row.kind == "material"}
    assert (hours, parts, fluids) == (sample.hours, sample.parts, sample.fluids)
    # Every number stands on the page as it is.
    for row in page.rows:
        for value in (row.hours, row.quantity):
            assert value is None or re.search(rf"(?<![\d.]){re.escape(str(value))}", sample.text)


def test_there_are_ten() -> None:
    assert len(PAGES) == 10


@pytest.mark.parametrize("name", PAGES)
@pytest.mark.parametrize("wrong", ["year", "engine", "model", "make"])
def test_a_page_for_another_vehicle_gives_nothing(name: str, wrong: str) -> None:
    car = PAGES[name].car
    other = {"year": 1998, "engine": "6.7L", "model": "Ranger", "make": "Nissan"}[wrong]
    try:
        page = opened(PAGES[name].text, car.model_copy(update={wrong: other}))
    except PageError:
        return
    # Only a page that names no engine anywhere can pass with another one.
    assert wrong == "engine"
    assert not re.search(r"\d\.\d ?L\b", PAGES[name].text), page


def test_the_owner_hears_which_vehicle_it_is() -> None:
    with pytest.raises(PageError, match=r"is for 2015 Ford Mustang GT V8-5\.0L, not for 2012 Chev"):
        opened(CLUTCH.text, TRUCK)


@pytest.mark.parametrize(
    ("car", "text", "why"),
    [
        (None, CLUTCH.text, "Enter the year, make and model"),
        (MUSTANG.model_copy(update={"year": None}), CLUTCH.text, "Enter the year, make and model"),
        (MUSTANG.model_copy(update={"engine": ""}), CLUTCH.text, "Enter the engine size"),
        (MUSTANG, "", "has no text"),
        (MUSTANG, "Labor\nClutch, replace   4.6", "doesn't name a vehicle"),
        (CIVIC, "2010 Honda Civic 1.8L\nTighten it well.", "No hours, parts or fluids"),
    ],
)
def test_it_says_why_a_page_is_of_no_use(car: Car | None, text: str, why: str) -> None:
    with pytest.raises(PageError, match=why):
        opened(text, car)


@pytest.mark.parametrize(
    "rows",
    [
        "Labor                 A      B\nClutch, replace     4.6    3.4",  # which one?
        "Labor            Warranty\nClutch, replace       3.4",
        "Labor\nClutch, replace     460",
        "Parts\nClutch kit    QVX-11111    QVX-22222",
    ],
)
def test_a_row_that_could_mean_two_things_is_left_to_the_owner(rows: str) -> None:
    page = opened(f"2015 Ford Mustang GT 5.0L\n{rows}\nLabor\nFlywheel, replace   5.1", MUSTANG)
    assert [row.name for row in page.rows] == ["Flywheel, replace"]
    assert page.unread == 1


def test_included_hours_are_seen() -> None:
    rows = opened(CLUTCH.text, MUSTANG).rows
    assert includes(rows[0], "R&I transmission")
    assert not includes(rows[0], "Replace clutch master cylinder")
    assert twice(rows, [0, 2]) == (0, 2)
    assert twice(rows, [0, 3]) is None
    timing = PAGES["a wrapped list of what is included"]
    chain = opened(timing.text, timing.car).rows
    assert twice(chain, [0, 1]) == (0, 1)
    assert twice(chain, [0, 2]) == (0, 2)


def test_the_same_work_has_the_same_words() -> None:
    assert name_words("Clutch assembly, replace") == name_words("Replace clutch")
    assert name_words("Replace clutch master cylinder") != name_words("Replace clutch")
    assert name_words("Bleed clutch") != name_words("Replace clutch")


def test_one_time_use_is_kept() -> None:
    once = {row.name for row in opened(CLUTCH.text, MUSTANG).rows if row.once}
    assert once == {"Flywheel bolt", "Pressure plate bolts"}


def test_no_price_is_taken() -> None:
    assert not [row for row in opened(CLUTCH.text, MUSTANG).rows if "$" in row.words]


@pytest.mark.parametrize("dash", ["-", "\u2013", " \u2013 ", " to "])
def test_a_range_of_years_in_any_form(dash: str) -> None:
    rows = "\nLabor Times\nClutch assembly, replace      4.6\n"
    for top in (f"2015{dash}2017 Ford Mustang 5.0L", f"Ford Mustang 5.0L 2015{dash}2017"):
        assert len(opened(top + rows, MUSTANG).rows) == 1
    labelled = f"Year: 2015{dash}2017   Make: Ford   Model: Mustang   Engine: 5.0L"
    assert len(opened(labelled + rows, MUSTANG).rows) == 1


V6_V8 = """2015 Ford F-150
Labor Times
V6
Water pump, replace           3.1
V8
Water pump, replace           4.2
Brakes
Front pads, replace           1.1
"""
WHEELS = """2015 Ford F-150
Labor Times
Clutch, replace
2WD                           6.1
4WD                           7.4
2WD
Transfer case, replace        2.5
"""


def test_rows_for_some_cars_only_say_so() -> None:
    def hours(text: str, engine: str) -> dict[str, str]:
        page = opened(text, Car(year=2015, make="Ford", model="F-150", engine=engine))
        return {row.name: str(row.hours) for row in page.rows}

    assert hours(V6_V8, "5.0L V8")["Water pump, replace"] == "4.2"
    assert "3.1" not in hours(V6_V8, "5.0L V8").values()
    unsure = hours(V6_V8, "5.0L")
    assert unsure["Water pump, replace (V6)"] == "3.1"
    assert unsure["Water pump, replace (V8)"] == "4.2"
    assert hours(WHEELS, "5.0L") == {
        "Clutch, replace, 2WD": "6.1",
        "Clutch, replace, 4WD": "7.4",
        "Transfer case, replace (2WD)": "2.5",
    }
