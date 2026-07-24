from __future__ import annotations

import ast
import importlib.util
import inspect
import math
from fractions import Fraction
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = (
    ROOT
    / "factor"
    / "panyue"
    / "us_abcm_research"
    / "cloud_deploy"
    / "us_execution.py"
)


def _load_execution_module():
    spec = importlib.util.spec_from_file_location(
        "us_abcm_execution_test_module",
        MODULE_PATH,
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _fraction(value: int | float) -> Fraction:
    if isinstance(value, int):
        return Fraction(value, 1)
    return Fraction.from_float(value)


def _proportional_cost(shares: int, price: float, rate: float) -> Fraction:
    return shares * _fraction(price) * (1 + _fraction(rate))


def test_legal_ohlcv_accepts_one_share_volume_and_extreme_low_price():
    execution = _load_execution_module()

    assert execution.legal_ohlcv(1e-8, 1.2e-8, 0.9e-8, 1.1e-8, 1)
    assert execution.legal_ohlcv(10.0, 10.0, 10.0, 10.0, 1.0)


@pytest.mark.parametrize(
    "bar",
    [
        (math.nan, 11.0, 9.0, 10.0, 1.0),
        (10.0, math.inf, 9.0, 10.0, 1.0),
        (10.0, 11.0, 0.0, 10.0, 1.0),
        (10.0, 9.9, 9.0, 10.0, 1.0),
        (10.0, 11.0, 10.1, 10.0, 1.0),
        (10.0, 11.0, 9.0, 10.0, 0.0),
        (10.0, 11.0, 9.0, 10.0, math.nan),
    ],
)
def test_legal_ohlcv_rejects_nonfinite_nonpositive_or_malformed_bar(bar):
    execution = _load_execution_module()

    assert not execution.legal_ohlcv(*bar)


@pytest.mark.parametrize(
    ("budget", "price"),
    [
        (1_000.0, 10.0),
        (1.0, 1e-8),
        (10.0, 10.0),
        (123_456.78, 0.000_001),
    ],
)
def test_affordable_quantity_is_exact_under_proportional_fee(budget, price):
    execution = _load_execution_module()
    rate = 0.0015

    quantity = execution.max_affordable_integer_shares(budget, price, rate)

    assert isinstance(quantity, int)
    assert quantity >= 0
    assert _proportional_cost(quantity, price, rate) <= _fraction(budget)
    assert _proportional_cost(quantity + 1, price, rate) > _fraction(budget)


def test_normal_price_matches_proportional_fee_golden():
    execution = _load_execution_module()

    quantity = execution.max_affordable_integer_shares(1_000.0, 10.0)

    assert quantity == math.floor(1_000.0 / (10.0 * (1.0 + 0.0015)))
    assert quantity == 99


def test_cannot_afford_one_share_returns_zero():
    execution = _load_execution_module()

    assert execution.max_affordable_integer_shares(10.0, 10.0) == 0


@pytest.mark.parametrize(
    ("budget", "price", "rate"),
    [
        (math.nan, 10.0, 0.0015),
        (1_000.0, math.inf, 0.0015),
        (0.0, 10.0, 0.0015),
        (-1.0, 10.0, 0.0015),
        (1_000.0, 0.0, 0.0015),
        (1_000.0, -1.0, 0.0015),
        (1_000.0, 10.0, -0.1),
        (1_000.0, 10.0, math.nan),
    ],
)
def test_invalid_affordability_input_fails_closed(budget, price, rate):
    execution = _load_execution_module()

    assert execution.max_affordable_integer_shares(budget, price, rate) == 0


def test_float64_exact_integer_boundary_is_enforced_without_aliasing():
    execution = _load_execution_module()

    assert execution.MAX_EXACT_SHARES == (1 << 53) - 1
    assert execution.INT64_MAX == execution.MAX_EXACT_SHARES
    assert (
        execution.max_affordable_integer_shares(
            execution.MAX_EXACT_SHARES,
            1,
            rate=0,
        )
        == execution.MAX_EXACT_SHARES
    )
    assert (
        execution.exact_share_quantity(execution.MAX_EXACT_SHARES)
        == execution.MAX_EXACT_SHARES
    )
    with pytest.raises(OverflowError, match="exact"):
        execution.max_affordable_integer_shares(
            execution.MAX_EXACT_SHARES + 1,
            1,
            rate=0,
        )
    with pytest.raises(OverflowError, match="exact"):
        execution.exact_share_quantity(execution.MAX_EXACT_SHARES + 1)
    with pytest.raises(OverflowError, match="exact"):
        execution.exact_share_quantity(execution.MAX_EXACT_SHARES + 2)


def test_target_shares_and_buy_delta_are_whole_and_cash_bounded():
    execution = _load_execution_module()

    assert execution.target_integer_shares(105.0, 10.0) == 10
    delta = execution.integer_share_delta(
        current_shares=5,
        target_value=100.0,
        price=10.0,
        cash_budget=11.0,
    )

    assert delta == 1
    assert isinstance(delta, int)
    assert _proportional_cost(delta, 10.0, 0.0015) <= _fraction(11.0)


def test_sell_delta_never_exceeds_current_integer_holding():
    execution = _load_execution_module()

    assert execution.integer_share_delta(20, 100.0, 10.0, 0.0) == -10
    assert execution.integer_share_delta(20, 0.0, 10.0, 0.0) == -20
    assert execution.integer_share_delta(20, -1.0, 10.0, 0.0) == 0
    assert execution.integer_share_delta(20, 0.0, math.nan, 0.0) == 0


def test_fractional_or_invalid_position_quantity_is_rejected():
    execution = _load_execution_module()

    with pytest.raises(ValueError, match="whole-share integer"):
        execution.integer_share_delta(1.5, 10.0, 10.0, 10.0)
    with pytest.raises(ValueError, match="whole-share integer"):
        execution.integer_share_delta(-1, 10.0, 10.0, 10.0)
    with pytest.raises(OverflowError, match="exact"):
        execution.integer_share_delta(
            execution.MAX_EXACT_SHARES + 1,
            10.0,
            10.0,
            10.0,
        )


def test_affordability_solver_has_no_quantity_dependent_loop():
    execution = _load_execution_module()
    source = inspect.getsource(execution.max_affordable_integer_shares)
    tree = ast.parse(source)

    assert not any(isinstance(node, (ast.For, ast.While)) for node in ast.walk(tree))
    assert execution.max_affordable_integer_shares(1.0, 1e-12) > 100_000_000
