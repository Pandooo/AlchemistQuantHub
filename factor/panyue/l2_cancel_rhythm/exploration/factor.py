"""撤单研究 · 正式因子 (2026-09-21 收尾精简版, 20 组 · 两章各 2 个)

SPEC: factor/panyue/l2_cancel_rhythm/SPEC.md §6.4 · 报告「撤单指纹」第二章 2.3 / 第三章 3.4
网格全量版本 (1732 个类) 存于 git 提交 891726a3 与本目录 factor_grid_full.py (待删)。
筛选: 全市场 + 中证1000 两域 · 20 组 · 单调性 > IC > 回撤 > 年化 · 同章相关 ≤0.5。

第二章 · 无 VWAP 增强 (同章相关 −0.19):
  ① L2C3_OTHER_DIFF_OC  (开盘小单其余存活段撤单 − 尾盘同口径) ÷ 全天小单撤单笔数 · 10 日均 (其余存活段 = ≤1 秒或 >10 秒)
  ② L2C3_PURE_A         纯机构 A: 小单 3 秒整撤单 ÷ 四分之一秒节拍撤单 · 10 日均 (IC 为正)
第三章 · VWAP 增强:
  A  L2C5_K0_VS_F6_N5      小单≤4万 · 下单时刻偏离 VWAP 4–8% 撤单笔数 ÷ 全天小单撤单笔数 · 5 日均
  备 L2C4_HF_DAY_VS_F4_S1  小单 · 十秒内高频 · 偏离 1–2% 占全天撤单比 · 10 日 (与 A 相关 0.49, 20 组单调 0.83/0.72 不达标, 备查)
方向: ①/A/备 的 IC 为负 (该口径占比高 → 后续跑输, 多头端 = 最低分组); ② 的 IC 为正。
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

_MX_V4 = "ugreen_cn_eq_stock_l2cancel_1d_{}"

V4_WIN = C3_SMOOTH + 1        # 环比要昨日值, 窗口多取一天

def _v4(data, col):
    return data[_MX_V4.format(col)]

_MX_V5 = "ugreen_cn_eq_stock_l2cancel_1d_vg5_{}"

V5_WIN = 11        # 最长平滑 10 日, 窗口留一天余量

def _v5(data, col):
    return data[_MX_V5.format(col)]


class L2c3PureA(BaseFactor):
    """口径·纯机构 A — 小单 3 秒撤单笔数 ÷ 小单四分之一秒撤单笔数 (全天), 剔除高频后的小单机构特征, 逐日比值后 10 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_PURE_A"
    factor_name = "口径·纯机构A·3秒比四分之一秒·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单 3 秒撤单笔数 ÷ 小单四分之一秒撤单笔数 (全天), 剔除高频后的小单机构特征, 逐日比值后 10 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_s03_cnt", window=C3_SMOOTH),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_quarter_cnt", window=C3_SMOOTH),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_s03_cnt"), _c3(data, "tiny_quarter_cnt")), C3_SMOOTH)


class L2c3OtherDiffOc(BaseFactor):
    """反证·开盘减尾盘小单其余存活段占全天小单·10日 — (开盘小单 − 开盘小单 1–10 秒) − (尾盘小单 − 尾盘小单 1–10 秒), 再 ÷ 全天小单撤单笔数; 其余存活段 = 1 秒以内或 10 秒以上, 占全天小单撤单的 70–84%。与节拍版 / 非节拍版三者分子相加正好等于全场第一名的分子。"""

    factor_code = "L2C3_OTHER_DIFF_OC"
    factor_name = "反证·开盘减尾盘小单其余存活段占全天小单·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "(开盘小单其余存活段撤单笔数 − 尾盘小单其余存活段撤单笔数) ÷ 全天小单撤单笔数; 其余存活段 = 1 秒以内或 10 秒以上。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_cnt", window=C3_SMOOTH),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_cnt", window=C3_SMOOTH),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_rhy_cnt", window=C3_SMOOTH),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_rhy_cnt", window=C3_SMOOTH),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_norhy_cnt", window=C3_SMOOTH),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_norhy_cnt", window=C3_SMOOTH),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_cnt", window=C3_SMOOTH),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        op = _c3(data, "open_tiny_cnt") - _c3(data, "open_tiny_rhy_cnt") - _c3(data, "open_tiny_norhy_cnt")
        cl = _c3(data, "close_tiny_cnt") - _c3(data, "close_tiny_rhy_cnt") - _c3(data, "close_tiny_norhy_cnt")
        return _window_mean(_safe_ratio(op - cl, _c3(data, "tiny_cnt")), C3_SMOOTH)


class L2c4HfDayVsF4S1(BaseFactor):
    """网格4·十秒内高频撤单·全天·小单≤4万·偏离1–2%·占全天撤单比·10日"""

    factor_code = "L2C4_HF_DAY_VS_F4_S1"
    factor_name = "网格4·十秒内高频撤单·全天·小单≤4万·偏离1–2%·占全天撤单比·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天 小单≤4万 十秒内高频撤单 委托价 偏离1–2% 的占全天撤单比, 10 日均值。"
    origin = "self_built"

    dependencies = (
        Dependency(_MX_V4.format("vgh_b_day_vs_h4_c"), window=V4_WIN),
        Dependency(_MX_V4.format("vgh_s_day_vs_h4_c"), window=V4_WIN),
        Dependency(_MX_V4.format("vgh_b_day_vs_hall_c"), window=V4_WIN),
        Dependency(_MX_V4.format("vgh_s_day_vs_hall_c"), window=V4_WIN),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_v4(data, "vgh_b_day_vs_h4_c") + _v4(data, "vgh_s_day_vs_h4_c"), _v4(data, "vgh_b_day_vs_hall_c") + _v4(data, "vgh_s_day_vs_hall_c")), C3_SMOOTH)


class L2c5K0VsF6N5(BaseFactor):
    """网格5·全部撤单·下单时刻·小单≤4万·偏离4–8%·占全天撤单比·5日"""

    factor_code = "L2C5_K0_VS_F6_N5"
    factor_name = "网格5·全部撤单·下单时刻·小单≤4万·偏离4–8%·占全天撤单比·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天 小单≤4万 全部撤单·下单时刻 委托价 偏离4–8% 的撤单笔数占全天同体量全距离比, 5 日均值。"
    origin = "self_built"

    dependencies = (
        Dependency(_MX_V5.format("b_day_vs_k06_c"), window=V5_WIN),
        Dependency(_MX_V5.format("s_day_vs_k06_c"), window=V5_WIN),
        Dependency(_MX_V5.format("b_day_vs_k0all_c"), window=V5_WIN),
        Dependency(_MX_V5.format("s_day_vs_k0all_c"), window=V5_WIN),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_v5(data, "b_day_vs_k06_c") + _v5(data, "s_day_vs_k06_c"),
                                        _v5(data, "b_day_vs_k0all_c") + _v5(data, "s_day_vs_k0all_c")), 5)
