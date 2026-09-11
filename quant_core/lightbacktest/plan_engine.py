"""LightBacktestPlanEngine — 策略侧目标持仓事件流 (HoldingPlan) 的向量化执行引擎。

接口对齐 `RQAlphaPlusRunner.run(strategy, **kwargs) -> BacktestResult` 的子集, 因此可以直接
作为 `HoldingPlanBacktestRunner(engine=LightBacktestPlanEngine())` 的引擎, 复用中继 (续算 / 回滚 /
历史拼接) 全部逻辑; 日终检查点按中继约定写到 `state_versions/{portfolio,broker}/<date>.bin`,
策略侧 `strategy_state/<date>.json` 通过 `_HoldingPlanStrategy` 的 checkpoint_callback 落盘。

只执行**目标持仓**: 接受 `HoldingPlan`、`_HoldingPlanStrategy` (中继包装) 或带
`holding_plan` 属性的对象; 事件驱动 (`handle_bar`) 策略仍走 RQAlphaPlusRunner。
"""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Callable, Mapping
from datetime import date, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from quant_core.lightbacktest.engine import (
    QUANTITY,
    WEIGHT,
    MarketPanels,
    PortfolioSchedule,
    LightBacktestConfig,
    run_lightbacktest,
)
from quant_core.lightbacktest.panels import load_market_panels
from quant_core.data.rqalpha_bridge.constraints import BacktestConstraints
from quant_core.data.rqalpha_bridge.constraints import SINGLE_SIDE_COST
from quant_core.data.rqalpha_bridge.field_mapping import to_obid
from quant_core.strategy.holding_plan import HoldingEvent, HoldingPlan, TargetType
from quant_core.strategy.nav_frame import NavFrame
from quant_core.strategy.rqalpha_runner import BacktestResult

__all__ = ["LightBacktestPlanEngine"]

_STATE_KEYS = ("portfolio", "broker")
_IGNORED_RQALPHA_KWARGS = {
    "frequency", "matching_type", "slippage_model", "commission_multiplier", "tax_multiplier",
    "stock_t1", "dividend_reinvestment", "validate_cash", "strategy_name", "output_file",
    "report_save_path", "log_level", "plot", "plot_save_file", "matrix_preload", "listed_date_mapping",
    "structured_bar_cache_size", "callback_exception_types", "checkpoint_save_keys",
    "checkpoint_restore_keys", "extra_config", "extra_mods", "stock_starting_cash", "future_starting_cash",
}


def _as_date(value: Any) -> date:
    return pd.Timestamp(value).date()


