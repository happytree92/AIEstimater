"""Local reader for technical and QuickBooks PDFs. Invoked as a bounded child process."""

import json
import re
import sys
from decimal import Decimal
from io import BytesIO
from typing import Any, NamedTuple

from pypdf import PdfReader

CURRENCY = r"\$\s*((?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)\.[0-9]{2})"
# The number is missing when a page break separates it from the rest of its row.
ROW = re.compile(
    r"\s*(?:\d+[.)]\s+)?(\S.*?)\s+((?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)\s+"
    + CURRENCY
    + r"\s+"
    + CURRENCY
    + r"\s*"
)
PRICED = re.compile(r"(.*?)\s+" + CURRENCY + r"\s+" + CURRENCY + r"\s*")
NUMBERED = re.compile(r"\s*\d+[.)](?:\s+|$)")
TABLE = re.compile(
    r"\s*(?:(?P<number>#|no\.?|line(?: no\.?)?)\s+)?(?P<item>\S.*?)\s{2,}"
    r"(?P<text>description)\s+(?P<quantity>qty|quantity)\b",
    re.I,
)
ITEM = re.compile(
    r"(?:products?|items?|services?|activity|part)(?:[ /]+(?:or|name|no\.?|number|services?))*",
    re.I,
)
HEADER = re.compile(
    r"^(estimate|invoice)(?:\s+(?:no(?!tes?\b)\.?|number)|\s*#)\s*:?\s*([^.:\s]\S*)", re.I
)
# Wrapped text sits directly below its row. Notes and footers are further away.
MAX_GAP = 1


class Columns(NamedTuple):
    item: int
    description: int
    quantity: int
    named: bool  # one recognised item column comes before the description
    number: int  # row numbers start left of this


class Row:
    """One printed line item. Uncertain values stay blank, so the review cannot be saved as is."""

    def __init__(self) -> None:
        self.item = self.description = self.quantity = self.amount = ""
        self.unsure = False  # the item name cannot be told apart from the description

    def add(self, text: str, start: int, columns: Columns | None) -> None:
        """Place text by its position on the page."""
        parts = [(start + m.start(), m[0]) for m in re.finditer(r"\S+(?:\s\S+)*", text)]
        if columns is None:
            self.unsure = True
            edge = 0
        else:
            edge = columns.description - 1
            self.unsure |= not columns.named or any(
                at < edge and at + len(value) > edge + 2 for at, value in parts
            )
        self.item = join(self.item, " ".join(value for at, value in parts if at < edge))
        self.description = join(
            self.description, " ".join(value for at, value in parts if at >= edge)
        )

    def data(self) -> dict[str, str]:
        item, description = self.item, self.description
        if self.unsure:
            item, description = "", join(item, description)
        return {
            "item": item,
            # Many shop lines use the item name alone. Keep a readable description for them.
            "description": description or item,
            "quantity": self.quantity,
            "amount": self.amount,
        }


def join(first: str, more: str) -> str:
    """Rejoin wrapped text. A trailing hyphen belongs to the word it splits."""
    if not first or not more:
        return first or more
    return first + more if re.search(r"\w-$", first) else first + " " + more


def numbered(line: str, columns: Columns | None) -> Row | None:
    """Read a line item. Quantity times rate must give the amount, or the quantity is blank."""
    row = Row()
    if m := ROW.fullmatch(line):
        quantity, rate, amount = (m[i].replace(",", "") for i in (2, 3, 4))
        placed = columns is None or m.end(2) >= columns.quantity
        if not Decimal(rate):
            # Any quantity fits a zero price. Trust only a separate cell in the right column.
            apart = m.start(2) - m.end(1) >= 2
            placed = columns is not None and apart and m.start(2) >= columns.quantity - 1
        if placed and abs(Decimal(quantity) * Decimal(rate) - Decimal(amount)) <= Decimal("0.01"):
            row.quantity = quantity
            row.add(m[1], m.start(1), columns)
        else:
            row.add(line[m.start(1) : m.end(2)], m.start(1), columns)
        row.amount = amount
        return row
    if columns is None or not (m := NUMBERED.match(line)):
        return None
    # Something is missing. Keep the row, so that the review shows it.
    start, text = m.end(), line[m.end() :]
    if priced := PRICED.fullmatch(text):
        text, row.amount = priced[1], priced[3].replace(",", "")
    row.add(text, start, columns)
    return row


