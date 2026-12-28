"""Engine `manual-4`: sections, "if needed" lines and a budget (ADR-0050, roadmap 3.1, 3.3, 3.5).

A section has a subtotal of its own. An "if needed" line has a price and is counted nowhere.
What is left of the budget is the budget minus the total. A draft that uses none of this gets
the result of `manual-3`. Invented data only.
"""

import json
from decimal import ROUND_DOWN, Decimal, localcontext
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st
from pydantic import ValidationError

from estimator.engine.preview import ENGINE_VERSION, Draft, Line, preview

RECORDED = json.loads(
    (Path(__file__).parents[1] / "fixtures" / "engine_manual_3.json").read_text(encoding="utf-8")
)
CARD = {"percent": "2"}  # on the total with tax, and taxed
NEW_KEYS = ('"sections"', '"budget_left"')
type Values = dict[str, Any]


def item(key: str = "a", **changes: Any) -> Values:
    """A part with one of everything it needs, except a price."""
    base = {"line_id": key, "description": "Demo", "kind": "part", "taxable": True}
    return base | {"quantity": "1"} | changes


def run(*lines: Values, tax: str = "10", rate: str | None = "100", **values: Any) -> Any:
    """Price a draft. Read as `Any`, because the tests were written before the new fields."""
    shop = {"tax_percent": tax, "hourly_rate": rate}
    return preview(Draft.model_validate(shop | values | {"lines": lines}))


def sections(result: Any) -> list[tuple[str, str]]:
    """Name and subtotal. Lines without a section are "Other", with or without that name."""
    return [(each.name or "Other", str(each.subtotal)) for each in result.sections]


def amounts(result: Any) -> dict[str, str]:
    """The totals as they are stored."""
    stored: dict[str, str] = result.model_dump(mode="json")["totals"]
    return stored


def money(cents: int) -> Decimal:
    return Decimal(cents).scaleb(-2)


def test_the_version_says_that_the_engine_changed() -> None:
    assert ENGINE_VERSION == "manual-4"
    assert run(item(unit_price="1")).engine_version == "manual-4"


# --- Sections --------------------------------------------------------------------------


def test_each_section_has_its_own_subtotal() -> None:
    """Engine 2 x 80.00 + 12.50 = 172.50. Outside work 65.00. The rest 3 hours x 100.00.
    Subtotal 537.50, tax at 10 % is 53.75, total 591.25."""
    result = run(
        item("pistons", unit_price="80", quantity="2", section="Engine"),
        item("machine", kind="service", unit_price="65", section="Outside work"),
        item("labor", kind="labour", quantity="3", hours_confirmed=True),
        item("rings", unit_price="12.50", section="Engine"),
    )
    assert sections(result) == [
        ("Engine", "172.50"),
        ("Outside work", "65.00"),
        ("Other", "300.00"),
    ]
    assert amounts(result) == {
        "subtotal": "537.50",
        "taxable_subtotal": "537.50",
        "tax": "53.75",
        "total": "591.25",
    }


def test_outside_work_keeps_its_own_markup() -> None:
    """1400.00 plus 10 % is 1540.00, beside a part of 200.00 plus 30 %, 260.00.
    Subtotal 1800.00, tax at 10 % is 180.00, total 1980.00."""
    result = run(
        item(
            "machine",
            kind="service",
            unit_cost="1400",
            markup_percent="10",
            section="Outside work",
        ),
        item("cam", unit_cost="200", markup_percent="30", section="Engine"),
    )
    assert [str(line.amount) for line in result.lines] == ["1540.00", "260.00"]
    assert [line.basis for line in result.lines] == ["cost_plus", "cost_plus"]
    assert sections(result) == [("Outside work", "1540.00"), ("Engine", "260.00")]
    assert amounts(result)["total"] == "1980.00"


def test_a_section_adds_rounded_lines() -> None:
    """0.5 x 0.05 is 0.025, so 0.03 for each line and 0.09 for three. Not 0.075, so 0.08.
    Tax at 10 % is 0.009, so 0.01."""
    lines = [item(key, unit_price="0.05", quantity="0.5", section="Seals") for key in "abc"]
    result = run(*lines)
    assert sections(result) == [("Seals", "0.09")]
    assert (amounts(result)["subtotal"], amounts(result)["total"]) == ("0.09", "0.10")


def test_a_section_has_no_tax_or_card_fee_in_it() -> None:
    """Subtotal 200.00, of which 100.00 is taxed at 5 %. The card fee is 2 % of 205.00."""
    result = run(
        item("a", unit_price="100", section="Engine"),
        item("b", unit_price="100", section="Fees", taxable=False),
        tax="5",
        card_fee=CARD,
    )
    assert sections(result) == [("Engine", "100.00"), ("Fees", "100.00")]
    assert (amounts(result)["card_fee"], amounts(result)["total"]) == ("4.10", "209.31")


