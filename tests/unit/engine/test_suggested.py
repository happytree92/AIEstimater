"""Engine `manual-3`: a line may carry a likely value that nobody accepted yet (ADR-0042).

It counts in the total and is always marked. A real value wins, and without a suggestion every
result is that of `manual-2`. Invented data only.
"""

import ast
from decimal import ROUND_DOWN, Decimal, localcontext
from pathlib import Path
from typing import Any, get_args

import pytest
from hypothesis import given
from hypothesis import strategies as st
from pydantic import ValidationError

from estimator.engine import preview as engine
from estimator.engine.preview import CardFee, Draft, Line, Preview, preview


def item(key: str = "a", **changes: Any) -> Line:
    """A part with one of everything it needs, except a price."""
    base = {"line_id": key, "description": "Demo", "kind": "part", "taxable": True}
    return Line.model_validate(base | {"quantity": "1"} | changes)


def draft(*lines: Line, tax: str = "6", rate: str = "120", **values: Any) -> Draft:
    return Draft(tax_percent=Decimal(tax), hourly_rate=Decimal(rate), lines=lines, **values)


def dumped(result: Preview) -> Any:
    """What is stored with an exported revision."""
    return result.model_dump(mode="json")


# --- What a suggestion does ------------------------------------------------------------


def test_suggested_hours_and_prices_count_and_are_marked() -> None:
    """Kit 680.00 + bearing 23.00 + fluid 17.00 + 11 hours x 120.00 (1320.00) = 2040.00.
    Sales tax at 6 % is 122.40. Total 2162.40."""
    result = preview(
        draft(
            item("kit", unit_price="680"),
            item("bearing", suggested_unit_price="23.00"),
            item("fluid", kind="material", unit_price="17"),
            item("work", kind="labour", quantity=None, suggested_quantity="11"),
        )
    )
    assert [line.amount for line in result.lines] == [
        Decimal(680),
        Decimal(23),
        Decimal(17),
        Decimal(1320),
    ]
    assert [line.suggested for line in result.lines] == [False, True, False, True]
    assert [line.issues for line in result.lines] == [()] * 4, "nothing is left to ask"
    assert result.totals is not None
    assert result.totals.suggested is True
    assert (result.totals.subtotal, result.totals.tax) == (Decimal("2040.00"), Decimal("122.40"))
    assert result.totals.total == Decimal("2162.40")


def test_a_line_can_carry_both_a_suggested_quantity_and_price() -> None:
    """2 x 74.00 = 148.00, and 6 % tax is 8.88."""
    both = item(quantity=None, suggested_quantity="2", suggested_unit_price="74")
    result = preview(draft(both))
    (line,) = result.lines
    assert (line.unit_price, line.amount, line.suggested) == (Decimal(74), Decimal(148), True)
    assert result.totals is not None
    assert result.totals.total == Decimal("156.88")


REAL: list[tuple[dict[str, Any], dict[str, Any], str]] = [
    # What the line has, the suggestions it also has, and the amount: always from the real value.
    ({"quantity": "3", "unit_price": "10"}, {"suggested_quantity": "5"}, "30"),
    ({"unit_price": "10"}, {"suggested_unit_price": "99"}, "10"),
    ({"unit_price": "0"}, {"suggested_unit_price": "99"}, "0"),  # free is a price
    ({"unit_cost": "40", "markup_percent": "25"}, {"suggested_unit_price": "99"}, "50"),
    (
        {"kind": "labour", "quantity": "9", "hours_confirmed": True},
        {"suggested_quantity": "11"},
        "1080",
    ),
]


@pytest.mark.parametrize(("real", "suggestion", "amount"), REAL)
def test_a_real_value_wins(real: dict[str, Any], suggestion: dict[str, Any], amount: str) -> None:
    result = preview(draft(item(**real, **suggestion)))
    assert result == preview(draft(item(**real))), "as if there were no suggestion"
    assert result.lines[0].amount == Decimal(amount)
    assert result.lines[0].suggested is False
    assert result.totals is not None
    assert result.totals.suggested is False


@pytest.mark.parametrize(
    ("line", "issue"),
    [
        # The owner's own cost sets the price, so an old charge can't stand in for a markup.
        ({"unit_cost": "40", "suggested_unit_price": "99"}, "enter_markup"),
        # Hours that are on the line and not confirmed wait for the owner, as before.
        ({"kind": "labour", "quantity": "9", "suggested_quantity": "11"}, "confirm_hours"),
        # A quantity says nothing about the price, and hours need the shop's rate.
        ({"quantity": None, "suggested_quantity": "2"}, "enter_price"),
    ],
)
def test_a_suggestion_never_hides_a_question(line: dict[str, Any], issue: str) -> None:
    result = preview(draft(item(**line)))
    assert result.lines[0].issues == (issue,)
    assert result.lines[0].amount is None
    assert result.totals is None


