"""Guess what an invoice row is when a job is imported (docs/ROADMAP.md, change 2.4).

The owner corrects a guess before approving. A wrong "hours" is the worst one, because it
turns a price into hours for the next quote. A row nobody could tell stays "unknown", which
costs the owner one click. Invented rows only.
"""

import pytest

from estimator.workspace.history import guess_kind
from tests.unit.test_shop_documents import DOCUMENTS, JOBS

# The item name and the description as printed. A blank description repeats the item.
type Row = tuple[str, str]

ROWS: dict[str, list[Row]] = {
    "hours": [
        ("Shop labour", ""),
        ("Labor", ""),
        ("LABOR - clutch", ""),
        ("Labor:Brakes", "Front pads and rotors"),
        ("Diag labor", "Check engine light"),
        ("Mechanical labour", ""),
        ("Labour hrs", ""),
        ("Hours", ""),
        ("Hours", "Replace water pump"),
        ("LAB-01", "Shop labor"),
        ("Services", "Labor to replace the alternator"),
        ("", "Shop labour Fit clutch and road test"),  # a layout with no column headings
        # The item says labor. The parts, fluids and services in the work don't change that.
        ("Shop labour", "Oil service, front pads, change diff fluid"),
        ("Shop labour", "Remove transmission, send flywheel to machine shop, bleed system"),
    ],
    "part": [
        ("QVX-30110", "Clutch kit with release bearing"),
        ("BPD-410", "Front brake pads, sold as a set"),
        ("HDW-31", ""),
        ("PARTS", "Rear main seal"),
        ("Pilot bearing", ""),
        ("Belt", ""),
        ("", "Brake hose"),
        # Words that belong to another kind, on a part.
        ("QVX-30110", "Clutch kit, labor included"),
        ("FLT-118", "Oil filter"),
        ("Coolant hose", "Lower"),
        ("Oil feed line", "Turbo"),
        ("Tow hook", ""),
        ("Alignment bolt kit", "Rear camber"),
    ],
    "material": [
        ("OIL-5W30-Q", "Engine oil 5W-30, sold by the quart"),
        ("RBX-204", "Brake and clutch fluid, sold by the bottle"),
        ("Brake fluid", "DOT 4"),
        ("CLT-GAL", "Coolant, one gallon"),
        ("Shop supplies", "Cleaner, grease, rags"),
        ("Shop supplies", "5% of labor"),
    ],
    "service": [
        ("Alignment", "Four wheel"),
        ("ECU calibration", "Custom tune"),
        ("Dyno tune", "Up to 2 hours"),
        ("Flywheel resurface", "Outside machine shop"),
        ("Machine shop", "Bore and hone the block"),
        ("Tow", "To the shop"),
        ("State inspection", ""),
    ],
    "fee": [
        ("5% Card fee", "Card processing fee"),
        ("Card fee", "3% on parts and labor"),
        ("Environmental fee", ""),
        ("Freight", "Transmission"),
        ("Disposal", "Four old tires"),
        ("Waste oil disposal", ""),
    ],
    "unknown": [
        ("", "Misc"),
        ("Services", ""),
        ("Sales", ""),
        ("Job", "As discussed"),
        ("", "Thank you for your business"),
    ],
}

# Real judgement calls. Each is one line to change if the shop sees it another way.
JUDGEMENT = [
    # Names the work and not a price. Only the quantity could show that it was a flat price.
    ("R&R transmission", "", "unknown"),
    # As often one flat price as time on the clock.
    ("Diagnostic", "Check engine light", "unknown"),
    # May be time, a flat price, or a price with the parts in it.
    ("Clutch job", "", "unknown"),
]

