"""Pure, versioned pricing for a manual draft. No model or catalogue access."""

import re
from decimal import ROUND_HALF_UP, Context, Decimal, localcontext
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StrictBool, model_validator

ENGINE_VERSION = "manual-4"
OTHER = "Other"  # the section of lines without one, if another line has one
CENT = Decimal("0.01")
HUNDRED = Decimal(100)


def exact_decimal(value: object) -> Decimal:
    # JSON numbers may already have lost precision before validation.
    if isinstance(value, Decimal):
        return value
    if isinstance(value, str) and re.fullmatch(r"[0-9]{1,12}(?:\.[0-9]{1,4})?", value):
        return Decimal(value)
    raise ValueError("Use a non-negative decimal string")


Money = Annotated[
    Decimal, Field(ge=0, max_digits=12, decimal_places=2), BeforeValidator(exact_decimal)
]
Quantity = Annotated[
    Decimal, Field(gt=0, max_digits=12, decimal_places=4), BeforeValidator(exact_decimal)
]
Percent = Annotated[
    Decimal, Field(ge=0, max_digits=8, decimal_places=4), BeforeValidator(exact_decimal)
]
Kind = Literal["part", "labour", "service", "material", "fee", "customer_supplied"]
Basis = Literal["owner", "cost_plus", "hourly_rate", "customer_supplied"]
Issue = Literal["confirm_hours", "enter_hourly_rate", "enter_price", "enter_markup"]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)


class Line(Record):
    line_id: str = Field(min_length=1, max_length=64)
    description: str = Field(min_length=1, max_length=500)
    kind: Kind
    quantity: Quantity | None = None
    taxable: StrictBool
    unit_price: Money | None = None
    unit_cost: Money | None = None
    markup_percent: Percent | None = None
    hours_confirmed: StrictBool = False
    # Likely values that nobody accepted yet. Each one counts only where the real one is missing.
    suggested_quantity: Quantity | None = None
    suggested_unit_price: Money | None = None
    section: str = Field(default="", max_length=160)
    # Work that may turn out to be needed. It has a price and is counted nowhere.
    if_needed: StrictBool = False

    @model_validator(mode="after")
    def consistent_pricing(self) -> Line:
        if self.quantity is None and self.suggested_quantity is None:
            raise ValueError("A line needs a quantity")
        prices = (self.unit_price, self.unit_cost, self.markup_percent, self.suggested_unit_price)
        if self.kind in {"customer_supplied", "labour"} and any(v is not None for v in prices):
            raise ValueError("This line does not accept individual prices")
        if self.markup_percent is not None and (
            self.unit_cost is None or self.unit_price is not None
        ):
            raise ValueError("Markup requires cost and cannot accompany an override")
        return self


class CardFee(Record):
    """A surcharge for paying by card, worked out from the rest of the estimate."""

    percent: Annotated[Percent, Field(gt=0, le=100)]
    base: Literal["total", "subtotal"] = "total"  # "total" includes sales tax
    taxable: StrictBool = True


class Draft(Record):
    tax_percent: Annotated[Percent, Field(le=100)]
    hourly_rate: Money | None = None
    card_fee: CardFee | None = None
    budget: Money | None = None  # what the customer wants to spend. It changes no price.
    lines: tuple[Line, ...] = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def unique_ids(self) -> Draft:
        if len({line.line_id for line in self.lines}) != len(self.lines):
            raise ValueError("Duplicate line ID")
        return self


class PricedLine(Record):
    line_id: str
    unit_price: Decimal | None
    amount: Decimal | None
    basis: Basis | None
    issues: tuple[Issue, ...]
    # Whether a suggested value stands in for a missing one.
    suggested: bool = Field(default=False, exclude_if=lambda value: not value)


class Totals(Record):
    subtotal: Decimal
    taxable_subtotal: Decimal
    card_fee: Decimal | None = Field(default=None, exclude_if=lambda value: value is None)
    tax: Decimal
    total: Decimal
    # Whether any amount in here rests on a suggested value.
    suggested: bool = Field(default=False, exclude_if=lambda value: not value)
    # The budget minus the total. Below zero if the total is over it.
    budget_left: Decimal | None = Field(default=None, exclude_if=lambda value: value is None)


