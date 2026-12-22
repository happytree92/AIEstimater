"""Tests for profile loading and validation (ADR-0020)."""

from pathlib import Path
from typing import Any

import pytest
import yaml

from estimator.orchestrator.profiles import (
    Effort,
    ProfileError,
    ProfileRegistry,
    RefusalFallback,
    profile_hash,
)
from estimator.tools import TOOL_NAMES
from tests.conftest import REPO_ROOT, profile_data, write_profile


def test_repository_examples_load() -> None:
    registry = ProfileRegistry.load(REPO_ROOT)
    assert sorted(registry.profiles) == ["estimator", "estimator-tasks"]
    chat = registry.profiles["estimator"]
    assert chat.spec.model == "claude-sonnet-5-5"
    assert chat.spec.effort is Effort.MEDIUM
    assert chat.spec.refusal_fallback is RefusalFallback.DEFAULT
    assert set(chat.spec.tools) == TOOL_NAMES
    assert chat.system_prompt_text.startswith("You are Estimator")
    assert len(chat.sha256) == 64
    tasks = registry.profiles["estimator-tasks"]
    assert tasks.spec.refusal_fallback is RefusalFallback.NONE


def test_hash_covers_profile_and_prompt(config_dir: Path) -> None:
    first = ProfileRegistry.load(config_dir).profiles["demo"].sha256
    assert ProfileRegistry.load(config_dir).profiles["demo"].sha256 == first

    (config_dir / "prompts" / "demo.v1.md").write_text("A different prompt.")
    assert ProfileRegistry.load(config_dir).profiles["demo"].sha256 != first


def test_hash_is_unambiguous() -> None:
    assert profile_hash(b"ab", b"c") != profile_hash(b"a", b"bc")


def test_disabled_profiles_are_not_served(config_dir: Path) -> None:
    write_profile(config_dir, "off", enabled=False)
    registry = ProfileRegistry.load(config_dir)
    assert registry.get("demo") is not None
    assert registry.get("off") is None
    assert registry.get("missing") is None
    assert [p.id for p in registry.enabled()] == ["demo"]


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"temperature": 0.2}, "Extra inputs are not permitted"),
        ({"model": "claude-sonnet-latest"}, "exact model ID"),
        ({"model": "gpt-something"}, "should match pattern"),
        ({"tools": ["search_similar_jobs"]}, "unknown tools: search_similar_jobs"),
        ({"effort": "extreme"}, "effort"),
        ({"max_tokens": 0}, "max_tokens"),
        (
            {"limits": {"max_tool_iterations": 0, "request_timeout_s": 0, "max_input_tokens": 1}},
            "request_timeout_s",
        ),
    ],
)
def test_invalid_fields_are_rejected(
    tmp_path: Path, overrides: dict[str, Any], message: str
) -> None:
    write_profile(tmp_path, **overrides)
    with pytest.raises(ProfileError, match=message) as excinfo:
        ProfileRegistry.load(tmp_path)
    assert "demo.yaml" in str(excinfo.value)


def test_file_name_must_match_id(tmp_path: Path) -> None:
    path = write_profile(tmp_path)
    path.rename(path.with_name("other.yaml"))
    with pytest.raises(ProfileError, match=r"file name must be 'demo\.yaml'"):
        ProfileRegistry.load(tmp_path)


def test_prompt_must_stay_inside_config_dir(tmp_path: Path) -> None:
    config = tmp_path / "config"
    write_profile(config, system_prompt="../outside.md")
    (tmp_path / "outside.md").write_text("Escaped prompt.")
    with pytest.raises(ProfileError, match="inside the config directory"):
        ProfileRegistry.load(config)


@pytest.mark.parametrize(
    ("setup", "message"),
    [
        ("missing", "system_prompt not found"),
        ("empty", "system_prompt is empty"),
        ("binary", "not UTF-8"),
    ],
)
def test_prompt_file_problems(tmp_path: Path, setup: str, message: str) -> None:
    write_profile(tmp_path)
    prompt = tmp_path / "prompts" / "demo.v1.md"
    if setup == "missing":
        prompt.unlink()
    elif setup == "empty":
        prompt.write_text("  \n")
    else:
        prompt.write_bytes(b"\xff\xfe")
    with pytest.raises(ProfileError, match=message):
        ProfileRegistry.load(tmp_path)


@pytest.mark.parametrize(
    ("content", "message"),
    [("id: [unclosed", "invalid YAML"), ("- just\n- a list\n", "expected a mapping")],
)
def test_malformed_yaml(tmp_path: Path, content: str, message: str) -> None:
    (tmp_path / "profiles").mkdir()
    (tmp_path / "profiles" / "demo.yaml").write_text(content)
    with pytest.raises(ProfileError, match=message):
        ProfileRegistry.load(tmp_path)


def test_directory_problems(tmp_path: Path) -> None:
    with pytest.raises(ProfileError, match="profile directory not found"):
        ProfileRegistry.load(tmp_path)
    (tmp_path / "profiles").mkdir()
    with pytest.raises(ProfileError, match=r"no \*.yaml profiles"):
        ProfileRegistry.load(tmp_path)
    write_profile(tmp_path, enabled=False)
    with pytest.raises(ProfileError, match="no enabled profiles"):
        ProfileRegistry.load(tmp_path)


def test_profile_data_helper_round_trips() -> None:
    assert yaml.safe_load(yaml.safe_dump(profile_data())) == profile_data()
