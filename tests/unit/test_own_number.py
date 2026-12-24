"""When a part number in a line's text finds a price. Closed by default. Invented data only.

A number can be there because the part fits, replaces or belongs to another one, in more words than
any list holds. So it counts only if the record's name has every other word of the line.
"""

import pytest

from estimator.workspace.similar import (
    PastJob,
    last_charge,
    own_numbers,
    part_numbers,
    same_part,
)
from estimator.workspace.vehicle import Car

SEDAN = Car(year=2012, make="Toyota", model="Camry")
TRUCK = Car(year=2016, make="Ford", model="F-150", engine="5.0L")


def sold(item: str, name: str, amount: str = "89.00", count: str = "1") -> PastJob:
    line = {"item": item, "description": name, "quantity": count, "amount": amount}
    return PastJob(f"{item} for {amount}", Car(), [line], ["part"])


def price(text: str, *jobs: PastJob, own: set[str] | None = None) -> str | None:
    known = {"own": own} if own else {}
    found = last_charge(text, "Repair", SEDAN, jobs, **known)
    return str(found.price) if found and found.price is not None else None


@pytest.mark.parametrize(
    ("text", "item", "name"),
    [
        ("Brake pad clips, fits BP-501", "BP-501", "Front brake pads"),
        ("Oil filter gasket, fits OF-33", "OF-33", "Oil filter"),
        ("Clutch disc for CK-350", "CK-350", "Clutch kit"),
        ("Release bearing for clutch kit QVX-30110", "QVX-30110", "Clutch kit"),
        ("Pilot bearing, see PB-76", "PB-76", "Pilot bearing"),
        ("Pilot bearing, fits PB-76", "PB-76", "Pilot bearing"),
        ("Pilot bearing, was PB-76", "PB-76", "Pilot bearing"),
        ("Pilot bearing, replaces PB-76", "PB-76", "Pilot bearing"),
        ("Pilot bearing (PB-76 no longer made)", "PB-76", "Pilot bearing"),
        # The other way round, the record is the one with more to it. That is another matter: the
        # line may use a short name. Two numbers never are.
        ("Pilot bearing PB-77 PB-76", "PB-76", "Pilot bearing"),
        ("Pilot bearing PB-77 (PB-76)", "PB-77", "Pilot bearing"),
        ("Pilot bearing PB-77/PB-76", "PB-77", "Pilot bearing"),
        # Another end or side is another part.
        ("Front brake pads BP-501", "BP-501", "Rear brake pads"),
        ("Left axle AX-1", "AX-1", "Right axle"),
        ("Oil filter SB-1", "SB-1", "Drive belt"),
        # Nothing on record says whether these are the part.
        ("Brake pad clips, fits BP-501", "BP-501", "BP-501"),
        ("Brake pads BP-501", "BP-501", ""),
        # It may only be a count at the start, and only then.
        ("Spark plugs SPK-7 8", "SPK-7", "Spark plugs"),
        ("8 mm bolt BT-8", "BT-8", "Bolt"),
        ("Mustang water pump WP-21", "WP-21", "Water pump"),
        # "For" says what another part belongs to, also if the record names that part.
        ("Gasket for WP-21", "WP-21", "Water pump with gasket"),
        ("Clips for BP-501", "BP-501", "Brake pads with clips"),
        ("Clips for part no. BP-501", "BP-501", "Brake pads with clips"),
        ("Clips for BP-501", "BP-501", "Brake pads with clips for F-150"),
        ("Clips for the BP-501", "BP-501", "Brake pads with clips for F-150"),
        ("Clips for my part no. BP-501", "BP-501", "Brake pads with clips for F-150"),
        # The same two numbers, the other way round.
        ("PB-76 Pilot bearing, replaces PB-90", "PB-90", "Pilot bearing, replaces PB-76"),
        ("Pilot bearing, replaces PB-90, PB-76", "PB-90", "Pilot bearing, replaces PB-76"),
        ("PB-90 Pilot bearing, replaces PB-75", "PB-90", "Pilot bearing, replaces PB-76"),
        # Another grade or size is another part.
        ("Engine oil 0W-20 OIL-9", "OIL-9", "Engine oil 5W-30"),
        ("Water pump 3.5L WP-21", "WP-21", "Water pump 5.0L"),
        ("Water pump 2008-2010 WP-21", "WP-21", "Water pump, 2011-2017"),
        # A label or a count in any other place is a word like every other.
        ("Part number plate BP-501", "BP-501", "Plate"),
        ("Spark plugs x 8 SPK-7", "SPK-7", "Spark plugs"),
        ("8x10 bolt BT-8", "BT-8", "Bolt"),
    ],
)
def test_a_number_beside_other_words_finds_nothing(text: str, item: str, name: str) -> None:
    assert not same_part(text, item, name)
    assert price(text, sold(item, name)) is None


