"""Keep past invoices from a QuickBooks file, and load the file again (docs/workspace.md).

`quickbooks` reads the file. Checking and saving name an invoice only
by its number. The list shows its items and descriptions, to administrators only.
"""

import re
from collections import Counter, defaultdict
from collections.abc import Collection, Iterable, Sequence
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from functools import lru_cache
from hashlib import sha256
from json import loads
from typing import Annotated, Any, Literal

from fastapi import HTTPException
from pydantic import BeforeValidator, StrictBool
from sqlalchemy import (
    ARRAY,
    BigInteger,
    ColumnElement,
    Row,
    Text,
    and_,
    any_,
    cast,
    column,
    func,
    insert,
    literal,
    or_,
    select,
    text,
    true,
    update,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import defer
from starlette.concurrency import run_in_threadpool

from estimator.db.models import ImportedInvoice, Part, Reconciliation, Shop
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
    row_kind,
)
from estimator.workspace.similar import PastJob, part_number, part_numbers, says_more
from estimator.workspace.vehicle import Car, Entered, compare

type Known = dict[str, ImportedInvoice]  # by the number in small letters, without the lines
type Show = Literal["all", "off", "flagged", "duplicates"]

PAGE = 25
LOOK = ("amount", "removed")  # flags of a row that the owner should look at


class Upload(Record):
    content: str  # the reader says if it is too large
    checked: str = ""  # from the answer to a check of this file. With it, the file is saved
    replace: StrictBool = False  # also the saved invoices that say something else now


def _storable(ref: object) -> object:
    """Without what the database can't hold, so that such a number is only an unknown one."""
    return re.sub("[\x00\ud800-\udfff]", "\ufffd", ref) if isinstance(ref, str) else ref


class Choice(Record):
    ref: Annotated[Short, BeforeValidator(_storable)]
    off: bool


class Vehicle(Record):
    ref: Annotated[Short, BeforeValidator(_storable)]
    car: Entered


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
    if reading.ordinary:
        answer["ordinary"] = True  # so its totals are before tax
    if body.checked:
        shared = _shared(reading, known)
        for row in known.values():
            row.flags = _flags(row, shared)
        new = [found for key, found in usable.items() if key in added]
        if new:
            values = await run_in_threadpool(lambda: [_columns(found, shared) for found in new])
            await db.execute(insert(ImportedInvoice), values)
        if body.replace:
            for key in changed:
                _replace(known[key], usable[key], shared)
            answer |= {"changed": [], "replaced": len(changed)}
    return answer


def _replace(old: ImportedInvoice, found: PastInvoice, shared: set[str]) -> None:
    """What the file says now. The owner's choice stays, and so does a vehicle that it had."""
    for name, value in _columns(found, shared).items():
        if name not in ("off", "car") or (name == "car" and old.car is None):
            setattr(old, name, value)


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


def _keys(ref: str, total: Decimal) -> tuple[Any, Any]:
    """By its number, or as a possible copy: INV 8100 may be 8100 if the total is the same."""
    return ref.casefold(), (_digits(ref), total)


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


async def enter_vehicle(db: AsyncSession, body: Vehicle) -> dict[str, Any]:
    """The owner says which vehicle an invoice was for. No file changes that again."""
    row = await db.scalar(
        select(ImportedInvoice).where(func.lower(ImportedInvoice.ref) == body.ref.lower())
    )
    if row is None:
        raise HTTPException(404, "There is no saved invoice with this number.")
    row.car = body.car.model_dump(mode="json") if body.car else None
    row.flags = [flag for flag in row.flags if flag != "vehicle"]
    return {"ref": row.ref, "vehicle": body.car.text() if body.car else ""}


async def listed(db: AsyncSession, show: Show, page: int, query: str = "") -> dict[str, Any]:
    """One page of the saved invoices, and of those only what holds every word of the query."""
    same = await _same(db)
    marked = [ImportedInvoice.lines.contains([{"flags": [flag]}]) for flag in LOOK]
    wanted: dict[Show, ColumnElement[bool]] = {
        "all": true(),
        "off": ImportedInvoice.off.is_(True),
        "flagged": ImportedInvoice.off.is_(False) & or_(ImportedInvoice.flags != [], *marked),
        "duplicates": _one_of(same),
    }
    table = ImportedInvoice
    told = [cast(part, Text) for part in (table.car, table.lines, table.notes)]
    text_of = func.lower(func.concat_ws(" ", table.ref, table.vehicle_text, *told))
    names = [text_of.contains(word, autoescape=True) for word in query.lower().split()[:8]]
    wanted[show] = and_(wanted[show], *names)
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
        "vehicle": saved(Car, row.car).text() if row.car else "",
        "car": row.car,
        "lines": [
            {
                "text": " · ".join(filter(None, (line.item, line.description))),
                "quantity": f"{line.quantity.normalize():f}",
                "amount": str(line.amount),
            }
            for line in lines
        ],
        "off": row.off,
        "flags": [*dict.fromkeys([*row.flags, *marked])],
        "duplicates": [ref for ref in group.values() if ref != row.ref],
    }


