"""POST /v1/chat/completions against a scripted fake provider."""

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from starlette.requests import Request

from estimator.api.chat_completions import REFUSAL_NOTE, ChatRun, _sse, chat_completions
from estimator.api.services import Services
from estimator.observability.llm_calls import CallStatus
from estimator.orchestrator.chat import ChatCompletionRequest, build_request
from estimator.orchestrator.llm import LlmEvent, ProviderError, ProviderErrorKind
from estimator.orchestrator.numbers_guard import PLACEHOLDER
from estimator.orchestrator.profiles import ProfileRegistry
from tests.conftest import (
    REPO_ROOT,
    FakeLlm,
    MemoryRecorder,
    auth_headers,
    final,
    make_app,
    make_services,
    plain_config,
    write_profile,
)


def setup(
    llm: FakeLlm | None = None, **settings: Any
) -> tuple[TestClient, FakeLlm, MemoryRecorder]:
    services = make_services(llm)
    settings.setdefault("config_dir", plain_config())  # the tool loop has its own tests
    assert isinstance(services.llm, FakeLlm)
    assert isinstance(services.recorder, MemoryRecorder)
    return TestClient(make_app(services, **settings)), services.llm, services.recorder


def chat(client: TestClient, stream: bool = False, **extra: Any) -> Any:
    body = {"model": "estimator", "messages": [{"role": "user", "content": "Hi"}], "stream": stream}
    body.update(extra)
    return client.post("/v1/chat/completions", json=body, headers=auth_headers())


def sse_events(text: str) -> list[Any]:
    payloads = [line.removeprefix("data: ") for line in text.split("\n\n") if line]
    assert payloads[-1] == "[DONE]"
    return [json.loads(p) for p in payloads[:-1]]


def test_non_streaming_completion_is_recorded() -> None:
    client, llm, recorder = setup()
    response = chat(client, temperature=2.0, max_tokens=3, tools=[{"type": "function"}])

    assert response.status_code == 200
    body = response.json()
    assert body["object"] == "chat.completion"
    assert body["model"] == "estimator"
    assert body["choices"][0]["message"] == {"role": "assistant", "content": "Hello there."}
    assert body["choices"][0]["finish_reason"] == "stop"
    assert body["usage"] == {"prompt_tokens": 11, "completion_tokens": 7, "total_tokens": 18}

    sent = llm.requests[0]
    assert sent.model == "claude-sonnet-5-5"
    assert sent.max_tokens == 16000, "client max_tokens is ignored"

    (call,) = recorder.calls
    assert call.status is CallStatus.OK
    assert (call.profile_id, call.model_id, call.served_model) == (
        "estimator",
        "claude-sonnet-5-5",
        "claude-sonnet-5-5",
    )
    assert call.stream is False
    assert call.request_id == response.headers["X-Request-ID"]
    assert call.provider_request_id == "req_test"
    assert (call.input_tokens, call.output_tokens) == (11, 7)
    assert call.response == {
        "text": "Hello there.",
        "stop_reason": "end_turn",
        "served_model": "claude-sonnet-5-5",
        "numbers_removed": 0,
    }
    assert "temperature" not in call.request
    assert call.request["timeout_s"] == 240
    assert call.ttft_ms is not None


def test_streaming_completion() -> None:
    client, _, recorder = setup()
    response = chat(client, stream=True, stream_options={"include_usage": True})

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    events = sse_events(response.text)
    deltas = [e["choices"][0]["delta"] for e in events if e["choices"]]
    assert deltas[0] == {"role": "assistant", "content": "Hello"}
    assert deltas[1] == {"content": " there."}
    assert deltas[2] == {}
    assert events[-2]["choices"][0]["finish_reason"] == "stop"
    assert events[-1]["choices"] == []
    assert events[-1]["usage"]["total_tokens"] == 18
    assert len({e["id"] for e in events}) == 1
    assert recorder.calls[0].stream is True
    assert recorder.calls[0].status is CallStatus.OK


def test_stream_without_usage_option_sends_no_usage_chunk() -> None:
    client, _, _ = setup()
    events = sse_events(chat(client, stream=True).text)
    assert all(e["choices"] for e in events)


def test_records_openwebui_user_and_chat_ids_when_safe() -> None:
    client, _, recorder = setup()
    headers = auth_headers() | {"X-OpenWebUI-User-Id": "u-123", "X-OpenWebUI-Chat-Id": "bad id!"}
    body = {"model": "estimator", "messages": [{"role": "user", "content": "Hi"}]}
    client.post("/v1/chat/completions", json=body, headers=headers)
    assert recorder.calls[0].user_ref == "u-123"
    assert recorder.calls[0].conversation_ref is None


