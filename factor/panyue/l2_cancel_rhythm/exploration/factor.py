"""撤单研究 · 正式因子 (2026-09-21 终版, 五因子)

SPEC: factor/panyue/l2_cancel_rhythm/SPEC.md §6.4 · 报告「撤单指纹」第二章
筛选 (用户裁定): 硬条件 = 全市场与中证1000 两域**多头组累计收益在 20 组中排第一** + 两域覆盖率 >80%;
在通过的 37 个里按八个维度各取前 2 名 (IC 正/负、IC 胜率 正向/反向、单调性 正/负、多头超额最高、多头回撤最小),
共 16 个 (去重 14); 再算两两截面秩相关, 取组内最大相关最小的 5 个 (最大 |相关| 0.226)。
VWAP 距离条件的因子全部弃用 (用户 2026-09-21 裁定), VWAP 改作择时维度, 见报告第三章。

| 因子 | 单调性 | IC | IC 胜率 | 多头超额 | 多头回撤 | 多空 |
|---|---|---|---|---|---|---|
| 反证·小单非节拍单笔委托额·5日 | −0.979 | −0.109 | 0.24 | 18.3% | −33.7% | 22.3% |
| 时长·开盘减尾盘小单10–30分占全天小单·10日 | −0.953 | −0.079 | 0.17 | 14.8% | −31.2% | 43.1% |
| 时长·小单30–60秒占全天小单·5日 | +0.779 | +0.056 | 0.70 | 19.1% | −31.3% | 18.4% |
| 口径·尾盘小单前100ms·占本时段全部·不平滑 | +0.674 | +0.013 | 0.61 | 10.7% | −33.7% | 7.6% |
| 时长·开盘减尾盘小单10–30秒金额占全天小单金额·5日 | −0.600 | −0.037 | 0.39 | 9.1% | −24.5% | 15.4% |
(全市场 20 组; 多头端按单调性定向 —— 单调性为负时取因子值最低的一组)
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


class L2c3CloseTinySub100AllN1(BaseFactor):
    """口径·尾盘小单前100ms·占本时段全部 — 尾盘小单前100ms (高频) 的该格笔数 ÷ 本时段全体量撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_CLOSE_TINY_SUB100_ALL_N1"
    factor_name = "口径·尾盘小单前100ms·占本时段全部·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "尾盘小单前100ms (高频) 的该格笔数 ÷ 本时段全体量撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_sub100_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "close_tiny_sub100_cnt"), _c3(data, "close_cnt")), 1)


class L2c3NorhyAvgamtN5(BaseFactor):
    """反证·小单非节拍单笔委托额·5日 — 全天小单非节拍撤单的委托金额 ÷ 笔数。"""

    factor_code = "L2C3_NORHY_AVGAMT_N5"
    factor_name = "反证·小单非节拍单笔委托额·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单非节拍撤单的委托金额 ÷ 笔数。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_norhy_amt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_norhy_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_norhy_amt"), _c3(data, "tiny_norhy_cnt")), 5)


class L2c3SvDiffamtS1030N5(BaseFactor):
    """时长·开盘减尾盘小单10–30秒金额占全天小单金额·5日 — (开盘小单存活 10–30秒 的委托金额 − 尾盘同档) ÷ 全天小单委托金额, 5 日均值。"""

    factor_code = "L2C3_SV_DIFFAMT_S10_30_N5"
    factor_name = "时长·开盘减尾盘小单10–30秒金额占全天小单金额·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "(开盘小单存活 10–30秒 的委托金额 − 尾盘同档) ÷ 全天小单委托金额, 5 日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s10_30_amt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_s10_30_amt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_amt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_tiny_s10_30_amt") - _c3(data, "close_tiny_s10_30_amt"), _c3(data, "tiny_amt")), 5)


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


class L2c3SvShareS3060N5(BaseFactor):
    """时长·小单30–60秒占全天小单·5日 — 全天小单存活 30–60秒 的撤单笔数 ÷ 全天小单撤单笔数, 5 日均值; 撤单时长结构本身。"""

    factor_code = "L2C3_SV_SHARE_S30_60_N5"
    factor_name = "时长·小单30–60秒占全天小单·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单存活 30–60秒 的撤单笔数 ÷ 全天小单撤单笔数, 5 日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_s30_60_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_s30_60_cnt"), _c3(data, "tiny_cnt")), 5)
