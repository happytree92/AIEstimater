"""Shared test helpers. Everything here is synthetic (DEVELOPER_PLAN §2.2)."""

from collections.abc import AsyncIterator, Sequence
from functools import cache
from pathlib import Path
from shutil import copytree
from tempfile import mkdtemp
from typing import Any

import pytest
import yaml
from fastapi import FastAPI

from estimator.api.app import create_app
from estimator.api.services import Services
from estimator.observability.llm_calls import LlmCallRecord
from estimator.orchestrator.llm import (
    Final,
    LlmEvent,
    LlmRequest,
    LlmResult,
    ProviderError,
    TextDelta,
    Usage,
)
from estimator.settings import Environment, Settings

REPO_ROOT = Path(__file__).resolve().parents[1]
# Low-entropy placeholder that satisfies the 32-character minimum.
TEST_API_KEY = "x" * 40
# Unit tests never connect: `.invalid` is a reserved, unresolvable domain (RFC 2606).
TEST_DATABASE_URL = "postgresql+psycopg://test@db.invalid:5432/test"
TEST_ANTHROPIC_KEY = "test-provider-key"  # never sent anywhere: unit tests use FakeLlm


def make_settings(**overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "env": Environment.TEST,
        "api_key": TEST_API_KEY,
        "config_dir": REPO_ROOT,
        "database_url": TEST_DATABASE_URL,
        "ANTHROPIC_API_KEY": TEST_ANTHROPIC_KEY,  # the field's only accepted name
        "open_cart_links": False,  # no test opens the supplier's page
        "look_up_vins": False,  # or asks about a VIN
    }
    values.update(overrides)
    return Settings(**values)


@cache
def plain_config() -> Path:
    """The repository's profiles, with an `estimator` that has no tools."""
    root = Path(mkdtemp(prefix="estimator-plain-"))
    for name in ("profiles", "prompts"):
        copytree(REPO_ROOT / name, root / name)
    path = root / "profiles" / "estimator.yaml"
    values = yaml.safe_load(path.read_text())
    values["tools"] = []
    path.write_text(yaml.safe_dump(values))
    return root


class MemoryRecorder:
    """Keeps recorded calls in a list instead of the database."""

    def __init__(self) -> None:
        self.calls: list[LlmCallRecord] = []

    async def record(self, call: LlmCallRecord) -> None:
        self.calls.append(call)


def final(
    stop_reason: str = "end_turn",
    served_model: str = "claude-sonnet-5-5",
    input_tokens: int = 11,
    output_tokens: int = 7,
) -> Final:
    return Final(
        LlmResult(
            stop_reason=stop_reason,
            served_model=served_model,
            provider_request_id="req_test",
            usage=Usage(input_tokens=input_tokens, output_tokens=output_tokens),
        )
    )


class FakeLlm:
    """Scripted provider. Each script item is text, a Final, an exception or a delay."""

    def __init__(self, script: Sequence[str | LlmEvent | Exception | float] = ()) -> None:
        self.script = list(script) or ["Hello", " there.", final()]
        self.requests: list[LlmRequest] = []

    async def stream(self, request: LlmRequest) -> AsyncIterator[LlmEvent]:
        import asyncio

        self.requests.append(request)
        for item in self.script:
            if isinstance(item, float):
                await asyncio.sleep(item)
            elif isinstance(item, ProviderError | Exception):
                raise item
            elif isinstance(item, str):
                yield TextDelta(item)
            else:
                yield item


def make_services(llm: FakeLlm | None = None) -> Services:
    return Services(recorder=MemoryRecorder(), llm=llm if llm is not None else FakeLlm())


def make_app(services: Services | None = None, **settings_overrides: Any) -> FastAPI:
    """An app wired to in-memory fakes: no database or provider needed."""
    services = services if services is not None else make_services()
    return create_app(make_settings(**settings_overrides), services=services)


def auth_headers(key: str = TEST_API_KEY) -> dict[str, str]:
    return {"Authorization": f"Bearer {key}"}


def profile_data(profile_id: str = "demo", **overrides: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "id": profile_id,
        "version": 1,
        "display_name": "Demo",
        "model": "claude-haiku-5-5",
        "max_tokens": 1024,
        "effort": "low",
        "system_prompt": f"prompts/{profile_id}.v1.md",
        "limits": {"max_tool_iterations": 0, "request_timeout_s": 10, "max_input_tokens": 1000},
    }
    data.update(overrides)
    return data


def write_profile(
    config_dir: Path,
    profile_id: str = "demo",
    prompt: str = "You are a test assistant.",
    **overrides: Any,
) -> Path:
    """Write `profiles/<id>.yaml` and its prompt file under `config_dir`."""
    (config_dir / "profiles").mkdir(parents=True, exist_ok=True)
    (config_dir / "prompts").mkdir(parents=True, exist_ok=True)
    (config_dir / "prompts" / f"{profile_id}.v1.md").write_text(prompt)
    path = config_dir / "profiles" / f"{profile_id}.yaml"
    path.write_text(yaml.safe_dump(profile_data(profile_id, **overrides)))
    return path


@pytest.fixture
def config_dir(tmp_path: Path) -> Path:
    """A config dir with one valid profile, `demo`."""
    write_profile(tmp_path)
    return tmp_path


@pytest.fixture
def anyio_backend() -> str:
    """Async tests run on asyncio only (the app's event loop)."""
    return "asyncio"
