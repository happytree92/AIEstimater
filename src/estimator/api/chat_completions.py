"""`POST /v1/chat/completions`: streaming (SSE) and non-streaming (DEVELOPER_PLAN §7.1).

The provider is always called in streaming mode. The first event is awaited before
the HTTP response starts, so failures before any output get a proper error status.
Failures after output has started are sent in the stream as an OpenAI-style `error`
object, followed by `[DONE]`. Every call, however it ends, writes one `llm_calls` row.
Amounts in the model's text are taken out before they reach the client (`tools.prose`); the
row keeps the model's own text and how many went.
"""

import asyncio
import json
import re
import time
import uuid
from collections.abc import AsyncGenerator, AsyncIterator, Sequence
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from sqlalchemy.exc import SQLAlchemyError

from estimator.api.auth import require_api_key
from estimator.api.errors import OpenAIError
from estimator.api.middleware import internal_error_body
from estimator.api.services import Services
from estimator.observability.llm_calls import CallPurpose, CallStatus, LlmCallRecord
from estimator.observability.logging import get_logger
from estimator.orchestrator import openai_llm, pasted
from estimator.orchestrator.chat import (
    ChatCompletionRequest,
    ChatMessage,
    NoUserMessageError,
    build_request,
    text_of,
    without_customer,
)
from estimator.orchestrator.llm import (
    LlmEvent,
    LlmRequest,
    LlmResult,
    ProviderError,
    ProviderErrorKind,
    TextDelta,
)
from estimator.orchestrator.profiles import Profile, ProfileRegistry
from estimator.orchestrator.replies import only_known_replies
from estimator.tools import prose, searches
from estimator.tools.private import Private

log = get_logger(__name__)
router = APIRouter(prefix="/v1", tags=["openai"], dependencies=[Depends(require_api_key)])

REFUSAL_NOTE = "The model declined to answer this request. Try rephrasing it."
FINISH_REASONS = {"end_turn": "stop", "stop_sequence": "stop", "max_tokens": "length"}
_SAFE_REF = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")
_ROUTE = "/v1/chat/completions"

_ERRORS: dict[ProviderErrorKind, tuple[int, str, str]] = {
    ProviderErrorKind.RATE_LIMITED: (
        429,
        "rate_limit_error",
        "The model provider is busy. Try again in a minute.",
    ),
    ProviderErrorKind.UNAVAILABLE: (
        502,
        "api_error",
        "The model provider is unavailable. Try again shortly.",
    ),
    ProviderErrorKind.CONNECTION: (
        502,
        "api_error",
        "The model provider could not be reached. Try again shortly.",
    ),
    ProviderErrorKind.TIMEOUT: (504, "api_error", "The model took too long to answer."),
    ProviderErrorKind.REJECTED: (
        502,
        "api_error",
        "The model provider rejected the request. Ask the administrator to check the logs.",
    ),
    ProviderErrorKind.AUTH: (
        502,
        "api_error",
        "The server's model provider credentials were rejected. Ask the administrator.",
    ),
}


def _provider_error(exc: ProviderError) -> OpenAIError:
    status, type_, message = _ERRORS[exc.kind]
    return OpenAIError(status, message, type_=type_, code=f"upstream_{exc.kind.value}")


def _safe_ref(value: str | None) -> str | None:
    return value if value is not None and _SAFE_REF.fullmatch(value) else None


