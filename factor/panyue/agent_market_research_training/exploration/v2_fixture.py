"""v2 小型全链路fixture：8→4→loss→12、隐藏teacher、resume与validation冻结。"""

from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from collections import Counter
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np

from .v2_config import (
    V2ConfigBound,
    V2ProjectConfig,
    canonical_mapping_hash,
    canonical_mapping_hash_excluding,
)
from .v2_codex_runtime import V2CodexRuntime
from .v2_loss import V2RichLossEvaluator
from .v2_prompt import V2PromptCompiler
from .v2_qoder_runtime import V2QoderInvocation, V2QoderRuntime
from .v2_types import (
    V2ContextRecord,
    V2NodeDirection,
    V2PublicInputView,
    V2TeacherAtom,
    V2TeacherReport,
    V2WindowSpec,
    V2WindowTeacherPack,
)
from .v2_workflow import V2WorkflowRunner


class V2FixtureError(RuntimeError):
    """fixture barrier、缓存、teacher隔离或Prompt冻结失败。"""


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _hash_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _atomic_json(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_bytes((json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8"))
    os.replace(temporary, path)


def _read_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise V2FixtureError(f"兼容门产物不存在: {path}")
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise V2FixtureError(f"兼容门产物JSON非法: {path}") from exc
    if not isinstance(value, dict):
        raise V2FixtureError(f"兼容门产物顶层必须为对象: {path}")
    return value


class _FixtureEmbedding(V2ConfigBound):
    def __init__(self, cfg: V2ProjectConfig) -> None:
        super().__init__(cfg)

    def encode(
        self,
        cfg: V2ProjectConfig,
        texts: Sequence[str],
    ) -> np.ndarray:
        self.require_config(cfg)
        dimension = int(cfg.get("models.embedding.output_dimension"))
        rows: list[np.ndarray] = []
        for text in texts:
            digest = hashlib.sha256(str(text).encode("utf-8")).digest()
            seed = int.from_bytes(digest[:8], "big", signed=False)
            values = np.random.default_rng(seed).standard_normal(dimension).astype(np.float32)
            values /= np.linalg.norm(values)
            rows.append(values)
        return np.stack(rows, axis=0) if rows else np.empty((0, dimension), dtype=np.float32)


class _FixtureRuntime(V2ConfigBound):
    def __init__(self, cfg: V2ProjectConfig) -> None:
        super().__init__(cfg)
        self._lock = threading.Lock()
        self._active: dict[str, int] = {key: 0 for key in ("workspace", "generation", "backward")}
        self.max_active: dict[str, int] = dict(self._active)
        self.real_calls: dict[str, int] = dict(self._active)
        self.generation_barrier_successes = 0
        self.backward_request_contains_total = False

    def invoke(
        self,
        cfg: V2ProjectConfig,
        request: Mapping[str, Any],
        *,
        system_prompt: str,
        model_role: str,
        expected_schema: str,
        ledger_path: str | Path,
        payload_validator: Any,
        workspace_snapshot: Mapping[str, Any] | None = None,
        allow_tools: bool,
    ) -> V2QoderInvocation:
        self.require_config(cfg)
        path = Path(ledger_path)
        if path.is_file():
            cached = json.loads(path.read_text(encoding="utf-8"))
            payload = dict(payload_validator(cached["payload"]))
            if model_role == "generation":
                with self._lock:
                    self.generation_barrier_successes += 1
            return self._invocation(
                cfg,
                payload=payload,
                system_prompt=system_prompt,
                request=request,
                model_role=model_role,
                cache_hit=True,
            )
        with self._lock:
            self._active[model_role] += 1
            self.max_active[model_role] = max(self.max_active[model_role], self._active[model_role])
            self.real_calls[model_role] += 1
        try:
            time.sleep(0.02)
            payload = self._payload(cfg, request, expected_schema)
            payload = dict(payload_validator(payload))
            _atomic_json(path, {"payload": payload})
            if model_role == "generation":
                with self._lock:
                    self.generation_barrier_successes += 1
            return self._invocation(
                cfg,
                payload=payload,
                system_prompt=system_prompt,
                request=request,
                model_role=model_role,
                cache_hit=False,
            )
        finally:
            with self._lock:
                self._active[model_role] -= 1

    def _payload(
        self,
        cfg: V2ProjectConfig,
        request: Mapping[str, Any],
        expected_schema: str,
    ) -> dict[str, Any]:
        self.require_config(cfg)
        node_id = str(request["node_id"] if "node_id" in request else request["target_node_id"])
        if expected_schema == "semantic_node_output.v2":
            hashes = [
                record["document_id_hash"]
                for records in request["public_input"]["channels"].values()
                for record in records
            ]
            return {
                "schema_version": expected_schema,
                "evidence": [
                    {
                        "text": "市场风险偏好回升",
                        "document_hashes": [hashes[0]],
                    }
                ],
                "conflicts": [
                    {
                        "text": "盈利修复与估值约束相互竞争",
                        "document_hashes": [hashes[0]],
                    }
                ],
                "causal_links": [
                    {
                        "cause": "流动性改善",
                        "relation": "推动",
                        "effect": "风险偏好回升",
                        "conditions": ["盈利预期稳定"],
                        "document_hashes": [hashes[0]],
                    }
                ],
                "conclusions": [
                    {
                        "text": "结构性机会增加",
                        "document_hashes": [hashes[0]],
                    }
                ],
                "unknowns": ["政策传导速度"],
            }
        if expected_schema == "alpha_beta_head_output.v2":
            semantic_ids = [item["node_id"] for item in request["semantic_outputs"]]
            return {
                "schema_version": expected_schema,
                "beta_text": "流动性与盈利预期共同塑造风险偏好的系统机制。",
                "alpha_text": "在盈利预期稳定时，结构性机会相对增加。",
                "evidence_refs": ["风险偏好回升"],
                "semantic_node_ids": semantic_ids,
                "invalidation_conditions": ["盈利预期持续下修时结论失效"],
                "unresolved_residual": ["政策传导速度仍未知"],
            }
        if expected_schema != "node_prompt_direction.v2":
            raise V2FixtureError(f"未知fixture schema {expected_schema}")
        if "total_loss" in _canonical_json(request):
            self.backward_request_contains_total = True
        residual = request["rich_loss_slice"].get("residual_items") or []
        diagnostic = bool(request["diagnostic_only"])
        return {
            "schema_version": expected_schema,
            "node_id": node_id,
            "diagnosis": "需要强化证据、因果条件与失效机制之间的显式连接。",
            "preserve_behaviors": ["保持事实与推断分离"],
            "missing_capabilities": ["明确条件边界"],
            "redundant_with_nodes": [],
            "desired_semantic_delta": "增加可证伪条件并减少无证据结论。",
            "evidence_atom_ids": [item["atom_id"] for item in residual[:2]],
            "proposed_prompt_patch": "优先把证据、因果条件与失效机制组成可证伪的闭环。",
            "confidence": 0.8,
            "diagnostic_only": diagnostic,
        }

    def _invocation(
        self,
        cfg: V2ProjectConfig,
        *,
        payload: Mapping[str, Any],
        system_prompt: str,
        request: Mapping[str, Any],
        model_role: str,
        cache_hit: bool,
    ) -> V2QoderInvocation:
        self.require_config(cfg)
        response_hash = _hash_text(_canonical_json(payload))
        return V2QoderInvocation(
            payload=dict(payload),
            envelope={"type": "result", "subtype": "success", "is_error": False},
            model=str(cfg.get(f"models.{model_role}.model")),
            cli_version=str(cfg.get("models.runtime.expected_cli_version")),
            request_hash=_hash_text(_canonical_json(request)),
            system_prompt_hash=_hash_text(system_prompt),
            response_hash=response_hash,
            envelope_hash=_hash_text("fixture-envelope"),
            tool_contract_hash=_hash_text("fixture-tools"),
            tool_audits=tuple(),
            attempt_count=1,
            wall_time_ms=20,
            cache_hit=cache_hit,
            executor="fixture",
            reasoning_effort=str(
                cfg.get(f"models.{model_role}.reasoning_effort")
            ),
        )


class _FixtureData(V2ConfigBound):
    def __init__(self, cfg: V2ProjectConfig, runtime: _FixtureRuntime) -> None:
        super().__init__(cfg)
        self._runtime = runtime
        self.teacher_read_count = 0
        self.document_hash = _hash_text("fixture-document")

    def compile_public_input(
        self,
        cfg: V2ProjectConfig,
        window: V2WindowSpec,
    ) -> V2PublicInputView:
        self.require_config(cfg)
        channels: dict[str, tuple[V2ContextRecord, ...]] = {}
        for channel in cfg.get("data.matrices"):
            text = f"{channel}：流动性改善，盈利预期稳定，风险偏好回升。"
            channels[str(channel)] = (
                V2ContextRecord(
                    channel=str(channel),
                    ann_date=window.context_start,
                    biz_date=window.context_start,
                    document_id_hash=self.document_hash,
                    topic_code="FIXTURE",
                    content_hash=_hash_text(text),
                    text=text,
                    estimated_tokens=20,
                    source_estimated_tokens=20,
                    truncated=False,
                ),
            )
        core = {
            "window": window.to_dict(),
            "channels": {key: [item.to_dict() for item in values] for key, values in channels.items()},
        }
        return V2PublicInputView(
            schema_version="public_input_view.v2",
            window=window,
            channels=channels,
            channel_estimated_tokens={key: 20 for key in channels},
            coverage_gaps=tuple(),
            dataset_hash=_hash_text("fixture-dataset"),
            payload_hash=_hash_text(_canonical_json(core)),
        )

    def teacher_pack(
        self,
        cfg: V2ProjectConfig,
        window: V2WindowSpec,
    ) -> V2WindowTeacherPack:
        self.require_config(cfg)
        expected_generation = int(cfg.get("workflow.generation.nodes_per_layer"))
        if self._runtime.generation_barrier_successes < expected_generation:
            raise V2FixtureError("HiddenTeacher在generation barrier前被读取")
        self.teacher_read_count += 1
        atoms = (
            V2TeacherAtom("atom-evidence", "evidence", "evidence_items", "风险偏好回升", "风险偏好"),
            V2TeacherAtom("atom-edge", "logic", "causal_edges", "流动性改善导致风险偏好回升", "流动性传导"),
            V2TeacherAtom(
                "atom-chain", "logic", "complete_chains", "流动性改善→盈利预期稳定→风险偏好回升", "风险偏好链"
            ),
            V2TeacherAtom(
                "atom-conflict", "conflict", "conflict_cards", "盈利修复与估值约束构成核心矛盾", "盈利估值矛盾"
            ),
            V2TeacherAtom(
                "atom-condition", "reflection", "invalidation_conditions", "盈利预期下修时结论失效", "盈利失效条件"
            ),
        )
        report = V2TeacherReport(
            document_id_hash=_hash_text("fixture-target"),
            publish_ts=window.target_start,
            source_schema="report_feature_pack.v2",
            source_payload_hash=_hash_text("fixture-payload"),
            source_record_hash=_hash_text("fixture-record"),
            report_text="fixture teacher report",
            atoms=atoms,
        )
        return V2WindowTeacherPack(
            schema_version=str(cfg.get("data.teacher.schema_version")),
            window_id=window.window_id,
            reports=(report,),
            migration_manifest_hash=_hash_text("fixture-migration"),
            payload_hash=_hash_text("fixture-teacher-pack" + window.window_id),
        )


class _CanaryRuntime(V2ConfigBound):
    """只做计数与泄漏审计，真实调用全部委托V2QoderRuntime。"""

    def __init__(
        self,
        cfg: V2ProjectConfig,
        *,
        executable: str,
    ) -> None:
        super().__init__(cfg)
        self._inner = V2QoderRuntime(cfg, executable=executable)
        self._lock = threading.Lock()
        self.generation_barrier_successes = 0
        self.calls: Counter[str] = Counter()
        self.backward_request_contains_total = False

    def invoke(
        self,
        cfg: V2ProjectConfig,
        request: Mapping[str, Any],
        **kwargs: Any,
    ) -> V2QoderInvocation:
        self.require_config(cfg)
        model_role = str(kwargs["model_role"])
        if model_role == "backward" and "total_loss" in _canonical_json(request):
            self.backward_request_contains_total = True
        invocation = self._inner.invoke(cfg, request, **kwargs)
        with self._lock:
            self.calls[model_role] += 1
            if model_role == "generation":
                self.generation_barrier_successes += 1
        return invocation


class _CodexCanaryRuntime(V2ConfigBound):
    """记录 Luna/Sol 双路由；真实调用委托原生 schema Codex runtime。"""

    def __init__(
        self,
        cfg: V2ProjectConfig,
        *,
        executable: str,
    ) -> None:
        super().__init__(cfg)
        self._inner = V2CodexRuntime(cfg, executable=executable)
        self._lock = threading.Lock()
        self.generation_barrier_successes = 0
        self.calls: Counter[str] = Counter()
        self.models: Counter[tuple[str, str, str]] = Counter()
        self.schema_hashes: dict[str, set[str]] = {}
        self.backward_request_contains_total = False

    def invoke(
        self,
        cfg: V2ProjectConfig,
        request: Mapping[str, Any],
        **kwargs: Any,
    ) -> V2QoderInvocation:
        self.require_config(cfg)
        model_role = str(kwargs["model_role"])
        if model_role == "backward" and "total_loss" in _canonical_json(
            request
        ):
            self.backward_request_contains_total = True
        invocation = self._inner.invoke(cfg, request, **kwargs)
        schema_hash = str(invocation.envelope.get("output_schema_hash") or "")
        with self._lock:
            self.calls[model_role] += 1
            self.models[
                (
                    model_role,
                    invocation.model,
                    str(invocation.reasoning_effort),
                )
            ] += 1
            self.schema_hashes.setdefault(model_role, set()).add(schema_hash)
            if model_role == "generation":
                self.generation_barrier_successes += 1
        return invocation


def run_v2_fixture(
    cfg: V2ProjectConfig,
    *,
    artifact_root: str | Path,
) -> dict[str, Any]:
    """运行一个训练窗口、缓存重放和一个validation窗口。"""

    cfg.require_hash(cfg.config_hash)
    root = Path(artifact_root)
    runtime = _FixtureRuntime(cfg)
    data = _FixtureData(cfg, runtime)
    embeddings = _FixtureEmbedding(cfg)
    prompts = V2PromptCompiler(cfg)
    workflow = V2WorkflowRunner(
        cfg,
        runtime=runtime,
        data_manager=data,  # type: ignore[arg-type]
        prompt_compiler=prompts,
        loss_evaluator=V2RichLossEvaluator(
            cfg,
            teacher_embeddings=embeddings,
            generated_embeddings=embeddings,
        ),
        artifact_root=root,
    )
    initial = prompts.initialize(cfg)
    train_window = V2WindowSpec(
        window_id="fixture:train",
        phase="train",
        target_month="fixture-train",
        context_start="2020-01-01T00:00:00",
        context_end="2020-07-01T00:00:00",
        target_start="2020-07-01T00:00:00",
        target_end="2020-08-01T00:00:00",
        backward_mode="enabled",
    )
    train_trace, trained = workflow.execute_window(cfg, epoch=1, window=train_window, prompt_state=initial)
    real_calls_after_first = dict(runtime.real_calls)
    replay_trace, replay_state = workflow.execute_window(cfg, epoch=1, window=train_window, prompt_state=initial)
    if runtime.real_calls != real_calls_after_first:
        raise V2FixtureError("相同身份重放重复调用模型")
    if replay_trace.trace_hash != train_trace.trace_hash or replay_state != trained:
        raise V2FixtureError("相同身份重放结果漂移")
    validation_window = V2WindowSpec(
        window_id="fixture:validation",
        phase="validation",
        target_month="fixture-validation",
        context_start="2020-02-01T00:00:00",
        context_end="2020-08-01T00:00:00",
        target_start="2020-08-01T00:00:00",
        target_end="2020-09-01T00:00:00",
        backward_mode="diagnostic_only",
    )
    validation_trace, validation_state = workflow.execute_window(
        cfg, epoch=1, window=validation_window, prompt_state=trained
    )
    expected_concurrency = {
        "workspace": int(cfg.get("workflow.semantic.nodes_per_layer")),
        "generation": int(cfg.get("workflow.generation.nodes_per_layer")),
        "backward": int(cfg.get("workflow.backward.expected_node_count")),
    }
    checks = {
        "barrier_concurrency": runtime.max_active == expected_concurrency,
        "hidden_teacher_after_generation": data.teacher_read_count == 3,
        "rich_loss_4x4": (
            train_trace.rich_loss is not None
            and len(train_trace.rich_loss.alpha_correlation_matrix)
            == int(cfg.get("workflow.generation.alpha_head_count"))
            and len(train_trace.rich_loss.beta_correlation_matrix)
            == int(cfg.get("workflow.generation.beta_head_count"))
        ),
        "backward_excludes_total": not runtime.backward_request_contains_total,
        "validation_prompt_frozen": (
            validation_state.context_hash == trained.context_hash and validation_trace.applied_patch_count == 0
        ),
        "resume_no_repeat": runtime.real_calls
        == {
            "workspace": expected_concurrency["workspace"] * 2,
            "generation": expected_concurrency["generation"] * 2,
            "backward": expected_concurrency["backward"] * 2,
        },
    }
    if not all(checks.values()):
        raise V2FixtureError(f"v2 fixture失败: {checks}")
    core = {
        "schema_version": "agent_workflow_fixture.v2",
        "config_hash": cfg.config_hash,
        "status": "PASS",
        "checks": checks,
        "max_concurrency": runtime.max_active,
        "real_calls": runtime.real_calls,
        "train_trace_hash": train_trace.trace_hash,
        "replay_trace_hash": replay_trace.trace_hash,
        "validation_trace_hash": validation_trace.trace_hash,
        "train_prompt_start_hash": initial.context_hash,
        "train_prompt_end_hash": trained.context_hash,
        "validation_prompt_end_hash": validation_state.context_hash,
    }
    report = {**core, "report_hash": _hash_text(_canonical_json(core))}
    _atomic_json(root / "fixture_report.json", report)
    return report


def run_v2_qoder_canary(
    cfg: V2ProjectConfig,
    *,
    artifact_root: str | Path,
    local_embeddings: Any,
    executable: str = "qodercli",
) -> dict[str, Any]:
    """真实DeepSeek-V4-Flash跑一个完整训练窗口，验证CLI、工具与三层schema。"""

    cfg.require_hash(cfg.config_hash)
    root = Path(artifact_root)
    runtime = _CanaryRuntime(cfg, executable=executable)
    data = _FixtureData(cfg, runtime)  # type: ignore[arg-type]
    prompts = V2PromptCompiler(cfg)
    workflow = V2WorkflowRunner(
        cfg,
        runtime=runtime,
        data_manager=data,  # type: ignore[arg-type]
        prompt_compiler=prompts,
        loss_evaluator=V2RichLossEvaluator(
            cfg,
            teacher_embeddings=local_embeddings,
            generated_embeddings=local_embeddings,
        ),
        artifact_root=root,
    )
    window = V2WindowSpec(
        window_id="canary:qoder",
        phase="train",
        target_month="canary-qoder",
        context_start="2020-01-01T00:00:00",
        context_end="2020-07-01T00:00:00",
        target_start="2020-07-01T00:00:00",
        target_end="2020-08-01T00:00:00",
        backward_mode="enabled",
    )
    initial = prompts.initialize(cfg)
    trace, end_state = workflow.execute_window(cfg, epoch=1, window=window, prompt_state=initial)
    expected = {
        "workspace": int(cfg.get("workflow.semantic.nodes_per_layer")),
        "generation": int(cfg.get("workflow.generation.nodes_per_layer")),
        "backward": int(cfg.get("workflow.backward.expected_node_count")),
    }
    checks = {
        "calls": dict(runtime.calls) == expected,
        "teacher_after_generation": data.teacher_read_count == 1,
        "backward_excludes_total": not runtime.backward_request_contains_total,
        "prompt_updated": end_state.context_hash != initial.context_hash,
        "rich_loss_complete": (
            trace.rich_loss is not None
            and len(trace.rich_loss.alpha_correlation_matrix) == int(cfg.get("workflow.generation.alpha_head_count"))
            and len(trace.rich_loss.beta_correlation_matrix) == int(cfg.get("workflow.generation.beta_head_count"))
        ),
    }
    if not all(checks.values()):
        raise V2FixtureError(f"真实Qoder canary失败: {checks}")
    core = {
        "schema_version": "agent_workflow_qoder_canary.v2",
        "config_hash": cfg.config_hash,
        "status": "PASS",
        "checks": checks,
        "calls": dict(runtime.calls),
        "trace_hash": trace.trace_hash,
        "prompt_start_hash": initial.context_hash,
        "prompt_end_hash": end_state.context_hash,
    }
    report = {**core, "report_hash": _hash_text(_canonical_json(core))}
    _atomic_json(root / "qoder_canary_report.json", report)
    return report


def run_v2_codex_canary(
    cfg: V2ProjectConfig,
    *,
    artifact_root: str | Path,
    local_embeddings: Any,
    executable: str = "codex",
) -> dict[str, Any]:
    """真实 Luna 8+4 / Sol 12 跑完整窗口，验证双模型与原生 schema。"""

    cfg.require_hash(cfg.config_hash)
    root = Path(artifact_root)
    runtime = _CodexCanaryRuntime(cfg, executable=executable)
    data = _FixtureData(cfg, runtime)  # type: ignore[arg-type]
    prompts = V2PromptCompiler(cfg)
    workflow = V2WorkflowRunner(
        cfg,
        runtime=runtime,
        data_manager=data,  # type: ignore[arg-type]
        prompt_compiler=prompts,
        loss_evaluator=V2RichLossEvaluator(
            cfg,
            teacher_embeddings=local_embeddings,
            generated_embeddings=local_embeddings,
        ),
        artifact_root=root,
    )
    window = V2WindowSpec(
        window_id="canary:codex",
        phase="train",
        target_month="canary-codex",
        context_start="2020-01-01T00:00:00",
        context_end="2020-07-01T00:00:00",
        target_start="2020-07-01T00:00:00",
        target_end="2020-08-01T00:00:00",
        backward_mode="enabled",
    )
    initial = prompts.initialize(cfg)
    trace, end_state = workflow.execute_window(
        cfg,
        epoch=1,
        window=window,
        prompt_state=initial,
    )
    expected_calls = {
        "workspace": int(cfg.get("workflow.semantic.nodes_per_layer")),
        "generation": int(cfg.get("workflow.generation.nodes_per_layer")),
        "backward": int(cfg.get("workflow.backward.expected_node_count")),
    }
    expected_models = {
        (
            "workspace",
            str(cfg.get("models.workspace.model")),
            str(cfg.get("models.workspace.reasoning_effort")),
        ): expected_calls["workspace"],
        (
            "generation",
            str(cfg.get("models.generation.model")),
            str(cfg.get("models.generation.reasoning_effort")),
        ): expected_calls["generation"],
        (
            "backward",
            str(cfg.get("models.backward.model")),
            str(cfg.get("models.backward.reasoning_effort")),
        ): expected_calls["backward"],
    }
    checks = {
        "calls": dict(runtime.calls) == expected_calls,
        "dual_model_routing": dict(runtime.models) == expected_models,
        "native_schema_per_role": (
            set(runtime.schema_hashes) == set(expected_calls)
            and all(
                len(values) == 1
                and all(len(value) == 64 for value in values)
                for values in runtime.schema_hashes.values()
            )
        ),
        "shell_disabled": (
            cfg.get("models.runtime.shell_tool_enabled") is False
            and "shell_tool"
            in set(map(str, cfg.get("models.runtime.disabled_features")))
        ),
        "teacher_after_generation": data.teacher_read_count == 1,
        "backward_excludes_total": not runtime.backward_request_contains_total,
        "prompt_updated": end_state.context_hash != initial.context_hash,
        "rich_loss_complete": (
            trace.rich_loss is not None
            and len(trace.rich_loss.alpha_correlation_matrix)
            == int(cfg.get("workflow.generation.alpha_head_count"))
            and len(trace.rich_loss.beta_correlation_matrix)
            == int(cfg.get("workflow.generation.beta_head_count"))
        ),
    }
    if not all(checks.values()):
        raise V2FixtureError(f"真实Codex canary失败: {checks}")
    model_rows = [
        {
            "model_role": role,
            "model": model,
            "reasoning_effort": effort,
            "calls": count,
        }
        for (role, model, effort), count in sorted(runtime.models.items())
    ]
    core = {
        "schema_version": "agent_workflow_codex_canary.v2.1",
        "config_hash": cfg.config_hash,
        "status": "PASS",
        "checks": checks,
        "calls": dict(runtime.calls),
        "models": model_rows,
        "schema_hashes": {
            role: sorted(values)
            for role, values in sorted(runtime.schema_hashes.items())
        },
        "trace_hash": trace.trace_hash,
        "prompt_start_hash": initial.context_hash,
        "prompt_end_hash": end_state.context_hash,
    }
    report = {**core, "report_hash": _hash_text(_canonical_json(core))}
    _atomic_json(root / "codex_canary_report.json", report)
    return report


def import_compatible_qoder_canary(
    cfg: V2ProjectConfig,
    *,
    artifact_root: str | Path,
    source_config: Mapping[str, Any],
    source_config_hash: str,
    source_root: str | Path,
) -> dict[str, Any]:
    """仅跨设备门限变化时，复用已通过的真实8+4+12 Qoder门。"""

    cfg.require_hash(cfg.config_hash)
    if canonical_mapping_hash(source_config) != source_config_hash:
        raise V2FixtureError("Qoder兼容源配置hash失败")
    if source_config_hash == cfg.config_hash:
        raise V2FixtureError("Qoder兼容导入只用于不同config identity")
    ignored_paths = (
        "models.embedding.remote_fallback.max_cross_device_cosine_distance",
    )
    source_scope_hash = canonical_mapping_hash_excluding(
        source_config,
        ignored_paths,
    )
    target_scope_hash = canonical_mapping_hash_excluding(
        cfg.to_dict(),
        ignored_paths,
    )
    if source_scope_hash != target_scope_hash:
        raise V2FixtureError("Qoder兼容源除跨设备门限外存在配置差异")

    target_path = Path(artifact_root) / "qoder_canary_report.json"
    if target_path.is_file():
        existing = _read_json(target_path)
        unsigned_existing = dict(existing)
        existing_hash = unsigned_existing.pop("report_hash", None)
        if (
            existing_hash != _hash_text(_canonical_json(unsigned_existing))
            or existing.get("schema_version") != "agent_workflow_qoder_canary.v2"
            or existing.get("config_hash") != cfg.config_hash
            or existing.get("status") != "PASS"
        ):
            raise V2FixtureError("既有Qoder兼容门报告漂移")
        return existing

    source = Path(source_root)
    source_report = _read_json(source / "qoder_canary_report.json")
    unsigned_report = dict(source_report)
    source_report_hash = unsigned_report.pop("report_hash", None)
    if (
        source_report_hash != _hash_text(_canonical_json(unsigned_report))
        or source_report.get("schema_version")
        != "agent_workflow_qoder_canary.v2"
        or source_report.get("config_hash") != source_config_hash
        or source_report.get("status") != "PASS"
    ):
        raise V2FixtureError("Qoder兼容源report合同失败")
    expected_calls = {
        "workspace": int(cfg.get("workflow.semantic.nodes_per_layer")),
        "generation": int(cfg.get("workflow.generation.nodes_per_layer")),
        "backward": int(cfg.get("workflow.backward.expected_node_count")),
    }
    required_checks = {
        "calls",
        "teacher_after_generation",
        "backward_excludes_total",
        "prompt_updated",
        "rich_loss_complete",
    }
    source_checks = source_report.get("checks")
    if (
        source_report.get("calls") != expected_calls
        or not isinstance(source_checks, dict)
        or set(source_checks) != required_checks
        or not all(value is True for value in source_checks.values())
    ):
        raise V2FixtureError("Qoder兼容源调用数或检查项不完整")

    trace_paths = sorted(source.glob("epochs/epoch_001/train/*/trace.json"))
    if len(trace_paths) != 1:
        raise V2FixtureError("Qoder兼容源必须只有一个canary trace")
    trace = _read_json(trace_paths[0])
    trace_hash = trace.get("trace_hash")
    trace_core = {key: value for key, value in trace.items() if key != "trace_hash"}
    invocations = trace_core.get("invocations")
    if not isinstance(invocations, dict):
        raise V2FixtureError("Qoder兼容源trace缺invocations")
    trace_core["invocations"] = {
        stage: [
            {key: value for key, value in item.items() if key != "cache_hit"}
            for item in values
        ]
        for stage, values in invocations.items()
    }
    if (
        trace_hash != _hash_text(_canonical_json(trace_core))
        or source_report.get("trace_hash") != trace_hash
        or source_report.get("prompt_start_hash") != trace.get("prompt_start_hash")
        or source_report.get("prompt_end_hash") != trace.get("prompt_end_hash")
    ):
        raise V2FixtureError("Qoder兼容源trace hash或Prompt锚点失败")

    try:
        directions = tuple(
            V2NodeDirection(
                node_id=str(item["node_id"]),
                diagnosis=str(item["diagnosis"]),
                preserve_behaviors=tuple(map(str, item["preserve_behaviors"])),
                missing_capabilities=tuple(map(str, item["missing_capabilities"])),
                redundant_with_nodes=tuple(map(str, item["redundant_with_nodes"])),
                desired_semantic_delta=str(item["desired_semantic_delta"]),
                evidence_atom_ids=tuple(map(str, item["evidence_atom_ids"])),
                proposed_prompt_patch=str(item["proposed_prompt_patch"]),
                confidence=float(item["confidence"]),
                diagnostic_only=bool(item["diagnostic_only"]),
                output_hash=str(item["output_hash"]),
            )
            for item in trace["directions"]
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise V2FixtureError("Qoder兼容源direction结构非法") from exc
    prompts = V2PromptCompiler(cfg)
    initial = prompts.initialize(cfg)
    end_state = prompts.apply_directions(
        cfg,
        initial,
        directions,
        diagnostic_only=False,
    )
    compatibility = {
        "mode": "verified_cross_device_tolerance_only_reuse",
        "source_config_hash": source_config_hash,
        "source_report_hash": str(source_report_hash),
        "source_trace_hash": str(trace_hash),
        "equivalent_config_scope_hash": target_scope_hash,
        "ignored_config_paths": list(ignored_paths),
        "source_tolerance": float(
            source_config["models"]["embedding"]["remote_fallback"][
                "max_cross_device_cosine_distance"
            ]
        ),
        "target_tolerance": float(
            cfg.get(
                "models.embedding.remote_fallback.max_cross_device_cosine_distance"
            )
        ),
        "imported_at": datetime.now(UTC).isoformat(),
    }
    core = {
        "schema_version": "agent_workflow_qoder_canary.v2",
        "config_hash": cfg.config_hash,
        "status": "PASS",
        "checks": dict(source_checks),
        "calls": expected_calls,
        "trace_hash": str(trace_hash),
        "prompt_start_hash": initial.context_hash,
        "prompt_end_hash": end_state.context_hash,
        "compatible_import": compatibility,
    }
    report = {**core, "report_hash": _hash_text(_canonical_json(core))}
    _atomic_json(target_path, report)
    return report
