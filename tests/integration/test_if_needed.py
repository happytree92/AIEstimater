""" "If needed" lines: priced, shown apart, and in no total (change 3.3, ADR-0050).

A scripted model plays the chat, in the shop of `test_similar_jobs.py`: labor is 120.00 an hour,
sales tax 6 % and markup 25 %. Invented data only.
"""

import json
from copy import deepcopy
from typing import Any

import pytest

from estimator.workspace.documents import Document, saved
from tests.integration import test_similar_jobs as similar
from tests.integration.test_live_conversations import OUTBACK, hours
from tests.integration.test_missing_rates import set_shop
from tests.integration.test_newer_drafts import Quote, editable
from tests.integration.test_quote_chat import Call, add, new, noting
from tests.integration.test_retrieval_boundary import decide
from tests.integration.test_similar_jobs import Garage, job, labor, newest, start, tell
from tests.integration.test_suggested_quotes import accept, export, row, try_export
from tests.integration.test_workspace import API, checked, sample_pdf

shop = similar.shop

WORK = "Replace alternator"
ASK = "Alternator on a 2010 Outback, 450 for it, 2 hours. If needed, resurface the flywheel, 85"
IF = "If needed, resurface the flywheel, 85"
FIRST = "Alternator on a 2010 Outback, 450 for it, 2 hours."
FLYWHEEL = "Resurface flywheel"
APART = "**If needed, not in the total** (before tax)"
# 450.00 + 2 x 120.00 = 690.00. Sales tax at 6 % is 41.40.
WITHOUT = "**Total $731.40**"
# 690.00 + 85.00 = 775.00. Sales tax is 46.50.
WITH = "**Total $821.50**"


def sell(line: str, words: str) -> Call:
    return "set_price", {"line": line, "words": words, "meaning": "selling_price"}


def flywheel(words: str = IF) -> dict[str, str]:
    return new("service", "Resurface flywheel", if_needed_words=words)


def mark(line: str, words: str) -> Call:
    return "change_line", {"line": line, "action": "if_needed", "quantity": "", "words": words}


def include(line: str, words: str) -> Call:
    return "change_line", {"line": line, "action": "include", "quantity": "", "words": words}


def begin(shop: Garage, said: str = ASK, *lines: dict[str, str], priced: bool = True) -> str:
    chosen = lines or (flywheel(),)
    calls = [
        job(OUTBACK, WORK, customer="Demo Customer"),
        add(new("part", "Alternator"), labor(WORK, hours_words="2 hours"), *chosen),
        sell("L1", "450 for it"),
    ]
    return start(shop, said, calls + ([sell("L3", IF)] if priced else []))


def ask(shop: Garage, said: str, *calls: Call) -> tuple[dict[str, Any], str]:
    """What the AI is told, and what the owner sees."""
    seen: list[dict[str, Any]] = []
    reply = shop.say(said, list(calls), noting(seen, "All right."), chat=shop.name)
    return seen[0], reply


def stored(shop: Garage) -> dict[str, Any]:
    return dict(newest(shop).saved()["document"])


# --- The chat --------------------------------------------------------------------------------


def test_an_if_needed_line_has_a_price_and_is_not_in_the_total(shop: Garage) -> None:
    """The row for 3.3 in docs/project/acceptance.md."""
    reply = begin(shop)
    assert WITHOUT in reply
    assert "Subtotal $690.00" in reply
    assert "Sales tax (6%) $41.40" in reply
    assert "| $85.00 | $85.00 |" in row(reply, 3)
    assert row(reply, 3).casefold().count(IF.casefold()) == 1, "the owner's own words, once"
    table = reply.splitlines()
    apart = next(at for at, line in enumerate(table) if APART in line)
    assert table.index(row(reply, 2)) < apart < table.index(row(reply, 3))


def test_no_card_fee_is_taken_on_it(shop: Garage) -> None:
    set_shop(shop, card_fee={"percent": "3", "base": "total", "taxable": True})
    begin(shop)
    reply = tell(shop, "He pays by card", [("set_card_payment", {"by_card": True})])
    # 3 % of 731.40 is 21.94. Tax on 711.94 is 42.72.
    assert "Card fee (3%) $21.94" in reply
    assert "**Total $754.66**" in reply


