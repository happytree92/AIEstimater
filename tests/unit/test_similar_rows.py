"""What a past labor row was really for (ADR-0042). Invented data only.

Shops write the same row in many ways: "Clutch - adjust", "Labor:Brakes", or a bare "Replace
axle" under a title that says which. Each case here once gave the hours of other work.
"""

from decimal import Decimal

import pytest

from estimator.workspace.similar import Likely, PastJob, last_charge, likely_hours
from estimator.workspace.vehicle import Car

SEDAN = Car(year=2012, make="Toyota", model="Camry", engine="2.5L")
V6 = SEDAN.model_copy(update={"engine": "3.5L"})
ANY = SEDAN.model_copy(update={"engine": ""})


def billed(
    label: str,
    *rows: tuple[str, str],
    car: Car = SEDAN,
    item: str = "Labor",
    part: tuple[str, str] | None = None,
) -> PastJob:
    """A job with these labor rows and their hours, and maybe one part and how many."""
    lines = [
        {"item": item, "description": text, "quantity": hours, "amount": "100.00"}
        for text, hours in rows
    ]
    kinds = ["hours"] * len(rows)
    if part:
        name, count = part
        lines.append({"item": "P-1", "description": name, "quantity": count, "amount": "90.00"})
        kinds.append("part")
    return PastJob(label, car, lines, kinds)


def ask(work: str, *jobs: PastJob, car: Car = SEDAN) -> Likely | None:
    (likely,) = likely_hours([work], work, car, jobs)
    return likely


def hours(work: str, *jobs: PastJob, car: Car = SEDAN) -> str | None:
    likely = ask(work, *jobs, car=car)
    return str(likely.hours) if likely else None


@pytest.mark.parametrize(
    ("work", "row", "same"),
    [
        ("Front brakes", "Replace front calipers", False),
        ("Front pads and rotors", "Front calipers", False),
        ("Front calipers", "Replace front pads and rotors", False),
        ("Front calipers", "Front brakes", False),
        ("LF brake caliper", "Replace LF caliper", True),
        # More or less of the brakes. "Brakes" doesn't say.
        ("Front pads and rotors", "Replace front pads", False),
        ("Front rotors", "Replace front pads", False),
        ("Front pads", "Replace front pads and rotors", True),
        ("Front pads and rotors", "Front brake job", True),
    ],
)
def test_calipers_are_not_brakes_and_pads_are_not_rotors(work: str, row: str, same: bool) -> None:
    assert (hours(work, billed("Invoice 12", (row, "2"))) is not None) is same


@pytest.mark.parametrize(
    ("work", "row"),
    [
        ("Replace clutch", "Clutch - adjust"),
        ("Replace clutch", "Clutch \N{EN DASH} adjusted"),
        ("Replace clutch", "Clutch, adjust"),
        ("Replace clutch", "Clutch (inspect)"),
        ("Replace clutch", "Clutch - slave cylinder"),
        ("Replace clutch", "Clutch: slave cylinder, bleed"),
        ("Replace clutch", "Clutch and flywheel - inspect"),
        ("Replace transmission", "Transmission - fluid service"),
        ("Replace transmission", "Transmission, fluid service"),
        ("Replace transmission", "Transmission, drain and fill"),
        ("Brakes", "Brakes: bleed"),
        ("Brakes", "Brakes, flush fluid"),
        ("Water pump", "Water pump, diagnosis"),
        ("Engine", "Engine - rebuilt heads"),
    ],
)
def test_other_work_on_the_same_part_lends_nothing(work: str, row: str) -> None:
    assert hours(work, billed("Invoice 12", (row, "0.5"))) is None
    assert hours(work, billed(row, ("Labor", "0.5"))) is None, "in the title"


def test_the_item_can_name_the_other_work() -> None:
    row = ("Water pump", "1")
    assert hours("Water pump", billed("Invoice 12", row, item="Labor:Diagnostic")) is None
    for usual in ("Labor", "Service", "Shop repairs"):
        assert hours("Water pump", billed("Invoice 12", row, item=usual)) == "1", usual


@pytest.mark.parametrize(
    ("work", "row"),
    [
        ("Front brakes", "Front brakes - labor"),
        ("Front brakes", "Labor: front brakes"),
        ("Front brakes", "Front brakes (pads and rotors)"),
        ("Front brakes", "Front brakes: R&R pads, rotors"),
        ("Replace clutch", "Clutch - R&R"),
        ("Replace clutch", "Labor - replace clutch"),
        ("Replace water pump", "Replace water pump and flush coolant"),  # replaced, and more
        ("Clutch slave cylinder", "Clutch - slave cylinder"),
        ("Clutch - slave cylinder", "Clutch - slave cylinder"),
        ("Adjust clutch", "Clutch - adjust"),
    ],
)
def test_the_same_work_written_another_way_still_counts(work: str, row: str) -> None:
    assert hours(work, billed("Invoice 12", (row, "2"))) == "2"


