"""rqalpha_group_backtest — 因子分组回测 rqalpha 实现

通过 RQAlphaPlusRunner 为每个因子分组 (及多头组合) 跑独立的 rqalpha 等权回测,
替代旧向量化引擎, 产出与 backtest.py 下游兼容的 group_nav / long_nav DataFrame。

设计:
- FactorGroupPortfolio(StrategyBase): 轻量策略, 接收预计算的调仓计划
- run_factor_group_backtests(): 多进程编排器, 并行跑 N 组 + 多头 + 交错偏移
- 调仓日程生成: month_end_schedule / week_end_schedule / fixed_interval_schedule
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import multiprocessing
from concurrent.futures import Future, ProcessPoolExecutor, as_completed
from dataclasses import dataclass
from threading import Lock
from typing import TYPE_CHECKING, Any

import pandas as pd
from rqalpha.apis import order_target_percent, order_target_value, update_universe

from quant_core.data.rqalpha_bridge import BacktestConstraints
from quant_core.data.rqalpha_bridge.cost import SINGLE_SIDE_COST
from quant_core.data.rqalpha_bridge.field_mapping import to_obid
from quant_core.factor.backtest import (
    _group_labels, _mask_like, _select_long_members, _select_short_members,
)
from quant_core.strategy import RQAlphaPlusRunner, StrategyBase

if TYPE_CHECKING:
    from quant_core.factor.backtest import FactorScoreBacktestParams

logger = logging.getLogger(__name__)

_EXPLICIT_EQUAL_WEIGHT_BENCHMARKS = frozenset({"equal_weight", "ew"})
_RUNNING_TOTAL_REL_TOL = 1e-12
_RUNNING_TOTAL_ABS_TOL = 1e-8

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


class _RunningTotalInvariantError(RuntimeError):
    """增量总值与账户事实值不一致，必须中止当前回测。"""


# ---------------------------------------------------------------------------
# Strategy
# ---------------------------------------------------------------------------


def _order_target_percent_with_running_total(
    account: Any,
    order_book_id: str,
    target_percent: float,
    running_total: float,
) -> float:
    """按逐单更新的组合总值提交目标仓位，避免重复扫描全部持仓。

    ``order_target_percent`` 每次都会重新计算 ``account.total_value``。在
    RQAlpha 股票账户的顺序下单期间，一笔订单已入账的可见变化只来自
    账户总资金和该股票权益，因而可用两者的实际前后增量更新下一笔
    订单的组合总值。部分成交按实际增量计入；拒单、无成交或仅冻结资金时
    两项增量均为零。
    """
    cash_before = account.total_cash
    equity_before = account.get_position(order_book_id).equity
    order_target_value(order_book_id, running_total * target_percent)
    cash_after = account.total_cash
    equity_after = account.get_position(order_book_id).equity
    return running_total + (cash_after - cash_before) + (equity_after - equity_before)


def _assert_running_total_matches_account(
    account: Any,
    running_total: float,
) -> None:
    """在一次调仓末验证增量总值与账户事实值一致。

    通过时默认无输出；如果未知 broker/mod 在下单期间改变了其他持仓或
    账户分量，立即失败，不得用事实值修正后继续。
    """
    actual_total = float(account.total_value)
    incremental_total = float(running_total)
    if not (
        math.isfinite(actual_total)
        and math.isfinite(incremental_total)
        and math.isclose(
            incremental_total,
            actual_total,
            rel_tol=_RUNNING_TOTAL_REL_TOL,
            abs_tol=_RUNNING_TOTAL_ABS_TOL,
        )
    ):
        raise _RunningTotalInvariantError(
            "running-total invariant violated after rebalance: "
            f"incremental_total={incremental_total:.17g}, "
            f"account.total_value={actual_total:.17g}, "
            f"delta={incremental_total - actual_total:.17g}"
        )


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
        use_running_total_optimization: bool = False,
    ) -> None:
        """
        Parameters
        ----------
        schedule : [(entry_date, [obid, ...]), ...]
            按日期排序的调仓计划, obid 为 rqalpha 格式 (如 '000001.XSHE')
        target_gross : float
            组合总仓位目标 (1.0 = 满仓, 0.98 = 留 2% 现金缓冲)
        use_running_total_optimization : bool
            显式 opt-in 的逐单总值增量路径；默认 False 保持旧
            ``order_target_percent`` 调用语义。
        """
        self.schedule = schedule
        self.target_gross = target_gross
        self.use_running_total_optimization = use_running_total_optimization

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
            if self.use_running_total_optimization:
                account = context.stock_account
                running_total = account.total_value
                for obid in members:
                    running_total = _order_target_percent_with_running_total(
                        account,
                        obid,
                        w,
                        running_total,
                    )
                _assert_running_total_matches_account(account, running_total)
            else:
                for obid in members:
                    order_target_percent(obid, w)


# ---------------------------------------------------------------------------
# Schedule generators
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
    """Build an official calendar-period-end schedule from a full trade calendar.

    A score is eligible only when it exists on the exchange calendar's exact
    month/week end.  Missing or truncated period-end scores are skipped rather
    than silently falling back to an earlier observation.
    """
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
    """月末调仓日程: 完整交易日历的月末且当日有 score, T+entry_lag 入场。

    Returns
    -------
    [(signal_date, entry_date), ...] 按日期排序
    """
    return _calendar_period_end_schedule(
        score_dates,
        trade_dates,
        mode="month_end",
        entry_lag=entry_lag,
    )


def week_end_schedule(
    score_dates: pd.DatetimeIndex,
    trade_dates: pd.DatetimeIndex,
    entry_lag: int = 1,
) -> list[tuple[pd.Timestamp, pd.Timestamp]]:
    """周末调仓日程: 完整交易日历的 ISO 周末且当日有 score, T+entry_lag 入场。"""
    return _calendar_period_end_schedule(
        score_dates,
        trade_dates,
        mode="week_end",
        entry_lag=entry_lag,
    )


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
    score_dates = _normalize_schedule_dates(score_dates)
    trade_dates = _normalize_schedule_dates(trade_dates)
    trade_set = set(trade_dates)
    valid_signal_dates = sorted(d for d in score_dates if d in trade_set)
    if not valid_signal_dates:
        return []

    if offset >= len(valid_signal_dates):
        return []
    sequence = valid_signal_dates[offset::period]

    return _entry_pairs(sequence, trade_dates, entry_lag)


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
    matrix_preload: dict[str, Any] | None = None
    target_gross: float = 1.0
    use_running_total_optimization: bool = False


@dataclass(frozen=True)
class _EqualWeightRunKey:
    """显式等权基准的完整计算身份（label 仅是输出坐标，故不入 key）。"""

    schedule: tuple[tuple[str, tuple[str, ...]], ...]
    start_date: str
    end_date: str
    universe: tuple[str, ...]
    matrix_root: str | None
    matrix_preload_sha256: str | None
    target_gross: float
    use_running_total_optimization: bool
    execution_contract: str = "rqalpha_equal_weight_v2"


def _preload_spec_sha256(spec: dict[str, Any] | None) -> str | None:
    if spec is None:
        return None
    payload = json.dumps(
        spec,
        ensure_ascii=False,
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _equal_weight_run_key(spec: _RunSpec) -> _EqualWeightRunKey:
    if spec.label != "benchmark_equal_weight":
        raise ValueError(f"single-flight 仅接受显式等权基准，got {spec.label!r}")
    return _EqualWeightRunKey(
        schedule=tuple(
            (date, tuple(members)) for date, members in spec.schedule
        ),
        start_date=spec.start_date,
        end_date=spec.end_date,
        universe=tuple(spec.universe),
        matrix_root=spec.matrix_root,
        matrix_preload_sha256=_preload_spec_sha256(spec.matrix_preload),
        target_gross=float(spec.target_gross),
        use_running_total_optimization=spec.use_running_total_optimization,
    )


class EqualWeightSingleFlight:
    """同一批次内对完全相同的显式等权 ``_RunSpec`` 只提交一次。

    缓存只保存当前 coordinator 生命周期里的 Future，不读取或写入磁盘；
    因此不会跨代码、matrix 或运行环境复用旧结果。失败 Future 会从索引中
    移除，使后续调用可以原样重试。
    """

    def __init__(self) -> None:
        self._lock = Lock()
        self._futures: dict[
            _EqualWeightRunKey,
            Future[tuple[str, pd.Series | None]],
        ] = {}

    def submit(
        self,
        executor: ProcessPoolExecutor,
        spec: _RunSpec,
    ) -> tuple[Future[tuple[str, pd.Series | None]], bool]:
        key = _equal_weight_run_key(spec)
        with self._lock:
            existing = self._futures.get(key)
            if existing is not None:
                return existing, True
            future = executor.submit(_run_single, spec)
            self._futures[key] = future

        def evict_failed(done: Future[tuple[str, pd.Series | None]]) -> None:
            try:
                returned_label, nav = done.result()
                failed = (
                    returned_label != spec.label
                    or nav is None
                    or nav.empty
                )
            except BaseException:
                failed = True
            if failed:
                with self._lock:
                    if self._futures.get(key) is done:
                        self._futures.pop(key, None)

        future.add_done_callback(evict_failed)
        return future, False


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
        use_running_total_optimization=spec.use_running_total_optimization,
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
            # P13 费率显式固化，不依赖 runner 未来默认值。
            single_side_cost=SINGLE_SIDE_COST,
            use_flat_rate_cost=True,
            constraints=BacktestConstraints.optimistic(),
            stock_fields=STOCK_FIELDS,
            listed_date_mapping=LISTED_DATE_MAPPING,
            log_level="error",
            matrix_root=spec.matrix_root,
            matrix_preload=spec.matrix_preload,
            callback_exception_types=(
                (_RunningTotalInvariantError,)
                if spec.use_running_total_optimization
                else ()
            ),
        )
        nav = result.nav.nav.dropna().astype(float)
        nav.index = pd.to_datetime(nav.index)
        return spec.label, nav
    except _RunningTotalInvariantError:
        logger.exception("running-total invariant failed for %s", spec.label)
        raise
    except Exception:
        logger.exception("rqalpha run failed for %s", spec.label)
        return spec.label, None


# ---------------------------------------------------------------------------
# Orchestrator
# ---------------------------------------------------------------------------


def _validate_shared_rqalpha_executor(
    executor: ProcessPoolExecutor,
) -> None:
    """Fail fast unless a caller-owned pool preserves RQAlpha isolation.

    RQAlpha keeps mutable module and API-dispatch state inside a process.  A
    shared coordinator pool is therefore safe only when workers are spawned
    from a clean interpreter and retired after exactly one task.  The internal
    default pool below already enforces both properties; this guard applies the
    same contract to an externally supplied pool before any work is submitted.
    """
    if not isinstance(executor, ProcessPoolExecutor):
        raise TypeError(
            "executor must be concurrent.futures.ProcessPoolExecutor "
            "configured with spawn and max_tasks_per_child=1"
        )

    context = getattr(executor, "_mp_context", None)
    start_method = (
        context.get_start_method()
        if context is not None and hasattr(context, "get_start_method")
        else None
    )
    if start_method != "spawn":
        raise ValueError(
            "shared RQAlpha executor must use multiprocessing spawn context"
        )

    max_tasks_per_child = getattr(executor, "_max_tasks_per_child", None)
    if max_tasks_per_child != 1 or isinstance(max_tasks_per_child, bool):
        raise ValueError(
            "shared RQAlpha executor must set max_tasks_per_child=1; "
            "reusable worker processes are not supported"
        )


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
    side: str = "long",
) -> list[tuple[pd.Timestamp, list[str]]]:
    """为多头 / 空头组合生成调仓计划。

    `side="short"` 时用 `_select_short_members` 取对称的一侧 (2026-09-04:
    多空两腿定义必须一致 —— `topN` 多头对 `topN` 空头, 不再拿整组当空头)。
    """
    select = _select_long_members if side == "long" else _select_short_members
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

        members = select(score_eligible, labels, long_method)
        obids = [to_obid(s) for s in members if _is_valid_stock(s)]
        schedule.append((entry_date, obids))

    return schedule


def _build_equal_weight_schedule(
    processed_score: pd.DataFrame,
    tradeable: pd.DataFrame,
    target_universe: pd.DataFrame | None,
    signal_entry_pairs: list[tuple[pd.Timestamp, pd.Timestamp]],
) -> list[tuple[pd.Timestamp, list[str]]]:
    """为显式全池等权基准生成独立调仓计划。"""
    tradeable_mask = _mask_like(
        tradeable,
        processed_score.index,
        processed_score.columns,
        default=False,
    )
    target_mask = _mask_like(
        target_universe,
        processed_score.index,
        processed_score.columns,
        default=True,
    )

    schedule: list[tuple[pd.Timestamp, list[str]]] = []
    for signal_date, entry_date in signal_entry_pairs:
        if signal_date not in processed_score.index:
            continue
        eligible = processed_score.loc[signal_date].notna()
        if signal_date in tradeable_mask.index:
            eligible &= tradeable_mask.loc[signal_date].reindex(eligible.index).fillna(False)
        if signal_date in target_mask.index:
            eligible &= target_mask.loc[signal_date].reindex(eligible.index).fillna(False)
        members = sorted(
            {
                to_obid(symbol)
                for symbol in eligible.index[eligible]
                if _is_valid_stock(symbol)
            }
        )
        schedule.append((entry_date, members))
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
    params: FactorScoreBacktestParams,
    tradeable: pd.DataFrame,
    target_universe: pd.DataFrame | None = None,
    benchmark_close: pd.Series | None = None,
    trade_dates: pd.DatetimeIndex | None = None,
    matrix_root: str | None = None,
    matrix_preload: dict[str, Any] | None = None,
    max_workers: int | None = None,
    executor: ProcessPoolExecutor | None = None,
    equal_weight_cache: EqualWeightSingleFlight | None = None,
    use_running_total_optimization: bool = False,
) -> dict[str, Any]:
    """多进程并行运行 rqalpha 分组回测。

    ``executor`` 如由调用方共享，必须是 ``spawn`` 上下文且
    ``max_tasks_per_child=1`` 的 :class:`ProcessPoolExecutor`。这是 RQAlpha
    进程状态隔离契约，不满足时会在构建调仓计划前立即失败。

    Returns
    -------
    dict with keys:
        - "long_nav": DataFrame (long_nav, benchmark_nav, long_relative_nav, long_short_nav, ...)
        - "group_nav": DataFrame (columns 0..N-1, cumulative NAV per group)
        - "start_offset_long_nav": DataFrame (columns offset_0..offset_K, only for fixed_interval)
        - "long_short_returns": DataFrame
        - "warnings": list[str]
    """
    if executor is not None:
        _validate_shared_rqalpha_executor(executor)

    warnings: list[str] = []
    n_groups = int(params.n_groups)
    direction = params.direction
    entry_lag = int(params.entry_lag)

    score_dates = pd.DatetimeIndex(processed_score.index[processed_score.notna().any(axis=1)])
    schedule_trade_dates = _normalize_schedule_dates(
        trade_dates if trade_dates is not None else tradeable.index
    )
    if schedule_trade_dates.empty:
        raise ValueError("tradeable 面板为空, 无法确定交易日历")

    start_str = params.start or str(score_dates.min())[:10]
    end_str = params.end or str(score_dates.max())[:10]

    # 生成主调仓日程
    if params.rebalance_mode == "month_end":
        primary_pairs = month_end_schedule(score_dates, schedule_trade_dates, entry_lag)
        warnings.append(f"月末调仓: {len(primary_pairs)} 个调仓点")
    elif params.rebalance_mode == "week_end":
        primary_pairs = week_end_schedule(score_dates, schedule_trade_dates, entry_lag)
        warnings.append(f"周末调仓: {len(primary_pairs)} 个调仓点")
    else:
        period = int(params.rebalance_period)
        primary_pairs = fixed_interval_schedule(
            score_dates,
            schedule_trade_dates,
            period,
            offset=0,
            entry_lag=entry_lag,
        )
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
            matrix_preload=matrix_preload,
            use_running_total_optimization=use_running_total_optimization,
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
            matrix_preload=matrix_preload,
            use_running_total_optimization=use_running_total_optimization,
        ))
        # 对称空头腿: topN 多头 → topN 空头 (最低 N 只), 与多头同一套调仓/费率口径
        short_schedule = _build_long_schedule(
            processed_score, tradeable, target_universe, primary_pairs, n_groups, method,
            side="short",
        )
        specs.append(_RunSpec(
            label=f"short_{method}",
            schedule=_schedule_to_serializable(short_schedule),
            start_date=start_str,
            end_date=end_str,
            universe=universe,
            matrix_root=matrix_root,
            matrix_preload=matrix_preload,
            use_running_total_optimization=use_running_total_optimization,
        ))

    explicit_equal_weight = (
        benchmark_close is None
        and str(params.benchmark or "").strip().lower() in _EXPLICIT_EQUAL_WEIGHT_BENCHMARKS
    )
    benchmark_specs: list[_RunSpec] = []
    if explicit_equal_weight:
        benchmark_schedule = _build_equal_weight_schedule(
            processed_score,
            tradeable,
            target_universe,
            primary_pairs,
        )
        benchmark_specs.append(_RunSpec(
            label="benchmark_equal_weight",
            schedule=_schedule_to_serializable(benchmark_schedule),
            start_date=start_str,
            end_date=end_str,
            universe=universe,
            matrix_root=matrix_root,
            matrix_preload=matrix_preload,
            use_running_total_optimization=use_running_total_optimization,
        ))
        warnings.append("显式等权基准: 1 个独立 RQAlpha 全池组合")

    # 交错偏移 (仅 fixed_interval 模式)
    offset_specs: list[_RunSpec] = []
    if params.rebalance_mode == "fixed_interval":
        period = int(params.rebalance_period)
        for offset in range(1, period):
            offset_pairs = fixed_interval_schedule(
                score_dates,
                schedule_trade_dates,
                period,
                offset=offset,
                entry_lag=entry_lag,
            )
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
                matrix_preload=matrix_preload,
                use_running_total_optimization=use_running_total_optimization,
            ))
        if offset_specs:
            warnings.append(f"交错入场分析: {len(offset_specs)} 个偏移起点")

    all_specs = specs + offset_specs + benchmark_specs
    logger.info("因子分组回测: %d 次 rqalpha 运行 (%d 组 + %d 多头 + %d 偏移 + %d 基准)",
                len(all_specs), n_groups, len(specs) - n_groups, len(offset_specs), len(benchmark_specs))

    # 并行执行。默认仍为每次调用自建进程池，保持旧调用方行为；批量研究
    # 可以显式传入满足同一隔离契约的共享 ProcessPoolExecutor，让多个
    # 独立 score 回测共用一条全局任务队列，避免每个局部池只剩一个慢
    # 任务时其余 CPU 全部空闲。
    results: dict[str, pd.Series | None] = {}
    if max_workers is None:
        import os
        max_workers = max(1, min(8, (os.cpu_count() or 4) - 2))

    benchmark_cache_hit = False

    def collect(pool: ProcessPoolExecutor) -> None:
        nonlocal benchmark_cache_hit
        futures: dict[Future[tuple[str, pd.Series | None]], str] = {}
        for spec in all_specs:
            if equal_weight_cache is not None and spec.label == "benchmark_equal_weight":
                future, cache_hit = equal_weight_cache.submit(pool, spec)
                benchmark_cache_hit = benchmark_cache_hit or cache_hit
            else:
                future = pool.submit(_run_single, spec)
            futures[future] = spec.label
        for future in as_completed(futures):
            returned_label, nav = future.result()
            label = futures[future]
            if returned_label != label:
                raise RuntimeError(
                    "RQAlpha 子任务 label 漂移: "
                    f"expected={label!r}, actual={returned_label!r}"
                )
            results[label] = nav

    if executor is None:
        with ProcessPoolExecutor(
            max_workers=max_workers,
            mp_context=multiprocessing.get_context("spawn"),
            max_tasks_per_child=1,
        ) as pool:
            collect(pool)
    else:
        collect(executor)

    explicit_equal_weight_nav = results.get("benchmark_equal_weight")
    if explicit_equal_weight and (
        explicit_equal_weight_nav is None or explicit_equal_weight_nav.empty
    ):
        raise RuntimeError("显式 equal_weight 基准回测失败，拒绝回退到 group NAV 均值")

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
    elif explicit_equal_weight_nav is not None and not long_nav.empty:
        bench_nav = explicit_equal_weight_nav / explicit_equal_weight_nav.iloc[0]
        bench_nav = bench_nav.reindex(long_nav.index).ffill()
        long_nav["benchmark_nav"] = bench_nav
        long_nav["long_relative_nav"] = long_nav["long_nav"] / bench_nav
    elif not long_nav.empty and not group_nav.empty:
        # 旧非 equal_weight 路径的兼容 fallback
        # (与旧引擎 _window_buy_hold_returns 语义对齐):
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
        # 2026-09-04: 多空用**同 method 的对称空头腿**, 不再一律拿最低分组当空头。
        # group_top 没有独立空头 run —— 它的对称空头本就是最低分组, 沿用 bottom_ret。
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
        offset_nav["offset_0_long_nav"] = rebased
    if not offset_nav.empty:
        offset_nav = offset_nav.sort_index().ffill()

    return {
        "long_nav": long_nav,
        "group_nav": group_nav,
        "start_offset_long_nav": offset_nav,
        "long_short_returns": long_short_returns,
        "warnings": warnings,
        "benchmark_cache_hit": benchmark_cache_hit,
    }
