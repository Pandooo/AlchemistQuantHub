"""Factor score analysis and backtest helpers.

`FactorRunner` is responsible for producing normalized factor scores.  This
module consumes those scores plus price/tradeability inputs to compute IC,
grouping, coverage, staggered returns, and standard backtest DataFrame outputs.
"""

from __future__ import annotations

import json
import math
import time
import uuid
from collections.abc import Iterable
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from quant_core.data.adapter.event_state import sparse_observation_asof_to_calendar
from quant_core.factor.execute import _infer_trading_calendar_region, _load_standard_trading_calendar
from quant_core.scorer import grouping_test, ic_score

DEFAULT_BENCHMARK_NAME = "偏股混合基金指数"
DEFAULT_RQ_CLOSE_FIELD = "ricequant_cn_eq_stock_quote_1d_close"
DEFAULT_RQ_ADJ_FACTOR_FIELD = "ricequant_cn_eq_stock_quote_1d_adj_factor"
DEFAULT_RQ_LISTED_DATE_FIELD = "ricequant_cn_cs_basicinfo_listed_date"
DEFAULT_RQ_ST_FIELD = "ricequant_cn_cs_st"
DEFAULT_RQ_SUSPENDED_FIELD = "ricequant_cn_eq_stock_quote_1d_suspended"
DEFAULT_RQ_TRADEABLE_FIELD = "ricequant_cn_eq_stock_universe_1d_all_market_member"
DEFAULT_RQ_SIZE_FIELD = "ricequant_cn_eq_stock_valuation_1d_market_cap"
DEFAULT_LONG_METHODS = ("group_top", "top30", "top50", "top100")
DEFAULT_LABEL_WINDOWS = ("1w", "1m", "1q", "half_year", "1y", "ytd", "3y")
LABEL_WINDOW_TRADING_DAYS = {
    "1w": 5,
    "1m": 21,
    "1q": 63,
    "half_year": 126,
    "1y": 252,
    "3y": 756,
}
SCORE_BACKTEST_FRAME_OUTPUTS = (
    "processed_score",
    "summary",
    "summary_by_year",
    "group_nav",
    "long_nav",
    "long_short_returns",
    "start_offset_long_nav",
    "ic_series",
    "cumulative_ic",
    "coverage",
    "drawdown",
    "barra_correlation",
    "barra_regression",
    "autocorrelation",
    "group_summary",
    "long_method_summary",
    "period_labels",
)
SCORE_BACKTEST_NON_FRAME_OUTPUTS = ("charts", "legacy")
SCORE_BACKTEST_OUTPUT_ITEMS = SCORE_BACKTEST_FRAME_OUTPUTS + SCORE_BACKTEST_NON_FRAME_OUTPUTS
SCORE_BACKTEST_OUTPUT_ALIASES = {
    "all": SCORE_BACKTEST_OUTPUT_ITEMS,
    "standard": SCORE_BACKTEST_FRAME_OUTPUTS + ("charts",),
    "frames": SCORE_BACKTEST_FRAME_OUTPUTS,
    "core": (
        "summary",
        "summary_by_year",
        "group_nav",
        "long_nav",
        "long_short_returns",
        "start_offset_long_nav",
        "ic_series",
        "cumulative_ic",
        "coverage",
        "drawdown",
        "group_summary",
        "long_method_summary",
        "period_labels",
    ),
    "nav": ("group_nav", "long_nav", "long_short_returns", "start_offset_long_nav", "drawdown"),
    "ic": ("ic_series", "cumulative_ic"),
    "diagnostics": ("coverage", "drawdown", "barra_correlation", "barra_regression", "autocorrelation"),
    "barra": ("barra_correlation", "barra_regression"),
    "style": ("barra_correlation", "barra_regression"),
    "charts": SCORE_BACKTEST_FRAME_OUTPUTS + ("charts",),
}
SCORE_BACKTEST_PRICE_REQUIRED_OUTPUTS = {
    "summary",
    "summary_by_year",
    "group_nav",
    "long_nav",
    "long_short_returns",
    "start_offset_long_nav",
    "ic_series",
    "cumulative_ic",
    "drawdown",
    "group_summary",
    "long_method_summary",
    "period_labels",
    "charts",
    "legacy",
}
SCORE_BACKTEST_OUTPUT_FILES = {
    "processed_score": "processed_score.parquet",
    "summary": "summary.parquet",
    "summary_by_year": "summary_by_year.parquet",
    "group_nav": "group_nav.parquet",
    "long_nav": "long_nav.parquet",
    "long_short_returns": "long_short_returns.parquet",
    "start_offset_long_nav": "start_offset_long_nav.parquet",
    "ic_series": "ic_series.parquet",
    "cumulative_ic": "cumulative_ic.parquet",
    "coverage": "coverage.parquet",
    "drawdown": "drawdown.parquet",
    "barra_correlation": "barra_correlation.parquet",
    "barra_regression": "barra_regression.parquet",
    "autocorrelation": "autocorrelation.parquet",
    "group_summary": "group_summary.parquet",
    "long_method_summary": "long_method_summary.parquet",
    "period_labels": "period_labels.parquet",
}

INDUSTRY_SCHEME_FIELD_ALIASES = {
    "sw": "ricequant_cn_eq_stock_industry_sw1_firstindustrycode",
    "sw1": "ricequant_cn_eq_stock_industry_sw1_firstindustrycode",
    "sws": "ricequant_cn_eq_stock_industry_sw1_firstindustrycode",
    "shenwan": "ricequant_cn_eq_stock_industry_sw1_firstindustrycode",
    "申万": "ricequant_cn_eq_stock_industry_sw1_firstindustrycode",
    "citic": "gild_cn_eq_stock_industry_zx1_firstindustrycode",
    "zx": "gild_cn_eq_stock_industry_zx1_firstindustrycode",
    "zx1": "gild_cn_eq_stock_industry_zx1_firstindustrycode",
    "中信": "gild_cn_eq_stock_industry_zx1_firstindustrycode",
}


def _param(default: Any, help_text: str) -> Any:
    return field(default=default, metadata={"help": help_text})


@dataclass(frozen=True)
class FactorScoreBacktestParams:
    """Standard score-backtest contract.

    The score calculation step remains owned by ``FactorRunner``.  This object
    describes only the evaluation layer: target pool, rebalance cadence, return
    window, ranking direction, and cross-sectional preprocessing.
    """

    rebalance_mode: str = _param(
        "month_end",
        "调仓模式: month_end (月末最后交易日), week_end (周末最后交易日) "
        "或 fixed_interval (固定N日). calendar 模式只有显式选择时生效.",
    )
    rebalance_period: int | None = _param(
        None,
        "收益评价窗口, 单位为交易日; fixed_interval 中同时是调仓间隔且必填; "
        "month_end/week_end 中仅作显式评价 horizon, 缺省分别为 21/5.",
    )
    benchmark: str = _param(
        DEFAULT_BENCHMARK_NAME,
        "基准名称或基准矩阵列名; equal_weight/ew 会独立运行同池等权 RQAlpha 组合; "
        "旧的其他名称缺少基准数据时保留 group NAV 均值兼容 fallback 并写入 warnings.",
    )
    benchmark_field: str | None = _param(
        None, "基准收盘价 matrix 名；用于从 MatrixAdapter 自动加载指数/基金指数收盘价。"
    )
    n_groups: int = _param(10, "分组数量；10 表示十分组，最高/最低组由 direction 决定。")
    universe: str | None = _param(None, "测试股票池；先按此池裁剪 score，再在池内做极值、中性化和标准化。")
    start: str | None = _param(None, "回测起始日期，YYYY-MM-DD；为空则使用 score 起点。")
    end: str | None = _param(None, "回测结束日期，YYYY-MM-DD；为空则使用 score 终点。")
    entry_lag: int = _param(1, "建仓延迟，单位为交易日；1 表示 T 日信号在下一个交易日建仓。")
    fuzzy_rebalance_start: bool = _param(
        False, "是否模糊调仓起点；True 会按调仓周期拆分不同起点并合并，False 只使用第一个起点。"
    )
    direction: str = _param("high", "因子排序方向；high 表示高分为多头，low/ascending 表示低分为多头。")
    winsorize_sigma: float | None = _param(5.0, "截面极值处理 sigma；None 表示不做极值处理。")
    standardize: str = _param("rank_pct", "截面标准化方法：rank_pct、zscore、minmax、none。")
    neutralize_industry: bool = _param(
        False, "是否做行业中性化；为 True 时会按 industry_field 或 industry_scheme 加载行业分类。"
    )
    neutralize_size: bool = _param(
        False, "是否做市值中性化；为 True 时会按 size_field 加载市值并对 log(size) 做截面 OLS 残差化。"
    )
    industry_scheme: str | None = _param(
        None, "行业分类体系别名，如 sw/sws/申万、citic/zx/中信、csrc/证监会、gics；industry_field 优先级更高。"
    )
    industry_field: str | None = _param(None, "行业分类 matrix 名；显式提供时覆盖 industry_scheme 的默认映射。")
    size_field: str | None = _param(None, "市值 matrix 名；neutralize_size=True 时使用，默认建议米筐流通市值。")
    min_listing_days: int | None = _param(365, "IPO 剔除阈值，单位为自然日；标准回测默认剔除上市未满 365 天的股票。")
    exclude_st: bool = _param(True, "是否剔除 ST 股票；标准回测默认读取米筐 ST matrix 并剔除。")
    exclude_suspended: bool = _param(True, "是否剔除停牌股票；标准回测默认读取米筐 suspended matrix 并剔除。")
    exclude_untradeable: bool = _param(True, "是否剔除不可交易股票；有 tradeable/universe matrix 时生效。")
    close_field: str | None = _param(DEFAULT_RQ_CLOSE_FIELD, "股票收盘价 matrix 名；默认使用米筐日频 close。")
    adj_factor_field: str | None = _param(
        DEFAULT_RQ_ADJ_FACTOR_FIELD, "复权因子 matrix 名；默认使用米筐日频 adj_factor，设为 None 表示不复权。"
    )
    tradeable_field: str | None = _param(
        DEFAULT_RQ_TRADEABLE_FIELD, "可交易/全市场成员 matrix 名；tradeable 未传入且需要 mask 时使用。"
    )
    st_field: str | None = _param(DEFAULT_RQ_ST_FIELD, "ST 状态 matrix 名；exclude_st=True 且 st 未传入时使用。")
    suspended_field: str | None = _param(
        DEFAULT_RQ_SUSPENDED_FIELD, "停牌状态 matrix 名；exclude_suspended=True 且 suspended 未传入时使用。"
    )
    listed_date_field: str | None = _param(
        DEFAULT_RQ_LISTED_DATE_FIELD,
        "上市日期 matrix 名；min_listing_days 非空且 listed_days 未传入时用它计算上市天数。",
    )
    autocorr_lags: tuple[int, ...] = _param((1, 5, 20), "因子自相关统计的滞后期，单位为 score 行频。")
    long_methods: tuple[str, ...] | str = _param(
        DEFAULT_LONG_METHODS, "多头定义方式：group_top、top30、top50、top100；topN 表示按因子截面取前 N 只 (等权持有)。"
    )
    label_windows: tuple[str, ...] | str = _param(
        DEFAULT_LABEL_WINDOWS, "每期截面标签回看窗口：1w、1m、1q、half_year、1y、ytd、3y。"
    )
    barra_fields: tuple[str, ...] | str | None = _param(
        None, "Barra/CNE5 风格暴露 matrix 名集合；提供后会在各多头截面内计算因子值与风格暴露相关性。"
    )
    output_items: tuple[str, ...] | str | None = _param(
        None,
        "标准回测产物选择；None/all 表示全量，可用 summary、barra_regression、style、diagnostics、charts 等名称或别名。",
    )
    require_universe_preprocess: bool = _param(
        True, "设置 universe 时是否强制要求评价层极值处理和标准化口径显式声明；None/none 可表示显式不做。"
    )
    write_processed_score: bool = _param(
        True, "是否落盘 processed_score.parquet；批量 no-png 分析可关闭以避免重复保存大面板。"
    )
    engine: str = _param(
        "rqalpha",
        "执行引擎: rqalpha (RQAlpha 逐单撮合, 默认) | lightbacktest (quant_core.lightbacktest 向量化轻量引擎, "
        "同一份行情面板同时驱动全部分组/多空腿/基准, 秒级)。评分侧 (预处理/分组/信号日程) 两者完全共用。",
    )
    constraints: str | dict[str, Any] | None = _param(
        None,
        "回测交易约束 (两个引擎共用): None/optimistic (涨跌停/停牌/成交量全关, 历史默认) | realistic "
        "(派生涨跌停 + 零量停牌 + 单日 5% 成交量 + 2bps 滑点) | dict (BacktestConstraints.to_dict 形态)。",
    )
    market_fields: dict[str, str] | None = _param(
        None,
        "lightbacktest 行情字段覆盖 {close/adj_factor/open/volume/prev_close/limit_up/limit_down/suspended: matrix 名}; "
        "None 用米筐日线默认 (quant_core.lightbacktest.panels.DEFAULT_MARKET_FIELDS)。",
    )
    lightbacktest_options: dict[str, Any] | None = _param(
        None,
        "lightbacktest 执行细节覆盖 (LightBacktestConfig 字段子集: corporate_actions/delist_liquidate/lot_rule/"
        "cash_shortfall_policy/price_type 等); 仅 engine=lightbacktest 时生效。",
    )

    def normalized_rebalance_periods(self) -> tuple[int, ...]:
        mode = str(self.rebalance_mode)
        if self.rebalance_period is not None:
            period = int(self.rebalance_period)
            if period <= 0:
                raise ValueError("rebalance_period must be positive")
        else:
            period = None
        if mode == "month_end":
            return (period if period is not None else 21,)
        if mode == "week_end":
            return (period if period is not None else 5,)
        if mode != "fixed_interval":
            raise ValueError("rebalance_mode must be 'month_end', 'week_end', or 'fixed_interval'")
        if period is None:
            raise ValueError("rebalance_period must be explicit for fixed_interval mode")
        return (period,)

    def main_rebalance_period(self) -> int:
        return self.normalized_rebalance_periods()[0]

    def normalized_long_methods(self) -> tuple[str, ...]:
        return _normalize_long_methods(self.long_methods)

    def normalized_label_windows(self) -> tuple[str, ...]:
        return _normalize_label_windows(self.label_windows)

    def validate(self) -> None:
        if self.rebalance_mode not in ("month_end", "week_end", "fixed_interval"):
            raise ValueError("rebalance_mode must be 'month_end', 'week_end', or 'fixed_interval'")
        if self.normalized_engine() not in ("rqalpha", "lightbacktest"):
            raise ValueError("engine must be 'rqalpha' or 'lightbacktest'")
        self.normalized_constraints()
        if self.lightbacktest_options:
            from quant_core.lightbacktest.engine import LightBacktestConfig

            unknown = set(self.lightbacktest_options) - set(LightBacktestConfig.__dataclass_fields__)
            if unknown:
                raise ValueError(f"lightbacktest_options 含未知字段: {sorted(unknown)}")
        self.normalized_rebalance_periods()
        self.normalized_long_methods()
        self.normalized_label_windows()
        if int(self.n_groups) <= 1:
            raise ValueError("n_groups must be > 1")
        if int(self.entry_lag) < 0:
            raise ValueError("entry_lag cannot be negative")
        if self.standardize not in {"rank_pct", "zscore", "minmax", "none", ""}:
            raise ValueError("standardize must be one of rank_pct/zscore/minmax/none")
        if self.universe and self.require_universe_preprocess:
            if not self.standardize:
                raise ValueError("universe backtest requires explicit standardize method")
        if self.neutralize_industry and not (self.industry_field or self.industry_scheme):
            raise ValueError("neutralize_industry=True requires industry_field or industry_scheme")
        if self.neutralize_size and not self.size_field:
            raise ValueError("neutralize_size=True requires size_field")
        normalize_score_backtest_output_items(self.output_items)

    @classmethod
    def param_help(cls) -> dict[str, str]:
        """Return user-facing help text for each parameter."""
        return {item.name: str(item.metadata.get("help", "")) for item in fields(cls)}

    def to_dict(self) -> dict[str, Any]:
        return {
            "rebalance_mode": self.rebalance_mode,
            "rebalance_period": int(self.rebalance_period) if self.rebalance_period is not None else None,
            "benchmark": self.benchmark,
            "benchmark_field": self.benchmark_field,
            "n_groups": int(self.n_groups),
            "universe": self.universe,
            "start": self.start,
            "end": self.end,
            "entry_lag": int(self.entry_lag),
            "fuzzy_rebalance_start": bool(self.fuzzy_rebalance_start),
            "direction": self.direction,
            "winsorize_sigma": self.winsorize_sigma,
            "standardize": self.standardize or "none",
            "neutralize_industry": bool(self.neutralize_industry),
            "neutralize_size": bool(self.neutralize_size),
            "industry_scheme": self.industry_scheme,
            "industry_field": self.industry_field,
            "size_field": self.size_field,
            "min_listing_days": self.min_listing_days,
            "exclude_st": bool(self.exclude_st),
            "exclude_suspended": bool(self.exclude_suspended),
            "exclude_untradeable": bool(self.exclude_untradeable),
            "close_field": self.close_field,
            "adj_factor_field": self.adj_factor_field,
            "tradeable_field": self.tradeable_field,
            "st_field": self.st_field,
            "suspended_field": self.suspended_field,
            "listed_date_field": self.listed_date_field,
            "autocorr_lags": list(self.autocorr_lags),
            "long_methods": list(self.normalized_long_methods()),
            "label_windows": list(self.normalized_label_windows()),
            "barra_fields": list(_split_string_tuple(self.barra_fields)),
            "output_items": list(normalize_score_backtest_output_items(self.output_items)),
            "require_universe_preprocess": bool(self.require_universe_preprocess),
            "write_processed_score": bool(self.write_processed_score),
            "engine": self.normalized_engine(),
            "constraints": self.normalized_constraints(),
            "market_fields": dict(self.market_fields) if self.market_fields else None,
            "lightbacktest_options": dict(self.lightbacktest_options) if self.lightbacktest_options else None,
        }

    def normalized_engine(self) -> str:
        return str(self.engine or "rqalpha").strip().lower()

    def normalized_constraints(self) -> dict[str, Any] | None:
        """约束声明 → 可序列化 dict; None 与 'optimistic' (全关) 都折叠为 None (历史默认),
        使 params.json 表述与显式等权基准 single-flight 去重对语义相同的声明一致。"""
        from quant_core.data.rqalpha_bridge.constraints import BacktestConstraints

        resolved = BacktestConstraints.resolve(self.constraints)
        if resolved is None or resolved.is_all_off():
            return None
        return resolved.to_dict()


