"""Read past invoices from one CSV file with QuickBooks records (docs/workspace.md).

Pure: text in, invoices out, or in plain words why something was refused. The columns about the
customer are never picked up. Messages name an invoice, a heading or the place of a row, and never
another cell or an unknown heading, because either may hold a name when the columns are shifted.
"""

import csv
import json
import re
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from contextlib import suppress
from datetime import date
from decimal import Decimal
from hashlib import sha256
from io import StringIO
from itertools import chain, islice
from typing import Any

from pydantic import ConfigDict, ValidationError

from estimator.engine.preview import Record
from estimator.workspace.export_report import car_named, headings_at, own_layout
from estimator.workspace.row_kinds import guess_kind
from estimator.workspace.suggest import IDENTIFIER
from estimator.workspace.vehicle import Car

# Raise it when the cleaning or the digest changes: then an old digest says nothing about a change.
READER_VERSION = 2
SUMS = ("invoice_subtotal", "invoice_tax", "invoice_total")
ROW = ("line_number", "product_service", "description", "quantity", "rate", "amount")
NEEDED = ("invoice_number", "invoice_date", *ROW, *SUMS)
CAR = ("vehicle_year", "vehicle_make", "vehicle_model", "vehicle_engine")
FREE_TEXT = ("description", "vehicle_text", *CAR)
OPTIONAL = (*CAR, "vehicle_text", "estimate_number")
READ = (*NEEDED, *OPTIONAL, "transaction_type")
NOTHING = ("n/a", "na", "nan", "none", "null", "-", "unknown")  # an optional cell that is empty
MAX_CHARACTERS = 20_000_000
MAX_ROWS = 100_000
MAX_INVOICE_ROWS = 500
SHORT = 160
LONG = 4000
REMOVED = "[removed]"

# A whole address, because "@" alone is in "Dyno tune @ 22 psi" and "8@5.00". A digit may
# follow the "@" only behind a name that starts with a letter, because power is also written that
# way. It starts at the beginning of a word: trying every letter of a long one takes minutes in a
# large file.
_ADDRESS = re.compile(
    r"(?<!\S)(?:[^\s@]++@[^\W\d][^\s@.]*+|[^\w\s@]*+[^\W\d][^\s@]*+@\w[^\s@]*)\.[^\W\d]\S*+"
)
# IDENTIFIER knows only the plain ways to write a phone number.
_BETWEEN = r"[ ./_\u00a0\u2010-\u2015-]"
_GAP, _SEPARATED = _BETWEEN + "{0,3}", _BETWEEN + "{1,3}"
_EXTENSION = r"(?: ?(?:x|ext\.?) ?\d{1,6})?"
_PHONE = re.compile(
    # The first look saves half of the time. With separators a letter may touch the number.
    # Without them it could be a part number then.
    rf"(?=[(+\d])(?:(?<!\d)(?:\+?1{_GAP})?(?:\(\d{{3}}\){_GAP}|\d{{3}}{_SEPARATED})"
    rf"\d{{3}}{_SEPARATED}\d{{4}}{_EXTENSION}(?!\d)"
    rf"|(?:(?:\+|\b)1{_GAP}|\b|(?=\())(?:\(\d{{3}}\)|\d{{3}}){_GAP}\d{{3}}{_GAP}\d{{4}}"
    rf"{_EXTENSION}\b)",
    re.I,
)

# One prefix, such as "INV 1001". More words may be a name.
_NUMBER = re.compile(r"(?=.{1,21}$)(?:[A-Za-z]{2,4} )?(?=.*[0-9])[A-Za-z0-9/.#-]+")
# A plain number with at most so many decimals.
_PLAIN = {most: re.compile(rf"-?[0-9]{{1,12}}(?:\.[0-9]{{1,{most}}})?") for most in (2, 4, 10)}
# What `guess_kind` splits on. Each begins another name to guess a kind from, and that takes time.
# It starts with the characters themselves, because looking for one of a few is fast.
_SEPARATOR = re.compile(r"[:\u2013\u2014-](?:(?<=:)|(?<=\s.)[\u2013\u2014-]*+(?=\s))")
_DASHES = re.compile(
    r"(?:\s[\u2013\u2014-]++)+(?=\s)"
)  # several in a row are one match, to save time
# Every phone number and VIN has them. Most texts don't, and are spared the slow patterns.
_FOUR_DIGITS = re.compile(r"\d{4}")

type Cells = dict[str, str]  # what one row says under the headings in READ, and its place


