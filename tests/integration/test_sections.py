"""Sections in the chat, the workspace, a copy, a revision and a template (roadmap 3.1).

Written before the code. Invented data only.
"""

import time
from typing import Any

import pytest

from tests.integration import test_similar_jobs as similar
from tests.integration.test_if_needed import FLYWHEEL, IF, flywheel, sent
from tests.integration.test_live_conversations import OUTBACK
from tests.integration.test_newer_drafts import Quote, editable
from tests.integration.test_outside_work import ask, own, sell, stored
from tests.integration.test_quote_chat import Call, add, new
from tests.integration.test_retrieval_boundary import decide
from tests.integration.test_similar_jobs import Garage, job, labor, newest, start, tell
from tests.integration.test_suggested_quotes import accept, export
from tests.integration.test_workspace import checked, sample_pdf

shop = similar.shop

WORK = "Replace alternator"
SAID = "Alternator on a 2010 Outback, 450 for it, 2 hours. " + IF


def move(section: str, *lines: str) -> Call:
    return "set_section", {"lines": list(lines), "section": section}


def begin(shop: Garage, *more: Call) -> str:
    calls = [
        job(OUTBACK, WORK, customer="Demo Customer"),
        add(
            new("part", "Alternator", section="Charging"),
            labor(WORK, hours_words="2 hours", section="charging"),
            flywheel() | {"section": "Charging"},
        ),
        sell("L1", "450 for it"),
        sell("L3", IF),
    ]
    return start(shop, SAID, [*calls, *more])


def named(document: dict[str, Any]) -> list[str]:
    return [line.get("section", "") for line in document["lines"]]


def test_the_ai_groups_new_lines_by_a_plain_name(shop: Garage) -> None:
    reply = begin(shop)
    assert "| | **Charging** | | | **$690.00** | |" in reply
    assert "**Total $731.40**" in reply
    assert named(stored(shop)) == ["Charging"] * 3
    told, _ = ask(shop, "show it", ("show_quote", {}))
    assert [line["section"] for line in told["lines"]] == ["Charging"] * 3


def test_moving_a_line_changes_no_money_and_needs_no_new_yes(shop: Garage) -> None:
    begin(shop)
    tell(shop, "looks good", [accept("looks good")])
    reply = tell(shop, "put the labor under Work", [move("Work", "L2")])
    assert "**$450.00**" in reply
    assert "**$240.00**" in reply
    assert "**Total $731.40**" in reply
    assert "Not accepted yet" not in reply
    text = export(newest(shop))
    assert "Subtotal Work" in text
    tell(shop, "no sections", [move("", "L1", "L2", "L3")])
    assert named(stored(shop)) == ["", "", ""]


@pytest.mark.parametrize(
    "name", ["Charging $400", "Charging 2 hours", "Stage 3", "Four hundred off", "x" * 161]
)
def test_the_ai_picks_no_number_for_a_name(shop: Garage, name: str) -> None:
    begin(shop)
    before = stored(shop)
    told, _ = ask(shop, "group it", move(name, "L1"))
    assert "error" in told
    told, _ = ask(shop, "add a belt", add(new("part", "Belt", section=name)))
    assert "error" in told
    assert stored(shop) == before


def test_a_number_in_the_owners_own_name_is_fine(shop: Garage) -> None:
    begin(shop)
    tell(shop, "call it Stage 3", [move("Stage 3", "L1")])
    assert named(stored(shop))[0] == "Stage 3"


def test_an_unknown_line_moves_nothing(shop: Garage) -> None:
    begin(shop)
    told, _ = ask(shop, "put them under Work", move("Work", "L1", "L9"))
    assert "error" in told
    assert named(stored(shop)) == ["Charging"] * 3


def test_a_part_that_the_customer_brings_stays_in_its_section(shop: Garage) -> None:
    begin(shop)
    supplies = {"line": "L1", "action": "customer_supplies", "quantity": ""}
    tell(shop, "he brings the alternator", [("change_line", supplies)])
    assert named(stored(shop))[0] == "Charging"


def test_the_page_names_a_section_and_keeps_the_yes(shop: Garage) -> None:
    begin(shop)
    tell(shop, "looks good", [accept("looks good")])
    quote = newest(shop)
    opened = quote.send("GET", quote.path)
    opened["document"]["lines"][1]["section"] = " Work\n"
    after = quote.send("PUT", quote.path, editable(opened))["document"]
    assert named(after)[:2] == ["Charging", "Work"]
    assert "needs_acceptance" not in after
    priced = quote.send("POST", "/progress", after)
    assert [one["name"] for one in priced["sections"]] == ["Charging", "Work"]


def test_a_copy_a_revision_and_a_template_keep_the_sections(shop: Garage) -> None:
    begin(shop)
    quote = sent(shop)
    opened = quote.send("GET", quote.path)
    copy = quote.send("POST", "/estimates", opened["document"])
    body = {"generation": opened["generation"]}
    branch = quote.send("POST", quote.path + "/revisions/1/branch", body)
    for made in (copy, branch):
        kept = Quote(shop, number=made["id"]).saved()["document"]
        assert named(kept) == ["Charging"] * 3
    pair: dict[str, Any] = {"estimate_id": quote.number, "revision": 1}
    pair |= {"invoice": sample_pdf("Invoice", "I-NOW", "45.00")}
    seen = quote.send("POST", "/pairs", pair)
    done = quote.send("POST", "/pairs", pair | checked(seen, "Demo job"))
    decide(shop.client, done["id"], "approve_pair")
    rows = quote.send("GET", f"/templates/{quote.number}/1")
    assert [row["section"] for row in rows] == ["Charging"] * 3


def test_a_copy_and_a_revision_keep_the_markup_of_one_line(shop: Garage) -> None:
    """Roadmap 3.2."""
    said = "Rebuild the engine on a 2010 Outback. Machine shop charges me 1400, mark it up 10%"
    work = add(new("service", "Machine shop"))
    cost = sell("L1", "Machine shop charges me 1400", "supplier_cost")
    calls = [job(OUTBACK, "Rebuild engine", customer="Demo Customer"), work, cost]
    assert "$1,540.00" in start(shop, said, [*calls, own("L1", "mark it up 10%")])
    quote = sent(shop)
    opened = quote.send("GET", quote.path)
    copy = quote.send("POST", "/estimates", opened["document"])
    body = {"generation": opened["generation"]}
    branch = quote.send("POST", quote.path + "/revisions/1/branch", body)
    for made in (copy, branch):
        line = Quote(shop, number=made["id"]).saved()["document"]["lines"][0]
        assert line["markup_said"]["words"].endswith("mark it up 10%")
        assert line["markup_percent"] == "10"


def test_a_big_quote_in_a_long_chat_is_quick(shop: Garage) -> None:
    begin(shop)
    quote = newest(shop)
    document = quote.saved()["document"]
    part = document["lines"][0]
    names = ["Charging", "Work", "Heads", ""]
    document["lines"] = [
        part | {"line_id": f"L{at}", "description": f"Demo part {at}", "section": names[at % 4]}
        for at in range(1, 501)
    ]
    quote.replace_document(document)
    for at in range(60):
        shop.say(f"note {at}: nothing to change on part {at}", "All right.", chat=shop.name)
    began = time.perf_counter()
    reply = tell(shop, "put part 1 under Work", [move("Work", "L1")])
    assert "**Total" in reply
    assert time.perf_counter() - began < 10
    assert FLYWHEEL not in reply
