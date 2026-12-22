"""Whether the user's words about a number fit the line it is going on (ADR-0039)."""

from decimal import Decimal

import pytest

from estimator.tools.meant import same_item, wrong_line, wrong_meaning
from estimator.tools.stated import numbers, stated_hours, stated_price
from estimator.workspace.documents import Entry

PRICED = {"Gasket kit"}
KIT = "Clutch kit with release bearing"
PARTS = [KIT, "Pilot bearing", "Flywheel", "Flywheel bolts", "Front brake pads"]
PARTS += ["Rear brake pads"]
WORK = ["Replace clutch", "Front brake job"]


def entry(name: str) -> Entry:
    if name in WORK:
        return Entry(line_id=name, kind="labour", description=name, taxable=True)
    price = Decimal(5) if name in PRICED else None
    return Entry(line_id=name, kind="part", description=name, unit_price=price, taxable=True)


def fits(said: str, words: str, target: str) -> bool:
    lines = [entry(name) for name in (*PARTS, *PRICED, *WORK)]
    (line,) = [each for each in lines if each.description == target]
    others = [each for each in lines if each is not line]
    car = "2015 Ford Mustang GT"
    if target in WORK:
        return wrong_line(stated_hours(words, [said])[2], line, others, car) is None
    _, _, each, about = stated_price(words, [said], target)
    return wrong_line(about, line, others, car, each=each) is None


@pytest.mark.parametrize(
    ("said", "words", "target"),
    [
        ("The clutch kit is $450", "$450", KIT),
        ("$450 for the clutch", "$450", KIT),
        (
            "The kit costs $450",
            "$450",
            KIT,
        ),  # the gasket kit already has a price
        ("The flywheel is $300", "$300", "Flywheel"),
        ("Flywheel bolts cost me $30", "$30", "Flywheel bolts"),
        ("It costs me $40", "$40", "Flywheel"),
        ("The flywheel is worn. It costs me $300", "$300", "Flywheel"),
        (
            "The flywheel is here and the clutch kit costs me $450",
            "$450",
            KIT,
        ),
        ("The front and rear brake pads are $80 each", "$80 each", "Rear brake pads"),
        ("Clutch kit is $450 and use 10 hours", "10 hours", "Replace clutch"),
        ("Flywheel costs me $300, use 10 hours", "10 hours", "Replace clutch"),
        ("Clutch on a 2015 Mustang GT, 10 hours", "10 hours", "Replace clutch"),
        ("10 hours on the Mustang", "10 hours", "Replace clutch"),
        ("two hours", "two hours", "Front brake job"),
        ("I'd say 10 hours for the whole job", "10 hours", "Replace clutch"),
        ("bearing $22", "$22", "Pilot bearing"),  # not the kit that comes with one
        ("10 hours for the clutch and 2 hours for the brakes", "2 hours", "Front brake job"),
    ],
)
def test_words_that_fit(said: str, words: str, target: str) -> None:
    assert fits(said, words, target)


@pytest.mark.parametrize(
    ("said", "words", "target"),
    [
        ("The flywheel costs me $300", "$300", KIT),
        ("The flywheel is worn. It costs me $300", "$300", KIT),
        ("Flywheel bolts cost me $30", "$30", "Flywheel"),
        ("The flywheel is $300", "$300", "Flywheel bolts"),
        ("The brake pads cost me $80", "$80", "Front brake pads"),
        ("Flywheel and clutch kit cost me $900", "$900", KIT),
        ("Flywheel and clutch kit cost me $900", "$900", "Flywheel"),
        ("Clutch kit & flywheel cost me $900", "$900", KIT),
        ("The slave cylinder is $90", "$90", KIT),
        ("The brake job is $300", "$300", KIT),
        ("Use 10 hours for the clutch", "10 hours", "Front brake job"),
        ("10 hours for the clutch and 2 hours for the brakes", "10 hours", "Front brake job"),
        ("Clutch and front brakes, 10 hours", "10 hours", "Replace clutch"),
        ("10 hours for the exhaust", "10 hours", "Replace clutch"),
    ],
)
def test_words_about_something_else(said: str, words: str, target: str) -> None:
    assert not fits(said, words, target)


@pytest.mark.parametrize(
    ("said", "cost", "selling"),
    [
        ("It costs me $40", True, False),
        ("My cost is $40", True, False),
        ("$40 from the supplier", True, False),
        ("It is $40, that's my cost", True, False),
        ("Sell it at $40", False, True),
        ("Charge $40", False, True),
        ("The customer pays us. It is $40", True, True),
        ("$12 each, that's the selling price", False, True),
        ("It is $40", True, True),
    ],
)
def test_cost_and_selling_price_are_not_swapped(said: str, cost: bool, selling: bool) -> None:
    about = stated_price("$12 each" if "$12" in said else "$40", [said])[3]
    assert (wrong_meaning(about, "supplier_cost") is None) is cost
    assert (wrong_meaning(about, "selling_price") is None) is selling


def test_a_line_with_a_plain_name_takes_any_hours_but_a_rivals() -> None:
    labour = Entry(line_id="1", kind="labour", description="Labour", taxable=True)
    about = stated_hours("10 hours", ["10 hours for the clutch"])[2]
    assert wrong_line(about, labour, [entry("Flywheel")], "") is None
    assert "Replace clutch" in (wrong_line(about, labour, [entry("Replace clutch")], "") or "")


def test_a_record_must_be_the_item_it_is_used_for() -> None:
    record = (KIT, "QVX-30110", "")
    assert same_item("Clutch kit", *record)
    assert same_item("Release bearings", *record)
    assert same_item("Item qvx30110", *record)
    assert not same_item("Oil filter", *record)


def test_numbers_the_user_wrote() -> None:
    assert numbers(["Make it two", "4 plugs at $1,250.50"]) == {2, 4, Decimal("1250.50")}
