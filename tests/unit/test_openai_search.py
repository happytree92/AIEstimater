"""The search on OpenAI's Responses API: strict JSON, and the pages that it read (ADR-0047)."""

import asyncio
from typing import Any

import httpx2
import pytest

from estimator.orchestrator.llm import Final, LlmRequest, LlmResult, ProviderError, TextDelta
from estimator.orchestrator.openai_llm import CitedSearch, OpenAISearchClient
from estimator.tools.look_up import FORMAT, SYSTEM

VALUES: dict[str, Any] = {
    "model": "gpt-4.1",
    "system": SYSTEM,
    "messages": [{"role": "user", "content": "2015 Ford: Replace clutch."}],
    "max_tokens": 4096,
    "effort": "medium",
    "refusal_fallback": False,
    "timeout_s": 60,
}
SITE = "https://example.com/"


def call(status: str = "completed", **action: Any) -> dict[str, Any]:
    return {"type": "web_search_call", "id": "ws_1", "status": status, "action": action}


CALLS = [
    call(type="search", sources=[{"type": "url", "url": SITE + "a"}, {"type": "api"}, "odd"]),
    call(type="search", sources=None),
    call(type="search"),
    call(type="open_page", url=SITE + "b"),
    call(type="open_page", url=None),
    call(type="find_in_page", url=SITE + "c", pattern="clutch"),
    call("failed", type="open_page", url=SITE + "failed"),
    call(type="something_new", url=SITE + "new"),
    {"type": "web_search_call"},
]


def ask(monkeypatch: pytest.MonkeyPatch, request: LlmRequest) -> tuple[dict[str, Any], LlmResult]:
    """What went out, and the result."""
    sent: list[dict[str, Any]] = []

    async def post(self: Any, url: str, *, headers: Any, json: dict[str, Any]) -> httpx2.Response:
        sent.append(json)
        cited = {"type": "url_citation", "url": SITE + "cited"}
        text = {"type": "output_text", "text": '{"findings":[]}', "annotations": [cited]}
        body = {
            "status": "completed",
            "model": "gpt-4.1",
            "output": [*CALLS, {"type": "message", "content": [text]}],
            "usage": {"input_tokens": 10, "output_tokens": 8},
        }
        return httpx2.Response(200, request=httpx2.Request("POST", url), json=body)

    async def run() -> LlmResult:
        *texts, last = [event async for event in OpenAISearchClient("synthetic").stream(request)]
        assert texts == [TextDelta('{"findings":[]}')]
        assert isinstance(last, Final)
        return last.result

    monkeypatch.setattr(httpx2.AsyncClient, "post", post)
    result = asyncio.run(run())
    return sent[0], result


def test_a_cited_search(monkeypatch: pytest.MonkeyPatch) -> None:
    sent, result = ask(monkeypatch, CitedSearch(**VALUES, answer_format=FORMAT))
    assert sent["include"] == ["web_search_call.action.sources"]
    assert sent["text"] == {"format": FORMAT}
    assert sent["tools"] == [{"type": "web_search"}]
    assert (sent["max_tool_calls"], sent["store"]) == (3, False)
    assert result.sources == tuple(SITE + page for page in ("a", "b", "c", "cited"))
    assert result.search_calls == len(CALLS)


def test_nothing_else_goes_out(monkeypatch: pytest.MonkeyPatch) -> None:
    """Version 0.15.0 sent the same. Neither the effort nor anything else comes along."""
    sent, _ = ask(monkeypatch, CitedSearch(**VALUES, answer_format=FORMAT))
    assert sent == {
        "model": "gpt-4.1",
        "instructions": SYSTEM,
        "input": VALUES["messages"],
        "store": False,
        "max_output_tokens": 4096,
        "tools": [{"type": "web_search"}],
        "max_tool_calls": 3,
        "include": ["web_search_call.action.sources"],
        "text": {"format": FORMAT},
    }


@pytest.mark.parametrize("status", [429, 503])
def test_a_failed_search_is_never_sent_again(monkeypatch: pytest.MonkeyPatch, status: int) -> None:
    """Each one is paid for, and counts against the monthly limit."""
    sent = []

    async def post(self: Any, url: str, **_: Any) -> httpx2.Response:
        sent.append(url)
        return httpx2.Response(status, request=httpx2.Request("POST", url), json={})

    async def run() -> None:
        async for _ in OpenAISearchClient("synthetic").stream(
            CitedSearch(**VALUES, answer_format=FORMAT)
        ):
            pass

    monkeypatch.setattr(httpx2.AsyncClient, "post", post)
    with pytest.raises(ProviderError):
        asyncio.run(run())
    assert len(sent) == 1
