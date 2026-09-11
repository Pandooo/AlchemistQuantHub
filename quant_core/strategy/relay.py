"""通用目标持仓回测与精确中继。

本模块的输入边界止于 :class:`HoldingPlan`。因子、域、指数、信号水位等上游业务
概念不进入回测内核；调用方只需给出目标持仓事件、执行数据水位和回测参数。
"""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from enum import Enum, StrEnum
from pathlib import Path
from typing import Any

import pandas as pd

from quant_core.strategy.backtest_runner import BacktestRunner
from quant_core.strategy.holding_plan import HoldingEvent, HoldingPlan, TargetType
from quant_core.strategy.nav_frame import NavFrame
from quant_core.strategy.rqalpha_runner import BacktestResult, RQAlphaPlusRunner
from quant_core.strategy.strategy_base import StrategyBase

_SCHEMA_VERSION = 1
_HOLDING_EXECUTOR_VERSION = "1"


def _as_date(value: date | datetime | str | pd.Timestamp) -> date:
    return pd.Timestamp(value).date()


PLAN_ENGINES: tuple[str, ...] = ("rqalpha", "lightbacktest")


def resolve_plan_engine(engine: Any) -> Any:
    """把 ``"rqalpha"`` / ``"lightbacktest"`` / 引擎实例 / None 统一解析为可 ``run(strategy, **kw)`` 的引擎对象。"""
    if engine is None:
        return RQAlphaPlusRunner()
    if isinstance(engine, str):
        key = engine.strip().lower()
        if key in ("", "rqalpha"):
            return RQAlphaPlusRunner()
        if key == "lightbacktest":
            from quant_core.lightbacktest.plan_engine import LightBacktestPlanEngine

            return LightBacktestPlanEngine()
        raise ValueError(f"未知回测引擎 {engine!r}; 可选 {PLAN_ENGINES}")
    if not hasattr(engine, "run"):
        raise TypeError(f"engine 必须提供 run(strategy, **kwargs) 接口, 收到 {type(engine)}")
    return engine


def _jsonable(value: Any) -> Any:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, (date, datetime, pd.Timestamp)):
        return pd.Timestamp(value).isoformat()
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, Mapping):
        return {str(key): _jsonable(item) for key, item in sorted(value.items(), key=lambda pair: str(pair[0]))}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [_jsonable(item) for item in value]
    to_dict = getattr(value, "to_dict", None)
    if callable(to_dict):
        return _jsonable(to_dict())
    return repr(value)


