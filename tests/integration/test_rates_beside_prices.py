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
from tests.integration.test_suggested_quotes import row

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


def test_a_rate_beside_a_price_waits_until_the_price_is_on_the_quote(shop: Garage) -> None:
    leave_unset(shop, ["tax"])
    lines = add(new("part", "Alternator"), labor(WORK, hours_words="1.5 hours"))
    start(shop, "Alternator on a 2010 Outback, 1.5 hours", [job(OUTBACK, WORK), lines])
    said = "The alternator costs me $180, tax is 6%"
    wrong: list[dict[str, Any]] = []
    first = noting(wrong, "What does it cost you?")
    shop.say(said, [rate("tax", "tax is 6%")], first, chat=shop.name)
    assert "set those first" in wrong[0]["error"]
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