class ChatRun:
    """One completion: consumes provider events under a deadline, then records it."""

    def __init__(
        self,
        *,
        request: Request,
        body: ChatCompletionRequest,
        profile: Profile,
        llm_request: LlmRequest,
        services: Services,
        private: Private,
    ) -> None:
        self.private = private  # the names and numbers that stay here
        self.body = body
        self.profile = profile
        self.llm_request = llm_request
        self.services = services
        self.request_id: str | None = getattr(request.state, "request_id", None)
        self.user_ref = _safe_ref(request.headers.get("x-openwebui-user-id"))
        self.conversation_ref = _safe_ref(request.headers.get("x-openwebui-chat-id"))
        self.started_at = datetime.now(UTC)
        self._t0 = time.perf_counter()
        self.parts: list[str] = []
        self.ttft_ms: int | None = None
        self.result: LlmResult | None = None
        self.status = CallStatus.OK
        self.error_type: str | None = None
        self.numbers_removed = 0
        self._recorded = False

    @property
    def text(self) -> str:
        return "".join(self.parts)

    def answer(self) -> str:
        """The whole reply as the user may see it: a title, tags or suggested replies."""
        asked = [message["content"] for message in self.llm_request.messages]
        text = only_known_replies(self.text, asked[-1])
        text, self.numbers_removed = prose.without_prices(text, prose.known(asked))
        return self.private.shown(text)

    @property
    def refused(self) -> bool:
        return self.result is not None and self.result.stop_reason == "refusal"

    @property
    def finish_reason(self) -> str:
        if self.refused:
            return "content_filter"
        stop = self.result.stop_reason if self.result else None
        return FINISH_REASONS.get(stop or "", "stop")

    async def text_deltas(self) -> AsyncIterator[str]:
        """What the client gets, in one piece, because a number is judged by the words after it."""
        try:
            await self.receive()
        except Exception:
            if self.parts:
                yield self.answer()
            raise
        text = self.answer()
        if self.parts or text:  # the fixed replies stand in for no answer at all
            yield text

    async def receive(self) -> None:
        """Collect the provider's text, enforcing `limits.request_timeout_s` over the whole call."""
        deadline = self._t0 + self.llm_request.timeout_s
        events = aiter(self.services.llm.stream(self.llm_request))
        while True:
            remaining = deadline - time.perf_counter()
            try:
                if remaining <= 0:
                    raise TimeoutError
                event: LlmEvent = await asyncio.wait_for(anext(events), remaining)
            except StopAsyncIteration:
                break
            except TimeoutError:
                raise ProviderError(ProviderErrorKind.TIMEOUT, "request_timeout_s") from None
            if isinstance(event, TextDelta):
                if self.ttft_ms is None:
                    self.ttft_ms = self._elapsed_ms()
                self.parts.append(event.text)
            else:
                self.result = event.result
        if self.result is None:
            raise ProviderError(ProviderErrorKind.UNAVAILABLE, "stream ended without a result")

    def fail(self, exc: ProviderError) -> None:
        self.status = (
            CallStatus.TIMEOUT if exc.kind is ProviderErrorKind.TIMEOUT else CallStatus.ERROR
        )
        self.error_type = exc.detail

    def fail_unexpected(self, exc: Exception) -> None:
        """A bug or an unclassified error: record the class name only, never the message."""
        self.status = CallStatus.ERROR
        self.error_type = type(exc).__name__

    def usage(self) -> dict[str, int]:
        usage = self.result.usage if self.result else None
        prompt = sum(
            value or 0
            for value in (
                usage.input_tokens if usage else None,
                usage.cache_read_input_tokens if usage else None,
                usage.cache_creation_input_tokens if usage else None,
            )
        )
        completion = (usage.output_tokens if usage else None) or 0
        return {
            "prompt_tokens": prompt,
            "completion_tokens": completion,
            "total_tokens": prompt + completion,
        }

    def _elapsed_ms(self) -> int:
        return int((time.perf_counter() - self._t0) * 1000)

    async def record(self) -> None:
        if self._recorded:
            return
        self._recorded = True
        if self.status is CallStatus.OK and self.refused:
            self.status = CallStatus.REFUSAL
        result = self.result
        usage = result.usage if result else None
        spec = self.profile.spec
        response: dict[str, Any] | None = None
        if result is not None or self.parts:
            response = {
                "text": self.text,
                "stop_reason": result.stop_reason if result else None,
                "served_model": result.served_model if result else None,
                "numbers_removed": self.numbers_removed,
            }
        call = LlmCallRecord(
            started_at=self.started_at,
            purpose=CallPurpose.CHAT,
            request_id=self.request_id,
            profile_id=self.profile.id,
            profile_version=spec.version,
            profile_hash=self.profile.sha256,
            model_id=self.llm_request.model,
            served_model=result.served_model if result else None,
            provider_request_id=result.provider_request_id if result else None,
            user_ref=self.user_ref,
            conversation_ref=self.conversation_ref,
            stream=self.body.stream,
            status=self.status,
            stop_reason=result.stop_reason if result else None,
            error_type=self.error_type,
            input_tokens=usage.input_tokens if usage else None,
            output_tokens=usage.output_tokens if usage else None,
            cache_read_input_tokens=usage.cache_read_input_tokens if usage else None,
            cache_creation_input_tokens=usage.cache_creation_input_tokens if usage else None,
            latency_ms=self._elapsed_ms(),
            ttft_ms=self.ttft_ms,
            request={
                **(
                    openai_llm.sent(self.llm_request)
                    if self.services.chat_model
                    else self.llm_request.provider_params()
                ),
                "timeout_s": self.llm_request.timeout_s,
            },
            response=response,
        )
        log.info(
            "chat_completion",
            # Explicit: a stream closed late can run this in another request's context.
            request_id=self.request_id,
            profile_id=self.profile.id,
            status=self.status.value,
            stream=self.body.stream,
            latency_ms=call.latency_ms,
            ttft_ms=self.ttft_ms,
            output_tokens=call.output_tokens,
            served_model=call.served_model,
            error_type=self.error_type,
            numbers_removed=self.numbers_removed,
        )
        await self.services.recorder.record(call)


