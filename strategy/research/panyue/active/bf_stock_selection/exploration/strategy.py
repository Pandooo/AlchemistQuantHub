"""
Strategy: BF_STOCK_SELECTION_V1
SPEC: strategy/research/panyue/active/bf_stock_selection/SPEC.md (v0.1.0)

Parameterized behavioral finance factor stock selection.
18 factors across 3 categories: anchoring (7) + prospect theory (6) + herding (5).

Factor values are pre-computed by factor_engine.py and injected via constructor.
handle_bar only does: lookup → filter → winsorize → quantile select → order.
"""

from __future__ import annotations

from typing import Optional

import numpy as np
import pandas as pd

from rqalpha.apis import order_target_percent, update_universe

from quant_core.strategy import StrategyBase

N_GROUPS = 10
OUTLIER_STD = 3.0


class Strategy(StrategyBase):
    strategy_code = "BF_STOCK_SELECTION_V1"
    tags = {"category": "active", "horizon": "M", "asset": "stock", "turnover": "mid"}

    def __init__(
        self,
        factor_name: str,
        factor_data: pd.DataFrame,
        direction: int = 1,
        universe_obids: Optional[list[str]] = None,
    ):
        super().__init__()
        self.factor_name = factor_name
        self._factor_data = factor_data
        self._direction = direction
        self._universe_obids = universe_obids or []

    def init(self, context):
        context.last_rebal_month = None
        if self._universe_obids:
            update_universe(self._universe_obids)

    def handle_bar(self, context, bar_dict):
        dt = context.now
        if dt.month == context.last_rebal_month:
            return
        context.last_rebal_month = dt.month

        row = self._get_factor_row(dt)
        if row is None or row.count() < N_GROUPS:
            return

        scores = self._preprocess(row)
        if len(scores) < N_GROUPS:
            return

        self._rebalance_q1(scores, context)

    def _get_factor_row(self, dt: pd.Timestamp) -> Optional[pd.Series]:
        if self._factor_data.empty:
            return None
        idx = self._factor_data.index.get_indexer([dt], method="ffill")[0]
        if idx < 0:
            return None
        row = self._factor_data.iloc[idx].dropna()
        if self._factor_data.index[idx] < dt - pd.Timedelta(days=62):
            return None
        return row

    def _preprocess(self, row: pd.Series) -> pd.Series:
        vals = row.values.astype(float)
        mu = np.nanmean(vals)
        sigma = np.nanstd(vals)
        if sigma == 0:
            return pd.Series(dtype=float)
        mask = np.abs(vals - mu) <= OUTLIER_STD * sigma
        cleaned = row[mask] * self._direction
        return cleaned

    def _rebalance_q1(self, scores: pd.Series, context):
        sorted_scores = scores.sort_values(ascending=False)
        q1_size = max(len(sorted_scores) // N_GROUPS, 1)
        q1_stocks_secucode = set(sorted_scores.index[:q1_size])

        q1_obids = set()
        for sc in q1_stocks_secucode:
            obid = f"{sc}.XSHG" if str(sc).startswith("6") else f"{sc}.XSHE"
            q1_obids.add(obid)

        tradeable = set(context.universe)
        q1_tradeable = q1_obids & tradeable
        if not q1_tradeable:
            return

        weight = 1.0 / len(q1_tradeable)
        all_relevant = q1_tradeable | set(context.portfolio.positions.keys())
        for obid in all_relevant:
            if obid not in tradeable:
                continue
            target = weight if obid in q1_tradeable else 0.0
            try:
                order_target_percent(obid, target)
            except Exception:
                pass
