"""撤单研究 · 贴市与市价波动 × 小单因子 (SPEC 实验 E25, 2026-10-14)

用户: 「将贴市比例和市价波动因素与小单因子相结合, 看能否挖掘更好的因子」; 波动阈值 >0.5% 与 >1% 两档都做, 比例型与条件化两类都做。
口径: 小单 = 委托金额 <4 万 (含占位价委托, 同正式因子); 存活不限; 时段按下单时刻 (开盘 9:30–10:00 / 尾盘 14:30–15:00)。
  贴市 = 委托价离下单所在分钟的成交均价 ≤0.1%; 波动 = 下单前近 5 分钟股价涨跌幅绝对值 (>0.5% / >1%); 平静 = ≤0.5%。
  09:31 前下单 (没有已收盘分钟线) 与占位价委托不进贴市 / 非贴市; 09:31 前下单不进平静 / 波动。
数据: matrix `ugreen_cn_eq_stock_l2cancel_1d_mk_{子人群}_{量}` (vwdir 贴市 × 涨跌族, matrix/ugreen/l2_cancel_vwdir.py)。
因子 (均为逐日比值后 5 日均):
  比例型      L2C7_TINY_{NEAR,MV05,MV10}_SHARE_N5   子人群撤单笔数 ÷ 小单撤单笔数
  条件化 ①    L2C7_{子人群}_AVGAMT_N5               子人群的单笔委托额 = 被撤委托金额 ÷ 撤单笔数 (正式因子 ① 限定在子人群里)
  条件化 ②    L2C7_{子人群}_DIFF_OC_N5              (子人群开盘撤单笔数 − 尾盘撤单笔数) ÷ 子人群全天撤单笔数 (正式因子 ② 限定在子人群里)
  对照        L2C7_ALL_* = 正式因子 L2C3_TINY_ALL_AVGAMT_N5 / L2C3_DIFF_OC_TINY_N5 用本表重算
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from quant_core.factor import BaseFactor, Dependency, STANDARDIZE_ZSCORE


def _window_mean(df: pd.DataFrame, n: int) -> pd.Series:
    """过去 n 个 bar 的均值; 不足 n 个 bar 或窗口内有缺失 → NaN (同正式因子)。"""
    if df is None or len(df) < n:
        return pd.Series(np.nan, index=(df.columns if df is not None else []))
    return df.iloc[-n:].mean(axis=0, skipna=False)


def _safe_ratio(num: pd.DataFrame, den: pd.DataFrame) -> pd.DataFrame:
    """比例口径: 分母为 0 的标的当日置 NaN (同正式因子)。"""
    d = den.reindex(columns=num.columns)
    return num.where(d > 0) / d.where(d > 0)


_MX = "ugreen_cn_eq_stock_l2cancel_1d_mk_{}"


def _m(data: dict, key: str) -> pd.DataFrame:
    return data[_MX.format(key)]


class L2c7TinyNearShareN5(BaseFactor):
    """比例·小单贴市撤单占小单撤单·5日 — 小单撤单中贴市 (委托价离下单所在分钟成交均价 ≤0.1%)的笔数 ÷ 小单全部撤单笔数, 逐日比值后 5 日均值。"""

    factor_code = "L2C7_TINY_NEAR_SHARE_N5"
    factor_name = "比例·小单贴市撤单占小单撤单·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单撤单中贴市 (委托价离下单所在分钟成交均价 ≤0.1%)的笔数 ÷ 小单全部撤单笔数, 逐日比值后 5 日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_mk_near_day_c", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_mk_all_day_c", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_m(data, "near_day_c"), _m(data, "all_day_c")), 5)


class L2c7TinyMv05ShareN5(BaseFactor):
    """比例·小单波动>0.5%撤单占小单撤单·5日 — 小单撤单中波动 (下单前近 5 分钟涨跌 >0.5%)的笔数 ÷ 小单全部撤单笔数, 逐日比值后 5 日均值。"""

    factor_code = "L2C7_TINY_MV05_SHARE_N5"
    factor_name = "比例·小单波动>0.5%撤单占小单撤单·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单撤单中波动 (下单前近 5 分钟涨跌 >0.5%)的笔数 ÷ 小单全部撤单笔数, 逐日比值后 5 日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_mk_mv05_day_c", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_mk_all_day_c", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_m(data, "mv05_day_c"), _m(data, "all_day_c")), 5)


class L2c7TinyMv10ShareN5(BaseFactor):
    """比例·小单波动>1%撤单占小单撤单·5日 — 小单撤单中大幅波动 (下单前近 5 分钟涨跌 >1%)的笔数 ÷ 小单全部撤单笔数, 逐日比值后 5 日均值。"""

    factor_code = "L2C7_TINY_MV10_SHARE_N5"
    factor_name = "比例·小单波动>1%撤单占小单撤单·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单撤单中大幅波动 (下单前近 5 分钟涨跌 >1%)的笔数 ÷ 小单全部撤单笔数, 逐日比值后 5 日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_mk_mv10_day_c", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_mk_all_day_c", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_m(data, "mv10_day_c"), _m(data, "all_day_c")), 5)


class L2c7NearAvgamtN5(BaseFactor):
    """条件·小单单笔委托额·贴市·5日 — 贴市 (委托价离下单所在分钟成交均价 ≤0.1%)的小单撤单: 被撤委托金额 ÷ 撤单笔数, 逐日比值后 5 日均值 (正式因子 ① 限定在该子人群)。"""

    factor_code = "L2C7_NEAR_AVGAMT_N5"
    factor_name = "条件·小单单笔委托额·贴市·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "贴市 (委托价离下单所在分钟成交均价 ≤0.1%)的小单撤单: 被撤委托金额 ÷ 撤单笔数, 逐日比值后 5 日均值 (正式因子 ① 限定在该子人群)。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_mk_near_day_a", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_mk_near_day_c", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_m(data, "near_day_a"), _m(data, "near_day_c")), 5)


class L2c7FarAvgamtN5(BaseFactor):
    """条件·小单单笔委托额·非贴市·5日 — 非贴市 (离下单所在分钟成交均价 >0.1%)的小单撤单: 被撤委托金额 ÷ 撤单笔数, 逐日比值后 5 日均值 (正式因子 ① 限定在该子人群)。"""

    factor_code = "L2C7_FAR_AVGAMT_N5"
    factor_name = "条件·小单单笔委托额·非贴市·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "非贴市 (离下单所在分钟成交均价 >0.1%)的小单撤单: 被撤委托金额 ÷ 撤单笔数, 逐日比值后 5 日均值 (正式因子 ① 限定在该子人群)。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_mk_far_day_a", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_mk_far_day_c", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_m(data, "far_day_a"), _m(data, "far_day_c")), 5)


class L2c7CalmAvgamtN5(BaseFactor):
    """条件·小单单笔委托额·平静·5日 — 平静 (下单前近 5 分钟涨跌 ≤0.5%)的小单撤单: 被撤委托金额 ÷ 撤单笔数, 逐日比值后 5 日均值 (正式因子 ① 限定在该子人群)。"""

    factor_code = "L2C7_CALM_AVGAMT_N5"
    factor_name = "条件·小单单笔委托额·平静·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "平静 (下单前近 5 分钟涨跌 ≤0.5%)的小单撤单: 被撤委托金额 ÷ 撤单笔数, 逐日比值后 5 日均值 (正式因子 ① 限定在该子人群)。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_mk_calm_day_a", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_mk_calm_day_c", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_m(data, "calm_day_a"), _m(data, "calm_day_c")), 5)


class L2c7Mv05AvgamtN5(BaseFactor):
    """条件·小单单笔委托额·波动·5日 — 波动 (下单前近 5 分钟涨跌 >0.5%)的小单撤单: 被撤委托金额 ÷ 撤单笔数, 逐日比值后 5 日均值 (正式因子 ① 限定在该子人群)。"""

    factor_code = "L2C7_MV05_AVGAMT_N5"
    factor_name = "条件·小单单笔委托额·波动·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "波动 (下单前近 5 分钟涨跌 >0.5%)的小单撤单: 被撤委托金额 ÷ 撤单笔数, 逐日比值后 5 日均值 (正式因子 ① 限定在该子人群)。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_mk_mv05_day_a", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_mk_mv05_day_c", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_m(data, "mv05_day_a"), _m(data, "mv05_day_c")), 5)


class L2c7Mv10AvgamtN5(BaseFactor):
    """条件·小单单笔委托额·大幅波动·5日 — 大幅波动 (下单前近 5 分钟涨跌 >1%)的小单撤单: 被撤委托金额 ÷ 撤单笔数, 逐日比值后 5 日均值 (正式因子 ① 限定在该子人群)。"""

    factor_code = "L2C7_MV10_AVGAMT_N5"
    factor_name = "条件·小单单笔委托额·大幅波动·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "大幅波动 (下单前近 5 分钟涨跌 >1%)的小单撤单: 被撤委托金额 ÷ 撤单笔数, 逐日比值后 5 日均值 (正式因子 ① 限定在该子人群)。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_mk_mv10_day_a", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_mk_mv10_day_c", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_m(data, "mv10_day_a"), _m(data, "mv10_day_c")), 5)


class L2c7AllAvgamtN5(BaseFactor):
    """条件·小单单笔委托额·全部小单·5日 — 全部小单 (对照: 应与正式因子逐值一致)的小单撤单: 被撤委托金额 ÷ 撤单笔数, 逐日比值后 5 日均值 (正式因子 ① 限定在该子人群)。"""

    factor_code = "L2C7_ALL_AVGAMT_N5"
    factor_name = "条件·小单单笔委托额·全部小单·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全部小单 (对照: 应与正式因子逐值一致)的小单撤单: 被撤委托金额 ÷ 撤单笔数, 逐日比值后 5 日均值 (正式因子 ① 限定在该子人群)。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_mk_all_day_a", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_mk_all_day_c", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_m(data, "all_day_a"), _m(data, "all_day_c")), 5)


class L2c7NearDiffOcN5(BaseFactor):
    """条件·开盘减尾盘小单占比·贴市·5日 — 贴市 (委托价离下单所在分钟成交均价 ≤0.1%)的小单撤单: (开盘撤单笔数 − 尾盘撤单笔数) ÷ 全天撤单笔数, 逐日比值后 5 日均值 (正式因子 ② 限定在该子人群)。"""

    factor_code = "L2C7_NEAR_DIFF_OC_N5"
    factor_name = "条件·开盘减尾盘小单占比·贴市·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "贴市 (委托价离下单所在分钟成交均价 ≤0.1%)的小单撤单: (开盘撤单笔数 − 尾盘撤单笔数) ÷ 全天撤单笔数, 逐日比值后 5 日均值 (正式因子 ② 限定在该子人群)。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_mk_near_open_c", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_mk_near_close_c", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_mk_near_day_c", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_m(data, "near_open_c") - _m(data, "near_close_c"), _m(data, "near_day_c")), 5)


class L2c7FarDiffOcN5(BaseFactor):
    """条件·开盘减尾盘小单占比·非贴市·5日 — 非贴市 (离下单所在分钟成交均价 >0.1%)的小单撤单: (开盘撤单笔数 − 尾盘撤单笔数) ÷ 全天撤单笔数, 逐日比值后 5 日均值 (正式因子 ② 限定在该子人群)。"""

    factor_code = "L2C7_FAR_DIFF_OC_N5"
    factor_name = "条件·开盘减尾盘小单占比·非贴市·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "非贴市 (离下单所在分钟成交均价 >0.1%)的小单撤单: (开盘撤单笔数 − 尾盘撤单笔数) ÷ 全天撤单笔数, 逐日比值后 5 日均值 (正式因子 ② 限定在该子人群)。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_mk_far_open_c", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_mk_far_close_c", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_mk_far_day_c", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_m(data, "far_open_c") - _m(data, "far_close_c"), _m(data, "far_day_c")), 5)


class L2c7CalmDiffOcN5(BaseFactor):
    """条件·开盘减尾盘小单占比·平静·5日 — 平静 (下单前近 5 分钟涨跌 ≤0.5%)的小单撤单: (开盘撤单笔数 − 尾盘撤单笔数) ÷ 全天撤单笔数, 逐日比值后 5 日均值 (正式因子 ② 限定在该子人群)。"""

    factor_code = "L2C7_CALM_DIFF_OC_N5"
    factor_name = "条件·开盘减尾盘小单占比·平静·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "平静 (下单前近 5 分钟涨跌 ≤0.5%)的小单撤单: (开盘撤单笔数 − 尾盘撤单笔数) ÷ 全天撤单笔数, 逐日比值后 5 日均值 (正式因子 ② 限定在该子人群)。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_mk_calm_open_c", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_mk_calm_close_c", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_mk_calm_day_c", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_m(data, "calm_open_c") - _m(data, "calm_close_c"), _m(data, "calm_day_c")), 5)


class L2c7Mv05DiffOcN5(BaseFactor):
    """条件·开盘减尾盘小单占比·波动·5日 — 波动 (下单前近 5 分钟涨跌 >0.5%)的小单撤单: (开盘撤单笔数 − 尾盘撤单笔数) ÷ 全天撤单笔数, 逐日比值后 5 日均值 (正式因子 ② 限定在该子人群)。"""

    factor_code = "L2C7_MV05_DIFF_OC_N5"
    factor_name = "条件·开盘减尾盘小单占比·波动·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "波动 (下单前近 5 分钟涨跌 >0.5%)的小单撤单: (开盘撤单笔数 − 尾盘撤单笔数) ÷ 全天撤单笔数, 逐日比值后 5 日均值 (正式因子 ② 限定在该子人群)。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_mk_mv05_open_c", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_mk_mv05_close_c", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_mk_mv05_day_c", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_m(data, "mv05_open_c") - _m(data, "mv05_close_c"), _m(data, "mv05_day_c")), 5)


class L2c7Mv10DiffOcN5(BaseFactor):
    """条件·开盘减尾盘小单占比·大幅波动·5日 — 大幅波动 (下单前近 5 分钟涨跌 >1%)的小单撤单: (开盘撤单笔数 − 尾盘撤单笔数) ÷ 全天撤单笔数, 逐日比值后 5 日均值 (正式因子 ② 限定在该子人群)。"""

    factor_code = "L2C7_MV10_DIFF_OC_N5"
    factor_name = "条件·开盘减尾盘小单占比·大幅波动·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "大幅波动 (下单前近 5 分钟涨跌 >1%)的小单撤单: (开盘撤单笔数 − 尾盘撤单笔数) ÷ 全天撤单笔数, 逐日比值后 5 日均值 (正式因子 ② 限定在该子人群)。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_mk_mv10_open_c", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_mk_mv10_close_c", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_mk_mv10_day_c", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_m(data, "mv10_open_c") - _m(data, "mv10_close_c"), _m(data, "mv10_day_c")), 5)


class L2c7AllDiffOcN5(BaseFactor):
    """条件·开盘减尾盘小单占比·全部小单·5日 — 全部小单 (对照: 应与正式因子逐值一致)的小单撤单: (开盘撤单笔数 − 尾盘撤单笔数) ÷ 全天撤单笔数, 逐日比值后 5 日均值 (正式因子 ② 限定在该子人群)。"""

    factor_code = "L2C7_ALL_DIFF_OC_N5"
    factor_name = "条件·开盘减尾盘小单占比·全部小单·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全部小单 (对照: 应与正式因子逐值一致)的小单撤单: (开盘撤单笔数 − 尾盘撤单笔数) ÷ 全天撤单笔数, 逐日比值后 5 日均值 (正式因子 ② 限定在该子人群)。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_mk_all_open_c", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_mk_all_close_c", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_mk_all_day_c", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_m(data, "all_open_c") - _m(data, "all_close_c"), _m(data, "all_day_c")), 5)
