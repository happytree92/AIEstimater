"""The app picks the past job by itself (ADR-0042, change 2.5b). Invented data only.

A scripted model plays the chat, as in `test_quote_chat.py`. It names no past row, or a wrong
one. The rules for picking are in `tests/unit/test_similar.py`. The records are in
`tests/fixtures/past_jobs.json`: labor is 120.00 an hour and sales tax 6 %.
"""

import csv
import json
from collections.abc import Iterator
from contextlib import contextmanager
from decimal import Decimal
from io import StringIO
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from estimator.api.app import create_app
from estimator.api.services import build_services
from estimator.tools.render import START
from tests.conftest import MemoryRecorder, make_settings
from tests.integration.conftest import Copies, reset_schema
from tests.integration.test_newer_drafts import Quote
from tests.integration.test_quote_chat import Call, Script, Shop, Step, add, new
from tests.integration.test_retrieval_boundary import decide
from tests.integration.test_suggested_quotes import accept, row
from tests.integration.test_workspace import ADMIN, API, OWNER, login, sample_pdf

DATA = json.loads((Path(__file__).parents[1] / "fixtures" / "past_jobs.json").read_text())
JOBS: dict[str, dict[str, Any]] = {job["name"]: job for job in DATA["jobs"]}
# The three jobs of the live conversations, and one with rows for plugs, oil and a belt.
RECORDS = ("clutch", "front brakes", "water pump", "head gaskets")
PARTS = {number: key for key, number, _, _ in DATA["parts"]}  # the part IDs by part number

ASK = "Need a clutch in a 2015 Mustang GT"
MUSTANG = {"year": "2015", "make": "Ford", "model": "Mustang GT", "engine": ""}
F150 = {"year": "2016", "make": "Ford", "model": "F-150", "engine": ""}
CAMRY = {"year": "2012", "make": "Toyota", "model": "Camry", "engine": ""}


class Garage(Shop):
    """The shop, and the chat that is open now."""

    name = ""


def list_parts(shop: Shop, *changes: tuple[str, str, str, str]) -> None:
    """Import the parts list, with these entries added or changed."""
    rows = {part[0]: part for part in (*DATA["parts"], *changes)}
    output = StringIO()
    writer = csv.writer(output)
    writer.writerow(["QuickBooks Item ID", "Item Name", "Description", "Sales Price", "Taxable"])
    writer.writerows([*part, "Yes"] for part in rows.values())
    body = {"content": output.getvalue(), "confirm": True}
    shop.client.post(API + "/inventory", json=body).raise_for_status()


def bill(shop: Shop, ref: str, label: str, car: dict[str, Any] | None, rows: list[Any]) -> int:
    """An approved past job, imported from two PDFs the way the owner does it."""
    keys = ("item", "description", "quantity", "amount")
    lines = [dict(zip(keys, billed[:4], strict=True)) for billed in rows]
    total = str(sum(Decimal(line["amount"]) for line in lines))
    papers = {
        kind: {"ref": name + ref, "subtotal": total, "total": total, "lines": lines}
        for kind, name in (("estimate", "Q-"), ("invoice", "I-"))
    }
    body = {
        "original": sample_pdf("Estimate", "Q-" + ref, "45.00"),
        "invoice": sample_pdf("Invoice", "I-" + ref, "45.00"),
        "categories": [billed[4] for billed in rows],
        "confirmation": papers | {"verified": True, "label": label, "note": "Invented"},
        "car": car,
    }
    saved = shop.client.post(API + "/pairs", json=body)
    saved.raise_for_status()
    decide(shop.client, saved.json()["id"], "approve_pair")
    return int(saved.json()["id"])


@contextmanager
def opened(database: str) -> Iterator[Garage]:
    settings = make_settings(database_url=database, workspace_password=OWNER, admin_password=ADMIN)
    services = build_services(settings)
    script, recorder = Script(), MemoryRecorder()
    services.llm, services.recorder = script, recorder
    with TestClient(create_app(settings, services)) as client:
        login(client, ADMIN)
        shop = Garage(client, script, recorder)
        shop.database = database
        yield shop


