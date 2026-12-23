"""Drafts read back from the database (docs/data-model.md). Invented data only."""

import pytest
from pydantic import ValidationError

from estimator.workspace.documents import Document, saved

KIT = {"line_id": "L1", "kind": "part", "description": "Clutch kit", "taxable": True}
PRICED = KIT | {"quantity": "2", "unit_price": "50.00"}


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
