"""Tests for the migration command line that need no database."""

import re

import pytest
from pydantic import ValidationError

from estimator.db import migrate
from estimator.settings import DatabaseSettings


def test_head_revision_is_latest_migration() -> None:
    assert migrate.head_revision() == "0010"


def test_revisions_are_numbered() -> None:
    """An earlier version recognises a newer schema by its higher number."""
    assert all(re.fullmatch(r"\d{4}", revision) for revision in migrate.known_revisions())


def test_head_command_prints_head(capsys: pytest.CaptureFixture[str]) -> None:
    assert migrate.main(["head"]) == 0
    assert capsys.readouterr().out.strip() == "0010"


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
        ("9999", None),  # a higher number = newer schema: app N-1 on schema N stays ready
        ("7e5b1c", "unknown revision 7e5b1c (expected 0002)"),
    ],
)
def test_migration_status(current: str | None, expected: str | None) -> None:
    assert migrate.migration_status(current, "0002", frozenset({"0001", "0002"})) == expected


def test_known_revisions_include_head() -> None:
    assert migrate.head_revision() in migrate.known_revisions()


UNSAFE_ROLES = [
    "Estimator",
    "1app",
    "app-role",
    'x"; DROP TABLE y; --',
    "a" * 64,
    "",
    # PostgreSQL reads "public" as the PUBLIC pseudo-role even when quoted.
    "public",
    "none",
    "current_user",
    "current_role",
    "session_user",
    "pg_read_all_data",
]


@pytest.mark.parametrize("role", UNSAFE_ROLES)
def test_grant_rejects_unsafe_role_names_before_connecting(role: str) -> None:
    with pytest.raises(ValueError, match="invalid role name"):
        migrate.grant_runtime_privileges("postgresql+psycopg://test@db.invalid/test", role)


@pytest.mark.parametrize("role", UNSAFE_ROLES)
def test_settings_reject_unsafe_runtime_roles(role: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ESTIMATOR_DATABASE_URL", "postgresql+psycopg://test@db.invalid/test")
    monkeypatch.setenv("ESTIMATOR_DB_RUNTIME_ROLE", role)
    with pytest.raises(ValidationError):
        DatabaseSettings()


@pytest.mark.parametrize("role", ["estimator_app", "_app", "a" * 63, "publicity", "app_pg_x"])
def test_settings_accept_safe_runtime_roles(role: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ESTIMATOR_DATABASE_URL", "postgresql+psycopg://test@db.invalid/test")
    monkeypatch.setenv("ESTIMATOR_DB_RUNTIME_ROLE", role)
    assert DatabaseSettings().db_runtime_role == role


def test_upgrade_grants_only_when_a_runtime_role_is_set(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, ...]] = []
    monkeypatch.setattr(migrate, "upgrade", lambda url, rev="head": calls.append(("upgrade", rev)))
    monkeypatch.setattr(
        migrate, "grant_runtime_privileges", lambda url, role: calls.append(("grant", role))
    )
    monkeypatch.setenv("ESTIMATOR_DATABASE_URL", "postgresql+psycopg://test@db.invalid/test")
    monkeypatch.delenv("ESTIMATOR_DB_RUNTIME_ROLE", raising=False)
    assert migrate.main(["upgrade"]) == 0
    assert calls == [("upgrade", "head")]
    calls.clear()
    monkeypatch.setenv("ESTIMATOR_DB_RUNTIME_ROLE", "estimator_app")
    assert migrate.main(["upgrade", "0001"]) == 0
    assert calls == [("upgrade", "0001"), ("grant", "estimator_app")]
