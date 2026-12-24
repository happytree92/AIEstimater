"""Only a part's own number finds its price. When the records are unclear, the app asks.

The shop, its records and the scripted model are those of `test_similar_jobs.py`. It charged 23.00
for the pilot bearing PB-77 on the clutch job, its oldest record.
"""

import pytest

from tests.integration import test_similar_jobs as similar
from tests.integration.test_quote_chat import add, new
from tests.integration.test_similar_jobs import (
    ASK,
    CAMRY,
    F150,
    MUSTANG,
    Garage,
    bill,
    job,
    list_parts,
    newest,
    start,
    tell,
)
from tests.integration.test_suggested_quotes import row

shop = similar.shop

NAME = "Pilot bearing, replaces PB-76"
ASKS = "**needs your price**"


def sell(shop: Garage, ref: str, item: str, name: str, amount: str) -> None:
    """A newer past job with this one part, on no vehicle that the shop entered."""
    bill(shop, ref, f"Job {ref}", None, [[item, name, "1", amount, "part"]])


def quoted(shop: Garage, name: str, quantity: str = "1", **values: str) -> str:
    lines = add(new("part", name, quantity, **values))
    return row(start(shop, ASK, [job(F150, "Clutch"), lines]), 1)


def test_a_part_never_gets_the_past_price_of_the_one_it_replaces(shop: Garage) -> None:
    sell(shop, "A", "PB-78", NAME, "31.00")
    sell(shop, "B", "PB-76", "Pilot bearing", "19.00")
    for name in ("Pilot bearing PB-78", "PB-78"):
        assert "(PB-78) | 1 | $31.00 | $31.00 | Suggested from Job A |" in quoted(shop, name), name
    for name in ("replaces PB-76", "see PB-76", "fits PB-76", "PB-78, was PB-76"):
        assert ASKS in quoted(shop, f"Pilot bearing, {name}"), name


def test_a_part_never_gets_the_listed_price_of_the_one_it_replaces(shop: Garage) -> None:
    list_parts(shop, ("TEST-076", "PB-76", "Pilot bearing", "19.00"))
    sell(shop, "A", "PB-78", NAME, "31.00")
    assert "(PB-78) | 1 | $31.00 | $31.00 | Suggested from Job A |" in quoted(shop, "PB-78")
    # The line has the name from the invoice now. A corrected vehicle looks its price up again.
    reply = tell(shop, "It is a 2012 Camry", [job(CAMRY, "Clutch")])
    assert "(PB-78) | 1 | $31.00 | $31.00 | Suggested from Job A |" in row(reply, 1)


@pytest.mark.parametrize("name", ["Pilot bearing, see PB-76", "Bearing clips, fits PB-76", NAME])
def test_a_listed_price_needs_more_than_a_number_in_the_text(shop: Garage, name: str) -> None:
    list_parts(shop, ("TEST-076", "PB-76", "Pilot bearing", "19.00"))
    assert ASKS in quoted(shop, name)
    for right in ("Bearing PB-76", "F-150 pilot bearing PB-76", "2 pilot bearings PB-76"):
        assert "| $19.00 | $19.00 | Parts list |" in quoted(shop, right), right
    # The name stays on the line, and a corrected vehicle looks it up again.
    start(shop, ASK, [job(F150, "Clutch"), add(new("part", name))])
    assert ASKS in row(tell(shop, "It is a 2012 Camry", [job(CAMRY, "Clutch")]), 1)


def test_a_listed_part_without_a_number_only_mentions_one(shop: Garage) -> None:
    """Its price is 0.00 on the list, so the app looks at past jobs."""
    list_parts(shop, ("TEST-079", "Bearing clips", "Bearing clips, see PB-76", "0.00"))
    sell(shop, "B", "PB-76", "Pilot bearing", "19.00")
    assert ASKS in quoted(shop, "Bearing clips", part_id="TEST-079")


