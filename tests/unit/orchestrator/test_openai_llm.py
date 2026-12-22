"""The chat's OpenAI client, driven with a mock transport (ADR-0040). No network."""

import json
from collections.abc import Callable
from dataclasses import replace
from typing import Any

import httpx2
import pytest

from estimator.orchestrator.llm import (
    Final,
    LlmEvent,
    LlmRequest,
    ProviderError,
    ProviderErrorKind,
    TextDelta,
)
from estimator.orchestrator.openai_llm import URL, OpenAIChatClient, payload, without_reasoning
from estimator.tools.quote import SCHEMAS

KEY = "test-openai-key"
REASONING = {"type": "reasoning", "id": "rs_1", "summary": [], "encrypted_content": "sealed" * 50}
CALL = {"type": "function_call", "id": "fc_1", "call_id": "call_1", "status": "completed"}
CALL |= {"name": "show_quote", "arguments": "{}"}
REQUEST = LlmRequest(
    model="gpt-6.2-sol",
    system="You are a test assistant.",
    messages=[{"role": "user", "content": "Hi"}],
    max_tokens=1000,
    effort="medium",
    refusal_fallback=False,
    timeout_s=30,
)


def message(text: str, kind: str = "output_text") -> dict[str, Any]:
    part: dict[str, Any] = {"type": kind, "text": text, "annotations": []}
    if kind == "refusal":
        part = {"type": kind, "refusal": text}
    item = {"type": "message", "id": "m", "role": "assistant", "status": "completed"}
    return item | {"content": [part]}


def reply(*output: dict[str, Any], status: str = "completed", **extra: Any) -> dict[str, Any]:
    details = {"cached_tokens": 60, "cache_write_tokens": 0}
    usage = {"input_tokens": 100, "output_tokens": 20, "input_tokens_details": details}
    body = {"id": "resp_1", "object": "response", "status": status, "model": "gpt-6.2-sol"}
    return body | {"output": list(output), "usage": usage} | extra


def client(handler: Callable[[httpx2.Request], httpx2.Response]) -> OpenAIChatClient:
    return OpenAIChatClient(KEY, backoff_s=0, transport=httpx2.MockTransport(handler))


async def collect(chat: OpenAIChatClient, request: LlmRequest = REQUEST) -> list[LlmEvent]:
    return [event async for event in chat.stream(request)]


async def answer(body: dict[str, Any]) -> list[LlmEvent]:
    return await collect(client(lambda _: httpx2.Response(200, json=body)))


@pytest.mark.anyio
async def test_a_plain_answer() -> None:
    seen: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        headers = {"x-request-id": "req_9"}
        return httpx2.Response(200, json=reply(REASONING, message("Hello.")), headers=headers)

    text, final = await collect(client(handler))
    assert text == TextDelta("Hello.")
    assert isinstance(final, Final)
    result = final.result
    assert (result.stop_reason, result.served_model) == ("end_turn", "gpt-6.2-sol")
    assert result.provider_request_id == "req_9"
    # 100 input tokens, 60 of them cached.
    assert (result.usage.input_tokens, result.usage.cache_read_input_tokens) == (40, 60)
    assert result.usage.output_tokens == 20
    assert str(seen[0].url) == URL
    assert seen[0].headers["authorization"] == f"Bearer {KEY}"
    sent = json.loads(seen[0].content)
    assert sent["store"] is False, "nothing is kept at OpenAI"
    assert sent["instructions"] == "You are a test assistant."
    assert sent["reasoning"] == {"effort": "medium"}
    assert "tools" not in sent


@pytest.mark.anyio
async def test_a_tool_call_goes_back_with_its_reasoning() -> None:
    (final,) = await answer(reply(REASONING, CALL))
    assert isinstance(final, Final)
    result = final.result
    assert result.stop_reason == "tool_use"
    (call,) = result.tool_calls
    assert (call["id"], call["name"], call["input"]) == ("call_1", "show_quote", {})
    results = [
        {"type": "tool_result", "tool_use_id": "call_1", "content": "No quote.", "is_error": True}
    ]
    messages = [
        *REQUEST.messages,
        {"role": "assistant", "content": list(result.content)},
        {"role": "user", "content": results},
    ]
    sent = payload(replace(REQUEST, messages=messages))
    output = {"type": "function_call_output", "call_id": "call_1", "output": "Error: No quote."}
    assert sent["input"] == [{"role": "user", "content": "Hi"}, REASONING, CALL, output]
    lean = json.dumps(without_reasoning(messages))
    assert "sealed" not in lean
    assert "call_1" in lean
    assert "sealed" in json.dumps(messages), "only the copy is trimmed"


def test_tools_are_strict_functions() -> None:
    sent = payload(replace(REQUEST, tools=tuple(SCHEMAS.values())))
    assert [tool["name"] for tool in sent["tools"]] == list(SCHEMAS)
    assert all(tool["type"] == "function" and tool["strict"] is True for tool in sent["tools"])
    assert sent["tool_choice"] == "auto"
    last = payload(replace(REQUEST, tools=tuple(SCHEMAS.values()), allow_tools=False))
    assert last["tool_choice"] == "none"