# --- What they lend to a quote --------------------------------------------------------------

_DOUBTFUL = {"amount", "negative", "zero"}  # flags of a row that says nothing about its price


def _any(codes: Collection[str]) -> ColumnElement[Any]:
    # As one value, because thousands of them are too many for a list. No part number has a space.
    return any_(func.string_to_array(literal(" ".join(codes)), " "))


async def _lines(db: AsyncSession, ids: Collection[int]) -> dict[int, list[dict[str, Any]]]:
    rows = select(ImportedInvoice.id, ImportedInvoice.lines).where(_one_of(ids))
    return {row.id: row.lines for row in await db.execute(rows)} if ids else {}


async def jobs(
    db: AsyncSession, cars: Sequence[Car], texts: Sequence[str], numbers: Collection[str] = ()
) -> list[tuple[date, PastJob]]:
    """The invoices that can lend prices or hours, with their day. The last one loaded is first.

    Those for one of these vehicles come whole. Of the others only the rows with a part number that
    may be asked for, because reading every row for each message takes too long. The texts are the
    names, part numbers and parts list IDs on the lines of the quote. The numbers are of parts that
    a pair of PDFs for one of these vehicles has.
    """
    counted = await _counted(db)
    # One object for each vehicle, which is faster to compare.
    known = {str(row.car): saved(Car, row.car or {}) for row in counted.values()}
    on = {key: known[str(row.car)] for key, row in counted.items()}
    close = {car for car in known.values() if any(compare(one, car) != "other" for one in cars)}
    near = [key for key, row in counted.items() if row.car and on[key] in close]
    said = await db.scalar(select(Shop.preferences["hourly_rate"].astext).where(Shop.id == 1))
    rate = Decimal(said or 0)
    # As text, because reading the JSON of thousands of invoices takes long too.
    whole = select(ImportedInvoice.id, cast(ImportedInvoice.lines, Text), ImportedInvoice.notes)
    read = (await db.execute(whole.where(_one_of(near)))).all()

    def build() -> tuple[dict[int, PastJob], set[str]]:
        made = {
            key: _job(counted[key], on[key], loads(rows), notes, rate) for key, rows, notes in read
        }
        return made, {
            code for job in made.values() for row in job.lines if (code := part_number(row))
        }

    found, codes = await run_in_threadpool(build)
    # A name finds a row on the same model, and the number on it the newest price anywhere.
    codes |= {*numbers} | {code for text in texts for code in part_numbers(text)}
    if codes := await _also_listed(db, codes, texts):
        each = func.jsonb_array_elements(ImportedInvoice.lines).table_valued(
            column("line", JSONB), with_ordinality="place"
        )
        each = each.render_derived()
        item = func.lower(each.c.line["item"].astext)
        sold = (
            select(ImportedInvoice.id, each.c.line)
            .join(each, true())
            .where(item == _any(codes), ~_one_of(near))
            .order_by(ImportedInvoice.id, each.c.place)
        )
        lines: defaultdict[int, list[dict[str, Any]]] = defaultdict(list)
        for key, line in await db.execute(sold):
            if key in counted:
                lines[key].append(line)
        found |= await run_in_threadpool(
            lambda: {
                key: _job(counted[key], on[key], rows, (), rate) for key, rows in lines.items()
            }
        )
    return [(counted[key].day, found[key]) for key in sorted(found, reverse=True)]


async def _also_listed(db: AsyncSession, codes: set[str], texts: Sequence[str]) -> set[str]:
    """These part numbers, and the others of the same parts in the parts list."""
    names = [func.lower(Part.details[key].astext) == _any(codes) for key in ("name", "sku")]
    listed = await db.scalars(select(Part.details).where(or_(Part.external_id.in_(texts), *names)))
    fields = ("name", "sku", "description")
    return codes.union(*(part_numbers(" ".join(part[key] for key in fields)) for part in listed))


async def days(db: AsyncSession, refs: Sequence[tuple[str, Decimal]]) -> list[date | None]:
    """The day of the saved invoice for each of these numbers and totals. A pair may have none."""
    table = ImportedInvoice
    saved_ones = await db.execute(select(table.ref, table.total, table.day).order_by(table.day))
    known = {key: day for ref, total, day in saved_ones for key in _keys(ref, total)}
    return [next((known[key] for key in _keys(*one) if key in known), None) for one in refs]


