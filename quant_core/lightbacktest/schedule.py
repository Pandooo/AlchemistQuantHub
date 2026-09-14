"""因子分组回测的调仓日程 / 成员计划 / 产物组装 — 执行引擎无关的共享层。

`rqalpha_group_backtest` (RQAlpha 逐单撮合) 与 `factor_groups` (向量化引擎) 共用这里的
全部逻辑, 保证两条执行路径在**调仓时点、成员选取、输出列契约**上逐字段一致, 差异只
来自撮合本身。

日程语义 (P13): 月末 / 周末按完整交易日历取官方期末且当日有 score 的日子出信号,
T+entry_lag 建仓; 固定间隔从 offset 起每 period 个 score 日取一次信号。
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

import pandas as pd

from quant_core.data.rqalpha_bridge.field_mapping import to_obid
from quant_core.factor.backtest import (
    _group_labels,
    _mask_like,
    _select_long_members,
    _select_short_members,
)

if TYPE_CHECKING:
    from quant_core.factor.backtest import FactorScoreBacktestParams

logger = logging.getLogger(__name__)

__all__ = [
    "EXPLICIT_EQUAL_WEIGHT_BENCHMARKS",
    "DEFAULT_SYMBOL_POLICY",
    "IDENTITY_SYMBOL_POLICY",
    "SYMBOL_POLICY_BY_REGION",
    "GroupRunPlan",
    "SymbolPolicy",
    "symbol_policy_for_region",
    "assemble_group_backtest_outputs",
    "build_group_run_plan",
    "fixed_interval_schedule",
    "month_end_schedule",
    "primary_signal_entry_pairs",
    "week_end_schedule",
]

EXPLICIT_EQUAL_WEIGHT_BENCHMARKS = frozenset({"equal_weight", "ew"})

Schedule = list[tuple[pd.Timestamp, list[str]]]


# ---------------------------------------------------------------------------
# 调仓日程
# ---------------------------------------------------------------------------
def _normalize_schedule_dates(dates: pd.Index) -> pd.DatetimeIndex:
    return pd.DatetimeIndex(dates).normalize().drop_duplicates().sort_values()


def _entry_pairs(
    signal_dates: list[pd.Timestamp],
    trade_dates: pd.DatetimeIndex,
    entry_lag: int,
) -> list[tuple[pd.Timestamp, pd.Timestamp]]:
    result: list[tuple[pd.Timestamp, pd.Timestamp]] = []
    for signal_date in signal_dates:
        entry_pos = int(trade_dates.searchsorted(signal_date, side="right"))
        entry_pos = entry_pos + int(entry_lag) - 1
        if 0 <= entry_pos < len(trade_dates):
            result.append((signal_date, trade_dates[entry_pos]))
    return result


def _calendar_period_end_schedule(
    score_dates: pd.DatetimeIndex,
    trade_dates: pd.DatetimeIndex,
    *,
    mode: str,
    entry_lag: int,
) -> list[tuple[pd.Timestamp, pd.Timestamp]]:
    """按完整交易日历取官方月末/周末; 缺 score 的期末直接跳过, 不回退到更早观测。"""
    score_dates = _normalize_schedule_dates(score_dates)
    trade_dates = _normalize_schedule_dates(trade_dates)
    if score_dates.empty or trade_dates.empty:
        return []

    official_ends: dict[tuple[int, int], pd.Timestamp] = {}
    for date in trade_dates:
        if mode == "month_end":
            key = (int(date.year), int(date.month))
        elif mode == "week_end":
            iso = date.isocalendar()
            key = (int(iso.year), int(iso.week))
        else:  # pragma: no cover - guarded by public wrappers
            raise ValueError(f"unsupported calendar rebalance mode: {mode!r}")
        official_ends[key] = date

    score_set = set(score_dates)
    signal_dates = sorted(date for date in official_ends.values() if date in score_set)
    return _entry_pairs(signal_dates, trade_dates, entry_lag)


def month_end_schedule(
    score_dates: pd.DatetimeIndex,
    trade_dates: pd.DatetimeIndex,
    entry_lag: int = 1,
) -> list[tuple[pd.Timestamp, pd.Timestamp]]:
    """月末调仓日程: 完整交易日历的月末且当日有 score, T+entry_lag 入场。"""
    return _calendar_period_end_schedule(score_dates, trade_dates, mode="month_end", entry_lag=entry_lag)


def week_end_schedule(
    score_dates: pd.DatetimeIndex,
    trade_dates: pd.DatetimeIndex,
    entry_lag: int = 1,
) -> list[tuple[pd.Timestamp, pd.Timestamp]]:
    """周末调仓日程: 完整交易日历的 ISO 周末且当日有 score, T+entry_lag 入场。"""
    return _calendar_period_end_schedule(score_dates, trade_dates, mode="week_end", entry_lag=entry_lag)


def fixed_interval_schedule(
    score_dates: pd.DatetimeIndex,
    trade_dates: pd.DatetimeIndex,
    period: int,
    offset: int = 0,
    entry_lag: int = 1,
) -> list[tuple[pd.Timestamp, pd.Timestamp]]:
    """固定间隔调仓日程: 从 offset 起点开始, 每 period 个交易日取一次信号。"""
    score_dates = _normalize_schedule_dates(score_dates)
    trade_dates = _normalize_schedule_dates(trade_dates)
    trade_set = set(trade_dates)
    valid_signal_dates = sorted(d for d in score_dates if d in trade_set)
    if not valid_signal_dates or offset >= len(valid_signal_dates):
        return []
    return _entry_pairs(valid_signal_dates[offset::period], trade_dates, entry_lag)


def primary_signal_entry_pairs(
    params: "FactorScoreBacktestParams",
    score_dates: pd.DatetimeIndex,
    trade_dates: pd.DatetimeIndex,
    warnings: list[str],
) -> list[tuple[pd.Timestamp, pd.Timestamp]]:
    """按 params.rebalance_mode 生成主调仓日程, 并把调仓点数写入 warnings (与 RQAlpha 路径同文案)。"""
    entry_lag = int(params.entry_lag)
    if params.rebalance_mode == "month_end":
        pairs = month_end_schedule(score_dates, trade_dates, entry_lag)
        warnings.append(f"月末调仓: {len(pairs)} 个调仓点")
    elif params.rebalance_mode == "week_end":
        pairs = week_end_schedule(score_dates, trade_dates, entry_lag)
        warnings.append(f"周末调仓: {len(pairs)} 个调仓点")
    else:
        period = int(params.rebalance_period)
        pairs = fixed_interval_schedule(score_dates, trade_dates, period, offset=0, entry_lag=entry_lag)
        warnings.append(f"固定间隔 {period}D 调仓 (offset=0): {len(pairs)} 个调仓点")
    return pairs


# ---------------------------------------------------------------------------
# 成员计划
# ---------------------------------------------------------------------------
_STOCK_SUFFIXES = (".SZ", ".SH", ".BJ", ".XSHE", ".XSHG", ".BJSE", ".XBEI")


def _is_valid_stock(code: str) -> bool:
    """A 股代码判定 — 兼容项目标准 (.SZ/.SH/.BJ) 与 rqalpha 原生 (.XSHE/.XSHG) 两套后缀。

    FactorRunner 产出的 score 列为 rqalpha 格式 (000001.XSHE); 早期版本只认标准后缀
    导致全列被滤 → 全程空仓 NAV=1.0 (r7 刷新事故 2026-06-12)。
    """
    return str(code).upper().endswith(_STOCK_SUFFIXES)


def _schedule_to_serializable(schedule: Schedule) -> list[tuple[str, list[str]]]:
    return [(d.strftime("%Y-%m-%d"), members) for d, members in schedule]


def _all_universe_from_score(score: pd.DataFrame, policy: "SymbolPolicy | None" = None) -> list[str]:
    """从 score columns 提取全量 universe (rqalpha obid 格式)。"""
    policy = policy or DEFAULT_SYMBOL_POLICY
    return sorted(set(policy.members(score.columns)))


@dataclass(frozen=True)
class SymbolPolicy:
    """成员计划的代码策略: 哪些列算可交易证券、列名如何归一到执行层代码。

    默认是 A 股规则 (`_is_valid_stock` + `to_obid`); 美股等其它市场的调用方 (us_abcm) 通过
    `run_factor_group_backtests(..., symbol_policy=SymbolPolicy(is_valid=lambda c: True, normalize=lambda s: s))`
    显式替换, 不再依赖 monkeypatch 模块全局名。
    """

    is_valid: Callable[[str], bool] = _is_valid_stock
    normalize: Callable[[str], str] = to_obid

    def members(self, symbols: Iterable[str]) -> list[str]:
        return [self.normalize(s) for s in symbols if self.is_valid(s)]


DEFAULT_SYMBOL_POLICY = SymbolPolicy()

# 恒等策略: 列名即执行层代码, 不按 A 股后缀筛列 (gild 美股 chain_id `g7xxxxxx` 等非 A 股代码轴)。
IDENTITY_SYMBOL_POLICY = SymbolPolicy(is_valid=lambda code: True, normalize=lambda symbol: str(symbol))

# 2026-09-11: 按地区登记成员计划的符号策略 (地区推断与标准交易日历共用 execute._infer_trading_calendar_region)。
# 未登记的地区 (cn / hk / 未知) 返回 None = 沿用各执行路径的既有默认 (A 股规则), 行为不变;
# 此前 run_score_backtest 无法透传 symbol_policy, 美股 score 的全部列被 A 股规则判为无效证券 →
# 成员计划为空 → 全部分组净值恒 1.0 而 IC 正常 (与 2026-06-12 r7 刷新事故同一症状)。
SYMBOL_POLICY_BY_REGION: dict[str, SymbolPolicy] = {
    "us": IDENTITY_SYMBOL_POLICY,
}


def symbol_policy_for_region(region: str | None) -> SymbolPolicy | None:
    """地区 → 成员计划符号策略; None 表示沿用执行路径默认 (A 股规则)。"""
    return SYMBOL_POLICY_BY_REGION.get(str(region or "").lower())


def _eligible_row(
    processed_score: pd.DataFrame,
    signal_date: pd.Timestamp,
    tradeable_mask: pd.DataFrame,
    target_mask: pd.DataFrame,
) -> pd.Series:
    row = processed_score.loc[signal_date]
    eligible = pd.Series(True, index=row.index)
    if signal_date in tradeable_mask.index:
        eligible &= tradeable_mask.loc[signal_date].reindex(row.index).fillna(False)
    if signal_date in target_mask.index:
        eligible &= target_mask.loc[signal_date].reindex(row.index).fillna(False)
    return row.where(eligible)


def _build_group_schedules(
    processed_score: pd.DataFrame,
    tradeable: pd.DataFrame,
    target_universe: pd.DataFrame | None,
    signal_entry_pairs: list[tuple[pd.Timestamp, pd.Timestamp]],
    n_groups: int,
    direction: str,
    policy: "SymbolPolicy | None" = None,
) -> dict[int, Schedule]:
    """为每个 group 生成 [(entry_date, [obid, ...])] 调仓计划。"""
    policy = policy or DEFAULT_SYMBOL_POLICY
    tradeable_mask = _mask_like(tradeable, processed_score.index, processed_score.columns, default=False)
    target_mask = _mask_like(target_universe, processed_score.index, processed_score.columns, default=True)
    group_schedules: dict[int, Schedule] = {g: [] for g in range(n_groups)}
    for signal_date, entry_date in signal_entry_pairs:
        if signal_date not in processed_score.index:
            continue
        score_eligible = _eligible_row(processed_score, signal_date, tradeable_mask, target_mask)
        labels = _group_labels(score_eligible, n_groups)
        if labels.empty:
            continue
        for g in range(n_groups):
            members = labels.index[labels == g].tolist()
            group_schedules[g].append((entry_date, policy.members(members)))
    return group_schedules


def _build_long_schedule(
    processed_score: pd.DataFrame,
    tradeable: pd.DataFrame,
    target_universe: pd.DataFrame | None,
    signal_entry_pairs: list[tuple[pd.Timestamp, pd.Timestamp]],
    n_groups: int,
    long_method: str,
    side: str = "long",
    policy: "SymbolPolicy | None" = None,
) -> Schedule:
    """为多头 / 空头组合生成调仓计划 (`side="short"` 取对称的一侧, 2026-09-04 口径)。"""
    policy = policy or DEFAULT_SYMBOL_POLICY
    select = _select_long_members if side == "long" else _select_short_members
    tradeable_mask = _mask_like(tradeable, processed_score.index, processed_score.columns, default=False)
    target_mask = _mask_like(target_universe, processed_score.index, processed_score.columns, default=True)
    schedule: Schedule = []
    for signal_date, entry_date in signal_entry_pairs:
        if signal_date not in processed_score.index:
            continue
        score_eligible = _eligible_row(processed_score, signal_date, tradeable_mask, target_mask)
        labels = _group_labels(score_eligible, n_groups)
        if labels.empty:
            continue
        members = select(score_eligible, labels, long_method)
        schedule.append((entry_date, policy.members(members)))
    return schedule


def _build_equal_weight_schedule(
    processed_score: pd.DataFrame,
    tradeable: pd.DataFrame,
    target_universe: pd.DataFrame | None,
    signal_entry_pairs: list[tuple[pd.Timestamp, pd.Timestamp]],
    policy: "SymbolPolicy | None" = None,
) -> Schedule:
    """为显式全池等权基准生成独立调仓计划。"""
    policy = policy or DEFAULT_SYMBOL_POLICY
    tradeable_mask = _mask_like(tradeable, processed_score.index, processed_score.columns, default=False)
    target_mask = _mask_like(target_universe, processed_score.index, processed_score.columns, default=True)
    schedule: Schedule = []
    for signal_date, entry_date in signal_entry_pairs:
        if signal_date not in processed_score.index:
            continue
        eligible = processed_score.loc[signal_date].notna()
        if signal_date in tradeable_mask.index:
            eligible &= tradeable_mask.loc[signal_date].reindex(eligible.index).fillna(False)
        if signal_date in target_mask.index:
            eligible &= target_mask.loc[signal_date].reindex(eligible.index).fillna(False)
        members = sorted(set(policy.members(eligible.index[eligible])))
        schedule.append((entry_date, members))
    return schedule


@dataclass
class GroupRunPlan:
    """一次因子分组回测需要执行的全部等权组合 (label → 调仓计划) + 组装元数据。"""

    schedules: dict[str, Schedule]
    n_groups: int
    long_methods: tuple[str, ...]
    explicit_equal_weight: bool
    offset_labels: list[str]
    start_date: str
    end_date: str
    universe: list[str]
    warnings: list[str] = field(default_factory=list)

    @property
    def labels(self) -> list[str]:
        return list(self.schedules)


def build_group_run_plan(
    processed_score: pd.DataFrame,
    *,
    params: "FactorScoreBacktestParams",
    tradeable: pd.DataFrame,
    target_universe: pd.DataFrame | None,
    benchmark_close: pd.Series | None,
    trade_dates: pd.DatetimeIndex | None,
    symbol_policy: "SymbolPolicy | None" = None,
) -> GroupRunPlan:
    """从处理后 score 生成 N 组 + 多空腿 + 显式等权基准 + 交错偏移的全部调仓计划。

    label 约定 (两条执行路径共用): `group_{g}` / `long_{method}` / `short_{method}` /
    `benchmark_equal_weight` / `offset_{k}`。
    """
    warnings: list[str] = []
    policy = symbol_policy or DEFAULT_SYMBOL_POLICY
    n_groups = int(params.n_groups)
    direction = params.direction
    entry_lag = int(params.entry_lag)

    score_dates = pd.DatetimeIndex(processed_score.index[processed_score.notna().any(axis=1)])
    schedule_trade_dates = _normalize_schedule_dates(trade_dates if trade_dates is not None else tradeable.index)
    if schedule_trade_dates.empty:
        raise ValueError("tradeable 面板为空, 无法确定交易日历")

    start_str = params.start or str(score_dates.min())[:10]
    end_str = params.end or str(score_dates.max())[:10]

    primary_pairs = primary_signal_entry_pairs(params, score_dates, schedule_trade_dates, warnings)
    if not primary_pairs:
        raise ValueError("无法生成有效调仓日程 (score 日期范围内无交易日)")

    schedules: dict[str, Schedule] = {}
    group_schedules = _build_group_schedules(
        processed_score, tradeable, target_universe, primary_pairs, n_groups, direction, policy=policy,
    )
    for g in range(n_groups):
        schedules[f"group_{g}"] = group_schedules[g]

    long_methods = params.normalized_long_methods()
    for method in long_methods:
        if method == "group_top":
            continue
        schedules[f"long_{method}"] = _build_long_schedule(
            processed_score, tradeable, target_universe, primary_pairs, n_groups, method, policy=policy,
        )
        schedules[f"short_{method}"] = _build_long_schedule(
            processed_score, tradeable, target_universe, primary_pairs, n_groups, method, side="short", policy=policy,
        )

    explicit_equal_weight = (
        benchmark_close is None
        and str(params.benchmark or "").strip().lower() in EXPLICIT_EQUAL_WEIGHT_BENCHMARKS
    )
    if explicit_equal_weight:
        schedules["benchmark_equal_weight"] = _build_equal_weight_schedule(
            processed_score, tradeable, target_universe, primary_pairs, policy=policy,
        )

    offset_labels: list[str] = []
    if params.rebalance_mode == "fixed_interval":
        period = int(params.rebalance_period)
        primary_method = long_methods[0] if long_methods else "group_top"
        for offset in range(1, period):
            offset_pairs = fixed_interval_schedule(
                score_dates, schedule_trade_dates, period, offset=offset, entry_lag=entry_lag,
            )
            if not offset_pairs:
                continue
            if primary_method == "group_top":
                offset_sched = _build_group_schedules(
                    processed_score, tradeable, target_universe, offset_pairs, n_groups, direction, policy=policy,
                ).get(n_groups - 1, [])
            else:
                offset_sched = _build_long_schedule(
                    processed_score, tradeable, target_universe, offset_pairs, n_groups, primary_method, policy=policy,
                )
            label = f"offset_{offset}"
            schedules[label] = offset_sched
            offset_labels.append(label)

    return GroupRunPlan(
        schedules=schedules,
        n_groups=n_groups,
        long_methods=tuple(long_methods),
        explicit_equal_weight=explicit_equal_weight,
        offset_labels=offset_labels,
        start_date=start_str,
        end_date=end_str,
        universe=_all_universe_from_score(processed_score, policy),
        warnings=warnings,
    )


# ---------------------------------------------------------------------------
# 产物组装 (两条执行路径共用, 输出列契约唯一事实源)
# ---------------------------------------------------------------------------
def assemble_group_backtest_outputs(
    results: dict[str, pd.Series | None],
    plan: GroupRunPlan,
    *,
    params: "FactorScoreBacktestParams",
    benchmark_close: pd.Series | None,
) -> dict[str, Any]:
    """把 label → 日度 NAV 序列组装为 `run_score_backtest` 消费的 combined dict。

    Returns
    -------
    dict with keys:
        - "long_nav": DataFrame (long_nav, benchmark_nav, long_relative_nav, long_short_nav, ...)
        - "group_nav": DataFrame (columns 0..N-1, cumulative NAV per group)
        - "start_offset_long_nav": DataFrame (columns offset_0..offset_K, only for fixed_interval)
        - "long_short_returns": DataFrame
        - "warnings": list[str]
    """
    n_groups = plan.n_groups
    long_methods = plan.long_methods
    explicit_equal_weight = plan.explicit_equal_weight

    explicit_equal_weight_nav = results.get("benchmark_equal_weight")
    if explicit_equal_weight and (explicit_equal_weight_nav is None or explicit_equal_weight_nav.empty):
        raise RuntimeError("显式 equal_weight 基准回测失败，拒绝回退到 group NAV 均值")

    group_nav = pd.DataFrame()
    for g in range(n_groups):
        nav = results.get(f"group_{g}")
        if nav is not None:
            group_nav[g] = nav
    if not group_nav.empty:
        group_nav = group_nav.sort_index().ffill()
        group_nav = group_nav / group_nav.iloc[0]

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
    elif explicit_equal_weight_nav is not None and not long_nav.empty:
        bench_nav = explicit_equal_weight_nav / explicit_equal_weight_nav.iloc[0]
        bench_nav = bench_nav.reindex(long_nav.index).ffill()
        long_nav["benchmark_nav"] = bench_nav
        long_nav["long_relative_nav"] = long_nav["long_nav"] / bench_nav
    elif not long_nav.empty and not group_nav.empty:
        # 旧非 equal_weight 路径的兼容 fallback: 全组 NAV 均值 ≈ 池等权组合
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

    # 多方法全套列 + long_short_returns ({method}_long_nav / _benchmark_nav / _relative_nav /
    # _short_nav / _long_short_nav 缺一不可 — 后端图表与 _long_method_summary_frame 依赖)
    long_short_returns = pd.DataFrame(index=long_nav.index)
    bench_nav_aligned = long_nav.get("benchmark_nav")
    bottom_ret = (
        bottom_aligned.pct_change(fill_method=None).fillna(0.0) if bottom_aligned is not None else None
    )
    for method in long_methods:
        src = results.get(f"group_{n_groups - 1}") if method == "group_top" else results.get(f"long_{method}")
        if src is None:
            continue
        aligned = (src / src.iloc[0]).reindex(long_nav.index).ffill()
        long_nav[f"{method}_long_nav"] = aligned
        method_ret = aligned.pct_change(fill_method=None).fillna(0.0)
        if bench_nav_aligned is not None:
            long_nav[f"{method}_benchmark_nav"] = bench_nav_aligned
            long_nav[f"{method}_relative_nav"] = aligned / bench_nav_aligned
        # 多空用同 method 的对称空头腿; group_top 的对称空头本就是最低分组
        short_src = results.get(f"short_{method}") if method != "group_top" else None
        if short_src is not None:
            short_aligned = (short_src / short_src.iloc[0]).reindex(long_nav.index).ffill()
            long_nav[f"{method}_short_nav"] = short_aligned
            m_short_ret = short_aligned.pct_change(fill_method=None).fillna(0.0)
            long_nav[f"{method}_long_short_nav"] = (1.0 + method_ret - m_short_ret).cumprod()
            long_short_returns[f"{method}_long_short_return"] = method_ret - m_short_ret
        elif bottom_ret is not None:
            long_nav[f"{method}_short_nav"] = bottom_aligned
            long_nav[f"{method}_long_short_nav"] = (1.0 + method_ret - bottom_ret).cumprod()
            long_short_returns[f"{method}_long_short_return"] = method_ret - bottom_ret

    if "long_short_nav" in long_nav.columns:
        long_short_returns["long_short_return"] = long_nav["long_short_nav"].pct_change(fill_method=None).fillna(0.0)

    offset_nav = pd.DataFrame()
    for label in plan.offset_labels:
        nav = results.get(label)
        if nav is not None:
            offset_nav[f"{label}_long_nav"] = nav / nav.iloc[0]
    if long_nav_series is not None and params.rebalance_mode == "fixed_interval":
        offset_nav["offset_0_long_nav"] = long_nav_series / long_nav_series.iloc[0]
    if not offset_nav.empty:
        offset_nav = offset_nav.sort_index().ffill()

    return {
        "long_nav": long_nav,
        "group_nav": group_nav,
        "start_offset_long_nav": offset_nav,
        "long_short_returns": long_short_returns,
        "warnings": list(plan.warnings),
    }
