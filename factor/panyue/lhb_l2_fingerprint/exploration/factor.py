"""龙虎榜席位 × L2 订单行为 · 各类参与者买卖强度因子族 (LHBFP_*, 45 个)

SPEC: factor/panyue/lhb_l2_fingerprint/SPEC.md §6 (因子集声明) / §4.27 (强度的来历) / 实验 E25
上游: 8 张强度矩阵 lhbfp_cn_eq_stock_strength_1d_{inst,quant,lasa,connect}_{buy,sell}
      强度 = 该类参与者在该侧的金额占当日成交额比例的估计 (按年滚动, 模型只用应用年之前的数据)

三族 × 平滑三档 (当日 / 5 日 / 20 日均值; 窗口内任一日缺失则为空):
  强度本身   LHBFP_<群体>_<方向>_N<n>     ln(强度)
  买卖差     LHBFP_<群体>_NET_N<n>        ln(买入强度) − ln(卖出强度)
  群体对比   LHBFP_PRO_{BUY,SELL,ALL}_N<n>  ln(机构 + 量化通道 + 北向 的强度之和) − ln(散户强度)
calc() 只出原始量, 不做去极值 / 标准化 / 中性化; 不预设方向 (多头端由回测结果判定)。
本文件由一段生成脚本一次写出 (类逐个显式声明, 便于 standard 入库时按类拆散); 改定义请改 _calc_* 函数。
§6.1 补充口径 (2026-11-18): 10 日均值 _N10 + 累计强度 _CS<n> + 累计成交占流通股本 _CT<n> (n = 10 / 20), 共 75 个类, 见文件末尾。
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from quant_core.factor import BaseFactor, Dependency

_MX = "lhbfp_cn_eq_stock_strength_1d_{}_{}"


def _ln(data: dict, group: str, side: str) -> pd.DataFrame:
    s = data[_MX.format(group, side)]
    return np.log(s.where(s > 0))


def _window_mean(df: pd.DataFrame, n: int) -> pd.Series:
    """过去 n 个交易日的均值; 不足 n 日或窗口内有缺失 → 空 (SPEC §6: min_periods = N)。"""
    if df is None or len(df) < n:
        return pd.Series(np.nan, index=(df.columns if df is not None else []))
    return df.iloc[-n:].mean(axis=0, skipna=False)


def _calc_level(data: dict, group: str, side: str, n: int) -> pd.Series:
    return _window_mean(_ln(data, group, side), n)


def _calc_net(data: dict, group: str, n: int) -> pd.Series:
    b = _ln(data, group, "buy")
    return _window_mean(b - _ln(data, group, "sell").reindex(columns=b.columns), n)


def _calc_pro(data: dict, sides: tuple, n: int) -> pd.Series:
    base = data[_MX.format("inst", sides[0])]
    def tot(groups: tuple) -> pd.DataFrame:
        out = None
        for g in groups:
            for s in sides:
                x = data[_MX.format(g, s)].reindex(columns=base.columns)
                out = x if out is None else out + x          # 任一项缺失则合计为空
        return out
    pro, retail = tot(("inst", "quant", "connect")), tot(("lasa",))
    return _window_mean(np.log(pro.where(pro > 0)) - np.log(retail.where(retail > 0)), n)



# ── §6.1 补充口径 (2026-11-18): 累计强度 (CS) / 累计成交占流通股本 (CT) ──
_TO = "ricequant_cn_eq_stock_turnover_1d_today"


def _window_sum(df: pd.DataFrame, n: int) -> pd.Series:
    """过去 n 个交易日加总; 不足 n 日或窗口内有缺失 → 空。"""
    if df is None or len(df) < n:
        return pd.Series(np.nan, index=(df.columns if df is not None else []))
    return df.iloc[-n:].sum(axis=0, min_count=n)


def _daily(data: dict, group: str, side: str, kind: str) -> pd.DataFrame:
    """逐日量: CS = 强度 (封顶 1); CT = 强度 × 当日换手率 (该类参与者当天的成交占流通股本的比例)。"""
    s = data[_MX.format(group, side)]
    x = s.where(s > 0).clip(upper=1.0)
    if kind == "CT":
        x = x * data[_TO].reindex(index=x.index, columns=x.columns)
    return x


def _calc_cum_level(data: dict, group: str, side: str, kind: str, n: int) -> pd.Series:
    return _window_sum(_daily(data, group, side, kind), n)


def _calc_cum_net(data: dict, group: str, kind: str, n: int) -> pd.Series:
    b = _daily(data, group, "buy", kind)
    return _window_sum(b - _daily(data, group, "sell", kind).reindex(columns=b.columns), n)


def _calc_cum_pro(data: dict, sides: tuple, kind: str, n: int) -> pd.Series:
    base = data[_MX.format("inst", sides[0])]
    def tot(groups: tuple) -> pd.DataFrame:
        out = None
        for g in groups:
            for sd in sides:
                x = _daily(data, g, sd, kind).reindex(columns=base.columns)
                out = x if out is None else out + x
        return out
    pro, retail = _window_sum(tot(("inst", "quant", "connect")), n), _window_sum(tot(("lasa",)), n)
    return np.log(pro.where(pro > 0)) - np.log(retail.where(retail > 0))

class LhbfpInstBuyN1(BaseFactor):
    """机构买入强度·当日 — 机构买入强度 (占当日成交额比例的估计) 的对数, 当日值。"""

    factor_code = "LHBFP_INST_BUY_N1"
    factor_name = "机构买入强度·当日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "机构买入强度 (占当日成交额比例的估计) 的对数, 当日值。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_inst_buy", window=1),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_level(data, "inst", "buy", 1)


class LhbfpInstBuyN5(BaseFactor):
    """机构买入强度·5日 — 机构买入强度 (占当日成交额比例的估计) 的对数, 5日均值。"""

    factor_code = "LHBFP_INST_BUY_N5"
    factor_name = "机构买入强度·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "机构买入强度 (占当日成交额比例的估计) 的对数, 5日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_inst_buy", window=5),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_level(data, "inst", "buy", 5)


class LhbfpInstBuyN20(BaseFactor):
    """机构买入强度·20日 — 机构买入强度 (占当日成交额比例的估计) 的对数, 20日均值。"""

    factor_code = "LHBFP_INST_BUY_N20"
    factor_name = "机构买入强度·20日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "机构买入强度 (占当日成交额比例的估计) 的对数, 20日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_inst_buy", window=20),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_level(data, "inst", "buy", 20)


class LhbfpInstSellN1(BaseFactor):
    """机构卖出强度·当日 — 机构卖出强度 (占当日成交额比例的估计) 的对数, 当日值。"""

    factor_code = "LHBFP_INST_SELL_N1"
    factor_name = "机构卖出强度·当日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "机构卖出强度 (占当日成交额比例的估计) 的对数, 当日值。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_inst_sell", window=1),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_level(data, "inst", "sell", 1)


class LhbfpInstSellN5(BaseFactor):
    """机构卖出强度·5日 — 机构卖出强度 (占当日成交额比例的估计) 的对数, 5日均值。"""

    factor_code = "LHBFP_INST_SELL_N5"
    factor_name = "机构卖出强度·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "机构卖出强度 (占当日成交额比例的估计) 的对数, 5日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_inst_sell", window=5),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_level(data, "inst", "sell", 5)


class LhbfpInstSellN20(BaseFactor):
    """机构卖出强度·20日 — 机构卖出强度 (占当日成交额比例的估计) 的对数, 20日均值。"""

    factor_code = "LHBFP_INST_SELL_N20"
    factor_name = "机构卖出强度·20日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "机构卖出强度 (占当日成交额比例的估计) 的对数, 20日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_inst_sell", window=20),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_level(data, "inst", "sell", 20)


class LhbfpQuantBuyN1(BaseFactor):
    """量化通道买入强度·当日 — 量化通道买入强度 (占当日成交额比例的估计) 的对数, 当日值。"""

    factor_code = "LHBFP_QUANT_BUY_N1"
    factor_name = "量化通道买入强度·当日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "量化通道买入强度 (占当日成交额比例的估计) 的对数, 当日值。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_quant_buy", window=1),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_level(data, "quant", "buy", 1)


class LhbfpQuantBuyN5(BaseFactor):
    """量化通道买入强度·5日 — 量化通道买入强度 (占当日成交额比例的估计) 的对数, 5日均值。"""

    factor_code = "LHBFP_QUANT_BUY_N5"
    factor_name = "量化通道买入强度·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "量化通道买入强度 (占当日成交额比例的估计) 的对数, 5日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_quant_buy", window=5),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_level(data, "quant", "buy", 5)


class LhbfpQuantBuyN20(BaseFactor):
    """量化通道买入强度·20日 — 量化通道买入强度 (占当日成交额比例的估计) 的对数, 20日均值。"""

    factor_code = "LHBFP_QUANT_BUY_N20"
    factor_name = "量化通道买入强度·20日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "量化通道买入强度 (占当日成交额比例的估计) 的对数, 20日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_quant_buy", window=20),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_level(data, "quant", "buy", 20)


class LhbfpQuantSellN1(BaseFactor):
    """量化通道卖出强度·当日 — 量化通道卖出强度 (占当日成交额比例的估计) 的对数, 当日值。"""

    factor_code = "LHBFP_QUANT_SELL_N1"
    factor_name = "量化通道卖出强度·当日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "量化通道卖出强度 (占当日成交额比例的估计) 的对数, 当日值。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_quant_sell", window=1),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_level(data, "quant", "sell", 1)


class LhbfpQuantSellN5(BaseFactor):
    """量化通道卖出强度·5日 — 量化通道卖出强度 (占当日成交额比例的估计) 的对数, 5日均值。"""

    factor_code = "LHBFP_QUANT_SELL_N5"
    factor_name = "量化通道卖出强度·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "量化通道卖出强度 (占当日成交额比例的估计) 的对数, 5日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_quant_sell", window=5),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_level(data, "quant", "sell", 5)


class LhbfpQuantSellN20(BaseFactor):
    """量化通道卖出强度·20日 — 量化通道卖出强度 (占当日成交额比例的估计) 的对数, 20日均值。"""

    factor_code = "LHBFP_QUANT_SELL_N20"
    factor_name = "量化通道卖出强度·20日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "量化通道卖出强度 (占当日成交额比例的估计) 的对数, 20日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_quant_sell", window=20),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_level(data, "quant", "sell", 20)


class LhbfpLasaBuyN1(BaseFactor):
    """散户买入强度·当日 — 散户买入强度 (占当日成交额比例的估计) 的对数, 当日值。"""

    factor_code = "LHBFP_LASA_BUY_N1"
    factor_name = "散户买入强度·当日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "散户买入强度 (占当日成交额比例的估计) 的对数, 当日值。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_lasa_buy", window=1),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_level(data, "lasa", "buy", 1)


class LhbfpLasaBuyN5(BaseFactor):
    """散户买入强度·5日 — 散户买入强度 (占当日成交额比例的估计) 的对数, 5日均值。"""

    factor_code = "LHBFP_LASA_BUY_N5"
    factor_name = "散户买入强度·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "散户买入强度 (占当日成交额比例的估计) 的对数, 5日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_lasa_buy", window=5),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_level(data, "lasa", "buy", 5)


class LhbfpLasaBuyN20(BaseFactor):
    """散户买入强度·20日 — 散户买入强度 (占当日成交额比例的估计) 的对数, 20日均值。"""

    factor_code = "LHBFP_LASA_BUY_N20"
    factor_name = "散户买入强度·20日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "散户买入强度 (占当日成交额比例的估计) 的对数, 20日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_lasa_buy", window=20),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_level(data, "lasa", "buy", 20)


class LhbfpLasaSellN1(BaseFactor):
    """散户卖出强度·当日 — 散户卖出强度 (占当日成交额比例的估计) 的对数, 当日值。"""

    factor_code = "LHBFP_LASA_SELL_N1"
    factor_name = "散户卖出强度·当日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "散户卖出强度 (占当日成交额比例的估计) 的对数, 当日值。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_lasa_sell", window=1),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_level(data, "lasa", "sell", 1)


class LhbfpLasaSellN5(BaseFactor):
    """散户卖出强度·5日 — 散户卖出强度 (占当日成交额比例的估计) 的对数, 5日均值。"""

    factor_code = "LHBFP_LASA_SELL_N5"
    factor_name = "散户卖出强度·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "散户卖出强度 (占当日成交额比例的估计) 的对数, 5日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_lasa_sell", window=5),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_level(data, "lasa", "sell", 5)


class LhbfpLasaSellN20(BaseFactor):
    """散户卖出强度·20日 — 散户卖出强度 (占当日成交额比例的估计) 的对数, 20日均值。"""

    factor_code = "LHBFP_LASA_SELL_N20"
    factor_name = "散户卖出强度·20日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "散户卖出强度 (占当日成交额比例的估计) 的对数, 20日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_lasa_sell", window=20),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_level(data, "lasa", "sell", 20)


class LhbfpConnectBuyN1(BaseFactor):
    """北向买入强度·当日 — 北向买入强度 (占当日成交额比例的估计) 的对数, 当日值。"""

    factor_code = "LHBFP_CONNECT_BUY_N1"
    factor_name = "北向买入强度·当日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "北向买入强度 (占当日成交额比例的估计) 的对数, 当日值。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_connect_buy", window=1),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_level(data, "connect", "buy", 1)


class LhbfpConnectBuyN5(BaseFactor):
    """北向买入强度·5日 — 北向买入强度 (占当日成交额比例的估计) 的对数, 5日均值。"""

    factor_code = "LHBFP_CONNECT_BUY_N5"
    factor_name = "北向买入强度·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "北向买入强度 (占当日成交额比例的估计) 的对数, 5日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_connect_buy", window=5),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_level(data, "connect", "buy", 5)


class LhbfpConnectBuyN20(BaseFactor):
    """北向买入强度·20日 — 北向买入强度 (占当日成交额比例的估计) 的对数, 20日均值。"""

    factor_code = "LHBFP_CONNECT_BUY_N20"
    factor_name = "北向买入强度·20日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "北向买入强度 (占当日成交额比例的估计) 的对数, 20日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_connect_buy", window=20),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_level(data, "connect", "buy", 20)


class LhbfpConnectSellN1(BaseFactor):
    """北向卖出强度·当日 — 北向卖出强度 (占当日成交额比例的估计) 的对数, 当日值。"""

    factor_code = "LHBFP_CONNECT_SELL_N1"
    factor_name = "北向卖出强度·当日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "北向卖出强度 (占当日成交额比例的估计) 的对数, 当日值。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_connect_sell", window=1),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_level(data, "connect", "sell", 1)


class LhbfpConnectSellN5(BaseFactor):
    """北向卖出强度·5日 — 北向卖出强度 (占当日成交额比例的估计) 的对数, 5日均值。"""

    factor_code = "LHBFP_CONNECT_SELL_N5"
    factor_name = "北向卖出强度·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "北向卖出强度 (占当日成交额比例的估计) 的对数, 5日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_connect_sell", window=5),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_level(data, "connect", "sell", 5)


class LhbfpConnectSellN20(BaseFactor):
    """北向卖出强度·20日 — 北向卖出强度 (占当日成交额比例的估计) 的对数, 20日均值。"""

    factor_code = "LHBFP_CONNECT_SELL_N20"
    factor_name = "北向卖出强度·20日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "北向卖出强度 (占当日成交额比例的估计) 的对数, 20日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_connect_sell", window=20),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_level(data, "connect", "sell", 20)


class LhbfpInstNetN1(BaseFactor):
    """机构买卖差·当日 — 机构买入强度与卖出强度之比的对数, 当日值。"""

    factor_code = "LHBFP_INST_NET_N1"
    factor_name = "机构买卖差·当日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "机构买入强度与卖出强度之比的对数, 当日值。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_inst_buy", window=1),
        Dependency("lhbfp_cn_eq_stock_strength_1d_inst_sell", window=1),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_net(data, "inst", 1)


class LhbfpInstNetN5(BaseFactor):
    """机构买卖差·5日 — 机构买入强度与卖出强度之比的对数, 5日均值。"""

    factor_code = "LHBFP_INST_NET_N5"
    factor_name = "机构买卖差·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "机构买入强度与卖出强度之比的对数, 5日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_inst_buy", window=5),
        Dependency("lhbfp_cn_eq_stock_strength_1d_inst_sell", window=5),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_net(data, "inst", 5)


class LhbfpInstNetN20(BaseFactor):
    """机构买卖差·20日 — 机构买入强度与卖出强度之比的对数, 20日均值。"""

    factor_code = "LHBFP_INST_NET_N20"
    factor_name = "机构买卖差·20日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "机构买入强度与卖出强度之比的对数, 20日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_inst_buy", window=20),
        Dependency("lhbfp_cn_eq_stock_strength_1d_inst_sell", window=20),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_net(data, "inst", 20)


class LhbfpQuantNetN1(BaseFactor):
    """量化通道买卖差·当日 — 量化通道买入强度与卖出强度之比的对数, 当日值。"""

    factor_code = "LHBFP_QUANT_NET_N1"
    factor_name = "量化通道买卖差·当日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "量化通道买入强度与卖出强度之比的对数, 当日值。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_quant_buy", window=1),
        Dependency("lhbfp_cn_eq_stock_strength_1d_quant_sell", window=1),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_net(data, "quant", 1)


class LhbfpQuantNetN5(BaseFactor):
    """量化通道买卖差·5日 — 量化通道买入强度与卖出强度之比的对数, 5日均值。"""

    factor_code = "LHBFP_QUANT_NET_N5"
    factor_name = "量化通道买卖差·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "量化通道买入强度与卖出强度之比的对数, 5日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_quant_buy", window=5),
        Dependency("lhbfp_cn_eq_stock_strength_1d_quant_sell", window=5),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_net(data, "quant", 5)


class LhbfpQuantNetN20(BaseFactor):
    """量化通道买卖差·20日 — 量化通道买入强度与卖出强度之比的对数, 20日均值。"""

    factor_code = "LHBFP_QUANT_NET_N20"
    factor_name = "量化通道买卖差·20日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "量化通道买入强度与卖出强度之比的对数, 20日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_quant_buy", window=20),
        Dependency("lhbfp_cn_eq_stock_strength_1d_quant_sell", window=20),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_net(data, "quant", 20)


class LhbfpLasaNetN1(BaseFactor):
    """散户买卖差·当日 — 散户买入强度与卖出强度之比的对数, 当日值。"""

    factor_code = "LHBFP_LASA_NET_N1"
    factor_name = "散户买卖差·当日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "散户买入强度与卖出强度之比的对数, 当日值。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_lasa_buy", window=1),
        Dependency("lhbfp_cn_eq_stock_strength_1d_lasa_sell", window=1),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_net(data, "lasa", 1)


class LhbfpLasaNetN5(BaseFactor):
    """散户买卖差·5日 — 散户买入强度与卖出强度之比的对数, 5日均值。"""

    factor_code = "LHBFP_LASA_NET_N5"
    factor_name = "散户买卖差·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "散户买入强度与卖出强度之比的对数, 5日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_lasa_buy", window=5),
        Dependency("lhbfp_cn_eq_stock_strength_1d_lasa_sell", window=5),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_net(data, "lasa", 5)


class LhbfpLasaNetN20(BaseFactor):
    """散户买卖差·20日 — 散户买入强度与卖出强度之比的对数, 20日均值。"""

    factor_code = "LHBFP_LASA_NET_N20"
    factor_name = "散户买卖差·20日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "散户买入强度与卖出强度之比的对数, 20日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_lasa_buy", window=20),
        Dependency("lhbfp_cn_eq_stock_strength_1d_lasa_sell", window=20),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_net(data, "lasa", 20)


class LhbfpConnectNetN1(BaseFactor):
    """北向买卖差·当日 — 北向买入强度与卖出强度之比的对数, 当日值。"""

    factor_code = "LHBFP_CONNECT_NET_N1"
    factor_name = "北向买卖差·当日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "北向买入强度与卖出强度之比的对数, 当日值。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_connect_buy", window=1),
        Dependency("lhbfp_cn_eq_stock_strength_1d_connect_sell", window=1),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_net(data, "connect", 1)


class LhbfpConnectNetN5(BaseFactor):
    """北向买卖差·5日 — 北向买入强度与卖出强度之比的对数, 5日均值。"""

    factor_code = "LHBFP_CONNECT_NET_N5"
    factor_name = "北向买卖差·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "北向买入强度与卖出强度之比的对数, 5日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_connect_buy", window=5),
        Dependency("lhbfp_cn_eq_stock_strength_1d_connect_sell", window=5),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_net(data, "connect", 5)


class LhbfpConnectNetN20(BaseFactor):
    """北向买卖差·20日 — 北向买入强度与卖出强度之比的对数, 20日均值。"""

    factor_code = "LHBFP_CONNECT_NET_N20"
    factor_name = "北向买卖差·20日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "北向买入强度与卖出强度之比的对数, 20日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_connect_buy", window=20),
        Dependency("lhbfp_cn_eq_stock_strength_1d_connect_sell", window=20),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_net(data, "connect", 20)


class LhbfpProBuyN1(BaseFactor):
    """群体对比·买侧·当日 — 机构、量化通道、北向的强度之和相对散户强度的对数 (买侧), 当日值。"""

    factor_code = "LHBFP_PRO_BUY_N1"
    factor_name = "群体对比·买侧·当日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "机构、量化通道、北向的强度之和相对散户强度的对数 (买侧), 当日值。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_inst_buy", window=1),
        Dependency("lhbfp_cn_eq_stock_strength_1d_quant_buy", window=1),
        Dependency("lhbfp_cn_eq_stock_strength_1d_connect_buy", window=1),
        Dependency("lhbfp_cn_eq_stock_strength_1d_lasa_buy", window=1),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_pro(data, ('buy',), 1)


class LhbfpProBuyN5(BaseFactor):
    """群体对比·买侧·5日 — 机构、量化通道、北向的强度之和相对散户强度的对数 (买侧), 5日均值。"""

    factor_code = "LHBFP_PRO_BUY_N5"
    factor_name = "群体对比·买侧·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "机构、量化通道、北向的强度之和相对散户强度的对数 (买侧), 5日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_inst_buy", window=5),
        Dependency("lhbfp_cn_eq_stock_strength_1d_quant_buy", window=5),
        Dependency("lhbfp_cn_eq_stock_strength_1d_connect_buy", window=5),
        Dependency("lhbfp_cn_eq_stock_strength_1d_lasa_buy", window=5),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_pro(data, ('buy',), 5)


class LhbfpProBuyN20(BaseFactor):
    """群体对比·买侧·20日 — 机构、量化通道、北向的强度之和相对散户强度的对数 (买侧), 20日均值。"""

    factor_code = "LHBFP_PRO_BUY_N20"
    factor_name = "群体对比·买侧·20日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "机构、量化通道、北向的强度之和相对散户强度的对数 (买侧), 20日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_inst_buy", window=20),
        Dependency("lhbfp_cn_eq_stock_strength_1d_quant_buy", window=20),
        Dependency("lhbfp_cn_eq_stock_strength_1d_connect_buy", window=20),
        Dependency("lhbfp_cn_eq_stock_strength_1d_lasa_buy", window=20),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_pro(data, ('buy',), 20)


class LhbfpProSellN1(BaseFactor):
    """群体对比·卖侧·当日 — 机构、量化通道、北向的强度之和相对散户强度的对数 (卖侧), 当日值。"""

    factor_code = "LHBFP_PRO_SELL_N1"
    factor_name = "群体对比·卖侧·当日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "机构、量化通道、北向的强度之和相对散户强度的对数 (卖侧), 当日值。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_inst_sell", window=1),
        Dependency("lhbfp_cn_eq_stock_strength_1d_quant_sell", window=1),
        Dependency("lhbfp_cn_eq_stock_strength_1d_connect_sell", window=1),
        Dependency("lhbfp_cn_eq_stock_strength_1d_lasa_sell", window=1),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_pro(data, ('sell',), 1)


class LhbfpProSellN5(BaseFactor):
    """群体对比·卖侧·5日 — 机构、量化通道、北向的强度之和相对散户强度的对数 (卖侧), 5日均值。"""

    factor_code = "LHBFP_PRO_SELL_N5"
    factor_name = "群体对比·卖侧·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "机构、量化通道、北向的强度之和相对散户强度的对数 (卖侧), 5日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_inst_sell", window=5),
        Dependency("lhbfp_cn_eq_stock_strength_1d_quant_sell", window=5),
        Dependency("lhbfp_cn_eq_stock_strength_1d_connect_sell", window=5),
        Dependency("lhbfp_cn_eq_stock_strength_1d_lasa_sell", window=5),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_pro(data, ('sell',), 5)


class LhbfpProSellN20(BaseFactor):
    """群体对比·卖侧·20日 — 机构、量化通道、北向的强度之和相对散户强度的对数 (卖侧), 20日均值。"""

    factor_code = "LHBFP_PRO_SELL_N20"
    factor_name = "群体对比·卖侧·20日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "机构、量化通道、北向的强度之和相对散户强度的对数 (卖侧), 20日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_inst_sell", window=20),
        Dependency("lhbfp_cn_eq_stock_strength_1d_quant_sell", window=20),
        Dependency("lhbfp_cn_eq_stock_strength_1d_connect_sell", window=20),
        Dependency("lhbfp_cn_eq_stock_strength_1d_lasa_sell", window=20),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_pro(data, ('sell',), 20)


class LhbfpProAllN1(BaseFactor):
    """群体对比·买卖合计·当日 — 机构、量化通道、北向的强度之和相对散户强度的对数 (买卖合计), 当日值。"""

    factor_code = "LHBFP_PRO_ALL_N1"
    factor_name = "群体对比·买卖合计·当日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "机构、量化通道、北向的强度之和相对散户强度的对数 (买卖合计), 当日值。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_inst_buy", window=1),
        Dependency("lhbfp_cn_eq_stock_strength_1d_inst_sell", window=1),
        Dependency("lhbfp_cn_eq_stock_strength_1d_quant_buy", window=1),
        Dependency("lhbfp_cn_eq_stock_strength_1d_quant_sell", window=1),
        Dependency("lhbfp_cn_eq_stock_strength_1d_connect_buy", window=1),
        Dependency("lhbfp_cn_eq_stock_strength_1d_connect_sell", window=1),
        Dependency("lhbfp_cn_eq_stock_strength_1d_lasa_buy", window=1),
        Dependency("lhbfp_cn_eq_stock_strength_1d_lasa_sell", window=1),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_pro(data, ('buy', 'sell'), 1)


class LhbfpProAllN5(BaseFactor):
    """群体对比·买卖合计·5日 — 机构、量化通道、北向的强度之和相对散户强度的对数 (买卖合计), 5日均值。"""

    factor_code = "LHBFP_PRO_ALL_N5"
    factor_name = "群体对比·买卖合计·5日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "机构、量化通道、北向的强度之和相对散户强度的对数 (买卖合计), 5日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_inst_buy", window=5),
        Dependency("lhbfp_cn_eq_stock_strength_1d_inst_sell", window=5),
        Dependency("lhbfp_cn_eq_stock_strength_1d_quant_buy", window=5),
        Dependency("lhbfp_cn_eq_stock_strength_1d_quant_sell", window=5),
        Dependency("lhbfp_cn_eq_stock_strength_1d_connect_buy", window=5),
        Dependency("lhbfp_cn_eq_stock_strength_1d_connect_sell", window=5),
        Dependency("lhbfp_cn_eq_stock_strength_1d_lasa_buy", window=5),
        Dependency("lhbfp_cn_eq_stock_strength_1d_lasa_sell", window=5),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_pro(data, ('buy', 'sell'), 5)


class LhbfpProAllN20(BaseFactor):
    """群体对比·买卖合计·20日 — 机构、量化通道、北向的强度之和相对散户强度的对数 (买卖合计), 20日均值。"""

    factor_code = "LHBFP_PRO_ALL_N20"
    factor_name = "群体对比·买卖合计·20日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "机构、量化通道、北向的强度之和相对散户强度的对数 (买卖合计), 20日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_inst_buy", window=20),
        Dependency("lhbfp_cn_eq_stock_strength_1d_inst_sell", window=20),
        Dependency("lhbfp_cn_eq_stock_strength_1d_quant_buy", window=20),
        Dependency("lhbfp_cn_eq_stock_strength_1d_quant_sell", window=20),
        Dependency("lhbfp_cn_eq_stock_strength_1d_connect_buy", window=20),
        Dependency("lhbfp_cn_eq_stock_strength_1d_connect_sell", window=20),
        Dependency("lhbfp_cn_eq_stock_strength_1d_lasa_buy", window=20),
        Dependency("lhbfp_cn_eq_stock_strength_1d_lasa_sell", window=20),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_pro(data, ('buy', 'sell'), 20)


class LhbfpInstBuyN10(BaseFactor):
    """机构买入强度·10日 — 机构买入强度 (占当日成交额比例的估计) 的对数, 10日均值。"""

    factor_code = "LHBFP_INST_BUY_N10"
    factor_name = "机构买入强度·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "机构买入强度 (占当日成交额比例的估计) 的对数, 10日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_inst_buy", window=10),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_level(data, "inst", "buy", 10)


class LhbfpInstSellN10(BaseFactor):
    """机构卖出强度·10日 — 机构卖出强度 (占当日成交额比例的估计) 的对数, 10日均值。"""

    factor_code = "LHBFP_INST_SELL_N10"
    factor_name = "机构卖出强度·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "机构卖出强度 (占当日成交额比例的估计) 的对数, 10日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_inst_sell", window=10),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_level(data, "inst", "sell", 10)


class LhbfpQuantBuyN10(BaseFactor):
    """量化通道买入强度·10日 — 量化通道买入强度 (占当日成交额比例的估计) 的对数, 10日均值。"""

    factor_code = "LHBFP_QUANT_BUY_N10"
    factor_name = "量化通道买入强度·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "量化通道买入强度 (占当日成交额比例的估计) 的对数, 10日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_quant_buy", window=10),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_level(data, "quant", "buy", 10)


class LhbfpQuantSellN10(BaseFactor):
    """量化通道卖出强度·10日 — 量化通道卖出强度 (占当日成交额比例的估计) 的对数, 10日均值。"""

    factor_code = "LHBFP_QUANT_SELL_N10"
    factor_name = "量化通道卖出强度·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "量化通道卖出强度 (占当日成交额比例的估计) 的对数, 10日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_quant_sell", window=10),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_level(data, "quant", "sell", 10)


class LhbfpLasaBuyN10(BaseFactor):
    """散户买入强度·10日 — 散户买入强度 (占当日成交额比例的估计) 的对数, 10日均值。"""

    factor_code = "LHBFP_LASA_BUY_N10"
    factor_name = "散户买入强度·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "散户买入强度 (占当日成交额比例的估计) 的对数, 10日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_lasa_buy", window=10),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_level(data, "lasa", "buy", 10)


class LhbfpLasaSellN10(BaseFactor):
    """散户卖出强度·10日 — 散户卖出强度 (占当日成交额比例的估计) 的对数, 10日均值。"""

    factor_code = "LHBFP_LASA_SELL_N10"
    factor_name = "散户卖出强度·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "散户卖出强度 (占当日成交额比例的估计) 的对数, 10日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_lasa_sell", window=10),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_level(data, "lasa", "sell", 10)


class LhbfpConnectBuyN10(BaseFactor):
    """北向买入强度·10日 — 北向买入强度 (占当日成交额比例的估计) 的对数, 10日均值。"""

    factor_code = "LHBFP_CONNECT_BUY_N10"
    factor_name = "北向买入强度·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "北向买入强度 (占当日成交额比例的估计) 的对数, 10日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_connect_buy", window=10),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_level(data, "connect", "buy", 10)


class LhbfpConnectSellN10(BaseFactor):
    """北向卖出强度·10日 — 北向卖出强度 (占当日成交额比例的估计) 的对数, 10日均值。"""

    factor_code = "LHBFP_CONNECT_SELL_N10"
    factor_name = "北向卖出强度·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "北向卖出强度 (占当日成交额比例的估计) 的对数, 10日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_connect_sell", window=10),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_level(data, "connect", "sell", 10)


class LhbfpInstNetN10(BaseFactor):
    """机构买卖差·10日 — 机构买入强度与卖出强度之比的对数, 10日均值。"""

    factor_code = "LHBFP_INST_NET_N10"
    factor_name = "机构买卖差·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "机构买入强度与卖出强度之比的对数, 10日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_inst_buy", window=10),
        Dependency("lhbfp_cn_eq_stock_strength_1d_inst_sell", window=10),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_net(data, "inst", 10)


class LhbfpQuantNetN10(BaseFactor):
    """量化通道买卖差·10日 — 量化通道买入强度与卖出强度之比的对数, 10日均值。"""

    factor_code = "LHBFP_QUANT_NET_N10"
    factor_name = "量化通道买卖差·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "量化通道买入强度与卖出强度之比的对数, 10日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_quant_buy", window=10),
        Dependency("lhbfp_cn_eq_stock_strength_1d_quant_sell", window=10),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_net(data, "quant", 10)


class LhbfpLasaNetN10(BaseFactor):
    """散户买卖差·10日 — 散户买入强度与卖出强度之比的对数, 10日均值。"""

    factor_code = "LHBFP_LASA_NET_N10"
    factor_name = "散户买卖差·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "散户买入强度与卖出强度之比的对数, 10日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_lasa_buy", window=10),
        Dependency("lhbfp_cn_eq_stock_strength_1d_lasa_sell", window=10),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_net(data, "lasa", 10)


class LhbfpConnectNetN10(BaseFactor):
    """北向买卖差·10日 — 北向买入强度与卖出强度之比的对数, 10日均值。"""

    factor_code = "LHBFP_CONNECT_NET_N10"
    factor_name = "北向买卖差·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "北向买入强度与卖出强度之比的对数, 10日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_connect_buy", window=10),
        Dependency("lhbfp_cn_eq_stock_strength_1d_connect_sell", window=10),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_net(data, "connect", 10)


class LhbfpProBuyN10(BaseFactor):
    """群体对比·买侧·10日 — 机构、量化通道、北向的强度之和相对散户强度的对数 (买侧), 10日均值。"""

    factor_code = "LHBFP_PRO_BUY_N10"
    factor_name = "群体对比·买侧·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "机构、量化通道、北向的强度之和相对散户强度的对数 (买侧), 10日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_inst_buy", window=10),
        Dependency("lhbfp_cn_eq_stock_strength_1d_quant_buy", window=10),
        Dependency("lhbfp_cn_eq_stock_strength_1d_connect_buy", window=10),
        Dependency("lhbfp_cn_eq_stock_strength_1d_lasa_buy", window=10),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_pro(data, ('buy',), 10)


class LhbfpProSellN10(BaseFactor):
    """群体对比·卖侧·10日 — 机构、量化通道、北向的强度之和相对散户强度的对数 (卖侧), 10日均值。"""

    factor_code = "LHBFP_PRO_SELL_N10"
    factor_name = "群体对比·卖侧·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "机构、量化通道、北向的强度之和相对散户强度的对数 (卖侧), 10日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_inst_sell", window=10),
        Dependency("lhbfp_cn_eq_stock_strength_1d_quant_sell", window=10),
        Dependency("lhbfp_cn_eq_stock_strength_1d_connect_sell", window=10),
        Dependency("lhbfp_cn_eq_stock_strength_1d_lasa_sell", window=10),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_pro(data, ('sell',), 10)


class LhbfpProAllN10(BaseFactor):
    """群体对比·买卖合计·10日 — 机构、量化通道、北向的强度之和相对散户强度的对数 (买卖合计), 10日均值。"""

    factor_code = "LHBFP_PRO_ALL_N10"
    factor_name = "群体对比·买卖合计·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "机构、量化通道、北向的强度之和相对散户强度的对数 (买卖合计), 10日均值。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_inst_buy", window=10),
        Dependency("lhbfp_cn_eq_stock_strength_1d_inst_sell", window=10),
        Dependency("lhbfp_cn_eq_stock_strength_1d_quant_buy", window=10),
        Dependency("lhbfp_cn_eq_stock_strength_1d_quant_sell", window=10),
        Dependency("lhbfp_cn_eq_stock_strength_1d_connect_buy", window=10),
        Dependency("lhbfp_cn_eq_stock_strength_1d_connect_sell", window=10),
        Dependency("lhbfp_cn_eq_stock_strength_1d_lasa_buy", window=10),
        Dependency("lhbfp_cn_eq_stock_strength_1d_lasa_sell", window=10),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_pro(data, ('buy', 'sell'), 10)


class LhbfpInstBuyCs10(BaseFactor):
    """机构买入·累计强度·10日 — 机构买入的逐日强度 (占当日成交的比例, 封顶 1), 过去10日加总。"""

    factor_code = "LHBFP_INST_BUY_CS10"
    factor_name = "机构买入·累计强度·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "机构买入的逐日强度 (占当日成交的比例, 封顶 1), 过去10日加总。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_inst_buy", window=10),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_cum_level(data, "inst", "buy", "CS", 10)


class LhbfpInstSellCs10(BaseFactor):
    """机构卖出·累计强度·10日 — 机构卖出的逐日强度 (占当日成交的比例, 封顶 1), 过去10日加总。"""

    factor_code = "LHBFP_INST_SELL_CS10"
    factor_name = "机构卖出·累计强度·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "机构卖出的逐日强度 (占当日成交的比例, 封顶 1), 过去10日加总。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_inst_sell", window=10),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_cum_level(data, "inst", "sell", "CS", 10)


class LhbfpQuantBuyCs10(BaseFactor):
    """量化通道买入·累计强度·10日 — 量化通道买入的逐日强度 (占当日成交的比例, 封顶 1), 过去10日加总。"""

    factor_code = "LHBFP_QUANT_BUY_CS10"
    factor_name = "量化通道买入·累计强度·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "量化通道买入的逐日强度 (占当日成交的比例, 封顶 1), 过去10日加总。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_quant_buy", window=10),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_cum_level(data, "quant", "buy", "CS", 10)


class LhbfpQuantSellCs10(BaseFactor):
    """量化通道卖出·累计强度·10日 — 量化通道卖出的逐日强度 (占当日成交的比例, 封顶 1), 过去10日加总。"""

    factor_code = "LHBFP_QUANT_SELL_CS10"
    factor_name = "量化通道卖出·累计强度·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "量化通道卖出的逐日强度 (占当日成交的比例, 封顶 1), 过去10日加总。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_quant_sell", window=10),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_cum_level(data, "quant", "sell", "CS", 10)


class LhbfpLasaBuyCs10(BaseFactor):
    """散户买入·累计强度·10日 — 散户买入的逐日强度 (占当日成交的比例, 封顶 1), 过去10日加总。"""

    factor_code = "LHBFP_LASA_BUY_CS10"
    factor_name = "散户买入·累计强度·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "散户买入的逐日强度 (占当日成交的比例, 封顶 1), 过去10日加总。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_lasa_buy", window=10),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_cum_level(data, "lasa", "buy", "CS", 10)


class LhbfpLasaSellCs10(BaseFactor):
    """散户卖出·累计强度·10日 — 散户卖出的逐日强度 (占当日成交的比例, 封顶 1), 过去10日加总。"""

    factor_code = "LHBFP_LASA_SELL_CS10"
    factor_name = "散户卖出·累计强度·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "散户卖出的逐日强度 (占当日成交的比例, 封顶 1), 过去10日加总。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_lasa_sell", window=10),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_cum_level(data, "lasa", "sell", "CS", 10)


class LhbfpConnectBuyCs10(BaseFactor):
    """北向买入·累计强度·10日 — 北向买入的逐日强度 (占当日成交的比例, 封顶 1), 过去10日加总。"""

    factor_code = "LHBFP_CONNECT_BUY_CS10"
    factor_name = "北向买入·累计强度·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "北向买入的逐日强度 (占当日成交的比例, 封顶 1), 过去10日加总。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_connect_buy", window=10),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_cum_level(data, "connect", "buy", "CS", 10)


class LhbfpConnectSellCs10(BaseFactor):
    """北向卖出·累计强度·10日 — 北向卖出的逐日强度 (占当日成交的比例, 封顶 1), 过去10日加总。"""

    factor_code = "LHBFP_CONNECT_SELL_CS10"
    factor_name = "北向卖出·累计强度·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "北向卖出的逐日强度 (占当日成交的比例, 封顶 1), 过去10日加总。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_connect_sell", window=10),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_cum_level(data, "connect", "sell", "CS", 10)


class LhbfpInstNetCs10(BaseFactor):
    """机构买卖差·累计强度·10日 — 机构买入与卖出的逐日强度 (占当日成交的比例, 封顶 1)之差, 过去10日加总。"""

    factor_code = "LHBFP_INST_NET_CS10"
    factor_name = "机构买卖差·累计强度·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "机构买入与卖出的逐日强度 (占当日成交的比例, 封顶 1)之差, 过去10日加总。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_inst_buy", window=10),
        Dependency("lhbfp_cn_eq_stock_strength_1d_inst_sell", window=10),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_cum_net(data, "inst", "CS", 10)


class LhbfpQuantNetCs10(BaseFactor):
    """量化通道买卖差·累计强度·10日 — 量化通道买入与卖出的逐日强度 (占当日成交的比例, 封顶 1)之差, 过去10日加总。"""

    factor_code = "LHBFP_QUANT_NET_CS10"
    factor_name = "量化通道买卖差·累计强度·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "量化通道买入与卖出的逐日强度 (占当日成交的比例, 封顶 1)之差, 过去10日加总。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_quant_buy", window=10),
        Dependency("lhbfp_cn_eq_stock_strength_1d_quant_sell", window=10),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_cum_net(data, "quant", "CS", 10)


class LhbfpLasaNetCs10(BaseFactor):
    """散户买卖差·累计强度·10日 — 散户买入与卖出的逐日强度 (占当日成交的比例, 封顶 1)之差, 过去10日加总。"""

    factor_code = "LHBFP_LASA_NET_CS10"
    factor_name = "散户买卖差·累计强度·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "散户买入与卖出的逐日强度 (占当日成交的比例, 封顶 1)之差, 过去10日加总。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_lasa_buy", window=10),
        Dependency("lhbfp_cn_eq_stock_strength_1d_lasa_sell", window=10),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_cum_net(data, "lasa", "CS", 10)


class LhbfpConnectNetCs10(BaseFactor):
    """北向买卖差·累计强度·10日 — 北向买入与卖出的逐日强度 (占当日成交的比例, 封顶 1)之差, 过去10日加总。"""

    factor_code = "LHBFP_CONNECT_NET_CS10"
    factor_name = "北向买卖差·累计强度·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "北向买入与卖出的逐日强度 (占当日成交的比例, 封顶 1)之差, 过去10日加总。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_connect_buy", window=10),
        Dependency("lhbfp_cn_eq_stock_strength_1d_connect_sell", window=10),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_cum_net(data, "connect", "CS", 10)


class LhbfpProBuyCs10(BaseFactor):
    """群体对比·买侧·累计强度·10日 — 机构、量化通道、北向的逐日强度 (占当日成交的比例, 封顶 1)之和过去10日加总, 相对散户的对数 (买侧)。"""

    factor_code = "LHBFP_PRO_BUY_CS10"
    factor_name = "群体对比·买侧·累计强度·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "机构、量化通道、北向的逐日强度 (占当日成交的比例, 封顶 1)之和过去10日加总, 相对散户的对数 (买侧)。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_inst_buy", window=10),
        Dependency("lhbfp_cn_eq_stock_strength_1d_quant_buy", window=10),
        Dependency("lhbfp_cn_eq_stock_strength_1d_connect_buy", window=10),
        Dependency("lhbfp_cn_eq_stock_strength_1d_lasa_buy", window=10),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_cum_pro(data, ('buy',), "CS", 10)


class LhbfpProSellCs10(BaseFactor):
    """群体对比·卖侧·累计强度·10日 — 机构、量化通道、北向的逐日强度 (占当日成交的比例, 封顶 1)之和过去10日加总, 相对散户的对数 (卖侧)。"""

    factor_code = "LHBFP_PRO_SELL_CS10"
    factor_name = "群体对比·卖侧·累计强度·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "机构、量化通道、北向的逐日强度 (占当日成交的比例, 封顶 1)之和过去10日加总, 相对散户的对数 (卖侧)。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_inst_sell", window=10),
        Dependency("lhbfp_cn_eq_stock_strength_1d_quant_sell", window=10),
        Dependency("lhbfp_cn_eq_stock_strength_1d_connect_sell", window=10),
        Dependency("lhbfp_cn_eq_stock_strength_1d_lasa_sell", window=10),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_cum_pro(data, ('sell',), "CS", 10)


class LhbfpProAllCs10(BaseFactor):
    """群体对比·买卖合计·累计强度·10日 — 机构、量化通道、北向的逐日强度 (占当日成交的比例, 封顶 1)之和过去10日加总, 相对散户的对数 (买卖合计)。"""

    factor_code = "LHBFP_PRO_ALL_CS10"
    factor_name = "群体对比·买卖合计·累计强度·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "机构、量化通道、北向的逐日强度 (占当日成交的比例, 封顶 1)之和过去10日加总, 相对散户的对数 (买卖合计)。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_inst_buy", window=10),
        Dependency("lhbfp_cn_eq_stock_strength_1d_inst_sell", window=10),
        Dependency("lhbfp_cn_eq_stock_strength_1d_quant_buy", window=10),
        Dependency("lhbfp_cn_eq_stock_strength_1d_quant_sell", window=10),
        Dependency("lhbfp_cn_eq_stock_strength_1d_connect_buy", window=10),
        Dependency("lhbfp_cn_eq_stock_strength_1d_connect_sell", window=10),
        Dependency("lhbfp_cn_eq_stock_strength_1d_lasa_buy", window=10),
        Dependency("lhbfp_cn_eq_stock_strength_1d_lasa_sell", window=10),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_cum_pro(data, ('buy', 'sell'), "CS", 10)


class LhbfpInstBuyCs20(BaseFactor):
    """机构买入·累计强度·20日 — 机构买入的逐日强度 (占当日成交的比例, 封顶 1), 过去20日加总。"""

    factor_code = "LHBFP_INST_BUY_CS20"
    factor_name = "机构买入·累计强度·20日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "机构买入的逐日强度 (占当日成交的比例, 封顶 1), 过去20日加总。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_inst_buy", window=20),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_cum_level(data, "inst", "buy", "CS", 20)


class LhbfpInstSellCs20(BaseFactor):
    """机构卖出·累计强度·20日 — 机构卖出的逐日强度 (占当日成交的比例, 封顶 1), 过去20日加总。"""

    factor_code = "LHBFP_INST_SELL_CS20"
    factor_name = "机构卖出·累计强度·20日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "机构卖出的逐日强度 (占当日成交的比例, 封顶 1), 过去20日加总。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_inst_sell", window=20),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_cum_level(data, "inst", "sell", "CS", 20)


class LhbfpQuantBuyCs20(BaseFactor):
    """量化通道买入·累计强度·20日 — 量化通道买入的逐日强度 (占当日成交的比例, 封顶 1), 过去20日加总。"""

    factor_code = "LHBFP_QUANT_BUY_CS20"
    factor_name = "量化通道买入·累计强度·20日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "量化通道买入的逐日强度 (占当日成交的比例, 封顶 1), 过去20日加总。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_quant_buy", window=20),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_cum_level(data, "quant", "buy", "CS", 20)


class LhbfpQuantSellCs20(BaseFactor):
    """量化通道卖出·累计强度·20日 — 量化通道卖出的逐日强度 (占当日成交的比例, 封顶 1), 过去20日加总。"""

    factor_code = "LHBFP_QUANT_SELL_CS20"
    factor_name = "量化通道卖出·累计强度·20日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "量化通道卖出的逐日强度 (占当日成交的比例, 封顶 1), 过去20日加总。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_quant_sell", window=20),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_cum_level(data, "quant", "sell", "CS", 20)


class LhbfpLasaBuyCs20(BaseFactor):
    """散户买入·累计强度·20日 — 散户买入的逐日强度 (占当日成交的比例, 封顶 1), 过去20日加总。"""

    factor_code = "LHBFP_LASA_BUY_CS20"
    factor_name = "散户买入·累计强度·20日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "散户买入的逐日强度 (占当日成交的比例, 封顶 1), 过去20日加总。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_lasa_buy", window=20),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_cum_level(data, "lasa", "buy", "CS", 20)


class LhbfpLasaSellCs20(BaseFactor):
    """散户卖出·累计强度·20日 — 散户卖出的逐日强度 (占当日成交的比例, 封顶 1), 过去20日加总。"""

    factor_code = "LHBFP_LASA_SELL_CS20"
    factor_name = "散户卖出·累计强度·20日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "散户卖出的逐日强度 (占当日成交的比例, 封顶 1), 过去20日加总。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_lasa_sell", window=20),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_cum_level(data, "lasa", "sell", "CS", 20)


class LhbfpConnectBuyCs20(BaseFactor):
    """北向买入·累计强度·20日 — 北向买入的逐日强度 (占当日成交的比例, 封顶 1), 过去20日加总。"""

    factor_code = "LHBFP_CONNECT_BUY_CS20"
    factor_name = "北向买入·累计强度·20日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "北向买入的逐日强度 (占当日成交的比例, 封顶 1), 过去20日加总。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_connect_buy", window=20),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_cum_level(data, "connect", "buy", "CS", 20)


class LhbfpConnectSellCs20(BaseFactor):
    """北向卖出·累计强度·20日 — 北向卖出的逐日强度 (占当日成交的比例, 封顶 1), 过去20日加总。"""

    factor_code = "LHBFP_CONNECT_SELL_CS20"
    factor_name = "北向卖出·累计强度·20日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "北向卖出的逐日强度 (占当日成交的比例, 封顶 1), 过去20日加总。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_connect_sell", window=20),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_cum_level(data, "connect", "sell", "CS", 20)


class LhbfpInstNetCs20(BaseFactor):
    """机构买卖差·累计强度·20日 — 机构买入与卖出的逐日强度 (占当日成交的比例, 封顶 1)之差, 过去20日加总。"""

    factor_code = "LHBFP_INST_NET_CS20"
    factor_name = "机构买卖差·累计强度·20日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "机构买入与卖出的逐日强度 (占当日成交的比例, 封顶 1)之差, 过去20日加总。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_inst_buy", window=20),
        Dependency("lhbfp_cn_eq_stock_strength_1d_inst_sell", window=20),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_cum_net(data, "inst", "CS", 20)


class LhbfpQuantNetCs20(BaseFactor):
    """量化通道买卖差·累计强度·20日 — 量化通道买入与卖出的逐日强度 (占当日成交的比例, 封顶 1)之差, 过去20日加总。"""

    factor_code = "LHBFP_QUANT_NET_CS20"
    factor_name = "量化通道买卖差·累计强度·20日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "量化通道买入与卖出的逐日强度 (占当日成交的比例, 封顶 1)之差, 过去20日加总。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_quant_buy", window=20),
        Dependency("lhbfp_cn_eq_stock_strength_1d_quant_sell", window=20),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_cum_net(data, "quant", "CS", 20)


class LhbfpLasaNetCs20(BaseFactor):
    """散户买卖差·累计强度·20日 — 散户买入与卖出的逐日强度 (占当日成交的比例, 封顶 1)之差, 过去20日加总。"""

    factor_code = "LHBFP_LASA_NET_CS20"
    factor_name = "散户买卖差·累计强度·20日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "散户买入与卖出的逐日强度 (占当日成交的比例, 封顶 1)之差, 过去20日加总。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_lasa_buy", window=20),
        Dependency("lhbfp_cn_eq_stock_strength_1d_lasa_sell", window=20),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_cum_net(data, "lasa", "CS", 20)


class LhbfpConnectNetCs20(BaseFactor):
    """北向买卖差·累计强度·20日 — 北向买入与卖出的逐日强度 (占当日成交的比例, 封顶 1)之差, 过去20日加总。"""

    factor_code = "LHBFP_CONNECT_NET_CS20"
    factor_name = "北向买卖差·累计强度·20日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "北向买入与卖出的逐日强度 (占当日成交的比例, 封顶 1)之差, 过去20日加总。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_connect_buy", window=20),
        Dependency("lhbfp_cn_eq_stock_strength_1d_connect_sell", window=20),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_cum_net(data, "connect", "CS", 20)


class LhbfpProBuyCs20(BaseFactor):
    """群体对比·买侧·累计强度·20日 — 机构、量化通道、北向的逐日强度 (占当日成交的比例, 封顶 1)之和过去20日加总, 相对散户的对数 (买侧)。"""

    factor_code = "LHBFP_PRO_BUY_CS20"
    factor_name = "群体对比·买侧·累计强度·20日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "机构、量化通道、北向的逐日强度 (占当日成交的比例, 封顶 1)之和过去20日加总, 相对散户的对数 (买侧)。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_inst_buy", window=20),
        Dependency("lhbfp_cn_eq_stock_strength_1d_quant_buy", window=20),
        Dependency("lhbfp_cn_eq_stock_strength_1d_connect_buy", window=20),
        Dependency("lhbfp_cn_eq_stock_strength_1d_lasa_buy", window=20),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_cum_pro(data, ('buy',), "CS", 20)


class LhbfpProSellCs20(BaseFactor):
    """群体对比·卖侧·累计强度·20日 — 机构、量化通道、北向的逐日强度 (占当日成交的比例, 封顶 1)之和过去20日加总, 相对散户的对数 (卖侧)。"""

    factor_code = "LHBFP_PRO_SELL_CS20"
    factor_name = "群体对比·卖侧·累计强度·20日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "机构、量化通道、北向的逐日强度 (占当日成交的比例, 封顶 1)之和过去20日加总, 相对散户的对数 (卖侧)。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_inst_sell", window=20),
        Dependency("lhbfp_cn_eq_stock_strength_1d_quant_sell", window=20),
        Dependency("lhbfp_cn_eq_stock_strength_1d_connect_sell", window=20),
        Dependency("lhbfp_cn_eq_stock_strength_1d_lasa_sell", window=20),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_cum_pro(data, ('sell',), "CS", 20)


class LhbfpProAllCs20(BaseFactor):
    """群体对比·买卖合计·累计强度·20日 — 机构、量化通道、北向的逐日强度 (占当日成交的比例, 封顶 1)之和过去20日加总, 相对散户的对数 (买卖合计)。"""

    factor_code = "LHBFP_PRO_ALL_CS20"
    factor_name = "群体对比·买卖合计·累计强度·20日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "机构、量化通道、北向的逐日强度 (占当日成交的比例, 封顶 1)之和过去20日加总, 相对散户的对数 (买卖合计)。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_inst_buy", window=20),
        Dependency("lhbfp_cn_eq_stock_strength_1d_inst_sell", window=20),
        Dependency("lhbfp_cn_eq_stock_strength_1d_quant_buy", window=20),
        Dependency("lhbfp_cn_eq_stock_strength_1d_quant_sell", window=20),
        Dependency("lhbfp_cn_eq_stock_strength_1d_connect_buy", window=20),
        Dependency("lhbfp_cn_eq_stock_strength_1d_connect_sell", window=20),
        Dependency("lhbfp_cn_eq_stock_strength_1d_lasa_buy", window=20),
        Dependency("lhbfp_cn_eq_stock_strength_1d_lasa_sell", window=20),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_cum_pro(data, ('buy', 'sell'), "CS", 20)


class LhbfpInstBuyCt10(BaseFactor):
    """机构买入·累计成交占流通股本·10日 — 机构买入的逐日强度 × 当日换手率 (该类参与者当天的成交占流通股本的比例), 过去10日加总。"""

    factor_code = "LHBFP_INST_BUY_CT10"
    factor_name = "机构买入·累计成交占流通股本·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "机构买入的逐日强度 × 当日换手率 (该类参与者当天的成交占流通股本的比例), 过去10日加总。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_inst_buy", window=10),
        Dependency("ricequant_cn_eq_stock_turnover_1d_today", window=10),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_cum_level(data, "inst", "buy", "CT", 10)


class LhbfpInstSellCt10(BaseFactor):
    """机构卖出·累计成交占流通股本·10日 — 机构卖出的逐日强度 × 当日换手率 (该类参与者当天的成交占流通股本的比例), 过去10日加总。"""

    factor_code = "LHBFP_INST_SELL_CT10"
    factor_name = "机构卖出·累计成交占流通股本·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "机构卖出的逐日强度 × 当日换手率 (该类参与者当天的成交占流通股本的比例), 过去10日加总。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_inst_sell", window=10),
        Dependency("ricequant_cn_eq_stock_turnover_1d_today", window=10),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_cum_level(data, "inst", "sell", "CT", 10)


class LhbfpQuantBuyCt10(BaseFactor):
    """量化通道买入·累计成交占流通股本·10日 — 量化通道买入的逐日强度 × 当日换手率 (该类参与者当天的成交占流通股本的比例), 过去10日加总。"""

    factor_code = "LHBFP_QUANT_BUY_CT10"
    factor_name = "量化通道买入·累计成交占流通股本·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "量化通道买入的逐日强度 × 当日换手率 (该类参与者当天的成交占流通股本的比例), 过去10日加总。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_quant_buy", window=10),
        Dependency("ricequant_cn_eq_stock_turnover_1d_today", window=10),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_cum_level(data, "quant", "buy", "CT", 10)


class LhbfpQuantSellCt10(BaseFactor):
    """量化通道卖出·累计成交占流通股本·10日 — 量化通道卖出的逐日强度 × 当日换手率 (该类参与者当天的成交占流通股本的比例), 过去10日加总。"""

    factor_code = "LHBFP_QUANT_SELL_CT10"
    factor_name = "量化通道卖出·累计成交占流通股本·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "量化通道卖出的逐日强度 × 当日换手率 (该类参与者当天的成交占流通股本的比例), 过去10日加总。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_quant_sell", window=10),
        Dependency("ricequant_cn_eq_stock_turnover_1d_today", window=10),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_cum_level(data, "quant", "sell", "CT", 10)


class LhbfpLasaBuyCt10(BaseFactor):
    """散户买入·累计成交占流通股本·10日 — 散户买入的逐日强度 × 当日换手率 (该类参与者当天的成交占流通股本的比例), 过去10日加总。"""

    factor_code = "LHBFP_LASA_BUY_CT10"
    factor_name = "散户买入·累计成交占流通股本·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "散户买入的逐日强度 × 当日换手率 (该类参与者当天的成交占流通股本的比例), 过去10日加总。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_lasa_buy", window=10),
        Dependency("ricequant_cn_eq_stock_turnover_1d_today", window=10),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_cum_level(data, "lasa", "buy", "CT", 10)


class LhbfpLasaSellCt10(BaseFactor):
    """散户卖出·累计成交占流通股本·10日 — 散户卖出的逐日强度 × 当日换手率 (该类参与者当天的成交占流通股本的比例), 过去10日加总。"""

    factor_code = "LHBFP_LASA_SELL_CT10"
    factor_name = "散户卖出·累计成交占流通股本·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "散户卖出的逐日强度 × 当日换手率 (该类参与者当天的成交占流通股本的比例), 过去10日加总。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_lasa_sell", window=10),
        Dependency("ricequant_cn_eq_stock_turnover_1d_today", window=10),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_cum_level(data, "lasa", "sell", "CT", 10)


class LhbfpConnectBuyCt10(BaseFactor):
    """北向买入·累计成交占流通股本·10日 — 北向买入的逐日强度 × 当日换手率 (该类参与者当天的成交占流通股本的比例), 过去10日加总。"""

    factor_code = "LHBFP_CONNECT_BUY_CT10"
    factor_name = "北向买入·累计成交占流通股本·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "北向买入的逐日强度 × 当日换手率 (该类参与者当天的成交占流通股本的比例), 过去10日加总。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_connect_buy", window=10),
        Dependency("ricequant_cn_eq_stock_turnover_1d_today", window=10),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_cum_level(data, "connect", "buy", "CT", 10)


class LhbfpConnectSellCt10(BaseFactor):
    """北向卖出·累计成交占流通股本·10日 — 北向卖出的逐日强度 × 当日换手率 (该类参与者当天的成交占流通股本的比例), 过去10日加总。"""

    factor_code = "LHBFP_CONNECT_SELL_CT10"
    factor_name = "北向卖出·累计成交占流通股本·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "北向卖出的逐日强度 × 当日换手率 (该类参与者当天的成交占流通股本的比例), 过去10日加总。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_connect_sell", window=10),
        Dependency("ricequant_cn_eq_stock_turnover_1d_today", window=10),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_cum_level(data, "connect", "sell", "CT", 10)


class LhbfpInstNetCt10(BaseFactor):
    """机构买卖差·累计成交占流通股本·10日 — 机构买入与卖出的逐日强度 × 当日换手率 (该类参与者当天的成交占流通股本的比例)之差, 过去10日加总。"""

    factor_code = "LHBFP_INST_NET_CT10"
    factor_name = "机构买卖差·累计成交占流通股本·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "机构买入与卖出的逐日强度 × 当日换手率 (该类参与者当天的成交占流通股本的比例)之差, 过去10日加总。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_inst_buy", window=10),
        Dependency("lhbfp_cn_eq_stock_strength_1d_inst_sell", window=10),
        Dependency("ricequant_cn_eq_stock_turnover_1d_today", window=10),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_cum_net(data, "inst", "CT", 10)


class LhbfpQuantNetCt10(BaseFactor):
    """量化通道买卖差·累计成交占流通股本·10日 — 量化通道买入与卖出的逐日强度 × 当日换手率 (该类参与者当天的成交占流通股本的比例)之差, 过去10日加总。"""

    factor_code = "LHBFP_QUANT_NET_CT10"
    factor_name = "量化通道买卖差·累计成交占流通股本·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "量化通道买入与卖出的逐日强度 × 当日换手率 (该类参与者当天的成交占流通股本的比例)之差, 过去10日加总。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_quant_buy", window=10),
        Dependency("lhbfp_cn_eq_stock_strength_1d_quant_sell", window=10),
        Dependency("ricequant_cn_eq_stock_turnover_1d_today", window=10),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_cum_net(data, "quant", "CT", 10)


class LhbfpLasaNetCt10(BaseFactor):
    """散户买卖差·累计成交占流通股本·10日 — 散户买入与卖出的逐日强度 × 当日换手率 (该类参与者当天的成交占流通股本的比例)之差, 过去10日加总。"""

    factor_code = "LHBFP_LASA_NET_CT10"
    factor_name = "散户买卖差·累计成交占流通股本·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "散户买入与卖出的逐日强度 × 当日换手率 (该类参与者当天的成交占流通股本的比例)之差, 过去10日加总。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_lasa_buy", window=10),
        Dependency("lhbfp_cn_eq_stock_strength_1d_lasa_sell", window=10),
        Dependency("ricequant_cn_eq_stock_turnover_1d_today", window=10),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_cum_net(data, "lasa", "CT", 10)


class LhbfpConnectNetCt10(BaseFactor):
    """北向买卖差·累计成交占流通股本·10日 — 北向买入与卖出的逐日强度 × 当日换手率 (该类参与者当天的成交占流通股本的比例)之差, 过去10日加总。"""

    factor_code = "LHBFP_CONNECT_NET_CT10"
    factor_name = "北向买卖差·累计成交占流通股本·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "北向买入与卖出的逐日强度 × 当日换手率 (该类参与者当天的成交占流通股本的比例)之差, 过去10日加总。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_connect_buy", window=10),
        Dependency("lhbfp_cn_eq_stock_strength_1d_connect_sell", window=10),
        Dependency("ricequant_cn_eq_stock_turnover_1d_today", window=10),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_cum_net(data, "connect", "CT", 10)


class LhbfpProBuyCt10(BaseFactor):
    """群体对比·买侧·累计成交占流通股本·10日 — 机构、量化通道、北向的逐日强度 × 当日换手率 (该类参与者当天的成交占流通股本的比例)之和过去10日加总, 相对散户的对数 (买侧)。"""

    factor_code = "LHBFP_PRO_BUY_CT10"
    factor_name = "群体对比·买侧·累计成交占流通股本·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "机构、量化通道、北向的逐日强度 × 当日换手率 (该类参与者当天的成交占流通股本的比例)之和过去10日加总, 相对散户的对数 (买侧)。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_inst_buy", window=10),
        Dependency("lhbfp_cn_eq_stock_strength_1d_quant_buy", window=10),
        Dependency("lhbfp_cn_eq_stock_strength_1d_connect_buy", window=10),
        Dependency("lhbfp_cn_eq_stock_strength_1d_lasa_buy", window=10),
        Dependency("ricequant_cn_eq_stock_turnover_1d_today", window=10),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_cum_pro(data, ('buy',), "CT", 10)


class LhbfpProSellCt10(BaseFactor):
    """群体对比·卖侧·累计成交占流通股本·10日 — 机构、量化通道、北向的逐日强度 × 当日换手率 (该类参与者当天的成交占流通股本的比例)之和过去10日加总, 相对散户的对数 (卖侧)。"""

    factor_code = "LHBFP_PRO_SELL_CT10"
    factor_name = "群体对比·卖侧·累计成交占流通股本·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "机构、量化通道、北向的逐日强度 × 当日换手率 (该类参与者当天的成交占流通股本的比例)之和过去10日加总, 相对散户的对数 (卖侧)。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_inst_sell", window=10),
        Dependency("lhbfp_cn_eq_stock_strength_1d_quant_sell", window=10),
        Dependency("lhbfp_cn_eq_stock_strength_1d_connect_sell", window=10),
        Dependency("lhbfp_cn_eq_stock_strength_1d_lasa_sell", window=10),
        Dependency("ricequant_cn_eq_stock_turnover_1d_today", window=10),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_cum_pro(data, ('sell',), "CT", 10)


class LhbfpProAllCt10(BaseFactor):
    """群体对比·买卖合计·累计成交占流通股本·10日 — 机构、量化通道、北向的逐日强度 × 当日换手率 (该类参与者当天的成交占流通股本的比例)之和过去10日加总, 相对散户的对数 (买卖合计)。"""

    factor_code = "LHBFP_PRO_ALL_CT10"
    factor_name = "群体对比·买卖合计·累计成交占流通股本·10日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "机构、量化通道、北向的逐日强度 × 当日换手率 (该类参与者当天的成交占流通股本的比例)之和过去10日加总, 相对散户的对数 (买卖合计)。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_inst_buy", window=10),
        Dependency("lhbfp_cn_eq_stock_strength_1d_inst_sell", window=10),
        Dependency("lhbfp_cn_eq_stock_strength_1d_quant_buy", window=10),
        Dependency("lhbfp_cn_eq_stock_strength_1d_quant_sell", window=10),
        Dependency("lhbfp_cn_eq_stock_strength_1d_connect_buy", window=10),
        Dependency("lhbfp_cn_eq_stock_strength_1d_connect_sell", window=10),
        Dependency("lhbfp_cn_eq_stock_strength_1d_lasa_buy", window=10),
        Dependency("lhbfp_cn_eq_stock_strength_1d_lasa_sell", window=10),
        Dependency("ricequant_cn_eq_stock_turnover_1d_today", window=10),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_cum_pro(data, ('buy', 'sell'), "CT", 10)


class LhbfpInstBuyCt20(BaseFactor):
    """机构买入·累计成交占流通股本·20日 — 机构买入的逐日强度 × 当日换手率 (该类参与者当天的成交占流通股本的比例), 过去20日加总。"""

    factor_code = "LHBFP_INST_BUY_CT20"
    factor_name = "机构买入·累计成交占流通股本·20日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "机构买入的逐日强度 × 当日换手率 (该类参与者当天的成交占流通股本的比例), 过去20日加总。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_inst_buy", window=20),
        Dependency("ricequant_cn_eq_stock_turnover_1d_today", window=20),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_cum_level(data, "inst", "buy", "CT", 20)


class LhbfpInstSellCt20(BaseFactor):
    """机构卖出·累计成交占流通股本·20日 — 机构卖出的逐日强度 × 当日换手率 (该类参与者当天的成交占流通股本的比例), 过去20日加总。"""

    factor_code = "LHBFP_INST_SELL_CT20"
    factor_name = "机构卖出·累计成交占流通股本·20日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "机构卖出的逐日强度 × 当日换手率 (该类参与者当天的成交占流通股本的比例), 过去20日加总。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_inst_sell", window=20),
        Dependency("ricequant_cn_eq_stock_turnover_1d_today", window=20),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_cum_level(data, "inst", "sell", "CT", 20)


class LhbfpQuantBuyCt20(BaseFactor):
    """量化通道买入·累计成交占流通股本·20日 — 量化通道买入的逐日强度 × 当日换手率 (该类参与者当天的成交占流通股本的比例), 过去20日加总。"""

    factor_code = "LHBFP_QUANT_BUY_CT20"
    factor_name = "量化通道买入·累计成交占流通股本·20日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "量化通道买入的逐日强度 × 当日换手率 (该类参与者当天的成交占流通股本的比例), 过去20日加总。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_quant_buy", window=20),
        Dependency("ricequant_cn_eq_stock_turnover_1d_today", window=20),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_cum_level(data, "quant", "buy", "CT", 20)


class LhbfpQuantSellCt20(BaseFactor):
    """量化通道卖出·累计成交占流通股本·20日 — 量化通道卖出的逐日强度 × 当日换手率 (该类参与者当天的成交占流通股本的比例), 过去20日加总。"""

    factor_code = "LHBFP_QUANT_SELL_CT20"
    factor_name = "量化通道卖出·累计成交占流通股本·20日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "量化通道卖出的逐日强度 × 当日换手率 (该类参与者当天的成交占流通股本的比例), 过去20日加总。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_quant_sell", window=20),
        Dependency("ricequant_cn_eq_stock_turnover_1d_today", window=20),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_cum_level(data, "quant", "sell", "CT", 20)


class LhbfpLasaBuyCt20(BaseFactor):
    """散户买入·累计成交占流通股本·20日 — 散户买入的逐日强度 × 当日换手率 (该类参与者当天的成交占流通股本的比例), 过去20日加总。"""

    factor_code = "LHBFP_LASA_BUY_CT20"
    factor_name = "散户买入·累计成交占流通股本·20日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "散户买入的逐日强度 × 当日换手率 (该类参与者当天的成交占流通股本的比例), 过去20日加总。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_lasa_buy", window=20),
        Dependency("ricequant_cn_eq_stock_turnover_1d_today", window=20),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_cum_level(data, "lasa", "buy", "CT", 20)


class LhbfpLasaSellCt20(BaseFactor):
    """散户卖出·累计成交占流通股本·20日 — 散户卖出的逐日强度 × 当日换手率 (该类参与者当天的成交占流通股本的比例), 过去20日加总。"""

    factor_code = "LHBFP_LASA_SELL_CT20"
    factor_name = "散户卖出·累计成交占流通股本·20日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "散户卖出的逐日强度 × 当日换手率 (该类参与者当天的成交占流通股本的比例), 过去20日加总。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_lasa_sell", window=20),
        Dependency("ricequant_cn_eq_stock_turnover_1d_today", window=20),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_cum_level(data, "lasa", "sell", "CT", 20)


class LhbfpConnectBuyCt20(BaseFactor):
    """北向买入·累计成交占流通股本·20日 — 北向买入的逐日强度 × 当日换手率 (该类参与者当天的成交占流通股本的比例), 过去20日加总。"""

    factor_code = "LHBFP_CONNECT_BUY_CT20"
    factor_name = "北向买入·累计成交占流通股本·20日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "北向买入的逐日强度 × 当日换手率 (该类参与者当天的成交占流通股本的比例), 过去20日加总。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_connect_buy", window=20),
        Dependency("ricequant_cn_eq_stock_turnover_1d_today", window=20),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_cum_level(data, "connect", "buy", "CT", 20)


class LhbfpConnectSellCt20(BaseFactor):
    """北向卖出·累计成交占流通股本·20日 — 北向卖出的逐日强度 × 当日换手率 (该类参与者当天的成交占流通股本的比例), 过去20日加总。"""

    factor_code = "LHBFP_CONNECT_SELL_CT20"
    factor_name = "北向卖出·累计成交占流通股本·20日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "北向卖出的逐日强度 × 当日换手率 (该类参与者当天的成交占流通股本的比例), 过去20日加总。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_connect_sell", window=20),
        Dependency("ricequant_cn_eq_stock_turnover_1d_today", window=20),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_cum_level(data, "connect", "sell", "CT", 20)


class LhbfpInstNetCt20(BaseFactor):
    """机构买卖差·累计成交占流通股本·20日 — 机构买入与卖出的逐日强度 × 当日换手率 (该类参与者当天的成交占流通股本的比例)之差, 过去20日加总。"""

    factor_code = "LHBFP_INST_NET_CT20"
    factor_name = "机构买卖差·累计成交占流通股本·20日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "机构买入与卖出的逐日强度 × 当日换手率 (该类参与者当天的成交占流通股本的比例)之差, 过去20日加总。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_inst_buy", window=20),
        Dependency("lhbfp_cn_eq_stock_strength_1d_inst_sell", window=20),
        Dependency("ricequant_cn_eq_stock_turnover_1d_today", window=20),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_cum_net(data, "inst", "CT", 20)


class LhbfpQuantNetCt20(BaseFactor):
    """量化通道买卖差·累计成交占流通股本·20日 — 量化通道买入与卖出的逐日强度 × 当日换手率 (该类参与者当天的成交占流通股本的比例)之差, 过去20日加总。"""

    factor_code = "LHBFP_QUANT_NET_CT20"
    factor_name = "量化通道买卖差·累计成交占流通股本·20日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "量化通道买入与卖出的逐日强度 × 当日换手率 (该类参与者当天的成交占流通股本的比例)之差, 过去20日加总。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_quant_buy", window=20),
        Dependency("lhbfp_cn_eq_stock_strength_1d_quant_sell", window=20),
        Dependency("ricequant_cn_eq_stock_turnover_1d_today", window=20),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_cum_net(data, "quant", "CT", 20)


class LhbfpLasaNetCt20(BaseFactor):
    """散户买卖差·累计成交占流通股本·20日 — 散户买入与卖出的逐日强度 × 当日换手率 (该类参与者当天的成交占流通股本的比例)之差, 过去20日加总。"""

    factor_code = "LHBFP_LASA_NET_CT20"
    factor_name = "散户买卖差·累计成交占流通股本·20日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "散户买入与卖出的逐日强度 × 当日换手率 (该类参与者当天的成交占流通股本的比例)之差, 过去20日加总。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_lasa_buy", window=20),
        Dependency("lhbfp_cn_eq_stock_strength_1d_lasa_sell", window=20),
        Dependency("ricequant_cn_eq_stock_turnover_1d_today", window=20),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_cum_net(data, "lasa", "CT", 20)


class LhbfpConnectNetCt20(BaseFactor):
    """北向买卖差·累计成交占流通股本·20日 — 北向买入与卖出的逐日强度 × 当日换手率 (该类参与者当天的成交占流通股本的比例)之差, 过去20日加总。"""

    factor_code = "LHBFP_CONNECT_NET_CT20"
    factor_name = "北向买卖差·累计成交占流通股本·20日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "北向买入与卖出的逐日强度 × 当日换手率 (该类参与者当天的成交占流通股本的比例)之差, 过去20日加总。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_connect_buy", window=20),
        Dependency("lhbfp_cn_eq_stock_strength_1d_connect_sell", window=20),
        Dependency("ricequant_cn_eq_stock_turnover_1d_today", window=20),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_cum_net(data, "connect", "CT", 20)


class LhbfpProBuyCt20(BaseFactor):
    """群体对比·买侧·累计成交占流通股本·20日 — 机构、量化通道、北向的逐日强度 × 当日换手率 (该类参与者当天的成交占流通股本的比例)之和过去20日加总, 相对散户的对数 (买侧)。"""

    factor_code = "LHBFP_PRO_BUY_CT20"
    factor_name = "群体对比·买侧·累计成交占流通股本·20日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "机构、量化通道、北向的逐日强度 × 当日换手率 (该类参与者当天的成交占流通股本的比例)之和过去20日加总, 相对散户的对数 (买侧)。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_inst_buy", window=20),
        Dependency("lhbfp_cn_eq_stock_strength_1d_quant_buy", window=20),
        Dependency("lhbfp_cn_eq_stock_strength_1d_connect_buy", window=20),
        Dependency("lhbfp_cn_eq_stock_strength_1d_lasa_buy", window=20),
        Dependency("ricequant_cn_eq_stock_turnover_1d_today", window=20),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_cum_pro(data, ('buy',), "CT", 20)


class LhbfpProSellCt20(BaseFactor):
    """群体对比·卖侧·累计成交占流通股本·20日 — 机构、量化通道、北向的逐日强度 × 当日换手率 (该类参与者当天的成交占流通股本的比例)之和过去20日加总, 相对散户的对数 (卖侧)。"""

    factor_code = "LHBFP_PRO_SELL_CT20"
    factor_name = "群体对比·卖侧·累计成交占流通股本·20日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "机构、量化通道、北向的逐日强度 × 当日换手率 (该类参与者当天的成交占流通股本的比例)之和过去20日加总, 相对散户的对数 (卖侧)。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_inst_sell", window=20),
        Dependency("lhbfp_cn_eq_stock_strength_1d_quant_sell", window=20),
        Dependency("lhbfp_cn_eq_stock_strength_1d_connect_sell", window=20),
        Dependency("lhbfp_cn_eq_stock_strength_1d_lasa_sell", window=20),
        Dependency("ricequant_cn_eq_stock_turnover_1d_today", window=20),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_cum_pro(data, ('sell',), "CT", 20)


class LhbfpProAllCt20(BaseFactor):
    """群体对比·买卖合计·累计成交占流通股本·20日 — 机构、量化通道、北向的逐日强度 × 当日换手率 (该类参与者当天的成交占流通股本的比例)之和过去20日加总, 相对散户的对数 (买卖合计)。"""

    factor_code = "LHBFP_PRO_ALL_CT20"
    factor_name = "群体对比·买卖合计·累计成交占流通股本·20日"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "D"
    description = "机构、量化通道、北向的逐日强度 × 当日换手率 (该类参与者当天的成交占流通股本的比例)之和过去20日加总, 相对散户的对数 (买卖合计)。"
    origin = "self_built"

    dependencies = (
        Dependency("lhbfp_cn_eq_stock_strength_1d_inst_buy", window=20),
        Dependency("lhbfp_cn_eq_stock_strength_1d_inst_sell", window=20),
        Dependency("lhbfp_cn_eq_stock_strength_1d_quant_buy", window=20),
        Dependency("lhbfp_cn_eq_stock_strength_1d_quant_sell", window=20),
        Dependency("lhbfp_cn_eq_stock_strength_1d_connect_buy", window=20),
        Dependency("lhbfp_cn_eq_stock_strength_1d_connect_sell", window=20),
        Dependency("lhbfp_cn_eq_stock_strength_1d_lasa_buy", window=20),
        Dependency("lhbfp_cn_eq_stock_strength_1d_lasa_sell", window=20),
        Dependency("ricequant_cn_eq_stock_turnover_1d_today", window=20),
    )
    post_processing = ()

    def calc(self, data: dict) -> pd.Series:
        return _calc_cum_pro(data, ('buy', 'sell'), "CT", 20)
