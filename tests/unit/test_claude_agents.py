"""Guards for the Claude Code subagents in .claude/agents/ (decision register D-031)."""

from pathlib import Path
from typing import Any

import pytest
import yaml

AGENTS_DIR = Path(__file__).resolve().parents[2] / ".claude" / "agents"
AGENT_FILES = sorted(AGENTS_DIR.glob("*.md"))
WRITE_TOOLS = {"Write", "Edit", "NotebookEdit"}
READ_TOOLS = {"Read", "Grep", "Glob"}
# Modes that let an agent act without the session's normal permission prompts.
UNSAFE_MODES = {"acceptEdits", "auto", "dontAsk", "bypassPermissions"}


def frontmatter(path: Path) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8")
    assert text.startswith("---\n"), f"{path.name}: no YAML frontmatter"
    block, sep, _body = text[4:].partition("\n---\n")
    assert sep, f"{path.name}: frontmatter is not closed"
    data = yaml.safe_load(block)
    assert isinstance(data, dict), f"{path.name}: frontmatter is not a mapping"
    return data


def tool_names(value: object) -> set[str]:
    if value is None:
        return set()
    items = value.split(",") if isinstance(value, str) else value
    assert isinstance(items, list)
    return {str(item).strip() for item in items if str(item).strip()}


def test_pr_reviewer_exists() -> None:
    assert (AGENTS_DIR / "pr-reviewer.md") in AGENT_FILES


@pytest.mark.parametrize("path", AGENT_FILES, ids=lambda p: p.stem)
def test_agent_frontmatter_is_valid(path: Path) -> None:
    meta = frontmatter(path)
    assert meta.get("name") == path.stem
    assert isinstance(meta.get("description"), str)
    assert meta["description"].strip()
    assert meta.get("permissionMode") not in UNSAFE_MODES


def test_pr_reviewer_has_read_and_search_tools_only() -> None:
    # Owner instruction set R2 and operator note 2: no shell, no code execution.
    meta = frontmatter(AGENTS_DIR / "pr-reviewer.md")
    tools = tool_names(meta.get("tools"))
    # An omitted tools list would inherit every tool, including the shell.
    assert tools
    assert tools <= READ_TOOLS
    assert tool_names(meta.get("disallowedTools")) >= WRITE_TOOLS | {"Bash"}


def test_pr_reviewer_keeps_the_owner_rules() -> None:
    body = (AGENTS_DIR / "pr-reviewer.md").read_text(encoding="utf-8")
    assert "## 1. Non-negotiable rules" in body
    assert "**Never execute code from the change set.**" in body
    assert "**Never approve, merge, label, close, push, or change repo settings.**" in body
    assert "## 13. Repository-specific rules" in body
