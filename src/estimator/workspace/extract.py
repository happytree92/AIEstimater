"""Local reader for technical and QuickBooks PDFs. Invoked as a bounded child process."""

import json
import re
import sys
from io import BytesIO
from typing import Any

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
NUMBERED = re.compile(r"\s*\d+[.)](?:\s|$)")
TABLE = re.compile(r"\s*(?:#\s+)?(\S.*?)\s{2,}(description)\s+(qty|quantity)\b", re.I)
HEADER = re.compile(
    r"^(estimate|invoice)(?:\s+(?:no(?!tes?\b)\.?|number)|\s*#)\s*:?\s*([^.:\s]\S*)", re.I
)
# Wrapped text sits close below its row. Notes and footers are further away.
MAX_GAP = 2


def join(first: str, more: str) -> str:
    """Rejoin wrapped text. A trailing hyphen belongs to the word it splits."""
    if not first or not more:
        return first or more
    return first + more if re.search(r"\w-$", first) else first + " " + more


def split(text: str, start: int, columns: tuple[int, int] | None) -> tuple[str, str]:
    """Separate the item name from the description by position, or keep them together."""
    parts = [(start + m.start(), m[0]) for m in re.finditer(r"\S+(?:\s\S+)*", text)]
    if columns is None:
        return "", " ".join(value for _, value in parts)
    edge = columns[1] - 1
    item = " ".join(value for at, value in parts if at < edge)
    description = " ".join(value for at, value in parts if at >= edge)
    if any(at < edge and at + len(value) > edge + 2 for at, value in parts):
        # The columns run into each other. Leave the split to the person checking it.
        return "", " ".join((item, description)).strip()
    return item, description


def rows(pages: list[str]) -> list[dict[str, str]]:
    """Read table rows by column. Section subtotals and text outside the table are skipped."""
    found: list[dict[str, str]] = []
    pending = False
    for page in pages:
        columns: tuple[int, int] | None = None
        limit = 0
        current: dict[str, str] | None = None
        gap = 0
        for line in page.splitlines():
            if not line.strip():
                gap += 1
                continue
            if m := TABLE.match(line):
                columns, limit = (m.start(1), m.start(2)), m.start(3)
                current = None
            elif (m := ROW.fullmatch(line)) and (pending or NUMBERED.match(line)):
                item, description = split(m[1], m.start(1), columns)
                current = {
                    "item": item,
                    "description": description,
                    "quantity": m[2].replace(",", ""),
                    "amount": m[4].replace(",", ""),
                }
                found.append(current)
                pending = False
            elif re.fullmatch(r"\s*\d+[.)]\s*", line):
                current, pending = None, True
            elif current is not None and columns is not None:
                at = len(line) - len(line.lstrip())
                if (
                    gap > MAX_GAP
                    or not columns[0] - 1 <= at < limit - 1
                    or re.search(CURRENCY, line)
                ):
                    current = None
                else:
                    item, description = split(line, 0, columns)
                    current["item"] = join(current["item"], item)
                    current["description"] = join(current["description"], description)
            gap = 0
    for row in found:
        # Many shop lines use the item name alone. Keep a readable description for them.
        row["description"] = row["description"] or row["item"]
    return found


def parse(text: str) -> dict[str, Any]:
    pages = text.split("\f")
    lines = [" ".join(line.split()) for page in pages for line in page.splitlines()]
    refs = {(m[1].lower(), m[2]) for line in lines if (m := HEADER.match(line))}
    if len(refs) != 1:
        raise ValueError("Expected a single document number")
    kind, ref = refs.pop()
    data: dict[str, Any] = {"kind": kind, "ref": ref, "lines": rows(pages)}
    for name, label in [("subtotal", r"sub[ -]?total"), ("total", "total")]:
        matches = [
            m[1].replace(",", "")
            for s in lines
            if (m := re.fullmatch(label + r"\s*:?\s*" + CURRENCY, s, re.I))
        ]
        data[name] = matches[0] if len(matches) == 1 else ""
    return data


def extract(source: bytes, *, technical: bool = False) -> dict[str, Any]:
    reader = PdfReader(BytesIO(source), strict=True)
    if reader.is_encrypted or not 1 <= len(reader.pages) <= 20:
        raise ValueError("Unsupported PDF")
    pages = []
    for page in reader.pages:
        text = page.extract_text(extraction_mode="layout")
        if len(text) > 100_000:
            raise ValueError("Page too long")
        pages.append(text.replace("\f", " "))
    if technical:
        return {
            "kind": "technical",
            "pages": [" ".join(text.replace(chr(0), " ").split()) for text in pages],
        }
    return parse("\f".join(pages))


if __name__ == "__main__":  # pragma: no cover
    import resource

    resource.setrlimit(resource.RLIMIT_CPU, (5, 5))
    resource.setrlimit(resource.RLIMIT_AS, (512 * 1024**2, 512 * 1024**2))
    print(
        json.dumps(extract(sys.stdin.buffer.read(5_000_001), technical=sys.argv[1] == "technical"))
    )