def fill(database: str) -> None:
    with opened(database) as shop:
        shop.client.put(API + "/settings", json=DATA["settings"]).raise_for_status()
        list_parts(shop)
        for name in RECORDS:
            bill(shop, name, JOBS[name]["label"], JOBS[name]["car"], JOBS[name]["billed"])


@pytest.fixture
def shop(database_url: str, copies: Copies) -> Iterator[Garage]:
    """The shop of the live conversations, with its settings, parts list and past jobs."""
    with opened(copies.start("similar", fill)) as shop:
        yield shop
    reset_schema(database_url)


def job(car: dict[str, str], work: str, **values: Any) -> Call:
    return "set_job", {"customer": "", "new_quote": False, "work": work} | car | values


def look(car: dict[str, str], work: str) -> Call:
    return "find_past_jobs", {"work": work} | car


def labor(description: str, **values: str) -> dict[str, str]:
    return new("labour", description, "", **values)


def start(shop: Garage, said: str, *steps: Step) -> str:
    """The first reply in a new chat."""
    shop.history.clear()
    shop.name = f"chat-{len(shop.script.requests)}"
    return tell(shop, said, *steps)


def tell(shop: Garage, said: str, *steps: Step) -> str:
    return shop.say(said, *steps, "All right.", chat=shop.name)


def newest(shop: Garage) -> Quote:
    return Quote(shop, number=shop.client.get(API + "/estimates").json()[0]["id"])


def below(reply: str) -> str:
    """What the app says under the lines of the quote."""
    return reply.partition(START)[2].rpartition("\n| ")[2].partition("\n")[2]


# --- The first reply ----------------------------------------------------------------------


def test_a_clutch_has_a_full_total_in_the_first_reply(shop: Garage) -> None:
    """The row for 2.5 in docs/project/acceptance.md. The model names no past row at all.

    680.00 + 23.00 + 17.00 + 11 x 120.00 = 2040.00. Sales tax is 122.40.
    """
    lines = add(
        new("part", "Clutch kit", part_id=PARTS["QVX-30110"]),
        new("part", "Pilot bearing"),
        new("material", "Brake and clutch fluid", part_id=PARTS["RBX-204"]),
        labor("Replace clutch"),
    )
    reply = start(shop, ASK, [look(MUSTANG, "Clutch")], [job(MUSTANG, "Clutch"), lines])
    assert "**Total $2,162.40**" in reply
    label = JOBS["clutch"]["label"]
    assert "| 1 | $680.00 | $680.00 | Parts list |" in row(reply, 1)
    assert "Pilot bearing (PB-77)" in row(reply, 2)
    assert f"| 1 | $23.00 | $23.00 | Suggested from {label}" in row(reply, 2)
    assert f"| 11 hr | $120.00/hr | $1,320.00 | Suggested from {label}" in row(reply, 4)
    assert "**needs" not in reply
    assert ", not " not in below(reply), "it was the same car"

    kit, bearing, _, hours = newest(shop).saved()["document"]["lines"]
    assert "suggested" not in kit
    assert (bearing["unit_price"], bearing["suggested"]["unit_price"]) == (None, "23.00")
    assert (hours["quantity"], hours["suggested"]["quantity"]) == (None, "11")
    assert hours["hours_confirmed"] is False
    assert (hours["suggested"]["source"], hours["suggested"]["jobs"]) == (label, 1)

    reply = tell(shop, "looks good", [accept("looks good")])
    assert "**Total $2,162.40**" in reply
    assert "uggested" not in reply
    sent = json.dumps([request.messages for request in shop.script.requests])
    assert not [price for price in ("680", "23.00", "$", "2,162") if price in sent]


