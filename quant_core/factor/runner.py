"""FactorRunner — 因子 score 标准计算器

把 BaseFactor + execute_factor 串成确定性的 score 计算流水线, 输出
FactorScoreResult(factor_values, coverage_series, universe_context, metrics)。
收益、IC、分组与多起点低频回测属于后续分析步骤, 由
`quant_core.factor.backtest` 负责。

P1: deterministic 计算落点; LLM 不直接做计算, 必走 runner。
P3: standard 结果由 factor_standard pipeline 落 {paths.factor.result}/<cat>/<name>/ (runner 不直接写 result)。
P7: forward (此 runner) → align 阶段审计 → backward 经验沉淀。

核心能力: 逐日 score 计算 + universe 标准化 + meta.md 4 节落地。
"""

from __future__ import annotations

import ast
import gc
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import warnings

import pandas as pd

from quant_core.data.matrix import MatrixAdapter
from quant_core.data.adapter.event_state import sparse_observation_asof_to_calendar
from quant_core.data.universe import (
    Universe,
    index_membership_matrix_name,
    normalize_index_order_book_id,
)
from quant_core.factor.dependency_graph import (
    FactorDAGError,
)
from quant_core.factor.execute import (
    _load_standard_trading_calendar,
    execute_factor,
)
from quant_core.factor.base import (
    BaseFactor,
    FactorArtifactRequest,
    parse_factor_artifact_commands,
)
from quant_core.factor.factor_class_registry import FactorClassRegistry
from quant_core.runtime.paths import factor_code_root
from quant_core.runtime import Runner


@dataclass
class FactorUniverseContext:
    """标准化后的 factor universe 上下文。"""

    factor_code: str
    pool: str
    matrix_name: str
    source_factor_codes: tuple[str, ...] = field(default_factory=tuple)
    inferred_from: str = ""


@dataclass
class FactorScoreResult:
    """FactorRunner 的 score 计算输出。"""

    factor_values: pd.DataFrame
    coverage_series: pd.Series
    metrics: dict[str, Any]
    universe_context: FactorUniverseContext | None = None
    cache_paths: dict[str, str] = field(default_factory=dict)
    post_processing_results: dict[str, pd.DataFrame] = field(default_factory=dict)
    run_id: str = ""
    duration_ms: int = 0

    def to_summary(self) -> dict[str, Any]:
        """轻量摘要 (不含完整序列, 用于日志 / meta.md)。"""
        coverage_mean = float(self.coverage_series.mean(skipna=True)) if len(self.coverage_series) else 0.0
        return {
            "shape": [int(self.factor_values.shape[0]), int(self.factor_values.shape[1])],
            "coverage_mean": _safe_float(coverage_mean),
            "target_universe": self.universe_context.pool if self.universe_context else None,
            "metrics": dict(self.metrics),
        }


# Backward-compatible name for callers that only need score output.
FactorResult = FactorScoreResult


def _safe_float(value: Any) -> float | None:
    try:
        f = float(value)
        if f != f:  # NaN
            return None
        return f
    except (TypeError, ValueError):
        return None


def _parquet_safe_frame(frame: pd.DataFrame) -> pd.DataFrame:
    """Return a shallow frame copy whose attrs are safe for parquet metadata."""
    if not frame.attrs:
        return frame
    out = frame.copy(deep=False)
    out.attrs = {}
    return out