def test_the_owner_puts_it_in_the_total_and_takes_it_out_again(shop: Garage) -> None:
    begin(shop)
    reply = tell(shop, "include the flywheel", [include("L3", "include the flywheel")])
    assert WITH in reply
    assert APART not in reply
    reply = tell(
        shop, "the flywheel only if it's worn", [mark("L3", "the flywheel only if it's worn")]
    )
    assert WITHOUT in reply
    assert "| $85.00 | $85.00 |" in row(reply, 3), "the price stays"


def test_the_ai_cannot_take_a_line_out_of_the_total(shop: Garage) -> None:
    """That would be a quote that is too low."""
    reply = begin(shop, ASK, flywheel(), new("part", "Drive belt", if_needed_words=IF))
    assert "Drive belt" in row(reply, 4)
    assert reply.index("| 4 |") < reply.index(APART) < reply.index("| 3 |")
    assert stored(shop)["lines"][3].get("if_needed") is None
    before = stored(shop)
    for words in ("the alternator only if needed", IF, "thanks"):
        told, _ = ask(shop, "thanks", mark("L1", words))
        assert "error" in told, words
        assert stored(shop) == before


def test_the_ai_is_told_to_ask_about_a_line_that_it_marked_on_its_own(shop: Garage) -> None:
    lines = add(new("part", "Alternator", if_needed_words="if needed"))
    seen: list[dict[str, Any]] = []
    shop.history.clear()
    said = "Alternator on a 2010 Outback"
    shop.say(said, [job(OUTBACK, WORK), lines], noting(seen, "Added."), chat="own")
    assert "Alternator" in json.dumps(seen[0]["ask"])
    assert "if_needed" not in seen[0]["lines"][0]


def test_the_ai_cannot_put_a_line_in_the_total(shop: Garage) -> None:
    begin(shop)
    before = stored(shop)
    for said, words in (("thanks", "include the flywheel"), ("the flywheel is 85", "flywheel")):
        told, _ = ask(shop, said, include("L3", words))
        assert "error" in told
        assert stored(shop) == before


def test_words_that_were_taken_back_mark_nothing(shop: Garage) -> None:
    """The AI may not use the first message again after "include the flywheel"."""
    begin(shop)
    tell(shop, "include the flywheel", [include("L3", "include the flywheel")])
    gone: Call = ("change_line", {"line": "L3", "action": "remove", "quantity": ""})
    tell(shop, "thanks", [gone, add(flywheel())])
    assert stored(shop)["lines"][-1].get("if_needed") is None


def test_the_ai_sees_the_mark_and_no_price(shop: Garage) -> None:
    begin(shop)
    told, _ = ask(shop, "Show it", ("show_quote", {}))
    assert [line.get("if_needed", False) for line in told["lines"]] == [False, False, True]
    assert told["finished"] is True
    assert "85.00" not in json.dumps([one.messages for one in shop.script.requests])


def test_without_a_tax_rate_the_amount_so_far_leaves_it_out(shop: Garage) -> None:
    set_shop(shop, tax_percent=None)
    reply = begin(shop)
    assert "Priced so far $690.00, before tax." in reply


def test_names_are_escaped(shop: Garage) -> None:
    reply = begin(
        shop,
        ASK,
        new("service", "Resurface *flywheel* | <b>x</b>", if_needed_words=IF),
        priced=False,
    )
    assert r"Resurface \*flywheel\* \| \<b\>x\</b\>" in reply
    assert "<b>" not in reply.replace(r"\<b", "")


def test_a_customer_supplied_part_is_never_if_needed(shop: Garage) -> None:
    begin(
        shop,
        "Alternator on a 2010 Outback, 450 for it, 2 hours",
        new("part", "Tensioner"),
        priced=False,
    )
    supplies: Call = ("change_line", {"line": "L3", "action": "customer_supplies", "quantity": ""})
    tell(shop, "they bring the tensioner", [supplies])
    said = "the tensioner only if needed"
    assert "error" in ask(shop, said, mark("L3", said))[0]


# --- A price that is missing ------------------------------------------------------------------


