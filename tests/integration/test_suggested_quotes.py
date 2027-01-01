"""Nothing that the app or the AI filled in reaches a customer unseen (ADR-0042, change 2.5a).

A quote from the chat shows likely hours, prices and quantities from past jobs, marked. No
route may turn it into a PDF before the owner accepts it. A scripted model plays the chat, as
in `test_quote_chat.py`. Invented data only.
"""

import json
from collections.abc import Callable
from copy import deepcopy
from dataclasses import replace
from io import BytesIO
from typing import Any

import pytest
from fastapi import FastAPI
from pypdf import PdfReader
from sqlalchemy import inspect, select, text, update

from estimator.db import migrate
from estimator.db.models import Export
from estimator.tools.quote import SCHEMAS
from estimator.tools.render import START
from tests.integration import test_quote_chat as chat
from tests.integration.test_newer_drafts import Quote, editable
from tests.integration.test_quote_chat import CAR, Call, Shop, add, job, new, noting
from tests.integration.test_workspace import API

shop = chat.shop

ASK = "Need a clutch in a 2015 Mustang GT"
CUSTOMER = "Demo Customer"
PAST = f"{CAR} clutch"  # the job that the hours and the bearing's price come from
# Kit 680.00 from the parts list + bearing 10.00 + 11 hours x 100.00 = 1790.00.
# Sales tax at 10 % is 179.00.
TOTAL = "$1,969.00"


def accept(words: str, *lines: str) -> Call:
    """The owner's words, and the lines they are about. No lines means the whole quote."""
    return "accept", {"lines": list(lines), "words": words}


def other_vehicle() -> Call:
    """The only place here that spells out a vehicle for `set_job`."""
    return job(year="2016", customer=CUSTOMER)


def first_quote(shop: Shop, *, name: str = "chat-1", customer: str = CUSTOMER) -> str:
    """The first reply of a new chat: one listed price, one past price and past hours."""
    shop.history.clear()
    lines = add(
        new("part", "Clutch kit", part_id="7001"),
        new("part", "Pilot bearing"),
        new("labour", "Replace clutch", ""),
    )
    return shop.say(ASK, [job(customer=customer), lines], "Does this look right?", chat=name)


@pytest.fixture
def quote(shop: Shop) -> Quote:
    """A finished quote from the chat that nobody has accepted."""
    pair = chat.past_clutch_job(shop)
    first_quote(shop)
    (listed,) = shop.client.get(API + "/estimates").json()
    return Quote(shop, number=listed["id"], pair=pair)


def tell(quote: Quote, words: str, *calls: Call, name: str = "chat-1") -> tuple[Any, str]:
    """Say something that the model answers with these calls. The last result, and the reply."""
    seen: list[dict[str, Any]] = []
    reply = quote.shop.say(words, list(calls), noting(seen, "All right."), chat=name)
    return seen[0], reply


def opened(quote: Quote) -> dict[str, Any]:
    return dict(quote.send("GET", quote.path))


def try_export(quote: Quote) -> Any:
    body = {"generation": quote.saved()["generation"]}
    return quote.shop.client.post(f"{API}{quote.path}/export", json=body)


def refused(quote: Quote) -> str:
    """The export is refused and leaves nothing behind. What the owner is told."""
    before, revisions = quote.saved(), quote.send("GET", quote.path + "/revisions")
    response = try_export(quote)
    assert response.status_code == 409, "a value that nobody accepted reached a PDF"
    assert quote.saved() == before
    assert quote.send("GET", quote.path + "/revisions") == revisions
    return str(response.json()["detail"])


def export(quote: Quote) -> str:
    """The text of a new PDF."""
    response = try_export(quote)
    assert response.status_code == 200, response.text
    return "\n".join(page.extract_text() for page in PdfReader(BytesIO(response.content)).pages)


def accept_in_workspace(quote: Quote) -> dict[str, Any]:
    """The "Accept this quote" button."""
    body = {"generation": quote.saved()["generation"]}
    return dict(quote.send("POST", quote.path + "/accept", body))


def is_open(quote: Quote) -> bool:
    """Whether the quote still waits for the owner, as the database holds it."""
    document = quote.saved()["document"]
    waiting = any("suggested" in line for line in document["lines"])
    return waiting or bool(document.get("needs_acceptance"))


def row(reply: str, position: int) -> str:
    return next(line for line in reply.splitlines() if line.startswith(f"| {position} |"))


def without_marks(document: dict[str, Any]) -> dict[str, Any]:
    """A page's copy of the quote that has lost everything about acceptance."""
    copy = deepcopy(document)
    copy.pop("needs_acceptance", None)
    for line in copy["lines"]:
        line.pop("suggested", None)
    return copy


