"""Alembic round trip (DEVELOPER_PLAN §9.1) and model/migration agreement."""

import pytest
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from alembic.util.exc import CommandError
from sqlalchemy import create_engine, inspect, text

from estimator.db import migrate
from estimator.db.models import Base


def _tables(url: str) -> set[str]:
    engine = create_engine(url)
    try:
        return set(inspect(engine).get_table_names())
    finally:
        engine.dispose()


def test_upgrade_downgrade_upgrade_round_trip(fresh_db: str) -> None:
    assert {
        "llm_calls",
        "estimates",
        "estimate_exports",
        "catalogue",
        "shop_settings",
        "reconciliations",
        "technical_references",
        "assistant_events",
        "customers",
        "vehicles",
        "past_invoices",
        "job_lists",
    } <= _tables(fresh_db)

    migrate.downgrade(fresh_db, "base")
    assert _tables(fresh_db) <= {"alembic_version"}

    migrate.upgrade(fresh_db)
    assert {
        "llm_calls",
        "estimates",
        "estimate_exports",
        "catalogue",
        "shop_settings",
        "reconciliations",
        "technical_references",
        "assistant_events",
        "customers",
        "vehicles",
        "past_invoices",
        "job_lists",
    } <= _tables(fresh_db)


def test_models_match_migrations(fresh_db: str) -> None:
    engine = create_engine(fresh_db)
    try:
        with engine.connect() as connection:
            diff = compare_metadata(MigrationContext.configure(connection), Base.metadata)
            version = connection.execute(text("SELECT version_num FROM alembic_version")).scalar()
    finally:
        engine.dispose()
    assert diff == [], "a model changed without a migration"
    assert version == migrate.head_revision()


def test_an_earlier_version_starts_on_a_newer_schema(
    fresh_db: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The rollback in docs/runbooks/rollback.md: this version's `migrate`, a later schema."""
    engine = create_engine(fresh_db)
    try:
        with engine.begin() as db:
            db.execute(text("UPDATE alembic_version SET version_num = '9999'"))
        monkeypatch.setenv("ESTIMATOR_DATABASE_URL", fresh_db)
        assert migrate.main(["upgrade"]) == 0
        assert "nothing to migrate" in capsys.readouterr().out
        assert migrate.current_revision(fresh_db) == "9999"
        assert (
            migrate.migration_status("9999", migrate.head_revision(), migrate.known_revisions())
            is None
        )
        # An unknown revision that is not newer is damage, not a rollback.
        for damaged in ("0000", "7e5b1c"):
            with engine.begin() as db:
                db.execute(text("UPDATE alembic_version SET version_num = :v"), {"v": damaged})
            with pytest.raises(CommandError, match=damaged):
                migrate.main(["upgrade"])
            status = migrate.migration_status(
                damaged, migrate.head_revision(), migrate.known_revisions()
            )
            assert status is not None
            assert "unknown" in status
    finally:
        engine.dispose()


def test_command_line_upgrade_and_current(fresh_db: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ESTIMATOR_DATABASE_URL", fresh_db)
    assert migrate.main(["downgrade", "base"]) == 0
    assert migrate.main(["upgrade"]) == 0
    assert migrate.main(["current"]) == 0