def test_one_without_a_price_stops_nothing_and_is_never_free(shop: Garage) -> None:
    """The total stands, and the quote can be accepted. The PDF leaves the line out."""
    said = "Alternator on a 2010 Outback, 450 for it, 2 hours. Resurface the flywheel if needed"
    reply = begin(shop, said, flywheel("Resurface the flywheel if needed"), priced=False)
    assert WITHOUT in reply
    assert "**needs your price**" in row(reply, 3)
    assert "**Not on the PDF yet:** Resurface flywheel. It still needs your price." in reply
    question = {"generation": newest(shop).saved()["generation"], "message": "Resurface flywheel"}
    quote = newest(shop)
    checks = quote.send("POST", quote.path + "/conversation", question)["checks"]
    assert "enter cost and markup or price, if needed, not in the total" in checks[0]

    assert WITHOUT in tell(shop, "looks good", [accept("looks good")])
    pdf = export(newest(shop))
    assert "$731.40" in pdf
    assert "lywheel" not in pdf
    assert "If needed" not in pdf

    # A price that comes later is a new offer.
    reply = tell(shop, "the flywheel is 85", [sell("L3", "the flywheel is 85")])
    assert "**Not accepted yet.**" in reply
    assert "Not on the PDF yet" not in reply
    assert try_export(newest(shop)).status_code == 409


def test_labor_without_hours_stops_nothing(shop: Garage) -> None:
    said = "Alternator on a 2010 Outback, 450 for it, 2 hours. Free up the bolts if needed"
    words = "Free up the bolts if needed"
    reply = begin(shop, said, labor("Free up bolts", if_needed_words=words), priced=False)
    assert WITHOUT in reply
    assert "**needs the hours**" in row(reply, 3)
    reply = tell(shop, "the bolts take 1.5 hours", [hours("L3", "the bolts take 1.5 hours")])
    assert "| 1.5 hr | $120.00/hr | $180.00 |" in row(reply, 3)
    assert WITHOUT in reply
    shop_line = stored(shop)["lines"][2]
    assert (shop_line["quantity"], shop_line["if_needed"]["quantity"]) == (None, "1.5")


def test_a_quote_with_nothing_else_has_no_total(shop: Garage) -> None:
    """A total of 0.00 would read as free."""
    said = "2010 Outback. " + IF
    reply = start(
        shop,
        said,
        [job(OUTBACK, WORK, customer="Demo Customer"), add(flywheel()), sell("L1", IF)],
    )
    assert "Total $" not in reply
    assert "nothing in the total yet" in reply
    assert "error" in ask(shop, "looks good", accept("looks good"))[0]
    pressed = newest(shop)
    body = {"generation": pressed.saved()["generation"]}
    answer = shop.client.post(f"{API}{pressed.path}/accept", json=body)
    assert answer.status_code == 409
    assert try_export(pressed).status_code == 409


# --- The yes and the PDF --------------------------------------------------------------------


def test_the_pdf_shows_it_apart_and_a_changed_mark_needs_a_new_yes(shop: Garage) -> None:
    begin(shop)
    tell(shop, "looks good", [accept("looks good")])
    pdf = export(newest(shop))
    assert "If needed, not in the total" in pdf
    assert "before tax" in pdf
    assert pdf.index("Alternator") < pdf.index("$731.40") < pdf.index("Resurface flywheel")
    assert "$85.00" in pdf
    assert "$816" not in pdf
    assert "You wrote" not in pdf
    assert "needed, resurface" not in pdf, "the owner's words are not for the customer"

    said = "include the flywheel"
    reply = tell(shop, said, [include("L3", said)])
    assert WITH in reply
    assert "**Not accepted yet.**" in reply
    assert try_export(newest(shop)).status_code == 409
    tell(shop, "looks good", [accept("looks good")])
    assert "$821.50" in export(newest(shop))


def test_a_suggested_price_on_it_waits_for_the_yes_too(shop: Garage) -> None:
    """The PDF would show it, so the owner has to agree to it. It is no part of the total."""
    begin(shop)
    quote = newest(shop)
    document = quote.saved()["document"]
    inside = document["lines"][2]["if_needed"]
    inside |= {"unit_price": None, "source": "", "said": None}
    inside["suggested"] = {"unit_price": "85.00", "source": "Demo job", "jobs": 1}
    document.pop("needs_acceptance")
    quote.replace_document(document)
    reply = shop.say("show it", [("show_quote", {})], "Here.", chat=shop.name)
    assert "Suggested from Demo job" in row(reply, 3)
    assert "This total includes suggested values" not in reply
    assert "**Not accepted yet.**" in reply
    assert try_export(quote).status_code == 409
    quote.send("POST", quote.path + "/accept", {"generation": quote.saved()["generation"]})
    assert "$85.00" in export(quote)