class SectionTotal(Record):
    name: str
    subtotal: Decimal  # without tax and card fee


class Preview(Record):
    engine_version: str = ENGINE_VERSION
    lines: tuple[PricedLine, ...]
    totals: Totals | None
    # In the order of their first counted line. They add up to the subtotal. Empty without totals.
    sections: tuple[SectionTotal, ...] = Field(default=(), exclude_if=lambda value: not value)


def _money(value: Decimal) -> Decimal:
    rounded = value.quantize(CENT)
    if rounded >= Decimal("10000000000"):
        raise ValueError("Amount exceeds the supported range")
    return rounded


def _price(line: Line, hourly_rate: Decimal | None) -> PricedLine:
    issues: list[Issue] = []
    basis: Basis | None = None
    quantity, price = line.quantity, line.unit_price
    suggested = False
    if quantity is None:
        quantity, suggested = line.suggested_quantity, True
    # A cost of the owner's sets the price, so an old charge can't stand in for a markup.
    if price is None and line.unit_cost is None and line.suggested_unit_price is not None:
        price, suggested = line.suggested_unit_price, True
    if line.kind == "customer_supplied":
        price, basis = Decimal(0), "customer_supplied"
    elif line.kind == "labour":
        price, basis = hourly_rate, "hourly_rate"
        if line.quantity is not None and not line.hours_confirmed:
            issues.append("confirm_hours")
        if price is None:
            issues.append("enter_hourly_rate")
    elif price is not None:
        basis = "owner"
    elif line.unit_cost is None:
        issues.append("enter_price")
    elif line.markup_percent is None:
        issues.append("enter_markup")
    else:
        price = line.unit_cost * (1 + line.markup_percent / HUNDRED)
        basis = "cost_plus"

    unit = None if price is None else _money(price)
    amount = None if unit is None or quantity is None or issues else _money(unit * quantity)
    return PricedLine(
        line_id=line.line_id,
        unit_price=unit,
        amount=amount,
        basis=basis,
        issues=tuple(issues),
        suggested=suggested,
    )


def _sections(counted: list[tuple[Line, Decimal]]) -> tuple[SectionTotal, ...]:
    if not any(line.section for line, _ in counted):
        return ()
    subtotals: dict[str, Decimal] = {}
    for line, amount in counted:
        name = line.section or OTHER
        subtotals[name] = subtotals.get(name, Decimal("0.00")) + amount
    return tuple(SectionTotal(name=name, subtotal=value) for name, value in subtotals.items())


def preview(draft: Draft) -> Preview:
    """Return line decisions even when the estimate is not ready to total."""
    with localcontext(Context(prec=38, rounding=ROUND_HALF_UP)):
        lines = tuple(_price(line, draft.hourly_rate) for line in draft.lines)
        subtotal = taxable = Decimal("0.00")
        counted: list[tuple[Line, Decimal]] = []
        suggested = False
        for source, result in zip(draft.lines, lines, strict=True):
            if source.if_needed:
                continue
            if result.amount is None:
                return Preview(lines=lines, totals=None)
            counted.append((source, result.amount))
            suggested = suggested or result.suggested
            subtotal += result.amount
            if source.taxable:
                taxable += result.amount
        tax = _money(taxable * draft.tax_percent / HUNDRED)
        fee = None
        if draft.card_fee:
            # The base never includes the fee itself, so there is nothing to solve for.
            base = subtotal + tax if draft.card_fee.base == "total" else subtotal
            fee = _money(base * draft.card_fee.percent / HUNDRED)
            if draft.card_fee.taxable:
                taxable += fee
                tax = _money(taxable * draft.tax_percent / HUNDRED)
        total = _money(subtotal + (fee or 0) + tax)
        totals = Totals(
            subtotal=subtotal,
            taxable_subtotal=taxable,
            card_fee=fee,
            tax=tax,
            total=total,
            suggested=suggested,
            budget_left=None if draft.budget is None else _money(draft.budget - total),
        )
        return Preview(lines=lines, totals=totals, sections=_sections(counted))
