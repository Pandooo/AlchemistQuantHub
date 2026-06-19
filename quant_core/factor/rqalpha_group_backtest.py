"""rqalpha_group_backtest — 因子分组回测 rqalpha 实现

通过 RQAlphaPlusRunner 为每个因子分组 (及多头组合) 跑独立的 rqalpha 等权回测,
替代旧向量化引擎, 产出与 backtest.py 下游兼容的 group_nav / long_nav DataFrame。

设计:
- FactorGroupPortfolio(StrategyBase): 轻量策略, 接收预计算的调仓计划
- run_factor_group_backtests(): 多进程编排器, 并行跑 N 组 + 多头 + 交错偏移
- 调仓日程生成: month_end_schedule / fixed_interval_schedule
"""

from __future__ import annotations

import logging
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

import numpy as np
import pandas as pd
from rqalpha.apis import order_target_percent, update_universe

from quant_core.data.rqalpha_bridge import BacktestConstraints
from quant_core.data.rqalpha_bridge.field_mapping import to_obid, to_obids
from quant_core.factor.backtest import _group_labels, _mask_like, _select_long_members
from quant_core.strategy import RQAlphaPlusRunner, StrategyBase

if TYPE_CHECKING:
    from quant_core.factor.backtest import FactorScoreBacktestParams

logger = logging.getLogger(__name__)

STOCK_FIELDS = {
    "open": "ricequant_cn_eq_stock_quote_1d_open",
    "high": "ricequant_cn_eq_stock_quote_1d_high",
    "low": "ricequant_cn_eq_stock_quote_1d_low",
    "close": "ricequant_cn_eq_stock_quote_1d_close",
    "volume": "ricequant_cn_eq_stock_quote_1d_volume",
    "total_turnover": "ricequant_cn_eq_stock_quote_1d_total_turnover",
    "prev_close": "ricequant_cn_eq_stock_quote_1d_prev_close",
    "adj_factor": "ricequant_cn_eq_stock_quote_1d_adj_factor",
}

LISTED_DATE_MAPPING = {
    "matrix_name": "ricequant_cn_cs_basicinfo_listed_date",
    "encoding": "iso",
}


# ---------------------------------------------------------------------------
# Strategy
# ---------------------------------------------------------------------------


class FactorGroupPortfolio(StrategyBase):
    """等权组合策略: 按预计算调仓计划在 rqalpha 中执行。"""

    strategy_code = "FACTOR_GROUP_PORTFOLIO"
    strategy_name = "Factor Group Portfolio"
    author = "system"
    version = "1.0.0"
    category = "factor_analysis"
    market = "CN_STOCK"
    frequency = "1d"
    description = "Equal-weight portfolio for factor group backtest via rqalpha."
    origin = "factor_analysis"

    def __init__(
        self,
        *,
        schedule: list[tuple[pd.Timestamp, list[str]]],
        target_gross: float = 1.0,
    ) -> None:
        """
        Parameters
        ----------
        schedule : [(entry_date, [obid, ...]), ...]
            按日期排序的调仓计划, obid 为 rqalpha 格式 (如 '000001.XSHE')
        target_gross : float
            组合总仓位目标 (1.0 = 满仓, 0.98 = 留 2% 现金缓冲)
        """
        self.schedule = schedule
        self.target_gross = target_gross

    def init(self, context) -> None:
        context.next_idx = 0

    def handle_bar(self, context, bar_dict) -> None:
        today = pd.Timestamp(context.now).normalize()
        idx = context.next_idx
        if idx >= len(self.schedule):
            return
        entry_date, members = self.schedule[idx]
        if today < entry_date:
            return
        context.next_idx = idx + 1

        current = set(context.portfolio.positions.keys())
        target = set(members)
        all_stocks = sorted(target | current)
        if all_stocks:
            update_universe(all_stocks)

        for obid in sorted(current - target):
            order_target_percent(obid, 0.0)

        if members:
            w = self.target_gross / len(members)
            for obid in members:
                order_target_percent(obid, w)


# ---------------------------------------------------------------------------
# Schedule generators
# ---------------------------------------------------------------------------


