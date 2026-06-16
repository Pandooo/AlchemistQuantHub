"""费率统一铁律回归测试 — 单边千 1.5 (买卖对称, 含税, 纯比例, 无最低佣金).

覆盖:
1. FlatRateStockCostDecider 数值正确性 (单边对称 / 印花税并入 / 无 min);
2. RQAlphaPlusRunner 默认装配 = 禁用 rqalpha 乘数模型 + 注入 flat_rate_cost mod;
3. single_side_cost 自定义 / 零费率透传;
4. use_flat_rate_cost=False 逃生口回退乘数费率模型.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from quant_core.data.rqalpha_bridge.cost import (
    SINGLE_SIDE_COST,
    FlatRateStockCostDecider,
)
from quant_core.strategy.strategy_base import StrategyBase


def test_flat_rate_decider_symmetric_no_tax_no_min() -> None:
    d = FlatRateStockCostDecider(SINGLE_SIDE_COST)
    trade = SimpleNamespace(last_price=10.0, last_quantity=1000)  # 成交额 1 万
    order = SimpleNamespace(frozen_price=10.0, quantity=1000)
    from rqalpha.const import SIDE

    assert d.get_trade_commission(trade) == pytest.approx(15.0)  # 1万 × 0.0015
    assert d.get_trade_tax(trade) == 0.0  # 印花税并入单边费率, 不重复收
    assert d.get_order_transaction_cost(order) == pytest.approx(15.0)
    buy = d.get_transaction_cost_with_value(10000.0, SIDE.BUY)
    sell = d.get_transaction_cost_with_value(10000.0, SIDE.SELL)
    assert buy == sell == pytest.approx(15.0)  # 买卖对称
    assert (buy + sell) / 10000.0 == pytest.approx(0.003)  # round-trip = 2 × 单边


class _Dummy(StrategyBase):
    strategy_code = "DUMMY_COST"
    strategy_name = "Dummy"
    author = "test"
    version = "0.1.0"
    category = "active"
    market = "CN_STOCK"
    frequency = "1d"
    description = "dummy"

    def handle_bar(self, context, bar_dict) -> None:  # noqa: ARG002
        return None


class _StopForTest(Exception):
    pass


def _capture_config(monkeypatch, **run_kwargs) -> dict:
    """跑 RQAlphaPlusRunner.run 到调 rqalpha.run_func 前, 截获装配好的 config."""
    import rqalpha

    from quant_core.strategy.rqalpha_runner import RQAlphaPlusRunner

    captured: dict = {}

    def fake_run_func(config=None, **callbacks):  # noqa: ARG001
        captured["config"] = config
        raise _StopForTest

    monkeypatch.setattr(rqalpha, "run_func", fake_run_func)
    with pytest.raises(_StopForTest):
        RQAlphaPlusRunner().run(
            _Dummy(),
            start_date="2024-01-02",
            end_date="2024-01-03",
            initial_cash=1_000_000.0,
            **run_kwargs,
        )
    return captured["config"]["mod"]


def test_default_disables_multiplier_and_injects_flat_rate(monkeypatch) -> None:
    mod = _capture_config(monkeypatch)
    assert mod["sys_transaction_cost"]["enabled"] is False
    flat = mod["flat_rate_cost"]
    assert flat["enabled"] is True
    assert flat["lib"] == "quant_core.data.rqalpha_bridge.cost"
    assert flat["single_side_cost"] == pytest.approx(0.0015)


def test_custom_and_zero_single_side_cost(monkeypatch) -> None:
    mod = _capture_config(monkeypatch, single_side_cost=0.003)
    assert mod["flat_rate_cost"]["single_side_cost"] == pytest.approx(0.003)

    mod0 = _capture_config(monkeypatch, single_side_cost=0.0)
    assert mod0["flat_rate_cost"]["single_side_cost"] == pytest.approx(0.0)


def test_escape_hatch_falls_back_to_multiplier(monkeypatch) -> None:
    mod = _capture_config(
        monkeypatch,
        use_flat_rate_cost=False,
        commission_multiplier=2.0,
        tax_multiplier=1.0,
    )
    assert "flat_rate_cost" not in mod
    stc = mod["sys_transaction_cost"]
    assert stc["enabled"] is True
    assert stc["stock_commission_multiplier"] == pytest.approx(2.0)
    assert stc["tax_multiplier"] == pytest.approx(1.0)
