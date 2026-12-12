"""Liveness and readiness endpoints (DEVELOPER_PLAN §7.8).

`/healthz` answers as long as the process serves requests. `/readyz` runs every
registered readiness check; later milestones register the database, migration and
profile checks.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from estimator.observability.logging import get_logger

log = get_logger(__name__)

# A check returns None when healthy, or a short, secret-free reason when not.
ReadinessCheck = Callable[[], Awaitable[str | None]]


@dataclass
class Readiness:
    """Named readiness checks, run in registration order."""

    checks: dict[str, ReadinessCheck] = field(default_factory=dict)

    def register(self, name: str, check: ReadinessCheck) -> None:
        if name in self.checks:
            raise ValueError(f"readiness check {name!r} is already registered")
        self.checks[name] = check

    async def run(self) -> dict[str, str]:
        results: dict[str, str] = {}
        for name, check in self.checks.items():
            try:
                reason = await check()
            except Exception as exc:  # a failing check must not crash the probe
                log.warning("readiness_check_error", check=name, error=type(exc).__name__)
                reason = f"error: {type(exc).__name__}"
            results[name] = "ok" if reason is None else reason
        return results


router = APIRouter(tags=["health"])


@router.get("/healthz")
async def healthz() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/readyz")
async def readyz(request: Request) -> JSONResponse:
    readiness: Readiness = request.app.state.readiness
    results = await readiness.run()
    ready = all(value == "ok" for value in results.values())
    return JSONResponse(
        status_code=200 if ready else 503,
        content={"status": "ready" if ready else "not_ready", "checks": results},
    )
