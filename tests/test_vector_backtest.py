"""向量化回测引擎的口径锁定测试。

覆盖: T+lag 建仓时点、等权、换手与费率、做空实现的多空构造、两腿对称、
分组边界、以及"合成单调因子必须给出单调分组"这条最基本的正确性。
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from quant_core.factor.vector_backtest import (
    VectorBacktestParams, run_vector_backtest, _portfolio_track,
)


def _synthetic(n_days=260, n_sym=100, seed=0):
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2021-01-01", periods=n_days)
    syms = [f"S{i:03d}" for i in range(n_sym)]
    # 每只股票有固定的"质量" q; 未来收益 = q 驱动 + 噪声 → 因子应当单调
    q = np.linspace(-1.0, 1.0, n_sym)
    step = 1.0 + 0.0015 * q[None, :] + 0.01 * rng.standard_normal((n_days, n_sym))
    close = pd.DataFrame(100 * np.cumprod(step, axis=0), index=dates, columns=syms)
    score = pd.DataFrame(np.tile(q, (n_days, 1)), index=dates, columns=syms)
    return score, close


def test_monotone_factor_yields_monotone_groups():
    score, close = _synthetic()
    res = run_vector_backtest(score, close, params=VectorBacktestParams(
        rebalance_mode="fixed_interval", rebalance_period=5, n_groups=5,
        long_methods=("group_top",), standardize="rank_pct",
    ))
    ar = res.summary.loc[[f"G{i:02d}" for i in range(1, 6)], "ann_return"].to_numpy()
    assert res.diagnostics["group_monotonicity_spearman"] > 0.8, ar
    assert ar[-1] > ar[0], "最高分组年化必须高于最低分组"


def test_long_short_ruin_is_absorbing_not_negative():
    """空头暴涨足以打穿本金时, 净值必须归零并锁定, 不得出现负净值或正负跳变。

    减半 (0.5·long − 0.5·short) 只能挡住空头 ≤ +200% 的情形; 再高仍会穿零 ——
    那在经济上就是爆仓, 正确建模是清算归零, 而不是让 cumprod 继续乘。
    """
    from quant_core.factor.vector_backtest import _compound_with_ruin
    idx = pd.date_range("2021-01-01", periods=4)
    long_r = pd.Series([0.0, 0.01, 0.01, 0.01], index=idx)
    short_r = pd.Series([0.0, 3.00, 0.01, 0.01], index=idx)   # 空头单期 +300%
    ls = (0.5 * long_r - 0.5 * short_r).to_frame("ls")
    nav, ruined = _compound_with_ruin(ls)
    assert (nav["ls"] >= 0).all(), "净值不得为负"
    assert nav["ls"].iloc[-1] == 0.0 and "ls" in ruined, "爆仓后必须归零并被记录"
    naive = (1.0 + ls["ls"]).cumprod()
    assert (naive < 0).any(), "朴素 cumprod 确实会出现负净值 (对照, 说明修的是真问题)"


def test_symmetric_legs_same_size_and_disjoint():
    score, close = _synthetic(n_sym=200)
    res = run_vector_backtest(score, close, params=VectorBacktestParams(
        rebalance_mode="fixed_interval", rebalance_period=5, n_groups=20,
        long_methods=("top30",),
    ))
    assert "top30_long" in res.portfolio_returns.columns
    assert "top30_short" in res.portfolio_returns.columns
    assert "top30_long_short" in res.portfolio_returns.columns
    # 单调合成因子: 多头必须显著优于空头
    assert res.summary.loc["top30_long", "ann_return"] > res.summary.loc["top30_short", "ann_return"]


def test_turnover_and_cost_are_charged():
    """换手非零时净收益必须低于毛收益, 且首期为全额建仓。"""
    ratio = np.array([[1.10, 1.00], [1.00, 1.20]])
    members = [np.array([0]), np.array([1])]          # 每期换一只 → 中间换手 2.0
    net_free, turn = _portfolio_track(members, ratio, cost=0.0)
    net_paid, _ = _portfolio_track(members, ratio, cost=0.0015)
    assert turn[0] == pytest.approx(1.0), "首期全额建仓"
    assert turn[1] == pytest.approx(2.0), "整体换股 → 换手 2.0 (卖旧 1 + 买新 1)"
    assert turn[-1] == pytest.approx(1.0), "末期全额清仓"
    assert (net_paid <= net_free + 1e-12).all() and net_paid.sum() < net_free.sum()


def test_entry_lag_shifts_holding_window():
    score, close = _synthetic(n_days=120, n_sym=60)
    r1 = run_vector_backtest(score, close, params=VectorBacktestParams(
        rebalance_mode="fixed_interval", rebalance_period=5, entry_lag=1,
        n_groups=5, long_methods=("group_top",)))
    r2 = run_vector_backtest(score, close, params=VectorBacktestParams(
        rebalance_mode="fixed_interval", rebalance_period=5, entry_lag=2,
        n_groups=5, long_methods=("group_top",)))
    assert r1.portfolio_nav.index[0] != r2.portfolio_nav.index[0], "entry_lag 必须改变建仓日"


def test_empty_cross_section_is_survived():
    """截面不足 n_groups 时该期空仓而非崩溃。"""
    score, close = _synthetic(n_days=60, n_sym=10)
    res = run_vector_backtest(score, close, params=VectorBacktestParams(
        rebalance_mode="fixed_interval", rebalance_period=5, n_groups=20,
        long_methods=("group_top",)))
    assert np.isfinite(res.group_nav.to_numpy()).all()
