"""More about which past job may lend its hours or price (ADR-0042). Invented data only.

`test_similar.py` has the main cases. These are the ones where a loose rule would give too few
or too many hours, or the price of another part.
"""

from decimal import Decimal

import pytest

from estimator.workspace.similar import PastJob, last_charge, likely_hours, same_part
from estimator.workspace.vehicle import Car, without

TRUCK = Car(year=2016, make="Ford", model="F-150", engine="5.0L")
OLDER = TRUCK.model_copy(update={"year": 2011})
V6 = TRUCK.model_copy(update={"engine": "3.5L"})


def past(label: str, *rows: tuple[str, str, str, str], car: Car = TRUCK) -> PastJob:
    """A job with these part rows and no labor."""
    lines = [
        {"item": item, "description": name, "quantity": count, "amount": amount}
        for item, name, count, amount in rows
    ]
    return PastJob(label, car, lines, ["part"] * len(rows))


def labor(title: str, row: str, car: Car = TRUCK, *parts: str) -> PastJob:
    """A job with three hours in one row, and with these parts, the dearest first."""
    job = past(title, *(("P-100", part, "1", f"{90 - n}.00") for n, part in enumerate(parts)))
    line = {"item": "Labor", "description": row, "quantity": "3", "amount": "300.00"}
    return PastJob(title, car, [*job.lines, line], [*job.kinds, "hours"])


def gets(work: str, job: PastJob) -> bool:
    (likely,) = likely_hours([work], work, job.car, [job])
    return likely is not None


@pytest.mark.parametrize(
    ("work", "row", "expected"),
    [
        # Both sides take longer than one.
        ("Front wheel bearings", "Replace LF wheel bearing", False),
        ("Left and right axle seal", "Replace left axle seal", False),
        ("Left front strut", "Replace front struts", False),
        ("Left front strut", "Replace RF strut", True),
        ("LF caliper", "Replace LF caliper", True),
        ("Front brakes", "Replace LF caliper", False),
        # More work than the past job did, and less.
        ("Replace clutch and flywheel", "Replace clutch", False),
        ("Replace clutch and flywheel", "Clutch, flywheel", True),
        ("Replace clutch", "Replace clutch and flywheel", True),
        ("Remove clutch", "Replace clutch", False),
        ("Rebuild and reinstall engine", "Replace engine", False),
        ("Front brakes", "Front and rear brakes", False),
        ("Front and rear brakes", "Brakes", False),
        ("Front and rear brakes", "Brakes, front and rear", True),
        # Ways to write the same.
        ("Remove and reinstall transmission", "R & R trans-axle", False),
        ("Remove and reinstall transmission", "R & R gear box", True),
        ("Clutch on the '16 Ford F150 5.0", "clutch", True),
        ("Clutch, manual transmission", "Clutch", True),
        ("Clutch - customer is in a hurry", "Clutch", False),
    ],
)
def test_more_or_less_work_is_not_the_same_work(work: str, row: str, expected: bool) -> None:
    assert gets(work, labor("Invoice 12", row)) is expected


def test_a_plain_labor_row_goes_by_the_title_and_then_by_the_dearest_part() -> None:
    assert gets("Replace clutch", labor("2016 F150 clutch, invoice 1042", "Labor"))
    assert not gets("Replace clutch", labor("Clutch and front brakes", "Labor"))
    assert not gets("Replace radiator", labor("Water pump", "Labor", TRUCK, "Radiator"))
    assert gets("Replace radiator", labor("Invoice_7", "Labor", TRUCK, "Radiator", "Thermostat"))
    assert not gets("Thermostat", labor("Invoice_7", "Labor", TRUCK, "Radiator", "Thermostat"))
    assert not gets("Replace clutch", labor("Clutch", "Bleed the hydraulics"))


def test_a_part_that_is_named_like_the_vehicle_stays_a_part() -> None:
    hybrid = Car(year=2012, make="Toyota", model="Camry Hybrid")
    assert not gets("Replace hybrid battery", labor("Battery", "Replace battery", hybrid))
    turbo = Car(year=2015, make="Ford", model="Focus", engine="2.0 turbo")
    assert gets("Replace turbo", labor("Turbo", "Replace turbocharger", turbo))
    assert not gets("Replace turbo hose", labor("Hose", "Replace hose", turbo))


@pytest.mark.parametrize(
    ("text", "car", "expected"),
    [
        (
            "2016 Ford F150 V8 clutch",
            Car(year=2016, make="Ford", model="F-150", engine="V8"),
            "clutch",
        ),
        (
            "'16 f 150 XLT clutch 5.0 L",
            Car(year=2016, make="Ford", model="F-150 XLT 5.0"),
            "clutch",
        ),
        (
            "08 Chevy Silverado clutch",
            Car(year=2008, make="Chevrolet", model="Silverado"),
            "clutch",
        ),
        ("08 clutch", Car(year=2008, make="Chevrolet", model="Silverado"), "08 clutch"),
        ("clutch", Car(make="Ford", model="F-250 --"), "clutch"),
    ],
)
def test_the_words_of_the_vehicle_are_left_out(text: str, car: Car, expected: str) -> None:
    assert " ".join(without(text, car).split()) == expected


def test_the_closest_year_names_the_part() -> None:
    """A newer job on another year may have had another part."""
    other = past("Belt", ("SB-1", "Drive belt", "1", "41.00"), car=OLDER)
    same = past("Belt", ("SB-2", "Drive belt", "1", "46.00"))
    for jobs, price in (([other, same], "46.00"), ([other], "41.00")):
        found = last_charge("Drive belt", "Belt", TRUCK, jobs)
        assert found is not None
        assert str(found.price) == price
        assert found.car == jobs[-1].car, "so that the quote can say what differs"


def test_a_part_for_another_engine_needs_its_number() -> None:
    other = past("Belt", ("SB-1", "Drive belt", "1", "41.00"), car=V6)
    assert last_charge("Drive belt", "Belt", TRUCK, [other]) is None
    found = last_charge("Drive belt SB-1", "Belt", TRUCK, [other])
    assert found is not None
    assert (found.price, found.car) == (Decimal("41.00"), None)


def test_left_and_right_are_two_parts_with_two_prices() -> None:
    job = past("Axle", ("AX-1", "Left axle", "1", "210.00"))
    assert last_charge("Right axle", "Axle", TRUCK, [job]) is None
    assert last_charge("Axle", "Axle", TRUCK, [job]) is None
    assert last_charge("LH axle", "Axle", TRUCK, [job]) is not None


@pytest.mark.parametrize(
    ("item", "expected"),
    [
        ("SB-1", True),
        ("Belt (sb-1)", True),
        ("SB-12 belt", False),
        ("Oil filter SB-1", False),  # the number of another part
        ("Belt", False),
    ],
)
def test_a_number_counts_whole_and_not_against_the_name(item: str, expected: bool) -> None:
    assert same_part(item, "SB-1", "Drive belt") is expected
    assert not same_part("2016 belt", "2016", "Drive belt"), "that is a year"
