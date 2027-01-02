"""The three synthetic jobs of `python -m evals.run`. It needs no key, network or database."""

from dataclasses import replace

import pytest
from evals.run import JOBS, called, main, score

from estimator.tools.schemas import AddLines


def call(*items: tuple[str, str, bool]) -> AddLines:
    empty = {"quantity": "2", "part_id": "", "hours_words": ""}
    return AddLines.model_validate(
        {
            "lines": [
                empty | {"kind": kind, "description": text, "if_needed": if_needed}
                for kind, text, if_needed in items
            ]
        }
    )


def test_every_job_passes(capsys: pytest.CaptureFixture[str]) -> None:
    assert main() == 0
    output = capsys.readouterr().out
    assert "offline replay" in output
    assert "manual-4" in output
    assert f"Passed {len(JOBS)}/{len(JOBS)} jobs" in output
    assert output.count("total error 0.00%") == len(JOBS)


def test_a_failed_job_fails_the_run_and_the_others_still_count(
    capsys: pytest.CaptureFixture[str],
) -> None:
    first, *others = JOBS
    refused = replace(first, replay=(("gadget", "Hose clamp", "2"),))
    assert main([refused, *others]) == 1
    output = capsys.readouterr().out
    assert "intake refused by the chat's schema" in output
    assert "Passed 2/3 jobs" in output
    assert main([replace(first, total="137.81"), *others]) == 1
    assert main([replace(first, replay=first.replay[:2]), *others]) == 1


def test_unknown_items_and_duplicates_are_never_priced() -> None:
    clamps = ("part", "Hose clamps", False)
    duplicate = score(JOBS[0], call(clamps, clamps))
    assert (duplicate.hits, duplicate.proposed, duplicate.total_error) == (1, 2, None)
    assert not duplicate.passed
    partial = score(JOBS[0], call(clamps, ("part", "Clamps", True)))
    assert partial.proposed == 1
    assert partial.total_error is not None
    assert partial.total_error > 0
    assert not partial.passed
    wrong = score(JOBS[0], call(("part", "CAI", False)))
    assert wrong.hits == 0
    assert wrong.total_error is None


def test_a_wrong_quantity_in_the_call_shows_in_the_total() -> None:
    intake, (_, clamp, _), labor = JOBS[0].replay
    wrong = replace(JOBS[0], replay=(intake, ("part", clamp, "3"), labor))
    result = score(wrong, called(wrong))
    assert result.hits == result.expected
    assert not result.passed
