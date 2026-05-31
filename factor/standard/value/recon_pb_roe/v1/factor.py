"""
Factor: RECON_PB_ROE
Extracted from multi-factor source by ast_extractor.
"""
from __future__ import annotations

import numpy as np

import pandas as pd

from quant_core.factor import BaseFactor, Dependency

class Factor(BaseFactor):
    factor_code = 'RECON_PB_ROE'
    factor_name = '回归重构PB-ROE'
    author = 'panyue'
    version = '0.1.0'
    category = 'value'
    market = 'CN_STOCK'
    frequency = 'M'
    description = '回归重构BP排名减ROE排名'
    origin = 'research_replication'
    dependencies = (Dependency('RECON_BP', window=1), Dependency('RECON_QUART_ROE', window=1))
    post_processing = ()

    def calc(self, data):
        bp = data['RECON_BP'].iloc[-1]
        roe = data['RECON_QUART_ROE'].iloc[-1]
        rank_pb = (-bp).rank(pct=True)
        rank_roe = roe.rank(pct=True)
        return rank_roe - rank_pb