@dataclass
class FactorScoreBacktestOutput:
    """Standard dataframe outputs persisted by ``run_score_backtest``."""

    processed_score: pd.DataFrame
    summary: pd.DataFrame
    summary_by_year: pd.DataFrame
    group_nav: pd.DataFrame
    long_nav: pd.DataFrame
    long_short_returns: pd.DataFrame
    start_offset_long_nav: pd.DataFrame
    ic_series: pd.DataFrame
    cumulative_ic: pd.DataFrame
    coverage: pd.DataFrame
    drawdown: pd.DataFrame
    barra_correlation: pd.DataFrame
    barra_regression: pd.DataFrame
    autocorrelation: pd.DataFrame
    group_summary: pd.DataFrame
    long_method_summary: pd.DataFrame
    period_labels: pd.DataFrame
    params: FactorScoreBacktestParams
    paths: dict[str, str] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class StaggeredBacktestResult:
    returns: pd.DataFrame
    group_returns: pd.DataFrame
    coverage: pd.DataFrame
    warnings: list[str] = field(default_factory=list)


def compute_forward_returns(
    close: pd.DataFrame,
    periods: Iterable[int],
    *,
    entry_lag: int = 1,
) -> dict[int, pd.DataFrame]:
    """Compute forward buy-and-hold returns from a close matrix."""

    lag = max(int(entry_lag), 0)
    return {int(period): close.shift(-(lag + int(period))).divide(close.shift(-lag)) - 1.0 for period in periods}


def compute_single_period_return(close: pd.DataFrame) -> pd.DataFrame:
    """Single-period return matrix used by legacy IC/grouping scorers."""

    return close.pct_change(fill_method=None)


def _standard_calendar_index(
    field_names: Iterable[str | None],
    *,
    data_loader: Any | None = None,
    start: Any | None = None,
    end: Any | None = None,
    fallback_index: pd.Index | None = None,
) -> pd.DatetimeIndex:
    dates = _load_standard_trading_calendar(
        [str(name) for name in field_names if name],
        loader=data_loader,
        start=pd.Timestamp(start).date().isoformat() if start is not None else None,
        end=pd.Timestamp(end).date().isoformat() if end is not None else None,
        fallback_index=fallback_index,
    )
    return pd.DatetimeIndex(pd.to_datetime(dates), name="date")


@dataclass
class FactorBacktestResult:
    """Legacy analysis result built from an already computed factor score frame."""

    factor_values: pd.DataFrame
    forward_returns: dict[int, pd.DataFrame]
    ic: dict[int, dict[str, Any]]
    groups: dict[int, dict[str, Any]]
    ir: dict[int, float]
    annualized_icir: dict[int, float]
    coverage_series: pd.Series
    metrics: dict[str, Any]
    cache_paths: dict[str, str] = field(default_factory=dict)
    run_id: str = ""
    duration_ms: int = 0

    def to_summary(self) -> dict[str, Any]:
        coverage_mean = float(self.coverage_series.mean(skipna=True)) if len(self.coverage_series) else 0.0
        return {
            "shape": [int(self.factor_values.shape[0]), int(self.factor_values.shape[1])],
            "coverage_mean": _safe_float(coverage_mean),
            "ic_mean": {h: _safe_float(v.get("ic_mean", float("nan"))) for h, v in self.ic.items()},
            "ic_std": {h: _safe_float(v.get("ic_std", float("nan"))) for h, v in self.ic.items()},
            "ir": {h: _safe_float(v) for h, v in self.ir.items()},
            "annualized_icir": {h: _safe_float(v) for h, v in self.annualized_icir.items()},
            "group_spread": {h: _safe_float(v.get("spread", float("nan"))) for h, v in self.groups.items()},
            "monotonicity": {h: _safe_float(v.get("monotonicity", float("nan"))) for h, v in self.groups.items()},
            "metrics": dict(self.metrics),
        }


def analyze_factor_scores(
    factor_values: pd.DataFrame,
    close: pd.DataFrame,
    *,
    periods: Iterable[int],
    n_groups: int,
    entry_lag: int = 1,
    target_universe: pd.DataFrame | None = None,
    close_field: str = "",
    adj_factor_field: str | None = None,
) -> FactorBacktestResult:
    """Legacy IC/grouping analysis from an existing score frame.

    New score-based evaluation should use ``run_score_backtest``. This helper
    remains for historical compatibility artifacts that still persist
    ``forward_returns_*``, ``ic_*`` and ``groups_*`` files.
    """

    if factor_values is None or factor_values.empty:
        raise ValueError("factor_values is empty")
    if close is None or close.empty:
        raise ValueError("close is empty")
    periods_t = tuple(int(period) for period in periods)
    if not periods_t:
        raise ValueError("periods must be explicit and non-empty")
    n_groups = int(n_groups)
    if n_groups <= 1:
        raise ValueError("n_groups must be > 1")
    entry_lag = max(int(entry_lag), 0)

    start_ts = time.perf_counter()
    common_cols = sorted(set(factor_values.columns) & set(close.columns))
    if not common_cols:
        raise ValueError("factor_values and close have no common symbols")
    factor_values = factor_values.loc[:, common_cols].sort_index()
    close = close.loc[:, common_cols].sort_index()
    calendar = _standard_calendar_index(
        [close_field],
        start=close.index.min(),
        end=close.index.max(),
        fallback_index=close.index,
    )
    close = close.reindex(calendar)

    single_period_return = compute_single_period_return(close)
    forward_returns = compute_forward_returns(close, periods_t, entry_lag=entry_lag)
    ic_results = ic_score(
        factor_values,
        single_period_return,
        periods=periods_t,
        entry_lag=entry_lag,
    )
    ir_dict = {period: float(ic_results[period]["ic_ir"]) for period in periods_t}
    annualized_icir = dict(ir_dict)

    group_results: dict[int, dict[str, Any]] = {}
    for period in periods_t:
        group_results[period] = grouping_test(
            factor_values,
            single_period_return,
            n_groups=n_groups,
            forward_return_period=period,
            entry_lag=entry_lag,
        )

    coverage_series = coverage_series_from_scores(
        factor_values,
        close,
        target_universe=target_universe,
    )
    metrics = {
        "n_dates": int(factor_values.shape[0]),
        "n_symbols": int(factor_values.shape[1]),
        "rebalance_periods": list(periods_t),
        "n_groups": int(n_groups),
        "entry_lag": int(entry_lag),
        "close_field": close_field,
        "adj_factor_field": adj_factor_field,
    }
    return FactorBacktestResult(
        factor_values=factor_values,
        forward_returns=forward_returns,
        ic=ic_results,
        groups=group_results,
        ir=ir_dict,
        annualized_icir=annualized_icir,
        coverage_series=coverage_series,
        metrics=metrics,
        run_id=uuid.uuid4().hex,
        duration_ms=int((time.perf_counter() - start_ts) * 1000),
    )