class FactorRunner(Runner):
    """因子 score 标准计算器 — Runner 子类。

    用法:
        runner = FactorRunner(user="lty", factor_name="momentum_1m")
        result = runner.run(factor=MomentumFactor, start="2020-01-01", end="2024-12-31")
        # result.factor_values
    """

    runner_name = "factor_runner"
    version = "3.3.0"  # v3.3: runner 仅计算 score, 分析迁移至 factor.backtest

    def __init__(
        self,
        *,
        user: str = "default",
        factor_name: str | None = None,
        close_field: str = "ricequant_cn_eq_stock_quote_1d_close",
        adj_factor_field: str | None = None,
    ) -> None:
        """FactorRunner.

        Args:
            close_field: 用于计算 forward_returns 的 close matrix 全名
                (field_registry 已弃用 2026-05-12, 直接传 matrix 名).
                默认米筐未复权收盘价; 研究复现通常应显式传
                adj_factor_field 生成复权收益。
            adj_factor_field: 可选复权因子 matrix. 非空时 `_load_close`
                返回 close * adj_factor, 用于评估收益。
        """
        self.user = user
        self.factor_name = factor_name
        self.close_field = close_field
        self.adj_factor_field = adj_factor_field
        self._last_result: FactorResult | None = None

    @property
    def last_result(self) -> FactorResult | None:
        """run() 之后可取 FactorResult。"""
        return self._last_result

    def run(
        self,
        factor: type[BaseFactor] | None = None,
        *,
        start: str = "",
        end: str = "",
        ids: list[str] | None = None,
        universe: Universe | str | None = None,
        save_cache: bool = False,  # ★ deprecated — cache 第三层由 factor_standard pipeline 负责, 传 True 会 raise
        data_loader: Callable[[str], pd.DataFrame] | None = None,
        artifact: str | list[str] | tuple[str, ...] | dict[str, Any] | None = None,
        artifact_context: dict[str, Any] | None = None,
        skip_post: set[str] | None = None,
        progress_callback: Callable[[dict[str, Any]], None] | None = None,
        progress_every: int = 0,
        collect_post_steps: bool = True,
        collect_post_step_names: set[str] | tuple[str, ...] | list[str] | None = None,
        **extra: Any,
    ) -> FactorScoreResult:
        if save_cache:
            raise ValueError(
                "save_cache=True 已废弃 — cache 第三层由 factor_standard pipeline 负责落 "
                "({paths.factor.result}/<cat>/<name>/), FactorRunner 不再直接写结果域以避免孤儿产物。"
            )
        replay_args = {"replay", "replay_cache", "replay_data_source", "force"} & set(extra)
        if replay_args:
            names = ", ".join(sorted(replay_args))
            raise TypeError(
                f"FactorRunner.run 已废弃 ReplayCache, 不再接受参数: {names}. "
                "标准因子值缓存请走 data/pipeline/sources/factor_standard 官方 cache。"
            )
        analysis_args = {"rebalance_period", "n_groups", "entry_lag"} & set(extra)
        if analysis_args:
            names = ", ".join(sorted(analysis_args))
            raise TypeError(
                f"FactorRunner.run 不再接受分析参数: {names}. "
                "请先用 FactorRunner 计算 score, 再调用 quant_core.factor.backtest 进行 IC/分组分析。"
            )
        unsupported_args = set(extra) - {"caller"}
        if unsupported_args:
            names = ", ".join(sorted(unsupported_args))
            raise TypeError(
                f"FactorRunner.run 不接受未声明参数: {names}. "
                "请由调用方先归一化为 FactorRunner 的显式 score 参数；分析参数交给 quant_core.factor.backtest。"
            )
        if factor is None:
            raise ValueError("FactorRunner.run 需要 factor 参数 (BaseFactor 子类)")
        if not (isinstance(factor, type) and issubclass(factor, BaseFactor)):
            raise TypeError(
                f"FactorRunner 仅接受 BaseFactor 子类, 收到 {type(factor).__name__}"
            )
        if not start or not end:
            raise ValueError(
                f"FactorRunner.run 需要 start / end 日期; 当前 start={start!r} end={end!r}; "
                "请由调用方显式传入, 或在 skill/scripts 中先解析 SPEC.md。"
            )
        factor_code = self._resolve_factor_code(factor)
        if ids and universe is not None:
            raise ValueError("ids 与 universe 二选一, 不能同时给")
        universe_context = self.resolve_universe_context(
            factor=factor,
            factor_code=factor_code,
            universe=universe,
        )
        class_universe = getattr(factor, "universe", None)
        if universe is not None:
            universe_obj = self._coerce_universe(universe)
        elif universe_context is not None:
            universe_obj = self._universe_from_context(universe_context)
        elif class_universe:
            universe_obj = self._coerce_universe(class_universe)
        else:
            universe_obj = None
        execution_universe = None if ids else universe_obj
        resolved_ids = self._resolve_ids(ids, execution_universe, start, end)

        run_id = uuid.uuid4().hex
        start_ts = time.perf_counter()
        artifact_request = self._build_artifact_request(
            artifact,
            context=artifact_context,
            factor_code=factor_code,
            start=start,
            end=end,
            data_loader=data_loader,
        )

        # 1. 计算因子值。官方 factor cache 由 factor_standard pipeline 管理,
        # FactorRunner 不再维护独立 replay cache, 避免双事实源。
        factor_values = execute_factor(
            factor,
            ids=resolved_ids,
            start=start,
            end=end,
            universe=execution_universe,
            data_loader=data_loader,
            artifact_request=artifact_request,
            progress_callback=progress_callback,
            progress_every=progress_every,
        )
        symbol_membership = factor_values.attrs.get("symbol_membership")
        artifact_payload = factor_values.attrs.get("artifact_response")
        artifact_only = bool(
            isinstance(artifact_payload, dict) and artifact_payload.get("skip_score")
        )

        # 2. PostProcessing 管线 (逐 bar 截面后处理)
        post_steps = getattr(factor, "post_processing", ())
        post_results: dict[str, pd.DataFrame] | None = None
        if post_steps and not artifact_only:
            skip_all = skip_post and "*" in skip_post
            active_post_steps = tuple(
                step for step in sorted(post_steps, key=lambda p: p.index)
                if not (skip_all or (skip_post and step.name in skip_post))
            )
            collect_names = (
                {str(name) for name in collect_post_step_names}
                if collect_post_step_names is not None
                else None
            )
            if not active_post_steps:
                if progress_callback:
                    progress_callback({
                        "factor_code": factor_code,
                        "event": "post_process_start",
                        "total": int(len(factor_values.index)),
                        "steps": [],
                        "fields": [],
                    })
                post_results = {}
                if collect_post_steps and (collect_names is None or "raw" in collect_names):
                    post_results["raw"] = factor_values
                post_results["final"] = factor_values
                if progress_callback:
                    progress_callback({
                        "factor_code": factor_code,
                        "event": "post_process_done",
                        "total": int(len(factor_values.index)),
                        "outputs": list(post_results),
                    })
            else:
                from quant_core.factor.post_process import apply_post_processing

                post_fields = tuple(
                    dict.fromkeys(
                        str(step.params.get("field", ""))
                        for step in active_post_steps
                        if step.params.get("field", "")
                    )
                )
                post_field_steps = {
                    field: tuple(
                        step for step in active_post_steps
                        if str(step.params.get("field", "")) == field
                    )
                    for field in post_fields
                }
                post_field_data: dict[str, pd.DataFrame] = {}
                if data_loader:
                    for pp_field in post_fields:
                        needs_state_panel = any(
                            (
                                step.method == "neutralize"
                                and (
                                    bool(step.params.get("as_industry_dummy", False))
                                    or str(step.params.get("method", "")) == "group_zscore"
                                )
                            )
                            or step.method == "industry_group_zscore"
                            for step in post_field_steps.get(pp_field, ())
                        )
                        use_state_panel = needs_state_panel
                        try:
                            if use_state_panel:
                                post_field_data[pp_field] = MatrixAdapter().load_state_panel(
                                    pp_field,
                                    calendar=factor_values.index,
                                    universe=list(factor_values.columns),
                                )
                            else:
                                post_field_data[pp_field] = data_loader(pp_field)
                        except Exception:
                            if use_state_panel:
                                try:
                                    post_field_data[pp_field] = data_loader(pp_field)
                                except Exception:
                                    pass
                            elif needs_state_panel:
                                try:
                                    post_field_data[pp_field] = MatrixAdapter().load_state_panel(
                                        pp_field,
                                        calendar=factor_values.index,
                                        universe=list(factor_values.columns),
                                    )
                                except Exception:
                                    pass
                            else:
                                pass
                needs_history = any(step.method == "ts_standardize" for step in active_post_steps)
                if progress_callback:
                    progress_callback({
                        "factor_code": factor_code,
                        "event": "post_process_start",
                        "total": int(len(factor_values.index)),
                        "steps": [step.name for step in active_post_steps],
                        "fields": list(post_field_data),
                    })
                # 对每个 bar (日期) 逐行应用后处理。大型面板只收集调用方需要落盘的步骤；
                # 未收集的中间步骤仍逐日参与计算，但不常驻内存。
                terminal_step_name = active_post_steps[-1].name
                alias_final_to_terminal = (
                    bool(terminal_step_name)
                    and collect_post_steps
                    and (collect_names is None or terminal_step_name in collect_names)
                )
                processed_frames: dict[str, pd.DataFrame] = {}

                def ensure_post_frame(name: str) -> pd.DataFrame:
                    frame = processed_frames.get(name)
                    if frame is None:
                        frame = pd.DataFrame(
                            index=factor_values.index,
                            columns=factor_values.columns,
                            dtype="float64",
                        )
                        processed_frames[name] = frame
                    return frame

                if collect_post_steps:
                    for step in active_post_steps:
                        if collect_names is None or step.name in collect_names:
                            ensure_post_frame(step.name)
                if not alias_final_to_terminal:
                    ensure_post_frame("final")

                for pos, date_str in enumerate(factor_values.index, start=1):
                    raw_row = factor_values.loc[date_str]
                    # 构造 bar_data: 各 dep 取该日期行 (后处理 field 必须已在 dependency 中声明)
                    bar_data_proxy: dict[str, pd.DataFrame] = {}
                    for pp_field, full in post_field_data.items():
                        try:
                            bar_data_proxy[pp_field] = full.loc[:date_str].tail(1)
                        except Exception:
                            bar_data_proxy[pp_field] = full.reindex([date_str])
                    step_results = apply_post_processing(
                        raw_row, active_post_steps, bar_data_proxy, skip=skip_post,
                        history=factor_values.loc[:date_str] if needs_history else None,
                    )
                    for name, series in step_results.items():
                        if name == "raw":
                            continue
                        if name == "final" and alias_final_to_terminal:
                            continue
                        if name != "final" and not collect_post_steps:
                            continue
                        if (
                            name != "final"
                            and collect_names is not None
                            and name not in collect_names
                        ):
                            continue
                        target = ensure_post_frame(name)
                        common_columns = target.columns.intersection(series.index)
                        if len(common_columns):
                            target.loc[date_str, common_columns] = series.reindex(common_columns)
                    if progress_callback and progress_every and (
                        pos == 1 or pos == len(factor_values.index) or pos % progress_every == 0
                    ):
                        progress_callback({
                            "factor_code": factor_code,
                            "event": "post_process_progress",
                            "done": int(pos),
                            "total": int(len(factor_values.index)),
                            "current_date": str(date_str),
                        })

                # 合并为 DataFrame (每个步骤一个)
                post_results = {}
                if collect_post_steps and (collect_names is None or "raw" in collect_names):
                    post_results["raw"] = factor_values
                post_results.update(processed_frames)
                if alias_final_to_terminal and terminal_step_name in post_results:
                    post_results["final"] = post_results[terminal_step_name]
                if progress_callback:
                    progress_callback({
                        "factor_code": factor_code,
                        "event": "post_process_done",
                        "total": int(len(factor_values.index)),
                        "outputs": list(post_results),
                    })
                # 最终因子值用 "final" 版本
                if "final" in post_results and not post_results["final"].empty:
                    factor_values = post_results["final"]
            if isinstance(symbol_membership, pd.DataFrame):
                aligned_membership = symbol_membership.reindex(
                    index=factor_values.index, columns=factor_values.columns,
                ).fillna(False).astype(bool)
                factor_values = factor_values.where(aligned_membership)
                factor_values.attrs["symbol_membership"] = aligned_membership

        coverage_series = self._score_coverage_series(factor_values)

        duration_ms = int((time.perf_counter() - start_ts) * 1000)
        metrics = {
            "n_dates": int(factor_values.shape[0]),
            "n_symbols": int(factor_values.shape[1]),
            "universe": execution_universe.pool if execution_universe else None,
            "target_universe": universe_context.pool if universe_context else None,
            "target_universe_matrix": universe_context.matrix_name if universe_context else None,
            "universe_inferred_from": universe_context.inferred_from if universe_context else None,
            "symbol_pit_mask": isinstance(
                factor_values.attrs.get("symbol_membership"), pd.DataFrame,
            ),
        }
        if isinstance(artifact_payload, dict):
            metrics["artifact"] = artifact_payload
            metrics["artifact_only"] = artifact_only
        result = FactorScoreResult(
            factor_values=factor_values,
            coverage_series=coverage_series,
            metrics=metrics,
            universe_context=universe_context,
            post_processing_results=post_results or {},
            run_id=run_id,
            duration_ms=duration_ms,
        )

        self._last_result = result
        return result

    # ----- 内部 -----

    def run_many(
        self,
        factors: list[type[BaseFactor]],
        *,
        score_dir: Path,
        stage: str = "research",
        start: str = "",
        end: str = "",
        ids: list[str] | None = None,
        universe: Universe | str | None = None,
        skip_post: set[str] | None = None,
        artifact: str | list[str] | tuple[str, ...] | dict[str, Any] | None = None,
        artifact_context: dict[str, Any] | None = None,
        registry: FactorClassRegistry | None = None,
        on_factor_start: Callable[[type[BaseFactor]], None] | None = None,
        on_factor_done: Callable[[type[BaseFactor], FactorScoreResult], None] | None = None,
        on_factor_progress: Callable[[type[BaseFactor], dict[str, Any]], None] | None = None,
        progress_every: int = 0,
        collect_post_steps: bool = False,
        collect_post_step_names: set[str] | tuple[str, ...] | list[str] | None = None,
        keep_results: bool = True,
    ) -> dict[str, FactorScoreResult]:
        """★ v2: 多因子按依赖拓扑串行执行 (单进程, 进程级并行留后续 pstarmap 升级).

        - 内部按 Dependency 拓扑排序; 上游 factor (依赖中的 factor_code) 先跑
        - 每个 factor 的 score 落 score_dir/<FACTOR_CODE>/score.parquet
        - 下游 factor 跑时, data_loader 自动从 score_dir/<UPSTREAM_FC>/ 读取
        - 上游 factor 如果是已 standard 入库的, data_loader 自动 fallback {paths.factor.result}/<cat>/<FC>/

        Args:
            factors: BaseFactor 子类列表; 含全部 research_replication + matrix_derived
            score_dir: 当前 round 的 factors 目录 (e.g. rounds/r2/factors/)
            stage: "research" (默认) / "standard" — 决定 fallback 路径
            其他: 同 run()
            on_factor_start: 每个 factor 开始前的回调 (e.g. 写 current 进度)
            on_factor_done: 每个 factor 跑完的回调 (e.g. 写 score summary / progress)
            on_factor_progress: 单 factor 内部依赖加载 / 逐 bar 进度回调
            progress_every: 每 N 个 output date 触发一次逐 bar 进度; 0 表示不触发
            collect_post_steps: 是否保留每个 post_process 中间步骤; 批量 score 默认只保留 final 以控制内存

        Returns:
            dict[factor_code → FactorResult]
        """
        score_dir = Path(score_dir)
        score_dir.mkdir(parents=True, exist_ok=True)
        if registry is None:
            registry = FactorClassRegistry().discover()
        # 拓扑分层
        layers = topological_layers(factors, registry=registry)
        # data_loader (复用同一个, 内部缓存 registry; local_factor_codes 含本次全部, 必走 score_dir)
        local_codes = {f.factor_code for f in factors}
        loader = make_loader(
            stage=stage, score_dir=score_dir,
            registry=registry, local_factor_codes=local_codes,
        )

        results: dict[str, FactorScoreResult] = {}
        for layer_idx, layer in enumerate(layers):
            for cls in layer:
                fc = cls.factor_code
                if on_factor_start is not None:
                    on_factor_start(cls)
                fc_dir = score_dir / fc
                fc_dir.mkdir(parents=True, exist_ok=True)
                factor_artifact_context = {
                    **(artifact_context or {}),
                    "stage": stage,
                    "score_dir": str(score_dir),
                    "factor_score_dir": str(fc_dir),
                    "factor_code": fc,
                }
                # 跑单 factor
                result = self.run(
                    factor=cls,
                    start=start, end=end,
                    ids=ids, universe=universe,
                    save_cache=False,                  # cache 由调用方决定 (score_dir 自行落)
                    data_loader=loader,                 # ★ v2 loader
                    artifact=artifact,
                    artifact_context=factor_artifact_context,
                    skip_post=skip_post,
                    progress_callback=(
                        (lambda payload, cls=cls: on_factor_progress(cls, payload))
                        if on_factor_progress is not None else None
                    ),
                    progress_every=progress_every,
                    collect_post_steps=collect_post_steps,
                    collect_post_step_names=collect_post_step_names,
                )
                # 落 score 到 score_dir/<FC>/score.parquet
                if not result.metrics.get("artifact_only"):
                    _parquet_safe_frame(result.factor_values).to_parquet(fc_dir / "score.parquet")
                if on_factor_done is not None:
                    on_factor_done(cls, result)
                if keep_results:
                    results[fc] = result
                else:
                    results[fc] = FactorScoreResult(
                        factor_values=pd.DataFrame(),
                        coverage_series=pd.Series(dtype=float),
                        metrics=dict(result.metrics),
                        universe_context=result.universe_context,
                        run_id=result.run_id,
                        duration_ms=result.duration_ms,
                    )
                    del result
                    gc.collect()
        return results

    def _resolve_factor_code(self, factor: type[BaseFactor]) -> str:
        return factor.factor_code or factor.__name__

    def _build_artifact_request(
        self,
        artifact: str | list[str] | tuple[str, ...] | dict[str, Any] | None,
        *,
        context: dict[str, Any] | None,
        factor_code: str,
        start: str,
        end: str,
        data_loader: Callable[[str], pd.DataFrame] | None,
    ) -> FactorArtifactRequest | None:
        commands, raw = parse_factor_artifact_commands(artifact)
        if not commands:
            return None
        merged_context = {
            "runner": self.runner_name,
            "user": self.user,
            "factor_name": self.factor_name or "",
            **(context or {}),
        }
        return FactorArtifactRequest(
            commands=commands,
            raw=raw,
            start=start,
            end=end,
            factor_code=factor_code,
            stage=str(merged_context.get("stage") or ""),
            context=merged_context,
            data_loader=data_loader,
        )

    def resolve_universe_context(
        self,
        *,
        factor: type[BaseFactor] | None = None,
        factor_code: str | None = None,
        universe: Universe | str | None = None,
    ) -> FactorUniverseContext | None:
        """Resolve the target universe for score calculation.

        Precedence:
        1. explicit run argument ``universe``
        2. factor class ``universe`` attribute
        3. standard-factor inference from StateIndex/upstream dependencies
        """

        code = str(factor_code or getattr(factor, "factor_code", "") or self.factor_name or "").upper()
        if universe is not None:
            return self._context_from_universe_spec(code, universe, inferred_from="run_arg")
        class_universe = getattr(factor, "universe", None) if factor is not None else None
        if class_universe is not None:
            context = self._context_from_universe_spec(code, class_universe, inferred_from="factor.py:universe")
            if context is not None:
                return context
        if code:
            return infer_standard_factor_universe(code)
        return None

    def load_target_universe_frame(
        self,
        context: FactorUniverseContext | None,
        score_index: pd.Index,
        *,
        columns: pd.Index | list[str] | None = None,
        strict: bool = False,
    ) -> pd.DataFrame | None:
        """见模块级同名函数; ``strict=True`` 时目标池成分缺失将 fail-closed。"""
        return load_target_universe_frame(
            context, score_index, columns=columns, strict=strict
        )

    def load_close(
        self,
        data_loader: Callable[[str], pd.DataFrame] | None = None,
        *,
        ids: list[str] | None = None,
        start: str,
        end: str = "",
    ) -> pd.DataFrame:
        """Load adjusted close for downstream analysis/backtest."""

        return self._load_close(data_loader, ids=ids, start=start, end=end)

    def _context_from_universe_spec(
        self,
        factor_code: str,
        universe: Universe | str,
        *,
        inferred_from: str,
    ) -> FactorUniverseContext | None:
        if isinstance(universe, Universe):
            pool = (
                normalize_index_order_book_id(universe.index_code)
                if universe.index_code
                else universe.pool
            )
        else:
            pool = str(universe).strip().lower()
            if pool in {"all", "all_data"}:
                pool = "all_market"
            elif pool != "all_market":
                try:
                    pool = normalize_index_order_book_id(pool)
                except Exception:  # noqa: BLE001
                    pass
        matrix_name = universe_matrix_name(pool)
        if not matrix_name:
            return None
        return FactorUniverseContext(
            factor_code=factor_code,
            pool=pool,
            matrix_name=matrix_name,
            source_factor_codes=(factor_code,) if factor_code else (),
            inferred_from=inferred_from,
        )

    def _universe_from_context(self, context: FactorUniverseContext | None) -> Universe | None:
        if context is None:
            return None
        return self._coerce_universe(context.pool)

    def _coerce_universe(self, universe: Universe | str | None) -> Universe | None:
        if universe is None:
            return None
        if isinstance(universe, Universe):
            return universe
        # 字符串路径
        pool = str(universe).strip().lower()
        if pool in {"all", "all_market", "all_data"}:
            return Universe.all_market()
        try:
            return Universe.index_members(pool)
        except Exception as exc:  # noqa: BLE001
            raise ValueError(
                f"未知 universe 关键字: {universe!r}; 请使用 RiceQuant 指数代码 "
                "如 000300.XSHG / 000905.XSHG / 000852.XSHG，或 all_market / custom Universe。"
            ) from exc

    def _resolve_ids(
        self,
        ids: list[str] | None,
        universe: Universe | None,
        start: str,
        end: str,
    ) -> list[str] | None:
        """ids 与 universe 二选一; universe 时取期间内所有日期成员的并集。"""
        if ids and universe:
            raise ValueError("ids 与 universe 二选一, 不能同时给")
        if universe is None:
            return list(ids) if ids else None
        if universe.pool == "all_market":
            return None  # 全市场
        if universe.pool == "custom":
            return list(universe.members)
        # 标准池: 取 [start, end] 内每日成员的并集 (后续按日做更细粒度)
        # ★ 使用地区标准交易日历, 不再从 close matrix 推断共同交易日。
        dates: list[str] = []
        try:
            dates = _load_standard_trading_calendar(
                [self.close_field],
                start=start,
                end=end,
            )
        except Exception:  # noqa: BLE001
            pass
        if not dates:
            try:
                dates = pd.date_range(start, end, freq="B").strftime("%Y-%m-%d").tolist()
            except Exception:  # noqa: BLE001
                dates = [start, end]
        members_by_date = universe.members_for_dates(dates)
        union = sorted({s for syms in members_by_date.values() for s in syms})
        return union or None

    @staticmethod
    def _score_coverage_series(factor_values: pd.DataFrame) -> pd.Series:
        """每日 score coverage, using runtime membership if available."""
        if factor_values.empty:
            return pd.Series(dtype=float, name="coverage")
        universe_mask = pd.DataFrame(True, index=factor_values.index, columns=factor_values.columns)
        membership = factor_values.attrs.get("symbol_membership")
        if isinstance(membership, pd.DataFrame):
            membership = membership.reindex(
                index=factor_values.index, columns=factor_values.columns,
            ).fillna(False).astype(bool)
            universe_mask = membership
        denominator = universe_mask.sum(axis=1).astype(float)
        valid = (factor_values.notna() & universe_mask).sum(axis=1).astype(float)
        coverage = valid.divide(denominator).where(denominator > 0).fillna(0.0)
        coverage.name = "coverage"
        coverage.index.name = "date"
        return coverage.round(4)

    def _load_close(
        self,
        data_loader: Callable[[str], pd.DataFrame] | None,
        *,
        ids: list[str] | None,
        start: str,
        end: str,
    ) -> pd.DataFrame:
        if data_loader is not None:
            df = data_loader(self.close_field)
        else:
            from quant_core.data.matrix import MatrixAdapter
            # ★ field_registry 已弃用: close_field 直接是 matrix 全名
            df = MatrixAdapter().get_matrix(self.close_field, warn_stale=False)
        df = df.copy()
        # ★ 双 index 处理: MultiIndex(ann_date, biz_date) → 扁平化
        if isinstance(df.index, pd.MultiIndex) and df.index.nlevels == 2:
            df = df.sort_index().reset_index(level="biz_date", drop=True)
            df = df[~df.index.duplicated(keep="last")]
        from quant_core.factor.execute import _normalize_date_index, _normalize_symbol_columns
        _normalize_date_index(df)
        _normalize_symbol_columns(df)
        df = df.sort_index().sort_index(axis=1)
        if ids:
            df = df.reindex(columns=ids)
        if start:
            df = df.loc[df.index >= str(start)]
        if end:
            df = df.loc[df.index <= str(end)]
        calendar = _load_standard_trading_calendar(
            [self.close_field, self.adj_factor_field or ""],
            loader=data_loader,
            start=start,
            end=end,
            fallback_index=df.index,
        )
        df = df.reindex(calendar)
        if self.adj_factor_field:
            if data_loader is not None:
                adj = data_loader(self.adj_factor_field)
            else:
                from quant_core.data.matrix import MatrixAdapter
                adj = MatrixAdapter().get_matrix(self.adj_factor_field, warn_stale=False)
            adj = adj.copy()
            if isinstance(adj.index, pd.MultiIndex) and adj.index.nlevels == 2:
                adj = adj.sort_index().reset_index(level="biz_date", drop=True)
                adj = adj[~adj.index.duplicated(keep="last")]
            _normalize_date_index(adj)
            _normalize_symbol_columns(adj)
            adj = adj.sort_index().sort_index(axis=1)
            if ids:
                adj = adj.reindex(columns=ids)
            if start:
                adj = adj.loc[adj.index >= str(start)]
            if end:
                adj = adj.loc[adj.index <= str(end)]
            adj = sparse_observation_asof_to_calendar(
                adj.reindex(columns=df.columns),
                df.index,
            )
            df = df.astype(float).multiply(adj.astype(float))
        return df


