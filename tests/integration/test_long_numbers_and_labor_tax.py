"""Ten-digit part numbers, and the setting for tax on labor (change 2.7, part d).

A part number can look like a phone number without its dashes. The shop, its records and the
scripted model are those of `test_similar_jobs.py`. Invented data only.
"""

import json
from pathlib import Path
from typing import Any

import pytest

from tests.integration import test_similar_jobs as similar
from tests.integration.test_live_conversations import listed
from tests.integration.test_missing_rates import as_0_11_0_reads_it, set_shop, settings
from tests.integration.test_quote_chat import Call, add, new, noting
from tests.integration.test_similar_jobs import (
    DATA,
    JOBS,
    MUSTANG,
    Garage,
    bill,
    job,
    labor,
    list_parts,
    look,
    newest,
    start,
    tell,
)
from tests.integration.test_suggested_quotes import accept, export, row
from tests.integration.test_workspace import API

shop = similar.shop

OLD_DRAFT = json.loads(
    (Path(__file__).parents[1] / "fixtures" / "draft_0_11_0.json").read_text(encoding="utf-8")
)
YES = accept("looks good")
SHOW: Call = ("show_quote", {})
LONG = "4410298765"
PHONE = ["555", "010", "4477"]


def everywhere(shop: Garage) -> str:
    """The quote as the chat, the page and the PDF have it, once the owner has accepted it."""
    reply = tell(shop, "looks good", [YES])
    quote = newest(shop)
    page = json.dumps(quote.send("GET", quote.path))
    return "\n---\n".join((reply, page, export(quote)))


def told(shop: Garage) -> str:
    """Everything that the tools have told the AI."""
    return json.dumps([request.messages for request in shop.script.requests], ensure_ascii=False)


# --- Part numbers -------------------------------------------------------------------------


def test_a_ten_digit_part_number_shows_everywhere(shop: Garage) -> None:
    """The row for 2.7 in docs/project/acceptance.md, for a part in the parts list."""
    list_parts(shop, ("TEST-030", LONG, "Clutch fork", "48.00"))
    seen: list[dict[str, Any]] = []
    shop.history.clear()
    shop.name = "long"
    find: Call = ("find_parts", {"query": "clutch fork"})
    shop.say("Clutch fork, 2015 Mustang GT", [find], noting(seen, "Got it."), chat=shop.name)
    assert LONG in [part["part_number"] for part in seen[0]["parts"]]
    lines = add(new("part", "Clutch fork", part_id="TEST-030"))
    known = job(MUSTANG, "Clutch fork", customer="Demo Customer")
    written = f"I added the clutch fork {LONG}."
    reply = shop.say("Add it, parts only", [known, lines], written, chat=shop.name)
    assert written in reply, "it is on record, so it needs no mark"
    assert f"Clutch fork ({LONG})" in row(reply, 1)
    chat, page, pdf = everywhere(shop).split("\n---\n")
    assert LONG in chat
    assert LONG in page
    assert LONG in pdf


def test_a_phone_number_beside_it_is_still_removed(shop: Garage) -> None:
    """Both stand on one row of an old invoice, the phone number in the description."""
    dashed, bare = "-".join(PHONE), "".join(PHONE)
    car = JOBS["clutch"]["car"]
    rows = [
        [LONG, f"Clutch fork, call {dashed}", "1", "48.00", "part"],
        ["CFB-2", f"Fork boot, call {bare}", "1", "9.00", "part"],
    ]
    bill(shop, "FORK", "Mustang clutch fork", car, rows)
    lines = add(new("part", f"Clutch fork {LONG}"), new("part", "Fork boot CFB-2"))
    known = job(MUSTANG, "Clutch fork", customer="Demo Customer")
    said = f"Parts only: clutch fork {LONG} and fork boot CFB-2, 2015 Mustang GT"
    start(shop, said, [look(MUSTANG, "Clutch fork")], [known, lines])
    results = [
        part["content"]
        for request in shop.script.requests
        for message in request.messages
        if isinstance(message["content"], list)
        for part in message["content"]
        if part["type"] == "tool_result"
    ]
    assert any(f'"item": "{LONG}"' in result for result in results), "the AI can name it"
    shown = everywhere(shop)
    for place in shown.split("\n---\n"):
        assert LONG in place
        assert "Clutch fork" in place
    for number in (dashed, bare):
        assert number not in shown
        assert number not in told(shop)


@pytest.mark.parametrize("sign", ["-", "."])
def test_a_phone_number_as_an_item_is_no_part_number(shop: Garage, sign: str) -> None:
    """Dashes or dots between the groups say that it is a phone number."""
    phone = sign.join(PHONE)
    rows = [[phone, "Clutch fork", "1", "48.00", "part"]]
    bill(shop, "FORK", "Mustang clutch fork", JOBS["clutch"]["car"], rows)
    known = job(MUSTANG, "Clutch fork", customer="Demo Customer")
    lines = add(new("part", "Clutch fork"))
    reply = start(
        shop, "Clutch fork, 2015 GT, parts only", [look(MUSTANG, "Clutch fork")], [known, lines]
    )
    assert "| $48.00 | $48.00 |" in row(reply, 1), "the name is enough to find the price"
    assert phone not in reply
    assert phone not in everywhere(shop)
    assert phone not in told(shop)


