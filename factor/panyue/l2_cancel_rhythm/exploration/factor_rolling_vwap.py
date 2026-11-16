"""撤单研究 · 滚动 VWAP 截面因子 (SPEC E19 第二阶段, 120 个; 由 exploration/vwap/gen_rolling_factors.py 生成, 勿手改)

因子 = 某滚动 15 分钟 VWAP 距离档的撤单笔数 (买卖合计, 全天) ÷ 同体量全天全部撤单笔数 (含无参照档),
逐日比值 → N 日均 (min_periods=N) → 全市场截面 z-score。参照价 = 过去 15 根交易分钟 bar 的成交额 ÷ 成交量,
取测量时刻已收盘 bar; 距离档 0.2 / 0.5 / 1 / 2 %。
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


class L2c6RvVsOAB0N1(BaseFactor):
    """滚动VWAP·小单·下单时刻离滚动VWAP≤0.2%·全部撤单占比·不平滑 — 小单全部撤单中下单时刻委托价离滚动 15 分钟 VWAP ≤0.2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VS_OA_B0_N1"
    factor_name = "滚动VWAP·小单·下单时刻离滚动VWAP≤0.2%·全部撤单占比·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单全部撤单中下单时刻委托价离滚动 15 分钟 VWAP ≤0.2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_woa0_c", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_woa0_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c"]), 1)


class L2c6RvVsOAB0N5(BaseFactor):
    """滚动VWAP·小单·下单时刻离滚动VWAP≤0.2%·全部撤单占比·5日 — 小单全部撤单中下单时刻委托价离滚动 15 分钟 VWAP ≤0.2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VS_OA_B0_N5"
    factor_name = "滚动VWAP·小单·下单时刻离滚动VWAP≤0.2%·全部撤单占比·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单全部撤单中下单时刻委托价离滚动 15 分钟 VWAP ≤0.2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_woa0_c", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_woa0_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c"]), 5)


class L2c6RvVsOAB0N10(BaseFactor):
    """滚动VWAP·小单·下单时刻离滚动VWAP≤0.2%·全部撤单占比·10日 — 小单全部撤单中下单时刻委托价离滚动 15 分钟 VWAP ≤0.2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VS_OA_B0_N10"
    factor_name = "滚动VWAP·小单·下单时刻离滚动VWAP≤0.2%·全部撤单占比·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单全部撤单中下单时刻委托价离滚动 15 分钟 VWAP ≤0.2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_woa0_c", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c", window=10),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_woa0_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c"]), 10)


class L2c6RvVsOAB1N1(BaseFactor):
    """滚动VWAP·小单·下单时刻离滚动VWAP0.2–0.5%·全部撤单占比·不平滑 — 小单全部撤单中下单时刻委托价离滚动 15 分钟 VWAP 0.2–0.5% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VS_OA_B1_N1"
    factor_name = "滚动VWAP·小单·下单时刻离滚动VWAP0.2–0.5%·全部撤单占比·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单全部撤单中下单时刻委托价离滚动 15 分钟 VWAP 0.2–0.5% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_woa1_c", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_woa1_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c"]), 1)


class L2c6RvVsOAB1N5(BaseFactor):
    """滚动VWAP·小单·下单时刻离滚动VWAP0.2–0.5%·全部撤单占比·5日 — 小单全部撤单中下单时刻委托价离滚动 15 分钟 VWAP 0.2–0.5% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VS_OA_B1_N5"
    factor_name = "滚动VWAP·小单·下单时刻离滚动VWAP0.2–0.5%·全部撤单占比·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单全部撤单中下单时刻委托价离滚动 15 分钟 VWAP 0.2–0.5% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_woa1_c", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_woa1_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c"]), 5)


class L2c6RvVsOAB1N10(BaseFactor):
    """滚动VWAP·小单·下单时刻离滚动VWAP0.2–0.5%·全部撤单占比·10日 — 小单全部撤单中下单时刻委托价离滚动 15 分钟 VWAP 0.2–0.5% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VS_OA_B1_N10"
    factor_name = "滚动VWAP·小单·下单时刻离滚动VWAP0.2–0.5%·全部撤单占比·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单全部撤单中下单时刻委托价离滚动 15 分钟 VWAP 0.2–0.5% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_woa1_c", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c", window=10),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_woa1_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c"]), 10)


class L2c6RvVsOAB2N1(BaseFactor):
    """滚动VWAP·小单·下单时刻离滚动VWAP0.5–1%·全部撤单占比·不平滑 — 小单全部撤单中下单时刻委托价离滚动 15 分钟 VWAP 0.5–1% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VS_OA_B2_N1"
    factor_name = "滚动VWAP·小单·下单时刻离滚动VWAP0.5–1%·全部撤单占比·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单全部撤单中下单时刻委托价离滚动 15 分钟 VWAP 0.5–1% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_woa2_c", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_woa2_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c"]), 1)


class L2c6RvVsOAB2N5(BaseFactor):
    """滚动VWAP·小单·下单时刻离滚动VWAP0.5–1%·全部撤单占比·5日 — 小单全部撤单中下单时刻委托价离滚动 15 分钟 VWAP 0.5–1% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VS_OA_B2_N5"
    factor_name = "滚动VWAP·小单·下单时刻离滚动VWAP0.5–1%·全部撤单占比·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单全部撤单中下单时刻委托价离滚动 15 分钟 VWAP 0.5–1% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_woa2_c", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_woa2_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c"]), 5)


class L2c6RvVsOAB2N10(BaseFactor):
    """滚动VWAP·小单·下单时刻离滚动VWAP0.5–1%·全部撤单占比·10日 — 小单全部撤单中下单时刻委托价离滚动 15 分钟 VWAP 0.5–1% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VS_OA_B2_N10"
    factor_name = "滚动VWAP·小单·下单时刻离滚动VWAP0.5–1%·全部撤单占比·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单全部撤单中下单时刻委托价离滚动 15 分钟 VWAP 0.5–1% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_woa2_c", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c", window=10),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_woa2_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c"]), 10)


class L2c6RvVsOAB3N1(BaseFactor):
    """滚动VWAP·小单·下单时刻离滚动VWAP1–2%·全部撤单占比·不平滑 — 小单全部撤单中下单时刻委托价离滚动 15 分钟 VWAP 1–2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VS_OA_B3_N1"
    factor_name = "滚动VWAP·小单·下单时刻离滚动VWAP1–2%·全部撤单占比·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单全部撤单中下单时刻委托价离滚动 15 分钟 VWAP 1–2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_woa3_c", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_woa3_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c"]), 1)


class L2c6RvVsOAB3N5(BaseFactor):
    """滚动VWAP·小单·下单时刻离滚动VWAP1–2%·全部撤单占比·5日 — 小单全部撤单中下单时刻委托价离滚动 15 分钟 VWAP 1–2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VS_OA_B3_N5"
    factor_name = "滚动VWAP·小单·下单时刻离滚动VWAP1–2%·全部撤单占比·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单全部撤单中下单时刻委托价离滚动 15 分钟 VWAP 1–2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_woa3_c", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_woa3_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c"]), 5)


class L2c6RvVsOAB3N10(BaseFactor):
    """滚动VWAP·小单·下单时刻离滚动VWAP1–2%·全部撤单占比·10日 — 小单全部撤单中下单时刻委托价离滚动 15 分钟 VWAP 1–2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VS_OA_B3_N10"
    factor_name = "滚动VWAP·小单·下单时刻离滚动VWAP1–2%·全部撤单占比·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单全部撤单中下单时刻委托价离滚动 15 分钟 VWAP 1–2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_woa3_c", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c", window=10),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_woa3_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c"]), 10)


class L2c6RvVsOAB4N1(BaseFactor):
    """滚动VWAP·小单·下单时刻离滚动VWAP>2%·全部撤单占比·不平滑 — 小单全部撤单中下单时刻委托价离滚动 15 分钟 VWAP >2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VS_OA_B4_N1"
    factor_name = "滚动VWAP·小单·下单时刻离滚动VWAP>2%·全部撤单占比·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单全部撤单中下单时刻委托价离滚动 15 分钟 VWAP >2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_woa4_c", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_woa4_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c"]), 1)


class L2c6RvVsOAB4N5(BaseFactor):
    """滚动VWAP·小单·下单时刻离滚动VWAP>2%·全部撤单占比·5日 — 小单全部撤单中下单时刻委托价离滚动 15 分钟 VWAP >2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VS_OA_B4_N5"
    factor_name = "滚动VWAP·小单·下单时刻离滚动VWAP>2%·全部撤单占比·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单全部撤单中下单时刻委托价离滚动 15 分钟 VWAP >2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_woa4_c", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_woa4_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c"]), 5)


class L2c6RvVsOAB4N10(BaseFactor):
    """滚动VWAP·小单·下单时刻离滚动VWAP>2%·全部撤单占比·10日 — 小单全部撤单中下单时刻委托价离滚动 15 分钟 VWAP >2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VS_OA_B4_N10"
    factor_name = "滚动VWAP·小单·下单时刻离滚动VWAP>2%·全部撤单占比·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单全部撤单中下单时刻委托价离滚动 15 分钟 VWAP >2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_woa4_c", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c", window=10),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_woa4_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c"]), 10)