def test_an_item_name_alone_still_names_the_brakes() -> None:
    assert hours("Brakes", billed("Invoice 12", ("Labor", "2"), item="Labor:Brakes")) == "2"


# --- One side, or both --------------------------------------------------------------------

LEFT, RIGHT = "Replace LF wheel bearing", "Replace RF wheel bearing"


def test_left_and_right_are_never_added_up() -> None:
    job = billed("Front wheel bearings", (LEFT, "1.8"), (RIGHT, "1.8"))
    for work in ("LF wheel bearing", "RF wheel bearing", "Front wheel bearing"):
        assert hours(work, job) == "1.8", work
    lines = ["Replace RF wheel bearing", "Replace LF wheel bearing", "Wheel bearing, LF"]
    uneven = billed("Bearings", (LEFT, "1.8"), (RIGHT, "2.4"))
    found = [row and str(row.hours) for row in likely_hours(lines, "Bearings", SEDAN, [uneven])]
    assert found == ["2.4", "1.8", None]
    assert hours("Front wheel bearing", uneven) is None, "nobody said which side"


@pytest.mark.parametrize(
    ("work", "row", "same"),
    [
        ("Front wheel bearing", "Front wheel bearings", False),
        ("Front wheel bearings", "Front wheel bearing", False),
        ("LF control arm bushings", "Front control arm bushings", False),
        ("Ignition coil", "Replace ignition coils", False),
        ("Front wheel bearings", "Replace front wheel bearings", True),
        ("Front wheel bearings", "Left and right front wheel bearing", True),
        ("Front brake job", "Replace front brakes", True),
        ("Front brake job", "Replace LF pads", False),
    ],
)
def test_one_is_not_several(work: str, row: str, same: bool) -> None:
    assert (hours(work, billed("Invoice 12", (row, "2"))) is not None) is same


def test_the_title_and_the_parts_say_that_a_row_was_for_both_sides() -> None:
    row = ("Replace wheel bearing", "3.6")
    for job in (
        billed("Front wheel bearings", row),
        billed("LF and RF wheel bearing", row),
        billed("Invoice 12", row, part=("Front wheel bearing", "2")),
    ):
        assert hours("Front wheel bearing", job) is None, job.label
        assert hours("Front wheel bearings", job) == "3.6", job.label


# --- The closest vehicle ------------------------------------------------------------------


def test_another_engine_counts_only_if_there_is_no_other_job() -> None:
    def pump(taken: str, car: Car) -> PastJob:
        return billed(f"Pump {taken}", ("Replace water pump", taken), car=car)

    older = SEDAN.model_copy(update={"year": 2010})
    older_v6 = V6.model_copy(update={"year": 2010})
    others = [pump("9", V6), pump("8", older_v6), pump("7", V6)]
    assert hours("Water pump", *others, pump("4", SEDAN)) == "4"
    assert hours("Water pump", *others, pump("4", older)) == "4", "another year is no other engine"
    assert hours("Water pump", *others, pump("4", ANY)) == "4", "nobody said that it differs"
    assert hours("Water pump", *others) == "8"
    assert hours("Water pump", pump("4", SEDAN), pump("5", older), pump("6", SEDAN)) == "5"


# --- A terse row under a title ------------------------------------------------------------


@pytest.mark.parametrize(
    ("work", "title", "row", "same"),
    [
        ("Left front CV axle", "Left front CV axle", "Replace axle", True),
        ("Replace axle", "Left front CV axle", "Replace axle", False),
        ("A/C compressor", "A/C compressor", "Replace compressor", True),
        ("AC compressor", "A/C compressor", "Replace compressor", True),
        ("Wheel bearing", "Wheel bearing", "Replace hub, left front", False),
        ("Replace transmission", "Transmission service", "Transmission", False),
        ("Rear brakes", "Brake adjustment", "Rear brakes", False),
        # Two works in the title, and one of them says more than the row.
        ("Replace transmission", "Transmission service and tires", "Transmission", False),
        ("Replace clutch", "Clutch and front brakes", "Replace clutch", True),
        ("Replace clutch", "Clutch B", "Replace clutch", True),
    ],
)
def test_the_title_says_what_a_terse_row_was_for(
    work: str, title: str, row: str, same: bool
) -> None:
    assert (hours(work, billed(title, (row, "2"))) is not None) is same


@pytest.mark.parametrize(
    "title",
    [
        "2-front-brakes-2012-camry-invoice",
        "2. Front brakes",
        "1042_front_brakes",
        "#7 front brakes",
    ],
)
def test_a_number_in_front_of_a_title_is_no_word(title: str) -> None:
    assert hours("Front brakes", billed(title, ("Labor", "2"))) == "2"


