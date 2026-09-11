"""因子分组回测 — 向量化引擎实现 (与 `rqalpha_group_backtest.run_factor_group_backtests` 同契约)。

一次调用把 N 组 + 多空腿 + 显式等权基准 + 交错偏移的全部等权组合塞进同一个
`run_lightbacktest`, 共享一份行情面板, 秒级完成; 输出 dict 的键与列由
`quant_core.lightbacktest.schedule.assemble_group_backtest_outputs` 统一组装, 与 RQAlpha 路径逐字段一致。
"""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from typing import TYPE_CHECKING, Any

import pandas as pd

from quant_core.lightbacktest.engine import (
    MarketPanels,
    PortfolioSchedule,
    LightBacktestConfig,
    run_lightbacktest,
)
from quant_core.lightbacktest.panels import load_market_panels
from quant_core.lightbacktest.schedule import (
    GroupRunPlan,
    SymbolPolicy,
    assemble_group_backtest_outputs,
    build_group_run_plan,
)
from quant_core.data.rqalpha_bridge.constraints import BacktestConstraints
from quant_core.data.rqalpha_bridge.constraints import SINGLE_SIDE_COST

if TYPE_CHECKING:
    from quant_core.factor.backtest import FactorScoreBacktestParams

__all__ = ["plan_to_schedules", "run_factor_group_backtests_light"]

# 与 RQAlpha 路径 `_run_single(initial_cash=100_000_000)` 同基数, 整手取整的相对影响可比
DEFAULT_INITIAL_CASH = 100_000_000.0


def plan_to_schedules(plan: GroupRunPlan, *, target_gross: float = 1.0) -> list[PortfolioSchedule]:
    """把 label → [(entry_date, members)] 的等权计划翻译成引擎的目标权重事件流。"""
    schedules: list[PortfolioSchedule] = []
    for label, schedule in plan.schedules.items():
        events: list[tuple[pd.Timestamp, dict[str, float]]] = []
        for entry_date, members in schedule:
            if members:
                w = float(target_gross) / len(members)
                events.append((pd.Timestamp(entry_date), {m: w for m in members}))
            else:
                events.append((pd.Timestamp(entry_date), {}))
        schedules.append(PortfolioSchedule(label=label, events=events))
    return schedules


def run_factor_group_backtests_light(
    processed_score: pd.DataFrame,
    *,
    params: "FactorScoreBacktestParams",
    tradeable: pd.DataFrame,
    target_universe: pd.DataFrame | None = None,
    benchmark_close: pd.Series | None = None,
    trade_dates: pd.DatetimeIndex | None = None,
    constraints: BacktestConstraints | Mapping[str, Any] | None = None,
    engine_config: LightBacktestConfig | None = None,
    panels: MarketPanels | None = None,
    market_fields: Mapping[str, str] | None = None,
    data_loader: Callable[[str], pd.DataFrame] | None = None,
    matrix_root: str | None = None,
    target_gross: float = 1.0,
    symbol_policy: SymbolPolicy | None = None,
) -> dict[str, Any]:
    """向量化因子分组回测。

    Returns
    -------
    与 `rqalpha_group_backtest.run_factor_group_backtests` 相同的 dict
    (long_nav / group_nav / start_offset_long_nav / long_short_returns / warnings),
    另附 `engine="vector"`、`engine_diagnostics`、`engine_result` (逐组合逐日 nav/turnover/cost)。
    """
    t0 = time.time()
    bc = constraints if isinstance(constraints, BacktestConstraints) else BacktestConstraints.from_dict(constraints)
    cfg = engine_config or LightBacktestConfig.from_constraints(
        bc,
        initial_cash=DEFAULT_INITIAL_CASH,
        single_side_cost=SINGLE_SIDE_COST,
    )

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
        warnings.append("显式等权基准: 1 个独立向量化全池组合")
    if plan.offset_labels:
        warnings.append(f"交错入场分析: {len(plan.offset_labels)} 个偏移起点")

    if panels is None:
        panels = load_market_panels(
            symbols=plan.universe,
            start=plan.start_date,
            end=plan.end_date,
            constraints=bc,
            config=cfg,
            fields=market_fields,
            data_loader=data_loader,
            matrix_root=matrix_root,
        )
    t_load = time.time() - t0

    schedules = plan_to_schedules(plan, target_gross=target_gross)
    engine_result = run_lightbacktest(
        panels, schedules, cfg, start=plan.start_date, end=plan.end_date,
    )
    t_sim = time.time() - t0 - t_load

    results: dict[str, pd.Series | None] = {}
    for label in plan.labels:
        nav = engine_result.nav[label].dropna().astype(float)
        results[label] = nav if not nav.empty else None
    combined = assemble_group_backtest_outputs(results, plan, params=params, benchmark_close=benchmark_close)
    combined["warnings"] = warnings + [
        f"lightbacktest: {w}" for w in engine_result.diagnostics.get("degraded_constraints", [])
    ]
    combined["benchmark_cache_hit"] = False
    combined["engine"] = "lightbacktest"
    combined["engine_diagnostics"] = {
        **{k: v for k, v in engine_result.diagnostics.items() if k != "warnings"},
        "schedule_warnings": engine_result.diagnostics.get("warnings", []),
        "constraints": bc.to_dict(),
        "n_portfolios": len(schedules),
        "load_seconds": round(t_load, 3),
        "simulate_seconds": round(t_sim, 3),
        "turnover_mean": {k: float(v) for k, v in engine_result.turnover.mean().items()},
        "cost_total": {k: float(v) for k, v in engine_result.cost.sum().items()},
        "rejected_value_total": {k: float(v) for k, v in engine_result.rejected_value.sum().items()},
    }
    combined["engine_result"] = engine_result
    return combined