def typed_in(document: dict[str, Any]) -> dict[str, Any]:
    """The same, with each suggestion moved to where a real value goes."""
    copy = without_marks(document)
    for line, before in zip(copy["lines"], document["lines"], strict=True):
        values = before.get("suggested") or {}
        for key in ("quantity", "unit_price"):
            line[key] = values.get(key) or line[key]
        line["hours_confirmed"] = line["kind"] == "labour"
    return copy


# --- The first reply -------------------------------------------------------------------


def test_the_first_reply_has_a_total_and_marks_what_is_suggested(quote: Quote) -> None:
    """The row for 2.5 in docs/project/acceptance.md."""
    reply = quote.shop.history[-1]["content"]
    assert "| 1 | $680.00 | $680.00 | Parts list |" in row(reply, 1)
    assert "| 1 | $10.00 | $10.00 |" in row(reply, 2)
    assert "| 11 hr | $100.00/hr | $1,100.00 |" in row(reply, 3)
    for position, marked in ((1, False), (2, True), (3, True)):
        assert ("Suggested" in row(reply, position)) is marked
        assert (PAST in row(reply, position)) is marked, "and it names the job"
    assert f"**Total {TOTAL}**" in reply
    assert "includes suggested" in reply.casefold()
    assert "accept" in reply.casefold(), "it says what to do before the PDF"

    listed, bearing, labor = quote.saved()["document"]["lines"]
    assert "suggested" not in listed, "a price in the parts list is the shop's own"
    assert (bearing["unit_price"], bearing["suggested"]["unit_price"]) == (None, "10.00")
    assert (labor["quantity"], labor["suggested"]["quantity"]) == (None, "11")
    assert [line["suggested"]["source"] for line in (bearing, labor)] == [PAST] * 2
    assert [line["suggested"]["jobs"] for line in (bearing, labor)] == [1, 1]


def test_the_ai_knows_what_is_suggested_and_sees_no_price(quote: Quote) -> None:
    found, _ = tell(quote, "Show it", ("show_quote", {}))
    assert [line["status"] for line in found["lines"]] == ["priced", "suggested", "suggested"]
    assert [line["quantity"] for line in found["lines"]] == ["1", "1", "11"]
    assert found["needs_acceptance"] is True
    sent = json.dumps([request.messages for request in quote.shop.script.requests])
    for secret in ("10.00", "680", "1,969", "$"):
        assert secret not in sent, secret
    # It may repeat hours that are on the quote, suggested or not.
    assert "11 hours" in quote.shop.say("How long?", "That is 11 hours.")
    tool = SCHEMAS["accept"]["input_schema"]
    assert set(tool["properties"]) == {"lines", "words"}, "it can't pass a number"
    offered = quote.shop.script.requests[-1].tools
    assert "accept" in [schema["name"] for schema in offered]


def test_a_quantity_that_the_ai_picked_is_a_suggestion(shop: Shop) -> None:
    """2 x 680.00 = 1360.00. Sales tax is 136.00."""
    lines = add(
        new("part", "Spark plug", "4"),
        new("part", "Clutch kit", "2", part_id="7001"),
        new("part", "Flywheel", "1"),
    )
    said = "Clutch kit, flywheel and 4 spark plugs for a 2015 Mustang GT"
    shop.say(said, [job(customer=CUSTOMER), lines], "Added.")
    quote = Quote(shop, number=shop.client.get(API + "/estimates").json()[0]["id"])

    def quantities() -> list[tuple[str | None, str | None]]:
        rows = quote.saved()["document"]["lines"]
        return [(row["quantity"], row.get("suggested", {}).get("quantity")) for row in rows]

    assert quantities() == [("4", None), (None, "2"), ("1", None)], "the owner wrote the 4"
    remove: list[Call] = [
        ("change_line", {"line": line, "action": "remove", "quantity": ""}) for line in ("L1", "L3")
    ]
    _, reply = tell(quote, "Parts only, and only the kits", *remove)
    assert "| 2 | $680.00 | $1,360.00 |" in row(reply, 1)
    assert "Parts list" in row(reply, 1)
    assert "quantity suggested" in row(reply, 1).casefold()
    assert "**Total $1,496.00**" in reply
    assert "accept" in refused(quote).casefold()

    def change(quantity: str) -> Call:
        return "change_line", {"line": "L2", "action": "set_quantity", "quantity": quantity}

    tell(quote, "One more please", change("3"))
    assert quantities() == [(None, "3")], "the AI worked it out, so it is still a suggestion"
    tell(quote, "Make it 5", change("5"))
    assert quantities() == [("5", None)]
    tell(quote, "Or a couple more", change("7"))
    _, reply = tell(quote, "Yes", accept("Yes"))
    assert quantities() == [("7", None)]
    assert "You did not give it" not in reply, "it was accepted a moment ago"


