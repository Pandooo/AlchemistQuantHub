"""tests/matrix 共享合成数据构造 (非测试文件, 供各 test_*.py import)。"""

from __future__ import annotations

import numpy as np
import pandas as pd


def make_otv(n_days: int = 5, n_symbols: int = 4, ann_eq_biz: bool = True) -> pd.DataFrame:
    """双 index OTV: ann==biz (行情) 或 ann>biz (财务, 一日多报告期)。"""
    rng = np.random.default_rng(42)
    days = pd.date_range("2026-01-05", periods=n_days, freq="B")
    symbols = pd.Index([f"{i:06d}.SZ" for i in range(1, n_symbols + 1)], name="symbol")
    if ann_eq_biz:
        idx = pd.MultiIndex.from_arrays([days, days], names=["ann_date", "biz_date"])
    else:
        ann, biz = [], []
        for d in days:
            for q in (1, 2):
                ann.append(d)
                biz.append(d - pd.offsets.QuarterEnd(q))
        idx = pd.MultiIndex.from_arrays([ann, biz], names=["ann_date", "biz_date"])
    values = rng.normal(size=(len(idx), n_symbols)).astype("float32")
    return pd.DataFrame(values, index=idx, columns=symbols).sort_index()


def make_ottv(n_days: int = 3, n_symbols: int = 3, bars_per_day: int = 5) -> pd.DataFrame:
    """单 DatetimeIndex 分钟形态。"""
    rng = np.random.default_rng(7)
    parts = []
    for d in pd.date_range("2026-02-02", periods=n_days, freq="B"):
        parts.append(pd.date_range(d + pd.Timedelta("09:31:00"), periods=bars_per_day, freq="min"))
    idx = pd.DatetimeIndex(np.concatenate([p.values for p in parts]), name="datetime")
    symbols = pd.Index([f"{i:06d}.SH" for i in range(1, n_symbols + 1)], name="symbol")
    values = rng.normal(size=(len(idx), n_symbols)).astype("float32")
    return pd.DataFrame(values, index=idx, columns=symbols)


def make_ov() -> pd.DataFrame:
    """无日期轴单行快照。"""
    return pd.DataFrame(
        [[1.0, 2.0, 3.0]],
        index=pd.Index(["snapshot"], name="key"),
        columns=pd.Index(["a", "b", "c"], name="symbol"),
    ).astype("float32")


def make_consensus(n_days: int = 6, n_symbols: int = 3) -> pd.DataFrame:
    """一致预期形: biz_date (预测年度末) > ann_date, 且同 biz_date 多次修正。"""
    rng = np.random.default_rng(11)
    days = pd.date_range("2026-03-02", periods=n_days, freq="B")
    ann, biz = [], []
    for d in days:
        for year_end in ("2026-12-31", "2027-12-31"):
            ann.append(d)
            biz.append(pd.Timestamp(year_end))
    idx = pd.MultiIndex.from_arrays([ann, biz], names=["ann_date", "biz_date"])
    symbols = pd.Index([f"{i:06d}.SZ" for i in range(1, n_symbols + 1)], name="symbol")
    values = rng.normal(size=(len(idx), n_symbols)).astype("float32")
    return pd.DataFrame(values, index=idx, columns=symbols).sort_index()