def test_suggested_hours_still_need_the_shops_rate() -> None:
    work = item(kind="labour", quantity=None, suggested_quantity="11")
    result = preview(Draft(tax_percent=Decimal(6), lines=(work,)))
    assert result.lines[0].issues == ("enter_hourly_rate",)
    assert result.lines[0].suggested is True
    assert result.totals is None


def test_a_customers_own_part_stays_free() -> None:
    line = item(kind="customer_supplied", quantity=None, suggested_quantity="2")
    result = preview(draft(line, item("b", unit_price="10")))
    assert (result.lines[0].amount, result.lines[0].suggested) == (Decimal(0), True)
    assert result.totals is not None
    assert result.totals.suggested is True, "the 2 is still nobody's"


@pytest.mark.parametrize(
    "changes",
    [
        {"quantity": None},  # no quantity of either sort
        {"suggested_quantity": "0"},
        {"suggested_quantity": "-1"},
        {"suggested_quantity": 1.5},
        {"suggested_unit_price": 0.1},
        {"suggested_unit_price": "-1"},
        {"suggested_unit_price": "0.001"},
        {"suggested_unit_price": "10000000000"},
        {"kind": "labour", "suggested_unit_price": "12"},
        {"kind": "customer_supplied", "suggested_unit_price": "12"},
        # The engine works with numbers. Where they come from stays outside it.
        {"suggested_unit_price": "12", "source": "Demo job"},
        {"suggested": {"unit_price": "12", "source": "Demo job"}},
        {"suggested_unit_price": "12", "jobs": 3},
        {"suggested_unit_price": "12", "differs": "2014, not 2016"},
    ],
)
def test_a_suggestion_is_checked_like_a_real_value(changes: dict[str, Any]) -> None:
    item(suggested_quantity="2", suggested_unit_price="12")  # the plain one is fine
    with pytest.raises(ValidationError):
        item(**changes)


# --- Without a suggestion, `manual-2` --------------------------------------------------


def test_without_suggestions_the_stored_result_is_that_of_manual_2() -> None:
    """Every key and value, copied from `manual-2`. Only the version differs.

    3 x 3.02 (2.01 plus 50 %) = 9.06; 0.5 x 0.05 = 0.025, so 0.03; 1.25 x 80.00 = 100.00;
    supplied 0.00; 40.00 without tax. Subtotal 149.09, of which 109.09 is taxed at 5 %: 5.45.
    A 2 % card fee on 154.54 is 3.09, and with it 112.18 is taxed: 5.61. Total 157.79.
    """
    result = preview(
        draft(
            item("a", unit_cost="2.01", markup_percent="50", quantity="3"),
            item("b", kind="material", unit_price="0.05", quantity="0.5"),
            item("c", kind="labour", quantity="1.25", hours_confirmed=True),
            item("d", kind="customer_supplied"),
            item("e", kind="service", taxable=False, unit_price="40"),
            tax="5",
            rate="80",
            card_fee=CardFee(percent=Decimal(2)),
        )
    )
    keys = ("line_id", "unit_price", "amount", "basis", "issues")
    rows: list[tuple[object, ...]] = [
        ("a", "3.02", "9.06", "cost_plus", []),
        ("b", "0.05", "0.03", "owner", []),
        ("c", "80.00", "100.00", "hourly_rate", []),
        ("d", "0.00", "0.00", "customer_supplied", []),
        ("e", "40.00", "40.00", "owner", []),
    ]
    assert dumped(result) == {
        "engine_version": "manual-4",
        "lines": [dict(zip(keys, row, strict=True)) for row in rows],
        "totals": {
            "subtotal": "149.09",
            "taxable_subtotal": "112.18",
            "card_fee": "3.09",
            "tax": "5.61",
            "total": "157.79",
        },
    }


def test_the_new_marks_are_left_out_when_they_say_nothing() -> None:
    marked = dumped(preview(draft(item(suggested_unit_price="1"), item("b", unit_price="1"))))
    assert [line.get("suggested") for line in marked["lines"]] == [True, None]
    assert marked["totals"]["suggested"] is True


def test_no_list_of_fixed_words_grew() -> None:
    """An earlier version refuses a word that it doesn't know."""
    assert get_args(engine.Basis) == ("owner", "cost_plus", "hourly_rate", "customer_supplied")
    assert get_args(engine.Issue) == (
        "confirm_hours",
        "enter_hourly_rate",
        "enter_price",
        "enter_markup",
    )
    result = preview(draft(item(suggested_unit_price="1")))
    assert result.lines[0].basis in get_args(engine.Basis)


# --- Always true -----------------------------------------------------------------------

