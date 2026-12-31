"""A rate in the chat never costs a price, and never changes one without a word (change 2.7).

From the first review and the first test of `set_rate`. The shop and the scripted model are those
of `test_missing_rates.py`. Invented data only.
"""

from decimal import Decimal
from typing import Any

import pytest

from tests.integration import test_similar_jobs as similar
from tests.integration.test_live_conversations import OUTBACK, hours, listed, price
from tests.integration.test_missing_rates import (
    ASK,
    EVERY,
    SAID,
    TOTAL,
    WORK,
    everything,
    is_kept,
    leave_unset,
    rate,
    rates,
)
from tests.integration.test_newer_drafts import editable
from tests.integration.test_quote_chat import add, new, noting
from tests.integration.test_similar_jobs import Garage, below, job, labor, newest, start, tell
from tests.integration.test_suggested_quotes import accept, row

shop = similar.shop

TAX = "What sales tax rate should I use?"
LABOR = "What is your labor rate?"
MARKUP = "What markup should I use?"


def test_a_percentage_off_a_part_before_tax_still_holds_the_part(shop: Garage) -> None:
    """F2. The 10 % is for the belt, and not the tax. So the old price can't stand."""
    start(
        shop,
        "Belt on a 2010 Outback",
        [job(OUTBACK, "Drive belt"), add(listed("Drive belt", "SBT-88"))],
    )
    said = "Take 10% off the belt before tax"
    for steps in ([], [price("L1", said)]):
        reply = tell(shop, said, *([steps] if steps else []))
        assert "**needs your price**" in row(reply, 1)
        assert "Total $" not in reply


@pytest.mark.parametrize(
    ("which", "question", "said"),
    [
        ("labor", LABOR, "charge him 400 for the job"),
        ("labor", LABOR, "$900"),
        ("tax", TAX, "8.25%, but he's exempt"),
        ("tax", TAX, "8 and an eighth"),
        ("markup", MARKUP, "30%, except the alternator"),
        ("markup", MARKUP, "mark it up 30%"),
        # A question about one line, or one that stands below its name.
        ("markup", "What markup on the machine shop?", "10 percent"),
        ("markup", "Next is the machine shop. What markup should I use?", "10 percent"),
    ],
)
def test_a_refused_rate_changes_nothing(shop: Garage, which: str, question: str, said: str) -> None:
    """The first test found these after the question. The quote waits, and keeps every answer."""
    leave_unset(shop, [which])
    shop.history.clear()
    shop.say(ASK, everything(), question, chat="refused")
    shop.name = "refused"
    before = newest(shop).saved()["document"]
    seen: list[dict[str, Any]] = []
    quoted = said.partition(",")[0]
    shop.say(said, [rate(which, quoted)], noting(seen, question), chat="refused")
    assert "error" in seen[0]
    after = newest(shop).saved()["document"]
    assert {key: after.get(key) for key in ("tax_percent", "hourly_rate", "markup_percent")} == {
        key: before.get(key) for key in ("tax_percent", "hourly_rate", "markup_percent")
    }
    assert is_kept(shop)
    clear = "25% markup on all parts" if which == "markup" else SAID[which]
    assert TOTAL in tell(shop, clear, [rate(which, clear)])


def test_a_sum_for_the_labor_is_no_rate_and_the_hours_come_back(shop: Garage) -> None:
    """The sum contradicts the 1.5 hours, so that line waits, as before. Nothing is lost."""
    leave_unset(shop, ["labor"])
    shop.history.clear()
    shop.say(ASK, everything(), LABOR, chat="sum")
    shop.name = "sum"
    reply = tell(shop, "400 for labor", [rate("labor", "400 for labor")])
    assert "Was 1.5 hr, until you wrote" in row(reply, 2)
    assert "**Not used from your message:** 400 for labor" in reply
    assert newest(shop).saved()["document"]["hourly_rate"] is None
    tell(shop, "1.5 hours", [hours("L2", "1.5 hours")])
    assert is_kept(shop)
    assert TOTAL in tell(shop, SAID["labor"], rates(["labor"]))


