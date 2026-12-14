"""External services the API depends on, built once per process.

Production builds them from settings; tests pass fakes to `create_app`.
"""

from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from estimator.api.health import ReadinessCheck
from estimator.db.session import Database
from estimator.observability.llm_calls import LlmCallRecorder, SqlLlmCallRecorder
from estimator.orchestrator.llm import AnthropicLlmClient, LlmClient, LlmEvent, LlmRequest
from estimator.settings import Settings


@dataclass
class Services:
    recorder: LlmCallRecorder
    llm: LlmClient
    readiness_checks: dict[str, ReadinessCheck] = field(default_factory=dict)
    close: Callable[[], Awaitable[None]] | None = None
    sessions: async_sessionmaker[AsyncSession] | None = None
    openai: LlmClient | None = None


class DisabledClient:
    def stream(self, request: LlmRequest) -> AsyncIterator[LlmEvent]:
        raise RuntimeError("Provider access is disabled")


def build_services(settings: Settings) -> Services:
    from estimator.workspace.openai_client import OpenAIClient

    database = Database(settings.database_url.get_secret_value())
    return Services(
        openai=OpenAIClient(settings.openai_key.get_secret_value())
        if settings.openai_key and not settings.local_only
        else None,
        recorder=SqlLlmCallRecorder(database.sessionmaker),
        llm=(
            DisabledClient()
            if settings.local_only or settings.anthropic_api_key is None
            else AnthropicLlmClient(settings.anthropic_api_key.get_secret_value())
        ),
        readiness_checks={
            "database": database.check_reachable,
            "migrations": database.check_migrations,
        },
        close=database.dispose,
        sessions=database.sessionmaker,
    )