def _write_bytes_atomic(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(payload)
    os.replace(tmp, path)
    checksum = path.with_suffix(f"{path.suffix}.sha256")
    checksum_tmp = checksum.with_name(checksum.name + ".tmp")
    checksum_tmp.write_text(hashlib.sha256(payload).hexdigest(), encoding="ascii")
    os.replace(checksum_tmp, checksum)


def _read_state(root: Path, key: str, load_date: date) -> dict[str, Any] | None:
    key_dir = root / "state_versions" / key
    if not key_dir.is_dir():
        return None
    candidates = [p for p in key_dir.glob("*.bin") if p.stem <= load_date.isoformat()]
    if not candidates:
        return None
    selected = max(candidates, key=lambda p: p.stem)
    payload = selected.read_bytes()
    checksum = selected.with_suffix(f"{selected.suffix}.sha256")
    if checksum.exists():
        expected = checksum.read_text(encoding="ascii").strip()
        if hashlib.sha256(payload).hexdigest() != expected:
            raise ValueError(f"检查点校验失败: {selected}")
    try:
        state = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(
            f"检查点 {selected} 不是 lightbacktest 引擎写出的状态 (RQAlpha 原生 pickle?), 拒绝混用引擎续算"
        ) from exc
    if not isinstance(state, dict) or state.get("engine") != "lightbacktest":
        raise ValueError(f"检查点 {selected} 不是 lightbacktest 引擎写出的状态, 拒绝混用引擎续算")
    return state


class LightBacktestPlanEngine:
    """目标持仓事件流的向量化执行引擎 (`RQAlphaPlusRunner` 的轻量替身)。"""

    runner_name = "lightbacktest_plan_engine"

    def __init__(
        self,
        *,
        market_fields: Mapping[str, str] | None = None,
        data_loader: Callable[[str], pd.DataFrame] | None = None,
        matrix_root: str | None = None,
        engine_config: LightBacktestConfig | None = None,
        panel_buffer_days: int = 30,
    ) -> None:
        self.market_fields = dict(market_fields or {})
        self.data_loader = data_loader
        self.matrix_root = matrix_root
        self.engine_config = engine_config
        self.panel_buffer_days = int(panel_buffer_days)

    # ------------------------------------------------------------------
    @staticmethod
    def _extract_plan(strategy: Any) -> tuple[tuple[HoldingEvent, ...], dict[str, Any], Callable | None]:
        """返回 (obid 口径事件, resume_state, checkpoint_callback)。"""
        if isinstance(strategy, HoldingPlan):
            events = tuple(
                HoldingEvent(
                    execution_date=e.execution_date,
                    targets={to_obid(s): v for s, v in e.targets.items()},
                    target_type=e.target_type,
                    event_id=e.event_id,
                )
                for e in strategy.events
            )
            return events, {}, None
        if hasattr(strategy, "_events") and hasattr(strategy, "_resume_state"):
            return tuple(strategy._events), dict(strategy._resume_state or {}), getattr(strategy, "_checkpoint_callback", None)
        plan = getattr(strategy, "holding_plan", None)
        if callable(plan) and not isinstance(plan, HoldingPlan):
            plan = plan()
        if isinstance(plan, HoldingPlan):
            return LightBacktestPlanEngine._extract_plan(plan)
        raise TypeError(
            "LightBacktestPlanEngine 只执行目标持仓事件流 (HoldingPlan / HoldingPlanBacktestRunner 包装); "
            "事件驱动 (handle_bar) 策略请用 RQAlphaPlusRunner"
        )

    def contract(self) -> dict[str, Any]:
        """引擎实例级语义配置 (进中继合约指纹: 换滑点/整手/复权/退市清算/行情字段必然全量重算)。"""
        return {
            "engine_config": dict(self.engine_config.__dict__) if self.engine_config is not None else None,
            "market_fields": dict(self.market_fields),
            "matrix_root": self.matrix_root,
            "panel_buffer_days": self.panel_buffer_days,
            "data_loader": None if self.data_loader is None else getattr(self.data_loader, "__qualname__", repr(self.data_loader)),
        }

    @staticmethod
    def _merge_config(
        constraints: BacktestConstraints,
        explicit: LightBacktestConfig | Mapping[str, Any] | None,
        **forced: Any,
    ) -> LightBacktestConfig:
        """约束开关以 `constraints` 为准, `explicit` 只贡献用户显式改过的执行细节 (与默认值不同的字段);
        避免"SPEC 声明 realistic 但 engine_config 把涨跌停/停牌/成交量整体覆盖成关"的静默失效。"""
        overrides: dict[str, Any] = {}
        if isinstance(explicit, LightBacktestConfig):
            defaults = LightBacktestConfig()
            overrides = {k: v for k, v in explicit.__dict__.items() if v != getattr(defaults, k)}
        elif explicit:
            overrides = dict(explicit)
        overrides.update(forced)
        return LightBacktestConfig.from_constraints(constraints, **overrides)

    @staticmethod
    def _stock_fields_to_market_fields(stock_fields: Mapping[str, str] | None) -> dict[str, str]:
        if not stock_fields:
            return {}
        mapping = {"close": "close", "adj_factor": "adj_factor", "open": "open", "volume": "volume", "prev_close": "prev_close"}
        return {mapping[k]: v for k, v in stock_fields.items() if k in mapping and v}

    # ------------------------------------------------------------------
    def run(
        self,
        strategy: Any,
        *,
        start_date: Any,
        end_date: Any,
        initial_cash: float = 1_000_000.0,
        universe: Any = None,
        benchmark: str | None = None,
        benchmark_close: pd.Series | None = None,
        index_fields: Mapping[str, str] | None = None,
        constraints: Any = None,
        single_side_cost: float | None = None,
        use_flat_rate_cost: bool = True,
        stock_fields: Mapping[str, str] | None = None,
        matrix_root: str | None = None,
        init_positions: Mapping[str, float] | None = None,
        checkpoint_path: str | None = None,
        checkpoint_load_date: Any = None,
        engine_config: LightBacktestConfig | None = None,
        **rqalpha_kwargs: Any,
    ) -> BacktestResult:
        """执行目标持仓事件流, 返回与 RQAlphaPlusRunner 同构的 `BacktestResult`。

        与 RQAlphaPlusRunner.run 同名的参数语义一致; 仅 RQAlpha 有意义的参数 (撮合类型、
        乘数费率、输出文件等) 被忽略并记入 `summary["ignored_kwargs"]`, 未知参数直接报错。
        """
        unknown = set(rqalpha_kwargs) - _IGNORED_RQALPHA_KWARGS
        if unknown:
            raise TypeError(f"LightBacktestPlanEngine.run 收到未知参数: {sorted(unknown)}")
        if not use_flat_rate_cost:
            raise ValueError("向量化引擎只支持平台单边固定费率 (use_flat_rate_cost=True)")

        events, resume_state, checkpoint_callback = self._extract_plan(strategy)
        start = _as_date(start_date)
        end = _as_date(end_date)
        if end < start:
            raise ValueError("end_date 早于 start_date")
        bc = constraints if isinstance(constraints, BacktestConstraints) else BacktestConstraints.from_dict(constraints)
        rate = SINGLE_SIDE_COST if single_side_cost is None else float(single_side_cost)
        cfg = self._merge_config(
            bc,
            engine_config if engine_config is not None else self.engine_config,
            initial_cash=float(initial_cash),
            single_side_cost=rate,
            retry_pending=True,
            record_positions=True,
            record_trades=True,
        )
        cfg.validate()

        # ── 期初状态 (检查点 / 显式底仓) ──
        positions0: dict[str, float] = {to_obid(k): float(v) for k, v in (init_positions or {}).items()}
        cash0 = float(initial_cash)
        restored: dict[str, Any] | None = None
        prev_total_value: float | None = None
        if checkpoint_path and checkpoint_load_date is not None:
            restored = _read_state(Path(checkpoint_path), "portfolio", _as_date(checkpoint_load_date))
            if restored is None:
                raise FileNotFoundError(f"检查点 {checkpoint_load_date} 不存在于 {checkpoint_path}")
            positions0 = {str(k): float(v) for k, v in restored.get("positions", {}).items()}
            cash0 = float(restored["cash"])
            if abs(float(restored.get("initial_cash", initial_cash)) - float(initial_cash)) > 1e-6:
                raise ValueError("检查点的 initial_cash 与本次不一致, 净值基数无法衔接")
            if restored.get("total_value") is not None:
                prev_total_value = float(restored["total_value"])

        # ── 事件 → 单组合目标持仓事件流 ──
        kinds = {TargetType(e.target_type) for e in events}
        if len(kinds) > 1:
            raise ValueError("向量化引擎不支持同一计划内混用 weight / quantity 目标")
        kind = QUANTITY if kinds == {TargetType.QUANTITY} else WEIGHT
        last_event_date = resume_state.get("last_event_date")
        last_event_date = _as_date(last_event_date) if last_event_date else None
        if last_event_date is None and restored is not None and restored.get("last_event_date"):
            # 裸 HoldingPlan 走检查点续算 (无中继 resume_state): 已执行到哪个事件由检查点自己记着,
            # 否则段起点之前的事件会被当作"未执行"在段首日重放一次 (多一次换仓和费用)
            last_event_date = _as_date(restored["last_event_date"])
        unapplied = [e for e in events if last_event_date is None or e.execution_date > last_event_date]
        window_events = [e for e in unapplied if start <= e.execution_date <= end]
        # 段起点之前已到期但尚未执行的事件: 与 RQAlpha 中继 _advance_event 一致, 首根 bar 应用最近一个
        # (只回测长计划的最近一段时不至于空仓到下一个事件)
        carry_over = [e for e in unapplied if e.execution_date < start]
        carried: HoldingEvent | None = carry_over[-1] if carry_over else None
        # 事件日不是交易日时顺延到下一交易日 (RQAlpha 中继在 handle_bar 里"到期即执行"的语义)
        schedule_events: list[tuple[pd.Timestamp, dict[str, float]]] = []
        plan_symbols: set[str] = set(positions0)
        for e in events:
            plan_symbols.update(e.targets)
        if universe:
            plan_symbols.update(to_obid(s) for s in universe)
        if not plan_symbols:
            raise ValueError("目标持仓事件流为空 (没有任何标的)")

        # ── 行情面板 (前置 buffer 供期初估值 / 复权因子 ffill) ──
        panel_start = pd.Timestamp(start) - pd.Timedelta(days=self.panel_buffer_days)
        panels = load_market_panels(
            symbols=sorted(plan_symbols),
            start=panel_start,
            end=pd.Timestamp(end),
            constraints=bc,
            config=cfg,
            fields={**self.market_fields, **self._stock_fields_to_market_fields(stock_fields)},
            data_loader=self.data_loader,
            matrix_root=matrix_root or self.matrix_root,
        )
        dates = panels.dates
        seg_dates = dates[(dates >= pd.Timestamp(start)) & (dates <= pd.Timestamp(end))]
        if len(seg_dates) == 0:
            raise ValueError(f"{start}~{end} 内没有交易日")
        missing_held = sorted(s for s in positions0 if s not in set(panels.symbols) and positions0[s] != 0)
        if missing_held:
            raise ValueError(f"期初持仓标的在行情面板中缺失, 续算会丢失其市值, 拒绝继续: {missing_held[:10]}")
        if carried is not None:
            schedule_events.append((seg_dates[0], {k: float(v) for k, v in carried.targets.items()}))
        for e in window_events:
            ts = pd.Timestamp(e.execution_date)
            pos = int(seg_dates.searchsorted(ts, side="left"))
            if pos >= len(seg_dates):
                continue
            exec_ts = seg_dates[pos]
            schedule_events.append((exec_ts, {k: float(v) for k, v in e.targets.items()}))
        # 同一交易日多个事件顺延撞车时以最后一个为准 (与"每日至多一个快照"约定一致)
        dedup: dict[pd.Timestamp, dict[str, float]] = {}
        for ts, targets in schedule_events:
            dedup[ts] = targets
        schedule = PortfolioSchedule(label="plan", events=sorted(dedup.items()), target_type=kind)

        # ── 中继 resume: 未完成目标继续追单 ──
        initial_pending = None
        if resume_state.get("pending_symbols") and resume_state.get("targets") is not None:
            vec = np.zeros(len(panels.symbols))
            col = {s: j for j, s in enumerate(panels.symbols)}
            for s, v in dict(resume_state["targets"]).items():
                if s in col:
                    vec[col[s]] = float(v)
            unmet = np.zeros(len(panels.symbols), dtype=bool)
            for s in resume_state["pending_symbols"]:
                if s in col:
                    unmet[col[s]] = True
            resume_kind = QUANTITY if str(resume_state.get("target_type", "")).lower() == QUANTITY else WEIGHT
            initial_pending = [(vec, unmet, resume_kind)]

        result = run_lightbacktest(
            panels,
            [schedule],
            cfg,
            start=pd.Timestamp(start),
            end=pd.Timestamp(end),
            initial_positions=[positions0],
            initial_cash=[cash0],
            initial_pending=initial_pending,
        )

        # ── 逐日检查点 (中继约定) + 策略侧状态回调 ──
        event_meta: dict[pd.Timestamp, HoldingEvent] = {}
        if carried is not None:
            event_meta[seg_dates[0]] = carried
        for e in window_events:
            ts = pd.Timestamp(e.execution_date)
            pos = int(seg_dates.searchsorted(ts, side="left"))
            if pos < len(seg_dates):
                event_meta[seg_dates[pos]] = e
        current_event: HoldingEvent | None = None
        current_targets: dict[str, float] = dict(resume_state.get("targets", {}) or {})
        current_event_id = str(resume_state.get("event_id", ""))
        current_last = last_event_date
        current_type = resume_state.get("target_type") or (kind if window_events else None)
        pending_hist = result.diagnostics.get("pending_history")
        pos_hist = result.positions
        symbols = list(panels.symbols)
        root = Path(checkpoint_path) if checkpoint_path else None
        for t, ts in enumerate(result.nav.index):
            if ts in event_meta:
                current_event = event_meta[ts]
                current_targets = {k: float(v) for k, v in current_event.targets.items()}
                current_event_id = current_event.event_id
                current_last = current_event.execution_date
                current_type = current_event.target_type.value
            pending_syms = (
                sorted(symbols[j] for j in np.flatnonzero(pending_hist[t][0])) if pending_hist is not None else []
            )
            if root is not None:
                held = {symbols[j]: float(pos_hist[t, 0, j]) for j in np.flatnonzero(pos_hist[t, 0] > 0)}
                state = {
                    "engine": "lightbacktest",
                    "date": ts.date().isoformat(),
                    "cash": float(result.cash.iloc[t, 0]),
                    "positions": held,
                    "initial_cash": float(initial_cash),
                    "total_value": float(result.total_value.iloc[t, 0]),
                    "nav": float(result.nav.iloc[t, 0]),
                    "last_event_date": current_last.isoformat() if current_last is not None else None,
                    "event_id": current_event_id,
                    "pending": {"targets": current_targets, "unmet": pending_syms, "kind": current_type},
                }
                payload = json.dumps(state, ensure_ascii=False, sort_keys=True).encode("utf-8")
                _write_bytes_atomic(root / "state_versions" / "portfolio" / f"{ts.date().isoformat()}.bin", payload)
                _write_bytes_atomic(
                    root / "state_versions" / "broker" / f"{ts.date().isoformat()}.bin",
                    json.dumps({"engine": "lightbacktest", "open_orders": []}).encode("utf-8"),
                )
            if checkpoint_callback is not None:
                checkpoint_callback(
                    ts.date(),
                    {
                        "last_event_date": current_last.isoformat() if current_last is not None else None,
                        "event_id": current_event_id,
                        "target_type": current_type,
                        "targets": dict(sorted(current_targets.items())),
                        "pending_symbols": pending_syms,
                    },
                )

        return self._to_backtest_result(
            result, panels,
            initial_cash=float(initial_cash),
            benchmark=benchmark,
            benchmark_close=benchmark_close,
            index_fields=index_fields,
            matrix_root=matrix_root or self.matrix_root,
            ignored=sorted(set(rqalpha_kwargs)),
            constraints=bc,
            cfg=cfg,
            prev_total_value=prev_total_value,
        )

    # ------------------------------------------------------------------
    def _benchmark_nav(
        self,
        seg_index: pd.DatetimeIndex,
        *,
        benchmark: str | None,
        benchmark_close: pd.Series | None,
        index_fields: Mapping[str, str] | None,
        matrix_root: str | None,
    ) -> pd.Series | None:
        series: pd.Series | None = None
        if benchmark_close is not None:
            series = pd.Series(benchmark_close).astype(float)
        elif benchmark:
            obid = to_obid(benchmark)
            fields = dict(index_fields or {})
            if "close" not in fields:
                from quant_core.strategy.runner import _auto_discover_index_fields

                fields = _auto_discover_index_fields(obid, matrix_root) or {}
            if "close" in fields:
                from quant_core.factor.backtest import _normalize_frame

                if self.data_loader is not None:
                    frame = _normalize_frame(self.data_loader(fields["close"]), "benchmark")
                else:
                    from quant_core.data.matrix import MatrixAdapter

                    adapter = MatrixAdapter(matrix_root=matrix_root) if matrix_root else MatrixAdapter()
                    frame = _normalize_frame(
                        adapter.get_matrix(
                            fields["close"],
                            start=seg_index[0].strftime("%Y-%m-%d"),
                            end=seg_index[-1].strftime("%Y-%m-%d"),
                            warn_stale=False,
                        ),
                        "benchmark",
                    )
                if obid in frame.columns:
                    series = frame[obid].astype(float)
        if series is None:
            return None
        series.index = pd.DatetimeIndex(series.index).normalize()
        aligned = series.reindex(seg_index).ffill()
        first = aligned.dropna()
        if first.empty:
            return None
        return (aligned / float(first.iloc[0])).rename("benchmark_nav")

    def _to_backtest_result(
        self,
        result: Any,
        panels: MarketPanels,
        *,
        initial_cash: float,
        benchmark: str | None,
        benchmark_close: pd.Series | None,
        index_fields: Mapping[str, str] | None,
        matrix_root: str | None,
        ignored: list[str],
        constraints: BacktestConstraints,
        cfg: LightBacktestConfig,
        prev_total_value: float | None = None,
    ) -> BacktestResult:
        nav_series = result.nav.iloc[:, 0].astype(float).rename("nav")
        bench_nav = self._benchmark_nav(
            pd.DatetimeIndex(nav_series.index),
            benchmark=benchmark, benchmark_close=benchmark_close,
            index_fields=index_fields, matrix_root=matrix_root,
        )
        total_value = result.total_value.iloc[:, 0].astype(float)
        cash = result.cash.iloc[:, 0].astype(float)
        # 续算段首行以检查点日的总值/净值为"前一日" (否则拼接后接缝日会出现假的零收益/巨额盈亏)
        prev_tv = float(prev_total_value) if prev_total_value is not None else float(initial_cash)
        prev_nav = prev_tv / float(initial_cash)
        static_nav = nav_series.shift(1); static_nav.iloc[0] = prev_nav
        daily_returns = nav_series.pct_change(); daily_returns.iloc[0] = nav_series.iloc[0] / prev_nav - 1.0
        daily_pnl = total_value.diff(); daily_pnl.iloc[0] = total_value.iloc[0] - prev_tv
        portfolio = pd.DataFrame(
            {
                "cash": cash,
                "total_value": total_value,
                "market_value": total_value - cash,
                "unit_net_value": nav_series,
                "units": float(initial_cash),
                "static_unit_net_value": static_nav,
                "daily_returns": daily_returns,
                "daily_pnl": daily_pnl,
                "turnover": result.turnover.iloc[:, 0].astype(float),
                "transaction_cost": result.cost.iloc[:, 0].astype(float),
                "n_positions": result.n_positions.iloc[:, 0].astype(int),
                "rejected_value": result.rejected_value.iloc[:, 0].astype(float),
            },
            index=nav_series.index,
        )
        portfolio.index.name = "date"

        rows: list[dict[str, Any]] = []
        symbols = list(panels.symbols)
        close = pd.DataFrame(panels.close, index=panels.dates, columns=symbols).ffill()
        for t, ts in enumerate(nav_series.index):
            held = np.flatnonzero(result.positions[t, 0] > 0)
            if len(held) == 0:
                continue
            prices = close.loc[ts].to_numpy(dtype="float64")
            for j in held:
                qty = float(result.positions[t, 0, j])
                px = float(prices[j]) if np.isfinite(prices[j]) else float("nan")
                rows.append({
                    "date": ts, "order_book_id": symbols[j], "quantity": qty,
                    "last_price": px, "market_value": qty * px if np.isfinite(px) else float("nan"),
                })
        positions = pd.DataFrame(rows, columns=["date", "order_book_id", "quantity", "last_price", "market_value"])
        if len(positions):
            positions = positions.set_index("date")

        trades = result.trades if result.trades is not None else pd.DataFrame()
        if len(trades):
            trades = trades.rename(columns={
                "date": "datetime", "symbol": "order_book_id", "price": "last_price",
                "quantity": "last_quantity", "cost": "transaction_cost",
            }).drop(columns=["portfolio"]).set_index("datetime")

        nav = NavFrame(nav=nav_series, benchmark_nav=bench_nav)
        summary: dict[str, Any] = {
            **nav.summary(),
            "engine": "lightbacktest",
            "start_date": nav_series.index[0].date().isoformat(),
            "end_date": nav_series.index[-1].date().isoformat(),
            "initial_cash": float(initial_cash),
            "total_value": float(total_value.iloc[-1]),
            "cash": float(cash.iloc[-1]),
            "unit_net_value": float(nav_series.iloc[-1]),
            "total_returns": float(nav_series.iloc[-1] / nav_series.iloc[0] - 1.0) if nav_series.iloc[0] else float("nan"),
            "annualized_returns": nav.annualized_return,
            "volatility": nav.annualized_vol,
            "transaction_cost_total": float(result.cost.iloc[:, 0].sum()),
            "turnover_mean": float(result.turnover.iloc[:, 0].mean()),
            "rejected_value_total": float(result.rejected_value.iloc[:, 0].sum()),
            "pending_symbols_at_end": result.pending_symbols[0],
            "constraints": constraints.to_dict(),
            "engine_config": dict(cfg.__dict__),
            "engine_diagnostics": {k: v for k, v in result.diagnostics.items() if k not in ("pending_state", "pending_history", "config")},
            "ignored_kwargs": ignored,
        }
        if bench_nav is not None:
            summary["benchmark_total_returns"] = float(bench_nav.iloc[-1] / bench_nav.iloc[0] - 1.0)
        return BacktestResult(
            nav=nav,
            portfolio=portfolio,
            summary=summary,
            positions=positions,
            trades=trades,
            raw={"portfolio": portfolio, "stock_positions": positions, "trades": trades, "engine_result": result},
        )