def test_unrelated_work_waits_for_the_owner(shop: Garage) -> None:
    """The head gasket job has a row for each of these, and took 22 hours."""
    names = ("Replace spark plugs", "Oil change", "Replace drive belt", "Replace head gaskets")
    lines = add(*map(labor, names))
    said = "Plugs, oil change and a belt on a 2015 Mustang GT"
    reply = start(shop, said, [job(MUSTANG, "Plugs, oil change, belt"), lines])
    for position in (1, 2, 3):
        assert "**needs the hours**" in row(reply, position)
    assert "| 22 hr |" in row(reply, 4), "only the work that they were for"


# --- A past row that the model names ------------------------------------------------------


# The vehicle, the new line, the row that the model names for it, and what must not appear.
WRONG_ROWS = [
    (MUSTANG, labor("Replace front brakes"), "clutch", 3, "11 hr"),
    (CAMRY, labor("Replace drive belt"), "water pump", 3, "4 hr"),
    (F150, labor("Replace clutch"), "clutch", 3, "11 hr"),
    # The right work. If it gets hours, then those of its own job.
    (CAMRY, labor("Replace water pump"), "clutch", 3, "11 hr"),
    (MUSTANG, new("part", "Release bearing"), "clutch", 1, "23.00"),  # both are bearings
    (MUSTANG, new("part", "Flywheel"), "clutch", 1, "23.00"),
    (CAMRY, new("part", "Spark plugs", "4"), "head gaskets", 0, "312.00"),
]


def test_a_wrong_past_row_gives_nothing(shop: Garage) -> None:
    """The app may refuse the line or leave it open. It never takes the value or the name."""
    listed = shop.client.get(API + "/approvals").json()
    keys = {pair["label"]: pair["id"] for pair in listed}
    taken = []
    for car, line, name, index, wrong in WRONG_ROWS:
        label = JOBS[name]["label"]
        lines = add(line | {"past_line": f"{keys[label]}.{index}"})
        start(shop, "One thing on this car", [job(car, line["description"]), lines])
        reply = tell(shop, "Show it", [("show_quote", {})])
        assert START in reply
        taken += [(line["description"], bad) for bad in (wrong, label, "PB-77") if bad in reply]
    assert taken == []


# --- The vehicle of the past job ----------------------------------------------------------


def test_another_year_or_engine_is_said_below_the_quote(shop: Garage) -> None:
    """It is worked out when the quote is drawn, so it follows a corrected vehicle.

    2.5 x 120.00 = 300.00. Sales tax is 18.00.
    """
    brakes = [job(F150, "Front brakes"), add(labor("Replace front pads and rotors"))]
    reply = start(shop, "Front brakes on a 2016 F-150", brakes)
    assert "2014, not 2016" in below(reply)
    for change, said in (
        ({"year": "2014"}, None),
        ({"year": "2015"}, "2014, not 2015"),
        ({"year": "2014", "engine": "3.5L EcoBoost"}, "5.0L, not"),
        ({"year": "2014", "engine": "5.0L"}, None),
    ):
        reply = tell(shop, "I had that wrong", [job(F150 | change, "Front brakes")])
        assert "| 2.5 hr | $120.00/hr | $300.00 | Suggested from" in row(reply, 1)
        assert "**Total $318.00**" in reply
        if said:
            assert said in below(reply)
        else:
            assert ", not " not in below(reply), change
        # The workspace opens this record, and must not find an old comparison there.
        stored = json.dumps(newest(shop).saved()["document"])
        assert "2014, not 2016" not in stored