def test_unknown_model_and_missing_user_text() -> None:
    client, llm, recorder = setup()
    unknown = chat(client, model="gpt-other")
    assert unknown.status_code == 404
    assert unknown.json()["error"]["code"] == "model_not_found"

    empty = chat(client, messages=[{"role": "system", "content": "only system"}])
    assert empty.status_code == 400
    assert empty.json()["error"]["param"] == "messages"
    assert llm.requests == []
    assert recorder.calls == []


def test_requires_api_key() -> None:
    client, _, _ = setup()
    body = {"model": "estimator", "messages": [{"role": "user", "content": "Hi"}]}
    assert client.post("/v1/chat/completions", json=body).status_code == 401


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize(
    ("kind", "status"),
    [
        (ProviderErrorKind.RATE_LIMITED, 429),
        (ProviderErrorKind.UNAVAILABLE, 502),
        (ProviderErrorKind.AUTH, 502),
        (ProviderErrorKind.TIMEOUT, 504),
    ],
)
def test_error_before_output_returns_http_error(
    kind: ProviderErrorKind, status: int, stream: bool
) -> None:
    client, _, recorder = setup(FakeLlm([ProviderError(kind, "SyntheticError")]))
    response = chat(client, stream=stream)
    assert response.status_code == status
    assert response.json()["error"]["code"] == f"upstream_{kind.value}"
    (call,) = recorder.calls
    expected = CallStatus.TIMEOUT if kind is ProviderErrorKind.TIMEOUT else CallStatus.ERROR
    assert call.status is expected
    assert call.error_type == "SyntheticError"
    assert call.response is None


def test_error_mid_stream_is_sent_in_the_stream() -> None:
    llm = FakeLlm(["Partial", ProviderError(ProviderErrorKind.UNAVAILABLE, "Overloaded")])
    client, _, recorder = setup(llm)
    response = chat(client, stream=True)
    assert response.status_code == 200
    events = sse_events(response.text)
    assert events[0]["choices"][0]["delta"]["content"] == "Partial"
    assert events[-1]["error"]["code"] == "upstream_unavailable"
    (call,) = recorder.calls
    assert call.status is CallStatus.ERROR
    assert call.response is not None
    assert call.response["text"] == "Partial"


def test_timeout_over_the_whole_call(config_dir: Path) -> None:
    limits = {"max_tool_iterations": 0, "request_timeout_s": 0.05, "max_input_tokens": 1000}
    write_profile(config_dir, "estimator", limits=limits)
    client, _, recorder = setup(FakeLlm(["Slow", 1.0, final()]), config_dir=config_dir)

    response = chat(client)

    assert response.status_code == 504
    assert recorder.calls[0].status is CallStatus.TIMEOUT
    assert recorder.calls[0].error_type == "request_timeout_s"


@pytest.mark.parametrize(
    ("script", "content"),
    [
        ([final(stop_reason="refusal")], REFUSAL_NOTE),
        (["Partial", final(stop_reason="refusal")], f"Partial\n\n{REFUSAL_NOTE}"),
    ],
)
def test_refusals_get_a_clear_message(script: list[Any], content: str) -> None:
    client, _, recorder = setup(FakeLlm(script))
    body = chat(client).json()
    assert body["choices"][0]["message"]["content"] == content
    assert body["choices"][0]["finish_reason"] == "content_filter"
    assert recorder.calls[0].status is CallStatus.REFUSAL

    streamed = sse_events(chat(client, stream=True).text)
    text = "".join(e["choices"][0]["delta"].get("content", "") for e in streamed)
    assert text == content
    assert streamed[-1]["choices"][0]["finish_reason"] == "content_filter"


def test_max_tokens_maps_to_length() -> None:
    client, _, _ = setup(FakeLlm(["Cut", final(stop_reason="max_tokens")]))
    assert chat(client).json()["choices"][0]["finish_reason"] == "length"


def test_stream_ending_without_result_is_an_error() -> None:
    client, _, recorder = setup(FakeLlm(["No final event"]))
    events = sse_events(chat(client, stream=True).text)
    assert events[-1]["error"]["code"] == "upstream_unavailable"
    assert recorder.calls[0].status is CallStatus.ERROR