type Row = tuple[int, int, bool, str]  # quantity in 1/10000, price in cents, taxed, which guessed

ROWS = st.lists(
    st.tuples(
        st.integers(1, 200_000),
        st.integers(0, 500_000),
        st.booleans(),
        st.sampled_from(["neither", "quantity", "price", "both"]),
    ),
    min_size=1,
    max_size=8,
)


def line(key: int, row: Row, *, accepted: bool) -> Line:
    count, cents, taxable, guessed = row
    quantity, price = Decimal(count).scaleb(-4), Decimal(cents).scaleb(-2)
    values: dict[str, Any] = {"quantity": quantity, "unit_price": price}
    if not accepted and guessed in ("quantity", "both"):
        values |= {"quantity": None, "suggested_quantity": quantity}
    if not accepted and guessed in ("price", "both"):
        values |= {"unit_price": None, "suggested_unit_price": price}
    return item(str(key), taxable=taxable, **values)


def cents(value: int, per: int) -> int:
    """Round half up, in whole numbers only."""
    return (2 * value + per) // (2 * per)


@given(ROWS, st.integers(0, 20_0000))
def test_totals_match_whole_number_arithmetic(rows: list[Row], tax: int) -> None:
    """The rounding of `manual-2`, worked out a second way, for real and suggested values."""
    lines = [line(key, row, accepted=False) for key, row in enumerate(rows)]
    result = preview(draft(*lines, tax=f"{Decimal(tax).scaleb(-4):f}"))
    amounts = [cents(count * price, 10_000) for count, price, _, _ in rows]
    taxed = sum(amount for amount, row in zip(amounts, rows, strict=True) if row[2])
    taxes = cents(taxed * tax, 1_000_000)
    assert [ln.amount for ln in result.lines] == [Decimal(n).scaleb(-2) for n in amounts]
    assert result.totals is not None
    assert result.totals.subtotal == Decimal(sum(amounts)).scaleb(-2)
    assert result.totals.tax == Decimal(taxes).scaleb(-2)
    assert result.totals.total == Decimal(sum(amounts) + taxes).scaleb(-2)


@given(ROWS)
def test_accepting_changes_the_marks_and_nothing_else(rows: list[Row]) -> None:
    before = preview(draft(*(line(key, row, accepted=False) for key, row in enumerate(rows))))
    after = preview(draft(*(line(key, row, accepted=True) for key, row in enumerate(rows))))
    guessed = [row[3] != "neither" for row in rows]
    assert [ln.suggested for ln in before.lines] == guessed
    assert before.totals is not None
    assert before.totals.suggested is any(guessed)
    assert '"suggested"' not in after.model_dump_json()
    unmarked = [ln.model_copy(update={"suggested": False}) for ln in before.lines]
    totals = before.totals.model_copy(update={"suggested": False})
    assert after == before.model_copy(update={"lines": tuple(unmarked), "totals": totals})


@given(ROWS, st.integers(1, 200_000), st.integers(0, 500_000))
def test_a_real_value_always_wins(rows: list[Row], count: int, price: int) -> None:
    other = {
        "suggested_quantity": Decimal(count).scaleb(-4),
        "suggested_unit_price": Decimal(price).scaleb(-2),
    }
    real = [line(key, row, accepted=True) for key, row in enumerate(rows)]
    both = [ln.model_copy(update=other) for ln in real]
    assert preview(draft(*both)) == preview(draft(*real))


def test_the_callers_decimal_settings_change_nothing() -> None:
    """2.5 x 33.33 = 83.325, so 83.33. 6 % of it is 4.9998, so 5.00."""
    inputs = draft(item(quantity=None, suggested_quantity="2.5", suggested_unit_price="33.33"))
    with localcontext() as context:
        context.prec = 3
        context.rounding = ROUND_DOWN
        result = preview(inputs)
    assert result == preview(inputs)
    assert result.lines[0].amount == Decimal("83.33")
    assert result.totals is not None
    assert result.totals.total == Decimal("88.33")


def test_the_engine_stays_pure() -> None:
    """Only arithmetic and types: no clock, chance, files, network or database."""
    tree = ast.parse(Path(engine.__file__).read_text())
    used = {
        name.split(".")[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.Import | ast.ImportFrom)
        for name in (
            [node.module or ""]
            if isinstance(node, ast.ImportFrom)
            else [alias.name for alias in node.names]
        )
    }
    assert used <= {"re", "decimal", "typing", "pydantic"}
    known = {"line_id", "description", "kind", "quantity", "taxable", "unit_price", "unit_cost"}
    known |= {"markup_percent", "hours_confirmed", "suggested_quantity", "suggested_unit_price"}
    known |= {"section", "if_needed"}
    assert set(Line.model_fields) == known, "no names, jobs or notes"
