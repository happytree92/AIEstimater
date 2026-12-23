"""Persist incomplete drafts, but only export fully priced documents."""

from decimal import Decimal
from typing import Annotated, Literal

from pydantic import Field, StrictBool, ValidationInfo, field_validator

from estimator.engine.preview import (
    CardFee,
    Draft,
    Kind,
    Line,
    Money,
    Percent,
    Preview,
    Quantity,
    Record,
    preview,
)
from estimator.workspace.vehicle import Car, Entered

Short = Annotated[str, Field(max_length=160)]
Notes = Annotated[str, Field(max_length=1200)]
Tax = Annotated[Percent, Field(le=100)]


def saved[T: Record](kind: type[T], values: object) -> T:
    """Read a record from the database, without fields that only a newer version knows."""
    return kind.model_validate(values, extra="ignore")


class Preferences(Record):
    business: Short = ""
    contact: Notes = ""
    # No default: a wrong rate would look right on a quote. Left out while unset, so that
    # earlier versions can still read the settings.
    tax_percent: Tax | None = Field(default=None, exclude_if=lambda value: value is None)
    hourly_rate: Money | None = None
    guidance: Notes = ""
    knowledge: Notes = ""
    # Suggested when a cost is entered on a part that is not in the inventory.
    markup_percent: Percent | None = None
    card_fee: CardFee | None = None
    provider: Literal["auto", "anthropic", "openai", "local"] = "auto"
    monthly_calls: int = Field(default=100, ge=0, le=10000)


class FitmentDecision(Record):
    vehicle: Short
    kind: Kind
    code: Short
    description: str = Field(max_length=500)
    reference: Short
    expected_code: Short
    concern: Notes
    reason: str = Field(min_length=1, max_length=500)


class Entry(Record):
    line_id: str = Field(min_length=1, max_length=64)
    kind: Kind
    description: str = Field(default="", max_length=500)
    code: Short = ""
    unit: str = Field(default="", max_length=24)
    quantity: Quantity | None = None
    unit_price: Money | None = None
    unit_cost: Money | None = None
    markup_percent: Percent | None = None
    taxable: StrictBool
    hours_confirmed: StrictBool = False
    catalogue_id: Short = ""
    reference: Short = ""
    expected_code: Short = ""
    concern: Notes = ""
    # Where a price set in the chat came from. Left out when unused, like `card_fee`.
    source: Short = Field(default="", exclude_if=lambda value: not value)
    decision: FitmentDecision | None = None

    def needs_review(self, vehicle: str) -> bool:
        mismatch = self.expected_code and self.code.upper() != self.expected_code.upper()
        if not (mismatch or self.concern):
            return False
        decision = self.decision
        return (
            decision is None
            or decision.vehicle != vehicle
            or any(
                getattr(self, key) != getattr(decision, key)
                for key in ("kind", "code", "description", "reference", "expected_code", "concern")
            )
        )


class Document(Record):
    brief: Notes = ""
    customer: Short = ""
    address: Notes = ""
    vehicle: Short = ""
    # The same vehicle as fields, to compare with past jobs. Left out when unknown.
    car: Entered = Field(default=None, exclude_if=lambda value: value is None)
    notes: Notes = ""
    # Empty only in a saved draft that has to wait for the rate.
    tax_percent: Tax | None = None
    hourly_rate: Money | None = None
    # Copied from the settings when chosen, so later changes never alter an estimate.
    # Left out when unused, so earlier versions can still open the draft.
    card_fee: CardFee | None = Field(default=None, exclude_if=lambda value: value is None)
    lines: tuple[Entry, ...] = Field(default=(), max_length=500)

    @field_validator("car")
    @classmethod
    def match_vehicle(cls, car: Car | None, info: ValidationInfo) -> Car | None:
        """A vehicle typed over in the workspace never keeps the old fields."""
        return car if car and car.text() == info.data.get("vehicle") else None

    def calculate(self) -> Preview | None:
        if not self.lines:
            return None
        # Allow blank descriptions while typing. The export gate checks them.
        if any(row.quantity is None for row in self.lines):
            return None
        lines = tuple(
            Line.model_validate(
                row.model_dump(include=set(Line.model_fields))
                | {"description": row.description or "Pending"}
            )
            for row in self.lines
        )
        result = preview(
            Draft(
                lines=lines,
                hourly_rate=self.hourly_rate,
                tax_percent=self.tax_percent or Decimal(0),
                card_fee=self.card_fee,
            )
        )
        if self.tax_percent is None:
            # The lines don't depend on the tax rate. The totals do, so there are none.
            return result.model_copy(update={"totals": None})
        return result

    def ready(self) -> bool:
        return bool(
            self.customer
            and self.vehicle
            and self.lines
            and all(row.description for row in self.lines)
        )
