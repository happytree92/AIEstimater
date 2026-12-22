"""The chat on OpenAI's Responses API (ADR-0040).

The tool loop, the tools and the quote don't know which provider answers. This module turns
an `LlmRequest` into a Responses request, and the reply into the same content blocks that the
Anthropic client returns. Field names were checked against the official `openai` 3.74.1 types.
Nothing is stored at OpenAI (`store: false`), so its own output items travel back with the
tool results, unchanged, including encrypted reasoning.
"""

import asyncio
import json
import re
from collections.abc import AsyncIterator
from dataclasses import replace
from typing import Any

import httpx2

from estimator.orchestrator.llm import (
    Final,
    LlmEvent,
    LlmRequest,
    LlmResult,
    ProviderError,
    ProviderErrorKind,
    TextDelta,
    Usage,
)

URL = "https://api.openai.com/v1/responses"
ITEMS = "openai_items"  # a content block that carries the provider's own output items
_REASONS = re.compile(r"o\d|gpt-(?:[5-9]|\d\d)")  # these models take `reasoning`, gpt-4.1 doesn't
_SAFE = re.compile(r"[A-Za-z0-9._:-]{1,120}")
_KINDS = {401: ProviderErrorKind.AUTH, 403: ProviderErrorKind.AUTH}
_NO_CREDIT = "insufficient_quota"  # a 429 that waiting does not fix


def _safe(value: object) -> str | None:
    return value if isinstance(value, str) and _SAFE.fullmatch(value) else None


def _items(message: dict[str, Any]) -> list[dict[str, Any]]:
    """One message of ours as input items."""
    role, content = message["role"], message["content"]
    if isinstance(content, str):
        return [{"role": role, "content": content}]
    found: list[dict[str, Any]] = []
    for block in content:
        if block["type"] == ITEMS:
            found += block["items"]
        elif block["type"] == "tool_result":
            failed = "Error: " if block.get("is_error") else ""
            output = failed + block["content"]
            call = block["tool_use_id"]
            found.append({"type": "function_call_output", "call_id": call, "output": output})
    return found


def sent(request: LlmRequest) -> dict[str, Any]:
    """The request as `llm_calls` keeps it: what was sent, without the encrypted reasoning."""
    return payload(replace(request, messages=without_reasoning(request.messages)))