# --- The gate --------------------------------------------------------------------------


def saved_in_workspace(quote: Quote) -> Quote:
    quote.send("PUT", quote.path, editable(opened(quote)))
    return quote


def saved_as_a_copy(quote: Quote) -> Quote:
    """The way "Save a copy" does it on the page."""
    copy = quote.send("POST", "/estimates", opened(quote)["document"])
    return replace(quote, number=copy["id"])


def started_from_history(quote: Quote) -> Quote:
    body = editable(opened(quote)) | {"generation": 0, "pairs": [{"id": quote.pair, "edition": 0}]}
    return replace(quote, number=quote.send("POST", "/from-history", body)["id"])


def branched_from_a_revision(quote: Quote) -> Quote:
    """Revision 1 was accepted. Then the chat changed the quote, and nobody has seen that."""
    accept_in_workspace(quote)
    export(quote)
    tell(quote, "They pay by card", ("set_card_payment", {"by_card": True}))
    assert "accept" in refused(quote).casefold()
    body = {"generation": quote.saved()["generation"]}
    copy = quote.send("POST", quote.path + "/revisions/1/branch", body)
    return replace(quote, number=copy["id"])


@pytest.mark.parametrize(
    "route",
    [saved_in_workspace, saved_as_a_copy, started_from_history, branched_from_a_revision],
)
def test_no_route_gets_an_unaccepted_quote_into_a_pdf(
    quote: Quote, route: Callable[[Quote], Quote]
) -> None:
    assert "accept" in refused(quote).casefold(), "straight from the chat"
    copy = route(quote)
    assert opened(copy)["document"].get("needs_acceptance") is True, (
        "the page needs it for its button"
    )
    assert "accept" in refused(copy).casefold()
    answer = accept_in_workspace(copy)
    assert "needs_acceptance" not in answer["document"]
    assert "suggested" not in json.dumps(answer["document"])
    for _ in range(2):
        assert TOTAL in export(copy)
    if copy.number != quote.number:
        assert "accept" in refused(quote).casefold(), "a yes to the copy is not one to this quote"


def test_a_quote_that_the_chat_only_started_needs_a_yes_too(quote: Quote) -> None:
    """The AI wrote the vehicle down, whoever added the lines."""
    quote.shop.history.clear()
    tell(quote, ASK, job(customer=CUSTOMER), name="chat-2")
    started = replace(quote, number=quote.send("GET", "/estimates")[0]["id"])
    assert started.number != quote.number
    filled = editable(opened(started))
    filled["document"] = filled["document"] | {
        "lines": typed_in(opened(quote)["document"])["lines"]
    }
    started.send("PUT", started.path, filled)
    assert "accept" in refused(started).casefold()
    accept_in_workspace(started)
    assert TOTAL in export(started)


def test_every_route_that_can_change_a_quote_is_known_here(shop: Shop) -> None:
    """A new route that writes a quote needs its own case above, so none gets past the gate."""
    app = shop.client.app
    assert isinstance(app, FastAPI)
    writes = {
        f"{method.upper()} {path.removeprefix(API)}"
        for path, methods in app.openapi()["paths"].items()
        for method in methods
        if method != "get" and path.startswith((f"{API}/estimates", f"{API}/from-history"))
    }
    one = "/estimates/{number}"
    assert writes == {
        "POST /estimates",
        f"PUT {one}",
        "POST /from-history",
        f"POST {one}/revisions/{{revision}}/branch",
        f"POST {one}/accept",
        f"POST {one}/export",
        f"POST {one}/conversation",  # answers, and leaves the quote alone
    }


def test_from_the_first_reply_to_the_pdf(quote: Quote) -> None:
    """Accept, export twice, change the customer in the chat, and export again."""
    assert "accept" in refused(quote).casefold()
    answer, reply = tell(quote, "Looks good", accept("Looks good"))
    assert "error" not in answer
    assert answer["needs_acceptance"] is False
    assert {line["status"] for line in answer["lines"]} == {"priced"}
    assert f"**Total {TOTAL}**" in reply
    assert "suggested" not in reply.casefold()

    for _ in range(2):
        pdf = export(quote)
        assert TOTAL in pdf
        for private in ("uggest", "ccepted yet", PAST, "Parts list"):
            assert private not in pdf, private
    with quote.database() as db:
        snapshots = db.scalars(select(Export.snapshot)).all()
    assert len(snapshots) == 2
    for snapshot in snapshots:
        assert "suggested" not in json.dumps(snapshot)
        assert "needs_acceptance" not in json.dumps(snapshot)
        assert snapshot["pricing"]["engine_version"] == "manual-4"
        kit, bearing, labor = snapshot["document"]["lines"]
        assert (kit["unit_price"], bearing["unit_price"]) == ("680.00", "10.00")
        assert (labor["quantity"], labor["hours_confirmed"]) == ("11", True)
        assert PAST in labor["source"], "the shop can still see where it came from"

    _, reply = tell(quote, "It is for Demo Two", job(customer="Demo Two"))
    assert "not accepted" not in reply.casefold()
    pdf = export(quote)
    assert "Demo Two" in pdf
    assert TOTAL in pdf


