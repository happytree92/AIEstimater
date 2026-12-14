"""Async database access for the API (SQLAlchemy 2 + psycopg 3)."""

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from estimator.db.migrate import head_revision, known_revisions, migration_status


class Database:
    """One engine and session factory per process, plus readiness checks."""

    def __init__(self, database_url: str) -> None:
        self.engine: AsyncEngine = create_async_engine(
            database_url,
            pool_pre_ping=True,
            hide_parameters=True,
            pool_size=5,
            max_overflow=5,
            # Fail readiness probes quickly instead of hanging on an unreachable host.
            connect_args={"connect_timeout": 5},
        )
        self.sessionmaker: async_sessionmaker[AsyncSession] = async_sessionmaker(
            self.engine, expire_on_commit=False
        )
        self.head = head_revision()
        self.known = known_revisions()

    async def check_reachable(self) -> str | None:
        try:
            async with self.engine.connect() as connection:
                await connection.execute(text("SELECT 1"))
        except SQLAlchemyError, OSError:
            return "unreachable"
        return None

    async def check_migrations(self) -> str | None:
        """Ready at this code's head revision or newer (see migration_status)."""
        try:
            async with self.engine.connect() as connection:
                result = await connection.execute(text("SELECT version_num FROM alembic_version"))
                current = result.scalar_one_or_none()
        except SQLAlchemyError, OSError:
            return "unknown (no alembic_version table or database unreachable)"
        return migration_status(current, self.head, self.known)

    async def dispose(self) -> None:
        await self.engine.dispose()
