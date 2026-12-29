"""A missing tax rate, labor rate or markup never costs an answer (change 2.7, part a).

The chat asks for the rate, takes it from the owner's words for this quote only, and keeps the
hours and prices given before. A scripted model plays the chat, in the shop of
`test_similar_jobs.py`. Nothing on record is similar to this alternator. Invented data only.
"""

import json
from collections.abc import Sequence
from itertools import permutations
from typing import Any

import pytest
from sqlalchemy import text

from estimator.tools.quote import SCHEMAS
from tests.integration import test_similar_jobs as similar
from tests.integration.test_live_conversations import OUTBACK, hours, price
from tests.integration.test_newer_drafts import Quote, editable
from tests.integration.test_quote_chat import Call, add, new, noting
from tests.integration.test_similar_jobs import (
    DATA,
    MUSTANG,
    Garage,
    job,
    labor,
    newest,
    start,
    tell,
)
from tests.integration.test_suggested_quotes import accept, export, refused, row
from tests.integration.test_workspace import API

shop = similar.shop

WORK = "Replace alternator"
ASK = "Alternator on a 2010 Outback, 1.5 hours. The alternator costs me $180"
SETTING = {"tax": "tax_percent", "labor": "hourly_rate", "markup": "markup_percent"}
SAID = {
    "tax": "use 6 percent tax",
    "labor": "labor is $120 an hour",
    "markup": "markup is 25 percent",
}
# 180.00 x 1.25 + 1.5 x 120.00 = 405.00. Sales tax at 6 % is 24.30.
TOTAL = "**Total $429.30**"
EVERY = tuple(SAID)
MISSING = [("tax",), ("labor",), ("markup",), EVERY]


def rate(which: str, words: str) -> Call:
    """The owner's words for a rate of this quote. The model never passes the number."""
    return "set_rate", {"which": which, "words": words}


def rates(which: Sequence[str]) -> list[Call]:
    return [rate(one, SAID[one]) for one in which]


def set_shop(shop: Garage, **values: Any) -> None:
    body = DATA["settings"] | values
    shop.client.put(API + "/settings", json=body).raise_for_status()


def leave_unset(shop: Garage, missing: Sequence[str]) -> None:
    set_shop(shop, **{SETTING[which]: None for which in missing})


def settings(shop: Garage) -> Any:
    return shop.client.get(API + "/start").json()["settings"]


def everything(**values: Any) -> list[Call]:
    """The whole quote in one go: the hours and the price come with the first message."""
    lines = add(new("part", "Alternator"), labor(WORK, hours_words="1.5 hours"))
    return [job(OUTBACK, WORK, **values), lines, price("L1", "The alternator costs me $180")]


def is_kept(shop: Garage) -> bool:
    """Whether the price and the hours that the owner gave are on the quote."""
    part, work = newest(shop).saved()["document"]["lines"]
    return (part["unit_cost"], work["quantity"], work["hours_confirmed"]) == ("180", "1.5", True)


# --- What was given first stays --------------------------------------------------------


@pytest.mark.parametrize("missing", MISSING, ids="+".join)
def test_a_quote_starts_and_keeps_every_answer(shop: Garage, missing: tuple[str, ...]) -> None:
    """The row for 2.7 in docs/project/acceptance.md."""
    leave_unset(shop, missing)
    before = settings(shop)
    reply = start(shop, ASK, everything())
    assert is_kept(shop)
    assert "Total $" not in reply
    assert "**Not finished:**" in reply
    # It asks here. The owner doesn't have to go to another page and come back.
    for which, asked in (("tax", "sales tax rate"), ("labor", "labor rate"), ("markup", "markup")):
        assert (f"needs a {asked}" in reply) is (which in missing), which
        assert f"{asked} in Administration" not in reply

    said = ", ".join(SAID[which] for which in missing)
    reply = tell(shop, said, rates(missing))
    assert TOTAL in reply
    assert "| $225.00 | $225.00 | You wrote" in row(reply, 1)
    assert "| 1.5 hr | $120.00/hr | $180.00 | You wrote" in row(reply, 2)
    assert "Sales tax (6%) $24.30" in reply
    assert settings(shop) == before, "the rate is for this quote only"


@pytest.mark.parametrize("order", list(permutations(EVERY)), ids="-".join)
def test_the_order_and_the_number_of_messages_do_not_matter(
    shop: Garage, order: tuple[str, ...]
) -> None:
    leave_unset(shop, EVERY)
    start(shop, ASK, everything())
    for given, which in enumerate(order, 1):
        reply = tell(shop, SAID[which], rates([which]))
        assert is_kept(shop)
        assert (TOTAL in reply) is (given == len(order)), "no total before the last one"