# ───────────────────────────────────────────────────────────────
# v2: data_loader 工厂 + 多因子拓扑跑 (run_many)
# ───────────────────────────────────────────────────────────────


def make_loader(
    *,
    stage: str = "research",
    score_dir: Path | None = None,
    registry: FactorClassRegistry | None = None,
    local_factor_codes: set[str] | None = None,
) -> Callable[[str], pd.DataFrame]:
    """data_loader v2 — 自动识别 factor_code vs matrix 名.

    Args:
        stage: "research" — 优先读 score_dir/<FC>/score.parquet, fallback {paths.factor.result}/<cat>/<FC>/
               "standard" — 仅读 {paths.factor.result}/<cat>/<FC>/score.parquet
        score_dir: research 阶段的 rounds/r[N]/factors/ 路径 (research 必填, standard 忽略)
        registry: 注入 FactorClassRegistry, 不传则自动 discover
        local_factor_codes: 本次 run_many 内的 factor codes — 这些 factor 必然走 score_dir
                            (不查 FactorClassRegistry, 也不读 cache; 因为本次正在跑, 未入 registry)

    Q6 优先级: local_factor_codes > FactorClassRegistry > MatrixCatalog (always);
              命中 factor_code 后, research 优先 rounds, standard 仅 cache.
    """
    from quant_core.data.matrix import MatrixAdapter
    if registry is None:
        registry = FactorClassRegistry().discover()
    reg = registry
    adapter = MatrixAdapter()
    local_codes = local_factor_codes or set()

    def loader(field: str) -> pd.DataFrame:
        # 1. 本次 run_many 内 factor (临时, 必走 score_dir)
        if field in local_codes:
            if score_dir is None:
                raise ValueError(
                    f"local factor {field!r} 但 score_dir=None"
                )
            round_path = Path(score_dir) / field / "score.parquet"
            if not round_path.exists():
                raise FileNotFoundError(
                    f"local factor {field!r} score 不存在: {round_path}; "
                    f"上游 factor 应在拓扑顺序中先跑 (run_many 内部 bug)"
                )
            return pd.read_parquet(round_path)
        # 2. research round 里已有的上游 factor 分数 (续跑/分段跑时使用)
        if stage == "research" and score_dir is not None:
            round_path = Path(score_dir) / field / "score.parquet"
            if round_path.exists():
                return pd.read_parquet(round_path)
        # 3. FactorClassRegistry (跨项目 factor)
        try:
            entry = reg.get(field)
        except KeyError:
            entry = None
        if entry is not None:
            # research 阶段优先 rounds, fallback cache
            if stage == "research":
                if score_dir is not None:
                    round_path = Path(score_dir) / field / "score.parquet"
                    if round_path.exists():
                        return pd.read_parquet(round_path)
                cache_path = entry.cache_dir / "score.parquet"
                if cache_path.exists():
                    return pd.read_parquet(cache_path)
                raise FileNotFoundError(
                    f"factor {field!r} score 不存在: 既不在 rounds 也不在 cache ({entry.cache_dir})"
                )
            else:  # standard
                cache_path = entry.cache_dir / "score.parquet"
                if not cache_path.exists():
                    raise FileNotFoundError(
                        f"factor {field!r} cache 不存在: {cache_path} (standard 阶段不读 rounds)"
                    )
                return pd.read_parquet(cache_path)
        # 4. 否则 MatrixCatalog
        return adapter.get_matrix(field, warn_stale=False)
    setattr(loader, "_aqh_matrix_root", adapter.matrix_root)
    setattr(loader, "_aqh_code_style", adapter.code_style)
    setattr(loader, "_aqh_matrix_adapter", adapter)
    return loader