def test_a_number_alone_answers_the_question_and_is_no_price_later(shop: Garage) -> None:
    """The 25 was the markup. A later "never mind" must not find a second cost there."""
    leave_unset(shop, ["markup"])
    shop.history.clear()
    shop.say(ASK, everything(), MARKUP, chat="alone")
    reply = shop.say("25", [rate("markup", "25")], "All right.", chat="alone")
    assert TOTAL in reply
    assert "Not used" not in reply
    assert "**Rates for this quote only:** markup 25%" in reply
    shop.name = "alone"
    held = tell(shop, "Knock 10 off the alternator", [price("L1", "Knock 10 off the alternator")])
    assert "Total $" not in held
    assert TOTAL in tell(shop, "never mind", [price("L1", "never mind")])


def test_a_tax_beside_a_price_is_read_before_the_price_is_on_the_quote(shop: Garage) -> None:
    leave_unset(shop, ["tax"])
    lines = add(new("part", "Alternator"), labor(WORK, hours_words="1.5 hours"))
    start(shop, "Alternator on a 2010 Outback, 1.5 hours", [job(OUTBACK, WORK), lines])
    said = "The alternator costs me $180, tax is 6%"
    seen: list[dict[str, Any]] = []
    first = noting(seen, "What does it cost you?")
    shop.say(said, [rate("tax", "tax is 6%")], first, chat=shop.name)
    assert "error" not in seen[0]
    cost = price("L1", "The alternator costs me $180")
    assert TOTAL in tell(shop, said, [cost, rate("tax", "tax is 6%")])


def test_a_line_with_a_markup_of_its_own_is_named(shop: Garage) -> None:
    """F5. Typed on the page: 180.00 x 1.50 = 270.00. It stays, and the owner hears of it."""
    leave_unset(shop, ["markup"])
    start(shop, ASK, everything())
    quote = newest(shop)
    body = editable(quote.send("GET", quote.path))
    part = body["document"]["lines"][0]
    part |= {"markup_percent": "50", "source": ""}
    part.pop("cost_said", None)
    quote.send("PUT", quote.path, body)
    reply = tell(shop, SAID["markup"], rates(["markup"]))
    assert "| $270.00 | $270.00 |" in row(reply, 1)
    assert "**Line 1 keeps its own markup of 50%.**" in below(reply)
    # Without one of its own, nothing is said.
    assert "keeps its own" not in start(shop, ASK, everything())


def test_the_reply_says_how_each_rate_was_read(shop: Garage) -> None:
    leave_unset(shop, EVERY)
    start(shop, ASK, everything())
    reply = tell(shop, ", ".join(SAID.values()), rates(EVERY))
    said = "**Rates for this quote only:** sales tax 6%, labor $120.00 an hour, markup 25%."
    assert said in reply
    assert f"You wrote \u201c{', '.join(SAID.values())}\u201d" in reply
    assert Decimal(newest(shop).saved()["document"]["hourly_rate"]) == 120


# --- Second review of 2.7, first half ----------------------------------------------------------


def typed_on_the_page(shop: Garage, **values: Any) -> None:
    quote = newest(shop)
    body = editable(quote.send("GET", quote.path))
    part = body["document"]["lines"][0]
    part.pop("cost_said", None)
    part.pop("held", None)
    body["document"]["lines"][0] = part | {"source": "", "unit_price": None} | values
    quote.send("PUT", quote.path, body)


def test_a_correction_of_the_markup_reaches_a_cost_typed_on_the_page(shop: Garage) -> None:
    """The line had no markup of its own. 100.00 x 1.52, and then 100.00 x 1.25."""
    leave_unset(shop, ["markup"])
    start(shop, ASK, everything())
    typed_on_the_page(shop, unit_cost="100", markup_percent=None)
    assert "| $152.00 |" in tell(shop, "Markup is 52%", [rate("markup", "Markup is 52%")])
    reply = tell(shop, "Markup is 25%", [rate("markup", "Markup is 25%")])
    assert "| $125.00 |" in reply
    assert "its own markup" not in reply


def test_a_markup_that_the_owner_typed_stays_also_if_it_is_the_same_number(shop: Garage) -> None:
    leave_unset(shop, ["markup"])
    start(shop, ASK, everything())
    typed_on_the_page(shop, unit_cost="100", markup_percent="52")
    for number in (52, 25):
        said = f"Markup is {number}%"
        assert "| $152.00 |" in (reply := tell(shop, said, [rate("markup", said)]))
    assert "Line 1 keeps its own markup of 52%" in reply


