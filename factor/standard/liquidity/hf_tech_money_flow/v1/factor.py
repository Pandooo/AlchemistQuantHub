"""
Factor: HF_TECH_MONEY_FLOW
Extracted from multi-factor source by ast_extractor.
"""
from __future__ import annotations

import numpy as np

import pandas as pd

from quant_core.factor import BaseFactor, Dependency, WINSORIZE_3SIGMA

DECAY_LOOKBACK = 20

DECAY_WEIGHTS = np.arange(1, DECAY_LOOKBACK + 1) / DECAY_LOOKBACK

DECAY_DENOM = DECAY_WEIGHTS.sum()

def _wma_decay(daily: pd.DataFrame, sign_flip: bool=True) -> pd.Series:
    """20 日线性衰减加权 (j/20 权重, j=1 最远..20 最近).

    Args:
        daily: (DECAY_LOOKBACK, N_symbols) 当 bar 之前 20 个交易日的 daily 值
        sign_flip: True (默认, 适用原文 IC<0 因子) → 取负使 Q9=多头;
                   False (适用原文 IC>0 因子, ADTM/SRMI/Hurst) → 不取负, 保留原方向

    Returns: pd.Series (index=symbol).
    """
    if len(daily) < DECAY_LOOKBACK:
        return pd.Series(np.nan, index=daily.columns)
    weighted = daily.multiply(DECAY_WEIGHTS, axis=0)
    wma = weighted.sum(axis=0, skipna=False) / DECAY_DENOM
    return -wma if sign_flip else wma

class Factor(BaseFactor):
    """HF_TECH_MONEY_FLOW (旗舰主因子) — 20 日 j/20 衰减加权 → 取负.

    📖 p18 §2.5.2.1: 多空年化 36.55% / Sharpe 1.94 / IC=-11.51% / IR=2.78 / 胜率 78.44%
    """
    factor_code = 'HF_TECH_MONEY_FLOW'
    factor_name = '高频资金流量因子(20日衰减加权)'
    author = 'panyue'
    version = '0.1.0'
    category = 'liquidity'
    market = 'CN_STOCK'
    frequency = 'M'
    description = '1min HLC3·VOL 日聚合 → 20 日 WMA → 取负 (Q9=多头)'
    origin = 'research_replication'
    dependencies = (Dependency('HF_AGGR_MONEY_FLOW_DAILY', window=DECAY_LOOKBACK),)
    post_processing = (WINSORIZE_3SIGMA,)

    def calc(self, data: dict) -> pd.Series:
        return _wma_decay(data['HF_AGGR_MONEY_FLOW_DAILY'])