class L2c6RvVsOHB0N1(BaseFactor):
    """滚动VWAP·小单·下单时刻离滚动VWAP≤0.2%·≤10秒撤单占比·不平滑 — 小单≤10秒撤单中下单时刻委托价离滚动 15 分钟 VWAP ≤0.2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VS_OH_B0_N1"
    factor_name = "滚动VWAP·小单·下单时刻离滚动VWAP≤0.2%·≤10秒撤单占比·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单≤10秒撤单中下单时刻委托价离滚动 15 分钟 VWAP ≤0.2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_woh0_c", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_woh0_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c"]), 1)


class L2c6RvVsOHB0N5(BaseFactor):
    """滚动VWAP·小单·下单时刻离滚动VWAP≤0.2%·≤10秒撤单占比·5日 — 小单≤10秒撤单中下单时刻委托价离滚动 15 分钟 VWAP ≤0.2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VS_OH_B0_N5"
    factor_name = "滚动VWAP·小单·下单时刻离滚动VWAP≤0.2%·≤10秒撤单占比·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单≤10秒撤单中下单时刻委托价离滚动 15 分钟 VWAP ≤0.2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_woh0_c", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_woh0_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c"]), 5)


class L2c6RvVsOHB0N10(BaseFactor):
    """滚动VWAP·小单·下单时刻离滚动VWAP≤0.2%·≤10秒撤单占比·10日 — 小单≤10秒撤单中下单时刻委托价离滚动 15 分钟 VWAP ≤0.2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VS_OH_B0_N10"
    factor_name = "滚动VWAP·小单·下单时刻离滚动VWAP≤0.2%·≤10秒撤单占比·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单≤10秒撤单中下单时刻委托价离滚动 15 分钟 VWAP ≤0.2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_woh0_c", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c", window=10),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_woh0_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c"]), 10)


class L2c6RvVsOHB1N1(BaseFactor):
    """滚动VWAP·小单·下单时刻离滚动VWAP0.2–0.5%·≤10秒撤单占比·不平滑 — 小单≤10秒撤单中下单时刻委托价离滚动 15 分钟 VWAP 0.2–0.5% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VS_OH_B1_N1"
    factor_name = "滚动VWAP·小单·下单时刻离滚动VWAP0.2–0.5%·≤10秒撤单占比·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单≤10秒撤单中下单时刻委托价离滚动 15 分钟 VWAP 0.2–0.5% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_woh1_c", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_woh1_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c"]), 1)


class L2c6RvVsOHB1N5(BaseFactor):
    """滚动VWAP·小单·下单时刻离滚动VWAP0.2–0.5%·≤10秒撤单占比·5日 — 小单≤10秒撤单中下单时刻委托价离滚动 15 分钟 VWAP 0.2–0.5% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VS_OH_B1_N5"
    factor_name = "滚动VWAP·小单·下单时刻离滚动VWAP0.2–0.5%·≤10秒撤单占比·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单≤10秒撤单中下单时刻委托价离滚动 15 分钟 VWAP 0.2–0.5% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_woh1_c", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_woh1_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c"]), 5)


class L2c6RvVsOHB1N10(BaseFactor):
    """滚动VWAP·小单·下单时刻离滚动VWAP0.2–0.5%·≤10秒撤单占比·10日 — 小单≤10秒撤单中下单时刻委托价离滚动 15 分钟 VWAP 0.2–0.5% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VS_OH_B1_N10"
    factor_name = "滚动VWAP·小单·下单时刻离滚动VWAP0.2–0.5%·≤10秒撤单占比·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单≤10秒撤单中下单时刻委托价离滚动 15 分钟 VWAP 0.2–0.5% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_woh1_c", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c", window=10),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_woh1_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c"]), 10)


class L2c6RvVsOHB2N1(BaseFactor):
    """滚动VWAP·小单·下单时刻离滚动VWAP0.5–1%·≤10秒撤单占比·不平滑 — 小单≤10秒撤单中下单时刻委托价离滚动 15 分钟 VWAP 0.5–1% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VS_OH_B2_N1"
    factor_name = "滚动VWAP·小单·下单时刻离滚动VWAP0.5–1%·≤10秒撤单占比·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单≤10秒撤单中下单时刻委托价离滚动 15 分钟 VWAP 0.5–1% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_woh2_c", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_woh2_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c"]), 1)


class L2c6RvVsOHB2N5(BaseFactor):
    """滚动VWAP·小单·下单时刻离滚动VWAP0.5–1%·≤10秒撤单占比·5日 — 小单≤10秒撤单中下单时刻委托价离滚动 15 分钟 VWAP 0.5–1% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VS_OH_B2_N5"
    factor_name = "滚动VWAP·小单·下单时刻离滚动VWAP0.5–1%·≤10秒撤单占比·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单≤10秒撤单中下单时刻委托价离滚动 15 分钟 VWAP 0.5–1% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_woh2_c", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_woh2_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c"]), 5)


class L2c6RvVsOHB2N10(BaseFactor):
    """滚动VWAP·小单·下单时刻离滚动VWAP0.5–1%·≤10秒撤单占比·10日 — 小单≤10秒撤单中下单时刻委托价离滚动 15 分钟 VWAP 0.5–1% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VS_OH_B2_N10"
    factor_name = "滚动VWAP·小单·下单时刻离滚动VWAP0.5–1%·≤10秒撤单占比·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单≤10秒撤单中下单时刻委托价离滚动 15 分钟 VWAP 0.5–1% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_woh2_c", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c", window=10),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_woh2_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c"]), 10)


class L2c6RvVsOHB3N1(BaseFactor):
    """滚动VWAP·小单·下单时刻离滚动VWAP1–2%·≤10秒撤单占比·不平滑 — 小单≤10秒撤单中下单时刻委托价离滚动 15 分钟 VWAP 1–2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VS_OH_B3_N1"
    factor_name = "滚动VWAP·小单·下单时刻离滚动VWAP1–2%·≤10秒撤单占比·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单≤10秒撤单中下单时刻委托价离滚动 15 分钟 VWAP 1–2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_woh3_c", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_woh3_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c"]), 1)


class L2c6RvVsOHB3N5(BaseFactor):
    """滚动VWAP·小单·下单时刻离滚动VWAP1–2%·≤10秒撤单占比·5日 — 小单≤10秒撤单中下单时刻委托价离滚动 15 分钟 VWAP 1–2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VS_OH_B3_N5"
    factor_name = "滚动VWAP·小单·下单时刻离滚动VWAP1–2%·≤10秒撤单占比·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单≤10秒撤单中下单时刻委托价离滚动 15 分钟 VWAP 1–2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_woh3_c", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_woh3_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c"]), 5)


class L2c6RvVsOHB3N10(BaseFactor):
    """滚动VWAP·小单·下单时刻离滚动VWAP1–2%·≤10秒撤单占比·10日 — 小单≤10秒撤单中下单时刻委托价离滚动 15 分钟 VWAP 1–2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VS_OH_B3_N10"
    factor_name = "滚动VWAP·小单·下单时刻离滚动VWAP1–2%·≤10秒撤单占比·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单≤10秒撤单中下单时刻委托价离滚动 15 分钟 VWAP 1–2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_woh3_c", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c", window=10),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_woh3_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c"]), 10)


class L2c6RvVsOHB4N1(BaseFactor):
    """滚动VWAP·小单·下单时刻离滚动VWAP>2%·≤10秒撤单占比·不平滑 — 小单≤10秒撤单中下单时刻委托价离滚动 15 分钟 VWAP >2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VS_OH_B4_N1"
    factor_name = "滚动VWAP·小单·下单时刻离滚动VWAP>2%·≤10秒撤单占比·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单≤10秒撤单中下单时刻委托价离滚动 15 分钟 VWAP >2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_woh4_c", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_woh4_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c"]), 1)


class L2c6RvVsOHB4N5(BaseFactor):
    """滚动VWAP·小单·下单时刻离滚动VWAP>2%·≤10秒撤单占比·5日 — 小单≤10秒撤单中下单时刻委托价离滚动 15 分钟 VWAP >2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VS_OH_B4_N5"
    factor_name = "滚动VWAP·小单·下单时刻离滚动VWAP>2%·≤10秒撤单占比·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单≤10秒撤单中下单时刻委托价离滚动 15 分钟 VWAP >2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_woh4_c", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_woh4_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c"]), 5)


