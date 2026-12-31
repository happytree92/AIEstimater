"""Which past job a suggested value may come from (ADR-0042, change 2.5b). Invented data only.

Code picks, never the AI. A value that is missing costs one question. A value from another kind
of job can cost the shop money, so more than half of the cases here must get nothing.
"""

import json
from decimal import Decimal
from pathlib import Path
from statistics import median

import pytest
from hypothesis import given
from hypothesis import strategies as st

from estimator.workspace.similar import (
    Likely,
    PastJob,
    PastJobs,
    last_charge,
    likely_hours,
    same_work,
)
from estimator.workspace.vehicle import Car

type Row = tuple[str, str, str, str, str]  # item, description, quantity, amount, kind


def past(label: str, car: Car, *rows: Row) -> PastJob:
    """An approved job with the rows of its invoice, and what the owner said each one is."""
    lines = [
        {"item": item, "description": description, "quantity": quantity, "amount": amount}
        for item, description, quantity, amount, _ in rows
    ]
    return PastJob(label=label, car=car, lines=lines, kinds=[row[4] for row in rows])


def car(year: int | None, make: str, model: str, engine: str = "") -> Car:
    return Car(year=year, make=make, model=model, engine=engine)


DATA = json.loads((Path(__file__).parents[1] / "fixtures" / "past_jobs.json").read_text())
RECORDS: dict[str, PastJob] = {
    job["name"]: past(job["label"], Car.model_validate(job["car"] or {}), *job["billed"])
    for job in DATA["jobs"]
}
# The newest job comes first, as the database gives them.
JOBS = list(RECORDS.values())[::-1]
# The three jobs of the live conversations, and a head gasket job with plugs, oil and a belt.
FEW = [RECORDS[name] for name in ("head gaskets", "water pump", "front brakes", "clutch")]

MUSTANG = car(2015, "Ford", "Mustang GT", "5.0L")
F150 = car(2016, "Ford", "F-150", "5.0L")
F250 = car(2016, "Ford", "F-250", "6.2L")
CAMRY = car(2012, "Toyota", "Camry")
SILVERADO = car(2008, "Chevy", "Silverado 1500", "5.3L")
OUTBACK = car(2010, "Subaru", "Outback")
CIVIC = car(2016, "Honda", "Civic", "2.0L")
WRANGLER = car(2012, "Jeep", "Wrangler", "3.6L")


def hours(work: str, vehicle: Car, jobs: list[PastJob]) -> Likely | None:
    """For a quote with this work and one labor line that says the same."""
    (likely,) = likely_hours([work], work, vehicle, jobs)
    return likely


def names(jobs: list[PastJob]) -> list[str]:
    """What the fixture calls these jobs."""
    return [next(name for name, record in RECORDS.items() if record is job) for job in jobs]


# --- One piece of work against every past job --------------------------------------------

GETS = [
    ("Replace clutch", MUSTANG, "clutch", "11"),
    ("R&R clutch", MUSTANG, "clutch", "11"),
    ("Clutch, manual transmission", MUSTANG, "clutch", "11"),
    ("Need a clutch in a 2015 Mustang GT", MUSTANG, "clutch", "11"),
    ("Head gaskets", MUSTANG, "head gaskets", "22"),
    ("Remove and replace oil pan gasket", MUSTANG, "oil pan", "6"),
    ("Front pads and rotors", F150, "front brakes", "2.5"),
    ("Front brakes", F150, "front brakes", "2.5"),
    ("Replace front brake pads and rotors", F150, "front brakes", "2.5"),
    ("Rear pads & rotors", F150, "rear brakes", "2.2"),
    ("Front brakes", F250, "F-250 brakes", "3.4"),
    ("Water pump replacement", CAMRY, "water pump", "4"),
    ("Front wheel bearing", OUTBACK, "wheel bearing", "2.1"),
    # The titles say "alt" and "trans". The shared table knows both (`workspace/terms.py`).
    ("Replace alternator and drive belt", CAMRY, "alternator", "1.8"),
    ("Replace transmission", SILVERADO, "transmission", "8.5"),
]
NOTHING = [
    # Billed on a job for something else.
    ("Replace drive belt", MUSTANG),
    ("Replace drive belt", CAMRY),  # one labor row names it, behind the alternator
    ("Replace alternator", CAMRY),  # and that row was for the belt as well
    ("Front pads", F150),  # those 2.5 hours were for the rotors too
    ("Brakes", F150),
    ("Replace radiator", WRANGLER),  # only a part has this name, and no labor row or title
    ("Replace spark plugs", MUSTANG),
    ("Replace pilot bearing", MUSTANG),
    ("Coolant flush", CAMRY),
    # One word is the same, and the work is another.
    ("Oil change", MUSTANG),  # an oil pan gasket took 6 hours
    ("Replace clutch", CIVIC),  # a slave cylinder took 1.5 hours, an adjustment 0.5
    ("Replace clutch pedal", MUSTANG),
    ("Replace water pump pulley", CAMRY),
    ("Replace radiator hose", WRANGLER),
    ("Replace transmission mount", SILVERADO),
    ("Replace front brake hose", F150),
    ("Rebuild engine", MUSTANG),
    # The same thing, and more or less work.
    ("Adjust clutch", MUSTANG),
    ("Rebuild transmission", SILVERADO),
    ("Transmission service", SILVERADO),
    ("Front and rear brakes", F150),
    ("Rebuild engine and replace water pump", CAMRY),
    # The other end of the car.
    ("Rear wheel bearing", OUTBACK),
    # Another vehicle, whatever the label says.
    ("Front brakes", MUSTANG),
    ("Front brakes", car(2016, "Ford", "Explorer")),
    ("Replace clutch", car(2015, "Chevrolet", "Camaro SS")),
    ("Replace clutch", car(2015, "Ford", "")),
    ("Replace alternator", OUTBACK),
    # Nothing like it at all.
    ("Wheel alignment", F150),
    ("Labor", MUSTANG),
]


