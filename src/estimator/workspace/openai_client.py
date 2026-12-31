"""Responses API adapter for public technical research, in the workspace and in the chat."""

import re
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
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


@dataclass(frozen=True)
class CitedSearch(LlmRequest):
    """A search whose answer is strict JSON, with every page that it read as its sources.

    A JSON answer often has no citations of its own, so the search calls are asked for theirs.
    Field names were checked against the official `openai` 3.74.1 types (ADR-0047).
    """

    answer_format: dict[str, Any] = field(default_factory=dict)


def _pages(call: dict[str, Any]) -> list[str]:
    """The addresses that one web search call found or opened."""
    action = call.get("action")
    if not isinstance(action, dict) or call.get("status") == "failed":
        return []
    if action.get("type") == "search":
        found = [one.get("url") for one in action.get("sources") or () if isinstance(one, dict)]
    else:
        found = [action.get("url")] if action.get("type") in ("open_page", "find_in_page") else []
    return [url for url in found if isinstance(url, str)]


class OpenAIClient:
    def __init__(self, key: str) -> None:
        self._key = key

    async def stream(self, request: LlmRequest) -> AsyncIterator[LlmEvent]:
        payload: dict[str, Any] = {
            "model": request.model,
            "instructions": request.system,
            "input": request.messages,
            "store": False,
            "max_output_tokens": request.max_tokens,
        }
        if request.research:
            payload.update(tools=[{"type": "web_search"}], max_tool_calls=3)
        if isinstance(request, CitedSearch):
            payload.update(
                include=["web_search_call.action.sources"], text={"format": request.answer_format}
            )
        try:
            async with httpx2.AsyncClient(timeout=request.timeout_s, trust_env=False) as client:
                response = await client.post(
                    "https://api.openai.com/v1/responses",
                    headers={"Authorization": "Bearer " + self._key},
                    json=payload,
                )
                response.raise_for_status()
                data = response.json()
            if data["status"] not in ("completed", "incomplete"):
                raise ValueError
            sources: list[str] = []
            served = data.get("model")
            if not isinstance(served, str) or not re.fullmatch(r"[a-zA-Z0-9._-]{1,120}", served):
                served = None
            searches = 0
            for output in data["output"]:
                if output["type"] == "web_search_call":
                    searches += 1
                    if isinstance(request, CitedSearch):
                        sources += _pages(output)
                if output["type"] != "message":
                    continue
                for block in output["content"]:
                    if block["type"] != "output_text" or not isinstance(block["text"], str):
                        raise ValueError
                    yield TextDelta(block["text"])
                    for annotation in block.get("annotations", []):
                        if annotation["type"] == "url_citation" and isinstance(
                            annotation["url"], str
                        ):
                            sources.append(annotation["url"])
            usage = data["usage"]
            yield Final(
                LlmResult(
                    "end_turn" if data["status"] == "completed" else "incomplete",
                    served,
                    None,
                    Usage(int(usage["input_tokens"]), int(usage["output_tokens"])),
                    tuple(sources),
                    searches,
                )
            )
        except httpx2.TimeoutException:
            raise TimeoutError from None
        except httpx2.HTTPStatusError as exc:
            code = exc.response.status_code
            kind = {
                401: ProviderErrorKind.AUTH,
                403: ProviderErrorKind.AUTH,
                429: ProviderErrorKind.RATE_LIMITED,
            }.get(code, ProviderErrorKind.REJECTED if code < 500 else ProviderErrorKind.UNAVAILABLE)
            raise ProviderError(kind, "http") from None
        except (httpx2.HTTPError, ValueError, KeyError, TypeError, AttributeError) as exc:
            raise ProviderError(ProviderErrorKind.UNAVAILABLE, type(exc).__name__) from None
