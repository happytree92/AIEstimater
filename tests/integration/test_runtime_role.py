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
            names = ["SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE", "REFERENCES", "TRIGGER"]
            version = connection.execute(text("SHOW server_version_num")).scalar()
            if int(str(version)) >= 170000:
                names.append("MAINTAIN")  # PostgreSQL 17 and later
            return {
                privilege
                for privilege in names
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


def test_runtime_role_can_write_rows_but_not_the_migration_version(
    fresh_db: str, runtime_role: str
) -> None:
    migrate.grant_runtime_privileges(fresh_db, runtime_role)
    engine = create_engine(fresh_db)
    try:
        with engine.connect() as connection:
            connection.execute(text(f'SET ROLE "{runtime_role}"'))
            row_id = connection.execute(
                text(
                    "INSERT INTO llm_calls (purpose, profile_id, profile_version, profile_hash,"
                    " model_id, stream, status, latency_ms, request)"
                    " VALUES ('chat', 'p', 1, 'h', 'm', false, 'ok', 1, '{}') RETURNING id"
                )
            ).scalar()
            connection.execute(
                text("UPDATE llm_calls SET status = 'error' WHERE id = :id"), {"id": row_id}
            )
            connection.execute(text("DELETE FROM llm_calls WHERE id = :id"), {"id": row_id})
            with pytest.raises(ProgrammingError, match="permission denied"):
                connection.execute(text("INSERT INTO alembic_version VALUES ('9999')"))
            connection.rollback()
    finally:
        engine.dispose()


def test_grant_resets_privileges_granted_earlier(fresh_db: str, runtime_role: str) -> None:
    engine = create_engine(fresh_db)
    try:
        with engine.begin() as connection:
            connection.execute(
                text(f'GRANT ALL ON ALL TABLES IN SCHEMA public TO "{runtime_role}"')
            )
    finally:
        engine.dispose()
    assert "TRUNCATE" in _privileges(fresh_db, runtime_role, "llm_calls")
    migrate.grant_runtime_privileges(fresh_db, runtime_role)
    assert _privileges(fresh_db, runtime_role, "llm_calls") == {
        "SELECT",
        "INSERT",
        "UPDATE",
        "DELETE",
    }
    assert _privileges(fresh_db, runtime_role, "alembic_version") == {"SELECT"}


def test_grant_refuses_a_missing_role(fresh_db: str) -> None:
    with pytest.raises(ValueError, match="does not exist"):
        migrate.grant_runtime_privileges(fresh_db, f"missing_{secrets.token_hex(4)}")


def test_grant_refuses_a_superuser(fresh_db: str) -> None:
    role = f"super_{secrets.token_hex(4)}"
    engine = create_engine(fresh_db)
    try:
        with engine.begin() as connection:
            connection.execute(text(f'CREATE ROLE "{role}" NOLOGIN SUPERUSER'))
        try:
            with pytest.raises(ValueError, match="superuser"):
                migrate.grant_runtime_privileges(fresh_db, role)
        finally:
            with engine.begin() as connection:
                connection.execute(text(f'DROP ROLE "{role}"'))
    finally:
        engine.dispose()


def test_grant_refuses_a_member_of_the_owner_role(fresh_db: str, runtime_role: str) -> None:
    engine = create_engine(fresh_db)
    try:
        with engine.connect() as connection:
            owner = connection.execute(text("SELECT current_user")).scalar()
        with engine.begin() as connection:
            connection.execute(text(f'GRANT "{owner}" TO "{runtime_role}"'))
        try:
            with pytest.raises(ValueError, match="member of the migrating role"):
                migrate.grant_runtime_privileges(fresh_db, runtime_role)
        finally:
            with engine.begin() as connection:
                connection.execute(text(f'REVOKE "{owner}" FROM "{runtime_role}"'))
    finally:
        engine.dispose()


def test_grant_refuses_a_member_of_the_schema_owner(fresh_db: str, runtime_role: str) -> None:
    schema_owner = f"schema_owner_{secrets.token_hex(4)}"
    engine = create_engine(fresh_db)
    try:
        with engine.begin() as connection:
            connection.execute(text(f'CREATE ROLE "{schema_owner}" NOLOGIN'))
            connection.execute(text(f'GRANT "{schema_owner}" TO "{runtime_role}"'))
            old = connection.execute(
                text("SELECT nspowner::regrole::text FROM pg_namespace WHERE nspname = 'public'")
            ).scalar()
            connection.execute(text(f'ALTER SCHEMA public OWNER TO "{schema_owner}"'))
        try:
            with pytest.raises(ValueError, match="public schema"):
                migrate.grant_runtime_privileges(fresh_db, runtime_role)
        finally:
            with engine.begin() as connection:
                connection.execute(text(f"ALTER SCHEMA public OWNER TO {old}"))
                connection.execute(text(f'DROP ROLE "{schema_owner}"'))
    finally:
        engine.dispose()


def test_grant_refuses_a_member_of_the_database_owner(fresh_db: str, runtime_role: str) -> None:
    # Only the database-owner clause can fire: public is owned by the migrating role,
    # not pg_database_owner, and the runtime role is a member of neither.
    db_owner = f"db_owner_{secrets.token_hex(4)}"
    engine = create_engine(fresh_db)
    try:
        with engine.begin() as connection:
            database = connection.execute(text("SELECT current_database()")).scalar()
            current = connection.execute(text("SELECT current_user")).scalar()
            old_db_owner = connection.execute(
                text(
                    "SELECT datdba::regrole::text FROM pg_database"
                    " WHERE datname = current_database()"
                )
            ).scalar()
            old_schema_owner = connection.execute(
                text("SELECT nspowner::regrole::text FROM pg_namespace WHERE nspname = 'public'")
            ).scalar()
            connection.execute(text(f'CREATE ROLE "{db_owner}" NOLOGIN'))
            connection.execute(text(f'GRANT "{db_owner}" TO "{runtime_role}"'))
            connection.execute(text(f'ALTER SCHEMA public OWNER TO "{current}"'))
            connection.execute(text(f'ALTER DATABASE "{database}" OWNER TO "{db_owner}"'))
        try:
            with pytest.raises(ValueError, match="own the database"):
                migrate.grant_runtime_privileges(fresh_db, runtime_role)
        finally:
            with engine.begin() as connection:
                connection.execute(text(f'ALTER DATABASE "{database}" OWNER TO {old_db_owner}'))
                connection.execute(text(f"ALTER SCHEMA public OWNER TO {old_schema_owner}"))
                connection.execute(text(f'DROP ROLE "{db_owner}"'))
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
