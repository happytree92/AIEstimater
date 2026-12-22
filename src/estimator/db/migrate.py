"""Run Alembic migrations programmatically. The migrations ship inside the package.

Usage (the `migrate` service runs `upgrade` from M2):

    python -m estimator.db.migrate upgrade [revision]    # default: head
    python -m estimator.db.migrate downgrade <revision>  # e.g. base, -1
    python -m estimator.db.migrate current
    python -m estimator.db.migrate head

Reads ESTIMATOR_DATABASE_URL, which in production logs in as the role that owns the schema.
If ESTIMATOR_DB_RUNTIME_ROLE is set, `upgrade` then grants that role data access only
(plan §8.1). Migrations follow expand/contract (plan §2.3).
"""

import sys
from collections.abc import Sequence

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, text

from estimator.settings import DatabaseSettings, is_safe_role_name

SCRIPT_LOCATION = "estimator.db:migrations"


def alembic_config(database_url: str) -> Config:
    config = Config()
    config.set_main_option("script_location", SCRIPT_LOCATION)
    # Passed as an attribute, not a config option: configparser would mangle `%`.
    config.attributes["database_url"] = database_url
    return config


def _scripts() -> ScriptDirectory:
    return ScriptDirectory.from_config(alembic_config(""))


def head_revision() -> str:
    head = _scripts().get_current_head()
    if head is None:  # pragma: no cover - the package always ships migrations
        raise RuntimeError("no migrations found")
    return head


def known_revisions() -> frozenset[str]:
    return frozenset(script.revision for script in _scripts().walk_revisions())


def is_newer(revision: str, head: str) -> bool:
    """Revisions are numbered. Anything else that this code doesn't know is damage."""
    return revision.isdecimal() and int(revision) > int(head)


def migration_status(current: str | None, head: str, known: frozenset[str]) -> str | None:
    """Readiness verdict for the schema revision `current`. None means ready.

    A revision this code doesn't know is newer than it: that is the rollback case
    (app N-1 on schema N), which expand/contract migrations keep working.
    """
    if current == head:
        return None
    if current is None:
        return f"not migrated (expected {head})"
    if current in known:
        return f"behind (current {current}, expected {head})"
    return None if is_newer(current, head) else f"unknown revision {current} (expected {head})"


def current_revision(database_url: str) -> str | None:
    engine = create_engine(database_url)
    try:
        with engine.connect() as connection:
            return MigrationContext.configure(connection).get_current_revision()
    finally:
        engine.dispose()


def upgrade(database_url: str, revision: str = "head") -> None:
    """Apply migrations. After a rollback the schema is newer than this code: leave it alone.

    Alembic fails on a revision it doesn't know, which would stop a rolled-back API from
    starting.
    """
    if revision == "head":
        current, head = current_revision(database_url), head_revision()
        if current is not None and is_newer(current, head):
            print(f"schema {current} is newer than this version ({head}): nothing to migrate")
            return
    command.upgrade(alembic_config(database_url), revision)


def grant_runtime_privileges(database_url: str, role: str) -> None:
    """Give `role` data access only, as plan §8.1 asks of the api and worker roles.

    SELECT, INSERT, UPDATE and DELETE on every table and USAGE and SELECT on every sequence
    in the public schema, but only SELECT on alembic_version (readiness reads it), and no
    CREATE on the schema. Whatever else the role held on those tables and sequences
    (TRUNCATE, REFERENCES, TRIGGER, MAINTAIN, granted by hand or by an init script) is
    revoked first, in the same transaction, so every upgrade restores exactly this set.
    Refused: the migrating role itself, a missing role, a superuser, and a role that holds
    the owner's rights through membership (of the migrating role, or of the owner of the
    database or of the public schema).
    Run after every upgrade, so new tables are covered; idempotent.
    """
    if not is_safe_role_name(role):
        raise ValueError("invalid role name")
    engine = create_engine(database_url)
    try:
        with engine.begin() as connection:
            if connection.execute(text("SELECT current_user")).scalar() == role:
                # Revoking from the owner itself would stop it recording migrations.
                raise ValueError("the runtime role must differ from the migrating role")
            superuser = connection.execute(
                text("SELECT rolsuper FROM pg_roles WHERE rolname = :role"), {"role": role}
            ).scalar()
            if superuser is None:
                raise ValueError("the runtime role does not exist")
            if superuser:
                # A superuser bypasses every privilege check: granting would mean nothing.
                raise ValueError("the runtime role must not be a superuser")
            owner_rights = connection.execute(
                text(
                    "SELECT pg_has_role(:role, current_user, 'MEMBER')"
                    " OR EXISTS (SELECT 1 FROM pg_database d"
                    "   WHERE d.datname = current_database()"
                    "   AND pg_has_role(:role, d.datdba, 'MEMBER'))"
                    " OR EXISTS (SELECT 1 FROM pg_namespace n"
                    "   WHERE n.nspname = 'public' AND pg_has_role(:role, n.nspowner, 'MEMBER'))"
                ),
                {"role": role},
            ).scalar()
            if owner_rights:
                # Through membership it would hold the owner's rights, which no REVOKE on
                # the role itself removes: ALTER, DROP, TRUNCATE, writing alembic_version.
                raise ValueError(
                    "the runtime role must not be a member of the migrating role or own "
                    "the database or the public schema"
                )
            # The name passed is_safe_role_name (no reserved names, no quotes) and is quoted
            # as an identifier, so it can only name this one role.
            quoted = connection.dialect.identifier_preparer.quote(role)
            for statement in (
                f"REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {quoted}",
                f"REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM {quoted}",
                f"GRANT USAGE ON SCHEMA public TO {quoted}",
                f"REVOKE CREATE ON SCHEMA public FROM {quoted}",
                f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {quoted}",
                f"REVOKE INSERT, UPDATE, DELETE ON alembic_version FROM {quoted}",
                f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {quoted}",
            ):
                connection.execute(text(statement))
    finally:
        engine.dispose()


def downgrade(database_url: str, revision: str) -> None:
    command.downgrade(alembic_config(database_url), revision)


def main(argv: Sequence[str]) -> int:
    usage = "usage: python -m estimator.db.migrate upgrade [rev] | downgrade <rev> | current | head"
    if not argv or argv[0] not in {"upgrade", "downgrade", "current", "head"}:
        print(usage, file=sys.stderr)
        return 2
    action, *rest = argv
    if action == "head":
        print(head_revision())
        return 0
    settings = DatabaseSettings()
    url = settings.database_url.get_secret_value()
    if action == "upgrade":
        upgrade(url, rest[0] if rest else "head")
        if settings.db_runtime_role:
            grant_runtime_privileges(url, settings.db_runtime_role)
    elif action == "downgrade":
        if not rest:
            print(usage, file=sys.stderr)
            return 2
        downgrade(url, rest[0])
    else:
        command.current(alembic_config(url))
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main(sys.argv[1:]))