def _run_parts(
    llm: FakeLlm, stream: bool
) -> tuple[ChatRun, Services, Request, ChatCompletionRequest]:
    services = make_services(llm)
    profile = ProfileRegistry.load(REPO_ROOT).profiles["estimator"]
    body = ChatCompletionRequest.model_validate(
        {"model": "estimator", "messages": [{"role": "user", "content": "Hi"}], "stream": stream}
    )
    request = Request({"type": "http", "headers": [], "state": {}})
    run = ChatRun(
        request=request,
        body=body,
        profile=profile,
        llm_request=build_request(profile, body.messages),
        services=services,
    )
    return run, services, request, body


@pytest.mark.anyio
async def test_client_disconnect_mid_stream_is_recorded_as_cancelled() -> None:
    run, services, _, _ = _run_parts(FakeLlm(["Start", 5.0, final()]), stream=True)
    deltas = run.text_deltas()
    first = await anext(deltas)

    async def consume() -> None:
        async for _ in _sse(run, first, deltas):
            pass

    task = asyncio.create_task(consume())
    await asyncio.sleep(0.05)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert isinstance(services.recorder, MemoryRecorder)
    assert services.recorder.calls[0].status is CallStatus.CANCELLED


@pytest.mark.anyio
async def test_client_disconnect_before_output_is_recorded_as_cancelled() -> None:
    llm = FakeLlm([5.0, final()])
    services = make_services(llm)
    app = make_app(services)
    body = ChatCompletionRequest.model_validate(
        {"model": "estimator", "messages": [{"role": "user", "content": "Hi"}]}
    )
    request = Request({"type": "http", "headers": [], "state": {}, "app": app})

    task = asyncio.create_task(chat_completions(body, request))
    await asyncio.sleep(0.05)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert isinstance(services.recorder, MemoryRecorder)
    assert services.recorder.calls[0].status is CallStatus.CANCELLED


@pytest.mark.anyio
async def test_record_runs_once() -> None:
    run, services, _, _ = _run_parts(FakeLlm(), stream=False)
    async for _ in run.text_deltas():
        pass
    await run.record()
    await run.record()
    assert isinstance(services.recorder, MemoryRecorder)
    assert len(services.recorder.calls) == 1


@pytest.mark.anyio
async def test_deadline_already_passed_is_a_timeout() -> None:
    run, _, _, _ = _run_parts(FakeLlm(), stream=False)
    run._t0 -= 10_000  # the call started long ago: no time left
    with pytest.raises(ProviderError) as excinfo:
        await anext(run.text_deltas())
    assert excinfo.value.kind is ProviderErrorKind.TIMEOUT


@pytest.mark.anyio
async def test_stream_closed_before_done_is_cancelled() -> None:
    run, services, _, _ = _run_parts(FakeLlm(["One", " two", final()]), stream=True)
    deltas = run.text_deltas()
    first = await anext(deltas)
    stream = _sse(run, first, deltas)
    await anext(stream)  # the client read one chunk, then went away
    await stream.aclose()
    assert isinstance(services.recorder, MemoryRecorder)
    assert services.recorder.calls[0].status is CallStatus.CANCELLED


@pytest.mark.anyio
async def test_completion_log_uses_the_runs_own_request_id(
    capsys: pytest.CaptureFixture[str],
) -> None:
    import structlog

    from estimator.observability.logging import configure_logging

    configure_logging("INFO")
    run, _, _, _ = _run_parts(FakeLlm(), stream=False)
    run.request_id = "own-request"
    async for _ in run.text_deltas():
        pass
    structlog.contextvars.bind_contextvars(request_id="some-other-request")
    try:
        await run.record()
    finally:
        structlog.contextvars.clear_contextvars()
    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    (event,) = [line for line in lines if line["event"] == "chat_completion"]
    assert event["request_id"] == "own-request"


# --- Numbers invariant (DEVELOPER_PLAN §7.4, interim guard: currency amounts) ------

# Each script splits an amount, or its money word, across chunks; the value is how
# many numbers the guard removes.
AMOUNT_SCRIPTS: dict[str, tuple[list[str | LlmEvent], int]] = {
    "states a total": (["The total comes to $", "12,", "345.67 including tax.", final()], 1),
    "rounds differently": (["Roughly 12,300 US", "D all in.", final()], 1),
    "invents a line price": (["Labour: 40 hours at $8", "5/hour.", final()], 2),
    "lists bare amounts": (["Costs:\n- Paint: 300\n- Lab", "our: 4,500", final()], 2),
}