def run_score_backtest(
    score_path: str | Path | pd.DataFrame,
    output_dir: str | Path,
    params: FactorScoreBacktestParams | dict[str, Any],
    *,
    preprocessed_score: pd.DataFrame | None = None,
    close: pd.DataFrame | None = None,
    benchmark_close: pd.Series | pd.DataFrame | None = None,
    target_universe: pd.DataFrame | None = None,
    tradeable: pd.DataFrame | None = None,
    st: pd.DataFrame | None = None,
    suspended: pd.DataFrame | None = None,
    listed_days: pd.DataFrame | None = None,
    industry: pd.DataFrame | None = None,
    size: pd.DataFrame | None = None,
    barra_factors: dict[str, pd.DataFrame] | None = None,
    data_loader: Any | None = None,
    write_legacy: bool = False,
    write_charts: bool = True,
    matrix_root: str | None = None,
    matrix_preload: dict[str, Any] | None = None,
    max_workers: int | None = None,
    executor: ProcessPoolExecutor | None = None,
    equal_weight_cache: Any | None = None,
    use_running_total_optimization: bool = False,
) -> FactorScoreBacktestOutput:
    """Run the standardized score-based factor backtest and persist dataframes.

    Args:
        score_path: Parquet score file or an in-memory score DataFrame.
        output_dir: Directory receiving all standard outputs.
        params: Standard evaluation parameters.  A plain dict is accepted for
            CLI bridges and converted to ``FactorScoreBacktestParams``.
        preprocessed_score: Optional already cleaned/winsorized/neutralized/standardized score frame.
        close: Adjusted close panel. If absent, ``params.close_field`` is used.
        write_charts: Whether to render standard ``charts/*.png`` outputs from
            the persisted DataFrame outputs.
        executor: Optional caller-owned ``ProcessPoolExecutor`` for independent
            RQAlpha group runs. It must use ``spawn`` and
            ``max_tasks_per_child=1``; invalid pools fail before data loading.
            ``None`` preserves the historical per-call process pool.
        equal_weight_cache: Optional batch-local single-flight cache for exact
            duplicate explicit equal-weight RQAlpha runs.
        matrix_preload: Optional local read-only mmap bundle descriptor passed
            to each isolated RQAlpha worker. ``None`` preserves ordinary reads.
        use_running_total_optimization: Explicit opt-in for the algebraically
            equivalent per-order total-value update path. Defaults to False.
    """

    if executor is not None:
        from quant_core.factor.rqalpha_group_backtest import (
            _validate_shared_rqalpha_executor,
        )

        _validate_shared_rqalpha_executor(executor)

    params = _coerce_score_backtest_params(params)
    params.validate()
    selected_outputs = set(normalize_score_backtest_output_items(params.output_items))
    if not params.write_processed_score:
        selected_outputs.discard("processed_score")
    if not write_charts:
        selected_outputs.discard("charts")
    if not write_legacy:
        selected_outputs.discard("legacy")
    needs_price = bool(selected_outputs & SCORE_BACKTEST_PRICE_REQUIRED_OUTPUTS)
    needs_barra = bool(selected_outputs & {"barra_correlation", "barra_regression", "period_labels"})

    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    score = _normalize_frame(_load_frame(score_path), "score")
    warnings: list[str] = []
    schedule_trade_dates: pd.DatetimeIndex | None = None
    if needs_price or close is not None:
        close = _load_close_frame(params, score, close=close, data_loader=data_loader)
        # Calendar schedules must identify the exchange's official period end,
        # even when params.end or the score waterline cuts a week/month short.
        # _load_close_frame intentionally carries look-ahead calendar rows; keep
        # that calendar before _slice_window trims the evaluation panels.
        schedule_trade_dates = pd.DatetimeIndex(close.index).drop_duplicates().sort_values()
        benchmark_close = _normalize_benchmark_frame(
            params,
            benchmark_close,
            score=score,
            data_loader=data_loader,
        )
        score, close = _slice_window(score, close, params.start, params.end)
    else:
        close = None
        benchmark_close = None
        if params.start:
            score = score.loc[score.index >= pd.Timestamp(params.start)]
        if params.end:
            score = score.loc[score.index <= pd.Timestamp(params.end)]
    if score.empty:
        raise ValueError("score is empty after start/end filtering")
    if close is not None:
        if close.empty:
            raise ValueError("close is empty after start/end filtering")
        common_cols = sorted(set(score.columns) & set(close.columns))
        if not common_cols:
            raise ValueError("score and close have no common symbols")
        score = score.loc[:, common_cols]
        close = close.loc[:, common_cols]
        score = score.reindex(close.index)

    target_universe = _normalize_optional_frame(target_universe, "target_universe")
    if tradeable is None and params.exclude_untradeable and params.tradeable_field:
        tradeable = _load_matrix_field(
            params.tradeable_field,
            score,
            params,
            data_loader=data_loader,
            name="tradeable",
            columns=score.columns,
        )
    tradeable = _normalize_optional_frame(tradeable, "tradeable")
    if st is None and params.exclude_st and params.st_field:
        st = _load_matrix_field(
            params.st_field,
            score,
            params,
            data_loader=data_loader,
            name="st",
            columns=score.columns,
        )
    st = _normalize_optional_frame(st, "st")
    if suspended is None and params.exclude_suspended and params.suspended_field:
        suspended = _load_matrix_field(
            params.suspended_field,
            score,
            params,
            data_loader=data_loader,
            name="suspended",
            columns=score.columns,
        )
    suspended = _normalize_optional_frame(suspended, "suspended")
    if listed_days is None and params.min_listing_days is not None and params.listed_date_field:
        listed_date = _load_matrix_field(
            params.listed_date_field,
            score,
            params,
            data_loader=data_loader,
            name="listed_date",
            columns=score.columns,
        )
        listed_calendar = close.index if close is not None else score.index
        listed_days = _listed_days_from_dates(listed_date, listed_calendar, score.columns)
    listed_days = _normalize_optional_frame(listed_days, "listed_days")
    if industry is None and params.neutralize_industry:
        industry_field = _resolve_industry_field(params)
        if industry_field:
            industry = _load_matrix_field(
                industry_field,
                score,
                params,
                data_loader=data_loader,
                name="industry",
                columns=score.columns,
                before_days=370,
            )
    industry = _normalize_optional_frame(industry, "industry")
    if size is None and params.neutralize_size and params.size_field:
        size = _load_matrix_field(
            params.size_field,
            score,
            params,
            data_loader=data_loader,
            name="size",
            columns=score.columns,
        )
    size = _normalize_optional_frame(size, "size")
    if barra_factors is None and params.barra_fields and needs_barra:
        barra_factors = {
            field: _load_matrix_field(
                field,
                score,
                params,
                data_loader=data_loader,
                name=f"barra_{field}",
                columns=score.columns,
                before_days=370,
            )
            for field in _split_string_tuple(params.barra_fields)
        }
    barra_factors = {
        name: _normalize_frame(frame, name) for name, frame in (barra_factors or {}).items() if frame is not None
    }

    if (
        needs_price
        and benchmark_close is None
        and str(params.benchmark or "").lower() not in {"", "equal_weight", "ew"}
    ):
        warnings.append(
            f"benchmark {params.benchmark!r} has no benchmark_close/path/field; "
            "legacy fallback to group-NAV mean approximation"
        )
    close_for_mask = (
        close if close is not None else pd.DataFrame(True, index=score.index, columns=score.columns, dtype=bool)
    )
    eligibility = _build_eligibility_mask(
        score,
        close_for_mask,
        params=params,
        target_universe=target_universe,
        tradeable=tradeable,
        st=st,
        suspended=suspended,
        listed_days=listed_days,
    )
    if preprocessed_score is None:
        processed_score = _preprocess_scores(
            score.where(eligibility.reindex(index=score.index, columns=score.columns).fillna(False)),
            params=params,
            industry=industry,
            size=size,
            calendar=close.index if close is not None else score.index,
            warnings=warnings,
        )
    else:
        processed_score = _normalize_frame(preprocessed_score, "preprocessed_score")
        processed_score = processed_score.reindex(index=score.index, columns=score.columns)

    main_period = params.main_rebalance_period()
    rebalance_periods = params.normalized_rebalance_periods()
    tradeable_for_eval = eligibility.reindex(index=close_for_mask.index, columns=close_for_mask.columns).fillna(False)
    coverage = (
        coverage_frame(
            processed_score,
            tradeable_for_eval,
            target_universe=target_universe,
        )
        if selected_outputs & {"coverage", "summary", "summary_by_year", "long_method_summary"}
        else pd.DataFrame(index=processed_score.index)
    )
    long_memberships = (
        _long_method_membership_frames(
            processed_score,
            params=params,
            tradeable=tradeable_for_eval,
            target_universe=target_universe,
        )
        if barra_factors and needs_barra
        else {}
    )

    combined: dict[str, Any] = {}
    if needs_price:
        if close is None:
            raise ValueError("selected score backtest outputs require close data")
        from quant_core.data.rqalpha_bridge.constraints import BacktestConstraints

        resolved_constraints = BacktestConstraints.resolve(params.constraints)
        if resolved_constraints is not None and resolved_constraints.is_all_off():
            resolved_constraints = None  # 与历史默认同语义, 保持 RQAlpha 单飞 key / params.json 一致
        # 成员计划的符号策略按地区取 (与标准交易日历同一地区推断): cn/hk 沿用各引擎默认 (None),
        # us 等非 A 股代码轴用恒等策略, 否则列名全被 A 股规则判无效 → 空持仓 NAV 恒 1.0。
        from quant_core.lightbacktest.schedule import symbol_policy_for_region

        market_region = _infer_trading_calendar_region(
            [name for name in (params.close_field, params.adj_factor_field) if name],
        )
        region_symbol_policy = symbol_policy_for_region(market_region)
        if region_symbol_policy is not None:
            warnings.append(f"symbol policy: region={market_region} identity (非 A 股代码轴)")
        if params.normalized_engine() == "lightbacktest":
            from quant_core.lightbacktest.engine import LightBacktestConfig
            from quant_core.lightbacktest.factor_groups import (
                DEFAULT_INITIAL_CASH,
                run_factor_group_backtests_light,
            )

            light_cfg = LightBacktestConfig.from_constraints(
                resolved_constraints,
                initial_cash=DEFAULT_INITIAL_CASH,
                **dict(params.lightbacktest_options or {}),
            )
            combined = run_factor_group_backtests_light(
                processed_score,
                params=params,
                tradeable=tradeable_for_eval,
                target_universe=target_universe,
                benchmark_close=benchmark_close,
                trade_dates=schedule_trade_dates,
                constraints=resolved_constraints,
                engine_config=light_cfg,
                market_fields=params.market_fields,
                data_loader=data_loader,
                matrix_root=matrix_root,
                symbol_policy=region_symbol_policy,
            )
        else:
            from quant_core.factor.rqalpha_group_backtest import run_factor_group_backtests

            combined = run_factor_group_backtests(
                processed_score,
                params=params,
                tradeable=tradeable_for_eval,
                target_universe=target_universe,
                benchmark_close=benchmark_close,
                trade_dates=schedule_trade_dates,
                matrix_root=matrix_root,
                matrix_preload=matrix_preload,
                max_workers=max_workers,
                executor=executor,
                equal_weight_cache=equal_weight_cache,
                use_running_total_optimization=use_running_total_optimization,
                constraints=resolved_constraints,
                symbol_policy=region_symbol_policy,
            )
        warnings.extend(combined["warnings"])
        warnings.append(f"execution engine: {combined.get('engine', params.normalized_engine())}")
        ic_series = _compute_ic_frame(
            processed_score,
            close,
            rebalance_periods=rebalance_periods,
            entry_lag=params.entry_lag,
            tradeable=tradeable_for_eval,
            target_universe=target_universe,
        )
        cumulative_ic = ic_series.cumsum()
        cumulative_ic.columns = [c.replace("ic_", "cumulative_ic_") for c in cumulative_ic.columns]
        long_nav = combined["long_nav"]
        long_short_returns = combined["long_short_returns"]
        group_nav = combined["group_nav"]
        start_offset_long_nav = combined["start_offset_long_nav"]
    else:
        ic_series = pd.DataFrame(index=processed_score.index)
        cumulative_ic = pd.DataFrame(index=processed_score.index)
        long_nav = pd.DataFrame(index=processed_score.index)
        long_short_returns = pd.DataFrame(index=processed_score.index)
        group_nav = pd.DataFrame(index=processed_score.index)
        start_offset_long_nav = pd.DataFrame(index=processed_score.index)

    drawdown = _drawdown_frame(long_nav) if "drawdown" in selected_outputs else pd.DataFrame(index=long_nav.index)
    group_summary = _group_summary_frame(group_nav) if "group_summary" in selected_outputs else pd.DataFrame()
    barra_corr = (
        _barra_correlation(processed_score, barra_factors, memberships=long_memberships)
        if "barra_correlation" in selected_outputs or "period_labels" in selected_outputs
        else pd.DataFrame(index=processed_score.index)
    )
    barra_regression = (
        _barra_regression(processed_score, barra_factors, memberships=long_memberships)
        if "barra_regression" in selected_outputs or "period_labels" in selected_outputs
        else pd.DataFrame(index=processed_score.index)
    )
    autocorr = (
        _autocorrelation(processed_score, params.autocorr_lags)
        if "autocorrelation" in selected_outputs
        else pd.DataFrame(index=processed_score.index)
    )
    long_method_summary = (
        _long_method_summary_frame(
            long_nav,
            long_short_returns,
            coverage,
            params=params,
        )
        if "long_method_summary" in selected_outputs
        else pd.DataFrame()
    )
    period_labels = (
        _period_label_frame(
            long_nav,
            barra_corr,
            barra_regression,
            params=params,
        )
        if "period_labels" in selected_outputs
        else pd.DataFrame()
    )

    summary = (
        _summary_frame(
            long_nav,
            long_short_returns,
            ic_series,
            coverage,
            rebalance_period=main_period,
        )
        if "summary" in selected_outputs
        else pd.DataFrame()
    )
    summary_by_year = (
        _summary_by_year_frame(
            long_nav,
            ic_series,
            coverage,
            rebalance_period=main_period,
        )
        if "summary_by_year" in selected_outputs
        else pd.DataFrame()
    )

    output = FactorScoreBacktestOutput(
        processed_score=processed_score,
        summary=summary,
        summary_by_year=summary_by_year,
        group_nav=group_nav,
        long_nav=long_nav,
        long_short_returns=long_short_returns,
        start_offset_long_nav=start_offset_long_nav,
        ic_series=ic_series,
        cumulative_ic=cumulative_ic,
        coverage=coverage,
        drawdown=drawdown,
        barra_correlation=barra_corr,
        barra_regression=barra_regression,
        autocorrelation=autocorr,
        group_summary=group_summary,
        long_method_summary=long_method_summary,
        period_labels=period_labels,
        params=params,
        warnings=warnings,
    )
    _write_standard_outputs(output, out_dir, selected_outputs=selected_outputs)
    if write_charts and "charts" in selected_outputs:
        try:
            from quant_core.factor.charts import render_score_backtest_charts

            chart_paths = render_score_backtest_charts(out_dir)
            output.paths.update({f"charts/{key}.png": str(path) for key, path in chart_paths.items()})
        except Exception as exc:  # noqa: BLE001
            output.warnings.append(f"chart rendering failed: {type(exc).__name__}: {exc}")
            (out_dir / "warnings.json").write_text(
                json.dumps(output.warnings, ensure_ascii=False, indent=2, default=str),
                encoding="utf-8",
            )

    if write_legacy and "legacy" in selected_outputs:
        legacy_result = analyze_factor_scores(
            processed_score,
            close,
            periods=rebalance_periods,
            n_groups=params.n_groups,
            entry_lag=params.entry_lag,
            target_universe=target_universe,
            close_field=params.close_field or "",
            adj_factor_field=params.adj_factor_field,
        )
        _write_legacy_outputs(legacy_result, out_dir, params=params)
    return output


def coverage_series_from_scores(
    factor_values: pd.DataFrame,
    close: pd.DataFrame | None = None,
    *,
    target_universe: pd.DataFrame | None = None,
) -> pd.Series:
    """Daily score coverage over target universe if available, else close/columns."""

    if factor_values.empty:
        return pd.Series(dtype=float, name="coverage")
    if close is None:
        universe_mask = pd.DataFrame(True, index=factor_values.index, columns=factor_values.columns)
    else:
        universe_mask = close.reindex(index=factor_values.index, columns=factor_values.columns).notna()

    membership = target_universe
    if membership is None:
        attr_membership = factor_values.attrs.get("symbol_membership")
        if isinstance(attr_membership, pd.DataFrame):
            membership = attr_membership
    if isinstance(membership, pd.DataFrame):
        membership = (
            membership.reindex(
                index=factor_values.index,
                columns=factor_values.columns,
            )
            .fillna(False)
            .astype(bool)
        )
        universe_mask = universe_mask & membership

    denominator = universe_mask.sum(axis=1).astype(float)
    valid = (factor_values.notna() & universe_mask).sum(axis=1).astype(float)
    coverage = valid.divide(denominator).where(denominator > 0).fillna(0.0)
    coverage.name = "coverage"
    coverage.index.name = "date"
    return coverage.round(4)


def _load_frame(value: str | Path | pd.DataFrame) -> pd.DataFrame:
    if isinstance(value, pd.DataFrame):
        return value.copy()
    path = Path(value)
    if path.suffix.lower() in {".csv", ".txt"}:
        return pd.read_csv(path, index_col=0)
    return pd.read_parquet(path)


def _normalize_frame(frame: pd.DataFrame, name: str = "frame") -> pd.DataFrame:
    if frame is None:
        raise ValueError(f"{name} is required")
    # Normalization only replaces axis metadata or creates a new object for an
    # actual row/column reordering.  Keep an already-normalized wide matrix on
    # its original read-only/mmap value blocks; callers below treat normalized
    # inputs as immutable and allocate their own masks/returns before writing.
    out = frame.copy(deep=False)
    if isinstance(out.index, pd.MultiIndex) and out.index.nlevels == 2:
        level_names = list(out.index.names)
        drop_level = "ann_date" if "ann_date" in level_names else 0
        out.index = out.index.droplevel(drop_level)
        keep = ~out.index.duplicated(keep="last")
        if not bool(keep.all()):
            out = out.loc[keep]
    out.index = pd.to_datetime(out.index)
    if not out.index.is_monotonic_increasing:
        out = out.sort_index()
    out.columns = pd.Index([str(c) for c in out.columns])
    if not out.columns.is_monotonic_increasing:
        out = out.sort_index(axis=1)
    return out


def _series_asof_to_index(series: pd.Series, index: pd.Index) -> pd.Series:
    aligned = sparse_observation_asof_to_calendar(series.to_frame("value"), index)
    return aligned["value"]


def _normalize_optional_frame(frame: pd.DataFrame | None, name: str) -> pd.DataFrame | None:
    if frame is None:
        return None
    return _normalize_frame(frame, name)


def _coerce_score_backtest_params(params: FactorScoreBacktestParams | dict[str, Any]) -> FactorScoreBacktestParams:
    if isinstance(params, FactorScoreBacktestParams):
        return params
    raw = dict(params)
    raw.pop("close_path", None)
    raw.pop("benchmark_path", None)
    return FactorScoreBacktestParams(**raw)


def _split_string_tuple(value: tuple[str, ...] | list[str] | str | None) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, str):
        raw_items = value.replace("|", ",").split(",")
    else:
        raw_items = list(value)
    return tuple(str(item).strip() for item in raw_items if str(item).strip())


def normalize_score_backtest_output_items(value: tuple[str, ...] | list[str] | str | None) -> tuple[str, ...]:
    """Normalize score-backtest output item names and aliases.

    ``None`` keeps the historical behavior: all standard outputs are selected,
    with ``write_processed_score`` and chart flags still allowed to suppress
    their own optional artifacts.
    """

    raw = _split_string_tuple(value) or ("all",)
    selected: list[str] = []
    for item in raw:
        key = item.strip().lower().replace("-", "_")
        if key.endswith(".parquet"):
            key = key[:-8]
        key = {
            "barra_corr": "barra_correlation",
            "barra_beta": "barra_regression",
            "barra_reg": "barra_regression",
            "style_exposure": "style",
            "style_exposures": "style",
            "png": "charts",
            "chart": "charts",
        }.get(key, key)
        expanded = SCORE_BACKTEST_OUTPUT_ALIASES.get(key, (key,))
        for name in expanded:
            if name not in SCORE_BACKTEST_OUTPUT_ITEMS:
                raise ValueError(
                    f"unsupported score backtest output item: {item!r}; "
                    f"supported: {', '.join(SCORE_BACKTEST_OUTPUT_ITEMS)}"
                )
            if name not in selected:
                selected.append(name)
    return tuple(name for name in SCORE_BACKTEST_OUTPUT_ITEMS if name in selected)


def score_backtest_outputs_require_price(value: tuple[str, ...] | list[str] | str | None) -> bool:
    """Return whether the selected score-backtest outputs need price/return data."""

    selected = set(normalize_score_backtest_output_items(value))
    return bool(selected & SCORE_BACKTEST_PRICE_REQUIRED_OUTPUTS)


