"""撤单研究 · TWAP 池平滑档变体 (2026-09-21 用户裁定补 不平滑 / 5 日 两档)

源: exploration/factor_grid_full.py 的 163 个第三章口径因子 (原本全部固定 10 日平滑)。
本文件由 logs/runs/gen_smooth_variants.py 生成 —— 只替换平滑常数, 计算逻辑逐字不变。
因子编码在原编码后加 `_N1` (不平滑) / `_N5` (5 日)。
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

class L2c3AucSub100AllN1(BaseFactor):
    """口径·集合竞价前100ms·占本时段全部 — 集合竞价前100ms (高频) 的该格笔数 ÷ 本时段全体量撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_AUC_SUB100_ALL_N1"
    factor_name = "口径·集合竞价前100ms·占本时段全部·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "集合竞价前100ms (高频) 的该格笔数 ÷ 本时段全体量撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_auc_sub100_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_auc_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "auc_sub100_cnt"), _c3(data, "auc_cnt")), 1)

class L2c3AucSub100AllN5(BaseFactor):
    """口径·集合竞价前100ms·占本时段全部 — 集合竞价前100ms (高频) 的该格笔数 ÷ 本时段全体量撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_AUC_SUB100_ALL_N5"
    factor_name = "口径·集合竞价前100ms·占本时段全部·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "集合竞价前100ms (高频) 的该格笔数 ÷ 本时段全体量撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_auc_sub100_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_auc_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "auc_sub100_cnt"), _c3(data, "auc_cnt")), 5)

class L2c3AucSub100AmtN1(BaseFactor):
    """口径·集合竞价前100ms·委托金额 — 集合竞价前100ms (高频) 的被撤订单的委托金额 (元), 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_AUC_SUB100_AMT_N1"
    factor_name = "口径·集合竞价前100ms·委托金额·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "集合竞价前100ms (高频) 的被撤订单的委托金额 (元), 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_auc_sub100_amt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "auc_sub100_amt"), 1)

class L2c3AucSub100AmtN5(BaseFactor):
    """口径·集合竞价前100ms·委托金额 — 集合竞价前100ms (高频) 的被撤订单的委托金额 (元), 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_AUC_SUB100_AMT_N5"
    factor_name = "口径·集合竞价前100ms·委托金额·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "集合竞价前100ms (高频) 的被撤订单的委托金额 (元), 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_auc_sub100_amt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "auc_sub100_amt"), 5)

class L2c3AucSub100AvgamtN1(BaseFactor):
    """口径·集合竞价前100ms·单笔委托额 — 集合竞价前100ms (高频) 的委托金额 ÷ 撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_AUC_SUB100_AVGAMT_N1"
    factor_name = "口径·集合竞价前100ms·单笔委托额·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "集合竞价前100ms (高频) 的委托金额 ÷ 撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_auc_sub100_amt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_auc_sub100_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "auc_sub100_amt"), _c3(data, "auc_sub100_cnt")), 1)

class L2c3AucSub100AvgamtN5(BaseFactor):
    """口径·集合竞价前100ms·单笔委托额 — 集合竞价前100ms (高频) 的委托金额 ÷ 撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_AUC_SUB100_AVGAMT_N5"
    factor_name = "口径·集合竞价前100ms·单笔委托额·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "集合竞价前100ms (高频) 的委托金额 ÷ 撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_auc_sub100_amt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_auc_sub100_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "auc_sub100_amt"), _c3(data, "auc_sub100_cnt")), 5)

class L2c3AucSub100CntN1(BaseFactor):
    """口径·集合竞价前100ms·笔数 — 集合竞价前100ms (高频) 的撤单笔数, 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_AUC_SUB100_CNT_N1"
    factor_name = "口径·集合竞价前100ms·笔数·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "集合竞价前100ms (高频) 的撤单笔数, 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_auc_sub100_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "auc_sub100_cnt"), 1)

class L2c3AucSub100CntN5(BaseFactor):
    """口径·集合竞价前100ms·笔数 — 集合竞价前100ms (高频) 的撤单笔数, 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_AUC_SUB100_CNT_N5"
    factor_name = "口径·集合竞价前100ms·笔数·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "集合竞价前100ms (高频) 的撤单笔数, 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_auc_sub100_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "auc_sub100_cnt"), 5)

class L2c3CloseSub100AllN1(BaseFactor):
    """口径·尾盘前100ms·占本时段全部 — 尾盘前100ms (高频) 的该格笔数 ÷ 本时段全体量撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_CLOSE_SUB100_ALL_N1"
    factor_name = "口径·尾盘前100ms·占本时段全部·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "尾盘前100ms (高频) 的该格笔数 ÷ 本时段全体量撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_sub100_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "close_sub100_cnt"), _c3(data, "close_cnt")), 1)

class L2c3CloseSub100AllN5(BaseFactor):
    """口径·尾盘前100ms·占本时段全部 — 尾盘前100ms (高频) 的该格笔数 ÷ 本时段全体量撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_CLOSE_SUB100_ALL_N5"
    factor_name = "口径·尾盘前100ms·占本时段全部·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "尾盘前100ms (高频) 的该格笔数 ÷ 本时段全体量撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_sub100_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "close_sub100_cnt"), _c3(data, "close_cnt")), 5)

class L2c3CloseSub100AmtN1(BaseFactor):
    """口径·尾盘前100ms·委托金额 — 尾盘前100ms (高频) 的被撤订单的委托金额 (元), 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_CLOSE_SUB100_AMT_N1"
    factor_name = "口径·尾盘前100ms·委托金额·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "尾盘前100ms (高频) 的被撤订单的委托金额 (元), 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_sub100_amt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "close_sub100_amt"), 1)

class L2c3CloseSub100AmtN5(BaseFactor):
    """口径·尾盘前100ms·委托金额 — 尾盘前100ms (高频) 的被撤订单的委托金额 (元), 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_CLOSE_SUB100_AMT_N5"
    factor_name = "口径·尾盘前100ms·委托金额·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "尾盘前100ms (高频) 的被撤订单的委托金额 (元), 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_sub100_amt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "close_sub100_amt"), 5)

class L2c3CloseSub100AvgamtN1(BaseFactor):
    """口径·尾盘前100ms·单笔委托额 — 尾盘前100ms (高频) 的委托金额 ÷ 撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_CLOSE_SUB100_AVGAMT_N1"
    factor_name = "口径·尾盘前100ms·单笔委托额·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "尾盘前100ms (高频) 的委托金额 ÷ 撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_sub100_amt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_sub100_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "close_sub100_amt"), _c3(data, "close_sub100_cnt")), 1)

class L2c3CloseSub100AvgamtN5(BaseFactor):
    """口径·尾盘前100ms·单笔委托额 — 尾盘前100ms (高频) 的委托金额 ÷ 撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_CLOSE_SUB100_AVGAMT_N5"
    factor_name = "口径·尾盘前100ms·单笔委托额·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "尾盘前100ms (高频) 的委托金额 ÷ 撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_sub100_amt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_sub100_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "close_sub100_amt"), _c3(data, "close_sub100_cnt")), 5)

class L2c3CloseSub100CntN1(BaseFactor):
    """口径·尾盘前100ms·笔数 — 尾盘前100ms (高频) 的撤单笔数, 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_CLOSE_SUB100_CNT_N1"
    factor_name = "口径·尾盘前100ms·笔数·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "尾盘前100ms (高频) 的撤单笔数, 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_sub100_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "close_sub100_cnt"), 1)

class L2c3CloseSub100CntN5(BaseFactor):
    """口径·尾盘前100ms·笔数 — 尾盘前100ms (高频) 的撤单笔数, 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_CLOSE_SUB100_CNT_N5"
    factor_name = "口径·尾盘前100ms·笔数·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "尾盘前100ms (高频) 的撤单笔数, 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_sub100_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "close_sub100_cnt"), 5)

class L2c3CloseSub100FillN1(BaseFactor):
    """口径·尾盘前100ms·已成交金额 — 尾盘前100ms (高频) 的撤单前已成交金额 (元), 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_CLOSE_SUB100_FILL_N1"
    factor_name = "口径·尾盘前100ms·已成交金额·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "尾盘前100ms (高频) 的撤单前已成交金额 (元), 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_sub100_fill", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "close_sub100_fill"), 1)

class L2c3CloseSub100FillN5(BaseFactor):
    """口径·尾盘前100ms·已成交金额 — 尾盘前100ms (高频) 的撤单前已成交金额 (元), 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_CLOSE_SUB100_FILL_N5"
    factor_name = "口径·尾盘前100ms·已成交金额·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "尾盘前100ms (高频) 的撤单前已成交金额 (元), 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_sub100_fill", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "close_sub100_fill"), 5)

class L2c3CloseSub100FillratioN1(BaseFactor):
    """口径·尾盘前100ms·成交率 — 尾盘前100ms (高频) 的撤单前已成交金额 ÷ 委托金额, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_CLOSE_SUB100_FILLRATIO_N1"
    factor_name = "口径·尾盘前100ms·成交率·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "尾盘前100ms (高频) 的撤单前已成交金额 ÷ 委托金额, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_sub100_fill", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_sub100_amt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "close_sub100_fill"), _c3(data, "close_sub100_amt")), 1)

class L2c3CloseSub100FillratioN5(BaseFactor):
    """口径·尾盘前100ms·成交率 — 尾盘前100ms (高频) 的撤单前已成交金额 ÷ 委托金额, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_CLOSE_SUB100_FILLRATIO_N5"
    factor_name = "口径·尾盘前100ms·成交率·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "尾盘前100ms (高频) 的撤单前已成交金额 ÷ 委托金额, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_sub100_fill", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_sub100_amt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "close_sub100_fill"), _c3(data, "close_sub100_amt")), 5)

class L2c3CloseSub100FillshareN1(BaseFactor):
    """口径·尾盘前100ms·已成交笔占比 — 尾盘前100ms (高频) 的撤单前有过成交的笔数 ÷ 该格撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_CLOSE_SUB100_FILLSHARE_N1"
    factor_name = "口径·尾盘前100ms·已成交笔占比·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "尾盘前100ms (高频) 的撤单前有过成交的笔数 ÷ 该格撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_sub100_fillcnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_sub100_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "close_sub100_fillcnt"), _c3(data, "close_sub100_cnt")), 1)

class L2c3CloseSub100FillshareN5(BaseFactor):
    """口径·尾盘前100ms·已成交笔占比 — 尾盘前100ms (高频) 的撤单前有过成交的笔数 ÷ 该格撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_CLOSE_SUB100_FILLSHARE_N5"
    factor_name = "口径·尾盘前100ms·已成交笔占比·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "尾盘前100ms (高频) 的撤单前有过成交的笔数 ÷ 该格撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_sub100_fillcnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_sub100_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "close_sub100_fillcnt"), _c3(data, "close_sub100_cnt")), 5)

class L2c3CloseTinyS03AllN1(BaseFactor):
    """口径·尾盘小单3秒·占本时段全部 — 尾盘小单3秒 (机构 (对照)) 的该格笔数 ÷ 本时段全体量撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_CLOSE_TINY_S03_ALL_N1"
    factor_name = "口径·尾盘小单3秒·占本时段全部·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "尾盘小单3秒 (机构 (对照)) 的该格笔数 ÷ 本时段全体量撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_s03_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "close_tiny_s03_cnt"), _c3(data, "close_cnt")), 1)

class L2c3CloseTinyS03AllN5(BaseFactor):
    """口径·尾盘小单3秒·占本时段全部 — 尾盘小单3秒 (机构 (对照)) 的该格笔数 ÷ 本时段全体量撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_CLOSE_TINY_S03_ALL_N5"
    factor_name = "口径·尾盘小单3秒·占本时段全部·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "尾盘小单3秒 (机构 (对照)) 的该格笔数 ÷ 本时段全体量撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_s03_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "close_tiny_s03_cnt"), _c3(data, "close_cnt")), 5)

class L2c3CloseTinyS03AmtN1(BaseFactor):
    """口径·尾盘小单3秒·委托金额 — 尾盘小单3秒 (机构 (对照)) 的被撤订单的委托金额 (元), 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_CLOSE_TINY_S03_AMT_N1"
    factor_name = "口径·尾盘小单3秒·委托金额·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "尾盘小单3秒 (机构 (对照)) 的被撤订单的委托金额 (元), 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_s03_amt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "close_tiny_s03_amt"), 1)

class L2c3CloseTinyS03AmtN5(BaseFactor):
    """口径·尾盘小单3秒·委托金额 — 尾盘小单3秒 (机构 (对照)) 的被撤订单的委托金额 (元), 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_CLOSE_TINY_S03_AMT_N5"
    factor_name = "口径·尾盘小单3秒·委托金额·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "尾盘小单3秒 (机构 (对照)) 的被撤订单的委托金额 (元), 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_s03_amt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "close_tiny_s03_amt"), 5)

class L2c3CloseTinyS03AvgamtN1(BaseFactor):
    """口径·尾盘小单3秒·单笔委托额 — 尾盘小单3秒 (机构 (对照)) 的委托金额 ÷ 撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_CLOSE_TINY_S03_AVGAMT_N1"
    factor_name = "口径·尾盘小单3秒·单笔委托额·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "尾盘小单3秒 (机构 (对照)) 的委托金额 ÷ 撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_s03_amt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_s03_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "close_tiny_s03_amt"), _c3(data, "close_tiny_s03_cnt")), 1)

class L2c3CloseTinyS03AvgamtN5(BaseFactor):
    """口径·尾盘小单3秒·单笔委托额 — 尾盘小单3秒 (机构 (对照)) 的委托金额 ÷ 撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_CLOSE_TINY_S03_AVGAMT_N5"
    factor_name = "口径·尾盘小单3秒·单笔委托额·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "尾盘小单3秒 (机构 (对照)) 的委托金额 ÷ 撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_s03_amt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_s03_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "close_tiny_s03_amt"), _c3(data, "close_tiny_s03_cnt")), 5)

class L2c3CloseTinyS03CntN1(BaseFactor):
    """口径·尾盘小单3秒·笔数 — 尾盘小单3秒 (机构 (对照)) 的撤单笔数, 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_CLOSE_TINY_S03_CNT_N1"
    factor_name = "口径·尾盘小单3秒·笔数·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "尾盘小单3秒 (机构 (对照)) 的撤单笔数, 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_s03_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "close_tiny_s03_cnt"), 1)

class L2c3CloseTinyS03CntN5(BaseFactor):
    """口径·尾盘小单3秒·笔数 — 尾盘小单3秒 (机构 (对照)) 的撤单笔数, 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_CLOSE_TINY_S03_CNT_N5"
    factor_name = "口径·尾盘小单3秒·笔数·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "尾盘小单3秒 (机构 (对照)) 的撤单笔数, 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_s03_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "close_tiny_s03_cnt"), 5)

class L2c3CloseTinyS03FillN1(BaseFactor):
    """口径·尾盘小单3秒·已成交金额 — 尾盘小单3秒 (机构 (对照)) 的撤单前已成交金额 (元), 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_CLOSE_TINY_S03_FILL_N1"
    factor_name = "口径·尾盘小单3秒·已成交金额·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "尾盘小单3秒 (机构 (对照)) 的撤单前已成交金额 (元), 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_s03_fill", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "close_tiny_s03_fill"), 1)

class L2c3CloseTinyS03FillN5(BaseFactor):
    """口径·尾盘小单3秒·已成交金额 — 尾盘小单3秒 (机构 (对照)) 的撤单前已成交金额 (元), 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_CLOSE_TINY_S03_FILL_N5"
    factor_name = "口径·尾盘小单3秒·已成交金额·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "尾盘小单3秒 (机构 (对照)) 的撤单前已成交金额 (元), 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_s03_fill", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "close_tiny_s03_fill"), 5)

class L2c3CloseTinyS03FillratioN1(BaseFactor):
    """口径·尾盘小单3秒·成交率 — 尾盘小单3秒 (机构 (对照)) 的撤单前已成交金额 ÷ 委托金额, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_CLOSE_TINY_S03_FILLRATIO_N1"
    factor_name = "口径·尾盘小单3秒·成交率·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "尾盘小单3秒 (机构 (对照)) 的撤单前已成交金额 ÷ 委托金额, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_s03_fill", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_s03_amt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "close_tiny_s03_fill"), _c3(data, "close_tiny_s03_amt")), 1)

class L2c3CloseTinyS03FillratioN5(BaseFactor):
    """口径·尾盘小单3秒·成交率 — 尾盘小单3秒 (机构 (对照)) 的撤单前已成交金额 ÷ 委托金额, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_CLOSE_TINY_S03_FILLRATIO_N5"
    factor_name = "口径·尾盘小单3秒·成交率·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "尾盘小单3秒 (机构 (对照)) 的撤单前已成交金额 ÷ 委托金额, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_s03_fill", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_s03_amt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "close_tiny_s03_fill"), _c3(data, "close_tiny_s03_amt")), 5)

class L2c3CloseTinyS03FillshareN1(BaseFactor):
    """口径·尾盘小单3秒·已成交笔占比 — 尾盘小单3秒 (机构 (对照)) 的撤单前有过成交的笔数 ÷ 该格撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_CLOSE_TINY_S03_FILLSHARE_N1"
    factor_name = "口径·尾盘小单3秒·已成交笔占比·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "尾盘小单3秒 (机构 (对照)) 的撤单前有过成交的笔数 ÷ 该格撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_s03_fillcnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_s03_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "close_tiny_s03_fillcnt"), _c3(data, "close_tiny_s03_cnt")), 1)

class L2c3CloseTinyS03FillshareN5(BaseFactor):
    """口径·尾盘小单3秒·已成交笔占比 — 尾盘小单3秒 (机构 (对照)) 的撤单前有过成交的笔数 ÷ 该格撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_CLOSE_TINY_S03_FILLSHARE_N5"
    factor_name = "口径·尾盘小单3秒·已成交笔占比·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "尾盘小单3秒 (机构 (对照)) 的撤单前有过成交的笔数 ÷ 该格撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_s03_fillcnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_s03_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "close_tiny_s03_fillcnt"), _c3(data, "close_tiny_s03_cnt")), 5)

class L2c3CloseTinyS03OwnN1(BaseFactor):
    """口径·尾盘小单3秒·占本档本时段 — 尾盘小单3秒 (机构 (对照)) 的该格笔数 ÷ 本体量档本时段撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_CLOSE_TINY_S03_OWN_N1"
    factor_name = "口径·尾盘小单3秒·占本档本时段·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "尾盘小单3秒 (机构 (对照)) 的该格笔数 ÷ 本体量档本时段撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_s03_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "close_tiny_s03_cnt"), _c3(data, "close_tiny_cnt")), 1)

class L2c3CloseTinyS03OwnN5(BaseFactor):
    """口径·尾盘小单3秒·占本档本时段 — 尾盘小单3秒 (机构 (对照)) 的该格笔数 ÷ 本体量档本时段撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_CLOSE_TINY_S03_OWN_N5"
    factor_name = "口径·尾盘小单3秒·占本档本时段·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "尾盘小单3秒 (机构 (对照)) 的该格笔数 ÷ 本体量档本时段撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_s03_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "close_tiny_s03_cnt"), _c3(data, "close_tiny_cnt")), 5)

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

class L2c3CloseTinySub100AllN5(BaseFactor):
    """口径·尾盘小单前100ms·占本时段全部 — 尾盘小单前100ms (高频) 的该格笔数 ÷ 本时段全体量撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_CLOSE_TINY_SUB100_ALL_N5"
    factor_name = "口径·尾盘小单前100ms·占本时段全部·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "尾盘小单前100ms (高频) 的该格笔数 ÷ 本时段全体量撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_sub100_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "close_tiny_sub100_cnt"), _c3(data, "close_cnt")), 5)

class L2c3CloseTinySub100AmtN1(BaseFactor):
    """口径·尾盘小单前100ms·委托金额 — 尾盘小单前100ms (高频) 的被撤订单的委托金额 (元), 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_CLOSE_TINY_SUB100_AMT_N1"
    factor_name = "口径·尾盘小单前100ms·委托金额·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "尾盘小单前100ms (高频) 的被撤订单的委托金额 (元), 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_sub100_amt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "close_tiny_sub100_amt"), 1)

class L2c3CloseTinySub100AmtN5(BaseFactor):
    """口径·尾盘小单前100ms·委托金额 — 尾盘小单前100ms (高频) 的被撤订单的委托金额 (元), 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_CLOSE_TINY_SUB100_AMT_N5"
    factor_name = "口径·尾盘小单前100ms·委托金额·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "尾盘小单前100ms (高频) 的被撤订单的委托金额 (元), 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_sub100_amt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "close_tiny_sub100_amt"), 5)

class L2c3CloseTinySub100AvgamtN1(BaseFactor):
    """口径·尾盘小单前100ms·单笔委托额 — 尾盘小单前100ms (高频) 的委托金额 ÷ 撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_CLOSE_TINY_SUB100_AVGAMT_N1"
    factor_name = "口径·尾盘小单前100ms·单笔委托额·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "尾盘小单前100ms (高频) 的委托金额 ÷ 撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_sub100_amt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_sub100_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "close_tiny_sub100_amt"), _c3(data, "close_tiny_sub100_cnt")), 1)

class L2c3CloseTinySub100AvgamtN5(BaseFactor):
    """口径·尾盘小单前100ms·单笔委托额 — 尾盘小单前100ms (高频) 的委托金额 ÷ 撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_CLOSE_TINY_SUB100_AVGAMT_N5"
    factor_name = "口径·尾盘小单前100ms·单笔委托额·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "尾盘小单前100ms (高频) 的委托金额 ÷ 撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_sub100_amt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_sub100_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "close_tiny_sub100_amt"), _c3(data, "close_tiny_sub100_cnt")), 5)

class L2c3CloseTinySub100CntN1(BaseFactor):
    """口径·尾盘小单前100ms·笔数 — 尾盘小单前100ms (高频) 的撤单笔数, 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_CLOSE_TINY_SUB100_CNT_N1"
    factor_name = "口径·尾盘小单前100ms·笔数·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "尾盘小单前100ms (高频) 的撤单笔数, 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_sub100_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "close_tiny_sub100_cnt"), 1)

class L2c3CloseTinySub100CntN5(BaseFactor):
    """口径·尾盘小单前100ms·笔数 — 尾盘小单前100ms (高频) 的撤单笔数, 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_CLOSE_TINY_SUB100_CNT_N5"
    factor_name = "口径·尾盘小单前100ms·笔数·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "尾盘小单前100ms (高频) 的撤单笔数, 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_sub100_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "close_tiny_sub100_cnt"), 5)

