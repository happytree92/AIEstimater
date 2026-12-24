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
        ("Front pads", "Replace front pads and rotors", False),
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


@pytest.mark.parametrize(
    ("work", "row"),
    [
        ("Replace clutch", "Replace clutch and flywheel"),
        ("Replace alternator", "Replace alternator and drive belt"),
        ("Replace water pump", "Replace water pump and flush coolant"),
        ("Long tube headers", "Long tube headers, clutch and camshaft"),
        ("Clutch and flywheel", "Clutch, flywheel, camshaft"),
        ("Replace clutch", "Clutch, manual steering rack"),
        ("Replace clutch", "Clutch and manual transmission"),
        ("Clutch and flywheel", "Replace clutch"),
    ],
)
def test_the_hours_of_more_or_less_work_lend_nothing(work: str, row: str) -> None:
    """One labor row often covers a whole big job."""
    assert hours(work, billed("Invoice 12", (row, "146"))) is None
    assert hours(work, billed(row, ("Labor", "146"))) is None, "in the title"
    assert hours(row, billed("Invoice 12", (row, "146"))) == "146", "the very same works"


LOOK_ALIKE = (
    *("Front brakes", "Front calipers", "LF brake hose", "Bleed brakes", "Brake master cylinder"),
    *("Radiator", "Radiator hose", "Radiator cap", "Water pump", "Water pump gasket", "Thermostat"),
    *("Oil pan", "Oil pan gasket", "Oil change", "Valve cover gasket", "Valve cover gaskets"),
    *("Clutch", "Adjust clutch", "Clutch slave cylinder", "Transmission", "Transmission mount"),
    *("Rebuild transmission", "Transmission service", "Spark plug", "Spark plugs", "Test battery"),
    *("Battery", "LF strut", "Front struts", "Front strut mounts", "Rear struts", "Tie rod ends"),
    *("Left tie rod end", "Alternator", "Alternator belt", "Clutch and flywheel", "Rear axle seal"),
)


@pytest.mark.parametrize("work", LOOK_ALIKE)
def test_work_that_only_looks_alike_never_mixes(work: str) -> None:
    lent = [row for row in LOOK_ALIKE if hours(work, billed("Invoice 12", (row, "2")))]
    assert lent == [work]


def test_the_order_of_the_works_does_not_matter() -> None:
    job = billed("Invoice 12", ("Flywheel, clutch", "9"))
    assert hours("Replace clutch and flywheel", job) == "9"