class _Quiet(Record):
    """Shows no values, since a log or an error message may print it."""

    model_config = ConfigDict(hide_input_in_errors=True)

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
    notes: tuple[str, ...]  # rows without numbers. They may be all that names the work
    estimates: tuple[str, ...]  # one, unless the rows disagree
    subtotal: Decimal
    tax: Decimal
    total: Decimal
    off: bool  # nothing was paid, so there is nothing to learn from it
    flags: tuple[str, ...]  # "removed", "vehicle" and "estimate"
    digest: str  # tells whether the same invoice says something else in a later file


class Refused(_Quiet):
    ref: str  # empty if there is no invoice number, or none that looks like one
    reason: str


class Reading(_Quiet):
    invoices: tuple[PastInvoice, ...]
    refused: tuple[Refused, ...]
    duplicates: tuple[tuple[str, ...], ...]  # invoice numbers with the same content
    ordinary: bool = False  # QuickBooks' own export, which has no tax


class _RefusedError(ValueError):
    """Why one invoice can't be used. The others in the file still load."""


def read_invoices(content: str) -> Reading:
    """Every invoice of the file, or why not. Raises ValueError if the whole file is unusable."""
    groups, ordinary = _by_invoice(content)
    # Counted before anything is refused: the other half of the job is missing all the same.
    estimates = Counter(number for rows in groups.values() for number in _estimates(rows))
    shared = {number for number, count in estimates.items() if count > 1}
    invoices, refused = [], []
    for key in list(groups):
        rows = groups.pop(key)  # taken out, because a large file doesn't fit in memory twice
        ref = rows[0]["invoice_number"]
        numbered = _NUMBER.fullmatch(ref)
        try:
            if not numbered:
                raise _no_number(rows)
            invoices.append(_invoice(ref, rows, shared))
        except _RefusedError as error:
            # With shifted columns the number may be a name.
            refused.append(Refused(ref=ref if numbered else "", reason=str(error)))
    return Reading(
        invoices=tuple(invoices),
        refused=tuple(refused),
        duplicates=_duplicates(invoices),
        ordinary=ordinary,
    )


def _by_invoice(content: str) -> tuple[dict[str, list[Cells]], bool]:
    """The rows of each invoice, and whether the file is QuickBooks' own export.

    T-1 and t-1 are the same invoice.
    """
    if len(content) > MAX_CHARACTERS:
        raise ValueError("This file is larger than 20 MB. Split it into smaller ones.")
    # What a wrong encoding leaves behind. The database can't store most of it either.
    if re.search("[\x00\ufffd\ud800-\udfff]", content):
        raise ValueError(
            "Some characters in this file can't be read. Make it again as CSV in UTF-8, without"
            " Excel."
        )
    # One kind of line ending, so that another program's doesn't make a cell look changed.
    content = content.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    # Before the table is read, because quotes with another separator behind them can't be.
    first = content.lstrip().split("\n", 1)[0].casefold()
    if "invoice_number" in first and "," not in first and re.search("[;\t]", first):
        raise ValueError("The headings need commas. Save the file with commas between the columns.")
    table = _table(content)
    start = list(islice(table, 15))
    table = chain(start, table)
    if ordinary := "invoice_number" not in first and headings_at(start):
        # Blank rows are skipped above, so the whole file is read here. MAX_CHARACTERS limits it.
        table = own_layout(list(table), *ordinary)
    _, headings = next(table, (0, list(NEEDED)))  # an empty file has no invoices either
    columns = _columns(headings)
    groups: dict[str, list[Cells]] = {}
    for count, (place, row) in enumerate(table, 1):
        if count > MAX_ROWS:
            raise ValueError("This file has more than 100,000 rows. Split it into smaller ones.")
        if _is_headings(row, columns["invoice_number"]):
            raise ValueError(f"Row {place} has the headings again. Load two files one by one.")
        if len(row) != len(headings):
            raise ValueError(f"Row {place} has more or fewer cells than the row with the headings.")
        cells = {name: row[columns[name]].strip() if name in columns else "" for name in READ}
        cells |= {name: "" for name in OPTIONAL if cells[name].casefold() in NOTHING}
        cells["place"] = str(place)
        groups.setdefault(cells["invoice_number"].casefold(), []).append(cells)
    if not groups:
        raise ValueError("There are no invoices in this file.")
    return groups, bool(ordinary)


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
    found = [_heading(cell) for cell in headings]
    if missing := [name for name in NEEDED if name not in found]:
        raise ValueError(f"Row 1 must hold the headings. Missing: {', '.join(missing)}.")
    if twice := [name for name in READ if found.count(name) > 1]:
        raise ValueError(f"These headings are there more than once: {', '.join(twice)}.")
    return {name: found.index(name) for name in READ if name in found}