@pytest.mark.parametrize(("work", "vehicle", "job", "expected"), GETS)
def test_similar_work_gets_the_hours_of_that_job(
    work: str, vehicle: Car, job: str, expected: str
) -> None:
    likely = hours(work, vehicle, JOBS)
    assert likely is not None
    assert (likely.hours, names(likely.source), likely.agree) == (Decimal(expected), [job], 1)


@pytest.mark.parametrize(("work", "vehicle"), NOTHING)
def test_other_work_gets_nothing(work: str, vehicle: Car) -> None:
    assert hours(work, vehicle, JOBS) is None


def test_more_than_half_of_the_cases_get_nothing() -> None:
    assert len(NOTHING) > len(GETS)
    assert len(NOTHING) + len(GETS) >= 25
    assert len(JOBS) >= 12


def test_the_riskiest_point_of_the_design() -> None:
    """A head gasket job has a row for plugs, oil and a belt. Its 22 hours are for none of them."""
    for vehicle in (MUSTANG, F150, CAMRY):
        for work in ("Drive belt", "Oil change", "Spark plugs", "4 spark plugs"):
            assert hours(work, vehicle, FEW) is None, work
    for work, vehicle, expected in (
        ("front pads and rotors", F150, "2.5"),
        ("front brakes", F150, "2.5"),
        ("clutch, manual transmission", MUSTANG, "11"),
    ):
        likely = hours(work, vehicle, FEW)
        assert likely is not None, work
        assert likely.hours == Decimal(expected)


def test_a_job_without_marked_hours_has_none_to_give() -> None:
    """The owner never said that its labor row counts hours. It could be a price."""
    assert hours("Replace starter", MUSTANG, JOBS) is None
    marked = RECORDS["starter"]._replace(kinds=["part", "hours"])
    likely = hours("Replace starter", MUSTANG, [marked])
    assert likely is not None, "only the mark was missing"
    assert likely.hours == Decimal("1.2")


def test_zero_hours_are_no_hours() -> None:
    """A quote can hold a row for work that nobody has priced yet."""
    free = past("Clutch", MUSTANG, ("Labor", "Replace clutch", "0", "0.00", "hours"))
    assert hours("Replace clutch", MUSTANG, [free]) is None


# --- Front and rear -----------------------------------------------------------------------


def test_brakes_without_an_end_are_not_guessed() -> None:
    """The front took 2.5 hours and the rear 2.2. Nobody said which end this is."""
    assert hours("Brakes", F150, JOBS) is None
    assert hours("Brakes", F150, FEW) is None, "also with only one of them on record"


def test_the_work_says_which_end_when_the_line_does_not() -> None:
    for work, expected in (("Front brakes", "2.5"), ("Rear brakes", "2.2")):
        (likely,) = likely_hours(["Replace pads and rotors"], work, F150, JOBS)
        assert likely is not None
        assert likely.hours == Decimal(expected), work


def test_an_end_named_only_on_a_part_still_counts() -> None:
    parts: Row = ("BPD-1", "Frt brake pads", "1", "80.00", "part")
    job = past("Brake job, 2016 F150", F150, parts, ("Labor", "Labor", "2", "240.00", "hours"))
    assert hours("Rear brakes", F150, [job]) is None
    assert hours("Front brakes", F150, [job]) is not None


