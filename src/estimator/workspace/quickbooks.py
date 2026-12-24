"""Read past invoices from one CSV file with QuickBooks records (docs/workspace.md).

Pure: text in, invoices out, or in plain words why something was refused. The columns about the
customer are never picked up. Messages name an invoice, a heading or the place of a row, and never
another cell or an unknown heading, because either may hold a name when the columns are shifted.
"""

import csv
import json
import re
from collections import Counter
from collections.abc import Callable, Iterator
from contextlib import suppress
from datetime import date
from decimal import Decimal
from hashlib import sha256
from io import StringIO
from typing import Any

from pydantic import ValidationError

from estimator.engine.preview import Record
from estimator.workspace.row_kinds import guess_kind
from estimator.workspace.suggest import IDENTIFIER
from estimator.workspace.vehicle import Car

SUMS = ("invoice_subtotal", "invoice_tax", "invoice_total")
ROW = ("line_number", "product_service", "description", "quantity", "rate", "amount")
NEEDED = ("invoice_number", "invoice_date", *ROW, *SUMS)
CAR = ("vehicle_year", "vehicle_make", "vehicle_model", "vehicle_engine")
OPTIONAL = (*CAR, "vehicle_text", "estimate_number")
READ = (*NEEDED, *OPTIONAL, "transaction_type")
NOTHING = ("n/a", "none", "-", "unknown")  # an optional cell that says it is empty
MAX_CHARACTERS = 20_000_000
MAX_ROWS = 100_000
MAX_INVOICE_ROWS = 500
SHORT = 160
LONG = 4000

# IDENTIFIER finds only the @ of an address. A word is tried from its beginning alone, because
# trying every letter of a long one takes minutes in a large file.
_ADDRESS = re.compile(r"(?<!\S)[^\s@]*+@\S*+")
# In a product only a whole address counts, because "@" and long numbers are part of some names.
_PRODUCT_ADDRESS = re.compile(r"(?<!\S)[^\s@]++@[^\s@.]++\.[^\W\d]\S*+")
# IDENTIFIER knows neither the area code in brackets nor the dashes and spaces of a word processor.
_GAP = r"[ .\u00a0\u2010-\u2015-]{0,3}"
_PHONE = re.compile(rf"(?:\(\d{{3}}\)|\b\d{{3}}){_GAP}\d{{3}}{_GAP}\d{{4}}\b")

type Cells = dict[str, str]  # what one row says under the headings in READ, and its place


class _Quiet(Record):
    """Shows no values, since a log or an error message may print it."""

    def __repr_args__(self) -> list[tuple[str | None, Any]]:
        return []


class InvoiceRow(_Quiet):
    line: int
    item: str
    description: str
    quantity: Decimal
    rate: Decimal
    amount: Decimal
    kind: str
    flags: tuple[str, ...]  # "amount", "negative", "zero" and "removed"


class PastInvoice(_Quiet):
    ref: str
    day: date
    rows: tuple[InvoiceRow, ...]
    car: Car | None
    vehicle_text: str
    estimate: str
    subtotal: Decimal
    tax: Decimal
    total: Decimal
    off: bool  # nothing was paid, so there is nothing to learn from it
    flags: tuple[str, ...]  # "removed", "vehicle" and "estimate"
    digest: str  # tells whether the same invoice says something else in a later file


class Refused(Record):
    ref: str  # empty for the rows without an invoice number
    reason: str


class Reading(Record):
    invoices: tuple[PastInvoice, ...]
    refused: tuple[Refused, ...]
    duplicates: tuple[tuple[str, ...], ...]  # invoice numbers with the same content


class _RefusedError(ValueError):
    """Why one invoice can't be used. The others in the file still load."""


def read_invoices(content: str) -> Reading:
    """Every invoice of the file, or why not. Raises ValueError if the whole file is unusable."""
    groups = _by_invoice(content)
    # Counted before anything is refused: the other half of the job is missing all the same.
    estimates = Counter(
        number
        for rows in groups.values()
        for number in {row["estimate_number"] for row in rows if _is_invoice(row)}
    )
    shared = {number for number, count in estimates.items() if number and count > 1}
    invoices, refused = [], []
    for key in list(groups):
        rows = groups.pop(key)  # taken out, because a large file doesn't fit in memory twice
        ref = rows[0]["invoice_number"]
        try:
            invoices.append(_invoice(ref, rows, shared))
        except _RefusedError as error:
            refused.append(Refused(ref=ref[:SHORT], reason=str(error)))
    return Reading(
        invoices=tuple(invoices), refused=tuple(refused), duplicates=_duplicates(invoices)
    )


