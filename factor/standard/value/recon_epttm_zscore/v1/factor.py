"""
Factor: RECON_EPTTM_ZSCORE
Extracted from multi-factor source by ast_extractor.
"""
from __future__ import annotations

import numpy as np

import pandas as pd

from quant_core.factor import BaseFactor, Dependency

class Factor(BaseFactor):
    factor_code = 'RECON_EPTTM_ZSCORE'
    factor_name = '回归重构EPTTM滚动ZScore'
    author = 'panyue'
    version = '0.1.0'
    category = 'value'
    market = 'CN_STOCK'
    frequency = 'M'
    description = '回归重构EPTTM的滚动244日Z标准化'
    origin = 'research_replication'
    dependencies = (Dependency('RECON_EPTTM', window=244),)
    post_processing = ()

    def calc(self, data):
        epttm = data['RECON_EPTTM']
        current = epttm.iloc[-1]
        ts_mean = epttm.mean()
        ts_std = epttm.std()
        ts_std = ts_std.replace(0, np.nan)
        return (current - ts_mean) / ts_std
