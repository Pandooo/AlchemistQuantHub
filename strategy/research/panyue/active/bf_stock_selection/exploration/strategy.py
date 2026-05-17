"""
Strategy: BF_STOCK_SELECTION_V1
SPEC: strategy/research/panyue/active/bf_stock_selection/SPEC.md (v0.1.0)

Parameterized behavioral finance factor stock selection.
18 factors across 3 categories: anchoring (7) + prospect theory (6) + herding (5).
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from rqalpha.apis import history_bars, order_target_percent, update_universe

from quant_core.strategy import StrategyBase


FACTOR_CONFIGS: dict[str, dict[str, Any]] = {
    # --- Anchoring: Growth ---
    "anchor_long_growth_1y": {"category": "anchor_growth", "window_years": 1, "direction": 1},
    "anchor_long_growth_2y": {"category": "anchor_growth", "window_years": 2, "direction": 1},
    "anchor_long_growth_3y": {"category": "anchor_growth", "window_years": 3, "direction": 1},
    "anchor_short_growth_qoq": {"category": "anchor_short_growth", "direction": 1},
    "anchor_short_growth_tsrank": {"category": "anchor_short_tsrank", "direction": 1},
    # --- Anchoring: CAF ---
    "anchor_caf_ep": {"category": "anchor_caf", "valuation_field": "con_pe", "direction": 1},
    "anchor_caf_bp": {"category": "anchor_caf", "valuation_field": "con_pb", "direction": 1},
    # --- Prospect Theory ---
    "prospect_ptv_20m": {"category": "prospect_ptv_monthly", "window": 20, "direction": -1},
    "prospect_ptv_40m": {"category": "prospect_ptv_monthly", "window": 40, "direction": -1},
    "prospect_ptv_60m": {"category": "prospect_ptv_monthly", "window": 60, "direction": -1},
    "prospect_ptv_20d": {"category": "prospect_ptv_daily", "window": 20, "direction": -1},
    "prospect_ptv_40d": {"category": "prospect_ptv_daily", "window": 40, "direction": -1},
    "prospect_ptv_60d": {"category": "prospect_ptv_daily", "window": 60, "direction": -1},
    # --- Herding: SLSV ---
    "herding_slsv_all": {"category": "herding_slsv", "slsv_field": "slsv_all", "direction": -1},
    "herding_slsv_top10": {"category": "herding_slsv", "slsv_field": "slsv_top10", "direction": -1},
    "herding_slsv_top20": {"category": "herding_slsv", "slsv_field": "slsv_top20", "direction": -1},
    "herding_slsv_top50": {"category": "herding_slsv", "slsv_field": "slsv_top50", "direction": -1},
    "herding_slsv_top100": {"category": "herding_slsv", "slsv_field": "slsv_top100", "direction": -1},
}

# Prospect theory parameters (Tversky & Kahneman 1992)
PT_ALPHA = 0.88
PT_LAMBDA = 2.25
PT_GAMMA = 0.61
PT_DELTA = 0.69

N_GROUPS = 10
OUTLIER_STD = 3.0
NEW_STOCK_DAYS = 252


def _value_func(x: float) -> float:
    if x >= 0:
        return x ** PT_ALPHA
    return -PT_LAMBDA * ((-x) ** PT_ALPHA)


def _w_plus(p: float) -> float:
    if p <= 0:
        return 0.0
    if p >= 1:
        return 1.0
    pg = p ** PT_GAMMA
    return pg / (pg + (1 - p) ** PT_GAMMA) ** (1 / PT_GAMMA)


def _w_minus(p: float) -> float:
    if p <= 0:
        return 0.0
    if p >= 1:
        return 1.0
    pd_ = p ** PT_DELTA
    return pd_ / (pd_ + (1 - p) ** PT_DELTA) ** (1 / PT_DELTA)


def _safe_history_bars(obid, count, freq, field):
    try:
        return history_bars(obid, count, freq, field)
    except Exception:
        return None


def compute_ptv(returns: np.ndarray) -> float:
    """Cumulative prospect theory value from a return series."""
    r = returns[~np.isnan(returns)]
    if len(r) < 2:
        return np.nan
    neg = np.sort(r[r < 0])
    pos = np.sort(r[r >= 0])
    m = len(neg)
    n = len(pos)
    N = m + n
    if N == 0:
        return np.nan

    ptv = 0.0
    for i, ri in enumerate(neg):
        rank = i + 1
        ptv += _value_func(ri) * (_w_minus((rank) / N) - _w_minus((rank - 1) / N))
    for i, ri in enumerate(pos):
        rank_from_top = n - i
        ptv += _value_func(ri) * (_w_plus(rank_from_top / N) - _w_plus((rank_from_top - 1) / N))
    return ptv


class Strategy(StrategyBase):
    strategy_code = "BF_STOCK_SELECTION_V1"
    tags = {"category": "active", "horizon": "M", "asset": "stock", "turnover": "mid"}

    def __init__(self, factor_name: str = "anchor_short_growth_qoq",
                 universe_obids: list[str] | None = None):
        super().__init__()
        if factor_name not in FACTOR_CONFIGS:
            raise ValueError(f"Unknown factor: {factor_name}. Available: {list(FACTOR_CONFIGS)}")
        self.factor_name = factor_name
        self.factor_config = FACTOR_CONFIGS[factor_name]
        self._universe_obids = universe_obids or []

    def init(self, context):
        context.factor_name = self.factor_name
        context.factor_config = self.factor_config
        context.last_rebal_month = None
        if self._universe_obids:
            update_universe(self._universe_obids)

    def handle_bar(self, context, bar_dict):
        dt = context.now
        if dt.month == context.last_rebal_month:
            return
        context.last_rebal_month = dt.month

        cat = context.factor_config["category"]
        direction = context.factor_config["direction"]

        scores = {}
        universe = []
        for obid in context.universe:
            try:
                _ = bar_dict[obid]
                universe.append(obid)
            except (KeyError, RuntimeError):
                continue

        if cat == "anchor_growth":
            scores = self._compute_growth(context, bar_dict, universe)
        elif cat == "anchor_short_growth":
            scores = self._compute_short_growth(context, bar_dict, universe)
        elif cat == "anchor_short_tsrank":
            scores = self._compute_short_tsrank(context, bar_dict, universe)
        elif cat == "anchor_caf":
            scores = self._compute_caf(context, bar_dict, universe)
        elif cat.startswith("prospect_ptv"):
            scores = self._compute_ptv(context, bar_dict, universe)
        elif cat == "herding_slsv":
            scores = self._compute_slsv(context, bar_dict, universe)

        if len(scores) < N_GROUPS:
            return

        scores = self._preprocess(scores, direction)
        self._rebalance_q1(scores, context, universe)

    # ── Factor computations ──

    def _compute_growth(self, context, bar_dict, universe):
        window_years = context.factor_config["window_years"]
        scores = {}
        for obid in universe:
            np_data = _safe_history_bars(obid, window_years * 4 + 1, "1d", "np_q")
            if np_data is None or len(np_data) < 2:
                continue
            np_curr = np_data[-1]
            np_prev = np_data[0]
            if np_prev == 0 or np.isnan(np_curr) or np.isnan(np_prev):
                continue
            scores[obid] = (np_curr - np_prev) / np_prev
        return scores

    def _compute_short_growth(self, context, bar_dict, universe):
        scores = {}
        for obid in universe:
            np_data = _safe_history_bars(obid, 5 * 252, "1d", "np_q")
            if np_data is None or len(np_data) < 252:
                continue
            np_curr = np_data[-1]
            np_yago = np_data[-252] if len(np_data) >= 252 else np.nan
            if np.isnan(np_curr) or np.isnan(np_yago) or np_yago == 0:
                continue
            scores[obid] = (np_curr - np_yago) / np_yago
        return scores

    def _compute_short_tsrank(self, context, bar_dict, universe):
        qoq_scores = self._compute_short_growth(context, bar_dict, universe)
        if len(qoq_scores) < 2:
            return {}
        scores = {}
        for obid in universe:
            np_data = _safe_history_bars(obid, 8 * 63 + 1, "1d", "np_q")
            if np_data is None or len(np_data) < 63 * 2:
                continue
            quarterly_vals = np_data[::63]
            if len(quarterly_vals) < 2:
                continue
            growth_series = []
            for j in range(1, min(len(quarterly_vals), 9)):
                prev = quarterly_vals[-(j + 1)] if j + 1 <= len(quarterly_vals) else np.nan
                curr = quarterly_vals[-j]
                if np.isnan(prev) or np.isnan(curr) or prev == 0:
                    continue
                growth_series.append((curr - prev) / prev)
            if len(growth_series) < 2:
                continue
            latest = growth_series[0]
            rank = sum(1 for v in growth_series if v <= latest)
            scores[obid] = rank / len(growth_series)
        return scores

    def _compute_caf(self, context, bar_dict, universe):
        val_field = context.factor_config["valuation_field"]
        scores = {}
        vals = {}
        industries = {}

        for obid in universe:
            v = _safe_history_bars(obid, 1, "1d", val_field)
            ind = _safe_history_bars(obid, 1, "1d", "industry")
            if v is None or ind is None or len(v) == 0 or len(ind) == 0:
                continue
            val = v[-1]
            ind_code = ind[-1]
            if np.isnan(val) or val <= 0:
                continue
            fv = 1.0 / val
            vals[obid] = fv
            industries[obid] = ind_code

        ind_groups: dict[Any, list[float]] = {}
        for obid, fv in vals.items():
            ind = industries[obid]
            ind_groups.setdefault(ind, []).append(fv)

        ind_medians = {ind: np.median(fvs) for ind, fvs in ind_groups.items()}

        for obid, fv in vals.items():
            ind = industries[obid]
            ifv = ind_medians[ind]
            if ifv == 0:
                continue
            scores[obid] = (fv - ifv) / ifv
        return scores

    def _compute_ptv(self, context, bar_dict, universe):
        cat = context.factor_config["category"]
        window = context.factor_config["window"]
        is_monthly = "monthly" in cat

        if is_monthly:
            bar_count = window * 22 + 5
        else:
            bar_count = window + 1

        scores = {}
        for obid in universe:
            prices = _safe_history_bars(obid, bar_count, "1d", "close")
            if prices is None or len(prices) < window + 1:
                continue

            if is_monthly:
                monthly_prices = prices[::22]
                if len(monthly_prices) < window + 1:
                    continue
                rets = np.diff(monthly_prices) / monthly_prices[:-1]
                rets = rets[-window:]
            else:
                rets = np.diff(prices[-window - 1:]) / prices[-window - 1:-1]

            ptv = compute_ptv(rets)
            if not np.isnan(ptv):
                scores[obid] = ptv
        return scores

    def _compute_slsv(self, context, bar_dict, universe):
        slsv_field = context.factor_config["slsv_field"]
        scores = {}
        for obid in universe:
            v = _safe_history_bars(obid, 1, "1d", slsv_field)
            if v is None or len(v) == 0 or np.isnan(v[-1]):
                continue
            scores[obid] = v[-1]
        return scores

    # ── Shared framework ──

    def _preprocess(self, scores: dict, direction: int) -> dict:
        vals = np.array(list(scores.values()))
        mu = np.nanmean(vals)
        sigma = np.nanstd(vals)
        if sigma == 0:
            return scores
        cleaned = {}
        for obid, v in scores.items():
            if abs(v - mu) > OUTLIER_STD * sigma:
                continue
            cleaned[obid] = v * direction
        return cleaned

    def _rebalance_q1(self, scores: dict, context, universe: list):
        if len(scores) < N_GROUPS:
            return
        sorted_stocks = sorted(scores.items(), key=lambda kv: -kv[1])
        q1_size = max(len(sorted_stocks) // N_GROUPS, 1)
        q1 = set(obid for obid, _ in sorted_stocks[:q1_size])

        weight = 1.0 / max(len(q1), 1)
        all_relevant = set(q1) | set(context.portfolio.positions.keys())
        for obid in all_relevant:
            target = weight if obid in q1 else 0.0
            order_target_percent(obid, target)
