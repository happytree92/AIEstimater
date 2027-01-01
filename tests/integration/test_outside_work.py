"""Outside work with its own markup, and several labor lines (change 3.2, ADR-0050).

The shop of `test_similar_jobs.py`: $120.00 an hour, 6 % tax and 25 % markup. A scripted model plays
the chat. Invented data only.
"""

import json
from copy import deepcopy
from typing import Any

import pytest

from estimator.tools.quote import SCHEMAS
from estimator.workspace.documents import Document, saved
from tests.integration import test_similar_jobs as similar
from tests.integration.test_live_conversations import OUTBACK, hours, price
from tests.integration.test_missing_rates import leave_unset, rate
from tests.integration.test_newer_drafts import editable
from tests.integration.test_quote_chat import Call, add, new, noting
from tests.integration.test_similar_jobs import Garage, job, labor, newest, start, tell
from tests.integration.test_suggested_quotes import accept, export, row, try_export

shop = similar.shop

WORK = "Rebuild engine"
MARKUP = "mark it up 10%"
ASK = (
    "Rebuild the engine on a 2010 Outback. "
    f"Head gasket set costs me $100. Machine shop 1400, {MARKUP}"
)
# 100.00 x 1.25 + 1400.00 x 1.10 = 1665.00. Sales tax at 6 % is 99.90.
TOTAL = "**Total $1,764.90**"
OWN = "your cost $1,400.00, plus 10 % markup for this line only"


def own(line: str, words: str) -> Call:
    return "set_rate", {"which": "markup", "line": line, "words": words}


def sell(line: str, words: str, meaning: str = "selling_price") -> Call:
    return "set_price", {"line": line, "words": words, "meaning": meaning}


def begin(shop: Garage, said: str = ASK, *more: Call) -> str:
    calls = [
        job(OUTBACK, WORK, customer="Demo Customer"),
        add(new("part", "Head gasket set"), new("service", "Machine shop")),
        price("L1", "Head gasket set costs me $100"),
        price("L2", "Machine shop 1400"),
    ]
    return start(shop, said, [*calls, *(more or (own("L2", MARKUP),))])


def ask(shop: Garage, said: str, *calls: Call) -> tuple[dict[str, Any], str]:
    """What the AI is told, and what the owner sees."""
    seen: list[dict[str, Any]] = []
    reply = shop.say(said, list(calls), noting(seen, "All right."), chat=shop.name)
    return seen[-1], reply


def stored(shop: Garage) -> dict[str, Any]:
    return dict(newest(shop).saved()["document"])


def test_the_tool_takes_a_line_and_words_but_no_number() -> None:
    described = SCHEMAS["set_rate"]["input_schema"]["properties"]
    assert {key: value["type"] for key, value in described.items()} == {
        "which": "string",
        "words": "string",
        "line": "string",
    }


# --- One line's markup ----------------------------------------------------------------------


def test_outside_work_has_its_own_markup_and_parts_keep_theirs(shop: Garage) -> None:
    """The row for 3.2 in docs/project/acceptance.md."""
    reply = begin(shop)
    assert "$1,540.00" in row(reply, 2)
    assert OWN in row(reply, 2)
    assert "$125.00" in row(reply, 1)
    assert "plus 25 % markup" in row(reply, 1)
    assert TOTAL in reply
    assert "Not used" not in reply
    assert "Rates for this quote" not in reply
    own_one = stored(shop)["lines"][1]["markup_said"]
    assert (own_one["percent"], own_one["words"]) == ("10", f"machine shop 1400, {MARKUP}")
    assert "markup_percent" not in stored(shop), "nothing for the whole quote"