def _heading(cell: str) -> str:
    # A file that was put behind another one keeps its mark, and the quotes behind that.
    return cell.strip().strip('\ufeff"').strip().casefold()


def _is_headings(row: list[str], at: int) -> bool:
    """Whether they are there again, or most of them, in any order. `at` is the invoice_number.

    One or two alone may be in a description. Below another file's headings, though, its customers
    would be read as something else.
    """
    if "_" not in "".join(row):  # saves time: only four of the needed headings have none
        return False
    found = [_heading(cell) for cell in row]
    return found[at : at + 1] == ["invoice_number"] or 2 * len({*NEEDED} & {*found}) >= len(NEEDED)


def _is_invoice(row: Cells) -> bool:
    return row["transaction_type"].casefold() in ("", "invoice")


def _estimates(rows: list[Cells]) -> set[str]:
    """Their numbers, to compare. An estimate that is in the file itself doesn't count."""
    return {row["estimate_number"].casefold() for row in rows if _is_invoice(row)} - {""}


def _no_number(rows: list[Cells]) -> _RefusedError:
    if rows[0]["invoice_number"]:
        return _unusable(rows[0], "The invoice_number doesn't look like a number.")
    first = rows[0]["place"]
    return _RefusedError(f"Rows without an invoice_number: {len(rows)}. The first is {first}.")


def _is_note(row: Cells) -> bool:
    return bool(row["description"]) and not (row["quantity"] or row["rate"] or row["amount"])


def _invoice(ref: str, rows: list[Cells], shared: set[str]) -> PastInvoice:
    if not all(map(_is_invoice, rows)):
        raise _RefusedError("The transaction_type is not Invoice.")
    if len(rows) > MAX_INVOICE_ROWS:
        raise _RefusedError(f"It has more than {MAX_INVOICE_ROWS} rows.")
    day = _agreed(rows, "invoice_date", _day)
    lines = sorted((_row(row) for row in rows if not _is_note(row)), key=lambda row: row.line)
    if len({row.line for row in lines}) < len(lines):
        raise _RefusedError("A line_number is there more than once.")
    subtotal, tax, total = (_agreed(rows, heading, _number) for heading in SUMS)
    if sum(row.amount for row in lines) != subtotal:
        raise _RefusedError("The amounts of its rows don't add up to invoice_subtotal.")
    if subtotal + tax != total:
        raise _RefusedError("The invoice_subtotal and invoice_tax don't add up to invoice_total.")
    notes = tuple(_text(row, "description") for row in rows if _is_note(row))
    said = {heading: _said(rows, heading) for heading in OPTIONAL}
    texts, estimates = said["vehicle_text"], said["estimate_number"]
    vehicle_text = texts[0] if len(texts) == 1 else ""
    car = _car(said)
    if car is not None and not car.text():
        car = car_named([vehicle_text, *notes, *(line.description for line in lines)]) or car
    checks = {
        "removed": REMOVED in " ".join((vehicle_text, *notes, *estimates)),
        "vehicle": car is None,
        "estimate": len(estimates) > 1 or not shared.isdisjoint(_estimates(rows)),
    }
    # What the columns say, and not what became of it: a corrected file must look changed.
    columns = {name: [text.casefold() for text in texts] for name, texts in said.items() if texts}
    values = [ref.casefold(), day.isoformat(), subtotal, tax, total, columns, sorted(notes)]
    return PastInvoice(
        ref=ref,
        day=day,
        rows=tuple(lines),
        car=car if car and car.text() else None,
        vehicle_text=vehicle_text,
        notes=notes,
        estimates=estimates,
        subtotal=subtotal,
        tax=tax,
        total=total,
        off=total <= 0,
        flags=_flags(checks),
        digest=_digest([values, [_values(row) for row in lines]]),
    )


def _row(row: Cells) -> InvoiceRow:
    if not re.fullmatch("[0-9]{1,9}", row["line_number"]):
        raise _unusable(row, "line_number must be a whole number.")
    item, description = _text(row, "product_service"), _text(row, "description")
    # A rate that was calculated has many decimals. These digits still multiply without rounding.
    quantity, rate = _number(row, "quantity", 4), _number(row, "rate", 10, 16)
    amount = _number(row, "amount")
    checks = {
        "amount": abs(quantity * rate - amount) > Decimal("0.005"),  # half a cent rounds both ways
        "negative": min(quantity, rate, amount) < 0,
        "zero": 0 in (quantity, rate, amount),
        "removed": (item, description) != (row["product_service"], row["description"]),
    }
    return InvoiceRow(
        line=int(row["line_number"]),
        item=item,
        description=description,
        quantity=quantity,
        rate=rate,
        amount=amount,
        kind=row_kind(item, description),
        flags=_flags(checks),
    )