def test_a_free_section_is_still_a_section() -> None:
    result = run(
        item("a", kind="customer_supplied", section="Customer parts"), item("b", unit_price="5")
    )
    assert sections(result) == [("Customer parts", "0.00"), ("Other", "5.00")]


def test_a_section_with_a_suggested_price_counts_it() -> None:
    result = run(item("a", suggested_unit_price="23", section="Engine"), item("b", unit_price="7"))
    assert sections(result) == [("Engine", "23.00"), ("Other", "7.00")]
    assert result.totals.suggested is True


def test_spaces_around_a_name_make_no_new_section() -> None:
    lines = [item("a", unit_price="1", section="Engine"), item("b", unit_price="2")]
    lines[1]["section"] = " Engine "
    assert sections(run(*lines)) == [("Engine", "3.00")]


def test_the_callers_decimal_settings_change_nothing() -> None:
    lines = [item("a", unit_price="1234.56", section="Engine"), item("b", unit_price="6543.21")]
    expected = run(*lines, budget="9999.99")
    with localcontext() as context:
        context.prec = 3
        context.rounding = ROUND_DOWN
        result = run(*lines, budget="9999.99")
    assert result == expected
    assert sections(result) == [("Engine", "1234.56"), ("Other", "6543.21")]
    # 7777.77 plus 777.78 tax is 8555.55.
    assert amounts(result)["budget_left"] == "1444.44"


# --- "If needed" -----------------------------------------------------------------------


def test_an_if_needed_line_has_a_price_and_is_counted_nowhere() -> None:
    """The head gasket is 100.00. The valve job, 2 x (150.00 plus 20 %), is 360.00 and apart.
    A 2 % card fee on 110.00 is 2.20. Tax on 102.20 is 10.22. Total 112.42."""
    valves = item(
        "valves",
        kind="service",
        quantity="2",
        unit_cost="150",
        markup_percent="20",
        section="Machine shop",
        if_needed=True,
    )
    result = run(item("gasket", unit_price="100", section="Engine"), valves, card_fee=CARD)
    line = result.lines[1]
    assert (str(line.unit_price), str(line.amount)) == ("180.00", "360.00")
    assert (line.basis, line.issues) == ("cost_plus", ())
    assert sections(result) == [("Engine", "100.00")]
    assert amounts(result) == {
        "subtotal": "100.00",
        "taxable_subtotal": "102.20",
        "card_fee": "2.20",
        "tax": "10.22",
        "total": "112.42",
    }


PRICED: list[Values] = [
    {"unit_price": "12.34", "quantity": "3"},
    {"unit_cost": "40", "markup_percent": "25"},
    {"kind": "labour", "quantity": "2.5", "hours_confirmed": True},
    {"kind": "customer_supplied"},
    {"suggested_unit_price": "23"},
    {"kind": "labour", "quantity": None, "suggested_quantity": "4"},
    # These still wait for an answer.
    {},
    {"unit_cost": "40"},
    {"kind": "labour"},
]


@pytest.mark.parametrize("values", PRICED)
def test_an_if_needed_line_is_priced_like_any_other(values: Values) -> None:
    """Price, amount, questions and the mark of a suggestion are those of an ordinary line."""
    ordinary = run(item("a", unit_price="1"), item("b", **values))
    apart = run(item("a", unit_price="1"), item("b", **values, if_needed=True))
    assert apart.lines == ordinary.lines


@pytest.mark.parametrize("values", PRICED)
def test_it_never_stops_or_marks_the_total(values: Values) -> None:
    apart = run(item("a", unit_price="50"), item("b", **values, if_needed=True))
    alone = run(item("a", unit_price="50"))
    assert apart.totals is not None
    assert apart.totals == alone.totals
    assert "suggested" not in amounts(apart), "the total rests on no suggestion"


def test_a_missing_price_on_an_if_needed_line_is_still_asked_for() -> None:
    result = run(item("a", unit_price="50"), item("b", if_needed=True))
    assert result.lines[1].issues == ("enter_price",)
    assert result.lines[1].amount is None
    assert amounts(result)["total"] == "55.00"


def test_an_ordinary_line_without_a_price_still_stops_the_total() -> None:
    apart = item("b", unit_price="50", if_needed=True)
    result = run(item("a", section="Engine"), apart, item("c", unit_price="7"), budget="500")
    assert result.totals is None
    assert result.lines[0].issues == ("enter_price",)
    assert [line.amount for line in result.lines[1:]] == [Decimal(50), Decimal(7)]