def topological_layers(
    factors: list[type[BaseFactor]],
    *,
    registry: FactorClassRegistry | None = None,
) -> list[list[type[BaseFactor]]]:
    """对 factor 列表按 Dependency 拓扑排序, 返回分层列表 (同层无依赖关系, 可并行).

    Dependency.field 是 factor_code 时, 视为 factor 依赖; 是 matrix 名时视为叶子 (matrix 不在 DAG 内).

    Raises:
        FactorDAGError: 检测到环 / 自依赖
        KeyError: 引用了不在 factors 中的 factor_code (上游未提供)
    """
    if not factors:
        return []
    if registry is None:
        registry = FactorClassRegistry().discover()
    code_to_cls = {f.factor_code: f for f in factors}
    # 检 factor_code 内部唯一
    if len(code_to_cls) != len(factors):
        from collections import Counter
        dups = [k for k, v in Counter(f.factor_code for f in factors).items() if v > 1]
        raise ValueError(f"factor 列表 factor_code 重复: {dups}")

    # 建 DAG: factor → upstream factors (按 Dependency)
    edges: dict[str, set[str]] = {code: set() for code in code_to_cls}
    for cls in factors:
        defn = cls.definition()
        for dep in defn.dependencies:
            field = dep.field
            # 是 factor 依赖 (本组内 or FactorClassRegistry 全局已注册) → 加边
            if field in code_to_cls:
                if field == cls.factor_code:
                    raise FactorDAGError(f"{cls.factor_code} 自依赖")
                edges[cls.factor_code].add(field)
            # 否则视为 matrix 依赖 (叶子), 不加边
            # 注意: 如果 field 是 FactorClassRegistry 注册的但不在本组内 — 视为外部已就绪
            #       (research 期已有 cache, 或 standard 期已入库), 不阻塞本次跑

    # 拓扑排序 — Kahn 算法分层
    in_degree: dict[str, int] = {code: 0 for code in code_to_cls}
    reverse: dict[str, set[str]] = {code: set() for code in code_to_cls}
    for code, upstreams in edges.items():
        in_degree[code] = len(upstreams)
        for up in upstreams:
            reverse[up].add(code)

    layers: list[list[type[BaseFactor]]] = []
    remaining = dict(in_degree)
    while remaining:
        current_layer = [code for code, deg in remaining.items() if deg == 0]
        if not current_layer:
            cycle_nodes = list(remaining)
            raise FactorDAGError(f"factor 依赖图存在环: {cycle_nodes}")
        layers.append([code_to_cls[c] for c in sorted(current_layer)])
        for code in current_layer:
            del remaining[code]
            for down in reverse[code]:
                if down in remaining:
                    remaining[down] -= 1
    return layers


