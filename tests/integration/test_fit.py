"""A part that may not fit waits for the owner (change 2.7, part c).

A part that comes from a job on another year or engine carries a concern, and so does a part
that stays on the quote when its vehicle changes. The chat names it below the quote, and a plain
yes to that quote confirms it. The shop, its records and the scripted model are those of
`test_similar_jobs.py`. Invented data only.
"""

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from estimator.tools.quote import SCHEMAS
from tests.integration import test_similar_jobs as similar
from tests.integration.test_live_conversations import listed
from tests.integration.test_missing_rates import as_0_11_0_reads_it
from tests.integration.test_newer_drafts import Quote, editable
from tests.integration.test_quote_chat import Call, add, new, noting
from tests.integration.test_similar_jobs import (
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
from tests.integration.test_suggested_quotes import (
    accept,
    export,
    refused,
    row,
    saved_as_a_copy,
    saved_in_workspace,
    started_from_history,
)
from tests.integration.test_workspace import API

shop = similar.shop

OLD_DRAFT = json.loads(
    (Path(__file__).parents[1] / "fixtures" / "draft_0_11_0.json").read_text(encoding="utf-8")
)
YES = accept("looks good")
SHOW: Call = ("show_quote", {})
OLDER = MUSTANG | {"year": "2014"}  # the past clutch job was on a 2015
CLUTCH = add(
    listed("Clutch kit", "QVX-30110"),
    new("part", "Pilot bearing"),
    listed("Brake and clutch fluid", "RBX-204", kind="material"),
    labor("Replace clutch"),
)
# 680.00 + 23.00 + 17.00 + 11 x 120.00 = 2040.00. Sales tax is 122.40.
TOTAL = "$2,162.40"


def doubts(reply: str) -> str:
    """What the app says below the quote about parts that may not fit, or nothing."""
    return "\n".join(line for line in below(reply).splitlines() if "Check the fit" in line)


def clutch(shop: Garage, car: dict[str, str], lines: Call = CLUTCH) -> str:
    known = job(car, "Clutch", customer="Demo Customer")
    return start(shop, f"Clutch on a {car['year']} Mustang GT", [known, lines])


def answer(shop: Garage, words: str, *calls: Call) -> tuple[dict[str, Any], str]:
    """The last tool result, and the reply."""
    seen: list[dict[str, Any]] = []
    reply = shop.say(words, list(calls), noting(seen, "All right."), chat=shop.name)
    return seen[0], reply


def press_accept(quote: Quote) -> Any:
    """The "Accept this quote" button."""
    body = {"generation": quote.saved()["generation"]}
    return quote.shop.client.post(f"{API}{quote.path}/accept", json=body)


def waits_for_the_fit(quote: Quote) -> None:
    """No PDF and no button, and both say why. Nothing changes."""
    before = quote.saved()
    pressed = press_accept(quote)
    assert pressed.status_code == 409
    assert "fit" in pressed.json()["detail"].casefold()
    assert "fit" in refused(quote).casefold()
    assert quote.saved() == before


def change_line(quote: Quote, index: int, **values: Any) -> None:
    """An edit on the page. It drops the owner's decision when what it was about changes."""
    body = editable(quote.send("GET", quote.path))
    body["document"]["lines"][index] |= {"decision": None} | values
    quote.send("PUT", quote.path, body)


# --- A part from another job ------------------------------------------------------------


def test_a_part_from_another_year_waits_for_a_yes(shop: Garage) -> None:
    """The row for 2.7 in docs/project/acceptance.md: a fitment problem blocks the PDF.

    One plain yes is enough. The app never asks a second question.
    """
    reply = clutch(shop, OLDER)
    assert f"**Total {TOTAL}**" in reply
    assert "Pilot bearing" in doubts(reply)
    assert "2015" in doubts(reply), "the year of the job that it comes from"
    assert "Clutch kit" not in doubts(reply), "the assistant found that one in the parts list"
    assert "fluid" not in doubts(reply)
    quote = newest(shop)
    waits_for_the_fit(quote)

    found, reply = answer(shop, "looks good", YES)
    assert "error" not in found
    assert found["needs_acceptance"] is False
    assert doubts(reply) == ""
    for _ in range(2):
        pdf = export(quote)
        assert TOTAL in pdf
        for private in ("Check the fit", "2015", "looks good"):
            assert private not in pdf, private


def test_the_owner_can_settle_it_on_the_page(shop: Garage) -> None:
    """The reason in the line's details, as for any other concern. Then the button works."""
    clutch(shop, OLDER)
    quote = newest(shop)
    line = quote.saved()["document"]["lines"][1]
    assert line["concern"]
    about = ("kind", "code", "description", "reference", "expected_code", "concern")
    decision = {key: line[key] for key in about}
    decision |= {"vehicle": quote.saved()["document"]["vehicle"], "reason": "Same bearing"}
    change_line(quote, 1, decision=decision)
    assert press_accept(quote).status_code == 200
    assert TOTAL in export(quote)


@pytest.mark.parametrize(
    ("car", "past"),
    [
        (OLDER, "2015"),
        (MUSTANG | {"engine": "5.2L"}, "5.0L"),
        (F150, "Mustang"),
    ],
    ids=["year", "engine", "model"],
)
def test_a_number_that_the_ai_took_from_a_past_job(
    shop: Garage, car: dict[str, str], past: str
) -> None:
    """The owner never wrote PB-77. It was right for the car of that job."""
    lines = add(new("part", "Pilot bearing PB-77"))
    reply = start(shop, "A pilot bearing", [job(car, "Pilot bearing"), lines])
    assert "| $23.00 | $23.00 |" in row(reply, 1)
    assert "Pilot bearing" in doubts(reply)
    assert past in doubts(reply)
    waits_for_the_fit(newest(shop))


def test_a_listed_part_that_was_found_through_a_past_job(shop: Garage) -> None:
    """The price is from the parts list. That it is this kit is known only from the 2014."""
    lines = add(new("part", "Front brake hardware kit"))
    reply = start(shop, "2016 F-150, front hardware kit", [job(F150, "Front brakes"), lines])
    assert "(HDK-19) | 1 | $18.00 | $18.00 | Parts list |" in row(reply, 1)
    assert "ardware kit" in doubts(reply)
    assert "2014" in doubts(reply)


def test_the_owners_own_price_says_nothing_about_the_fit(shop: Garage) -> None:
    """680.00 + 30.00 + 17.00 + 1320.00 = 2047.00. Sales tax is 122.82."""
    clutch(shop, OLDER)
    words = "sell the pilot bearing at $30"
    price = {"line": "L2", "words": words, "meaning": "selling_price"}
    reply = tell(shop, words, [("set_price", price)])
    assert "**Total $2,169.82**" in reply
    assert "Pilot bearing" in doubts(reply)
    waits_for_the_fit(newest(shop))


# --- What never asks ----------------------------------------------------------------------


def test_nothing_is_asked_without_a_doubt(shop: Garage) -> None:
    """Guard, except for the last one: the parts list, the same car, and the owner's own number."""
    brakes = add(
        listed("Front brake pads", "BPD-410"),
        listed("Front brake rotor", "RTR-552", "2"),
        labor("Replace front pads and rotors"),
    )
    reply = start(shop, "2016 F-150, front brakes", [job(F150, "Front pads and rotors"), brakes])
    assert doubts(reply) == ""
    assert doubts(clutch(shop, MUSTANG)) == ""
    lines = add(new("part", "Bearing PB-77"))
    said = "Bearing PB-77 for a 2014 Mustang GT"
    assert doubts(start(shop, said, [job(OLDER, "Bearing"), lines])) == ""
    assert "Check the fit" in clutch(shop, OLDER), "and this one does"


def test_filling_a_gap_in_the_vehicle_is_no_change(shop: Garage) -> None:
    """Guard. The live water pump: "it's the 2.5"."""
    lines = add(
        listed("Water pump", "WPM-233"),
        listed("Engine coolant", "CLT-GAL", "2", kind="material"),
        new("part", "Drive belt"),
        labor("Replace water pump"),
    )
    known = {"customer": "Demo Customer"}
    start(shop, "Water pump on a 2012 Camry", [job(CAMRY, "Water pump", **known), lines])
    reply = tell(shop, "it's the 2.5", [job(CAMRY | {"engine": "2.5L"}, "Water pump")])
    assert doubts(reply) == ""
    tell(shop, "looks good", [YES])
    assert "$748.36" in export(newest(shop))


# --- A concern of the AI ------------------------------------------------------------------


def test_the_ai_can_point_out_a_doubt(shop: Garage) -> None:
    """It names what to check. Only the owner settles it."""
    properties = SCHEMAS["add_lines"]["input_schema"]["properties"]["lines"]["items"]["properties"]
    assert "concern" in properties
    pads = listed("Front brake pads", "BPD-410") | {"concern": "Heavy duty brakes use others"}
    known = job(F150, "Front pads", customer="Demo Customer")
    reply = start(shop, "2016 F-150, front pads, parts only", [known, add(pads)])
    assert "Front brake pads" in doubts(reply)
    assert "Heavy duty brakes use others" in doubts(reply)
    waits_for_the_fit(newest(shop))
    tell(shop, "looks good", [YES])
    pdf = export(newest(shop))
    assert "$94.34" in pdf, "89.00 and 5.34 sales tax"
    assert "Heavy duty" not in pdf


def test_a_concern_holds_no_price(shop: Garage) -> None:
    """The AI's words are shown to the owner, so an amount in them would be one from the AI."""
    pads = listed("Front brake pads", "BPD-410") | {"concern": "The other ones are $120"}
    start(shop, "2016 F-150, front pads", [job(F150, "Front pads")])
    found, reply = answer(shop, "Add the pads", add(pads))
    assert "out of names" in found["error"]
    assert "120" not in reply


# --- The vehicle changes on a finished quote ---------------------------------------------


def finished(shop: Garage, car: dict[str, str]) -> Quote:
    """Accepted and exported. No value is only suggested any more, so nothing is picked again."""
    clutch(shop, car)
    tell(shop, "looks good", [YES])
    quote = newest(shop)
    assert TOTAL in export(quote)
    assert "suggested" not in json.dumps(quote.saved()["document"])
    return quote


V8 = MUSTANG | {"engine": "5.0L"}


@pytest.mark.parametrize(
    "car",
    [V8 | {"year": "2016"}, V8 | {"engine": "5.2L"}, F150 | {"engine": "5.0L"}],
    ids=["year", "engine", "model"],
)
def test_parts_that_stay_when_the_vehicle_changes_ask_again(
    shop: Garage, car: dict[str, str]
) -> None:
    """The riskiest case: every price is settled, and every part was picked for the old car."""
    quote = finished(shop, V8)
    reply = tell(shop, "Sorry, wrong car", [job(car, "Clutch")])
    assert f"**Total {TOTAL}**" in reply, "the owner has agreed to these values"
    for part in ("Clutch kit", "Pilot bearing"):
        assert part in doubts(reply), part
    for other in ("fluid", "Replace clutch"):
        assert other not in doubts(reply), "no part of the car"
    waits_for_the_fit(quote)
    found, reply = answer(shop, "looks good", YES)
    assert "error" not in found
    assert doubts(reply) == ""
    assert TOTAL in export(quote)


def test_every_change_of_the_vehicle_asks_again(shop: Garage) -> None:
    """A yes for the 2016 says nothing about the 2017."""
    quote = finished(shop, MUSTANG)
    for year in ("2016", "2017"):
        reply = tell(shop, f"It is a {year}", [job(MUSTANG | {"year": year}, "Clutch")])
        assert "Clutch kit" in doubts(reply)
        waits_for_the_fit(quote)
        assert doubts(tell(shop, "looks good", [YES])) == ""
        assert year in export(quote)


def test_an_unfinished_quote_asks_too(shop: Garage) -> None:
    """The kit was found for the Mustang. It keeps its price, so it has to be checked."""
    lines = add(listed("Clutch kit", "QVX-30110"), labor("Replace clutch"))
    clutch(shop, MUSTANG, lines)
    reply = tell(shop, "Sorry, it is a 2016 F-150", [job(F150, "Clutch")])
    assert "$680.00 | $680.00 |" in row(reply, 1)
    assert "Clutch kit" in doubts(reply)


def test_the_doubt_leaves_with_the_wrong_year(shop: Garage) -> None:
    """Nobody has agreed to the bearing yet, so it is picked again for the right car."""
    assert "Pilot bearing" in doubts(clutch(shop, OLDER, add(new("part", "Pilot bearing"))))
    reply = tell(shop, "Sorry, a 2015, parts only", [job(MUSTANG, "Clutch")])
    assert "| $23.00 | $23.00 |" in row(reply, 1)
    assert doubts(reply) == ""
    tell(shop, "looks good", [YES])
    assert "$24.38" in export(newest(shop))


@pytest.mark.parametrize(
    "change",
    [{"code": "PB-78"}, {"description": "Throwout bearing"}],
    ids=["number", "name"],
)
def test_another_part_on_the_line_asks_again(shop: Garage, change: dict[str, str]) -> None:
    quote = finished(shop, OLDER)
    change_line(quote, 1, **change)
    assert "fit" in refused(quote).casefold()
    waits_for_the_fit(quote)


def test_other_changes_keep_the_confirmed_fit(shop: Garage) -> None:
    """They need a new yes to the quote. The bearing is still the same one, on the same car."""
    assert "Pilot bearing" in doubts(clutch(shop, OLDER))
    tell(shop, "looks good", [YES])
    words = "sell the pilot bearing at $30"
    price = {"line": "L2", "words": words, "meaning": "selling_price"}
    reply = tell(shop, words, [("set_price", price)])
    assert "Not accepted yet" in reply
    assert doubts(reply) == ""
    reply = tell(shop, "It is for Demo Shop", [job(OLDER, "Clutch", customer="Demo Shop")])
    assert doubts(reply) == ""
    refusal = refused(newest(shop)).casefold()
    assert "accept" in refusal
    assert "fit" not in refusal


# --- What confirms it ---------------------------------------------------------------------


@pytest.mark.parametrize("words", ["Yes, it fits", "yes they fit"])
def test_a_yes_to_the_part_alone_settles_only_the_fit(shop: Garage, words: str) -> None:
    clutch(shop, OLDER)
    found, reply = answer(shop, "The hours are fine", accept("The hours are fine", "L4"))
    assert "error" not in found
    assert "Pilot bearing" in doubts(reply), "the hours say nothing about it"
    found, reply = answer(shop, words, accept(words, "L2"))
    assert "error" not in found
    assert doubts(reply) == ""
    assert "accept" in refused(newest(shop)).casefold(), "the quote needs its own yes"
    tell(shop, "looks good", [YES])
    assert TOTAL in export(newest(shop))


@pytest.mark.parametrize("words", ["Does it fit?", "No, it does not fit", "Not sure it fits"])
def test_anything_else_confirms_nothing(shop: Garage, words: str) -> None:
    clutch(shop, OLDER)
    for call in (accept(words), accept(words, "L2")):
        found, reply = answer(shop, words, call)
        assert "error" in found
        assert "Pilot bearing" in doubts(reply)
    waits_for_the_fit(newest(shop))


def test_a_concern_that_was_not_on_screen_is_not_confirmed(shop: Garage) -> None:
    """The owner goes back to an earlier reply. The same table there had no concern below it."""
    clutch(shop, MUSTANG)
    earlier = list(shop.history)
    quote = newest(shop)
    change_line(quote, 0, concern="Count the splines")
    reply = tell(shop, "Show it", [SHOW])
    assert "Count the splines" in doubts(reply), "a concern from the page shows in the chat"
    shop.history = earlier
    found, reply = answer(shop, "looks good", YES)
    assert "has not seen the quote" in found["error"]
    assert "Count the splines" in doubts(reply)
    waits_for_the_fit(quote)
    found, _ = answer(shop, "looks good", YES)
    assert "error" not in found, "now it was on screen"
    assert TOTAL in export(quote)


@pytest.mark.parametrize("route", [saved_in_workspace, saved_as_a_copy, started_from_history])
def test_no_route_loses_the_doubt(shop: Garage, route: Callable[[Quote], Quote]) -> None:
    clutch(shop, OLDER)
    quote = newest(shop)
    quote.pair = shop.client.get(API + "/approvals").json()[0]["id"]
    waits_for_the_fit(route(quote))


# --- 0.11.0 -------------------------------------------------------------------------------


def test_a_draft_of_0_11_0_opens_and_asks_nothing(shop: Garage) -> None:
    """That version saved it with a bearing from the 2015, on a 2014, and never asked."""
    start(shop, "Clutch on a 2014 Mustang GT", [job(OLDER, "Clutch")])
    quote = newest(shop)
    before = quote.replace_document(OLD_DRAFT)
    reply = tell(shop, "Show it", [SHOW])
    assert f"**Total {TOTAL}**" in reply
    assert doubts(reply) == ""
    assert quote.saved() == before, "opening changes nothing"
    assert TOTAL in export(quote)
    # Once the chat changes the vehicle, the new rule holds.
    reply = tell(shop, "It is a 2013", [job(MUSTANG | {"year": "2013"}, "Clutch")])
    assert "Clutch kit" in doubts(reply)
    assert "Pilot bearing" in doubts(reply)
    waits_for_the_fit(quote)


def test_a_doubt_holds_in_0_11_0_as_well(shop: Garage) -> None:
    """It checks `concern` and `decision` before an export, with the same rule as today."""
    clutch(shop, OLDER)
    quote = newest(shop)

    def open_there() -> list[bool]:
        old = as_0_11_0_reads_it(quote.saved()["document"])
        fields = ("kind", "code", "description", "reference", "expected_code", "concern")
        return [
            bool(line["concern"])
            and (
                line.get("decision") is None
                or line["decision"]["vehicle"] != old["vehicle"]
                or any(line["decision"][key] != line[key] for key in fields)
            )
            for line in old["lines"]
        ]

    assert open_there() == [False, True, False, False]
    tell(shop, "looks good", [YES])
    assert open_there() == [False] * 4