class L2c6RvVsOHB4N10(BaseFactor):
    """滚动VWAP·小单·下单时刻离滚动VWAP>2%·≤10秒撤单占比·10日 — 小单≤10秒撤单中下单时刻委托价离滚动 15 分钟 VWAP >2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VS_OH_B4_N10"
    factor_name = "滚动VWAP·小单·下单时刻离滚动VWAP>2%·≤10秒撤单占比·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单≤10秒撤单中下单时刻委托价离滚动 15 分钟 VWAP >2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_woh4_c", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c", window=10),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_woh4_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c"]), 10)


class L2c6RvVsCAB0N1(BaseFactor):
    """滚动VWAP·小单·撤单时刻离滚动VWAP≤0.2%·全部撤单占比·不平滑 — 小单全部撤单中撤单时刻委托价离滚动 15 分钟 VWAP ≤0.2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VS_CA_B0_N1"
    factor_name = "滚动VWAP·小单·撤单时刻离滚动VWAP≤0.2%·全部撤单占比·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单全部撤单中撤单时刻委托价离滚动 15 分钟 VWAP ≤0.2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_wca0_c", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_wca0_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c"]), 1)


class L2c6RvVsCAB0N5(BaseFactor):
    """滚动VWAP·小单·撤单时刻离滚动VWAP≤0.2%·全部撤单占比·5日 — 小单全部撤单中撤单时刻委托价离滚动 15 分钟 VWAP ≤0.2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VS_CA_B0_N5"
    factor_name = "滚动VWAP·小单·撤单时刻离滚动VWAP≤0.2%·全部撤单占比·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单全部撤单中撤单时刻委托价离滚动 15 分钟 VWAP ≤0.2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_wca0_c", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_wca0_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c"]), 5)


class L2c6RvVsCAB0N10(BaseFactor):
    """滚动VWAP·小单·撤单时刻离滚动VWAP≤0.2%·全部撤单占比·10日 — 小单全部撤单中撤单时刻委托价离滚动 15 分钟 VWAP ≤0.2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VS_CA_B0_N10"
    factor_name = "滚动VWAP·小单·撤单时刻离滚动VWAP≤0.2%·全部撤单占比·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单全部撤单中撤单时刻委托价离滚动 15 分钟 VWAP ≤0.2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_wca0_c", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c", window=10),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_wca0_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c"]), 10)


class L2c6RvVsCAB1N1(BaseFactor):
    """滚动VWAP·小单·撤单时刻离滚动VWAP0.2–0.5%·全部撤单占比·不平滑 — 小单全部撤单中撤单时刻委托价离滚动 15 分钟 VWAP 0.2–0.5% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VS_CA_B1_N1"
    factor_name = "滚动VWAP·小单·撤单时刻离滚动VWAP0.2–0.5%·全部撤单占比·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单全部撤单中撤单时刻委托价离滚动 15 分钟 VWAP 0.2–0.5% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_wca1_c", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_wca1_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c"]), 1)


class L2c6RvVsCAB1N5(BaseFactor):
    """滚动VWAP·小单·撤单时刻离滚动VWAP0.2–0.5%·全部撤单占比·5日 — 小单全部撤单中撤单时刻委托价离滚动 15 分钟 VWAP 0.2–0.5% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VS_CA_B1_N5"
    factor_name = "滚动VWAP·小单·撤单时刻离滚动VWAP0.2–0.5%·全部撤单占比·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单全部撤单中撤单时刻委托价离滚动 15 分钟 VWAP 0.2–0.5% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_wca1_c", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_wca1_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c"]), 5)


class L2c6RvVsCAB1N10(BaseFactor):
    """滚动VWAP·小单·撤单时刻离滚动VWAP0.2–0.5%·全部撤单占比·10日 — 小单全部撤单中撤单时刻委托价离滚动 15 分钟 VWAP 0.2–0.5% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VS_CA_B1_N10"
    factor_name = "滚动VWAP·小单·撤单时刻离滚动VWAP0.2–0.5%·全部撤单占比·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单全部撤单中撤单时刻委托价离滚动 15 分钟 VWAP 0.2–0.5% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_wca1_c", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c", window=10),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_wca1_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c"]), 10)


class L2c6RvVsCAB2N1(BaseFactor):
    """滚动VWAP·小单·撤单时刻离滚动VWAP0.5–1%·全部撤单占比·不平滑 — 小单全部撤单中撤单时刻委托价离滚动 15 分钟 VWAP 0.5–1% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VS_CA_B2_N1"
    factor_name = "滚动VWAP·小单·撤单时刻离滚动VWAP0.5–1%·全部撤单占比·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单全部撤单中撤单时刻委托价离滚动 15 分钟 VWAP 0.5–1% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_wca2_c", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_wca2_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c"]), 1)


class L2c6RvVsCAB2N5(BaseFactor):
    """滚动VWAP·小单·撤单时刻离滚动VWAP0.5–1%·全部撤单占比·5日 — 小单全部撤单中撤单时刻委托价离滚动 15 分钟 VWAP 0.5–1% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VS_CA_B2_N5"
    factor_name = "滚动VWAP·小单·撤单时刻离滚动VWAP0.5–1%·全部撤单占比·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单全部撤单中撤单时刻委托价离滚动 15 分钟 VWAP 0.5–1% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_wca2_c", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_wca2_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c"]), 5)


class L2c6RvVsCAB2N10(BaseFactor):
    """滚动VWAP·小单·撤单时刻离滚动VWAP0.5–1%·全部撤单占比·10日 — 小单全部撤单中撤单时刻委托价离滚动 15 分钟 VWAP 0.5–1% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VS_CA_B2_N10"
    factor_name = "滚动VWAP·小单·撤单时刻离滚动VWAP0.5–1%·全部撤单占比·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单全部撤单中撤单时刻委托价离滚动 15 分钟 VWAP 0.5–1% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_wca2_c", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c", window=10),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_wca2_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c"]), 10)


class L2c6RvVsCAB3N1(BaseFactor):
    """滚动VWAP·小单·撤单时刻离滚动VWAP1–2%·全部撤单占比·不平滑 — 小单全部撤单中撤单时刻委托价离滚动 15 分钟 VWAP 1–2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VS_CA_B3_N1"
    factor_name = "滚动VWAP·小单·撤单时刻离滚动VWAP1–2%·全部撤单占比·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单全部撤单中撤单时刻委托价离滚动 15 分钟 VWAP 1–2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_wca3_c", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_wca3_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c"]), 1)


class L2c6RvVsCAB3N5(BaseFactor):
    """滚动VWAP·小单·撤单时刻离滚动VWAP1–2%·全部撤单占比·5日 — 小单全部撤单中撤单时刻委托价离滚动 15 分钟 VWAP 1–2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VS_CA_B3_N5"
    factor_name = "滚动VWAP·小单·撤单时刻离滚动VWAP1–2%·全部撤单占比·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单全部撤单中撤单时刻委托价离滚动 15 分钟 VWAP 1–2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_wca3_c", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_wca3_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c"]), 5)


class L2c6RvVsCAB3N10(BaseFactor):
    """滚动VWAP·小单·撤单时刻离滚动VWAP1–2%·全部撤单占比·10日 — 小单全部撤单中撤单时刻委托价离滚动 15 分钟 VWAP 1–2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VS_CA_B3_N10"
    factor_name = "滚动VWAP·小单·撤单时刻离滚动VWAP1–2%·全部撤单占比·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单全部撤单中撤单时刻委托价离滚动 15 分钟 VWAP 1–2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_wca3_c", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c", window=10),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_wca3_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c"]), 10)


class L2c6RvVsCAB4N1(BaseFactor):
    """滚动VWAP·小单·撤单时刻离滚动VWAP>2%·全部撤单占比·不平滑 — 小单全部撤单中撤单时刻委托价离滚动 15 分钟 VWAP >2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VS_CA_B4_N1"
    factor_name = "滚动VWAP·小单·撤单时刻离滚动VWAP>2%·全部撤单占比·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单全部撤单中撤单时刻委托价离滚动 15 分钟 VWAP >2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_wca4_c", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_wca4_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c"]), 1)


class L2c6RvVsCAB4N5(BaseFactor):
    """滚动VWAP·小单·撤单时刻离滚动VWAP>2%·全部撤单占比·5日 — 小单全部撤单中撤单时刻委托价离滚动 15 分钟 VWAP >2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VS_CA_B4_N5"
    factor_name = "滚动VWAP·小单·撤单时刻离滚动VWAP>2%·全部撤单占比·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单全部撤单中撤单时刻委托价离滚动 15 分钟 VWAP >2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_wca4_c", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_wca4_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c"]), 5)


class L2c6RvVsCAB4N10(BaseFactor):
    """滚动VWAP·小单·撤单时刻离滚动VWAP>2%·全部撤单占比·10日 — 小单全部撤单中撤单时刻委托价离滚动 15 分钟 VWAP >2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VS_CA_B4_N10"
    factor_name = "滚动VWAP·小单·撤单时刻离滚动VWAP>2%·全部撤单占比·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单全部撤单中撤单时刻委托价离滚动 15 分钟 VWAP >2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_wca4_c", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c", window=10),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_wca4_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c"]), 10)


