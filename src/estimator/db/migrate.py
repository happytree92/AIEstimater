"""Run Alembic migrations programmatically. The migrations ship inside the package.

Usage (the `migrate` service runs `upgrade` from M2):

    python -m estimator.db.migrate upgrade [revision]    # default: head
    python -m estimator.db.migrate downgrade <revision>  # e.g. base, -1
    python -m estimator.db.migrate current
    python -m estimator.db.migrate head

Reads ESTIMATOR_DATABASE_URL. Migrations follow expand/contract (plan §2.3).
"""

import sys
from collections.abc import Sequence

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory

from estimator.settings import DatabaseSettings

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
    return None


def upgrade(database_url: str, revision: str = "head") -> None:
    command.upgrade(alembic_config(database_url), revision)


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
    url = DatabaseSettings().database_url.get_secret_value()
    if action == "upgrade":
        upgrade(url, rest[0] if rest else "head")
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