def test_a_page_cannot_take_the_marks_off(quote: Quote) -> None:
    """The server keeps its own record, whatever a page sends back."""
    document = opened(quote)["document"]
    copies = {
        "says it is accepted": document | {"needs_acceptance": False},
        "says nothing": {k: v for k, v in document.items() if k != "needs_acceptance"},
        "lost the suggestions": without_marks(document),
        "typed them in": typed_in(document),
    }
    for name, copy in copies.items():
        body = {"generation": quote.saved()["generation"], "document": copy}
        answer = quote.send("PUT", quote.path, body)
        assert answer["document"].get("needs_acceptance") is True, name
        assert refused(quote), name
    # The last copy is complete, so only the owner's yes is missing.
    assert "accept" in refused(quote).casefold()
    # A new estimate from a page's copy still holds what nobody accepted.
    partly = without_marks(document) | {"needs_acceptance": True}
    for name, copy in {**copies, "kept only the flag": partly}.items():
        if name != "typed them in":  # that is an estimate the owner typed
            made = quote.send("POST", "/estimates", copy)
            assert refused(replace(quote, number=made["id"])), name


def test_a_page_cannot_take_an_acceptance_back(quote: Quote) -> None:
    """Edits in the workspace are the owner's own, so they need no second yes."""
    accept_in_workspace(quote)
    changed = opened(quote)
    changed["document"] |= {"needs_acceptance": True, "notes": "Call first"}
    changed["document"]["lines"][0]["unit_price"] = "700.00"
    saved = quote.send("PUT", quote.path, editable(changed))
    assert "needs_acceptance" not in saved["document"]
    # 700.00 + 10.00 + 1100.00 = 1810.00, plus 181.00.
    assert "$1,991.00" in export(quote)


def test_a_suggestion_from_anywhere_stops_the_export(quote: Quote) -> None:
    """Even on a quote that counts as accepted, or in the copy of an exported revision."""
    accept_in_workspace(quote)
    export(quote)
    document = quote.saved()["document"]
    left = deepcopy(document)
    left["lines"][1] |= {"unit_price": None, "suggested": {"unit_price": "99.00"}}
    quote.replace_document(left)
    assert "accept" in refused(quote).casefold()
    quote.replace_document(document)
    with quote.database() as db:
        snapshot = db.scalars(select(Export.snapshot)).one()
        db.execute(update(Export).values(snapshot=snapshot | {"document": left}))
    body = {"generation": quote.saved()["generation"]}
    copy = quote.send("POST", quote.path + "/revisions/1/branch", body)
    assert "accept" in refused(replace(quote, number=copy["id"])).casefold()
    export(quote)


def test_the_workspace_accepts_only_what_it_shows_and_never_half(quote: Quote) -> None:
    stale = {"generation": quote.saved()["generation"]}
    current = opened(quote)
    current["document"]["lines"][0]["unit_price"] = None
    quote.send("PUT", quote.path, editable(current))
    before = quote.saved()
    client, path = quote.shop.client, f"{API}{quote.path}/accept"
    assert client.post(path, json=stale).status_code == 409, "another tab changed it"
    unfinished = client.post(path, json={"generation": before["generation"]})
    assert unfinished.status_code == 409
    assert "line 1" in unfinished.json()["detail"].casefold()
    assert client.post(f"{API}/estimates/999/accept", json=stale).status_code == 404
    assert quote.saved() == before


# --- What ends an acceptance -----------------------------------------------------------