def _fingerprint(payload: Any) -> str:
    raw = json.dumps(
        _jsonable(payload),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write_json_atomic(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.write_bytes(
        json.dumps(
            _jsonable(payload),
            ensure_ascii=False,
            sort_keys=True,
            indent=2,
        ).encode("utf-8")
    )
    os.replace(temporary, path)
    _write_checksum_atomic(path)


def _write_checksum_atomic(path: Path) -> str:
    digest = _sha256_file(path)
    checksum = path.with_suffix(f"{path.suffix}.sha256")
    temporary = checksum.with_name(f".{checksum.name}.{os.getpid()}.tmp")
    temporary.write_text(digest, encoding="ascii")
    os.replace(temporary, checksum)
    return digest


def _validated_file_hash(path: Path) -> str | None:
    checksum = path.with_suffix(f"{path.suffix}.sha256")
    if not path.is_file() or not checksum.is_file():
        return None
    expected = checksum.read_text(encoding="ascii").strip()
    actual = _sha256_file(path)
    return actual if expected == actual else None


def _write_parquet_atomic(path: Path, frame: pd.DataFrame) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    frame.to_parquet(temporary)
    os.replace(temporary, path)
    _write_checksum_atomic(path)


class RelayAction(StrEnum):
    """续算规划结果。"""

    NOOP = "NOOP"
    RELAY_APPEND = "RELAY_APPEND"
    ROLLBACK_REPLAY = "ROLLBACK_REPLAY"
    FULL_REPLAY = "FULL_REPLAY"
    BLOCKED = "BLOCKED"


@dataclass(frozen=True)
class BacktestCheckpoint:
    """一个已校验的日终恢复点。"""

    checkpoint_date: date
    state_files: Mapping[str, Path]
    state_hashes: Mapping[str, str]


@dataclass(frozen=True)
class RelayDecision:
    action: RelayAction
    requested_end: date
    effective_end: date
    replay_start: date | None = None
    checkpoint: BacktestCheckpoint | None = None
    reason: str = ""


@dataclass
class BacktestUpdateResult:
    """一次全量或中继动作的返回值；始终暴露完整历史结果。"""

    decision: RelayDecision
    history: BacktestHistory
    segment_result: BacktestResult | None = None

    @property
    def backtest_result(self) -> BacktestResult:
        return self.history.backtest_result

    @property
    def nav(self) -> NavFrame:
        return self.history.backtest_result.nav

    @property
    def positions(self) -> pd.DataFrame:
        return self.history.backtest_result.positions

    @property
    def portfolio(self) -> pd.DataFrame:
        return self.history.backtest_result.portfolio

    @property
    def trades(self) -> pd.DataFrame:
        return self.history.backtest_result.trades

    @property
    def summary(self) -> dict[str, Any]:
        return self.history.backtest_result.summary


@dataclass
class BacktestHistory:
    """可落盘、可恢复的完整历史结果。"""

    root: Path
    manifest: dict[str, Any]
    holding_plan: HoldingPlan
    backtest_result: BacktestResult

    @property
    def start_date(self) -> date:
        return _as_date(self.manifest["start_date"])

    @property
    def end_date(self) -> date:
        return _as_date(self.manifest["end_date"])

    @property
    def contract_fingerprint(self) -> str:
        return str(self.manifest["contract_fingerprint"])

    @property
    def checkpoint_root(self) -> Path:
        return self.root / "checkpoints" / self.contract_fingerprint

    @classmethod
    def open(cls, root: str | Path) -> BacktestHistory:
        root = Path(root)
        manifest_path = root / "manifest.json"
        if not manifest_path.is_file():
            raise FileNotFoundError(f"未找到中继历史清单: {manifest_path}")
        required_files = (
            manifest_path,
            root / "holding_plan.json",
            root / "artifacts" / "nav.parquet",
            root / "artifacts" / "portfolio.parquet",
            root / "artifacts" / "positions.parquet",
            root / "artifacts" / "trades.parquet",
            root / "artifacts" / "summary.json",
        )
        for path in required_files:
            if _validated_file_hash(path) is None:
                raise ValueError(f"中继历史文件缺失或校验失败: {path}")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if int(manifest.get("schema_version", 0)) != _SCHEMA_VERSION:
            raise ValueError(f"不支持的中继历史版本: {manifest.get('schema_version')}")
        plan = HoldingPlan.from_dict(json.loads((root / "holding_plan.json").read_text(encoding="utf-8")))
        if manifest.get("holding_plan_fingerprint") != plan.fingerprint:
            raise ValueError("holding_plan.json 与 manifest 指纹不一致")
        artifacts = root / "artifacts"
        nav_table = pd.read_parquet(artifacts / "nav.parquet")
        nav_series = nav_table["nav"].rename("nav")
        nav_series.index = pd.to_datetime(nav_series.index)
        benchmark_nav = None
        if "benchmark_nav" in nav_table.columns:
            benchmark_nav = nav_table["benchmark_nav"].dropna()
            benchmark_nav.index = pd.to_datetime(benchmark_nav.index)
        portfolio = pd.read_parquet(artifacts / "portfolio.parquet")
        positions = pd.read_parquet(artifacts / "positions.parquet")
        trades = pd.read_parquet(artifacts / "trades.parquet")
        summary_path = artifacts / "summary.json"
        summary = json.loads(summary_path.read_text(encoding="utf-8")) if summary_path.is_file() else {}
        result = BacktestResult(
            nav=NavFrame(nav=nav_series, benchmark_nav=benchmark_nav),
            portfolio=portfolio,
            summary=summary,
            positions=positions,
            trades=trades,
            raw={
                "portfolio": portfolio,
                "stock_positions": positions,
                "trades": trades,
            },
        )
        return cls(root=root, manifest=manifest, holding_plan=plan, backtest_result=result)

    def save(self) -> None:
        artifacts = self.root / "artifacts"
        nav_table = self.backtest_result.nav.nav.rename("nav").to_frame()
        benchmark = self.backtest_result.nav.benchmark_nav
        if benchmark is not None:
            nav_table["benchmark_nav"] = benchmark.reindex(nav_table.index)
        _write_parquet_atomic(artifacts / "nav.parquet", nav_table)
        _write_parquet_atomic(artifacts / "portfolio.parquet", self.backtest_result.portfolio)
        _write_parquet_atomic(artifacts / "positions.parquet", self.backtest_result.positions)
        _write_parquet_atomic(artifacts / "trades.parquet", self.backtest_result.trades)
        _write_json_atomic(artifacts / "summary.json", self.backtest_result.summary)
        _write_json_atomic(self.root / "holding_plan.json", self.holding_plan.to_dict())
        _write_json_atomic(self.root / "manifest.json", self.manifest)

    def _latest_state_file(self, key: str, checkpoint_date: date) -> Path | None:
        key_dir = self.checkpoint_root / "state_versions" / key
        if not key_dir.is_dir():
            return None
        candidates = [path for path in key_dir.glob("*.bin") if path.stem <= checkpoint_date.isoformat()]
        return max(candidates, key=lambda path: path.stem) if candidates else None

    def available_checkpoint_dates(self, *, before: date | None = None) -> tuple[date, ...]:
        portfolio_dir = self.checkpoint_root / "state_versions" / "portfolio"
        strategy_dir = self.checkpoint_root / "strategy_state"
        if not portfolio_dir.is_dir() or not strategy_dir.is_dir():
            return ()
        portfolio_dates = {path.stem for path in portfolio_dir.glob("*.bin")}
        strategy_dates = {path.stem for path in strategy_dir.glob("*.json")}
        upper = min(before or self.end_date, self.end_date)
        return tuple(
            date.fromisoformat(value)
            for value in sorted(portfolio_dates & strategy_dates)
            if date.fromisoformat(value) <= upper
        )

    def checkpoint_at_or_before(
        self,
        checkpoint_date: date,
        *,
        strictly_before: bool = False,
    ) -> BacktestCheckpoint | None:
        dates = self.available_checkpoint_dates(before=checkpoint_date)
        if strictly_before:
            dates = tuple(value for value in dates if value < checkpoint_date)
        if not dates:
            return None
        for selected in reversed(dates):
            state_files: dict[str, Path] = {}
            for key in ("portfolio", "broker"):
                path = self._latest_state_file(key, selected)
                if path is None:
                    break
                state_files[key] = path
            else:
                strategy_path = self.checkpoint_root / "strategy_state" / f"{selected.isoformat()}.json"
                state_files["holding_executor"] = strategy_path
                hashes: dict[str, str] = {}
                for key, path in state_files.items():
                    digest = _validated_file_hash(path)
                    if digest is None:
                        break
                    hashes[key] = digest
                else:
                    return BacktestCheckpoint(selected, state_files, hashes)
        return None

    def load_executor_state(self, checkpoint_date: date) -> dict[str, Any]:
        path = self.checkpoint_root / "strategy_state" / f"{checkpoint_date.isoformat()}.json"
        return json.loads(path.read_text(encoding="utf-8"))


class _HoldingPlanStrategy(StrategyBase):
    """把目标持仓事件翻译为 RQAlpha 订单的无业务适配器。"""

    strategy_code = "HOLDING_PLAN_RELAY"
    strategy_name = "目标持仓事件回测"
    version = _HOLDING_EXECUTOR_VERSION
    category = "core"
    market = "GENERIC"
    frequency = "D"

    def __init__(
        self,
        plan: HoldingPlan,
        *,
        resume_state: Mapping[str, Any] | None = None,
        checkpoint_callback=None,
    ) -> None:
        from quant_core.data.rqalpha_bridge.field_mapping import to_obid

        self._events = tuple(
            HoldingEvent(
                execution_date=event.execution_date,
                targets={to_obid(symbol): value for symbol, value in event.targets.items()},
                target_type=event.target_type,
                event_id=event.event_id,
            )
            for event in plan.events
        )
        self._resume_state = dict(resume_state or {})
        self._checkpoint_callback = checkpoint_callback
        self._relay_state: dict[str, Any] = {}
        self._submitted_today: dict[str, tuple[int, Any]] = {}

    def init(self, context) -> None:
        last_date = self._resume_state.get("last_event_date")
        context.relay_last_event_date = _as_date(last_date) if last_date else None
        context.relay_event_id = self._resume_state.get("event_id", "")
        context.relay_target_type = self._resume_state.get("target_type")
        context.relay_targets = dict(self._resume_state.get("targets", {}))
        context.relay_pending = set(self._resume_state.get("pending_symbols", []))
        self._sync_state(context)

    def _sync_state(self, context) -> None:
        self._relay_state = {
            "last_event_date": (
                context.relay_last_event_date.isoformat() if context.relay_last_event_date is not None else None
            ),
            "event_id": context.relay_event_id,
            "target_type": context.relay_target_type,
            "targets": dict(sorted(context.relay_targets.items())),
            "pending_symbols": sorted(context.relay_pending),
        }

    def _advance_event(
        self,
        context,
        trading_date: date,
        current_symbols: set[str],
    ) -> None:
        for event in self._events:
            if event.execution_date > trading_date:
                break
            if context.relay_last_event_date is not None and event.execution_date <= context.relay_last_event_date:
                continue
            context.relay_last_event_date = event.execution_date
            context.relay_event_id = event.event_id
            context.relay_target_type = event.target_type.value
            context.relay_targets = dict(event.targets)
            context.relay_pending = current_symbols | set(event.targets)

    @staticmethod
    def _current_quantities(context) -> dict[str, int]:
        quantities: dict[str, int] = {}
        for position in context.portfolio.get_positions():
            quantity = int(getattr(position, "quantity", 0))
            if quantity:
                quantities[str(position.order_book_id)] = quantity
        return quantities

    @staticmethod
    def _is_rejected(order: Any) -> bool:
        if order is None:
            return False
        status = getattr(order, "status", None)
        status_name = getattr(status, "name", str(status)).upper()
        return status_name.endswith("REJECTED")

    def handle_bar(self, context, bar_dict) -> None:  # noqa: ARG002
        from rqalpha.apis import order_shares, order_target_percent

        trading_date = context.now.date()
        quantities = self._current_quantities(context)
        self._advance_event(context, trading_date, set(quantities))
        if context.relay_target_type is None:
            self._sync_state(context)
            return

        targets = dict(context.relay_targets)
        target_type = TargetType(context.relay_target_type)
        self._submitted_today = {}
        pending = sorted(
            context.relay_pending,
            key=lambda symbol: (symbol in targets, symbol),
        )
        for symbol in pending:
            before_quantity = quantities.get(symbol, 0)
            target = targets.get(symbol, 0)
            if target_type is TargetType.QUANTITY:
                difference = int(target) - before_quantity
                if not difference:
                    context.relay_pending.discard(symbol)
                    continue
                order = order_shares(symbol, difference)
            else:
                if float(target) == 0.0 and before_quantity == 0:
                    context.relay_pending.discard(symbol)
                    continue
                order = order_target_percent(symbol, float(target))
            self._submitted_today[symbol] = (before_quantity, order)
        self._sync_state(context)

    def after_trading(self, context) -> None:
        quantities = self._current_quantities(context)
        target_type = TargetType(context.relay_target_type) if context.relay_target_type is not None else None
        for symbol, (before_quantity, order) in self._submitted_today.items():
            after_quantity = quantities.get(symbol, 0)
            target = context.relay_targets.get(symbol, 0)
            if self._is_rejected(order):
                continue
            if target_type is TargetType.QUANTITY:
                completed = after_quantity == int(target)
            elif float(target) == 0.0:
                completed = after_quantity == 0
            else:
                completed = after_quantity != before_quantity or (order is None and after_quantity > 0)
            if completed:
                context.relay_pending.discard(symbol)
        self._submitted_today = {}
        self._sync_state(context)
        if self._checkpoint_callback is not None:
            self._checkpoint_callback(context.now.date(), self._relay_state)


class HoldingPlanBacktestRunner(BacktestRunner):
    """只接受目标持仓事件的通用全量/增量回测器。"""

    runner_name = "holding_plan_relay"

    def __init__(self, engine: RQAlphaPlusRunner | Any | str | None = None) -> None:
        """``engine``: 引擎实例, 或字符串 ``"rqalpha"`` (默认) / ``"lightbacktest"``
        (`quant_core.lightbacktest.LightBacktestPlanEngine`, 向量化轻量引擎, 同一套检查点/续算约定)。"""
        self.engine = resolve_plan_engine(engine)

    def _engine_identity(self) -> dict[str, Any] | None:
        """非 RQAlpha 引擎把身份与语义配置写进合约指纹: 换引擎 / 换引擎实例配置必然 FULL_REPLAY,
        且落到不同的 checkpoints/<fingerprint> 目录, 不会拿对方格式的检查点续算。
        RQAlpha 引擎返回 None 以保持既有历史目录的指纹不变。"""
        if isinstance(self.engine, RQAlphaPlusRunner):
            return None
        contract = self.engine.contract() if hasattr(self.engine, "contract") else {}
        return {
            "engine_kind": getattr(self.engine, "runner_name", type(self.engine).__qualname__),
            "engine_contract": _jsonable(contract),
        }

    def _contract_fingerprint(
        self,
        *,
        initial_cash: float,
        data_contract_fingerprint: str,
        engine_kwargs: Mapping[str, Any],
    ) -> str:
        non_semantic_keys = {
            "callback_exception_types",
            "log_level",
            "matrix_preload",
            "output_file",
            "plot",
            "plot_save_file",
            "report_save_path",
            "strategy_name",
            "structured_bar_cache_size",
        }
        payload = {
            "executor_version": _HOLDING_EXECUTOR_VERSION,
            "initial_cash": float(initial_cash),
            "data_contract_fingerprint": data_contract_fingerprint,
            "engine": {key: value for key, value in engine_kwargs.items() if key not in non_semantic_keys},
        }
        identity = self._engine_identity()
        if identity is not None:
            payload["engine_identity"] = identity
        return _fingerprint(payload)

    @staticmethod
    def _effective_end(requested_end, execution_data_watermark) -> tuple[date, date]:
        watermark = _as_date(execution_data_watermark)
        requested = _as_date(requested_end) if requested_end is not None else watermark
        return requested, min(requested, watermark)

    def plan_update(
        self,
        *,
        holding_plan: HoldingPlan,
        previous_result: BacktestHistory,
        requested_end,
        execution_data_watermark,
        contract_fingerprint: str,
    ) -> RelayDecision:
        requested, effective_end = self._effective_end(requested_end, execution_data_watermark)
        if effective_end < previous_result.start_date:
            return RelayDecision(
                RelayAction.BLOCKED,
                requested,
                effective_end,
                reason="有效截止日早于历史起点",
            )
        if contract_fingerprint != previous_result.contract_fingerprint:
            return RelayDecision(
                RelayAction.FULL_REPLAY,
                requested,
                effective_end,
                replay_start=previous_result.start_date,
                reason="引擎、费率、数据合约或执行器指纹变化",
            )

        difference = previous_result.holding_plan.earliest_difference(holding_plan)
        if difference is not None and difference <= effective_end:
            if difference > previous_result.end_date:
                checkpoint = previous_result.checkpoint_at_or_before(previous_result.end_date)
                if checkpoint is None:
                    return RelayDecision(
                        RelayAction.FULL_REPLAY,
                        requested,
                        effective_end,
                        replay_start=previous_result.start_date,
                        reason="旧结果没有可用日终检查点，需要一次迁移性全量回测",
                    )
                return RelayDecision(
                    RelayAction.RELAY_APPEND,
                    requested,
                    effective_end,
                    replay_start=checkpoint.checkpoint_date + timedelta(days=1),
                    checkpoint=checkpoint,
                    reason="新增目标事件位于旧历史之后",
                )
            checkpoint = previous_result.checkpoint_at_or_before(
                difference,
                strictly_before=True,
            )
            if checkpoint is None:
                return RelayDecision(
                    RelayAction.FULL_REPLAY,
                    requested,
                    effective_end,
                    replay_start=previous_result.start_date,
                    reason="历史目标发生变化且变化前没有可用检查点",
                )
            return RelayDecision(
                RelayAction.ROLLBACK_REPLAY,
                requested,
                effective_end,
                replay_start=checkpoint.checkpoint_date + timedelta(days=1),
                checkpoint=checkpoint,
                reason=f"目标持仓从 {difference.isoformat()} 起变化",
            )

        if effective_end <= previous_result.end_date:
            return RelayDecision(
                RelayAction.NOOP,
                requested,
                effective_end,
                reason="已有历史已覆盖有效截止日",
            )
        checkpoint = previous_result.checkpoint_at_or_before(previous_result.end_date)
        if checkpoint is None:
            return RelayDecision(
                RelayAction.FULL_REPLAY,
                requested,
                effective_end,
                replay_start=previous_result.start_date,
                reason="旧结果没有可用日终检查点，需要一次迁移性全量回测",
            )
        return RelayDecision(
            RelayAction.RELAY_APPEND,
            requested,
            effective_end,
            replay_start=checkpoint.checkpoint_date + timedelta(days=1),
            checkpoint=checkpoint,
            reason="从最后一个有效日终检查点继续",
        )

    def run(
        self,
        *,
        holding_plan: HoldingPlan,
        result_dir: str | Path,
        start_date,
        requested_end=None,
        execution_data_watermark,
        initial_cash: float = 1_000_000.0,
        data_contract_fingerprint: str = "",
        **engine_kwargs: Any,
    ) -> BacktestUpdateResult:
        requested, effective_end = self._effective_end(requested_end, execution_data_watermark)
        start = _as_date(start_date)
        if effective_end < start:
            decision = RelayDecision(
                RelayAction.BLOCKED,
                requested,
                effective_end,
                reason="有效截止日早于回测起点",
            )
            raise ValueError(decision.reason)
        contract = self._contract_fingerprint(
            initial_cash=initial_cash,
            data_contract_fingerprint=data_contract_fingerprint,
            engine_kwargs=engine_kwargs,
        )
        decision = RelayDecision(
            RelayAction.FULL_REPLAY,
            requested,
            effective_end,
            replay_start=start,
            reason="首次计算完整历史",
        )
        return self._execute(
            holding_plan=holding_plan,
            result_dir=Path(result_dir),
            decision=decision,
            start_date=start,
            initial_cash=initial_cash,
            contract_fingerprint=contract,
            data_contract_fingerprint=data_contract_fingerprint,
            previous_result=None,
            engine_kwargs=engine_kwargs,
        )

    def update(
        self,
        *,
        holding_plan: HoldingPlan,
        previous_result: BacktestHistory | str | Path,
        requested_end=None,
        execution_data_watermark,
        initial_cash: float = 1_000_000.0,
        data_contract_fingerprint: str = "",
        resume_policy: str = "strict",
        **engine_kwargs: Any,
    ) -> BacktestUpdateResult:
        if resume_policy not in {"strict"}:
            raise ValueError("当前仅支持 resume_policy='strict'")
        history = (
            previous_result if isinstance(previous_result, BacktestHistory) else BacktestHistory.open(previous_result)
        )
        contract = self._contract_fingerprint(
            initial_cash=initial_cash,
            data_contract_fingerprint=data_contract_fingerprint,
            engine_kwargs=engine_kwargs,
        )
        decision = self.plan_update(
            holding_plan=holding_plan,
            previous_result=history,
            requested_end=requested_end,
            execution_data_watermark=execution_data_watermark,
            contract_fingerprint=contract,
        )
        if decision.action is RelayAction.BLOCKED:
            raise RuntimeError(decision.reason)
        if decision.action is RelayAction.NOOP:
            return BacktestUpdateResult(decision=decision, history=history)
        return self._execute(
            holding_plan=holding_plan,
            result_dir=history.root,
            decision=decision,
            start_date=history.start_date,
            initial_cash=initial_cash,
            contract_fingerprint=contract,
            data_contract_fingerprint=data_contract_fingerprint,
            previous_result=history,
            engine_kwargs=engine_kwargs,
        )

    def _execute(
        self,
        *,
        holding_plan: HoldingPlan,
        result_dir: Path,
        decision: RelayDecision,
        start_date: date,
        initial_cash: float,
        contract_fingerprint: str,
        data_contract_fingerprint: str,
        previous_result: BacktestHistory | None,
        engine_kwargs: Mapping[str, Any],
    ) -> BacktestUpdateResult:
        checkpoint_root = result_dir / "checkpoints" / contract_fingerprint
        resume_state = None
        checkpoint_date = None
        segment_start = decision.replay_start or start_date
        if decision.checkpoint is not None and previous_result is not None:
            checkpoint_date = decision.checkpoint.checkpoint_date
            resume_state = previous_result.load_executor_state(checkpoint_date)

        strategy_state_dir = checkpoint_root / "strategy_state"

        def save_executor_state(trading_date: date, state: Mapping[str, Any]) -> None:
            path = strategy_state_dir / f"{trading_date.isoformat()}.json"
            _write_json_atomic(path, state)

        strategy = _HoldingPlanStrategy(
            holding_plan,
            resume_state=resume_state,
            checkpoint_callback=save_executor_state,
        )
        run_kwargs = dict(engine_kwargs)
        run_kwargs.update(
            {
                "start_date": segment_start,
                "end_date": decision.effective_end,
                "initial_cash": initial_cash,
                "universe": list(holding_plan.universe),
                "checkpoint_path": str(checkpoint_root),
                "checkpoint_load_date": checkpoint_date,
            }
        )
        segment = self.engine.run(strategy, **run_kwargs)
        if segment.nav.nav.empty:
            raise RuntimeError("回测引擎未返回净值，历史结果未更新")

        if previous_result is None or decision.action is RelayAction.FULL_REPLAY:
            merged = segment
        else:
            assert checkpoint_date is not None
            prefix = _slice_result(previous_result.backtest_result, checkpoint_date)
            merged = _merge_results(prefix, segment)

        actual_start = pd.Timestamp(merged.nav.nav.index.min()).date()
        actual_end = pd.Timestamp(merged.nav.nav.index.max()).date()
        manifest = {
            "schema_version": _SCHEMA_VERSION,
            "start_date": actual_start.isoformat(),
            "end_date": actual_end.isoformat(),
            "requested_end": decision.requested_end.isoformat(),
            "effective_end": decision.effective_end.isoformat(),
            "contract_fingerprint": contract_fingerprint,
            "data_contract_fingerprint": data_contract_fingerprint,
            "holding_plan_fingerprint": holding_plan.fingerprint,
            "executor_version": _HOLDING_EXECUTOR_VERSION,
            "last_action": decision.action.value,
        }
        history = BacktestHistory(
            root=result_dir,
            manifest=manifest,
            holding_plan=holding_plan,
            backtest_result=merged,
        )
        history.save()
        return BacktestUpdateResult(
            decision=decision,
            history=history,
            segment_result=segment,
        )


def _frame_dates(frame: pd.DataFrame) -> pd.DatetimeIndex | None:
    if frame.empty:
        return pd.DatetimeIndex([])
    if isinstance(frame.index, pd.MultiIndex):
        try:
            return pd.to_datetime(frame.index.get_level_values(0))
        except (TypeError, ValueError):
            return None
    if isinstance(frame.index, pd.DatetimeIndex):
        return frame.index
    for column in ("datetime", "date", "trading_date"):
        if column in frame.columns:
            try:
                return pd.to_datetime(frame[column])
            except (TypeError, ValueError):
                return None
    try:
        converted = pd.to_datetime(frame.index)
    except (TypeError, ValueError):
        return None
    return converted if not converted.isna().all() else None


def _slice_frame(frame: pd.DataFrame, through: date) -> pd.DataFrame:
    dates = _frame_dates(frame)
    if dates is None:
        return frame.copy()
    mask = dates.date <= through
    return frame.loc[mask].copy()


def _slice_result(result: BacktestResult, through: date) -> BacktestResult:
    nav = result.nav.nav.loc[pd.to_datetime(result.nav.nav.index).date <= through].copy()
    benchmark = result.nav.benchmark_nav
    if benchmark is not None:
        benchmark = benchmark.loc[pd.to_datetime(benchmark.index).date <= through].copy()
    portfolio = _slice_frame(result.portfolio, through)
    positions = _slice_frame(result.positions, through)
    trades = _slice_frame(result.trades, through)
    return BacktestResult(
        nav=NavFrame(nav=nav, benchmark_nav=benchmark),
        portfolio=portfolio,
        summary=dict(result.summary),
        positions=positions,
        trades=trades,
        raw={
            "portfolio": portfolio,
            "stock_positions": positions,
            "trades": trades,
        },
    )


def _merge_frame(
    prefix: pd.DataFrame,
    segment: pd.DataFrame,
    *,
    deduplicate_index: bool,
) -> pd.DataFrame:
    if prefix.empty:
        return segment.copy()
    if segment.empty:
        return prefix.copy()
    merged = pd.concat([prefix, segment])
    if deduplicate_index:
        merged = merged.loc[~merged.index.duplicated(keep="last")]
    return merged.sort_index()


def _merge_series(prefix: pd.Series, segment: pd.Series) -> pd.Series:
    merged = pd.concat([prefix, segment])
    merged = merged.loc[~merged.index.duplicated(keep="last")].sort_index()
    return merged


def _merge_results(prefix: BacktestResult, segment: BacktestResult) -> BacktestResult:
    nav_series = _merge_series(prefix.nav.nav, segment.nav.nav)
    benchmark = prefix.nav.benchmark_nav
    segment_benchmark = segment.nav.benchmark_nav
    if benchmark is not None and segment_benchmark is not None:
        if len(benchmark) and len(segment_benchmark):
            segment_benchmark = segment_benchmark * float(benchmark.iloc[-1])
        benchmark = _merge_series(benchmark, segment_benchmark)
    elif segment_benchmark is not None:
        benchmark = segment_benchmark.copy()

    portfolio = _merge_frame(
        prefix.portfolio,
        segment.portfolio,
        deduplicate_index=True,
    )
    positions = _merge_frame(
        prefix.positions,
        segment.positions,
        deduplicate_index=False,
    )
    trades = _merge_frame(
        prefix.trades,
        segment.trades,
        deduplicate_index=False,
    )
    nav = NavFrame(nav=nav_series, benchmark_nav=benchmark)
    summary = dict(segment.summary)
    summary.update(nav.summary())
    if len(nav_series):
        summary.update(
            {
                "start_date": pd.Timestamp(nav_series.index.min()).date().isoformat(),
                "end_date": pd.Timestamp(nav_series.index.max()).date().isoformat(),
                "unit_net_value": float(nav_series.iloc[-1]),
                "total_returns": float(nav_series.iloc[-1] / nav_series.iloc[0] - 1),
            }
        )
    return BacktestResult(
        nav=nav,
        portfolio=portfolio,
        summary=summary,
        positions=positions,
        trades=trades,
        raw={
            "portfolio": portfolio,
            "stock_positions": positions,
            "trades": trades,
        },
    )


__all__ = [
    "BacktestCheckpoint",
    "BacktestHistory",
    "BacktestUpdateResult",
    "HoldingPlanBacktestRunner",
    "RelayAction",
    "RelayDecision",
]