@pytest.mark.parametrize(
    ("model", "reasons"),
    [("gpt-6.2-sol", True), ("gpt-5.6", True), ("o4-mini", True), ("gpt-4.1", False)],
)
def test_only_reasoning_models_get_an_effort(model: str, reasons: bool) -> None:
    sent = payload(replace(REQUEST, model=model))
    assert ("reasoning" in sent) is ("include" in sent) is reasons


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("body", "stop"),
    [
        (reply(message("I can't.", "refusal")), "refusal"),
        (
            reply(status="incomplete", incomplete_details={"reason": "content_filter"}),
            "refusal",
        ),
        (
            # A call that was cut off must not run.
            reply(CALL, status="incomplete", incomplete_details={"reason": "max_output_tokens"}),
            "max_tokens",
        ),
    ],
)
async def test_other_endings(body: dict[str, Any], stop: str) -> None:
    final = (await answer(body))[-1]
    assert isinstance(final, Final)
    assert final.result.stop_reason == stop


@pytest.mark.anyio
async def test_arguments_that_are_not_json_reach_the_tool_as_nothing() -> None:
    (final,) = await answer(reply(CALL | {"arguments": '{"line": '}))
    assert isinstance(final, Final)
    assert final.result.tool_calls[0]["input"] is None


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("status", "code", "kind", "attempts"),
    [
        (401, "invalid_api_key", ProviderErrorKind.AUTH, 1),
        (404, "model_not_found", ProviderErrorKind.REJECTED, 1),
        (429, "rate_limit_exceeded", ProviderErrorKind.RATE_LIMITED, 3),
        (429, "insufficient_quota", ProviderErrorKind.REJECTED, 1),
        (503, None, ProviderErrorKind.UNAVAILABLE, 3),
    ],
)
async def test_failures(
    status: int, code: str | None, kind: ProviderErrorKind, attempts: int
) -> None:
    tries: list[int] = []

    def handler(_: httpx2.Request) -> httpx2.Response:
        tries.append(1)
        error = {"code": code, "message": "private detail", "type": "x"}
        return httpx2.Response(status, json={"error": error})

    with pytest.raises(ProviderError) as caught:
        await collect(client(handler))
    assert (caught.value.kind, len(tries)) == (kind, attempts)
    assert caught.value.detail == (code or f"http_{status}")
    assert "private" not in str(caught.value)


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("headers", "timeout_s", "waits"),
    [
        ({"retry-after": "20"}, 200, [20]),
        ({"retry-after-ms": "1500", "retry-after": "9"}, 200, [1.5]),
        ({"retry-after": "soon"}, 200, [0.25]),
        ({}, 200, [0.25]),
        ({"retry-after": "60"}, 30, []),  # it would time out first
    ],
)
async def test_it_waits_as_long_as_openai_asks(
    monkeypatch: pytest.MonkeyPatch, headers: dict[str, str], timeout_s: float, waits: list[float]
) -> None:
    slept: list[float] = []

    async def sleep(seconds: float) -> None:
        slept.append(seconds)

    monkeypatch.setattr("estimator.orchestrator.openai_llm.asyncio.sleep", sleep)
    answers = [
        httpx2.Response(429, headers=headers, json={"error": {"code": "rate_limit_exceeded"}}),
        httpx2.Response(200, json=reply(message("Back."))),
    ]
    transport = httpx2.MockTransport(lambda _: answers.pop(0))
    chat = OpenAIChatClient(KEY, backoff_s=0.25, transport=transport)
    request = replace(REQUEST, timeout_s=timeout_s)
    if waits:
        assert (await collect(chat, request))[0] == TextDelta("Back.")
    else:
        with pytest.raises(ProviderError) as caught:
            await collect(chat, request)
        assert caught.value.kind is ProviderErrorKind.RATE_LIMITED
    assert slept == waits


@pytest.mark.anyio
async def test_it_recovers_and_reports_what_it_cannot_read() -> None:
    answers = [httpx2.Response(500), httpx2.Response(200, json=reply(message("Back.")))]
    text, _ = await collect(client(lambda _: answers.pop(0)))
    assert text == TextDelta("Back.")
    for odd in ({}, reply(status="failed"), reply({"type": "message"})):
        with pytest.raises(ProviderError) as caught:
            await answer(odd)
        assert caught.value.kind is ProviderErrorKind.UNAVAILABLE

    def broken(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("private host", request=request)

    def slow(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ReadTimeout("slow", request=request)

    for handler, kind in (
        (broken, ProviderErrorKind.CONNECTION),
        (slow, ProviderErrorKind.TIMEOUT),
    ):
        with pytest.raises(ProviderError) as caught:
            await collect(client(handler))
        assert caught.value.kind is kind
        assert "private" not in str(caught.value)
