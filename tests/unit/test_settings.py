"""Tests for environment-only settings."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from estimator.settings import DatabaseSettings, Environment, LogLevel, Settings
from tests.conftest import TEST_ANTHROPIC_KEY, TEST_API_KEY, TEST_DATABASE_URL


@pytest.fixture(autouse=True)
def _required(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ESTIMATOR_API_KEY", TEST_API_KEY)
    monkeypatch.setenv("ESTIMATOR_DATABASE_URL", TEST_DATABASE_URL)
    monkeypatch.setenv("ANTHROPIC_API_KEY", TEST_ANTHROPIC_KEY)


def test_defaults_are_production_safe(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ESTIMATOR_ENV", raising=False)
    monkeypatch.delenv("ESTIMATOR_LOG_LEVEL", raising=False)
    settings = Settings()
    assert settings.env is Environment.PROD
    assert settings.log_level is LogLevel.INFO


def test_reads_prefixed_environment_variables(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ESTIMATOR_ENV", "dev")
    monkeypatch.setenv("ESTIMATOR_LOG_LEVEL", "DEBUG")
    settings = Settings()
    assert settings.env is Environment.DEV
    assert settings.log_level is LogLevel.DEBUG


def test_invalid_value_fails_fast(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ESTIMATOR_ENV", "staging")
    with pytest.raises(ValidationError):
        Settings()


def test_ignores_dotenv_files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ESTIMATOR_ENV", raising=False)
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("ESTIMATOR_ENV=dev\n")
    assert Settings().env is Environment.PROD


def test_api_key_is_required_and_masked(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ESTIMATOR_API_KEY")
    with pytest.raises(ValidationError, match="api_key"):
        Settings()
    monkeypatch.setenv("ESTIMATOR_API_KEY", TEST_API_KEY)
    settings = Settings()
    assert TEST_API_KEY not in repr(settings)
    assert settings.api_key.get_secret_value() == TEST_API_KEY


def test_database_url_must_use_psycopg(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ESTIMATOR_DATABASE_URL", "postgresql://user:hunter2-secret@db/x")
    with pytest.raises(ValidationError, match="postgresql\\+psycopg://") as excinfo:
        DatabaseSettings()
    assert "hunter2-secret" not in str(excinfo.value)


def test_migrate_mode_needs_no_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ESTIMATOR_API_KEY")
    assert DatabaseSettings().database_url.get_secret_value() == TEST_DATABASE_URL


def test_provider_key_uses_the_standard_unprefixed_name(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    monkeypatch.setenv("ESTIMATOR_ANTHROPIC_API_KEY", "prefixed-is-not-read")
    with pytest.raises(ValidationError, match="ANTHROPIC_API_KEY"):
        Settings()


def test_workspace_credentials_are_separate() -> None:
    from tests.conftest import make_settings

    with pytest.raises(ValidationError, match="independent"):
        make_settings(workspace_password="a" * 30, admin_password="a" * 30)


def test_local_mode_requires_workspace(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ESTIMATOR_WORKSPACE_PASSWORD", raising=False)
    monkeypatch.setenv("ESTIMATOR_LOCAL_ONLY", "true")
    with pytest.raises(ValidationError, match="workspace access"):
        Settings()
