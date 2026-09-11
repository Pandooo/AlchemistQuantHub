"""
Factor: L2CR_* (30 类) —— 撤单节奏因子网格
SPEC: factor/panyue/l2_cancel_rhythm/SPEC.md (v0.1.0)

Artifact commands: None by default (非模型类因子, 无 handle_artifacts)

计算 (SPEC.4):
  raw_CNT   = Σ_{s∈A} intsec_s                       (A 为聚合口径)
  raw_RATIO = raw_CNT / order_count, order_count < MIN_ORDERS → NaN
  sm        = 过去 N 个 bar 的均值 (min_periods=N, 不 center; 窗口由 Dependency.window 切好)
  score     = z-score:  CNT 路全市场截面 (post_processing STANDARDIZE_ZSCORE);
                        RATIO 路**分交易所**截面 (calc 内按 symbol 后缀 XSHG/XSHE 分组)

★ 为什么 RATIO 要分交易所 (SPEC.4.4 D2): 分母 order_count 沪市只含进簿委托、深市全量,
  实测撤单率沪市中位 43.83% vs 深市 26.37% 且分布几乎不重叠 (沪 p25 37.4% > 深 p75 32.1%),
  全市场标准化会让因子退化成交易所哑变量。撤单笔数两市均全量观测, CNT 路不受影响。

前视: 只读 data 切片 (调用方已切到 bar 及之前); 无 shift(-k) / bfill; 标准化按当 bar 截面。
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from quant_core.factor import BaseFactor, Dependency, STANDARDIZE_ZSCORE

_MX = "ugreen_cn_eq_stock_l2cancel_1d_intsec{:02d}"
_MX_ORDERS = "ugreen_cn_eq_stock_l2cancel_1d_order_count"
MIN_ORDERS = 100            # SPEC.3 min_orders: 分母过小则占比不稳, 置 NaN


def _window_mean(df: pd.DataFrame, n: int) -> pd.Series:
    """过去 n 个 bar 的均值; 不足 n 个 bar 或窗口内有缺失 → NaN (SPEC.4.4 D5 min_periods=N)。"""
    if df is None or len(df) < n:
        return pd.Series(np.nan, index=(df.columns if df is not None else []))
    return df.iloc[-n:].mean(axis=0, skipna=False)


def _exchange_key(symbols: pd.Index) -> pd.Series:
    """symbol 后缀 → 交易所分组键 (matrix 层列键为 000001.XSHE / 600000.XSHG)。"""
    s = pd.Series(symbols, index=symbols).astype(str)
    return s.str.rsplit(".", n=1).str[-1]


def _zscore_by_group(x: pd.Series, grp: pd.Series) -> pd.Series:
    mu = x.groupby(grp).transform("mean")
    sd = x.groupby(grp).transform("std")
    return (x - mu) / sd.replace(0, np.nan)


def _calc(data: dict, secs: tuple, stat: str, n: int) -> pd.Series:
    cnt = None
    for s in secs:
        d = data[_MX.format(s)]
        cnt = d.copy() if cnt is None else cnt.add(d, fill_value=np.nan)
    if stat == "CNT":
        return _window_mean(cnt, n)          # 全市场 z-score 由 post_processing 完成
    orders = data[_MX_ORDERS].reindex(columns=cnt.columns)
    raw = cnt / orders.where(orders >= MIN_ORDERS)
    sm = _window_mean(raw, n)
    return _zscore_by_group(sm, _exchange_key(sm.index))


class L2CrM3CntN1(BaseFactor):
    """撤单节奏·3的倍数秒笔数·1日 — 处理1: sec_03+sec_06+sec_09; 全市场截面 z-score (post_processing STANDARDIZE_ZSCORE)。"""

    factor_code = "L2CR_M3_CNT_N1"
    factor_name = "撤单节奏·3的倍数秒笔数·1日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "3的倍数秒的整数秒撤单笔数, 1 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc(data, (3, 6, 9), "CNT", 1)


class L2CrM3CntN5(BaseFactor):
    """撤单节奏·3的倍数秒笔数·5日 — 处理1: sec_03+sec_06+sec_09; 全市场截面 z-score (post_processing STANDARDIZE_ZSCORE)。"""

    factor_code = "L2CR_M3_CNT_N5"
    factor_name = "撤单节奏·3的倍数秒笔数·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "3的倍数秒的整数秒撤单笔数, 5 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc(data, (3, 6, 9), "CNT", 5)


class L2CrM3CntN10(BaseFactor):
    """撤单节奏·3的倍数秒笔数·10日 — 处理1: sec_03+sec_06+sec_09; 全市场截面 z-score (post_processing STANDARDIZE_ZSCORE)。"""

    factor_code = "L2CR_M3_CNT_N10"
    factor_name = "撤单节奏·3的倍数秒笔数·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "3的倍数秒的整数秒撤单笔数, 10 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09", window=10),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc(data, (3, 6, 9), "CNT", 10)


class L2CrM3RatioN1(BaseFactor):
    """撤单节奏·3的倍数秒占比·1日 — 处理1: sec_03+sec_06+sec_09; 分交易所截面 z-score (calc 内, PostProcess 无分组参数)。"""

    factor_code = "L2CR_M3_RATIO_N1"
    factor_name = "撤单节奏·3的倍数秒占比·1日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "3的倍数秒的整数秒撤单占比, 1 日均值后分交易所截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_order_count", window=1),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc(data, (3, 6, 9), "RATIO", 1)


class Factor(BaseFactor):
    """撤单节奏·3的倍数秒占比·5日 — 处理1: sec_03+sec_06+sec_09; 分交易所截面 z-score (calc 内, PostProcess 无分组参数)。"""

    factor_code = "L2CR_M3_RATIO_N5"
    factor_name = "撤单节奏·3的倍数秒占比·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "3的倍数秒的整数秒撤单占比, 5 日均值后分交易所截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_order_count", window=5),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc(data, (3, 6, 9), "RATIO", 5)


class L2CrM3RatioN10(BaseFactor):
    """撤单节奏·3的倍数秒占比·10日 — 处理1: sec_03+sec_06+sec_09; 分交易所截面 z-score (calc 内, PostProcess 无分组参数)。"""

    factor_code = "L2CR_M3_RATIO_N10"
    factor_name = "撤单节奏·3的倍数秒占比·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "3的倍数秒的整数秒撤单占比, 10 日均值后分交易所截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_order_count", window=10),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc(data, (3, 6, 9), "RATIO", 10)


class L2CrNm3CntN1(BaseFactor):
    """撤单节奏·非3倍数秒笔数·1日 — 处理2: 1,2,4,5,7,8,10 (按用户原文含 5 秒); 全市场截面 z-score (post_processing STANDARDIZE_ZSCORE)。"""

    factor_code = "L2CR_NM3_CNT_N1"
    factor_name = "撤单节奏·非3倍数秒笔数·1日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "非3倍数秒的整数秒撤单笔数, 1 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc(data, (1, 2, 4, 5, 7, 8, 10), "CNT", 1)


class L2CrNm3CntN5(BaseFactor):
    """撤单节奏·非3倍数秒笔数·5日 — 处理2: 1,2,4,5,7,8,10 (按用户原文含 5 秒); 全市场截面 z-score (post_processing STANDARDIZE_ZSCORE)。"""

    factor_code = "L2CR_NM3_CNT_N5"
    factor_name = "撤单节奏·非3倍数秒笔数·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "非3倍数秒的整数秒撤单笔数, 5 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc(data, (1, 2, 4, 5, 7, 8, 10), "CNT", 5)


class L2CrNm3CntN10(BaseFactor):
    """撤单节奏·非3倍数秒笔数·10日 — 处理2: 1,2,4,5,7,8,10 (按用户原文含 5 秒); 全市场截面 z-score (post_processing STANDARDIZE_ZSCORE)。"""

    factor_code = "L2CR_NM3_CNT_N10"
    factor_name = "撤单节奏·非3倍数秒笔数·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "非3倍数秒的整数秒撤单笔数, 10 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10", window=10),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc(data, (1, 2, 4, 5, 7, 8, 10), "CNT", 10)


class L2CrNm3RatioN1(BaseFactor):
    """撤单节奏·非3倍数秒占比·1日 — 处理2: 1,2,4,5,7,8,10 (按用户原文含 5 秒); 分交易所截面 z-score (calc 内, PostProcess 无分组参数)。"""

    factor_code = "L2CR_NM3_RATIO_N1"
    factor_name = "撤单节奏·非3倍数秒占比·1日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "非3倍数秒的整数秒撤单占比, 1 日均值后分交易所截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_order_count", window=1),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc(data, (1, 2, 4, 5, 7, 8, 10), "RATIO", 1)


class L2CrNm3RatioN5(BaseFactor):
    """撤单节奏·非3倍数秒占比·5日 — 处理2: 1,2,4,5,7,8,10 (按用户原文含 5 秒); 分交易所截面 z-score (calc 内, PostProcess 无分组参数)。"""

    factor_code = "L2CR_NM3_RATIO_N5"
    factor_name = "撤单节奏·非3倍数秒占比·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "非3倍数秒的整数秒撤单占比, 5 日均值后分交易所截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_order_count", window=5),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc(data, (1, 2, 4, 5, 7, 8, 10), "RATIO", 5)


class L2CrNm3RatioN10(BaseFactor):
    """撤单节奏·非3倍数秒占比·10日 — 处理2: 1,2,4,5,7,8,10 (按用户原文含 5 秒); 分交易所截面 z-score (calc 内, PostProcess 无分组参数)。"""

    factor_code = "L2CR_NM3_RATIO_N10"
    factor_name = "撤单节奏·非3倍数秒占比·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "非3倍数秒的整数秒撤单占比, 10 日均值后分交易所截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_order_count", window=10),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc(data, (1, 2, 4, 5, 7, 8, 10), "RATIO", 10)


class L2CrS1CntN1(BaseFactor):
    """撤单节奏·1秒笔数·1日 — 处理3: 1 秒单独; 全市场截面 z-score (post_processing STANDARDIZE_ZSCORE)。"""

    factor_code = "L2CR_S1_CNT_N1"
    factor_name = "撤单节奏·1秒笔数·1日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "1秒的整数秒撤单笔数, 1 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc(data, (1,), "CNT", 1)


class L2CrS1CntN5(BaseFactor):
    """撤单节奏·1秒笔数·5日 — 处理3: 1 秒单独; 全市场截面 z-score (post_processing STANDARDIZE_ZSCORE)。"""

    factor_code = "L2CR_S1_CNT_N5"
    factor_name = "撤单节奏·1秒笔数·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "1秒的整数秒撤单笔数, 5 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc(data, (1,), "CNT", 5)


class L2CrS1CntN10(BaseFactor):
    """撤单节奏·1秒笔数·10日 — 处理3: 1 秒单独; 全市场截面 z-score (post_processing STANDARDIZE_ZSCORE)。"""

    factor_code = "L2CR_S1_CNT_N10"
    factor_name = "撤单节奏·1秒笔数·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "1秒的整数秒撤单笔数, 10 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01", window=10),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc(data, (1,), "CNT", 10)


class L2CrS1RatioN1(BaseFactor):
    """撤单节奏·1秒占比·1日 — 处理3: 1 秒单独; 分交易所截面 z-score (calc 内, PostProcess 无分组参数)。"""

    factor_code = "L2CR_S1_RATIO_N1"
    factor_name = "撤单节奏·1秒占比·1日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "1秒的整数秒撤单占比, 1 日均值后分交易所截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_order_count", window=1),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc(data, (1,), "RATIO", 1)


class L2CrS1RatioN5(BaseFactor):
    """撤单节奏·1秒占比·5日 — 处理3: 1 秒单独; 分交易所截面 z-score (calc 内, PostProcess 无分组参数)。"""

    factor_code = "L2CR_S1_RATIO_N5"
    factor_name = "撤单节奏·1秒占比·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "1秒的整数秒撤单占比, 5 日均值后分交易所截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_order_count", window=5),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc(data, (1,), "RATIO", 5)


class L2CrS1RatioN10(BaseFactor):
    """撤单节奏·1秒占比·10日 — 处理3: 1 秒单独; 分交易所截面 z-score (calc 内, PostProcess 无分组参数)。"""

    factor_code = "L2CR_S1_RATIO_N10"
    factor_name = "撤单节奏·1秒占比·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "1秒的整数秒撤单占比, 10 日均值后分交易所截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_order_count", window=10),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc(data, (1,), "RATIO", 10)


class L2CrS10CntN1(BaseFactor):
    """撤单节奏·10秒笔数·1日 — 处理3: 10 秒单独; 全市场截面 z-score (post_processing STANDARDIZE_ZSCORE)。"""

    factor_code = "L2CR_S10_CNT_N1"
    factor_name = "撤单节奏·10秒笔数·1日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "10秒的整数秒撤单笔数, 1 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc(data, (10,), "CNT", 1)


class L2CrS10CntN5(BaseFactor):
    """撤单节奏·10秒笔数·5日 — 处理3: 10 秒单独; 全市场截面 z-score (post_processing STANDARDIZE_ZSCORE)。"""

    factor_code = "L2CR_S10_CNT_N5"
    factor_name = "撤单节奏·10秒笔数·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "10秒的整数秒撤单笔数, 5 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc(data, (10,), "CNT", 5)


class L2CrS10CntN10(BaseFactor):
    """撤单节奏·10秒笔数·10日 — 处理3: 10 秒单独; 全市场截面 z-score (post_processing STANDARDIZE_ZSCORE)。"""

    factor_code = "L2CR_S10_CNT_N10"
    factor_name = "撤单节奏·10秒笔数·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "10秒的整数秒撤单笔数, 10 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10", window=10),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc(data, (10,), "CNT", 10)


class L2CrS10RatioN1(BaseFactor):
    """撤单节奏·10秒占比·1日 — 处理3: 10 秒单独; 分交易所截面 z-score (calc 内, PostProcess 无分组参数)。"""

    factor_code = "L2CR_S10_RATIO_N1"
    factor_name = "撤单节奏·10秒占比·1日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "10秒的整数秒撤单占比, 1 日均值后分交易所截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_order_count", window=1),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc(data, (10,), "RATIO", 1)


class L2CrS10RatioN5(BaseFactor):
    """撤单节奏·10秒占比·5日 — 处理3: 10 秒单独; 分交易所截面 z-score (calc 内, PostProcess 无分组参数)。"""

    factor_code = "L2CR_S10_RATIO_N5"
    factor_name = "撤单节奏·10秒占比·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "10秒的整数秒撤单占比, 5 日均值后分交易所截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_order_count", window=5),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc(data, (10,), "RATIO", 5)


class L2CrS10RatioN10(BaseFactor):
    """撤单节奏·10秒占比·10日 — 处理3: 10 秒单独; 分交易所截面 z-score (calc 内, PostProcess 无分组参数)。"""

    factor_code = "L2CR_S10_RATIO_N10"
    factor_name = "撤单节奏·10秒占比·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "10秒的整数秒撤单占比, 10 日均值后分交易所截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_order_count", window=10),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc(data, (10,), "RATIO", 10)


class L2CrS5CntN1(BaseFactor):
    """撤单节奏·5秒笔数·1日 — agent 依实证增补: 5 秒 10.8x 与 3 倍数同级, 独立一路; 全市场截面 z-score (post_processing STANDARDIZE_ZSCORE)。"""

    factor_code = "L2CR_S5_CNT_N1"
    factor_name = "撤单节奏·5秒笔数·1日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "5秒的整数秒撤单笔数, 1 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05", window=1),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc(data, (5,), "CNT", 1)


class L2CrS5CntN5(BaseFactor):
    """撤单节奏·5秒笔数·5日 — agent 依实证增补: 5 秒 10.8x 与 3 倍数同级, 独立一路; 全市场截面 z-score (post_processing STANDARDIZE_ZSCORE)。"""

    factor_code = "L2CR_S5_CNT_N5"
    factor_name = "撤单节奏·5秒笔数·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "5秒的整数秒撤单笔数, 5 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc(data, (5,), "CNT", 5)


class L2CrS5CntN10(BaseFactor):
    """撤单节奏·5秒笔数·10日 — agent 依实证增补: 5 秒 10.8x 与 3 倍数同级, 独立一路; 全市场截面 z-score (post_processing STANDARDIZE_ZSCORE)。"""

    factor_code = "L2CR_S5_CNT_N10"
    factor_name = "撤单节奏·5秒笔数·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "5秒的整数秒撤单笔数, 10 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05", window=10),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc(data, (5,), "CNT", 10)


class L2CrS5RatioN1(BaseFactor):
    """撤单节奏·5秒占比·1日 — agent 依实证增补: 5 秒 10.8x 与 3 倍数同级, 独立一路; 分交易所截面 z-score (calc 内, PostProcess 无分组参数)。"""

    factor_code = "L2CR_S5_RATIO_N1"
    factor_name = "撤单节奏·5秒占比·1日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "5秒的整数秒撤单占比, 1 日均值后分交易所截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05", window=1),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_order_count", window=1),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc(data, (5,), "RATIO", 1)


class L2CrS5RatioN5(BaseFactor):
    """撤单节奏·5秒占比·5日 — agent 依实证增补: 5 秒 10.8x 与 3 倍数同级, 独立一路; 分交易所截面 z-score (calc 内, PostProcess 无分组参数)。"""

    factor_code = "L2CR_S5_RATIO_N5"
    factor_name = "撤单节奏·5秒占比·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "5秒的整数秒撤单占比, 5 日均值后分交易所截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_order_count", window=5),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc(data, (5,), "RATIO", 5)


class L2CrS5RatioN10(BaseFactor):
    """撤单节奏·5秒占比·10日 — agent 依实证增补: 5 秒 10.8x 与 3 倍数同级, 独立一路; 分交易所截面 z-score (calc 内, PostProcess 无分组参数)。"""

    factor_code = "L2CR_S5_RATIO_N10"
    factor_name = "撤单节奏·5秒占比·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "5秒的整数秒撤单占比, 10 日均值后分交易所截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_order_count", window=10),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc(data, (5,), "RATIO", 10)
