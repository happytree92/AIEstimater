"""Comparison arithmetic for verified supplier offers and owner-classified hours."""

from decimal import ROUND_HALF_UP, Context, Decimal, localcontext
from statistics import median
from typing import NamedTuple

from estimator.engine.preview import CENT


class HoursRange(NamedTuple):
    hours: Decimal
    low: Decimal
    high: Decimal
    observations: list[Decimal]


def delivered(price: Decimal, shipping: Decimal | None) -> str | None:
    if shipping is None:
        return None
    with localcontext(Context(prec=32, rounding=ROUND_HALF_UP)):
        return str((price + shipping).quantize(CENT))


def historical_hours(jobs: list[list[Decimal]]) -> HoursRange | None:
    """One observation per matched job. No trimming or estimated units."""
    if len(jobs) < 2 or not all(jobs):
        return None
    with localcontext(Context(prec=32, rounding=ROUND_HALF_UP)):
        values = [sum(rows, Decimal(0)) for rows in jobs]
        value = median(values)
        # Omit a median that cannot be entered exactly as a draft quantity.
        if value >= Decimal("100000000") or value != value.quantize(Decimal("0.0001")):
            return None
        return HoursRange(value, min(values), max(values), values)
