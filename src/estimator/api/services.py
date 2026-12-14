"""External services the API depends on, built once per process.

Production builds them from settings; tests pass fakes to `create_app`.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from estimator.api.health import ReadinessCheck
from estimator.db.session import Database
from estimator.observability.llm_calls import LlmCallRecorder, SqlLlmCallRecorder
from estimator.orchestrator.llm import AnthropicLlmClient, LlmClient
from estimator.settings import Settings


@dataclass
class Services:
    recorder: LlmCallRecorder
    llm: LlmClient
    readiness_checks: dict[str, ReadinessCheck] = field(default_factory=dict)
    close: Callable[[], Awaitable[None]] | None = None
    sessions: async_sessionmaker[AsyncSession] | None = None


def build_services(settings: Settings) -> Services:
    database = Database(settings.database_url.get_secret_value())
    return Services(
        recorder=SqlLlmCallRecorder(database.sessionmaker),
        llm=AnthropicLlmClient(settings.anthropic_api_key.get_secret_value()),
        readiness_checks={
            "database": database.check_reachable,
            "migrations": database.check_migrations,
        },
        close=database.dispose,
        sessions=database.sessionmaker,
    )