def _chunk(run_id: str, created: int, model: str, delta: dict[str, str], finish: str | None) -> str:
    payload = {
        "id": run_id,
        "object": "chat.completion.chunk",
        "created": created,
        "model": model,
        "choices": [{"index": 0, "delta": delta, "finish_reason": finish}],
    }
    return f"data: {json.dumps(payload)}\n\n"


async def _sse(run: ChatRun, first: str | None, rest: AsyncIterator[str]) -> AsyncGenerator[str]:
    run_id = f"chatcmpl-{uuid.uuid4().hex}"
    created = int(time.time())
    model = run.body.model
    role_sent = False
    finished = False

    def content(text: str) -> str:
        """A content chunk; the first one also carries the role."""
        nonlocal role_sent
        delta = {"content": text} if role_sent else {"role": "assistant", "content": text}
        role_sent = True
        return _chunk(run_id, created, model, delta, None)

    def note(text: str) -> str:
        return content(f"\n\n{text}" if role_sent else text)

    try:
        if first:
            yield content(first)
        async for text in rest:
            yield content(text)
        if run.refused:
            yield note(REFUSAL_NOTE)
        yield _chunk(run_id, created, model, {}, run.finish_reason)
        options = run.body.stream_options
        if options is not None and options.include_usage:
            usage = {"id": run_id, "object": "chat.completion.chunk", "created": created}
            usage |= {"model": model, "choices": [], "usage": run.usage()}
            yield f"data: {json.dumps(usage)}\n\n"
        yield "data: [DONE]\n\n"
        finished = True
    except ProviderError as exc:
        run.fail(exc)
        yield f"data: {json.dumps(_provider_error(exc).body())}\n\n"
        yield "data: [DONE]\n\n"
        finished = True
    except Exception as exc:
        run.fail_unexpected(exc)
        # The crash report for errors after the response started; same fields as the
        # middleware's unhandled_error. Explicit request_id: see ChatRun.record.
        log.exception(
            "chat_stream_error",
            request_id=run.request_id,
            route=_ROUTE,
            status=200,
            duration_ms=run._elapsed_ms(),
            exc_type=type(exc).__name__,
            profile_id=run.profile.id,
        )
        yield f"data: {json.dumps(internal_error_body(run.request_id))}\n\n"
        yield "data: [DONE]\n\n"
        finished = True
    finally:
        # Closed before [DONE]: the client disconnected (task cancelled, or the
        # generator closed later by the event loop).
        if not finished and run.status is CallStatus.OK:
            run.status = CallStatus.CANCELLED
        await asyncio.shield(run.record())