# --- One number, one use --------------------------------------------------------------------


def test_its_price_is_not_used_for_another_line(shop: Garage) -> None:
    begin(shop, ASK, flywheel(), new("part", "Tensioner"))
    told, _ = ask(shop, "and the tensioner", sell("L4", IF))
    assert "error" in told
    told, _ = ask(shop, "and the tensioner", ("set_rate", {"which": "labor", "words": IF}))
    assert "error" in told


def test_its_hours_are_not_replaced_by_a_past_job(shop: Garage) -> None:
    """Saved hours are inside the mark. A new line, and so new suggestions, must not lose them."""
    words = "Free up the bolts if needed, 1.5 hours"
    said = "Alternator on a 2010 Outback, 450 for it, 2 hours. " + words
    begin(
        shop, said, labor("Free up bolts", hours_words=words, if_needed_words=words), priced=False
    )
    reply = tell(shop, "it's a 2015 Mustang GT", [job(similar.MUSTANG, "Replace clutch")])
    assert "| 1.5 hr |" in row(reply, 3)


def test_a_markup_of_the_quote_reaches_it(shop: Garage) -> None:
    words = "a tensioner if needed, it costs me 40"
    said = "Alternator on a 2010 Outback, 450 for it, 2 hours. " + words
    begin(shop, said, new("part", "Tensioner", if_needed_words=words), priced=False)
    cost: Call = ("set_price", {"line": "L3", "words": words, "meaning": "supplier_cost"})
    # It is not the latest message any more, and still the owner's own number.
    assert "| $50.00 | $50.00 |" in row(tell(shop, "go on", [cost]), 3)
    rate: Call = ("set_rate", {"which": "markup", "words": "markup is 50 percent"})
    assert "| $60.00 | $60.00 |" in row(tell(shop, "markup is 50 percent", [rate]), 3)


# --- The workspace page -----------------------------------------------------------------------


def test_the_page_opens_saves_and_moves_it(shop: Garage) -> None:
    begin(shop)
    tell(shop, "looks good", [accept("looks good")])
    quote = newest(shop)
    before = quote.saved()["document"]
    opened = quote.send("GET", quote.path)
    line = opened["document"]["lines"][2]
    assert line["unit_price"] == "85", "in the box where the page expects it"
    assert set(line["if_needed"]) == {"words"}
    saved_again = quote.send("PUT", quote.path, editable(opened))
    assert quote.saved()["document"] == before, "opening and saving changes nothing"

    line["if_needed"] = None
    body = editable(saved_again) | {"document": opened["document"]}
    answer = quote.send("PUT", quote.path, body)
    assert answer["document"]["needs_acceptance"] is True, "the owner accepts the new total"
    assert quote.send("POST", "/progress", answer["document"])["totals"]["total"] == "821.50"
    line["if_needed"] = {}
    quote.send("PUT", quote.path, editable(answer) | {"document": opened["document"]})
    assert quote.saved()["document"]["lines"][2]["unit_price"] is None


def test_another_change_on_the_page_asks_for_no_new_yes(shop: Garage) -> None:
    begin(shop)
    tell(shop, "looks good", [accept("looks good")])
    quote = newest(shop)
    opened = quote.send("GET", quote.path)
    opened["document"]["lines"][2]["unit_price"] = "90"
    answer = quote.send("PUT", quote.path, editable(opened))
    assert "needs_acceptance" not in answer["document"]