# --- Several labor lines on one quote -----------------------------------------------------


def line_by_line(
    lines: list[str], work: str, vehicle: Car, jobs: list[PastJob]
) -> list[Decimal | None]:
    return [likely and likely.hours for likely in likely_hours(lines, work, vehicle, jobs)]


@pytest.mark.parametrize(
    "lines",
    [
        ["Replace clutch", "Clutch"],
        ["Replace clutch", "Labor"],  # a line that says nothing goes by the work of the quote
        ["Shop labour", "R&R clutch"],
    ],
)
def test_the_hours_of_one_row_go_on_one_line(lines: list[str]) -> None:
    assert line_by_line(lines, "Replace clutch", MUSTANG, FEW) == [Decimal(11), None]


def test_each_line_gets_the_hours_of_its_own_job() -> None:
    clutch = past("Clutch", MUSTANG, ("Labor", "Replace clutch", "11", "1320.00", "hours"))
    brakes = past("Brakes", MUSTANG, ("Labor", "Replace front brakes", "1.5", "180.00", "hours"))
    lines = ["Front brakes", "Replace clutch", "Bleed clutch"]
    expected = [Decimal("1.5"), Decimal(11), None]
    assert line_by_line(lines, "Clutch and front brakes", MUSTANG, [clutch, brakes]) == expected


def test_a_line_with_its_own_words_does_not_borrow_the_work_of_the_quote() -> None:
    lines = ["Replace drive belt", "Labor"]
    assert line_by_line(lines, "Replace water pump", CAMRY, FEW) == [None, Decimal(4)]


def test_a_job_with_several_labor_rows_lends_nothing() -> None:
    """Two people on one clutch, or two kinds of work. Nobody knows which row holds what."""
    for first, second in (
        ("Replace clutch", "R&R clutch"),
        ("Replace clutch", "Replace front pads"),
        ("Labor", "Labor"),
    ):
        rows: list[Row] = [
            ("Labor", first, "8", "960.00", "hours"),
            ("Labor", second, "3", "360.00", "hours"),
        ]
        for label in ("Clutch", "Clutch and front brakes"):
            job = past(label, MUSTANG, *rows)
            assert line_by_line(["Replace clutch"], "Clutch", MUSTANG, [job]) == [None]


# --- Several similar jobs -----------------------------------------------------------------


def clutch_job(taken: str, year: int = 2015, engine: str = "5.0L") -> PastJob:
    vehicle = MUSTANG.model_copy(update={"year": year, "engine": engine})
    label = f"{vehicle.text()} clutch, {taken} hours"
    return past(label, vehicle, ("Labor", "Replace clutch", taken, "100.00", "hours"))


@pytest.mark.parametrize(
    ("taken", "expected", "agree"),
    [
        (["11"], "11", 1),
        (["11", "11"], "11", 2),
        (["11", "30", "11"], "11", 2),  # the odd one out changes nothing
        (["2", "11", "11", "11"], "11", 3),
        (["12", "10", "11"], "11", 1),
    ],
)
def test_the_middle_one_counts_and_the_note_says_how_many_agree(
    taken: list[str], expected: str, agree: int
) -> None:
    jobs = [clutch_job(value) for value in taken]
    likely = hours("Replace clutch", MUSTANG, jobs)
    assert likely is not None
    assert (likely.hours, likely.agree) == (Decimal(expected), agree)
    (source,) = likely.source
    assert source.label.endswith(f"clutch, {expected} hours"), "a job that really took that long"


def test_between_two_jobs_both_are_named_and_none_agrees() -> None:
    jobs = [clutch_job(taken) for taken in ("12", "30", "10", "2")]
    likely = hours("Replace clutch", MUSTANG, jobs)
    assert likely is not None
    assert (likely.hours, likely.agree) == (Decimal(11), 0)
    assert {job.label[-8:] for job in likely.source} == {"10 hours", "12 hours"}


def test_a_middle_that_nobody_can_type_in_is_left_out() -> None:
    jobs = [clutch_job("11"), clutch_job("11.0001")]
    assert hours("Replace clutch", MUSTANG, jobs) is None