async def _private(
    services: Services, chat: str | None, messages: Sequence[ChatMessage]
) -> Private:
    """What to keep from the AI company: names in the owner's words and on saved quotes."""
    said = [text_of(message.content) for message in messages if message.role == "user"]
    known: set[str] = set()
    if services.sessions is not None:
        try:
            async with services.sessions() as db:
                known = await searches.customers(db, chat) if chat else set()
                known |= await searches.customers_in(db, [text_of(m.content) for m in messages])
        except SQLAlchemyError as exc:
            log.error("customers_unavailable", error=type(exc).__name__)
    return await asyncio.to_thread(Private, said, known)


@router.post("/chat/completions")
async def chat_completions(body: ChatCompletionRequest, request: Request) -> Response:
    registry: ProfileRegistry = request.app.state.profiles
    services: Services = request.app.state.services
    profile = registry.get(body.model)
    if profile is not None:
        # Safe identifiers for the middleware's crash report (unhandled_error).
        request.state.log_context = {"profile_id": profile.id}
    if profile is None:
        raise OpenAIError(
            404, f"The model '{body.model}' does not exist.", param="model", code="model_not_found"
        )
    # Before anything is built or kept: carts and cart links stay out of it (ADR-0049). In a
    # thread, because a paste can be long.
    found = await asyncio.to_thread(pasted.find, body.messages) if profile.spec.tools else None
    hidden = await asyncio.to_thread(pasted.hide, body.messages)
    private = await _private(
        services, _safe_ref(request.headers.get("x-openwebui-chat-id")), hidden
    )
    hidden = await asyncio.to_thread(without_customer, hidden, private)
    body = body.model_copy(update={"messages": hidden})
    try:
        llm_request = build_request(profile, body.messages)
    except NoUserMessageError as exc:
        raise OpenAIError(400, str(exc), param="messages", code="invalid_request") from exc
    if services.chat_model:
        llm_request = replace(llm_request, model=services.chat_model, refusal_fallback=False)

    # Imported here because it builds on ChatRun.
    from estimator.api.quote_chat import QuoteRun

    run: ChatRun
    values: dict[str, Any] = {"request": request, "body": body, "profile": profile}
    values |= {"llm_request": llm_request, "services": services, "private": private}
    run = QuoteRun(pasted=found, **values) if profile.spec.tools else ChatRun(**values)
    deltas = run.text_deltas()
    try:
        first = await anext(deltas, None)
        content = first or ""
        if not body.stream:
            async for text in deltas:
                content += text
    except ProviderError as exc:
        run.fail(exc)
        await run.record()
        raise _provider_error(exc) from exc
    except asyncio.CancelledError:
        run.status = CallStatus.CANCELLED
        await asyncio.shield(run.record())
        raise
    except Exception as exc:
        # Record it, then let the request middleware log the traceback and return
        # its generic 500 with the request ID.
        run.fail_unexpected(exc)
        await run.record()
        raise

    if body.stream:
        return StreamingResponse(
            _sse(run, first, deltas),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    await run.record()
    if run.refused:
        content = f"{content}\n\n{REFUSAL_NOTE}" if content else REFUSAL_NOTE
        content = only_known_replies(content, llm_request.messages[-1]["content"])
    return JSONResponse(
        {
            "id": f"chatcmpl-{uuid.uuid4().hex}",
            "object": "chat.completion",
            "created": int(time.time()),
            "model": body.model,
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": content},
                    "finish_reason": run.finish_reason,
                }
            ],
            "usage": run.usage(),
        }
    )