def test_rates_can_come_before_the_lines(shop: Garage) -> None:
    """There is no line yet that could hold the markup, so the quote itself has to."""
    leave_unset(shop, EVERY)
    said = "Alternator on a 2010 Outback, " + ", ".join(SAID.values())
    start(shop, said, [job(OUTBACK, WORK), *rates(EVERY)])
    tell(shop, "Add the lines", [add(new("part", "Alternator"), labor(WORK))])
    tell(shop, "the alternator costs me $180", [price("L1", "the alternator costs me $180")])
    reply = tell(shop, "1.5 hours", [hours("L2", "1.5 hours")])
    assert TOTAL in reply
    assert newest(shop).saved()["document"]["markup_percent"] == "25"


def test_answers_can_come_one_by_one_around_a_rate(shop: Garage) -> None:
    leave_unset(shop, EVERY)
    lines = add(new("part", "Alternator"), labor(WORK))
    start(shop, "Alternator on a 2010 Outback", [job(OUTBACK, WORK), lines])
    # The alternator needs a price, so a markup that nobody asked for could be for it alone.
    ask = "What markup should I use?"
    shop.say("1.5 hours", [hours("L2", "1.5 hours")], ask, chat=shop.name)
    tell(shop, SAID["markup"], rates(["markup"]))
    tell(shop, "the alternator costs me $180", [price("L1", "the alternator costs me $180")])
    tell(shop, SAID["tax"], rates(["tax"]))
    assert TOTAL in tell(shop, SAID["labor"], rates(["labor"]))


def test_a_shop_that_never_saved_its_settings_can_quote(shop: Garage) -> None:
    with Quote(shop).database() as db:
        db.execute(text("DELETE FROM shop_settings"))
    start(shop, ASK, everything())
    assert TOTAL in tell(shop, ", ".join(SAID.values()), rates(EVERY))


def test_the_ai_is_told_what_to_ask_for(shop: Garage) -> None:
    leave_unset(shop, ["tax"])
    seen: list[dict[str, Any]] = []
    shop.history.clear()
    ask = noting(seen, "What sales tax rate should I use?")
    reply = shop.say(ASK, everything(), ask, chat="asking")
    assert "error" not in seen[0]
    assert "tax rate" in json.dumps(seen[0])
    assert seen[0]["finished"] is False
    assert "What sales tax rate should I use?" in reply
    offered = [tool["name"] for tool in shop.script.requests[-1].tools]
    assert "set_rate" in offered, "the profile lists it"


# --- Nothing goes out while one is missing ---------------------------------------------


@pytest.mark.parametrize("which", EVERY)
def test_nothing_is_accepted_or_exported_while_a_rate_is_missing(shop: Garage, which: str) -> None:
    leave_unset(shop, [which])
    start(shop, ASK, everything(customer="Demo Customer"))
    quote = newest(shop)
    assert quote.saved()["document"]["needs_acceptance"] is True

    before = quote.saved()
    seen: list[dict[str, Any]] = []
    reply = shop.say(
        "looks good", [accept("looks good")], noting(seen, "It still needs a rate."), chat=shop.name
    )
    assert "error" in seen[0]
    assert "Total $" not in reply
    pressed = shop.client.post(
        f"{API}{quote.path}/accept", json={"generation": before["generation"]}
    )
    assert pressed.status_code == 409, "the button in the workspace"
    refused(quote)
    assert quote.saved() == before

    assert TOTAL in tell(shop, SAID[which], rates([which]))
    assert "accept" in refused(quote).casefold(), "a rate is no yes to the quote"
    tell(shop, "looks good", [accept("looks good")])
    pdf = export(quote)
    assert "$429.30" in pdf
    assert "(6%)" in pdf


# --- The rate is the owner's, and for this quote ----------------------------------------


