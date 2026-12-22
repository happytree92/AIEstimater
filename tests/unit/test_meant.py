"""Whether the user's words about a number fit the line it is going on (ADR-0039)."""

from decimal import Decimal

import pytest

from estimator.tools.meant import same_item, wrong_line, wrong_meaning
from estimator.tools.stated import numbers, stated_hours, stated_price, times_said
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
        ("The front and rear brake pads are $80 each", "$80 each", "Front brake pads"),
        ("Flywheel: $300\nClutch kit: $450", "$450", KIT),
        ("Flywheel: $300 each\nPilot bearing: $20 each", "$300 each", "Flywheel"),
        ("10 hours for the clutch\n2 hours for the brakes", "10 hours", "Replace clutch"),
        ("10 hours for the clutch\n2 hours for the brakes", "2 hours", "Front brake job"),
        ("10 hours for the clutch, and order the parts", "10 hours", "Replace clutch"),
        ("The LUK clutch kit is $450", "$450", KIT),
        ("The OEM clutch is $450", "$450", KIT),
        ("I figure it's 10 hours", "10 hours", "Replace clutch"),
        ("LUK clutch kit, $450", "$450", KIT),
        ("The clutch kit costs me $450 and the flywheel is on order", "$450", KIT),
        ("10 hours for the clutch and the customer is waiting", "10 hours", "Replace clutch"),
        ("Probably about 10 hours", "10 hours", "Replace clutch"),
        ("10 hours for the clutch replacement", "10 hours", "Replace clutch"),
        ("10 hours for this car", "10 hours", "Replace clutch"),
        ("10 hours for the clutch and flywheel", "10 hours", "Replace clutch"),
        ("10 hours for the clutch and let me know", "10 hours", "Replace clutch"),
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
        ("10 hours for the clutch and brakes", "10 hours", "Replace clutch"),
        ("10 hours for the clutch, brakes", "10 hours", "Replace clutch"),
        ("$900 total covers it. $450 for the clutch kit, flywheel", "$450", KIT),
        ("Flywheel: $300 each\nPilot bearing: $20 each", "$300 each", "Pilot bearing"),
        ("The clutch cable costs me $45", "$45", KIT),
        ("The slave cylinder and clutch kit cost me $900", "$900", KIT),
        ("10 hours for the clutch and exhaust", "10 hours", "Replace clutch"),
        ("$1,200 for the clutch replacement", "$1,200", KIT),
        ("The clutch kit and labour is $900", "$900", KIT),
        ("The clutch job is $900", "$900", KIT),
        ("The clutch kit is $900, that's with the flywheel", "$900", KIT),
        ("10 hours for the clutch and exhaust should do it", "10 hours", "Replace clutch"),
        ("The slave cylinder, hose, and clutch kit cost me $900", "$900", KIT),
        ("The flywheel is here and the pilot bearings are $80 each", "$80 each", "Flywheel"),
        ("The clutch kit cable is $45", "$45", KIT),
        ("The bolts for the flywheel cost me $30", "$30", "Pilot bearing"),
        ("The flywheel shim is $30", "$30", "Flywheel"),
        ("The shims for the flywheel cost me $30", "$30", "Flywheel"),
        ("The wheel bearing is $40", "$40", "Pilot bearing"),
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
        ("I pay $40", True, False),
        ("The customer will pay $40", False, True),
        ("It is $40, that's my cost", True, False),
        ("Sell it at $40", False, True),
        ("Charge $40", False, True),
        ("The customer pays us. It is $40", True, True),
        ("$12 each, that's the selling price", False, True),
        ("The dealer charges me $40 for the flywheel", True, False),
        ("They charge me $40", True, False),
        ("The cost to the customer is $40", False, True),
        ("The alignment costs $40", False, False),
        ("Shop supplies cost $40", False, False),
        ("They charge $40", False, False),
        ("The machine shop charges $40 to resurface it", False, False),
        ("We charge $40", False, True),
        ("It costs me $40 for this customer", True, False),
        ("The customer is paying me $40", False, True),
        ("It is $40", True, True),
    ],
)
def test_cost_and_selling_price_are_not_swapped(said: str, cost: bool, selling: bool) -> None:
    about = stated_price("$12 each" if "$12" in said else "$40", [said])[3]
    assert (wrong_meaning(about, "supplier_cost") is None) is cost
    assert (wrong_meaning(about, "selling_price") is None) is selling


