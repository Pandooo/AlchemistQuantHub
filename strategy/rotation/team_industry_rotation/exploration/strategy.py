"""TEAM industry rotation replication strategies.

SPEC: strategy/research/panyue/rotation/team_industry_rotation/SPEC.md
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

import math
from typing import Iterable

import numpy as np
import pandas as pd
from rqalpha.apis import order_target_percent, update_universe

from quant_core.data.adapter import MatrixAdapter
from quant_core.strategy import StrategyBase


INDUSTRY_OBIDS = [f"CI005{i:03d}" for i in range(1, 31)]
HISTORY_START = "2005-01-01"
FINANCIAL_EMA_SPAN = 15
ANALYST_Z_WINDOW = 12
CROWD_MONTH_WINDOW = 3
CROWD_Z_MONTHS = 72
TREND_WEEKS = 52
TRADING_DAYS_3M = 63


def _rank_high_good(frame: pd.DataFrame) -> pd.DataFrame:
    return frame.rank(axis=1, ascending=True, method="first")


def _dedupe_columns(frame: pd.DataFrame) -> pd.DataFrame:
    return frame.loc[:, ~frame.columns.duplicated(keep="last")]


def _rolling_z(frame: pd.DataFrame, window: int) -> pd.DataFrame:
    mean = frame.rolling(window, min_periods=window).mean()
    std = frame.rolling(window, min_periods=window).std(ddof=0)
    return (frame - mean) / std.replace(0, np.nan)


def _last_dates_by_period(index: pd.DatetimeIndex, freq: str) -> pd.DatetimeIndex:
    idx = pd.DatetimeIndex(index).sort_values()
    if idx.empty:
        return idx
    periods = idx.to_period(freq)
    return pd.DatetimeIndex(idx.to_series().groupby(periods).last().to_list(), name="date")


def _previous_date(index: pd.DatetimeIndex, now: pd.Timestamp) -> pd.Timestamp | None:
    idx = pd.DatetimeIndex(index)
    loc = idx.searchsorted(pd.Timestamp(now), side="left") - 1
    if loc < 0:
        return None
    return pd.Timestamp(idx[loc])


def _asof_row(panel: pd.DataFrame, now: pd.Timestamp) -> pd.Series:
    date = _previous_date(pd.DatetimeIndex(panel.index), now)
    if date is None:
        return pd.Series(dtype=float)
    return panel.loc[date]


def _ordered_non_null(row: pd.Series, descending: bool = True) -> list[str]:
    clean = row.dropna()
    if clean.empty:
        return []
    return list(clean.sort_values(ascending=not descending).index)


class _TeamIndustrySignalMixin:
    """Shared PIT-safe signal preparation for the three report strategies."""

    _industry_obids: list[str]
    _trend_panel: pd.DataFrame
    _crowd_panel: pd.DataFrame
    _financial_panel: pd.DataFrame
    _composite_panel: pd.DataFrame
    _fund_panel: pd.DataFrame

    def prepare(self, context: dict) -> None:
        spec = context.get("spec_params", {})
        end_date = spec.get("end_date") or "2026-05-22"
        matrix_root = context.get("matrix_root") or ".data/matrix"
        ma = MatrixAdapter(matrix_root, auto_update=False)

        close = ma.load_panel(
            "gild_cn_eq_index_quote_1d_close_price",
            start=HISTORY_START,
            end=end_date,
        )
        close = _dedupe_columns(close).reindex(columns=INDUSTRY_OBIDS)
        close = close.dropna(how="all")
        calendar = pd.DatetimeIndex(close.index, name="date")
        month_dates = _last_dates_by_period(calendar, "M")

        self._industry_obids = INDUSTRY_OBIDS
        self._trend_panel = self._build_trend(close)
        self._crowd_panel = self._build_crowd(ma, close, month_dates, calendar)
        self._financial_panel = self._build_financial(ma, calendar)
        self._composite_panel = self._build_composite(ma, calendar)
        self._fund_panel = ma.load_state_panel(
            "wind_cn_eq_industry_fund_portfolio_quarterly_t_leading_score",
            calendar=calendar,
            universe=INDUSTRY_OBIDS,
        )

    def init_common(self, context) -> None:
        context.last_rebal_month = None
        context.last_fund_signature = None
        update_universe(self._industry_obids)

    def _build_trend(self, close: pd.DataFrame) -> pd.DataFrame:
        weekly_close = close.resample("W-FRI").last().dropna(how="all")
        weekly_ret = weekly_close.pct_change()
        benchmark = weekly_ret.mean(axis=1, skipna=True)
        excess = weekly_ret.sub(benchmark, axis=0)
        weights = np.arange(1, TREND_WEEKS + 1, dtype=float)

        def weighted_mean(values: np.ndarray) -> float:
            if np.isnan(values).any():
                return np.nan
            return float(np.dot(values, weights) / weights.sum())

        mean = excess.rolling(TREND_WEEKS, min_periods=TREND_WEEKS).apply(
            weighted_mean, raw=True
        )
        std = excess.rolling(TREND_WEEKS, min_periods=TREND_WEEKS).std(ddof=0)
        trend = mean / std.replace(0, np.nan)
        return trend.reindex(close.index, method="ffill")

    def _build_crowd(
        self,
        ma: MatrixAdapter,
        close: pd.DataFrame,
        month_dates: pd.DatetimeIndex,
        calendar: pd.DatetimeIndex,
    ) -> pd.DataFrame:
        turnover = ma.load_panel(
            "ricequant_cn_eq_stock_turnover_1d_month",
            calendar=month_dates,
        )
        turnover = _dedupe_columns(turnover)
        stock_close = ma.load_panel(
            "ricequant_cn_eq_stock_quote_1d_close",
            start=HISTORY_START,
            end=pd.Timestamp(close.index.max()).strftime("%Y-%m-%d"),
        )
        stock_close = _dedupe_columns(stock_close).dropna(axis=1, how="all")
        universe = sorted(set(turnover.columns).union(stock_close.columns))
        industry_state = ma.load_state_panel(
            "gild_cn_eq_stock_industry_zx1_firstindustrycode",
            calendar=month_dates,
            universe=universe,
        )
        industry_state = _dedupe_columns(industry_state)
        turnover = turnover.reindex(columns=industry_state.columns)
        stock_ret = stock_close.pct_change()
        stock_ret = stock_ret.replace([np.inf, -np.inf], np.nan)
        stock_ret = stock_ret.reindex(columns=industry_state.columns)
        index_map = ma.get_matrix(
            "gild_cn_eq_index_basicinfo_static_citic1_firstindustrycode",
            warn_stale=False,
        ).iloc[-1]
        industry_turnover = self._aggregate_stock_panel(
            turnover, industry_state, index_map
        )
        turnover_ratio = industry_turnover.rolling(
            CROWD_MONTH_WINDOW, min_periods=CROWD_MONTH_WINDOW
        ).mean()
        turnover_ratio = turnover_ratio.div(turnover_ratio.mean(axis=1), axis=0)

        stock_vol = stock_ret.rolling(
            TRADING_DAYS_3M, min_periods=TRADING_DAYS_3M
        ).std(ddof=0)
        month_vol = self._aggregate_stock_panel(
            stock_vol.reindex(month_dates, method="ffill"), industry_state, index_map
        )
        vol_ratio = month_vol.div(month_vol.mean(axis=1), axis=0)

        market_ret = stock_ret.mean(axis=1, skipna=True)
        mean_x = stock_ret.rolling(
            TRADING_DAYS_3M, min_periods=TRADING_DAYS_3M
        ).mean()
        mean_y = market_ret.rolling(
            TRADING_DAYS_3M, min_periods=TRADING_DAYS_3M
        ).mean()
        mean_xy = stock_ret.mul(market_ret, axis=0).rolling(
            TRADING_DAYS_3M, min_periods=TRADING_DAYS_3M
        ).mean()
        cov = mean_xy.sub(mean_x.mul(mean_y, axis=0))
        var_y = market_ret.rolling(
            TRADING_DAYS_3M, min_periods=TRADING_DAYS_3M
        ).var(ddof=0)
        stock_beta = cov.div(var_y.replace(0, np.nan), axis=0)
        month_beta = self._aggregate_stock_panel(
            stock_beta.reindex(month_dates, method="ffill"), industry_state, index_map
        )
        beta_ratio = month_beta.div(month_beta.mean(axis=1), axis=0)

        z_parts = [
            _rolling_z(turnover_ratio, CROWD_Z_MONTHS),
            _rolling_z(vol_ratio, CROWD_Z_MONTHS),
            _rolling_z(beta_ratio, CROWD_Z_MONTHS),
        ]
        crowd_monthly = pd.concat(z_parts, axis=1, keys=range(len(z_parts))).groupby(
            level=1, axis=1
        ).mean()
        crowd_monthly = crowd_monthly.reindex(columns=INDUSTRY_OBIDS)
        return crowd_monthly.reindex(calendar, method="ffill")

    def _aggregate_stock_panel(
        self,
        panel: pd.DataFrame,
        industry_state: pd.DataFrame,
        index_map: pd.Series,
    ) -> pd.DataFrame:
        out = pd.DataFrame(index=panel.index, columns=INDUSTRY_OBIDS, dtype=float)
        industry_numeric = industry_state.apply(pd.to_numeric, errors="coerce")
        for index_code in INDUSTRY_OBIDS:
            industry_code = index_map.get(index_code)
            if pd.isna(industry_code):
                continue
            mask = industry_numeric.eq(float(industry_code))
            out[index_code] = panel.where(mask).mean(axis=1)
        return out

    def _build_financial(self, ma: MatrixAdapter, calendar: pd.DatetimeIndex) -> pd.DataFrame:
        names = [
            "ricequant_cn_eq_industry_financial_monthly_roe_single_q",
            "ricequant_cn_eq_industry_financial_monthly_net_profit_yoy_single_q",
            "ricequant_cn_eq_industry_financial_monthly_revenue_yoy_single_q",
        ]
        component_ranks = []
        for name in names:
            base = ma.get_matrix(name, warn_stale=False).sort_index().reindex(
                columns=INDUSTRY_OBIDS
            )
            smoothed = base.ewm(
                span=FINANCIAL_EMA_SPAN, adjust=False, min_periods=1
            ).mean()
            component_ranks.append(_rank_high_good(smoothed.diff(1)))
        score = pd.concat(component_ranks, axis=1, keys=range(len(component_ranks))).groupby(
            level=1, axis=1
        ).mean()
        financial_rank = _rank_high_good(score.reindex(columns=INDUSTRY_OBIDS))
        return financial_rank.reindex(calendar, method="ffill")

    def _build_composite(self, ma: MatrixAdapter, calendar: pd.DatetimeIndex) -> pd.DataFrame:
        analyst = ma.get_matrix(
            "gogoal_cn_eq_industry_analyst_monthly_diffusion_weighted_ma7",
            warn_stale=False,
        ).sort_index().reindex(columns=INDUSTRY_OBIDS)
        roe_fttm = ma.get_matrix(
            "gogoal_cn_eq_industry_analyst_monthly_roe_fttm_weighted_ma7",
            warn_stale=False,
        ).sort_index().reindex(columns=INDUSTRY_OBIDS)
        analyst_rank = _rank_high_good(analyst)
        analyst_z_rank = _rank_high_good(_rolling_z(analyst, ANALYST_Z_WINDOW))
        roe_z_rank = _rank_high_good(_rolling_z(roe_fttm, ANALYST_Z_WINDOW))
        financial_monthly = self._financial_panel.reindex(analyst.index, method="ffill")
        composite = (
            0.20 * analyst_rank
            + 0.20 * analyst_z_rank
            + 0.30 * roe_z_rank
            + 0.30 * financial_monthly
        )
        return _rank_high_good(composite).reindex(calendar, method="ffill")

    def _monthly_rebalance_due(self, context) -> bool:
        period = pd.Timestamp(context.now).to_period("M")
        if context.last_rebal_month == period:
            return False
        context.last_rebal_month = period
        return True

    def _rebalance_equal_weight(
        self,
        selected: Iterable[str],
        bar_dict,
    ) -> None:
        selected_set = {obid for obid in selected if self._has_bar(obid, bar_dict)}
        weight = 1.0 / len(selected_set) if selected_set else 0.0
        for obid in self._industry_obids:
            if not self._has_bar(obid, bar_dict):
                continue
            order_target_percent(obid, weight if obid in selected_set else 0.0)

    def _has_bar(self, obid: str, bar_dict) -> bool:
        try:
            close = float(bar_dict[obid].close)
        except Exception:  # noqa: BLE001 - BarMap raises engine-specific errors.
            return False
        return math.isfinite(close) and close > 0


class TeamTrendCrowdFundamentalStrategy(_TeamIndustrySignalMixin, StrategyBase):
    strategy_code = "TEAM_TREND_CROWD_FUNDAMENTAL_V1"
    strategy_name = "强趋势低拥挤财报排雷"
    author = "panyue"
    version = "0.1.0"
    category = "rotation"
    market = "CN_STOCK"
    frequency = "D"
    description = "复现天风TEAM报告策略一: 强趋势+低拥挤-低财报景气"
    origin = "research_replication"
    tags = {"category": "rotation", "horizon": "M", "asset": "sector", "turnover": "mid"}
    backtest_start_date = "2012-03-01"
    backtest_end_date = "2026-05-22"

    def init(self, context) -> None:
        self.init_common(context)

    def handle_bar(self, context, bar_dict) -> None:
        if not self._monthly_rebalance_due(context):
            return
        now = pd.Timestamp(context.now).normalize()
        trend = _asof_row(self._trend_panel, now)
        crowd = _asof_row(self._crowd_panel, now)
        financial = _asof_row(self._financial_panel, now)
        if trend.empty or crowd.empty or financial.empty:
            return
        trend_rank = trend.rank(ascending=True, method="first")
        crowd_rank = crowd.rank(ascending=True, method="first")
        two_dim = 1.01 * trend_rank - crowd_rank
        initial = _ordered_non_null(two_dim, descending=True)[:5]
        low_financial = set(_ordered_non_null(financial, descending=False)[:5])
        selected = [obid for obid in initial if obid not in low_financial]
        self._rebalance_equal_weight(selected, bar_dict)


class Strategy(_TeamIndustrySignalMixin, StrategyBase):
    strategy_code = "TEAM_HIGH_PROSPERITY_TREND_CROWD_V1"
    strategy_name = "高景气强趋势低拥挤"
    author = "panyue"
    version = "0.1.0"
    category = "rotation"
    market = "CN_STOCK"
    frequency = "D"
    description = "复现天风TEAM报告策略二: 高景气+强趋势-高拥挤"
    origin = "research_replication"
    tags = {"category": "rotation", "horizon": "M", "asset": "sector", "turnover": "mid"}
    backtest_start_date = "2012-03-01"
    backtest_end_date = "2026-05-22"

    def init(self, context) -> None:
        self.init_common(context)

    def handle_bar(self, context, bar_dict) -> None:
        if not self._monthly_rebalance_due(context):
            return
        now = pd.Timestamp(context.now).normalize()
        trend = _asof_row(self._trend_panel, now)
        crowd = _asof_row(self._crowd_panel, now)
        composite = _asof_row(self._composite_panel, now)
        if trend.empty or crowd.empty or composite.empty:
            return

        valid = composite.dropna().index
        pool_n = max(int(math.ceil(len(valid) * 0.60)), 1)
        prosperity_pool = set(composite.reindex(valid).nlargest(pool_n).index)
        trend_candidates = trend.reindex(list(prosperity_pool)).dropna().nlargest(10)
        selected = list(trend_candidates.index)
        if selected:
            drop_n = int(math.ceil(len(selected) * 0.30))
            high_crowd_in_selected = set(crowd.reindex(selected).dropna().nlargest(drop_n).index)
            selected = [obid for obid in selected if obid not in high_crowd_in_selected]

        if len(selected) < 6:
            all_valid = crowd.dropna().index
            high_crowd_all_n = int(math.ceil(len(all_valid) * 0.30))
            high_crowd_all = set(crowd.reindex(all_valid).nlargest(high_crowd_all_n).index)
            supplement_pool = [
                obid
                for obid in _ordered_non_null(trend, descending=True)
                if obid not in high_crowd_all and obid not in selected
            ]
            selected.extend(supplement_pool[: 6 - len(selected)])

        self._rebalance_equal_weight(selected, bar_dict)


class TeamFundLeadingIndustryStrategy(_TeamIndustrySignalMixin, StrategyBase):
    strategy_code = "TEAM_FUND_LEADING_INDUSTRY_V1"
    strategy_name = "基金领先效应行业轮动"
    author = "panyue"
    version = "0.1.0"
    category = "rotation"
    market = "CN_STOCK"
    frequency = "D"
    description = "复现天风TEAM报告策略三: 基金T因子映射行业轮动"
    origin = "research_replication"
    tags = {"category": "rotation", "horizon": "Q", "asset": "sector", "turnover": "low"}
    backtest_start_date = "2013-01-01"
    backtest_end_date = "2026-05-22"

    def init(self, context) -> None:
        self.init_common(context)

    def handle_bar(self, context, bar_dict) -> None:
        now = pd.Timestamp(context.now).normalize()
        row = self._fund_panel.loc[:now]
        if row.empty:
            return
        signal = row.iloc[-1].dropna()
        if signal.empty:
            return
        signature = tuple((k, round(float(v), 10)) for k, v in signal.sort_index().items())
        if context.last_fund_signature == signature:
            return
        context.last_fund_signature = signature
        selected = _ordered_non_null(signal, descending=True)[:3]
        self._rebalance_equal_weight(selected, bar_dict)