def test_the_ai_is_told_only_that_there_is_one(shop: Garage) -> None:
    begin(
        shop,
        "Rebuild the engine on a 2010 Outback. Head gasket set costs me $100. Machine shop 1400",
        rate("markup", "x"),
    )
    told, reply = ask(
        shop, "10% markup on the machine shop", own("L2", "10% markup on the machine shop")
    )
    assert [line.get("own_markup") for line in told["lines"]] == [None, True]
    assert "1400" not in json.dumps(told)
    assert "10%" not in json.dumps(told)
    assert "for this line only: “10% markup on the machine shop”" in row(reply, 2)
    assert TOTAL in reply


def test_the_answer_to_a_question_about_one_line(shop: Garage) -> None:
    question = "What markup on the machine shop?"
    said = ASK.removesuffix(f", {MARKUP}")
    calls = [
        job(OUTBACK, WORK),
        add(new("part", "Head gasket set"), new("service", "Machine shop")),
        price("L1", "Head gasket set costs me $100"),
        price("L2", "Machine shop 1400"),
    ]
    shop.name = "first"
    shop.say(said, calls, question, chat=shop.name)
    told, _ = ask(shop, "10%", rate("markup", "10%"))
    assert "error" in told, "it is no markup for the whole quote"
    shop.name = "second"
    shop.history.clear()
    shop.say(said, calls, question, chat=shop.name)
    assert TOTAL in tell(shop, "10%", [own("L2", "10%")])


@pytest.mark.parametrize(
    ("said", "line"),
    [
        ("10% markup on the machine shop", "L1"),
        ("10% markup on the machine shop and the head gaskets", "L2"),
        ("10% markup on the machine shop if he pays cash", "L2"),
        ("10% markup on everything", "L2"),
    ],
)
def test_an_unclear_markup_changes_nothing(shop: Garage, said: str, line: str) -> None:
    begin(shop, ASK.removesuffix(f", {MARKUP}"), ("show_quote", {}))
    before = stored(shop)
    told, _ = ask(shop, said, own(line, said))
    assert "error" in told
    after = stored(shop)
    assert [ln.get("markup_said") for ln in after["lines"]] == [None, None]
    assert [ln["description"] for ln in after["lines"]] == [
        ln["description"] for ln in before["lines"]
    ]


def test_only_a_markup_can_be_for_one_line(shop: Garage) -> None:
    begin(shop, ASK, add(labor("Assemble engine")))
    said = "the labor rate is 90 for the machine shop, 10% markup on the assembly"
    for call in (
        ("set_rate", {"which": "labor", "line": "L2", "words": "the labor rate is 90"}),
        own("L3", "10% markup on the assembly"),
    ):
        told, _ = ask(shop, said, call)
        assert "Only a markup" in told["error"]


def test_a_number_has_one_use(shop: Garage) -> None:
    """Whichever tool comes first, 10 % is for the machine shop or for the quote."""
    said = "10% markup on the machine shop"
    begin(shop, ASK.removesuffix(f", {MARKUP}"), ("show_quote", {}))
    told, _ = ask(shop, said, rate("markup", said), rate("markup", "10%"))
    assert "error" in told
    assert "markup_percent" not in stored(shop)
    told, _ = ask(shop, "10% markup on all parts", own("L2", "10% markup on all parts"))
    assert "error" in told


def test_a_line_and_the_quote_get_theirs_in_one_message(shop: Garage) -> None:
    """100.00 x 1.30 + 1540.00 = 1670.00. Sales tax is 100.20."""
    begin(shop, ASK.removesuffix(f", {MARKUP}"), ("show_quote", {}))
    said = "10% markup on the machine shop, 30% markup on all parts"
    calls = [own("L2", "10% markup on the machine shop"), rate("markup", "30% markup on all parts")]
    assert "**Total $1,770.20**" in tell(shop, said, calls)


# --- It stays, until the owner changes it -----------------------------------------------------


def test_a_new_markup_for_the_quote_leaves_it(shop: Garage) -> None:
    begin(shop)
    reply = tell(shop, "30% markup on all parts", [rate("markup", "30% markup on all parts")])
    assert OWN in row(reply, 2)
    assert "plus 30 % markup" in row(reply, 1)
    assert "**Line 2 keeps its own markup of 10%.**" in reply
    assert "**Total $1,770.20**" in reply


