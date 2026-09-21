"""撤单研究 · 正式因子 (2026-09-21 第四版: G20 · 多头组 TOP1 硬约束)

SPEC: factor/panyue/l2_cancel_rhythm/SPEC.md §6.4 · 报告「撤单指纹」第二章 2.3 / 第三章 3.4
网格全量版本 (1732 个类) 存于 git 提交 891726a3 与本目录 factor_grid_full.py (待删)。
规则: 全市场 + 中证1000 两域 20 组; 硬约束 多头组累计收益 TOP1; 单调性 > 年化超额 > IC > 回撤; 第二名与第一名相关 <0.6。

第二章 · 无 VWAP (相关 0.23):
  ① L2C3_SV_AVGAMT_S1_10  小单 · 存活 1–10 秒 撤单的单笔委托额 · 10 日均 (IC 负: 单笔额大 → 跑输; 小盘倾斜, 见 SPEC 标注)
  ② L2C3_SV_DIFF_M10_30   (开盘小单 10–30 分存活撤单 − 尾盘同口径) ÷ 全天小单撤单 · 10 日均 (IC 负)
第三章 · VWAP (只有一个正式, 两候选相关 ≥0.6):
  A  L2C5_K3_VS_F2_N10  小单 · 存活 5–30 分 · 下单时刻偏离 VWAP 0.3–0.5% 撤单笔数 ÷ 全天小单撤单 · 10 日均 (IC 正: 贴近 VWAP 的挂撤占比高 → 跑赢)
  备 L2C5_K0_VS_F2_N5   小单 · 全部存活 · 下单时刻偏离 0.3–0.5% ÷ 全天小单 · 5 日均 (与 A 相关 ≥0.6, 备查)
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

C3_SMOOTH = 10            # SPEC.3 c3_smooth: 与 sess_smooth / cohort_smooth 同档

def _c3(data: dict, col: str) -> pd.DataFrame:
    return data[_MX_C3.format(col)]

_MX_V5 = "ugreen_cn_eq_stock_l2cancel_1d_vg5_{}"

V5_WIN = 11        # 最长平滑 10 日, 窗口留一天余量

def _v5(data, col):
    return data[_MX_V5.format(col)]


class L2c3SvAvgamtS110(BaseFactor):
    """时长·小单1–10秒单笔委托额·10日 — 全天小单存活 1–10秒 的委托金额 ÷ 笔数, 10 日均值。"""

    factor_code = "L2C3_SV_AVGAMT_S1_10"
    factor_name = "时长·小单1–10秒单笔委托额·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单存活 1–10秒 的委托金额 ÷ 笔数, 10 日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_s1_10_amt", window=C3_SMOOTH),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_s1_10_cnt", window=C3_SMOOTH),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_s1_10_amt"), _c3(data, "tiny_s1_10_cnt")), C3_SMOOTH)


class L2c3SvDiffM1030(BaseFactor):
    """时长·开盘减尾盘小单10–30分占全天小单·10日 — (开盘小单存活 10–30分 的撤单笔数 − 尾盘同档) ÷ 全天小单撤单笔数, 10 日均值。与冠军因子同构, 七档分子相加正好等于冠军的分子。"""

    factor_code = "L2C3_SV_DIFF_M10_30"
    factor_name = "时长·开盘减尾盘小单10–30分占全天小单·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "(开盘小单存活 10–30分 的撤单笔数 − 尾盘同档) ÷ 全天小单撤单笔数, 10 日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_m10_30_cnt", window=C3_SMOOTH),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_m10_30_cnt", window=C3_SMOOTH),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_cnt", window=C3_SMOOTH),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_tiny_m10_30_cnt") - _c3(data, "close_tiny_m10_30_cnt"), _c3(data, "tiny_cnt")), C3_SMOOTH)


class L2c5K0VsF2N5(BaseFactor):
    """网格5·全部撤单·下单时刻·小单≤4万·偏离0.3–0.5%·占全天撤单比·5日"""

    factor_code = "L2C5_K0_VS_F2_N5"
    factor_name = "网格5·全部撤单·下单时刻·小单≤4万·偏离0.3–0.5%·占全天撤单比·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天 小单≤4万 全部撤单·下单时刻 委托价 偏离0.3–0.5% 的撤单笔数占全天同体量全距离比, 5 日均值。"
    origin = "self_built"

    dependencies = (
        Dependency(_MX_V5.format("b_day_vs_k02_c"), window=V5_WIN),
        Dependency(_MX_V5.format("s_day_vs_k02_c"), window=V5_WIN),
        Dependency(_MX_V5.format("b_day_vs_k0all_c"), window=V5_WIN),
        Dependency(_MX_V5.format("s_day_vs_k0all_c"), window=V5_WIN),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_v5(data, "b_day_vs_k02_c") + _v5(data, "s_day_vs_k02_c"),
                                        _v5(data, "b_day_vs_k0all_c") + _v5(data, "s_day_vs_k0all_c")), 5)


class L2c5K3VsF2N10(BaseFactor):
    """网格5·5–30分·下单时刻·小单≤4万·偏离0.3–0.5%·占全天撤单比·10日"""

    factor_code = "L2C5_K3_VS_F2_N10"
    factor_name = "网格5·5–30分·下单时刻·小单≤4万·偏离0.3–0.5%·占全天撤单比·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天 小单≤4万 5–30分·下单时刻 委托价 偏离0.3–0.5% 的撤单笔数占全天同体量全距离比, 10 日均值。"
    origin = "self_built"

    dependencies = (
        Dependency(_MX_V5.format("b_day_vs_k32_c"), window=V5_WIN),
        Dependency(_MX_V5.format("s_day_vs_k32_c"), window=V5_WIN),
        Dependency(_MX_V5.format("b_day_vs_k3all_c"), window=V5_WIN),
        Dependency(_MX_V5.format("s_day_vs_k3all_c"), window=V5_WIN),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_v5(data, "b_day_vs_k32_c") + _v5(data, "s_day_vs_k32_c"),
                                        _v5(data, "b_day_vs_k3all_c") + _v5(data, "s_day_vs_k3all_c")), 10)