class L2c6RvVsCHB0N1(BaseFactor):
    """滚动VWAP·小单·撤单时刻离滚动VWAP≤0.2%·≤10秒撤单占比·不平滑 — 小单≤10秒撤单中撤单时刻委托价离滚动 15 分钟 VWAP ≤0.2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VS_CH_B0_N1"
    factor_name = "滚动VWAP·小单·撤单时刻离滚动VWAP≤0.2%·≤10秒撤单占比·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单≤10秒撤单中撤单时刻委托价离滚动 15 分钟 VWAP ≤0.2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_wch0_c", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_wch0_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c"]), 1)


class L2c6RvVsCHB0N5(BaseFactor):
    """滚动VWAP·小单·撤单时刻离滚动VWAP≤0.2%·≤10秒撤单占比·5日 — 小单≤10秒撤单中撤单时刻委托价离滚动 15 分钟 VWAP ≤0.2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VS_CH_B0_N5"
    factor_name = "滚动VWAP·小单·撤单时刻离滚动VWAP≤0.2%·≤10秒撤单占比·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单≤10秒撤单中撤单时刻委托价离滚动 15 分钟 VWAP ≤0.2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_wch0_c", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_wch0_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c"]), 5)


class L2c6RvVsCHB0N10(BaseFactor):
    """滚动VWAP·小单·撤单时刻离滚动VWAP≤0.2%·≤10秒撤单占比·10日 — 小单≤10秒撤单中撤单时刻委托价离滚动 15 分钟 VWAP ≤0.2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VS_CH_B0_N10"
    factor_name = "滚动VWAP·小单·撤单时刻离滚动VWAP≤0.2%·≤10秒撤单占比·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单≤10秒撤单中撤单时刻委托价离滚动 15 分钟 VWAP ≤0.2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_wch0_c", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c", window=10),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_wch0_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c"]), 10)


class L2c6RvVsCHB1N1(BaseFactor):
    """滚动VWAP·小单·撤单时刻离滚动VWAP0.2–0.5%·≤10秒撤单占比·不平滑 — 小单≤10秒撤单中撤单时刻委托价离滚动 15 分钟 VWAP 0.2–0.5% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VS_CH_B1_N1"
    factor_name = "滚动VWAP·小单·撤单时刻离滚动VWAP0.2–0.5%·≤10秒撤单占比·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单≤10秒撤单中撤单时刻委托价离滚动 15 分钟 VWAP 0.2–0.5% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_wch1_c", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_wch1_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c"]), 1)


class L2c6RvVsCHB1N5(BaseFactor):
    """滚动VWAP·小单·撤单时刻离滚动VWAP0.2–0.5%·≤10秒撤单占比·5日 — 小单≤10秒撤单中撤单时刻委托价离滚动 15 分钟 VWAP 0.2–0.5% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VS_CH_B1_N5"
    factor_name = "滚动VWAP·小单·撤单时刻离滚动VWAP0.2–0.5%·≤10秒撤单占比·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单≤10秒撤单中撤单时刻委托价离滚动 15 分钟 VWAP 0.2–0.5% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_wch1_c", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_wch1_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c"]), 5)


class L2c6RvVsCHB1N10(BaseFactor):
    """滚动VWAP·小单·撤单时刻离滚动VWAP0.2–0.5%·≤10秒撤单占比·10日 — 小单≤10秒撤单中撤单时刻委托价离滚动 15 分钟 VWAP 0.2–0.5% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VS_CH_B1_N10"
    factor_name = "滚动VWAP·小单·撤单时刻离滚动VWAP0.2–0.5%·≤10秒撤单占比·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单≤10秒撤单中撤单时刻委托价离滚动 15 分钟 VWAP 0.2–0.5% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_wch1_c", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c", window=10),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_wch1_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c"]), 10)


class L2c6RvVsCHB2N1(BaseFactor):
    """滚动VWAP·小单·撤单时刻离滚动VWAP0.5–1%·≤10秒撤单占比·不平滑 — 小单≤10秒撤单中撤单时刻委托价离滚动 15 分钟 VWAP 0.5–1% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VS_CH_B2_N1"
    factor_name = "滚动VWAP·小单·撤单时刻离滚动VWAP0.5–1%·≤10秒撤单占比·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单≤10秒撤单中撤单时刻委托价离滚动 15 分钟 VWAP 0.5–1% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_wch2_c", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_wch2_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c"]), 1)


class L2c6RvVsCHB2N5(BaseFactor):
    """滚动VWAP·小单·撤单时刻离滚动VWAP0.5–1%·≤10秒撤单占比·5日 — 小单≤10秒撤单中撤单时刻委托价离滚动 15 分钟 VWAP 0.5–1% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VS_CH_B2_N5"
    factor_name = "滚动VWAP·小单·撤单时刻离滚动VWAP0.5–1%·≤10秒撤单占比·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单≤10秒撤单中撤单时刻委托价离滚动 15 分钟 VWAP 0.5–1% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_wch2_c", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_wch2_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c"]), 5)


class L2c6RvVsCHB2N10(BaseFactor):
    """滚动VWAP·小单·撤单时刻离滚动VWAP0.5–1%·≤10秒撤单占比·10日 — 小单≤10秒撤单中撤单时刻委托价离滚动 15 分钟 VWAP 0.5–1% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VS_CH_B2_N10"
    factor_name = "滚动VWAP·小单·撤单时刻离滚动VWAP0.5–1%·≤10秒撤单占比·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单≤10秒撤单中撤单时刻委托价离滚动 15 分钟 VWAP 0.5–1% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_wch2_c", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c", window=10),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_wch2_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c"]), 10)


class L2c6RvVsCHB3N1(BaseFactor):
    """滚动VWAP·小单·撤单时刻离滚动VWAP1–2%·≤10秒撤单占比·不平滑 — 小单≤10秒撤单中撤单时刻委托价离滚动 15 分钟 VWAP 1–2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VS_CH_B3_N1"
    factor_name = "滚动VWAP·小单·撤单时刻离滚动VWAP1–2%·≤10秒撤单占比·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单≤10秒撤单中撤单时刻委托价离滚动 15 分钟 VWAP 1–2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_wch3_c", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_wch3_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c"]), 1)


class L2c6RvVsCHB3N5(BaseFactor):
    """滚动VWAP·小单·撤单时刻离滚动VWAP1–2%·≤10秒撤单占比·5日 — 小单≤10秒撤单中撤单时刻委托价离滚动 15 分钟 VWAP 1–2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VS_CH_B3_N5"
    factor_name = "滚动VWAP·小单·撤单时刻离滚动VWAP1–2%·≤10秒撤单占比·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单≤10秒撤单中撤单时刻委托价离滚动 15 分钟 VWAP 1–2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_wch3_c", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_wch3_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c"]), 5)


class L2c6RvVsCHB3N10(BaseFactor):
    """滚动VWAP·小单·撤单时刻离滚动VWAP1–2%·≤10秒撤单占比·10日 — 小单≤10秒撤单中撤单时刻委托价离滚动 15 分钟 VWAP 1–2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VS_CH_B3_N10"
    factor_name = "滚动VWAP·小单·撤单时刻离滚动VWAP1–2%·≤10秒撤单占比·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单≤10秒撤单中撤单时刻委托价离滚动 15 分钟 VWAP 1–2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_wch3_c", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c", window=10),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_wch3_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c"]), 10)


class L2c6RvVsCHB4N1(BaseFactor):
    """滚动VWAP·小单·撤单时刻离滚动VWAP>2%·≤10秒撤单占比·不平滑 — 小单≤10秒撤单中撤单时刻委托价离滚动 15 分钟 VWAP >2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VS_CH_B4_N1"
    factor_name = "滚动VWAP·小单·撤单时刻离滚动VWAP>2%·≤10秒撤单占比·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单≤10秒撤单中撤单时刻委托价离滚动 15 分钟 VWAP >2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_wch4_c", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_wch4_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c"]), 1)


class L2c6RvVsCHB4N5(BaseFactor):
    """滚动VWAP·小单·撤单时刻离滚动VWAP>2%·≤10秒撤单占比·5日 — 小单≤10秒撤单中撤单时刻委托价离滚动 15 分钟 VWAP >2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VS_CH_B4_N5"
    factor_name = "滚动VWAP·小单·撤单时刻离滚动VWAP>2%·≤10秒撤单占比·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单≤10秒撤单中撤单时刻委托价离滚动 15 分钟 VWAP >2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_wch4_c", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_wch4_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c"]), 5)