def test_a_markup_typed_in_an_older_tab_is_the_owners_too(shop: Garage) -> None:
    """The page before this change sends the mark back as it got it."""
    start(shop, ASK, everything())
    part = newest(shop).saved()["document"]["lines"][0]
    assert part["usual_markup"] is True
    typed_on_the_page(
        shop, markup_percent="77", unit_cost="100", usual_markup=True, source="You wrote"
    )
    assert "usual_markup" not in newest(shop).saved()["document"]["lines"][0]
    reply = tell(shop, "Markup is 30%", [rate("markup", "Markup is 30%")])
    assert "Line 1 keeps its own markup of 77%" in reply


def test_the_usual_markup_that_the_page_fills_in_follows_too(shop: Garage) -> None:
    start(shop, ASK, everything())
    typed_on_the_page(shop, markup_percent="25", unit_cost="100", usual_markup=True)
    reply = tell(shop, "Markup is 30%", [rate("markup", "Markup is 30%")])
    assert "| $130.00 |" in reply


def test_a_correction_reaches_a_cost_that_waits(shop: Garage) -> None:
    """Held while the owner's words are unclear. "Never mind" brings it back with the new markup."""
    leave_unset(shop, ["markup"])
    start(shop, ASK, everything())
    typed_on_the_page(shop, unit_cost="100", markup_percent=None)
    tell(shop, "Markup is 52%", [rate("markup", "Markup is 52%")])
    unclear = "Knock 10 off the alternator"
    assert "$152.00 |" not in row(tell(shop, unclear, [price("L1", unclear)]), 1)
    # The alternator waits for its price, so "markup is 25%" alone could be for it.
    said = "Markup is 25% for this quote"
    tell(shop, said, [rate("markup", said)])
    assert "| $125.00 |" in row(tell(shop, "never mind", [price("L1", "never mind")]), 1)


# --- The tester's findings on 07f8fdd ----------------------------------------------------------


@pytest.mark.parametrize(
    ("which", "said"),
    [("labor", "plus 10 an hour"), ("tax", "plus 2% tax"), ("markup", "& 5% markup")],
)
def test_an_addition_never_replaces_a_rate(shop: Garage, which: str, said: str) -> None:
    assert TOTAL in start(shop, ASK, everything())
    seen: list[dict[str, Any]] = []
    shop.say(said, [rate(which, said)], noting(seen, "How much in all?"), chat=shop.name)
    assert "error" in seen[0]
    assert TOTAL in tell(shop, "Show it", [("show_quote", {})])


def test_the_reply_shows_all_that_the_owner_wrote_for_a_rate(shop: Garage) -> None:
    leave_unset(shop, ["tax", "labor"])
    start(shop, ASK, everything())
    said = "The tax is 6% and the labor rate is 120"
    reply = tell(shop, said, [rate("tax", "6%"), rate("labor", "120")])
    assert "You wrote “the tax is 6% and the labor rate is 120”." in reply


ONE_NUMBER = [
    ("tax", TAX, "8.25", "8.25"),
    ("tax", TAX, "it's 7", "7"),
    ("tax", TAX, "tax is 9.5", "9.5"),
    ("tax", TAX, "tax is 60", "60"),  # the app takes it for no rate either
    ("tax", TAX, "around 8", "8"),
    ("labor", LABOR, "130", "130"),
    ("labor", LABOR, "130 hourly", "130"),
    ("labor", LABOR, "130 is what we charge", "130"),
    ("markup", MARKUP, "30", "30"),
]


@pytest.mark.parametrize("order", ["rate first", "price first", "one message later"])
@pytest.mark.parametrize(("which", "question", "said", "number"), ONE_NUMBER)
def test_a_number_that_is_a_rate_is_no_price_and_no_hours(
    shop: Garage, which: str, question: str, said: str, number: str, order: str
) -> None:
    leave_unset(shop, [which])
    shop.history.clear()
    shop.name = "one-use"
    shop.say(ASK, everything(), question, chat=shop.name)
    is_rate = [rate(which, said)]
    for words in {said, number}:
        steal = [price("L1", words), hours("L2", words)]
        steal.append(("set_price", {"line": "L1", "words": words, "meaning": "selling_price"}))
        if order == "one message later":
            tell(shop, said, is_rate)
            tell(shop, "hang on", steal)
        else:
            tell(shop, said, *([is_rate, steal] if order == "rate first" else [steal, is_rate]))
        assert is_kept(shop), words
        shop.history = shop.history[:2]


