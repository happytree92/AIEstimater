"""What a line's own markup does to the saved quote (change 3.2, ADR-0050). Invented data only."""

from decimal import Decimal
from typing import Any

import pytest

from estimator.workspace.documents import Document, Entry, saved

SHOP: dict[str, Any] = {
    "line_id": "L1",
    "kind": "service",
    "description": "Machine shop",
    "taxable": True,
    "quantity": "1",
    "unit_cost": "1400",
    "markup_percent": "10",
    "source": "You wrote",
    "markup_said": {"percent": "10", "words": "mark it up 10%", "message": 0, "number": 1},
}
PART: dict[str, Any] = {
    "line_id": "L2",
    "kind": "part",
    "description": "Belt",
    "taxable": True,
    "quantity": "1",
    "unit_cost": "20",
    "markup_percent": "25",
    "usual_markup": True,
    "source": "You wrote",
}


def quote(**shop: Any) -> Document:
    lines = [Entry.model_validate(SHOP | shop), Entry.model_validate(PART)]
    return Document(lines=tuple(lines), tax_percent=Decimal(0), hourly_rate=Decimal(100))


def subtotal(doc: Document) -> str:
    result = doc.calculate()
    assert result is not None
    assert result.totals is not None
    return f"{result.totals.subtotal:.2f}"


def test_a_new_markup_for_the_quote_goes_past_it() -> None:
    assert subtotal(quote()) == "1565.00"
    changed = quote().with_rate("markup", Decimal(50))
    assert subtotal(changed) == "1570.00"
    assert [line.markup_percent for line in changed.lines] == [Decimal(10), Decimal(50)]


def test_a_markup_typed_on_the_page_replaces_it() -> None:
    typed = quote(markup_percent="15").tidied()
    assert typed.lines[0].markup_said is None
    assert subtotal(typed) == "1635.00"
    cleared = quote(markup_percent=None).tidied()
    assert cleared.lines[0].markup_said is None


@pytest.mark.parametrize("gone", [{"unit_cost": None}, {"unit_price": "1500"}])
def test_it_stays_while_it_has_nothing_to_do(gone: dict[str, Any]) -> None:
    line = quote(markup_percent=None, **gone).tidied().lines[0]
    assert line.markup_said is not None
    assert line.markup_percent is None


def test_a_line_without_one_is_saved_as_before() -> None:
    lines = quote(markup_said=None).model_dump(mode="json")["lines"]
    assert all("markup_said" not in line for line in lines)


def test_it_is_saved_and_read_again_also_if_needed() -> None:
    for doc in (quote(), quote(if_needed={"words": "if needed"})):
        stored = doc.model_dump(mode="json")
        assert saved(Document, stored) == doc
        line = stored["lines"][0]
        assert line["markup_said"]["words"] == "mark it up 10%"
        assert (line["markup_percent"] is None) == ("if_needed" in line)