def test_another_model_takes_the_hours_away(shop: Garage) -> None:
    """The kit keeps its price from the parts list. Corrected back, the hours are there again."""
    lines = add(new("part", "Clutch kit", part_id=PARTS["QVX-30110"]), labor("Replace clutch"))
    reply = start(shop, ASK, [job(MUSTANG, "Clutch"), lines])
    # 680.00 + 1320.00 = 2000.00. Sales tax is 120.00.
    assert "**Total $2,120.00**" in reply
    reply = tell(shop, "Sorry, it is a 2016 F-150", [job(F150, "Clutch")])
    assert "$680.00 | $680.00 |" in row(reply, 1)
    assert "**needs the hours**" in row(reply, 2)
    assert "11 hr" not in reply
    assert "Total $" not in reply
    reply = tell(shop, "No, it is the 2015 Mustang GT", [job(MUSTANG, "Clutch")])
    assert "**Total $2,120.00**" in reply


def test_a_corrected_vehicle_never_touches_the_owners_own_hours(shop: Garage) -> None:
    lines = add(labor("Replace clutch", hours_words="9 hours"), labor("Replace head gaskets"))
    start(shop, "Clutch on a 2015 Mustang GT, 9 hours", [job(MUSTANG, "Clutch"), lines])
    for car, suggested in ((F150, False), (MUSTANG, True)):
        reply = tell(shop, "Wrong car", [job(car, "Clutch")])
        assert "| 9 hr | $120.00/hr | $1,080.00 | You wrote" in row(reply, 1)
        assert ("| 22 hr |" in row(reply, 2)) is suggested


# --- Several lines, and several jobs ------------------------------------------------------


def test_the_hours_of_one_row_are_charged_once(shop: Garage) -> None:
    """Also when the second line comes later, or when the owner gave hours for the first."""
    twice = add(labor("Replace clutch"), labor("Clutch labor"))
    reply = start(shop, ASK, [job(MUSTANG, "Clutch"), twice])
    assert "| 11 hr |" in row(reply, 1)
    assert "**needs the hours**" in row(reply, 2)
    for said, first in (
        (ASK, labor("Replace clutch")),
        ("Clutch on a 2015 Mustang GT, 9 hours", labor("Replace clutch", hours_words="9 hours")),
    ):
        start(shop, said, [job(MUSTANG, "Clutch"), add(first)])
        reply = tell(shop, "And the labor", [add(labor("Labor"))])
        assert " hr | $120.00/hr |" in row(reply, 1)
        assert "**needs the hours**" in row(reply, 2)


def test_the_quote_says_how_many_jobs_agree(shop: Garage) -> None:
    car = JOBS["clutch"]["car"]

    def clutch(ref: str, hours: str) -> None:
        bill(shop, ref, f"Clutch {ref}", car, [["Labor", "Replace clutch", hours, "9.00", "hours"]])

    def reply() -> str:
        return row(start(shop, ASK, [job(MUSTANG, "Clutch"), add(labor("Replace clutch"))]), 1)

    clutch("A", "13")
    between = reply()  # 11 and 13
    assert "| 12 hr |" in between
    assert JOBS["clutch"]["label"] in between
    assert "Clutch A" in between
    assert "agree" not in between
    clutch("B", "11")
    assert "| 11 hr |" in reply()
    assert "2 jobs agree" in reply(), "and the 13 hours are the odd one out"