def test_the_page_shows_the_total_while_one_has_no_price(shop: Garage) -> None:
    begin(shop)
    document = newest(shop).send("GET", newest(shop).path)["document"]
    document["lines"][2] |= {"unit_price": None, "source": ""}
    for quantity in ("1", None):
        document["lines"][2]["quantity"] = quantity
        shown = newest(shop).send("POST", "/progress", document)
        assert shown["totals"]["total"] == "731.40"
        assert len(shown["lines"]) == 3
        assert shown["lines"][2]["amount"] is None
    # Another line is open, so there is only an amount so far. It leaves the 85.00 out.
    document["lines"][2] |= {"unit_price": "85", "quantity": "1"}
    document["lines"][0] |= {"unit_price": None, "source": ""}
    shown = newest(shop).send("POST", "/progress", document)
    assert (shown["totals"], shown["count"], shown["partial"]) == (None, 1, "240.00")


# --- Copies, templates and past jobs ----------------------------------------------------------


def exported(shop: Garage) -> Quote:
    begin(shop)
    return sent(shop)


def sent(shop: Garage) -> Quote:
    tell(shop, "looks good", [accept("looks good")])
    quote = newest(shop)
    quote.send("POST", quote.path + "/export", {"generation": quote.saved()["generation"]})
    return quote


def test_a_copy_and_a_revision_keep_the_mark(shop: Garage) -> None:
    quote = exported(shop)
    opened = quote.send("GET", quote.path)
    copy = quote.send("POST", "/estimates", opened["document"])
    body = {"generation": opened["generation"]}
    branch = quote.send("POST", quote.path + "/revisions/1/branch", body)
    for made in (copy, branch):
        again = Quote(shop, number=made["id"])
        assert again.saved()["document"]["lines"][2]["unit_price"] is None
        assert again.send("POST", "/progress", made["document"])["totals"]["total"] == "731.40"


def test_a_past_job_and_a_template_do_not_take_it_for_done_work(shop: Garage) -> None:
    """Only what the invoice bills teaches a price. The quote's own lines leave it out."""
    quote = exported(shop)
    bill: dict[str, Any] = {"estimate_id": quote.number, "revision": 1}
    bill["invoice"] = sample_pdf("Invoice", "I-NOW", "45.00")
    parsed = quote.send("POST", "/pairs", bill)
    names = [line["description"] for line in parsed["estimate"]["lines"]]
    assert names == ["Alternator", WORK]
    assert parsed["estimate"]["subtotal"] == "690.00"
    quote.pair = quote.send("POST", "/pairs", bill | checked(parsed, "Demo job"))["id"]
    decide(shop.client, quote.pair, "approve_pair")

    rows = quote.send("GET", f"/templates/{quote.number}/1")
    assert [line["if_needed"] for line in rows] == [False, False, True]

    calls = [job(OUTBACK, WORK), add(new("service", "Resurface flywheel"))]
    reply = start(shop, "Flywheel on a 2010 Outback", calls)
    assert "85" not in reply
    assert "**needs your price**" in row(reply, 1)


# --- Old words, a swap and a number ---------------------------------------------------------


def remove(line: str) -> Call:
    return "change_line", {"line": line, "action": "remove", "quantity": ""}


def marks(shop: Garage) -> dict[str, bool]:
    return {line["description"]: "if_needed" in line for line in stored(shop)["lines"]}


def test_the_words_before_the_quote_still_count(shop: Garage) -> None:
    """The chat had to ask for the car first."""
    shop.history.clear()
    shop.say("Alternator, 450. " + IF, "What car is it?", chat="car")
    shop.name = "car"
    tell(shop, "2010 Outback", [job(OUTBACK, WORK), add(new("part", "Alternator"), flywheel())])
    assert marks(shop) == {"Alternator": False, "Resurface flywheel": True}


def test_later_words_on_the_line_end_the_old_ones(shop: Garage) -> None:
    shop.history.clear()
    shop.say("Alternator, 450. " + IF, "What car is it?", chat="car")
    shop.name = "car"
    said = "2010 Outback. How much is a flywheel?"
    told, _ = ask(shop, said, job(OUTBACK, WORK), add(flywheel()))
    assert "Resurface flywheel" in told["ask"][0]
    assert marks(shop) == {"Resurface flywheel": False}


