"""The evaluation runner never needs a live key during tests."""

import asyncio
import json
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from evals.run import JOBS, Replay, evaluate, main, score

from estimator.orchestrator.llm import (
    LlmEvent,
    LlmRequest,
    ProviderError,
    ProviderErrorKind,
    TextDelta,
)
from estimator.workspace.evidence import components
from estimator.workspace.suggest import Proposal, Suggestions
from tests.conftest import FakeLlm, final


def test_offline_default(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("ANTHROPIC_API_KEY_EVALS", raising=False)
    assert main([]) == 0
    output = capsys.readouterr().out
    assert "offline replay" in output
    assert f"Scored {len(JOBS)}/{len(JOBS)} jobs" in output
    assert output.count("total error 0.00%") == len(JOBS)
    assert main(["--live"]) == 2


def test_rejected_replies_are_counted_and_the_batch_continues(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    client = FakeLlm(['{"items":[{"kind":"part","description":"Example 4 units"}]}', final()])
    path = tmp_path / "report.json"
    assert asyncio.run(evaluate(client, report=path)) == 1
    assert len(client.requests) == len(JOBS)
    output = capsys.readouterr().out + path.read_text()
    assert "Example 4 units" not in output
    assert f"Scored 0/{len(JOBS)} jobs | Attempted {len(JOBS)}" in output
    assert "Recall n/a" in output
    report = json.loads(path.read_text())
    assert report["rejections"] == {"unsafe_text": len(JOBS)}
    assert (report["passed"], report["precision"], report["recall"]) == (0, None, None)


@pytest.mark.parametrize("kind", [ProviderErrorKind.AUTH, ProviderErrorKind.RATE_LIMITED])
def test_provider_failure_stops_the_batch(
    kind: ProviderErrorKind, capsys: pytest.CaptureFixture[str]
) -> None:
    client = FakeLlm([ProviderError(kind, "private detail")])
    assert asyncio.run(evaluate(client)) == 1
    assert len(client.requests) == 1
    output = capsys.readouterr().out
    assert f"no usable reply provider_{kind}" in output
    assert "private detail" not in output


def test_openai_replay_covers_the_component_review(tmp_path: Path) -> None:
    path = tmp_path / "report.json"
    assert main(["--provider", "openai", "--report", str(path)]) == 0
    report = json.loads(path.read_text())
    assert report["calls"] == 2 * len(JOBS)
    assert {row["component_review"] for row in report["results"]} == {"reviewed"}
    assert len(report["prompt_hashes"]) == 2
    assert report["engine_version"] == "manual-1"
    # A replay never claims that a model answered.
    assert (report["mode"], report["served_models"]) == ("offline replay", [])
    # Evaluated components must be ones the workspace could really send.
    for job in JOBS:
        assert all(
            components(name) == {name} for names in job.components.values() for name in names
        )


def test_failed_review_keeps_the_first_score_but_never_passes(tmp_path: Path) -> None:
    class Flaky:
        """A complete first reply, then a review that breaks the no-numbers rule."""

        async def stream(self, request: LlmRequest) -> AsyncIterator[LlmEvent]:
            if request.research:
                async for event in Replay(JOBS[0], review=True).stream(request):
                    yield event
            else:
                yield TextDelta('{"items":[],"answer":"Allow 3 hours"}')
                yield final()

    path = tmp_path / "report.json"
    assert asyncio.run(evaluate(Flaky(), provider="openai", model="m-1", report=path)) == 1
    first = json.loads(path.read_text())["results"][0]
    assert first["component_review"] == "failed"
    assert first["failure"] == "unsafe_text"
    assert first["matched"] == first["expected"]
    assert first["passed"] is False


def test_live_openai_needs_its_own_key_and_an_exact_model(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    import httpx2

    bodies: list[dict[str, Any]] = []

    async def post(
        self: Any, url: str, *, headers: dict[str, str], json: dict[str, Any]
    ) -> httpx2.Response:
        bodies.append(json)
        return httpx2.Response(401, request=httpx2.Request("POST", url))

    monkeypatch.setattr(httpx2.AsyncClient, "post", post)
    monkeypatch.delenv("OPENAI_API_KEY_EVALS", raising=False)
    # A production key in the shell must never be picked up by accident.
    monkeypatch.setenv("ESTIMATOR_OPENAI_KEY", "synthetic-production")
    live = ["--live", "--provider", "openai"]
    assert main([*live, "--model", "example-1"]) == 2
    monkeypatch.setenv("OPENAI_API_KEY_EVALS", "synthetic-evaluation")
    assert main(live) == 2
    assert not bodies
    assert main([*live, "--model", "example-1"]) == 1
    assert [body["model"] for body in bodies] == ["example-1"]
    output = capsys.readouterr().out
    assert "provider_auth" in output
    assert "synthetic-" not in output


def test_unknown_items_and_duplicates_are_never_priced() -> None:
    item = Proposal(kind="part", description="Hose clamps")
    duplicate = score(JOBS[0], Suggestions(items=[item, item]))
    assert (duplicate.hits, duplicate.proposed, duplicate.total_error) == (1, 2, None)
    assert not duplicate.passed
    optional = Proposal(kind="part", description="Clamps", optional=True)
    partial = score(JOBS[0], Suggestions(items=[item, optional]))
    assert partial.proposed == 1
    assert partial.total_error is not None
    assert partial.total_error > 0
    assert not partial.passed
    wrong = score(JOBS[0], Suggestions(items=[Proposal(kind="part", description="CAI")]))
    assert wrong.hits == 0
    assert wrong.total_error is None