# ───────────────────────────────────────────────────────────────
# Target-universe normalization (runner boundary)
# ───────────────────────────────────────────────────────────────


def default_project_root() -> Path:
    return Path(__file__).resolve().parents[2]


def universe_matrix_name(pool: str | None) -> str | None:
    """Map a universe key to the default membership matrix name.

    ``pool`` 的推荐全局标记是米筐指数代码, 如 ``000300.XSHG``。
    旧别名仍兼容；当前默认成分事实源回切到 GILD, 但调用侧 key 不变。
    """

    if not pool:
        return None
    normalized = str(pool).strip().lower()
    if normalized in {"", "custom"}:
        return None
    if normalized in {"all", "all_market", "all_data"}:
        return None
    try:
        return index_membership_matrix_name(normalized)
    except Exception:  # noqa: BLE001
        return None


def infer_standard_factor_universe(
    factor_code: str,
    *,
    project_root: Path | None = None,
    max_depth: int = 4,
) -> FactorUniverseContext | None:
    """Infer a standard factor's target universe from factor.py/upstream deps."""

    from quant_core.state_index import query

    root = Path(project_root) if project_root is not None else default_project_root()
    visiting: set[str] = set()
    memo: dict[str, FactorUniverseContext | None] = {}

    def entity_for(code: str) -> dict | None:
        normalized = str(code).upper()
        return query.get_entity(
            "factor_standard",
            normalized,
            active_only=True,
        ) or query.get_entity(
            "factor_standard",
            normalized.lower(),
            active_only=True,
        )

    def factor_py_for(entity: dict) -> Path | None:
        source_path = entity.get("source_path") or ""
        if not source_path:
            return None
        path = (root / source_path / "factor.py").resolve()
        try:
            path.relative_to(factor_code_root().resolve())
        except ValueError:
            return None
        return path if path.exists() else None

    def walk(code: str, depth: int) -> FactorUniverseContext | None:
        normalized = str(code).upper()
        if normalized in memo:
            return memo[normalized]
        if normalized in visiting or depth > max_depth:
            return None
        visiting.add(normalized)
        entity = entity_for(normalized)
        if entity is None:
            visiting.discard(normalized)
            memo[normalized] = None
            return None
        factor_py = factor_py_for(entity)
        if factor_py is not None:
            pool = _parse_universe_pool(factor_py)
            matrix_name = universe_matrix_name(pool)
            if pool and matrix_name:
                result = FactorUniverseContext(
                    factor_code=normalized,
                    pool=str(pool).strip().lower(),
                    matrix_name=matrix_name,
                    source_factor_codes=(normalized,),
                    inferred_from="factor.py:universe",
                )
                visiting.discard(normalized)
                memo[normalized] = result
                return result

        child_contexts: list[FactorUniverseContext] = []
        for dep in entity.get("dependencies", []) or []:
            if dep.get("dep_type") != "factor":
                continue
            child = walk(dep.get("dep_code", ""), depth + 1)
            if child is not None:
                child_contexts.append(child)
        pools = {child.pool for child in child_contexts}
        if len(pools) != 1:
            visiting.discard(normalized)
            memo[normalized] = None
            return None
        child_pool = next(iter(pools))
        matrix_name = universe_matrix_name(child_pool)
        if not matrix_name:
            visiting.discard(normalized)
            memo[normalized] = None
            return None
        source_codes = tuple(
            dict.fromkeys(
                code
                for child in child_contexts
                for code in child.source_factor_codes
            )
        )
        result = FactorUniverseContext(
            factor_code=normalized,
            pool=child_pool,
            matrix_name=matrix_name,
            source_factor_codes=source_codes,
            inferred_from="upstream_factor_dependencies",
        )
        visiting.discard(normalized)
        memo[normalized] = result
        return result

    return walk(factor_code, 0)


