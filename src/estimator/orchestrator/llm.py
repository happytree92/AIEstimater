"""The only code that talks to the model provider (Anthropic Messages API).

Requests are built from the profile alone: model, system prompt, `max_tokens`,
`effort` and the refusal fallback. No sampling parameters are ever sent; the current
API version rejects them (ADR-0020). Every call streams from the provider, which
avoids HTTP timeouts on long answers. The non-streaming endpoint simply collects the
stream.
"""

from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Protocol

import anthropic

# Server-side refusal fallback (ADR-0020): beta header and the parameter value.
REFUSAL_FALLBACK_BETA = "server-side-fallback-2026-07-01"


@dataclass(frozen=True)
class LlmRequest:
    model: str
    system: str
    # [{"role": "user" | "assistant", "content": text, or content blocks in a tool loop}]
    messages: list[dict[str, Any]]
    max_tokens: int
    effort: str
    refusal_fallback: bool
    timeout_s: float
    research: bool = False
    tools: tuple[dict[str, Any], ...] = ()
    allow_tools: bool = True  # False asks for a final answer without any more tool calls

    def provider_params(self) -> dict[str, Any]:
        """Keyword arguments for `messages.stream`, also stored in `llm_calls`."""
        params: dict[str, Any] = {
            "model": self.model,
            "max_tokens": self.max_tokens,
            "system": self.system,
            "messages": self.messages,
            "output_config": {"effort": self.effort},
        }
        if self.tools:
            params["tools"] = list(self.tools)
            params["tool_choice"] = {"type": "auto" if self.allow_tools else "none"}
            # Each step of the loop repeats everything before it.
            params["cache_control"] = {"type": "ephemeral"}
        if self.research:
            params["tools"] = [{"type": "web_search_20250305", "name": "web_search", "max_uses": 3}]
        if self.refusal_fallback:
            params["betas"] = [REFUSAL_FALLBACK_BETA]
            params["fallbacks"] = "default"
        return params


@dataclass(frozen=True)
class Usage:
    input_tokens: int | None = None
    output_tokens: int | None = None
    cache_read_input_tokens: int | None = None
    cache_creation_input_tokens: int | None = None


@dataclass(frozen=True)
class LlmResult:
    stop_reason: str | None
    served_model: str | None
    provider_request_id: str | None
    usage: Usage = field(default_factory=Usage)
    sources: tuple[str, ...] = ()
    search_calls: int | None = None
    # The whole reply as content blocks, to send back unchanged with tool results.
    content: tuple[dict[str, Any], ...] = ()

    @property
    def tool_calls(self) -> list[dict[str, Any]]:
        return [block for block in self.content if block.get("type") == "tool_use"]


@dataclass(frozen=True)
class TextDelta:
    text: str


@dataclass(frozen=True)
class Final:
    result: LlmResult


LlmEvent = TextDelta | Final


class ProviderErrorKind(StrEnum):
    RATE_LIMITED = "rate_limited"  # 429 after the SDK's retries
    UNAVAILABLE = "unavailable"  # 5xx / overloaded after retries
    TIMEOUT = "timeout"
    CONNECTION = "connection"
    REJECTED = "rejected"  # 400/404/413/422: the request was not acceptable
    AUTH = "auth"  # 401/403: our provider key is wrong or lacks access


class ProviderError(Exception):
    """A provider failure, already retried by the SDK where retrying helps."""

    def __init__(self, kind: ProviderErrorKind, detail: str) -> None:
        super().__init__(f"{kind}: {detail}")
        self.kind = kind
        self.detail = detail  # an exception class name, never response or prompt text


class LlmClient(Protocol):
    def stream(self, request: LlmRequest) -> AsyncIterator[LlmEvent]:
        """Yield text deltas, then exactly one Final. Raises ProviderError."""
        ...


def _classify(exc: anthropic.AnthropicError) -> ProviderError:
    name = type(exc).__name__
    # Most specific first (shared/error-codes: catch a chain, not one broad class).
    if isinstance(exc, anthropic.APITimeoutError):
        return ProviderError(ProviderErrorKind.TIMEOUT, name)
    if isinstance(exc, anthropic.APIConnectionError):
        return ProviderError(ProviderErrorKind.CONNECTION, name)
    if isinstance(exc, anthropic.RateLimitError):
        return ProviderError(ProviderErrorKind.RATE_LIMITED, name)
    if isinstance(exc, anthropic.AuthenticationError | anthropic.PermissionDeniedError):
        return ProviderError(ProviderErrorKind.AUTH, name)
    if isinstance(exc, anthropic.APIStatusError) and exc.status_code >= 500:
        return ProviderError(ProviderErrorKind.UNAVAILABLE, name)
    if isinstance(exc, anthropic.APIStatusError) and exc.status_code < 500:
        return ProviderError(ProviderErrorKind.REJECTED, name)
    return ProviderError(ProviderErrorKind.UNAVAILABLE, name)


class AnthropicLlmClient:
    """Streams one Messages API call. The SDK retries 429/5xx with backoff (§7.3)."""

    def __init__(
        self,
        api_key: str,
        *,
        max_retries: int = 2,
        http_client: anthropic.DefaultAsyncHttpxClient | None = None,  # tests: mock transport
    ) -> None:
        self._client = anthropic.AsyncAnthropic(
            api_key=api_key, max_retries=max_retries, http_client=http_client
        )

    async def stream(self, request: LlmRequest) -> AsyncIterator[LlmEvent]:
        try:
            async with self._client.beta.messages.stream(
                **request.provider_params(), timeout=request.timeout_s
            ) as stream:
                async for text in stream.text_stream:
                    if text:
                        yield TextDelta(text)
                message = await stream.get_final_message()
                request_id = stream.request_id
        except anthropic.AnthropicError as exc:
            raise _classify(exc) from exc
        usage = message.usage
        sources: dict[str, None] = {}
        if request.research:
            for block in message.content:
                if block.type == "web_search_tool_result" and isinstance(block.content, list):
                    for result in block.content:
                        if result.url.startswith("https://"):
                            sources[result.url] = None
        yield Final(
            LlmResult(
                stop_reason=message.stop_reason,
                sources=tuple(sources),
                content=tuple(block.to_dict(mode="json") for block in message.content)
                if request.tools
                else (),
                served_model=message.model,
                provider_request_id=request_id,
                usage=Usage(
                    input_tokens=usage.input_tokens,
                    output_tokens=usage.output_tokens,
                    cache_read_input_tokens=usage.cache_read_input_tokens,
                    cache_creation_input_tokens=usage.cache_creation_input_tokens,
                ),
            )
        )