@pytest.mark.parametrize(
    ("answer", "meaning"),
    [("my cost", "supplier_cost"), ("cost", "supplier_cost"), ("selling price", "selling_price")],
)
def test_an_answer_settles_what_a_price_was(answer: str, meaning: str) -> None:
    about = stated_price("$40", ["The alignment costs $40", answer])[3]
    for tried in ("supplier_cost", "selling_price"):
        assert (wrong_meaning(about, tried) is None) is (tried == meaning)


@pytest.mark.parametrize(
    ("later", "meaning"),
    [
        (["2015 Mustang GT", "my cost"], "supplier_cost"),
        (["10 hours", "my cost"], "supplier_cost"),
        (["what the shop pays"], "supplier_cost"),
        (["what the customer pays"], "selling_price"),
        (["The customer is paying by card"], None),
        (["The customer is paying by card", "my cost"], "supplier_cost"),
        (["my cost", "sorry, selling price"], "selling_price"),
        (["How much will it cost?"], None),
        (["how much does the customer pay"], None),
        (["No, that's not my cost"], None),
        (["what I'm paying"], "supplier_cost"),
        (["the shop's cost"], "supplier_cost"),
        (["the customer's price"], "selling_price"),
    ],
)
def test_other_messages_do_not_hide_the_answer(later: list[str], meaning: str | None) -> None:
    about = stated_price("$450", ["Clutch kit costs $450, need a clutch job", *later])[3]
    for tried in ("supplier_cost", "selling_price"):
        assert (wrong_meaning(about, tried) is None) is (tried == meaning)


@pytest.mark.parametrize(
    ("again", "meaning"),
    [("my cost is $40", "supplier_cost"), ("sell it at $40", "selling_price")],
)
def test_the_wording_a_refusal_asks_for_is_accepted(again: str, meaning: str) -> None:
    said = ["The bearing costs $40", "10 hours", again]
    about = stated_price("$40", said)[3]
    assert wrong_meaning(about, meaning) is None
    assert wrong_line(about, entry("Pilot bearing"), [entry("Flywheel")], "") is None


def test_a_bare_number_always_gets_through() -> None:
    """The way out when the user's word for a part is not the quote's."""
    line = entry("Refrigerant")
    about = stated_price("$30", ["The freon is $30"])[3]
    assert "just the number" in (wrong_line(about, line, [], "") or "")
    about = stated_price("$30", ["The freon is $30", "$30"])[3]
    assert wrong_line(about, line, [], "") is None


def test_a_line_with_a_plain_name_takes_any_hours_but_a_rivals() -> None:
    labour = Entry(line_id="1", kind="labour", description="Labour", taxable=True)
    about = stated_hours("10 hours", ["10 hours for the clutch"])[2]
    assert wrong_line(about, labour, [entry("Flywheel")], "") is None
    assert "Replace clutch" in (wrong_line(about, labour, [entry("Replace clutch")], "") or "")


def test_a_part_and_the_work_on_it_are_told_apart() -> None:
    tires = entry("Tires")
    fitting = entry("Tire installation").model_copy(update={"kind": "service"})
    for said, line, other in (
        ("The tires are $150 each", tires, fitting),
        ("The tire installation is $40 each", fitting, tires),
    ):
        _, _, each, about = stated_price(said.split(" ", 3)[-1], [said], line.description)
        assert wrong_line(about, line, [other], "", each=each) is None
        assert wrong_line(about, other, [line], "", each=each) is not None


def test_the_quote_shows_everything_the_hours_were_for() -> None:
    said = ["10 hours for the clutch and flywheel"]
    assert stated_hours("10 hours", said)[1] == "10 hours for the clutch and flywheel"
    said = ["10 hours for the clutch and 2 hours for the brakes"]
    assert stated_hours("10 hours", said)[1] == "10 hours for the clutch"


def test_a_number_counts_once_for_each_time_it_was_stated() -> None:
    assert times_said("$40", ["$40", "$40"]) == 2
    assert times_said("$900", ["The flywheel and clutch kit cost me $900", "$900"]) == 1
    assert times_said("$40", ["$400", "$40"]) == 1


def test_a_record_must_be_the_item_it_is_used_for() -> None:
    record = (KIT, "QVX-30110", "")
    assert same_item("Clutch kit", *record)
    assert same_item("Release bearings", *record)
    assert same_item("Item qvx30110", *record)
    assert not same_item("Oil filter", *record)


def test_numbers_the_user_wrote() -> None:
    assert numbers(["Make it two", "4 plugs at $1,250.50"]) == {2, 4, Decimal("1250.50")}
    assert numbers(["a pair of rotors and a dozen bolts"]) == {2, 12}
