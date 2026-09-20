"""撤单研究 · 正式因子 (2026-09-21 收尾精简版)

SPEC: factor/panyue/l2_cancel_rhythm/SPEC.md
网格全量版本 (1732 个类) 存于 git 提交 891726a3 与本目录 factor_grid_full.py (待删)。

正式因子 (全市场 + 中证1000 两域, 相关 ≤0.6):
  A  L2C4_ALL_DAY_VS_F5_S1  小单≤4万 · 全天 · 委托价偏离当日 VWAP 2–4% 的撤单笔数 ÷ 全天小单撤单笔数 · 10 日均
  B  L2C5_G3_VS_F7_N10     小单≤4万 · 存活 5–30 分 · 撤单时刻偏离 VWAP ≥8% 的撤单笔数 ÷ 全天小单撤单笔数 · 10 日均
  备 L2C5_K1_VX_F6_N5      大单>100万 · 存活 10 秒–1 分 · 下单时刻偏离 VWAP 4–8% 的撤单笔数 ÷ 全天大单撤单笔数 · 5 日均 (只有空头端 alpha, 覆盖率 25%)
主类: 无 Factor 别名 (三个类并列, 正式因子 A 为 L2c4AllDayVsF5S1)。
方向: 三个因子 IC 均为负 —— 远离 VWAP 的撤单占比越高, 后续收益越低; 多头端 = 因子值最低的一组。
经济含义 (2026-09-20 语义澄清): 远离 VWAP 的撤单不是"挂得远", 而是股票本身已偏离当日 VWAP; 该条件剔除了对标 VWAP/TWAP 的算法执行。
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

C3_SMOOTH = 10            # SPEC.3 c3_smooth: 与 sess_smooth / cohort_smooth 同档

_MX_V4 = "ugreen_cn_eq_stock_l2cancel_1d_{}"
V4_WIN = C3_SMOOTH + 1        # 环比要昨日值, 窗口多取一天

def _v4(data, col):
    return data[_MX_V4.format(col)]

_MX_V5 = "ugreen_cn_eq_stock_l2cancel_1d_vg5_{}"
V5_WIN = 11        # 最长平滑 10 日, 窗口留一天余量

def _v5(data, col):
    return data[_MX_V5.format(col)]


class L2c4AllDayVsF5S1(BaseFactor):
    """网格4·全部撤单·全天·小单≤4万·偏离2–4%·占全天撤单比·10日"""

    factor_code = "L2C4_ALL_DAY_VS_F5_S1"
    factor_name = "网格4·全部撤单·全天·小单≤4万·偏离2–4%·占全天撤单比·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天 小单≤4万 全部撤单 委托价 偏离2–4% 的占全天撤单比, 10 日均值。"
    origin = "self_built"

    dependencies = (
        Dependency(_MX_V4.format("vgf_b_day_vs_f5_c"), window=V4_WIN),
        Dependency(_MX_V4.format("vgf_s_day_vs_f5_c"), window=V4_WIN),
        Dependency(_MX_V4.format("vgf_b_day_vs_fall_c"), window=V4_WIN),
        Dependency(_MX_V4.format("vgf_s_day_vs_fall_c"), window=V4_WIN),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_v4(data, "vgf_b_day_vs_f5_c") + _v4(data, "vgf_s_day_vs_f5_c"), _v4(data, "vgf_b_day_vs_fall_c") + _v4(data, "vgf_s_day_vs_fall_c")), C3_SMOOTH)


class L2c5G3VsF7N10(BaseFactor):
    """网格5·5–30分·撤单时刻·小单≤4万·偏离>8%·占全天撤单比·10日"""

    factor_code = "L2C5_G3_VS_F7_N10"
    factor_name = "网格5·5–30分·撤单时刻·小单≤4万·偏离>8%·占全天撤单比·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天 小单≤4万 5–30分·撤单时刻 委托价 偏离>8% 的撤单笔数占全天同体量全距离比, 10 日均值。"
    origin = "self_built"

    dependencies = (
        Dependency(_MX_V5.format("b_day_vs_g37_c"), window=V5_WIN),
        Dependency(_MX_V5.format("s_day_vs_g37_c"), window=V5_WIN),
        Dependency(_MX_V5.format("b_day_vs_g3all_c"), window=V5_WIN),
        Dependency(_MX_V5.format("s_day_vs_g3all_c"), window=V5_WIN),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_v5(data, "b_day_vs_g37_c") + _v5(data, "s_day_vs_g37_c"),
                                        _v5(data, "b_day_vs_g3all_c") + _v5(data, "s_day_vs_g3all_c")), 10)


class L2c5K1VxF6N5(BaseFactor):
    """网格5·10秒–1分·下单时刻·大单>100万·偏离4–8%·占全天撤单比·5日"""

    factor_code = "L2C5_K1_VX_F6_N5"
    factor_name = "网格5·10秒–1分·下单时刻·大单>100万·偏离4–8%·占全天撤单比·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天 大单>100万 10秒–1分·下单时刻 委托价 偏离4–8% 的撤单笔数占全天同体量全距离比, 5 日均值。"
    origin = "self_built"

    dependencies = (
        Dependency(_MX_V5.format("b_day_vx_k16_c"), window=V5_WIN),
        Dependency(_MX_V5.format("s_day_vx_k16_c"), window=V5_WIN),
        Dependency(_MX_V5.format("b_day_vx_k1all_c"), window=V5_WIN),
        Dependency(_MX_V5.format("s_day_vx_k1all_c"), window=V5_WIN),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_v5(data, "b_day_vx_k16_c") + _v5(data, "s_day_vx_k16_c"),
                                        _v5(data, "b_day_vx_k1all_c") + _v5(data, "s_day_vx_k1all_c")), 5)


