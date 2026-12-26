"""Keep past invoices from a QuickBooks file, and load the file again (docs/workspace.md).

`quickbooks` reads the file. Checking and saving name an invoice only
by its number. The list shows its items and descriptions, to administrators only.
"""

import re
from collections import Counter, defaultdict
from collections.abc import Iterable
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from hashlib import sha256
from typing import Annotated, Any, Literal

from fastapi import HTTPException
from pydantic import BeforeValidator
from sqlalchemy import (
    ARRAY,
    BigInteger,
    ColumnElement,
    any_,
    func,
    insert,
    literal,
    or_,
    select,
    text,
    true,
    update,
)
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import defer
from starlette.concurrency import run_in_threadpool

from estimator.db.models import ImportedInvoice, Reconciliation
from estimator.engine.preview import Record
from estimator.workspace.documents import Short, saved
from estimator.workspace.quickbooks import (
    READER_VERSION,
    SHORT,
    InvoiceRow,
    PastInvoice,
    Reading,
    content,
    read_invoices,
)

type Known = dict[str, ImportedInvoice]  # by the number in small letters, without the lines
type Show = Literal["all", "off", "flagged", "duplicates"]

PAGE = 25
LOOK = ("amount", "removed")  # flags of a row that the owner should look at


class Upload(Record):
    content: str  # the reader says if it is too large
    checked: str = ""  # from the answer to a check of this file. With it, the file is saved


def _storable(ref: object) -> object:
    """Without what the database can't hold, so that such a number is only an unknown one."""
    return re.sub("[\x00\ud800-\udfff]", "\ufffd", ref) if isinstance(ref, str) else ref


class Choice(Record):
    ref: Annotated[Short, BeforeValidator(_storable)]
    off: bool


async def load(db: AsyncSession, body: Upload) -> dict[str, Any]:
    """Say what the file would change. Change it if the owner confirms what was checked."""
    checked = sha256(body.content.encode()).hexdigest()
    if body.checked and body.checked != checked:
        raise HTTPException(409, "This is not the file that was checked. Check it again.")
    try:
        reading = await run_in_threadpool(read_invoices, body.content)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    refused = [found.model_dump() for found in reading.refused]
    latest = datetime.now(UTC).date() + timedelta(days=1)  # tomorrow has begun in some time zones
    usable: dict[str, PastInvoice] = {}
    for found in reading.invoices:
        if found.day <= latest:
            usable[found.ref.casefold()] = found
        else:
            refused.append({"ref": found.ref, "reason": "The invoice_date is in the future."})
    if body.checked:
        # Until this is saved, others wait to save and can still read. Without it, two
        # confirmations at once would both add the invoices that neither has found.
        await db.execute(text("LOCK TABLE past_invoices IN SHARE ROW EXCLUSIVE MODE"))
    without = defer(ImportedInvoice.lines), defer(ImportedInvoice.notes)
    rows = await db.scalars(select(ImportedInvoice).options(*without))
    known = {row.ref.casefold(): row for row in rows}
    pairs = await _pairs(db)
    paired = usable.keys() & pairs.keys()
    old = usable.keys() & known.keys() - paired
    changed = {key for key in old if _changed(known[key], usable[key])}
    added = usable.keys() - old - paired
    answer = {
        "checked": checked,
        "new": len(added),
        "unchanged": len(old - changed),
        "changed": [found.ref for key, found in usable.items() if key in changed],
        "paired": [found.ref for key, found in usable.items() if key in paired],
        "refused": refused,
        "duplicates": await _duplicates(db, usable, known, pairs),
    }
    if body.checked:
        shared = _shared(reading, known)
        for row in known.values():
            row.flags = _flags(row, shared)
        new = [found for key, found in usable.items() if key in added]
        if new:
            values = await run_in_threadpool(lambda: [_columns(found, shared) for found in new])
            await db.execute(insert(ImportedInvoice), values)
    return answer