def test_a_new_cost_keeps_it(shop: Garage) -> None:
    """125.00 + 1500.00 x 1.10 = 1775.00. Sales tax is 106.50."""
    begin(shop)
    said = "the machine shop charges me 1500 now"
    reply = tell(shop, said, [price("L2", said)])
    assert "plus 10 % markup for this line only" in row(reply, 2)
    assert "**Total $1,881.50**" in reply


def test_it_outlives_a_wait_for_a_price(shop: Garage) -> None:
    begin(shop)
    words = "take 100 off the machine shop"
    reply = tell(shop, words, [sell("L2", words)])
    assert "needs your price" in row(reply, 2)
    tell(shop, "30% markup on all parts", [rate("markup", "30% markup on all parts")])
    reply = tell(shop, "never mind the discount", [sell("L2", "never mind the discount")])
    assert OWN in row(reply, 2)
    assert "**Total $1,770.20**" in reply


def test_it_can_come_while_the_line_waits(shop: Garage) -> None:
    begin(shop, ASK, own("L2", "usual markup on the machine shop"))
    words = "take 100 off the machine shop"
    assert "needs your price" in row(tell(shop, words, [sell("L2", words)]), 2)
    tell(shop, MARKUP, [own("L2", MARKUP)])
    reply = tell(shop, "never mind the discount", [sell("L2", "never mind the discount")])
    assert "$1,540.00" in row(reply, 2)


def test_it_can_come_before_the_cost(shop: Garage) -> None:
    said = "Rebuild the engine on a 2010 Outback. 10% markup on the machine shop"
    calls = [
        job(OUTBACK, WORK),
        add(new("service", "Machine shop")),
        own("L1", "10% markup on the machine shop"),
    ]
    reply = start(shop, said, calls)
    assert "needs your price" in row(reply, 1)
    assert "10 % markup on your cost for this line only" in row(reply, 1)
    said = "the machine shop charges me 1400"
    assert "$1,540.00" in row(tell(shop, said, [price("L1", said)]), 1)


def test_the_owner_changes_it_and_takes_it_back(shop: Garage) -> None:
    """At 25 %: 125.00 + 1750.00 = 1875.00. Sales tax is 112.50."""
    begin(shop)
    said = "make the machine shop markup 12%"
    assert "$1,568.00" in row(tell(shop, said, [own("L2", said)]), 2)
    said = "usual markup on the machine shop"
    reply = tell(shop, said, [own("L2", said)])
    assert "plus 25 % markup, the usual one" in row(reply, 2)
    assert "**Total $1,987.50**" in reply
    assert "markup_said" not in stored(shop)["lines"][1]
    reply = tell(shop, "30% markup on all parts", [rate("markup", "30% markup on all parts")])
    assert "$1,820.00" in row(reply, 2), "and it follows the quote again"


def test_an_old_markup_is_no_open_change(shop: Garage) -> None:
    """The 10 % and the 12 % are used, so a new price is not mistaken for a discount."""
    begin(shop)
    said = "make the machine shop markup 12%"
    tell(shop, said, [own("L2", said)])
    said = "the machine shop is 1600 now"
    reply = tell(shop, said, [sell("L2", said)])
    assert "$1,600.00" in row(reply, 2)
    said = "just do my cost plus markup, the machine shop charges me 1500"
    reply = tell(shop, said, [sell("L2", "the machine shop charges me 1500", "cost_plus_markup")])
    assert "$1,680.00" in row(reply, 2), "its own 12 % again"


def test_without_the_right_tool_the_line_waits_and_the_reply_says_so(shop: Garage) -> None:
    reply = begin(shop, ASK, ("show_quote", {}))
    assert "**Not used from your message:** mark it up 10%." in reply
    assert "needs your price" in row(reply, 2)
    said = "10% markup on the machine shop"
    assert TOTAL in tell(shop, said, [own("L2", said)])


