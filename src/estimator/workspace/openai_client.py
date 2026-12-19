"""Responses API adapter used only for explicitly enabled public technical research."""

import re
from collections.abc import AsyncIterator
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
