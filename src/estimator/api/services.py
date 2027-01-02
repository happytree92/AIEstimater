"""External services the API depends on, built once per process.

Production builds them from settings; tests pass fakes to `create_app`.
"""

from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from estimator.api.health import ReadinessCheck
from estimator.db.session import Database
from estimator.ingest.cart_page import open_cart
from estimator.ingest.vin import LookUpVin, VinService
from estimator.observability.llm_calls import LlmCallRecorder, SqlLlmCallRecorder
from estimator.orchestrator.llm import AnthropicLlmClient, LlmClient, LlmEvent, LlmRequest
from estimator.orchestrator.openai_llm import OpenAIChatClient
from estimator.settings import Settings


@dataclass
class Services:
    recorder: LlmCallRecorder
    llm: LlmClient
    readiness_checks: dict[str, ReadinessCheck] = field(default_factory=dict)
    close: Callable[[], Awaitable[None]] | None = None
    sessions: async_sessionmaker[AsyncSession] | None = None
    openai: LlmClient | None = None
    # The model for every chat profile when OpenAI runs the chat. None: the profile's own.
    chat_model: str | None = None
    # Opens the supplier's page for a cart ID. None: links are off.
    open_cart: Callable[[str], Awaitable[str]] | None = None
    # The vehicle behind a VIN. None: it is off.
    vin: LookUpVin | None = None


class DisabledClient:
    def stream(self, request: LlmRequest) -> AsyncIterator[LlmEvent]:
        raise RuntimeError("Provider access is disabled")


def build_services(settings: Settings) -> Services:
    from estimator.workspace.openai_client import OpenAIClient

    database = Database(settings.database_url.get_secret_value())
    llm: LlmClient = DisabledClient()
    chat_model = None
    if not settings.local_only and settings.anthropic_api_key is not None:
        llm = AnthropicLlmClient(settings.anthropic_api_key.get_secret_value())
    elif not settings.local_only and settings.openai_key is not None:
        llm = OpenAIChatClient(settings.openai_key.get_secret_value())
        chat_model = settings.openai_model
    return Services(
        chat_model=chat_model,
        open_cart=open_cart if settings.open_cart_links else None,
        vin=VinService() if settings.look_up_vins else None,
        openai=OpenAIClient(settings.openai_key.get_secret_value())
        if settings.openai_key and not settings.local_only
        else None,
        recorder=SqlLlmCallRecorder(database.sessionmaker),
        llm=llm,
        readiness_checks={
            "database": database.check_reachable,
            "migrations": database.check_migrations,
        },
        close=database.dispose,
        sessions=database.sessionmaker,
    )
