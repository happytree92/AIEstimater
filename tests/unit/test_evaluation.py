"""The evaluation runner never needs a live key during tests."""

import asyncio

import pytest
from evals.run import JOBS, evaluate, main, score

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


def test_rejected_output_stops_the_batch(capsys: pytest.CaptureFixture[str]) -> None:
    client = FakeLlm(['{"items":[{"kind":"part","description":"Example 4 units"}]}', final()])
    assert asyncio.run(evaluate(client)) == 1
    assert len(client.requests) == 1
    output = capsys.readouterr().out
    assert "Example 4 units" not in output
    assert f"Scored 0/{len(JOBS)} jobs | Attempted 1" in output
    assert "Recall n/a" in output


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