def test_the_ai_cannot_pick_the_part_that_ours_replaces(shop: Garage) -> None:
    list_parts(shop, ("TEST-076", "PB-76", "Pilot bearing 40 mm", "19.00"))
    wrong = add(new("part", "Pilot bearing PB-78, replaces PB-76", part_id="TEST-076"))
    assert ASKS in row(start(shop, ASK, [job(F150, "Clutch"), wrong]), 1)
    assert "Pilot bearing 40 mm" in shop.script.last()["ask"][0]
    for name in ("Pilot bearing", "Bearing PB-76"):
        assert "| $19.00 | $19.00 | Parts list |" in quoted(shop, name, part_id="TEST-076")


@pytest.mark.parametrize(
    ("name", "part"),
    [
        ("Brake pad clips, fits BP-501", ("TEST-1", "BP-501", "Front brake pads")),
        ("Oil filter gasket, fits OF-33", ("TEST-1", "OF-33", "Oil filter")),
        ("Clutch disc for CK-350", ("TEST-1", "CK-350", "Clutch kit")),
        ("Pilot bearing, was PB-76", ("TEST-1", "PB-76", "Pilot bearing")),
        ("Gasket for WP-21", ("TEST-1", "WP-21", "Water pump with gasket")),
        # The list only mentions this number.
        ("Pilot bearing PB-76", ("TEST-1", "PB-78", "Pilot bearing, replaces PB-76")),
        ("PB-76 Pilot bearing", ("TEST-1", "PB-78", "Pilot bearing, replaces PB-76")),
        ("Water pump F-250", ("TEST-1", "WP-21", "Water pump")),
        ("H11 headlight bulb", ("TEST-1", "BLB-4", "Headlight bulb H7")),
        # The gasket's description names the pump.
        ("Water pump WP-21", ("TEST-1", "WG-5", "Gasket for water pump WP-21")),
        ("WP-21 water pump", ("TEST-1", "WG-5", "Gasket for water pump WP-21")),
        ("Water pump 2008-2010", ("TEST-1", "WP-21", "Water pump, 2011-2017")),
        ("H11 bulb socket", ("TEST-1", "BLB-4", "Headlight bulb H11")),
        ("Clips BP2011", ("TEST-1", "BP2011", "Brake pads")),
    ],
)
def test_a_picked_part_needs_every_word_beside_a_number(
    shop: Garage, name: str, part: tuple[str, str, str]
) -> None:
    """The line stays open, the AI is told what to ask, and the other lines are kept."""
    list_parts(shop, (*part, "19.00"), ("TEST-2", "DB-5", "Drive belt", "52.00"))
    lines = add(new("part", name, part_id="TEST-1"), new("part", "Drive belt", part_id="TEST-2"))
    reply = start(shop, ASK, [job(F150, "Repair"), lines])
    assert ASKS in row(reply, 1)
    assert name in row(reply, 1), "the line keeps the name that it was given"
    assert "| $52.00 | $52.00 | Parts list |" in row(reply, 2)
    (ask,) = shop.script.last()["ask"]
    assert name in ask
    assert part[2] in ask


