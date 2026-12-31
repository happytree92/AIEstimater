"""Save and read the shop's job lists (ADR-0048). Rows are only added, never changed or deleted.

Nothing of a list goes to the log.
"""

from pydantic import ValidationError
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from estimator.db.models import JobList as Row
from estimator.observability.logging import get_logger
from estimator.tools.job_lists import Draft, JobList, ListLine, replaced, same_draft, standing
from estimator.workspace.documents import saved
from estimator.workspace.vehicle import Car

log = get_logger(__name__)


def _read(row: Row) -> JobList | None:
    """The list in this row, also if a newer version saved it with more fields."""
    try:
        car = saved(Car, row.car)
    except ValidationError:
        log.error("job_list_unreadable", job_list=row.id)
        return None
    try:
        lines, aside = tuple(saved(ListLine, line) for line in row.lines), row.set_aside
    except ValidationError, TypeError:
        # It still takes the place of the one before it, which the owner has replaced.
        log.error("job_list_unreadable", job_list=row.id)
        lines, aside = (), True
    return JobList(row.id, row.name, row.work, car, lines, aside)


async def standing_lists(db: AsyncSession) -> list[JobList]:
    """The lists that count, the newest first."""
    found = map(_read, await db.scalars(select(Row).order_by(Row.id.desc())))
    return standing(one for one in found if one is not None)


async def _lock(db: AsyncSession) -> None:
    """Until this is saved, others wait to save and can still read."""
    await db.execute(text("LOCK TABLE job_lists IN SHARE ROW EXCLUSIVE MODE"))


async def save(db: AsyncSession, new: Draft) -> bool:
    """Add the list. False if the newest of its name and vehicle already is the same."""
    await _lock(db)
    known = replaced(new, await standing_lists(db))
    if known is not None and same_draft(new, known):
        return False
    _add(db, new, aside=False)
    await db.flush()
    return True


async def set_aside(db: AsyncSession, known: JobList) -> bool:
    """Add a row that ends this list. False if it isn't the newest any more."""
    await _lock(db)
    if known.number not in {one.number for one in await standing_lists(db)}:
        return False
    _add(db, Draft(known.name, known.work, known.car, known.lines), aside=True)
    await db.flush()
    return True


def _add(db: AsyncSession, new: Draft, *, aside: bool) -> None:
    db.add(
        Row(
            name=new.name,
            work=new.work,
            car=new.car.model_dump(mode="json"),
            lines=[line.model_dump(mode="json") for line in new.lines],
            set_aside=aside,
        )
    )