# --- The usual markup, cost and price ---------------------------------------------------------


def test_outside_work_gets_the_usual_markup(shop: Garage) -> None:
    said = ASK.removesuffix(f", {MARKUP}").replace("Machine shop", "Machine shop charges me")
    calls = [price("L2", "Machine shop charges me 1400")]
    reply = begin(shop, said, *calls)
    assert "your cost $1,400.00, plus 25 % markup, the usual one" in row(reply, 2)
    assert "**Total $1,987.50**" in reply


def test_without_a_usual_markup_the_chat_asks(shop: Garage) -> None:
    leave_unset(shop, ["markup"])
    reply = begin(shop)
    assert "needs a markup" in row(reply, 1)
    assert "$1,540.00" in row(reply, 2)
    reply = tell(shop, "25% markup on all parts", [rate("markup", "25% markup on all parts")])
    assert TOTAL in reply
    said = "usual markup on the machine shop"
    assert "$1,750.00" in row(tell(shop, said, [own("L2", said)]), 2)


def test_a_cost_is_never_the_price(shop: Garage) -> None:
    begin(shop, ASK.removesuffix(f", {MARKUP}"), ("show_quote", {}))
    said = "the machine shop charges me 1450"
    told, reply = ask(shop, said, sell("L2", said))
    assert "error" in told
    assert "$1,450.00" not in reply


def test_a_markup_never_goes_on_a_selling_price(shop: Garage) -> None:
    """1400.00 stays 1400.00 until the owner says that it is their cost."""
    begin(shop, ASK.removesuffix(f", {MARKUP}"), sell("L2", "Machine shop 1400"))
    said = "bill the customer 1400 for the machine shop, 10% markup on the machine shop"
    words = "bill the customer 1400 for the machine shop"
    tell(shop, words, [sell("L2", words)])
    told, _ = ask(shop, "10% markup on the machine shop", own("L2", said.partition(", ")[2]))
    assert "selling price" in told["error"]
    assert stored(shop)["lines"][1].get("markup_said") is None


def test_a_tax_rate_beside_it_is_read_too(shop: Garage) -> None:
    begin(shop, ASK.removesuffix(f", {MARKUP}"), ("show_quote", {}))
    said = "tax is 8%, 10% markup on the machine shop"
    calls = [own("L2", "10% markup on the machine shop"), rate("tax", "tax is 8%")]
    assert "**Total $1,798.20**" in tell(shop, said, calls)  # 1665.00 and 133.20


# --- Several labor lines ----------------------------------------------------------------------

TIMES = "Rebuild the engine on a 2010 Outback, 18 hours out and in, 14 to assemble"


def two_jobs(first: str = "18 hours out and in", second: str = "14 to assemble") -> list[Call]:
    return [
        job(OUTBACK, WORK, customer="Demo Customer"),
        add(
            labor("Remove and reinstall engine", hours_words=first),
            labor("Assemble engine", hours_words=second),
        ),
    ]


def test_two_labor_lines_keep_their_own_hours(shop: Garage) -> None:
    """18 x 120.00 + 14 x 120.00 = 3840.00. Sales tax is 230.40."""
    reply = start(shop, TIMES, two_jobs())
    assert "| 18 hr | $120.00/hr | $2,160.00 |" in row(reply, 1)
    assert "| 14 hr | $120.00/hr | $1,680.00 |" in row(reply, 2)
    assert "**Total $4,070.40**" in reply
    assert "Not used" not in reply
    reply = tell(shop, "make the assembly 15 hours", [hours("L2", "make the assembly 15 hours")])
    assert "| 18 hr |" in row(reply, 1)
    assert "| 15 hr |" in row(reply, 2)


