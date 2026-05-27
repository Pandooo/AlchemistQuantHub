"""
Factor: RNN_MULTIFREQ_AVG
Extracted from multi-factor source by ast_extractor.
"""
from __future__ import annotations

import os

import random

import time

from copy import deepcopy

from concurrent.futures import ThreadPoolExecutor, as_completed

from datetime import datetime

from pathlib import Path

import json

import numpy as np

import pandas as pd

import torch

from torch import nn

from quant_core.factor import BaseFactor, Dependency, MODEL_UNIVERSE_FIELD

AVG_DEPS = (Dependency('RNN_DAY_UNI', window=1), Dependency('RNN_DAY_MULTI', window=1), Dependency('RNN_MS_UNI', window=1), Dependency('RNN_MS_MULTI', window=1))

def _cs_zscore(values: pd.Series) -> pd.Series:
    values = values.astype('float64').replace([np.inf, -np.inf], np.nan)
    std = values.std(skipna=True)
    if not np.isfinite(std) or std <= 1e-12:
        return values * np.nan
    return (values - values.mean(skipna=True)) / std

class Factor(BaseFactor):
    factor_code = 'RNN_MULTIFREQ_AVG'
    factor_name = 'RNN多频率等权合成'
    author = 'panyue'
    version = '0.2.0'
    category = 'other'
    market = 'CN_STOCK'
    frequency = 'D'
    description = '4子因子截面zscore后等权平均的RNN多频率alpha'
    origin = 'research_replication'
    dependencies = AVG_DEPS
    post_processing = ()

    def calc(self, data):
        rows = [_cs_zscore(data['RNN_DAY_UNI'].iloc[-1]), _cs_zscore(data['RNN_DAY_MULTI'].iloc[-1]), _cs_zscore(data['RNN_MS_UNI'].iloc[-1]), _cs_zscore(data['RNN_MS_MULTI'].iloc[-1])]
        return _cs_zscore(pd.concat(rows, axis=1).mean(axis=1, skipna=True))
