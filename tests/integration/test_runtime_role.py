"""The runtime role gets data access only (plan §8.1)."""

import secrets
from collections.abc import Iterator

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import ProgrammingError

from estimator.db import migrate


@pytest.fixture
def runtime_role(fresh_db: str) -> Iterator[str]:
    role = f"estimator_app_{secrets.token_hex(4)}"
    engine = create_engine(fresh_db)
    try:
        with engine.begin() as connection:
            connection.execute(text(f'CREATE ROLE "{role}" NOLOGIN'))
        yield role
        with engine.begin() as connection:
            connection.execute(text(f'DROP OWNED BY "{role}"'))
            connection.execute(text(f'DROP ROLE "{role}"'))
    finally:
        engine.dispose()


def _privileges(url: str, role: str, table: str) -> set[str]:
    engine = create_engine(url)
    try:
        with engine.connect() as connection:
            return {
                privilege
                for privilege in ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE", "REFERENCES")
                if connection.execute(
                    text("SELECT has_table_privilege(:role, :table, :privilege)"),
                    {"role": role, "table": table, "privilege": privilege},
                ).scalar()
            }
    finally:
        engine.dispose()


def test_runtime_role_gets_dml_and_only_reads_the_migration_version(
    fresh_db: str, runtime_role: str
) -> None:
    migrate.grant_runtime_privileges(fresh_db, runtime_role)
    migrate.grant_runtime_privileges(fresh_db, runtime_role)  # idempotent
    assert _privileges(fresh_db, runtime_role, "llm_calls") == {
        "SELECT",
        "INSERT",
        "UPDATE",
        "DELETE",
    }
    assert _privileges(fresh_db, runtime_role, "alembic_version") == {"SELECT"}


def test_runtime_role_cannot_change_the_schema(fresh_db: str, runtime_role: str) -> None:
    migrate.grant_runtime_privileges(fresh_db, runtime_role)
    engine = create_engine(fresh_db)
    try:
        with engine.connect() as connection:
            connection.execute(text(f'SET ROLE "{runtime_role}"'))
            assert connection.execute(text("SELECT count(*) FROM llm_calls")).scalar() == 0
            with pytest.raises(ProgrammingError, match="permission denied"):
                connection.execute(text("CREATE TABLE intruder (id int)"))
            connection.rollback()
            connection.execute(text(f'SET ROLE "{runtime_role}"'))
            with pytest.raises(ProgrammingError, match="must be owner"):
                connection.execute(text("ALTER TABLE llm_calls ADD COLUMN extra int"))
            connection.rollback()
    finally:
        engine.dispose()


def test_grant_refuses_the_migrating_role_itself(fresh_db: str) -> None:
    engine = create_engine(fresh_db)
    try:
        with engine.connect() as connection:
            current = connection.execute(text("SELECT current_user")).scalar()
    finally:
        engine.dispose()
    assert isinstance(current, str)
    with pytest.raises(ValueError, match="must differ"):
        migrate.grant_runtime_privileges(fresh_db, current)


def test_command_line_upgrade_grants_the_runtime_role(
    fresh_db: str, runtime_role: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ESTIMATOR_DATABASE_URL", fresh_db)
    monkeypatch.setenv("ESTIMATOR_DB_RUNTIME_ROLE", runtime_role)
    assert migrate.main(["upgrade"]) == 0
    assert _privileges(fresh_db, runtime_role, "llm_calls") == {
        "SELECT",
        "INSERT",
        "UPDATE",
        "DELETE",
    }