def test_a_change_in_the_chat_needs_a_new_yes(quote: Quote) -> None:
    def change(action: str, quantity: str = "") -> Call:
        return "change_line", {"line": "L2", "action": action, "quantity": quantity}

    listed = add(new("part", "Clutch kit", part_id="7001"))
    changes: list[tuple[str, Call]] = [
        ("They pay by card", ("set_card_payment", {"by_card": True})),
        ("Use 9 hours", ("set_hours", {"line": "L3", "words": "9 hours"})),
        (
            "Sell the clutch kit at $700",
            ("set_price", {"line": "L1", "words": "at $700", "meaning": "selling_price"}),
        ),
        ("It needs 2 bearings", change("set_quantity", "2")),
        ("They bring the bearings", change("customer_supplies")),
        ("Drop the bearings", change("remove")),
        ("Add another kit", listed),
        ("It is a 2016", other_vehicle()),
    ]
    accept_in_workspace(quote)
    for words, call in changes:
        assert not is_open(quote)
        answer, reply = tell(quote, words, call)
        assert "error" not in answer, (words, answer)
        assert "accept" in reply.casefold(), words
        assert "accept" in refused(quote).casefold(), words
        # On another vehicle the parts have to fit too. The button alone doesn't say so (2.7).
        if call[0] == "set_job":
            tell(quote, "looks good", accept("looks good"))
        else:
            accept_in_workspace(quote)
    harmless: list[tuple[str, Call]] = [
        ("It is for Demo Two", ("set_job", other_vehicle()[1] | {"customer": "Demo Two"})),
        ("Show it", ("show_quote", {})),
        ("What kits are there?", ("find_parts", {"query": "clutch kit"})),
    ]
    for words, call in harmless:
        tell(quote, words, call)
        assert not is_open(quote), words
    assert "Demo Two" in export(quote)


# --- Accepting in the chat -------------------------------------------------------------

YES = [
    ("Yes", "Yes"),
    ("Looks good", "Looks good"),
    ("Go with that", "Go with that"),
    ("yeah use that", "yeah use that"),
    ("No changes, looks good", "looks good"),
    ("No changes, looks good", "No changes, looks good"),
    ("Looks good. Can you make the PDF?", "Looks good"),
]


def test_a_plain_yes_accepts_what_was_shown(quote: Quote) -> None:
    refusals = {}
    for number, (message, words) in enumerate(YES, 2):
        name = f"chat-{number}"
        first_quote(quote.shop, name=name)
        newest = replace(quote, number=quote.send("GET", "/estimates")[0]["id"])
        assert is_open(newest)
        answer, _ = tell(newest, message, accept(words), name=name)
        if "error" in answer or is_open(newest):
            refusals[message, words] = answer
    assert refusals == {}
    assert is_open(quote), "and only in the chat where it was said"


NOT_YES = [
    ("No", "No"),
    ("Nope", "Nope"),
    ("Not yet", "Not yet"),
    ("Is that right?", "Is that right?"),
    ("Is that right?", "that right"),
    ("Looks good?", "Looks good"),
    ("Don't go with that", "go with that"),
    ("What does the kit cost?", "Looks good"),  # the owner never wrote it
    ("Yesterday was better", "yes"),
    ("Yes", ""),
]


def test_anything_else_accepts_nothing(quote: Quote) -> None:
    before = quote.saved()
    accepted = []
    for message, words in NOT_YES:
        answer, _ = tell(quote, message, accept(words))
        if "error" not in answer:
            accepted.append((message, words))
    assert accepted == []
    assert quote.saved() == before
    assert "accept" in refused(quote).casefold()
    # It was ready to be accepted all along.
    answer, _ = tell(quote, "Yes", accept("Yes"))
    assert "error" not in answer
    assert not is_open(quote)


def test_an_older_yes_accepts_nothing(quote: Quote) -> None:
    """Only the latest message counts. Nobody knows what the earlier one was about."""
    quote.shop.say("Looks good", "Thanks. Anything else?")
    before = quote.saved()
    for words in ("Looks good", ASK):
        answer, _ = tell(quote, "One more thing about the flywheel", accept(words))
        assert "error" in answer, words
    assert quote.saved() == before


def test_accepting_twice_works(quote: Quote) -> None:
    tell(quote, "Yes", accept("Yes"))
    export(quote)
    answer, _ = tell(quote, "Yes, looks good", accept("looks good"))
    assert "error" not in answer
    assert not is_open(quote)
    export(quote)


def test_a_yes_is_only_about_the_quote_that_was_shown(quote: Quote) -> None:
    def still_waits(words: str, *calls: Call) -> None:
        answer, _ = tell(quote, words, *calls)
        assert "error" in answer, words
        assert is_open(quote), words
        assert "accept" in refused(quote).casefold()

    # The workspace changed it, and the chat has not shown that.
    changed = opened(quote)
    changed["document"]["lines"][0]["unit_price"] = "900.00"
    quote.send("PUT", quote.path, editable(changed))
    still_waits("Looks good", accept("Looks good"))
    # Asking to see it is not a yes. The next one is.
    assert "$900.00" in quote.show()
    # The AI changed something in the same reply, after the owner wrote.
    still_waits("Yes", ("set_card_payment", {"by_card": True}), accept("Yes"))
    answer, reply = tell(quote, "Yes", accept("Yes"))
    assert "error" not in answer
    # 900.00 + 10.00 + 1100.00 = 2010.00, with tax 2211.00. The card fee is 3 %: 66.33.
    # Tax on 2076.33 is 207.63.
    assert "**Total $2,283.96**" in reply
    assert "$2,283.96" in export(quote)