def test_a_quote_never_learns_from_its_own_invoice(shop: Garage) -> None:
    """The brakes took 14 hours in the end. The next car learns from that, not this quote."""
    own = add(labor("Replace front brakes", hours_words="10 hours"))
    said = "Front brakes on a 2015 Mustang GT, 10 hours, for Demo Customer"
    start(shop, said, [job(MUSTANG, "Front brakes", customer="Demo Customer"), own])
    tell(shop, "looks good", [accept("looks good")])
    quote = newest(shop)
    quote.send("POST", quote.path + "/export", {"generation": quote.saved()["generation"]})
    paper: dict[str, Any] = {"estimate_id": quote.number, "revision": 1}
    paper["invoice"] = sample_pdf("Invoice", "I-OWN", "45.00")
    estimate = quote.send("POST", "/pairs", paper)["estimate"]
    line = {"item": "Labor", "description": "Replace front brakes", "quantity": "14"}
    invoice = {"ref": "I-OWN", "lines": [line | {"amount": "1680.00"}]}
    invoice |= {"subtotal": "1680.00", "total": "1680.00"}
    review = {"verified": True, "label": "Mustang brakes", "note": "Invented"}
    review |= {"estimate": estimate, "invoice": invoice}
    saved = quote.send("POST", "/pairs", paper | {"confirmation": review, "categories": ["hours"]})
    decide(shop.client, saved["id"], "approve_pair")

    drop = "change_line", {"line": "L1", "action": "remove", "quantity": ""}
    reply = tell(shop, "Start the labor over", [drop, add(labor("Replace front brakes"))])
    assert "**needs the hours**" in row(reply, 1)
    again = [job(MUSTANG, "Front brakes"), add(labor("Replace front brakes"))]
    assert "| 14 hr |" in row(start(shop, "Front brakes, 2015 Mustang GT", again), 1)


def test_a_job_whose_approval_was_withdrawn_gives_nothing(shop: Garage) -> None:
    lines = add(new("part", "Pilot bearing"), labor("Replace clutch"))
    reply = start(shop, ASK, [job(MUSTANG, "Clutch"), lines])
    assert "$23.00" in row(reply, 1)
    assert "| 11 hr |" in row(reply, 2)
    listed = shop.client.get(API + "/approvals").json()
    (key,) = [pair["id"] for pair in listed if pair["label"] == JOBS["clutch"]["label"]]
    decide(shop.client, key, "reject")
    reply = start(shop, ASK, [job(MUSTANG, "Clutch"), lines])
    assert "**needs your price**" in row(reply, 1)
    assert "**needs the hours**" in row(reply, 2)


# --- Prices -------------------------------------------------------------------------------


def test_the_parts_list_beats_an_older_invoice(shop: Garage) -> None:
    """The belt was 46.00 on the water pump job, and is listed at 52.00 today."""
    list_parts(shop, (PARTS["SBT-88"], "SBT-88", "Drive belt", "52.00"))
    for car, name in ((CAMRY, "Drive belt"), (F150, "Drive belt SBT-88"), (F150, "sbt-88 belt")):
        reply = start(shop, "A belt", [job(car, "Belt"), add(new("part", name))])
        assert "(SBT-88) | 1 | $52.00 | $52.00 | Parts list |" in row(reply, 1), name
    reply = start(shop, "A belt", [job(F150, "Belt"), add(new("part", "Drive belt"))])
    assert "**needs your price**" in row(reply, 1), "no number, and another model"


def test_a_part_listed_without_a_price_gets_the_last_charge(shop: Garage) -> None:
    """Parts that are priced on each invoice are often listed at 0.00."""
    list_parts(shop, ("TEST-013", "PB-77", "Pilot bearing", "0.00"))
    for given in ({}, {"part_id": "TEST-013"}):
        lines = add(new("part", "Pilot bearing", **given))
        reply = start(shop, ASK, [job(MUSTANG, "Clutch"), lines])
        assert "| 1 | $23.00 | $23.00 | Suggested from" in row(reply, 1), given


def test_a_named_price_is_never_replaced_by_an_old_one(shop: Garage) -> None:
    """The app could not read the owner's price. A corrected year must not fill in the 23.00."""
    reply = start(shop, ASK, [job(MUSTANG, "Clutch"), add(new("part", "Pilot bearing"))])
    assert "$23.00" in row(reply, 1)
    price = {"line": "L1", "words": "$45", "meaning": "selling_price"}
    tell(shop, "Sell the pilot bearing at $450", [("set_price", price)])
    reply = tell(shop, "It is a 2016", [job(MUSTANG | {"year": "2016"}, "Clutch")])
    assert "needs your price" in row(reply, 1)
    assert "$23.00" not in reply
