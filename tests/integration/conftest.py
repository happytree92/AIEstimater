"""Integration tests run against a real PostgreSQL.

Set ESTIMATOR_TEST_DATABASE_URL to an empty, disposable database, for example
postgresql+psycopg://postgres@127.0.0.1:5432/estimator_test. The tests drop and
recreate the schema, so the database name must end in `_test` and the URL must differ
from ESTIMATOR_DATABASE_URL. Without the variable they are skipped, except in CI
(`CI` set), where a missing database is a failure.
"""

import os
from collections.abc import Callable, Iterator

import pytest
from sqlalchemy import create_engine, make_url, text

from estimator.db import migrate


@pytest.fixture(scope="session")
def database_url() -> str:
    url = os.environ.get("ESTIMATOR_TEST_DATABASE_URL", "")
    if not url:
        if os.environ.get("CI"):
            pytest.fail("ESTIMATOR_TEST_DATABASE_URL must be set in CI")
        pytest.skip("ESTIMATOR_TEST_DATABASE_URL not set")
    check_disposable(url, os.environ.get("ESTIMATOR_DATABASE_URL", ""))
    return url


def check_disposable(url: str, app_url: str) -> None:
    """Fail before any test drops a schema in a database that isn't a test database."""
    database = make_url(url).database or ""
    if not database.endswith("_test"):
        pytest.fail("ESTIMATOR_TEST_DATABASE_URL must name a database ending in _test")
    if app_url and make_url(app_url) == make_url(url):
        pytest.fail("ESTIMATOR_TEST_DATABASE_URL must differ from ESTIMATOR_DATABASE_URL")


def reset_schema(database_url: str) -> None:
    """Drop everything, whatever state an earlier test left behind."""
    engine = create_engine(database_url)
    try:
        with engine.begin() as connection:
            connection.execute(text("DROP SCHEMA public CASCADE"))
            connection.execute(text("CREATE SCHEMA public"))
    finally:
        engine.dispose()


class Copies:
    """Starts each test from a copy of a database that was filled once, which is much faster.

    Every copy is a whole new database, so a test sees nothing of the one before it.
    """

    def __init__(self, database_url: str) -> None:
        self.url = make_url(database_url)
        self.database = str(self.url.database)
        self.kept: dict[str, str] = {}  # the database to copy, by what is in it

    def _run(self, *statements: str) -> None:
        engine = create_engine(self.url.set(database="postgres"), isolation_level="AUTOCOMMIT")
        try:
            with engine.connect() as connection:
                for statement in statements:
                    connection.execute(text(statement))
        finally:
            engine.dispose()

    def _copy(self, source: str, target: str) -> None:
        drop = f'DROP DATABASE IF EXISTS "{target}" WITH (FORCE)'
        self._run(drop, f'CREATE DATABASE "{target}" TEMPLATE "{source}"')

    def start(self, name: str, fill: Callable[[str], None] | None = None) -> str:
        """The test database with what `fill` puts into an empty shop. It runs once."""
        url = self.url.render_as_string(hide_password=False)
        if name in self.kept:
            self._copy(self.kept[name], self.database)
            return url
        reset_schema(url)
        migrate.upgrade(url)
        if fill:
            fill(url)
        kept = f"{self.database.removesuffix('_test')}_{name}_test"
        self._copy(self.database, kept)
        self.kept[name] = kept
        return url

    def end(self) -> None:
        self._run(
            *(f'DROP DATABASE IF EXISTS "{kept}" WITH (FORCE)' for kept in self.kept.values())
        )


@pytest.fixture(scope="session")
def copies(database_url: str) -> Iterator[Copies]:
    copies = Copies(database_url)
    yield copies
    copies.end()


@pytest.fixture
def fresh_db(database_url: str, copies: Copies) -> Iterator[str]:
    """A database migrated to head from an empty schema."""
    yield copies.start("empty")
    reset_schema(database_url)