def test_a_setting_that_arrives_later_is_not_accepted_unseen(quote: Quote) -> None:
    """The quote waits for the labor rate. The rate changes the total, so it is shown first."""
    settings = quote.send("GET", "/start")["settings"]
    quote.send("PUT", "/settings", settings | {"hourly_rate": None})
    quote.replace_document(quote.saved()["document"] | {"hourly_rate": None})
    assert "Total $" not in quote.show()
    quote.send("PUT", "/settings", settings | {"hourly_rate": "150"})
    answer, _ = tell(quote, "Looks good", accept("Looks good"))
    assert "error" in answer
    assert is_open(quote)
    refused(quote)
    # 680.00 + 10.00 + 11 x 150.00 = 2340.00. Sales tax is 234.00.
    assert "**Total $2,574.00**" in quote.show()
    tell(quote, "Looks good", accept("Looks good"))
    assert "$2,574.00" in export(quote)


def test_a_quote_cannot_be_accepted_in_the_reply_that_starts_it(quote: Quote) -> None:
    listed = add(new("part", "Clutch kit", part_id="7001"))
    words = "Clutch kit for a 2015 Mustang GT, looks good"
    answer, _ = tell(quote, words, job(), listed, accept("looks good"), name="chat-2")
    assert "error" in answer
    newest = replace(quote, number=quote.send("GET", "/estimates")[0]["id"])
    assert is_open(newest)


@pytest.mark.parametrize("order", ["customer first", "yes first"])
def test_a_customer_and_a_yes_fit_in_one_message(shop: Shop, order: str) -> None:
    """If the AI saves the customer first. Otherwise the name is a word that nobody knows yet."""
    chat.past_clutch_job(shop)
    first_quote(shop, customer="")
    quote = Quote(shop, number=shop.client.get(API + "/estimates").json()[0]["id"])
    calls = [job(customer=CUSTOMER), accept("Looks good")]
    said = "Looks good, it is for Demo Customer"
    answer, _ = tell(quote, said, *(calls if order == "customer first" else calls[::-1]))
    if order == "yes first":
        assert is_open(quote)
        tell(quote, "Yes", accept("Yes"))
    else:
        assert "error" not in answer
    assert CUSTOMER in export(quote)


def test_a_missing_customer_is_said(shop: Shop) -> None:
    chat.past_clutch_job(shop)
    first_quote(shop, customer="")
    quote = Quote(shop, number=shop.client.get(API + "/estimates").json()[0]["id"])
    answer, reply = tell(quote, "Yes", accept("Yes"))
    assert "error" not in answer, "the numbers are fine"
    assert "customer" in reply.partition(START)[2].casefold()
    assert "customer" in refused(quote).casefold()
    tell(quote, "It is for Demo Customer", job(customer=CUSTOMER))
    assert TOTAL in export(quote), "and the yes still stands"


def test_named_lines_accept_only_themselves(quote: Quote) -> None:
    def suggested() -> list[str]:
        lines = quote.saved()["document"]["lines"]
        return [line["line_id"] for line in lines if "suggested" in line]

    before = quote.saved()
    for lines in (["L9"], ["L3", "L9"]):
        answer, _ = tell(quote, "Yes", accept("Yes", *lines))
        assert "error" in answer
    assert quote.saved() == before, "all of them or none"

    answer, reply = tell(quote, "Yes, the hours are fine", accept("the hours are fine", "L3"))
    assert "error" not in answer
    assert suggested() == ["L2"]
    assert "Suggested" in row(reply, 2)
    assert "Suggested" not in row(reply, 3)
    assert PAST in row(reply, 3)
    assert f"**Total {TOTAL}**" in reply
    assert "accept" in refused(quote).casefold()

    # Nothing is suggested any more. The kit's price was never spoken of, so the quote waits.
    answer, _ = tell(quote, "The bearing too", accept("The bearing too", "L2"))
    assert "error" not in answer
    assert suggested() == []
    assert is_open(quote)
    tell(quote, "Looks good", accept("Looks good"))
    assert TOTAL in export(quote)