class L2c3CloseTinySub100FillN1(BaseFactor):
    """口径·尾盘小单前100ms·已成交金额 — 尾盘小单前100ms (高频) 的撤单前已成交金额 (元), 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_CLOSE_TINY_SUB100_FILL_N1"
    factor_name = "口径·尾盘小单前100ms·已成交金额·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "尾盘小单前100ms (高频) 的撤单前已成交金额 (元), 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_sub100_fill", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "close_tiny_sub100_fill"), 1)

class L2c3CloseTinySub100FillN5(BaseFactor):
    """口径·尾盘小单前100ms·已成交金额 — 尾盘小单前100ms (高频) 的撤单前已成交金额 (元), 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_CLOSE_TINY_SUB100_FILL_N5"
    factor_name = "口径·尾盘小单前100ms·已成交金额·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "尾盘小单前100ms (高频) 的撤单前已成交金额 (元), 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_sub100_fill", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "close_tiny_sub100_fill"), 5)

class L2c3CloseTinySub100FillratioN1(BaseFactor):
    """口径·尾盘小单前100ms·成交率 — 尾盘小单前100ms (高频) 的撤单前已成交金额 ÷ 委托金额, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_CLOSE_TINY_SUB100_FILLRATIO_N1"
    factor_name = "口径·尾盘小单前100ms·成交率·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "尾盘小单前100ms (高频) 的撤单前已成交金额 ÷ 委托金额, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_sub100_fill", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_sub100_amt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "close_tiny_sub100_fill"), _c3(data, "close_tiny_sub100_amt")), 1)

class L2c3CloseTinySub100FillratioN5(BaseFactor):
    """口径·尾盘小单前100ms·成交率 — 尾盘小单前100ms (高频) 的撤单前已成交金额 ÷ 委托金额, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_CLOSE_TINY_SUB100_FILLRATIO_N5"
    factor_name = "口径·尾盘小单前100ms·成交率·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "尾盘小单前100ms (高频) 的撤单前已成交金额 ÷ 委托金额, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_sub100_fill", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_sub100_amt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "close_tiny_sub100_fill"), _c3(data, "close_tiny_sub100_amt")), 5)

class L2c3CloseTinySub100FillshareN1(BaseFactor):
    """口径·尾盘小单前100ms·已成交笔占比 — 尾盘小单前100ms (高频) 的撤单前有过成交的笔数 ÷ 该格撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_CLOSE_TINY_SUB100_FILLSHARE_N1"
    factor_name = "口径·尾盘小单前100ms·已成交笔占比·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "尾盘小单前100ms (高频) 的撤单前有过成交的笔数 ÷ 该格撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_sub100_fillcnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_sub100_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "close_tiny_sub100_fillcnt"), _c3(data, "close_tiny_sub100_cnt")), 1)

class L2c3CloseTinySub100FillshareN5(BaseFactor):
    """口径·尾盘小单前100ms·已成交笔占比 — 尾盘小单前100ms (高频) 的撤单前有过成交的笔数 ÷ 该格撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_CLOSE_TINY_SUB100_FILLSHARE_N5"
    factor_name = "口径·尾盘小单前100ms·已成交笔占比·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "尾盘小单前100ms (高频) 的撤单前有过成交的笔数 ÷ 该格撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_sub100_fillcnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_sub100_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "close_tiny_sub100_fillcnt"), _c3(data, "close_tiny_sub100_cnt")), 5)

class L2c3CloseTinySub100OwnN1(BaseFactor):
    """口径·尾盘小单前100ms·占本档本时段 — 尾盘小单前100ms (高频) 的该格笔数 ÷ 本体量档本时段撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_CLOSE_TINY_SUB100_OWN_N1"
    factor_name = "口径·尾盘小单前100ms·占本档本时段·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "尾盘小单前100ms (高频) 的该格笔数 ÷ 本体量档本时段撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_sub100_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "close_tiny_sub100_cnt"), _c3(data, "close_tiny_cnt")), 1)

class L2c3CloseTinySub100OwnN5(BaseFactor):
    """口径·尾盘小单前100ms·占本档本时段 — 尾盘小单前100ms (高频) 的该格笔数 ÷ 本体量档本时段撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_CLOSE_TINY_SUB100_OWN_N5"
    factor_name = "口径·尾盘小单前100ms·占本档本时段·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "尾盘小单前100ms (高频) 的该格笔数 ÷ 本体量档本时段撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_sub100_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "close_tiny_sub100_cnt"), _c3(data, "close_tiny_cnt")), 5)

class L2c3DiffOcS03N1(BaseFactor):
    """差值·开盘减尾盘3秒占全天·不平滑 — (开盘全体量 3 秒撤单笔数 − 尾盘全体量 3 秒撤单笔数) ÷ 全天全体量撤单笔数, 3 秒节拍在开盘相对尾盘的净份额, 逐日比值后 当日值 (不平滑)。"""

    factor_code = "L2C3_DIFF_OC_S03_N1"
    factor_name = "差值·开盘减尾盘3秒占全天·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "(开盘全体量 3 秒撤单笔数 − 尾盘全体量 3 秒撤单笔数) ÷ 全天全体量撤单笔数, 3 秒节拍在开盘相对尾盘的净份额, 逐日比值后 当日值 (不平滑)。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_s03_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_s03_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_day_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_s03_cnt") - _c3(data, "close_s03_cnt"), _c3(data, "day_cnt")), 1)

class L2c3DiffOcS03N5(BaseFactor):
    """差值·开盘减尾盘3秒占全天·5日 — (开盘全体量 3 秒撤单笔数 − 尾盘全体量 3 秒撤单笔数) ÷ 全天全体量撤单笔数, 3 秒节拍在开盘相对尾盘的净份额, 逐日比值后 5 日均值。"""

    factor_code = "L2C3_DIFF_OC_S03_N5"
    factor_name = "差值·开盘减尾盘3秒占全天·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "(开盘全体量 3 秒撤单笔数 − 尾盘全体量 3 秒撤单笔数) ÷ 全天全体量撤单笔数, 3 秒节拍在开盘相对尾盘的净份额, 逐日比值后 5 日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_s03_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_s03_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_day_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_s03_cnt") - _c3(data, "close_s03_cnt"), _c3(data, "day_cnt")), 5)

class L2c3DiffOcS03AvgamtN1(BaseFactor):
    """差值·开盘减尾盘3秒单笔委托额占全天·不平滑 — (开盘全体量 3 秒单笔委托额 − 尾盘全体量 3 秒单笔委托额) ÷ 全天全体量单笔委托额, 3 秒节拍单子在开盘相对尾盘的净大小, 逐日比值后 当日值 (不平滑)。"""

    factor_code = "L2C3_DIFF_OC_S03_AVGAMT_N1"
    factor_name = "差值·开盘减尾盘3秒单笔委托额占全天·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "(开盘全体量 3 秒单笔委托额 − 尾盘全体量 3 秒单笔委托额) ÷ 全天全体量单笔委托额, 3 秒节拍单子在开盘相对尾盘的净大小, 逐日比值后 当日值 (不平滑)。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_s03_amt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_s03_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_s03_amt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_s03_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_day_amt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_day_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        num = _safe_ratio(_c3(data, "open_s03_amt"), _c3(data, "open_s03_cnt")) - _safe_ratio(_c3(data, "close_s03_amt"), _c3(data, "close_s03_cnt"))
        den = _safe_ratio(_c3(data, "day_amt"), _c3(data, "day_cnt"))
        return _window_mean(_safe_ratio(num, den), 1)

class L2c3DiffOcS03AvgamtN5(BaseFactor):
    """差值·开盘减尾盘3秒单笔委托额占全天·5日 — (开盘全体量 3 秒单笔委托额 − 尾盘全体量 3 秒单笔委托额) ÷ 全天全体量单笔委托额, 3 秒节拍单子在开盘相对尾盘的净大小, 逐日比值后 5 日均值。"""

    factor_code = "L2C3_DIFF_OC_S03_AVGAMT_N5"
    factor_name = "差值·开盘减尾盘3秒单笔委托额占全天·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "(开盘全体量 3 秒单笔委托额 − 尾盘全体量 3 秒单笔委托额) ÷ 全天全体量单笔委托额, 3 秒节拍单子在开盘相对尾盘的净大小, 逐日比值后 5 日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_s03_amt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_s03_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_s03_amt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_s03_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_day_amt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_day_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        num = _safe_ratio(_c3(data, "open_s03_amt"), _c3(data, "open_s03_cnt")) - _safe_ratio(_c3(data, "close_s03_amt"), _c3(data, "close_s03_cnt"))
        den = _safe_ratio(_c3(data, "day_amt"), _c3(data, "day_cnt"))
        return _window_mean(_safe_ratio(num, den), 5)

class L2c3DiffOcTinyN1(BaseFactor):
    """差值·开盘减尾盘小单占全天小单·不平滑 — (开盘小单撤单笔数 − 尾盘小单撤单笔数) ÷ 全天小单撤单笔数, 小单撤单在开盘相对尾盘的净份额, 逐日比值后 当日值 (不平滑)。"""

    factor_code = "L2C3_DIFF_OC_TINY_N1"
    factor_name = "差值·开盘减尾盘小单占全天小单·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "(开盘小单撤单笔数 − 尾盘小单撤单笔数) ÷ 全天小单撤单笔数, 小单撤单在开盘相对尾盘的净份额, 逐日比值后 当日值 (不平滑)。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_tiny_cnt") - _c3(data, "close_tiny_cnt"), _c3(data, "tiny_cnt")), 1)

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

class L2c3DiffOcTinyS03N1(BaseFactor):
    """差值·开盘减尾盘小单3秒占全天小单·不平滑 — (开盘小单 3 秒撤单笔数 − 尾盘小单 3 秒撤单笔数) ÷ 全天小单撤单笔数, 小单 3 秒节拍在开盘相对尾盘的净份额, 逐日比值后 当日值 (不平滑)。"""

    factor_code = "L2C3_DIFF_OC_TINY_S03_N1"
    factor_name = "差值·开盘减尾盘小单3秒占全天小单·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "(开盘小单 3 秒撤单笔数 − 尾盘小单 3 秒撤单笔数) ÷ 全天小单撤单笔数, 小单 3 秒节拍在开盘相对尾盘的净份额, 逐日比值后 当日值 (不平滑)。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s03_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_s03_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_tiny_s03_cnt") - _c3(data, "close_tiny_s03_cnt"), _c3(data, "tiny_cnt")), 1)

class L2c3DiffOcTinyS03N5(BaseFactor):
    """差值·开盘减尾盘小单3秒占全天小单·5日 — (开盘小单 3 秒撤单笔数 − 尾盘小单 3 秒撤单笔数) ÷ 全天小单撤单笔数, 小单 3 秒节拍在开盘相对尾盘的净份额, 逐日比值后 5 日均值。"""

    factor_code = "L2C3_DIFF_OC_TINY_S03_N5"
    factor_name = "差值·开盘减尾盘小单3秒占全天小单·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "(开盘小单 3 秒撤单笔数 − 尾盘小单 3 秒撤单笔数) ÷ 全天小单撤单笔数, 小单 3 秒节拍在开盘相对尾盘的净份额, 逐日比值后 5 日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s03_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_s03_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_tiny_s03_cnt") - _c3(data, "close_tiny_s03_cnt"), _c3(data, "tiny_cnt")), 5)

class L2c3DiffS03QuarterN1(BaseFactor):
    """差值·3秒减四分之一秒占全天·不平滑 — (全天全体量 3 秒撤单笔数 − 全天全体量四分之一秒撤单笔数) ÷ 全天全体量撤单笔数, 机构节拍相对高频节拍的净份额, 逐日比值后 当日值 (不平滑)。"""

    factor_code = "L2C3_DIFF_S03_QUARTER_N1"
    factor_name = "差值·3秒减四分之一秒占全天·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "(全天全体量 3 秒撤单笔数 − 全天全体量四分之一秒撤单笔数) ÷ 全天全体量撤单笔数, 机构节拍相对高频节拍的净份额, 逐日比值后 当日值 (不平滑)。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_day_s03_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_day_quarter_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_day_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "day_s03_cnt") - _c3(data, "day_quarter_cnt"), _c3(data, "day_cnt")), 1)

class L2c3DiffS03QuarterN5(BaseFactor):
    """差值·3秒减四分之一秒占全天·5日 — (全天全体量 3 秒撤单笔数 − 全天全体量四分之一秒撤单笔数) ÷ 全天全体量撤单笔数, 机构节拍相对高频节拍的净份额, 逐日比值后 5 日均值。"""

    factor_code = "L2C3_DIFF_S03_QUARTER_N5"
    factor_name = "差值·3秒减四分之一秒占全天·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "(全天全体量 3 秒撤单笔数 − 全天全体量四分之一秒撤单笔数) ÷ 全天全体量撤单笔数, 机构节拍相对高频节拍的净份额, 逐日比值后 5 日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_day_s03_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_day_quarter_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_day_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "day_s03_cnt") - _c3(data, "day_quarter_cnt"), _c3(data, "day_cnt")), 5)

class L2c3MidbigHalfAllN1(BaseFactor):
    """口径·中大单半秒·占本时段全部 — 中大单半秒 (高频) 的该格笔数 ÷ 本时段全体量撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_MIDBIG_HALF_ALL_N1"
    factor_name = "口径·中大单半秒·占本时段全部·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "中大单半秒 (高频) 的该格笔数 ÷ 本时段全体量撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_midbig_half_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_auc_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_mid_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "midbig_half_cnt"), _c3(data, "auc_cnt") + _c3(data, "open_cnt") + _c3(data, "mid_cnt") + _c3(data, "close_cnt")), 1)

class L2c3MidbigHalfAllN5(BaseFactor):
    """口径·中大单半秒·占本时段全部 — 中大单半秒 (高频) 的该格笔数 ÷ 本时段全体量撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_MIDBIG_HALF_ALL_N5"
    factor_name = "口径·中大单半秒·占本时段全部·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "中大单半秒 (高频) 的该格笔数 ÷ 本时段全体量撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_midbig_half_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_auc_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_mid_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "midbig_half_cnt"), _c3(data, "auc_cnt") + _c3(data, "open_cnt") + _c3(data, "mid_cnt") + _c3(data, "close_cnt")), 5)

class L2c3MidbigHalfAmtN1(BaseFactor):
    """口径·中大单半秒·委托金额 — 中大单半秒 (高频) 的被撤订单的委托金额 (元), 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_MIDBIG_HALF_AMT_N1"
    factor_name = "口径·中大单半秒·委托金额·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "中大单半秒 (高频) 的被撤订单的委托金额 (元), 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_midbig_half_amt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "midbig_half_amt"), 1)

class L2c3MidbigHalfAmtN5(BaseFactor):
    """口径·中大单半秒·委托金额 — 中大单半秒 (高频) 的被撤订单的委托金额 (元), 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_MIDBIG_HALF_AMT_N5"
    factor_name = "口径·中大单半秒·委托金额·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "中大单半秒 (高频) 的被撤订单的委托金额 (元), 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_midbig_half_amt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "midbig_half_amt"), 5)

class L2c3MidbigHalfAvgamtN1(BaseFactor):
    """口径·中大单半秒·单笔委托额 — 中大单半秒 (高频) 的委托金额 ÷ 撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_MIDBIG_HALF_AVGAMT_N1"
    factor_name = "口径·中大单半秒·单笔委托额·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "中大单半秒 (高频) 的委托金额 ÷ 撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_midbig_half_amt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_midbig_half_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "midbig_half_amt"), _c3(data, "midbig_half_cnt")), 1)

class L2c3MidbigHalfAvgamtN5(BaseFactor):
    """口径·中大单半秒·单笔委托额 — 中大单半秒 (高频) 的委托金额 ÷ 撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_MIDBIG_HALF_AVGAMT_N5"
    factor_name = "口径·中大单半秒·单笔委托额·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "中大单半秒 (高频) 的委托金额 ÷ 撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_midbig_half_amt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_midbig_half_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "midbig_half_amt"), _c3(data, "midbig_half_cnt")), 5)

class L2c3MidbigHalfCntN1(BaseFactor):
    """口径·中大单半秒·笔数 — 中大单半秒 (高频) 的撤单笔数, 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_MIDBIG_HALF_CNT_N1"
    factor_name = "口径·中大单半秒·笔数·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "中大单半秒 (高频) 的撤单笔数, 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_midbig_half_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "midbig_half_cnt"), 1)

class L2c3MidbigHalfCntN5(BaseFactor):
    """口径·中大单半秒·笔数 — 中大单半秒 (高频) 的撤单笔数, 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_MIDBIG_HALF_CNT_N5"
    factor_name = "口径·中大单半秒·笔数·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "中大单半秒 (高频) 的撤单笔数, 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_midbig_half_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "midbig_half_cnt"), 5)

class L2c3MidbigHalfFillN1(BaseFactor):
    """口径·中大单半秒·已成交金额 — 中大单半秒 (高频) 的撤单前已成交金额 (元), 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_MIDBIG_HALF_FILL_N1"
    factor_name = "口径·中大单半秒·已成交金额·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "中大单半秒 (高频) 的撤单前已成交金额 (元), 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_midbig_half_fill", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "midbig_half_fill"), 1)

class L2c3MidbigHalfFillN5(BaseFactor):
    """口径·中大单半秒·已成交金额 — 中大单半秒 (高频) 的撤单前已成交金额 (元), 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_MIDBIG_HALF_FILL_N5"
    factor_name = "口径·中大单半秒·已成交金额·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "中大单半秒 (高频) 的撤单前已成交金额 (元), 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_midbig_half_fill", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "midbig_half_fill"), 5)

class L2c3MidbigHalfFillratioN1(BaseFactor):
    """口径·中大单半秒·成交率 — 中大单半秒 (高频) 的撤单前已成交金额 ÷ 委托金额, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_MIDBIG_HALF_FILLRATIO_N1"
    factor_name = "口径·中大单半秒·成交率·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "中大单半秒 (高频) 的撤单前已成交金额 ÷ 委托金额, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_midbig_half_fill", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_midbig_half_amt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "midbig_half_fill"), _c3(data, "midbig_half_amt")), 1)

class L2c3MidbigHalfFillratioN5(BaseFactor):
    """口径·中大单半秒·成交率 — 中大单半秒 (高频) 的撤单前已成交金额 ÷ 委托金额, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_MIDBIG_HALF_FILLRATIO_N5"
    factor_name = "口径·中大单半秒·成交率·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "中大单半秒 (高频) 的撤单前已成交金额 ÷ 委托金额, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_midbig_half_fill", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_midbig_half_amt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "midbig_half_fill"), _c3(data, "midbig_half_amt")), 5)

class L2c3MidbigHalfFillshareN1(BaseFactor):
    """口径·中大单半秒·已成交笔占比 — 中大单半秒 (高频) 的撤单前有过成交的笔数 ÷ 该格撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_MIDBIG_HALF_FILLSHARE_N1"
    factor_name = "口径·中大单半秒·已成交笔占比·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "中大单半秒 (高频) 的撤单前有过成交的笔数 ÷ 该格撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_midbig_half_fillcnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_midbig_half_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "midbig_half_fillcnt"), _c3(data, "midbig_half_cnt")), 1)

class L2c3MidbigHalfFillshareN5(BaseFactor):
    """口径·中大单半秒·已成交笔占比 — 中大单半秒 (高频) 的撤单前有过成交的笔数 ÷ 该格撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_MIDBIG_HALF_FILLSHARE_N5"
    factor_name = "口径·中大单半秒·已成交笔占比·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "中大单半秒 (高频) 的撤单前有过成交的笔数 ÷ 该格撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_midbig_half_fillcnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_midbig_half_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "midbig_half_fillcnt"), _c3(data, "midbig_half_cnt")), 5)

class L2c3MidbigHalfOwnN1(BaseFactor):
    """口径·中大单半秒·占本档本时段 — 中大单半秒 (高频) 的该格笔数 ÷ 本体量档本时段撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_MIDBIG_HALF_OWN_N1"
    factor_name = "口径·中大单半秒·占本档本时段·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "中大单半秒 (高频) 的该格笔数 ÷ 本体量档本时段撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_midbig_half_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_midbig_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "midbig_half_cnt"), _c3(data, "midbig_cnt")), 1)

class L2c3MidbigHalfOwnN5(BaseFactor):
    """口径·中大单半秒·占本档本时段 — 中大单半秒 (高频) 的该格笔数 ÷ 本体量档本时段撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_MIDBIG_HALF_OWN_N5"
    factor_name = "口径·中大单半秒·占本档本时段·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "中大单半秒 (高频) 的该格笔数 ÷ 本体量档本时段撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_midbig_half_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_midbig_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "midbig_half_cnt"), _c3(data, "midbig_cnt")), 5)

class L2c3NorhyAvgamtN1(BaseFactor):
    """反证·小单非节拍单笔委托额·不平滑 — 全天小单非节拍撤单的委托金额 ÷ 笔数。"""

    factor_code = "L2C3_NORHY_AVGAMT_N1"
    factor_name = "反证·小单非节拍单笔委托额·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单非节拍撤单的委托金额 ÷ 笔数。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_norhy_amt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_norhy_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_norhy_amt"), _c3(data, "tiny_norhy_cnt")), 1)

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

class L2c3NorhyCntN1(BaseFactor):
    """反证·小单非节拍笔数·不平滑 — 全天小单非节拍撤单笔数 (水平量对照)。"""

    factor_code = "L2C3_NORHY_CNT_N1"
    factor_name = "反证·小单非节拍笔数·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单非节拍撤单笔数 (水平量对照)。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_norhy_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "tiny_norhy_cnt"), 1)

class L2c3NorhyCntN5(BaseFactor):
    """反证·小单非节拍笔数·5日 — 全天小单非节拍撤单笔数 (水平量对照)。"""

    factor_code = "L2C3_NORHY_CNT_N5"
    factor_name = "反证·小单非节拍笔数·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单非节拍撤单笔数 (水平量对照)。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_norhy_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "tiny_norhy_cnt"), 5)

class L2c3NorhyDiffOcN1(BaseFactor):
    """反证·开盘减尾盘小单非节拍占全天小单·不平滑 — (开盘小单非节拍撤单笔数 − 尾盘小单非节拍撤单笔数) ÷ 全天小单撤单笔数; 非节拍 = 存活 1–10 秒且不在节拍点 ±10ms 内。与全场第一名同分母, 只在分子上加了非节拍条件。"""

    factor_code = "L2C3_NORHY_DIFF_OC_N1"
    factor_name = "反证·开盘减尾盘小单非节拍占全天小单·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "(开盘小单非节拍撤单笔数 − 尾盘小单非节拍撤单笔数) ÷ 全天小单撤单笔数; 非节拍 = 存活 1–10 秒且不在节拍点 ±10ms 内。与全场第一名同分母, 只在分子上加了非节拍条件。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_norhy_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_norhy_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_tiny_norhy_cnt") - _c3(data, "close_tiny_norhy_cnt"), _c3(data, "tiny_cnt")), 1)

