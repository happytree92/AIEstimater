"""How an "if needed" line is kept (ADR-0050). Invented data only."""

from datetime import date
from decimal import Decimal
from io import BytesIO
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st
from pypdf import PdfReader

from estimator.tools.held import hold, release
from estimator.workspace.documents import (
    FOR_PAGE,
    Document,
    Entry,
    Held,
    IfNeeded,
    Preferences,
    saved,
)
from estimator.workspace.pdf import render

PART: dict[str, Any] = {
    "line_id": "L2",
    "kind": "part",
    "description": "Tensioner",
    "quantity": "2",
    "taxable": True,
}
MARK = {"if_needed": {"words": "the tensioner if needed"}}
SAID = {"message": 1, "number": 0}
SUGGESTED = {"unit_price": "40.00", "source": "Demo job", "jobs": 1}
VALUES: list[dict[str, Any]] = [
    {"unit_price": "85.00", "source": "You wrote x", "said": SAID},
    {"unit_cost": "40.00", "markup_percent": "25", "usual_markup": True, "cost_said": SAID},
    {"suggested": SUGGESTED, "one_set": True, "quantity": "1"},
    {"quantity": None, "suggested": SUGGESTED | {"quantity": "2"}},
    {"held": {"message": 1, "kept": {"unit_price": "85.00"}}, "source": "Waiting"},
    {"kind": "labour", "quantity": "1.5", "hours_confirmed": True, "said": SAID},
    {"kind": "labour", "quantity": None, "suggested": {"quantity": "3", "jobs": 1}},
    {},
]
MONEY = ("unit_price", "unit_cost", "markup_percent", "suggested", "held", "source")


def document(*lines: dict[str, Any], **values: Any) -> Document:
    main: dict[str, Any] = {"line_id": "L1", "kind": "part", "description": "Kit", "quantity": "1"}
    main |= {"taxable": True, "unit_price": "100.00"}
    basis = {"customer": "Demo", "vehicle": "2010 Subaru Outback", "tax_percent": "10"}
    basis["hourly_rate"] = "100"
    return Document.model_validate(basis | values | {"lines": [main, *lines]})


@pytest.mark.parametrize("values", VALUES)
def test_what_is_saved_has_no_price_where_an_earlier_version_looks(values: dict[str, Any]) -> None:
    line = Entry.model_validate(PART | MARK | values)
    kept = line.model_dump(mode="json")
    assert not any(kept.get(key) for key in MONEY)
    assert (kept["quantity"] is None) or line.kind == "part"
    assert saved(Entry, kept) == line, "and it comes back whole"
    flat = line.model_dump(mode="json", context=FOR_PAGE)
    assert Entry.model_validate(flat) == line, "the page sends it back the other way"
    assert Entry.model_validate(line.model_dump()) == line

    plain = Entry.model_validate(PART | values).model_dump(mode="json")
    assert plain == Entry.model_validate(plain).model_dump(mode="json")
    assert "if_needed" not in plain


def test_the_earlier_form_of_a_draft_is_the_same_as_before() -> None:
    """Nothing new is saved for a quote that has no such line."""
    assert "if_needed" not in document().model_dump_json()


def test_a_held_price_waits_and_comes_back() -> None:
    line = Entry.model_validate(PART | MARK | VALUES[0])
    waits = hold(line, Held(message=2, price=True))
    assert waits.unit_price is None
    assert waits.if_needed == line.if_needed
    again = saved(Entry, waits.model_dump(mode="json"))
    assert release(again) == line


def test_a_new_yes_for_a_changed_mark() -> None:
    doc = document(PART | {"unit_price": "85.00"})
    line = doc.lines[1].model_copy(update={"if_needed": IfNeeded()})
    changed = doc.model_copy(update={"lines": (doc.lines[0], line)})
    assert not doc.same_offer(changed)
    assert changed.moves_a_line(doc)
    assert not changed.moves_a_line(changed)


def test_without_a_tax_rate_there_are_no_sections_either(monkeypatch: pytest.MonkeyPatch) -> None:
    """The engine adds them up. No line has a section yet, so one is put in here."""
    named = Entry.for_engine

    def in_section(self: Entry) -> Any:
        return named(self).model_copy(update={"section": "Engine"})

    monkeypatch.setattr(Entry, "for_engine", in_section)
    assert (result := document().calculate())
    assert [one.name for one in result.sections] == ["Engine"]
    assert (result := document(tax_percent=None).calculate())
    assert (result.totals, result.sections) == (None, ())


def test_a_part_that_the_customer_brings_loses_the_mark() -> None:
    line = Entry.model_validate(PART | MARK | {"kind": "customer_supplied"})
    assert line.tidied().if_needed is None


amounts = st.decimals(min_value=0, max_value=5000, places=2)


@given(st.lists(amounts, max_size=5), st.lists(amounts, min_size=1, max_size=5), amounts)
def test_an_if_needed_line_never_changes_a_total(
    counted: list[Decimal], extra: list[Decimal], tax: Decimal
) -> None:
    def priced(name: str, values: list[Decimal], mark: dict[str, Any]) -> list[dict[str, Any]]:
        return [
            PART | mark | {"line_id": f"{name}{at}", "unit_price": value}
            for at, value in enumerate(values)
        ]

    rate = str(tax % 100)
    fee = {"percent": "3", "base": "total", "taxable": True}
    plain = document(*priced("a", counted, {}), tax_percent=rate, card_fee=fee)
    lines = [*priced("a", counted, {}), *priced("b", extra, MARK)]
    more = document(*lines, tax_percent=rate, card_fee=fee)
    one, other = plain.calculate(), more.calculate()
    assert one
    assert other
    assert one.totals == other.totals
    again = saved(Document, more.model_dump(mode="json")).calculate()
    assert again == other


def test_the_pdf_prints_a_name_as_it_is() -> None:
    """A name is text, never markup for the PDF."""
    name = "Seal <b>kit</b> & <i>gasket"
    doc = document(PART | MARK | VALUES[0] | {"description": name})
    pdf = render(1, 1, date(2026, 1, 2), doc, doc.for_customer(), Preferences())
    assert name in PdfReader(BytesIO(pdf)).pages[0].extract_text().replace("\n", " ")