def test_other_private_details_never_pass_as_part_numbers(shop: Garage) -> None:
    """Guard. The AI reads neither a VIN nor an email address in a part number."""
    vin = "".join(["1EXAMPLE", "0TEST", "0042"])
    list_parts(
        shop,
        ("TEST-031", vin, "Shift boot", "12.00"),
        ("TEST-032", "parts@example.com", "Shift knob", "15.00"),
    )
    find: list[Call] = [("find_parts", {"query": query}) for query in ("shift boot", "shift knob")]
    start(shop, "Shift boot and knob", find)
    assert "Shift knob" in told(shop)
    for private in (vin, "parts@example.com"):
        assert private not in told(shop)


# --- Tax on labor -------------------------------------------------------------------------

LINES = add(
    listed("Clutch kit", "QVX-30110"),
    new("part", "Pilot bearing"),
    listed("Brake and clutch fluid", "RBX-204", kind="material"),
    labor("Replace clutch"),
)
# 720.00 in parts and 11 x 120.00 = 1320.00 in labor. Sales tax at 6 % is 122.40 on both, and
# 43.20 on the parts alone.
TAXED, UNTAXED = "**Total $2,162.40**", "**Total $2,083.20**"


def clutch(shop: Garage) -> str:
    known = job(MUSTANG, "Clutch", customer="Demo Customer")
    return start(shop, "Clutch on a 2015 Mustang GT", [known, LINES])


def test_labor_is_taxed_unless_the_shop_says_otherwise(shop: Garage) -> None:
    assert settings(shop).get("tax_labor", True) is True, "on by default (D-103)"
    assert TAXED in clutch(shop)
    set_shop(shop, tax_labor=False)
    assert settings(shop)["tax_labor"] is False
    reply = clutch(shop)
    assert "Subtotal $2,040.00" in reply
    assert "Sales tax (6%) $43.20" in reply
    assert UNTAXED in reply
    tell(shop, "looks good", [YES])
    quote = newest(shop)
    assert "$2,083.20" in export(quote)
    old = as_0_11_0_reads_it(quote.saved()["document"])
    assert quote.send("POST", "/calculate", old)["totals"]["total"] == "2083.20"
    set_shop(shop, tax_labor=True)
    assert TAXED in clutch(shop)


def test_the_setting_is_only_about_labor(shop: Garage) -> None:
    set_shop(shop, tax_labor=False)
    lines = add(labor("Replace clutch"), new("service", "Machine work"), new("fee", "Hazmat fee"))
    start(shop, "Clutch on a 2015 Mustang GT", [job(MUSTANG, "Clutch"), lines])
    saved = newest(shop).saved()["document"]["lines"]
    assert [line["taxable"] for line in saved] == [False, True, True]


@pytest.mark.parametrize(("first", "total"), [(True, TAXED), (False, UNTAXED)])
def test_a_started_quote_keeps_its_total(shop: Garage, first: bool, total: str) -> None:
    """To the cent, and whatever the chat does to it later. More labor is taxed like the rest."""
    set_shop(shop, tax_labor=first)
    assert total in clutch(shop)
    set_shop(shop, tax_labor=not first)
    assert total in tell(shop, "Show it", [SHOW])
    renamed = job(MUSTANG, "Clutch", customer="Demo Shop")
    assert total in tell(shop, "It is for Demo Shop", [renamed])
    tell(shop, "And 2 hours for the shifter", [add(labor("Fit shifter", hours_words="2 hours"))])
    saved = newest(shop).saved()["document"]["lines"]
    assert [line["taxable"] for line in saved if line["kind"] == "labour"] == [first, first]


def test_a_draft_of_0_11_0_keeps_its_total(shop: Garage) -> None:
    clutch(shop)
    quote = newest(shop)
    before = quote.replace_document(OLD_DRAFT)
    set_shop(shop, tax_labor=False)
    assert TAXED in tell(shop, "Show it", [SHOW])
    assert quote.saved() == before
    assert "$2,162.40" in export(quote)


def test_an_older_page_does_not_reset_the_setting(shop: Garage) -> None:
    """It saves the settings without a field that it doesn't know."""
    set_shop(shop, tax_labor=False)
    shop.client.put(API + "/settings", json=DATA["settings"]).raise_for_status()
    assert settings(shop)["tax_labor"] is False


def test_the_page_offers_the_setting(shop: Garage) -> None:
    script = shop.client.get("/workspace/static/app.js")
    script.raise_for_status()
    assert "Charge sales tax on labor" in script.text
