"""A page of repair information for one quote: read it, and add what the owner ticks (ADR-0053).

The browser sends the page with each question. It stays in memory, and nothing here writes to the
database: the quote is saved as usual, with the lines that the owner chose.
"""

from collections.abc import Sequence
from typing import Any

from fastapi import HTTPException
from pydantic import Field
from starlette.concurrency import run_in_threadpool

from estimator.engine.preview import Kind, Record
from estimator.ingest import repair_page as pages
from estimator.ingest.repair_page import PageError, Row, includes, name_words
from estimator.workspace.documents import bare_code
from estimator.workspace.history import FileData, read
from estimator.workspace.vehicle import Entered

SOURCE = "Repair page"


class OnQuote(Record):
    """A line of the quote. Its price isn't asked for, so an unfinished quote is fine."""

    line_id: str = Field(min_length=1, max_length=64)
    kind: Kind
    description: str = Field(default="", max_length=500)
    code: str = Field(default="", max_length=160)
    counted: bool = False  # whether it has a quantity


class Question(Record):
    pdf: FileData
    car: Entered = None
    lines: tuple[OnQuote, ...] = Field(default=(), max_length=500)
    chosen: tuple[int, ...] = Field(default=(), max_length=200)  # rows to add. None: only show


def _same(row: Row, line: OnQuote) -> bool:
    """Whether the quote already has this row as a line."""
    if line.kind != row.kind:
        return False
    if row.code and line.code:
        return bare_code(row.code) == bare_code(line.code)
    return name_words(row.name) == name_words(line.description)


def _blocked(row: Row, rows: Sequence[Row], lines: Sequence[OnQuote]) -> str:
    """Why this row can't go on the quote as it is now, or ""."""
    if row.kind == "labour":
        work = [line for line in lines if line.kind == "labour" and not _same(row, line)]
        for line in work:
            if includes(row, line.description):
                return (
                    f"Includes “{line.description}”, which is a line of its own. Remove that first."
                )
            for other in rows:
                if other.kind == "labour" and _same(other, line) and includes(other, row.name):
                    return f"Already included in “{line.description}”."
    elif any(row.code and _same(row, line) and line.code for line in lines):
        return "Already on the quote."
    return ""


def _shown(at: int, row: Row, rows: Sequence[Row], lines: Sequence[OnQuote]) -> dict[str, Any]:
    line = next((number for number, line in enumerate(lines, 1) if _same(row, line)), None)
    return {
        "kind": row.kind,
        "name": row.name,
        "hours": row.hours,
        "quantity": row.quantity,
        "unit": row.unit,
        "code": row.code,
        "new_each_time": row.once,
        "includes": row.includes,
        "line": line,
        "blocked": _blocked(row, rows, lines),
        # Ticking one of these leaves no room for this one.
        "included_in": [
            other
            for other, one in enumerate(rows)
            if other != at and row.kind == "labour" and includes(one, row.name)
        ],
    }


def _change(row: Row, lines: Sequence[OnQuote]) -> dict[str, Any]:
    """What to write on a line, and on which one. A new line if `line_id` is None."""
    line = next((line for line in lines if _same(row, line)), None)
    values: dict[str, Any] = {"reference": f"{SOURCE}: {row.words}"[:160]}
    if row.kind == "labour":
        values |= {"quantity": row.hours, "hours_confirmed": True, "source": SOURCE}
    else:
        if line is None or not line.counted:
            values["quantity"] = row.quantity
        if line is None or not line.code:
            values["code"] = row.code
        if line is None:
            values["unit"] = row.unit
    if line is None:
        values["description"] = row.name
    return {"line_id": line.line_id if line else None, "kind": row.kind, "values": values}


async def answer(question: Question) -> dict[str, Any]:
    _, data = await run_in_threadpool(read, question.pdf, "repair")
    try:
        page = await run_in_threadpool(pages.read, data["pages"], question.car)
    except PageError as exc:
        raise HTTPException(400, str(exc)) from None
    rows, lines = page.rows, question.lines
    shown = [_shown(at, row, rows, lines) for at, row in enumerate(rows)]
    chosen = sorted(set(question.chosen))
    if any(not 0 <= at < len(rows) for at in chosen):
        raise HTTPException(400, "The page has changed. Choose it again.")
    for at in chosen:
        if why := shown[at]["blocked"]:
            raise HTTPException(400, f"{rows[at].name}: {why}")
    if both := pages.twice(rows, chosen):
        one, other = (rows[at].name for at in both)
        raise HTTPException(400, f"“{one}” already includes “{other}”. Take one of them.")
    return {
        "vehicle": page.vehicle,
        "left_out": page.left_out,
        "unread": page.unread,
        "rows": shown,
        "changes": [_change(rows[at], lines) for at in chosen],
    }