def _by_invoice(content: str) -> dict[str, list[Cells]]:
    """The rows of each invoice. T-1 and t-1 are the same one."""
    if len(content) > MAX_CHARACTERS:
        raise ValueError("This file is larger than 20 MB. Split it into smaller ones.")
    # What a wrong encoding leaves behind. The database can't store most of it either.
    if re.search("[\x00\ufffd\ud800-\udfff]", content):
        raise ValueError("Some characters in this file can't be read. Save it as CSV UTF-8.")
    table = _table(content.lstrip("\ufeff"))
    _, headings = next(table, (0, list(NEEDED)))  # an empty file has no invoices either
    columns = _columns(headings)
    groups: dict[str, list[Cells]] = {}
    for count, (place, row) in enumerate(table, 1):
        if count > MAX_ROWS:
            raise ValueError("This file has more than 100,000 rows. Split it into smaller ones.")
        if len(row) != len(headings):
            raise ValueError(f"Row {place} has more or fewer cells than the row with the headings.")
        cells = {name: row[columns[name]].strip() if name in columns else "" for name in READ}
        cells |= {name: "" for name in OPTIONAL if cells[name].casefold() in NOTHING}
        cells["place"] = str(place)
        groups.setdefault(cells["invoice_number"].casefold(), []).append(cells)
    if not groups:
        raise ValueError("There are no invoices in this file.")
    return groups


def _table(content: str) -> Iterator[tuple[int, list[str]]]:
    """The rows that aren't blank, with their place as a spreadsheet counts it."""
    place = 0
    try:
        for place, row in enumerate(csv.reader(StringIO(content, newline=""), strict=True), 1):
            if any(cell.strip() for cell in row):
                yield place, row
    except csv.Error:
        raise ValueError(
            f"Row {place + 1} can't be read. Check its quotation marks. Text with a quotation mark"
            " in it needs quotes around it, and the mark twice. Or a cell is much too long."
        ) from None


def _columns(headings: list[str]) -> dict[str, int]:
    found = [heading.strip().casefold() for heading in headings]
    if missing := [name for name in NEEDED if name not in found]:
        raise ValueError(f"Row 1 must hold the headings. Missing: {', '.join(missing)}.")
    if twice := [name for name in READ if found.count(name) > 1]:
        raise ValueError(f"These headings are there more than once: {', '.join(twice)}.")
    return {name: found.index(name) for name in READ if name in found}


def _is_invoice(row: Cells) -> bool:
    return row["transaction_type"].casefold() in ("", "invoice")


def _invoice(ref: str, rows: list[Cells], shared: set[str]) -> PastInvoice:
    if not ref:
        first = rows[0]["place"]
        raise _RefusedError(f"Rows without an invoice_number: {len(rows)}. The first is {first}.")
    if not all(map(_is_invoice, rows)):
        raise _RefusedError("The transaction_type is not Invoice.")
    if len(rows) > MAX_INVOICE_ROWS:
        raise _RefusedError(f"It has more than {MAX_INVOICE_ROWS} rows.")
    _text(rows[0], "invoice_number")
    day = _agreed(rows, "invoice_date", _day)
    lines = sorted((_row(row) for row in rows), key=lambda row: row.line)
    if len({row.line for row in lines}) < len(lines):
        raise _RefusedError("A line_number is there more than once.")
    subtotal, tax, total = (_agreed(rows, heading, _number) for heading in SUMS)
    if sum(row.amount for row in lines) != subtotal:
        raise _RefusedError("The amounts of its rows don't add up to invoice_subtotal.")
    if subtotal + tax != total:
        raise _RefusedError("The invoice_subtotal and invoice_tax don't add up to invoice_total.")
    estimates = _said(rows, "estimate_number")
    estimate = estimates[0] if len(estimates) == 1 else ""
    car, vehicle_text, flags = _vehicle(rows)
    if len(estimates) > 1 or not shared.isdisjoint(estimates):
        flags.append("estimate")
    # Spelled out, so that a new field in a later version doesn't change old invoices.
    vehicle = [car.year, car.make, car.model, car.engine] if car else []
    values = [
        ref.casefold(),
        day.isoformat(),
        estimate,
        vehicle,
        vehicle_text,
        subtotal,
        tax,
        total,
    ]
    return PastInvoice(
        ref=ref,
        day=day,
        rows=tuple(lines),
        car=car,
        vehicle_text=vehicle_text,
        estimate=estimate,
        subtotal=subtotal,
        tax=tax,
        total=total,
        off=total <= 0,
        flags=tuple(flags),
        digest=_digest([values, [_values(row) for row in lines]]),
    )


