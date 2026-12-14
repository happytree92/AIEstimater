"""The Anthropic client wrapper, driven through the real SDK with a mock transport.

No network: httpx2.MockTransport answers every request with a canned SSE stream
shaped like the Messages API's, so these tests check exactly what we send and how
we read what comes back.
"""

import json
from collections.abc import Callable

import anthropic
import httpx2
import pytest

from estimator.orchestrator.llm import (
    REFUSAL_FALLBACK_BETA,
    AnthropicLlmClient,
    Final,
    LlmEvent,
    LlmRequest,
    ProviderError,
    ProviderErrorKind,
    TextDelta,
)


def sse(*events: dict[str, object]) -> bytes:
    return b"".join(
        f"event: {event['type']}\ndata: {json.dumps(event)}\n\n".encode() for event in events
    )


def message_stream(texts: list[str], stop_reason: str = "end_turn") -> bytes:
    message: dict[str, object] = {
        "id": "msg_test",
        "type": "message",
        "role": "assistant",
        "model": "claude-sonnet-5-5",
        "content": [],
        "stop_reason": None,
        "stop_sequence": None,
        "usage": {"input_tokens": 12, "output_tokens": 1, "cache_read_input_tokens": 3},
    }
    events: list[dict[str, object]] = [
        {"type": "message_start", "message": message},
        {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
    ]
    events += [
        {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": t}}
        for t in texts
    ]
    events += [
        {"type": "content_block_stop", "index": 0},
        {
            "type": "message_delta",
            "delta": {"stop_reason": stop_reason, "stop_sequence": None},
            "usage": {"output_tokens": 9},
        },
        {"type": "message_stop"},
    ]
    return sse(*events)


def make_request(refusal_fallback: bool = False) -> LlmRequest:
    return LlmRequest(
        model="claude-sonnet-5-5",
        system="You are a test assistant.",
        messages=[{"role": "user", "content": "Hi"}],
        max_tokens=1000,
        effort="medium",
        refusal_fallback=refusal_fallback,
        timeout_s=30,
    )


def client_for(handler: Callable[[httpx2.Request], httpx2.Response]) -> AnthropicLlmClient:
    transport = httpx2.MockTransport(handler)
    return AnthropicLlmClient(
        "test-provider-key",
        max_retries=0,
        http_client=anthropic.DefaultAsyncHttpxClient(transport=transport),
    )


async def collect(client: AnthropicLlmClient, request: LlmRequest) -> list[LlmEvent]:
    return [event async for event in client.stream(request)]


@pytest.mark.anyio
async def test_streams_text_and_final_result() -> None:
    sent: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        sent.append(request)
        return httpx2.Response(
            200,
            headers={"content-type": "text/event-stream", "request-id": "req_abc"},
            content=message_stream(["Hel", "", "lo"]),
        )

    events = await collect(client_for(handler), make_request())

    assert events[:2] == [TextDelta("Hel"), TextDelta("lo")]
    final = events[2]
    assert isinstance(final, Final)
    assert final.result.stop_reason == "end_turn"
    assert final.result.served_model == "claude-sonnet-5-5"
    assert final.result.provider_request_id == "req_abc"
    assert final.result.usage.input_tokens == 12
    assert final.result.usage.output_tokens == 9
    assert final.result.usage.cache_read_input_tokens == 3

    body = json.loads(sent[0].content)
    assert body["model"] == "claude-sonnet-5-5"
    assert body["system"] == "You are a test assistant."
    assert body["output_config"] == {"effort": "medium"}
    assert body["stream"] is True
    for forbidden in ("temperature", "top_p", "top_k", "fallbacks", "thinking"):
        assert forbidden not in body
    assert REFUSAL_FALLBACK_BETA not in sent[0].headers.get("anthropic-beta", "")


@pytest.mark.anyio
async def test_refusal_fallback_sends_beta_and_default_mode() -> None:
    sent: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        sent.append(request)
        return httpx2.Response(
            200,
            headers={"content-type": "text/event-stream"},
            content=message_stream([], stop_reason="refusal"),
        )

    events = await collect(client_for(handler), make_request(refusal_fallback=True))

    assert len(events) == 1
    assert isinstance(events[0], Final)
    assert events[0].result.stop_reason == "refusal"
    assert json.loads(sent[0].content)["fallbacks"] == "default"
    assert REFUSAL_FALLBACK_BETA in sent[0].headers["anthropic-beta"]


@pytest.mark.parametrize(
    ("status", "kind"),
    [
        (429, ProviderErrorKind.RATE_LIMITED),
        (529, ProviderErrorKind.UNAVAILABLE),
        (500, ProviderErrorKind.UNAVAILABLE),
        (401, ProviderErrorKind.AUTH),
        (403, ProviderErrorKind.AUTH),
        (400, ProviderErrorKind.REJECTED),
    ],
)
@pytest.mark.anyio
async def test_http_errors_are_classified(status: int, kind: ProviderErrorKind) -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        error = {"type": "error", "error": {"type": "x", "message": "synthetic"}}
        return httpx2.Response(status, json=error)

    with pytest.raises(ProviderError) as excinfo:
        await collect(client_for(handler), make_request())
    assert excinfo.value.kind is kind
    assert "synthetic" not in excinfo.value.detail, "provider messages are not passed on"


@pytest.mark.parametrize(
    ("exc", "kind"),
    [
        (httpx2.ReadTimeout("slow"), ProviderErrorKind.TIMEOUT),
        (httpx2.ConnectError("down"), ProviderErrorKind.CONNECTION),
    ],
)
@pytest.mark.anyio
async def test_transport_errors_are_classified(exc: Exception, kind: ProviderErrorKind) -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        raise exc

    with pytest.raises(ProviderError) as excinfo:
        await collect(client_for(handler), make_request())
    assert excinfo.value.kind is kind


def test_unexpected_sdk_error_counts_as_unavailable() -> None:
    from estimator.orchestrator.llm import _classify

    assert _classify(anthropic.AnthropicError("odd")).kind is ProviderErrorKind.UNAVAILABLE


@pytest.mark.anyio
async def test_research_records_only_https_sources_from_provider_results() -> None:
    from dataclasses import replace

    def handler(request: httpx2.Request) -> httpx2.Response:
        body = json.loads(request.content)
        assert body["tools"] == [
            {"name": "web_search", "type": "web_search_20250305", "max_uses": 3}
        ]
        content = message_stream(["{}"])
        marker = b"event: message_delta"
        head, tail = content.split(marker)
        research = sse(
            {
                "type": "content_block_start",
                "index": 1,
                "content_block": {
                    "type": "web_search_tool_result",
                    "tool_use_id": "result",
                    "content": [
                        {
                            "type": "web_search_result",
                            "title": "Example",
                            "encrypted_content": "demo",
                            "url": u,
                        }
                        for u in ("https://example.com/part", "http://example.com/part")
                    ],
                },
            },
            {"type": "content_block_stop", "index": 1},
        )
        return httpx2.Response(
            200,
            headers={"content-type": "text/event-stream"},
            content=head + research + marker + tail,
        )

    events = await collect(client_for(handler), replace(make_request(), research=True))
    done = events[-1]
    assert isinstance(done, Final)
    assert done.result.sources == ("https://example.com/part",)