async def _pairs(db: AsyncSession) -> dict[str, Decimal]:
    """What was paid for each invoice that a pair of PDFs holds."""
    total = Reconciliation.review["invoice"]["total"].astext
    rows = await db.execute(select(Reconciliation.invoice_ref, total))
    return {ref.casefold(): Decimal(paid) for ref, paid in rows}


def _changed(old: ImportedInvoice, found: PastInvoice) -> bool:
    if old.reader_version == READER_VERSION:
        return old.digest != found.digest
    # Another version cleans or compares in another way. What was paid, and when, stays the same.
    before = (old.day, old.subtotal, old.tax, old.total)
    return before != (found.day, found.subtotal, found.tax, found.total)


async def _duplicates(
    db: AsyncSession, usable: dict[str, PastInvoice], known: Known, pairs: dict[str, Decimal]
) -> list[list[str]]:
    """Numbers that may be the same invoice, in the file or saved. One of them is in the file."""
    # What is left out, or will be when it is saved, is no doubt any more.
    out = {key for key, row in known.items() if row.off}
    out |= {key for key, found in usable.items() if found.off and key not in known}
    usable = {key: found for key, found in usable.items() if key not in out}
    known = {key: row for key, row in known.items() if key not in out}
    paid: defaultdict[Any, set[str]] = defaultdict(set)
    for key, found in usable.items():
        paid[found.day, found.total].add(key)
    # The lines are most of the table. They matter only where another number has the same total.
    ids = [row.id for key, row in known.items() if paid.get((row.day, row.total), {key}) != {key}]
    rows = select(ImportedInvoice.ref, ImportedInvoice.lines).where(_one_of(ids))
    alike = (await db.execute(rows)).all()

    def compare() -> list[list[str]]:
        found = ((row.ref, row.day, row.total, row.rows) for row in usable.values())
        groups = _alike(found, pairs)
        for ref, lines in alike:
            row = known[ref.casefold()]
            same = content(row.day, row.total, [saved(InvoiceRow, line) for line in lines])
            if same in groups:
                groups[same].setdefault(ref.casefold(), ref)
        return [list(refs.values()) for refs in groups.values() if len(refs) > 1]

    return await run_in_threadpool(compare)


def _one_of(ids: Iterable[int]) -> ColumnElement[bool]:
    return ImportedInvoice.id == any_(literal([*ids], ARRAY(BigInteger)))


def _alike(
    invoices: Iterable[tuple[str, date, Decimal, Iterable[InvoiceRow]]], pairs: dict[str, Decimal]
) -> dict[Any, dict[str, str]]:
    """The numbers with the same content, each by the number in small letters."""
    groups: dict[Any, dict[str, str]] = {}
    # A pair has no day. INV 8100 may be the pair 8100 if the total is the same too.
    same_digits: defaultdict[Any, list[str]] = defaultdict(list)
    for ref, total in pairs.items():
        same_digits[_digits(ref), total].append(ref)
    for ref, day, total, rows in invoices:
        group = groups.setdefault(content(day, total, rows), {})
        group[ref.casefold()] = ref
        for other in same_digits.get((_digits(ref), total), ()):
            group.setdefault(other, other)
    return groups


def _digits(ref: str) -> str:
    return re.sub("[^0-9]", "", ref)


def _shared(reading: Reading, known: Known) -> set[str]:
    """The estimates that belong to more than one invoice. Each may hold only some of the hours."""
    refs: defaultdict[str, set[str]] = defaultdict(set)
    rows: list[ImportedInvoice | PastInvoice] = [*known.values(), *reading.invoices]
    for row in rows:
        for number in row.estimates:
            refs[number.casefold()].add(row.ref.casefold())
    # The reader has also seen the invoices that it refused.
    flagged = [found for found in reading.invoices if "estimate" in found.flags]
    return {number.casefold() for found in flagged for number in found.estimates} | {
        number for number, invoices in refs.items() if len(invoices) > 1
    }


def _flags(row: ImportedInvoice | PastInvoice, shared: set[str]) -> list[str]:
    alone = shared.isdisjoint(number.casefold() for number in row.estimates)
    return [*row.flags] if alone or "estimate" in row.flags else [*row.flags, "estimate"]