def score_backtest_standard_output_files(
    value: tuple[str, ...] | list[str] | str | None,
    *,
    write_processed_score: bool = True,
) -> tuple[str, ...]:
    """Return parquet filenames requested by an output selection."""

    selected = set(normalize_score_backtest_output_items(value))
    if not write_processed_score:
        selected.discard("processed_score")
    return tuple(
        SCORE_BACKTEST_OUTPUT_FILES[name]
        for name in SCORE_BACKTEST_FRAME_OUTPUTS
        if name in selected and name in SCORE_BACKTEST_OUTPUT_FILES
    )


def _normalize_long_methods(methods: tuple[str, ...] | list[str] | str | None) -> tuple[str, ...]:
    raw = _split_string_tuple(methods) or ("group_top",)
    out: list[str] = []
    for item in raw:
        method = item.strip().lower().replace("-", "_")
        if method in {"group", "top_group", "group_top", "top_quantile"}:
            method = "group_top"
        elif method.startswith("top") and method[3:].isdigit():
            method = f"top{int(method[3:])}"
        else:
            raise ValueError(f"unsupported long method: {item!r}; use group_top/top50/top100/topN")
        if method not in out:
            out.append(method)
    return tuple(out)


def _normalize_label_windows(windows: tuple[str, ...] | list[str] | str | None) -> tuple[str, ...]:
    raw = _split_string_tuple(windows) or DEFAULT_LABEL_WINDOWS
    aliases = {
        "week": "1w",
        "month": "1m",
        "quarter": "1q",
        "halfyear": "half_year",
        "half_y": "half_year",
        "6m": "half_year",
        "y": "1y",
        "year": "1y",
        "3year": "3y",
    }
    out: list[str] = []
    for item in raw:
        key = item.strip().lower().replace("-", "_")
        key = aliases.get(key, key)
        if key != "ytd" and key not in LABEL_WINDOW_TRADING_DAYS:
            raise ValueError(f"unsupported label window: {item!r}")
        if key not in out:
            out.append(key)
    return tuple(out)


def _resolve_industry_field(params: FactorScoreBacktestParams) -> str | None:
    if params.industry_field:
        return params.industry_field
    scheme = str(params.industry_scheme or "").strip()
    if not scheme:
        return None
    return INDUSTRY_SCHEME_FIELD_ALIASES.get(scheme.lower(), scheme)


def _load_matrix_field(
    field_name: str,
    score: pd.DataFrame,
    params: FactorScoreBacktestParams,
    *,
    data_loader: Any | None,
    name: str,
    columns: Iterable[str] | pd.Index | None = None,
    before_days: int = 10,
    after_days: int | None = None,
) -> pd.DataFrame:
    if data_loader is not None:
        return _normalize_frame(data_loader(field_name), name)

    from quant_core.data.matrix import MatrixAdapter

    adapter = MatrixAdapter()
    if name == "industry":
        calendar = pd.DatetimeIndex(score.index).drop_duplicates().sort_values()
        universe = list(columns) if columns is not None else None
        loaded = adapter.load_state_panel(
            field_name,
            calendar=calendar,
            universe=universe,
        )
        return _normalize_frame(loaded, name)
    if after_days is None:
        after_days = max(30, params.main_rebalance_period() * 3 + params.entry_lag + 10)
    kwargs: dict[str, Any] = {
        "start": _date_for_loader(score.index.min(), before_days=before_days),
        "end": _date_for_loader(score.index.max(), after_days=after_days),
        "warn_stale": False,
    }
    if columns is not None:
        kwargs["columns"] = list(columns)
    try:
        loaded = adapter.get_matrix(field_name, **kwargs)
        if loaded.empty and name == "listed_date":
            static_kwargs: dict[str, Any] = {"warn_stale": False}
            if columns is not None:
                static_kwargs["columns"] = list(columns)
            loaded = adapter.get_matrix(field_name, **static_kwargs)
    except FileNotFoundError as exc:
        raise FileNotFoundError(_missing_matrix_hint(field_name, name)) from exc
    return _normalize_frame(loaded, name)


def _missing_matrix_hint(field_name: str, usage: str) -> str:
    if field_name.startswith("ricequant_"):
        source_hint = "请先走 /auto-data:ricequant 拉 raw, 再走 /auto-data:matrix 转 matrix"
    elif field_name.startswith("gild_"):
        source_hint = "请先走 /auto-data:gild 准备 raw/成分, 再走 /auto-data:matrix 转 matrix"
    else:
        source_hint = "请先走对应数据源 skill 准备 raw, 再走 /auto-data:matrix 转 matrix"
    return (
        f"score backtest 需要的 matrix {field_name!r} ({usage}) 不存在。"
        f"{source_hint}; quant_core 不直接拉 raw 或写 matrix。"
    )


def _normalize_benchmark_frame(
    params: FactorScoreBacktestParams,
    benchmark_close: pd.Series | pd.DataFrame | None,
    *,
    score: pd.DataFrame,
    data_loader: Any | None,
) -> pd.Series | None:
    if benchmark_close is None:
        if params.benchmark_field:
            raw = _load_matrix_field(
                params.benchmark_field,
                score,
                params,
                data_loader=data_loader,
                name="benchmark_close",
                columns=None,
            )
        else:
            return None
    elif isinstance(benchmark_close, pd.Series):
        series = benchmark_close.copy()
        series.index = pd.to_datetime(series.index)
        return series.sort_index().astype(float)
    else:
        raw = benchmark_close
    frame = _normalize_frame(raw, "benchmark_close")
    if frame.empty:
        return None
    if params.benchmark and params.benchmark in frame.columns:
        return frame[params.benchmark].astype(float)
    return frame.iloc[:, 0].astype(float)


def _listed_days_from_dates(
    listed_date: pd.DataFrame,
    index: pd.Index,
    columns: pd.Index,
) -> pd.DataFrame:
    out = pd.DataFrame(np.nan, index=index, columns=columns, dtype=float)
    if listed_date.empty:
        return out
    if len(listed_date.index) == 1:
        # Static OV listed-date matrices carry one snapshot row; broadcast it to
        # every evaluation date before computing age.
        base_dates = pd.to_datetime(listed_date.iloc[0].reindex(columns), errors="coerce")
        for dt in out.index:
            out.loc[dt] = (pd.Timestamp(dt) - base_dates).dt.days.astype(float)
        return out

    aligned = sparse_observation_asof_to_calendar(
        listed_date.reindex(columns=columns),
        index,
    )
    for dt in out.index:
        dates = pd.to_datetime(aligned.loc[dt], errors="coerce")
        out.loc[dt] = (pd.Timestamp(dt) - dates).dt.days.astype(float)
    return out


def _load_close_frame(
    params: FactorScoreBacktestParams,
    score: pd.DataFrame,
    *,
    close: pd.DataFrame | None,
    data_loader: Any | None,
) -> pd.DataFrame:
    close_provided = close is not None
    if close is not None:
        close_df = close
    elif not params.close_field:
        raise ValueError("close is required unless close_field is provided")
    elif data_loader is not None:
        close_df = data_loader(params.close_field)
    else:
        from quant_core.data.matrix import MatrixAdapter

        adapter = MatrixAdapter()
        start = _date_for_loader(score.index.min(), before_days=10)
        end = _date_for_loader(
            score.index.max(),
            after_days=max(30, params.main_rebalance_period() * 3 + params.entry_lag + 10),
        )
        close_df = adapter.get_matrix(
            params.close_field,
            start=start,
            end=end,
            columns=list(score.columns),
            warn_stale=False,
        )
    close_df = _normalize_frame(close_df, "close")
    if close_provided and not params.close_field and not params.adj_factor_field:
        return close_df
    calendar = _standard_calendar_index(
        [params.close_field, params.adj_factor_field],
        data_loader=data_loader,
        start=close_df.index.min(),
        end=close_df.index.max(),
        fallback_index=close_df.index,
    )
    close_df = close_df.reindex(calendar)
    if params.adj_factor_field and not close_provided:
        if data_loader is not None:
            adj = data_loader(params.adj_factor_field)
        else:
            from quant_core.data.matrix import MatrixAdapter

            adapter = MatrixAdapter()
            adj = adapter.get_matrix(
                params.adj_factor_field,
                start=_date_for_loader(score.index.min(), before_days=10),
                end=_date_for_loader(score.index.max(), after_days=max(30, params.main_rebalance_period() * 3)),
                columns=list(score.columns),
                warn_stale=False,
            )
        adj = _normalize_frame(adj, "adj_factor")
        adj = sparse_observation_asof_to_calendar(
            adj.reindex(columns=close_df.columns),
            close_df.index,
        )
        close_df = close_df.astype(float).multiply(adj.astype(float))
    return close_df


def _date_for_loader(value: Any, *, before_days: int = 0, after_days: int = 0) -> str:
    ts = pd.Timestamp(value)
    if before_days:
        ts = ts - pd.Timedelta(days=int(before_days))
    if after_days:
        ts = ts + pd.Timedelta(days=int(after_days))
    return ts.date().isoformat()


