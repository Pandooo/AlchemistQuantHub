"""rqalpha_group_backtest — 因子分组回测 rqalpha 实现

通过 RQAlphaPlusRunner 为每个因子分组 (及多头组合) 跑独立的 rqalpha 等权回测,
产出与 backtest.py 下游兼容的 group_nav / long_nav DataFrame。

设计:
- FactorGroupPortfolio(StrategyBase): 轻量策略, 接收预计算的调仓计划
- run_factor_group_backtests(): 多进程编排器, 并行跑 N 组 + 多头 + 交错偏移
- 调仓日程 / 成员计划 / 产物组装住在 `quant_core.lightbacktest.schedule` (与向量化引擎
  `quant_core.lightbacktest.factor_groups` 共用, 两条执行路径只在撮合本身有差异);
  本模块保留同名 re-export 以兼容旧 import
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

from quant_core.data.rqalpha_bridge.field_mapping import to_obid  # noqa: F401 - 旧调用方 (us_abcm) 会读/改本模块的 to_obid
from quant_core.factor.backtest import (  # noqa: F401 - re-export for backward compatibility
    _group_labels,
    _mask_like,
    _select_long_members,
    _select_short_members,
)
from quant_core.lightbacktest.schedule import (  # noqa: F401 - re-export for backward compatibility
    EXPLICIT_EQUAL_WEIGHT_BENCHMARKS as _EXPLICIT_EQUAL_WEIGHT_BENCHMARKS,
    SymbolPolicy,
    _all_universe_from_score,
    _build_equal_weight_schedule,
    _build_group_schedules,
    _build_long_schedule,
    _calendar_period_end_schedule,
    _entry_pairs,
    _is_valid_stock,
    _normalize_schedule_dates,
    _schedule_to_serializable,
    assemble_group_backtest_outputs,
    build_group_run_plan,
    fixed_interval_schedule,
    month_end_schedule,
    week_end_schedule,
)
from quant_core.data.rqalpha_bridge import BacktestConstraints
from quant_core.data.rqalpha_bridge.cost import SINGLE_SIDE_COST
from quant_core.strategy import RQAlphaPlusRunner, StrategyBase

if TYPE_CHECKING:
    from quant_core.factor.backtest import FactorScoreBacktestParams

logger = logging.getLogger(__name__)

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
    constraints: dict[str, Any] | None = None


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
    constraints_sha256: str | None = None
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
        constraints_sha256=_preload_spec_sha256(spec.constraints),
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
    constraints = (
        BacktestConstraints.from_dict(spec.constraints)
        if spec.constraints
        else BacktestConstraints.optimistic()
    )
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
            constraints=constraints,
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
    constraints: BacktestConstraints | dict[str, Any] | None = None,
    symbol_policy: SymbolPolicy | None = None,
) -> dict[str, Any]:
    """多进程并行运行 rqalpha 分组回测。

    ``symbol_policy`` 决定哪些列算证券、列名如何归一 (默认 A 股规则); 不传时读取**本模块**当前的
    ``_is_valid_stock`` / ``to_obid``, 所以旧调用方对本模块做的 monkeypatch (美股链) 仍然生效。

    ``executor`` 如由调用方共享，必须是 ``spawn`` 上下文且
    ``max_tasks_per_child=1`` 的 :class:`ProcessPoolExecutor`。这是 RQAlpha
    进程状态隔离契约，不满足时会在构建调仓计划前立即失败。

    ``constraints`` 为 None 时保持历史行为 (``BacktestConstraints.optimistic()``,
    涨跌停 / 停牌 / 成交量全关); 传入即透传到每个 RQAlpha 子进程。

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

    if symbol_policy is None:
        symbol_policy = SymbolPolicy(is_valid=globals()["_is_valid_stock"], normalize=globals()["to_obid"])
    plan = build_group_run_plan(
        processed_score,
        params=params,
        tradeable=tradeable,
        target_universe=target_universe,
        benchmark_close=benchmark_close,
        trade_dates=trade_dates,
        symbol_policy=symbol_policy,
    )
    warnings = list(plan.warnings)
    if plan.explicit_equal_weight:
        warnings.append("显式等权基准: 1 个独立 RQAlpha 全池组合")
    if plan.offset_labels:
        warnings.append(f"交错入场分析: {len(plan.offset_labels)} 个偏移起点")

    constraints_dict: dict[str, Any] | None = None
    if constraints is not None:
        bc = constraints if isinstance(constraints, BacktestConstraints) else BacktestConstraints.from_dict(constraints)
        constraints_dict = bc.to_dict()

    all_specs = [
        _RunSpec(
            label=label,
            schedule=_schedule_to_serializable(schedule),
            start_date=plan.start_date,
            end_date=plan.end_date,
            universe=plan.universe,
            matrix_root=matrix_root,
            matrix_preload=matrix_preload,
            use_running_total_optimization=use_running_total_optimization,
            constraints=constraints_dict,
        )
        for label, schedule in plan.schedules.items()
    ]
    n_groups = plan.n_groups
    logger.info(
        "因子分组回测: %d 次 rqalpha 运行 (%d 组 + %d 多空腿 + %d 偏移 + %d 基准)",
        len(all_specs), n_groups,
        sum(1 for s in all_specs if s.label.startswith(("long_", "short_"))),
        len(plan.offset_labels), int(plan.explicit_equal_weight),
    )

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

    combined = assemble_group_backtest_outputs(results, plan, params=params, benchmark_close=benchmark_close)
    combined["warnings"] = warnings
    combined["benchmark_cache_hit"] = benchmark_cache_hit
    combined["engine"] = "rqalpha"
    return combined
