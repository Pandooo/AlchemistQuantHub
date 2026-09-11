"""
Factor: L2CR_* (30 类) + L2CRD_* (60 类, 方向拆分) —— 撤单节奏因子网格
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


# ---------------------------------------------------------------------------
# 方向拆分因子 (L2CRD_*, 用户 2026-09-11 裁定网格):
#   撤单维度 [(3,6,9)s / (5,10)s / (1,2,4,7,8)s / 10 秒内非整数秒 / 10 秒内全部整数秒]
#   × 方向 [买单 / 卖单 / 净买单 / 买卖失衡] × 平滑 [5, 10, 20]; 只做笔数, 全市场截面 z-score
# ---------------------------------------------------------------------------
_MX_DIR = "ugreen_cn_eq_stock_l2cancel_1d_intsec{:02d}_{}"
_MX_LE10 = "ugreen_cn_eq_stock_l2cancel_1d_le10s_{}"
MIN_DIR_CANCELS = 20        # SPEC.3 min_dir_cancels: 买+卖撤单太少时失衡比不稳, 置 NaN


def _dir_sum(data: dict, secs: tuple, side: str, nonint: bool = False) -> pd.DataFrame:
    """按方向汇总某撤单维度的笔数; nonint=True 表示 10 秒内非整数秒 = le10s − Σ 整数秒。"""
    out = None
    for s in secs:
        d = data[_MX_DIR.format(s, side)]
        out = d.copy() if out is None else out.add(d, fill_value=np.nan)
    if nonint:
        le10 = data[_MX_LE10.format(side)].reindex(columns=out.columns)
        out = le10 - out
    return out


def _calc_dir(data: dict, secs: tuple, kind: str, n: int, nonint: bool = False) -> pd.Series:
    """方向拆分口径 (SPEC.4.6): 全市场截面 z-score 一律由 post_processing 完成, 这里只出原始量。"""
    buy = _dir_sum(data, secs, "buy", nonint)
    sell = _dir_sum(data, secs, "sell", nonint).reindex(columns=buy.columns)
    if kind == "BUY":
        return _window_mean(buy, n)
    if kind == "SELL":
        return _window_mean(sell, n)
    if kind == "NET":
        return _window_mean(buy - sell, n)
    total = buy + sell
    imb = (buy - sell) / total.where(total >= MIN_DIR_CANCELS)
    return _window_mean(imb, n)


class L2CrdM3BuyN5(BaseFactor):
    """撤单节奏·3倍数秒·买单撤单笔数·5日 — sec_03+06+09 (机构 3 秒节拍); 买单撤单笔数; 5 日均值后全市场截面 z-score。"""

    factor_code = "L2CRD_M3_BUY_N5"
    factor_name = "撤单节奏·3倍数秒·买单撤单笔数·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "3倍数秒撤单的买单撤单笔数, 5 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_sell", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc_dir(data, (3, 6, 9), "BUY", 5)


class L2CrdM3BuyN10(BaseFactor):
    """撤单节奏·3倍数秒·买单撤单笔数·10日 — sec_03+06+09 (机构 3 秒节拍); 买单撤单笔数; 10 日均值后全市场截面 z-score。"""

    factor_code = "L2CRD_M3_BUY_N10"
    factor_name = "撤单节奏·3倍数秒·买单撤单笔数·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "3倍数秒撤单的买单撤单笔数, 10 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_sell", window=10),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc_dir(data, (3, 6, 9), "BUY", 10)


class L2CrdM3BuyN20(BaseFactor):
    """撤单节奏·3倍数秒·买单撤单笔数·20日 — sec_03+06+09 (机构 3 秒节拍); 买单撤单笔数; 20 日均值后全市场截面 z-score。"""

    factor_code = "L2CRD_M3_BUY_N20"
    factor_name = "撤单节奏·3倍数秒·买单撤单笔数·20日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "3倍数秒撤单的买单撤单笔数, 20 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_sell", window=20),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc_dir(data, (3, 6, 9), "BUY", 20)


class L2CrdM3SellN5(BaseFactor):
    """撤单节奏·3倍数秒·卖单撤单笔数·5日 — sec_03+06+09 (机构 3 秒节拍); 卖单撤单笔数; 5 日均值后全市场截面 z-score。"""

    factor_code = "L2CRD_M3_SELL_N5"
    factor_name = "撤单节奏·3倍数秒·卖单撤单笔数·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "3倍数秒撤单的卖单撤单笔数, 5 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_sell", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc_dir(data, (3, 6, 9), "SELL", 5)


class L2CrdM3SellN10(BaseFactor):
    """撤单节奏·3倍数秒·卖单撤单笔数·10日 — sec_03+06+09 (机构 3 秒节拍); 卖单撤单笔数; 10 日均值后全市场截面 z-score。"""

    factor_code = "L2CRD_M3_SELL_N10"
    factor_name = "撤单节奏·3倍数秒·卖单撤单笔数·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "3倍数秒撤单的卖单撤单笔数, 10 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_sell", window=10),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc_dir(data, (3, 6, 9), "SELL", 10)


class L2CrdM3SellN20(BaseFactor):
    """撤单节奏·3倍数秒·卖单撤单笔数·20日 — sec_03+06+09 (机构 3 秒节拍); 卖单撤单笔数; 20 日均值后全市场截面 z-score。"""

    factor_code = "L2CRD_M3_SELL_N20"
    factor_name = "撤单节奏·3倍数秒·卖单撤单笔数·20日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "3倍数秒撤单的卖单撤单笔数, 20 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_sell", window=20),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc_dir(data, (3, 6, 9), "SELL", 20)


class L2CrdM3NetN5(BaseFactor):
    """撤单节奏·3倍数秒·净买单·5日 — sec_03+06+09 (机构 3 秒节拍); 买单撤单笔数 − 卖单撤单笔数; 5 日均值后全市场截面 z-score。"""

    factor_code = "L2CRD_M3_NET_N5"
    factor_name = "撤单节奏·3倍数秒·净买单·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "3倍数秒撤单的净买单, 5 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_sell", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc_dir(data, (3, 6, 9), "NET", 5)


class L2CrdM3NetN10(BaseFactor):
    """撤单节奏·3倍数秒·净买单·10日 — sec_03+06+09 (机构 3 秒节拍); 买单撤单笔数 − 卖单撤单笔数; 10 日均值后全市场截面 z-score。"""

    factor_code = "L2CRD_M3_NET_N10"
    factor_name = "撤单节奏·3倍数秒·净买单·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "3倍数秒撤单的净买单, 10 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_sell", window=10),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc_dir(data, (3, 6, 9), "NET", 10)


class L2CrdM3NetN20(BaseFactor):
    """撤单节奏·3倍数秒·净买单·20日 — sec_03+06+09 (机构 3 秒节拍); 买单撤单笔数 − 卖单撤单笔数; 20 日均值后全市场截面 z-score。"""

    factor_code = "L2CRD_M3_NET_N20"
    factor_name = "撤单节奏·3倍数秒·净买单·20日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "3倍数秒撤单的净买单, 20 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_sell", window=20),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc_dir(data, (3, 6, 9), "NET", 20)


class L2CrdM3ImbN5(BaseFactor):
    """撤单节奏·3倍数秒·买卖失衡·5日 — sec_03+06+09 (机构 3 秒节拍); (买撤 − 卖撤)/(买撤 + 卖撤), 分母 < MIN_DIR_CANCELS 置 NaN; 5 日均值后全市场截面 z-score。"""

    factor_code = "L2CRD_M3_IMB_N5"
    factor_name = "撤单节奏·3倍数秒·买卖失衡·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "3倍数秒撤单的买卖失衡, 5 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_sell", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc_dir(data, (3, 6, 9), "IMB", 5)


class L2CrdM3ImbN10(BaseFactor):
    """撤单节奏·3倍数秒·买卖失衡·10日 — sec_03+06+09 (机构 3 秒节拍); (买撤 − 卖撤)/(买撤 + 卖撤), 分母 < MIN_DIR_CANCELS 置 NaN; 10 日均值后全市场截面 z-score。"""

    factor_code = "L2CRD_M3_IMB_N10"
    factor_name = "撤单节奏·3倍数秒·买卖失衡·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "3倍数秒撤单的买卖失衡, 10 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_sell", window=10),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc_dir(data, (3, 6, 9), "IMB", 10)


class L2CrdM3ImbN20(BaseFactor):
    """撤单节奏·3倍数秒·买卖失衡·20日 — sec_03+06+09 (机构 3 秒节拍); (买撤 − 卖撤)/(买撤 + 卖撤), 分母 < MIN_DIR_CANCELS 置 NaN; 20 日均值后全市场截面 z-score。"""

    factor_code = "L2CRD_M3_IMB_N20"
    factor_name = "撤单节奏·3倍数秒·买卖失衡·20日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "3倍数秒撤单的买卖失衡, 20 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_sell", window=20),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc_dir(data, (3, 6, 9), "IMB", 20)


class L2CrdS510BuyN5(BaseFactor):
    """撤单节奏·5/10秒·买单撤单笔数·5日 — sec_05+10 (5 秒族); 买单撤单笔数; 5 日均值后全市场截面 z-score。"""

    factor_code = "L2CRD_S510_BUY_N5"
    factor_name = "撤单节奏·5/10秒·买单撤单笔数·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "5/10秒撤单的买单撤单笔数, 5 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_sell", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc_dir(data, (5, 10), "BUY", 5)


class L2CrdS510BuyN10(BaseFactor):
    """撤单节奏·5/10秒·买单撤单笔数·10日 — sec_05+10 (5 秒族); 买单撤单笔数; 10 日均值后全市场截面 z-score。"""

    factor_code = "L2CRD_S510_BUY_N10"
    factor_name = "撤单节奏·5/10秒·买单撤单笔数·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "5/10秒撤单的买单撤单笔数, 10 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_sell", window=10),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc_dir(data, (5, 10), "BUY", 10)


class L2CrdS510BuyN20(BaseFactor):
    """撤单节奏·5/10秒·买单撤单笔数·20日 — sec_05+10 (5 秒族); 买单撤单笔数; 20 日均值后全市场截面 z-score。"""

    factor_code = "L2CRD_S510_BUY_N20"
    factor_name = "撤单节奏·5/10秒·买单撤单笔数·20日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "5/10秒撤单的买单撤单笔数, 20 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_sell", window=20),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc_dir(data, (5, 10), "BUY", 20)


class L2CrdS510SellN5(BaseFactor):
    """撤单节奏·5/10秒·卖单撤单笔数·5日 — sec_05+10 (5 秒族); 卖单撤单笔数; 5 日均值后全市场截面 z-score。"""

    factor_code = "L2CRD_S510_SELL_N5"
    factor_name = "撤单节奏·5/10秒·卖单撤单笔数·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "5/10秒撤单的卖单撤单笔数, 5 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_sell", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc_dir(data, (5, 10), "SELL", 5)


class L2CrdS510SellN10(BaseFactor):
    """撤单节奏·5/10秒·卖单撤单笔数·10日 — sec_05+10 (5 秒族); 卖单撤单笔数; 10 日均值后全市场截面 z-score。"""

    factor_code = "L2CRD_S510_SELL_N10"
    factor_name = "撤单节奏·5/10秒·卖单撤单笔数·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "5/10秒撤单的卖单撤单笔数, 10 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_sell", window=10),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc_dir(data, (5, 10), "SELL", 10)


class L2CrdS510SellN20(BaseFactor):
    """撤单节奏·5/10秒·卖单撤单笔数·20日 — sec_05+10 (5 秒族); 卖单撤单笔数; 20 日均值后全市场截面 z-score。"""

    factor_code = "L2CRD_S510_SELL_N20"
    factor_name = "撤单节奏·5/10秒·卖单撤单笔数·20日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "5/10秒撤单的卖单撤单笔数, 20 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_sell", window=20),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc_dir(data, (5, 10), "SELL", 20)


class L2CrdS510NetN5(BaseFactor):
    """撤单节奏·5/10秒·净买单·5日 — sec_05+10 (5 秒族); 买单撤单笔数 − 卖单撤单笔数; 5 日均值后全市场截面 z-score。"""

    factor_code = "L2CRD_S510_NET_N5"
    factor_name = "撤单节奏·5/10秒·净买单·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "5/10秒撤单的净买单, 5 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_sell", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc_dir(data, (5, 10), "NET", 5)


class L2CrdS510NetN10(BaseFactor):
    """撤单节奏·5/10秒·净买单·10日 — sec_05+10 (5 秒族); 买单撤单笔数 − 卖单撤单笔数; 10 日均值后全市场截面 z-score。"""

    factor_code = "L2CRD_S510_NET_N10"
    factor_name = "撤单节奏·5/10秒·净买单·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "5/10秒撤单的净买单, 10 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_sell", window=10),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc_dir(data, (5, 10), "NET", 10)


class L2CrdS510NetN20(BaseFactor):
    """撤单节奏·5/10秒·净买单·20日 — sec_05+10 (5 秒族); 买单撤单笔数 − 卖单撤单笔数; 20 日均值后全市场截面 z-score。"""

    factor_code = "L2CRD_S510_NET_N20"
    factor_name = "撤单节奏·5/10秒·净买单·20日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "5/10秒撤单的净买单, 20 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_sell", window=20),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc_dir(data, (5, 10), "NET", 20)


class L2CrdS510ImbN5(BaseFactor):
    """撤单节奏·5/10秒·买卖失衡·5日 — sec_05+10 (5 秒族); (买撤 − 卖撤)/(买撤 + 卖撤), 分母 < MIN_DIR_CANCELS 置 NaN; 5 日均值后全市场截面 z-score。"""

    factor_code = "L2CRD_S510_IMB_N5"
    factor_name = "撤单节奏·5/10秒·买卖失衡·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "5/10秒撤单的买卖失衡, 5 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_sell", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc_dir(data, (5, 10), "IMB", 5)


class L2CrdS510ImbN10(BaseFactor):
    """撤单节奏·5/10秒·买卖失衡·10日 — sec_05+10 (5 秒族); (买撤 − 卖撤)/(买撤 + 卖撤), 分母 < MIN_DIR_CANCELS 置 NaN; 10 日均值后全市场截面 z-score。"""

    factor_code = "L2CRD_S510_IMB_N10"
    factor_name = "撤单节奏·5/10秒·买卖失衡·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "5/10秒撤单的买卖失衡, 10 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_sell", window=10),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc_dir(data, (5, 10), "IMB", 10)


class L2CrdS510ImbN20(BaseFactor):
    """撤单节奏·5/10秒·买卖失衡·20日 — sec_05+10 (5 秒族); (买撤 − 卖撤)/(买撤 + 卖撤), 分母 < MIN_DIR_CANCELS 置 NaN; 20 日均值后全市场截面 z-score。"""

    factor_code = "L2CRD_S510_IMB_N20"
    factor_name = "撤单节奏·5/10秒·买卖失衡·20日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "5/10秒撤单的买卖失衡, 20 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_sell", window=20),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc_dir(data, (5, 10), "IMB", 20)


class L2CrdNm3xBuyN5(BaseFactor):
    """撤单节奏·非3非5秒·买单撤单笔数·5日 — sec_01+02+04+07+08 (对照组); 买单撤单笔数; 5 日均值后全市场截面 z-score。"""

    factor_code = "L2CRD_NM3X_BUY_N5"
    factor_name = "撤单节奏·非3非5秒·买单撤单笔数·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "非3非5秒撤单的买单撤单笔数, 5 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_sell", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc_dir(data, (1, 2, 4, 7, 8), "BUY", 5)


class L2CrdNm3xBuyN10(BaseFactor):
    """撤单节奏·非3非5秒·买单撤单笔数·10日 — sec_01+02+04+07+08 (对照组); 买单撤单笔数; 10 日均值后全市场截面 z-score。"""

    factor_code = "L2CRD_NM3X_BUY_N10"
    factor_name = "撤单节奏·非3非5秒·买单撤单笔数·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "非3非5秒撤单的买单撤单笔数, 10 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_sell", window=10),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc_dir(data, (1, 2, 4, 7, 8), "BUY", 10)


class L2CrdNm3xBuyN20(BaseFactor):
    """撤单节奏·非3非5秒·买单撤单笔数·20日 — sec_01+02+04+07+08 (对照组); 买单撤单笔数; 20 日均值后全市场截面 z-score。"""

    factor_code = "L2CRD_NM3X_BUY_N20"
    factor_name = "撤单节奏·非3非5秒·买单撤单笔数·20日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "非3非5秒撤单的买单撤单笔数, 20 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_sell", window=20),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc_dir(data, (1, 2, 4, 7, 8), "BUY", 20)


class L2CrdNm3xSellN5(BaseFactor):
    """撤单节奏·非3非5秒·卖单撤单笔数·5日 — sec_01+02+04+07+08 (对照组); 卖单撤单笔数; 5 日均值后全市场截面 z-score。"""

    factor_code = "L2CRD_NM3X_SELL_N5"
    factor_name = "撤单节奏·非3非5秒·卖单撤单笔数·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "非3非5秒撤单的卖单撤单笔数, 5 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_sell", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc_dir(data, (1, 2, 4, 7, 8), "SELL", 5)


class L2CrdNm3xSellN10(BaseFactor):
    """撤单节奏·非3非5秒·卖单撤单笔数·10日 — sec_01+02+04+07+08 (对照组); 卖单撤单笔数; 10 日均值后全市场截面 z-score。"""

    factor_code = "L2CRD_NM3X_SELL_N10"
    factor_name = "撤单节奏·非3非5秒·卖单撤单笔数·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "非3非5秒撤单的卖单撤单笔数, 10 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_sell", window=10),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc_dir(data, (1, 2, 4, 7, 8), "SELL", 10)


class L2CrdNm3xSellN20(BaseFactor):
    """撤单节奏·非3非5秒·卖单撤单笔数·20日 — sec_01+02+04+07+08 (对照组); 卖单撤单笔数; 20 日均值后全市场截面 z-score。"""

    factor_code = "L2CRD_NM3X_SELL_N20"
    factor_name = "撤单节奏·非3非5秒·卖单撤单笔数·20日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "非3非5秒撤单的卖单撤单笔数, 20 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_sell", window=20),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc_dir(data, (1, 2, 4, 7, 8), "SELL", 20)


class L2CrdNm3xNetN5(BaseFactor):
    """撤单节奏·非3非5秒·净买单·5日 — sec_01+02+04+07+08 (对照组); 买单撤单笔数 − 卖单撤单笔数; 5 日均值后全市场截面 z-score。"""

    factor_code = "L2CRD_NM3X_NET_N5"
    factor_name = "撤单节奏·非3非5秒·净买单·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "非3非5秒撤单的净买单, 5 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_sell", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc_dir(data, (1, 2, 4, 7, 8), "NET", 5)


class L2CrdNm3xNetN10(BaseFactor):
    """撤单节奏·非3非5秒·净买单·10日 — sec_01+02+04+07+08 (对照组); 买单撤单笔数 − 卖单撤单笔数; 10 日均值后全市场截面 z-score。"""

    factor_code = "L2CRD_NM3X_NET_N10"
    factor_name = "撤单节奏·非3非5秒·净买单·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "非3非5秒撤单的净买单, 10 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_sell", window=10),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc_dir(data, (1, 2, 4, 7, 8), "NET", 10)


class L2CrdNm3xNetN20(BaseFactor):
    """撤单节奏·非3非5秒·净买单·20日 — sec_01+02+04+07+08 (对照组); 买单撤单笔数 − 卖单撤单笔数; 20 日均值后全市场截面 z-score。"""

    factor_code = "L2CRD_NM3X_NET_N20"
    factor_name = "撤单节奏·非3非5秒·净买单·20日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "非3非5秒撤单的净买单, 20 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_sell", window=20),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc_dir(data, (1, 2, 4, 7, 8), "NET", 20)


class L2CrdNm3xImbN5(BaseFactor):
    """撤单节奏·非3非5秒·买卖失衡·5日 — sec_01+02+04+07+08 (对照组); (买撤 − 卖撤)/(买撤 + 卖撤), 分母 < MIN_DIR_CANCELS 置 NaN; 5 日均值后全市场截面 z-score。"""

    factor_code = "L2CRD_NM3X_IMB_N5"
    factor_name = "撤单节奏·非3非5秒·买卖失衡·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "非3非5秒撤单的买卖失衡, 5 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_sell", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc_dir(data, (1, 2, 4, 7, 8), "IMB", 5)


class L2CrdNm3xImbN10(BaseFactor):
    """撤单节奏·非3非5秒·买卖失衡·10日 — sec_01+02+04+07+08 (对照组); (买撤 − 卖撤)/(买撤 + 卖撤), 分母 < MIN_DIR_CANCELS 置 NaN; 10 日均值后全市场截面 z-score。"""

    factor_code = "L2CRD_NM3X_IMB_N10"
    factor_name = "撤单节奏·非3非5秒·买卖失衡·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "非3非5秒撤单的买卖失衡, 10 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_sell", window=10),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc_dir(data, (1, 2, 4, 7, 8), "IMB", 10)


class L2CrdNm3xImbN20(BaseFactor):
    """撤单节奏·非3非5秒·买卖失衡·20日 — sec_01+02+04+07+08 (对照组); (买撤 − 卖撤)/(买撤 + 卖撤), 分母 < MIN_DIR_CANCELS 置 NaN; 20 日均值后全市场截面 z-score。"""

    factor_code = "L2CRD_NM3X_IMB_N20"
    factor_name = "撤单节奏·非3非5秒·买卖失衡·20日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "非3非5秒撤单的买卖失衡, 20 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_sell", window=20),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc_dir(data, (1, 2, 4, 7, 8), "IMB", 20)


class L2CrdAllintBuyN5(BaseFactor):
    """撤单节奏·10秒内整数秒·买单撤单笔数·5日 — sec_01..10 全部整数秒; 买单撤单笔数; 5 日均值后全市场截面 z-score。"""

    factor_code = "L2CRD_ALLINT_BUY_N5"
    factor_name = "撤单节奏·10秒内整数秒·买单撤单笔数·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "10秒内整数秒撤单的买单撤单笔数, 5 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_sell", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc_dir(data, (1, 2, 3, 4, 5, 6, 7, 8, 9, 10), "BUY", 5)


class L2CrdAllintBuyN10(BaseFactor):
    """撤单节奏·10秒内整数秒·买单撤单笔数·10日 — sec_01..10 全部整数秒; 买单撤单笔数; 10 日均值后全市场截面 z-score。"""

    factor_code = "L2CRD_ALLINT_BUY_N10"
    factor_name = "撤单节奏·10秒内整数秒·买单撤单笔数·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "10秒内整数秒撤单的买单撤单笔数, 10 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_sell", window=10),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc_dir(data, (1, 2, 3, 4, 5, 6, 7, 8, 9, 10), "BUY", 10)


class L2CrdAllintBuyN20(BaseFactor):
    """撤单节奏·10秒内整数秒·买单撤单笔数·20日 — sec_01..10 全部整数秒; 买单撤单笔数; 20 日均值后全市场截面 z-score。"""

    factor_code = "L2CRD_ALLINT_BUY_N20"
    factor_name = "撤单节奏·10秒内整数秒·买单撤单笔数·20日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "10秒内整数秒撤单的买单撤单笔数, 20 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_sell", window=20),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc_dir(data, (1, 2, 3, 4, 5, 6, 7, 8, 9, 10), "BUY", 20)


class L2CrdAllintSellN5(BaseFactor):
    """撤单节奏·10秒内整数秒·卖单撤单笔数·5日 — sec_01..10 全部整数秒; 卖单撤单笔数; 5 日均值后全市场截面 z-score。"""

    factor_code = "L2CRD_ALLINT_SELL_N5"
    factor_name = "撤单节奏·10秒内整数秒·卖单撤单笔数·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "10秒内整数秒撤单的卖单撤单笔数, 5 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_sell", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc_dir(data, (1, 2, 3, 4, 5, 6, 7, 8, 9, 10), "SELL", 5)


class L2CrdAllintSellN10(BaseFactor):
    """撤单节奏·10秒内整数秒·卖单撤单笔数·10日 — sec_01..10 全部整数秒; 卖单撤单笔数; 10 日均值后全市场截面 z-score。"""

    factor_code = "L2CRD_ALLINT_SELL_N10"
    factor_name = "撤单节奏·10秒内整数秒·卖单撤单笔数·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "10秒内整数秒撤单的卖单撤单笔数, 10 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_sell", window=10),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc_dir(data, (1, 2, 3, 4, 5, 6, 7, 8, 9, 10), "SELL", 10)


class L2CrdAllintSellN20(BaseFactor):
    """撤单节奏·10秒内整数秒·卖单撤单笔数·20日 — sec_01..10 全部整数秒; 卖单撤单笔数; 20 日均值后全市场截面 z-score。"""

    factor_code = "L2CRD_ALLINT_SELL_N20"
    factor_name = "撤单节奏·10秒内整数秒·卖单撤单笔数·20日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "10秒内整数秒撤单的卖单撤单笔数, 20 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_sell", window=20),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc_dir(data, (1, 2, 3, 4, 5, 6, 7, 8, 9, 10), "SELL", 20)


class L2CrdAllintNetN5(BaseFactor):
    """撤单节奏·10秒内整数秒·净买单·5日 — sec_01..10 全部整数秒; 买单撤单笔数 − 卖单撤单笔数; 5 日均值后全市场截面 z-score。"""

    factor_code = "L2CRD_ALLINT_NET_N5"
    factor_name = "撤单节奏·10秒内整数秒·净买单·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "10秒内整数秒撤单的净买单, 5 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_sell", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc_dir(data, (1, 2, 3, 4, 5, 6, 7, 8, 9, 10), "NET", 5)


class L2CrdAllintNetN10(BaseFactor):
    """撤单节奏·10秒内整数秒·净买单·10日 — sec_01..10 全部整数秒; 买单撤单笔数 − 卖单撤单笔数; 10 日均值后全市场截面 z-score。"""

    factor_code = "L2CRD_ALLINT_NET_N10"
    factor_name = "撤单节奏·10秒内整数秒·净买单·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "10秒内整数秒撤单的净买单, 10 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_sell", window=10),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc_dir(data, (1, 2, 3, 4, 5, 6, 7, 8, 9, 10), "NET", 10)


class L2CrdAllintNetN20(BaseFactor):
    """撤单节奏·10秒内整数秒·净买单·20日 — sec_01..10 全部整数秒; 买单撤单笔数 − 卖单撤单笔数; 20 日均值后全市场截面 z-score。"""

    factor_code = "L2CRD_ALLINT_NET_N20"
    factor_name = "撤单节奏·10秒内整数秒·净买单·20日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "10秒内整数秒撤单的净买单, 20 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_sell", window=20),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc_dir(data, (1, 2, 3, 4, 5, 6, 7, 8, 9, 10), "NET", 20)


class L2CrdAllintImbN5(BaseFactor):
    """撤单节奏·10秒内整数秒·买卖失衡·5日 — sec_01..10 全部整数秒; (买撤 − 卖撤)/(买撤 + 卖撤), 分母 < MIN_DIR_CANCELS 置 NaN; 5 日均值后全市场截面 z-score。"""

    factor_code = "L2CRD_ALLINT_IMB_N5"
    factor_name = "撤单节奏·10秒内整数秒·买卖失衡·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "10秒内整数秒撤单的买卖失衡, 5 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_sell", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc_dir(data, (1, 2, 3, 4, 5, 6, 7, 8, 9, 10), "IMB", 5)


class L2CrdAllintImbN10(BaseFactor):
    """撤单节奏·10秒内整数秒·买卖失衡·10日 — sec_01..10 全部整数秒; (买撤 − 卖撤)/(买撤 + 卖撤), 分母 < MIN_DIR_CANCELS 置 NaN; 10 日均值后全市场截面 z-score。"""

    factor_code = "L2CRD_ALLINT_IMB_N10"
    factor_name = "撤单节奏·10秒内整数秒·买卖失衡·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "10秒内整数秒撤单的买卖失衡, 10 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_sell", window=10),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc_dir(data, (1, 2, 3, 4, 5, 6, 7, 8, 9, 10), "IMB", 10)


class L2CrdAllintImbN20(BaseFactor):
    """撤单节奏·10秒内整数秒·买卖失衡·20日 — sec_01..10 全部整数秒; (买撤 − 卖撤)/(买撤 + 卖撤), 分母 < MIN_DIR_CANCELS 置 NaN; 20 日均值后全市场截面 z-score。"""

    factor_code = "L2CRD_ALLINT_IMB_N20"
    factor_name = "撤单节奏·10秒内整数秒·买卖失衡·20日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "10秒内整数秒撤单的买卖失衡, 20 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_sell", window=20),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc_dir(data, (1, 2, 3, 4, 5, 6, 7, 8, 9, 10), "IMB", 20)


class L2CrdNonintBuyN5(BaseFactor):
    """撤单节奏·10秒内非整数秒·买单撤单笔数·5日 — cancels_le10s − Σ sec_01..10 (10 秒内非整数秒撤单); 买单撤单笔数; 5 日均值后全市场截面 z-score。"""

    factor_code = "L2CRD_NONINT_BUY_N5"
    factor_name = "撤单节奏·10秒内非整数秒·买单撤单笔数·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "10秒内非整数秒撤单的买单撤单笔数, 5 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_le10s_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_le10s_sell", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc_dir(data, (1, 2, 3, 4, 5, 6, 7, 8, 9, 10), "BUY", 5, nonint=True)


class L2CrdNonintBuyN10(BaseFactor):
    """撤单节奏·10秒内非整数秒·买单撤单笔数·10日 — cancels_le10s − Σ sec_01..10 (10 秒内非整数秒撤单); 买单撤单笔数; 10 日均值后全市场截面 z-score。"""

    factor_code = "L2CRD_NONINT_BUY_N10"
    factor_name = "撤单节奏·10秒内非整数秒·买单撤单笔数·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "10秒内非整数秒撤单的买单撤单笔数, 10 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_le10s_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_le10s_sell", window=10),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc_dir(data, (1, 2, 3, 4, 5, 6, 7, 8, 9, 10), "BUY", 10, nonint=True)


class L2CrdNonintBuyN20(BaseFactor):
    """撤单节奏·10秒内非整数秒·买单撤单笔数·20日 — cancels_le10s − Σ sec_01..10 (10 秒内非整数秒撤单); 买单撤单笔数; 20 日均值后全市场截面 z-score。"""

    factor_code = "L2CRD_NONINT_BUY_N20"
    factor_name = "撤单节奏·10秒内非整数秒·买单撤单笔数·20日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "10秒内非整数秒撤单的买单撤单笔数, 20 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_le10s_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_le10s_sell", window=20),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc_dir(data, (1, 2, 3, 4, 5, 6, 7, 8, 9, 10), "BUY", 20, nonint=True)


class L2CrdNonintSellN5(BaseFactor):
    """撤单节奏·10秒内非整数秒·卖单撤单笔数·5日 — cancels_le10s − Σ sec_01..10 (10 秒内非整数秒撤单); 卖单撤单笔数; 5 日均值后全市场截面 z-score。"""

    factor_code = "L2CRD_NONINT_SELL_N5"
    factor_name = "撤单节奏·10秒内非整数秒·卖单撤单笔数·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "10秒内非整数秒撤单的卖单撤单笔数, 5 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_le10s_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_le10s_sell", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc_dir(data, (1, 2, 3, 4, 5, 6, 7, 8, 9, 10), "SELL", 5, nonint=True)


class L2CrdNonintSellN10(BaseFactor):
    """撤单节奏·10秒内非整数秒·卖单撤单笔数·10日 — cancels_le10s − Σ sec_01..10 (10 秒内非整数秒撤单); 卖单撤单笔数; 10 日均值后全市场截面 z-score。"""

    factor_code = "L2CRD_NONINT_SELL_N10"
    factor_name = "撤单节奏·10秒内非整数秒·卖单撤单笔数·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "10秒内非整数秒撤单的卖单撤单笔数, 10 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_le10s_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_le10s_sell", window=10),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc_dir(data, (1, 2, 3, 4, 5, 6, 7, 8, 9, 10), "SELL", 10, nonint=True)


class L2CrdNonintSellN20(BaseFactor):
    """撤单节奏·10秒内非整数秒·卖单撤单笔数·20日 — cancels_le10s − Σ sec_01..10 (10 秒内非整数秒撤单); 卖单撤单笔数; 20 日均值后全市场截面 z-score。"""

    factor_code = "L2CRD_NONINT_SELL_N20"
    factor_name = "撤单节奏·10秒内非整数秒·卖单撤单笔数·20日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "10秒内非整数秒撤单的卖单撤单笔数, 20 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_le10s_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_le10s_sell", window=20),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc_dir(data, (1, 2, 3, 4, 5, 6, 7, 8, 9, 10), "SELL", 20, nonint=True)


class L2CrdNonintNetN5(BaseFactor):
    """撤单节奏·10秒内非整数秒·净买单·5日 — cancels_le10s − Σ sec_01..10 (10 秒内非整数秒撤单); 买单撤单笔数 − 卖单撤单笔数; 5 日均值后全市场截面 z-score。"""

    factor_code = "L2CRD_NONINT_NET_N5"
    factor_name = "撤单节奏·10秒内非整数秒·净买单·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "10秒内非整数秒撤单的净买单, 5 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_le10s_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_le10s_sell", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc_dir(data, (1, 2, 3, 4, 5, 6, 7, 8, 9, 10), "NET", 5, nonint=True)


class L2CrdNonintNetN10(BaseFactor):
    """撤单节奏·10秒内非整数秒·净买单·10日 — cancels_le10s − Σ sec_01..10 (10 秒内非整数秒撤单); 买单撤单笔数 − 卖单撤单笔数; 10 日均值后全市场截面 z-score。"""

    factor_code = "L2CRD_NONINT_NET_N10"
    factor_name = "撤单节奏·10秒内非整数秒·净买单·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "10秒内非整数秒撤单的净买单, 10 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_le10s_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_le10s_sell", window=10),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc_dir(data, (1, 2, 3, 4, 5, 6, 7, 8, 9, 10), "NET", 10, nonint=True)


class L2CrdNonintNetN20(BaseFactor):
    """撤单节奏·10秒内非整数秒·净买单·20日 — cancels_le10s − Σ sec_01..10 (10 秒内非整数秒撤单); 买单撤单笔数 − 卖单撤单笔数; 20 日均值后全市场截面 z-score。"""

    factor_code = "L2CRD_NONINT_NET_N20"
    factor_name = "撤单节奏·10秒内非整数秒·净买单·20日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "10秒内非整数秒撤单的净买单, 20 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_le10s_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_le10s_sell", window=20),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc_dir(data, (1, 2, 3, 4, 5, 6, 7, 8, 9, 10), "NET", 20, nonint=True)


class L2CrdNonintImbN5(BaseFactor):
    """撤单节奏·10秒内非整数秒·买卖失衡·5日 — cancels_le10s − Σ sec_01..10 (10 秒内非整数秒撤单); (买撤 − 卖撤)/(买撤 + 卖撤), 分母 < MIN_DIR_CANCELS 置 NaN; 5 日均值后全市场截面 z-score。"""

    factor_code = "L2CRD_NONINT_IMB_N5"
    factor_name = "撤单节奏·10秒内非整数秒·买卖失衡·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "10秒内非整数秒撤单的买卖失衡, 5 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_sell", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_le10s_buy", window=5),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_le10s_sell", window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc_dir(data, (1, 2, 3, 4, 5, 6, 7, 8, 9, 10), "IMB", 5, nonint=True)


class L2CrdNonintImbN10(BaseFactor):
    """撤单节奏·10秒内非整数秒·买卖失衡·10日 — cancels_le10s − Σ sec_01..10 (10 秒内非整数秒撤单); (买撤 − 卖撤)/(买撤 + 卖撤), 分母 < MIN_DIR_CANCELS 置 NaN; 10 日均值后全市场截面 z-score。"""

    factor_code = "L2CRD_NONINT_IMB_N10"
    factor_name = "撤单节奏·10秒内非整数秒·买卖失衡·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "10秒内非整数秒撤单的买卖失衡, 10 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_sell", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_le10s_buy", window=10),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_le10s_sell", window=10),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc_dir(data, (1, 2, 3, 4, 5, 6, 7, 8, 9, 10), "IMB", 10, nonint=True)


class L2CrdNonintImbN20(BaseFactor):
    """撤单节奏·10秒内非整数秒·买卖失衡·20日 — cancels_le10s − Σ sec_01..10 (10 秒内非整数秒撤单); (买撤 − 卖撤)/(买撤 + 卖撤), 分母 < MIN_DIR_CANCELS 置 NaN; 20 日均值后全市场截面 z-score。"""

    factor_code = "L2CRD_NONINT_IMB_N20"
    factor_name = "撤单节奏·10秒内非整数秒·买卖失衡·20日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "10秒内非整数秒撤单的买卖失衡, 20 日均值后全市场截面标准化"
    origin = "self_built"

    dependencies = (
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec01_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec02_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec03_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec04_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec05_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec06_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec07_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec08_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec09_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_intsec10_sell", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_le10s_buy", window=20),
        Dependency("ugreen_cn_eq_stock_l2cancel_1d_le10s_sell", window=20),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        return _calc_dir(data, (1, 2, 3, 4, 5, 6, 7, 8, 9, 10), "IMB", 20, nonint=True)
