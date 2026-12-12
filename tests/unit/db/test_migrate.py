"""Tests for the migration command line that need no database."""

import pytest

from estimator.db import migrate


def test_head_revision_is_latest_migration() -> None:
    assert migrate.head_revision() == "0001"


def test_head_command_prints_head(capsys: pytest.CaptureFixture[str]) -> None:
    assert migrate.main(["head"]) == 0
    assert capsys.readouterr().out.strip() == "0001"


@pytest.mark.parametrize("argv", [[], ["explode"], ["downgrade"]])
def test_usage_errors(
    argv: list[str], capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ESTIMATOR_DATABASE_URL", "postgresql+psycopg://test@db.invalid/test")
    assert migrate.main(argv) == 2
    assert "usage:" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("current", "expected"),
    [
        ("0002", None),
        (None, "not migrated (expected 0002)"),
        ("0001", "behind (current 0001, expected 0002)"),
        ("9999", None),  # unknown = newer schema: app N-1 on schema N stays ready
    ],
)
def test_migration_status(current: str | None, expected: str | None) -> None:
    assert migrate.migration_status(current, "0002", frozenset({"0001", "0002"})) == expected


def test_known_revisions_include_head() -> None:
    assert migrate.head_revision() in migrate.known_revisions()