def _slice_window(
    score: pd.DataFrame,
    close: pd.DataFrame,
    start: str | None,
    end: str | None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    if start:
        start_ts = pd.Timestamp(start)
        score = score.loc[score.index >= start_ts]
        close = close.loc[close.index >= start_ts]
    if end:
        end_ts = pd.Timestamp(end)
        score = score.loc[score.index <= end_ts]
        close = close.loc[close.index <= end_ts]
    return score, close


def _bool_frame(
    frame: pd.DataFrame | None,
    index: pd.Index,
    columns: pd.Index,
    *,
    default: bool,
) -> pd.DataFrame:
    if frame is None:
        return pd.DataFrame(default, index=index, columns=columns, dtype=bool)
    aligned = frame.reindex(index=index, columns=columns)
    values = np.where(aligned.notna().to_numpy(), aligned.to_numpy(), default)
    return pd.DataFrame(values, index=index, columns=columns).astype(bool)


def _numeric_frame(
    frame: pd.DataFrame | None,
    index: pd.Index,
    columns: pd.Index,
) -> pd.DataFrame | None:
    if frame is None:
        return None
    return frame.reindex(index=index, columns=columns).astype(float)


def _build_eligibility_mask(
    score: pd.DataFrame,
    close: pd.DataFrame,
    *,
    params: FactorScoreBacktestParams,
    target_universe: pd.DataFrame | None,
    tradeable: pd.DataFrame | None,
    st: pd.DataFrame | None,
    suspended: pd.DataFrame | None,
    listed_days: pd.DataFrame | None,
) -> pd.DataFrame:
    index = close.index.union(score.index).sort_values()
    columns = score.columns
    mask = close.reindex(index=index, columns=columns).notna()
    if target_universe is not None:
        mask &= _bool_frame(target_universe, index, columns, default=False)
    if params.exclude_untradeable and tradeable is not None:
        mask &= _bool_frame(tradeable, index, columns, default=False)
    if params.exclude_st and st is not None:
        mask &= ~_bool_frame(st, index, columns, default=False)
    if params.exclude_suspended and suspended is not None:
        mask &= ~_bool_frame(suspended, index, columns, default=False)
    listed = _numeric_frame(listed_days, index, columns)
    if listed is not None and params.min_listing_days is not None:
        mask &= listed >= float(params.min_listing_days)
    return mask.astype(bool)


def _mask_like(frame: pd.DataFrame | None, index: pd.Index, columns: pd.Index, default: bool) -> pd.DataFrame:
    return _bool_frame(frame, index, columns, default=default)


def coverage_frame(
    score: pd.DataFrame,
    tradeable: pd.DataFrame,
    *,
    target_universe: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """Coverage over target universe plus optional full-market diagnostic."""

    tradeable_on_score = _mask_like(tradeable, score.index, score.columns, default=False)
    if target_universe is None:
        target_mask = pd.DataFrame(True, index=score.index, columns=score.columns, dtype=bool)
    else:
        target_mask = _mask_like(target_universe, score.index, score.columns, default=False)

    target_tradeable = tradeable_on_score & target_mask
    market_denom = tradeable_on_score.sum(axis=1).replace(0, np.nan)
    target_denom = target_tradeable.sum(axis=1).replace(0, np.nan)
    market_numer = (score.notna() & tradeable_on_score).sum(axis=1)
    target_numer = (score.notna() & target_tradeable).sum(axis=1)

    data = {
        "target_coverage": (target_numer / target_denom).fillna(0.0).clip(0, 1).astype("float64"),
    }
    if target_universe is not None:
        data["market_coverage"] = (market_numer / market_denom).fillna(0.0).clip(0, 1).astype("float64")
    return pd.DataFrame(data, index=score.index)


def factor_signal_date_sequences(score_dates, trade_dates, rebalance_period: int) -> list[pd.DatetimeIndex]:
    """Split dense daily scores into rebalance-period-spaced offset sequences."""

    return _signal_date_sequences(score_dates, trade_dates, period=int(rebalance_period), fuzzy=True)


def average_nav_frames(frames: list[pd.DataFrame]) -> pd.DataFrame:
    """Equal-weight NAV frames after forward-filling inactive sub-strategies."""

    return _average_nav_frames(frames)


def group_labels(row: pd.Series, groups: int) -> pd.Series:
    """Group valid cross-section values into 0-based quantile labels."""

    return _group_labels(row, int(groups))


def build_staggered_backtest(  # deprecated: replaced by rqalpha_group_backtest.run_factor_group_backtests
    score: pd.DataFrame,
    adj_close: pd.DataFrame,
    *,
    rebalance_period: int,
    groups: int,
    tradeable: pd.DataFrame,
    target_universe: pd.DataFrame | None = None,
) -> StaggeredBacktestResult:
    """Build N-offset daily NAVs for dense scores and N-day rebalance cadence."""

    common_cols = sorted(set(score.columns) & set(adj_close.columns))
    if not common_cols:
        raise ValueError("score and adjusted close have no common symbols")
    score = score.loc[:, common_cols].sort_index()
    adj_close = adj_close.loc[:, common_cols].sort_index()
    tradeable = _mask_like(tradeable, adj_close.index, pd.Index(common_cols), default=False)
    target_mask = _mask_like(target_universe, adj_close.index, pd.Index(common_cols), default=True)

    daily_returns = adj_close.pct_change(fill_method=None).replace([np.inf, -np.inf], np.nan)
    trade_dates = pd.DatetimeIndex(adj_close.index)
    score_dates = pd.DatetimeIndex(score.index[score.notna().any(axis=1)])
    score_dates = score_dates[(score_dates >= trade_dates.min()) & (score_dates <= trade_dates.max())]

    warnings: list[str] = []
    signal_sequences = factor_signal_date_sequences(score_dates, trade_dates, rebalance_period)
    if len(signal_sequences) > 1:
        warnings.append(
            f"日频 score 按 {len(signal_sequences)} 个起点构建 {int(rebalance_period)} 日调仓策略，并对净值等权平均"
        )
    if target_universe is not None:
        warnings.append("覆盖率按目标 universe 计算；全市场可交易覆盖率仅作外推诊断")

    def build_single_start(sequence: pd.DatetimeIndex) -> tuple[pd.DataFrame, pd.DataFrame] | None:
        long_parts: list[pd.Series] = []
        bench_parts: list[pd.Series] = []
        bottom_parts: list[pd.Series] = []
        group_parts: list[pd.DataFrame] = []

        for i, factor_date in enumerate(sequence):
            if factor_date not in score.index:
                continue
            row = score.loc[factor_date]
            entry_pos = int(trade_dates.searchsorted(factor_date, side="right"))
            if entry_pos + 1 >= len(trade_dates):
                continue
            entry_date = trade_dates[entry_pos]
            if factor_date not in tradeable.index or entry_date not in tradeable.index:
                continue
            eligible = tradeable.loc[factor_date].reindex(row.index).fillna(False)
            eligible &= tradeable.loc[entry_date].reindex(row.index).fillna(False)
            eligible &= target_mask.loc[factor_date].reindex(row.index).fillna(False)
            labels = group_labels(row.where(eligible), groups)
            if labels.empty:
                continue

            next_entry_pos = len(trade_dates) - 1
            if i + 1 < len(sequence):
                next_entry_pos = int(trade_dates.searchsorted(sequence[i + 1], side="right"))
            exit_pos = min(entry_pos + int(rebalance_period), next_entry_pos)
            if exit_pos <= entry_pos:
                continue
            period_index = trade_dates[entry_pos + 1 : exit_pos + 1]
            if len(period_index) == 0:
                continue

            period_ret = daily_returns.loc[period_index, labels.index]
            top_id = int(labels.max())
            bottom_id = int(labels.min())
            top_cols = labels.index[labels == top_id].tolist()
            bottom_cols = labels.index[labels == bottom_id].tolist()
            long_parts.append(period_ret[top_cols].mean(axis=1))
            bench_parts.append(period_ret.mean(axis=1))
            bottom_parts.append(period_ret[bottom_cols].mean(axis=1))

            gdf = pd.DataFrame(index=period_index)
            for g in range(groups):
                cols = labels.index[labels == g].tolist()
                gdf[g] = period_ret[cols].mean(axis=1) if cols else pd.NA
            group_parts.append(gdf)

        if not long_parts:
            return None

        def merge_series(parts: list[pd.Series]) -> pd.Series:
            merged = pd.concat(parts).sort_index()
            merged = merged[~merged.index.duplicated(keep="last")]
            daily_index = trade_dates[(trade_dates >= merged.index.min()) & (trade_dates <= merged.index.max())]
            return merged.reindex(daily_index).fillna(0.0)

        long_ret = merge_series(long_parts)
        bench_ret = merge_series(bench_parts)
        bottom_ret = merge_series(bottom_parts)
        group_ret = pd.concat(group_parts).sort_index()
        group_ret = group_ret[~group_ret.index.duplicated(keep="last")]
        group_ret = group_ret.reindex(long_ret.index).fillna(0.0)

        returns = pd.DataFrame(
            {
                "long": long_ret,
                "benchmark": bench_ret.reindex(long_ret.index).fillna(0.0),
                "excess": (long_ret - bench_ret.reindex(long_ret.index)).fillna(0.0),
                "long_short": (long_ret - bottom_ret.reindex(long_ret.index)).fillna(0.0),
            }
        )
        return returns, group_ret.reindex(index=returns.index)

    nav_frames: list[pd.DataFrame] = []
    group_nav_frames: list[pd.DataFrame] = []
    for sequence in signal_sequences:
        single = build_single_start(sequence)
        if single is None:
            continue
        single_returns, single_group_returns = single
        single_nav = pd.DataFrame(index=single_returns.index)
        single_nav["long_nav"] = (1.0 + single_returns["long"].fillna(0.0)).cumprod()
        single_nav["benchmark_nav"] = (1.0 + single_returns["benchmark"].fillna(0.0)).cumprod()
        single_nav["excess_nav"] = (1.0 + single_returns["excess"].fillna(0.0)).cumprod()
        single_nav["long_short_nav"] = (1.0 + single_returns["long_short"].fillna(0.0)).cumprod()
        nav_frames.append(single_nav)
        group_nav_frames.append((1.0 + single_group_returns.fillna(0.0)).cumprod())

    if not nav_frames:
        valid_pct = score.notna().any(axis=1).mean() * 100
        raise ValueError(
            "cannot build staggered factor returns: "
            f"valid score rows={valid_pct:.1f}%, signal_dates={len(score_dates)}, groups={groups}"
        )

    avg_nav = average_nav_frames(nav_frames)
    returns = pd.DataFrame(
        {
            "long": avg_nav["long_nav"].pct_change(fill_method=None).fillna(0.0),
            "benchmark": avg_nav["benchmark_nav"].pct_change(fill_method=None).fillna(0.0),
            "excess": avg_nav["excess_nav"].pct_change(fill_method=None).fillna(0.0),
            "long_short": avg_nav["long_short_nav"].pct_change(fill_method=None).fillna(0.0),
        },
        index=avg_nav.index,
    )
    avg_group_nav = average_nav_frames(group_nav_frames)
    group_ret = avg_group_nav.pct_change(fill_method=None).fillna(0.0).reindex(index=returns.index)
    coverage = coverage_frame(score, tradeable, target_universe=target_universe)
    return StaggeredBacktestResult(returns=returns, group_returns=group_ret, coverage=coverage, warnings=warnings)


def rank_ic_series(
    score: pd.DataFrame,
    adj_close: pd.DataFrame,
    *,
    rebalance_period: int,
    tradeable: pd.DataFrame | None = None,
    target_universe: pd.DataFrame | None = None,
    entry_lag: int = 1,
) -> pd.DataFrame:
    """RankIC series on score dates, filtered by target universe."""

    common_cols = sorted(set(score.columns) & set(adj_close.columns))
    score = score.loc[:, common_cols].sort_index()
    adj_close = adj_close.loc[:, common_cols].sort_index()
    tradeable_mask = _mask_like(tradeable, adj_close.index, pd.Index(common_cols), default=True)
    target_mask = _mask_like(target_universe, adj_close.index, pd.Index(common_cols), default=True)
    fwd = compute_forward_returns(adj_close, [rebalance_period], entry_lag=entry_lag)[rebalance_period]
    dates = pd.DatetimeIndex(score.index[score.notna().any(axis=1)])
    dates = dates[(dates >= adj_close.index.min()) & (dates <= adj_close.index.max())]
    values: list[float | None] = []
    for dt in dates:
        s = score.loc[dt]
        r = fwd.loc[dt] if dt in fwd.index else None
        if r is None:
            values.append(None)
            continue
        valid = s.notna() & r.notna()
        if dt in tradeable_mask.index:
            valid &= tradeable_mask.loc[dt]
            entry_pos = int(adj_close.index.searchsorted(dt, side="right"))
            if entry_pos < len(adj_close.index):
                valid &= tradeable_mask.loc[adj_close.index[entry_pos]]
        if dt in target_mask.index:
            valid &= target_mask.loc[dt]
        values.append(float(s[valid].corr(r[valid], method="spearman")) if valid.sum() >= 10 else None)
    return pd.DataFrame({f"ic_{rebalance_period}d": values}, index=dates)


def _preprocess_scores(
    score: pd.DataFrame,
    *,
    params: FactorScoreBacktestParams,
    industry: pd.DataFrame | None,
    size: pd.DataFrame | None,
    calendar: pd.Index | None = None,
    warnings: list[str],
) -> pd.DataFrame:
    rows: list[pd.Series] = []
    industry_aligned = None
    if params.neutralize_industry:
        if industry is None:
            warnings.append("neutralize_industry=True but no industry frame was supplied; skipped")
        else:
            align_index = pd.DatetimeIndex(calendar if calendar is not None else score.index)
            align_index = align_index.union(score.index).union(industry.index).sort_values()
            industry_aligned = sparse_observation_asof_to_calendar(
                industry.reindex(index=align_index, columns=score.columns).sort_index(),
                score.index,
            )
    size_aligned = None
    if params.neutralize_size:
        if size is None:
            warnings.append("neutralize_size=True but no size frame was supplied; skipped")
        else:
            size_aligned = size.reindex(index=score.index, columns=score.columns)

    for dt, row in score.iterrows():
        s = row.dropna().astype(float)
        if s.empty:
            rows.append(pd.Series(dtype=float, name=dt).reindex(score.columns))
            continue
        if params.winsorize_sigma is not None and len(s) >= 10:
            mu = s.mean()
            std = s.std(ddof=1)
            if std and not math.isnan(float(std)):
                sigma = float(params.winsorize_sigma)
                s = s.clip(mu - sigma * std, mu + sigma * std)
        ind_row = industry_aligned.loc[dt].reindex(s.index) if industry_aligned is not None else None
        size_row = size_aligned.loc[dt].reindex(s.index) if size_aligned is not None else None
        if (ind_row is not None or size_row is not None) and len(s) >= 30:
            s = _neutralize_cross_section(s, industry=ind_row, size=size_row)
        method = params.standardize or "none"
        if method != "none" and len(s) >= 2:
            if method == "rank_pct":
                s = s.rank(method="first", pct=True)
            elif method == "zscore":
                std = s.std(ddof=1)
                s = (s - s.mean()) / std if std and not math.isnan(float(std)) else s * 0.0
            elif method == "minmax":
                lo, hi = s.min(), s.max()
                s = (s - lo) / (hi - lo) if hi > lo else s * 0.0
        if str(params.direction).lower() in {"low", "ascending", "asc", "negative", "small"}:
            s = -s
        rows.append(s.reindex(score.columns).rename(dt))
    out = pd.DataFrame(rows)
    out.index = score.index
    out.columns = score.columns
    out.attrs.update(score.attrs)
    return out


def _neutralize_cross_section(
    series: pd.Series,
    *,
    industry: pd.Series | None = None,
    size: pd.Series | None = None,
) -> pd.Series:
    """Return cross-sectional residuals after industry dummy and/or log-size OLS."""

    common = pd.Index(series.dropna().index)
    ind = None
    log_size = None
    if industry is not None:
        ind = industry.reindex(common).dropna()
        common = common.intersection(ind.index)
    if size is not None:
        raw_size = pd.to_numeric(size.reindex(common), errors="coerce")
        log_size = np.log(raw_size.where(raw_size > 0)).replace([np.inf, -np.inf], np.nan).dropna()
        common = common.intersection(log_size.index)

    if len(common) < 30:
        return series

    y = series.reindex(common).astype(float)
    if ind is None and log_size is None:
        return series

    if ind is not None:
        groups = ind.reindex(common).astype(str)
        n_groups = int(groups.nunique(dropna=True))
    else:
        groups = pd.Series("__all__", index=common, dtype="object")
        n_groups = 1
    size_terms = 1 if log_size is not None else 0
    if len(y) <= n_groups + size_terms + 5:
        return series

    y_demeaned = y - y.groupby(groups).transform("mean")
    residual = y_demeaned
    if log_size is not None:
        z = log_size.reindex(common).astype(float)
        z_demeaned = z - z.groupby(groups).transform("mean")
        denom = float(np.dot(z_demeaned.to_numpy(dtype=float), z_demeaned.to_numpy(dtype=float)))
        if denom > 0 and not math.isnan(denom):
            beta = float(np.dot(z_demeaned.to_numpy(dtype=float), y_demeaned.to_numpy(dtype=float)) / denom)
            residual = y_demeaned - beta * z_demeaned
    return residual.rename(series.name)


def _signal_date_sequences(
    score_dates: pd.Index,
    trade_dates: pd.Index,
    *,
    period: int,
    fuzzy: bool,
) -> list[pd.DatetimeIndex]:
    dates = pd.DatetimeIndex(score_dates).drop_duplicates().sort_values()
    calendar = pd.DatetimeIndex(trade_dates).drop_duplicates().sort_values()
    dates = dates[(dates >= calendar.min()) & (dates <= calendar.max())]
    if len(dates) == 0:
        return []
    period = max(int(period), 1)
    if period <= 1 or len(dates) < 2:
        return [dates]
    positions = np.array([int(calendar.searchsorted(dt, side="left")) for dt in dates], dtype=float)
    gaps = np.diff(positions)
    dense_daily = len(gaps) > 0 and float(np.nanmedian(gaps)) <= 1.5
    if not dense_daily:
        return [dates]
    if not fuzzy:
        return [dates[::period]]
    n_offsets = min(period, len(dates))
    return [dates[offset::period] for offset in range(n_offsets) if len(dates[offset::period]) > 0]


def _group_labels(row: pd.Series, groups: int) -> pd.Series:
    valid = row.dropna()
    if len(valid) < groups:
        return pd.Series(dtype="float64")
    ranks = valid.rank(method="first")
    return pd.qcut(ranks, q=groups, labels=False, duplicates="drop").astype(int)


def _select_long_members(row: pd.Series, labels: pd.Series, method: str) -> pd.Index:
    method = str(method).lower()
    if method == "group_top":
        if labels.empty:
            return pd.Index([])
        return labels.index[labels == int(labels.max())]
    if method.startswith("top") and method[3:].isdigit():
        n = int(method[3:])
        valid = row.dropna().astype(float)
        if valid.empty:
            return pd.Index([])
        return valid.nlargest(max(n, 1), keep="first").index
    raise ValueError(f"unsupported long method: {method!r}")


def _select_short_members(row: pd.Series, labels: pd.Series, method: str) -> pd.Index:
    """与 `_select_long_members` **对称**的空头成员选取。

    2026-09-04 (用户: "多头和空头的逻辑应该是一致的"): 原实现的空头恒为最低分组
    (G01), 与多头定义脱钩 —— 选 `top30` 时多头 30 只、空头却是 ~N/20 只整组,
    两腿规模与集中度都不可比, 多空净值实际是 "30 只 vs 一整组" 的混合物。

    对称规则:
    - `group_top`  → 最低分组 (labels == min), 即原有行为, 向后兼容
    - `topN`       → 分数**最低**的 N 只 (nsmallest), 与多头的 nlargest 镜像
    """
    method = str(method).lower()
    if method == "group_top":
        if labels.empty:
            return pd.Index([])
        return labels.index[labels == int(labels.min())]
    if method.startswith("top") and method[3:].isdigit():
        n = int(method[3:])
        valid = row.dropna().astype(float)
        if valid.empty:
            return pd.Index([])
        return valid.nsmallest(max(n, 1), keep="first").index
    raise ValueError(f"unsupported short method: {method!r}")


def _long_method_membership_frames(
    score: pd.DataFrame,
    *,
    params: FactorScoreBacktestParams,
    tradeable: pd.DataFrame,
    target_universe: pd.DataFrame | None,
) -> dict[str, pd.DataFrame]:
    """Boolean score-date membership masks for each long definition."""

    methods = params.normalized_long_methods()
    out = {method: pd.DataFrame(False, index=score.index, columns=score.columns, dtype=bool) for method in methods}
    tradeable_mask = _mask_like(tradeable, score.index, score.columns, default=False)
    target_mask = _mask_like(target_universe, score.index, score.columns, default=True)
    for dt in score.index:
        eligible = tradeable_mask.loc[dt].reindex(score.columns).fillna(False)
        eligible &= target_mask.loc[dt].reindex(score.columns).fillna(False)
        row = score.loc[dt].where(eligible)
        labels = _group_labels(row, int(params.n_groups))
        for method in methods:
            members = _select_long_members(row, labels, method)
            if len(members):
                out[method].loc[dt, list(members)] = True
    return out


def _event_positions(
    signal_dates: pd.DatetimeIndex,
    calendar: pd.DatetimeIndex,
    *,
    rebalance_period: int,
    entry_lag: int,
    hold_until_next: bool = True,
) -> list[tuple[pd.Timestamp, int, int]]:
    raw: list[tuple[pd.Timestamp, int]] = []
    for dt in signal_dates:
        base_pos = int(calendar.searchsorted(pd.Timestamp(dt), side="left"))
        entry_pos = base_pos + max(int(entry_lag), 0)
        if 0 <= entry_pos < len(calendar):
            raw.append((pd.Timestamp(dt), entry_pos))
    positions: list[tuple[pd.Timestamp, int, int]] = []
    for i, (signal_dt, entry_pos) in enumerate(raw):
        if hold_until_next and i + 1 < len(raw):
            exit_pos = min(raw[i + 1][1], len(calendar) - 1)
        else:
            exit_pos = min(entry_pos + int(rebalance_period), len(calendar) - 1)
        if exit_pos > entry_pos:
            positions.append((signal_dt, entry_pos, exit_pos))
    return positions


def _window_buy_hold_returns(
    close: pd.DataFrame,
    members: pd.Index,
    *,
    entry_pos: int,
    exit_pos: int,
) -> pd.Series:
    window = close.iloc[entry_pos : exit_pos + 1].reindex(columns=members)
    if window.empty:
        return pd.Series(dtype=float)
    base = window.iloc[0].replace(0, np.nan)
    valid_members = base.dropna().index
    if len(valid_members) == 0:
        return pd.Series(0.0, index=window.index)
    rel = window[valid_members].divide(base[valid_members], axis=1)
    nav = _series_asof_to_index(rel.mean(axis=1, skipna=True), rel.index).fillna(1.0)
    return nav.pct_change(fill_method=None).fillna(0.0)


def _returns_from_relative_window(
    relative_nav: pd.DataFrame,
    members: pd.Index,
    index: pd.Index,
) -> pd.Series:
    valid_members = pd.Index(members).intersection(relative_nav.columns)
    if len(valid_members) == 0:
        return pd.Series(0.0, index=index)
    nav = _series_asof_to_index(
        relative_nav.loc[:, valid_members].mean(axis=1, skipna=True),
        relative_nav.index,
    ).fillna(1.0)
    return nav.pct_change(fill_method=None).fillna(0.0).reindex(index).fillna(0.0)


def _benchmark_window_returns(
    close: pd.DataFrame,
    benchmark_close: pd.Series | None,
    eligible: pd.Index,
    *,
    entry_pos: int,
    exit_pos: int,
) -> pd.Series:
    if benchmark_close is None:
        return _window_buy_hold_returns(close, eligible, entry_pos=entry_pos, exit_pos=exit_pos)
    calendar = close.index
    window_idx = calendar[entry_pos : exit_pos + 1]
    series = _series_asof_to_index(benchmark_close, calendar)
    window = series.iloc[entry_pos : exit_pos + 1]
    if window.empty or pd.isna(window.iloc[0]) or float(window.iloc[0]) == 0.0:
        return pd.Series(0.0, index=window_idx)
    return window.divide(window.iloc[0]).pct_change(fill_method=None).fillna(0.0).reindex(window_idx).fillna(0.0)


def _window_member_returns_np(
    close_values: np.ndarray,
    members: np.ndarray,
    *,
    entry_pos: int,
    exit_pos: int,
) -> np.ndarray:
    length = int(exit_pos) - int(entry_pos) + 1
    if length <= 0 or members.size == 0:
        return np.zeros(max(length, 0), dtype=float)
    window = close_values[entry_pos : exit_pos + 1, :][:, members]
    if window.size == 0:
        return np.zeros(length, dtype=float)
    base = window[0, :]
    valid = np.isfinite(base) & (base != 0)
    if not bool(valid.any()):
        return np.zeros(length, dtype=float)
    rel = window[:, valid] / base[valid]
    with np.errstate(invalid="ignore", divide="ignore"):
        nav = np.nanmean(rel, axis=1)
    nav = np.where(np.isfinite(nav), nav, 1.0)
    ret = np.zeros(length, dtype=float)
    if length > 1:
        prev = nav[:-1]
        cur = nav[1:]
        ok = np.isfinite(prev) & np.isfinite(cur) & (prev != 0)
        ret[1:][ok] = cur[ok] / prev[ok] - 1.0
    return np.where(np.isfinite(ret), ret, 0.0)


def _benchmark_window_returns_np(
    benchmark_values: np.ndarray | None,
    *,
    entry_pos: int,
    exit_pos: int,
) -> np.ndarray | None:
    if benchmark_values is None:
        return None
    length = int(exit_pos) - int(entry_pos) + 1
    if length <= 0:
        return np.zeros(max(length, 0), dtype=float)
    window = benchmark_values[entry_pos : exit_pos + 1]
    if window.size == 0 or not np.isfinite(window[0]) or float(window[0]) == 0.0:
        return np.zeros(length, dtype=float)
    nav = window / float(window[0])
    ret = np.zeros(length, dtype=float)
    if length > 1:
        prev = nav[:-1]
        cur = nav[1:]
        ok = np.isfinite(prev) & np.isfinite(cur) & (prev != 0)
        ret[1:][ok] = cur[ok] / prev[ok] - 1.0
    return np.where(np.isfinite(ret), ret, 0.0)


def _compute_single_start_daily_nav_fast(
    score: pd.DataFrame,
    close: pd.DataFrame,
    *,
    params: FactorScoreBacktestParams,
    tradeable: pd.DataFrame,
    target_universe: pd.DataFrame | None,
    benchmark_close: pd.Series | None,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame] | None:
    """NumPy implementation for the fixed-start standard backtest path."""

    calendar = pd.DatetimeIndex(close.index)
    columns = pd.Index(score.columns)
    close_values = close.reindex(columns=columns).to_numpy(dtype=float, copy=False)
    score_values = score.reindex(index=calendar, columns=columns).to_numpy(dtype=float, copy=False)
    tradeable_values = _mask_like(tradeable, calendar, columns, default=False).to_numpy(dtype=bool, copy=False)
    target_values = _bool_frame(target_universe, calendar, columns, default=True).to_numpy(dtype=bool, copy=False)
    benchmark_values = None
    if benchmark_close is not None:
        benchmark_values = _series_asof_to_index(benchmark_close, calendar).reindex(calendar).to_numpy(dtype=float)

    positions = _event_positions(
        pd.DatetimeIndex(score.index),
        calendar,
        rebalance_period=params.main_rebalance_period(),
        entry_lag=params.entry_lag,
        hold_until_next=True,
    )
    if not positions:
        return None

    long_methods = params.normalized_long_methods()
    n_groups = int(params.n_groups)
    group_cols = [f"G{i + 1}" for i in range(n_groups)]
    return_columns = ["benchmark_return", "bottom_return", "short_return"]
    for method in long_methods:
        return_columns.extend(
            [
                f"{method}_long_return",
                f"{method}_benchmark_return",
                f"{method}_relative_return",
                f"{method}_long_short_return",
            ]
        )
    return_columns.extend(["long_return", "long_relative_return", "long_short_return"])
    return_columns = list(dict.fromkeys(return_columns))
    ret_pos = {name: idx for idx, name in enumerate(return_columns)}
    returns_np = np.zeros((len(calendar), len(return_columns)), dtype=float)
    group_returns_np = np.zeros((len(calendar), n_groups), dtype=float)

    used_any = False
    for signal_dt, entry_pos, exit_pos in positions:
        signal_pos = int(calendar.searchsorted(pd.Timestamp(signal_dt), side="left"))
        if signal_pos >= len(calendar) or pd.Timestamp(calendar[signal_pos]) != pd.Timestamp(signal_dt):
            continue
        if entry_pos >= len(calendar) or exit_pos <= entry_pos:
            continue

        row = score_values[signal_pos, :]
        valid = np.isfinite(row)
        valid &= tradeable_values[signal_pos, :]
        valid &= tradeable_values[entry_pos, :]
        valid &= target_values[signal_pos, :]
        valid_idx = np.flatnonzero(valid)
        if valid_idx.size < n_groups:
            continue

        order = valid_idx[np.argsort(row[valid_idx], kind="mergesort")]
        n_valid = int(order.size)
        group_ids = np.floor(np.arange(n_valid, dtype=float) * n_groups / n_valid).astype(int)
        group_ids = np.minimum(group_ids, n_groups - 1)
        bottom_members = order[group_ids == int(group_ids.min())]
        top_members = order[group_ids == int(group_ids.max())]
        idx_slice = slice(entry_pos, exit_pos + 1)

        bottom_ret = _window_member_returns_np(
            close_values,
            bottom_members,
            entry_pos=entry_pos,
            exit_pos=exit_pos,
        )
        bench_ret = _benchmark_window_returns_np(
            benchmark_values,
            entry_pos=entry_pos,
            exit_pos=exit_pos,
        )
        if bench_ret is None:
            bench_ret = _window_member_returns_np(
                close_values,
                order,
                entry_pos=entry_pos,
                exit_pos=exit_pos,
            )
        returns_np[idx_slice, ret_pos["benchmark_return"]] = bench_ret
        returns_np[idx_slice, ret_pos["bottom_return"]] = bottom_ret
        returns_np[idx_slice, ret_pos["short_return"]] = -bottom_ret

        for method in long_methods:
            if method == "group_top":
                members = top_members
            elif method.startswith("top") and method[3:].isdigit():
                n_top = min(max(int(method[3:]), 1), n_valid)
                members = order[-n_top:]
            else:
                raise ValueError(f"unsupported long method: {method!r}")
            if members.size == 0:
                continue
            long_ret = _window_member_returns_np(
                close_values,
                members,
                entry_pos=entry_pos,
                exit_pos=exit_pos,
            )
            returns_np[idx_slice, ret_pos[f"{method}_long_return"]] = long_ret
            returns_np[idx_slice, ret_pos[f"{method}_benchmark_return"]] = bench_ret
            returns_np[idx_slice, ret_pos[f"{method}_relative_return"]] = long_ret - bench_ret
            returns_np[idx_slice, ret_pos[f"{method}_long_short_return"]] = long_ret - bottom_ret

        for group_id in range(n_groups):
            members = order[group_ids == group_id]
            if members.size == 0:
                continue
            group_returns_np[idx_slice, group_id] = _window_member_returns_np(
                close_values,
                members,
                entry_pos=entry_pos,
                exit_pos=exit_pos,
            )
        used_any = True

    if not used_any:
        return None
    nonzero = np.nansum(np.abs(returns_np), axis=1) > 0
    if not bool(nonzero.any()):
        return None
    start_idx = int(np.flatnonzero(nonzero)[0])
    end_idx = int(np.flatnonzero(nonzero)[-1])
    out_index = calendar[start_idx : end_idx + 1]
    returns = pd.DataFrame(
        returns_np[start_idx : end_idx + 1],
        index=out_index,
        columns=return_columns,
    ).fillna(0.0)
    group_returns = pd.DataFrame(
        group_returns_np[start_idx : end_idx + 1],
        index=out_index,
        columns=group_cols,
    ).fillna(0.0)

    legacy_method = "group_top" if "group_top" in long_methods else long_methods[0]
    returns["long_return"] = returns.get(f"{legacy_method}_long_return", pd.Series(0.0, index=returns.index))
    returns["long_relative_return"] = returns.get(
        f"{legacy_method}_relative_return",
        pd.Series(0.0, index=returns.index),
    )
    returns["long_short_return"] = returns.get(
        f"{legacy_method}_long_short_return",
        pd.Series(0.0, index=returns.index),
    )
    group_nav = (1.0 + group_returns).cumprod()
    nav = pd.DataFrame(index=returns.index)
    for method in long_methods:
        nav[f"{method}_long_nav"] = (1.0 + returns[f"{method}_long_return"]).cumprod()
        nav[f"{method}_benchmark_nav"] = (1.0 + returns[f"{method}_benchmark_return"]).cumprod()
        nav[f"{method}_relative_nav"] = (1.0 + returns[f"{method}_relative_return"]).cumprod()
        nav[f"{method}_long_short_nav"] = (1.0 + returns[f"{method}_long_short_return"]).cumprod()
    nav["long_nav"] = nav[f"{legacy_method}_long_nav"]
    nav["benchmark_nav"] = nav[f"{legacy_method}_benchmark_nav"]
    nav["long_relative_nav"] = nav[f"{legacy_method}_relative_nav"]
    nav["long_excess_nav"] = nav["long_relative_nav"]
    nav["short_nav"] = (1.0 + returns["short_return"]).cumprod()
    nav["long_short_nav"] = nav[f"{legacy_method}_long_short_nav"]
    return nav, returns, group_nav


def _compute_single_start_daily_nav(
    score: pd.DataFrame,
    close: pd.DataFrame,
    *,
    params: FactorScoreBacktestParams,
    tradeable: pd.DataFrame,
    target_universe: pd.DataFrame | None,
    benchmark_close: pd.Series | None,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame] | None:
    if not bool(params.fuzzy_rebalance_start):
        return _compute_single_start_daily_nav_fast(
            score,
            close,
            params=params,
            tradeable=tradeable,
            target_universe=target_universe,
            benchmark_close=benchmark_close,
        )

    calendar = pd.DatetimeIndex(close.index)
    long_methods = params.normalized_long_methods()
    positions = _event_positions(
        pd.DatetimeIndex(score.index),
        calendar,
        rebalance_period=params.main_rebalance_period(),
        entry_lag=params.entry_lag,
        hold_until_next=True,
    )
    if not positions:
        return None
    group_cols = [f"G{i + 1}" for i in range(int(params.n_groups))]
    group_returns = pd.DataFrame(0.0, index=calendar, columns=group_cols)
    return_columns = ["benchmark_return", "bottom_return", "short_return"]
    for method in long_methods:
        return_columns.extend(
            [
                f"{method}_long_return",
                f"{method}_benchmark_return",
                f"{method}_relative_return",
                f"{method}_long_short_return",
            ]
        )
    return_columns.extend(["long_return", "long_relative_return", "long_short_return"])
    returns = pd.DataFrame(0.0, index=calendar, columns=list(dict.fromkeys(return_columns)))
    target_mask = _bool_frame(target_universe, close.index, close.columns, default=True)
    used_any = False
    for signal_dt, entry_pos, exit_pos in positions:
        if signal_dt not in score.index:
            continue
        row = score.loc[signal_dt]
        signal_eligible = (
            tradeable.loc[signal_dt].reindex(row.index).fillna(False)
            if signal_dt in tradeable.index
            else pd.Series(False, index=row.index)
        )
        entry_dt = calendar[entry_pos]
        entry_eligible = tradeable.loc[entry_dt].reindex(row.index).fillna(False)
        universe_eligible = (
            target_mask.loc[signal_dt].reindex(row.index).fillna(False)
            if signal_dt in target_mask.index
            else pd.Series(True, index=row.index)
        )
        eligible = signal_eligible & entry_eligible & universe_eligible
        labels = _group_labels(row.where(eligible), int(params.n_groups))
        if labels.empty:
            continue
        window_idx = calendar[entry_pos : exit_pos + 1]
        if len(window_idx) < 2:
            continue
        bottom_label = int(labels.min())
        bottom_members = labels.index[labels == bottom_label]
        all_members = labels.index
        window = close.iloc[entry_pos : exit_pos + 1].reindex(columns=all_members)
        if window.empty:
            continue
        base = window.iloc[0].replace(0, np.nan)
        valid_members = base.dropna().index
        if len(valid_members) == 0:
            continue
        relative_nav = window.loc[:, valid_members].divide(base.loc[valid_members], axis=1)
        bottom_ret = _returns_from_relative_window(relative_nav, bottom_members, window_idx)
        if benchmark_close is None:
            bench_ret = _returns_from_relative_window(relative_nav, pd.Index(all_members), window_idx)
        else:
            bench_ret = (
                _benchmark_window_returns(
                    close,
                    benchmark_close,
                    pd.Index(all_members),
                    entry_pos=entry_pos,
                    exit_pos=exit_pos,
                )
                .reindex(window_idx)
                .fillna(0.0)
            )
        for method in long_methods:
            members = _select_long_members(row.where(eligible), labels, method)
            if len(members) == 0:
                continue
            long_ret = _returns_from_relative_window(relative_nav, pd.Index(members), window_idx)
            returns.loc[window_idx, f"{method}_long_return"] = long_ret
            returns.loc[window_idx, f"{method}_benchmark_return"] = bench_ret
            returns.loc[window_idx, f"{method}_relative_return"] = long_ret - bench_ret
            returns.loc[window_idx, f"{method}_long_short_return"] = long_ret - bottom_ret
        returns.loc[window_idx, "benchmark_return"] = bench_ret
        returns.loc[window_idx, "bottom_return"] = bottom_ret
        returns.loc[window_idx, "short_return"] = -bottom_ret
        for g in range(int(params.n_groups)):
            members = labels.index[labels == g]
            if len(members) == 0:
                continue
            group_returns.loc[window_idx, f"G{g + 1}"] = _returns_from_relative_window(
                relative_nav,
                pd.Index(members),
                window_idx,
            )
        used_any = True
    if not used_any:
        return None
    nonzero = returns.abs().sum(axis=1) > 0
    if not bool(nonzero.any()):
        return None
    start_idx = nonzero[nonzero].index.min()
    end_idx = nonzero[nonzero].index.max()
    returns = returns.loc[start_idx:end_idx].fillna(0.0)
    group_returns = group_returns.loc[start_idx:end_idx].fillna(0.0)
    legacy_method = "group_top" if "group_top" in long_methods else long_methods[0]
    returns["long_return"] = returns.get(f"{legacy_method}_long_return", pd.Series(0.0, index=returns.index))
    returns["long_relative_return"] = returns.get(
        f"{legacy_method}_relative_return",
        pd.Series(0.0, index=returns.index),
    )
    returns["long_short_return"] = returns.get(
        f"{legacy_method}_long_short_return",
        pd.Series(0.0, index=returns.index),
    )
    group_nav = (1.0 + group_returns).cumprod()
    nav = pd.DataFrame(index=returns.index)
    for method in long_methods:
        nav[f"{method}_long_nav"] = (1.0 + returns[f"{method}_long_return"]).cumprod()
        nav[f"{method}_benchmark_nav"] = (1.0 + returns[f"{method}_benchmark_return"]).cumprod()
        nav[f"{method}_relative_nav"] = (1.0 + returns[f"{method}_relative_return"]).cumprod()
        nav[f"{method}_long_short_nav"] = (1.0 + returns[f"{method}_long_short_return"]).cumprod()
    nav["long_nav"] = nav[f"{legacy_method}_long_nav"]
    nav["benchmark_nav"] = nav[f"{legacy_method}_benchmark_nav"]
    nav["long_relative_nav"] = nav[f"{legacy_method}_relative_nav"]
    nav["long_excess_nav"] = nav["long_relative_nav"]
    nav["short_nav"] = (1.0 + returns["short_return"]).cumprod()
    nav["long_short_nav"] = nav[f"{legacy_method}_long_short_nav"]
    return nav, returns, group_nav


def _average_nav_frames(frames: list[pd.DataFrame]) -> pd.DataFrame:
    if not frames:
        return pd.DataFrame()
    union = frames[0].index
    for frame in frames[1:]:
        union = union.union(frame.index)
    union = pd.DatetimeIndex(union).sort_values()
    aligned = [sparse_observation_asof_to_calendar(frame, union).fillna(1.0) for frame in frames]
    return sum(aligned) / len(aligned)


def _build_daily_staggered_nav(  # deprecated: replaced by rqalpha_group_backtest.run_factor_group_backtests
    score: pd.DataFrame,
    close: pd.DataFrame,
    *,
    params: FactorScoreBacktestParams,
    tradeable: pd.DataFrame,
    target_universe: pd.DataFrame | None,
    benchmark_close: pd.Series | None,
) -> dict[str, Any]:
    signal_dates = pd.DatetimeIndex(score.index[score.notna().any(axis=1)])
    sequences = _signal_date_sequences(
        signal_dates,
        close.index,
        period=params.main_rebalance_period(),
        fuzzy=params.fuzzy_rebalance_start,
    )
    sequence_items = [(idx, seq) for idx, seq in enumerate(sequences)]
    allow_fixed_offset_fallback = (
        not params.fuzzy_rebalance_start and len(sequences) == 1 and params.main_rebalance_period() > 1
    )
    if allow_fixed_offset_fallback:
        all_offsets = _signal_date_sequences(
            signal_dates,
            close.index,
            period=params.main_rebalance_period(),
            fuzzy=True,
        )
        primary = sequences[0]
        for offset, sequence in enumerate(all_offsets):
            if not sequence.equals(primary):
                sequence_items.append((offset, sequence))
    warnings: list[str] = []
    if params.fuzzy_rebalance_start and len(sequences) > 1:
        warnings.append(
            f"daily score split into {len(sequences)} staggered start offsets for {params.main_rebalance_period()}d rebalance"
        )
    nav_frames: list[pd.DataFrame] = []
    return_frames: list[pd.DataFrame] = []
    group_frames: list[pd.DataFrame] = []
    offset_frames: list[pd.DataFrame] = []
    for offset, sequence in sequence_items:
        single = _compute_single_start_daily_nav(
            score.reindex(sequence),
            close,
            params=params,
            tradeable=tradeable,
            target_universe=target_universe,
            benchmark_close=benchmark_close,
        )
        if single is None:
            continue
        nav, returns, group_nav = single
        nav_frames.append(nav)
        return_frames.append(returns)
        group_frames.append(group_nav)
        offset_frames.append(
            nav[["long_nav", "long_relative_nav"]].rename(
                columns={
                    "long_nav": f"offset_{offset}_long_nav",
                    "long_relative_nav": f"offset_{offset}_long_relative_nav",
                }
            )
        )
        if allow_fixed_offset_fallback:
            if offset != 0:
                warnings.append(f"fixed rebalance offset 0 had no valid window; used first valid offset {offset}")
            break
    if not nav_frames:
        raise ValueError("cannot build score backtest nav: no valid rebalance window")
    long_nav = _average_nav_frames(nav_frames)
    group_nav = _average_nav_frames(group_frames)
    returns = pd.DataFrame(index=long_nav.index)
    for col in long_nav.columns:
        if str(col).endswith("_nav"):
            ret_name = str(col).replace("_nav", "_return")
            returns[ret_name] = long_nav[col].pct_change(fill_method=None).fillna(0.0)
    if "long_short_return" not in returns and "long_short_nav" in long_nav:
        returns["long_short_return"] = long_nav["long_short_nav"].pct_change(fill_method=None).fillna(0.0)
    long_short_cols = [col for col in returns.columns if str(col).endswith("long_short_return")]
    start_offset = pd.concat(offset_frames, axis=1).sort_index() if offset_frames else pd.DataFrame()
    return {
        "long_nav": long_nav,
        "long_short_returns": returns[long_short_cols].copy()
        if long_short_cols
        else pd.DataFrame(index=long_nav.index),
        "group_nav": group_nav,
        "start_offset_long_nav": start_offset,
        "warnings": warnings,
    }


def _compute_ic_frame(
    score: pd.DataFrame,
    close: pd.DataFrame,
    *,
    rebalance_periods: tuple[int, ...],
    entry_lag: int,
    tradeable: pd.DataFrame,
    target_universe: pd.DataFrame | None,
) -> pd.DataFrame:
    frames: list[pd.DataFrame] = []
    for period in rebalance_periods:
        ic = rank_ic_series(
            score,
            close,
            rebalance_period=int(period),
            tradeable=tradeable,
            target_universe=target_universe,
            entry_lag=entry_lag,
        )
        if not ic.empty:
            frames.append(ic)
    if not frames:
        return pd.DataFrame()
    return pd.concat(frames, axis=1).sort_index()


def _drawdown_frame(nav: pd.DataFrame) -> pd.DataFrame:
    out = pd.DataFrame(index=nav.index)
    for src in nav.columns:
        if str(src).endswith("_nav"):
            dst = str(src).replace("_nav", "_drawdown")
            out[dst] = nav[src] / nav[src].cummax() - 1.0
    return out


def _annualized_return(nav: pd.Series) -> float:
    nav = nav.dropna()
    if len(nav) < 2 or nav.iloc[0] == 0:
        return float("nan")
    total = float(nav.iloc[-1] / nav.iloc[0] - 1.0)
    if total <= -1.0:
        return float("nan")
    periods = max(len(nav) - 1, 1)
    return (1.0 + total) ** (252.0 / periods) - 1.0


def _max_drawdown(nav: pd.Series) -> float:
    nav = nav.dropna()
    if nav.empty:
        return float("nan")
    return float((nav / nav.cummax() - 1.0).min())


def _sharpe(returns: pd.Series) -> float:
    ret = returns.dropna()
    std = ret.std(ddof=1)
    if ret.empty or not std or math.isnan(float(std)):
        return float("nan")
    return float(ret.mean() / std * math.sqrt(252.0))


def _ic_stats(ic_series: pd.DataFrame, rebalance_period: int) -> tuple[float, float]:
    if ic_series.empty:
        return float("nan"), float("nan")
    col = f"ic_{int(rebalance_period)}d"
    if col not in ic_series:
        col = ic_series.columns[0]
    s = ic_series[col].dropna()
    if s.empty:
        return float("nan"), float("nan")
    mean = float(s.mean())
    std = float(s.std(ddof=1))
    icir = (
        mean / std * math.sqrt(252.0 / max(int(rebalance_period), 1)) if std and not math.isnan(std) else float("nan")
    )
    return mean, icir


def _group_summary_frame(group_nav: pd.DataFrame) -> pd.DataFrame:
    if group_nav.empty:
        return pd.DataFrame(columns=["group", "final_nav", "cumulative_return", "annualized_return"])
    rows: list[dict[str, Any]] = []
    for idx, col in enumerate(group_nav.columns):
        nav = group_nav[col].dropna().astype(float)
        rows.append(
            {
                "group": str(col) if str(col).startswith("G") else f"G{idx + 1}",
                "final_nav": float(nav.iloc[-1]) if len(nav) else float("nan"),
                "cumulative_return": (
                    float(nav.iloc[-1] / nav.iloc[0] - 1.0)
                    if len(nav) >= 2 and float(nav.iloc[0]) != 0.0
                    else float("nan")
                ),
                "annualized_return": _annualized_return(nav),
            }
        )
    return pd.DataFrame(rows)


def _long_method_summary_frame(
    long_nav: pd.DataFrame,
    long_short_returns: pd.DataFrame,
    coverage: pd.DataFrame,
    *,
    params: FactorScoreBacktestParams,
) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    coverage_mean = float(coverage.iloc[:, 0].mean()) if not coverage.empty else float("nan")
    for method in params.normalized_long_methods():
        nav_col = f"{method}_long_nav"
        rel_col = f"{method}_relative_nav"
        ls_col = f"{method}_long_short_return"
        nav = long_nav.get(nav_col, pd.Series(dtype=float)).dropna()
        rel = long_nav.get(rel_col, pd.Series(dtype=float)).dropna()
        ret = nav.pct_change(fill_method=None).fillna(0.0)
        mdd = _max_drawdown(nav)
        ann = _annualized_return(nav)
        rows.append(
            {
                "long_method": method,
                "cumulative_return": (
                    float(nav.iloc[-1] / nav.iloc[0] - 1.0)
                    if len(nav) >= 2 and float(nav.iloc[0]) != 0.0
                    else float("nan")
                ),
                "relative_return": (
                    float(rel.iloc[-1] / rel.iloc[0] - 1.0)
                    if len(rel) >= 2 and float(rel.iloc[0]) != 0.0
                    else float("nan")
                ),
                "annualized_return": ann,
                "max_drawdown": mdd,
                "volatility": float(ret.dropna().std(ddof=1) * math.sqrt(252.0))
                if len(ret.dropna()) >= 2
                else float("nan"),
                "sharpe": _sharpe(ret),
                "calmar": ann / abs(mdd) if mdd and not math.isnan(mdd) and abs(mdd) > 1e-12 else float("nan"),
                "long_short_cumulative_return": (
                    float((1.0 + long_short_returns[ls_col].fillna(0.0)).cumprod().iloc[-1] - 1.0)
                    if ls_col in long_short_returns and len(long_short_returns[ls_col])
                    else float("nan")
                ),
                "coverage": coverage_mean,
                "rebalance_period": int(params.main_rebalance_period()),
            }
        )
    return pd.DataFrame(rows)


def _summary_frame(
    long_nav: pd.DataFrame,
    long_short_returns: pd.DataFrame,
    ic_series: pd.DataFrame,
    coverage: pd.DataFrame,
    *,
    rebalance_period: int,
) -> pd.DataFrame:
    long = long_nav.get("long_nav", pd.Series(dtype=float)).dropna()
    rel = long_nav.get("long_relative_nav", pd.Series(dtype=float)).dropna()
    ls_ret = long_short_returns.get("long_short_return", pd.Series(dtype=float))
    ic_mean, icir = _ic_stats(ic_series, rebalance_period)
    long_total = float(long.iloc[-1] / long.iloc[0] - 1.0) if len(long) >= 2 and long.iloc[0] else float("nan")
    rel_total = float(rel.iloc[-1] / rel.iloc[0] - 1.0) if len(rel) >= 2 and rel.iloc[0] else float("nan")
    long_ann = _annualized_return(long)
    rel_ann = _annualized_return(rel)
    mdd = _max_drawdown(long)
    rel_mdd = _max_drawdown(rel)
    row = {
        "long_cumulative_return": long_total,
        "long_relative_return": rel_total,
        "long_annualized_return": long_ann,
        "long_relative_annualized_return": rel_ann,
        "max_drawdown": mdd,
        "relative_max_drawdown": rel_mdd,
        "sharpe": _sharpe(long.pct_change(fill_method=None).fillna(0.0)),
        "calmar": long_ann / abs(mdd) if mdd and not math.isnan(mdd) and abs(mdd) > 1e-12 else float("nan"),
        "long_short_cumulative_return": (
            float((1.0 + ls_ret.fillna(0.0)).cumprod().iloc[-1] - 1.0) if len(ls_ret) else float("nan")
        ),
        "ic": ic_mean,
        "icir": icir,
        "coverage": float(coverage.iloc[:, 0].mean()) if not coverage.empty else float("nan"),
        "n_periods": int(len(long_nav)),
        "rebalance_period": int(rebalance_period),
    }
    return pd.DataFrame([row])


def _summary_by_year_frame(
    long_nav: pd.DataFrame,
    ic_series: pd.DataFrame,
    coverage: pd.DataFrame,
    *,
    rebalance_period: int,
) -> pd.DataFrame:
    if long_nav.empty:
        return pd.DataFrame()
    rows: list[dict[str, Any]] = []
    long = long_nav.get("long_nav")
    rel = long_nav.get("long_relative_nav")
    for year, idx in pd.Series(long_nav.index, index=long_nav.index).groupby(long_nav.index.year):
        year_idx = pd.DatetimeIndex(idx.index)
        long_y = long.reindex(year_idx).dropna() if long is not None else pd.Series(dtype=float)
        rel_y = rel.reindex(year_idx).dropna() if rel is not None else pd.Series(dtype=float)
        ic_y = ic_series.loc[ic_series.index.year == int(year)] if not ic_series.empty else pd.DataFrame()
        cov_y = coverage.loc[coverage.index.year == int(year)] if not coverage.empty else pd.DataFrame()
        ic_mean, icir = _ic_stats(ic_y, rebalance_period)
        rows.append(
            {
                "year": int(year),
                "long_cumulative_return": (
                    float(long_y.iloc[-1] / long_y.iloc[0] - 1.0)
                    if len(long_y) >= 2 and long_y.iloc[0]
                    else float("nan")
                ),
                "long_relative_return": (
                    float(rel_y.iloc[-1] / rel_y.iloc[0] - 1.0) if len(rel_y) >= 2 and rel_y.iloc[0] else float("nan")
                ),
                "max_drawdown": _max_drawdown(long_y),
                "relative_max_drawdown": _max_drawdown(rel_y),
                "sharpe": _sharpe(long_y.pct_change(fill_method=None).fillna(0.0)),
                "ic": ic_mean,
                "icir": icir,
                "coverage": float(cov_y.iloc[:, 0].mean()) if not cov_y.empty else float("nan"),
                "n_periods": int(len(long_y)),
            }
        )
    return pd.DataFrame(rows)


def _barra_correlation(
    score: pd.DataFrame,
    barra_factors: dict[str, pd.DataFrame],
    *,
    memberships: dict[str, pd.DataFrame] | None = None,
) -> pd.DataFrame:
    if not barra_factors:
        return pd.DataFrame(index=score.index)
    score_values = score.to_numpy(dtype=float, copy=False)
    score_valid = np.isfinite(score_values)
    factor_names = tuple(barra_factors.keys())
    aligned_values = {
        name: exposure.reindex(index=score.index, columns=score.columns).to_numpy(dtype=float, copy=False)
        for name, exposure in barra_factors.items()
    }
    membership_arrays = [
        (
            method,
            membership.reindex(index=score.index, columns=score.columns).fillna(False).to_numpy(dtype=bool, copy=False)
            if membership is not None
            else None,
        )
        for method, membership in (list((memberships or {}).items()) or [("", None)])
    ]
    output_columns: dict[str, list[float]] = {}
    for name in factor_names:
        x_values = aligned_values[name]
        x_valid = np.isfinite(x_values)
        for method, membership_array in membership_arrays:
            vals: list[float] = []
            for row_idx in range(len(score.index)):
                valid = score_valid[row_idx] & x_valid[row_idx]
                if membership_array is not None:
                    valid &= membership_array[row_idx]
                n_obs = int(valid.sum())
                if n_obs >= 3:
                    y = score_values[row_idx, valid]
                    x = x_values[row_idx, valid]
                    y_std = float(np.std(y, ddof=1))
                    x_std = float(np.std(x, ddof=1))
                    if y_std > 0 and x_std > 0 and not (math.isnan(y_std) or math.isnan(x_std)):
                        vals.append(float(np.corrcoef(y, x)[0, 1]))
                        continue
                vals.append(float("nan"))
            col = f"{method}__{name}" if method else str(name)
            output_columns[col] = vals
    return pd.DataFrame(output_columns, index=score.index)


def _barra_regression(
    score: pd.DataFrame,
    barra_factors: dict[str, pd.DataFrame],
    *,
    memberships: dict[str, pd.DataFrame] | None = None,
) -> pd.DataFrame:
    """Daily cross-sectional standardized OLS: z(score) ~ z(Barra exposures)."""

    if not barra_factors:
        return pd.DataFrame(index=score.index)
    factor_names = tuple(barra_factors.keys())
    score_values = score.to_numpy(dtype=float, copy=False)
    factor_values = {
        name: exposure.reindex(index=score.index, columns=score.columns).to_numpy(dtype=float, copy=False)
        for name, exposure in barra_factors.items()
    }
    base_valid = np.isfinite(score_values)
    for values in factor_values.values():
        base_valid &= np.isfinite(values)
    membership_arrays = [
        (
            method,
            membership.reindex(index=score.index, columns=score.columns).fillna(False).to_numpy(dtype=bool, copy=False)
            if membership is not None
            else None,
        )
        for method, membership in (list((memberships or {}).items()) or [("", None)])
    ]
    output_columns: dict[str, list[float]] = {}
    for method, membership_array in membership_arrays:
        prefix = f"{method}__" if method else ""
        betas: dict[str, list[float]] = {name: [] for name in factor_names}
        intercepts: list[float] = []
        r2s: list[float] = []
        adj_r2s: list[float] = []
        n_obs_values: list[float] = []
        for row_idx in range(len(score.index)):
            valid = base_valid[row_idx].copy()
            if membership_array is not None:
                valid &= membership_array[row_idx]
            n_obs = int(valid.sum())
            n_obs_values.append(float(n_obs))
            row_betas = {name: float("nan") for name in factor_names}
            intercept = float("nan")
            r2 = float("nan")
            adj_r2 = float("nan")
            if n_obs >= len(factor_names) + 2:
                y_values = score_values[row_idx, valid]
                y_std = float(np.std(y_values, ddof=1))
                if y_std > 0 and not math.isnan(y_std):
                    y_reg = (y_values - float(np.mean(y_values))) / y_std
                    x_columns: list[np.ndarray] = []
                    active_names: list[str] = []
                    for name in factor_names:
                        x_values = factor_values[name][row_idx, valid]
                        x_std = float(np.std(x_values, ddof=1))
                        if x_std > 0 and not math.isnan(x_std):
                            x_columns.append((x_values - float(np.mean(x_values))) / x_std)
                            active_names.append(name)
                    if x_columns and n_obs >= len(x_columns) + 2:
                        design = np.column_stack([np.ones(n_obs), *x_columns])
                        coef, *_ = np.linalg.lstsq(design, y_reg, rcond=None)
                        pred = design @ coef
                        resid = y_reg - pred
                        ss_res = float(np.dot(resid, resid))
                        y_centered = y_reg - float(np.mean(y_reg))
                        ss_tot = float(np.dot(y_centered, y_centered))
                        intercept = float(coef[0])
                        if ss_tot > 1e-12:
                            r2 = 1.0 - ss_res / ss_tot
                            denom = n_obs - len(active_names) - 1
                            if denom > 0:
                                adj_r2 = 1.0 - (1.0 - r2) * (n_obs - 1) / denom
                        for name, beta in zip(active_names, coef[1:], strict=True):
                            row_betas[name] = float(beta)
            for name in factor_names:
                betas[name].append(row_betas[name])
            intercepts.append(intercept)
            r2s.append(r2)
            adj_r2s.append(adj_r2)
        for name in factor_names:
            output_columns[f"{prefix}beta__{name}"] = betas[name]
        output_columns[f"{prefix}intercept"] = intercepts
        output_columns[f"{prefix}r2"] = r2s
        output_columns[f"{prefix}adj_r2"] = adj_r2s
        output_columns[f"{prefix}n_obs"] = n_obs_values
    return pd.DataFrame(output_columns, index=score.index)


def _label_window_dates(index: pd.DatetimeIndex, pos: int, horizon: str) -> pd.DatetimeIndex:
    current = pd.Timestamp(index[pos])
    if horizon == "ytd":
        start = pd.Timestamp(year=current.year, month=1, day=1)
        return index[(index >= start) & (index <= current)]
    window = LABEL_WINDOW_TRADING_DAYS[horizon]
    start_pos = max(0, pos - int(window) + 1)
    return index[start_pos : pos + 1]


def _period_label_frame(
    long_nav: pd.DataFrame,
    barra_corr: pd.DataFrame,
    barra_regression: pd.DataFrame,
    *,
    params: FactorScoreBacktestParams,
) -> pd.DataFrame:
    if long_nav.empty:
        return pd.DataFrame()
    dates = pd.DatetimeIndex(long_nav.index)
    returns = pd.DataFrame(index=dates)
    for col in long_nav.columns:
        if str(col).endswith("_nav"):
            returns[str(col).replace("_nav", "_return")] = long_nav[col].pct_change(fill_method=None).fillna(0.0)
    rows: list[dict[str, Any]] = []
    for pos, dt in enumerate(dates):
        for method in params.normalized_long_methods():
            nav_col = f"{method}_long_nav"
            rel_ret_col = f"{method}_relative_return"
            long_ret_col = f"{method}_long_return"
            if nav_col not in long_nav:
                continue
            for horizon in params.normalized_label_windows():
                win_idx = _label_window_dates(dates, pos, horizon)
                nav = long_nav.loc[win_idx, nav_col].dropna()
                ret = returns.loc[win_idx, long_ret_col].dropna() if long_ret_col in returns else pd.Series(dtype=float)
                rel_ret = (
                    returns.loc[win_idx, rel_ret_col].dropna() if rel_ret_col in returns else pd.Series(dtype=float)
                )
                mdd = _max_drawdown(nav)
                ann = _annualized_return(nav)
                row: dict[str, Any] = {
                    "date": pd.Timestamp(dt),
                    "long_method": method,
                    "horizon": horizon,
                    "cumulative_return": (
                        float(nav.iloc[-1] / nav.iloc[0] - 1.0)
                        if len(nav) >= 2 and float(nav.iloc[0]) != 0.0
                        else float("nan")
                    ),
                    "relative_return": (
                        float((1.0 + rel_ret.fillna(0.0)).prod() - 1.0) if len(rel_ret) else float("nan")
                    ),
                    "max_drawdown": mdd,
                    "volatility": float(ret.std(ddof=1) * math.sqrt(252.0)) if len(ret) >= 2 else float("nan"),
                    "sharpe": _sharpe(ret),
                    "calmar": ann / abs(mdd) if mdd and not math.isnan(mdd) and abs(mdd) > 1e-12 else float("nan"),
                    "rebalance_period": int(params.main_rebalance_period()),
                }
                if not barra_corr.empty:
                    bidx = pd.DatetimeIndex(barra_corr.index)
                    bmask = (bidx >= win_idx.min()) & (bidx <= win_idx.max()) if len(win_idx) else []
                    bsub = barra_corr.loc[bmask] if len(win_idx) else pd.DataFrame()
                    prefix = f"{method}__"
                    for col in bsub.columns:
                        col_str = str(col)
                        if col_str.startswith(prefix):
                            row[f"barra_corr_{col_str[len(prefix) :]}"] = float(bsub[col].mean(skipna=True))
                if not barra_regression.empty:
                    ridx = pd.DatetimeIndex(barra_regression.index)
                    rmask = (ridx >= win_idx.min()) & (ridx <= win_idx.max()) if len(win_idx) else []
                    rsub = barra_regression.loc[rmask] if len(win_idx) else pd.DataFrame()
                    prefix = f"{method}__"
                    for col in rsub.columns:
                        col_str = str(col)
                        if not col_str.startswith(prefix):
                            continue
                        metric = col_str[len(prefix) :]
                        if metric.startswith("beta__"):
                            row[f"barra_beta_{metric[len('beta__') :]}"] = float(rsub[col].mean(skipna=True))
                        elif metric in {"r2", "adj_r2", "n_obs"}:
                            row[f"barra_reg_{metric}"] = float(rsub[col].mean(skipna=True))
                rows.append(row)
    if not rows:
        return pd.DataFrame()
    out = pd.DataFrame(rows)
    return out.set_index(["date", "long_method", "horizon"]).sort_index()


def _autocorrelation(score: pd.DataFrame, lags: Iterable[int]) -> pd.DataFrame:
    out = pd.DataFrame(index=score.index)
    for lag in tuple(int(x) for x in lags if int(x) > 0):
        shifted = score.shift(lag)
        vals: list[float] = []
        for dt in score.index:
            s = score.loc[dt]
            p = shifted.loc[dt]
            valid = s.notna() & p.notna()
            vals.append(float(s[valid].corr(p[valid])) if valid.sum() >= 3 else float("nan"))
        out[f"autocorr_lag_{lag}"] = vals
    return out


def _write_standard_outputs(
    output: FactorScoreBacktestOutput,
    out_dir: Path,
    *,
    selected_outputs: set[str],
) -> None:
    frames = {
        "processed_score": output.processed_score,
        "summary": output.summary,
        "summary_by_year": output.summary_by_year,
        "group_nav": output.group_nav,
        "long_nav": output.long_nav,
        "long_short_returns": output.long_short_returns,
        "start_offset_long_nav": output.start_offset_long_nav,
        "ic_series": output.ic_series,
        "cumulative_ic": output.cumulative_ic,
        "coverage": output.coverage,
        "drawdown": output.drawdown,
        "barra_correlation": output.barra_correlation,
        "barra_regression": output.barra_regression,
        "autocorrelation": output.autocorrelation,
        "group_summary": output.group_summary,
        "long_method_summary": output.long_method_summary,
        "period_labels": output.period_labels,
    }
    for item, frame in frames.items():
        if item not in selected_outputs:
            continue
        name = SCORE_BACKTEST_OUTPUT_FILES[item]
        path = out_dir / name
        frame.to_parquet(path)
        output.paths[name] = str(path)
    (out_dir / "params.json").write_text(
        json.dumps(output.params.to_dict(), ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )
    (out_dir / "warnings.json").write_text(
        json.dumps(output.warnings, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )


def _write_legacy_outputs(
    result: FactorBacktestResult,
    out_dir: Path,
    *,
    params: FactorScoreBacktestParams,
) -> None:
    if not result.coverage_series.empty:
        result.coverage_series.to_frame(name="coverage").to_parquet(out_dir / "coverage_series.parquet")
    for period in params.normalized_rebalance_periods():
        if period in result.forward_returns:
            result.forward_returns[period].astype("float32").to_parquet(out_dir / f"forward_returns_{period}d.parquet")
        ic_payload = result.ic.get(period, {})
        ic_series = ic_payload.get("ic_series")
        if ic_series is not None:
            ic_series.to_frame(name=f"ic_{period}d").to_parquet(out_dir / f"ic_{period}d.parquet")
        group_payload = result.groups.get(period, {})
        if "group_navs" in group_payload:
            group_payload["group_navs"].to_parquet(out_dir / f"groups_{period}d_group_navs.parquet")
        if "group_returns" in group_payload:
            group_payload["group_returns"].to_parquet(out_dir / f"groups_{period}d_group_returns.parquet")
        if "long_short_nav" in group_payload:
            group_payload["long_short_nav"].to_frame(name="long_short_nav").to_parquet(
                out_dir / f"groups_{period}d_long_short_nav.parquet"
            )
        if "long_short_returns" in group_payload:
            group_payload["long_short_returns"].to_frame(name="long_short_returns").to_parquet(
                out_dir / f"groups_{period}d_long_short_returns.parquet"
            )


def _safe_float(value: Any) -> float | None:
    try:
        f = float(value)
        if f != f:
            return None
        return f
    except (TypeError, ValueError):
        return None


__all__ = [
    "DEFAULT_BENCHMARK_NAME",
    "DEFAULT_RQ_CLOSE_FIELD",
    "DEFAULT_RQ_ADJ_FACTOR_FIELD",
    "DEFAULT_RQ_LISTED_DATE_FIELD",
    "DEFAULT_RQ_ST_FIELD",
    "DEFAULT_RQ_SUSPENDED_FIELD",
    "DEFAULT_RQ_TRADEABLE_FIELD",
    "DEFAULT_RQ_SIZE_FIELD",
    "DEFAULT_LONG_METHODS",
    "DEFAULT_LABEL_WINDOWS",
    "SCORE_BACKTEST_OUTPUT_ITEMS",
    "INDUSTRY_SCHEME_FIELD_ALIASES",
    "FactorBacktestResult",
    "FactorScoreBacktestOutput",
    "FactorScoreBacktestParams",
    "StaggeredBacktestResult",
    "analyze_factor_scores",
    "run_score_backtest",
    "normalize_score_backtest_output_items",
    "score_backtest_outputs_require_price",
    "score_backtest_standard_output_files",
    "compute_forward_returns",
    "compute_single_period_return",
    "coverage_series_from_scores",
    "factor_signal_date_sequences",
    "average_nav_frames",
    "group_labels",
    "build_staggered_backtest",
    "coverage_frame",
    "rank_ic_series",
]
