"""Turning an OpenAI-style chat request into a provider request (DEVELOPER_PLAN §7.1).

The server owns the system prompt, tools, model and sampling. From the client we
keep only the text of user and assistant turns. Everything else Open WebUI may send
(system messages, `tools`, `tool_calls`, `role: "tool"` results, temperature,
max_tokens, images, ...) is dropped. See docs/open-webui.md for what it sends.
"""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from estimator.orchestrator.llm import LlmRequest
from estimator.orchestrator.profiles import Profile, RefusalFallback
from estimator.tools.quote import SCHEMAS
from estimator.tools.render import hide_quotes


class ChatMessage(BaseModel):
    model_config = ConfigDict(extra="ignore")

    role: str
    content: str | list[dict[str, Any]] | None = None


class StreamOptions(BaseModel):
    model_config = ConfigDict(extra="ignore")

    include_usage: bool = False


class ChatCompletionRequest(BaseModel):
    """The subset of the OpenAI request we read. Unknown fields are ignored."""

    model_config = ConfigDict(extra="ignore")

    model: str = Field(min_length=1)
    messages: list[ChatMessage] = Field(min_length=1)
    stream: bool = False
    stream_options: StreamOptions | None = None


class NoUserMessageError(ValueError):
    """Nothing the user wrote is left after dropping what the server owns."""


def _text_of(content: str | list[dict[str, Any]] | None) -> str:
    if content is None:
        return ""
    if isinstance(content, str):
        return content.strip()
    parts = [
        part["text"]
        for part in content
        if part.get("type") == "text" and isinstance(part.get("text"), str)
    ]
    return "\n".join(parts).strip()


def to_provider_messages(messages: list[ChatMessage]) -> list[dict[str, str]]:
    """Keep user/assistant text, merge same-role runs, start and end with the user."""
    kept: list[dict[str, str]] = []
    for message in messages:
        if message.role not in ("user", "assistant"):
            continue  # system, developer, tool, function: the server owns these
        # Quotes shown earlier hold the shop's prices, which the model must not see.
        text = hide_quotes(_text_of(message.content), by_user=message.role == "user")
        if not text:
            continue  # e.g. an assistant turn that only carried tool_calls
        if kept and kept[-1]["role"] == message.role:
            kept[-1]["content"] += "\n\n" + text
        else:
            kept.append({"role": message.role, "content": text})
    # The first turn must be the user's, and these models reject an assistant prefill.
    while kept and kept[0]["role"] != "user":
        kept.pop(0)
    while kept and kept[-1]["role"] != "user":
        kept.pop()
    if not kept:
        raise NoUserMessageError("the request contains no user message with text")
    return kept


def last_exchange(messages: list[ChatMessage]) -> tuple[str, str]:
    """What the user wrote last, and the reply they had on screen then, with the quote in it.

    A reply that failed before it said anything doesn't count. If a reply comes after the user's
    words ("Continue response"), those words were not about what is on screen now.
    """
    turns = [(message.role, _text_of(message.content)) for message in messages]
    turns = [turn for turn in turns if turn[1] and turn[0] in ("user", "assistant")]
    last = next((at for at in reversed(range(len(turns))) if turns[at][0] == "user"), None)
    if last is None or last != len(turns) - 1:
        return "", ""
    before = (text for role, text in reversed(turns[:last]) if role == "assistant")
    return next(before, ""), turns[last][1]


def build_request(profile: Profile, messages: list[ChatMessage]) -> LlmRequest:
    spec = profile.spec
    return LlmRequest(
        model=spec.model,
        system=profile.system_prompt_text,
        messages=to_provider_messages(messages),
        max_tokens=spec.max_tokens,
        effort=spec.effort.value,
        refusal_fallback=spec.refusal_fallback is RefusalFallback.DEFAULT,
        timeout_s=spec.limits.request_timeout_s,
        tools=tuple(SCHEMAS[name] for name in spec.tools),
    )