def load_target_universe_frame(
    context: FactorUniverseContext | None,
    score_index: pd.Index,
    *,
    project_root: Path | None = None,
    columns: pd.Index | list[str] | None = None,
    strict: bool = False,
) -> pd.DataFrame | None:
    """Load a boolean target-universe membership frame for score dates.

    Args:
        strict: 当 ``context`` 已指定目标池、但其成分 matrix 不可用时的行为。
            ``False`` (默认, 保持历史行为) 返回 ``None`` 并发 ``RuntimeWarning``;
            ``True`` 抛 ``FileNotFoundError``。

    ``context is None`` 表示调用方**没有指定**目标池, 返回 ``None`` 是正常语义
    (不施加任何池约束), 不受 ``strict`` 影响。

    ``context`` 非 None 却拿不到成分 matrix 则是**配置或数据缺失**: 历史实现在此
    静默返回 ``None``, 使回测悄悄退回全域而调用方无从察觉 —— 2026-09-09 曾因此让
    三个不同目标池 (全域/沪深300/中证500) 跑出逐字节相同的结果, 且参数文件里仍如实
    记着 ``universe: hs300``。故默认改为发出告警 (行为不变, 打破静默), 需要
    fail-closed 的调用方显式传 ``strict=True``。
    """

    if context is None:
        return None
    root = Path(project_root) if project_root is not None else default_project_root()
    dates = pd.DatetimeIndex(score_index).dropna().sort_values()
    if len(dates) == 0:
        return None
    adapter = MatrixAdapter(matrix_root=root / ".data" / "matrix")
    try:
        frame = adapter.get_matrix(
            context.matrix_name,
            start=dates.min().date().isoformat(),
            end=dates.max().date().isoformat(),
            warn_stale=False,
        )
    except (FileNotFoundError, KeyError, ValueError) as exc:
        message = (
            f"目标池已指定为 {context.pool!r} (来源 {context.inferred_from!r}), 但成分 matrix "
            f"{context.matrix_name!r} 不可用: {type(exc).__name__}: {exc}. "
            "调用方将退回不受池约束的全域 —— 结果会与「未指定目标池」逐字节相同。"
        )
        if strict:
            raise FileNotFoundError(message) from exc
        warnings.warn(message, RuntimeWarning, stacklevel=2)
        return None
    if not isinstance(frame.index, pd.DatetimeIndex):
        frame = frame.copy()
        frame.index = pd.to_datetime(frame.index)
    frame = frame.sort_index()
    if columns is not None:
        frame = frame.reindex(columns=list(columns))
    return frame.fillna(0).astype("float64").ne(0.0)


