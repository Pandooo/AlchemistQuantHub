"""
Strategy: STD_FACTOR_CALMAR_LONG_*_V1
本地标准因子 Calmar 低相关复合 score 四池月频多头等权策略.
SPEC: see ../SPEC.md
"""

from __future__ import annotations

import warnings

warnings.warn(
    "AQH matrix治理警告: 本 research 文件仍使用旧 matrix 入口或直接 matrix parquet 路径。"
    " 单独维护、调整或跑通前必须迁移到 quant_core.data.matrix.MatrixAdapter/MatrixBuilder "
    "或 /auto-data:matrix CLI。",
    RuntimeWarning,
    stacklevel=2,
)
# TODO(matrix-governance): 旧入口仅作历史 research 兼容；维护时必须迁移到 quant_core.data.matrix。

from math import ceil
from pathlib import Path

import numpy as np
import pandas as pd
from rqalpha.apis import order_target_percent

from quant_core.data.adapter import MatrixAdapter
from quant_core.data.rqalpha_bridge.field_mapping import to_obid
from quant_core.strategy import StrategyBase

_SCORE_ROOT = (
    Path(__file__).resolve().parents[4]
    / "factor"
    / "panyue"
    / "rq_factor_calmar_composite"
    / "rounds"
    / "r1"
    / "results"
)
_M_CLOSE = "ricequant_cn_eq_stock_quote_1d_close"


class _CompositeLongMixin:
    pool_key: str = ""
    score_file: str = ""
    top_pct: float = 0.10
    max_holdings: int = 100
    min_holdings: int = 1
    benchmark_code: str = ""
    benchmark_field: str = ""
    benchmark_name: str = ""

    def prepare(self, context: dict) -> None:
        spec = context.get("spec_params") or {}
        start = pd.Timestamp(spec.get("start_date", "2018-02-01"))
        end = pd.Timestamp(spec.get("end_date", "2026-05-29"))

        score_path = _SCORE_ROOT / self.score_file
        if not score_path.exists():
            raise FileNotFoundError(f"缺少复合 score 文件: {score_path}")

        scores = pd.read_parquet(score_path)
        scores.index = pd.to_datetime(scores.index)
        scores = scores.sort_index()
        scores.columns = [to_obid(str(c)) or str(c) for c in scores.columns]
        scores = scores.T.groupby(level=0, sort=False).last().T
        scores = scores.loc[scores.index <= end]
        if scores.empty:
            raise ValueError(f"{self.pool_key} score 在回测区间内为空: {score_path}")

        matrix_root = context.get("matrix_root") or ".data/matrix"
        adapter = MatrixAdapter(matrix_root)
        close = adapter.get_matrix(_M_CLOSE, start=start, end=end, warn_stale=False)
        trading_dates = pd.DatetimeIndex(pd.to_datetime(close.index)).sort_values()
        if trading_dates.empty:
            raise ValueError(f"{_M_CLOSE} 在 {start.date()} ~ {end.date()} 内无交易日")

        self._trade_signals: dict[pd.Timestamp, pd.Series] = {}
        for signal_date, row in scores.iterrows():
            pos = trading_dates.searchsorted(pd.Timestamp(signal_date), side="right")
            if pos >= len(trading_dates):
                continue
            trade_date = pd.Timestamp(trading_dates[pos]).normalize()
            if start <= trade_date <= end:
                self._trade_signals[trade_date] = row

        if not self._trade_signals:
            raise ValueError(f"{self.pool_key} 没有可映射到 T+1 交易日的信号")

        universe = sorted({str(c) for c in scores.columns if str(c) in close.columns})
        if not universe:
            raise ValueError(f"{self.pool_key} score 与 close matrix 无共同证券列")
        self._universe_obids = universe

    def init(self, context) -> None:
        context.last_rebalance_date = None

    def handle_bar(self, context, bar_dict) -> None:
        trade_date = pd.Timestamp(context.now).normalize()
        if trade_date not in self._trade_signals:
            return
        if context.last_rebalance_date == trade_date:
            return
        context.last_rebalance_date = trade_date
        self._rebalance(context, bar_dict, trade_date)

    def _rebalance(self, context, bar_dict, trade_date: pd.Timestamp) -> None:
        scores = self._trade_signals[trade_date]
        scores = scores.replace([np.inf, -np.inf], np.nan).dropna()
        if scores.empty:
            return

        n_long = max(self.min_holdings, min(self.max_holdings, int(ceil(len(scores) * self.top_pct))))
        selected = scores.sort_values(ascending=False).head(n_long).index.tolist()
        selected = self.filter_tradable(selected)
        selected = self._filter_valid_price(selected, bar_dict)
        if not selected:
            return

        target = set(selected)
        current = set(context.portfolio.positions.keys())
        for obid in current - target:
            if self._has_valid_price(obid, bar_dict):
                order_target_percent(obid, 0.0)

        weight = 1.0 / len(selected)
        for obid in selected:
            order_target_percent(obid, weight)

    def _filter_valid_price(self, symbols: list[str], bar_dict) -> list[str]:
        return [obid for obid in symbols if self._has_valid_price(obid, bar_dict)]

    @staticmethod
    def _has_valid_price(obid: str, bar_dict) -> bool:
        bar = bar_dict[obid]
        price = getattr(bar, "close", np.nan)
        return pd.notna(price) and float(price) > 0.0


