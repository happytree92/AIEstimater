"""One chat reply that may use tools: ask the model, run its tools, repeat, show the quote.

The model writes the words. The quote under them is drawn from stored data by the app
(DEVELOPER_PLAN §3.2, §7.3, ADR-0039). Each provider call writes its own `llm_calls` row.
"""

import asyncio
import json
import re
import time
from collections.abc import AsyncIterator
from dataclasses import replace
from itertools import pairwise
from typing import Any

from estimator.api.chat_completions import ChatRun
from estimator.api.errors import OpenAIError
from estimator.observability.llm_calls import CallStatus
from estimator.observability.logging import get_logger
from estimator.orchestrator.llm import ProviderError, ProviderErrorKind, Usage
from estimator.orchestrator.numbers_guard import PLACEHOLDER, NumbersGuard, scrub
from estimator.tools.quote import Toolbox
from estimator.tools.render import no_imitations
from estimator.tools.stated import CURRENCY

log = get_logger(__name__)


_NUMBER = r"\d+(?:,\d{3})*(?:\.\d+)?"
# "14 hours", "12-14 hours", "14 labour hours", "12 to 14 hrs"
_HOURS = re.compile(
    rf"(?<![\w.,])(?:{_NUMBER}\s*(?:-|\u2013|to|or)\s*)?{_NUMBER}"
    r"[ \t-]*(?:(?!(?:per|an|a)\b)[a-z]+[ \t-]+){0,2}(?:hours?|hrs?|h)\b",
    re.I,
)
_EACH = re.compile(_NUMBER)
_TOKEN = re.compile(r"[^\s|*_`()\[\]{}\":,;\u201c\u201d]+")
_MASK = 0xE000  # private-use characters stand in for text that must survive the guard


def _words(text: str) -> list[str]:
    found = (word.strip(".!?'").casefold() for word in _TOKEN.findall(text))
    return [word for word in found if word]


def _is_year(word: str) -> bool:
    return re.fullmatch(r"(?:19|20)\d\d", word) is not None