def month_end_schedule(
    score_dates: pd.DatetimeIndex,
    trade_dates: pd.DatetimeIndex,
    entry_lag: int = 1,
) -> list[tuple[pd.Timestamp, pd.Timestamp]]:
    """月末调仓日程: 每月最后一个有 score 的交易日为信号日, T+entry_lag 入场。

    Returns
    -------
    [(signal_date, entry_date), ...] 按日期排序
    """
    score_set = set(score_dates)
    trade_set = set(trade_dates)
    valid_signal_dates = sorted(d for d in score_dates if d in trade_set)
    if not valid_signal_dates:
        return []

    by_month: dict[tuple[int, int], pd.Timestamp] = {}
    for d in valid_signal_dates:
        key = (d.year, d.month)
        if key not in by_month or d > by_month[key]:
            by_month[key] = d

    result: list[tuple[pd.Timestamp, pd.Timestamp]] = []
    for signal_date in sorted(by_month.values()):
        entry_pos = int(trade_dates.searchsorted(signal_date, side="right"))
        entry_pos = entry_pos + entry_lag - 1
        if entry_pos < len(trade_dates):
            result.append((signal_date, trade_dates[entry_pos]))
    return result


def fixed_interval_schedule(
    score_dates: pd.DatetimeIndex,
    trade_dates: pd.DatetimeIndex,
    period: int,
    offset: int = 0,
    entry_lag: int = 1,
) -> list[tuple[pd.Timestamp, pd.Timestamp]]:
    """固定间隔调仓日程: 从 offset 起点开始, 每 period 个交易日取一次信号。

    Returns
    -------
    [(signal_date, entry_date), ...] 按日期排序
    """
    score_set = set(score_dates)
    valid_signal_dates = sorted(d for d in score_dates if d in set(trade_dates))
    if not valid_signal_dates:
        return []

    if offset >= len(valid_signal_dates):
        return []
    sequence = valid_signal_dates[offset::period]

    result: list[tuple[pd.Timestamp, pd.Timestamp]] = []
    for signal_date in sequence:
        entry_pos = int(trade_dates.searchsorted(signal_date, side="right"))
        entry_pos = entry_pos + entry_lag - 1
        if entry_pos < len(trade_dates):
            result.append((signal_date, trade_dates[entry_pos]))
    return result


# ---------------------------------------------------------------------------
# Single run
# ---------------------------------------------------------------------------


@dataclass
class _RunSpec:
    """一次 rqalpha 运行的完整描述 (可序列化, 用于多进程)。"""

    label: str
    schedule: list[tuple[str, list[str]]]
    start_date: str
    end_date: str
    universe: list[str]
    matrix_root: str | None
    target_gross: float = 1.0


def _run_single(spec: _RunSpec) -> tuple[str, pd.Series | None]:
    """在子进程中执行单次 rqalpha 回测, 返回 (label, nav_series)。"""
    schedule = [
        (pd.Timestamp(d), members) for d, members in spec.schedule
    ]
    if not schedule:
        return spec.label, None

    strategy = FactorGroupPortfolio(
        schedule=schedule,
        target_gross=spec.target_gross,
    )
    runner = RQAlphaPlusRunner()
    try:
        result = runner.run(
            strategy,
            start_date=spec.start_date,
            end_date=spec.end_date,
            initial_cash=100_000_000.0,
            benchmark=None,
            universe=spec.universe,
            # 费率统一铁律: 走 RQAlphaPlusRunner 默认单边千 1.5 (use_flat_rate_cost), 因子分层不再零费率
            constraints=BacktestConstraints.optimistic(),
            stock_fields=STOCK_FIELDS,
            listed_date_mapping=LISTED_DATE_MAPPING,
            log_level="error",
            matrix_root=spec.matrix_root,
        )
        nav = result.nav.nav.dropna().astype(float)
        nav.index = pd.to_datetime(nav.index)
        return spec.label, nav
    except Exception:
        logger.exception("rqalpha run failed for %s", spec.label)
        return spec.label, None


# ---------------------------------------------------------------------------
# Orchestrator
# ---------------------------------------------------------------------------


def _build_group_schedules(
    processed_score: pd.DataFrame,
    tradeable: pd.DataFrame,
    target_universe: pd.DataFrame | None,
    signal_entry_pairs: list[tuple[pd.Timestamp, pd.Timestamp]],
    n_groups: int,
    direction: str,
) -> dict[int, list[tuple[pd.Timestamp, list[str]]]]:
    """为每个 group 生成 [(entry_date, [obid, ...])] 调仓计划。"""
    tradeable_mask = _mask_like(tradeable, processed_score.index, processed_score.columns, default=False)
    target_mask = _mask_like(target_universe, processed_score.index, processed_score.columns, default=True)

    group_schedules: dict[int, list[tuple[pd.Timestamp, list[str]]]] = {g: [] for g in range(n_groups)}

    for signal_date, entry_date in signal_entry_pairs:
        if signal_date not in processed_score.index:
            continue
        row = processed_score.loc[signal_date]

        eligible = pd.Series(True, index=row.index)
        if signal_date in tradeable_mask.index:
            eligible &= tradeable_mask.loc[signal_date].reindex(row.index).fillna(False)
        if signal_date in target_mask.index:
            eligible &= target_mask.loc[signal_date].reindex(row.index).fillna(False)

        score_eligible = row.where(eligible)
        labels = _group_labels(score_eligible, n_groups)
        if labels.empty:
            continue

        for g in range(n_groups):
            members = labels.index[labels == g].tolist()
            obids = [to_obid(s) for s in members if _is_valid_stock(s)]
            group_schedules[g].append((entry_date, obids))

    return group_schedules


