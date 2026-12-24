"""Guess what an invoice row is when a job is imported (docs/ROADMAP.md, change 2.4).

The owner corrects a guess before approving. A wrong "hours" is the worst one, because it
turns a price into hours for the next quote. A row nobody could tell stays "unknown", which
costs the owner one click. Invented rows only.
"""

import time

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


# The shop's own words (change 2.4b). Under these item names the quantity is hours, unless the
# description names one price or only a service, a material or a fee.
SHOP_ROWS: dict[str, list[Row]] = {
    "hours": [
        ("Mechanic rate", ""),
        ("Mechanic rate", "Install headers and gaskets"),
        ("Mechanic rate", "Swap camshaft, lifters and valve springs"),
        ("Mechanic rate", "Fabricate a new downpipe"),
        ("Mechanic rate", "Take out the old radiator and fit the new one."),
        ("Mechanic rate", "Fit supercharger kit"),
        ("Mechanic rate", "Dyno tuning after the cam swap"),
        ("Mechanic rate", "Wiring for the fuel pump"),
        ("Mechanic  rate", "Clutch and flywheel"),  # typed with two spaces
        ("Mechanic-rate", ""),
        ("Mechanic rate.", ""),
        ("Mechanics rate", ""),
        ("Mechanic's rate", "Lower the suspension"),
        ("Labor:Mechanic rate", ""),  # the item under its heading
        ("", "Mechanic rate Install long tube headers"),  # a layout with no column headings
        ("Technician rate", ""),
        ("Technician rate", "Install gauges and senders"),
        ("Technician's rate", "Trace a wiring fault"),
        ("Tech rate", ""),
        ("Shop rate", ""),
        ("Shop rate", "Weld in new exhaust hangers"),
        ("Mechanic labour", "Remove the subframe"),
        ("Labor rate", "Rear brakes"),
        ("Hourly", ""),
        ("Shop hourly rate", "Fit a boost gauge"),
        ("Services:Mechanic rate", "Rear brakes"),
        # The text begins with work, so what follows doesn't make it one price.
        ("Mechanic rate", "Install headers - custom tune"),
        ("Mechanic rate", "Wire gauges and tune"),
        ("Mechanic rate", "Custom exhaust and make two hangers"),
        ("Mechanic rate", "Additional time for alignment"),
        ("Mechanic rate", "24 hrs for custom tune"),
        ("Mechanic rate", "Install 3.73 gears and 2.25 exhaust"),  # sizes, not money
        ("MR-1", "Mechanic rate"),  # a number where the name should be
    ],
    "fee": [
        ("3% charge", ""),
        ("3 % charge", "Paid by card"),
        ("Credit card charge", ""),
    ],
    "service": [
        ("Outsourced welding", ""),
        ("Outsourced", "Driveline shortened"),
        ("Powder coat", "Valve covers, gloss black"),
        ("Powdercoat", ""),
        ("Detail", ""),
        ("Detail", "Inside and out"),
        ("Tires mount and balance", ""),
        ("Tire mount & balance", "Set of four"),
        ("ECU unlock", ""),
        ("TCM unlock", "For the transmission tune"),
        ("ECU/TCM unlock", ""),
        ("Credits", "For the custom tune"),
        ("Tuning credits", ""),
    ],
    "material": [
        ("Dex-Cool", ""),
        ("DexCool", "Two gallons"),
        ("Brake clean", ""),
        ("Brake Clean", "Two cans"),
        ("Fuel", ""),
    ],
    "part": [
        ("Fuel wheels", ""),  # a make of wheel, not something burned
        ("Fuel wheels", "18x9 matte black"),
    ],
}

# The shop's words were read right before change 2.4b, and they stay so.
KEPT: list[tuple[str, str, str]] = [
    ("Mechanic labor", "", "hours"),
    ("Labor rate", "", "hours"),
    ("Labor", "Install headers and gaskets", "hours"),
    ("4% Card fee", "", "fee"),
    ("Card surcharge", "", "fee"),
    ("Hazmat Fee", "", "fee"),
    ("Shipping", "", "fee"),
    ("Fuel surcharge", "", "fee"),
    ("Machine shop", "", "service"),
    ("Job supplies", "", "material"),
    ("Fuel pump", "", "part"),
    ("Fuel filter", "", "part"),
    ("Fuel line", "Feed side", "part"),
    ("Credit", "", "unknown"),  # money given back, not tuning credits
    ("Store credit", "Returned core", "unknown"),
    ("Credits", "Returned core", "unknown"),
    ("Credits", "Tune refund", "unknown"),
    ("Tuning credits", "Refund", "unknown"),
    ("Job details", "", "unknown"),
]