def _parse_universe_pool(factor_py: Path) -> str | None:
    try:
        tree = ast.parse(factor_py.read_text(encoding="utf-8"))
    except SyntaxError:
        return None

    from quant_core.factor.ast_decorator import factor_def_keywords, find_factor_def_call

    module_values = _module_string_values(tree)
    for node in tree.body:
        if not isinstance(node, ast.ClassDef):
            # function 形态: @factor_def(..., universe="...") keyword
            call = find_factor_def_call(node)
            if call is not None:
                expr = factor_def_keywords(call).get("universe")
                if expr is not None:
                    value = _eval_string_expr(expr, module_values)
                    if value:
                        return value.strip().lower()
            continue
        is_factor = node.name == "Factor" or any(_is_base_factor(base) for base in node.bases)
        if not is_factor:
            continue
        for stmt in node.body:
            if not isinstance(stmt, ast.Assign) or len(stmt.targets) != 1:
                continue
            target = stmt.targets[0]
            if not isinstance(target, ast.Name) or target.id != "universe":
                continue
            value = _eval_string_expr(stmt.value, module_values)
            if value:
                return value.strip().lower()
    return None


def _module_string_values(tree: ast.Module) -> dict[str, str]:
    values: dict[str, str] = {}
    for node in tree.body:
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        target = node.targets[0]
        if not isinstance(target, ast.Name):
            continue
        value = _eval_string_expr(node.value, values)
        if value is not None:
            values[target.id] = value
    return values


def _eval_string_expr(node: ast.AST, values: dict[str, str]) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Name):
        return values.get(node.id)
    if isinstance(node, ast.Call) and _is_environ_get(node):
        if len(node.args) >= 2:
            default = node.args[1]
            if isinstance(default, ast.Constant) and isinstance(default.value, str):
                return default.value
    return None


def _is_environ_get(node: ast.Call) -> bool:
    func = node.func
    return (
        isinstance(func, ast.Attribute)
        and func.attr == "get"
        and isinstance(func.value, ast.Attribute)
        and func.value.attr == "environ"
        and isinstance(func.value.value, ast.Name)
        and func.value.value.id == "os"
    )


def _is_base_factor(node: ast.AST) -> bool:
    if isinstance(node, ast.Name):
        return node.id == "BaseFactor"
    if isinstance(node, ast.Attribute):
        return node.attr == "BaseFactor"
    return False