@pytest.mark.parametrize(
    ("first", "second"),
    [("18 hours out and in", "18 hours out and in"), ("14 to assemble", "18 hours out and in")],
)
def test_hours_are_used_once_and_on_their_own_line(shop: Garage, first: str, second: str) -> None:
    start(shop, TIMES, two_jobs(first, second))
    lines = newest(shop).saved()["document"]["lines"] if shop_has_quote(shop) else []
    times = [line["quantity"] for line in lines]
    assert times != ["18", "18"]
    assert times != ["14", "18"]


@pytest.mark.parametrize(
    ("said", "line", "other"),
    [
        ("make the assembly 15 hours", "L2", "L1"),
        ("assembly 15 hours", "L2", "L1"),
        ("15 to assemble", "L2", "L1"),
        ("15 out and in", "L1", "L2"),
    ],
)
def test_later_hours_change_only_the_line_of_that_work(
    shop: Garage, said: str, line: str, other: str
) -> None:
    start(shop, TIMES, two_jobs())
    before = stored(shop)["lines"]
    tell(shop, said, [hours(other, said), hours(line, said)])  # the AI tries the wrong one first
    after = {one["line_id"]: one["quantity"] for one in stored(shop)["lines"]}
    kept = {one["line_id"]: one["quantity"] for one in before}
    assert after[line] == "15"
    assert after[other] == kept[other]


def shop_has_quote(shop: Garage) -> bool:
    return bool(shop.client.get("/workspace/api/estimates").json())


# --- What the customer sees, and going back ----------------------------------------------------


def test_the_pdf_shows_no_cost_and_no_markup(shop: Garage) -> None:
    begin(shop)
    assert try_export(newest(shop)).status_code == 409
    tell(shop, "looks good", [accept("looks good")])
    pdf = export(newest(shop))
    assert "$1,540.00" in pdf
    assert "$1,764.90" in pdf
    for private in ("1,400", "1400", "10%", "10 %", "25 %", "arkup", "Cost", "cost", "You wrote"):
        assert private not in pdf, private


def test_a_changed_markup_needs_a_new_yes(shop: Garage) -> None:
    begin(shop)
    tell(shop, "looks good", [accept("looks good")])
    said = "make the machine shop markup 12%"
    assert "**Not accepted yet.**" in tell(shop, said, [own("L2", said)])
    assert try_export(newest(shop)).status_code == 409


def test_the_page_keeps_it_and_a_typed_one_replaces_it(shop: Garage) -> None:
    begin(shop)
    quote = newest(shop)
    document = quote.send("GET", quote.path)["document"]
    quote.send("PUT", quote.path, editable(quote.send("GET", quote.path)))
    assert stored(shop) == document
    opened = quote.send("GET", quote.path)
    opened["document"]["lines"][1]["markup_percent"] = "15"
    del opened["document"]["lines"][1]["source"]
    quote.send("PUT", quote.path, editable(opened))
    line = stored(shop)["lines"][1]
    assert (line["markup_percent"], "markup_said" in line) == ("15", False)
    reply = tell(shop, "30% markup on all parts", [rate("markup", "30% markup on all parts")])
    assert "$1,610.00" in row(reply, 2)


def test_an_if_needed_line_can_have_one(shop: Garage) -> None:
    begin(shop)
    said = "the machine shop only if needed"
    call: Call = (
        "change_line",
        {"line": "L2", "action": "if_needed", "quantity": ""},
    )
    reply = tell(shop, said, [call])
    assert "$1,540.00" in row(reply, 2)
    assert "**Total $132.50**" in reply
    said = "include the machine shop"
    call = ("change_line", {"line": "L2", "action": "include", "quantity": ""})
    assert TOTAL in tell(shop, said, [call])


def test_an_earlier_version_reaches_the_same_total(shop: Garage) -> None:
    """0.13.0 ignores the new field and reads the cost and the markup of the line."""
    begin(shop)
    document = deepcopy(stored(shop))
    del document["lines"][1]["markup_said"]
    totals = saved(Document, document).calculate()
    assert totals is not None
    assert totals.totals is not None
    assert f"**Total ${totals.totals.total:,.2f}**" == TOTAL