# Close to the shop's words for labor, and the quantity is not hours that the shop worked.
NOT_THE_SHOPS_LABOR: list[Row] = [
    # A thing or a fee whose name holds one of the words.
    ("Mechanic gloves", ""),
    ("Mechanics wire", ""),
    ("Mechanic stool", ""),
    ("Mechanic's creeper", ""),
    ("Mechanic tool set", ""),
    ("Spring rate kit", ""),
    ("High rate spring", "Rear"),
    ("Progressive rate springs", ""),
    ("High flow rate pump", ""),
    ("Flow rate sensor", ""),
    ("Rate limiter module", ""),
    ("Tech 2 cable", ""),
    ("Tech 2", "Scan tool cable"),
    ("Technician kit", ""),
    ("Tech fee", ""),
    ("High tech sealant", ""),
    ("Shop rags", ""),
    ("Shop towels", "One roll"),
    ("Shop supplies", "Mechanic rate jobs"),
    ("Shop fee", ""),
    ("Shop press plate", ""),
    ("Labor saver clamp", ""),
    ("Hourly storage fee", ""),
    ("Core charge", "Mechanic rate does not apply"),
    ("Shipping", "Rate quoted by the carrier"),
    ("QVX-2207", "Tech spec spring rate 450"),
    # One price, not time.
    ("Flat rate", ""),
    ("Flat shop rate", ""),
    ("Set price", "Mechanic work"),
    ("Mechanic rate", "Flat rate"),
    ("Mechanic rate", "Set price for the header job"),
    ("Mechanic rate", "Fixed price"),
    ("Mechanic rate", "$450 for the job"),
    ("Technician rate", "Package price"),
    ("Tech rate", "Flat fee for the tune"),
    ("Shop rate", "Lump sum"),
    ("Mechanic labor", "Price as agreed"),
    ("Labor rate", "Deposit"),
    ("Flat labor rate", ""),
    ("Mechanic rate", "Flat labor rate"),
    ("Mechanic rate", "Down payment"),
    ("Mechanic rate", "Discounted"),
    # The text names only a service, a material or another shop's work.
    ("Mechanic rate", "Custom tune"),
    ("Mechanic rate", "Coolant flush"),
    ("Mechanic labor", "Custom tune"),
    ("Mechanic labour", "Dyno tune"),
    ("Tech rate", "ECU tune"),
    ("Labor rate", "Coolant flush"),
    ("Labour rate", "Alignment"),
    ("Hourly", "Custom tune"),
    ("Hourly rate", "Custom tune"),
    ("Labor:Mechanic rate", "Alignment"),
    ("Services:Mechanic rate", "Dyno tune"),
    ("Mechanic rate", "Towing"),
    ("Mechanic rate", "Tuning credits"),
    ("Shop rate", "Machine shop"),
    ("Mechanic rate", "Job supplies"),
    ("Mechanic rate", "Shop supplies"),
    ("Mechanic labor", "Outside shop bill"),
    ("", "Mechanic rate Custom tune"),
    # Paid already, or an amount of money.
    ("Mechanic rate", "Prepaid"),
    ("Mechanic rate", "Balance due"),
    ("Mechanic rate", "Included"),
    ("Tech labor", "Minimum"),
    ("Mechanic rate", "Exhaust 450.00 total"),
    ("Labor", "Exhaust 1,450.00"),
    ("Labor", "Exhaust 450 total"),
    # A share of another amount.
    ("3% charge", "Mechanic rate and parts"),
    ("4% Card fee", "On the mechanic rate"),
    ("Shop supplies", "10% of mechanic rate"),
    ("Mechanic rate discount", "10%"),
    ("Shop rate", "5% surcharge"),
    # Hours of something else, or a count of something else.
    ("Battery", "20 hour rate"),
    ("Dyno rental", "3 hours x 2 days"),
    ("Mechanic rate", "Tire rotation x 4"),
    ("Hour meter", "Shop rate display"),
    ("Storage", "48 hours at the shop rate"),
    ("Storage", "Hourly rate"),
    ("", "Hourly storage"),
    ("Lift rental", "Shop rate"),
    ("Mechanic rate", "Per tire"),
    ("Mechanic rate", "Injectors cleaned, qty 4"),
    ("Mechanic rate", "Tires mounted and balanced"),
    ("Mechanic rate", "Tire mounting & balancing"),
    ("Outsourced labor", ""),
    ("Mechanic rate", "Outsourced to a welder"),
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


@pytest.mark.parametrize(
    ("item", "description", "kind"),
    [(*row, kind) for kind, rows in SHOP_ROWS.items() for row in rows],
)
def test_the_shops_own_words_are_read(item: str, description: str, kind: str) -> None:
    assert guess(item, description) == kind
    assert guess(item.upper(), description.upper()) == kind
    assert guess(f" {item.lower()} ", description.lower()) == kind


@pytest.mark.parametrize(("item", "description", "kind"), KEPT)
def test_the_shops_other_words_stay_as_they_were(item: str, description: str, kind: str) -> None:
    assert guess(item, description) == kind


@pytest.mark.parametrize(("item", "description"), NOT_THE_SHOPS_LABOR)
def test_words_like_the_shops_labor_are_not_hours(item: str, description: str) -> None:
    assert guess(item, description) != "hours"
    assert guess(item.upper(), description.upper()) != "hours"


@pytest.mark.parametrize("item", ["", "QVX-1"])
@pytest.mark.parametrize(
    "description",
    [
        "Mechanic labor and parts",
        "Mechanic labor total",
        "Technician labor included",
        "Mechanic labor warranty",
        "Mechanic rate and parts",
        "Mechanic rate total",
        "Mechanic labor w/ parts",
    ],
)
def test_one_price_in_a_single_column_is_not_hours(item: str, description: str) -> None:
    assert guess_kind(item, description) == "unknown"


@pytest.mark.parametrize("blank", ["\n", " ", "\t \n"])
def test_a_long_blank_text_is_read_at_once(blank: str) -> None:
    start = time.perf_counter()
    assert guess_kind("Labor", "Rear" + blank * 100_000 + "brakes") == "hours"
    assert time.perf_counter() - start < 1


@pytest.mark.parametrize(("name", "document"), DOCUMENTS)
def test_only_the_labor_rows_of_whole_documents_are_hours(name: str, document: str) -> None:
    rows = [(item, text) for number, item, text, *_ in JOBS[name][document]["rows"] if number]
    labor = [row for row in rows if guess(*row) == "hours"]
    assert labor == [row for row in rows if row[0] == "Shop labour"]