class L2c6RvVsCHB4N10(BaseFactor):
    """滚动VWAP·小单·撤单时刻离滚动VWAP>2%·≤10秒撤单占比·10日 — 小单≤10秒撤单中撤单时刻委托价离滚动 15 分钟 VWAP >2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VS_CH_B4_N10"
    factor_name = "滚动VWAP·小单·撤单时刻离滚动VWAP>2%·≤10秒撤单占比·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单≤10秒撤单中撤单时刻委托价离滚动 15 分钟 VWAP >2% 的笔数 ÷ 全天小单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_wch4_c", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c", window=10),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_wch4_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vs_all_c"]), 10)


class L2c6RvVxOAB0N1(BaseFactor):
    """滚动VWAP·大单·下单时刻离滚动VWAP≤0.2%·全部撤单占比·不平滑 — 大单全部撤单中下单时刻委托价离滚动 15 分钟 VWAP ≤0.2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VX_OA_B0_N1"
    factor_name = "滚动VWAP·大单·下单时刻离滚动VWAP≤0.2%·全部撤单占比·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "大单全部撤单中下单时刻委托价离滚动 15 分钟 VWAP ≤0.2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_woa0_c", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_woa0_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c"]), 1)


class L2c6RvVxOAB0N5(BaseFactor):
    """滚动VWAP·大单·下单时刻离滚动VWAP≤0.2%·全部撤单占比·5日 — 大单全部撤单中下单时刻委托价离滚动 15 分钟 VWAP ≤0.2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VX_OA_B0_N5"
    factor_name = "滚动VWAP·大单·下单时刻离滚动VWAP≤0.2%·全部撤单占比·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "大单全部撤单中下单时刻委托价离滚动 15 分钟 VWAP ≤0.2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_woa0_c", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_woa0_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c"]), 5)


class L2c6RvVxOAB0N10(BaseFactor):
    """滚动VWAP·大单·下单时刻离滚动VWAP≤0.2%·全部撤单占比·10日 — 大单全部撤单中下单时刻委托价离滚动 15 分钟 VWAP ≤0.2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VX_OA_B0_N10"
    factor_name = "滚动VWAP·大单·下单时刻离滚动VWAP≤0.2%·全部撤单占比·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "大单全部撤单中下单时刻委托价离滚动 15 分钟 VWAP ≤0.2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_woa0_c", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c", window=10),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_woa0_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c"]), 10)


class L2c6RvVxOAB1N1(BaseFactor):
    """滚动VWAP·大单·下单时刻离滚动VWAP0.2–0.5%·全部撤单占比·不平滑 — 大单全部撤单中下单时刻委托价离滚动 15 分钟 VWAP 0.2–0.5% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VX_OA_B1_N1"
    factor_name = "滚动VWAP·大单·下单时刻离滚动VWAP0.2–0.5%·全部撤单占比·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "大单全部撤单中下单时刻委托价离滚动 15 分钟 VWAP 0.2–0.5% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_woa1_c", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_woa1_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c"]), 1)


class L2c6RvVxOAB1N5(BaseFactor):
    """滚动VWAP·大单·下单时刻离滚动VWAP0.2–0.5%·全部撤单占比·5日 — 大单全部撤单中下单时刻委托价离滚动 15 分钟 VWAP 0.2–0.5% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VX_OA_B1_N5"
    factor_name = "滚动VWAP·大单·下单时刻离滚动VWAP0.2–0.5%·全部撤单占比·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "大单全部撤单中下单时刻委托价离滚动 15 分钟 VWAP 0.2–0.5% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_woa1_c", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_woa1_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c"]), 5)


class L2c6RvVxOAB1N10(BaseFactor):
    """滚动VWAP·大单·下单时刻离滚动VWAP0.2–0.5%·全部撤单占比·10日 — 大单全部撤单中下单时刻委托价离滚动 15 分钟 VWAP 0.2–0.5% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VX_OA_B1_N10"
    factor_name = "滚动VWAP·大单·下单时刻离滚动VWAP0.2–0.5%·全部撤单占比·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "大单全部撤单中下单时刻委托价离滚动 15 分钟 VWAP 0.2–0.5% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_woa1_c", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c", window=10),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_woa1_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c"]), 10)


class L2c6RvVxOAB2N1(BaseFactor):
    """滚动VWAP·大单·下单时刻离滚动VWAP0.5–1%·全部撤单占比·不平滑 — 大单全部撤单中下单时刻委托价离滚动 15 分钟 VWAP 0.5–1% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VX_OA_B2_N1"
    factor_name = "滚动VWAP·大单·下单时刻离滚动VWAP0.5–1%·全部撤单占比·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "大单全部撤单中下单时刻委托价离滚动 15 分钟 VWAP 0.5–1% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_woa2_c", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_woa2_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c"]), 1)


class L2c6RvVxOAB2N5(BaseFactor):
    """滚动VWAP·大单·下单时刻离滚动VWAP0.5–1%·全部撤单占比·5日 — 大单全部撤单中下单时刻委托价离滚动 15 分钟 VWAP 0.5–1% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VX_OA_B2_N5"
    factor_name = "滚动VWAP·大单·下单时刻离滚动VWAP0.5–1%·全部撤单占比·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "大单全部撤单中下单时刻委托价离滚动 15 分钟 VWAP 0.5–1% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_woa2_c", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_woa2_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c"]), 5)


class L2c6RvVxOAB2N10(BaseFactor):
    """滚动VWAP·大单·下单时刻离滚动VWAP0.5–1%·全部撤单占比·10日 — 大单全部撤单中下单时刻委托价离滚动 15 分钟 VWAP 0.5–1% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VX_OA_B2_N10"
    factor_name = "滚动VWAP·大单·下单时刻离滚动VWAP0.5–1%·全部撤单占比·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "大单全部撤单中下单时刻委托价离滚动 15 分钟 VWAP 0.5–1% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_woa2_c", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c", window=10),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_woa2_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c"]), 10)


class L2c6RvVxOAB3N1(BaseFactor):
    """滚动VWAP·大单·下单时刻离滚动VWAP1–2%·全部撤单占比·不平滑 — 大单全部撤单中下单时刻委托价离滚动 15 分钟 VWAP 1–2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VX_OA_B3_N1"
    factor_name = "滚动VWAP·大单·下单时刻离滚动VWAP1–2%·全部撤单占比·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "大单全部撤单中下单时刻委托价离滚动 15 分钟 VWAP 1–2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_woa3_c", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_woa3_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c"]), 1)


class L2c6RvVxOAB3N5(BaseFactor):
    """滚动VWAP·大单·下单时刻离滚动VWAP1–2%·全部撤单占比·5日 — 大单全部撤单中下单时刻委托价离滚动 15 分钟 VWAP 1–2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VX_OA_B3_N5"
    factor_name = "滚动VWAP·大单·下单时刻离滚动VWAP1–2%·全部撤单占比·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "大单全部撤单中下单时刻委托价离滚动 15 分钟 VWAP 1–2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_woa3_c", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_woa3_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c"]), 5)


class L2c6RvVxOAB3N10(BaseFactor):
    """滚动VWAP·大单·下单时刻离滚动VWAP1–2%·全部撤单占比·10日 — 大单全部撤单中下单时刻委托价离滚动 15 分钟 VWAP 1–2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VX_OA_B3_N10"
    factor_name = "滚动VWAP·大单·下单时刻离滚动VWAP1–2%·全部撤单占比·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "大单全部撤单中下单时刻委托价离滚动 15 分钟 VWAP 1–2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_woa3_c", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c", window=10),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_woa3_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c"]), 10)


class L2c6RvVxOAB4N1(BaseFactor):
    """滚动VWAP·大单·下单时刻离滚动VWAP>2%·全部撤单占比·不平滑 — 大单全部撤单中下单时刻委托价离滚动 15 分钟 VWAP >2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VX_OA_B4_N1"
    factor_name = "滚动VWAP·大单·下单时刻离滚动VWAP>2%·全部撤单占比·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "大单全部撤单中下单时刻委托价离滚动 15 分钟 VWAP >2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_woa4_c", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_woa4_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c"]), 1)


class L2c6RvVxOAB4N5(BaseFactor):
    """滚动VWAP·大单·下单时刻离滚动VWAP>2%·全部撤单占比·5日 — 大单全部撤单中下单时刻委托价离滚动 15 分钟 VWAP >2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VX_OA_B4_N5"
    factor_name = "滚动VWAP·大单·下单时刻离滚动VWAP>2%·全部撤单占比·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "大单全部撤单中下单时刻委托价离滚动 15 分钟 VWAP >2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_woa4_c", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_woa4_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c"]), 5)


class L2c6RvVxOAB4N10(BaseFactor):
    """滚动VWAP·大单·下单时刻离滚动VWAP>2%·全部撤单占比·10日 — 大单全部撤单中下单时刻委托价离滚动 15 分钟 VWAP >2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VX_OA_B4_N10"
    factor_name = "滚动VWAP·大单·下单时刻离滚动VWAP>2%·全部撤单占比·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "大单全部撤单中下单时刻委托价离滚动 15 分钟 VWAP >2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_woa4_c", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c", window=10),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_woa4_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c"]), 10)