@pytest.mark.parametrize(
    ("said", "call"),
    [
        ("Use the usual tax", rate("tax", "6 percent tax")),
        ("Use the usual tax", rate("tax", "Use the usual tax")),
        ("use 6 percent tax", rate("tax", "7 percent tax")),
        ("use 6 percent tax", ("set_rate", {"which": "tax", "words": "6 percent", "percent": "6"})),
        ("use 6 percent tax", rate("labor", "use 6 percent tax")),
        ("use 600 percent tax", rate("tax", "use 600 percent tax")),
    ],
)
def test_the_ai_cannot_supply_a_rate(shop: Garage, said: str, call: Call) -> None:
    """Refused, and the quote still asks. Nothing is stored that can't be opened again."""
    leave_unset(shop, ["tax"])
    start(shop, ASK, everything())
    before = newest(shop).saved()
    seen: list[dict[str, Any]] = []
    shop.say(said, [call], noting(seen, "What is the rate?"), chat=shop.name)
    assert "error" in seen[0]
    assert "does not exist" not in seen[0]["error"]
    assert newest(shop).saved() == before
    assert "needs a sales tax rate" in tell(shop, "Show it", [("show_quote", {})])
    assert TOTAL in tell(shop, SAID["tax"], rates(["tax"]))


def test_the_tool_takes_words_and_no_number() -> None:
    schema = SCHEMAS["set_rate"]["input_schema"]
    assert set(schema["properties"]) == {"which", "words", "line"}
    assert {each["type"] for each in schema["properties"].values()} == {"string"}
    assert set(schema["properties"]["which"]["enum"]) == set(EVERY)


def test_another_quote_asks_again(shop: Garage) -> None:
    """Also in the same chat. A rate for one customer must not reach the next by itself."""
    leave_unset(shop, EVERY)
    start(shop, ASK, everything())
    assert TOTAL in tell(shop, ", ".join(SAID.values()), rates(EVERY))
    first = newest(shop)
    finished = first.saved()
    again = tell(shop, "Another one. " + ASK, everything(new_quote=True))
    assert newest(shop).number != first.number
    for asked in ("sales tax rate", "labor rate", "markup"):
        assert f"needs a {asked}" in again
    assert first.saved() == finished
    assert "needs a sales tax rate" in start(shop, ASK, everything())


def test_a_setting_that_comes_later_does_not_replace_the_answer(shop: Garage) -> None:
    """100.00 x 1.25 = 125.00 more: 530.00. Sales tax is 31.80."""
    leave_unset(shop, EVERY)
    start(shop, ASK, everything())
    tell(shop, ", ".join(SAID.values()), rates(EVERY))
    set_shop(shop, tax_percent="9", hourly_rate="200", markup_percent="50")
    assert TOTAL in tell(shop, "Show it", [("show_quote", {})])
    more = "And a tensioner, the tensioner costs me $100"
    calls = [add(new("part", "Tensioner")), price("L3", "the tensioner costs me $100")]
    reply = tell(shop, more, calls)
    assert "| $125.00 | $125.00 |" in row(reply, 3), "the markup of this quote"
    assert "**Total $561.80**" in reply


def test_the_owner_can_use_other_rates_for_one_quote(shop: Garage) -> None:
    """All three are set. 180.00 x 1.40 + 1.5 x 150.00 = 477.00. Sales tax at 8 % is 38.16."""
    before = settings(shop)
    assert TOTAL in start(shop, ASK, everything(customer="Demo Customer"))
    tell(shop, "looks good", [accept("looks good")])
    quote = newest(shop)
    assert "$429.30" in export(quote)
    said = {"tax": "use 8 percent tax", "labor": "labor is $150 an hour"}
    said["markup"] = "markup is 40 percent"
    calls = [rate(which, words) for which, words in said.items()]
    reply = tell(shop, ", ".join(said.values()), calls)
    assert "**Total $515.16**" in reply
    assert "accept" in refused(quote).casefold(), "another price needs another yes"
    assert settings(shop) == before
    assert TOTAL in start(shop, ASK, everything()), "the next quote uses the settings"


def test_no_tax_is_an_answer_too(shop: Garage) -> None:
    leave_unset(shop, ["tax"])
    start(shop, ASK, everything())
    reply = tell(shop, "use 0 percent tax", [rate("tax", "use 0 percent tax")])
    assert "Sales tax (0%) $0.00" in reply
    assert "**Total $405.00**" in reply


def test_a_rate_changes_no_price_that_the_owner_set(shop: Garage) -> None:
    """The markup is for costs. 300.00 + 180.00 = 480.00. Sales tax is 28.80."""
    leave_unset(shop, ["markup"])
    lines = add(new("part", "Alternator"), labor(WORK, hours_words="1.5 hours"))
    start(shop, "Alternator on a 2010 Outback, 1.5 hours", [job(OUTBACK, WORK), lines])
    sell = {"line": "L1", "words": "sell the alternator at $300", "meaning": "selling_price"}
    assert "**Total $508.80**" in tell(shop, "sell the alternator at $300", [("set_price", sell)])
    assert "**Total $508.80**" in tell(shop, SAID["markup"], rates(["markup"]))


