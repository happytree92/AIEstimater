"""Local reader for technical and QuickBooks PDFs. Invoked as a bounded child process."""

import json
import re
import sys
from io import BytesIO
from typing import Any

from pypdf import PdfReader

CURRENCY = r"\$\s*((?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)\.[0-9]{2})"
ROW = re.compile(r"^\d+[.)]\s+(.+?)\s+(\d+(?:\.\d+)?)\s+" + CURRENCY + r"\s+" + CURRENCY + "$")
HEADER = re.compile(
    r"^(estimate|invoice)\s*(?:no(?=\b|\d)\.?|number(?=\b|\d)|#)\s*:?\s*([^.:\s]\S*)", re.I
)


def parse(text: str) -> dict[str, Any]:
    lines = [" ".join(line.split()) for line in text.splitlines()]
    refs = {(m[1].lower(), m[2]) for line in lines if (m := HEADER.match(line))}
    if len(refs) != 1:
        raise ValueError("Expected a single document number")
    kind, ref = refs.pop()
    data: dict[str, Any] = {"kind": kind, "ref": ref, "lines": []}
    for name, label in [("subtotal", r"sub[ -]?total"), ("total", "total")]:
        matches = [
            m[1].replace(",", "")
            for s in lines
            if (m := re.fullmatch(label + r"\s*:?\s*" + CURRENCY, s, re.I))
        ]
        data[name] = matches[0] if len(matches) == 1 else ""
    for line in lines:
        if m := ROW.fullmatch(line):
            data["lines"].append(
                {"description": m[1], "quantity": m[2], "amount": m[4].replace(",", "")}
            )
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
        pages.append(text)
    if technical:
        return {
            "kind": "technical",
            "pages": [" ".join(text.replace(chr(0), " ").split()) for text in pages],
        }
    return parse("\n".join(pages))


if __name__ == "__main__":  # pragma: no cover
    import resource

    resource.setrlimit(resource.RLIMIT_CPU, (5, 5))
    resource.setrlimit(resource.RLIMIT_AS, (512 * 1024**2, 512 * 1024**2))
    print(
        json.dumps(extract(sys.stdin.buffer.read(5_000_001), technical=sys.argv[1] == "technical"))
    )