class L2c6RvVxOHB0N1(BaseFactor):
    """滚动VWAP·大单·下单时刻离滚动VWAP≤0.2%·≤10秒撤单占比·不平滑 — 大单≤10秒撤单中下单时刻委托价离滚动 15 分钟 VWAP ≤0.2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VX_OH_B0_N1"
    factor_name = "滚动VWAP·大单·下单时刻离滚动VWAP≤0.2%·≤10秒撤单占比·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "大单≤10秒撤单中下单时刻委托价离滚动 15 分钟 VWAP ≤0.2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_woh0_c", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_woh0_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c"]), 1)


class L2c6RvVxOHB0N5(BaseFactor):
    """滚动VWAP·大单·下单时刻离滚动VWAP≤0.2%·≤10秒撤单占比·5日 — 大单≤10秒撤单中下单时刻委托价离滚动 15 分钟 VWAP ≤0.2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VX_OH_B0_N5"
    factor_name = "滚动VWAP·大单·下单时刻离滚动VWAP≤0.2%·≤10秒撤单占比·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "大单≤10秒撤单中下单时刻委托价离滚动 15 分钟 VWAP ≤0.2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_woh0_c", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_woh0_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c"]), 5)


class L2c6RvVxOHB0N10(BaseFactor):
    """滚动VWAP·大单·下单时刻离滚动VWAP≤0.2%·≤10秒撤单占比·10日 — 大单≤10秒撤单中下单时刻委托价离滚动 15 分钟 VWAP ≤0.2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VX_OH_B0_N10"
    factor_name = "滚动VWAP·大单·下单时刻离滚动VWAP≤0.2%·≤10秒撤单占比·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "大单≤10秒撤单中下单时刻委托价离滚动 15 分钟 VWAP ≤0.2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_woh0_c", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c", window=10),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_woh0_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c"]), 10)


class L2c6RvVxOHB1N1(BaseFactor):
    """滚动VWAP·大单·下单时刻离滚动VWAP0.2–0.5%·≤10秒撤单占比·不平滑 — 大单≤10秒撤单中下单时刻委托价离滚动 15 分钟 VWAP 0.2–0.5% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VX_OH_B1_N1"
    factor_name = "滚动VWAP·大单·下单时刻离滚动VWAP0.2–0.5%·≤10秒撤单占比·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "大单≤10秒撤单中下单时刻委托价离滚动 15 分钟 VWAP 0.2–0.5% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_woh1_c", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_woh1_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c"]), 1)


class L2c6RvVxOHB1N5(BaseFactor):
    """滚动VWAP·大单·下单时刻离滚动VWAP0.2–0.5%·≤10秒撤单占比·5日 — 大单≤10秒撤单中下单时刻委托价离滚动 15 分钟 VWAP 0.2–0.5% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VX_OH_B1_N5"
    factor_name = "滚动VWAP·大单·下单时刻离滚动VWAP0.2–0.5%·≤10秒撤单占比·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "大单≤10秒撤单中下单时刻委托价离滚动 15 分钟 VWAP 0.2–0.5% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_woh1_c", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_woh1_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c"]), 5)


class L2c6RvVxOHB1N10(BaseFactor):
    """滚动VWAP·大单·下单时刻离滚动VWAP0.2–0.5%·≤10秒撤单占比·10日 — 大单≤10秒撤单中下单时刻委托价离滚动 15 分钟 VWAP 0.2–0.5% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VX_OH_B1_N10"
    factor_name = "滚动VWAP·大单·下单时刻离滚动VWAP0.2–0.5%·≤10秒撤单占比·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "大单≤10秒撤单中下单时刻委托价离滚动 15 分钟 VWAP 0.2–0.5% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_woh1_c", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c", window=10),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_woh1_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c"]), 10)


class L2c6RvVxOHB2N1(BaseFactor):
    """滚动VWAP·大单·下单时刻离滚动VWAP0.5–1%·≤10秒撤单占比·不平滑 — 大单≤10秒撤单中下单时刻委托价离滚动 15 分钟 VWAP 0.5–1% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VX_OH_B2_N1"
    factor_name = "滚动VWAP·大单·下单时刻离滚动VWAP0.5–1%·≤10秒撤单占比·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "大单≤10秒撤单中下单时刻委托价离滚动 15 分钟 VWAP 0.5–1% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_woh2_c", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_woh2_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c"]), 1)


class L2c6RvVxOHB2N5(BaseFactor):
    """滚动VWAP·大单·下单时刻离滚动VWAP0.5–1%·≤10秒撤单占比·5日 — 大单≤10秒撤单中下单时刻委托价离滚动 15 分钟 VWAP 0.5–1% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VX_OH_B2_N5"
    factor_name = "滚动VWAP·大单·下单时刻离滚动VWAP0.5–1%·≤10秒撤单占比·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "大单≤10秒撤单中下单时刻委托价离滚动 15 分钟 VWAP 0.5–1% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_woh2_c", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_woh2_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c"]), 5)


class L2c6RvVxOHB2N10(BaseFactor):
    """滚动VWAP·大单·下单时刻离滚动VWAP0.5–1%·≤10秒撤单占比·10日 — 大单≤10秒撤单中下单时刻委托价离滚动 15 分钟 VWAP 0.5–1% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VX_OH_B2_N10"
    factor_name = "滚动VWAP·大单·下单时刻离滚动VWAP0.5–1%·≤10秒撤单占比·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "大单≤10秒撤单中下单时刻委托价离滚动 15 分钟 VWAP 0.5–1% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_woh2_c", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c", window=10),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_woh2_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c"]), 10)


class L2c6RvVxOHB3N1(BaseFactor):
    """滚动VWAP·大单·下单时刻离滚动VWAP1–2%·≤10秒撤单占比·不平滑 — 大单≤10秒撤单中下单时刻委托价离滚动 15 分钟 VWAP 1–2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VX_OH_B3_N1"
    factor_name = "滚动VWAP·大单·下单时刻离滚动VWAP1–2%·≤10秒撤单占比·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "大单≤10秒撤单中下单时刻委托价离滚动 15 分钟 VWAP 1–2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_woh3_c", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_woh3_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c"]), 1)


class L2c6RvVxOHB3N5(BaseFactor):
    """滚动VWAP·大单·下单时刻离滚动VWAP1–2%·≤10秒撤单占比·5日 — 大单≤10秒撤单中下单时刻委托价离滚动 15 分钟 VWAP 1–2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VX_OH_B3_N5"
    factor_name = "滚动VWAP·大单·下单时刻离滚动VWAP1–2%·≤10秒撤单占比·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "大单≤10秒撤单中下单时刻委托价离滚动 15 分钟 VWAP 1–2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_woh3_c", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_woh3_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c"]), 5)


class L2c6RvVxOHB3N10(BaseFactor):
    """滚动VWAP·大单·下单时刻离滚动VWAP1–2%·≤10秒撤单占比·10日 — 大单≤10秒撤单中下单时刻委托价离滚动 15 分钟 VWAP 1–2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VX_OH_B3_N10"
    factor_name = "滚动VWAP·大单·下单时刻离滚动VWAP1–2%·≤10秒撤单占比·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "大单≤10秒撤单中下单时刻委托价离滚动 15 分钟 VWAP 1–2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_woh3_c", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c", window=10),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_woh3_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c"]), 10)


class L2c6RvVxOHB4N1(BaseFactor):
    """滚动VWAP·大单·下单时刻离滚动VWAP>2%·≤10秒撤单占比·不平滑 — 大单≤10秒撤单中下单时刻委托价离滚动 15 分钟 VWAP >2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VX_OH_B4_N1"
    factor_name = "滚动VWAP·大单·下单时刻离滚动VWAP>2%·≤10秒撤单占比·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "大单≤10秒撤单中下单时刻委托价离滚动 15 分钟 VWAP >2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_woh4_c", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_woh4_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c"]), 1)


class L2c6RvVxOHB4N5(BaseFactor):
    """滚动VWAP·大单·下单时刻离滚动VWAP>2%·≤10秒撤单占比·5日 — 大单≤10秒撤单中下单时刻委托价离滚动 15 分钟 VWAP >2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VX_OH_B4_N5"
    factor_name = "滚动VWAP·大单·下单时刻离滚动VWAP>2%·≤10秒撤单占比·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "大单≤10秒撤单中下单时刻委托价离滚动 15 分钟 VWAP >2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_woh4_c", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_woh4_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c"]), 5)


class L2c6RvVxOHB4N10(BaseFactor):
    """滚动VWAP·大单·下单时刻离滚动VWAP>2%·≤10秒撤单占比·10日 — 大单≤10秒撤单中下单时刻委托价离滚动 15 分钟 VWAP >2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VX_OH_B4_N10"
    factor_name = "滚动VWAP·大单·下单时刻离滚动VWAP>2%·≤10秒撤单占比·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "大单≤10秒撤单中下单时刻委托价离滚动 15 分钟 VWAP >2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_woh4_c", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c", window=10),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_woh4_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c"]), 10)


class L2c6RvVxCAB0N1(BaseFactor):
    """滚动VWAP·大单·撤单时刻离滚动VWAP≤0.2%·全部撤单占比·不平滑 — 大单全部撤单中撤单时刻委托价离滚动 15 分钟 VWAP ≤0.2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VX_CA_B0_N1"
    factor_name = "滚动VWAP·大单·撤单时刻离滚动VWAP≤0.2%·全部撤单占比·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "大单全部撤单中撤单时刻委托价离滚动 15 分钟 VWAP ≤0.2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_wca0_c", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_wca0_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c"]), 1)