def test_a_yes_to_the_hours_with_a_no_to_another_price(quote: Quote) -> None:
    """The hours are the last suggestion. The price from the parts list is what is wrong."""
    tell(quote, "The bearing is good", accept("The bearing is good", "L2"))
    said = "The hours are fine but the kit price is wrong"
    answer, _ = tell(quote, said, accept("The hours are fine", "L3"))
    assert "error" not in answer
    assert is_open(quote)
    assert "accept" in refused(quote).casefold()


@pytest.mark.parametrize("order", ["accept first", "hours first"])
def test_a_yes_with_other_hours_accepts_nothing(quote: Quote, order: str) -> None:
    """`set_hours` refuses this wording, so the quote stays at 11 hours."""
    said = "Looks good, make it 9 hours"
    calls: list[Call] = [
        accept("Looks good"),
        ("set_hours", {"line": "L3", "words": "make it 9 hours"}),
    ]
    tell(quote, said, *(calls if order == "accept first" else calls[::-1]))
    assert is_open(quote)


def test_an_unfinished_quote_is_not_accepted(quote: Quote) -> None:
    tell(quote, "And a flywheel", add(new("part", "Flywheel")))
    before = quote.saved()
    answer, _ = tell(quote, "Looks good", accept("Looks good"))
    assert "line 4" in answer["error"].casefold(), "it says which line needs an answer"
    assert quote.saved() == before
    answer, _ = tell(quote, "The hours are fine", accept("The hours are fine", "L3"))
    assert "error" not in answer, "a line only has to be finished itself"
    assert is_open(quote)


# --- Correcting a suggestion -----------------------------------------------------------


def test_the_owners_own_numbers_replace_suggestions(quote: Quote) -> None:
    """680.00 + 15.00 + 9 x 100.00 = 1595.00. Sales tax is 159.50."""
    price = {"line": "L2", "words": "bearing at $15", "meaning": "selling_price"}
    hours: Call = ("set_hours", {"line": "L3", "words": "9 hours"})
    tell(quote, "Use 9 hours", hours)
    _, reply = tell(quote, "Sell the pilot bearing at $15", ("set_price", price))
    assert "**Total $1,754.50**" in reply
    assert "$10.00" not in reply
    assert "Suggested" not in reply
    assert "suggested" not in json.dumps(quote.saved()["document"])
    assert "accept" in refused(quote).casefold(), "nobody has said yes to the whole quote"
    tell(quote, "Looks good", accept("Looks good"))
    assert "$1,754.50" in export(quote)


def test_a_price_the_app_could_not_read_beats_an_old_one(quote: Quote) -> None:
    """The owner named another price, so the past one is wrong. The line waits for theirs."""
    price = {"line": "L2", "words": "$45", "meaning": "selling_price"}
    _, reply = tell(quote, "Sell the pilot bearing at $450", ("set_price", price))
    assert "needs your price" in row(reply, 2)
    assert "$10.00" not in reply
    assert "Total $" not in reply
    answer, _ = tell(quote, "Looks good", accept("Looks good"))
    assert "error" in answer
    refused(quote)


def test_a_part_the_customer_brings_loses_its_suggested_price(quote: Quote) -> None:
    """680.00 + 1100.00 = 1780.00. Sales tax is 178.00."""
    supplies = {"line": "L2", "action": "customer_supplies", "quantity": ""}
    _, reply = tell(quote, "They bring the bearing", ("change_line", supplies))
    assert "| 1 | $0.00 | $0.00 |" in row(reply, 2)
    assert "**Total $1,958.00**" in reply
    assert "suggested" not in quote.saved()["document"]["lines"][1]


def test_an_edit_in_the_workspace_leaves_no_old_value(quote: Quote) -> None:
    """Even if the page forgets to clear a suggestion, it never counts and never blocks a save."""
    bearing, labor = 1, 2
    free = {"unit_price": None, "unit_cost": None, "markup_percent": None}
    edits: list[tuple[int, dict[str, Any], str | None]] = [
        (bearing, {"unit_price": "15"}, "15.00"),
        (bearing, free | {"unit_cost": "20", "markup_percent": "25"}, "25.00"),
        (bearing, free | {"kind": "customer_supplied"}, "0.00"),
        (bearing, free | {"kind": "labour", "quantity": None, "unit": "hr"}, None),
        (labor, {"quantity": "9", "hours_confirmed": True}, "900.00"),
        (labor, {"quantity": "9", "hours_confirmed": False}, None),
    ]
    original = opened(quote)
    for index, change, amount in edits:
        document = deepcopy(original["document"])
        document["lines"][index] |= change
        shown = quote.send("POST", "/progress", document)["lines"][index]
        assert (shown and shown["amount"]) == amount, change
        body = {"generation": quote.saved()["generation"], "document": document}
        quote.send("PUT", quote.path, body)
        lines = opened(quote)["document"]["lines"]
        assert "suggested" not in lines[index], change
        assert "suggested" in lines[bearing + labor - index], "the other line keeps its own"
        priced = quote.send("POST", "/progress", opened(quote)["document"])["lines"][index]
        assert priced == shown


