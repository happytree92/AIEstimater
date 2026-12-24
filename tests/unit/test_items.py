"""Whether two names are the same item, so that a price never lands on another part (ADR-0042).

A listed or past price goes only on the part it belongs to. The AI picks the record, and
`same_item` can reject the pick. It never finds one. Invented names.
"""

import pytest

from estimator.tools.items import names, same_item

KIT = ("Clutch kit with release bearing", "QVX-30110", "")


@pytest.mark.parametrize(
    ("called", "record"),
    [
        ("Clutch kit", KIT),
        ("Release bearings", KIT),
        ("Clutch", KIT),
        ("LUK clutch kit", KIT),
        ("Item qvx30110", KIT),
        ("Kit QVX-30110", KIT),
        ("Throwout bearing", ("Release bearing",)),
        ("Front pads", ("Front brake pads",)),
        ("Brake pads", ("Front brake pads",)),
        ("Spark plugs", ("Spark plug", "SPK-62", "")),
        ("DOT 4 brake fluid", ("Brake and clutch fluid, sold by the bottle", "RBX-204", "")),
        ("5W-30 engine oil", ("Engine oil 5W-30, sold by the quart", "OIL-5W30-Q", "")),
        ("Input shaft bearing", ("Pilot bearing", "PB-77")),
        # A type with a letter first can stand anywhere in the name.
        ("H11 headlight bulb", ("Headlight bulb H11", "BLB-4")),
        ("R134a refrigerant", ("Refrigerant R134a", "RF-1")),
    ],
)
def test_the_same_part(called: str, record: tuple[str, ...]) -> None:
    assert same_item(called, *record)


@pytest.mark.parametrize(
    ("called", "record"),
    [
        ("Oil filter", KIT),
        ("Flywheel", KIT),
        # A shared word is not the same part.
        ("Clutch cable", KIT),
        ("Oil pump", ("Oil filter", "FLT-118", "")),
        ("Brake hose", ("Brake pads",)),
        ("Flywheel bolts", ("Flywheel",)),
        ("H11 bulb socket", ("Headlight bulb H11", "BLB-4")),
        ("LS3 cam", ("LS7 cam",)),
        # The other side of the car.
        ("Front main seal", ("Rear main seal", "GKT-7781", "")),
        ("Rear brake pads", ("Front brake pads",)),
        ("Left axle", ("Right axle",)),
        ("Lower radiator hose", ("Upper radiator hose",)),
        # Words that say nothing about which part it is.
        ("The kit price", ("The hose price",)),
    ],
)
def test_another_part(called: str, record: tuple[str, ...]) -> None:
    assert not same_item(called, *record)


def test_the_words_that_name_an_item() -> None:
    assert names("Replace the front brake pads") == {"front", "brake", "pad"}
    assert names("Labor") == set()