class L2c3NorhyDiffOcN5(BaseFactor):
    """反证·开盘减尾盘小单非节拍占全天小单·5日 — (开盘小单非节拍撤单笔数 − 尾盘小单非节拍撤单笔数) ÷ 全天小单撤单笔数; 非节拍 = 存活 1–10 秒且不在节拍点 ±10ms 内。与全场第一名同分母, 只在分子上加了非节拍条件。"""

    factor_code = "L2C3_NORHY_DIFF_OC_N5"
    factor_name = "反证·开盘减尾盘小单非节拍占全天小单·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "(开盘小单非节拍撤单笔数 − 尾盘小单非节拍撤单笔数) ÷ 全天小单撤单笔数; 非节拍 = 存活 1–10 秒且不在节拍点 ±10ms 内。与全场第一名同分母, 只在分子上加了非节拍条件。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_norhy_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_norhy_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_tiny_norhy_cnt") - _c3(data, "close_tiny_norhy_cnt"), _c3(data, "tiny_cnt")), 5)

class L2c3NorhyDiffOcOwnN1(BaseFactor):
    """反证·开盘减尾盘小单非节拍占全天非节拍·不平滑 — (开盘小单非节拍撤单笔数 − 尾盘小单非节拍撤单笔数) ÷ 全天小单非节拍撤单笔数; 分母也只用非节拍, 与节拍版严格对称。"""

    factor_code = "L2C3_NORHY_DIFF_OC_OWN_N1"
    factor_name = "反证·开盘减尾盘小单非节拍占全天非节拍·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "(开盘小单非节拍撤单笔数 − 尾盘小单非节拍撤单笔数) ÷ 全天小单非节拍撤单笔数; 分母也只用非节拍, 与节拍版严格对称。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_norhy_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_norhy_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_norhy_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_tiny_norhy_cnt") - _c3(data, "close_tiny_norhy_cnt"), _c3(data, "tiny_norhy_cnt")), 1)

class L2c3NorhyDiffOcOwnN5(BaseFactor):
    """反证·开盘减尾盘小单非节拍占全天非节拍·5日 — (开盘小单非节拍撤单笔数 − 尾盘小单非节拍撤单笔数) ÷ 全天小单非节拍撤单笔数; 分母也只用非节拍, 与节拍版严格对称。"""

    factor_code = "L2C3_NORHY_DIFF_OC_OWN_N5"
    factor_name = "反证·开盘减尾盘小单非节拍占全天非节拍·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "(开盘小单非节拍撤单笔数 − 尾盘小单非节拍撤单笔数) ÷ 全天小单非节拍撤单笔数; 分母也只用非节拍, 与节拍版严格对称。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_norhy_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_norhy_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_norhy_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_tiny_norhy_cnt") - _c3(data, "close_tiny_norhy_cnt"), _c3(data, "tiny_norhy_cnt")), 5)

class L2c3NorhyShareN1(BaseFactor):
    """反证·小单非节拍占比·不平滑 — 全天小单非节拍撤单笔数 ÷ (非节拍 + 节拍) 撤单笔数; 节拍凸起的相对高度, 越低说明该票 1–10 秒撤单越集中在节拍点上。"""

    factor_code = "L2C3_NORHY_SHARE_N1"
    factor_name = "反证·小单非节拍占比·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单非节拍撤单笔数 ÷ (非节拍 + 节拍) 撤单笔数; 节拍凸起的相对高度, 越低说明该票 1–10 秒撤单越集中在节拍点上。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_norhy_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_rhy_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        nr = _c3(data, "tiny_norhy_cnt"); r = _c3(data, "tiny_rhy_cnt")
        return _window_mean(_safe_ratio(nr, nr + r), 1)

class L2c3NorhyShareN5(BaseFactor):
    """反证·小单非节拍占比·5日 — 全天小单非节拍撤单笔数 ÷ (非节拍 + 节拍) 撤单笔数; 节拍凸起的相对高度, 越低说明该票 1–10 秒撤单越集中在节拍点上。"""

    factor_code = "L2C3_NORHY_SHARE_N5"
    factor_name = "反证·小单非节拍占比·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单非节拍撤单笔数 ÷ (非节拍 + 节拍) 撤单笔数; 节拍凸起的相对高度, 越低说明该票 1–10 秒撤单越集中在节拍点上。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_norhy_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_rhy_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        nr = _c3(data, "tiny_norhy_cnt"); r = _c3(data, "tiny_rhy_cnt")
        return _window_mean(_safe_ratio(nr, nr + r), 5)

class L2c3OpenSub100AllN1(BaseFactor):
    """口径·开盘前100ms·占本时段全部 — 开盘前100ms (高频) 的该格笔数 ÷ 本时段全体量撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_OPEN_SUB100_ALL_N1"
    factor_name = "口径·开盘前100ms·占本时段全部·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "开盘前100ms (高频) 的该格笔数 ÷ 本时段全体量撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_sub100_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_sub100_cnt"), _c3(data, "open_cnt")), 1)

class L2c3OpenSub100AllN5(BaseFactor):
    """口径·开盘前100ms·占本时段全部 — 开盘前100ms (高频) 的该格笔数 ÷ 本时段全体量撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_OPEN_SUB100_ALL_N5"
    factor_name = "口径·开盘前100ms·占本时段全部·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "开盘前100ms (高频) 的该格笔数 ÷ 本时段全体量撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_sub100_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_sub100_cnt"), _c3(data, "open_cnt")), 5)

class L2c3OpenSub100AmtN1(BaseFactor):
    """口径·开盘前100ms·委托金额 — 开盘前100ms (高频) 的被撤订单的委托金额 (元), 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_OPEN_SUB100_AMT_N1"
    factor_name = "口径·开盘前100ms·委托金额·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "开盘前100ms (高频) 的被撤订单的委托金额 (元), 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_sub100_amt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "open_sub100_amt"), 1)

class L2c3OpenSub100AmtN5(BaseFactor):
    """口径·开盘前100ms·委托金额 — 开盘前100ms (高频) 的被撤订单的委托金额 (元), 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_OPEN_SUB100_AMT_N5"
    factor_name = "口径·开盘前100ms·委托金额·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "开盘前100ms (高频) 的被撤订单的委托金额 (元), 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_sub100_amt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "open_sub100_amt"), 5)

class L2c3OpenSub100AvgamtN1(BaseFactor):
    """口径·开盘前100ms·单笔委托额 — 开盘前100ms (高频) 的委托金额 ÷ 撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_OPEN_SUB100_AVGAMT_N1"
    factor_name = "口径·开盘前100ms·单笔委托额·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "开盘前100ms (高频) 的委托金额 ÷ 撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_sub100_amt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_sub100_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_sub100_amt"), _c3(data, "open_sub100_cnt")), 1)

class L2c3OpenSub100AvgamtN5(BaseFactor):
    """口径·开盘前100ms·单笔委托额 — 开盘前100ms (高频) 的委托金额 ÷ 撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_OPEN_SUB100_AVGAMT_N5"
    factor_name = "口径·开盘前100ms·单笔委托额·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "开盘前100ms (高频) 的委托金额 ÷ 撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_sub100_amt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_sub100_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_sub100_amt"), _c3(data, "open_sub100_cnt")), 5)

class L2c3OpenSub100CntN1(BaseFactor):
    """口径·开盘前100ms·笔数 — 开盘前100ms (高频) 的撤单笔数, 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_OPEN_SUB100_CNT_N1"
    factor_name = "口径·开盘前100ms·笔数·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "开盘前100ms (高频) 的撤单笔数, 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_sub100_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "open_sub100_cnt"), 1)

class L2c3OpenSub100CntN5(BaseFactor):
    """口径·开盘前100ms·笔数 — 开盘前100ms (高频) 的撤单笔数, 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_OPEN_SUB100_CNT_N5"
    factor_name = "口径·开盘前100ms·笔数·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "开盘前100ms (高频) 的撤单笔数, 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_sub100_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "open_sub100_cnt"), 5)

class L2c3OpenSub100FillN1(BaseFactor):
    """口径·开盘前100ms·已成交金额 — 开盘前100ms (高频) 的撤单前已成交金额 (元), 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_OPEN_SUB100_FILL_N1"
    factor_name = "口径·开盘前100ms·已成交金额·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "开盘前100ms (高频) 的撤单前已成交金额 (元), 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_sub100_fill", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "open_sub100_fill"), 1)

class L2c3OpenSub100FillN5(BaseFactor):
    """口径·开盘前100ms·已成交金额 — 开盘前100ms (高频) 的撤单前已成交金额 (元), 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_OPEN_SUB100_FILL_N5"
    factor_name = "口径·开盘前100ms·已成交金额·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "开盘前100ms (高频) 的撤单前已成交金额 (元), 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_sub100_fill", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "open_sub100_fill"), 5)

class L2c3OpenSub100FillratioN1(BaseFactor):
    """口径·开盘前100ms·成交率 — 开盘前100ms (高频) 的撤单前已成交金额 ÷ 委托金额, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_OPEN_SUB100_FILLRATIO_N1"
    factor_name = "口径·开盘前100ms·成交率·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "开盘前100ms (高频) 的撤单前已成交金额 ÷ 委托金额, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_sub100_fill", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_sub100_amt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_sub100_fill"), _c3(data, "open_sub100_amt")), 1)

class L2c3OpenSub100FillratioN5(BaseFactor):
    """口径·开盘前100ms·成交率 — 开盘前100ms (高频) 的撤单前已成交金额 ÷ 委托金额, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_OPEN_SUB100_FILLRATIO_N5"
    factor_name = "口径·开盘前100ms·成交率·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "开盘前100ms (高频) 的撤单前已成交金额 ÷ 委托金额, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_sub100_fill", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_sub100_amt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_sub100_fill"), _c3(data, "open_sub100_amt")), 5)

class L2c3OpenSub100FillshareN1(BaseFactor):
    """口径·开盘前100ms·已成交笔占比 — 开盘前100ms (高频) 的撤单前有过成交的笔数 ÷ 该格撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_OPEN_SUB100_FILLSHARE_N1"
    factor_name = "口径·开盘前100ms·已成交笔占比·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "开盘前100ms (高频) 的撤单前有过成交的笔数 ÷ 该格撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_sub100_fillcnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_sub100_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_sub100_fillcnt"), _c3(data, "open_sub100_cnt")), 1)

class L2c3OpenSub100FillshareN5(BaseFactor):
    """口径·开盘前100ms·已成交笔占比 — 开盘前100ms (高频) 的撤单前有过成交的笔数 ÷ 该格撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_OPEN_SUB100_FILLSHARE_N5"
    factor_name = "口径·开盘前100ms·已成交笔占比·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "开盘前100ms (高频) 的撤单前有过成交的笔数 ÷ 该格撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_sub100_fillcnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_sub100_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_sub100_fillcnt"), _c3(data, "open_sub100_cnt")), 5)

class L2c3OpenTinyS03AllN1(BaseFactor):
    """口径·开盘小单3秒·占本时段全部 — 开盘小单3秒 (机构) 的该格笔数 ÷ 本时段全体量撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_OPEN_TINY_S03_ALL_N1"
    factor_name = "口径·开盘小单3秒·占本时段全部·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "开盘小单3秒 (机构) 的该格笔数 ÷ 本时段全体量撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s03_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_tiny_s03_cnt"), _c3(data, "open_cnt")), 1)

class L2c3OpenTinyS03AllN5(BaseFactor):
    """口径·开盘小单3秒·占本时段全部 — 开盘小单3秒 (机构) 的该格笔数 ÷ 本时段全体量撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_OPEN_TINY_S03_ALL_N5"
    factor_name = "口径·开盘小单3秒·占本时段全部·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "开盘小单3秒 (机构) 的该格笔数 ÷ 本时段全体量撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s03_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_tiny_s03_cnt"), _c3(data, "open_cnt")), 5)

class L2c3OpenTinyS03AmtN1(BaseFactor):
    """口径·开盘小单3秒·委托金额 — 开盘小单3秒 (机构) 的被撤订单的委托金额 (元), 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_OPEN_TINY_S03_AMT_N1"
    factor_name = "口径·开盘小单3秒·委托金额·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "开盘小单3秒 (机构) 的被撤订单的委托金额 (元), 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s03_amt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "open_tiny_s03_amt"), 1)

class L2c3OpenTinyS03AmtN5(BaseFactor):
    """口径·开盘小单3秒·委托金额 — 开盘小单3秒 (机构) 的被撤订单的委托金额 (元), 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_OPEN_TINY_S03_AMT_N5"
    factor_name = "口径·开盘小单3秒·委托金额·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "开盘小单3秒 (机构) 的被撤订单的委托金额 (元), 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s03_amt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "open_tiny_s03_amt"), 5)

class L2c3OpenTinyS03AvgamtN1(BaseFactor):
    """口径·开盘小单3秒·单笔委托额 — 开盘小单3秒 (机构) 的委托金额 ÷ 撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_OPEN_TINY_S03_AVGAMT_N1"
    factor_name = "口径·开盘小单3秒·单笔委托额·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "开盘小单3秒 (机构) 的委托金额 ÷ 撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s03_amt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s03_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_tiny_s03_amt"), _c3(data, "open_tiny_s03_cnt")), 1)

class L2c3OpenTinyS03AvgamtN5(BaseFactor):
    """口径·开盘小单3秒·单笔委托额 — 开盘小单3秒 (机构) 的委托金额 ÷ 撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_OPEN_TINY_S03_AVGAMT_N5"
    factor_name = "口径·开盘小单3秒·单笔委托额·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "开盘小单3秒 (机构) 的委托金额 ÷ 撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s03_amt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s03_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_tiny_s03_amt"), _c3(data, "open_tiny_s03_cnt")), 5)

class L2c3OpenTinyS03CntN1(BaseFactor):
    """口径·开盘小单3秒·笔数 — 开盘小单3秒 (机构) 的撤单笔数, 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_OPEN_TINY_S03_CNT_N1"
    factor_name = "口径·开盘小单3秒·笔数·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "开盘小单3秒 (机构) 的撤单笔数, 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s03_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "open_tiny_s03_cnt"), 1)

class L2c3OpenTinyS03CntN5(BaseFactor):
    """口径·开盘小单3秒·笔数 — 开盘小单3秒 (机构) 的撤单笔数, 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_OPEN_TINY_S03_CNT_N5"
    factor_name = "口径·开盘小单3秒·笔数·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "开盘小单3秒 (机构) 的撤单笔数, 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s03_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "open_tiny_s03_cnt"), 5)

class L2c3OpenTinyS03FillN1(BaseFactor):
    """口径·开盘小单3秒·已成交金额 — 开盘小单3秒 (机构) 的撤单前已成交金额 (元), 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_OPEN_TINY_S03_FILL_N1"
    factor_name = "口径·开盘小单3秒·已成交金额·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "开盘小单3秒 (机构) 的撤单前已成交金额 (元), 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s03_fill", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "open_tiny_s03_fill"), 1)

class L2c3OpenTinyS03FillN5(BaseFactor):
    """口径·开盘小单3秒·已成交金额 — 开盘小单3秒 (机构) 的撤单前已成交金额 (元), 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_OPEN_TINY_S03_FILL_N5"
    factor_name = "口径·开盘小单3秒·已成交金额·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "开盘小单3秒 (机构) 的撤单前已成交金额 (元), 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s03_fill", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "open_tiny_s03_fill"), 5)

class L2c3OpenTinyS03FillratioN1(BaseFactor):
    """口径·开盘小单3秒·成交率 — 开盘小单3秒 (机构) 的撤单前已成交金额 ÷ 委托金额, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_OPEN_TINY_S03_FILLRATIO_N1"
    factor_name = "口径·开盘小单3秒·成交率·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "开盘小单3秒 (机构) 的撤单前已成交金额 ÷ 委托金额, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s03_fill", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s03_amt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_tiny_s03_fill"), _c3(data, "open_tiny_s03_amt")), 1)

class L2c3OpenTinyS03FillratioN5(BaseFactor):
    """口径·开盘小单3秒·成交率 — 开盘小单3秒 (机构) 的撤单前已成交金额 ÷ 委托金额, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_OPEN_TINY_S03_FILLRATIO_N5"
    factor_name = "口径·开盘小单3秒·成交率·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "开盘小单3秒 (机构) 的撤单前已成交金额 ÷ 委托金额, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s03_fill", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s03_amt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_tiny_s03_fill"), _c3(data, "open_tiny_s03_amt")), 5)

class L2c3OpenTinyS03FillshareN1(BaseFactor):
    """口径·开盘小单3秒·已成交笔占比 — 开盘小单3秒 (机构) 的撤单前有过成交的笔数 ÷ 该格撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_OPEN_TINY_S03_FILLSHARE_N1"
    factor_name = "口径·开盘小单3秒·已成交笔占比·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "开盘小单3秒 (机构) 的撤单前有过成交的笔数 ÷ 该格撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s03_fillcnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s03_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_tiny_s03_fillcnt"), _c3(data, "open_tiny_s03_cnt")), 1)

class L2c3OpenTinyS03FillshareN5(BaseFactor):
    """口径·开盘小单3秒·已成交笔占比 — 开盘小单3秒 (机构) 的撤单前有过成交的笔数 ÷ 该格撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_OPEN_TINY_S03_FILLSHARE_N5"
    factor_name = "口径·开盘小单3秒·已成交笔占比·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "开盘小单3秒 (机构) 的撤单前有过成交的笔数 ÷ 该格撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s03_fillcnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s03_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_tiny_s03_fillcnt"), _c3(data, "open_tiny_s03_cnt")), 5)

class L2c3OpenTinyS03OwnN1(BaseFactor):
    """口径·开盘小单3秒·占本档本时段 — 开盘小单3秒 (机构) 的该格笔数 ÷ 本体量档本时段撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_OPEN_TINY_S03_OWN_N1"
    factor_name = "口径·开盘小单3秒·占本档本时段·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "开盘小单3秒 (机构) 的该格笔数 ÷ 本体量档本时段撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s03_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_tiny_s03_cnt"), _c3(data, "open_tiny_cnt")), 1)

class L2c3OpenTinyS03OwnN5(BaseFactor):
    """口径·开盘小单3秒·占本档本时段 — 开盘小单3秒 (机构) 的该格笔数 ÷ 本体量档本时段撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_OPEN_TINY_S03_OWN_N5"
    factor_name = "口径·开盘小单3秒·占本档本时段·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "开盘小单3秒 (机构) 的该格笔数 ÷ 本体量档本时段撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s03_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_tiny_s03_cnt"), _c3(data, "open_tiny_cnt")), 5)

class L2c3OpenTinyS06AllN1(BaseFactor):
    """口径·开盘小单6秒·占本时段全部 — 开盘小单6秒 (机构) 的该格笔数 ÷ 本时段全体量撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_OPEN_TINY_S06_ALL_N1"
    factor_name = "口径·开盘小单6秒·占本时段全部·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "开盘小单6秒 (机构) 的该格笔数 ÷ 本时段全体量撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s06_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_tiny_s06_cnt"), _c3(data, "open_cnt")), 1)

class L2c3OpenTinyS06AllN5(BaseFactor):
    """口径·开盘小单6秒·占本时段全部 — 开盘小单6秒 (机构) 的该格笔数 ÷ 本时段全体量撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_OPEN_TINY_S06_ALL_N5"
    factor_name = "口径·开盘小单6秒·占本时段全部·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "开盘小单6秒 (机构) 的该格笔数 ÷ 本时段全体量撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s06_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_tiny_s06_cnt"), _c3(data, "open_cnt")), 5)

class L2c3OpenTinyS06AmtN1(BaseFactor):
    """口径·开盘小单6秒·委托金额 — 开盘小单6秒 (机构) 的被撤订单的委托金额 (元), 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_OPEN_TINY_S06_AMT_N1"
    factor_name = "口径·开盘小单6秒·委托金额·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "开盘小单6秒 (机构) 的被撤订单的委托金额 (元), 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s06_amt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "open_tiny_s06_amt"), 1)

class L2c3OpenTinyS06AmtN5(BaseFactor):
    """口径·开盘小单6秒·委托金额 — 开盘小单6秒 (机构) 的被撤订单的委托金额 (元), 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_OPEN_TINY_S06_AMT_N5"
    factor_name = "口径·开盘小单6秒·委托金额·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "开盘小单6秒 (机构) 的被撤订单的委托金额 (元), 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s06_amt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "open_tiny_s06_amt"), 5)

class L2c3OpenTinyS06AvgamtN1(BaseFactor):
    """口径·开盘小单6秒·单笔委托额 — 开盘小单6秒 (机构) 的委托金额 ÷ 撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_OPEN_TINY_S06_AVGAMT_N1"
    factor_name = "口径·开盘小单6秒·单笔委托额·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "开盘小单6秒 (机构) 的委托金额 ÷ 撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s06_amt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s06_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_tiny_s06_amt"), _c3(data, "open_tiny_s06_cnt")), 1)

class L2c3OpenTinyS06AvgamtN5(BaseFactor):
    """口径·开盘小单6秒·单笔委托额 — 开盘小单6秒 (机构) 的委托金额 ÷ 撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_OPEN_TINY_S06_AVGAMT_N5"
    factor_name = "口径·开盘小单6秒·单笔委托额·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "开盘小单6秒 (机构) 的委托金额 ÷ 撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s06_amt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s06_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_tiny_s06_amt"), _c3(data, "open_tiny_s06_cnt")), 5)

class L2c3OpenTinyS06CntN1(BaseFactor):
    """口径·开盘小单6秒·笔数 — 开盘小单6秒 (机构) 的撤单笔数, 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_OPEN_TINY_S06_CNT_N1"
    factor_name = "口径·开盘小单6秒·笔数·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "开盘小单6秒 (机构) 的撤单笔数, 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s06_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "open_tiny_s06_cnt"), 1)

class L2c3OpenTinyS06CntN5(BaseFactor):
    """口径·开盘小单6秒·笔数 — 开盘小单6秒 (机构) 的撤单笔数, 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_OPEN_TINY_S06_CNT_N5"
    factor_name = "口径·开盘小单6秒·笔数·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "开盘小单6秒 (机构) 的撤单笔数, 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s06_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "open_tiny_s06_cnt"), 5)