def _row(row: Cells) -> InvoiceRow:
    if not re.fullmatch("[0-9]{1,9}", row["line_number"]):
        raise _unusable(row, "line_number must be a whole number.")
    product, written = _text(row, "product_service"), _text(row, "description", LONG)
    item, description = _PRODUCT_ADDRESS.sub("[removed]", product), _clean(written)
    quantity, rate = _number(row, "quantity", 4), _number(row, "rate", 4)
    amount = _number(row, "amount")
    checks = {
        "amount": abs(quantity * rate - amount) > Decimal("0.005"),  # half a cent rounds both ways
        "negative": min(quantity, rate, amount) < 0,
        "zero": 0 in (quantity, rate, amount),
        "removed": (item, description) != (product, written),
    }
    return InvoiceRow(
        line=int(row["line_number"]),
        item=item,
        description=description,
        quantity=quantity,
        rate=rate,
        amount=amount,
        kind=guess_kind(item, description),
        flags=tuple(flag for flag, found in checks.items() if found),
    )


def _vehicle(rows: list[Cells]) -> tuple[Car | None, str, list[str]]:
    """The vehicle, its text and the flags. The prices are good without a vehicle."""
    texts = _said(rows, "vehicle_text", LONG)
    text = _clean(texts[0]) if len(texts) == 1 else ""
    flags = ["removed"] if text and text != texts[0] else []
    said = {name.removeprefix("vehicle_"): _said(rows, name, LONG) for name in CAR}
    values = {name: found[0] for name, found in said.items() if found}
    if all(len(found) < 2 for found in (texts, *said.values())) and all(
        _clean(value) == value for value in values.values()
    ):
        with suppress(ValidationError):  # it holds the cells
            car = Car.model_validate(values)
            return car if car.text() else None, text, flags
    return None, text, [*flags, "vehicle"]


def _said(rows: list[Cells], heading: str, longest: int = SHORT) -> list[str]:
    """What the rows say under a heading that some of them may leave empty."""
    return [text for text in dict.fromkeys(_text(row, heading, longest) for row in rows) if text]


def _agreed[T](rows: list[Cells], heading: str, read: Callable[[Cells, str], T]) -> T:
    """What every row has to say."""
    values = {read(row, heading) for row in rows}
    if len(values) > 1:
        raise _RefusedError(f"The {heading} is not the same on all of its rows.")
    return values.pop()


def _unusable(row: Cells, why: str) -> _RefusedError:
    return _RefusedError(f"Row {row['place']}: {why}")


def _text(row: Cells, heading: str, longest: int = SHORT) -> str:
    if len(row[heading]) > longest:
        raise _unusable(row, f"{heading} is longer than {longest} characters.")
    return row[heading]


def _day(row: Cells, heading: str) -> date:
    if re.fullmatch("[0-9]{4}-[0-9]{2}-[0-9]{2}", row[heading]):
        with suppress(ValueError):  # it can repeat the cell, so nothing is raised from it
            day = date.fromisoformat(row[heading])
            if 1950 <= day.year <= 2099:
                return day
    raise _unusable(row, f"{heading} must be a date from 1950 to 2099, written YYYY-MM-DD.")


def _number(row: Cells, heading: str, decimals: int = 2) -> Decimal:
    text = row[heading]
    plain = re.fullmatch(rf"-?[0-9]{{1,12}}(?:\.[0-9]{{1,{decimals}}})?", text)
    if not plain or len(re.sub("[.-]", "", text)) > 12:
        rule = f"with at most {decimals} decimals and 12 digits in all"
        raise _unusable(row, f"{heading} must be a plain number without $ or commas, {rule}.")
    return Decimal(text) + 0  # -0 is 0


def _clean(text: str) -> str:
    for pattern in (_PHONE, _ADDRESS, IDENTIFIER):
        text = pattern.sub("[removed]", text)
    return text


def _values(row: InvoiceRow) -> tuple[Any, ...]:
    return row.line, row.item, row.description, row.quantity, row.rate, row.amount


def _digest(values: list[Any]) -> str:
    # The same for 1 and 1.00.
    written = json.dumps(values, default=lambda number: f"{number.normalize():f}")
    return sha256(written.encode()).hexdigest()


def _duplicates(invoices: list[PastInvoice]) -> tuple[tuple[str, ...], ...]:
    """The same day, total and rows under another number. Line numbers may differ."""
    same: dict[Any, list[str]] = {}
    for found in invoices:
        rows = tuple(_values(row)[1:] for row in found.rows)
        same.setdefault((found.day, found.total, rows), []).append(found.ref)
    return tuple(tuple(refs) for refs in same.values() if len(refs) > 1)