def row_kind(item: str, description: str) -> str:
    """What the row is, also for a description that is too long to guess from as it stands."""
    return guess_kind(item, _few_names(description))


def _few_names(text: str) -> str:
    """After the first twelve separators the others count as spaces."""
    if last := next(islice(_SEPARATOR.finditer(text), 11, None), None):
        rest = text[last.end() :].replace(":", " ")  # first, or a dash between two colons stays
        return text[: last.end()] + _DASHES.sub(" ", rest)
    return text


def _flags(checks: dict[str, bool]) -> tuple[str, ...]:
    return tuple(flag for flag, found in checks.items() if found)


def _car(said: dict[str, tuple[str, ...]]) -> Car | None:
    """The vehicle, or an empty one. None if the columns contradict each other or are no vehicle."""
    columns = {name.removeprefix("vehicle_"): "".join(said[name]) for name in CAR}
    alone = all(len(said[name]) < 2 for name in (*CAR, "vehicle_text"))
    if alone and REMOVED not in " ".join(columns.values()):
        with suppress(ValidationError):  # it holds the cells
            return Car.model_validate(columns)
    return None


def _said(rows: list[Cells], heading: str) -> tuple[str, ...]:
    """What the rows say under a heading that some of them may leave empty."""
    cells = {row[heading]: row for row in rows if row[heading]}
    found = {text.casefold(): text for text in (_text(row, heading) for row in cells.values())}
    return tuple(found[text] for text in sorted(found))


def _agreed[T](rows: list[Cells], heading: str, read: Callable[[Cells, str], T]) -> T:
    """What every row has to say."""
    values = {read(row, heading) for row in rows}
    if len(values) > 1:
        raise _RefusedError(f"The {heading} is not the same on all of its rows.")
    return values.pop()


def _unusable(row: Cells, why: str) -> _RefusedError:
    return _RefusedError(f"Row {row['place']}: {why}")


def _text(row: Cells, heading: str) -> str:
    """The cell without what identifies someone. Long numbers are kept outside of free text."""
    text, free = row[heading], heading in FREE_TEXT
    if len(text) > (longest := LONG if free else SHORT):
        raise _unusable(row, f"{heading} is longer than {longest} characters.")
    if digits := free and _FOUR_DIGITS.search(text):
        text = _PHONE.sub(REMOVED, text)
    if "@" in text:
        text = _ADDRESS.sub(REMOVED, text)
    if digits:
        text = IDENTIFIER.sub(lambda found: "@" if found[0] == "@" else REMOVED, text)
    return text


def has_phone(text: str) -> bool:
    """Whether it holds a phone number, however it is written. A long part number is one too."""
    return _PHONE.search(text) is not None


def _day(row: Cells, heading: str) -> date:
    if re.fullmatch("[0-9]{4}-[0-9]{2}-[0-9]{2}", row[heading]):
        with suppress(ValueError):  # it can repeat the cell, so nothing is raised from it
            day = date.fromisoformat(row[heading])
            if 1950 <= day.year <= 2099:
                return day
    raise _unusable(row, f"{heading} must be a date from 1950 to 2099, written YYYY-MM-DD.")


def _number(row: Cells, heading: str, decimals: int = 2, digits: int = 12) -> Decimal:
    text = row[heading]
    if not _PLAIN[decimals].fullmatch(text) or len(text.replace(".", "").replace("-", "")) > digits:
        rule = f"with at most {decimals} decimals and {digits} digits in all"
        raise _unusable(row, f"{heading} must be a plain number without $ or commas, {rule}.")
    return Decimal(text) + 0  # -0 is 0


def _values(row: InvoiceRow) -> tuple[Any, ...]:
    return row.line, row.item, row.description, row.quantity, row.rate, row.amount


def _digest(values: list[Any]) -> str:
    # The same for 1 and 1.00.
    written = json.dumps(values, sort_keys=True, default=lambda number: f"{number.normalize():f}")
    return sha256(written.encode()).hexdigest()


def content(day: date, total: Decimal, rows: Iterable[InvoiceRow]) -> tuple[Any, ...]:
    """What a copy of an invoice under another number has too. Line numbers may differ."""
    return day, total, tuple(_values(row)[1:] for row in rows)


def _duplicates(invoices: list[PastInvoice]) -> tuple[tuple[str, ...], ...]:
    same: dict[Any, list[str]] = {}
    for found in invoices:
        same.setdefault(content(found.day, found.total, found.rows), []).append(found.ref)
    return tuple(tuple(refs) for refs in same.values() if len(refs) > 1)
