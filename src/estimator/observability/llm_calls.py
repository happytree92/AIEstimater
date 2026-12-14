"""Recording every model call in `llm_calls` (DEVELOPER_PLAN §3.2 step 7, §7.8)."""

from dataclasses import asdict, dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any, Protocol

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from estimator.db.models import LlmCall
from estimator.observability.logging import get_logger

log = get_logger(__name__)


class CallPurpose(StrEnum):
    DRAFT = "draft"
    CHAT = "chat"  # /v1/chat/completions (M1). Later: extraction (M4), eval (M6).


class CallStatus(StrEnum):
    OK = "ok"
    REFUSAL = "refusal"  # the model or its safety classifiers declined
    ERROR = "error"  # provider or network error after retries
    TIMEOUT = "timeout"  # profile limits.request_timeout_s exceeded
    CANCELLED = "cancelled"  # the client disconnected mid-stream


@dataclass(frozen=True, kw_only=True)
class LlmCallRecord:
    """Everything recorded about one provider call."""

    started_at: datetime
    purpose: CallPurpose
    request_id: str | None
    profile_id: str
    profile_version: int
    profile_hash: str
    model_id: str
    stream: bool
    status: CallStatus
    latency_ms: int
    request: dict[str, Any]
    response: dict[str, Any] | None = None
    served_model: str | None = None
    provider_request_id: str | None = None
    user_ref: str | None = None
    conversation_ref: str | None = None
    stop_reason: str | None = None
    error_type: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    cache_read_input_tokens: int | None = None
    cache_creation_input_tokens: int | None = None
    ttft_ms: int | None = None


class LlmCallRecorder(Protocol):
    async def record(self, call: LlmCallRecord) -> None: ...


class SqlLlmCallRecorder:
    """Writes one `llm_calls` row per call.

    A failed write is logged and swallowed: the user has already received the answer,
    and failing the request afterwards would not bring the row back.
    """

    def __init__(self, sessionmaker: async_sessionmaker[AsyncSession]) -> None:
        self._sessionmaker = sessionmaker

    async def record(self, call: LlmCallRecord) -> None:
        values = asdict(call)
        values["ts"] = values.pop("started_at")
        try:
            async with self._sessionmaker() as session, session.begin():
                session.add(LlmCall(**values))
        except (SQLAlchemyError, OSError) as exc:
            log.error(
                "llm_call_record_failed",
                error=type(exc).__name__,
                profile_id=call.profile_id,
                request_id=call.request_id,
            )
