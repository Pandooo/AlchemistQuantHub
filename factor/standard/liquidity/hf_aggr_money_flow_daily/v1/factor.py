"""
Factor: HF_AGGR_MONEY_FLOW_DAILY
Extracted from multi-factor source by ast_extractor.
"""
from __future__ import annotations

import numpy as np

import pandas as pd

from quant_core.factor import BaseFactor, Dependency, WINSORIZE_3SIGMA

class Factor(BaseFactor):
    """matrix_derived 中间因子 (SPEC §2.8.2.1).

    公式 (📖 p17 §2.5.1.2 高频版):
        HF_AGGR_MONEY_FLOW_DAILY_{i,t} = (1/240) Σ_{m∈day(t)} HLC3_{i,m} × V_{i,m}

    bar 数边界 (ALIGN Major-5 + SPEC §6 F6):
        当日 (date, symbol) 有效 bar 数 ≠ 240 → 整日 NaN
        禁止用 len(bars) 作动态分母 (与原文连续 bar 视角不等价)

    单位:
        manual vol 单位为"手", 需 ×100 还原为"股" (SPEC §2.9 数据源切换)
    """
    factor_code = 'HF_AGGR_MONEY_FLOW_DAILY'
    factor_name = '高频资金流量日聚合'
    author = 'panyue'
    version = '0.1.0'
    category = 'liquidity'
    market = 'CN_STOCK'
    frequency = 'D'
    description = '1min HLC3·VOL 当日 240 bar 累加 / 240 (matrix_derived 中间产物)'
    origin = 'matrix_derived'
    dependencies = (Dependency('manual_cn_eq_stock_quote_1m_*_high', window=1, intraday_1min=True), Dependency('manual_cn_eq_stock_quote_1m_*_low', window=1, intraday_1min=True), Dependency('manual_cn_eq_stock_quote_1m_*_close', window=1, intraday_1min=True), Dependency('manual_cn_eq_stock_quote_1m_*_vol', window=1, intraday_1min=True))
    post_processing = ()
    BARS_PER_DAY = 241

    def calc(self, data: dict) -> pd.Series:
        high = data['manual_cn_eq_stock_quote_1m_*_high']
        low = data['manual_cn_eq_stock_quote_1m_*_low']
        close = data['manual_cn_eq_stock_quote_1m_*_close']
        vol = data['manual_cn_eq_stock_quote_1m_*_vol']
        bar_counts = high.notna().sum(axis=0)
        valid = bar_counts == self.BARS_PER_DAY
        hlc3 = (high + low + close) / 3.0
        money_flow_bar = hlc3 * (vol * 100.0)
        daily_value = money_flow_bar.sum(axis=0) / float(self.BARS_PER_DAY)
        daily_value = daily_value.where(valid)
        return daily_value
