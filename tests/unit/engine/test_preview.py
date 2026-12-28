"""Synthetic examples and arithmetic invariants for the manual estimator."""

from decimal import ROUND_DOWN, Decimal, localcontext
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st
from pydantic import ValidationError

from estimator.engine.preview import CardFee, Draft, Line, preview


def item(key: str = "a", **changes: Any) -> Line:
    return Line.model_validate(
        {"line_id": key, "description": "Demo", "kind": "part", "quantity": "1", "taxable": True}
        | changes
    )


def draft(*lines: Line) -> Draft:
    return Draft(tax_percent=Decimal("5"), hourly_rate=Decimal("80"), lines=lines)


def test_mixed_lines_and_explicit_rounding() -> None:
    inputs = draft(
        item("a", unit_cost="2.01", markup_percent="50", quantity="3"),
        item("b", kind="material", unit_price="0.05", quantity="0.5"),
        item("c", kind="labour", quantity="1.25", hours_confirmed=True),
        item("d", kind="customer_supplied"),
        item("e", kind="service", taxable=False, unit_price="40"),
        item("f", kind="fee", unit_cost="5", unit_price="0"),
    )
    with localcontext() as ctx:
        ctx.prec = 3
        ctx.rounding = ROUND_DOWN
        result = preview(inputs)
    assert [line.basis for line in result.lines] == [
        "cost_plus",
        "owner",
        "hourly_rate",
        "customer_supplied",
        "owner",
        "owner",
    ]
    assert [line.amount for line in result.lines] == list(
        map(Decimal, ["9.06", "0.03", "100", "0", "40", "0"])
    )
    assert result.totals is not None
    assert result.totals.model_dump(mode="json") == {
        "subtotal": "149.09",
        "taxable_subtotal": "109.09",
        "tax": "5.45",
        "total": "154.54",
    }


def test_all_missing_decisions_remain_visible() -> None:
    result = preview(
        Draft(
            tax_percent=Decimal(0),
            lines=(
                item(),
                item("b", kind="labour"),
                item("c", unit_cost="0"),
                item("d", unit_price="9"),
            ),
        )
    )
    assert result.totals is None
    assert [line.issues for line in result.lines] == [
        ("enter_price",),
        ("confirm_hours", "enter_hourly_rate"),
        ("enter_markup",),
        (),
    ]
    assert result.lines[3].amount == Decimal(9)


def test_unconfirmed_hours_never_count_even_with_rate() -> None:
    result = preview(draft(item(kind="labour")))
    assert result.lines[0].issues == ("confirm_hours",)
    assert result.lines[0].amount is None
    assert result.totals is None


