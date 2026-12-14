"""Alembic round trip (DEVELOPER_PLAN §9.1) and model/migration agreement."""

import pytest
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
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


def test_command_line_upgrade_and_current(fresh_db: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ESTIMATOR_DATABASE_URL", fresh_db)
    assert migrate.main(["downgrade", "base"]) == 0
    assert migrate.main(["upgrade"]) == 0
    assert migrate.main(["current"]) == 0