# Labor or hours in the wording, and yet the quantity is not hours worked by the shop.
NOT_HOURS: list[Row] = [
    ("Labor Day special", ""),
    ("", "10 hour battery"),
    ("Flat rate labour", ""),
    ("Labor", "Front brakes, flat rate"),
    ("Water pump", "Parts and labor"),
    ("Labor discount", "10% off"),
    ("Warranty", "12 months on parts and labor"),
    ("Sublet labor", "Machine shop"),
    ("After hours drop-off", ""),
    ("Hour meter", ""),
    ("Oil analysis", "Laboratory report"),
    # The item name also names a thing or a flat job, so the quantity counts those.
    ("Labor:Spark plugs", ""),
    ("Labor:Alignment", ""),
    ("Labor:Disposal", "Old tires"),
    ("Tire labor", "Mount and balance"),
    ("Mount and balance labor", ""),
    ("Machine shop labor", ""),
    ("Labor", "Timing belt job, parts included"),
    ("Total labor", ""),
    ("Labor total", ""),
    ("Labor cost", ""),
    ("Labor deposit", ""),
    ("Labor price", ""),
    # Labor by its heading, and one price by its text.
    ("Labor", "Diagnostic fee"),
    ("Labor", "Diagnostic charge"),
    ("Labor", "Package price"),
    ("Labor", "Core charge"),
    ("Labor", "Core deposit"),
    ("Labor", "Bundle price 250"),
    ("Shop Labor", "New tires x4"),
    ("Labor", "Brake special $99"),
    ("Labor", "Oil change special"),
    ("Labor", "$450 total"),
    ("Labor", "Includes parts"),
    ("Labor", "Tire rotation"),
    ("Labor", "Mount and balance"),
    ("Labor", "Shop supplies"),
    ("Labor", "Towing"),
    ("Labor", "Machine shop"),
    ("Labor", "Parts"),
    ("Labor Saver", "Serpentine belt tool"),
    ("Tire lbr", ""),
    ("Lbr & parts", ""),
    ("Total lbr", ""),
    ("Outside lbr", ""),
]


def guess(item: str, description: str) -> str:
    return guess_kind(item, description or item)


@pytest.mark.parametrize(
    ("item", "description", "kind"),
    [(*row, kind) for kind, rows in ROWS.items() for row in rows] + JUDGEMENT,
)
def test_the_kind_is_read_from_the_wording(item: str, description: str, kind: str) -> None:
    assert guess(item, description) == kind
    assert guess(item.upper(), description.upper()) == kind
    assert guess(f" {item.lower()} ", description.lower()) == kind


@pytest.mark.parametrize(("item", "description"), NOT_HOURS)
def test_a_price_is_never_taken_for_hours(item: str, description: str) -> None:
    assert guess(item, description) != "hours"


@pytest.mark.parametrize(
    ("item", "description", "kind"),
    [
        ("Water pump", "Labor to replace", "unknown"),  # the name and the text disagree
        ("Water pump - labor", "", "unknown"),
        ("Labor", "Fix flat tire", "hours"),  # not a flat price
        ("Labor", "Charge battery and test", "hours"),  # not a labor charge
        ("Labor", "Water pump", "hours"),  # the work, named by its part
        ("Labor:Replace clutch", "", "hours"),
        ("Lbr", "Head gasket", "hours"),
        ("Hourly rate", "Exhaust manifold studs", "hours"),
        ("Labor", "Remove and replace tie rod, align", "hours"),
        ("Shop labor charge", "", "unknown"),
        ("Parts", "Engine oil", "material"),  # a heading for any kind of part
        ("Oil pan", "", "part"),
        ("Oil separator", "", "unknown"),  # not oil, and not a word we know
        ("Rebuild kit", "", "part"),
        ("Resurface flywheel", "", "service"),
        ("Replace water pump", "", "unknown"),
        ("QVX-1", "Something new", "part"),  # a catalogue code
    ],
)
def test_the_whole_wording_counts(item: str, description: str, kind: str) -> None:
    assert guess(item, description) == kind


@pytest.mark.parametrize(("name", "document"), DOCUMENTS)
def test_only_the_labor_rows_of_whole_documents_are_hours(name: str, document: str) -> None:
    rows = [(item, text) for number, item, text, *_ in JOBS[name][document]["rows"] if number]
    labor = [row for row in rows if guess(*row) == "hours"]
    assert labor == [row for row in rows if row[0] == "Shop labour"]
