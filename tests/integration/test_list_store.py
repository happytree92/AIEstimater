"""The table of job lists: rows are only added (ADR-0048). Invented data only."""

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.ext.asyncio import AsyncSession

from estimator.db import migrate
from estimator.db.models import JobList as Row
from estimator.db.session import Database
from estimator.tools.job_lists import Draft, JobList, ListLine
from estimator.tools.list_store import save, set_aside, standing_lists
from estimator.workspace.vehicle import Car
from tests.integration.test_past_invoices import rows
from tests.integration.test_runtime_role import runtime_role

__all__ = ["runtime_role"]

CAMARO = Car(year=2010, make="Chevrolet", model="Camaro", engine="6.2L")
LINES = (
    ListLine(kind="part", description="Lifters", code="LFT-16", unit="ea", quantity=Decimal(16)),
    ListLine(kind="labour", description="Install camshaft", unit="hr"),
)
CAM = Draft("cam list", "Cam swap", CAMARO, LINES)
SHORTER = CAM._replace(lines=LINES[:1])


@asynccontextmanager
async def opened(url: str) -> AsyncIterator[Database]:
    database = Database(url)
    try:
        yield database
    finally:
        await database.dispose()


def run[T](url: str, *steps: Callable[[AsyncSession], Awaitable[T]]) -> list[T]:
    """Each step in a transaction of its own."""

    async def all_steps() -> list[T]:
        found = []
        async with opened(url) as database:
            for step in steps:
                async with database.sessionmaker.begin() as db:
                    found.append(await step(db))
        return found

    return asyncio.run(all_steps())


def stored(url: str) -> list[JobList]:
    return run(url, standing_lists)[0]


def count(url: str) -> int:
    return int(rows(url, "SELECT count(*) AS n FROM job_lists")[0]["n"])


def test_a_list_comes_back_as_it_was_saved(fresh_db: str) -> None:
    assert run(fresh_db, lambda db: save(db, CAM)) == [True]
    (found,) = stored(fresh_db)
    assert found[1:] == ("cam list", "Cam swap", CAMARO, LINES, False)
    (row,) = rows(fresh_db, "SELECT lines, car FROM job_lists")
    assert row["lines"][0]["quantity"] == "16"
    assert row["lines"][1]["quantity"] is None


def test_the_same_list_adds_nothing_and_another_counts(fresh_db: str) -> None:
    said = run(
        fresh_db,
        lambda db: save(db, CAM),
        lambda db: save(db, CAM._replace(name="Cam List")),
        lambda db: save(db, SHORTER),
        lambda db: save(db, CAM),
    )
    assert said == [True, False, True, True], "the one before the newest is no reason to skip"
    assert count(fresh_db) == 3
    assert [one.lines for one in stored(fresh_db)] == [LINES]


def test_setting_aside_adds_a_row_once(fresh_db: str) -> None:
    run(fresh_db, lambda db: save(db, SHORTER), lambda db: save(db, CAM))
    (known,) = stored(fresh_db)
    aside = run(fresh_db, lambda db: set_aside(db, known), lambda db: set_aside(db, known))
    assert aside == [True, False]
    assert count(fresh_db) == 3
    assert stored(fresh_db) == [], "the older one doesn't come back"
    assert run(fresh_db, lambda db: save(db, CAM)) == [True]
    assert len(stored(fresh_db)) == 1


def test_a_list_that_changed_meanwhile_is_not_set_aside(fresh_db: str) -> None:
    run(fresh_db, lambda db: save(db, CAM))
    (known,) = stored(fresh_db)
    run(fresh_db, lambda db: save(db, SHORTER))
    assert run(fresh_db, lambda db: set_aside(db, known)) == [False]
    assert [one.lines for one in stored(fresh_db)] == [LINES[:1]]


def test_two_at_once_add_one_row(fresh_db: str) -> None:
    async def both() -> list[bool]:
        async with opened(fresh_db) as database:

            async def one() -> bool:
                async with database.sessionmaker.begin() as db:
                    added = await save(db, CAM)
                    await asyncio.sleep(0.2)  # the other one waits for this to end
                    return added

            return list(await asyncio.gather(one(), one()))

    assert sorted(asyncio.run(both())) == [False, True]
    assert count(fresh_db) == 1


def test_a_row_that_this_version_cant_read_is_no_list(fresh_db: str) -> None:
    """Nor does it bring back the older one that it replaced."""
    run(fresh_db, lambda db: save(db, SHORTER))
    run(fresh_db, lambda db: save(db, CAM._replace(name="other list")))

    async def newer(db: AsyncSession) -> None:
        values = {"name": "cam list", "work": "Cam swap", "set_aside": False}
        car = CAMARO.model_dump(mode="json")
        db.add(Row(**values, car=car, lines=[{"kind": "kit", "description": "Cam"}]))
        db.add(Row(**values, car={"make": ["?"]}, lines=[]))

    run(fresh_db, newer)
    assert [one.name for one in stored(fresh_db)] == ["other list"]


def test_the_app_can_save_and_read_with_its_rights_on_a_server(
    fresh_db: str, runtime_role: str
) -> None:
    migrate.grant_runtime_privileges(fresh_db, runtime_role)

    async def as_the_app(db: AsyncSession) -> list[JobList]:
        await db.execute(text(f'SET LOCAL ROLE "{runtime_role}"'))
        assert await save(db, CAM)
        (known,) = await standing_lists(db)
        assert await set_aside(db, known)
        return await standing_lists(db)

    assert run(fresh_db, as_the_app) == [[]]
    assert count(fresh_db) == 2
    engine = create_engine(fresh_db)
    try:
        for change in ("ALTER TABLE job_lists ADD COLUMN extra int", "DROP TABLE job_lists"):
            with engine.connect() as connection:
                connection.execute(text(f'SET ROLE "{runtime_role}"'))
                with pytest.raises(ProgrammingError, match="must be owner"):
                    connection.execute(text(change))
    finally:
        engine.dispose()