@pytest.mark.parametrize("on_page", [True, False])
def test_old_words_are_dead_once_the_line_is_in_the_total(shop: Garage, on_page: bool) -> None:
    begin(shop)
    if on_page:
        quote = newest(shop)
        opened = quote.send("GET", quote.path)
        opened["document"]["lines"][2]["if_needed"] = None
        quote.send("PUT", quote.path, editable(opened))
    else:
        said = "flywheel is not optional"
        assert WITH in tell(shop, said, [include("L3", said)])
    told, _ = ask(shop, "thanks", mark("L3", IF))
    assert "error" in told
    tell(shop, "thanks", [remove("L3"), add(flywheel())])
    assert marks(shop)["Resurface flywheel"] is False


@pytest.mark.parametrize("remove_first", [True, False])
@pytest.mark.parametrize(
    ("again", "keeps"),
    [
        (new("service", "Resurface flywheel"), True),
        (new("service", "resurface  Flywheel"), True),
        # Only alike, so the chat asks and the owner sees it in the total.
        (new("service", "Resurface flywheel, both sides"), False),
        (new("part", "Flywheel"), False),
        (new("part", "Resurface flywheel"), False),
    ],
)
def test_only_the_same_line_in_the_same_reply_keeps_the_mark(
    shop: Garage, remove_first: bool, again: dict[str, str], keeps: bool
) -> None:
    """Otherwise its price would go into the total, or another one would leave it."""
    begin(shop)
    calls = [remove("L3"), add(again)] if remove_first else [add(again), remove("L3")]
    told, _ = ask(shop, "thanks", *calls)
    assert list(marks(shop).values()) == [False, False, keeps]
    assert ("ask" in told) is not keeps
    if keeps:
        assert stored(shop)["lines"][2]["if_needed"]["words"] == IF


@pytest.mark.parametrize(
    ("said", "keeps"),
    [("use the one from the list", True), ("is it on the list?", False), ("thanks", False)],
)
@pytest.mark.parametrize("remove_first", [True, False])
def test_the_listed_part_that_the_owner_chose_keeps_the_mark(
    shop: Garage, remove_first: bool, said: str, keeps: bool
) -> None:
    words = "Drive belt only if needed"
    begin(shop, f"{FIRST} {words}", new("part", "Drive belt", if_needed_words=words), priced=False)
    listed = add(new("part", "Drive belt", part_id=similar.PARTS["SBT-88"]))
    told, _ = ask(shop, said, *([remove("L3"), listed] if remove_first else [listed, remove("L3")]))
    assert list(marks(shop).values()) == [False, False, keeps]
    assert ("ask" in told) is not keeps


@pytest.mark.parametrize(
    ("first", "said", "again"),
    [
        ("Belt", "add a timing belt, 70", new("part", "Timing belt")),
        ("Drive belt tensioner", "tensioner for it", new("part", "Tensioner for timing belt")),
        ("Drive belt tensioner", "add a tensioner bolt, 5", new("part", "Tensioner bolt")),
        ("Front brake rotors", "now add rear rotors, 160", new("part", "Rear brake rotors")),
        ("Hose", "add a heater hose, 30", new("part", "Heater hose")),
        ("Flywheel", "resurface the flywheel, 85", new("service", "Resurface flywheel")),
    ],
)
@pytest.mark.parametrize("is_later", [True, False])
def test_another_item_never_takes_the_mark(
    shop: Garage, first: str, said: str, again: dict[str, str], is_later: bool
) -> None:
    words = f"{first} only if needed"
    begin(shop, f"{FIRST} {words}", new("part", first, if_needed_words=words), priced=False)
    assert list(marks(shop).values()) == [False, False, True]
    if is_later:
        tell(shop, "thanks", [remove("L3")])
        tell(shop, said, [add(again)])
    else:
        tell(shop, said, [remove("L3"), add(again)])
    assert list(marks(shop).values()) == [False, False, False]


def test_a_listed_part_a_reply_later_is_asked_about(shop: Garage) -> None:
    words = "Drive belt only if needed"
    begin(shop, f"{FIRST} {words}", new("part", "Drive belt", if_needed_words=words), priced=False)
    tell(shop, "which belt do we stock?", [remove("L3")])
    listed = new("part", "Drive belt", part_id=similar.PARTS["SBT-88"])
    told, _ = ask(shop, "use the listed belt", add(listed))
    assert "only if needed" in told["ask"][0]
    assert "removed" not in stored(shop)