class L2c6RvVxCAB0N5(BaseFactor):
    """滚动VWAP·大单·撤单时刻离滚动VWAP≤0.2%·全部撤单占比·5日 — 大单全部撤单中撤单时刻委托价离滚动 15 分钟 VWAP ≤0.2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VX_CA_B0_N5"
    factor_name = "滚动VWAP·大单·撤单时刻离滚动VWAP≤0.2%·全部撤单占比·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "大单全部撤单中撤单时刻委托价离滚动 15 分钟 VWAP ≤0.2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_wca0_c", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_wca0_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c"]), 5)


class L2c6RvVxCAB0N10(BaseFactor):
    """滚动VWAP·大单·撤单时刻离滚动VWAP≤0.2%·全部撤单占比·10日 — 大单全部撤单中撤单时刻委托价离滚动 15 分钟 VWAP ≤0.2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VX_CA_B0_N10"
    factor_name = "滚动VWAP·大单·撤单时刻离滚动VWAP≤0.2%·全部撤单占比·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "大单全部撤单中撤单时刻委托价离滚动 15 分钟 VWAP ≤0.2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_wca0_c", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c", window=10),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_wca0_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c"]), 10)


class L2c6RvVxCAB1N1(BaseFactor):
    """滚动VWAP·大单·撤单时刻离滚动VWAP0.2–0.5%·全部撤单占比·不平滑 — 大单全部撤单中撤单时刻委托价离滚动 15 分钟 VWAP 0.2–0.5% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VX_CA_B1_N1"
    factor_name = "滚动VWAP·大单·撤单时刻离滚动VWAP0.2–0.5%·全部撤单占比·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "大单全部撤单中撤单时刻委托价离滚动 15 分钟 VWAP 0.2–0.5% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_wca1_c", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_wca1_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c"]), 1)


class L2c6RvVxCAB1N5(BaseFactor):
    """滚动VWAP·大单·撤单时刻离滚动VWAP0.2–0.5%·全部撤单占比·5日 — 大单全部撤单中撤单时刻委托价离滚动 15 分钟 VWAP 0.2–0.5% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VX_CA_B1_N5"
    factor_name = "滚动VWAP·大单·撤单时刻离滚动VWAP0.2–0.5%·全部撤单占比·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "大单全部撤单中撤单时刻委托价离滚动 15 分钟 VWAP 0.2–0.5% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_wca1_c", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_wca1_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c"]), 5)


class L2c6RvVxCAB1N10(BaseFactor):
    """滚动VWAP·大单·撤单时刻离滚动VWAP0.2–0.5%·全部撤单占比·10日 — 大单全部撤单中撤单时刻委托价离滚动 15 分钟 VWAP 0.2–0.5% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VX_CA_B1_N10"
    factor_name = "滚动VWAP·大单·撤单时刻离滚动VWAP0.2–0.5%·全部撤单占比·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "大单全部撤单中撤单时刻委托价离滚动 15 分钟 VWAP 0.2–0.5% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_wca1_c", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c", window=10),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_wca1_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c"]), 10)


class L2c6RvVxCAB2N1(BaseFactor):
    """滚动VWAP·大单·撤单时刻离滚动VWAP0.5–1%·全部撤单占比·不平滑 — 大单全部撤单中撤单时刻委托价离滚动 15 分钟 VWAP 0.5–1% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VX_CA_B2_N1"
    factor_name = "滚动VWAP·大单·撤单时刻离滚动VWAP0.5–1%·全部撤单占比·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "大单全部撤单中撤单时刻委托价离滚动 15 分钟 VWAP 0.5–1% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_wca2_c", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_wca2_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c"]), 1)


class L2c6RvVxCAB2N5(BaseFactor):
    """滚动VWAP·大单·撤单时刻离滚动VWAP0.5–1%·全部撤单占比·5日 — 大单全部撤单中撤单时刻委托价离滚动 15 分钟 VWAP 0.5–1% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VX_CA_B2_N5"
    factor_name = "滚动VWAP·大单·撤单时刻离滚动VWAP0.5–1%·全部撤单占比·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "大单全部撤单中撤单时刻委托价离滚动 15 分钟 VWAP 0.5–1% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_wca2_c", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_wca2_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c"]), 5)


class L2c6RvVxCAB2N10(BaseFactor):
    """滚动VWAP·大单·撤单时刻离滚动VWAP0.5–1%·全部撤单占比·10日 — 大单全部撤单中撤单时刻委托价离滚动 15 分钟 VWAP 0.5–1% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VX_CA_B2_N10"
    factor_name = "滚动VWAP·大单·撤单时刻离滚动VWAP0.5–1%·全部撤单占比·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "大单全部撤单中撤单时刻委托价离滚动 15 分钟 VWAP 0.5–1% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_wca2_c", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c", window=10),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_wca2_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c"]), 10)


class L2c6RvVxCAB3N1(BaseFactor):
    """滚动VWAP·大单·撤单时刻离滚动VWAP1–2%·全部撤单占比·不平滑 — 大单全部撤单中撤单时刻委托价离滚动 15 分钟 VWAP 1–2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VX_CA_B3_N1"
    factor_name = "滚动VWAP·大单·撤单时刻离滚动VWAP1–2%·全部撤单占比·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "大单全部撤单中撤单时刻委托价离滚动 15 分钟 VWAP 1–2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_wca3_c", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_wca3_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c"]), 1)


class L2c6RvVxCAB3N5(BaseFactor):
    """滚动VWAP·大单·撤单时刻离滚动VWAP1–2%·全部撤单占比·5日 — 大单全部撤单中撤单时刻委托价离滚动 15 分钟 VWAP 1–2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VX_CA_B3_N5"
    factor_name = "滚动VWAP·大单·撤单时刻离滚动VWAP1–2%·全部撤单占比·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "大单全部撤单中撤单时刻委托价离滚动 15 分钟 VWAP 1–2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_wca3_c", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_wca3_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c"]), 5)


class L2c6RvVxCAB3N10(BaseFactor):
    """滚动VWAP·大单·撤单时刻离滚动VWAP1–2%·全部撤单占比·10日 — 大单全部撤单中撤单时刻委托价离滚动 15 分钟 VWAP 1–2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VX_CA_B3_N10"
    factor_name = "滚动VWAP·大单·撤单时刻离滚动VWAP1–2%·全部撤单占比·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "大单全部撤单中撤单时刻委托价离滚动 15 分钟 VWAP 1–2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_wca3_c", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c", window=10),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_wca3_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c"]), 10)


class L2c6RvVxCAB4N1(BaseFactor):
    """滚动VWAP·大单·撤单时刻离滚动VWAP>2%·全部撤单占比·不平滑 — 大单全部撤单中撤单时刻委托价离滚动 15 分钟 VWAP >2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VX_CA_B4_N1"
    factor_name = "滚动VWAP·大单·撤单时刻离滚动VWAP>2%·全部撤单占比·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "大单全部撤单中撤单时刻委托价离滚动 15 分钟 VWAP >2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_wca4_c", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_wca4_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c"]), 1)


class L2c6RvVxCAB4N5(BaseFactor):
    """滚动VWAP·大单·撤单时刻离滚动VWAP>2%·全部撤单占比·5日 — 大单全部撤单中撤单时刻委托价离滚动 15 分钟 VWAP >2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VX_CA_B4_N5"
    factor_name = "滚动VWAP·大单·撤单时刻离滚动VWAP>2%·全部撤单占比·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "大单全部撤单中撤单时刻委托价离滚动 15 分钟 VWAP >2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_wca4_c", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_wca4_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c"]), 5)


class L2c6RvVxCAB4N10(BaseFactor):
    """滚动VWAP·大单·撤单时刻离滚动VWAP>2%·全部撤单占比·10日 — 大单全部撤单中撤单时刻委托价离滚动 15 分钟 VWAP >2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VX_CA_B4_N10"
    factor_name = "滚动VWAP·大单·撤单时刻离滚动VWAP>2%·全部撤单占比·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "大单全部撤单中撤单时刻委托价离滚动 15 分钟 VWAP >2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_wca4_c", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c", window=10),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_wca4_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c"]), 10)


