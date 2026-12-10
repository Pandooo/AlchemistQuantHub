"""SPEC v3.1：13 路 Luna 语义规则融合与确定性 PostFusion Gate。"""

from __future__ import annotations

import hashlib
import json
import threading
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any

import numpy as np

from .v3_config import V3ConfigBound, V3ProjectConfig
from .v3_loss import V3EmbeddingProvider
from .v3_prompt import V3PromptCompiler
from .v3_prompt_gate import V3PromptGate, V3PromptGateReport
from .v3_runtime import V3CodexInvocation, V3CodexRuntime
from .v3_sandbox import V3PitSandbox, V3SandboxLayout
from .v3_schema import V3NativeSchemaCompiler
from .v3_types import (
    V3BarrierTrace,
    V3MethodRule,
    V3PromptPatch,
    V3PromptState,
    V3RuleAbsorption,
    V3RuleFusionOutput,
    V3WindowTeacherPack,
)


class V3RuleFusionError(RuntimeError):
    """RuleFusion 调用、来源守恒、语义门或 barrier 失败。"""


class V3RuleFusionBarrierError(V3RuleFusionError):
    def __init__(
        self,
        stage: str,
        trace: V3BarrierTrace,
        errors: Mapping[str, BaseException],
    ) -> None:
        self.stage = str(stage)
        self.trace = trace
        self.errors = dict(errors)
        summary = "; ".join(
            f"{node_id}={type(error).__name__}: {error}"
            for node_id, error in sorted(errors.items())
        )
        super().__init__(f"{stage} barrier 未闭合: {summary}")


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _hash_json(value: Any) -> str:
    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _method_payload(rule: V3MethodRule) -> dict[str, str]:
    return {
        "information_structure": rule.information_structure,
        "operation": rule.operation,
        "evidence_inference_boundary": rule.evidence_inference_boundary,
        "invalidation": rule.invalidation,
    }


def _method_rule(value: Mapping[str, Any]) -> V3MethodRule:
    payload = {
        "information_structure": str(value["information_structure"]).strip(),
        "operation": str(value["operation"]).strip(),
        "evidence_inference_boundary": str(
            value["evidence_inference_boundary"]
        ).strip(),
        "invalidation": str(value["invalidation"]).strip(),
    }
    if any(not item for item in payload.values()):
        raise V3RuleFusionError("fused method rule 四段结构不完整")
    return V3MethodRule(**payload, rule_hash=_hash_json(payload))


def _semantic_core(rule: V3MethodRule) -> str:
    return f"信息结构：{rule.information_structure}\n操作：{rule.operation}"


@dataclass(frozen=True)
class V3RuleSource:
    source_rule_hash: str
    source_kind: str
    rule: V3MethodRule

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_rule_hash": self.source_rule_hash,
            "source_kind": self.source_kind,
            "method_rule_hash": self.rule.rule_hash,
            "rule": _method_payload(self.rule),
            "semantic_core": _semantic_core(self.rule),
        }


@dataclass(frozen=True)
class V3RuleFusionResult:
    schema_version: str
    run_identity: str
    window_id: str
    diagnostic_only: bool
    outputs: tuple[V3RuleFusionOutput, ...]
    source_rules_by_node: Mapping[str, tuple[V3RuleSource, ...]]
    gate_report: dict[str, Any]
    barrier_trace: V3BarrierTrace
    invocation_summaries: tuple[dict[str, Any], ...]
    all_invocation_summaries: tuple[dict[str, Any], ...]
    repair_history: tuple[dict[str, Any], ...]
    logical_call_count: int
    cache_hit_count: int
    output_hash: str

    @property
    def accepted_for_atomic_step(self) -> bool:
        return bool(self.gate_report.get("accepted_for_atomic_step"))

    def fused_rule_sets(self) -> dict[str, tuple[V3MethodRule, ...]]:
        return {item.node_id: item.fused_rules for item in self.outputs}

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "run_identity": self.run_identity,
            "window_id": self.window_id,
            "diagnostic_only": self.diagnostic_only,
            "outputs": [item.to_dict() for item in self.outputs],
            "source_rules_by_node": {
                key: [item.to_dict() for item in rows]
                for key, rows in self.source_rules_by_node.items()
            },
            "gate_report": dict(self.gate_report),
            "barrier_trace": self.barrier_trace.to_dict(),
            "invocation_summaries": [
                dict(item) for item in self.invocation_summaries
            ],
            "all_invocation_summaries": [
                dict(item) for item in self.all_invocation_summaries
            ],
            "repair_history": [dict(item) for item in self.repair_history],
            "logical_call_count": self.logical_call_count,
            "cache_hit_count": self.cache_hit_count,
            "output_hash": self.output_hash,
        }


class _ConcurrencyMeter:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._active = 0
        self._maximum = 0

    def enter(self) -> None:
        with self._lock:
            self._active += 1
            self._maximum = max(self._maximum, self._active)

    def leave(self) -> None:
        with self._lock:
            self._active -= 1
            if self._active < 0:
                raise V3RuleFusionError("RuleFusion concurrency 计数下溢")

    @property
    def maximum(self) -> int:
        with self._lock:
            return self._maximum


