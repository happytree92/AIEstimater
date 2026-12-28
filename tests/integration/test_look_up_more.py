"""More of looking things up in the chat (ADR-0047), beside `test_look_up`. Invented data only."""

import asyncio
import json
from collections.abc import AsyncIterator

import pytest
from sqlalchemy import create_engine, select

from estimator.api import web_search
from estimator.db.models import AssistantEvent
from estimator.observability.llm_calls import CallStatus
from estimator.orchestrator.chat import ChatMessage, last_exchange, replies_before
from estimator.orchestrator.llm import LlmEvent, LlmRequest, ProviderError, ProviderErrorKind
from estimator.tools.look_up import LOOKING, SEARCHED, START
from tests.conftest import auth_headers
from tests.integration import test_look_up as base
from tests.integration.test_look_up import (
    AI_SAYS,
    FROM_THE_WEB,
    GASKET,
    PAGE,
    Search,
    Web,
    found,
    line_with,
    look,
    opened,
    says_no_search,
)
from tests.integration.test_quote_chat import add, new
from tests.integration.test_workspace import API

web = base.web
KIT = add(new("part", "Clutch kit", part_id="7001"))


def test_a_copy_of_the_quote_keeps_the_mark(web: Web) -> None:
    web.search.answer = found(("Clutch kit QVX-30110 fits this one", PAGE))
    web.start(customer="Pat Example")
    bearing = {"line": "L1", "action": "remove", "quantity": ""}
    assert FROM_THE_WEB in web.ask("What else?", [("change_line", bearing), KIT])
    web.shop.say("Looks good", [("accept", {"lines": [], "words": "Looks good"})], AI_SAYS)
    path, client = web.path(), web.shop.client
    quote = web.saved()
    assert quote["document"]["lines"][0]["web_number"] == "qvx30110"
    # The page saves its own copy of the whole quote.
    body = {"generation": quote["generation"], "document": quote["document"]}
    quote = client.put(path, json=body).raise_for_status().json()
    client.post(path + "/export", json={"generation": quote["generation"]}).raise_for_status()
    body = {"generation": web.saved()["generation"]}
    copy = client.post(path + "/revisions/1/branch", json=body).raise_for_status().json()
    assert copy["document"]["lines"][0]["web_number"] == "qvx30110"


def test_the_mark_goes_with_the_number(web: Web) -> None:
    web.search.answer = found(("Clutch kit QVX-30110 fits this one", PAGE))
    web.start()
    web.ask("What else?", [KIT])
    supplied = {"line": "L2", "action": "customer_supplies", "quantity": ""}
    reply = web.shop.say("They bring the kit", [("change_line", supplied)], AI_SAYS)
    assert FROM_THE_WEB in line_with(reply, "| 2 |")
    quote = web.saved()
    quote["document"]["lines"][1] |= {"code": "", "description": "Another kit"}
    body = {"generation": quote["generation"], "document": quote["document"]}
    web.shop.client.put(web.path(), json=body).raise_for_status()
    assert FROM_THE_WEB not in web.shop.say("Show it", [("show_quote", {})], AI_SAYS)


def test_auto_searches_with_openai_also_beside_an_anthropic_key(fresh_db: str) -> None:
    with opened(fresh_db, ANTHROPIC_API_KEY="synthetic-key") as web:
        web.settings(provider="auto")
        web.start()
        assert GASKET in web.ask()


def test_what_the_search_keeps(web: Web) -> None:
    web.search.answer = found(("Clutch kit QVX-30110 fits, 8 bolts", PAGE), ("It is $40", PAGE))
    web.start()
    web.ask()
    engine = create_engine(web.shop.database)
    try:
        with engine.connect() as db:
            events = select(AssistantEvent.estimate_id, AssistantEvent.data)
            ((number, data),) = db.execute(events.where(AssistantEvent.kind == "attempt")).all()
    finally:
        engine.dispose()
    assert web.path().endswith(f"/{number}")
    assert data == {"provider": "openai", "look_up": True, "part_numbers": ["qvx30110"]}
    (call,) = [call for call in web.recorder.calls if call.request.get("research")]
    assert (call.status, call.conversation_ref, call.input_tokens) == (CallStatus.OK, "chat-1", 10)
    assert call.response is not None
    assert "$40" in call.response["text"], "what was dropped can be looked up here"


@pytest.mark.parametrize(
    ("answer", "status", "error"),
    [
        (TimeoutError(), CallStatus.TIMEOUT, "timeout"),
        (ProviderError(ProviderErrorKind.TIMEOUT, "X"), CallStatus.TIMEOUT, "provider_timeout"),
        (ProviderError(ProviderErrorKind.AUTH, "X"), CallStatus.ERROR, "provider_auth"),
        (RuntimeError("secret"), CallStatus.ERROR, "RuntimeError"),
        ("no JSON", CallStatus.ERROR, "invalid_json"),
    ],
)
def test_a_failed_search_is_recorded(
    web: Web, answer: str | Exception, status: CallStatus, error: str
) -> None:
    web.search.answer = answer
    web.start()
    reply = web.ask()
    assert says_no_search(reply)
    assert SEARCHED in reply, "it went out, so the owner sees it"
    (call,) = [call for call in web.recorder.calls if call.request.get("research")]
    assert (call.status, call.error_type) == (status, error)


def test_a_search_that_never_answers_is_stopped(web: Web, monkeypatch: pytest.MonkeyPatch) -> None:
    class Slow(Search):
        async def stream(self, request: LlmRequest) -> AsyncIterator[LlmEvent]:
            await asyncio.sleep(30)
            async for event in super().stream(request):
                yield event

    monkeypatch.setattr(web_search, "SECONDS", 0.05)
    web.shop.client.app.state.services.openai = Slow()  # type: ignore[attr-defined]  # Starlette's
    web.start()
    assert says_no_search(web.ask())


def test_the_findings_show_when_the_chat_fails_afterwards(web: Web) -> None:
    web.start()
    web.shop.script.steps = [[look()], ProviderError(ProviderErrorKind.UNAVAILABLE, "X")]
    messages = [{"role": "user", "content": "What else?"}]
    body = {"model": "estimator", "messages": messages, "stream": True}
    headers = auth_headers() | {"X-OpenWebUI-Chat-Id": "chat-1"}
    text = web.shop.client.post("/v1/chat/completions", json=body, headers=headers).text
    assert text.index(LOOKING) < text.index(GASKET) < text.index("upstream_unavailable")


def test_a_question_in_the_block_is_not_one_that_the_chat_asked(web: Web) -> None:
    web.start()
    asked = "What does the kit cost you?"
    reply = web.shop.say("What else?", [look()], asked)
    assert START in reply
    messages = [
        ChatMessage(role="user", content="Hello"),
        ChatMessage(role="assistant", content=reply),
        ChatMessage(role="user", content="285"),
    ]
    assert replies_before(messages)[-1].strip() == asked
    assert last_exchange(messages) == (asked, "285")


def test_the_search_is_not_in_the_log(web: Web, capsys: pytest.CaptureFixture[str]) -> None:
    web.start(work="Replace flux capacitor")
    web.ask()
    assert "flux capacitor" in json.dumps(web.search.requests[0].messages)
    assert "flux" not in capsys.readouterr().out


def test_the_monthly_limit_can_be_nothing(web: Web) -> None:
    web.shop.client.put(API + "/settings", json=base.RATES | {"monthly_calls": 0})
    web.start()
    assert says_no_search(web.ask("Look it up"))
    assert web.search.requests == []