def _build_long_schedule(
    processed_score: pd.DataFrame,
    tradeable: pd.DataFrame,
    target_universe: pd.DataFrame | None,
    signal_entry_pairs: list[tuple[pd.Timestamp, pd.Timestamp]],
    n_groups: int,
    long_method: str,
) -> list[tuple[pd.Timestamp, list[str]]]:
    """为多头组合生成调仓计划。"""
    tradeable_mask = _mask_like(tradeable, processed_score.index, processed_score.columns, default=False)
    target_mask = _mask_like(target_universe, processed_score.index, processed_score.columns, default=True)

    schedule: list[tuple[pd.Timestamp, list[str]]] = []
    for signal_date, entry_date in signal_entry_pairs:
        if signal_date not in processed_score.index:
            continue
        row = processed_score.loc[signal_date]

        eligible = pd.Series(True, index=row.index)
        if signal_date in tradeable_mask.index:
            eligible &= tradeable_mask.loc[signal_date].reindex(row.index).fillna(False)
        if signal_date in target_mask.index:
            eligible &= target_mask.loc[signal_date].reindex(row.index).fillna(False)

        score_eligible = row.where(eligible)
        labels = _group_labels(score_eligible, n_groups)
        if labels.empty:
            continue

        members = _select_long_members(score_eligible, labels, long_method)
        obids = [to_obid(s) for s in members if _is_valid_stock(s)]
        schedule.append((entry_date, obids))

    return schedule


_STOCK_SUFFIXES = (".SZ", ".SH", ".BJ", ".XSHE", ".XSHG", ".BJSE", ".XBEI")


def _is_valid_stock(code: str) -> bool:
    """A 股代码判定 — 兼容项目标准 (.SZ/.SH/.BJ) 与 rqalpha 原生 (.XSHE/.XSHG) 两套后缀.

    FactorRunner 产出的 score 列为 rqalpha 格式 (000001.XSHE); 早期版本只认标准后缀
    导致全列被滤 → 全程空仓 NAV=1.0 (r7 刷新事故 2026-06-12)。
    """
    return str(code).upper().endswith(_STOCK_SUFFIXES)


def _schedule_to_serializable(
    schedule: list[tuple[pd.Timestamp, list[str]]],
) -> list[tuple[str, list[str]]]:
    return [(d.strftime("%Y-%m-%d"), members) for d, members in schedule]


def _all_universe_from_score(score: pd.DataFrame) -> list[str]:
    """从 score columns 提取全量 universe (rqalpha obid 格式)。"""
    return sorted(set(to_obid(c) for c in score.columns if _is_valid_stock(c)))


