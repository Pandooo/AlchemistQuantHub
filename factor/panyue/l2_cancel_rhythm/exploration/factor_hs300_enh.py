"""撤单研究 · 大单贴市异动选股 → 沪深300 增强 (SPEC 实验 E26, 2026-10-14)

用户: 「将大单撤单对 300 的择时信号做成沪深300 增强: 周频或双周频按大单撤单 × 贴市 × 异动的发生数量排序, 固定持有 30 只, 与沪深300 相对比较」。
事件 (用户选定 D5 · 开盘): 委托金额 ≥100 万 · 9:30–10:00 下单 · 存活 ≤10 秒 · 剔除占位价 · 委托价离下单所在分钟成交均价 ≤0.1% ·
  下单前近 5 分钟涨跌 >0.5% 的撤单笔数 (matrix ugreen_cn_eq_stock_l2cancel_1d_mkvx_open_near_mv05_h_c)。
排序值 (三种都做): CNT 原始笔数 / TURN 笔数 ÷ 成交额 (亿元) / SHARE 笔数 ÷ 同时段 ≥100 万 · ≤10 秒全部撤单笔数。
统计窗口 = 调仓周期: W5 = 最近 5 个交易日合计 (周频), W10 = 最近 10 个 (双周; 回测时分数只保留隔周周末, 两个相位)。
分数按周 (每周最后一个交易日) 计算; 当日没有大单撤单记录的标的按 0 笔计, 窗口内没有成交 (停牌) 为空。
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from quant_core.factor import BaseFactor, Dependency, STANDARDIZE_ZSCORE

_EV = "ugreen_cn_eq_stock_l2cancel_1d_mkvx_open_near_mv05_h_c"
_ALL = "ugreen_cn_eq_stock_l2cancel_1d_mkvx_open_all_h_c"
_TO = "ricequant_cn_eq_stock_quote_1d_total_turnover"


def _wsum(df: pd.DataFrame, n: int, cols) -> pd.Series:
    """最近 n 个交易日合计; 没有记录的标的当日按 0 计。"""
    if df is None or len(df) == 0:
        return pd.Series(0.0, index=cols)
    return df.iloc[-n:].reindex(columns=cols).fillna(0).sum(axis=0)


def _parts(data: dict, n: int) -> tuple[pd.Series, pd.Series, pd.Series]:
    to = data[_TO]
    cols = to.columns
    turn = to.iloc[-n:].sum(axis=0, min_count=1)                                 # 窗口内无成交 → 空
    return _wsum(data[_EV], n, cols), _wsum(data[_ALL], n, cols), turn


class L2c8VxnmCntW5(BaseFactor):
    """大单贴市异动·笔数·周频 (近 5 日) — ≥100 万 · 开盘 · ≤10 秒 · 贴市 ≤0.1% · 近 5 分钟涨跌 >0.5% 的撤单笔数, 最近 5 个交易日合计。"""

    factor_code = "L2C8_VXNM_CNT_W5"
    factor_name = "大单贴市异动·笔数·周频 (近 5 日)"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "W"
    description = "≥100 万 · 开盘 · ≤10 秒 · 贴市 ≤0.1% · 近 5 分钟涨跌 >0.5% 的撤单笔数, 最近 5 个交易日合计。"
    origin = "self_built"

    dependencies = (
        Dependency(_EV, window=5),
        Dependency(_ALL, window=5),
        Dependency(_TO, window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        ev, al, turn = _parts(data, 5)
        return ev.where(turn > 0)


class L2c8VxnmTurnW5(BaseFactor):
    """大单贴市异动·每亿成交额·周频 (近 5 日) — 同上事件笔数 ÷ 成交额 (亿元), 均为最近 5 个交易日合计。"""

    factor_code = "L2C8_VXNM_TURN_W5"
    factor_name = "大单贴市异动·每亿成交额·周频 (近 5 日)"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "W"
    description = "同上事件笔数 ÷ 成交额 (亿元), 均为最近 5 个交易日合计。"
    origin = "self_built"

    dependencies = (
        Dependency(_EV, window=5),
        Dependency(_ALL, window=5),
        Dependency(_TO, window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        ev, al, turn = _parts(data, 5)
        return (ev / (turn / 1e8)).where(turn > 0)


class L2c8VxnmShareW5(BaseFactor):
    """大单贴市异动·占开盘大单快撤·周频 (近 5 日) — 同上事件笔数 ÷ 开盘 ≥100 万 · ≤10 秒的全部撤单笔数, 均为最近 5 个交易日合计。"""

    factor_code = "L2C8_VXNM_SHARE_W5"
    factor_name = "大单贴市异动·占开盘大单快撤·周频 (近 5 日)"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "W"
    description = "同上事件笔数 ÷ 开盘 ≥100 万 · ≤10 秒的全部撤单笔数, 均为最近 5 个交易日合计。"
    origin = "self_built"

    dependencies = (
        Dependency(_EV, window=5),
        Dependency(_ALL, window=5),
        Dependency(_TO, window=5),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        ev, al, turn = _parts(data, 5)
        return (ev / al).where((al > 0) & (turn > 0))


class L2c8VxnmCntW10(BaseFactor):
    """大单贴市异动·笔数·双周 (近 10 日) — ≥100 万 · 开盘 · ≤10 秒 · 贴市 ≤0.1% · 近 5 分钟涨跌 >0.5% 的撤单笔数, 最近 10 个交易日合计。"""

    factor_code = "L2C8_VXNM_CNT_W10"
    factor_name = "大单贴市异动·笔数·双周 (近 10 日)"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "W"
    description = "≥100 万 · 开盘 · ≤10 秒 · 贴市 ≤0.1% · 近 5 分钟涨跌 >0.5% 的撤单笔数, 最近 10 个交易日合计。"
    origin = "self_built"

    dependencies = (
        Dependency(_EV, window=10),
        Dependency(_ALL, window=10),
        Dependency(_TO, window=10),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        ev, al, turn = _parts(data, 10)
        return ev.where(turn > 0)


class L2c8VxnmTurnW10(BaseFactor):
    """大单贴市异动·每亿成交额·双周 (近 10 日) — 同上事件笔数 ÷ 成交额 (亿元), 均为最近 10 个交易日合计。"""

    factor_code = "L2C8_VXNM_TURN_W10"
    factor_name = "大单贴市异动·每亿成交额·双周 (近 10 日)"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "W"
    description = "同上事件笔数 ÷ 成交额 (亿元), 均为最近 10 个交易日合计。"
    origin = "self_built"

    dependencies = (
        Dependency(_EV, window=10),
        Dependency(_ALL, window=10),
        Dependency(_TO, window=10),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        ev, al, turn = _parts(data, 10)
        return (ev / (turn / 1e8)).where(turn > 0)


class L2c8VxnmShareW10(BaseFactor):
    """大单贴市异动·占开盘大单快撤·双周 (近 10 日) — 同上事件笔数 ÷ 开盘 ≥100 万 · ≤10 秒的全部撤单笔数, 均为最近 10 个交易日合计。"""

    factor_code = "L2C8_VXNM_SHARE_W10"
    factor_name = "大单贴市异动·占开盘大单快撤·双周 (近 10 日)"
    author = "panyue"
    version = "0.1.0"
    category = "liquidity"
    market = "CN_STOCK"
    frequency = "W"
    description = "同上事件笔数 ÷ 开盘 ≥100 万 · ≤10 秒的全部撤单笔数, 均为最近 10 个交易日合计。"
    origin = "self_built"

    dependencies = (
        Dependency(_EV, window=10),
        Dependency(_ALL, window=10),
        Dependency(_TO, window=10),
    )
    post_processing = (STANDARDIZE_ZSCORE,)

    def calc(self, data: dict) -> pd.Series:
        ev, al, turn = _parts(data, 10)
        return (ev / al).where((al > 0) & (turn > 0))
