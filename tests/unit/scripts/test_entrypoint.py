"""The image entrypoint: MODE selects the process; arguments override it (D-041)."""

import os
import subprocess
from pathlib import Path

import pytest

ENTRYPOINT = Path(__file__).parents[3] / "scripts" / "entrypoint.sh"


@pytest.fixture
def fake_bin(tmp_path: Path) -> Path:
    """Stand-ins for uvicorn and python that print how they were called."""
    for name in ("uvicorn", "python"):
        tool = tmp_path / name
        tool.write_text(f'#!/bin/sh\necho {name} "$@"\n')
        tool.chmod(0o755)
    return tmp_path


def run(fake_bin: Path, *args: str, mode: str | None = None) -> subprocess.CompletedProcess[str]:
    env = {"PATH": f"{fake_bin}{os.pathsep}/usr/bin{os.pathsep}/bin"}
    if mode is not None:
        env["MODE"] = mode
    return subprocess.run(
        ["/bin/sh", str(ENTRYPOINT), *args], env=env, capture_output=True, text=True, check=False
    )


@pytest.mark.parametrize("mode", [None, "api"])
def test_api_mode_runs_the_server(fake_bin: Path, mode: str | None) -> None:
    result = run(fake_bin, mode=mode)
    assert result.returncode == 0
    assert result.stdout.split() == [
        *("uvicorn", "estimator.api.app:create_app", "--factory"),
        *("--host", "0.0.0.0", "--port", "8000"),  # noqa: S104 - binds inside the container
    ]


def test_migrate_mode_applies_migrations(fake_bin: Path) -> None:
    result = run(fake_bin, mode="migrate")
    assert result.returncode == 0
    assert result.stdout.split() == ["python", "-m", "estimator.db.migrate", "upgrade", "head"]


@pytest.mark.parametrize(("mode", "message"), [("worker", "M4"), ("apii", "Unknown MODE")])
def test_worker_and_unknown_modes_fail_clearly(fake_bin: Path, mode: str, message: str) -> None:
    result = run(fake_bin, mode=mode)
    assert result.returncode == 64
    assert result.stdout == ""
    assert message in result.stderr


def test_arguments_run_instead_of_the_mode(fake_bin: Path) -> None:
    result = run(fake_bin, "python", "-c", "pass", mode="migrate")
    assert result.returncode == 0
    assert result.stdout.split() == ["python", "-c", "pass"]


def test_the_script_is_executable() -> None:
    assert os.access(ENTRYPOINT, os.X_OK)
