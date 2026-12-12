"""Alembic environment. Uses a synchronous psycopg connection: no event loop needed."""

from alembic import context
from sqlalchemy import create_engine
from sqlalchemy.pool import NullPool

from estimator.db.models import Base
from estimator.settings import DatabaseSettings

config = context.config
target_metadata = Base.metadata


def _database_url() -> str:
    url = config.attributes.get("database_url")
    if isinstance(url, str) and url:
        return url
    return DatabaseSettings().database_url.get_secret_value()


def run_offline() -> None:
    context.configure(
        url=_database_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_online() -> None:
    engine = create_engine(_database_url(), poolclass=NullPool)
    try:
        with engine.connect() as connection:
            context.configure(
                connection=connection, target_metadata=target_metadata, compare_type=True
            )
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()


if context.is_offline_mode():  # pragma: no cover - offline SQL generation is a dev aid
    run_offline()
else:
    run_online()