def test_a_number_that_is_a_price_is_no_rate(shop: Garage) -> None:
    leave_unset(shop, ["labor"])
    start(shop, ASK, everything())
    said = "the alternator costs me 90 an hour"
    seen: list[dict[str, Any]] = []
    steps = [price("L1", said)], [rate("labor", "90 an hour")], noting(seen, "What is the rate?")
    shop.say(said, *steps, chat=shop.name)
    assert "error" in seen[0]
    assert newest(shop).saved()["document"]["hourly_rate"] is None


@pytest.mark.parametrize(
    ("said", "cost", "tax"),
    [
        ("$45, tax 6%", "$45", "tax 6%"),
        ("45 and 6%", "45", "6%"),
        ("tax 6%, belt 45", "belt 45", "tax 6%"),
    ],
)
@pytest.mark.parametrize("tax_first", [True, False])
def test_a_price_and_the_tax_are_both_read(
    shop: Garage, said: str, cost: str, tax: str, tax_first: bool
) -> None:
    """45.00 and 6 % sales tax: 2.70."""
    leave_unset(shop, ("tax",))
    lines = add(new("part", "Drive belt"))
    known = job(OUTBACK, "Drive belt")
    ask = "The belt still needs your price. What sales tax rate should I use?"
    shop.history.clear()
    shop.name = "chat-belt"
    shop.say("Belt on a 2010 Outback", [known, lines], ask, chat=shop.name)
    calls = [
        rate("tax", tax),
        ("set_price", {"line": "L1", "words": cost, "meaning": "selling_price"}),
    ]
    reply = tell(shop, said, calls if tax_first else calls[::-1])
    assert "**Total $47.70**" in reply


def test_a_markup_beside_a_part_without_a_price_is_asked_about(shop: Garage) -> None:
    """The reply only says "All right." The table says that the belt needs a price."""
    leave_unset(shop, ("markup",))
    lines = add(new("part", "Drive belt"), labor(WORK, hours_words="1 hour"))
    start(shop, "Belt on a 2010 Outback, 1 hour", [job(OUTBACK, WORK), lines])
    said = "30% over my cost"
    tell(shop, said, [rate("markup", said)])
    assert "markup_percent" not in newest(shop).saved()["document"]


@pytest.mark.parametrize(
    "ask", ["Does this look good to you?", "Do you want to accept this quote?"]
)
def test_a_yes_to_the_go_ahead_accepts(shop: Garage, ask: str) -> None:
    start(shop, ASK, everything())
    shop.say("Show it", [("show_quote", {})], ask, chat=shop.name)
    tell(shop, "yes", [accept("yes")])
    assert "needs_acceptance" not in newest(shop).saved()["document"]


# --- The second test of the change ------------------------------------------------------------


@pytest.mark.parametrize("ask", ["What markup should I use?", "Anything else?"])
@pytest.mark.parametrize("said", ["1.3 times cost", "30 points over cost", "cost times 1.3"])
def test_a_factor_is_no_cost(shop: Garage, ask: str, said: str) -> None:
    leave_unset(shop, ("markup",))
    lines = add(new("part", "Drive belt"), labor(WORK, hours_words="1 hour"))
    start(shop, "Belt on a 2010 Outback, 1 hour", [job(OUTBACK, WORK), lines])
    shop.say("Show it", [("show_quote", {})], ask, chat=shop.name)
    seen: list[dict[str, Any]] = []
    shop.say(said, [price("L1", said)], noting(seen, "What is the cost?"), chat=shop.name)
    assert "error" in seen[0]
    line = newest(shop).saved()["document"]["lines"][0]
    assert line.get("unit_cost") is None
    assert line.get("unit_price") is None


@pytest.mark.parametrize("said", ["yes", "sure", "ok", "go ahead", "do it"])
def test_a_yes_to_an_offered_part_does_not_accept_the_quote(shop: Garage, said: str) -> None:
    start(shop, ASK, everything())
    offer = "Let me know if you want the belt."
    shop.say("Show it", [("show_quote", {})], offer, chat=shop.name)
    seen: list[dict[str, Any]] = []
    shop.say(said, [accept(said)], noting(seen, "Which belt?"), chat=shop.name)
    assert "error" in seen[0]
    good = "Let me know if this looks good."
    shop.say("Show it", [("show_quote", {})], good, chat=shop.name)
    seen.clear()
    shop.say(said, [accept(said)], noting(seen, "Done."), chat=shop.name)
    assert "error" not in seen[0]