class Strategy(_CompositeLongMixin, StrategyBase):
    strategy_code = "STD_FACTOR_CALMAR_LONG_ALL_V1"
    strategy_name = "标准因子卡玛低相关复合多头-全A"
    author = "panyue"
    version = "0.1.10"
    category = "active"
    market = "CN_STOCK"
    frequency = "1d"
    description = "标准因子池卡玛低相关复合score，全A月频前min(100,10%)多头等权"
    origin = "self_research"
    tags = {"horizon": "M", "asset": "stock", "turnover": "mid", "pool": "all"}
    pool_key = "all"
    score_file = "composite_score_local_all.parquet"
    benchmark_code = "881001.WI"
    benchmark_field = "wind_cn_eq_index_wanda_1d_s_dq_close"
    benchmark_name = "万得全A"


class StdFactorCalmarLongCSI1000(_CompositeLongMixin, StrategyBase):
    strategy_code = "STD_FACTOR_CALMAR_LONG_CSI1000_V1"
    strategy_name = "标准因子卡玛低相关复合多头-中证1000"
    author = "panyue"
    version = "0.1.10"
    category = "active"
    market = "CN_STOCK"
    frequency = "1d"
    description = "标准因子池卡玛低相关复合score，中证1000月频前min(100,10%)多头等权"
    origin = "self_research"
    tags = {"horizon": "M", "asset": "stock", "turnover": "mid", "pool": "csi1000"}
    pool_key = "csi1000"
    score_file = "composite_score_local_csi1000.parquet"
    benchmark_code = "000852.XSHG"
    benchmark_field = "ricequant_cn_eq_index_quote_1d_close"
    benchmark_name = "中证1000"


class StdFactorCalmarLongCSI500(_CompositeLongMixin, StrategyBase):
    strategy_code = "STD_FACTOR_CALMAR_LONG_CSI500_V1"
    strategy_name = "标准因子卡玛低相关复合多头-中证500"
    author = "panyue"
    version = "0.1.10"
    category = "active"
    market = "CN_STOCK"
    frequency = "1d"
    description = "标准因子池卡玛低相关复合score，中证500月频前min(100,10%)多头等权"
    origin = "self_research"
    tags = {"horizon": "M", "asset": "stock", "turnover": "mid", "pool": "csi500"}
    pool_key = "csi500"
    score_file = "composite_score_local_csi500.parquet"
    benchmark_code = "000905.XSHG"
    benchmark_field = "ricequant_cn_eq_index_quote_1d_close"
    benchmark_name = "中证500"


class StdFactorCalmarLongHS300(_CompositeLongMixin, StrategyBase):
    strategy_code = "STD_FACTOR_CALMAR_LONG_HS300_V1"
    strategy_name = "标准因子卡玛低相关复合多头-沪深300"
    author = "panyue"
    version = "0.1.10"
    category = "active"
    market = "CN_STOCK"
    frequency = "1d"
    description = "标准因子池卡玛低相关复合score，沪深300月频前min(100,10%)多头等权"
    origin = "self_research"
    tags = {"horizon": "M", "asset": "stock", "turnover": "mid", "pool": "hs300"}
    pool_key = "hs300"
    score_file = "composite_score_local_hs300.parquet"
    benchmark_code = "000300.XSHG"
    benchmark_field = "ricequant_cn_eq_index_quote_1d_close"
    benchmark_name = "沪深300"