class L2c3OpenTinyS06FillN1(BaseFactor):
    """口径·开盘小单6秒·已成交金额 — 开盘小单6秒 (机构) 的撤单前已成交金额 (元), 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_OPEN_TINY_S06_FILL_N1"
    factor_name = "口径·开盘小单6秒·已成交金额·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "开盘小单6秒 (机构) 的撤单前已成交金额 (元), 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s06_fill", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "open_tiny_s06_fill"), 1)

class L2c3OpenTinyS06FillN5(BaseFactor):
    """口径·开盘小单6秒·已成交金额 — 开盘小单6秒 (机构) 的撤单前已成交金额 (元), 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_OPEN_TINY_S06_FILL_N5"
    factor_name = "口径·开盘小单6秒·已成交金额·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "开盘小单6秒 (机构) 的撤单前已成交金额 (元), 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s06_fill", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "open_tiny_s06_fill"), 5)

class L2c3OpenTinyS06FillratioN1(BaseFactor):
    """口径·开盘小单6秒·成交率 — 开盘小单6秒 (机构) 的撤单前已成交金额 ÷ 委托金额, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_OPEN_TINY_S06_FILLRATIO_N1"
    factor_name = "口径·开盘小单6秒·成交率·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "开盘小单6秒 (机构) 的撤单前已成交金额 ÷ 委托金额, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s06_fill", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s06_amt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_tiny_s06_fill"), _c3(data, "open_tiny_s06_amt")), 1)

class L2c3OpenTinyS06FillratioN5(BaseFactor):
    """口径·开盘小单6秒·成交率 — 开盘小单6秒 (机构) 的撤单前已成交金额 ÷ 委托金额, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_OPEN_TINY_S06_FILLRATIO_N5"
    factor_name = "口径·开盘小单6秒·成交率·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "开盘小单6秒 (机构) 的撤单前已成交金额 ÷ 委托金额, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s06_fill", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s06_amt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_tiny_s06_fill"), _c3(data, "open_tiny_s06_amt")), 5)

class L2c3OpenTinyS06FillshareN1(BaseFactor):
    """口径·开盘小单6秒·已成交笔占比 — 开盘小单6秒 (机构) 的撤单前有过成交的笔数 ÷ 该格撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_OPEN_TINY_S06_FILLSHARE_N1"
    factor_name = "口径·开盘小单6秒·已成交笔占比·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "开盘小单6秒 (机构) 的撤单前有过成交的笔数 ÷ 该格撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s06_fillcnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s06_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_tiny_s06_fillcnt"), _c3(data, "open_tiny_s06_cnt")), 1)

class L2c3OpenTinyS06FillshareN5(BaseFactor):
    """口径·开盘小单6秒·已成交笔占比 — 开盘小单6秒 (机构) 的撤单前有过成交的笔数 ÷ 该格撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_OPEN_TINY_S06_FILLSHARE_N5"
    factor_name = "口径·开盘小单6秒·已成交笔占比·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "开盘小单6秒 (机构) 的撤单前有过成交的笔数 ÷ 该格撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s06_fillcnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s06_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_tiny_s06_fillcnt"), _c3(data, "open_tiny_s06_cnt")), 5)

class L2c3OpenTinyS06OwnN1(BaseFactor):
    """口径·开盘小单6秒·占本档本时段 — 开盘小单6秒 (机构) 的该格笔数 ÷ 本体量档本时段撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_OPEN_TINY_S06_OWN_N1"
    factor_name = "口径·开盘小单6秒·占本档本时段·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "开盘小单6秒 (机构) 的该格笔数 ÷ 本体量档本时段撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s06_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_tiny_s06_cnt"), _c3(data, "open_tiny_cnt")), 1)

class L2c3OpenTinyS06OwnN5(BaseFactor):
    """口径·开盘小单6秒·占本档本时段 — 开盘小单6秒 (机构) 的该格笔数 ÷ 本体量档本时段撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_OPEN_TINY_S06_OWN_N5"
    factor_name = "口径·开盘小单6秒·占本档本时段·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "开盘小单6秒 (机构) 的该格笔数 ÷ 本体量档本时段撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s06_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_tiny_s06_cnt"), _c3(data, "open_tiny_cnt")), 5)

class L2c3OpenTinySub100AllN1(BaseFactor):
    """口径·开盘小单前100ms·占本时段全部 — 开盘小单前100ms (高频) 的该格笔数 ÷ 本时段全体量撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_OPEN_TINY_SUB100_ALL_N1"
    factor_name = "口径·开盘小单前100ms·占本时段全部·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "开盘小单前100ms (高频) 的该格笔数 ÷ 本时段全体量撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_sub100_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_tiny_sub100_cnt"), _c3(data, "open_cnt")), 1)

class L2c3OpenTinySub100AllN5(BaseFactor):
    """口径·开盘小单前100ms·占本时段全部 — 开盘小单前100ms (高频) 的该格笔数 ÷ 本时段全体量撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_OPEN_TINY_SUB100_ALL_N5"
    factor_name = "口径·开盘小单前100ms·占本时段全部·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "开盘小单前100ms (高频) 的该格笔数 ÷ 本时段全体量撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_sub100_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_tiny_sub100_cnt"), _c3(data, "open_cnt")), 5)

class L2c3OpenTinySub100AmtN1(BaseFactor):
    """口径·开盘小单前100ms·委托金额 — 开盘小单前100ms (高频) 的被撤订单的委托金额 (元), 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_OPEN_TINY_SUB100_AMT_N1"
    factor_name = "口径·开盘小单前100ms·委托金额·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "开盘小单前100ms (高频) 的被撤订单的委托金额 (元), 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_sub100_amt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "open_tiny_sub100_amt"), 1)

class L2c3OpenTinySub100AmtN5(BaseFactor):
    """口径·开盘小单前100ms·委托金额 — 开盘小单前100ms (高频) 的被撤订单的委托金额 (元), 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_OPEN_TINY_SUB100_AMT_N5"
    factor_name = "口径·开盘小单前100ms·委托金额·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "开盘小单前100ms (高频) 的被撤订单的委托金额 (元), 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_sub100_amt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "open_tiny_sub100_amt"), 5)

class L2c3OpenTinySub100AvgamtN1(BaseFactor):
    """口径·开盘小单前100ms·单笔委托额 — 开盘小单前100ms (高频) 的委托金额 ÷ 撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_OPEN_TINY_SUB100_AVGAMT_N1"
    factor_name = "口径·开盘小单前100ms·单笔委托额·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "开盘小单前100ms (高频) 的委托金额 ÷ 撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_sub100_amt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_sub100_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_tiny_sub100_amt"), _c3(data, "open_tiny_sub100_cnt")), 1)

class L2c3OpenTinySub100AvgamtN5(BaseFactor):
    """口径·开盘小单前100ms·单笔委托额 — 开盘小单前100ms (高频) 的委托金额 ÷ 撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_OPEN_TINY_SUB100_AVGAMT_N5"
    factor_name = "口径·开盘小单前100ms·单笔委托额·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "开盘小单前100ms (高频) 的委托金额 ÷ 撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_sub100_amt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_sub100_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_tiny_sub100_amt"), _c3(data, "open_tiny_sub100_cnt")), 5)

class L2c3OpenTinySub100CntN1(BaseFactor):
    """口径·开盘小单前100ms·笔数 — 开盘小单前100ms (高频) 的撤单笔数, 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_OPEN_TINY_SUB100_CNT_N1"
    factor_name = "口径·开盘小单前100ms·笔数·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "开盘小单前100ms (高频) 的撤单笔数, 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_sub100_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "open_tiny_sub100_cnt"), 1)

class L2c3OpenTinySub100CntN5(BaseFactor):
    """口径·开盘小单前100ms·笔数 — 开盘小单前100ms (高频) 的撤单笔数, 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_OPEN_TINY_SUB100_CNT_N5"
    factor_name = "口径·开盘小单前100ms·笔数·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "开盘小单前100ms (高频) 的撤单笔数, 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_sub100_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "open_tiny_sub100_cnt"), 5)

class L2c3OpenTinySub100FillN1(BaseFactor):
    """口径·开盘小单前100ms·已成交金额 — 开盘小单前100ms (高频) 的撤单前已成交金额 (元), 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_OPEN_TINY_SUB100_FILL_N1"
    factor_name = "口径·开盘小单前100ms·已成交金额·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "开盘小单前100ms (高频) 的撤单前已成交金额 (元), 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_sub100_fill", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "open_tiny_sub100_fill"), 1)

class L2c3OpenTinySub100FillN5(BaseFactor):
    """口径·开盘小单前100ms·已成交金额 — 开盘小单前100ms (高频) 的撤单前已成交金额 (元), 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_OPEN_TINY_SUB100_FILL_N5"
    factor_name = "口径·开盘小单前100ms·已成交金额·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "开盘小单前100ms (高频) 的撤单前已成交金额 (元), 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_sub100_fill", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "open_tiny_sub100_fill"), 5)

class L2c3OpenTinySub100FillratioN1(BaseFactor):
    """口径·开盘小单前100ms·成交率 — 开盘小单前100ms (高频) 的撤单前已成交金额 ÷ 委托金额, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_OPEN_TINY_SUB100_FILLRATIO_N1"
    factor_name = "口径·开盘小单前100ms·成交率·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "开盘小单前100ms (高频) 的撤单前已成交金额 ÷ 委托金额, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_sub100_fill", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_sub100_amt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_tiny_sub100_fill"), _c3(data, "open_tiny_sub100_amt")), 1)

class L2c3OpenTinySub100FillratioN5(BaseFactor):
    """口径·开盘小单前100ms·成交率 — 开盘小单前100ms (高频) 的撤单前已成交金额 ÷ 委托金额, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_OPEN_TINY_SUB100_FILLRATIO_N5"
    factor_name = "口径·开盘小单前100ms·成交率·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "开盘小单前100ms (高频) 的撤单前已成交金额 ÷ 委托金额, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_sub100_fill", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_sub100_amt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_tiny_sub100_fill"), _c3(data, "open_tiny_sub100_amt")), 5)

class L2c3OpenTinySub100FillshareN1(BaseFactor):
    """口径·开盘小单前100ms·已成交笔占比 — 开盘小单前100ms (高频) 的撤单前有过成交的笔数 ÷ 该格撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_OPEN_TINY_SUB100_FILLSHARE_N1"
    factor_name = "口径·开盘小单前100ms·已成交笔占比·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "开盘小单前100ms (高频) 的撤单前有过成交的笔数 ÷ 该格撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_sub100_fillcnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_sub100_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_tiny_sub100_fillcnt"), _c3(data, "open_tiny_sub100_cnt")), 1)

class L2c3OpenTinySub100FillshareN5(BaseFactor):
    """口径·开盘小单前100ms·已成交笔占比 — 开盘小单前100ms (高频) 的撤单前有过成交的笔数 ÷ 该格撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_OPEN_TINY_SUB100_FILLSHARE_N5"
    factor_name = "口径·开盘小单前100ms·已成交笔占比·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "开盘小单前100ms (高频) 的撤单前有过成交的笔数 ÷ 该格撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_sub100_fillcnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_sub100_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_tiny_sub100_fillcnt"), _c3(data, "open_tiny_sub100_cnt")), 5)

class L2c3OpenTinySub100OwnN1(BaseFactor):
    """口径·开盘小单前100ms·占本档本时段 — 开盘小单前100ms (高频) 的该格笔数 ÷ 本体量档本时段撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_OPEN_TINY_SUB100_OWN_N1"
    factor_name = "口径·开盘小单前100ms·占本档本时段·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "开盘小单前100ms (高频) 的该格笔数 ÷ 本体量档本时段撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_sub100_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_tiny_sub100_cnt"), _c3(data, "open_tiny_cnt")), 1)

class L2c3OpenTinySub100OwnN5(BaseFactor):
    """口径·开盘小单前100ms·占本档本时段 — 开盘小单前100ms (高频) 的该格笔数 ÷ 本体量档本时段撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_OPEN_TINY_SUB100_OWN_N5"
    factor_name = "口径·开盘小单前100ms·占本档本时段·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "开盘小单前100ms (高频) 的该格笔数 ÷ 本体量档本时段撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_sub100_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_tiny_sub100_cnt"), _c3(data, "open_tiny_cnt")), 5)

class L2c3OtherDiffOcN1(BaseFactor):
    """反证·开盘减尾盘小单其余存活段占全天小单·不平滑 — (开盘小单 − 开盘小单 1–10 秒) − (尾盘小单 − 尾盘小单 1–10 秒), 再 ÷ 全天小单撤单笔数; 其余存活段 = 1 秒以内或 10 秒以上, 占全天小单撤单的 70–84%。与节拍版 / 非节拍版三者分子相加正好等于全场第一名的分子。"""

    factor_code = "L2C3_OTHER_DIFF_OC_N1"
    factor_name = "反证·开盘减尾盘小单其余存活段占全天小单·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "(开盘小单其余存活段撤单笔数 − 尾盘小单其余存活段撤单笔数) ÷ 全天小单撤单笔数; 其余存活段 = 1 秒以内或 10 秒以上。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_rhy_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_rhy_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_norhy_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_norhy_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        op = _c3(data, "open_tiny_cnt") - _c3(data, "open_tiny_rhy_cnt") - _c3(data, "open_tiny_norhy_cnt")
        cl = _c3(data, "close_tiny_cnt") - _c3(data, "close_tiny_rhy_cnt") - _c3(data, "close_tiny_norhy_cnt")
        return _window_mean(_safe_ratio(op - cl, _c3(data, "tiny_cnt")), 1)

class L2c3OtherDiffOcN5(BaseFactor):
    """反证·开盘减尾盘小单其余存活段占全天小单·5日 — (开盘小单 − 开盘小单 1–10 秒) − (尾盘小单 − 尾盘小单 1–10 秒), 再 ÷ 全天小单撤单笔数; 其余存活段 = 1 秒以内或 10 秒以上, 占全天小单撤单的 70–84%。与节拍版 / 非节拍版三者分子相加正好等于全场第一名的分子。"""

    factor_code = "L2C3_OTHER_DIFF_OC_N5"
    factor_name = "反证·开盘减尾盘小单其余存活段占全天小单·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "(开盘小单其余存活段撤单笔数 − 尾盘小单其余存活段撤单笔数) ÷ 全天小单撤单笔数; 其余存活段 = 1 秒以内或 10 秒以上。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_rhy_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_rhy_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_norhy_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_norhy_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        op = _c3(data, "open_tiny_cnt") - _c3(data, "open_tiny_rhy_cnt") - _c3(data, "open_tiny_norhy_cnt")
        cl = _c3(data, "close_tiny_cnt") - _c3(data, "close_tiny_rhy_cnt") - _c3(data, "close_tiny_norhy_cnt")
        return _window_mean(_safe_ratio(op - cl, _c3(data, "tiny_cnt")), 5)

class L2c3OvernightS03N1(BaseFactor):
    """差值·隔夜3秒撤单比例·不平滑 — (今日开盘小单 3 秒撤单笔数 ÷ 今日全天小单撤单笔数) − (昨日尾盘小单 3 秒撤单笔数 ÷ 昨日全天小单撤单笔数), 跨夜的机构节拍份额变化, 当日值 (不平滑)。"""

    factor_code = "L2C3_OVERNIGHT_S03_N1"
    factor_name = "差值·隔夜3秒撤单比例·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "(今日开盘小单 3 秒撤单笔数 ÷ 今日全天小单撤单笔数) − (昨日尾盘小单 3 秒撤单笔数 ÷ 昨日全天小单撤单笔数), 跨夜的机构节拍份额变化, 当日值 (不平滑)。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s03_cnt", window=1 + 1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_s03_cnt", window=1 + 1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_cnt", window=1 + 1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        den = _c3(data, "tiny_cnt")
        today = _safe_ratio(_c3(data, "open_tiny_s03_cnt"), den)
        yest = _safe_ratio(_c3(data, "close_tiny_s03_cnt"), den).shift(1)   # 昨日尾盘 ÷ 昨日全天
        return _window_mean(today - yest, 1)

class L2c3OvernightS03N5(BaseFactor):
    """差值·隔夜3秒撤单比例·5日 — (今日开盘小单 3 秒撤单笔数 ÷ 今日全天小单撤单笔数) − (昨日尾盘小单 3 秒撤单笔数 ÷ 昨日全天小单撤单笔数), 跨夜的机构节拍份额变化, 5 日均值。"""

    factor_code = "L2C3_OVERNIGHT_S03_N5"
    factor_name = "差值·隔夜3秒撤单比例·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "(今日开盘小单 3 秒撤单笔数 ÷ 今日全天小单撤单笔数) − (昨日尾盘小单 3 秒撤单笔数 ÷ 昨日全天小单撤单笔数), 跨夜的机构节拍份额变化, 5 日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s03_cnt", window=5 + 1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_s03_cnt", window=5 + 1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_cnt", window=5 + 1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        den = _c3(data, "tiny_cnt")
        today = _safe_ratio(_c3(data, "open_tiny_s03_cnt"), den)
        yest = _safe_ratio(_c3(data, "close_tiny_s03_cnt"), den).shift(1)   # 昨日尾盘 ÷ 昨日全天
        return _window_mean(today - yest, 5)

class L2c3PureAN1(BaseFactor):
    """口径·纯机构 A — 小单 3 秒撤单笔数 ÷ 小单四分之一秒撤单笔数 (全天), 剔除高频后的小单机构特征, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_PURE_A_N1"
    factor_name = "口径·纯机构A·3秒比四分之一秒·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单 3 秒撤单笔数 ÷ 小单四分之一秒撤单笔数 (全天), 剔除高频后的小单机构特征, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_s03_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_quarter_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_s03_cnt"), _c3(data, "tiny_quarter_cnt")), 1)

class L2c3PureAN5(BaseFactor):
    """口径·纯机构 A — 小单 3 秒撤单笔数 ÷ 小单四分之一秒撤单笔数 (全天), 剔除高频后的小单机构特征, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_PURE_A_N5"
    factor_name = "口径·纯机构A·3秒比四分之一秒·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单 3 秒撤单笔数 ÷ 小单四分之一秒撤单笔数 (全天), 剔除高频后的小单机构特征, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_s03_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_quarter_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_s03_cnt"), _c3(data, "tiny_quarter_cnt")), 5)

class L2c3PureAAvgamtN1(BaseFactor):
    """口径·纯机构 A·单笔委托额 — 小单 3 秒单笔委托额 ÷ 小单四分之一秒单笔委托额 (全天), 机构节拍的单子相对高频节拍单子的大小, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_PURE_A_AVGAMT_N1"
    factor_name = "口径·纯机构A·单笔委托额·3秒比四分之一秒·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单 3 秒单笔委托额 ÷ 小单四分之一秒单笔委托额 (全天), 机构节拍的单子相对高频节拍单子的大小, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_s03_amt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_s03_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_quarter_amt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_quarter_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        s03 = _safe_ratio(_c3(data, "tiny_s03_amt"), _c3(data, "tiny_s03_cnt"))
        qtr = _safe_ratio(_c3(data, "tiny_quarter_amt"), _c3(data, "tiny_quarter_cnt"))
        return _window_mean(_safe_ratio(s03, qtr), 1)

class L2c3PureAAvgamtN5(BaseFactor):
    """口径·纯机构 A·单笔委托额 — 小单 3 秒单笔委托额 ÷ 小单四分之一秒单笔委托额 (全天), 机构节拍的单子相对高频节拍单子的大小, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_PURE_A_AVGAMT_N5"
    factor_name = "口径·纯机构A·单笔委托额·3秒比四分之一秒·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单 3 秒单笔委托额 ÷ 小单四分之一秒单笔委托额 (全天), 机构节拍的单子相对高频节拍单子的大小, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_s03_amt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_s03_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_quarter_amt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_quarter_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        s03 = _safe_ratio(_c3(data, "tiny_s03_amt"), _c3(data, "tiny_s03_cnt"))
        qtr = _safe_ratio(_c3(data, "tiny_quarter_amt"), _c3(data, "tiny_quarter_cnt"))
        return _window_mean(_safe_ratio(s03, qtr), 5)

class L2c3PureBN1(BaseFactor):
    """口径·纯机构 B — (开盘小单 3 秒占开盘小单撤单) ÷ (尾盘小单 3 秒占尾盘小单撤单), 剔除不那么纯粹的 3 秒交易, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_PURE_B_N1"
    factor_name = "口径·纯机构B·开盘3秒比尾盘3秒·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "(开盘小单 3 秒占开盘小单撤单) ÷ (尾盘小单 3 秒占尾盘小单撤单), 剔除不那么纯粹的 3 秒交易, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s03_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_s03_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_safe_ratio(_c3(data, "open_tiny_s03_cnt"), _c3(data, "open_tiny_cnt")), _safe_ratio(_c3(data, "close_tiny_s03_cnt"), _c3(data, "close_tiny_cnt"))), 1)

class L2c3PureBN5(BaseFactor):
    """口径·纯机构 B — (开盘小单 3 秒占开盘小单撤单) ÷ (尾盘小单 3 秒占尾盘小单撤单), 剔除不那么纯粹的 3 秒交易, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_PURE_B_N5"
    factor_name = "口径·纯机构B·开盘3秒比尾盘3秒·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "(开盘小单 3 秒占开盘小单撤单) ÷ (尾盘小单 3 秒占尾盘小单撤单), 剔除不那么纯粹的 3 秒交易, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s03_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_s03_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_safe_ratio(_c3(data, "open_tiny_s03_cnt"), _c3(data, "open_tiny_cnt")), _safe_ratio(_c3(data, "close_tiny_s03_cnt"), _c3(data, "close_tiny_cnt"))), 5)

class L2c3RhyAvgamtN1(BaseFactor):
    """反证·小单节拍单笔委托额·不平滑 — 全天小单节拍撤单的委托金额 ÷ 笔数。"""

    factor_code = "L2C3_RHY_AVGAMT_N1"
    factor_name = "反证·小单节拍单笔委托额·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单节拍撤单的委托金额 ÷ 笔数。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_rhy_amt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_rhy_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_rhy_amt"), _c3(data, "tiny_rhy_cnt")), 1)

class L2c3RhyAvgamtN5(BaseFactor):
    """反证·小单节拍单笔委托额·5日 — 全天小单节拍撤单的委托金额 ÷ 笔数。"""

    factor_code = "L2C3_RHY_AVGAMT_N5"
    factor_name = "反证·小单节拍单笔委托额·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单节拍撤单的委托金额 ÷ 笔数。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_rhy_amt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_rhy_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_rhy_amt"), _c3(data, "tiny_rhy_cnt")), 5)

class L2c3RhyCntN1(BaseFactor):
    """反证·小单节拍笔数·不平滑 — 全天小单节拍撤单笔数 (水平量对照)。"""

    factor_code = "L2C3_RHY_CNT_N1"
    factor_name = "反证·小单节拍笔数·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单节拍撤单笔数 (水平量对照)。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_rhy_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "tiny_rhy_cnt"), 1)