def test_the_closest_vehicle_is_named_first_and_then_the_newest_job() -> None:
    """Another year or engine counts, and the quote can say so. Another model never counts."""
    other_engine = clutch_job("11", engine="2.3L EcoBoost")
    older, newer, same = clutch_job("11", 2012), clutch_job("11", 2013), clutch_job("11")
    truck = past("Clutch", F150, ("Labor", "Replace clutch", "9", "900.00", "hours"))
    unknown = past("Mustang GT clutch", Car(), ("Labor", "Replace clutch", "9", "900.00", "hours"))
    jobs = [truck, unknown, other_engine, newer, older, same]
    without_newer = [truck, unknown, other_engine, older]
    for expected, left in (
        (same, jobs),
        (newer, jobs[:-1]),
        (older, without_newer),
        (other_engine, jobs[:3]),
    ):
        likely = hours("Replace clutch", MUSTANG, left)
        assert likely is not None
        assert likely.source == [expected]
    assert hours("Replace clutch", MUSTANG, jobs[:2]) is None


HOURS = st.decimals(min_value="0.25", max_value="60", places=2)


@given(st.lists(HOURS, min_size=1, max_size=6), st.integers(1, 3))
def test_the_hours_always_come_from_the_records(taken: list[Decimal], lines: int) -> None:
    jobs = [clutch_job(str(value)) for value in taken]
    first, *others = likely_hours(["Replace clutch"] * lines, "Replace clutch", MUSTANG, jobs)
    assert first is not None
    assert first.hours == median(taken)
    assert first.agree == taken.count(first.hours)
    assert all(job in jobs for job in first.source)
    assert others == [None] * (lines - 1)


# --- The price of a blank part line -------------------------------------------------------


def charge(item: str, work: str, vehicle: Car, jobs: list[PastJob]) -> tuple[str, str] | None:
    """What one costs, and the job it was charged on."""
    found = last_charge(item, work, vehicle, jobs)
    return (str(found.price), found.job.label) if found and found.price is not None else None


@pytest.mark.parametrize(
    ("item", "vehicle", "price", "job"),
    [
        ("Pilot bearing", MUSTANG, "23.00", "clutch"),
        ("Pilot bearing", MUSTANG.model_copy(update={"year": 2013}), "23.00", "clutch"),
        ("PB-77", CAMRY, "23.00", "clutch"),  # the number says that it is the same part
        ("Pilot bearing (pb-77)", CAMRY, "23.00", "clutch"),
        ("Front rotors", F150, "74.00", "front brakes"),  # two for 148.00
        ("Rear brake pads", F150, "72.00", "rear brakes"),
        ("Engine oil 5W-30", MUSTANG, "9.60", "head gaskets"),
        ("Radiator", WRANGLER, "214.00", "radiator"),  # not its hose, further down
        ("Drive belt", MUSTANG, "52.00", "head gaskets"),
    ],
)
def test_a_part_gets_what_the_shop_charged_for_it(
    item: str, vehicle: Car, price: str, job: str
) -> None:
    assert charge(item, "Repair", vehicle, JOBS) == (price, RECORDS[job].label)


@pytest.mark.parametrize(
    ("item", "vehicle"),
    [
        ("Pilot bearing", CAMRY),  # another model, and no part number
        ("Release bearing", MUSTANG),
        ("Water pump gasket", CAMRY),
        ("Water pump", MUSTANG),
        ("Clutch disc", MUSTANG),
        ("Engine oil 0W-20", MUSTANG),
        ("Oil pan", MUSTANG),  # its gasket was 48.00
        ("Wheel bearing", OUTBACK),  # only the labor row has these words
        ("Starter", MUSTANG),  # nobody said what that row is
        ("Torque converter", SILVERADO),  # the customer brought it
        ("BPD-999 front brake pads", F150),  # another number is another part
        ("Front brake pads and rotors", F150),  # one row each
        ("Brake pads", F150),  # 89.00 in front and 72.00 in the rear
        ("Thermostat", CAMRY),
    ],
)
def test_no_price_lands_on_a_different_part(item: str, vehicle: Car) -> None:
    assert charge(item, "Repair", vehicle, JOBS) is None


def test_the_work_says_which_end_a_part_is_for() -> None:
    for work, price in (("Front brakes", "89.00"), ("Rear brakes", "72.00")):
        found = last_charge("Brake pads", work, F150, JOBS)
        assert found is not None
        assert str(found.price) == price, work


def one_part(*row: str, vehicle: Car = MUSTANG) -> PastJob:
    item, description, quantity, amount, kind = row
    return past(f"{description} at {amount}", vehicle, (item, description, quantity, amount, kind))