def test_a_corrected_vehicle_keeps_the_rates(shop: Garage) -> None:
    leave_unset(shop, EVERY)
    start(shop, ASK, everything())
    tell(shop, ", ".join(SAID.values()), rates(EVERY))
    assert TOTAL in tell(shop, "It is a 2011", [job(OUTBACK | {"year": "2011"}, WORK)])


def test_a_markup_in_the_chat_leaves_suggested_prices_alone(shop: Garage) -> None:
    """A past charge is a selling price already. 23.00, and sales tax of 1.38."""
    leave_unset(shop, ["markup"])
    lines = add(new("part", "Pilot bearing"))
    start(shop, "Bearing, 2015 Mustang GT", [job(MUSTANG, "Clutch"), lines])
    assert "**Total $24.38**" in tell(shop, SAID["markup"], rates(["markup"]))


# --- The workspace, and 0.11.0 ----------------------------------------------------------

# What 0.11.0 reads. It ignores every other field in a saved draft.
DOCUMENT_0_11_0 = {
    *("brief", "customer", "address", "vehicle", "car", "notes"),
    *("tax_percent", "hourly_rate", "card_fee", "lines"),
}
LINE_0_11_0 = {
    *("line_id", "kind", "description", "code", "unit", "quantity", "unit_price", "unit_cost"),
    *("markup_percent", "taxable", "hours_confirmed", "catalogue_id", "reference"),
    *("expected_code", "concern", "source", "decision"),
}
KINDS_0_11_0 = {"part", "labour", "service", "material", "fee", "customer_supplied"}
DECISION_0_11_0 = {
    *("vehicle", "kind", "code", "description", "reference", "expected_code", "concern", "reason"),
}
LONGEST_0_11_0 = {"source": 160, "code": 160, "description": 500, "concern": 1200}


def as_0_11_0_reads_it(document: dict[str, Any]) -> dict[str, Any]:
    """The draft without what 0.11.0 drops. It refuses to open one with a value it can't hold."""
    kept = {key: value for key, value in document.items() if key in DOCUMENT_0_11_0}
    lines = [{key: line[key] for key in line.keys() & LINE_0_11_0} for line in kept["lines"]]
    for line in lines:
        assert line["kind"] in KINDS_0_11_0
        for key, longest in LONGEST_0_11_0.items():
            assert len(line.get(key, "")) <= longest, key
        if decision := line.get("decision"):
            assert decision.keys() >= DECISION_0_11_0
            line["decision"] = {key: decision[key] for key in DECISION_0_11_0}
            assert 1 <= len(decision["reason"]) <= 500
    return kept | {"lines": lines}


def test_the_page_keeps_the_rates_of_a_quote(shop: Garage) -> None:
    """The page sends the whole quote back, with the markup that no line needs yet."""
    leave_unset(shop, EVERY)
    said = "Alternator on a 2010 Outback, " + ", ".join(SAID.values())
    start(shop, said, [job(OUTBACK, WORK), *rates(EVERY)])
    quote = newest(shop)
    opened = quote.send("GET", quote.path)
    quote.send("PUT", quote.path, editable(opened))
    tell(shop, "Add it", [add(new("part", "Alternator"), labor(WORK))])
    tell(shop, "the alternator costs me $180", [price("L1", "the alternator costs me $180")])
    assert TOTAL in tell(shop, "1.5 hours", [hours("L2", "1.5 hours")])


def test_a_quote_without_its_own_markup_has_no_new_field(shop: Garage) -> None:
    """Guard. A new field is left out of the draft while it is empty."""
    start(shop, ASK, everything())
    assert "markup_percent" not in newest(shop).saved()["document"]


def test_a_quote_with_rates_from_the_chat_opens_in_0_11_0(shop: Garage) -> None:
    """Each line holds its own markup, so an earlier version reaches the same total."""
    leave_unset(shop, EVERY)
    start(shop, ASK, everything())
    quote = newest(shop)
    waiting = as_0_11_0_reads_it(quote.saved()["document"])
    assert quote.send("POST", "/calculate", waiting)["totals"] is None
    tell(shop, ", ".join(SAID.values()), rates(EVERY))
    finished = as_0_11_0_reads_it(quote.saved()["document"])
    assert quote.send("POST", "/calculate", finished)["totals"]["total"] == "429.30"