class L2c3RhyCntN5(BaseFactor):
    """反证·小单节拍笔数·5日 — 全天小单节拍撤单笔数 (水平量对照)。"""

    factor_code = "L2C3_RHY_CNT_N5"
    factor_name = "反证·小单节拍笔数·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单节拍撤单笔数 (水平量对照)。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_rhy_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "tiny_rhy_cnt"), 5)

class L2c3RhyDiffOcN1(BaseFactor):
    """反证·开盘减尾盘小单节拍占全天小单·不平滑 — (开盘小单节拍撤单笔数 − 尾盘小单节拍撤单笔数) ÷ 全天小单撤单笔数; 节拍 = 存活 1–10 秒且落在节拍点 ±10ms 内。非节拍版的对照组。"""

    factor_code = "L2C3_RHY_DIFF_OC_N1"
    factor_name = "反证·开盘减尾盘小单节拍占全天小单·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "(开盘小单节拍撤单笔数 − 尾盘小单节拍撤单笔数) ÷ 全天小单撤单笔数; 节拍 = 存活 1–10 秒且落在节拍点 ±10ms 内。非节拍版的对照组。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_rhy_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_rhy_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_tiny_rhy_cnt") - _c3(data, "close_tiny_rhy_cnt"), _c3(data, "tiny_cnt")), 1)

class L2c3RhyDiffOcN5(BaseFactor):
    """反证·开盘减尾盘小单节拍占全天小单·5日 — (开盘小单节拍撤单笔数 − 尾盘小单节拍撤单笔数) ÷ 全天小单撤单笔数; 节拍 = 存活 1–10 秒且落在节拍点 ±10ms 内。非节拍版的对照组。"""

    factor_code = "L2C3_RHY_DIFF_OC_N5"
    factor_name = "反证·开盘减尾盘小单节拍占全天小单·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "(开盘小单节拍撤单笔数 − 尾盘小单节拍撤单笔数) ÷ 全天小单撤单笔数; 节拍 = 存活 1–10 秒且落在节拍点 ±10ms 内。非节拍版的对照组。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_rhy_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_rhy_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_tiny_rhy_cnt") - _c3(data, "close_tiny_rhy_cnt"), _c3(data, "tiny_cnt")), 5)

class L2c3RhyDiffOcOwnN1(BaseFactor):
    """反证·开盘减尾盘小单节拍占全天节拍·不平滑 — (开盘小单节拍撤单笔数 − 尾盘小单节拍撤单笔数) ÷ 全天小单节拍撤单笔数; 与非节拍版严格对称。"""

    factor_code = "L2C3_RHY_DIFF_OC_OWN_N1"
    factor_name = "反证·开盘减尾盘小单节拍占全天节拍·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "(开盘小单节拍撤单笔数 − 尾盘小单节拍撤单笔数) ÷ 全天小单节拍撤单笔数; 与非节拍版严格对称。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_rhy_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_rhy_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_rhy_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_tiny_rhy_cnt") - _c3(data, "close_tiny_rhy_cnt"), _c3(data, "tiny_rhy_cnt")), 1)

class L2c3RhyDiffOcOwnN5(BaseFactor):
    """反证·开盘减尾盘小单节拍占全天节拍·5日 — (开盘小单节拍撤单笔数 − 尾盘小单节拍撤单笔数) ÷ 全天小单节拍撤单笔数; 与非节拍版严格对称。"""

    factor_code = "L2C3_RHY_DIFF_OC_OWN_N5"
    factor_name = "反证·开盘减尾盘小单节拍占全天节拍·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "(开盘小单节拍撤单笔数 − 尾盘小单节拍撤单笔数) ÷ 全天小单节拍撤单笔数; 与非节拍版严格对称。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_rhy_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_rhy_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_rhy_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_tiny_rhy_cnt") - _c3(data, "close_tiny_rhy_cnt"), _c3(data, "tiny_rhy_cnt")), 5)

class L2c3SmallIntAllN1(BaseFactor):
    """口径·中小单整数秒·占本时段全部 — 中小单整数秒 (机构 (第二章改判)) 的该格笔数 ÷ 本时段全体量撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_SMALL_INT_ALL_N1"
    factor_name = "口径·中小单整数秒·占本时段全部·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "中小单整数秒 (机构 (第二章改判)) 的该格笔数 ÷ 本时段全体量撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_small_int_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_auc_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_mid_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "small_int_cnt"), _c3(data, "auc_cnt") + _c3(data, "open_cnt") + _c3(data, "mid_cnt") + _c3(data, "close_cnt")), 1)

class L2c3SmallIntAllN5(BaseFactor):
    """口径·中小单整数秒·占本时段全部 — 中小单整数秒 (机构 (第二章改判)) 的该格笔数 ÷ 本时段全体量撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_SMALL_INT_ALL_N5"
    factor_name = "口径·中小单整数秒·占本时段全部·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "中小单整数秒 (机构 (第二章改判)) 的该格笔数 ÷ 本时段全体量撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_small_int_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_auc_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_mid_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "small_int_cnt"), _c3(data, "auc_cnt") + _c3(data, "open_cnt") + _c3(data, "mid_cnt") + _c3(data, "close_cnt")), 5)

class L2c3SmallIntAmtN1(BaseFactor):
    """口径·中小单整数秒·委托金额 — 中小单整数秒 (机构 (第二章改判)) 的被撤订单的委托金额 (元), 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_SMALL_INT_AMT_N1"
    factor_name = "口径·中小单整数秒·委托金额·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "中小单整数秒 (机构 (第二章改判)) 的被撤订单的委托金额 (元), 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_small_int_amt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "small_int_amt"), 1)

class L2c3SmallIntAmtN5(BaseFactor):
    """口径·中小单整数秒·委托金额 — 中小单整数秒 (机构 (第二章改判)) 的被撤订单的委托金额 (元), 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_SMALL_INT_AMT_N5"
    factor_name = "口径·中小单整数秒·委托金额·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "中小单整数秒 (机构 (第二章改判)) 的被撤订单的委托金额 (元), 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_small_int_amt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "small_int_amt"), 5)

class L2c3SmallIntAvgamtN1(BaseFactor):
    """口径·中小单整数秒·单笔委托额 — 中小单整数秒 (机构 (第二章改判)) 的委托金额 ÷ 撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_SMALL_INT_AVGAMT_N1"
    factor_name = "口径·中小单整数秒·单笔委托额·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "中小单整数秒 (机构 (第二章改判)) 的委托金额 ÷ 撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_small_int_amt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_small_int_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "small_int_amt"), _c3(data, "small_int_cnt")), 1)

class L2c3SmallIntAvgamtN5(BaseFactor):
    """口径·中小单整数秒·单笔委托额 — 中小单整数秒 (机构 (第二章改判)) 的委托金额 ÷ 撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_SMALL_INT_AVGAMT_N5"
    factor_name = "口径·中小单整数秒·单笔委托额·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "中小单整数秒 (机构 (第二章改判)) 的委托金额 ÷ 撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_small_int_amt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_small_int_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "small_int_amt"), _c3(data, "small_int_cnt")), 5)

class L2c3SmallIntCntN1(BaseFactor):
    """口径·中小单整数秒·笔数 — 中小单整数秒 (机构 (第二章改判)) 的撤单笔数, 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_SMALL_INT_CNT_N1"
    factor_name = "口径·中小单整数秒·笔数·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "中小单整数秒 (机构 (第二章改判)) 的撤单笔数, 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_small_int_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "small_int_cnt"), 1)

class L2c3SmallIntCntN5(BaseFactor):
    """口径·中小单整数秒·笔数 — 中小单整数秒 (机构 (第二章改判)) 的撤单笔数, 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_SMALL_INT_CNT_N5"
    factor_name = "口径·中小单整数秒·笔数·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "中小单整数秒 (机构 (第二章改判)) 的撤单笔数, 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_small_int_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "small_int_cnt"), 5)

class L2c3SmallIntFillN1(BaseFactor):
    """口径·中小单整数秒·已成交金额 — 中小单整数秒 (机构 (第二章改判)) 的撤单前已成交金额 (元), 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_SMALL_INT_FILL_N1"
    factor_name = "口径·中小单整数秒·已成交金额·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "中小单整数秒 (机构 (第二章改判)) 的撤单前已成交金额 (元), 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_small_int_fill", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "small_int_fill"), 1)

class L2c3SmallIntFillN5(BaseFactor):
    """口径·中小单整数秒·已成交金额 — 中小单整数秒 (机构 (第二章改判)) 的撤单前已成交金额 (元), 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_SMALL_INT_FILL_N5"
    factor_name = "口径·中小单整数秒·已成交金额·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "中小单整数秒 (机构 (第二章改判)) 的撤单前已成交金额 (元), 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_small_int_fill", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "small_int_fill"), 5)

class L2c3SmallIntFillratioN1(BaseFactor):
    """口径·中小单整数秒·成交率 — 中小单整数秒 (机构 (第二章改判)) 的撤单前已成交金额 ÷ 委托金额, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_SMALL_INT_FILLRATIO_N1"
    factor_name = "口径·中小单整数秒·成交率·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "中小单整数秒 (机构 (第二章改判)) 的撤单前已成交金额 ÷ 委托金额, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_small_int_fill", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_small_int_amt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "small_int_fill"), _c3(data, "small_int_amt")), 1)

class L2c3SmallIntFillratioN5(BaseFactor):
    """口径·中小单整数秒·成交率 — 中小单整数秒 (机构 (第二章改判)) 的撤单前已成交金额 ÷ 委托金额, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_SMALL_INT_FILLRATIO_N5"
    factor_name = "口径·中小单整数秒·成交率·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "中小单整数秒 (机构 (第二章改判)) 的撤单前已成交金额 ÷ 委托金额, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_small_int_fill", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_small_int_amt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "small_int_fill"), _c3(data, "small_int_amt")), 5)

class L2c3SmallIntFillshareN1(BaseFactor):
    """口径·中小单整数秒·已成交笔占比 — 中小单整数秒 (机构 (第二章改判)) 的撤单前有过成交的笔数 ÷ 该格撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_SMALL_INT_FILLSHARE_N1"
    factor_name = "口径·中小单整数秒·已成交笔占比·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "中小单整数秒 (机构 (第二章改判)) 的撤单前有过成交的笔数 ÷ 该格撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_small_int_fillcnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_small_int_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "small_int_fillcnt"), _c3(data, "small_int_cnt")), 1)

class L2c3SmallIntFillshareN5(BaseFactor):
    """口径·中小单整数秒·已成交笔占比 — 中小单整数秒 (机构 (第二章改判)) 的撤单前有过成交的笔数 ÷ 该格撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_SMALL_INT_FILLSHARE_N5"
    factor_name = "口径·中小单整数秒·已成交笔占比·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "中小单整数秒 (机构 (第二章改判)) 的撤单前有过成交的笔数 ÷ 该格撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_small_int_fillcnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_small_int_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "small_int_fillcnt"), _c3(data, "small_int_cnt")), 5)

class L2c3SmallIntOwnN1(BaseFactor):
    """口径·中小单整数秒·占本档本时段 — 中小单整数秒 (机构 (第二章改判)) 的该格笔数 ÷ 本体量档本时段撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_SMALL_INT_OWN_N1"
    factor_name = "口径·中小单整数秒·占本档本时段·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "中小单整数秒 (机构 (第二章改判)) 的该格笔数 ÷ 本体量档本时段撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_small_int_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_small_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "small_int_cnt"), _c3(data, "small_cnt")), 1)

class L2c3SmallIntOwnN5(BaseFactor):
    """口径·中小单整数秒·占本档本时段 — 中小单整数秒 (机构 (第二章改判)) 的该格笔数 ÷ 本体量档本时段撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_SMALL_INT_OWN_N5"
    factor_name = "口径·中小单整数秒·占本档本时段·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "中小单整数秒 (机构 (第二章改判)) 的该格笔数 ÷ 本体量档本时段撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_small_int_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_small_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "small_int_cnt"), _c3(data, "small_cnt")), 5)

class L2c3SmartN1(BaseFactor):
    """口径·聪明高频 — (开盘小单前 100ms 占开盘小单撤单) ÷ (尾盘同口径), 开盘薄流动性期敢撤的高频, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_SMART_N1"
    factor_name = "口径·聪明高频·开盘100ms比尾盘100ms·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "(开盘小单前 100ms 占开盘小单撤单) ÷ (尾盘同口径), 开盘薄流动性期敢撤的高频, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_sub100_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_sub100_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_safe_ratio(_c3(data, "open_tiny_sub100_cnt"), _c3(data, "open_tiny_cnt")), _safe_ratio(_c3(data, "close_tiny_sub100_cnt"), _c3(data, "close_tiny_cnt"))), 1)

class L2c3SmartN5(BaseFactor):
    """口径·聪明高频 — (开盘小单前 100ms 占开盘小单撤单) ÷ (尾盘同口径), 开盘薄流动性期敢撤的高频, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_SMART_N5"
    factor_name = "口径·聪明高频·开盘100ms比尾盘100ms·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "(开盘小单前 100ms 占开盘小单撤单) ÷ (尾盘同口径), 开盘薄流动性期敢撤的高频, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_sub100_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_sub100_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_safe_ratio(_c3(data, "open_tiny_sub100_cnt"), _c3(data, "open_tiny_cnt")), _safe_ratio(_c3(data, "close_tiny_sub100_cnt"), _c3(data, "close_tiny_cnt"))), 5)

class L2c3SvAmtshareGt30MN1(BaseFactor):
    """时长·小单≥30分金额占全天小单金额·不平滑 — 全天小单存活 ≥30分 的委托金额 ÷ 全天小单委托金额, 当日值 (不平滑)。"""

    factor_code = "L2C3_SV_AMTSHARE_GT30M_N1"
    factor_name = "时长·小单≥30分金额占全天小单金额·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单存活 ≥30分 的委托金额 ÷ 全天小单委托金额, 当日值 (不平滑)。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_gt30m_amt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_amt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_gt30m_amt"), _c3(data, "tiny_amt")), 1)

class L2c3SvAmtshareGt30MN5(BaseFactor):
    """时长·小单≥30分金额占全天小单金额·5日 — 全天小单存活 ≥30分 的委托金额 ÷ 全天小单委托金额, 5 日均值。"""

    factor_code = "L2C3_SV_AMTSHARE_GT30M_N5"
    factor_name = "时长·小单≥30分金额占全天小单金额·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单存活 ≥30分 的委托金额 ÷ 全天小单委托金额, 5 日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_gt30m_amt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_amt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_gt30m_amt"), _c3(data, "tiny_amt")), 5)

class L2c3SvAmtshareLt1SN1(BaseFactor):
    """时长·小单<1秒金额占全天小单金额·不平滑 — 全天小单存活 <1秒 的委托金额 ÷ 全天小单委托金额, 当日值 (不平滑)。"""

    factor_code = "L2C3_SV_AMTSHARE_LT1S_N1"
    factor_name = "时长·小单<1秒金额占全天小单金额·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单存活 <1秒 的委托金额 ÷ 全天小单委托金额, 当日值 (不平滑)。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_lt1s_amt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_amt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_lt1s_amt"), _c3(data, "tiny_amt")), 1)

class L2c3SvAmtshareLt1SN5(BaseFactor):
    """时长·小单<1秒金额占全天小单金额·5日 — 全天小单存活 <1秒 的委托金额 ÷ 全天小单委托金额, 5 日均值。"""

    factor_code = "L2C3_SV_AMTSHARE_LT1S_N5"
    factor_name = "时长·小单<1秒金额占全天小单金额·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单存活 <1秒 的委托金额 ÷ 全天小单委托金额, 5 日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_lt1s_amt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_amt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_lt1s_amt"), _c3(data, "tiny_amt")), 5)

class L2c3SvAmtshareM1030N1(BaseFactor):
    """时长·小单10–30分金额占全天小单金额·不平滑 — 全天小单存活 10–30分 的委托金额 ÷ 全天小单委托金额, 当日值 (不平滑)。"""

    factor_code = "L2C3_SV_AMTSHARE_M10_30_N1"
    factor_name = "时长·小单10–30分金额占全天小单金额·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单存活 10–30分 的委托金额 ÷ 全天小单委托金额, 当日值 (不平滑)。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_m10_30_amt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_amt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_m10_30_amt"), _c3(data, "tiny_amt")), 1)

class L2c3SvAmtshareM1030N5(BaseFactor):
    """时长·小单10–30分金额占全天小单金额·5日 — 全天小单存活 10–30分 的委托金额 ÷ 全天小单委托金额, 5 日均值。"""

    factor_code = "L2C3_SV_AMTSHARE_M10_30_N5"
    factor_name = "时长·小单10–30分金额占全天小单金额·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单存活 10–30分 的委托金额 ÷ 全天小单委托金额, 5 日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_m10_30_amt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_amt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_m10_30_amt"), _c3(data, "tiny_amt")), 5)

class L2c3SvAmtshareM110N1(BaseFactor):
    """时长·小单1–10分金额占全天小单金额·不平滑 — 全天小单存活 1–10分 的委托金额 ÷ 全天小单委托金额, 当日值 (不平滑)。"""

    factor_code = "L2C3_SV_AMTSHARE_M1_10_N1"
    factor_name = "时长·小单1–10分金额占全天小单金额·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单存活 1–10分 的委托金额 ÷ 全天小单委托金额, 当日值 (不平滑)。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_m1_10_amt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_amt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_m1_10_amt"), _c3(data, "tiny_amt")), 1)

class L2c3SvAmtshareM110N5(BaseFactor):
    """时长·小单1–10分金额占全天小单金额·5日 — 全天小单存活 1–10分 的委托金额 ÷ 全天小单委托金额, 5 日均值。"""

    factor_code = "L2C3_SV_AMTSHARE_M1_10_N5"
    factor_name = "时长·小单1–10分金额占全天小单金额·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单存活 1–10分 的委托金额 ÷ 全天小单委托金额, 5 日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_m1_10_amt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_amt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_m1_10_amt"), _c3(data, "tiny_amt")), 5)

class L2c3SvAmtshareS1030N1(BaseFactor):
    """时长·小单10–30秒金额占全天小单金额·不平滑 — 全天小单存活 10–30秒 的委托金额 ÷ 全天小单委托金额, 当日值 (不平滑)。"""

    factor_code = "L2C3_SV_AMTSHARE_S10_30_N1"
    factor_name = "时长·小单10–30秒金额占全天小单金额·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单存活 10–30秒 的委托金额 ÷ 全天小单委托金额, 当日值 (不平滑)。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_s10_30_amt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_amt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_s10_30_amt"), _c3(data, "tiny_amt")), 1)

class L2c3SvAmtshareS1030N5(BaseFactor):
    """时长·小单10–30秒金额占全天小单金额·5日 — 全天小单存活 10–30秒 的委托金额 ÷ 全天小单委托金额, 5 日均值。"""

    factor_code = "L2C3_SV_AMTSHARE_S10_30_N5"
    factor_name = "时长·小单10–30秒金额占全天小单金额·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单存活 10–30秒 的委托金额 ÷ 全天小单委托金额, 5 日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_s10_30_amt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_amt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_s10_30_amt"), _c3(data, "tiny_amt")), 5)

class L2c3SvAmtshareS110N1(BaseFactor):
    """时长·小单1–10秒金额占全天小单金额·不平滑 — 全天小单存活 1–10秒 的委托金额 ÷ 全天小单委托金额, 当日值 (不平滑)。"""

    factor_code = "L2C3_SV_AMTSHARE_S1_10_N1"
    factor_name = "时长·小单1–10秒金额占全天小单金额·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单存活 1–10秒 的委托金额 ÷ 全天小单委托金额, 当日值 (不平滑)。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_s1_10_amt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_amt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_s1_10_amt"), _c3(data, "tiny_amt")), 1)

class L2c3SvAmtshareS110N5(BaseFactor):
    """时长·小单1–10秒金额占全天小单金额·5日 — 全天小单存活 1–10秒 的委托金额 ÷ 全天小单委托金额, 5 日均值。"""

    factor_code = "L2C3_SV_AMTSHARE_S1_10_N5"
    factor_name = "时长·小单1–10秒金额占全天小单金额·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单存活 1–10秒 的委托金额 ÷ 全天小单委托金额, 5 日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_s1_10_amt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_amt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_s1_10_amt"), _c3(data, "tiny_amt")), 5)

class L2c3SvAmtshareS3060N1(BaseFactor):
    """时长·小单30–60秒金额占全天小单金额·不平滑 — 全天小单存活 30–60秒 的委托金额 ÷ 全天小单委托金额, 当日值 (不平滑)。"""

    factor_code = "L2C3_SV_AMTSHARE_S30_60_N1"
    factor_name = "时长·小单30–60秒金额占全天小单金额·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单存活 30–60秒 的委托金额 ÷ 全天小单委托金额, 当日值 (不平滑)。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_s30_60_amt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_amt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_s30_60_amt"), _c3(data, "tiny_amt")), 1)

class L2c3SvAmtshareS3060N5(BaseFactor):
    """时长·小单30–60秒金额占全天小单金额·5日 — 全天小单存活 30–60秒 的委托金额 ÷ 全天小单委托金额, 5 日均值。"""

    factor_code = "L2C3_SV_AMTSHARE_S30_60_N5"
    factor_name = "时长·小单30–60秒金额占全天小单金额·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单存活 30–60秒 的委托金额 ÷ 全天小单委托金额, 5 日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_s30_60_amt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_amt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_s30_60_amt"), _c3(data, "tiny_amt")), 5)

class L2c3SvAmtGt30MN1(BaseFactor):
    """时长·小单≥30分委托金额·不平滑 — 全天小单存活 ≥30分 的被撤订单委托金额 (元), 当日值 (不平滑)。"""

    factor_code = "L2C3_SV_AMT_GT30M_N1"
    factor_name = "时长·小单≥30分委托金额·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单存活 ≥30分 的被撤订单委托金额 (元), 当日值 (不平滑)。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_gt30m_amt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "tiny_gt30m_amt"), 1)

class L2c3SvAmtGt30MN5(BaseFactor):
    """时长·小单≥30分委托金额·5日 — 全天小单存活 ≥30分 的被撤订单委托金额 (元), 5 日均值。"""

    factor_code = "L2C3_SV_AMT_GT30M_N5"
    factor_name = "时长·小单≥30分委托金额·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单存活 ≥30分 的被撤订单委托金额 (元), 5 日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_gt30m_amt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "tiny_gt30m_amt"), 5)

class L2c3SvAmtLt1SN1(BaseFactor):
    """时长·小单<1秒委托金额·不平滑 — 全天小单存活 <1秒 的被撤订单委托金额 (元), 当日值 (不平滑)。"""

    factor_code = "L2C3_SV_AMT_LT1S_N1"
    factor_name = "时长·小单<1秒委托金额·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单存活 <1秒 的被撤订单委托金额 (元), 当日值 (不平滑)。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_lt1s_amt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "tiny_lt1s_amt"), 1)