def without_reasoning(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Messages as they count against the input budget. Encrypted reasoning is mostly padding."""

    def lean(block: object) -> object:
        if not isinstance(block, dict) or block.get("type") != ITEMS:
            return block
        kept = [{k: v for k, v in i.items() if k != "encrypted_content"} for i in block["items"]]
        return block | {"items": kept}

    return [
        message
        if isinstance(message["content"], str)
        else message | {"content": [lean(block) for block in message["content"]]}
        for message in messages
    ]


def payload(request: LlmRequest) -> dict[str, Any]:
    body: dict[str, Any] = {
        "model": request.model,
        "instructions": request.system,
        "input": [item for message in request.messages for item in _items(message)],
        "max_output_tokens": request.max_tokens,
        "store": False,
    }
    if _REASONS.match(request.model):
        body["reasoning"] = {"effort": request.effort}
        body["include"] = ["reasoning.encrypted_content"]
    if request.tools:
        body["tools"] = [
            {
                "type": "function",
                "name": tool["name"],
                "description": tool["description"],
                "parameters": tool["input_schema"],
                "strict": True,
            }
            for tool in request.tools
        ]
        body["tool_choice"] = "auto" if request.allow_tools else "none"
    return body


def _call(item: dict[str, Any]) -> dict[str, Any]:
    try:
        values = json.loads(item["arguments"])
    except ValueError:
        values = None  # the tool rejects it and the model can try again
    return {"type": "tool_use", "id": item["call_id"], "name": item["name"], "input": values}


def _result(data: dict[str, Any], request_id: str | None) -> tuple[str, LlmResult]:
    """The text and the result of a finished response. Raises on a shape we don't know."""
    status = data["status"]
    if status not in ("completed", "incomplete"):
        raise ValueError(status)
    texts: list[str] = []
    calls: list[dict[str, Any]] = []
    refused = False
    for item in data["output"]:
        if item["type"] == "function_call":
            calls.append(_call(item))
        elif item["type"] == "message":
            for part in item["content"]:
                if part["type"] == "output_text":
                    texts.append(part["text"])
                refused = refused or part["type"] == "refusal"
    if status == "incomplete":
        reason = (data.get("incomplete_details") or {}).get("reason")
        refused = refused or reason == "content_filter"
        stop = "max_tokens"
    else:
        stop = "tool_use" if calls else "end_turn"
    text = "".join(texts)
    usage = data["usage"]
    cached = (usage.get("input_tokens_details") or {}).get("cached_tokens") or 0
    return text, LlmResult(
        stop_reason="refusal" if refused else stop,
        served_model=_safe(data.get("model")),
        provider_request_id=request_id,
        usage=Usage(
            # Cached tokens are counted apart, as they are for Anthropic.
            input_tokens=int(usage["input_tokens"]) - int(cached),
            output_tokens=int(usage["output_tokens"]),
            cache_read_input_tokens=int(cached),
        ),
        content=({"type": ITEMS, "items": data["output"]}, *calls),
    )


def _failure(response: httpx2.Response) -> ProviderError:
    """Keeps OpenAI's short error code, such as `model_not_found`, and never its message."""
    status = response.status_code
    try:
        code = _safe(response.json()["error"]["code"])
    except ValueError, KeyError, TypeError:
        code = None
    if status == 429 and code != _NO_CREDIT:
        kind = ProviderErrorKind.RATE_LIMITED
    else:
        kind = _KINDS.get(
            status, ProviderErrorKind.UNAVAILABLE if status >= 500 else ProviderErrorKind.REJECTED
        )
    return ProviderError(kind, code or f"http_{status}")


def _asked_wait(response: httpx2.Response) -> float | None:
    """How long OpenAI asks us to wait, in seconds. It says so when a token limit is hit."""
    for header, scale in (("retry-after-ms", 1000), ("retry-after", 1)):
        try:
            wait = float(response.headers[header]) / scale
        except KeyError, ValueError:
            continue
        if 0 < wait < 3600:
            return wait
    return None


class OpenAIChatClient:
    """One Responses call per request. Retries 429 and 5xx, waiting as long as OpenAI asks."""

    def __init__(
        self,
        key: str,
        *,
        max_retries: int = 2,
        backoff_s: float = 1.0,
        transport: httpx2.AsyncBaseTransport | None = None,  # tests: mock transport
    ) -> None:
        self._key = key
        self._max_retries = max_retries
        self._backoff_s = backoff_s
        self._transport = transport

    async def stream(self, request: LlmRequest) -> AsyncIterator[LlmEvent]:
        response = await self._send(request)
        try:
            text, result = _result(response.json(), _safe(response.headers.get("x-request-id")))
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            raise ProviderError(ProviderErrorKind.UNAVAILABLE, type(exc).__name__) from None
        if text:
            yield TextDelta(text)
        yield Final(result)

    async def _send(self, request: LlmRequest) -> httpx2.Response:
        body = payload(request)
        error = ProviderError(ProviderErrorKind.UNAVAILABLE, "no attempt")
        wait: float | None = None
        async with httpx2.AsyncClient(
            timeout=request.timeout_s, trust_env=False, transport=self._transport
        ) as client:
            for attempt in range(self._max_retries + 1):
                if attempt:
                    pause = wait or self._backoff_s * 2 ** (attempt - 1)
                    if pause >= request.timeout_s:
                        break  # the reply would time out first, so say what is wrong now
                    # ChatRun's deadline covers the pauses and the calls together.
                    await asyncio.sleep(pause)
                wait = None
                try:
                    response = await client.post(
                        URL, headers={"Authorization": "Bearer " + self._key}, json=body
                    )
                except httpx2.TimeoutException as exc:
                    raise ProviderError(ProviderErrorKind.TIMEOUT, type(exc).__name__) from None
                except httpx2.HTTPError as exc:
                    error = ProviderError(ProviderErrorKind.CONNECTION, type(exc).__name__)
                    continue
                if response.is_success:
                    return response
                error, wait = _failure(response), _asked_wait(response)
                if error.kind not in (
                    ProviderErrorKind.RATE_LIMITED,
                    ProviderErrorKind.UNAVAILABLE,
                ):
                    break
        raise error
