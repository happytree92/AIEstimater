"""When a part number in a line's text finds a price. Closed by default. Invented data only.

A number can be there because the part fits, replaces or belongs to another one, in more words than
any list holds. So it counts only if the record's name has every other word of the line.
"""

import pytest

from estimator.workspace.similar import PastJob, last_charge, same_part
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
