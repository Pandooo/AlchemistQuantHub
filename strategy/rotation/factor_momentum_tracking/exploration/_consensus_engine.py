"""consensus_backtest_r6r7.py — Full consensus stock selection backtest.

Panel-level grid search approximates portfolio return as mean(top-K factor returns).
This script does the ACTUAL consensus: load factor scores → rank stocks → select
top-30 by weighted consensus → compute real monthly portfolio returns.

The consensus portfolio concentrates on stocks ranked high by MULTIPLE strong factors,
which should outperform the panel-level "average of K factor portfolios" approximation.

用法:
    .venv/bin/python3 exploration/consensus_backtest_r6r7.py --universe csi300
    .venv/bin/python3 exploration/consensus_backtest_r6r7.py --universe csi800
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

_HERE = Path(__file__).resolve()
ROOT = _HERE.parents[4]
sys.path.insert(0, str(ROOT))

from quant_core.data.adapter import MatrixAdapter
from quant_core.data.rqalpha_bridge.field_mapping import to_obid

STRATEGY_DIR = _HERE.parents[1]

M_CLOSE_ADJ = "ricequant_cn_eq_stock_quote_1d_close_adj"
M_MEMBER = {
    "all": [],
    "csi300": ["ricequant_cn_eq_stock_universe_1d_index_000300_xshg_member"],
    "csi800": [
        "ricequant_cn_eq_stock_universe_1d_index_000300_xshg_member",
        "ricequant_cn_eq_stock_universe_1d_index_000905_xshg_member",
    ],
}
BENCHMARK = {"all": "000300.XSHG", "csi300": "000300.XSHG", "csi800": "000906.XSHG"}
FACTOR_RESULT_ROOT = ROOT / ".data" / "factor" / "result"

TOP_N = 30
STALE_DAYS = 15
MIN_STOCKS = 50

CONFIGS_BATCH1 = [
    {"name": "RS_K2_LB12",  "scoring": "ret_sharpe", "k": 2,  "lookback": 12, "halflife": 6.0},
    {"name": "RS_K3_LB12",  "scoring": "ret_sharpe", "k": 3,  "lookback": 12, "halflife": 6.0},
    {"name": "RS_K5_LB12",  "scoring": "ret_sharpe", "k": 5,  "lookback": 12, "halflife": 4.0},
    {"name": "RS_K1_LB12",  "scoring": "ret_sharpe", "k": 1,  "lookback": 12, "halflife": 4.0},
    {"name": "CR_K2_LB12",  "scoring": "cum_return", "k": 2,  "lookback": 12},
    {"name": "CR_K3_LB12",  "scoring": "cum_return", "k": 3,  "lookback": 12},
    {"name": "CR_K5_LB12",  "scoring": "cum_return", "k": 5,  "lookback": 12},
    {"name": "CR_K10_LB12", "scoring": "cum_return", "k": 10, "lookback": 12},
    {"name": "RS_K3_LB6",   "scoring": "ret_sharpe", "k": 3,  "lookback": 6,  "halflife": 4.0},
    {"name": "RS_K5_LB6",   "scoring": "ret_sharpe", "k": 5,  "lookback": 6,  "halflife": 4.0},
    {"name": "CR_K3_LB6",   "scoring": "cum_return", "k": 3,  "lookback": 6},
    {"name": "CR_K5_LB6",   "scoring": "cum_return", "k": 5,  "lookback": 6},
    {"name": "CR_K1_LB6",   "scoring": "cum_return", "k": 1,  "lookback": 6},
    {"name": "CR_K1_LB3",   "scoring": "cum_return", "k": 1,  "lookback": 3},
    {"name": "CR_K3_LB3",   "scoring": "cum_return", "k": 3,  "lookback": 3},
]

CONFIGS_BATCH2 = [
    # Higher K with direction awareness
    {"name": "RS_K7_LB12",   "scoring": "ret_sharpe", "k": 7,  "lookback": 12, "halflife": 6.0, "direction": True},
    {"name": "RS_K10_LB12",  "scoring": "ret_sharpe", "k": 10, "lookback": 12, "halflife": 6.0, "direction": True},
    {"name": "RS_K15_LB12",  "scoring": "ret_sharpe", "k": 15, "lookback": 12, "halflife": 6.0, "direction": True},
    # Medium K with direction
    {"name": "RS_K5_LB12D",  "scoring": "ret_sharpe", "k": 5,  "lookback": 12, "halflife": 6.0, "direction": True},
    {"name": "RS_K3_LB12D",  "scoring": "ret_sharpe", "k": 3,  "lookback": 12, "halflife": 6.0, "direction": True},
    # Lower K with shorter lookback
    {"name": "RS_K2_LB9",    "scoring": "ret_sharpe", "k": 2,  "lookback": 9,  "halflife": 4.0},
    {"name": "RS_K3_LB9",    "scoring": "ret_sharpe", "k": 3,  "lookback": 9,  "halflife": 4.0},
    # Cum return higher K
    {"name": "CR_K7_LB12",   "scoring": "cum_return", "k": 7,  "lookback": 12},
    {"name": "CR_K15_LB12",  "scoring": "cum_return", "k": 15, "lookback": 12},
    {"name": "CR_K20_LB12",  "scoring": "cum_return", "k": 20, "lookback": 12},
    # Longer lookback
    {"name": "RS_K2_LB18",   "scoring": "ret_sharpe", "k": 2,  "lookback": 18, "halflife": 6.0},
    {"name": "RS_K5_LB18",   "scoring": "ret_sharpe", "k": 5,  "lookback": 18, "halflife": 6.0},
    # With buffer (keep existing holdings in wider zone)
    {"name": "RS_K2_LB12_BUF", "scoring": "ret_sharpe", "k": 2, "lookback": 12, "halflife": 6.0, "buffer": True},
    {"name": "RS_K3_LB12_BUF", "scoring": "ret_sharpe", "k": 3, "lookback": 12, "halflife": 6.0, "buffer": True},
    # Quality-filtered (only factors with avg positive returns)
    {"name": "RS_K3_LB12_QF", "scoring": "ret_sharpe", "k": 3, "lookback": 12, "halflife": 6.0, "quality_filter": True},
    {"name": "RS_K5_LB12_QF", "scoring": "ret_sharpe", "k": 5, "lookback": 12, "halflife": 6.0, "quality_filter": True},
    {"name": "CR_K10_LB12_QF","scoring": "cum_return", "k": 10, "lookback": 12, "quality_filter": True},
]

CONFIGS_BATCH3 = [
    # High-K cum_return with buffer — targeting balanced/aggressive tiers
    {"name": "CR_K7_LB12_BUF",  "scoring": "cum_return", "k": 7,  "lookback": 12, "buffer": True},
    {"name": "CR_K10_LB12_BUF", "scoring": "cum_return", "k": 10, "lookback": 12, "buffer": True},
    {"name": "CR_K12_LB12_BUF", "scoring": "cum_return", "k": 12, "lookback": 12, "buffer": True},
    {"name": "CR_K15_LB12_BUF", "scoring": "cum_return", "k": 15, "lookback": 12, "buffer": True},
    {"name": "CR_K20_LB12_BUF", "scoring": "cum_return", "k": 20, "lookback": 12, "buffer": True},
    # Ret_sharpe high-K with HL=6 (the winning halflife)
    {"name": "RS_K5_LB12_HL6",  "scoring": "ret_sharpe", "k": 5,  "lookback": 12, "halflife": 6.0},
    {"name": "RS_K7_LB12_HL6",  "scoring": "ret_sharpe", "k": 7,  "lookback": 12, "halflife": 6.0},
    {"name": "RS_K10_LB12_HL6", "scoring": "ret_sharpe", "k": 10, "lookback": 12, "halflife": 6.0},
    # Combined: ret_sharpe scoring with buffer + HL=6
    {"name": "RS_K5_LB12H6B",  "scoring": "ret_sharpe", "k": 5,  "lookback": 12, "halflife": 6.0, "buffer": True},
    {"name": "RS_K7_LB12H6B",  "scoring": "ret_sharpe", "k": 7,  "lookback": 12, "halflife": 6.0, "buffer": True},
    {"name": "RS_K10_LB12H6B", "scoring": "ret_sharpe", "k": 10, "lookback": 12, "halflife": 6.0, "buffer": True},
    # High-K cum_return without buffer (control)
    {"name": "CR_K12_LB12",    "scoring": "cum_return", "k": 12, "lookback": 12},
    {"name": "CR_K25_LB12",    "scoring": "cum_return", "k": 25, "lookback": 12},
]

CONFIGS_BATCH4 = [
    # Push K higher for aggressive tier
    {"name": "CR_K30_LB12",  "scoring": "cum_return", "k": 30, "lookback": 12},
    {"name": "CR_K35_LB12",  "scoring": "cum_return", "k": 35, "lookback": 12},
    {"name": "CR_K40_LB12",  "scoring": "cum_return", "k": 40, "lookback": 12},
    {"name": "CR_K50_LB12",  "scoring": "cum_return", "k": 50, "lookback": 12},
    # K=25 with buffer
    {"name": "CR_K25_LB12_BUF","scoring": "cum_return", "k": 25, "lookback": 12, "buffer": True},
    {"name": "CR_K30_LB12_BUF","scoring": "cum_return", "k": 30, "lookback": 12, "buffer": True},
    # Ret_sharpe variants at K=15-25 with HL=6
    {"name": "RS_K15_LB12_HL6","scoring": "ret_sharpe", "k": 15, "lookback": 12, "halflife": 6.0},
    {"name": "RS_K20_LB12_HL6","scoring": "ret_sharpe", "k": 20, "lookback": 12, "halflife": 6.0},
    {"name": "RS_K25_LB12_HL6","scoring": "ret_sharpe", "k": 25, "lookback": 12, "halflife": 6.0},
    # Low-DD: K=2 with narrower holdings (top-20)
    {"name": "RS_K2_LB12_N20","scoring": "ret_sharpe", "k": 2, "lookback": 12, "halflife": 6.0, "top_n": 20},
    # Low-DD: high K for extreme diversification
    {"name": "CR_K50_LB12_N20","scoring": "cum_return", "k": 50, "lookback": 12, "top_n": 20},
]

CONFIGS_BATCH5 = [
    # Composite scoring — blend ret_sharpe consistency + cum_return magnitude
    {"name": "COMP_K25_LB12", "scoring": "composite", "k": 25, "lookback": 12, "halflife": 6.0},
    {"name": "COMP_K30_LB12", "scoring": "composite", "k": 30, "lookback": 12, "halflife": 6.0},
    {"name": "COMP_K20_LB12", "scoring": "composite", "k": 20, "lookback": 12, "halflife": 6.0},
    # Weighted consensus: stronger momentum factors get more influence
    {"name": "CR_K25_LB12_WGT","scoring": "cum_return", "k": 25, "lookback": 12, "weighted_consensus": True},
    {"name": "CR_K30_LB12_WGT","scoring": "cum_return", "k": 30, "lookback": 12, "weighted_consensus": True},
    # Shorter lookback for aggressive + earlier start
    {"name": "CR_K25_LB9",  "scoring": "cum_return", "k": 25, "lookback": 9},
    {"name": "CR_K30_LB9",  "scoring": "cum_return", "k": 30, "lookback": 9},
    # Direction-aware cum_return
    {"name": "CR_K25_LB12_DIR","scoring": "cum_return", "k": 25, "lookback": 12, "direction": True},
    {"name": "CR_K30_LB12_DIR","scoring": "cum_return", "k": 30, "lookback": 12, "direction": True},
    # Low-DD exploration: quality filter
    {"name": "RS_K2_LB12_QF","scoring": "ret_sharpe", "k": 2, "lookback": 12, "halflife": 6.0, "quality_filter": True},
    {"name": "RS_K3_LB12_QF","scoring": "ret_sharpe", "k": 3, "lookback": 12, "halflife": 6.0, "quality_filter": True},
]

CONFIGS_BATCH6 = [
    # Triple combo: composite + direction → aggressive candidate
    {"name": "COMP_K25_LB12_DIR","scoring": "composite", "k": 25, "lookback": 12, "halflife": 6.0, "direction": True},
    {"name": "COMP_K30_LB12_DIR","scoring": "composite", "k": 30, "lookback": 12, "halflife": 6.0, "direction": True},
    {"name": "COMP_K35_LB12_DIR","scoring": "composite", "k": 35, "lookback": 12, "halflife": 6.0, "direction": True},
    # Composite higher K (no direction)
    {"name": "COMP_K35_LB12",    "scoring": "composite", "k": 35, "lookback": 12, "halflife": 6.0},
    {"name": "COMP_K40_LB12",    "scoring": "composite", "k": 40, "lookback": 12, "halflife": 6.0},
    # Composite + buffer
    {"name": "COMP_K25_LB12_BUF","scoring": "composite", "k": 25, "lookback": 12, "halflife": 6.0, "buffer": True},
    {"name": "COMP_K30_LB12_BUF","scoring": "composite", "k": 30, "lookback": 12, "halflife": 6.0, "buffer": True},
    # Quad combo: composite + direction + buffer
    {"name": "COMP_K25_DIR_BUF", "scoring": "composite", "k": 25, "lookback": 12, "halflife": 6.0, "direction": True, "buffer": True},
    {"name": "COMP_K30_DIR_BUF", "scoring": "composite", "k": 30, "lookback": 12, "halflife": 6.0, "direction": True, "buffer": True},
    # Low-DD: direction-aware K=2
    {"name": "RS_K2_LB12_DIR",   "scoring": "ret_sharpe", "k": 2, "lookback": 12, "halflife": 6.0, "direction": True},
    # Low-DD: composite K=2-3
    {"name": "COMP_K2_LB12",     "scoring": "composite", "k": 2, "lookback": 12, "halflife": 6.0},
    {"name": "COMP_K3_LB12",     "scoring": "composite", "k": 3, "lookback": 12, "halflife": 6.0},
]

CONFIGS_BATCH7 = [
    # Fixed composite+direction (now uses raw cum_return for direction check)
    {"name": "COMP_K25_DIR_v2", "scoring": "composite", "k": 25, "lookback": 12, "halflife": 6.0, "direction": True},
    {"name": "COMP_K30_DIR_v2", "scoring": "composite", "k": 30, "lookback": 12, "halflife": 6.0, "direction": True},
    {"name": "COMP_K35_DIR_v2", "scoring": "composite", "k": 35, "lookback": 12, "halflife": 6.0, "direction": True},
    {"name": "COMP_K40_DIR_v2", "scoring": "composite", "k": 40, "lookback": 12, "halflife": 6.0, "direction": True},
    # Composite+direction+buffer
    {"name": "COMP_K30_DB_v2", "scoring": "composite", "k": 30, "lookback": 12, "halflife": 6.0, "direction": True, "buffer": True},
    # Composite+weighted for aggressive
    {"name": "COMP_K30_WGT", "scoring": "composite", "k": 30, "lookback": 12, "halflife": 6.0, "weighted_consensus": True},
    {"name": "COMP_K25_WGT", "scoring": "composite", "k": 25, "lookback": 12, "halflife": 6.0, "weighted_consensus": True},
    # High-K composite for low-DD
    {"name": "COMP_K50_LB12", "scoring": "composite", "k": 50, "lookback": 12, "halflife": 6.0},
    {"name": "COMP_K75_LB12", "scoring": "composite", "k": 75, "lookback": 12, "halflife": 6.0},
    {"name": "COMP_K100_LB12","scoring": "composite", "k": 100, "lookback": 12, "halflife": 6.0},
]

CONFIGS_BATCH8 = [
    # Direction + weighted — the best of both worlds
    {"name": "COMP_K30_DW", "scoring": "composite", "k": 30, "lookback": 12, "halflife": 6.0, "direction": True, "weighted_consensus": True},
    {"name": "COMP_K25_DW", "scoring": "composite", "k": 25, "lookback": 12, "halflife": 6.0, "direction": True, "weighted_consensus": True},
    {"name": "COMP_K35_DW", "scoring": "composite", "k": 35, "lookback": 12, "halflife": 6.0, "direction": True, "weighted_consensus": True},
    # Fine-tune K around sweet spot
    {"name": "COMP_K28_DIR", "scoring": "composite", "k": 28, "lookback": 12, "halflife": 6.0, "direction": True},
    {"name": "COMP_K32_DIR", "scoring": "composite", "k": 32, "lookback": 12, "halflife": 6.0, "direction": True},
    # Direction + buffer + weighted (full combo)
    {"name": "COMP_K30_DBW", "scoring": "composite", "k": 30, "lookback": 12, "halflife": 6.0, "direction": True, "buffer": True, "weighted_consensus": True},
    # Different composite weight (sharpe=0.3, more cum_return)
    {"name": "CR70_K30_DIR","scoring": "composite", "k": 30, "lookback": 12, "halflife": 6.0, "direction": True, "w_sharpe": 0.3},
    {"name": "CR70_K25_DIR","scoring": "composite", "k": 25, "lookback": 12, "halflife": 6.0, "direction": True, "w_sharpe": 0.3},
]

CONFIGS_BATCH9_IC = [
    # Pure IC scoring
    {"name": "IC_K25_LB12",     "scoring": "ic_mean",  "k": 25, "lookback": 12},
    {"name": "IC_K30_LB12",     "scoring": "ic_mean",  "k": 30, "lookback": 12},
    {"name": "ICIR_K25_LB12",   "scoring": "ic_ir",    "k": 25, "lookback": 12},
    {"name": "ICIR_K30_LB12",   "scoring": "ic_ir",    "k": 30, "lookback": 12},
    # IC composite (blend ret_composite + IC)
    {"name": "ICCOMP_K25_W40",  "scoring": "ic_composite", "k": 25, "lookback": 12, "halflife": 6.0, "w_ic": 0.4},
    {"name": "ICCOMP_K30_W40",  "scoring": "ic_composite", "k": 30, "lookback": 12, "halflife": 6.0, "w_ic": 0.4},
    {"name": "ICCOMP_K25_W30",  "scoring": "ic_composite", "k": 25, "lookback": 12, "halflife": 6.0, "w_ic": 0.3},
    {"name": "ICCOMP_K30_W30",  "scoring": "ic_composite", "k": 30, "lookback": 12, "halflife": 6.0, "w_ic": 0.3},
    # IC composite + direction
    {"name": "ICCOMP_K30_D",    "scoring": "ic_composite", "k": 30, "lookback": 12, "halflife": 6.0, "w_ic": 0.4, "direction": True},
    {"name": "ICCOMP_K25_D",    "scoring": "ic_composite", "k": 25, "lookback": 12, "halflife": 6.0, "w_ic": 0.4, "direction": True},
    # Low K IC for low-DD
    {"name": "IC_K2_LB12",      "scoring": "ic_mean",  "k": 2,  "lookback": 12},
    {"name": "IC_K3_LB12",      "scoring": "ic_mean",  "k": 3,  "lookback": 12},
]

CONFIGS_CORE_IC = [
    # IC-based (proven winners across CSI300/CSI800)
    {"name": "IC_K25_LB12",     "scoring": "ic_mean",  "k": 25, "lookback": 12},
    {"name": "IC_K30_LB12",     "scoring": "ic_mean",  "k": 30, "lookback": 12},
    {"name": "IC_K40_LB12",     "scoring": "ic_mean",  "k": 40, "lookback": 12},
    {"name": "IC_K50_LB12",     "scoring": "ic_mean",  "k": 50, "lookback": 12},
    {"name": "ICIR_K25_LB12",   "scoring": "ic_ir",    "k": 25, "lookback": 12},
    {"name": "ICIR_K30_LB12",   "scoring": "ic_ir",    "k": 30, "lookback": 12},
    {"name": "ICIR_K40_LB12",   "scoring": "ic_ir",    "k": 40, "lookback": 12},
    {"name": "ICIR_K50_LB12",   "scoring": "ic_ir",    "k": 50, "lookback": 12},
    # Low-K IC
    {"name": "IC_K2_LB12",      "scoring": "ic_mean",  "k": 2,  "lookback": 12},
    {"name": "IC_K3_LB12",      "scoring": "ic_mean",  "k": 3,  "lookback": 12},
    {"name": "ICIR_K2_LB12",    "scoring": "ic_ir",    "k": 2,  "lookback": 12},
    {"name": "ICIR_K3_LB12",    "scoring": "ic_ir",    "k": 3,  "lookback": 12},
    {"name": "ICIR_K5_LB12",    "scoring": "ic_ir",    "k": 5,  "lookback": 12},
    # Return-composite (benchmark configs)
    {"name": "COMP_K30_WGT",    "scoring": "composite", "k": 30, "lookback": 12, "halflife": 6.0, "weighted_consensus": True},
    {"name": "COMP_K30_DIR_v2", "scoring": "composite", "k": 30, "lookback": 12, "halflife": 6.0, "direction": True},
]

CONFIGS = CONFIGS_CORE_IC


def load_factor_pool() -> list[dict]:
    pool = []
    for cat_dir in sorted(FACTOR_RESULT_ROOT.iterdir()):
        if not cat_dir.is_dir() or cat_dir.name.startswith("."):
            continue
        for f_dir in sorted(cat_dir.iterdir()):
            if not f_dir.is_dir():
                continue
            sp = f_dir / "score.parquet"
            if not sp.exists():
                continue
            pool.append({"cat": cat_dir.name, "name": f_dir.name, "path": sp})
    return pool


def cross_section(sc: pd.DataFrame, date: pd.Timestamp) -> pd.Series | None:
    sub = sc.loc[:date]
    if sub.empty:
        return None
    last = sub.index[-1]
    if (date - last).days > STALE_DAYS:
        return None
    return sub.iloc[-1]


def score_factors_ret_sharpe(ret_panel: pd.DataFrame, T_idx: int,
                             lookback: int, halflife: float) -> pd.Series:
    if T_idx < lookback:
        return pd.Series(dtype=float)
    window = ret_panel.iloc[T_idx - lookback: T_idx]
    ewm = window.ewm(halflife=halflife)
    mu = ewm.mean().iloc[-1]
    sigma = ewm.std().iloc[-1].clip(lower=0.005)
    return (mu / sigma).replace([np.inf, -np.inf], np.nan).dropna()


def score_factors_cum_return(ret_panel: pd.DataFrame, T_idx: int,
                             lookback: int) -> pd.Series:
    if T_idx < lookback:
        return pd.Series(dtype=float)
    window = ret_panel.iloc[T_idx - lookback: T_idx]
    return ((1 + window).prod() - 1).dropna()


def score_factors_composite(ret_panel: pd.DataFrame, T_idx: int,
                            lookback: int, halflife: float,
                            w_sharpe: float = 0.5) -> pd.Series:
    rs = score_factors_ret_sharpe(ret_panel, T_idx, lookback, halflife)
    cr = score_factors_cum_return(ret_panel, T_idx, lookback)
    common = rs.index.intersection(cr.index)
    if len(common) < 3:
        return pd.Series(dtype=float)
    rs_rk = rs[common].rank(pct=True)
    cr_rk = cr[common].rank(pct=True)
    return (w_sharpe * rs_rk + (1 - w_sharpe) * cr_rk)


def score_factors_ic_mean(ic_panel: pd.DataFrame, T_idx: int,
                          lookback: int) -> pd.Series:
    if T_idx < lookback:
        return pd.Series(dtype=float)
    window = ic_panel.iloc[T_idx - lookback: T_idx]
    return window.mean().dropna()


def score_factors_ic_ir(ic_panel: pd.DataFrame, T_idx: int,
                        lookback: int) -> pd.Series:
    if T_idx < lookback:
        return pd.Series(dtype=float)
    window = ic_panel.iloc[T_idx - lookback: T_idx]
    mu = window.mean()
    sigma = window.std().clip(lower=0.01)
    return (mu / sigma).replace([np.inf, -np.inf], np.nan).dropna()


def score_factors_ic_composite(ret_panel: pd.DataFrame, ic_panel: pd.DataFrame,
                               T_idx: int, lookback: int, halflife: float,
                               w_ic: float = 0.4) -> pd.Series:
    """Blend return-based composite with IC mean — picks factors with both
    high momentum AND high recent predictive power."""
    ret_comp = score_factors_composite(ret_panel, T_idx, lookback, halflife)
    ic_mean = score_factors_ic_mean(ic_panel, T_idx, lookback)
    common = ret_comp.index.intersection(ic_mean.index)
    if len(common) < 3:
        return ret_comp if len(ret_comp) >= 3 else pd.Series(dtype=float)
    ret_rk = ret_comp[common].rank(pct=True)
    ic_rk = ic_mean[common].rank(pct=True)
    return ((1 - w_ic) * ret_rk + w_ic * ic_rk)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--universe", choices=["all", "csi300", "csi800"], default="csi300")
    ap.add_argument("--start-year", type=int, default=2015)
    ap.add_argument("--round", default=None)
    args = ap.parse_args()

    rd = args.round or ("r6" if args.universe == "csi300" else "r7")
    round_dir = STRATEGY_DIR / "rounds" / rd
    panel_dir = round_dir / "results" / "panel"
    panel_dir.mkdir(parents=True, exist_ok=True)

    t0 = time.time()
    ma = MatrixAdapter(str(ROOT / ".data" / "matrix"))

    # Load close prices
    close = ma.load_panel(M_CLOSE_ADJ, start="2014-01-01")
    close.columns = [to_obid(str(c)) or str(c) for c in close.columns]
    close = close.T.groupby(level=0, sort=False).last().T
    if close.index.nlevels > 1:
        close.index = close.index.get_level_values(0)
    cal = pd.DatetimeIndex(close.index)
    print(f"Close: {close.shape} ({time.time()-t0:.0f}s)", flush=True)

    # Load universe members
    member_frames = []
    for mname in M_MEMBER[args.universe]:
        m = ma.load_panel(mname, start="2014-01-01")
        m.columns = [to_obid(str(c)) or str(c) for c in m.columns]
        member_frames.append(m)

    def get_members(date: pd.Timestamp) -> set[str]:
        if not member_frames:
            return set(close.columns)
        members = set()
        for mf in member_frames:
            sub = mf.loc[:date]
            if not sub.empty:
                row = sub.iloc[-1]
                members |= set(row[row > 0].index)
        return members & set(close.columns)

    # Load benchmark
    idx_close = ma.load_panel("ricequant_cn_eq_index_quote_1d_close", start="2014-01-01")
    if idx_close.index.nlevels > 1:
        idx_close.index = idx_close.index.get_level_values(0)
    bmk_code = BENCHMARK[args.universe]
    bmk = idx_close[bmk_code].dropna()
    print(f"Benchmark loaded: {bmk_code} ({time.time()-t0:.0f}s)", flush=True)

    # Month-ends
    month_ends = pd.DatetimeIndex(
        cal.to_series().groupby([cal.year, cal.month]).last().values
    )
    if cal.max().day < 25 and month_ends[-1] == cal.max():
        month_ends = month_ends[:-1]

    # Load factor returns panel (for scoring)
    # Try round-local panel first, then fallback to r5 shared panel for csi300
    ret_src = panel_dir / f"factor_monthly_returns_{args.universe}.parquet"
    if not ret_src.exists():
        ret_src = panel_dir / "factor_monthly_returns.parquet"
    if not ret_src.exists() and args.universe == "csi300":
        ret_src = STRATEGY_DIR / "rounds" / "r4" / "results" / "panel" / "factor_monthly_returns_csi300.parquet"
    if not ret_src.exists():
        print(f"ERROR: {ret_src} not found")
        return 1
    ret_panel = pd.read_parquet(ret_src)
    ret_panel.index = pd.to_datetime(ret_panel.index)
    non_nan = ret_panel.columns[ret_panel.notna().sum() >= 24]
    ret_panel = ret_panel[non_nan]
    print(f"Factor returns: {ret_panel.shape} ({time.time()-t0:.0f}s)", flush=True)

    # Load IC panel (optional, for IC-based scoring)
    ic_src = panel_dir / f"factor_monthly_ic_{args.universe}.parquet"
    ic_panel = None
    if ic_src.exists():
        ic_panel = pd.read_parquet(ic_src)
        ic_panel.index = pd.to_datetime(ic_panel.index)
        ic_non_nan = ic_panel.columns[ic_panel.notna().sum() >= 24]
        ic_panel = ic_panel[ic_non_nan]
        print(f"IC panel: {ic_panel.shape} ({time.time()-t0:.0f}s)", flush=True)

    # Load factor scores (lazy, with cache)
    factor_pool = load_factor_pool()
    factor_path_map = {fm["name"]: fm["path"] for fm in factor_pool}
    _score_cache: dict[str, pd.DataFrame | None] = {}

    def get_score(name: str) -> pd.DataFrame | None:
        if name not in _score_cache:
            p = factor_path_map.get(name)
            if p is None or not p.exists():
                _score_cache[name] = None
            else:
                try:
                    sc = pd.read_parquet(p)
                    if sc.index.nlevels > 1:
                        sc.index = sc.index.get_level_values(0)
                    sc.index = pd.to_datetime(sc.index)
                    _score_cache[name] = sc.sort_index()
                except Exception:
                    _score_cache[name] = None
        return _score_cache[name]

    # Run each configuration
    signal_month_ends = month_ends[month_ends >= pd.Timestamp(f"{args.start_year - 1}-06-01")]

    for cfg in CONFIGS:
        t_cfg = time.time()
        name = cfg["name"]
        scoring = cfg["scoring"]
        k = cfg["k"]
        lb = cfg["lookback"]
        hl = cfg.get("halflife", 4.0)
        use_direction = cfg.get("direction", False)
        use_buffer = cfg.get("buffer", False)
        use_quality = cfg.get("quality_filter", False)
        use_weighted = cfg.get("weighted_consensus", False)
        top_n = cfg.get("top_n", TOP_N)

        print(f"\n{'='*80}")
        print(f"CONFIG: {name} (scoring={scoring}, K={k}, LB={lb}, HL={hl}, N={top_n})")
        print(f"{'='*80}")

        portfolio_rets = []
        bmk_rets = []
        selected_factors_log = []
        holdout_log = []
        target_rows = []
        prev_stocks: set[str] = set()

        # Quality filter: only factors with avg positive returns over full history
        quality_mask = ret_panel.columns
        if use_quality:
            avg = ret_panel.mean()
            quality_mask = avg[avg > 0].index
            print(f"  Quality filter: {len(quality_mask)}/{len(ret_panel.columns)} factors", flush=True)

        for mi, T_signal in enumerate(signal_month_ends[:-1]):
            T_hold_end = signal_month_ends[mi + 1]

            if T_hold_end.year < args.start_year:
                continue

            # Score factors at T_signal
            T_idx = ret_panel.index.get_loc(T_signal) if T_signal in ret_panel.index else -1
            if T_idx < 0:
                closest = ret_panel.index[ret_panel.index <= T_signal]
                if closest.empty:
                    continue
                T_idx = ret_panel.index.get_loc(closest[-1])

            panel_to_score = ret_panel[quality_mask] if use_quality else ret_panel

            if scoring == "ret_sharpe":
                scores = score_factors_ret_sharpe(panel_to_score, T_idx, lb, hl)
            elif scoring == "composite":
                w_s = cfg.get("w_sharpe", 0.5)
                scores = score_factors_composite(panel_to_score, T_idx, lb, hl, w_sharpe=w_s)
            elif scoring == "ic_mean" and ic_panel is not None:
                ic_T_idx = ic_panel.index.get_loc(T_signal) if T_signal in ic_panel.index else -1
                if ic_T_idx < 0:
                    closest_ic = ic_panel.index[ic_panel.index <= T_signal]
                    ic_T_idx = ic_panel.index.get_loc(closest_ic[-1]) if not closest_ic.empty else -1
                scores = score_factors_ic_mean(ic_panel, ic_T_idx, lb) if ic_T_idx >= 0 else pd.Series(dtype=float)
            elif scoring == "ic_ir" and ic_panel is not None:
                ic_T_idx = ic_panel.index.get_loc(T_signal) if T_signal in ic_panel.index else -1
                if ic_T_idx < 0:
                    closest_ic = ic_panel.index[ic_panel.index <= T_signal]
                    ic_T_idx = ic_panel.index.get_loc(closest_ic[-1]) if not closest_ic.empty else -1
                scores = score_factors_ic_ir(ic_panel, ic_T_idx, lb) if ic_T_idx >= 0 else pd.Series(dtype=float)
            elif scoring == "ic_composite" and ic_panel is not None:
                ic_T_idx = ic_panel.index.get_loc(T_signal) if T_signal in ic_panel.index else -1
                if ic_T_idx < 0:
                    closest_ic = ic_panel.index[ic_panel.index <= T_signal]
                    ic_T_idx = ic_panel.index.get_loc(closest_ic[-1]) if not closest_ic.empty else -1
                w_ic = cfg.get("w_ic", 0.4)
                scores = score_factors_ic_composite(panel_to_score, ic_panel, T_idx, lb, hl, w_ic=w_ic) if ic_T_idx >= 0 else pd.Series(dtype=float)
            else:
                scores = score_factors_cum_return(panel_to_score, T_idx, lb)

            if len(scores) < 3:
                continue

            # For direction check: composite/ic_composite use rank percentiles (always positive),
            # so we need raw cum_return scores to determine factor direction
            if use_direction and scoring in ("composite", "ic_composite"):
                raw_cr_scores = score_factors_cum_return(panel_to_score, T_idx, lb)
            elif use_direction and scoring in ("ic_mean", "ic_ir"):
                raw_cr_scores = scores  # IC scores can be negative, use directly
            else:
                raw_cr_scores = None

            # Select top-K factors
            top_factors = list(scores.nlargest(k).index)
            selected_factors_log.append({
                "signal_date": T_signal.date(),
                "hold_end": T_hold_end.date(),
                "factors": top_factors,
                "scores": {f: round(float(scores[f]), 4) for f in top_factors},
            })

            # Build consensus stock scores
            members = get_members(T_signal)
            stock_consensus = pd.Series(dtype=float)
            loaded_count = 0

            for fname in top_factors:
                sc = get_score(fname)
                if sc is None:
                    continue
                cs = cross_section(sc, T_signal)
                if cs is None:
                    continue
                valid_stocks = [c for c in cs.index if c in members and c in close.columns]
                fv = cs[valid_stocks].dropna()
                if len(fv) < MIN_STOCKS:
                    continue

                # Direction: if factor momentum is negative, rank descending (short signal)
                ascending = True
                if use_direction:
                    if raw_cr_scores is not None:
                        factor_score = raw_cr_scores.get(fname, 0)
                    else:
                        factor_score = scores.get(fname, 0)
                    if factor_score < 0:
                        ascending = False

                rk = fv.rank(pct=True, ascending=ascending)
                if use_weighted:
                    factor_w = max(float(scores.get(fname, 0)), 0.01)
                    rk = rk * factor_w
                loaded_count += 1
                if stock_consensus.empty:
                    stock_consensus = rk
                else:
                    stock_consensus = stock_consensus.add(rk, fill_value=0)

            if stock_consensus.empty or len(stock_consensus) < top_n:
                continue

            # Select top-N stocks with optional buffer
            stock_consensus = stock_consensus[stock_consensus.index.isin(members)]

            if use_buffer and prev_stocks:
                entry_zone = set(stock_consensus.nlargest(top_n).index)
                exit_zone = set(stock_consensus.nlargest(int(top_n * 1.5)).index)
                kept = prev_stocks & exit_zone
                new_needed = top_n - len(kept)
                if new_needed > 0:
                    candidates = entry_zone - kept
                    ranked_new = stock_consensus[stock_consensus.index.isin(candidates)].nlargest(new_needed)
                    top_stocks = list(kept | set(ranked_new.index))
                else:
                    ranked_kept = stock_consensus[stock_consensus.index.isin(kept)].nlargest(top_n)
                    top_stocks = list(ranked_kept.index)
            else:
                top_stocks = list(stock_consensus.nlargest(top_n).index)

            # Record target portfolio for rqalpha bridge
            exec_date = T_hold_end
            w = 1.0 / len(top_stocks)
            for obid in top_stocks:
                target_rows.append({
                    "exec_date": exec_date,
                    "obid": obid,
                    "weight": w,
                    "signal_date": T_signal,
                })

            # Compute actual monthly return
            try:
                p0 = close.loc[T_signal, top_stocks].dropna()
                p1 = close.loc[T_hold_end, top_stocks].dropna()
                common_stocks = p0.index.intersection(p1.index)
                if len(common_stocks) < top_n // 2:
                    continue
                stock_rets = (p1[common_stocks] / p0[common_stocks] - 1)
                port_ret = float(stock_rets.mean())
            except (KeyError, ZeroDivisionError):
                continue

            # Benchmark return
            bmk_p0 = bmk.asof(T_signal)
            bmk_p1 = bmk.asof(T_hold_end)
            bmk_ret = float(bmk_p1 / bmk_p0 - 1) if bmk_p0 > 0 else 0

            prev_stocks = set(common_stocks)
            portfolio_rets.append({"date": T_hold_end, "port_ret": port_ret, "bmk_ret": bmk_ret})

            holdout_log.append({
                "hold_end": T_hold_end.date(),
                "n_stocks": len(common_stocks),
                "n_factors": loaded_count,
                "port_ret": round(port_ret, 4),
                "bmk_ret": round(bmk_ret, 4),
                "excess": round(port_ret - bmk_ret, 4),
            })

        # Clear score cache to free memory
        _score_cache.clear()

        if len(portfolio_rets) < 12:
            print(f"  Insufficient data: only {len(portfolio_rets)} months")
            continue

        # Compute statistics
        df = pd.DataFrame(portfolio_rets).set_index("date")
        df.index = pd.to_datetime(df.index)

        port_nav = (1 + df["port_ret"]).cumprod()
        bmk_nav = (1 + df["bmk_ret"]).cumprod()
        excess_nav = port_nav / bmk_nav

        n_years = (df.index[-1] - df.index[0]).days / 365.25
        ann_port = float(port_nav.iloc[-1] ** (1 / n_years) - 1)
        ann_bmk = float(bmk_nav.iloc[-1] ** (1 / n_years) - 1)
        ann_excess = ann_port - ann_bmk
        abs_dd = float((port_nav / port_nav.cummax() - 1).min())
        excess_dd = float((excess_nav / excess_nav.cummax() - 1).min())
        sharpe = float(df["port_ret"].mean() / df["port_ret"].std() * np.sqrt(12))

        print(f"\n  Annual return:  {ann_port:+.1%}")
        print(f"  Annual excess:  {ann_excess:+.1%}")
        print(f"  Absolute DD:    {abs_dd:+.1%}")
        print(f"  Excess DD:      {excess_dd:+.1%}")
        print(f"  Sharpe:         {sharpe:.2f}")

        # Year-by-year
        print(f"\n  Year-by-year excess:")
        all_positive = True
        yr_excess = {}
        for yr in sorted(set(df.index.year)):
            yr_mask = df.index.year == yr
            if yr_mask.sum() < 6:
                continue
            yr_port = (1 + df.loc[yr_mask, "port_ret"]).prod() - 1
            yr_bmk = (1 + df.loc[yr_mask, "bmk_ret"]).prod() - 1
            yr_ex = yr_port - yr_bmk
            yr_excess[yr] = yr_ex
            marker = "+" if yr_ex > 0 else "NEGATIVE"
            if yr_ex <= 0:
                all_positive = False
            print(f"    {yr}: port={yr_port:+.1%}  bmk={yr_bmk:+.1%}  excess={yr_ex:+.1%}  {marker}")

        print(f"\n  All years positive: {'YES' if all_positive else 'NO'}")
        n_pos = sum(1 for v in yr_excess.values() if v > 0)
        n_neg = sum(1 for v in yr_excess.values() if v <= 0)
        print(f"  Positive/Negative: {n_pos}/{n_neg}")

        # Tier check (v2: 激进30%/无DD限, 平衡20%/DD<10%, 保守15%/DD<25%)
        tier = "none"
        if all_positive:
            if ann_excess >= 0.30:
                tier = "AGGRESSIVE"
            elif ann_excess >= 0.20 and abs(excess_dd) < 0.10:
                tier = "BALANCED"
            elif ann_excess >= 0.15 and abs(excess_dd) < 0.25:
                tier = "CONSERVATIVE"
        print(f"  Tier: {tier}")

        # Save NAV
        nav_df = pd.DataFrame({
            "port_nav": port_nav,
            "bmk_nav": bmk_nav,
            "excess_nav": excess_nav,
        })
        nav_path = panel_dir / f"consensus_nav_{name}.csv"
        nav_df.to_csv(nav_path)

        # Save per-config selected factors log
        if selected_factors_log:
            sf_rows = []
            for entry in selected_factors_log:
                sf_rows.append({
                    "month_end": str(entry["signal_date"]),
                    "n_valid": len(entry["factors"]),
                    "top_k": json.dumps(entry["factors"]),
                    "top_k_scores": json.dumps(entry["scores"]),
                })
            sf_df = pd.DataFrame(sf_rows)
            sf_path = panel_dir / f"selected_factors_{name}.csv"
            sf_df.to_csv(sf_path, index=False)

        # Save targets for rqalpha bridge (_make_consensus_cls)
        if target_rows:
            tgt_dir = panel_dir / "targets"
            tgt_dir.mkdir(parents=True, exist_ok=True)
            tgt_df = pd.DataFrame(target_rows)
            tgt_df["exec_date"] = pd.to_datetime(tgt_df["exec_date"])
            tgt_df["signal_date"] = pd.to_datetime(tgt_df["signal_date"])
            tgt_path = tgt_dir / f"{name}.parquet"
            tgt_df.to_parquet(tgt_path, index=False)

        print(f"  Saved: {nav_path} ({time.time()-t_cfg:.0f}s)")

    print(f"\nTotal time: {time.time()-t0:.0f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
