"""The goal page stays short, and everyone who starts here is sent to it (ADR-0041)."""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2]


@pytest.mark.parametrize("name", ["README.md", "CLAUDE.md", "AGENTS.md", "docs/HANDOFF.md"])
def test_entry_points_open_with_the_goal(name: str) -> None:
    opening = " ".join((ROOT / name).read_text().split()[:120])
    assert "GOAL.md" in opening


@pytest.mark.parametrize(
    ("name", "words"), [("GOAL.md", 900), ("docs/HANDOFF.md", 1300), ("docs/ROADMAP.md", 3000)]
)
def test_the_pages_everyone_reads_stay_short(name: str, words: int) -> None:
    """Move history to the audit log and detail to its own page instead of raising this."""
    assert len((ROOT / name).read_text().split()) <= words


def test_the_goal_the_roadmap_and_the_handoff_agree() -> None:
    goal = re.findall(r"^\| \*\*(\d)\.", (ROOT / "GOAL.md").read_text(), re.M)
    roadmap = re.findall(r"^### Milestone (\d):", (ROOT / "docs/ROADMAP.md").read_text(), re.M)
    current = re.findall(r"\*\*Current milestone: (\d)", (ROOT / "docs/HANDOFF.md").read_text())
    assert goal == roadmap == [str(number) for number in range(10)]
    assert len(current) == 1
    assert current[0] in goal


def test_every_pull_request_is_asked_for_its_milestone() -> None:
    template = (ROOT / ".github/PULL_REQUEST_TEMPLATE.md").read_text()
    assert template.startswith("## Milestone")


def test_every_finding_has_a_milestone() -> None:
    """Nothing the tests found is left without a home."""
    text = (ROOT / "docs/ROADMAP.md").read_text()
    rows = re.findall(r"^\| ([LA]\d+) \|.*\| ([\d, ]+) \|$", text, re.M)
    assert [finding for finding, _ in rows] == [
        *(f"L{number}" for number in range(1, 13)),
        *(f"A{number}" for number in range(1, 12)),
    ]
    assert all(0 <= int(n) <= 9 for _, home in rows for n in home.split(","))


def test_every_change_says_how_to_prove_it() -> None:
    """Agents copy these rows into their briefs, so none may be missing."""
    planned = re.findall(r"^\| ([23]\.\d[ab]?) \|", (ROOT / "docs/ROADMAP.md").read_text(), re.M)
    proof = (ROOT / "docs/project/acceptance.md").read_text()
    assert planned
    assert re.findall(r"^\| \*\*([23]\.\d[ab]?)\*\*", proof, re.M) == planned