@pytest.mark.parametrize(
    ("text", "item", "name"),
    [
        ("Pilot bearing PB-77", "PB-77", "Pilot bearing"),
        ("PB-77 pilot bearing", "PB-77", "Pilot bearing"),
        ("Pilot bearing (PB-77)", "PB-77", "Pilot bearing"),
        ("pb-77", "PB-77", "Pilot bearing"),
        ("Bearing PB-77", "PB-77", "Pilot bearing"),
        ("Clutch kit QVX-30110", "QVX-30110", "Clutch kit with release bearing"),
        ("Brake pad BP-501", "BP-501", "Front brake pads"),
        ("Brake rotors BR-2", "BR-2", "Brake rotor"),
        ("Front brake pads BP-501", "BP-501", "Brake pads, front"),
        ("Rear shocks SH-9", "SH-9", "Rear shock"),
        ("Set of spark plugs SPK-7", "SPK-7", "Spark plugs, set"),
        ("LF hub HUB-205", "HUB-205", "Left front hub"),
        ("Pilot bearing PB-77", "PB-77", "PB-77 Pilot bearing"),
        ("8 spark plugs SPK-7", "SPK-7", "Spark plugs"),
        ("8x spark plugs SPK-7", "SPK-7", "Spark plugs"),
        ("8 x spark plugs SPK-7", "SPK-7", "Spark plugs"),
        ("(8) spark plugs SPK-7", "SPK-7", "Spark plugs"),
        ("Qty 8 spark plugs SPK-7", "SPK-7", "Spark plugs"),
        ("Brake pads, part no. BP-501", "BP-501", "Brake pads"),
        ("Brake pads part number BP-501", "BP-501", "Brake pads"),
        ("Brake pads P/N BP-501", "BP-501", "Brake pads"),
        ("Brake pads (PN: BP-501)", "BP-501", "Brake pads"),
        ("Brake pads # BP-501", "BP-501", "Brake pads"),
        ("Brake pads, part #BP-501", "BP-501", "Brake pads"),
        ("Gasket for water pump WG-21", "WG-21", "Gasket for water pump"),
        ("Clips for brake pads BC-5", "BC-5", "Clips for brake pads"),
        ("Water pump 2011-2017 WP-21", "WP-21", "Water pump, 2011-2017"),
        # As it is listed. The record has the other number too, after the same word.
        ("PB-90 Pilot bearing, replaces PB-76", "PB-90", "Pilot bearing, replaces PB-76"),
        ("Pilot bearing (PB-90), replaces PB-76", "PB-90", "Pilot bearing, replaces PB-76"),
        ("Pilot bearing, replaces PB-76 (PB-90)", "PB-90", "Pilot bearing, replaces PB-76"),
        # A grade or a size is no second number.
        ("Engine oil 5W-30 OIL-9", "OIL-9", "Engine oil 5W-30"),
        ("0W20 engine oil OIL-9", "OIL-9", "Engine oil 0W20"),
        ("Water pump 5.0L WP-21", "WP-21", "5.0L water pump"),
        # A record has a longer name than what an owner types.
        ("Intake manifold INT-4", "INT-4", "Intake manifold gasket set"),
    ],
)
def test_a_part_by_its_own_number_keeps_its_price(text: str, item: str, name: str) -> None:
    assert same_part(text, item, name)
    assert price(text, sold(item, name)) == "89.00"