async def _counted(db: AsyncSession) -> dict[int, Row[Any]]:
    """The invoices that count, without their lines. One job counts once.

    A pair that is approved or waits wins over the same invoice, and over a possible copy of it.
    Of copies among the invoices the first counts that the owner didn't leave out.
    """
    review = Reconciliation.review
    # A pair that isn't approved and has a decision since its last correction was rejected.
    waits = Reconciliation.decision == func.coalesce(review["edition"].as_integer(), 0)
    pairs = await db.execute(
        select(Reconciliation.invoice_ref, review["invoice"]["total"].astext).where(
            or_(Reconciliation.approved_chain.is_not(None), waits)
        )
    )
    held: set[Any] = set()
    for ref, total in pairs:
        held |= {*_keys(ref, Decimal(total))}
    table = ImportedInvoice
    small = select(table.id, table.ref, table.day, table.total, table.car, table.flags, table.off)
    rows = (await db.execute(small.order_by(table.id))).all()
    paid: defaultdict[Any, list[Row[Any]]] = defaultdict(list)
    for row in rows:
        paid[row.day, row.total].append(row)
    # The lines matter only where another invoice has the same day and total.
    lines = await _lines(db, [row.id for same in paid.values() if len(same) > 1 for row in same])

    def compare() -> dict[int, Row[Any]]:
        copies: defaultdict[Any, list[Row[Any]]] = defaultdict(list)
        for row in rows:
            said = [saved(InvoiceRow, line) for line in lines.get(row.id, ())]
            copies[content(row.day, row.total, said)].append(row)
        counted: dict[int, Row[Any]] = {}
        for group in copies.values():
            if held.isdisjoint(key for row in group for key in _keys(row.ref, row.total)):
                counted |= {row.id: row for row in [row for row in group if not row.off][:1]}
        return counted

    # In a thread, because many invoices with the same day and total would hold up everyone else.
    return await run_in_threadpool(compare)


# Which digit it is doesn't matter for the kind, except for the ".00" of a price.
_ANY_DIGIT = str.maketrans("23456789", "11111111")


def _kind(item: str, description: str) -> str:
    if len(item) + len(description) > 200:
        return row_kind(item, description)
    return _known_kind(item.translate(_ANY_DIGIT), description.translate(_ANY_DIGIT))


@lru_cache(maxsize=4096)  # each message in a chat guesses again for thousands of rows
def _known_kind(item: str, description: str) -> str:
    return row_kind(item, description)


def _by_the_hour(row: dict[str, Any], rate: Decimal) -> bool:
    """Whether a labor row bills hours, or "1 x 1100.00", a price for the job.

    `rate` is what the shop charges for an hour today. Before, it may have been less. If it is 0,
    because it isn't in the settings, nobody knows.
    """
    return rate / 2 <= Decimal(row["rate"]) <= rate * 3 / 2


def _job(
    invoice: Row[Any], car: Car, rows: list[dict[str, Any]], notes: Sequence[str], rate: Decimal
) -> PastJob:
    """As a past job. What says nothing about a price or the hours counts as free.

    It changes the rows, which come fresh from the database, because copies take long.
    """
    # Guessed again, because the version that loaded it may have known less.
    kinds = [_kind(row["item"], row["description"]) for row in rows]
    # "R&R transmission, 6 x 100" may be more labor. Then the hours of the labor row aren't all.
    more_labor = any(
        kind == "unknown" and _by_the_hour(row, rate) for row, kind in zip(rows, kinds, strict=True)
    )
    for row, kind in zip(rows, kinds, strict=True):
        flags = {*row.pop("flags")}
        free = not _DOUBTFUL.isdisjoint(flags)
        if kind != "hours" and _DOUBTFUL & flags == {"amount"}:
            free, row["unclear"] = False, True  # it was sold, but nobody knows for how much
        if kind == "hours":
            said = f"{row['item']} {row['description']}"
            free |= (
                "estimate" in invoice.flags  # another invoice may have the rest of the hours
                or more_labor
                or not _by_the_hour(row, rate)
                or any(says_more(note, said, car) for note in notes)  # they were for more work
            )
        # A part number twice is no name.
        name = row["description"] if row["description"].casefold() != row["item"].casefold() else ""
        row["description"] = name or ("" if part_number(row) else row["item"])
        if free:
            row["amount"] = "0"
    return PastJob(f"Invoice {invoice.ref} (QuickBooks)", car, rows, kinds, title="")