@pytest.mark.parametrize(
    ("name", "part"),
    [
        ("F-150 water pump WP-21", ("TEST-1", "WP-21", "Water pump")),
        ("Water pump for F-150", ("TEST-1", "WP-21", "Water pump")),
        ("Front brake pads", ("TEST-1", "BP-501", "Brake pads")),
        ("8x spark plugs", ("TEST-1", "SPK-7", "Spark plugs")),
        ("Engine oil 5W-30", ("TEST-1", "OIL-9", "Engine oil")),
        ("Pilot bearing PB-79", ("TEST-1", "Pilot bearing PB-79", "Bearing")),
        ("PB-90 Pilot bearing, replaces PB-76", ("TEST-1", "PB-90", NAME)),
        # The AI copies the name from the list. The number is in its own column there.
        (NAME, ("TEST-1", "PB-90", NAME)),
        ("Clips for BP-501", ("TEST-1", "BP-501", "Clips for BP-501")),
        # A size or a type with a digit in it, or a range of years. The list has them too.
        ("Clutch kit 2011-2017 F-150", ("TEST-1", "CK-9", "Clutch kit, 2011-2017 F-150 5.0L")),
        ("Clutch kit 2011-2017", ("TEST-1", "CK-9", "Clutch kit")),
        ("Clutch kit", ("TEST-1", "CK-9", "Clutch kit, 2011-2017")),
        ("Water pump gasket for WP-21", ("TEST-1", "WG-5", "Gasket for water pump WP-21")),
        ("Headlight bulb H11", ("TEST-1", "BLB-4", "F-150 headlight bulb H11")),
        ("H11 headlight bulb", ("TEST-1", "BLB-4", "Headlight bulb H11")),
        ("2 H11 headlight bulbs", ("TEST-1", "BLB-4", "Headlight bulb H11")),
        ("Brake fluid DOT4", ("TEST-1", "BF-1", "Brake fluid DOT4, 1 qt")),
        ("R134a refrigerant", ("TEST-1", "RF-1", "Refrigerant R134a")),
        ("Bolt 10mm", ("TEST-1", "BT-1", "Bolt 10mm")),
    ],
)
def test_a_picked_part_with_its_own_name_or_number_stays(
    shop: Garage, name: str, part: tuple[str, str, str]
) -> None:
    list_parts(shop, (*part, "19.00"))
    assert "| $19.00 | $19.00 | Parts list |" in quoted(shop, name, part_id="TEST-1")


@pytest.mark.parametrize(("code", "listed"), [("PB-78", NAME), (NAME, "")])
def test_a_yes_to_the_part_puts_it_on_the_quote_once(shop: Garage, code: str, listed: str) -> None:
    """As the AI is told to do it: remove the open line, and add it by the list's name."""
    list_parts(shop, ("TEST-1", code, listed, "31.00"))
    asked = add(new("part", "Pilot bearing PB-99", part_id="TEST-1"))
    assert ASKS in row(start(shop, ASK, [job(F150, "Clutch"), asked]), 1)
    (ask,) = shop.script.last()["ask"]
    assert f"remove this line and add it again as “{NAME}”" in ask
    remove = ("change_line", {"line": "L1", "action": "remove", "quantity": ""})
    reply = tell(shop, "Yes, that one", [remove, add(new("part", NAME, part_id="TEST-1"))])
    assert "| $31.00 | $31.00 | Parts list |" in row(reply, 1)
    assert len(newest(shop).saved()["document"]["lines"]) == 1
    assert "ask" not in shop.script.last()


def test_a_picked_oil_of_another_grade_is_asked_about(shop: Garage) -> None:
    list_parts(shop, ("TEST-1", "OIL-9", "Engine oil 5W-30", "9.00"))
    for grade in ("0W-20", "0w20"):
        wrong = add(new("part", f"Engine oil {grade}", part_id="TEST-1"))
        assert ASKS in row(start(shop, ASK, [job(F150, "Oil change"), wrong]), 1), grade
        assert "Engine oil 5W-30" in shop.script.last()["ask"][0], grade
    for right in ("Engine oil 5W-30", "Engine oil 5W30", "Engine oil"):
        assert "| $9.00 | $9.00 | Parts list |" in quoted(shop, right, part_id="TEST-1"), right


def test_an_invoice_without_a_grade_does_not_lead_to_another_one(shop: Garage) -> None:
    """The invoice fits the line and the list, and those two name different oils."""
    list_parts(shop, ("TEST-1", "OIL-9", "Engine oil 5W-30", "9.00"))
    sell(shop, "A", "OIL-9", "Engine oil", "7.00")
    quoted(shop, "Engine oil 0W-20")
    quote = newest(shop)
    opened = quote.saved()
    opened["document"]["lines"][0]["code"] = "OIL-9"
    body = {"generation": opened["generation"], "document": opened["document"]}
    quote.send("PUT", quote.path, body)
    reply = tell(shop, "It is a 2012 Camry", [job(CAMRY, "Clutch")])
    assert "$9.00" not in row(reply, 1)