def test_a_row_that_says_more_than_the_work_is_named() -> None:
    """The hours are for more work. The owner can only see that if the quote says it."""

    def named(work: str, *jobs: PastJob) -> list[str]:
        likely = ask(work, *jobs)
        assert likely is not None, work
        return likely.rows

    both = billed("Clutch", ("Replace clutch and flywheel", "9"))
    assert named("Replace clutch", both) == ["Replace clutch and flywheel"]
    assert named("Replace clutch and flywheel", both) == [""]
    assert named("Replace clutch", billed("Clutch", ("R&R clutch", "8"))) == [""]
    assert named("Clutch", both, billed("Clutch", ("Labor", "7"))) == [
        "",
        "Replace clutch and flywheel",
    ]
    pads = billed("Brakes", ("Replace front pads and rotors", "2"))
    assert named("Front pads", pads) == ["Replace front pads and rotors"]
    two = billed("Clutch", ("Replace clutch and flywheel", "8"), ("Replace clutch and bleed", "1"))
    assert named("Replace clutch", two) == ["Replace clutch and flywheel; Replace clutch and bleed"]


# --- A labor row that says nothing --------------------------------------------------------

RATES = ("Mechanic rate", "Technician rate", "Shop rate", "Labor rate", "Hourly rate")


@pytest.mark.parametrize("item", RATES)
def test_the_name_of_a_rate_is_no_work(item: str) -> None:
    """Some shops bill all labor as one item, and often write nothing beside it."""
    job = billed("2012 Camry water pump", ("", "4"), item=item)
    assert hours("Water pump", job) == "4"
    assert hours(item, job) is None
    assert hours("Water pump", billed("2012 Camry water pump", (item, "4"), item=item)) == "4"
    assert hours("Water pump", billed("Invoice 1042", (f"{item} - water pump", "4"))) == "4"
    radiator = billed("Invoice 1042", ("", "3"), item=item, part=("Radiator", "1"))
    assert hours("Radiator", radiator) == "3"


def with_parts(job: PastJob, *names: str) -> PastJob:
    """The job with these parts too, the dearest first."""
    lines = [
        {"item": f"P-{n}", "description": name, "quantity": "1", "amount": f"{900 - n}.00"}
        for n, name in enumerate(names)
    ]
    return job._replace(lines=[*job.lines, *lines], kinds=[*job.kinds, *["part"] * len(names)])


def test_the_dearest_part_speaks_only_for_a_small_job_with_one_labor_row() -> None:
    small = ("Supercharger pulley", "Belt", "Bolt", "Seal", "Gasket")
    one = billed("Invoice 1042", ("", "3"), item="Mechanic rate")
    assert hours("Supercharger pulley", with_parts(one, *small)) == "3"
    assert hours("Supercharger pulley", with_parts(one, *small, "Camshaft")) is None, "a big job"
    for other in ("", "Replace radiator"):
        two = billed("Invoice 1042", ("", "3"), (other, "2"), item="Mechanic rate")
        assert hours("Supercharger pulley", with_parts(two, *small)) is None, "which row was it?"
    # A title that names the work still speaks for a job of any size.
    cam = billed("Cam swap", ("", "40"), item="Mechanic rate")
    assert hours("Replace cam", with_parts(cam, *small, "Camshaft")) == "40"


# --- Prices -------------------------------------------------------------------------------


def sold(name: str, count: str, amount: str, car: Car = SEDAN, item: str = "Part") -> PastJob:
    line = {"item": item, "description": name, "quantity": count, "amount": amount}
    return PastJob(f"{name} for {amount}", car, [line], ["part"])


def price(item: str, *jobs: PastJob, car: Car = SEDAN) -> str | None:
    found = last_charge(item, "Repair", car, jobs)
    return str(found.price) if found and found.price is not None else None


def test_a_name_that_fits_parts_for_two_engines_has_no_price() -> None:
    four, six = sold("Water pump", "1", "142.00"), sold("Water pump", "1", "268.00", V6)
    older = sold("Water pump", "1", "131.00", SEDAN.model_copy(update={"year": 2010}))
    assert price("Water pump", four, six, car=ANY) is None
    assert price("Water pump", six, older, car=ANY) is None, "whatever the year"
    assert price("Water pump", four, older, car=ANY) == "142.00"
    assert price("Water pump", six, car=ANY) == "268.00"
    assert price("Water pump", four, six) == "142.00"
    assert price("Water pump", four, six, car=V6) == "268.00"


def test_the_price_of_a_set_says_so() -> None:
    whole = sold("Spark plugs", "1", "96.00", item="SPK-9")
    for item in ("Spark plugs", "SPK-9"):
        found = last_charge(item, "Tune-up", SEDAN, [whole])
        assert found is not None
        assert (found.price, found.one_set) == (Decimal("96.00"), True)
    assert price("Spark plug", whole) is None, "one plug is not the set"
    each = sold("Spark plugs", "4", "48.00", item="SPK-9")
    found = last_charge("Spark plug", "Tune-up", SEDAN, [each])
    assert found is not None
    assert (found.price, found.one_set) == (Decimal("12.00"), False)
    # The number finds a newer charge, and that one was for a set.
    assert price("Spark plug", whole, each) is None
