"""What the newest prompt has to say, so that uniting two changes loses nothing."""

import pytest

from estimator.orchestrator.profiles import ProfileRegistry
from tests.conftest import REPO_ROOT


@pytest.mark.parametrize(
    "words",
    [
        *("look_up", "`ask_for`", "set_rate", "never suggest a rate", "`past_job_also_had`"),
        *("leave_out", "with the same quantity", "never write a web address"),
    ],
)
def test_the_prompt_names_it(words: str) -> None:
    assert words in ProfileRegistry.load(REPO_ROOT).profiles["estimator"].system_prompt_text
