"""Tests for scripts/worklog-hook.sh (DEVELOPER_PLAN §12.3)."""

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

HOOK = Path(__file__).resolve().parents[2] / "scripts" / "worklog-hook.sh"
HEADER = "utc_timestamp,event,session_id,reason,git_branch"
BASH = shutil.which("bash")

pytestmark = pytest.mark.skipif(BASH is None, reason="bash is not installed")


def run_hook(stdin: str, env_extra: dict[str, str], cwd: Path) -> subprocess.CompletedProcess[str]:
    env = {k: v for k, v in os.environ.items() if k != "ESTIMATOR_WORKLOG_FILE"}
    # Stop git from finding a repository above the test directory.
    env["GIT_CEILING_DIRECTORIES"] = str(cwd.parent)
    env.update(env_extra)
    assert BASH is not None
    return subprocess.run(
        [BASH, str(HOOK)],
        input=stdin,
        capture_output=True,
        text=True,
        env=env,
        cwd=cwd,
        timeout=30,
        check=False,
    )


def test_does_nothing_without_env_var(tmp_path: Path) -> None:
    result = run_hook('{"hook_event_name": "SessionStart"}', {}, tmp_path)
    assert result.returncode == 0
    assert result.stdout == ""
    assert list(tmp_path.iterdir()) == []


def test_appends_rows_with_header(tmp_path: Path) -> None:
    log = tmp_path / "worklog" / "sessions.csv"
    env = {"ESTIMATOR_WORKLOG_FILE": str(log)}
    start = {
        "session_id": "abc-123",
        "hook_event_name": "SessionStart",
        "source": "startup",
        "cwd": str(tmp_path),
    }
    end = {
        "session_id": "abc-123",
        "hook_event_name": "SessionEnd",
        "reason": "prompt_input_exit",
        "cwd": str(tmp_path),
    }

    for payload in (start, end):
        result = run_hook(json.dumps(payload, indent=2), env, tmp_path)
        assert result.returncode == 0
        assert result.stdout == "", "SessionStart stdout would leak into the model context"

    lines = log.read_text().splitlines()
    assert lines[0] == HEADER
    assert len(lines) == 3
    ts = r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z"
    assert re.fullmatch(rf"{ts},SessionStart,abc-123,startup,", lines[1])
    assert re.fullmatch(rf"{ts},SessionEnd,abc-123,prompt_input_exit,", lines[2])


def test_records_git_branch(tmp_path: Path) -> None:
    git = shutil.which("git")
    if git is None:
        pytest.skip("git is not installed")
    subprocess.run([git, "init", "-q", "-b", "feat/demo", str(tmp_path)], check=True)
    log = tmp_path / "sessions.csv"
    payload = {"hook_event_name": "SessionEnd", "reason": "other", "cwd": str(tmp_path)}

    run_hook(json.dumps(payload), {"ESTIMATOR_WORKLOG_FILE": str(log)}, tmp_path)

    assert log.read_text().splitlines()[1].endswith(",SessionEnd,,other,feat/demo")


@pytest.mark.parametrize("stdin", ["", "not json", '{"session_id": "a,b\\"c"}'])
def test_never_fails_on_bad_input(tmp_path: Path, stdin: str) -> None:
    log = tmp_path / "sessions.csv"
    result = run_hook(stdin, {"ESTIMATOR_WORKLOG_FILE": str(log)}, tmp_path)
    assert result.returncode == 0
    assert result.stdout == ""
    for row in log.read_text().splitlines()[1:]:
        assert row.count(",") == 4, "values must not break the CSV columns"


def test_exits_zero_when_file_is_unwritable(tmp_path: Path) -> None:
    blocker = tmp_path / "not-a-dir"
    blocker.write_text("")
    env = {"ESTIMATOR_WORKLOG_FILE": str(blocker / "sessions.csv")}
    result = run_hook('{"hook_event_name": "SessionStart"}', env, tmp_path)
    assert result.returncode == 0