# --- Going back and forward ------------------------------------------------------------

# What 0.10.1 reads. It ignores every other field in a saved draft.
OLD_DOCUMENT = {
    *("brief", "customer", "address", "vehicle", "notes"),
    *("tax_percent", "hourly_rate", "card_fee", "lines"),
}
OLD_LINE = {
    *("line_id", "kind", "description", "code", "unit", "quantity", "unit_price", "unit_cost"),
    *("markup_percent", "taxable", "hours_confirmed", "catalogue_id", "reference"),
    *("expected_code", "concern", "source", "decision"),
}
OLD_KINDS = {"part", "labour", "service", "material", "fee", "customer_supplied"}


def as_0_10_1_reads_it(document: dict[str, Any]) -> dict[str, Any]:
    kept = {key: value for key, value in document.items() if key in OLD_DOCUMENT}
    lines = [
        {key: value for key, value in line.items() if key in OLD_LINE} for line in kept["lines"]
    ]
    assert {line["kind"] for line in lines} <= OLD_KINDS
    return kept | {"lines": lines}


def test_an_earlier_version_shows_a_suggested_value_as_missing(quote: Quote) -> None:
    quote.send("PUT", quote.path, editable(opened(quote)))
    old = as_0_10_1_reads_it(quote.saved()["document"])
    quote.replace_document(old)
    reply = quote.show()
    assert "| 1 | $680.00 | $680.00 | Parts list |" in row(reply, 1)
    assert "needs your price" in row(reply, 2)
    assert "needs the hours" in row(reply, 3)
    assert "Total $" not in reply
    for wrong in ("$10.00", "11 hr", "$1,100.00", PAST):
        assert wrong not in reply, wrong
    progress = quote.send("POST", "/progress", old)
    assert progress["totals"] is None
    assert progress["partial"] == "680.00"
    refused(quote)


def test_an_old_chat_quote_can_still_be_exported(quote: Quote) -> None:
    """It was made before anything had to be accepted, so it has no record of either."""
    accept_in_workspace(quote)
    old = as_0_10_1_reads_it(quote.saved()["document"])
    quote.replace_document(old)
    with quote.database() as db:
        db.execute(text("UPDATE estimates SET shown_generation = NULL"))
    assert TOTAL in export(quote)
    quote.send("PUT", quote.path, editable(opened(quote)))
    assert "not accepted" not in quote.show().casefold()
    answer, _ = tell(quote, "Looks good", accept("Looks good"))
    assert "error" not in answer, "there is nothing to refuse"
    assert TOTAL in export(quote)
    # Once the chat changes it, it follows the new rule. So does a rate that it waited for.
    tell(quote, "They pay by card", ("set_card_payment", {"by_card": True}))
    assert "accept" in refused(quote).casefold()
    quote.replace_document(old | {"hourly_rate": None})
    assert f"**Total {TOTAL}**" in quote.show()
    assert "accept" in refused(quote).casefold()


def test_the_database_knows_which_quote_was_shown(quote: Quote) -> None:
    def shown() -> tuple[int | None, int]:
        query = text("SELECT shown_generation, generation FROM estimates WHERE id = :id")
        with quote.database() as db:
            found, generation = db.execute(query, {"id": quote.number}).one()
        return found, generation

    first, generation = shown()
    assert first == generation, "the chat showed it when it was made"
    quote.shop.say("Thanks", "You are welcome.")
    assert shown() == (first, generation), "a reply without the quote shows nothing"
    quote.send("PUT", quote.path, editable(opened(quote)))
    assert shown() == (first, generation + 1), "the chat has not shown the edit"
    quote.show()
    assert shown() == (generation + 1, generation + 1)


def test_the_migration_only_adds_a_column_and_works_both_ways(quote: Quote) -> None:
    def column() -> dict[str, Any] | None:
        with quote.database() as db:
            found = [
                dict(column)
                for column in inspect(db).get_columns("estimates")
                if column["name"] == "shown_generation"
            ]
        return found[0] if found else None

    added = column()
    assert added is not None
    assert (str(added["type"]), added["nullable"]) == ("INTEGER", True)
    lines = quote.saved()["document"]["lines"]
    migrate.downgrade(quote.shop.database, "0010")
    assert column() is None
    migrate.upgrade(quote.shop.database)
    assert column() is not None
    assert quote.saved()["document"]["lines"] == lines, "the suggestions are still there"