@pytest.mark.parametrize("name", ["SPK-7", "spk-7", "(SPK-7)"])
def test_a_row_that_only_repeats_its_number_has_no_other_name(name: str) -> None:
    """So it doesn't disagree with a number that is surely the part's. In a name it isn't."""
    newest, older = sold("SPK-7", name, "96.00"), sold("SPK-7", "Spark plugs", "80.00")
    alone = last_charge("SPK-7", "Repair", SEDAN, [newest, older])
    column = last_charge("Spark plugs", "Repair", SEDAN, [newest, older], {"spk-7"})
    for found in (alone, column):
        assert found is not None
        assert (str(found.price), found.one_set) == ("96.00", True), "one plug or eight?"
    assert price("Spark plugs SPK-7", newest, older) is None, "and 80.00 is out of date"


@pytest.mark.parametrize(
    "text", ["2016 Ford F-150 water pump WP-21", "F150 pump WP-21", "Water pump 5.0L WP-21"]
)
def test_the_vehicle_of_the_quote_says_nothing_about_the_part(text: str) -> None:
    pump = sold("WP-21", "Water pump")
    assert same_part(text, "WP-21", "Water pump", car=TRUCK)
    found = last_charge(text, "Water pump", TRUCK, [pump])
    assert found is not None
    assert str(found.price) == "89.00"
    assert price(text, pump) is None, "on the Camry these words are about something else"
    assert last_charge(f"{text} clips", "Water pump", TRUCK, [pump]) is None


@pytest.mark.parametrize(
    "text",
    [
        "Spark plugs for F-150 SPK-7",
        "SPK-7 spark plugs for my F-150",
        "Spark plugs for a 2016 Ford F-150 5.0L, SPK-7",
        "8 spark plugs for the F150 (SPK-7)",
    ],
)
def test_for_with_the_vehicle_of_the_quote_says_nothing_either(text: str) -> None:
    assert same_part(text, "SPK-7", "Spark plugs", car=TRUCK)
    assert not same_part(text, "SPK-7", "Spark plugs", car=SEDAN)


@pytest.mark.parametrize(
    "text",
    [
        "Gasket for WP-21 F-150",
        "Gasket for F-150 water pump WP-21",
        "Gasket for a WP-21, F-150",
        "Gasket for F-250 WP-21",
    ],
)
def test_for_with_more_than_the_vehicle_still_counts(text: str) -> None:
    """The gasket is for the pump of the F-150 here."""
    assert not same_part(text, "WP-21", "Water pump with gasket", car=TRUCK)


def test_two_numbers_find_the_part_that_is_recorded_so() -> None:
    """Whichever of the two was sold last."""
    ours, old = sold("PB-90", "Pilot bearing, replaces PB-76"), sold("PB-76", "Pilot bearing", "19")
    for jobs in ([ours, old], [old, ours]):
        assert price("PB-90 Pilot bearing, replaces PB-76", *jobs) == "89.00"
        assert price("PB-76 Pilot bearing, replaces PB-90", *jobs) is None
    either = "Pilot bearing PB-76 or PB-90"
    both = [sold("PB-76", either, "19"), sold("PB-90", either)]
    assert price(either, *both) is None, "nobody knows which one"


@pytest.mark.parametrize("item", ["5W-30", "0w20", "75W-140", "5.0L"])
def test_a_grade_or_a_size_is_no_part_number(item: str) -> None:
    assert part_numbers(f"Engine oil {item}") == own_numbers(item) == set()
    assert price(f"Pump {item}", sold(item, "Engine oil")) is None
    assert part_numbers("Seal 5W-30X 15.0L") == {"5w-30x", "15.0l"}, "only these exact shapes"