class L2c6RvVxCHB0N1(BaseFactor):
    """滚动VWAP·大单·撤单时刻离滚动VWAP≤0.2%·≤10秒撤单占比·不平滑 — 大单≤10秒撤单中撤单时刻委托价离滚动 15 分钟 VWAP ≤0.2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VX_CH_B0_N1"
    factor_name = "滚动VWAP·大单·撤单时刻离滚动VWAP≤0.2%·≤10秒撤单占比·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "大单≤10秒撤单中撤单时刻委托价离滚动 15 分钟 VWAP ≤0.2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_wch0_c", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_wch0_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c"]), 1)


class L2c6RvVxCHB0N5(BaseFactor):
    """滚动VWAP·大单·撤单时刻离滚动VWAP≤0.2%·≤10秒撤单占比·5日 — 大单≤10秒撤单中撤单时刻委托价离滚动 15 分钟 VWAP ≤0.2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VX_CH_B0_N5"
    factor_name = "滚动VWAP·大单·撤单时刻离滚动VWAP≤0.2%·≤10秒撤单占比·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "大单≤10秒撤单中撤单时刻委托价离滚动 15 分钟 VWAP ≤0.2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_wch0_c", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_wch0_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c"]), 5)


class L2c6RvVxCHB0N10(BaseFactor):
    """滚动VWAP·大单·撤单时刻离滚动VWAP≤0.2%·≤10秒撤单占比·10日 — 大单≤10秒撤单中撤单时刻委托价离滚动 15 分钟 VWAP ≤0.2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VX_CH_B0_N10"
    factor_name = "滚动VWAP·大单·撤单时刻离滚动VWAP≤0.2%·≤10秒撤单占比·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "大单≤10秒撤单中撤单时刻委托价离滚动 15 分钟 VWAP ≤0.2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_wch0_c", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c", window=10),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_wch0_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c"]), 10)


class L2c6RvVxCHB1N1(BaseFactor):
    """滚动VWAP·大单·撤单时刻离滚动VWAP0.2–0.5%·≤10秒撤单占比·不平滑 — 大单≤10秒撤单中撤单时刻委托价离滚动 15 分钟 VWAP 0.2–0.5% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VX_CH_B1_N1"
    factor_name = "滚动VWAP·大单·撤单时刻离滚动VWAP0.2–0.5%·≤10秒撤单占比·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "大单≤10秒撤单中撤单时刻委托价离滚动 15 分钟 VWAP 0.2–0.5% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_wch1_c", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_wch1_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c"]), 1)


class L2c6RvVxCHB1N5(BaseFactor):
    """滚动VWAP·大单·撤单时刻离滚动VWAP0.2–0.5%·≤10秒撤单占比·5日 — 大单≤10秒撤单中撤单时刻委托价离滚动 15 分钟 VWAP 0.2–0.5% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VX_CH_B1_N5"
    factor_name = "滚动VWAP·大单·撤单时刻离滚动VWAP0.2–0.5%·≤10秒撤单占比·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "大单≤10秒撤单中撤单时刻委托价离滚动 15 分钟 VWAP 0.2–0.5% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_wch1_c", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_wch1_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c"]), 5)


class L2c6RvVxCHB1N10(BaseFactor):
    """滚动VWAP·大单·撤单时刻离滚动VWAP0.2–0.5%·≤10秒撤单占比·10日 — 大单≤10秒撤单中撤单时刻委托价离滚动 15 分钟 VWAP 0.2–0.5% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VX_CH_B1_N10"
    factor_name = "滚动VWAP·大单·撤单时刻离滚动VWAP0.2–0.5%·≤10秒撤单占比·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "大单≤10秒撤单中撤单时刻委托价离滚动 15 分钟 VWAP 0.2–0.5% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_wch1_c", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c", window=10),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_wch1_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c"]), 10)


class L2c6RvVxCHB2N1(BaseFactor):
    """滚动VWAP·大单·撤单时刻离滚动VWAP0.5–1%·≤10秒撤单占比·不平滑 — 大单≤10秒撤单中撤单时刻委托价离滚动 15 分钟 VWAP 0.5–1% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VX_CH_B2_N1"
    factor_name = "滚动VWAP·大单·撤单时刻离滚动VWAP0.5–1%·≤10秒撤单占比·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "大单≤10秒撤单中撤单时刻委托价离滚动 15 分钟 VWAP 0.5–1% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_wch2_c", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_wch2_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c"]), 1)


class L2c6RvVxCHB2N5(BaseFactor):
    """滚动VWAP·大单·撤单时刻离滚动VWAP0.5–1%·≤10秒撤单占比·5日 — 大单≤10秒撤单中撤单时刻委托价离滚动 15 分钟 VWAP 0.5–1% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VX_CH_B2_N5"
    factor_name = "滚动VWAP·大单·撤单时刻离滚动VWAP0.5–1%·≤10秒撤单占比·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "大单≤10秒撤单中撤单时刻委托价离滚动 15 分钟 VWAP 0.5–1% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_wch2_c", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_wch2_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c"]), 5)


class L2c6RvVxCHB2N10(BaseFactor):
    """滚动VWAP·大单·撤单时刻离滚动VWAP0.5–1%·≤10秒撤单占比·10日 — 大单≤10秒撤单中撤单时刻委托价离滚动 15 分钟 VWAP 0.5–1% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VX_CH_B2_N10"
    factor_name = "滚动VWAP·大单·撤单时刻离滚动VWAP0.5–1%·≤10秒撤单占比·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "大单≤10秒撤单中撤单时刻委托价离滚动 15 分钟 VWAP 0.5–1% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_wch2_c", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c", window=10),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_wch2_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c"]), 10)


class L2c6RvVxCHB3N1(BaseFactor):
    """滚动VWAP·大单·撤单时刻离滚动VWAP1–2%·≤10秒撤单占比·不平滑 — 大单≤10秒撤单中撤单时刻委托价离滚动 15 分钟 VWAP 1–2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VX_CH_B3_N1"
    factor_name = "滚动VWAP·大单·撤单时刻离滚动VWAP1–2%·≤10秒撤单占比·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "大单≤10秒撤单中撤单时刻委托价离滚动 15 分钟 VWAP 1–2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_wch3_c", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_wch3_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c"]), 1)


class L2c6RvVxCHB3N5(BaseFactor):
    """滚动VWAP·大单·撤单时刻离滚动VWAP1–2%·≤10秒撤单占比·5日 — 大单≤10秒撤单中撤单时刻委托价离滚动 15 分钟 VWAP 1–2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VX_CH_B3_N5"
    factor_name = "滚动VWAP·大单·撤单时刻离滚动VWAP1–2%·≤10秒撤单占比·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "大单≤10秒撤单中撤单时刻委托价离滚动 15 分钟 VWAP 1–2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_wch3_c", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_wch3_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c"]), 5)


class L2c6RvVxCHB3N10(BaseFactor):
    """滚动VWAP·大单·撤单时刻离滚动VWAP1–2%·≤10秒撤单占比·10日 — 大单≤10秒撤单中撤单时刻委托价离滚动 15 分钟 VWAP 1–2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VX_CH_B3_N10"
    factor_name = "滚动VWAP·大单·撤单时刻离滚动VWAP1–2%·≤10秒撤单占比·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "大单≤10秒撤单中撤单时刻委托价离滚动 15 分钟 VWAP 1–2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_wch3_c", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c", window=10),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_wch3_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c"]), 10)


class L2c6RvVxCHB4N1(BaseFactor):
    """滚动VWAP·大单·撤单时刻离滚动VWAP>2%·≤10秒撤单占比·不平滑 — 大单≤10秒撤单中撤单时刻委托价离滚动 15 分钟 VWAP >2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VX_CH_B4_N1"
    factor_name = "滚动VWAP·大单·撤单时刻离滚动VWAP>2%·≤10秒撤单占比·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "大单≤10秒撤单中撤单时刻委托价离滚动 15 分钟 VWAP >2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 当日值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_wch4_c", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_wch4_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c"]), 1)


class L2c6RvVxCHB4N5(BaseFactor):
    """滚动VWAP·大单·撤单时刻离滚动VWAP>2%·≤10秒撤单占比·5日 — 大单≤10秒撤单中撤单时刻委托价离滚动 15 分钟 VWAP >2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VX_CH_B4_N5"
    factor_name = "滚动VWAP·大单·撤单时刻离滚动VWAP>2%·≤10秒撤单占比·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "大单≤10秒撤单中撤单时刻委托价离滚动 15 分钟 VWAP >2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_wch4_c", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_wch4_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c"]), 5)


class L2c6RvVxCHB4N10(BaseFactor):
    """滚动VWAP·大单·撤单时刻离滚动VWAP>2%·≤10秒撤单占比·10日 — 大单≤10秒撤单中撤单时刻委托价离滚动 15 分钟 VWAP >2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"""

    factor_code = "L2C6_RV_VX_CH_B4_N10"
    factor_name = "滚动VWAP·大单·撤单时刻离滚动VWAP>2%·≤10秒撤单占比·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "大单≤10秒撤单中撤单时刻委托价离滚动 15 分钟 VWAP >2% 的笔数 ÷ 全天大单全部撤单笔数, 逐日比值后 10 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_wch4_c", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c", window=10),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_wch4_c"], data["ugreen_cn_eq_stock_l2cancel_1d_vr_day_vx_all_c"]), 10)