ProgressCallback = Callable[[str, Mapping[str, Any]], None]
FusionTask = Callable[[str], tuple[V3RuleFusionOutput, V3CodexInvocation]]


class V3RuleFusionWorkflow(V3ConfigBound):
    """把旧规则与一个候选梯度融合为 13 份完整最小规则集。"""

    def __init__(
        self,
        cfg: V3ProjectConfig,
        *,
        sandbox: V3PitSandbox | None = None,
        schemas: V3NativeSchemaCompiler | None = None,
        prompts: V3PromptCompiler | None = None,
        runtime: V3CodexRuntime | None = None,
        prompt_gate: V3PromptGate | None = None,
    ) -> None:
        super().__init__(cfg)
        self._sandbox = sandbox or V3PitSandbox(cfg)
        self._schemas = schemas or V3NativeSchemaCompiler(cfg)
        self._prompts = prompts or V3PromptCompiler(cfg)
        self._runtime = runtime or V3CodexRuntime(
            cfg,
            sandbox=self._sandbox,
            schema_compiler=self._schemas,
        )
        self._prompt_gate = prompt_gate or V3PromptGate(cfg)

    def run_training(
        self,
        cfg: V3ProjectConfig,
        *,
        run_identity: str,
        window_id: str,
        prompt_state: V3PromptState,
        patches: Sequence[V3PromptPatch],
        prefusion_report: V3PromptGateReport,
        embedder: V3EmbeddingProvider,
        diagnostic_only: bool,
        pit_upper_bound: str,
        teacher: V3WindowTeacherPack,
        proper_noun_lexicon: Sequence[str] = (),
        progress_callback: ProgressCallback | None = None,
    ) -> V3RuleFusionResult:
        """训练/验证路径：13 个 patch 均进入新 Luna，会否提交由两段门共同决定。"""

        self.require_config(cfg)
        patch_by_id = {item.node_id: item for item in patches}
        decision_by_id = {
            item.node_id: item for item in prefusion_report.decisions
        }
        node_ids = tuple(node.node_id for node in prompt_state.nodes)
        if set(patch_by_id) != set(node_ids) or set(decision_by_id) != set(
            node_ids
        ):
            raise V3RuleFusionError("RuleFusion 必须收到 13 个 patch 与 PreFusion decision")
        sources: dict[str, tuple[V3RuleSource, ...]] = {}
        decision_payloads: dict[str, dict[str, Any]] = {}
        for node in prompt_state.nodes:
            rows = [
                V3RuleSource(
                    source_rule_hash=rule.rule_hash,
                    source_kind="existing_checkpoint_rule",
                    rule=rule,
                )
                for rule in node.learned_rules
            ]
            patch = patch_by_id[node.node_id]
            decision = decision_by_id[node.node_id]
            if (
                decision.status == "ACCEPTED"
                and patch.operation in {"add", "replace"}
            ):
                candidate = _method_rule(
                    {
                        "information_structure": patch.information_structure,
                        "operation": patch.operation_instruction,
                        "evidence_inference_boundary": (
                            patch.evidence_inference_boundary
                        ),
                        "invalidation": patch.invalidation,
                    }
                )
                if candidate.rule_hash != decision.candidate_rule_hash:
                    raise V3RuleFusionError(
                        f"{node.node_id} candidate rule hash 与 PreFusion 不一致"
                    )
                candidate_source_hash = _hash_json(
                    {
                        "source_kind": "candidate_prompt_patch",
                        "patch": patch.to_dict(),
                    }
                )
                rows.append(
                    V3RuleSource(
                        source_rule_hash=candidate_source_hash,
                        source_kind="accepted_candidate_prompt_patch",
                        rule=candidate,
                    )
                )
            sources[node.node_id] = tuple(rows)
            decision_payloads[node.node_id] = {
                "decision": decision.to_dict(),
                "candidate_patch": patch.to_dict(),
                "candidate_absorbable": (
                    decision.status == "ACCEPTED"
                    and patch.operation in {"add", "replace"}
                ),
            }
        return self._run(
            cfg,
            run_identity=run_identity,
            window_id=window_id,
            prompt_state=prompt_state,
            source_rules_by_node=sources,
            decision_payloads=decision_payloads,
            embedder=embedder,
            diagnostic_only=diagnostic_only,
            pit_upper_bound=pit_upper_bound,
            teacher=teacher,
            proper_noun_lexicon=proper_noun_lexicon,
            progress_callback=progress_callback,
        )

    def run_initialization(
        self,
        cfg: V3ProjectConfig,
        *,
        run_identity: str,
        prompt_state: V3PromptState,
        candidate_sources_by_node: Mapping[
            str, Sequence[tuple[str, V3MethodRule]]
        ],
        embedder: V3EmbeddingProvider,
        progress_callback: ProgressCallback | None = None,
    ) -> V3RuleFusionResult:
        """v2 候选只读迁移路径：同样执行 13-call Luna barrier。"""

        self.require_config(cfg)
        node_ids = tuple(node.node_id for node in prompt_state.nodes)
        if set(candidate_sources_by_node) != set(node_ids):
            raise V3RuleFusionError("初始化 RuleFusion 必须显式覆盖 13 个节点")
        sources: dict[str, tuple[V3RuleSource, ...]] = {}
        decisions: dict[str, dict[str, Any]] = {}
        for node in prompt_state.nodes:
            rows = [
                V3RuleSource(
                    source_rule_hash=rule.rule_hash,
                    source_kind="existing_checkpoint_rule",
                    rule=rule,
                )
                for rule in node.learned_rules
            ]
            for source_hash, rule in candidate_sources_by_node[node.node_id]:
                rows.append(
                    V3RuleSource(
                        source_rule_hash=str(source_hash),
                        source_kind="eligible_v2_candidate",
                        rule=rule,
                    )
                )
            if len({item.source_rule_hash for item in rows}) != len(rows):
                raise V3RuleFusionError(
                    f"{node.node_id} 初始化来源 hash 重复"
                )
            sources[node.node_id] = tuple(rows)
            decisions[node.node_id] = {
                "decision": {
                    "status": "INITIALIZATION_PREFUSION_ACCEPTED",
                    "reasons": [],
                },
                "candidate_patch": None,
                "candidate_absorbable": bool(rows),
            }
        return self._run(
            cfg,
            run_identity=run_identity,
            window_id="migration:initial-rule-fusion",
            prompt_state=prompt_state,
            source_rules_by_node=sources,
            decision_payloads=decisions,
            embedder=embedder,
            diagnostic_only=False,
            pit_upper_bound=str(
                cfg.get(cfg, "checkpoint.serving_contract.prompt_update_cutoff")
            ),
            teacher=None,
            proper_noun_lexicon=(),
            progress_callback=progress_callback,
        )

    def _run(
        self,
        cfg: V3ProjectConfig,
        *,
        run_identity: str,
        window_id: str,
        prompt_state: V3PromptState,
        source_rules_by_node: Mapping[str, tuple[V3RuleSource, ...]],
        decision_payloads: Mapping[str, Mapping[str, Any]],
        embedder: V3EmbeddingProvider,
        diagnostic_only: bool,
        pit_upper_bound: str,
        teacher: V3WindowTeacherPack | None,
        proper_noun_lexicon: Sequence[str],
        progress_callback: ProgressCallback | None,
    ) -> V3RuleFusionResult:
        self.require_config(cfg)
        self._prompts.validate_state(cfg, prompt_state)
        node_ids = tuple(node.node_id for node in prompt_state.nodes)
        similarity = {
            node_id: self._source_similarity(
                cfg,
                source_rules_by_node[node_id],
                embedder,
            )
            for node_id in node_ids
        }
        results, trace = self._run_barrier(
            cfg,
            node_ids=node_ids,
            task=lambda node_id: self._activation(
                cfg,
                run_identity=run_identity,
                window_id=window_id,
                prompt_state=prompt_state,
                node_id=node_id,
                sources=source_rules_by_node[node_id],
                prefusion=decision_payloads[node_id],
                similarity=similarity[node_id],
                pit_upper_bound=pit_upper_bound,
            ),
        )
        result_by_node = dict(results)
        all_invocations = [results[node_id][1] for node_id in node_ids]
        outputs = tuple(result_by_node[node_id][0] for node_id in node_ids)
        gate = self._post_gate(
            cfg,
            prompt_state=prompt_state,
            outputs=outputs,
            sources_by_node=source_rules_by_node,
            embedder=embedder,
            teacher=teacher,
            proper_noun_lexicon=proper_noun_lexicon,
        )
        repair_history: list[dict[str, Any]] = []
        output_hash_history: dict[str, list[str]] = {
            item.node_id: [item.output_hash] for item in outputs
        }
        maximum_repair_rounds = max(
            0,
            int(cfg.get(cfg, "models.runtime.max_attempts")) - 1,
        )
        repeat_limit = int(
            cfg.get(
                cfg,
                "harness.sandbox.no_progress_loop_guard.consecutive_repeat_limit",
            )
        )
        for repair_round in range(1, maximum_repair_rounds + 1):
            if bool(gate["accepted_for_atomic_step"]):
                break
            rejected = tuple(
                str(item["node_id"])
                for item in gate["decisions"]
                if item["status"] == "REJECTED"
            )
            if not rejected:
                break
            decision_by_node = {
                str(item["node_id"]): item for item in gate["decisions"]
            }
            feedback_by_node = {
                node_id: self._postgate_repair_feedback(
                    cfg,
                    node_id=node_id,
                    decision=decision_by_node[node_id],
                    workflow_centroid_audit=gate["workflow_centroid_audit"],
                    previous_output=result_by_node[node_id][0],
                    repair_round=repair_round,
                )
                for node_id in rejected
            }
            gate_before_hash = str(gate["report_hash"])
            repaired, repair_trace = self._run_barrier(
                cfg,
                node_ids=rejected,
                task=lambda node_id: self._activation(
                    cfg,
                    run_identity=run_identity,
                    window_id=window_id,
                    prompt_state=prompt_state,
                    node_id=node_id,
                    sources=source_rules_by_node[node_id],
                    prefusion=decision_payloads[node_id],
                    similarity=similarity[node_id],
                    pit_upper_bound=pit_upper_bound,
                    postfusion_feedback=feedback_by_node[node_id],
                    repair_round=repair_round,
                ),
                require_full_barrier=False,
                stage=f"rule_fusion_repair_{repair_round:02d}",
            )
            repair_invocations = tuple(
                repaired[node_id][1] for node_id in rejected
            )
            all_invocations.extend(repair_invocations)
            no_progress_nodes: list[str] = []
            for node_id in rejected:
                result_by_node[node_id] = repaired[node_id]
                output_hash_history[node_id].append(
                    repaired[node_id][0].output_hash
                )
                recent = output_hash_history[node_id][-repeat_limit:]
                if len(recent) == repeat_limit and len(set(recent)) == 1:
                    no_progress_nodes.append(node_id)
            outputs = tuple(
                result_by_node[node_id][0] for node_id in node_ids
            )
            gate = self._post_gate(
                cfg,
                prompt_state=prompt_state,
                outputs=outputs,
                sources_by_node=source_rules_by_node,
                embedder=embedder,
                teacher=teacher,
                proper_noun_lexicon=proper_noun_lexicon,
            )
            repair_history.append(
                {
                    "repair_round": repair_round,
                    "repaired_node_ids": list(rejected),
                    "gate_before_hash": gate_before_hash,
                    "gate_after_hash": str(gate["report_hash"]),
                    "feedback": feedback_by_node,
                    "barrier_trace": repair_trace.to_dict(),
                    "invocation_summaries": [
                        self._checkpoint_invocation_summary(cfg, item)
                        for item in repair_invocations
                    ],
                    "accepted_after_round": bool(
                        gate["accepted_for_atomic_step"]
                    ),
                    "no_progress_node_ids": no_progress_nodes,
                }
            )
            if no_progress_nodes:
                break
        invocations = tuple(
            result_by_node[node_id][1] for node_id in node_ids
        )
        if progress_callback is not None:
            progress_callback(
                "rule_fusion_barrier",
                {
                    "trace": trace.to_dict(),
                    "outputs": [item.to_dict() for item in outputs],
                    "invocations": [
                        self._checkpoint_invocation_summary(cfg, item)
                        for item in invocations
                    ],
                    "repair_history": repair_history,
                },
            )
            progress_callback("postfusion_gate", gate)
        expected = int(cfg.get(cfg, "workflow.rule_fusion.node_count"))
        if len(invocations) != expected:
            raise V3RuleFusionError(
                f"RuleFusion 调用数漂移: {len(invocations)} != {expected}"
            )
        summaries = tuple(
            self._invocation_summary(cfg, item) for item in invocations
        )
        all_summaries = tuple(
            self._invocation_summary(cfg, item) for item in all_invocations
        )
        core = {
            "schema_version": "rule_fusion_result.v3",
            "run_identity": str(run_identity),
            "window_id": str(window_id),
            "diagnostic_only": bool(diagnostic_only),
            "outputs": [item.to_dict() for item in outputs],
            "gate_report": gate,
            "barrier_trace": trace.to_dict(),
            "repair_history": repair_history,
            "all_invocation_identities": [
                self._checkpoint_invocation_summary(cfg, item)
                for item in all_invocations
            ],
        }
        return V3RuleFusionResult(
            schema_version="rule_fusion_result.v3",
            run_identity=str(run_identity),
            window_id=str(window_id),
            diagnostic_only=bool(diagnostic_only),
            outputs=outputs,
            source_rules_by_node=dict(source_rules_by_node),
            gate_report=gate,
            barrier_trace=trace,
            invocation_summaries=summaries,
            all_invocation_summaries=all_summaries,
            repair_history=tuple(repair_history),
            logical_call_count=len(invocations),
            cache_hit_count=sum(item.cache_hit for item in all_invocations),
            output_hash=_hash_json(core),
        )

    def _source_similarity(
        self,
        cfg: V3ProjectConfig,
        sources: Sequence[V3RuleSource],
        embedder: V3EmbeddingProvider,
    ) -> list[dict[str, Any]]:
        self.require_config(cfg)
        rows = tuple(sources)
        if not rows:
            return []
        raw = np.asarray(
            embedder.encode(cfg, [_semantic_core(item.rule) for item in rows]),
            dtype=np.float64,
        )
        vectors = self._normalize_vectors(raw, expected=len(rows), label="source")
        return [
            {
                "source_a": rows[left].source_rule_hash,
                "source_b": rows[right].source_rule_hash,
                "cosine_similarity": float(
                    np.clip(vectors[left].dot(vectors[right]), -1.0, 1.0)
                ),
            }
            for left in range(len(rows))
            for right in range(left + 1, len(rows))
        ]

    def _activation(
        self,
        cfg: V3ProjectConfig,
        *,
        run_identity: str,
        window_id: str,
        prompt_state: V3PromptState,
        node_id: str,
        sources: Sequence[V3RuleSource],
        prefusion: Mapping[str, Any],
        similarity: Sequence[Mapping[str, Any]],
        pit_upper_bound: str,
        postfusion_feedback: Mapping[str, Any] | None = None,
        repair_round: int = 0,
    ) -> tuple[V3RuleFusionOutput, V3CodexInvocation]:
        self.require_config(cfg)
        if repair_round < 0 or (repair_round == 0) != (
            postfusion_feedback is None
        ):
            raise V3RuleFusionError("RuleFusion repair_round/feedback 合同不闭合")
        node = prompt_state.by_id()[node_id]
        source_hashes = tuple(item.source_rule_hash for item in sources)
        output_schema = self._schemas.specialize_rule_fusion(
            cfg,
            node_id=node_id,
            allowed_source_rule_hashes=source_hashes,
        )
        request = {
            "schema_version": "rule_fusion_request.v3",
            "node_id": node_id,
            "window_id": str(window_id),
            "operator_core": {
                "node_kind": node.node_kind,
                "operator_id": node.operator_id,
            },
            "current_sources": [item.to_dict() for item in sources],
            "prefusion": dict(prefusion),
            "source_semantic_similarity": [dict(item) for item in similarity],
            "immutable_contract": {
                "output_mode": str(
                    cfg.get(cfg, "workflow.rule_fusion.output_mode")
                ),
                "max_rules": int(
                    cfg.get(cfg, "workflow.rule_fusion.max_rules_per_node")
                ),
                "source_coverage": str(
                    cfg.get(cfg, "workflow.rule_fusion.source_coverage")
                ),
                "semantic_core_fields": list(
                    cfg.get(cfg, "workflow.rule_fusion.semantic_core_fields")
                ),
                "forbid_unseen_method": True,
            },
        }
        if postfusion_feedback is not None:
            request["postfusion_feedback"] = dict(postfusion_feedback)
        activation_window_id = (
            str(window_id)
            if repair_round == 0
            else f"{window_id}:postgate-repair-{repair_round:02d}"
        )
        layout: V3SandboxLayout = self._sandbox.materialize(
            cfg,
            run_id="rf-"
            + _hash_json(
                {
                    "run_identity": str(run_identity),
                    "window_id": activation_window_id,
                }
            )[:20],
            node_id=node_id,
            pit_upper_bound=pit_upper_bound,
            public_input=request,
            evidence_table=(),
            pit_market_snapshot={
                "schema_version": "rule_fusion_no_market_input.v1",
                "records": [],
            },
        )
        try:
            call_suffix = (
                ""
                if repair_round == 0
                else f".postgate-repair-{repair_round:02d}"
            )
            ledger_stage = (
                "rule_fusion"
                if repair_round == 0
                else f"rule_fusion_repair_{repair_round:02d}"
            )
            invocation = self._runtime.invoke(
                cfg,
                request,
                call_id=(
                    f"{window_id}.rule_fusion{call_suffix}.{node_id}"
                ),
                node_id=node_id,
                model_role="rule_fusion",
                expected_schema=str(
                    cfg.get(cfg, "workflow.output_contract.rule_fusion_schema")
                ),
                output_schema=output_schema,
                system_prompt=self._prompts.rule_fusion_prompt(cfg),
                layout=layout,
                ledger_path=self._runtime.ledger_path(
                    cfg,
                    run_identity=run_identity,
                    window_id=str(window_id),
                    stage=ledger_stage,
                    node_id=node_id,
                ),
            )
        finally:
            self._sandbox.cleanup(cfg, layout)
        self._schemas.validate_instance(cfg, output_schema, invocation.payload)
        return self._parse_output(
            cfg,
            node_id=node_id,
            payload=invocation.payload,
            invocation=invocation,
        ), invocation

    def _postgate_repair_feedback(
        self,
        cfg: V3ProjectConfig,
        *,
        node_id: str,
        decision: Mapping[str, Any],
        workflow_centroid_audit: Mapping[str, Any],
        previous_output: V3RuleFusionOutput,
        repair_round: int,
    ) -> dict[str, Any]:
        """把确定性 PostFusion 失败压缩为只含本节点信息的修复反馈。"""

        self.require_config(cfg)
        checks = dict(decision["checks"])
        within_threshold = float(
            cfg.get(
                cfg,
                "workflow.rule_fusion.max_within_node_semantic_core_cosine_similarity",
            )
        )
        fidelity_threshold = float(
            cfg.get(
                cfg,
                "workflow.rule_fusion.min_source_to_fused_cosine_similarity",
            )
        )
        violating_pairs = [
            dict(item)
            for item in checks.get("semantic_core_pairs", ())
            if float(item["cosine_similarity"]) > within_threshold
        ]
        low_fidelity = [
            dict(item)
            for item in checks.get("source_fidelity", ())
            if float(item["cosine_similarity"]) < fidelity_threshold
        ]
        content_failures = [
            {
                "rule_index": index,
                "failed_checks": sorted(
                    key
                    for key, passed in dict(
                        item.get("content_gate") or {}
                    ).items()
                    if not bool(passed)
                ),
                "named_entity_hits": list(
                    item.get("named_entity_hits") or ()
                ),
            }
            for index, item in enumerate(checks.get("content_audits", ()))
            if not bool(item.get("accepted"))
        ]
        centroid_failures = [
            dict(item)
            for item in workflow_centroid_audit.get("pairs", ())
            if not bool(item.get("accepted"))
            and node_id
            in {str(item.get("left_node_id")), str(item.get("right_node_id"))}
        ]
        return {
            "schema_version": "postfusion_repair_feedback.v1",
            "repair_round": int(repair_round),
            "node_id": str(node_id),
            "deterministic_status": str(decision["status"]),
            "reasons": list(decision["reasons"]),
            "required_action": (
                "重新输出完整规则集；合并违规 semantic-core 对，同时保持每个来源恰好"
                "吸收一次、来源语义保真、四段结构与不新增方法合同。"
            ),
            "thresholds": {
                "maximum_within_node_semantic_core_similarity": within_threshold,
                "minimum_source_to_fused_similarity": fidelity_threshold,
            },
            "violating_semantic_core_pairs": violating_pairs,
            "low_fidelity_sources": low_fidelity,
            "content_failures": content_failures,
            "workflow_centroid_failures": centroid_failures,
            "previous_candidate": previous_output.to_dict(),
        }

    def _parse_output(
        self,
        cfg: V3ProjectConfig,
        *,
        node_id: str,
        payload: Mapping[str, Any],
        invocation: V3CodexInvocation,
    ) -> V3RuleFusionOutput:
        self.require_config(cfg)
        if invocation.response_hash != _hash_json(dict(payload)):
            raise V3RuleFusionError(f"{node_id} RuleFusion response hash 不闭合")
        rules = tuple(_method_rule(item) for item in payload["fused_rules"])
        if len({item.rule_hash for item in rules}) != len(rules):
            raise V3RuleFusionError(f"{node_id} RuleFusion 生成重复规则")
        absorptions = tuple(
            V3RuleAbsorption(
                source_rule_hash=str(item["source_rule_hash"]),
                fused_rule_hash=rules[int(item["fused_rule_index"])].rule_hash,
                fused_rule_index=int(item["fused_rule_index"]),
                rationale=str(item["rationale"]),
            )
            for item in payload["source_absorption"]
        )
        core = {
            "schema_version": str(payload["schema_version"]),
            "node_id": node_id,
            "fused_rules": [item.to_dict() for item in rules],
            "source_absorption": [item.to_dict() for item in absorptions],
            "preserve_reason": str(payload["preserve_reason"]),
            "audit_summary": dict(payload["audit_summary"]),
        }
        return V3RuleFusionOutput(
            node_id=node_id,
            fused_rules=rules,
            source_absorption=absorptions,
            preserve_reason=core["preserve_reason"],
            audit_summary=dict(payload["audit_summary"]),
            raw_payload=dict(payload),
            output_hash=_hash_json(core),
        )

    def _post_gate(
        self,
        cfg: V3ProjectConfig,
        *,
        prompt_state: V3PromptState,
        outputs: Sequence[V3RuleFusionOutput],
        sources_by_node: Mapping[str, tuple[V3RuleSource, ...]],
        embedder: V3EmbeddingProvider,
        teacher: V3WindowTeacherPack | None,
        proper_noun_lexicon: Sequence[str],
    ) -> dict[str, Any]:
        self.require_config(cfg)
        decisions: list[dict[str, Any]] = []
        output_by_id = {item.node_id: item for item in outputs}
        for node in prompt_state.nodes:
            output = output_by_id[node.node_id]
            sources = sources_by_node[node.node_id]
            source_by_hash = {item.source_rule_hash: item for item in sources}
            reasons: list[str] = []
            checks: dict[str, Any] = {}
            absorbed = [item.source_rule_hash for item in output.source_absorption]
            checks["source_hashes_expected"] = sorted(source_by_hash)
            checks["source_hashes_absorbed"] = sorted(absorbed)
            if len(absorbed) != len(set(absorbed)) or set(absorbed) != set(
                source_by_hash
            ):
                reasons.append("source_coverage_not_exact_once")
            if sources and not output.fused_rules:
                reasons.append("nonempty_sources_became_empty")
            if not sources and output.fused_rules:
                reasons.append("unseen_method_without_source")
            content_audits = [
                self._prompt_gate.audit_fused_rule_content(
                    cfg,
                    rule=rule,
                    teacher=teacher,
                    proper_noun_lexicon=proper_noun_lexicon,
                )
                for rule in output.fused_rules
            ]
            checks["content_audits"] = content_audits
            if any(not bool(item["accepted"]) for item in content_audits):
                reasons.append("fused_rule_content_gate_failed")
            fidelities = []
            for absorption in output.source_absorption:
                source = source_by_hash.get(absorption.source_rule_hash)
                target = next(
                    (
                        item
                        for item in output.fused_rules
                        if item.rule_hash == absorption.fused_rule_hash
                    ),
                    None,
                )
                if source is None or target is None:
                    continue
                vectors = self._normalized_embeddings(
                    cfg,
                    embedder,
                    [source.rule.rendered, target.rendered],
                    label="source_fidelity",
                )
                fidelities.append(
                    {
                        "source_rule_hash": absorption.source_rule_hash,
                        "fused_rule_hash": absorption.fused_rule_hash,
                        "cosine_similarity": float(
                            np.clip(vectors[0].dot(vectors[1]), -1.0, 1.0)
                        ),
                    }
                )
            minimum = min(
                (item["cosine_similarity"] for item in fidelities),
                default=1.0,
            )
            checks["source_fidelity"] = fidelities
            checks["minimum_source_fidelity"] = minimum
            if minimum < float(
                cfg.get(
                    cfg,
                    "workflow.rule_fusion.min_source_to_fused_cosine_similarity",
                )
            ):
                reasons.append("source_semantic_fidelity_below_threshold")
            core_vectors = self._normalized_embeddings(
                cfg,
                embedder,
                [_semantic_core(item) for item in output.fused_rules],
                label="fused_semantic_core",
            )
            pair_rows = [
                {
                    "left_rule_hash": output.fused_rules[left].rule_hash,
                    "right_rule_hash": output.fused_rules[right].rule_hash,
                    "cosine_similarity": float(
                        np.clip(
                            core_vectors[left].dot(core_vectors[right]),
                            -1.0,
                            1.0,
                        )
                    ),
                }
                for left in range(len(output.fused_rules))
                for right in range(left + 1, len(output.fused_rules))
            ]
            maximum = max(
                (item["cosine_similarity"] for item in pair_rows),
                default=0.0,
            )
            checks["semantic_core_pairs"] = pair_rows
            checks["maximum_semantic_core_similarity"] = maximum
            if maximum > float(
                cfg.get(
                    cfg,
                    "workflow.rule_fusion.max_within_node_semantic_core_cosine_similarity",
                )
            ):
                reasons.append("fused_rules_semantically_redundant")
            status = "ACCEPTED" if not reasons else "REJECTED"
            decisions.append(
                {
                    "node_id": node.node_id,
                    "status": status,
                    "reasons": sorted(set(reasons)),
                    "checks": checks,
                }
            )
        workflow_centroids = self._workflow_centroid_audit(
            cfg,
            prompt_state=prompt_state,
            outputs=outputs,
            embedder=embedder,
        )
        if not workflow_centroids["accepted"]:
            for decision in decisions:
                if decision["node_id"].startswith("workflow_node"):
                    decision["status"] = "REJECTED"
                    decision["reasons"] = sorted(
                        set(
                            [
                                *decision["reasons"],
                                "workflow_operator_centroid_not_distinct",
                            ]
                        )
                    )
        accepted = all(item["status"] == "ACCEPTED" for item in decisions)
        core = {
            "schema_version": str(
                cfg.get(cfg, "prompt_gate.post_fusion.version")
            ),
            "overall_status": "ACCEPTED_ATOMIC" if accepted else "REJECTED_ATOMIC",
            "accepted_for_atomic_step": accepted,
            "embedding_model_id": str(embedder.model_id),
            "decisions": decisions,
            "workflow_centroid_audit": workflow_centroids,
        }
        return {**core, "report_hash": _hash_json(core)}

    def _workflow_centroid_audit(
        self,
        cfg: V3ProjectConfig,
        *,
        prompt_state: V3PromptState,
        outputs: Sequence[V3RuleFusionOutput],
        embedder: V3EmbeddingProvider,
    ) -> dict[str, Any]:
        self.require_config(cfg)
        by_id = {item.node_id: item for item in outputs}
        nodes = [item for item in prompt_state.nodes if item.node_kind == "workflow"]
        texts = [
            "\n".join(
                [
                    f"operator:{node.operator_id}",
                    *[
                        _semantic_core(rule)
                        for rule in by_id[node.node_id].fused_rules
                    ],
                ]
            )
            for node in nodes
        ]
        vectors = self._normalized_embeddings(
            cfg,
            embedder,
            texts,
            label="workflow_centroid",
        )
        threshold = float(
            cfg.get(
                cfg,
                "workflow.rule_fusion.max_workflow_centroid_cosine_similarity",
            )
        )
        pairs = []
        accepted = True
        for left in range(len(nodes)):
            for right in range(left + 1, len(nodes)):
                similarity = float(
                    np.clip(vectors[left].dot(vectors[right]), -1.0, 1.0)
                )
                operator_distinct = (
                    nodes[left].operator_id != nodes[right].operator_id
                )
                pair_accepted = similarity <= threshold or operator_distinct
                accepted = accepted and pair_accepted
                pairs.append(
                    {
                        "left_node_id": nodes[left].node_id,
                        "right_node_id": nodes[right].node_id,
                        "cosine_similarity": similarity,
                        "operator_contract_distinct": operator_distinct,
                        "accepted": pair_accepted,
                    }
                )
        return {
            "threshold": threshold,
            "pairs": pairs,
            "accepted": accepted,
        }

    def _normalized_embeddings(
        self,
        cfg: V3ProjectConfig,
        embedder: V3EmbeddingProvider,
        texts: Sequence[str],
        *,
        label: str,
    ) -> np.ndarray:
        self.require_config(cfg)
        rows = tuple(map(str, texts))
        if not rows:
            return np.empty((0, 0), dtype=np.float64)
        raw = np.asarray(embedder.encode(cfg, rows), dtype=np.float64)
        return self._normalize_vectors(raw, expected=len(rows), label=label)

    def _normalize_vectors(
        self,
        raw: np.ndarray,
        *,
        expected: int,
        label: str,
    ) -> np.ndarray:
        if (
            raw.ndim != 2
            or raw.shape[0] != expected
            or raw.shape[1] < 2
            or not np.isfinite(raw).all()
        ):
            raise V3RuleFusionError(f"{label} embedding shape/finite 非法")
        norms = np.linalg.norm(raw, axis=1)
        if np.any(norms <= 0):
            raise V3RuleFusionError(f"{label} embedding 含零向量")
        return raw / norms[:, None]

    def _run_barrier(
        self,
        cfg: V3ProjectConfig,
        *,
        node_ids: Sequence[str],
        task: FusionTask,
        require_full_barrier: bool = True,
        stage: str = "rule_fusion",
    ) -> tuple[
        dict[str, tuple[V3RuleFusionOutput, V3CodexInvocation]],
        V3BarrierTrace,
    ]:
        self.require_config(cfg)
        nodes = tuple(map(str, node_ids))
        full_expected = int(cfg.get(cfg, "workflow.rule_fusion.node_count"))
        configured_workers = int(
            cfg.get(cfg, "workflow.rule_fusion.worker_count")
        )
        expected = full_expected if require_full_barrier else len(nodes)
        workers = min(configured_workers, expected)
        if (
            not nodes
            or len(nodes) != expected
            or len(set(nodes)) != expected
            or (require_full_barrier and configured_workers != full_expected)
        ):
            raise V3RuleFusionError(
                "RuleFusion barrier 节点/worker 合同不闭合"
            )
        barrier = threading.Barrier(
            expected,
            timeout=int(
                cfg.get(cfg, "runtime.concurrency.barrier_start_timeout_seconds")
            ),
        )
        meter = _ConcurrencyMeter()

        def wrapped(node_id: str) -> tuple[V3RuleFusionOutput, V3CodexInvocation]:
            meter.enter()
            try:
                barrier.wait()
                return task(node_id)
            finally:
                meter.leave()

        futures: dict[
            str, Future[tuple[V3RuleFusionOutput, V3CodexInvocation]]
        ] = {}
        with ThreadPoolExecutor(
            max_workers=workers,
            thread_name_prefix="v3-rule-fusion",
        ) as executor:
            for node_id in nodes:
                futures[node_id] = executor.submit(wrapped, node_id)
            results = {}
            errors: dict[str, BaseException] = {}
            for node_id in nodes:
                try:
                    results[node_id] = futures[node_id].result()
                except BaseException as exc:  # noqa: BLE001
                    errors[node_id] = exc
        trace = V3BarrierTrace(
            stage=str(stage),
            expected_count=expected,
            submitted_count=len(futures),
            succeeded_count=len(results),
            failed_count=len(errors),
            max_observed_concurrency=meter.maximum,
            node_ids=nodes,
        )
        if errors:
            raise V3RuleFusionBarrierError(str(stage), trace, errors)
        if len(results) != expected or meter.maximum != expected:
            raise V3RuleFusionError(
                "RuleFusion barrier 并发证明失败: "
                f"results={len(results)}, peak={meter.maximum}, expected={expected}"
            )
        return results, trace

    def _invocation_summary(
        self,
        cfg: V3ProjectConfig,
        invocation: V3CodexInvocation,
    ) -> dict[str, Any]:
        self.require_config(cfg)
        return {
            "call_id": invocation.call_id,
            "node_id": invocation.node_id,
            "model_role": invocation.model_role,
            "model": invocation.model,
            "reasoning_effort": invocation.reasoning_effort,
            "cli_version": invocation.cli_version,
            "config_hash": invocation.config_hash,
            "request_hash": invocation.request_hash,
            "system_prompt_hash": invocation.system_prompt_hash,
            "output_schema_hash": invocation.output_schema_hash,
            "native_output_schema_hash": invocation.native_output_schema_hash,
            "response_hash": invocation.response_hash,
            "command_contract_hash": invocation.command_contract_hash,
            "sandbox_profile_contract_hash": invocation.sandbox_profile_contract_hash,
            "sandbox_input_manifest_hash": invocation.sandbox_input_manifest_hash,
            "event_ledger_hash": invocation.event_ledger_hash,
            "usage": dict(invocation.usage),
            "command_count": len(invocation.command_events),
            "mcp_events": [dict(item) for item in invocation.mcp_events],
            "sandbox_audit_hash": str(
                invocation.sandbox_audit.get("payload_hash") or ""
            ),
            "audit_artifact_hashes": dict(invocation.audit_artifact_hashes),
            "attempt_count": invocation.attempt_count,
            "wall_time_ms": invocation.wall_time_ms,
            "cache_hit": invocation.cache_hit,
            "executor": invocation.executor,
        }

    def _checkpoint_invocation_summary(
        self,
        cfg: V3ProjectConfig,
        invocation: V3CodexInvocation,
    ) -> dict[str, Any]:
        summary = self._invocation_summary(cfg, invocation)
        summary.pop("cache_hit", None)
        summary.pop("wall_time_ms", None)
        return summary
