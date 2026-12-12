"""Integration tests run against a real PostgreSQL.

Set ESTIMATOR_TEST_DATABASE_URL to an empty, disposable database, for example
postgresql+psycopg://postgres@127.0.0.1:5432/estimator_test. The tests drop and
recreate the schema, so the database name must end in `_test` and the URL must differ
from ESTIMATOR_DATABASE_URL. Without the variable they are skipped, except in CI
(`CI` set), where a missing database is a failure.
"""

import os
from collections.abc import Iterator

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


@pytest.fixture
def fresh_db(database_url: str) -> Iterator[str]:
    """A database migrated to head from an empty schema."""
    reset_schema(database_url)
    migrate.upgrade(database_url)
    yield database_url
    reset_schema(database_url)