def test_a_line_that_the_page_put_in_the_total_stays_there(shop: Garage) -> None:
    begin(shop)
    tell(shop, "take it off", [remove("L3")])
    quote = newest(shop)
    opened = quote.send("GET", quote.path)
    plain = opened["document"]["lines"][0] | {"line_id": "LX", "source": "", "unit_price": "85"}
    opened["document"]["lines"].append(plain | {"kind": "service", "description": FLYWHEEL})
    quote.send("PUT", quote.path, editable(opened))
    tell(shop, "thanks", [remove("LX"), add(new("service", FLYWHEEL))])
    assert marks(shop)[FLYWHEEL] is False


def test_the_owner_puts_it_in_while_the_chat_swaps_it(shop: Garage) -> None:
    begin(shop)
    swap = [remove("L3"), add(new("service", FLYWHEEL))]
    told, _ = ask(shop, "the flywheel goes in now", *swap)
    assert marks(shop)[FLYWHEEL] is False
    assert "ask" not in told


@pytest.mark.parametrize(
    ("later", "is_marked"),
    [
        ("2010 Outback", True),
        ("It's a 2010 Outback, thanks", True),
        ("2010 Outback. Everything goes in, nothing optional", False),
        ("2010 Outback. Actually, do them both", False),
        ("2010 Outback, and he does want the flywheel", False),
        ("2010 Outback, he wants it all", False),
    ],
)
def test_every_message_after_the_words_has_to_be_understood(
    shop: Garage, later: str, is_marked: bool
) -> None:
    shop.history.clear()
    shop.say("Alternator, 450. " + IF, "What car is it?", chat="car")
    shop.name = "car"
    told, _ = ask(shop, later, job(OUTBACK, WORK), add(new("part", "Alternator"), flywheel()))
    assert marks(shop) == {"Alternator": False, FLYWHEEL: is_marked}
    assert ("ask" in told) is not is_marked


def test_a_yes_to_another_question_ends_the_old_words(shop: Garage) -> None:
    shop.history.clear()
    shop.say("Alternator, 450. " + IF, "What car is it?", chat="car")
    shop.say("2010 Outback", "Does all of it go in the total?", chat="car")
    shop.name = "car"
    tell(shop, "yes", [job(OUTBACK, WORK), add(new("part", "Alternator"), flywheel())])
    assert marks(shop)[FLYWHEEL] is False


def test_a_line_that_the_owner_adds_again_is_in_the_total(shop: Garage) -> None:
    begin(shop)
    tell(shop, "no flywheel", [remove("L3")])
    tell(shop, "add the flywheel", [add(new("service", "Resurface flywheel"))])
    assert marks(shop)["Resurface flywheel"] is False


def test_a_line_that_comes_back_a_reply_later_is_asked_about(shop: Garage) -> None:
    begin(shop)
    tell(shop, "thanks", [remove("L3")])
    assert stored(shop)["removed"] == [FLYWHEEL]
    told, _ = ask(shop, "ok", add(new("service", FLYWHEEL)))
    assert FLYWHEEL in told["ask"][0]
    assert marks(shop)[FLYWHEEL] is False
    assert "removed" not in stored(shop)


def test_the_owner_may_say_the_number_of_a_line(shop: Garage) -> None:
    begin(shop)
    told, _ = ask(shop, "line 1 only if needed", mark("L2", "line 1 only if needed"))
    assert "error" in told
    assert WITH in tell(shop, "include line 3", [include("L3", "include line 3")])


def test_a_number_counts_only_for_the_lines_that_the_owner_saw(shop: Garage) -> None:
    begin(shop, ASK, flywheel(), new("part", "Drive belt"))
    quote = newest(shop)
    opened = quote.send("GET", quote.path)
    del opened["document"]["lines"][0]
    quote.send("PUT", quote.path, editable(opened))
    said = "line 3 only if needed"
    before = marks(shop)
    tell(shop, said, [mark(line["line_id"], said) for line in stored(shop)["lines"]])
    assert marks(shop) == before