def test_the_latest_charge_counts() -> None:
    old = one_part("PB-77", "Pilot bearing", "1", "23.00", "part")
    new = one_part("PB-77", "Pilot bearing", "2", "52.00", "part")
    assert charge("Pilot bearing", "Clutch", MUSTANG, [new, old]) == ("26.00", new.label)
    # Found by its name on this model. From there on, its number finds the latest charge.
    other = one_part("PB-77", "Bearing, pilot", "1", "27.50", "part", vehicle=CAMRY)
    assert charge("Pilot bearing", "Clutch", MUSTANG, [other, old]) == ("27.50", other.label)
    # Without a number there is only the name, so another model never counts.
    plain = one_part("Pilot bearing", "Pilot bearing", "1", "19.00", "part", vehicle=CAMRY)
    assert charge("Pilot bearing", "Clutch", MUSTANG, [plain, old]) == ("23.00", old.label)
    assert charge("Pilot bearing", "Clutch", MUSTANG, [plain]) is None


@pytest.mark.parametrize(
    "free",
    [
        ("PB-77", "Pilot bearing", "1", "0.00", "part"),
        ("PB-77", "Pilot bearing, customer supplied", "1", "15.00", "part"),  # for the handling
        ("PB-77", "Pilot bearing", "0", "0.00", "part"),
    ],
)
def test_a_free_part_or_one_that_the_customer_brought_is_no_price(free: Row) -> None:
    paid = one_part("PB-77", "Pilot bearing", "1", "23.00", "part")
    assert charge("Pilot bearing", "Clutch", MUSTANG, [one_part(*free)]) is None
    assert charge("PB-77", "Clutch", MUSTANG, [one_part(*free)]) is None
    assert charge("Pilot bearing", "Clutch", MUSTANG, [one_part(*free), paid]) is not None


def test_a_price_that_does_not_come_out_to_the_cent_is_none() -> None:
    """Three for 10.00. The older price would look right and be out of date."""
    old = one_part("PB-77", "Pilot bearing", "1", "23.00", "part")
    new = one_part("PB-77", "Pilot bearing", "3", "10.00", "part")
    for item in ("Pilot bearing", "PB-77"):
        found = last_charge(item, "Clutch", MUSTANG, [new, old])
        assert found is not None, "the part is known"
        assert found.price is None
        assert found.line["item"] == "PB-77"


def test_only_parts_and_materials_lend_a_price_by_name() -> None:
    for kind in ("service", "fee", "hours", "unknown"):
        row = one_part("Flywheel", "Flywheel", "1", "65.00", kind)
        assert charge("Flywheel", "Clutch", MUSTANG, [row]) is None, kind
    old = one_part("FLW-9", "Flywheel", "1", "240.00", "unknown")
    assert charge("FLW-9 flywheel", "Clutch", MUSTANG, [old]) is None
    old = old._replace(before_kinds=True)  # nobody was asked what the row is
    assert charge("FLW-9 flywheel", "Clutch", MUSTANG, [old]) == ("240.00", old.label)


def test_a_price_for_two_things_is_not_the_price_of_one() -> None:
    axle = one_part("Brakes", "Front brake pads and rotors", "1", "237.00", "part", vehicle=F150)
    for item in ("Front brake pads", "Front brake rotors"):
        assert charge(item, "Front brakes", F150, [axle]) is None, item


def test_a_name_that_fits_two_parts_of_one_job_is_not_guessed() -> None:
    job = past(
        "Clutch",
        MUSTANG,
        ("PB-77", "Pilot bearing", "1", "23.00", "part"),
        ("RB-12", "Release bearing", "1", "58.00", "part"),
    )
    assert charge("Bearing", "Clutch", MUSTANG, [job]) is None


class Counted(PastJob):
    compared = 0

    def __eq__(self, other: object) -> bool:
        Counted.compared += 1
        return self is other

    __hash__ = PastJob.__hash__


def test_a_job_is_never_compared_with_every_other_one() -> None:
    """There can be thousands on one model, and 6,000 took 1.8 seconds instead of 0.8."""
    other = [Counted(*clutch_job("7", engine="2.3L")) for _ in range(500)]
    jobs = [*other, *(Counted(*clutch_job("9")) for _ in range(500))]
    assert likely_hours(["Replace clutch"], "Clutch", MUSTANG, jobs) != [None]
    (newest,) = same_work(["Replace clutch"], "Clutch", MUSTANG, jobs).newest
    assert newest is jobs[500]
    assert Counted.compared < 5000


def test_one_reply_compares_the_same_work_only_once() -> None:
    """With thousands of invoices on one model, each time costs a tenth of a second."""
    jobs = PastJobs(FEW)
    first = same_work(["Replace clutch"], "Clutch", MUSTANG, jobs)
    assert names(first.newest) == ["clutch"]
    assert first == same_work(["Replace clutch"], "Clutch", MUSTANG, FEW)
    assert same_work(["Replace clutch"], "Clutch", MUSTANG, jobs) is first
    assert not same_work(["Replace radiator"], "Radiator", MUSTANG, jobs).newest
