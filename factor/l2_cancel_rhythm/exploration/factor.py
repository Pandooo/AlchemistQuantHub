"""撤单研究 · 正式因子 (2026-10-13 终版, 两因子)

SPEC: factor/panyue/l2_cancel_rhythm/SPEC.md §6.4 / 实验 E18 · 报告「撤单指纹」第二章
选法 (用户 2026-10-12 原则): 足够大、足够少的条件下依然够好 (多头收益强、分组排序单调性稳、IC 高) 才是好因子。
TWAP 池 483 个 → 稳健门槛 (分子事件每股每天中位数 ≥100 笔 · 筛选条件 ≤2 类 · 两域 20 组单调性 |ρ|≥0.8 同向 ·
覆盖率 >80% · |IC|≥0.03) 圈出 15 个口径格 → 用户看两域 20 组柱状图与净值后指定下面两个。两者截面秩相关 0.33。

| 因子 | 单调性 全市场/中证1000 | IC 全市场 | 多头超额 全市场/中证1000 | 多空 全市场 | 多头回撤 全市场 |
|---|---|---|---|---|---|
| 口径·全天小单·单笔委托额·5日 | −0.962 / −0.890 | −0.107 | 21.3% / 14.5% | 24.1% | −34.7% |
| 差值·开盘减尾盘小单占全天小单·5日 | −0.956 / −0.877 | −0.060 | 14.6% / 8.4% | 30.8% | −23.9% |
(20 组月末等权; 两者都是越低越好, 多头 = 因子值最低的一组)
9-21 版五因子已撤销 (分组形状不合格或样本过小, 见 SPEC E18); 全量网格类在 factor_grid_full.py / factor_smooth_variants.py。
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from quant_core.factor import BaseFactor, Dependency, STANDARDIZE_ZSCORE


def _window_mean(df: pd.DataFrame, n: int) -> pd.Series:
    """过去 n 个 bar 的均值; 不足 n 个 bar 或窗口内有缺失 → NaN (SPEC.4.4 D5 min_periods=N)。"""
    if df is None or len(df) < n:
        return pd.Series(np.nan, index=(df.columns if df is not None else []))
    return df.iloc[-n:].mean(axis=0, skipna=False)

def _safe_ratio(num: pd.DataFrame, den: pd.DataFrame) -> pd.DataFrame:
    """比例口径: 分母为 0 的标的当日置 NaN, 不给 0 也不给 1 (0 撤单不代表比例为 0)。"""
    d = den.reindex(columns=num.columns)
    return num.where(d > 0) / d.where(d > 0)

_MX_C3 = "ugreen_cn_eq_stock_l2cancel_1d_{}"

def _c3(data: dict, col: str) -> pd.DataFrame:
    return data[_MX_C3.format(col)]


class L2c3TinyAllAvgamtN5(BaseFactor):
    """口径·全天小单·单笔委托额·5日 — 全天小单撤单委托金额 ÷ 笔数, 不分时段/节拍/存活档, 5 日均值。"""

    factor_code = "L2C3_TINY_ALL_AVGAMT_N5"
    factor_name = "口径·全天小单·单笔委托额·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单 (<4 万) 全部撤单的委托金额 ÷ 笔数, 不加任何时段/节拍/存活条件, 5 日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_amt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_amt"), _c3(data, "tiny_cnt")), 5)


class L2c3DiffOcTinyN5(BaseFactor):
    """差值·开盘减尾盘小单占全天小单·5日 — (开盘小单撤单笔数 − 尾盘小单撤单笔数) ÷ 全天小单撤单笔数, 小单撤单在开盘相对尾盘的净份额, 逐日比值后 5 日均值。"""

    factor_code = "L2C3_DIFF_OC_TINY_N5"
    factor_name = "差值·开盘减尾盘小单占全天小单·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "(开盘小单撤单笔数 − 尾盘小单撤单笔数) ÷ 全天小单撤单笔数, 小单撤单在开盘相对尾盘的净份额, 逐日比值后 5 日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_tiny_cnt") - _c3(data, "close_tiny_cnt"), _c3(data, "tiny_cnt")), 5)
