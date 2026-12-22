"""The goal page stays short, and everyone who starts here is sent to it (ADR-0041)."""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2]


@pytest.mark.parametrize("name", ["README.md", "CLAUDE.md", "AGENTS.md", "docs/HANDOFF.md"])
def test_entry_points_open_with_the_goal(name: str) -> None:
    opening = " ".join((ROOT / name).read_text().split()[:120])
    assert "GOAL.md" in opening


@pytest.mark.parametrize(("name", "words"), [("GOAL.md", 900), ("docs/HANDOFF.md", 1300)])
def test_the_pages_everyone_reads_stay_short(name: str, words: int) -> None:
    """Move history to the audit log and detail to its own page instead of raising this."""
    assert len((ROOT / name).read_text().split()) <= words


def test_handoff_names_one_current_step_from_the_roadmap() -> None:
    steps = re.findall(r"^\| \*\*(\d)\.", (ROOT / "GOAL.md").read_text(), re.M)
    current = re.findall(r"\*\*Current step: (\d)", (ROOT / "docs/HANDOFF.md").read_text())
    assert steps == ["1", "2", "3", "4", "5"]
    assert len(current) == 1
    assert current[0] in steps


def test_every_pull_request_is_asked_for_its_step() -> None:
    template = (ROOT / ".github/PULL_REQUEST_TEMPLATE.md").read_text()
    assert template.startswith("## Roadmap step")
