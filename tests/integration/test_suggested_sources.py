"""What the quote says about a suggested value, and when one has to stay away (change 2.5b).

The shop, its records and the scripted model are those of `test_similar_jobs.py`.
"""

from typing import Any

from tests.integration import test_similar_jobs as similar
from tests.integration.test_quote_chat import Call, add, new
from tests.integration.test_similar_jobs import (
    ASK,
    CAMRY,
    JOBS,
    MUSTANG,
    Garage,
    below,
    bill,
    job,
    labor,
    newest,
    start,
    tell,
)
from tests.integration.test_suggested_quotes import row

shop = similar.shop

CAR = JOBS["clutch"]["car"]
DIFFERENT = "suggested from a different vehicle"


def many(line: str, quantity: str) -> Call:
    return "change_line", {"line": line, "action": "set_quantity", "quantity": quantity}


def sell(shop: Garage, ref: str, name: str, count: str, amount: str, car: Any = CAR) -> None:
    """A past job with this one part, which has no number."""
    bill(shop, ref, f"Job {ref}", car, [["Part", name, count, amount, "part"]])


# --- Where it comes from ------------------------------------------------------------------


def test_a_price_by_name_shows_the_past_vehicle(shop: Garage) -> None:
    """Only the name says that it is the same part. A part number needs no vehicle."""
    lines = add(new("part", "Pilot bearing"), new("part", "Bearing PB-77"))
    reply = start(shop, ASK, [job(MUSTANG, "Clutch"), lines])
    assert "(2015 Ford Mustang GT 5.0L)" in row(reply, 1)
    assert "(2015 Ford" not in row(reply, 2)
    named, numbered = newest(shop).saved()["document"]["lines"]
    assert named["suggested"]["differs"] == "2015 Ford Mustang GT 5.0L", "for the page"
    assert numbered["suggested"]["differs"] == ""


def test_the_engine_decides_between_two_prices(shop: Garage) -> None:
    six = JOBS["water pump"]["car"] | {"engine": "3.5L"}
    sell(shop, "A", "Knock sensor", "1", "61.00", JOBS["water pump"]["car"])
    sell(shop, "B", "Knock sensor", "1", "84.00", six)
    reply = start(shop, "Sensor", [job(CAMRY, "Sensor"), add(new("part", "Knock sensor"))])
    assert "**needs your price**" in row(reply, 1)
    reply = tell(shop, "It is the 2.5", [job(CAMRY | {"engine": "2.5L"}, "Sensor")])
    assert "| $61.00 |" in row(reply, 1)


def test_a_past_row_with_more_work_is_shown(shop: Garage) -> None:
    rows = [["Labor", "Replace front pads and rotors", "2", "240.00", "hours"]]
    bill(shop, "A", "Brakes, " + "x" * 140, CAR, rows)
    lines = add(labor("Replace front pads"), labor("Replace clutch"))
    reply = start(shop, "Pads", [job(MUSTANG, "Front pads"), lines])
    assert "| 2 hr |" in row(reply, 1)
    assert "Suggested from Brakes, xxx" in row(reply, 1)
    assert "“Replace front pads and rotors”" in row(reply, 1), "whatever the length of the title"
    assert "“" not in row(reply, 2), "that row says no more than the work"


def test_two_past_vehicles_on_one_line_are_one_sentence(shop: Garage) -> None:
    for year, hours in ((2013, "3"), (2014, "5")):
        rows = [["Labor", "Replace starter", hours, "9.00", "hours"]]
        bill(shop, str(year), f"Starter {year}", CAR | {"year": year}, rows)
    lines = add(labor("Replace starter"), labor("Replace clutch"))
    reply = start(shop, "Starter", [job(MUSTANG, "Starter"), lines])
    assert "| 4 hr |" in row(reply, 1)
    assert below(reply).count(DIFFERENT) == 1
    assert "2013, not 2015; 2014, not 2015." in below(reply)


# --- A set, and one piece -----------------------------------------------------------------


def test_the_price_of_a_set_is_only_for_a_line_with_one(shop: Garage) -> None:
    sell(shop, "A", "Glow plugs", "1", "96.00")
    sell(shop, "B", "Brake pads", "1", "80.00")
    lines = add(
        new("part", "Glow plugs"), new("part", "Glow plugs", "8"), new("part", "Brake pads")
    )
    reply = start(shop, "8 glow plugs and brake pads", [job(MUSTANG, "Plugs"), lines])
    assert "| 1 | $96.00 | $96.00 |" in row(reply, 1)
    assert "| 8 |  | **needs your price** |" in row(reply, 2)
    assert "| 1 | $80.00 | $80.00 |" in row(reply, 3)
    reply = tell(shop, "8 of the first", [many("L1", "8")])
    assert "| 8 |  | **needs your price** |" in row(reply, 1)
    assert "$768.00" not in reply


