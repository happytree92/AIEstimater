"""Suggested replies offer only what the app can do, and its errors say "labor".

A click on a suggested reply sends it as the owner's own message, so code owns the list.
A scripted model plays the AI. Invented data only.
"""

import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests import conftest
from tests.conftest import FakeLlm, MemoryRecorder, final
from tests.integration import test_quote_chat
from tests.integration.test_quote_chat import Call, Shop, add, job, new, noting, past_clutch_job
from tests.integration.test_workspace import API
from tests.unit.test_shop_owner_voice import suggested_replies

shop = test_quote_chat.shop  # the same shop: its rates, card fee and parts list
RECORDED = conftest.REPO_ROOT / "tests" / "contract" / "fixtures"
PAST: Call = "find_past_jobs", {"work": "Replace clutch"} | test_quote_chat.FIELDS
# Each reply, the tool that acts on it, and what that tool's result must hold. They are
# clicked in this order in one chat. A reply without a row here fails.
BEHIND: dict[str, tuple[Call, str]] = {
    "Show me the quote": (("show_quote", {}), "lines"),
    "What is still missing from the quote?": (("show_quote", {}), "lines"),
    "What did similar jobs need that is not on this quote?": (PAST, "jobs"),
    "How many labor hours did similar jobs take?": (PAST, "jobs"),
    "Look for these parts in my parts list": (("find_parts", {"query": "clutch kit"}), "parts"),
    "Add the fluids and small parts this job needs": (add(new("material", "Fluid")), "lines"),
    "Add the card fee": (("set_card_payment", {"by_card": True}), "card_fee"),
}
FIXED = list(BEHIND)
UNABLE = [
    "Email the quote to the customer",
    "Book it in for Tuesday",
    "Search the web for a better price",
    "Yes, use 11 hours",
]


def ask(task: str, answer: str, stop: str = "end_turn") -> tuple[str, MemoryRecorder]:
    """Open WebUI's own recorded request, answered by the scripted model."""
    request = json.loads((RECORDED / f"task-{task}.json").read_text())
    # The real clients never pass on an empty text.
    services = conftest.make_services(FakeLlm([*filter(None, [answer]), final(stop)]))
    client = TestClient(conftest.make_app(services))
    response = client.post(request["path"], json=request["body"], headers=conftest.auth_headers())
    assert response.status_code == 200, response.text
    assert isinstance(services.recorder, MemoryRecorder)
    return response.json()["choices"][0]["message"]["content"], services.recorder


def test_every_suggested_reply_is_something_the_app_does(shop: Shop) -> None:
    past_clutch_job(shop)
    shop.say("Clutch on a 2015 Mustang GT", [job(), add(new("part", "Clutch kit"))], "Added.")
    offered = {tool["name"] for tool in shop.script.requests[-1].tools}
    for reply, (call, holds) in BEHIND.items():
        seen: list[dict[str, Any]] = []
        shop.say(reply, [call], noting(seen, "Done."))
        assert call[0] in offered, reply
        assert seen[0].get(holds), (reply, seen[0])
    assert set(suggested_replies()) == set(BEHIND), "each reply needs a tool behind it"


def test_good_replies_stay_in_the_models_order_and_the_rest_go() -> None:
    mixed = [UNABLE[0], FIXED[2], *UNABLE[1:], FIXED[0], FIXED[2]]
    answer = json.dumps({"follow_ups": mixed})
    content, recorder = ask("follow-ups", answer)
    assert json.loads(content) == {"follow_ups": [FIXED[2], FIXED[0]]}
    (call,) = recorder.calls
    assert call.response is not None
    assert call.response["text"] == answer, "the record keeps what the model really wrote"


def test_a_long_list_is_cut_short() -> None:
    replies = json.loads(ask("follow-ups", json.dumps({"follow_ups": FIXED * 2}))[0])["follow_ups"]
    assert 3 <= len(replies) <= 5
    assert replies == FIXED[: len(replies)]


@pytest.mark.parametrize(
    ("answer", "stop"),
    [
        (json.dumps({"follow_ups": UNABLE}), "end_turn"),
        (json.dumps({"follow_ups": UNABLE}), "refusal"),
        (json.dumps({"follow_ups": FIXED[0]}), "end_turn"),
        (json.dumps({"follow_ups": [None, 4, FIXED[:1], {"text": "Hi"}]}), "end_turn"),
        (json.dumps({"questions": FIXED[:1]}), "end_turn"),
        ("[]", "end_turn"),
        ('{"follow_ups": ["Email the qu', "max_tokens"),
        ("Sure! You could ask me to email it.", "end_turn"),
    ],
)
def test_defaults_replace_an_answer_with_nothing_usable(answer: str, stop: str) -> None:
    content = json.loads(ask("follow-ups", answer, stop)[0])
    assert list(content) == ["follow_ups"], "exactly the JSON that Open WebUI reads"
    replies = content["follow_ups"]
    assert [reply for reply in replies if reply not in FIXED] == []
    assert 3 <= len(set(replies)) == len(replies) <= 5


def test_the_model_may_say_that_nothing_fits() -> None:
    """Before there is a quote, no reply on the list does anything."""
    assert json.loads(ask("follow-ups", '{"follow_ups": []}')[0]) == {"follow_ups": []}


@pytest.mark.parametrize("stop", ["end_turn", "max_tokens", "refusal"])
def test_defaults_stand_in_for_no_answer_at_all(stop: str) -> None:
    assert json.loads(ask("follow-ups", "", stop)[0]) == {"follow_ups": FIXED[:3]}


@pytest.mark.parametrize(
    ("task", "answer"),
    [("title", '{ "title": "Front brakes" }'), ("tags", '{"tags": ["Automotive", "Brakes"]}')],
)
def test_titles_and_tags_are_left_alone(task: str, answer: str) -> None:
    assert json.loads(ask(task, answer)[0]) == json.loads(answer)


def test_tool_errors_say_labor_and_the_stored_quote_is_unchanged(shop: Shop) -> None:
    hours = new("labour", "Labour, rear brakes", "", hours_words="Use 2 hours")
    reply = shop.say(
        "Use 2 hours for the rear brakes. The customer has the pads, worth $40",
        [job(work="Rear brakes"), add(hours, new("customer_supplied", "Rear pads"))],
        [
            ("change_line", {"line": "L1", "action": "set_quantity", "quantity": "3"}),
            ("set_price", {"line": "L1", "words": "$40", "meaning": "selling_price"}),
            ("set_hours", {"line": "L2", "words": "2 hours"}),
        ],
        "All set.",
    )
    assert "Labour, rear brakes" in reply, "a line name stays as typed"
    # The AI tried the $40 on the labor. Whatever is refused for a line holds it.
    assert "Was 2 hr, until you wrote “worth $40”" in reply
    (saved,) = shop.client.get(API + "/estimates").json()
    lines = shop.client.get(f"{API}/estimates/{saved['id']}").json()["document"]["lines"]
    assert [line["kind"] for line in lines] == ["labour", "customer_supplied"]
    results = shop.script.requests[-1].messages[-1]["content"]
    assert [result.get("is_error") for result in results] == [True] * 3
    errors = [result["content"].lower() for result in results]
    assert [error for error in errors if "labour" in error or "labor" not in error] == []
