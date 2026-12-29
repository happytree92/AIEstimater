"""The sections of a quote: their names, their lines and what they add up to (roadmap 3.1).

Written before the code. Invented data only.
"""

from datetime import date
from decimal import Decimal
from io import BytesIO
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from pydantic import ValidationError
from pypdf import PdfReader

from estimator.tools.render import block
from estimator.workspace.documents import Document, Preferences, saved
from estimator.workspace.pdf import render

DAY = date(2026, 1, 2)
Line = dict[str, Any]


def line(section: str = "", price: str = "10", **more: Any) -> Line:
    base = {"kind": "part", "taxable": True, "quantity": "1", "description": "Demo part"}
    return base | {"unit_price": price, "section": section} | more


def quote(*lines: Line) -> Document:
    values = [one | {"line_id": f"L{at}"} for at, one in enumerate(lines, 1)]
    shop = {"customer": "Demo Customer", "vehicle": "2010 Outback", "tax_percent": "6"}
    return Document.model_validate(shop | {"hourly_rate": "100", "lines": values})


def sections(doc: Document) -> list[tuple[str, str]]:
    result = doc.calculate()
    assert result is not None
    return [(one.name, str(one.subtotal)) for one in result.sections]


def printed(doc: Document) -> str:
    pdf = render(1, 1, DAY, doc, doc.for_customer(), Preferences())
    return "\n".join(page.extract_text() for page in PdfReader(BytesIO(pdf)).pages)


@pytest.mark.parametrize(
    ("typed", "kept"),
    [
        (" Short   block ", "Short block"),
        ("Short\nblock", "Short block"),
        ("Short\0block\u202e", "Short block"),
        ("Short\u2028block", "Short block"),
        ("other", ""),
        ("OTHER ", ""),
        (" \n\0", ""),
    ],
)
def test_a_name_is_cleaned(typed: str, kept: str) -> None:
    assert quote(line(typed)).lines[0].section == kept


def test_a_name_that_is_too_long_is_refused() -> None:
    with pytest.raises(ValidationError):
        quote(line("x" * 161))


def test_the_first_spelling_counts_for_all() -> None:
    doc = quote(line("Short block"), line("SHORT  BLOCK", "5"), line("", "1"))
    assert sections(doc) == [("Short block", "15.00"), ("Other", "1.00")]
    last = doc.lines[2].model_copy(update={"section": "short block"})
    changed = doc.model_copy(update={"lines": (*doc.lines[:2], last)})
    assert sections(changed.tidied()) == [("Short block", "16.00")]


def test_an_if_needed_line_is_in_no_section() -> None:
    doc = quote(line("Short block"), line("Short block", "85", if_needed={}))
    assert sections(doc) == [("Short block", "10.00")]
    only = quote(line(), line("Short block", "85", if_needed={}))
    assert sections(only) == []
    assert "Short block" not in block(1, only)


def test_a_quote_without_sections_is_saved_and_drawn_as_before() -> None:
    doc = quote(line(), line("", "5"))
    stored = doc.model_dump(mode="json")
    assert all("section" not in one for one in stored["lines"])
    assert "Other" not in block(1, doc)
    assert "Other" not in printed(doc)
    assert saved(Document, stored) == doc


def test_the_chat_groups_the_lines_and_keeps_their_numbers() -> None:
    doc = quote(
        line("Short block", description="Rings"),
        line("", "3", description="Oil"),
        line("Short block", "5", description="Bearings"),
        line("Short block", "85", description="Pump", if_needed={}),
    )
    rows = [row for row in block(1, doc).splitlines() if row.startswith("| ")][1:]
    assert [row.split("|")[1:3] + row.split("|")[5:6] for row in rows] == [
        [" ", " **Short block** ", " **$15.00** "],
        [" 1 ", " Rings ", " $10.00 "],
        [" 3 ", " Bearings ", " $5.00 "],
        [" ", " **Other** ", " **$3.00** "],
        [" 2 ", " Oil ", " $3.00 "],
        [" ", " **If needed, not in the total** (before tax) ", " "],
        [" 4 ", " Pump ", " $85.00 "],
    ]


def test_an_unfinished_quote_shows_the_names_without_subtotals() -> None:
    doc = quote(line("Short block"), line("Short block", unit_price=None))
    assert "| | **Short block** | | |  | |" in block(1, doc)


def test_a_name_is_escaped_where_it_shows() -> None:
    name = "A|B <b>&amp;</b> **x** [y](z)"
    doc = quote(line(name))
    assert r"**A\|B \<b\>&amp;\</b\> \*\*x\*\* \[y\](z)**" in block(1, doc)
    assert name in printed(doc).replace("\n", " ")


def test_the_pdf_has_a_heading_and_a_subtotal_for_each() -> None:
    doc = quote(
        line("Short block", description="Rings"),
        line("", "3", description="Oil"),
        line("Short block", "5", description="Bearings"),
    )
    text = printed(doc)
    parts = ["Short block", "Rings", "Bearings", "Subtotal Short block", "$15.00", "Other", "Oil"]
    places = [text.index(part) for part in parts]
    assert places == sorted(places)
    assert text.index("Subtotal Other") < text.index("$18.00") < text.index("$19.08")


NAMES = st.sampled_from(["", "Short block", "short  BLOCK", "Heads", "other", "Fluids"])


ROW = st.tuples(NAMES, st.integers(0, 99999), st.booleans(), st.booleans())


@settings(deadline=None, max_examples=60)
@given(st.lists(ROW, min_size=1, max_size=8))
def test_every_line_is_in_one_section_and_they_add_up(
    rows: list[tuple[str, int, bool, bool]],
) -> None:
    lines = [
        line(name, str(Decimal(cents) / 100), taxable=taxed) | ({"if_needed": {}} if apart else {})
        for name, cents, taxed, apart in rows
    ]
    doc = quote(*lines)
    result = doc.calculate()
    assert result is not None
    if result.totals is None:
        return
    grouped = doc.by_section()
    assert sorted(at for _, each in grouped for at, _ in each) == [
        at for at, one in enumerate(doc.lines, 1) if one.counts
    ]
    if result.sections:
        assert sum(one.subtotal for one in result.sections) == result.totals.subtotal
        assert [name for name, _ in grouped] == [one.name for one in result.sections]
        assert len({name.casefold() for name, _ in grouped}) == len(grouped)