def run_factor_group_backtests(
    processed_score: pd.DataFrame,
    *,
    params: "FactorScoreBacktestParams",
    tradeable: pd.DataFrame,
    target_universe: pd.DataFrame | None = None,
    benchmark_close: pd.Series | None = None,
    matrix_root: str | None = None,
    max_workers: int | None = None,
) -> dict[str, Any]:
    """多进程并行运行 rqalpha 分组回测。

    Returns
    -------
    dict with keys:
        - "long_nav": DataFrame (long_nav, benchmark_nav, long_relative_nav, long_short_nav, ...)
        - "group_nav": DataFrame (columns 0..N-1, cumulative NAV per group)
        - "start_offset_long_nav": DataFrame (columns offset_0..offset_K, only for fixed_interval)
        - "long_short_returns": DataFrame
        - "warnings": list[str]
    """
    warnings: list[str] = []
    n_groups = int(params.n_groups)
    direction = params.direction
    entry_lag = int(params.entry_lag)

    score_dates = pd.DatetimeIndex(processed_score.index[processed_score.notna().any(axis=1)])
    trade_dates = pd.DatetimeIndex(sorted(set(tradeable.index) if not tradeable.empty else []))
    if trade_dates.empty:
        raise ValueError("tradeable 面板为空, 无法确定交易日历")

    start_str = params.start or str(score_dates.min())[:10]
    end_str = params.end or str(score_dates.max())[:10]

    # 生成主调仓日程
    if params.rebalance_mode == "month_end":
        primary_pairs = month_end_schedule(score_dates, trade_dates, entry_lag)
        warnings.append(f"月末调仓: {len(primary_pairs)} 个调仓点")
    else:
        period = int(params.rebalance_period)
        primary_pairs = fixed_interval_schedule(score_dates, trade_dates, period, offset=0, entry_lag=entry_lag)
        warnings.append(f"固定间隔 {period}D 调仓 (offset=0): {len(primary_pairs)} 个调仓点")

    if not primary_pairs:
        raise ValueError("无法生成有效调仓日程 (score 日期范围内无交易日)")

    # 构建分组调仓计划
    group_schedules = _build_group_schedules(
        processed_score, tradeable, target_universe, primary_pairs, n_groups, direction,
    )

    # 确定多头方法
    long_methods = params.normalized_long_methods()
    universe = _all_universe_from_score(processed_score)

    # 构建 RunSpec 列表
    specs: list[_RunSpec] = []

    # N 个 group
    for g in range(n_groups):
        specs.append(_RunSpec(
            label=f"group_{g}",
            schedule=_schedule_to_serializable(group_schedules[g]),
            start_date=start_str,
            end_date=end_str,
            universe=universe,
            matrix_root=matrix_root,
        ))

    # 多头组合 (如果 long_method != group_top, 需额外跑)
    for method in long_methods:
        if method == "group_top":
            continue
        long_schedule = _build_long_schedule(
            processed_score, tradeable, target_universe, primary_pairs, n_groups, method,
        )
        specs.append(_RunSpec(
            label=f"long_{method}",
            schedule=_schedule_to_serializable(long_schedule),
            start_date=start_str,
            end_date=end_str,
            universe=universe,
            matrix_root=matrix_root,
        ))

    # 交错偏移 (仅 fixed_interval 模式)
    offset_specs: list[_RunSpec] = []
    if params.rebalance_mode == "fixed_interval":
        period = int(params.rebalance_period)
        for offset in range(1, period):
            offset_pairs = fixed_interval_schedule(score_dates, trade_dates, period, offset=offset, entry_lag=entry_lag)
            if not offset_pairs:
                continue
            # 只跑第一个 long_method 的多头
            primary_method = long_methods[0] if long_methods else "group_top"
            if primary_method == "group_top":
                offset_schedule = _build_group_schedules(
                    processed_score, tradeable, target_universe, offset_pairs, n_groups, direction,
                )
                offset_sched = offset_schedule.get(n_groups - 1, [])
            else:
                offset_sched = _build_long_schedule(
                    processed_score, tradeable, target_universe, offset_pairs, n_groups, primary_method,
                )
            offset_specs.append(_RunSpec(
                label=f"offset_{offset}",
                schedule=_schedule_to_serializable(offset_sched),
                start_date=start_str,
                end_date=end_str,
                universe=universe,
                matrix_root=matrix_root,
            ))
        if offset_specs:
            warnings.append(f"交错入场分析: {len(offset_specs)} 个偏移起点")

    all_specs = specs + offset_specs
    logger.info("因子分组回测: %d 次 rqalpha 运行 (%d 组 + %d 多头 + %d 偏移)",
                len(all_specs), n_groups, len(specs) - n_groups, len(offset_specs))

    # 并行执行
    results: dict[str, pd.Series | None] = {}
    if max_workers is None:
        import os
        max_workers = max(1, min(16, (os.cpu_count() or 4) - 2))

    with ProcessPoolExecutor(max_workers=max_workers, max_tasks_per_child=1) as pool:
        futures = {pool.submit(_run_single, spec): spec.label for spec in all_specs}
        for future in as_completed(futures):
            label, nav = future.result()
            results[label] = nav

    # 组装 group_nav
    group_nav = pd.DataFrame()
    for g in range(n_groups):
        nav = results.get(f"group_{g}")
        if nav is not None:
            group_nav[g] = nav
    if not group_nav.empty:
        group_nav = group_nav.sort_index().ffill()
        group_nav = group_nav / group_nav.iloc[0]

    # 组装 long_nav
    primary_method = long_methods[0] if long_methods else "group_top"
    if primary_method == "group_top":
        long_nav_series = results.get(f"group_{n_groups - 1}")
    else:
        long_nav_series = results.get(f"long_{primary_method}")

    bottom_nav_series = results.get("group_0")

    long_nav = pd.DataFrame()
    if long_nav_series is not None:
        long_nav["long_nav"] = long_nav_series / long_nav_series.iloc[0]

    if benchmark_close is not None and not long_nav.empty:
        bench = benchmark_close.reindex(long_nav.index).ffill()
        if bench.notna().any():
            bench_nav = bench / bench.dropna().iloc[0]
            long_nav["benchmark_nav"] = bench_nav
            long_nav["long_relative_nav"] = long_nav["long_nav"] / bench_nav
    elif not long_nav.empty and not group_nav.empty:
        # 等权基准 fallback (与旧引擎 _window_buy_hold_returns 语义对齐):
        # 分组并集 = eligible 池且各组规模近似相等 → 全组 NAV 均值 ≈ 池等权组合
        bench_nav = group_nav.mean(axis=1)
        bench_nav = (bench_nav / bench_nav.iloc[0]).reindex(long_nav.index).ffill()
        long_nav["benchmark_nav"] = bench_nav
        long_nav["long_relative_nav"] = long_nav["long_nav"] / bench_nav

    bottom_aligned: pd.Series | None = None
    if bottom_nav_series is not None and not long_nav.empty:
        bottom_rebased = bottom_nav_series / bottom_nav_series.iloc[0]
        bottom_aligned = bottom_rebased.reindex(long_nav.index).ffill()
        long_nav["short_nav"] = bottom_aligned
        long_ret = long_nav["long_nav"].pct_change(fill_method=None).fillna(0.0)
        bottom_ret = bottom_aligned.pct_change(fill_method=None).fillna(0.0)
        long_nav["long_short_nav"] = (1.0 + long_ret - bottom_ret).cumprod()

    if "long_relative_nav" in long_nav.columns:
        long_nav["long_excess_nav"] = long_nav["long_relative_nav"]

    # 多方法全套列 + long_short_returns (与旧向量化引擎列契约对齐:
    # {method}_long_nav / _benchmark_nav / _relative_nav / _long_short_nav 缺一不可 —
    # 后端图表与 _long_method_summary_frame 找不到 {method}_relative_nav 时会静默
    # fallback 到主多头的 long_relative_nav, 导致选 topN 时相对收益错位)
    long_short_returns = pd.DataFrame(index=long_nav.index)
    bench_nav_aligned = long_nav.get("benchmark_nav")
    bench_ret = (
        bench_nav_aligned.pct_change(fill_method=None).fillna(0.0)
        if bench_nav_aligned is not None
        else None
    )
    bottom_ret = (
        bottom_aligned.pct_change(fill_method=None).fillna(0.0)
        if bottom_aligned is not None
        else None
    )
    for method in long_methods:
        if method == "group_top":
            src = results.get(f"group_{n_groups - 1}")
        else:
            src = results.get(f"long_{method}")
        if src is None:
            continue
        aligned = (src / src.iloc[0]).reindex(long_nav.index).ffill()
        long_nav[f"{method}_long_nav"] = aligned
        method_ret = aligned.pct_change(fill_method=None).fillna(0.0)
        if bench_nav_aligned is not None:
            long_nav[f"{method}_benchmark_nav"] = bench_nav_aligned
            long_nav[f"{method}_relative_nav"] = aligned / bench_nav_aligned
        if bottom_ret is not None:
            long_nav[f"{method}_long_short_nav"] = (1.0 + method_ret - bottom_ret).cumprod()
            long_short_returns[f"{method}_long_short_return"] = method_ret - bottom_ret

    if "long_short_nav" in long_nav.columns:
        long_short_returns["long_short_return"] = (
            long_nav["long_short_nav"].pct_change(fill_method=None).fillna(0.0)
        )

    # 交错偏移 NAV
    offset_nav = pd.DataFrame()
    for spec in offset_specs:
        nav = results.get(spec.label)
        if nav is not None:
            rebased = nav / nav.iloc[0]
            offset_nav[f"{spec.label}_long_nav"] = rebased
    # 加入主偏移 (offset_0)
    if long_nav_series is not None and params.rebalance_mode == "fixed_interval":
        rebased = long_nav_series / long_nav_series.iloc[0]
        offset_nav[f"offset_0_long_nav"] = rebased
    if not offset_nav.empty:
        offset_nav = offset_nav.sort_index().ffill()

    return {
        "long_nav": long_nav,
        "group_nav": group_nav,
        "start_offset_long_nav": offset_nav,
        "long_short_returns": long_short_returns,
        "warnings": warnings,
    }
