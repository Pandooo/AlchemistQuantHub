"""多空两腿定义必须一致 (2026-09-04 用户要求)。

原实现空头恒为最低分组, 与多头定义脱钩: 选 top30 时多头 30 只、空头却是整组
(~N/20 只), 两腿规模与集中度不可比。本测试锁定对称语义。
"""
from __future__ import annotations

import pandas as pd

from quant_core.factor.backtest import _select_long_members, _select_short_members


def _row_labels(n_groups: int = 20, n: int = 200):
    row = pd.Series({f"S{i:03d}": float(i) for i in range(n)})
    from quant_core.factor.backtest import _group_labels
    return row, _group_labels(row, n_groups)


def test_topn_short_is_bottom_n_mirror_of_long():
    row, labels = _row_labels()
    long_m = _select_long_members(row, labels, "top30")
    short_m = _select_short_members(row, labels, "top30")
    assert len(long_m) == 30 and len(short_m) == 30, "两腿规模必须一致"
    assert set(long_m).isdisjoint(short_m), "两腿不得重叠"
    assert row[long_m].min() > row[short_m].max(), "多头分数须全高于空头"
    # 镜像: 多头是 nlargest, 空头是 nsmallest
    assert set(long_m) == set(row.nlargest(30).index)
    assert set(short_m) == set(row.nsmallest(30).index)


def test_group_top_short_stays_bottom_group_backward_compatible():
    row, labels = _row_labels(n_groups=20)
    short_m = _select_short_members(row, labels, "group_top")
    assert set(short_m) == set(labels.index[labels == int(labels.min())])
    long_m = _select_long_members(row, labels, "group_top")
    assert set(long_m) == set(labels.index[labels == int(labels.max())])
    assert len(long_m) == len(short_m), "group_top 两腿同为一整组"


def test_short_respects_nan_and_small_cross_section():
    row = pd.Series({"A": 1.0, "B": float("nan"), "C": 3.0})
    from quant_core.factor.backtest import _group_labels
    labels = _group_labels(row, 2)
    short_m = _select_short_members(row, labels, "top30")
    assert "B" not in short_m, "NaN 不得入选"
    assert len(short_m) == 2, "截面不足 N 时取全部有效项"


def test_unsupported_short_method_raises():
    row, labels = _row_labels()
    try:
        _select_short_members(row, labels, "bogus")
    except ValueError as exc:
        assert "unsupported short method" in str(exc)
    else:
        raise AssertionError("未知 method 必须报错")
