"""Drafts read back from the database (docs/data-model.md). Invented data only."""

from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError

from estimator.tools.render import block
from estimator.workspace.documents import Document, saved

KIT = {"line_id": "L1", "kind": "part", "description": "Clutch kit", "taxable": True}
PRICED = KIT | {"quantity": "2", "unit_price": "50.00"}


def draft(*lines: dict[str, Any], **values: Any) -> Document:
    fee = {"percent": "3", "base": "total", "taxable": True}
    return saved(Document, {"card_fee": fee, "lines": lines} | values)


def test_a_saved_record_drops_unknown_fields_at_every_level() -> None:
    decision = {"kind": "part", "reason": "Compared"} | dict.fromkeys(
        ("vehicle", "code", "description", "reference", "expected_code", "concern"), ""
    )
    fee = {"percent": "3"}
    known = {"tax_percent": "10", "card_fee": fee, "lines": [PRICED | {"decision": decision}]}
    line = PRICED | {"decision": decision | {"newer": 1}, "newer": 1}
    newer = {"tax_percent": "10", "card_fee": fee | {"newer": 1}, "lines": [line], "newer": 1}
    assert saved(Document, newer) == Document.model_validate(known)
    with pytest.raises(ValidationError) as strict:
        Document.model_validate(newer)
    assert strict.value.error_count() == 4, "what the browser sends is still refused"


def test_a_saved_record_with_a_wrong_value_is_still_refused() -> None:
    with pytest.raises(ValidationError):
        saved(Document, {"tax_percent": "-1"})


@pytest.mark.parametrize("values", [{}, {"tax_percent": None}])
def test_without_a_tax_rate_the_lines_have_prices_and_there_is_no_total(
    values: dict[str, Any],
) -> None:
    result = draft(PRICED, **values).calculate()
    assert result is not None
    assert [line.amount for line in result.lines] == [Decimal("100.00")]
    assert result.totals is None


def test_a_tax_rate_of_zero_is_a_rate() -> None:
    result = draft(PRICED, tax_percent="0").calculate()
    assert result is not None
    assert result.totals is not None
    assert result.totals.total == Decimal("103.00")


@pytest.mark.parametrize(
    ("line", "tax", "problems"),
    [
        (PRICED, None, ["the quote needs a sales tax rate in Administration."]),
        (KIT, "10", ["line 1 still needs an answer."]),
        (
            KIT,
            None,
            [
                "line 1 still needs an answer.",
                "the quote needs a sales tax rate in Administration.",
            ],
        ),
    ],
)
def test_the_quote_names_everything_that_is_missing(
    line: dict[str, Any], tax: str | None, problems: list[str]
) -> None:
    rows = block(1, draft(line, tax_percent=tax)).splitlines()
    start = "**Not finished:** "
    assert [row.removeprefix(start) for row in rows if row.startswith(start)] == problems
    assert not any(row.startswith("**Total") for row in rows)
