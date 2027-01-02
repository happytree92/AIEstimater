"""One web search for the chat: ask the provider, and record the call (ADR-0047).

The text that goes out is written only to `llm_calls`, never to the log.
"""

import asyncio
import hashlib
import time
from datetime import UTC, datetime

from estimator.api.services import Services
from estimator.observability.llm_calls import CallPurpose, CallStatus, LlmCallRecord
from estimator.observability.logging import get_logger
from estimator.orchestrator.llm import (
    LlmResult,
    ProviderError,
    ProviderErrorKind,
    TextDelta,
)
from estimator.orchestrator.profiles import Profile
from estimator.tools.look_up import FORMAT, SYSTEM, Finding, read_findings
from estimator.tools.searches import SECONDS
from estimator.workspace.openai_client import CitedSearch

log = get_logger(__name__)

_MOST_TOKENS = 8000  # with the model's own thinking


class WebSearch:
    def __init__(
        self,
        services: Services,
        profile: Profile,
        model: str,
        *,
        request_id: str | None,
        user_ref: str | None,
        conversation_ref: str | None,
    ) -> None:
        self._services, self._profile, self._model = services, profile, model
        self.sites: tuple[str, ...] = ()  # where to look first, from Administration
        self._request_id, self._user_ref, self._chat = request_id, user_ref, conversation_ref

    async def __call__(self, searched: str) -> tuple[Finding, ...] | None:
        """What the search found, or None if it failed for any reason."""
        client = self._services.openai
        if client is None:
            return None
        spec = self._profile.spec
        first = f"\n\nLook first on these sites: {', '.join(self.sites)}." if self.sites else ""
        request = CitedSearch(
            model=self._model,
            system=SYSTEM + first,
            messages=[{"role": "user", "content": searched}],
            max_tokens=min(_MOST_TOKENS, spec.max_tokens),
            effort=spec.effort.value,
            refusal_fallback=False,
            timeout_s=SECONDS,
            research=True,
            answer_format=FORMAT,
        )
        started, before = datetime.now(UTC), time.monotonic()
        status, error = CallStatus.CANCELLED, None
        text, result = "", None
        try:
            async with asyncio.timeout(SECONDS):
                async for event in client.stream(request):
                    if isinstance(event, TextDelta):
                        text += event.text
                    else:
                        result = event.result
            status, error = CallStatus.ERROR, "incomplete"
            if result is None or result.stop_reason != "end_turn":
                return None
            error = "invalid_json"
            found = read_findings(text, result.sources)
            status, error = CallStatus.OK, None
            return found
        except TimeoutError:
            status, error = CallStatus.TIMEOUT, "timeout"
        except ProviderError as exc:
            late = exc.kind is ProviderErrorKind.TIMEOUT
            status = CallStatus.TIMEOUT if late else CallStatus.ERROR
            error = f"provider_{exc.kind.value}"
        except Exception as exc:  # whatever it is, the quote goes on
            status, error = CallStatus.ERROR, error or type(exc).__name__
        finally:
            took = int((time.monotonic() - before) * 1000)
            await asyncio.shield(self._record(request, started, status, error, text, result, took))
        return None

    async def _record(
        self,
        request: CitedSearch,
        started: datetime,
        status: CallStatus,
        error: str | None,
        text: str,
        result: LlmResult | None,
        took: int,
    ) -> None:
        spec, usage = self._profile.spec, result.usage if result else None
        log.info(
            "chat_look_up",
            request_id=self._request_id,
            status=status.value,
            error_type=error,
            search_calls=result.search_calls if result else None,
            latency_ms=took,
        )
        await self._services.recorder.record(
            LlmCallRecord(
                request_id=self._request_id,
                user_ref=self._user_ref,
                conversation_ref=self._chat,
                started_at=started,
                purpose=CallPurpose.DRAFT,  # Administration counts its tokens with the assistant's
                profile_id=spec.id,
                profile_version=spec.version,
                profile_hash=hashlib.sha256((self._profile.sha256 + SYSTEM).encode()).hexdigest(),
                model_id=request.model,
                served_model=result.served_model if result else None,
                stream=False,
                status=status,
                stop_reason=result.stop_reason if result else None,
                error_type=error,
                latency_ms=took,
                input_tokens=usage.input_tokens if usage else None,
                output_tokens=usage.output_tokens if usage else None,
                request={
                    "research": True,
                    "system": request.system,
                    "messages": request.messages,
                    "max_tokens": request.max_tokens,
                    "timeout_s": request.timeout_s,
                },
                response={
                    "text": text,
                    "sources": list(result.sources),
                    "search_calls": result.search_calls,
                }
                if result
                else None,
            )
        )