class L2c3SvAmtLt1SN5(BaseFactor):
    """时长·小单<1秒委托金额·5日 — 全天小单存活 <1秒 的被撤订单委托金额 (元), 5 日均值。"""

    factor_code = "L2C3_SV_AMT_LT1S_N5"
    factor_name = "时长·小单<1秒委托金额·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单存活 <1秒 的被撤订单委托金额 (元), 5 日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_lt1s_amt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "tiny_lt1s_amt"), 5)

class L2c3SvAmtM1030N1(BaseFactor):
    """时长·小单10–30分委托金额·不平滑 — 全天小单存活 10–30分 的被撤订单委托金额 (元), 当日值 (不平滑)。"""

    factor_code = "L2C3_SV_AMT_M10_30_N1"
    factor_name = "时长·小单10–30分委托金额·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单存活 10–30分 的被撤订单委托金额 (元), 当日值 (不平滑)。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_m10_30_amt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "tiny_m10_30_amt"), 1)

class L2c3SvAmtM1030N5(BaseFactor):
    """时长·小单10–30分委托金额·5日 — 全天小单存活 10–30分 的被撤订单委托金额 (元), 5 日均值。"""

    factor_code = "L2C3_SV_AMT_M10_30_N5"
    factor_name = "时长·小单10–30分委托金额·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单存活 10–30分 的被撤订单委托金额 (元), 5 日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_m10_30_amt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "tiny_m10_30_amt"), 5)

class L2c3SvAmtM110N1(BaseFactor):
    """时长·小单1–10分委托金额·不平滑 — 全天小单存活 1–10分 的被撤订单委托金额 (元), 当日值 (不平滑)。"""

    factor_code = "L2C3_SV_AMT_M1_10_N1"
    factor_name = "时长·小单1–10分委托金额·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单存活 1–10分 的被撤订单委托金额 (元), 当日值 (不平滑)。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_m1_10_amt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "tiny_m1_10_amt"), 1)

class L2c3SvAmtM110N5(BaseFactor):
    """时长·小单1–10分委托金额·5日 — 全天小单存活 1–10分 的被撤订单委托金额 (元), 5 日均值。"""

    factor_code = "L2C3_SV_AMT_M1_10_N5"
    factor_name = "时长·小单1–10分委托金额·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单存活 1–10分 的被撤订单委托金额 (元), 5 日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_m1_10_amt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "tiny_m1_10_amt"), 5)

class L2c3SvAmtS1030N1(BaseFactor):
    """时长·小单10–30秒委托金额·不平滑 — 全天小单存活 10–30秒 的被撤订单委托金额 (元), 当日值 (不平滑)。"""

    factor_code = "L2C3_SV_AMT_S10_30_N1"
    factor_name = "时长·小单10–30秒委托金额·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单存活 10–30秒 的被撤订单委托金额 (元), 当日值 (不平滑)。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_s10_30_amt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "tiny_s10_30_amt"), 1)

class L2c3SvAmtS1030N5(BaseFactor):
    """时长·小单10–30秒委托金额·5日 — 全天小单存活 10–30秒 的被撤订单委托金额 (元), 5 日均值。"""

    factor_code = "L2C3_SV_AMT_S10_30_N5"
    factor_name = "时长·小单10–30秒委托金额·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单存活 10–30秒 的被撤订单委托金额 (元), 5 日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_s10_30_amt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "tiny_s10_30_amt"), 5)

class L2c3SvAmtS110N1(BaseFactor):
    """时长·小单1–10秒委托金额·不平滑 — 全天小单存活 1–10秒 的被撤订单委托金额 (元), 当日值 (不平滑)。"""

    factor_code = "L2C3_SV_AMT_S1_10_N1"
    factor_name = "时长·小单1–10秒委托金额·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单存活 1–10秒 的被撤订单委托金额 (元), 当日值 (不平滑)。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_s1_10_amt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "tiny_s1_10_amt"), 1)

class L2c3SvAmtS110N5(BaseFactor):
    """时长·小单1–10秒委托金额·5日 — 全天小单存活 1–10秒 的被撤订单委托金额 (元), 5 日均值。"""

    factor_code = "L2C3_SV_AMT_S1_10_N5"
    factor_name = "时长·小单1–10秒委托金额·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单存活 1–10秒 的被撤订单委托金额 (元), 5 日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_s1_10_amt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "tiny_s1_10_amt"), 5)

class L2c3SvAmtS3060N1(BaseFactor):
    """时长·小单30–60秒委托金额·不平滑 — 全天小单存活 30–60秒 的被撤订单委托金额 (元), 当日值 (不平滑)。"""

    factor_code = "L2C3_SV_AMT_S30_60_N1"
    factor_name = "时长·小单30–60秒委托金额·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单存活 30–60秒 的被撤订单委托金额 (元), 当日值 (不平滑)。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_s30_60_amt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "tiny_s30_60_amt"), 1)

class L2c3SvAmtS3060N5(BaseFactor):
    """时长·小单30–60秒委托金额·5日 — 全天小单存活 30–60秒 的被撤订单委托金额 (元), 5 日均值。"""

    factor_code = "L2C3_SV_AMT_S30_60_N5"
    factor_name = "时长·小单30–60秒委托金额·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单存活 30–60秒 的被撤订单委托金额 (元), 5 日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_s30_60_amt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "tiny_s30_60_amt"), 5)

class L2c3SvAvgamtGt30MN1(BaseFactor):
    """时长·小单≥30分单笔委托额·不平滑 — 全天小单存活 ≥30分 的委托金额 ÷ 笔数, 当日值 (不平滑)。"""

    factor_code = "L2C3_SV_AVGAMT_GT30M_N1"
    factor_name = "时长·小单≥30分单笔委托额·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单存活 ≥30分 的委托金额 ÷ 笔数, 当日值 (不平滑)。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_gt30m_amt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_gt30m_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_gt30m_amt"), _c3(data, "tiny_gt30m_cnt")), 1)

class L2c3SvAvgamtGt30MN5(BaseFactor):
    """时长·小单≥30分单笔委托额·5日 — 全天小单存活 ≥30分 的委托金额 ÷ 笔数, 5 日均值。"""

    factor_code = "L2C3_SV_AVGAMT_GT30M_N5"
    factor_name = "时长·小单≥30分单笔委托额·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单存活 ≥30分 的委托金额 ÷ 笔数, 5 日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_gt30m_amt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_gt30m_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_gt30m_amt"), _c3(data, "tiny_gt30m_cnt")), 5)

class L2c3SvAvgamtLt1SN1(BaseFactor):
    """时长·小单<1秒单笔委托额·不平滑 — 全天小单存活 <1秒 的委托金额 ÷ 笔数, 当日值 (不平滑)。"""

    factor_code = "L2C3_SV_AVGAMT_LT1S_N1"
    factor_name = "时长·小单<1秒单笔委托额·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单存活 <1秒 的委托金额 ÷ 笔数, 当日值 (不平滑)。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_lt1s_amt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_lt1s_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_lt1s_amt"), _c3(data, "tiny_lt1s_cnt")), 1)

class L2c3SvAvgamtLt1SN5(BaseFactor):
    """时长·小单<1秒单笔委托额·5日 — 全天小单存活 <1秒 的委托金额 ÷ 笔数, 5 日均值。"""

    factor_code = "L2C3_SV_AVGAMT_LT1S_N5"
    factor_name = "时长·小单<1秒单笔委托额·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单存活 <1秒 的委托金额 ÷ 笔数, 5 日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_lt1s_amt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_lt1s_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_lt1s_amt"), _c3(data, "tiny_lt1s_cnt")), 5)

class L2c3SvAvgamtM1030N1(BaseFactor):
    """时长·小单10–30分单笔委托额·不平滑 — 全天小单存活 10–30分 的委托金额 ÷ 笔数, 当日值 (不平滑)。"""

    factor_code = "L2C3_SV_AVGAMT_M10_30_N1"
    factor_name = "时长·小单10–30分单笔委托额·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单存活 10–30分 的委托金额 ÷ 笔数, 当日值 (不平滑)。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_m10_30_amt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_m10_30_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_m10_30_amt"), _c3(data, "tiny_m10_30_cnt")), 1)

class L2c3SvAvgamtM1030N5(BaseFactor):
    """时长·小单10–30分单笔委托额·5日 — 全天小单存活 10–30分 的委托金额 ÷ 笔数, 5 日均值。"""

    factor_code = "L2C3_SV_AVGAMT_M10_30_N5"
    factor_name = "时长·小单10–30分单笔委托额·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单存活 10–30分 的委托金额 ÷ 笔数, 5 日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_m10_30_amt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_m10_30_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_m10_30_amt"), _c3(data, "tiny_m10_30_cnt")), 5)

class L2c3SvAvgamtM110N1(BaseFactor):
    """时长·小单1–10分单笔委托额·不平滑 — 全天小单存活 1–10分 的委托金额 ÷ 笔数, 当日值 (不平滑)。"""

    factor_code = "L2C3_SV_AVGAMT_M1_10_N1"
    factor_name = "时长·小单1–10分单笔委托额·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单存活 1–10分 的委托金额 ÷ 笔数, 当日值 (不平滑)。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_m1_10_amt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_m1_10_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_m1_10_amt"), _c3(data, "tiny_m1_10_cnt")), 1)

class L2c3SvAvgamtM110N5(BaseFactor):
    """时长·小单1–10分单笔委托额·5日 — 全天小单存活 1–10分 的委托金额 ÷ 笔数, 5 日均值。"""

    factor_code = "L2C3_SV_AVGAMT_M1_10_N5"
    factor_name = "时长·小单1–10分单笔委托额·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单存活 1–10分 的委托金额 ÷ 笔数, 5 日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_m1_10_amt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_m1_10_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_m1_10_amt"), _c3(data, "tiny_m1_10_cnt")), 5)

class L2c3SvAvgamtS1030N1(BaseFactor):
    """时长·小单10–30秒单笔委托额·不平滑 — 全天小单存活 10–30秒 的委托金额 ÷ 笔数, 当日值 (不平滑)。"""

    factor_code = "L2C3_SV_AVGAMT_S10_30_N1"
    factor_name = "时长·小单10–30秒单笔委托额·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单存活 10–30秒 的委托金额 ÷ 笔数, 当日值 (不平滑)。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_s10_30_amt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_s10_30_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_s10_30_amt"), _c3(data, "tiny_s10_30_cnt")), 1)

class L2c3SvAvgamtS1030N5(BaseFactor):
    """时长·小单10–30秒单笔委托额·5日 — 全天小单存活 10–30秒 的委托金额 ÷ 笔数, 5 日均值。"""

    factor_code = "L2C3_SV_AVGAMT_S10_30_N5"
    factor_name = "时长·小单10–30秒单笔委托额·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单存活 10–30秒 的委托金额 ÷ 笔数, 5 日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_s10_30_amt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_s10_30_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_s10_30_amt"), _c3(data, "tiny_s10_30_cnt")), 5)

class L2c3SvAvgamtS110N1(BaseFactor):
    """时长·小单1–10秒单笔委托额·不平滑 — 全天小单存活 1–10秒 的委托金额 ÷ 笔数, 当日值 (不平滑)。"""

    factor_code = "L2C3_SV_AVGAMT_S1_10_N1"
    factor_name = "时长·小单1–10秒单笔委托额·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单存活 1–10秒 的委托金额 ÷ 笔数, 当日值 (不平滑)。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_s1_10_amt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_s1_10_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_s1_10_amt"), _c3(data, "tiny_s1_10_cnt")), 1)

class L2c3SvAvgamtS110N5(BaseFactor):
    """时长·小单1–10秒单笔委托额·5日 — 全天小单存活 1–10秒 的委托金额 ÷ 笔数, 5 日均值。"""

    factor_code = "L2C3_SV_AVGAMT_S1_10_N5"
    factor_name = "时长·小单1–10秒单笔委托额·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单存活 1–10秒 的委托金额 ÷ 笔数, 5 日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_s1_10_amt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_s1_10_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_s1_10_amt"), _c3(data, "tiny_s1_10_cnt")), 5)

class L2c3SvAvgamtS3060N1(BaseFactor):
    """时长·小单30–60秒单笔委托额·不平滑 — 全天小单存活 30–60秒 的委托金额 ÷ 笔数, 当日值 (不平滑)。"""

    factor_code = "L2C3_SV_AVGAMT_S30_60_N1"
    factor_name = "时长·小单30–60秒单笔委托额·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单存活 30–60秒 的委托金额 ÷ 笔数, 当日值 (不平滑)。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_s30_60_amt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_s30_60_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_s30_60_amt"), _c3(data, "tiny_s30_60_cnt")), 1)

class L2c3SvAvgamtS3060N5(BaseFactor):
    """时长·小单30–60秒单笔委托额·5日 — 全天小单存活 30–60秒 的委托金额 ÷ 笔数, 5 日均值。"""

    factor_code = "L2C3_SV_AVGAMT_S30_60_N5"
    factor_name = "时长·小单30–60秒单笔委托额·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单存活 30–60秒 的委托金额 ÷ 笔数, 5 日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_s30_60_amt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_s30_60_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_s30_60_amt"), _c3(data, "tiny_s30_60_cnt")), 5)

class L2c3SvDiffamtGt30MN1(BaseFactor):
    """时长·开盘减尾盘小单≥30分金额占全天小单金额·不平滑 — (开盘小单存活 ≥30分 的委托金额 − 尾盘同档) ÷ 全天小单委托金额, 当日值 (不平滑)。"""

    factor_code = "L2C3_SV_DIFFAMT_GT30M_N1"
    factor_name = "时长·开盘减尾盘小单≥30分金额占全天小单金额·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "(开盘小单存活 ≥30分 的委托金额 − 尾盘同档) ÷ 全天小单委托金额, 当日值 (不平滑)。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_gt30m_amt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_gt30m_amt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_amt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_tiny_gt30m_amt") - _c3(data, "close_tiny_gt30m_amt"), _c3(data, "tiny_amt")), 1)

class L2c3SvDiffamtGt30MN5(BaseFactor):
    """时长·开盘减尾盘小单≥30分金额占全天小单金额·5日 — (开盘小单存活 ≥30分 的委托金额 − 尾盘同档) ÷ 全天小单委托金额, 5 日均值。"""

    factor_code = "L2C3_SV_DIFFAMT_GT30M_N5"
    factor_name = "时长·开盘减尾盘小单≥30分金额占全天小单金额·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "(开盘小单存活 ≥30分 的委托金额 − 尾盘同档) ÷ 全天小单委托金额, 5 日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_gt30m_amt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_gt30m_amt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_amt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_tiny_gt30m_amt") - _c3(data, "close_tiny_gt30m_amt"), _c3(data, "tiny_amt")), 5)

class L2c3SvDiffamtLt1SN1(BaseFactor):
    """时长·开盘减尾盘小单<1秒金额占全天小单金额·不平滑 — (开盘小单存活 <1秒 的委托金额 − 尾盘同档) ÷ 全天小单委托金额, 当日值 (不平滑)。"""

    factor_code = "L2C3_SV_DIFFAMT_LT1S_N1"
    factor_name = "时长·开盘减尾盘小单<1秒金额占全天小单金额·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "(开盘小单存活 <1秒 的委托金额 − 尾盘同档) ÷ 全天小单委托金额, 当日值 (不平滑)。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_lt1s_amt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_lt1s_amt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_amt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_tiny_lt1s_amt") - _c3(data, "close_tiny_lt1s_amt"), _c3(data, "tiny_amt")), 1)

class L2c3SvDiffamtLt1SN5(BaseFactor):
    """时长·开盘减尾盘小单<1秒金额占全天小单金额·5日 — (开盘小单存活 <1秒 的委托金额 − 尾盘同档) ÷ 全天小单委托金额, 5 日均值。"""

    factor_code = "L2C3_SV_DIFFAMT_LT1S_N5"
    factor_name = "时长·开盘减尾盘小单<1秒金额占全天小单金额·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "(开盘小单存活 <1秒 的委托金额 − 尾盘同档) ÷ 全天小单委托金额, 5 日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_lt1s_amt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_lt1s_amt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_amt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_tiny_lt1s_amt") - _c3(data, "close_tiny_lt1s_amt"), _c3(data, "tiny_amt")), 5)

class L2c3SvDiffamtM1030N1(BaseFactor):
    """时长·开盘减尾盘小单10–30分金额占全天小单金额·不平滑 — (开盘小单存活 10–30分 的委托金额 − 尾盘同档) ÷ 全天小单委托金额, 当日值 (不平滑)。"""

    factor_code = "L2C3_SV_DIFFAMT_M10_30_N1"
    factor_name = "时长·开盘减尾盘小单10–30分金额占全天小单金额·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "(开盘小单存活 10–30分 的委托金额 − 尾盘同档) ÷ 全天小单委托金额, 当日值 (不平滑)。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_m10_30_amt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_m10_30_amt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_amt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_tiny_m10_30_amt") - _c3(data, "close_tiny_m10_30_amt"), _c3(data, "tiny_amt")), 1)

class L2c3SvDiffamtM1030N5(BaseFactor):
    """时长·开盘减尾盘小单10–30分金额占全天小单金额·5日 — (开盘小单存活 10–30分 的委托金额 − 尾盘同档) ÷ 全天小单委托金额, 5 日均值。"""

    factor_code = "L2C3_SV_DIFFAMT_M10_30_N5"
    factor_name = "时长·开盘减尾盘小单10–30分金额占全天小单金额·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "(开盘小单存活 10–30分 的委托金额 − 尾盘同档) ÷ 全天小单委托金额, 5 日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_m10_30_amt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_m10_30_amt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_amt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_tiny_m10_30_amt") - _c3(data, "close_tiny_m10_30_amt"), _c3(data, "tiny_amt")), 5)

class L2c3SvDiffamtM110N1(BaseFactor):
    """时长·开盘减尾盘小单1–10分金额占全天小单金额·不平滑 — (开盘小单存活 1–10分 的委托金额 − 尾盘同档) ÷ 全天小单委托金额, 当日值 (不平滑)。"""

    factor_code = "L2C3_SV_DIFFAMT_M1_10_N1"
    factor_name = "时长·开盘减尾盘小单1–10分金额占全天小单金额·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "(开盘小单存活 1–10分 的委托金额 − 尾盘同档) ÷ 全天小单委托金额, 当日值 (不平滑)。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_m1_10_amt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_m1_10_amt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_amt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_tiny_m1_10_amt") - _c3(data, "close_tiny_m1_10_amt"), _c3(data, "tiny_amt")), 1)

class L2c3SvDiffamtM110N5(BaseFactor):
    """时长·开盘减尾盘小单1–10分金额占全天小单金额·5日 — (开盘小单存活 1–10分 的委托金额 − 尾盘同档) ÷ 全天小单委托金额, 5 日均值。"""

    factor_code = "L2C3_SV_DIFFAMT_M1_10_N5"
    factor_name = "时长·开盘减尾盘小单1–10分金额占全天小单金额·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "(开盘小单存活 1–10分 的委托金额 − 尾盘同档) ÷ 全天小单委托金额, 5 日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_m1_10_amt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_m1_10_amt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_amt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_tiny_m1_10_amt") - _c3(data, "close_tiny_m1_10_amt"), _c3(data, "tiny_amt")), 5)

class L2c3SvDiffamtS1030N1(BaseFactor):
    """时长·开盘减尾盘小单10–30秒金额占全天小单金额·不平滑 — (开盘小单存活 10–30秒 的委托金额 − 尾盘同档) ÷ 全天小单委托金额, 当日值 (不平滑)。"""

    factor_code = "L2C3_SV_DIFFAMT_S10_30_N1"
    factor_name = "时长·开盘减尾盘小单10–30秒金额占全天小单金额·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "(开盘小单存活 10–30秒 的委托金额 − 尾盘同档) ÷ 全天小单委托金额, 当日值 (不平滑)。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s10_30_amt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_s10_30_amt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_amt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_tiny_s10_30_amt") - _c3(data, "close_tiny_s10_30_amt"), _c3(data, "tiny_amt")), 1)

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

class L2c3SvDiffamtS110N1(BaseFactor):
    """时长·开盘减尾盘小单1–10秒金额占全天小单金额·不平滑 — (开盘小单存活 1–10秒 的委托金额 − 尾盘同档) ÷ 全天小单委托金额, 当日值 (不平滑)。"""

    factor_code = "L2C3_SV_DIFFAMT_S1_10_N1"
    factor_name = "时长·开盘减尾盘小单1–10秒金额占全天小单金额·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "(开盘小单存活 1–10秒 的委托金额 − 尾盘同档) ÷ 全天小单委托金额, 当日值 (不平滑)。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s1_10_amt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_s1_10_amt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_amt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_tiny_s1_10_amt") - _c3(data, "close_tiny_s1_10_amt"), _c3(data, "tiny_amt")), 1)

class L2c3SvDiffamtS110N5(BaseFactor):
    """时长·开盘减尾盘小单1–10秒金额占全天小单金额·5日 — (开盘小单存活 1–10秒 的委托金额 − 尾盘同档) ÷ 全天小单委托金额, 5 日均值。"""

    factor_code = "L2C3_SV_DIFFAMT_S1_10_N5"
    factor_name = "时长·开盘减尾盘小单1–10秒金额占全天小单金额·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "(开盘小单存活 1–10秒 的委托金额 − 尾盘同档) ÷ 全天小单委托金额, 5 日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s1_10_amt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_s1_10_amt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_amt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_tiny_s1_10_amt") - _c3(data, "close_tiny_s1_10_amt"), _c3(data, "tiny_amt")), 5)

class L2c3SvDiffamtS3060N1(BaseFactor):
    """时长·开盘减尾盘小单30–60秒金额占全天小单金额·不平滑 — (开盘小单存活 30–60秒 的委托金额 − 尾盘同档) ÷ 全天小单委托金额, 当日值 (不平滑)。"""

    factor_code = "L2C3_SV_DIFFAMT_S30_60_N1"
    factor_name = "时长·开盘减尾盘小单30–60秒金额占全天小单金额·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "(开盘小单存活 30–60秒 的委托金额 − 尾盘同档) ÷ 全天小单委托金额, 当日值 (不平滑)。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s30_60_amt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_s30_60_amt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_amt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_tiny_s30_60_amt") - _c3(data, "close_tiny_s30_60_amt"), _c3(data, "tiny_amt")), 1)