def test_oil_that_is_billed_under_its_grade_keeps_its_price_by_name() -> None:
    oil = sold("5W-30", "Engine oil")._replace(car=SEDAN)
    assert price("Engine oil", oil) == "89.00"
    assert price("Engine oil 0W-20", oil) is None


def test_two_grades_are_never_the_same_oil() -> None:
    """Not by the number in the column for it, by the number in the text, or by the name."""
    oil = sold("OIL-9", "Engine oil 5W-30")._replace(car=SEDAN)
    for grade in ("5W-30", "5w30", "5W30"):
        assert price(f"Engine oil {grade}", oil, own={"oil-9"}) == "89.00"
        assert price(f"Engine oil {grade} OIL-9", oil) == "89.00"
        assert price(f"Engine oil {grade}", oil) == "89.00"
    for other in ("Engine oil 0W-20", "Engine oil 0W20 instead of 5W-30"):
        assert price(other, oil, own={"oil-9"}) is None
        assert price(f"{other} OIL-9", oil) is None
        assert price(other, oil) is None
    assert price("Engine oil", oil, own={"oil-9"}) == "89.00", "only one of them names a grade"
    plain = sold("OIL-9", "Engine oil")
    assert price("Engine oil 0W-20", plain, own={"oil-9"}) == "89.00"


def test_two_engine_sizes_are_never_the_same_part() -> None:
    """Also when the size in the line is that of the quote's own vehicle."""
    text = "Water pump 5.0L WP-21"
    assert same_part(text, "WP-21", "Water pump 3.5L/5.0L", car=TRUCK)
    assert same_part(text, "WP-21", "Water pump", car=TRUCK)
    assert not same_part(text, "WP-21", "Water pump 3.5L", car=TRUCK)


def test_two_ranges_of_years_are_never_the_same_part() -> None:
    pump = sold("WP-21", "Water pump, 2011-2017")
    for text, expected in (
        ("Water pump 2008-2010", None),
        ("Water pump 2011-2017", "89.00"),
        ("Water pump", "89.00"),
    ):
        assert price(text, pump, own={"wp-21"}) == expected, text
    plain = sold("WP-21", "Water pump")
    assert price("Water pump 2008-2010", plain, own={"wp-21"}) == "89.00"


def test_a_number_that_is_known_to_be_its_own_needs_only_a_shared_word() -> None:
    """In the column for it, a number is the part's own, whatever the name says beside it."""
    ours, old = sold("PB-78", "Pilot bearing, late type"), sold("PB-76", "Pilot bearing", "19.00")
    text = "Pilot bearing, replaces PB-76"
    assert price(text, old, ours, own={"pb-78"}) == "89.00"
    assert price(text, old, own={"pb-78"}) is None
    assert price(text, sold("PB-78", "Oil filter"), ours, own={"pb-78"}) is None
    assert price("Pilot bearing", ours._replace(car=SEDAN), own={"pb-79"}) is None


def test_the_name_on_the_newest_row_decides_and_not_an_older_one() -> None:
    old = sold("PB-77", "Pilot bearing", "23.00")
    assert price("Pilot bearing PB-77", sold("PB-77", "Input shaft brg"), old) is None
    assert price("Pilot bearing PB-77", sold("PB-77", "Bearing"), old) is None
    assert price("PB-77", sold("PB-77", "Input shaft brg"), old) == "89.00"


def test_the_whole_name_still_finds_a_part_that_mentions_another() -> None:
    """The same words on the same model are a match by name, and the row says which number."""
    ours = sold("PB-78", "Pilot bearing, replaces PB-76")._replace(car=SEDAN)
    old = sold("PB-76", "Pilot bearing", "19.00")
    assert price("Pilot bearing, replaces PB-76", old, ours) == "89.00"
    unnumbered = sold("Bearing", "Pilot bearing PB-77", "23.00")._replace(car=SEDAN)
    newest = sold("PB-77", "Input shaft brg")
    assert price("Pilot bearing PB-77", newest, unnumbered) is None, "that is an older price"
