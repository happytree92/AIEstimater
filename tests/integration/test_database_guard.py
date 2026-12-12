"""The integration fixtures refuse to wipe a database that isn't a test database."""

import pytest

from tests.integration.conftest import check_disposable

TEST_URL = "postgresql+psycopg://u@db.example:5432/estimator_test"


def test_accepts_a_dedicated_test_database() -> None:
    check_disposable(TEST_URL, "postgresql+psycopg://u@db.example:5432/estimator")


@pytest.mark.parametrize(
    ("url", "app_url"),
    [
        ("postgresql+psycopg://u@db.example:5432/estimator", ""),
        ("postgresql+psycopg://u@db.example:5432/", ""),
        (TEST_URL, TEST_URL),
    ],
    ids=["not-a-test-name", "no-database", "same-as-app"],
)
def test_refuses_other_databases(url: str, app_url: str) -> None:
    with pytest.raises(pytest.fail.Exception):
        check_disposable(url, app_url)