def _content(response: Any, stream: bool) -> str:
    if not stream:
        return str(response.json()["choices"][0]["message"]["content"])
    events = sse_events(response.text)
    return "".join(e["choices"][0]["delta"].get("content", "") for e in events if e["choices"])


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("case", AMOUNT_SCRIPTS.values(), ids=AMOUNT_SCRIPTS.keys())
def test_model_written_amounts_never_reach_the_client(
    case: tuple[list[Any], int], stream: bool
) -> None:
    script, count = case
    client, _, recorder = setup(FakeLlm(script))
    text = _content(chat(client, stream=stream), stream)

    assert text.count(PLACEHOLDER) == count
    assert not any(char.isdigit() for char in text), text
    (call,) = recorder.calls
    assert call.response is not None
    assert call.response["numbers_removed"] == count
    model_text = "".join(part for part in script if isinstance(part, str))
    assert call.response["text"] == model_text, "llm_calls keeps the model's own text"


@pytest.mark.parametrize("stream", [False, True])
def test_numbers_that_are_not_amounts_are_unchanged(stream: bool) -> None:
    script: list[str | LlmEvent] = [
        "Steps:\n1. Measure the room: 5,",
        "000 sq ft.\n3. Apply 2 coats.",
        final(),
    ]
    client, _, recorder = setup(FakeLlm(script))
    text = _content(chat(client, stream=stream), stream)
    assert text == "Steps:\n1. Measure the room: 5,000 sq ft.\n3. Apply 2 coats."
    assert recorder.calls[0].response is not None
    assert recorder.calls[0].response["numbers_removed"] == 0


def test_held_text_is_released_before_a_mid_stream_error() -> None:
    llm = FakeLlm(["It costs $1,", ProviderError(ProviderErrorKind.UNAVAILABLE, "Overloaded")])
    client, _, _ = setup(llm)
    events = sse_events(chat(client, stream=True).text)
    assert events[0]["choices"][0]["delta"]["content"] == "It costs $"
    assert events[1]["choices"][0]["delta"]["content"] == PLACEHOLDER + ","
    assert events[-1]["error"]["code"] == "upstream_unavailable"


# --- Unexpected errors are recorded, never reported as cancelled -----------------


def test_unexpected_error_before_output_is_recorded_and_returns_500(
    capsys: pytest.CaptureFixture[str],
) -> None:
    client, _, recorder = setup(FakeLlm([RuntimeError("bug detail")]))
    capsys.readouterr()
    response = chat(client)
    assert response.status_code == 500
    request_id = response.headers["X-Request-ID"]
    assert response.json()["error"]["code"] == "internal_error"
    assert request_id in response.json()["error"]["message"]
    assert "bug detail" not in response.text
    logs = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    (crash,) = [r for r in logs if r.get("event") == "unhandled_error"]
    assert (crash["request_id"], crash["route"]) == (request_id, "/v1/chat/completions")
    assert (crash["profile_id"], crash["exc_type"]) == ("estimator", "RuntimeError")
    (call,) = recorder.calls
    assert call.status is CallStatus.ERROR
    assert call.error_type == "RuntimeError"


def test_unexpected_error_mid_stream_is_recorded_as_error(
    capsys: pytest.CaptureFixture[str],
) -> None:
    client, _, recorder = setup(FakeLlm(["Partial answer 1", RuntimeError("bug detail")]))
    capsys.readouterr()
    response = chat(client, stream=True)
    assert response.status_code == 200
    request_id = response.headers["X-Request-ID"]
    logs = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    (crash,) = [r for r in logs if r.get("event") == "chat_stream_error"]
    assert (crash["request_id"], crash["route"], crash["status"]) == (
        request_id,
        "/v1/chat/completions",
        200,
    )
    assert (crash["profile_id"], crash["exc_type"]) == ("estimator", "RuntimeError")
    assert "frames" in crash["exception"][0]
    assert request_id in sse_events(response.text)[-1]["error"]["message"]
    events = sse_events(response.text)
    text = "".join(e["choices"][0]["delta"]["content"] for e in events[:-1])
    assert text == "Partial answer 1", "held text is released before the error"
    assert events[-1]["error"]["code"] == "internal_error"
    assert "bug detail" not in response.text
    (call,) = recorder.calls
    assert call.status is CallStatus.ERROR
    assert call.error_type == "RuntimeError"


@pytest.mark.parametrize(
    ("error", "code"),
    [
        (ProviderError(ProviderErrorKind.UNAVAILABLE, "Overloaded"), "upstream_unavailable"),
        (RuntimeError("bug detail"), "internal_error"),
    ],
)
def test_mid_stream_error_with_nothing_held(error: Exception, code: str) -> None:
    client, _, _ = setup(FakeLlm(["All released. ", error]))
    events = sse_events(chat(client, stream=True).text)
    assert [e["choices"][0]["delta"]["content"] for e in events[:-1]] == ["All released. "]
    assert events[-1]["error"]["code"] == code