class L2c3SvDiffamtS3060N5(BaseFactor):
    """时长·开盘减尾盘小单30–60秒金额占全天小单金额·5日 — (开盘小单存活 30–60秒 的委托金额 − 尾盘同档) ÷ 全天小单委托金额, 5 日均值。"""

    factor_code = "L2C3_SV_DIFFAMT_S30_60_N5"
    factor_name = "时长·开盘减尾盘小单30–60秒金额占全天小单金额·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "(开盘小单存活 30–60秒 的委托金额 − 尾盘同档) ÷ 全天小单委托金额, 5 日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s30_60_amt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_s30_60_amt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_amt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_tiny_s30_60_amt") - _c3(data, "close_tiny_s30_60_amt"), _c3(data, "tiny_amt")), 5)

class L2c3SvDiffGt30MN1(BaseFactor):
    """时长·开盘减尾盘小单≥30分占全天小单·不平滑 — (开盘小单存活 ≥30分 的撤单笔数 − 尾盘同档) ÷ 全天小单撤单笔数, 当日值 (不平滑)。与冠军因子同构, 七档分子相加正好等于冠军的分子。"""

    factor_code = "L2C3_SV_DIFF_GT30M_N1"
    factor_name = "时长·开盘减尾盘小单≥30分占全天小单·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "(开盘小单存活 ≥30分 的撤单笔数 − 尾盘同档) ÷ 全天小单撤单笔数, 当日值 (不平滑)。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_gt30m_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_gt30m_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_tiny_gt30m_cnt") - _c3(data, "close_tiny_gt30m_cnt"), _c3(data, "tiny_cnt")), 1)

class L2c3SvDiffGt30MN5(BaseFactor):
    """时长·开盘减尾盘小单≥30分占全天小单·5日 — (开盘小单存活 ≥30分 的撤单笔数 − 尾盘同档) ÷ 全天小单撤单笔数, 5 日均值。与冠军因子同构, 七档分子相加正好等于冠军的分子。"""

    factor_code = "L2C3_SV_DIFF_GT30M_N5"
    factor_name = "时长·开盘减尾盘小单≥30分占全天小单·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "(开盘小单存活 ≥30分 的撤单笔数 − 尾盘同档) ÷ 全天小单撤单笔数, 5 日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_gt30m_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_gt30m_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_tiny_gt30m_cnt") - _c3(data, "close_tiny_gt30m_cnt"), _c3(data, "tiny_cnt")), 5)

class L2c3SvDiffLt1SN1(BaseFactor):
    """时长·开盘减尾盘小单<1秒占全天小单·不平滑 — (开盘小单存活 <1秒 的撤单笔数 − 尾盘同档) ÷ 全天小单撤单笔数, 当日值 (不平滑)。与冠军因子同构, 七档分子相加正好等于冠军的分子。"""

    factor_code = "L2C3_SV_DIFF_LT1S_N1"
    factor_name = "时长·开盘减尾盘小单<1秒占全天小单·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "(开盘小单存活 <1秒 的撤单笔数 − 尾盘同档) ÷ 全天小单撤单笔数, 当日值 (不平滑)。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_lt1s_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_lt1s_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_tiny_lt1s_cnt") - _c3(data, "close_tiny_lt1s_cnt"), _c3(data, "tiny_cnt")), 1)

class L2c3SvDiffLt1SN5(BaseFactor):
    """时长·开盘减尾盘小单<1秒占全天小单·5日 — (开盘小单存活 <1秒 的撤单笔数 − 尾盘同档) ÷ 全天小单撤单笔数, 5 日均值。与冠军因子同构, 七档分子相加正好等于冠军的分子。"""

    factor_code = "L2C3_SV_DIFF_LT1S_N5"
    factor_name = "时长·开盘减尾盘小单<1秒占全天小单·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "(开盘小单存活 <1秒 的撤单笔数 − 尾盘同档) ÷ 全天小单撤单笔数, 5 日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_lt1s_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_lt1s_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_tiny_lt1s_cnt") - _c3(data, "close_tiny_lt1s_cnt"), _c3(data, "tiny_cnt")), 5)

class L2c3SvDiffM1030N1(BaseFactor):
    """时长·开盘减尾盘小单10–30分占全天小单·不平滑 — (开盘小单存活 10–30分 的撤单笔数 − 尾盘同档) ÷ 全天小单撤单笔数, 当日值 (不平滑)。与冠军因子同构, 七档分子相加正好等于冠军的分子。"""

    factor_code = "L2C3_SV_DIFF_M10_30_N1"
    factor_name = "时长·开盘减尾盘小单10–30分占全天小单·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "(开盘小单存活 10–30分 的撤单笔数 − 尾盘同档) ÷ 全天小单撤单笔数, 当日值 (不平滑)。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_m10_30_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_m10_30_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_tiny_m10_30_cnt") - _c3(data, "close_tiny_m10_30_cnt"), _c3(data, "tiny_cnt")), 1)

class L2c3SvDiffM1030N5(BaseFactor):
    """时长·开盘减尾盘小单10–30分占全天小单·5日 — (开盘小单存活 10–30分 的撤单笔数 − 尾盘同档) ÷ 全天小单撤单笔数, 5 日均值。与冠军因子同构, 七档分子相加正好等于冠军的分子。"""

    factor_code = "L2C3_SV_DIFF_M10_30_N5"
    factor_name = "时长·开盘减尾盘小单10–30分占全天小单·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "(开盘小单存活 10–30分 的撤单笔数 − 尾盘同档) ÷ 全天小单撤单笔数, 5 日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_m10_30_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_m10_30_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_tiny_m10_30_cnt") - _c3(data, "close_tiny_m10_30_cnt"), _c3(data, "tiny_cnt")), 5)

class L2c3SvDiffM110N1(BaseFactor):
    """时长·开盘减尾盘小单1–10分占全天小单·不平滑 — (开盘小单存活 1–10分 的撤单笔数 − 尾盘同档) ÷ 全天小单撤单笔数, 当日值 (不平滑)。与冠军因子同构, 七档分子相加正好等于冠军的分子。"""

    factor_code = "L2C3_SV_DIFF_M1_10_N1"
    factor_name = "时长·开盘减尾盘小单1–10分占全天小单·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "(开盘小单存活 1–10分 的撤单笔数 − 尾盘同档) ÷ 全天小单撤单笔数, 当日值 (不平滑)。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_m1_10_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_m1_10_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_tiny_m1_10_cnt") - _c3(data, "close_tiny_m1_10_cnt"), _c3(data, "tiny_cnt")), 1)

class L2c3SvDiffM110N5(BaseFactor):
    """时长·开盘减尾盘小单1–10分占全天小单·5日 — (开盘小单存活 1–10分 的撤单笔数 − 尾盘同档) ÷ 全天小单撤单笔数, 5 日均值。与冠军因子同构, 七档分子相加正好等于冠军的分子。"""

    factor_code = "L2C3_SV_DIFF_M1_10_N5"
    factor_name = "时长·开盘减尾盘小单1–10分占全天小单·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "(开盘小单存活 1–10分 的撤单笔数 − 尾盘同档) ÷ 全天小单撤单笔数, 5 日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_m1_10_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_m1_10_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_tiny_m1_10_cnt") - _c3(data, "close_tiny_m1_10_cnt"), _c3(data, "tiny_cnt")), 5)

class L2c3SvDiffS1030N1(BaseFactor):
    """时长·开盘减尾盘小单10–30秒占全天小单·不平滑 — (开盘小单存活 10–30秒 的撤单笔数 − 尾盘同档) ÷ 全天小单撤单笔数, 当日值 (不平滑)。与冠军因子同构, 七档分子相加正好等于冠军的分子。"""

    factor_code = "L2C3_SV_DIFF_S10_30_N1"
    factor_name = "时长·开盘减尾盘小单10–30秒占全天小单·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "(开盘小单存活 10–30秒 的撤单笔数 − 尾盘同档) ÷ 全天小单撤单笔数, 当日值 (不平滑)。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s10_30_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_s10_30_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_tiny_s10_30_cnt") - _c3(data, "close_tiny_s10_30_cnt"), _c3(data, "tiny_cnt")), 1)

class L2c3SvDiffS1030N5(BaseFactor):
    """时长·开盘减尾盘小单10–30秒占全天小单·5日 — (开盘小单存活 10–30秒 的撤单笔数 − 尾盘同档) ÷ 全天小单撤单笔数, 5 日均值。与冠军因子同构, 七档分子相加正好等于冠军的分子。"""

    factor_code = "L2C3_SV_DIFF_S10_30_N5"
    factor_name = "时长·开盘减尾盘小单10–30秒占全天小单·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "(开盘小单存活 10–30秒 的撤单笔数 − 尾盘同档) ÷ 全天小单撤单笔数, 5 日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s10_30_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_s10_30_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_tiny_s10_30_cnt") - _c3(data, "close_tiny_s10_30_cnt"), _c3(data, "tiny_cnt")), 5)

class L2c3SvDiffS110N1(BaseFactor):
    """时长·开盘减尾盘小单1–10秒占全天小单·不平滑 — (开盘小单存活 1–10秒 的撤单笔数 − 尾盘同档) ÷ 全天小单撤单笔数, 当日值 (不平滑)。与冠军因子同构, 七档分子相加正好等于冠军的分子。"""

    factor_code = "L2C3_SV_DIFF_S1_10_N1"
    factor_name = "时长·开盘减尾盘小单1–10秒占全天小单·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "(开盘小单存活 1–10秒 的撤单笔数 − 尾盘同档) ÷ 全天小单撤单笔数, 当日值 (不平滑)。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s1_10_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_s1_10_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_tiny_s1_10_cnt") - _c3(data, "close_tiny_s1_10_cnt"), _c3(data, "tiny_cnt")), 1)

class L2c3SvDiffS110N5(BaseFactor):
    """时长·开盘减尾盘小单1–10秒占全天小单·5日 — (开盘小单存活 1–10秒 的撤单笔数 − 尾盘同档) ÷ 全天小单撤单笔数, 5 日均值。与冠军因子同构, 七档分子相加正好等于冠军的分子。"""

    factor_code = "L2C3_SV_DIFF_S1_10_N5"
    factor_name = "时长·开盘减尾盘小单1–10秒占全天小单·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "(开盘小单存活 1–10秒 的撤单笔数 − 尾盘同档) ÷ 全天小单撤单笔数, 5 日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s1_10_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_s1_10_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_tiny_s1_10_cnt") - _c3(data, "close_tiny_s1_10_cnt"), _c3(data, "tiny_cnt")), 5)

class L2c3SvDiffS3060N1(BaseFactor):
    """时长·开盘减尾盘小单30–60秒占全天小单·不平滑 — (开盘小单存活 30–60秒 的撤单笔数 − 尾盘同档) ÷ 全天小单撤单笔数, 当日值 (不平滑)。与冠军因子同构, 七档分子相加正好等于冠军的分子。"""

    factor_code = "L2C3_SV_DIFF_S30_60_N1"
    factor_name = "时长·开盘减尾盘小单30–60秒占全天小单·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "(开盘小单存活 30–60秒 的撤单笔数 − 尾盘同档) ÷ 全天小单撤单笔数, 当日值 (不平滑)。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s30_60_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_s30_60_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_tiny_s30_60_cnt") - _c3(data, "close_tiny_s30_60_cnt"), _c3(data, "tiny_cnt")), 1)

class L2c3SvDiffS3060N5(BaseFactor):
    """时长·开盘减尾盘小单30–60秒占全天小单·5日 — (开盘小单存活 30–60秒 的撤单笔数 − 尾盘同档) ÷ 全天小单撤单笔数, 5 日均值。与冠军因子同构, 七档分子相加正好等于冠军的分子。"""

    factor_code = "L2C3_SV_DIFF_S30_60_N5"
    factor_name = "时长·开盘减尾盘小单30–60秒占全天小单·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "(开盘小单存活 30–60秒 的撤单笔数 − 尾盘同档) ÷ 全天小单撤单笔数, 5 日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_tiny_s30_60_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_tiny_s30_60_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "open_tiny_s30_60_cnt") - _c3(data, "close_tiny_s30_60_cnt"), _c3(data, "tiny_cnt")), 5)

class L2c3SvShareGt30MN1(BaseFactor):
    """时长·小单≥30分占全天小单·不平滑 — 全天小单存活 ≥30分 的撤单笔数 ÷ 全天小单撤单笔数, 当日值 (不平滑); 撤单时长结构本身。"""

    factor_code = "L2C3_SV_SHARE_GT30M_N1"
    factor_name = "时长·小单≥30分占全天小单·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单存活 ≥30分 的撤单笔数 ÷ 全天小单撤单笔数, 当日值 (不平滑)。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_gt30m_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_gt30m_cnt"), _c3(data, "tiny_cnt")), 1)

class L2c3SvShareGt30MN5(BaseFactor):
    """时长·小单≥30分占全天小单·5日 — 全天小单存活 ≥30分 的撤单笔数 ÷ 全天小单撤单笔数, 5 日均值; 撤单时长结构本身。"""

    factor_code = "L2C3_SV_SHARE_GT30M_N5"
    factor_name = "时长·小单≥30分占全天小单·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单存活 ≥30分 的撤单笔数 ÷ 全天小单撤单笔数, 5 日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_gt30m_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_gt30m_cnt"), _c3(data, "tiny_cnt")), 5)

class L2c3SvShareLt1SN1(BaseFactor):
    """时长·小单<1秒占全天小单·不平滑 — 全天小单存活 <1秒 的撤单笔数 ÷ 全天小单撤单笔数, 当日值 (不平滑); 撤单时长结构本身。"""

    factor_code = "L2C3_SV_SHARE_LT1S_N1"
    factor_name = "时长·小单<1秒占全天小单·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单存活 <1秒 的撤单笔数 ÷ 全天小单撤单笔数, 当日值 (不平滑)。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_lt1s_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_lt1s_cnt"), _c3(data, "tiny_cnt")), 1)

class L2c3SvShareLt1SN5(BaseFactor):
    """时长·小单<1秒占全天小单·5日 — 全天小单存活 <1秒 的撤单笔数 ÷ 全天小单撤单笔数, 5 日均值; 撤单时长结构本身。"""

    factor_code = "L2C3_SV_SHARE_LT1S_N5"
    factor_name = "时长·小单<1秒占全天小单·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单存活 <1秒 的撤单笔数 ÷ 全天小单撤单笔数, 5 日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_lt1s_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_lt1s_cnt"), _c3(data, "tiny_cnt")), 5)

class L2c3SvShareM1030N1(BaseFactor):
    """时长·小单10–30分占全天小单·不平滑 — 全天小单存活 10–30分 的撤单笔数 ÷ 全天小单撤单笔数, 当日值 (不平滑); 撤单时长结构本身。"""

    factor_code = "L2C3_SV_SHARE_M10_30_N1"
    factor_name = "时长·小单10–30分占全天小单·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单存活 10–30分 的撤单笔数 ÷ 全天小单撤单笔数, 当日值 (不平滑)。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_m10_30_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_m10_30_cnt"), _c3(data, "tiny_cnt")), 1)

class L2c3SvShareM1030N5(BaseFactor):
    """时长·小单10–30分占全天小单·5日 — 全天小单存活 10–30分 的撤单笔数 ÷ 全天小单撤单笔数, 5 日均值; 撤单时长结构本身。"""

    factor_code = "L2C3_SV_SHARE_M10_30_N5"
    factor_name = "时长·小单10–30分占全天小单·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单存活 10–30分 的撤单笔数 ÷ 全天小单撤单笔数, 5 日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_m10_30_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_m10_30_cnt"), _c3(data, "tiny_cnt")), 5)

class L2c3SvShareM110N1(BaseFactor):
    """时长·小单1–10分占全天小单·不平滑 — 全天小单存活 1–10分 的撤单笔数 ÷ 全天小单撤单笔数, 当日值 (不平滑); 撤单时长结构本身。"""

    factor_code = "L2C3_SV_SHARE_M1_10_N1"
    factor_name = "时长·小单1–10分占全天小单·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单存活 1–10分 的撤单笔数 ÷ 全天小单撤单笔数, 当日值 (不平滑)。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_m1_10_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_m1_10_cnt"), _c3(data, "tiny_cnt")), 1)

class L2c3SvShareM110N5(BaseFactor):
    """时长·小单1–10分占全天小单·5日 — 全天小单存活 1–10分 的撤单笔数 ÷ 全天小单撤单笔数, 5 日均值; 撤单时长结构本身。"""

    factor_code = "L2C3_SV_SHARE_M1_10_N5"
    factor_name = "时长·小单1–10分占全天小单·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单存活 1–10分 的撤单笔数 ÷ 全天小单撤单笔数, 5 日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_m1_10_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_m1_10_cnt"), _c3(data, "tiny_cnt")), 5)

class L2c3SvShareS1030N1(BaseFactor):
    """时长·小单10–30秒占全天小单·不平滑 — 全天小单存活 10–30秒 的撤单笔数 ÷ 全天小单撤单笔数, 当日值 (不平滑); 撤单时长结构本身。"""

    factor_code = "L2C3_SV_SHARE_S10_30_N1"
    factor_name = "时长·小单10–30秒占全天小单·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单存活 10–30秒 的撤单笔数 ÷ 全天小单撤单笔数, 当日值 (不平滑)。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_s10_30_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_s10_30_cnt"), _c3(data, "tiny_cnt")), 1)

class L2c3SvShareS1030N5(BaseFactor):
    """时长·小单10–30秒占全天小单·5日 — 全天小单存活 10–30秒 的撤单笔数 ÷ 全天小单撤单笔数, 5 日均值; 撤单时长结构本身。"""

    factor_code = "L2C3_SV_SHARE_S10_30_N5"
    factor_name = "时长·小单10–30秒占全天小单·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单存活 10–30秒 的撤单笔数 ÷ 全天小单撤单笔数, 5 日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_s10_30_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_s10_30_cnt"), _c3(data, "tiny_cnt")), 5)

class L2c3SvShareS110N1(BaseFactor):
    """时长·小单1–10秒占全天小单·不平滑 — 全天小单存活 1–10秒 的撤单笔数 ÷ 全天小单撤单笔数, 当日值 (不平滑); 撤单时长结构本身。"""

    factor_code = "L2C3_SV_SHARE_S1_10_N1"
    factor_name = "时长·小单1–10秒占全天小单·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单存活 1–10秒 的撤单笔数 ÷ 全天小单撤单笔数, 当日值 (不平滑)。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_s1_10_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_s1_10_cnt"), _c3(data, "tiny_cnt")), 1)

class L2c3SvShareS110N5(BaseFactor):
    """时长·小单1–10秒占全天小单·5日 — 全天小单存活 1–10秒 的撤单笔数 ÷ 全天小单撤单笔数, 5 日均值; 撤单时长结构本身。"""

    factor_code = "L2C3_SV_SHARE_S1_10_N5"
    factor_name = "时长·小单1–10秒占全天小单·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单存活 1–10秒 的撤单笔数 ÷ 全天小单撤单笔数, 5 日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_s1_10_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_s1_10_cnt"), _c3(data, "tiny_cnt")), 5)

class L2c3SvShareS3060N1(BaseFactor):
    """时长·小单30–60秒占全天小单·不平滑 — 全天小单存活 30–60秒 的撤单笔数 ÷ 全天小单撤单笔数, 当日值 (不平滑); 撤单时长结构本身。"""

    factor_code = "L2C3_SV_SHARE_S30_60_N1"
    factor_name = "时长·小单30–60秒占全天小单·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单存活 30–60秒 的撤单笔数 ÷ 全天小单撤单笔数, 当日值 (不平滑)。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_s30_60_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_s30_60_cnt"), _c3(data, "tiny_cnt")), 1)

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

class L2c3TinyAllAmtN1(BaseFactor):
    """口径·全天小单·委托金额·不平滑 — 全天小单被撤订单委托金额, 不分时段/节拍/存活档, 当日值 (不平滑)。"""

    factor_code = "L2C3_TINY_ALL_AMT_N1"
    factor_name = "口径·全天小单·委托金额·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单 (<4 万) 被撤订单委托金额 (元), 不加任何时段/节拍/存活条件, 当日值 (不平滑)。"
    origin = "self_built"

    dependencies = (Dependency(_MX_C3.format("tiny_amt"), window=1),)
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "tiny_amt"), 1)

class L2c3TinyAllAmtN5(BaseFactor):
    """口径·全天小单·委托金额·5日 — 全天小单被撤订单委托金额, 不分时段/节拍/存活档, 5 日均值。"""

    factor_code = "L2C3_TINY_ALL_AMT_N5"
    factor_name = "口径·全天小单·委托金额·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单 (<4 万) 被撤订单委托金额 (元), 不加任何时段/节拍/存活条件, 5 日均值。"
    origin = "self_built"

    dependencies = (Dependency(_MX_C3.format("tiny_amt"), window=5),)
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "tiny_amt"), 5)

class L2c3TinyAllAvgamtN1(BaseFactor):
    """口径·全天小单·单笔委托额·不平滑 — 全天小单撤单委托金额 ÷ 笔数, 不分时段/节拍/存活档, 当日值 (不平滑)。"""

    factor_code = "L2C3_TINY_ALL_AVGAMT_N1"
    factor_name = "口径·全天小单·单笔委托额·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单 (<4 万) 全部撤单的委托金额 ÷ 笔数, 不加任何时段/节拍/存活条件, 当日值 (不平滑)。"
    origin = "self_built"

    dependencies = (
        Dependency(_MX_C3.format("tiny_amt"), window=1),
        Dependency(_MX_C3.format("tiny_cnt"), window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_amt"), _c3(data, "tiny_cnt")), 1)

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
        Dependency(_MX_C3.format("tiny_amt"), window=5),
        Dependency(_MX_C3.format("tiny_cnt"), window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_amt"), _c3(data, "tiny_cnt")), 5)

class L2c3TinyAllCntN1(BaseFactor):
    """口径·全天小单·撤单笔数·不平滑 — 全天小单撤单笔数, 不分时段/节拍/存活档, 当日值 (不平滑)。"""

    factor_code = "L2C3_TINY_ALL_CNT_N1"
    factor_name = "口径·全天小单·撤单笔数·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单 (<4 万) 全部撤单笔数, 不加任何时段/节拍/存活条件, 当日值 (不平滑)。"
    origin = "self_built"

    dependencies = (Dependency(_MX_C3.format("tiny_cnt"), window=1),)
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "tiny_cnt"), 1)

class L2c3TinyAllCntN5(BaseFactor):
    """口径·全天小单·撤单笔数·5日 — 全天小单撤单笔数, 不分时段/节拍/存活档, 5 日均值。"""

    factor_code = "L2C3_TINY_ALL_CNT_N5"
    factor_name = "口径·全天小单·撤单笔数·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "全天小单 (<4 万) 全部撤单笔数, 不加任何时段/节拍/存活条件, 5 日均值。"
    origin = "self_built"

    dependencies = (Dependency(_MX_C3.format("tiny_cnt"), window=5),)
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "tiny_cnt"), 5)