def test_only_if_needed_lines_make_a_total_of_zero() -> None:
    result = run(
        item("a", unit_price="50", section="Engine", if_needed=True),
        item("b", if_needed=True),
        card_fee=CARD,
        budget="80",
    )
    assert str(result.lines[0].amount) == "50.00"
    assert sections(result) == []
    assert amounts(result) == {
        "subtotal": "0.00",
        "taxable_subtotal": "0.00",
        "card_fee": "0.00",
        "tax": "0.00",
        "total": "0.00",
        "budget_left": "80.00",
    }


def test_an_if_needed_line_makes_and_moves_no_section() -> None:
    first = item("x", unit_price="9", section="Brakes", if_needed=True)
    lines = [
        item("a", unit_price="1", section="Engine"),
        item("b", unit_price="2", section="Brakes"),
    ]
    assert sections(run(first, *lines)) == [("Engine", "1.00"), ("Brakes", "2.00")]
    # The only section is on a line that isn't counted, so there is none to show.
    assert '"sections"' not in run(first, item("a", unit_price="1")).model_dump_json()


# --- Budget ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("budget", "left"),
    [
        ("250", "30.00"),
        ("220.01", "0.01"),
        ("220", "0.00"),
        ("219.99", "-0.01"),
        ("100", "-120.00"),
        ("0", "-220.00"),
    ],
)
def test_what_is_left_of_the_budget(budget: str, left: str) -> None:
    """The total is 200.00 plus 10 % tax, 220.00. Nothing left is an answer too."""
    assert amounts(run(item(unit_price="200"), budget=budget))["budget_left"] == left


def test_the_budget_pays_tax_and_card_fee_and_nothing_if_needed() -> None:
    """100.00, a 2.20 card fee and 10.22 tax are 112.42, so 87.58 of 200.00 is left."""
    result = run(
        item("a", unit_price="100"),
        item("b", unit_price="500", if_needed=True),
        card_fee=CARD,
        budget="200",
    )
    assert result.totals.budget_left == Decimal("87.58")


def test_a_budget_changes_no_price() -> None:
    lines = [item("a", unit_price="100", section="Engine"), item("b", unit_price="3.33")]
    plain, planned = run(*lines), run(*lines, budget="50").model_dump(mode="json")
    assert planned["totals"].pop("budget_left") == "-63.66"  # 103.33 plus 10.33 is 113.66
    assert planned == plain.model_dump(mode="json")


# --- What is accepted ------------------------------------------------------------------


def test_the_new_fields_are_checked() -> None:
    line = item(unit_price="1")
    run(line | {"section": "x" * 160, "if_needed": True}, budget="0.01")  # the plain ones are fine
    for wrong in (
        {"section": "x" * 161},
        {"section": None},
        {"if_needed": "yes"},
        {"if_needed": 1},
        {"if_needed": None},
    ):
        with pytest.raises(ValidationError):
            run(line | wrong)
    for budget in ("-1", "0.001", 10.5, 100, "NaN", "10000000000"):
        with pytest.raises(ValidationError):
            run(line, budget=budget)


def test_a_line_and_a_draft_say_nothing_new_by_themselves() -> None:
    line: Any = Line.model_validate(item(unit_price="1"))
    draft: Any = Draft.model_validate({"tax_percent": "5", "lines": [line]})
    assert (line.section, line.if_needed, draft.budget) == ("", False, None)


# --- Without anything new, `manual-3` --------------------------------------------------


@pytest.mark.parametrize("case", RECORDED, ids=lambda case: case["name"])
@pytest.mark.parametrize("spelled_out", [False, True])
def test_a_draft_with_nothing_new_gives_the_result_of_manual_3(
    case: Values, spelled_out: bool
) -> None:
    """Every key and value, recorded with `manual-3`. Only the version differs."""
    draft = case["draft"]
    if spelled_out:
        lines = [line | {"section": "", "if_needed": False} for line in draft["lines"]]
        draft = draft | {"budget": None, "lines": lines}
    result = preview(Draft.model_validate(draft)).model_dump(mode="json")
    assert case["result"]["engine_version"] == "manual-3"
    assert result == case["result"] | {"engine_version": ENGINE_VERSION}


def test_the_new_keys_are_stored_only_when_they_say_something() -> None:
    stored = run(item(unit_price="1", section="Engine"), budget="1.10").model_dump_json()
    assert all(key in stored for key in NEW_KEYS)
    stored = run(item(unit_price="1")).model_dump_json()
    assert not any(key in stored for key in NEW_KEYS)