@pytest.mark.parametrize(
    ("work", "row"),
    [
        ("Front brakes", "Front brakes - labor"),
        ("Front brakes", "Labor: front brakes"),
        ("Front brakes", "Front brakes (pads and rotors)"),
        ("Front brakes", "Front brakes: R&R pads, rotors"),
        ("Replace clutch", "Clutch - R&R"),
        ("Replace clutch", "Labor - replace clutch"),
        ("Clutch - slave cylinder", "Clutch - slave cylinder"),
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
        # A count that stands alone.
        ("Ignition coil", "Replace ignition coil (8)", False),
        ("Ignition coil", "Replace ignition coil, 2", False),
        ("Ignition coil", "Replace ignition coil - 2", False),
        ("Ignition coils", "Replace ignition coil (8)", True),
        ("Ignition coil", "Replace ignition coil (1)", True),
        # The end has to be the same, or named by neither.
        ("Front brakes", "Replace brakes", False),
        ("Brakes", "Replace front brakes", False),
        ("Calipers", "Front calipers", False),
        ("Brakes", "Replace brakes", True),
        # "Swap" and "work" say which work it is.
        ("Replace engine", "Engine swap", False),
        ("Replace engine", "Engine work", False),
        ("Replace engine", "Install engine", True),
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
        ("Replace clutch", "Clutch and front brakes", "Replace clutch", False),
        ("Clutch and front brakes", "Clutch and front brakes", "Replace clutch", True),
        ("Cam swap", "Cam swap, headers and clutch", "Cam swap labor", False),
        ("Cam swap, headers and clutch", "Cam swap, headers and clutch", "Mechanic rate", True),
        ("Clutch", "Clutch - adjust", "Clutch", False),
        ("Clutch fork", "Clutch fork", "Clutch and clutch fork", False),
        ("Replace clutch", "Clutch B", "Replace clutch", True),
        ("Replace clutch", "Job B", "Replace clutch", True),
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


def test_several_labor_rows_are_each_for_what_they_name() -> None:
    """And only if they name everything in the title. Otherwise nobody knows which has the rest."""
    title = "Cam swap, headers and clutch"
    rows = [("Cam swap", "20"), ("Install headers", "6"), ("Replace clutch", "8")]
    whole = billed(title, *rows)
    for work, taken in (("Cam swap", "20"), ("Headers", "6"), ("Clutch", "8")):
        assert hours(work, whole) == taken
        assert hours(work, billed(title, *rows[:2])) is None, "the clutch is in one of them"
        assert hours(work, billed(title, *rows, ("Mechanic rate", "3"))) is None, "for which?"
    assert hours(title, whole) is None, "no single row was for all of it"
    more = billed("Clutch", ("Replace clutch", "8"), ("Bleed brakes", "1"))
    assert hours("Clutch", more) == "8"


def test_two_rows_that_may_be_for_the_same_thing_lend_nothing() -> None:
    """The heads came off for the gaskets, so that job took 26 hours and neither 20 nor 6."""
    rows = ("R&R heads", "20"), ("Replace head gaskets", "6")
    for label in ("Head gaskets", "Invoice 12"):
        for work in ("Heads", "Head gaskets"):
            assert hours(work, billed(label, *rows)) is None, label
    both = billed("Clutch and clutch fork", ("Clutch", "8"), ("Clutch fork", "1"))
    assert hours("Clutch", both) == "8", "the title says that these are two things"


def test_a_shorter_name_is_the_same_thing_also_in_several_rows() -> None:
    job = billed("Left front CV axle and brakes", ("Replace axle", "2"), ("Brakes", "3"))
    assert hours("Left front CV axle", job) == "2"
    assert hours("Replace axle", job) is None


@pytest.mark.parametrize(
    ("item", "row", "expected"),
    [
        ("Diagnostic labor", "Transmission", None),
        ("Labor:Engine", "Transmission", None),
        ("Labor:Transmission", "Replace transmission", "2"),
        ("Transmission labor", "Labor", "2"),
        ("Mechanic rate", "Transmission", "2"),
    ],
)
def test_the_item_name_says_as_much_as_the_description(
    item: str, row: str, expected: str | None
) -> None:
    for label in ("Invoice 12", "Transmission"):
        assert hours("Transmission", billed(label, (row, "2"), item=item)) == expected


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


def test_no_part_says_what_a_labor_row_was_for() -> None:
    """The hours of a cam swap are not for its pulley, and those of a radiator are not known."""
    for name in ("Supercharger pulley", "Radiator"):
        job = billed("Invoice 1042", ("Mechanic rate", "3"), part=(name, "1"))
        assert hours(name, job) is None


@pytest.mark.parametrize(
    ("quantity", "amount"), [("0", "100.00"), ("-3", "-300.00"), ("3", "0.00"), ("3", "-300.00")]
)
def test_a_row_that_was_free_or_taken_back_lends_nothing(quantity: str, amount: str) -> None:
    line = {"item": "P-10", "description": "Water pump", "quantity": quantity, "amount": amount}
    for kind in ("hours", "part"):
        job = PastJob("Water pump", SEDAN, [line], [kind])
        assert hours("Water pump", job) is None
        assert price("Water pump", job) is None
        assert price("P-10", job) is None


def test_a_row_that_nobody_could_place_lends_nothing() -> None:
    """Also with its part number. Before rows had kinds, nobody was asked, so those still count."""
    pump = {"item": "P-10", "description": "Water pump", "quantity": "1", "amount": "142.00"}
    labor = {"item": "Labor", "description": "Labor", "quantity": "4", "amount": "480.00"}
    mixed = PastJob("Water pump", SEDAN, [pump, labor], ["unknown", "hours"])
    assert price("P-10", mixed) is None
    assert price("P-10", mixed._replace(before_kinds=True)) == "142.00"
    assert price("P-10", mixed._replace(kinds=["unknown", "unknown"])) is None
    assert price("Water pump", mixed._replace(before_kinds=True)) is None, "only by its number"


# --- Prices -------------------------------------------------------------------------------


def sold(name: str, count: str, amount: str, car: Car = SEDAN, item: str = "Part") -> PastJob:
    line = {"item": item, "description": name, "quantity": count, "amount": amount}
    return PastJob(f"{name} for {amount}", car, [line], ["part"])


def price(item: str, *jobs: PastJob, car: Car = SEDAN) -> str | None:
    found = last_charge(item, "Repair", car, jobs)
    return str(found.price) if found and found.price is not None else None


def test_hours_for_two_engines_are_not_mixed_either() -> None:
    four = billed("Pump", ("Replace water pump", "4"))
    six = billed("Pump", ("Replace water pump", "9"), car=V6)
    assert hours("Water pump", four, six, car=ANY) is None
    assert hours("Water pump", four, four, car=ANY) == "4"
    assert hours("Water pump", four, six) == "4"


def test_our_own_side_comes_first_across_all_jobs() -> None:
    left = billed("LF bearing", ("Replace LF wheel bearing", "1.3"))
    right = billed("RF bearing", ("Replace RF wheel bearing", "2.5"))
    assert hours("Left front wheel bearing", right, left) == "1.3"
    assert hours("Right front wheel bearing", right, left) == "2.5"
    assert hours("Left front wheel bearing", right) == "2.5", "if there is no other"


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


def test_a_material_billed_as_one_is_all_of_it() -> None:
    for item in ("Oil", "OIL-9"):
        job = sold("Engine oil", "1", "76.80", item=item)._replace(kinds=["material"])
        found = last_charge("Engine oil", "Oil change", SEDAN, [job])
        assert found is not None
        assert (found.price, found.one_set) == (Decimal("76.80"), True)
    quarts = sold("Engine oil", "8", "76.80")._replace(kinds=["material"])
    found = last_charge("Engine oil", "Oil change", SEDAN, [quarts])
    assert found is not None
    assert (found.price, found.one_set) == (Decimal("9.60"), False)


def test_an_item_can_say_that_the_customer_brought_the_part() -> None:
    assert price("Clutch kit", sold("Clutch kit", "1", "40.00", item="Customer supplied")) is None
    assert price("Clutch kit", sold("Clutch kit", "1", "640.00", item="Clutch kit")) == "640.00"