class L2c3TinyQuarterAllN1(BaseFactor):
    """口径·小单四分之一秒·占本时段全部 — 小单四分之一秒 (高频) 的该格笔数 ÷ 本时段全体量撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_TINY_QUARTER_ALL_N1"
    factor_name = "口径·小单四分之一秒·占本时段全部·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单四分之一秒 (高频) 的该格笔数 ÷ 本时段全体量撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_quarter_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_auc_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_mid_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_quarter_cnt"), _c3(data, "auc_cnt") + _c3(data, "open_cnt") + _c3(data, "mid_cnt") + _c3(data, "close_cnt")), 1)

class L2c3TinyQuarterAllN5(BaseFactor):
    """口径·小单四分之一秒·占本时段全部 — 小单四分之一秒 (高频) 的该格笔数 ÷ 本时段全体量撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_TINY_QUARTER_ALL_N5"
    factor_name = "口径·小单四分之一秒·占本时段全部·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单四分之一秒 (高频) 的该格笔数 ÷ 本时段全体量撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_quarter_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_auc_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_mid_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_quarter_cnt"), _c3(data, "auc_cnt") + _c3(data, "open_cnt") + _c3(data, "mid_cnt") + _c3(data, "close_cnt")), 5)

class L2c3TinyQuarterAmtN1(BaseFactor):
    """口径·小单四分之一秒·委托金额 — 小单四分之一秒 (高频) 的被撤订单的委托金额 (元), 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_TINY_QUARTER_AMT_N1"
    factor_name = "口径·小单四分之一秒·委托金额·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单四分之一秒 (高频) 的被撤订单的委托金额 (元), 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_quarter_amt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "tiny_quarter_amt"), 1)

class L2c3TinyQuarterAmtN5(BaseFactor):
    """口径·小单四分之一秒·委托金额 — 小单四分之一秒 (高频) 的被撤订单的委托金额 (元), 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_TINY_QUARTER_AMT_N5"
    factor_name = "口径·小单四分之一秒·委托金额·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单四分之一秒 (高频) 的被撤订单的委托金额 (元), 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_quarter_amt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "tiny_quarter_amt"), 5)

class L2c3TinyQuarterAvgamtN1(BaseFactor):
    """口径·小单四分之一秒·单笔委托额 — 小单四分之一秒 (高频) 的委托金额 ÷ 撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_TINY_QUARTER_AVGAMT_N1"
    factor_name = "口径·小单四分之一秒·单笔委托额·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单四分之一秒 (高频) 的委托金额 ÷ 撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_quarter_amt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_quarter_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_quarter_amt"), _c3(data, "tiny_quarter_cnt")), 1)

class L2c3TinyQuarterAvgamtN5(BaseFactor):
    """口径·小单四分之一秒·单笔委托额 — 小单四分之一秒 (高频) 的委托金额 ÷ 撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_TINY_QUARTER_AVGAMT_N5"
    factor_name = "口径·小单四分之一秒·单笔委托额·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单四分之一秒 (高频) 的委托金额 ÷ 撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_quarter_amt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_quarter_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_quarter_amt"), _c3(data, "tiny_quarter_cnt")), 5)

class L2c3TinyQuarterCntN1(BaseFactor):
    """口径·小单四分之一秒·笔数 — 小单四分之一秒 (高频) 的撤单笔数, 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_TINY_QUARTER_CNT_N1"
    factor_name = "口径·小单四分之一秒·笔数·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单四分之一秒 (高频) 的撤单笔数, 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_quarter_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "tiny_quarter_cnt"), 1)

class L2c3TinyQuarterCntN5(BaseFactor):
    """口径·小单四分之一秒·笔数 — 小单四分之一秒 (高频) 的撤单笔数, 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_TINY_QUARTER_CNT_N5"
    factor_name = "口径·小单四分之一秒·笔数·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单四分之一秒 (高频) 的撤单笔数, 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_quarter_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "tiny_quarter_cnt"), 5)

class L2c3TinyQuarterFillN1(BaseFactor):
    """口径·小单四分之一秒·已成交金额 — 小单四分之一秒 (高频) 的撤单前已成交金额 (元), 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_TINY_QUARTER_FILL_N1"
    factor_name = "口径·小单四分之一秒·已成交金额·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单四分之一秒 (高频) 的撤单前已成交金额 (元), 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_quarter_fill", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "tiny_quarter_fill"), 1)

class L2c3TinyQuarterFillN5(BaseFactor):
    """口径·小单四分之一秒·已成交金额 — 小单四分之一秒 (高频) 的撤单前已成交金额 (元), 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_TINY_QUARTER_FILL_N5"
    factor_name = "口径·小单四分之一秒·已成交金额·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单四分之一秒 (高频) 的撤单前已成交金额 (元), 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_quarter_fill", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "tiny_quarter_fill"), 5)

class L2c3TinyQuarterFillratioN1(BaseFactor):
    """口径·小单四分之一秒·成交率 — 小单四分之一秒 (高频) 的撤单前已成交金额 ÷ 委托金额, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_TINY_QUARTER_FILLRATIO_N1"
    factor_name = "口径·小单四分之一秒·成交率·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单四分之一秒 (高频) 的撤单前已成交金额 ÷ 委托金额, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_quarter_fill", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_quarter_amt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_quarter_fill"), _c3(data, "tiny_quarter_amt")), 1)

class L2c3TinyQuarterFillratioN5(BaseFactor):
    """口径·小单四分之一秒·成交率 — 小单四分之一秒 (高频) 的撤单前已成交金额 ÷ 委托金额, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_TINY_QUARTER_FILLRATIO_N5"
    factor_name = "口径·小单四分之一秒·成交率·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单四分之一秒 (高频) 的撤单前已成交金额 ÷ 委托金额, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_quarter_fill", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_quarter_amt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_quarter_fill"), _c3(data, "tiny_quarter_amt")), 5)

class L2c3TinyQuarterFillshareN1(BaseFactor):
    """口径·小单四分之一秒·已成交笔占比 — 小单四分之一秒 (高频) 的撤单前有过成交的笔数 ÷ 该格撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_TINY_QUARTER_FILLSHARE_N1"
    factor_name = "口径·小单四分之一秒·已成交笔占比·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单四分之一秒 (高频) 的撤单前有过成交的笔数 ÷ 该格撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_quarter_fillcnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_quarter_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_quarter_fillcnt"), _c3(data, "tiny_quarter_cnt")), 1)

class L2c3TinyQuarterFillshareN5(BaseFactor):
    """口径·小单四分之一秒·已成交笔占比 — 小单四分之一秒 (高频) 的撤单前有过成交的笔数 ÷ 该格撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_TINY_QUARTER_FILLSHARE_N5"
    factor_name = "口径·小单四分之一秒·已成交笔占比·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单四分之一秒 (高频) 的撤单前有过成交的笔数 ÷ 该格撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_quarter_fillcnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_quarter_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_quarter_fillcnt"), _c3(data, "tiny_quarter_cnt")), 5)

class L2c3TinyQuarterOwnN1(BaseFactor):
    """口径·小单四分之一秒·占本档本时段 — 小单四分之一秒 (高频) 的该格笔数 ÷ 本体量档本时段撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_TINY_QUARTER_OWN_N1"
    factor_name = "口径·小单四分之一秒·占本档本时段·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单四分之一秒 (高频) 的该格笔数 ÷ 本体量档本时段撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_quarter_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_quarter_cnt"), _c3(data, "tiny_cnt")), 1)

class L2c3TinyQuarterOwnN5(BaseFactor):
    """口径·小单四分之一秒·占本档本时段 — 小单四分之一秒 (高频) 的该格笔数 ÷ 本体量档本时段撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_TINY_QUARTER_OWN_N5"
    factor_name = "口径·小单四分之一秒·占本档本时段·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单四分之一秒 (高频) 的该格笔数 ÷ 本体量档本时段撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_quarter_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_quarter_cnt"), _c3(data, "tiny_cnt")), 5)

class L2c3TinyS03AllN1(BaseFactor):
    """口径·小单3秒·占本时段全部 — 小单3秒 (机构) 的该格笔数 ÷ 本时段全体量撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_TINY_S03_ALL_N1"
    factor_name = "口径·小单3秒·占本时段全部·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单3秒 (机构) 的该格笔数 ÷ 本时段全体量撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_s03_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_auc_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_mid_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_s03_cnt"), _c3(data, "auc_cnt") + _c3(data, "open_cnt") + _c3(data, "mid_cnt") + _c3(data, "close_cnt")), 1)

class L2c3TinyS03AllN5(BaseFactor):
    """口径·小单3秒·占本时段全部 — 小单3秒 (机构) 的该格笔数 ÷ 本时段全体量撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_TINY_S03_ALL_N5"
    factor_name = "口径·小单3秒·占本时段全部·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单3秒 (机构) 的该格笔数 ÷ 本时段全体量撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_s03_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_auc_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_mid_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_s03_cnt"), _c3(data, "auc_cnt") + _c3(data, "open_cnt") + _c3(data, "mid_cnt") + _c3(data, "close_cnt")), 5)

class L2c3TinyS03AmtN1(BaseFactor):
    """口径·小单3秒·委托金额 — 小单3秒 (机构) 的被撤订单的委托金额 (元), 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_TINY_S03_AMT_N1"
    factor_name = "口径·小单3秒·委托金额·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单3秒 (机构) 的被撤订单的委托金额 (元), 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_s03_amt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "tiny_s03_amt"), 1)

class L2c3TinyS03AmtN5(BaseFactor):
    """口径·小单3秒·委托金额 — 小单3秒 (机构) 的被撤订单的委托金额 (元), 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_TINY_S03_AMT_N5"
    factor_name = "口径·小单3秒·委托金额·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单3秒 (机构) 的被撤订单的委托金额 (元), 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_s03_amt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "tiny_s03_amt"), 5)

class L2c3TinyS03AvgamtN1(BaseFactor):
    """口径·小单3秒·单笔委托额 — 小单3秒 (机构) 的委托金额 ÷ 撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_TINY_S03_AVGAMT_N1"
    factor_name = "口径·小单3秒·单笔委托额·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单3秒 (机构) 的委托金额 ÷ 撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_s03_amt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_s03_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_s03_amt"), _c3(data, "tiny_s03_cnt")), 1)

class L2c3TinyS03AvgamtN5(BaseFactor):
    """口径·小单3秒·单笔委托额 — 小单3秒 (机构) 的委托金额 ÷ 撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_TINY_S03_AVGAMT_N5"
    factor_name = "口径·小单3秒·单笔委托额·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单3秒 (机构) 的委托金额 ÷ 撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_s03_amt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_s03_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_s03_amt"), _c3(data, "tiny_s03_cnt")), 5)

class L2c3TinyS03CntN1(BaseFactor):
    """口径·小单3秒·笔数 — 小单3秒 (机构) 的撤单笔数, 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_TINY_S03_CNT_N1"
    factor_name = "口径·小单3秒·笔数·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单3秒 (机构) 的撤单笔数, 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_s03_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "tiny_s03_cnt"), 1)

class L2c3TinyS03CntN5(BaseFactor):
    """口径·小单3秒·笔数 — 小单3秒 (机构) 的撤单笔数, 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_TINY_S03_CNT_N5"
    factor_name = "口径·小单3秒·笔数·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单3秒 (机构) 的撤单笔数, 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_s03_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "tiny_s03_cnt"), 5)

class L2c3TinyS03FillN1(BaseFactor):
    """口径·小单3秒·已成交金额 — 小单3秒 (机构) 的撤单前已成交金额 (元), 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_TINY_S03_FILL_N1"
    factor_name = "口径·小单3秒·已成交金额·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单3秒 (机构) 的撤单前已成交金额 (元), 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_s03_fill", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "tiny_s03_fill"), 1)

class L2c3TinyS03FillN5(BaseFactor):
    """口径·小单3秒·已成交金额 — 小单3秒 (机构) 的撤单前已成交金额 (元), 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_TINY_S03_FILL_N5"
    factor_name = "口径·小单3秒·已成交金额·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单3秒 (机构) 的撤单前已成交金额 (元), 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_s03_fill", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "tiny_s03_fill"), 5)

class L2c3TinyS03FillratioN1(BaseFactor):
    """口径·小单3秒·成交率 — 小单3秒 (机构) 的撤单前已成交金额 ÷ 委托金额, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_TINY_S03_FILLRATIO_N1"
    factor_name = "口径·小单3秒·成交率·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单3秒 (机构) 的撤单前已成交金额 ÷ 委托金额, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_s03_fill", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_s03_amt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_s03_fill"), _c3(data, "tiny_s03_amt")), 1)

class L2c3TinyS03FillratioN5(BaseFactor):
    """口径·小单3秒·成交率 — 小单3秒 (机构) 的撤单前已成交金额 ÷ 委托金额, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_TINY_S03_FILLRATIO_N5"
    factor_name = "口径·小单3秒·成交率·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单3秒 (机构) 的撤单前已成交金额 ÷ 委托金额, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_s03_fill", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_s03_amt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_s03_fill"), _c3(data, "tiny_s03_amt")), 5)

class L2c3TinyS03FillshareN1(BaseFactor):
    """口径·小单3秒·已成交笔占比 — 小单3秒 (机构) 的撤单前有过成交的笔数 ÷ 该格撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_TINY_S03_FILLSHARE_N1"
    factor_name = "口径·小单3秒·已成交笔占比·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单3秒 (机构) 的撤单前有过成交的笔数 ÷ 该格撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_s03_fillcnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_s03_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_s03_fillcnt"), _c3(data, "tiny_s03_cnt")), 1)

class L2c3TinyS03FillshareN5(BaseFactor):
    """口径·小单3秒·已成交笔占比 — 小单3秒 (机构) 的撤单前有过成交的笔数 ÷ 该格撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_TINY_S03_FILLSHARE_N5"
    factor_name = "口径·小单3秒·已成交笔占比·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单3秒 (机构) 的撤单前有过成交的笔数 ÷ 该格撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_s03_fillcnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_s03_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_s03_fillcnt"), _c3(data, "tiny_s03_cnt")), 5)

class L2c3TinyS03OwnN1(BaseFactor):
    """口径·小单3秒·占本档本时段 — 小单3秒 (机构) 的该格笔数 ÷ 本体量档本时段撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_TINY_S03_OWN_N1"
    factor_name = "口径·小单3秒·占本档本时段·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单3秒 (机构) 的该格笔数 ÷ 本体量档本时段撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_s03_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_s03_cnt"), _c3(data, "tiny_cnt")), 1)

class L2c3TinyS03OwnN5(BaseFactor):
    """口径·小单3秒·占本档本时段 — 小单3秒 (机构) 的该格笔数 ÷ 本体量档本时段撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_TINY_S03_OWN_N5"
    factor_name = "口径·小单3秒·占本档本时段·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单3秒 (机构) 的该格笔数 ÷ 本体量档本时段撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_s03_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_s03_cnt"), _c3(data, "tiny_cnt")), 5)

class L2c3TinySub100AllN1(BaseFactor):
    """口径·小单前100ms·占本时段全部 — 小单前100ms (高频) 的该格笔数 ÷ 本时段全体量撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_TINY_SUB100_ALL_N1"
    factor_name = "口径·小单前100ms·占本时段全部·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单前100ms (高频) 的该格笔数 ÷ 本时段全体量撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_sub100_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_auc_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_mid_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_sub100_cnt"), _c3(data, "auc_cnt") + _c3(data, "open_cnt") + _c3(data, "mid_cnt") + _c3(data, "close_cnt")), 1)

class L2c3TinySub100AllN5(BaseFactor):
    """口径·小单前100ms·占本时段全部 — 小单前100ms (高频) 的该格笔数 ÷ 本时段全体量撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_TINY_SUB100_ALL_N5"
    factor_name = "口径·小单前100ms·占本时段全部·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单前100ms (高频) 的该格笔数 ÷ 本时段全体量撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_sub100_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_auc_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_open_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_mid_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_close_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_sub100_cnt"), _c3(data, "auc_cnt") + _c3(data, "open_cnt") + _c3(data, "mid_cnt") + _c3(data, "close_cnt")), 5)

class L2c3TinySub100AmtN1(BaseFactor):
    """口径·小单前100ms·委托金额 — 小单前100ms (高频) 的被撤订单的委托金额 (元), 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_TINY_SUB100_AMT_N1"
    factor_name = "口径·小单前100ms·委托金额·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单前100ms (高频) 的被撤订单的委托金额 (元), 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_sub100_amt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "tiny_sub100_amt"), 1)

class L2c3TinySub100AmtN5(BaseFactor):
    """口径·小单前100ms·委托金额 — 小单前100ms (高频) 的被撤订单的委托金额 (元), 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_TINY_SUB100_AMT_N5"
    factor_name = "口径·小单前100ms·委托金额·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单前100ms (高频) 的被撤订单的委托金额 (元), 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_sub100_amt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "tiny_sub100_amt"), 5)

class L2c3TinySub100AvgamtN1(BaseFactor):
    """口径·小单前100ms·单笔委托额 — 小单前100ms (高频) 的委托金额 ÷ 撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_TINY_SUB100_AVGAMT_N1"
    factor_name = "口径·小单前100ms·单笔委托额·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单前100ms (高频) 的委托金额 ÷ 撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_sub100_amt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_sub100_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_sub100_amt"), _c3(data, "tiny_sub100_cnt")), 1)

class L2c3TinySub100AvgamtN5(BaseFactor):
    """口径·小单前100ms·单笔委托额 — 小单前100ms (高频) 的委托金额 ÷ 撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_TINY_SUB100_AVGAMT_N5"
    factor_name = "口径·小单前100ms·单笔委托额·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单前100ms (高频) 的委托金额 ÷ 撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_sub100_amt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_sub100_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_sub100_amt"), _c3(data, "tiny_sub100_cnt")), 5)

class L2c3TinySub100CntN1(BaseFactor):
    """口径·小单前100ms·笔数 — 小单前100ms (高频) 的撤单笔数, 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_TINY_SUB100_CNT_N1"
    factor_name = "口径·小单前100ms·笔数·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单前100ms (高频) 的撤单笔数, 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_sub100_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "tiny_sub100_cnt"), 1)

class L2c3TinySub100CntN5(BaseFactor):
    """口径·小单前100ms·笔数 — 小单前100ms (高频) 的撤单笔数, 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_TINY_SUB100_CNT_N5"
    factor_name = "口径·小单前100ms·笔数·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单前100ms (高频) 的撤单笔数, 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_sub100_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "tiny_sub100_cnt"), 5)

class L2c3TinySub100FillN1(BaseFactor):
    """口径·小单前100ms·已成交金额 — 小单前100ms (高频) 的撤单前已成交金额 (元), 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_TINY_SUB100_FILL_N1"
    factor_name = "口径·小单前100ms·已成交金额·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单前100ms (高频) 的撤单前已成交金额 (元), 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_sub100_fill", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "tiny_sub100_fill"), 1)

class L2c3TinySub100FillN5(BaseFactor):
    """口径·小单前100ms·已成交金额 — 小单前100ms (高频) 的撤单前已成交金额 (元), 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_TINY_SUB100_FILL_N5"
    factor_name = "口径·小单前100ms·已成交金额·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单前100ms (高频) 的撤单前已成交金额 (元), 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_sub100_fill", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_c3(data, "tiny_sub100_fill"), 5)

class L2c3TinySub100FillratioN1(BaseFactor):
    """口径·小单前100ms·成交率 — 小单前100ms (高频) 的撤单前已成交金额 ÷ 委托金额, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_TINY_SUB100_FILLRATIO_N1"
    factor_name = "口径·小单前100ms·成交率·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单前100ms (高频) 的撤单前已成交金额 ÷ 委托金额, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_sub100_fill", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_sub100_amt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_sub100_fill"), _c3(data, "tiny_sub100_amt")), 1)

class L2c3TinySub100FillratioN5(BaseFactor):
    """口径·小单前100ms·成交率 — 小单前100ms (高频) 的撤单前已成交金额 ÷ 委托金额, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_TINY_SUB100_FILLRATIO_N5"
    factor_name = "口径·小单前100ms·成交率·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单前100ms (高频) 的撤单前已成交金额 ÷ 委托金额, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_sub100_fill", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_sub100_amt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_sub100_fill"), _c3(data, "tiny_sub100_amt")), 5)

class L2c3TinySub100FillshareN1(BaseFactor):
    """口径·小单前100ms·已成交笔占比 — 小单前100ms (高频) 的撤单前有过成交的笔数 ÷ 该格撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_TINY_SUB100_FILLSHARE_N1"
    factor_name = "口径·小单前100ms·已成交笔占比·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单前100ms (高频) 的撤单前有过成交的笔数 ÷ 该格撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_sub100_fillcnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_sub100_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_sub100_fillcnt"), _c3(data, "tiny_sub100_cnt")), 1)

class L2c3TinySub100FillshareN5(BaseFactor):
    """口径·小单前100ms·已成交笔占比 — 小单前100ms (高频) 的撤单前有过成交的笔数 ÷ 该格撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_TINY_SUB100_FILLSHARE_N5"
    factor_name = "口径·小单前100ms·已成交笔占比·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单前100ms (高频) 的撤单前有过成交的笔数 ÷ 该格撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_sub100_fillcnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_sub100_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_sub100_fillcnt"), _c3(data, "tiny_sub100_cnt")), 5)

class L2c3TinySub100OwnN1(BaseFactor):
    """口径·小单前100ms·占本档本时段 — 小单前100ms (高频) 的该格笔数 ÷ 本体量档本时段撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"""

    factor_code = "L2C3_TINY_SUB100_OWN_N1"
    factor_name = "口径·小单前100ms·占本档本时段·不平滑"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单前100ms (高频) 的该格笔数 ÷ 本体量档本时段撤单笔数, 逐日比值后 当日值 (不平滑); 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_sub100_cnt", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_cnt", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_sub100_cnt"), _c3(data, "tiny_cnt")), 1)

class L2c3TinySub100OwnN5(BaseFactor):
    """口径·小单前100ms·占本档本时段 — 小单前100ms (高频) 的该格笔数 ÷ 本体量档本时段撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"""

    factor_code = "L2C3_TINY_SUB100_OWN_N5"
    factor_name = "口径·小单前100ms·占本档本时段·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "小单前100ms (高频) 的该格笔数 ÷ 本体量档本时段撤单笔数, 逐日比值后 5 日均值; 全市场截面 z-score。"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_sub100_cnt", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_tiny_cnt", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _window_mean(_safe_ratio(_c3(data, "tiny_sub100_cnt"), _c3(data, "tiny_cnt")), 5)