def rows(pages: list[str]) -> tuple[list[dict[str, str]], list[str]]:
    """Read table rows by column, with notes on anything the review should look at."""
    found: list[Row] = []
    check: list[str] = []
    pending = False
    for number, page in enumerate(pages, 1):
        columns: Columns | None = None
        current: Row | None = None
        skipping = False  # after unclear text, name the rest of it too
        gap = 0
        before = len(found)

        def skip(line: str, page: int = number) -> None:
            where = f"Row {len(found)}" if found else f"Page {page}"
            check.append(f"{where}: not included, “{' '.join(line.split())[:80]}”")

        for line in page.splitlines():
            if not line.strip():
                gap += 1
                continue
            at = len(line) - len(line.lstrip())
            if m := TABLE.match(line):
                item = m.start("item")
                named = ITEM.fullmatch(m["item"]) is not None
                # Without a heading of their own, row numbers sit in the first column.
                limit = item - 1 if m["number"] and named else item + 2
                columns = Columns(item, m.start("text"), m.start("quantity"), named, limit)
                current = None
            elif columns is not None and at >= columns.quantity - 1:
                current = None  # the totals
            elif re.fullmatch(r"\s*\d+[.)]\s*", line) and (columns is None or at < columns.number):
                if pending:
                    found.append(Row())
                current, pending = None, True
            elif (
                own := NUMBERED.match(line) is not None and (columns is None or at < columns.number)
            ) or (pending and ROW.fullmatch(line)):
                if pending and own:
                    found.append(Row())
                if row := numbered(line, columns):
                    found.append(row)
                else:
                    skip(line)
                current, pending, skipping = row, False, False
            elif current is not None and columns is not None:
                priced = re.search(CURRENCY, line[columns.quantity - 1 :])
                if gap > MAX_GAP or at < columns.item - 1:
                    current = None
                elif priced:
                    if not re.match(r"\s*(?:sub[ -]?)?total\b", line, re.I):
                        skip(line)
                    current = None
                elif skipping or (
                    columns.named
                    and len(line.rstrip()) < columns.description
                    and not (current.item.endswith("-"))
                ):
                    # A section heading and a wrapped item name look the same here.
                    skip(line)
                    skipping = True
                else:
                    current.add(line, 0, columns)
            gap = 0
        if columns is None and len(found) > before:
            check.append(
                f"Page {number}: no column headings. Enter part numbers and any wrapped text."
            )
        elif columns is not None and len(found) == before:
            check.append(f"Page {number}: no rows could be read from the table.")
        elif columns is not None and not columns.named:
            check.append(f"Page {number}: unfamiliar columns. Enter the part numbers.")
    if pending:
        found.append(Row())
    return [row.data() for row in found], check


def parse(text: str) -> dict[str, Any]:
    pages = text.split("\f")
    lines = [" ".join(line.split()) for page in pages for line in page.splitlines()]
    refs = {(m[1].lower(), m[2]) for line in lines if (m := HEADER.match(line))}
    if len(refs) != 1:
        raise ValueError("Expected a single document number")
    kind, ref = refs.pop()
    found, check = rows(pages)
    data: dict[str, Any] = {"kind": kind, "ref": ref, "lines": found, "check": check}
    for name, label in [("subtotal", r"sub[ -]?total"), ("total", "total")]:
        matches = [
            m[1].replace(",", "")
            for s in lines
            if (m := re.fullmatch(label + r"\s*:?\s*" + CURRENCY, s, re.I))
        ]
        data[name] = matches[0] if len(matches) == 1 else ""
    return data


def extract(source: bytes, kind: str = "") -> dict[str, Any]:
    reader = PdfReader(BytesIO(source), strict=True)
    if reader.is_encrypted or not 1 <= len(reader.pages) <= 20:
        raise ValueError("Unsupported PDF")
    pages = []
    for page in reader.pages:
        text = page.extract_text(extraction_mode="layout")
        if len(text) > 100_000:
            raise ValueError("Page too long")
        pages.append(text.replace("\f", " "))
    if kind == "repair":  # with its columns
        return {"kind": kind, "pages": pages}
    if kind == "technical":
        return {
            "kind": "technical",
            "pages": [" ".join(text.replace(chr(0), " ").split()) for text in pages],
        }
    return parse("\f".join(pages))


if __name__ == "__main__":  # pragma: no cover
    import resource

    resource.setrlimit(resource.RLIMIT_CPU, (5, 5))
    resource.setrlimit(resource.RLIMIT_AS, (512 * 1024**2, 512 * 1024**2))
    print(json.dumps(extract(sys.stdin.buffer.read(5_000_001), sys.argv[1])))