def test_a_quantity_typed_in_the_workspace_never_multiplies_a_set(shop: Garage) -> None:
    sell(shop, "A", "Glow plugs", "1", "96.00")
    start(shop, "Glow plugs", [job(MUSTANG, "Plugs"), add(new("part", "Glow plugs"))])
    quote = newest(shop)
    opened = quote.saved()
    opened["document"]["lines"][0]["quantity"] = "8"
    shown = quote.send("POST", "/progress", opened["document"])["lines"][0]
    assert shown["amount"] is None
    body = {"generation": opened["generation"], "document": opened["document"]}
    quote.send("PUT", quote.path, body)
    assert "suggested" not in quote.saved()["document"]["lines"][0]


# --- What the owner did stays -------------------------------------------------------------


def test_a_cleared_suggestion_stays_away_until_the_job_changes(shop: Garage) -> None:
    lines = add(new("part", "Pilot bearing"), labor("Replace clutch"))
    start(shop, ASK, [job(MUSTANG, "Clutch"), lines])
    quote = newest(shop)
    opened = quote.saved()
    for line in opened["document"]["lines"]:
        del line["suggested"]
    body = {"generation": opened["generation"], "document": opened["document"]}
    quote.send("PUT", quote.path, body)
    # The assistant often words the same work another way.
    for work in ("Clutch", "Replace clutch"):
        reply = tell(
            shop, "It is for Demo Customer", [job(MUSTANG, work, customer="Demo Customer")]
        )
        assert "**needs your price**" in row(reply, 1)
        assert "**needs the hours**" in row(reply, 2)
        assert "uggested" not in reply
    assert newest(shop).saved()["document"]["customer"] == "Demo Customer"
    reply = tell(shop, "It is a 2014", [job(MUSTANG | {"year": "2014"}, "Clutch")])
    assert "$23.00" in row(reply, 1)
    assert "| 11 hr |" in row(reply, 2)


def test_an_owners_cost_is_never_replaced_by_a_past_price(shop: Garage) -> None:
    """The $285 was for one. For two the app asks again, also after a corrected vehicle."""
    start(shop, ASK, [job(MUSTANG, "Clutch"), add(new("part", "Pilot bearing"))])
    cost = {"line": "L1", "words": "$285, that's my cost", "meaning": "supplier_cost"}
    reply = tell(shop, "$285, that's my cost", [("set_price", cost)])
    assert "$356.25" in row(reply, 1)
    reply = tell(shop, "Make it 2", [many("L1", "2")])
    assert "needs your price" in row(reply, 1)
    reply = tell(shop, "It is a 2014", [job(MUSTANG | {"year": "2014"}, "Clutch")])
    assert "needs your price" in row(reply, 1)
    assert "$23.00" not in reply
    assert row(reply, 1).endswith("|  |"), "the note about waiting is not for the owner"
    # Their cost alone still settles the line. After a selling price it would not.
    again = {"line": "L1", "words": "$285 each, my cost", "meaning": "supplier_cost"}
    reply = tell(shop, "$285 each, my cost", [("set_price", again)])
    assert "| 2 | $356.25 | $712.50 |" in row(reply, 1)


def test_a_typing_mistake_in_a_past_job_never_stops_the_chat(shop: Garage) -> None:
    """Hours or a price that no quote can hold are left out, and the rest is added."""
    much = "99999999"
    rows = [
        ["Labor", "Replace starter", much, "9.00", "hours"],
        ["Labor", "Replace flywheel", much, "9.00", "hours"],
        ["Labor", "R&R flywheel", much, "9.00", "hours"],
        ["Part", "Knock sensor", "0.0001", "9000000000.00", "part"],
    ]
    bill(shop, "A", "Starter and flywheel", CAR, rows)
    names = ("Replace starter", "Replace flywheel", "Replace clutch")
    lines = add(*map(labor, names), new("part", "Knock sensor"))
    reply = start(shop, "Starter", [job(MUSTANG, "Starter"), lines])
    assert "**needs the hours**" in row(reply, 1)
    assert "**needs the hours**" in row(reply, 2)
    assert "Replace clutch" in row(reply, 3)
    assert "**needs your price**" in row(reply, 4)