@pytest.mark.parametrize(
    "changes",
    [
        {"unit_price": 0.1},
        {"quantity": "0"},
        {"quantity": False},
        {"unit_cost": "-1"},
        {"unit_price": "NaN"},
        {"unit_price": "0.001"},
        {"quantity": "1e10"},
        {"kind": "labour", "unit_price": "12"},
        {"kind": "customer_supplied", "unit_price": "1"},
        {"markup_percent": "25"},
        {"unit_price": "7", "unit_cost": "2", "markup_percent": "8"},
        {"taxable": "no"},
        {"unit_price": "10000000000"},
        {"quantity": "0.00001"},
    ],
)
def test_invalid_line(changes: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        item(**changes)


def test_reject_duplicate_keys() -> None:
    with pytest.raises(ValidationError, match="Duplicate"):
        draft(item(), item())


@given(st.lists(st.integers(0, 1_000_000), min_size=1, max_size=15))
def test_totals_and_rounding_in_cents(prices: list[int]) -> None:
    items = [item(str(i), unit_price=Decimal(n).scaleb(-2)) for i, n in enumerate(prices)]
    result = preview(draft(*items))
    assert result.totals is not None
    assert result.totals.subtotal == Decimal(sum(prices)).scaleb(-2)
    assert result.totals.tax == Decimal((sum(prices) * 5 + 50) // 100).scaleb(-2)
    assert result.totals.total == result.totals.subtotal + result.totals.tax
    assert result.totals == preview(draft(*reversed(items))).totals
    added = draft(*items, item("extra", unit_price="3"))
    assert preview(draft(*added.lines[:-1])) == result
    repriced = [item(line.line_id, unit_price=line.unit_price) for line in result.lines]
    assert preview(draft(*repriced)) == result


@pytest.mark.parametrize(
    ("fee", "expected"),
    [
        # Subtotal 200.00, of which 100.00 is taxable at 5 %.
        ({}, ("4.10", "5.21", "209.31")),  # 2 % of 205.00, then taxed
        ({"taxable": False}, ("4.10", "5.00", "209.10")),
        ({"base": "subtotal"}, ("4.00", "5.20", "209.20")),
        ({"base": "subtotal", "taxable": False}, ("4.00", "5.00", "209.00")),
    ],
)
def test_card_fee(fee: dict[str, Any], expected: tuple[str, str, str]) -> None:
    lines = (item("a", unit_price="100"), item("b", unit_price="100", taxable=False))
    card = CardFee.model_validate({"percent": "2"} | fee)
    totals = preview(draft(*lines).model_copy(update={"card_fee": card})).totals
    assert totals is not None
    assert totals.subtotal == Decimal(200)
    assert (str(totals.card_fee), str(totals.tax), str(totals.total)) == expected


def test_card_fee_waits_for_every_price_and_stays_out_when_unused() -> None:
    card = CardFee(percent=Decimal(2))
    assert preview(draft(item()).model_copy(update={"card_fee": card})).totals is None
    totals = preview(draft(item(unit_price="1"))).totals
    assert totals is not None
    assert "card_fee" not in totals.model_dump()
    for percent in ("0", "101", "-1"):
        with pytest.raises(ValidationError):
            CardFee.model_validate({"percent": percent})


@given(
    st.lists(st.tuples(st.integers(0, 1_000_000), st.booleans()), min_size=1, max_size=10),
    st.integers(1, 10_000),
    st.sampled_from(["total", "subtotal"]),
    st.booleans(),
)
def test_card_fee_totals_always_add_up(
    prices: list[tuple[int, bool]], percent: int, base: Any, taxable: bool
) -> None:
    items = [
        item(str(i), unit_price=Decimal(cents).scaleb(-2), taxable=taxed)
        for i, (cents, taxed) in enumerate(prices)
    ]
    card = CardFee(percent=Decimal(percent).scaleb(-2), base=base, taxable=taxable)
    plain, charged = draft(*items), draft(*items).model_copy(update={"card_fee": card})
    before, after = preview(plain).totals, preview(charged).totals
    assert before is not None
    assert after is not None
    assert after.card_fee is not None
    assert after.subtotal == before.subtotal
    assert after.total == after.subtotal + after.card_fee + after.tax
    assert after.total >= before.total
    assert taxable or after.tax == before.tax
    assert preview(charged.model_copy(update={"lines": tuple(reversed(items))})).totals == after


def test_there_are_no_sections_without_totals() -> None:
    """A subtotal of only some of the lines would look like the whole section."""
    ready = item("a", unit_price="5", section="Engine")
    assert preview(draft(ready, item("b", unit_price="1"))).sections
    for waiting in (item("b", section="Engine"), item("b", section="Brakes"), item("b")):
        for lines in ((ready, waiting), (waiting, ready)):
            result = preview(draft(*lines))
            assert result.totals is None
            assert result.sections == ()
            assert "sections" not in result.model_dump(mode="json")


def test_a_section_named_other_is_the_one_for_lines_without_a_section() -> None:
    named = item("a", unit_price="5", section="Other")
    plain = item("b", unit_price="7")
    engine = item("c", unit_price="1", section="Engine")
    result = preview(draft(named, engine, plain))
    assert [(each.name, str(each.subtotal)) for each in result.sections] == [
        ("Other", "12.00"),
        ("Engine", "1.00"),
    ]
    alone = preview(draft(named, plain)).sections
    assert [(each.name, str(each.subtotal)) for each in alone] == [("Other", "12.00")]