def _columns(found: PastInvoice, shared: set[str]) -> dict[str, Any]:
    return found.model_dump(exclude={"rows"}) | {
        "lines": [row.model_dump(mode="json") for row in found.rows],
        "flags": _flags(found, shared),
        "reader_version": READER_VERSION,
    }


async def leave_out(db: AsyncSession, body: Choice) -> dict[str, Any]:
    """The owner decides whether an invoice counts. A file never changes that again."""
    ref = await db.scalar(
        update(ImportedInvoice)
        .where(func.lower(ImportedInvoice.ref) == body.ref.lower())
        .values(off=body.off)
        .returning(ImportedInvoice.ref)
    )
    if ref is None:
        raise HTTPException(404, "There is no saved invoice with this number.")
    return {"ref": ref, "off": body.off}


async def listed(db: AsyncSession, show: Show, page: int) -> dict[str, Any]:
    """One page of the saved invoices, with only what the owner recognizes them by."""
    same = await _same(db)
    marked = [ImportedInvoice.lines.contains([{"flags": [flag]}]) for flag in LOOK]
    wanted: dict[Show, ColumnElement[bool]] = {
        "all": true(),
        "off": ImportedInvoice.off.is_(True),
        "flagged": ImportedInvoice.off.is_(False) & or_(ImportedInvoice.flags != [], *marked),
        "duplicates": _one_of(same),
    }
    rows = await db.scalars(
        select(ImportedInvoice)
        .where(wanted[show])
        .order_by(ImportedInvoice.day.desc(), ImportedInvoice.ref)
        .offset((page - 1) * PAGE)
        .limit(PAGE)
    )
    return {
        "count": await db.scalar(
            select(func.count()).select_from(ImportedInvoice).where(wanted[show])
        ),
        "invoices": [_brief(row, same.get(row.id, {})) for row in rows],
    }


async def _same(db: AsyncSession) -> dict[int, dict[str, str]]:
    """The group of each saved invoice that may be there twice. What is left out is in none."""
    columns = ImportedInvoice.id, ImportedInvoice.ref, ImportedInvoice.day, ImportedInvoice.total
    used = (await db.execute(select(*columns).where(ImportedInvoice.off.is_(False)))).all()
    pairs = await _pairs(db)
    # The lines are most of the table, so only those that can matter are read.
    paid = Counter((day, total) for _, _, day, total in used)
    in_pairs = {(_digits(ref), total) for ref, total in pairs.items()}
    ids = [
        key
        for key, ref, day, total in used
        if paid[day, total] > 1 or (_digits(ref), total) in in_pairs
    ]
    rows = (await db.execute(select(*columns, ImportedInvoice.lines).where(_one_of(ids)))).all()

    def compare() -> dict[int, dict[str, str]]:
        found = {
            key: (ref, day, total, [saved(InvoiceRow, line) for line in lines])
            for key, ref, day, total, lines in rows
        }
        groups = _alike(found.values(), pairs)
        by_id = {key: groups[content(*what)] for key, (_, *what) in found.items()}
        return {key: group for key, group in by_id.items() if len(group) > 1}

    return await run_in_threadpool(compare)


def _brief(row: ImportedInvoice, group: dict[str, str]) -> dict[str, Any]:
    lines = [saved(InvoiceRow, line) for line in row.lines]
    dearest = sorted(lines, key=lambda line: line.amount, reverse=True)
    items = dict.fromkeys(line.item or line.description[:SHORT] for line in dearest)
    marked = [flag for flag in LOOK if any(flag in line.flags for line in lines)]
    return {
        "ref": row.ref,
        "day": row.day,
        "total": str(row.total),
        "rows": len(lines),
        "items": [text for text in items if text][:3],
        "off": row.off,
        "flags": [*dict.fromkeys([*row.flags, *marked])],
        "duplicates": [ref for ref in group.values() if ref != row.ref],
    }