class QuoteRun(ChatRun):
    def __init__(self, **values: Any) -> None:
        super().__init__(**values)
        self._http = values["request"]
        self._said = [m["content"] for m in self.llm_request.messages if m["role"] == "user"]
        self._tools = Toolbox(self.services.sessions, self.conversation_ref, self._said)
        self._usage = Usage(0, 0, 0, 0)
        self.steps = 0
        if self._too_long(self.llm_request.messages):
            raise OpenAIError(
                400,
                "This chat is too long. Start a new chat. Your quote is saved in the workspace.",
                param="messages",
                code="context_length_exceeded",
            )

    def guard(self) -> NumbersGuard | None:
        return None

    def content(self) -> str:
        return self.text

    def _too_long(self, messages: list[dict[str, Any]]) -> bool:
        """Whether a request would pass the budget. Bytes never undercount tokens."""
        params = replace(self.llm_request, messages=messages).provider_params()
        size = len(json.dumps(params, ensure_ascii=False).encode())
        return size > self.profile.spec.limits.max_input_tokens

    def _filter(self, text: str) -> str:
        """Remove amounts and hours the model wrote, and anything posing as the quote.

        In text about money every number goes. Only three things stay: part numbers from the
        records or the user, a model year before the word that followed it there, and hours
        that the user or the records gave. The quote shows amounts, the model never does.
        """
        known = [_words(source) for source in (*self._said, *self._tools.results)]
        names = {word for words in known for word in words if re.search(r"[a-z]", word)}
        years = {pair for words in known for pair in pairwise(words) if _is_year(pair[0])}
        hours = self._tools.hours | {
            found
            for said in self._said
            for match in _HOURS.finditer(said)
            for found in _EACH.findall(match[0])
        }
        kept: list[str] = []

        def keep(value: str) -> str:
            kept.append(value)
            return chr(_MASK + len(kept) - 1)

        def hour(match: re.Match[str]) -> str:
            signed = set(CURRENCY) & set(match.string[: match.start()].rstrip()[-1:])
            given = not signed and all(n in hours for n in _EACH.findall(match[0]))
            return keep(match[0]) if given else PLACEHOLDER

        def name(match: re.Match[str]) -> str:
            word = match[0].strip(".!?'").casefold()
            following = _TOKEN.search(text, match.end())
            pair = (word, (following[0] if following else "").strip(".!?'").casefold())
            coded = re.search(r"[a-z]", word) and re.search(r"\d", word) and word in names
            signed = set(CURRENCY) & set(match[0] + text[: match.start()].rstrip()[-1:])
            return keep(match[0]) if (coded or pair in years) and not signed else match[0]

        text = _HOURS.sub(hour, no_imitations(text))
        self.numbers_removed += text.count(PLACEHOLDER)
        text, removed = scrub(_TOKEN.sub(name, text))
        self.numbers_removed += removed
        for index, value in enumerate(kept):
            text = text.replace(chr(_MASK + index), value)
        return text.replace(PLACEHOLDER, "(see the quote)").strip()

    async def text_deltas(self) -> AsyncIterator[str]:
        shown = False
        try:
            async for text in self._converse():
                piece = ("\n\n" if shown else "") + text
                shown = True
                self.parts.append(piece)
                yield piece
        except ProviderError:
            # Anything already changed is saved, so show it before reporting the failure.
            if block := await self._tools.quote_block():
                yield ("\n\n" if shown else "") + block
            raise
        if block := await self._tools.quote_block():
            piece = ("\n\n" if shown else "") + block
            self.parts.append(piece)
            yield piece
        elif not shown and not self.refused:
            yield "I could not finish that. Please try again."

    async def _converse(self) -> AsyncIterator[str]:
        deadline = self._t0 + self.llm_request.timeout_s
        messages = list(self.llm_request.messages)
        if quote := await self._tools.current():
            # Earlier tool results are not in the chat history, so the model needs the line IDs.
            note = f"\n\n[From the app, not the user. The current quote: {quote}]"
            messages[-1] = {**messages[-1], "content": messages[-1]["content"] + note}
        while True:
            remaining = deadline - time.perf_counter()
            if remaining <= 0:
                raise ProviderError(ProviderErrorKind.TIMEOUT, "request_timeout_s")
            more = self.steps < self.profile.spec.limits.max_tool_iterations and not (
                self.steps and self._too_long(messages)
            )
            step = ChatRun(
                request=self._http,
                body=self.body,
                profile=self.profile,
                llm_request=replace(
                    self.llm_request, messages=messages, timeout_s=remaining, allow_tools=more
                ),
                services=self.services,
            )
            self.steps += 1
            text = ""
            try:
                async for _ in step.text_deltas():
                    pass
                before = self.numbers_removed
                text = self._filter(step.text).strip()
                step.numbers_removed = self.numbers_removed - before
            except ProviderError as exc:
                step.fail(exc)
                raise
            except Exception as exc:
                step.fail_unexpected(exc)
                raise
            except BaseException:
                step.status = CallStatus.CANCELLED
                raise
            finally:
                await asyncio.shield(step.record())
            self.result = step.result
            self._add(step)
            if text:
                yield text
            result = step.result
            # Calls in a reply that stopped for any other reason may be incomplete.
            if result is None or result.stop_reason != "tool_use" or not more:
                return
            answers = []
            for call in result.tool_calls:
                output, failed = await self._tools.run(str(call["name"]), call["input"])
                answers.append(
                    {"type": "tool_result", "tool_use_id": call["id"], "content": output}
                    | ({"is_error": True} if failed else {})
                )
                log.info("chat_tool", tool=call["name"], failed=failed, request_id=self.request_id)
            messages = [
                *messages,
                {"role": "assistant", "content": list(result.content)},
                {"role": "user", "content": answers},
            ]

    def _add(self, step: ChatRun) -> None:
        if step.result is None:
            return
        old, new = self._usage, step.result.usage

        def total(name: str) -> int:
            return (getattr(old, name) or 0) + (getattr(new, name) or 0)

        self._usage = Usage(
            total("input_tokens"),
            total("output_tokens"),
            total("cache_read_input_tokens"),
            total("cache_creation_input_tokens"),
        )
        # The reply as a whole reports the sum. Each step's row keeps its own counts.
        self.result = replace(step.result, usage=self._usage)

    async def record(self) -> None:
        """The steps are recorded one by one. This adds a summary line to the log."""
        if self._recorded:
            return
        self._recorded = True
        log.info(
            "chat_quote",
            request_id=self.request_id,
            profile_id=self.profile.id,
            status=self.status.value,
            steps=self.steps,
            latency_ms=self._elapsed_ms(),
            error_type=self.error_type,
            numbers_removed=self.numbers_removed,
        )