def test_a_line_as_it_is_listed_finds_its_price(shop: Garage) -> None:
    list_parts(shop, ("TEST-1", "PB-90", NAME, "31.00"), ("TEST-2", "PB-76", "Bearing", "19.00"))
    assert "(PB-90) | 1 | $31.00 | $31.00 | Parts list |" in quoted(shop, f"PB-90 {NAME}")
    assert ASKS in quoted(shop, "PB-76 Pilot bearing, replaces PB-90")


def test_a_part_listed_without_a_price_finds_only_its_own_number(shop: Garage) -> None:
    list_parts(shop, ("TEST-078", "PB-78", "Pilot bearing, see PB-76", "0.00"))
    sell(shop, "A", "PB-78", "Pilot bearing", "31.00")
    sell(shop, "B", "PB-76", "Pilot bearing", "19.00")
    for given in ({}, {"part_id": "TEST-078"}):
        assert "| 1 | $31.00 | $31.00 |" in quoted(shop, "Pilot bearing PB-78", **given), given


def test_a_row_with_only_a_part_number_may_be_a_set(shop: Garage) -> None:
    """A PDF without a description repeats the item there. One plug, or eight?"""
    sell(shop, "A", "SPX-9", "SPX-9", "48.00")
    assert "| 1 | $48.00 | $48.00 |" in quoted(shop, "SPX-9")
    assert ASKS in quoted(shop, "SPX-9", "8")


@pytest.mark.parametrize("name", ["Pilot bearing PB-77", "Pilot bearing"])
def test_another_name_for_the_same_number_is_asked_about(shop: Garage, name: str) -> None:
    """It may be another part or a new name. The older 23.00 would look right either way."""
    lines = add(new("part", name))
    ours = [job(MUSTANG, "Clutch"), lines]
    assert "| $23.00 | $23.00 |" in row(start(shop, ASK, ours), 1)
    sell(shop, "A", "PB-77", "Input shaft brg", "31.00")
    assert ASKS in row(start(shop, ASK, ours), 1)
    assert "| $31.00 | $31.00 |" in quoted(shop, "PB-77"), "without a name there is no doubt"
    sell(shop, "B", "PB-77", "Bearing, pilot", "27.00")
    assert "| $27.00 | $27.00 |" in row(start(shop, ASK, ours), 1), "the newest is clear again"


def test_a_record_with_only_a_part_number_needs_more_than_a_text(shop: Garage) -> None:
    """Nothing there says that clips are not the part. In its own column the number is enough."""
    sell(shop, "A", "SPX-9", "SPX-9", "48.00")
    list_parts(shop, ("TEST-050", "BP-501", "", "89.00"))
    assert "| $89.00 | $89.00 | Parts list |" in quoted(shop, "BP-501")
    for name in ("Brake pad clips, fits BP-501", "Spark plug clips, fits SPX-9"):
        assert ASKS in quoted(shop, name), name
    quoted(shop, "Spark plugs")
    quote = newest(shop)
    opened = quote.saved()
    opened["document"]["lines"][0]["code"] = "SPX-9"
    body = {"generation": opened["generation"], "document": opened["document"]}
    quote.send("PUT", quote.path, body)
    reply = tell(shop, "It is a 2012 Camry", [job(CAMRY, "Clutch")])
    assert "| 1 | Spark plugs (SPX-9) | 1 | $48.00 | $48.00 |" in row(reply, 1)


def test_a_free_part_with_another_name_is_asked_about_too(shop: Garage) -> None:
    sell(shop, "A", "PB-77", "Input shaft brg", "0.00")
    for name in ("Pilot bearing PB-77", "Pilot bearing"):
        reply = start(shop, ASK, [job(MUSTANG, "Clutch"), add(new("part", name))])
        assert ASKS in row(reply, 1), name