def test_an_unclear_labor_rate_leaves_the_hours(shop: Garage) -> None:
    """120 can be no hours. The rate stays open, so the quote can't go out without it."""
    leave_unset(shop, EVERY)
    lines = add(
        new("part", "Alternator"), new("part", "Belt"), labor(WORK, hours_words="1.5 hours")
    )
    start(shop, "Alternator and belt on a 2010 Outback, 1.5 hours", [job(OUTBACK, WORK), lines])
    ask = "What sales tax rate, labor rate and markup should I use for this quote?"
    shop.say("Show it", [("show_quote", {})], ask, chat=shop.name)
    said = "labor 120, the belt is 120 too"
    calls = [price("L2", "the belt is 120 too"), rate("labor", "labor 120"), hours("L3", said)]
    seen: list[dict[str, Any]] = []
    shop.say(said, *([call] for call in calls), noting(seen, ask), chat=shop.name)
    document = newest(shop).saved()["document"]
    assert document["lines"][2]["quantity"] == "1.5"
    assert document["lines"][2].get("held") is None
    assert document["lines"][1]["unit_cost"] == "120"
    assert document["hourly_rate"] is None
    tell(shop, "labor rate is 120", [rate("labor", "labor rate is 120")])
    assert newest(shop).saved()["document"]["hourly_rate"] == "120"


@pytest.mark.parametrize(
    "said", ["belt 45, labor 120", "labor is 120", "labor's 120", "120 for labor", "labor 120"]
)
@pytest.mark.parametrize("takes", ["rate", "hours", "price"])
def test_the_labor_rate_brings_the_hours_back(shop: Garage, said: str, takes: str) -> None:
    leave_unset(shop, ("labor",))
    lines = add(new("part", "Belt"), labor(WORK, hours_words="1.5 hours"))
    start(shop, "Belt on a 2010 Outback, 1.5 hours", [job(OUTBACK, WORK), lines])
    ask = "What does the belt cost you? What labor rate should I use?"
    shop.say("Show it", [("show_quote", {})], ask, chat=shop.name)
    calls = {"rate": rate("labor", said), "hours": hours("L2", said), "price": price("L1", said)}
    tell(shop, said, [calls[takes]])
    tell(shop, "labor rate is 120", [rate("labor", "labor rate is 120")])
    document = newest(shop).saved()["document"]
    assert document["hourly_rate"] == "120"
    assert document["lines"][1]["quantity"] == "1.5"
    assert document["lines"][1].get("held") is None


@pytest.mark.parametrize("wrong", ["those hours are wrong", "the time is off", "redo the hours"])
def test_hours_that_the_owner_calls_wrong_stay_open(shop: Garage, wrong: str) -> None:
    leave_unset(shop, ("labor",))
    lines = add(new("part", "Belt"), labor(WORK, hours_words="1.5 hours"))
    start(shop, "Belt on a 2010 Outback, 1.5 hours", [job(OUTBACK, WORK), lines])
    ask = "What does the belt cost you? What labor rate should I use?"
    shop.say("Show it", [("show_quote", {})], ask, chat=shop.name)
    said = f"{wrong}, labor 120"
    tell(shop, said, [hours("L2", said)])
    tell(shop, "labor rate is 120", [rate("labor", "labor rate is 120")])
    line = newest(shop).saved()["document"]["lines"][1]
    assert (line["quantity"], bool(line.get("held"))) == (None, True)


def test_the_cost_of_a_part_and_the_labor_rate(shop: Garage) -> None:
    leave_unset(shop, ("labor",))
    lines = add(new("part", "Belt"), labor(WORK, hours_words="1.5 hours"))
    start(shop, "Belt on a 2010 Outback, 1.5 hours", [job(OUTBACK, WORK), lines])
    ask = "What does the belt cost you? What labor rate should I use?"
    shop.say("Show it", [("show_quote", {})], ask, chat=shop.name)
    said = "the belt costs me 40, labor rate is 130"
    tell(shop, said, [price("L1", "the belt costs me 40"), rate("labor", "labor rate is 130")])
    document = newest(shop).saved()["document"]
    assert (document["lines"][0]["unit_cost"], document["hourly_rate"]) == ("40", "130")
    tell(shop, "raise the labor rate to 140", [rate("labor", "raise the labor rate to 140")])
    seen: list[dict[str, Any]] = []
    lower = "raise the labor rate to 14"
    shop.say(lower, [rate("labor", lower)], noting(seen, "Is it 14 or 140?"), chat=shop.name)
    assert "other way" in seen[0]["error"]
    assert newest(shop).saved()["document"]["hourly_rate"] == "140"
