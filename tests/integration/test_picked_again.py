"""What a corrected vehicle does to the parts that the app found by itself (change 2.5b).

The shop, its records and the scripted model are those of `test_similar_jobs.py`.
"""

from tests.integration import test_similar_jobs as similar
from tests.integration.test_quote_chat import add, new
from tests.integration.test_similar_jobs import (
    ASK,
    CAMRY,
    F150,
    MUSTANG,
    Garage,
    below,
    job,
    labor,
    newest,
    start,
    tell,
)
from tests.integration.test_suggested_quotes import row

shop = similar.shop


def test_a_part_found_by_its_name_leaves_with_the_vehicle(shop: Garage) -> None:
    """Its number was a guess for the Mustang. After a correction the app asks, or guesses again."""
    lines = add(new("part", "Pilot bearing"), new("part", "Bearing PB-77", "2"))
    reply = start(shop, ASK, [job(MUSTANG, "Clutch"), lines])
    assert "Pilot bearing (PB-77) | 1 | $23.00 | $23.00 | Suggested from" in row(reply, 1)
    reply = tell(shop, "Sorry, it is a 2012 Camry", [job(CAMRY, "Clutch")])
    assert "| 1 | Pilot bearing | 1 |  | **needs your price** |" in reply
    assert newest(shop).saved()["document"]["lines"][0]["code"] == ""
    reply = tell(shop, "No, it is the Mustang", [job(MUSTANG, "Clutch")])
    assert "Pilot bearing (PB-77) | 1 | $23.00 | $23.00 | Suggested from" in row(reply, 1)
    assert "Pilot bearing (PB-77) | 2 | $23.00 | $46.00 |" in row(reply, 2)
    assert "quantity suggested" in row(reply, 2), "the AI's own 2 is still marked"


def test_a_part_number_is_the_same_part_on_any_vehicle(shop: Garage) -> None:
    lines = add(new("part", "Bearing PB-77"), labor("Replace clutch"))
    for car in (F150, MUSTANG | {"year": "2014"}):
        reply = start(shop, "Bearing PB-77 and labor", [job(car, "Clutch"), lines])
        assert "Pilot bearing (PB-77) | 1 | $23.00 |" in row(reply, 1)
        assert "Line 1 is" not in below(reply), "so there is nothing to check"
    assert "**Line 2 is suggested from a different vehicle:** 2015, not 2014." in below(reply)


def test_another_year_and_another_engine_are_both_said(shop: Garage) -> None:
    truck = F150 | {"engine": "3.5L"}
    lines = add(labor("Front brakes"), new("part", "Front brake hardware kit"))
    reply = start(shop, "Front brakes, 2016 F-150 3.5", [job(truck, "Front brakes"), lines])
    assert "2014, not 2016" in below(reply)
    assert "F-150 5.0L, not F-150 3.5L" in below(reply)
    assert "| 2 | Front brake hardware kit | 1 |  | **needs your price** |" in reply


def test_a_vehicle_typed_over_in_the_workspace_is_pointed_out(shop: Garage) -> None:
    """The app can't read a vehicle from a text, and nothing there picks again."""
    start(shop, ASK, [job(MUSTANG, "Clutch"), add(labor("Replace clutch"))])
    quote = newest(shop)
    opened = quote.saved()
    document = opened["document"] | {"vehicle": "2016 F-150"}
    quote.send("PUT", quote.path, {"generation": opened["generation"], "document": document})
    reply = tell(shop, "Show it", [("show_quote", {})])
    assert "| 11 hr |" in row(reply, 1)
    assert "make and model of this quote not known yet" in below(reply)