# --- Always true -----------------------------------------------------------------------

type Row = tuple[int, int, bool, str]  # price in cents, quantity in 1/10000, taxed, section

NAMES = st.sampled_from(["", "Engine", "Suspension", "Outside work"])
ROW = st.tuples(st.integers(0, 500_000), st.integers(1, 200_000), st.booleans(), NAMES)
ROWS = st.lists(ROW, min_size=1, max_size=8)
FEES = st.sampled_from([None, CARD, {"percent": "3.5", "base": "subtotal", "taxable": False}])
# An "if needed" line: its row, where it goes, and whether it has a price, a suggestion or none.
APART = st.lists(
    st.tuples(ROW, st.integers(0, 8), st.sampled_from(["price", "suggestion", "nothing"])),
    min_size=1,
    max_size=4,
)


def line(key: str, row: Row, price: str = "price", **values: Any) -> Values:
    cents, count, taxed, section = row
    where = {"price": "unit_price", "suggestion": "suggested_unit_price"}
    given_price = {where[price]: str(money(cents))} if price in where else {}
    quantity = f"{Decimal(count).scaleb(-4):f}"
    return item(key, taxable=taxed, section=section, quantity=quantity, **given_price, **values)


def in_cents(row: Row) -> int:
    """The amount of a line rounded half up, in whole numbers only."""
    return (2 * row[0] * row[1] + 10_000) // 20_000


@given(ROWS, FEES, st.randoms(use_true_random=False))
def test_sections_add_up_to_the_subtotal_in_any_order(
    rows: list[Row], fee: Any, random: Any
) -> None:
    lines = [line(str(key), row) for key, row in enumerate(rows)]
    result = run(*lines, card_fee=fee)
    expected: dict[str, int] = {}
    for row in rows:
        name = row[3] or "Other"
        expected[name] = expected.get(name, 0) + in_cents(row)
    if any(row[3] for row in rows):
        assert sections(result) == [(name, str(money(sum_))) for name, sum_ in expected.items()]
        assert sum(each.subtotal for each in result.sections) == result.totals.subtotal
    else:
        assert not result.sections
    assert result.totals.subtotal == money(sum(map(in_cents, rows)))

    random.shuffle(lines)
    again = run(*lines, card_fee=fee)
    assert again.totals == result.totals
    assert sorted(sections(again)) == sorted(sections(result))
    named = list(dict.fromkeys(each["section"] or "Other" for each in lines))
    assert not again.sections or [name for name, _ in sections(again)] == named


@given(ROWS, FEES)
def test_naming_sections_changes_no_amount(rows: list[Row], fee: Any) -> None:
    lines = [line(str(key), row) for key, row in enumerate(rows)]
    result = run(*lines, card_fee=fee)
    plain = run(*(each | {"section": ""} for each in lines), card_fee=fee)
    assert (result.lines, result.totals) == (plain.lines, plain.totals)


@given(ROWS, APART, APART, FEES, st.none() | st.integers(0, 9_000_000))
def test_if_needed_lines_never_change_the_quote(
    rows: list[Row], apart: Any, other: Any, fee: Any, budget: int | None
) -> None:
    """Adding, changing and removing them leaves the totals, the sections and the lines."""
    values = {"card_fee": fee, "budget": None if budget is None else str(money(budget))}
    ordinary = [line(str(key), row) for key, row in enumerate(rows)]
    alone = run(*ordinary, **values)
    for chosen in (apart, other):
        lines = list(ordinary)
        for number, (row, place, price) in enumerate(chosen):
            lines.insert(place, line(f"x{number}", row, price, if_needed=True))
        result = run(*lines, **values)
        assert result.totals is not None
        assert result.totals == alone.totals
        assert result.sections == alone.sections
        assert tuple(each for each in result.lines if each.line_id[0] != "x") == alone.lines
        for each in result.lines:
            if each.line_id[0] == "x":
                row, _, price = chosen[int(each.line_id[1:])]
                assert each.amount == (None if price == "nothing" else money(in_cents(row)))


@given(ROWS, FEES, st.integers(-300_000, 300_000))
def test_what_is_left_is_the_budget_minus_the_total(rows: list[Row], fee: Any, over: int) -> None:
    lines = [line(str(key), row) for key, row in enumerate(rows)]
    total = run(*lines, card_fee=fee).totals.total
    budget = max(total + money(over), Decimal("0.00"))
    planned = run(*lines, card_fee=fee, budget=str(budget)).totals
    assert planned.total == total
    assert planned.budget_left == budget - total
    exact = run(*lines, card_fee=fee, budget=str(total))
    assert amounts(exact)["budget_left"] == "0.00"
