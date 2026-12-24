"""Part numbers that look like phone numbers, and which labor is taxed (change 2.7, part d)."""

from typing import Any

import pytest

from estimator.tools.answers import Answers, clean, clean_number
from estimator.tools.left_out import also_had
from estimator.workspace.documents import Document, Preferences
from estimator.workspace.similar import PastJob
from estimator.workspace.vehicle import Car

LONG = "4410298765"
PHONE = ["555", "010", "4477"]


def quote(*lines: dict[str, Any], **values: Any) -> Document:
    known = {"kind": "part", "description": "Fork boot", "taxable": True}
    made = [known | {"line_id": f"L{at}"} | line for at, line in enumerate(lines, 1)]
    return Document.model_validate({"lines": made} | values)


@pytest.mark.parametrize("number", [LONG, f"{LONG}-A", f"MB-{LONG}", "CFB-2", ""])
def test_ten_digits_in_a_row_are_a_part_number(number: str) -> None:
    assert clean_number(number) == number


@pytest.mark.parametrize(
    "text",
    [
        *(sign.join(PHONE) for sign in "-. "),
        f"555-{PHONE[1]}{PHONE[2]}",
        f"call {LONG}",
        "1EXAMPLE" + "0TEST0042",
        "4" * 17,
        "parts@example.com",
    ],
)
def test_anything_else_private_goes(text: str) -> None:
    assert "[removed]" in clean_number(text)


def test_outside_a_number_field_ten_digits_go() -> None:
    assert LONG not in clean(f"Clutch fork {LONG}")


def test_a_past_part_without_a_name_is_called_by_its_number() -> None:
    camry = Car(year=2012, make="Toyota", model="Camry")
    rows = [
        {"item": LONG, "description": "", "quantity": "1", "amount": "9.00"},
        {"item": "Labor", "description": "Replace water pump", "quantity": "1", "amount": "9.00"},
    ]
    job = PastJob("Camry water pump", camry, rows, ["part", "hours"])
    labor = {"kind": "labour", "description": "Replace water pump"}
    had = also_had(
        quote(labor, brief="Water pump", vehicle=camry.text(), car=camry, needs_acceptance=True),
        [job],
    )
    assert had is not None
    assert had.names() == [LONG]


@pytest.mark.parametrize(
    ("said", "left"),
    [
        ("Fork boot CFB-2, 2015 Mustang GT", False),
        ("Fork boot (CFB-2), please", False),
        ("Fork boot CFB-2 is 45, thanks", True),
        ("Fork boot CFB-2 four fifty", True),
        ("Fork boot CFB-2, 4 fifty ish", True),
        ("Fork boot CFB-3, 2015 Mustang GT", True),  # not the number on the line
    ],
)
def test_the_part_number_of_a_line_is_no_price(said: str, left: bool) -> None:
    assert bool(Answers([said], [""]).not_used(quote({"code": "CFB-2"}))) is left


def test_more_labor_is_taxed_like_the_labor_on_the_quote() -> None:
    taxed, untaxed = ({"kind": "labour", "taxable": taxed} for taxed in (True, False))
    for usual in (True, False):
        assert quote({"taxable": not usual}).taxes_labor(usual) is usual, "parts say nothing"
        assert quote(taxed).taxes_labor(usual) is True
        assert quote(untaxed).taxes_labor(usual) is False
        assert quote(taxed, untaxed).taxes_labor(usual) is usual


def test_the_setting_is_left_out_while_labor_is_taxed() -> None:
    """So that settings from before it mean the same."""
    assert "tax_labor" not in Preferences().model_dump(mode="json")
    assert Preferences(tax_labor=False).model_dump(mode="json")["tax_labor"] is False
