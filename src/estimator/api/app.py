"""FastAPI application factory.

Run locally with:

    uvicorn estimator.api.app:create_app --factory --host 127.0.0.1 --port 8000
"""

import asyncio
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from estimator.api import chat_completions, estimates, health, openai_compat
from estimator.api.errors import install_error_handlers
from estimator.api.middleware import RequestLogMiddleware
from estimator.api.services import Services, build_services
from estimator.observability.logging import configure_logging, get_logger
from estimator.observability.retention import keep_deleting
from estimator.orchestrator.profiles import ProfileRegistry
from estimator.settings import Environment, Settings


def create_app(settings: Settings | None = None, services: Services | None = None) -> FastAPI:
    """Build the API. Settings come from the environment and services from settings,
    unless passed in (tests)."""
    settings = settings if settings is not None else Settings()
    configure_logging(settings.log_level)
    log = get_logger(__name__)

    # Fail fast: an invalid profile stops startup (ADR-0020).
    profiles = ProfileRegistry.load(settings.config_dir)

    services = services if services is not None else build_services(settings)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        cleaning, stop = None, asyncio.Event()
        if services.sessions is not None:
            days = settings.keep_ai_messages_days
            cleaning = asyncio.create_task(keep_deleting(services.sessions, days, stop))
        yield
        if cleaning is not None:
            stop.set()
            await asyncio.wait([cleaning], timeout=10)  # it may be in the middle of deleting
            cleaning.cancel()
        if services.close is not None:
            await services.close()

    # Interactive API docs only in development (DEVELOPER_PLAN §7.8).
    dev = settings.env is Environment.DEV
    app = FastAPI(
        title="Estimator",
        lifespan=lifespan,
        docs_url="/docs" if dev else None,
        redoc_url=None,
        openapi_url="/openapi.json" if dev else None,
    )
    app.state.settings = settings
    app.state.profiles = profiles
    app.state.profiles_loaded_at = int(time.time())
    app.state.readiness = health.Readiness()
    app.state.readiness.register("profiles", _profiles_check(profiles))
    for name, check in services.readiness_checks.items():
        app.state.readiness.register(name, check)
    app.state.services = services

    install_error_handlers(app)
    app.add_middleware(RequestLogMiddleware)
    app.include_router(health.router)
    if not settings.local_only:  # settings require a provider key in this mode
        app.include_router(openai_compat.router)
        app.include_router(chat_completions.router)
    app.include_router(estimates.router)
    if settings.workspace_password is not None:
        from estimator.workspace.routes import install

        install(app)

    for profile in profiles.profiles.values():
        log.info(
            "profile_loaded",
            profile_id=profile.id,
            version=profile.spec.version,
            model=profile.spec.model,
            enabled=profile.spec.enabled,
            sha256=profile.sha256,
        )
    log.info("app_created", env=settings.env.value)
    return app


def _profiles_check(profiles: ProfileRegistry) -> health.ReadinessCheck:
    async def check() -> str | None:
        return None if profiles.enabled() else "no enabled profiles"

    return check