def test_two_lines_with_one_name_are_told_apart_by_their_number(shop: Garage) -> None:
    mount = new("part", "Motor mount")
    begin(shop, FIRST + " Two motor mounts", mount, mount, priced=False)
    ids = [line["line_id"] for line in stored(shop)["lines"]]
    for said in ("motor mount only if needed", "the motor mounts only if needed"):
        tell(shop, said, [mark(line, said) for line in ids])
        assert not any("if_needed" in line for line in stored(shop)["lines"])
    said = "line 4 only if needed"
    tell(shop, said, [mark(line, said) for line in ids])
    assert ["if_needed" in line for line in stored(shop)["lines"]] == [False, False, False, True]


# --- The page and the API -------------------------------------------------------------------


@pytest.mark.parametrize("into_total", [True, False])
def test_a_line_sent_again_under_a_new_id_needs_a_new_yes(shop: Garage, into_total: bool) -> None:
    begin(shop)
    if not into_total:
        tell(shop, "include the flywheel", [include("L3", "include the flywheel")])
    tell(shop, "looks good", [accept("looks good")])
    quote = newest(shop)
    opened = quote.send("GET", quote.path)
    line = opened["document"]["lines"][2]
    line["line_id"] = "other"
    line["if_needed"] = None if into_total else {}
    answer = quote.send("PUT", quote.path, editable(opened))
    assert answer["document"]["needs_acceptance"] is True


def test_a_new_line_on_the_page_asks_for_no_new_yes(shop: Garage) -> None:
    begin(shop)
    tell(shop, "looks good", [accept("looks good")])
    quote = newest(shop)
    opened = quote.send("GET", quote.path)
    lines = opened["document"]["lines"]
    del lines[2]
    lines.append(lines[0] | {"line_id": "other", "description": "Belt"})
    answer = quote.send("PUT", quote.path, editable(opened))
    assert "needs_acceptance" not in answer["document"]


@pytest.mark.parametrize("price", [None, "85"])
def test_a_doubt_about_a_line_that_is_not_on_the_pdf_blocks_nothing(
    shop: Garage, price: str | None
) -> None:
    begin(shop)
    quote = newest(shop)
    opened = quote.send("GET", quote.path)
    opened["document"]["lines"][2] |= {"concern": "May not fit.", "unit_price": price}
    quote.send("PUT", quote.path, editable(opened))
    tell(shop, "show it", [("show_quote", {})])
    tell(shop, "looks good", [accept("looks good")])
    if price is None:
        assert "lywheel" not in export(newest(shop))
    else:
        assert "fitment" in try_export(newest(shop)).text


def test_a_template_with_an_open_quantity_leaves_it_blank(shop: Garage) -> None:
    said = "Alternator on a 2010 Outback, 450 for it, 2 hours. Resurface the flywheel if needed"
    begin(shop, said, labor("Resurface flywheel", if_needed_words=said), priced=False)
    quote = sent(shop)
    bill: dict[str, Any] = {"estimate_id": quote.number, "revision": 1}
    bill["invoice"] = sample_pdf("Invoice", "I-NOW", "45.00")
    parsed = quote.send("POST", "/pairs", bill)
    quote.pair = quote.send("POST", "/pairs", bill | checked(parsed, "Demo job"))["id"]
    decide(shop.client, quote.pair, "approve_pair")
    rows = quote.send("GET", f"/templates/{quote.number}/1")
    assert [line["quantity"] for line in rows] == ["1", "2", None]


# --- Going back to 0.13.0 -------------------------------------------------------------------


def test_an_earlier_version_finds_no_price(shop: Garage) -> None:
    """0.13.0 ignores the mark. It has to ask, and must not add 85.00 to the total."""
    begin(shop)
    document = deepcopy(stored(shop))
    line = document["lines"][2]
    assert line["if_needed"]["unit_price"] == "85"
    del line["if_needed"]
    earlier = saved(Document, document)
    priced = earlier.calculate()
    assert priced is not None
    assert priced.totals is None
    assert priced.lines[2].issues == ("enter_price",)
    assert "85" not in json.dumps(line)


@pytest.mark.parametrize("path", ["/calculate", "/progress"])
def test_a_stored_draft_is_read_the_same_as_one_from_the_page(shop: Garage, path: str) -> None:
    begin(shop)
    quote = newest(shop)
    from_page = quote.send("GET", quote.path)["document"]
    assert quote.send("POST", path, from_page) == quote.send("POST", path, stored(shop))
