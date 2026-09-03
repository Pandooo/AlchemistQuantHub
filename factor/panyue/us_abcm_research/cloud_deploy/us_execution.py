"""US backtest execution math with explicit fail-closed boundaries.

This module is deliberately independent of RQAlpha.  The project driver can
use these pure helpers before calling ``order_shares`` so an extremely small
price never reaches RQAlpha's legacy one-share-at-a-time affordability loop.
"""

from __future__ import annotations

import math
from fractions import Fraction
from numbers import Integral, Real
from typing import Final

MAX_EXACT_SHARES: Final[int] = (1 << 53) - 1
# Backward-compatible name for the former helper boundary.  The execution
# contract is no longer int64: RQAlpha analyser/Parquet paths may pass through
# float64, whose exact consecutive-integer domain ends at 2**53 - 1.
INT64_MAX: Final[int] = MAX_EXACT_SHARES
DEFAULT_SINGLE_SIDE_RATE: Final[float] = 0.0015


def _finite_float(value: object) -> float | None:
    """Return a finite float, rejecting booleans and non-numeric objects."""

    if isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return result if math.isfinite(result) else None


def _finite_fraction(value: object) -> Fraction | None:
    """Represent a finite numeric input exactly enough for sizing decisions."""

    if isinstance(value, bool):
        return None
    if isinstance(value, Integral):
        return Fraction(int(value), 1)
    if isinstance(value, Fraction):
        return value
    numeric = _finite_float(value)
    if numeric is None:
        return None
    return Fraction.from_float(numeric)


def exact_share_quantity(
    value: object,
    *,
    name: str = "share quantity",
    strictly_positive: bool = False,
) -> int:
    """Validate a whole-share quantity without a lossy float conversion.

    Native/numpy integers are inspected as integers.  Real-valued analyser
    outputs are accepted only when finite, integral and inside the exact
    ``0..2**53-1`` float64 domain.  Booleans and numeric-looking strings are
    deliberately rejected.
    """

    if isinstance(value, bool):
        raise ValueError(f"{name} must be an exact whole-share integer")
    if isinstance(value, Integral):
        result = int(value)
    elif isinstance(value, Real):
        numeric = float(value)
        if not math.isfinite(numeric) or not numeric.is_integer():
            raise ValueError(f"{name} must be an exact whole-share integer")
        result = int(numeric)
    else:
        raise ValueError(f"{name} must be an exact whole-share integer")
    lower_bound = 1 if strictly_positive else 0
    if result < lower_bound:
        qualifier = "positive" if strictly_positive else "non-negative"
        raise ValueError(f"{name} must be a {qualifier} whole-share integer")
    if result > MAX_EXACT_SHARES:
        raise OverflowError(f"{name} exceeds exact float64 integer domain")
    return result


def _nonnegative_integer(value: object, *, name: str) -> int:
    return exact_share_quantity(value, name=name)


def legal_ohlcv(
    open_price: object,
    high_price: object,
    low_price: object,
    close_price: object,
    volume: object,
) -> bool:
    """Return whether a daily US bar is structurally legal for execution.

    A volume of exactly one is valid.  There is intentionally no arbitrary
    minimum price or minimum volume threshold beyond strict positivity.
    """

    values = tuple(
        _finite_float(value)
        for value in (open_price, high_price, low_price, close_price, volume)
    )
    if any(value is None or value <= 0.0 for value in values):
        return False
    open_value, high_value, low_value, close_value, _ = values
    return (
        high_value >= max(open_value, low_value, close_value)
        and low_value <= min(open_value, close_value)
    )


def max_affordable_integer_shares(
    cash_budget: object,
    price: object,
    rate: object = DEFAULT_SINGLE_SIDE_RATE,
) -> int:
    """Return the largest affordable exact whole-share quantity.

    The proportional buy cost is ``q * price * (1 + rate)``.  Numeric inputs
    are converted to exact rational values and divided once, so runtime does
    not grow with the resulting quantity.  Invalid/non-positive inputs reject
    the buy by returning zero.  A mathematically affordable quantity above
    ``2**53-1`` is rejected with ``OverflowError`` rather than truncated.
    """

    budget_value = _finite_fraction(cash_budget)
    price_value = _finite_fraction(price)
    rate_value = _finite_fraction(rate)
    if (
        budget_value is None
        or price_value is None
        or rate_value is None
        or budget_value <= 0
        or price_value <= 0
        or rate_value < 0
    ):
        return 0

    unit_cost = price_value * (1 + rate_value)
    if unit_cost <= 0:
        return 0
    quantity = budget_value // unit_cost
    if quantity > MAX_EXACT_SHARES:
        raise OverflowError(
            "affordable share quantity exceeds exact float64 integer domain"
        )
    return int(quantity)


def target_integer_shares(target_value: object, price: object) -> int:
    """Convert a non-negative target holding value to whole shares."""

    target = _finite_fraction(target_value)
    execution_price = _finite_fraction(price)
    if (
        target is None
        or execution_price is None
        or target < 0
        or execution_price <= 0
    ):
        return 0
    if target == 0:
        return 0
    return max_affordable_integer_shares(target, execution_price, rate=0)


def integer_share_delta(
    current_shares: object,
    target_value: object,
    price: object,
    cash_budget: object,
    rate: object = DEFAULT_SINGLE_SIDE_RATE,
) -> int:
    """Return an integer ``order_shares`` delta under cash and holding bounds.

    Buys are capped by both the desired target and cash after proportional
    fees.  Sells never exceed the current whole-share position.  Invalid
    target/price inputs reject the action; a zero target remains a valid full
    liquidation request.
    """

    current = _nonnegative_integer(current_shares, name="current_shares")
    target = _finite_fraction(target_value)
    execution_price = _finite_fraction(price)
    if (
        target is None
        or execution_price is None
        or target < 0
        or execution_price <= 0
    ):
        return 0

    desired = target_integer_shares(target, execution_price)
    raw_delta = desired - current
    if raw_delta <= 0:
        return max(raw_delta, -current)

    affordable = max_affordable_integer_shares(cash_budget, execution_price, rate)
    return min(raw_delta, affordable)


__all__ = [
    "DEFAULT_SINGLE_SIDE_RATE",
    "INT64_MAX",
    "MAX_EXACT_SHARES",
    "exact_share_quantity",
    "integer_share_delta",
    "legal_ohlcv",
    "max_affordable_integer_shares",
    "target_integer_shares",
]
