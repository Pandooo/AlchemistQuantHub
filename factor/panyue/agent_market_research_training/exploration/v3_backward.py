"""SPEC v3 Backward：1 Beta → 4 Alpha → 8 Workflow → 原子 Prompt step。"""

from __future__ import annotations

import hashlib
import json
import threading
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Any

from .v3_config import V3ConfigBound, V3ProjectConfig
from .v3_loss import V3EmbeddingProvider
from .v3_prompt import V3PromptCompiler
from .v3_prompt_gate import V3PromptGate
from .v3_rule_fusion import V3RuleFusionWorkflow
from .v3_runtime import V3CodexInvocation, V3CodexRuntime
from .v3_sandbox import V3PitSandbox, V3SandboxLayout
from .v3_schema import V3NativeSchemaCompiler
from .v3_types import (
    V3BackwardOutput,
    V3BackwardResult,
    V3BarrierTrace,
    V3ForwardResult,
    V3GradientPacket,
    V3PromptPatch,
    V3PromptState,
    V3ReactionAtomResult,
    V3RichLossBundle,
    V3TeacherReport,
    V3WindowTeacherPack,
)


class V3BackwardError(RuntimeError):
    """Backward barrier、消息、teacher、gate 或 atomic step 合同失败。"""


class V3BackwardBarrierError(V3BackwardError):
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
                raise V3BackwardError("Backward concurrency 计数下溢")

    @property
    def maximum(self) -> int:
        with self._lock:
            return self._maximum


BackwardTask = Callable[[str], tuple[V3BackwardOutput, V3CodexInvocation]]
ProgressCallback = Callable[[str, Mapping[str, Any]], None]


class V3BackwardWorkflow(V3ConfigBound):
    """运行 13 个 Sol Backward + 13 个 Luna RuleFusion，并原子 step。"""

    def __init__(
        self,
        cfg: V3ProjectConfig,
        *,
        sandbox: V3PitSandbox | None = None,
        schemas: V3NativeSchemaCompiler | None = None,
        prompts: V3PromptCompiler | None = None,
        runtime: V3CodexRuntime | None = None,
        prompt_gate: V3PromptGate | None = None,
        rule_fusion: V3RuleFusionWorkflow | None = None,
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
        self._gate = prompt_gate or V3PromptGate(cfg)
        self._rule_fusion = rule_fusion or V3RuleFusionWorkflow(
            cfg,
            sandbox=self._sandbox,
            schemas=self._schemas,
            prompts=self._prompts,
            runtime=self._runtime,
            prompt_gate=self._gate,
        )

    def run(
        self,
        cfg: V3ProjectConfig,
        *,
        run_identity: str,
        prompt_state: V3PromptState,
        forward: V3ForwardResult,
        teacher: V3WindowTeacherPack,
        rich_loss: V3RichLossBundle,
        embedder: V3EmbeddingProvider,
        diagnostic_only: bool,
        proper_noun_lexicon: Sequence[str] = (),
        progress_callback: ProgressCallback | None = None,
    ) -> V3BackwardResult:
        """实现 zero_grad/backward/step；调用失败与门控失败都不部分更新。"""

        self.require_config(cfg)
        self._validate_inputs(
            cfg,
            run_identity=run_identity,
            prompt_state=prompt_state,
            forward=forward,
            teacher=teacher,
            rich_loss=rich_loss,
            diagnostic_only=diagnostic_only,
        )
        selected_atoms = self._selected_error_atoms(cfg, rich_loss)
        allowed_atom_ids = tuple(item.atom_id for item in selected_atoms)

        beta_ids = self._schemas.beta_node_ids(cfg)
        beta_results, beta_trace = self._run_barrier(
            cfg,
            stage="beta_backward",
            node_ids=beta_ids,
            worker_count=int(cfg.get(cfg, "workflow.backward.beta.worker_count")),
            task=lambda node_id: self._beta_activation(
                cfg,
                run_identity=run_identity,
                prompt_state=prompt_state,
                forward=forward,
                teacher=teacher,
                rich_loss=rich_loss,
                selected_atoms=selected_atoms,
                allowed_atom_ids=allowed_atom_ids,
                diagnostic_only=diagnostic_only,
                node_id=node_id,
            ),
        )
        beta_output, beta_invocation = beta_results[beta_ids[0]]
        beta_packets = {
            item.target_node_id: item for item in beta_output.gradient_packets
        }
        self._emit_progress(
            cfg,
            progress_callback,
            "beta_backward_barrier",
            {
                "trace": beta_trace.to_dict(),
                "output": beta_output.to_dict(),
                "invocation": self._checkpoint_invocation_summary(
                    cfg,
                    beta_invocation,
                ),
            },
        )

        alpha_ids = self._schemas.alpha_node_ids(cfg)
        alpha_results, alpha_trace = self._run_barrier(
            cfg,
            stage="alpha_backward",
            node_ids=alpha_ids,
            worker_count=int(cfg.get(cfg, "workflow.backward.alpha.worker_count")),
            task=lambda node_id: self._alpha_activation(
                cfg,
                run_identity=run_identity,
                prompt_state=prompt_state,
                forward=forward,
                teacher=teacher,
                rich_loss=rich_loss,
                selected_atoms=selected_atoms,
                allowed_atom_ids=allowed_atom_ids,
                beta_gradient=beta_packets[node_id],
                diagnostic_only=diagnostic_only,
                node_id=node_id,
            ),
        )
        alpha_outputs = tuple(alpha_results[node_id][0] for node_id in alpha_ids)
        alpha_invocations = tuple(
            alpha_results[node_id][1] for node_id in alpha_ids
        )
        workflow_packets: dict[str, list[V3GradientPacket]] = {
            node_id: [] for node_id in self._schemas.workflow_node_ids(cfg)
        }
        for output in alpha_outputs:
            for packet in output.gradient_packets:
                workflow_packets[packet.target_node_id].append(packet)
        self._emit_progress(
            cfg,
            progress_callback,
            "alpha_backward_barrier",
            {
                "trace": alpha_trace.to_dict(),
                "outputs": [item.to_dict() for item in alpha_outputs],
                "invocations": [
                    self._checkpoint_invocation_summary(cfg, item)
                    for item in alpha_invocations
                ],
            },
        )

        workflow_ids = self._schemas.workflow_node_ids(cfg)
        workflow_results, workflow_trace = self._run_barrier(
            cfg,
            stage="workflow_backward",
            node_ids=workflow_ids,
            worker_count=int(
                cfg.get(cfg, "workflow.backward.workflow.worker_count")
            ),
            task=lambda node_id: self._workflow_activation(
                cfg,
                run_identity=run_identity,
                prompt_state=prompt_state,
                forward=forward,
                teacher=teacher,
                rich_loss=rich_loss,
                selected_atoms=selected_atoms,
                allowed_atom_ids=allowed_atom_ids,
                incoming_gradients=tuple(
                    sorted(
                        workflow_packets[node_id],
                        key=lambda item: (item.source_node_id, item.packet_hash),
                    )
                ),
                diagnostic_only=diagnostic_only,
                node_id=node_id,
            ),
        )
        workflow_outputs = tuple(
            workflow_results[node_id][0] for node_id in workflow_ids
        )
        workflow_invocations = tuple(
            workflow_results[node_id][1] for node_id in workflow_ids
        )
        self._emit_progress(
            cfg,
            progress_callback,
            "workflow_backward_barrier",
            {
                "trace": workflow_trace.to_dict(),
                "outputs": [item.to_dict() for item in workflow_outputs],
                "invocations": [
                    self._checkpoint_invocation_summary(cfg, item)
                    for item in workflow_invocations
                ],
            },
        )

        outputs = (beta_output, *alpha_outputs, *workflow_outputs)
        patches = tuple(item.prompt_patch for item in outputs)
        self_audits = {
            item.node_id: item.genericity_self_audit for item in outputs
        }
        gate = self._gate.evaluate(
            cfg,
            prompt_state=prompt_state,
            patches=patches,
            teacher=teacher,
            rich_loss=rich_loss,
            embedder=embedder,
            proper_noun_lexicon=proper_noun_lexicon,
            self_audits=self_audits,
        )
        gate_dict = gate.to_dict()
        self._emit_progress(
            cfg,
            progress_callback,
            "prefusion_gate",
            gate_dict,
        )
        rule_fusion = self._rule_fusion.run_training(
            cfg,
            run_identity=run_identity,
            window_id=forward.window_id,
            prompt_state=prompt_state,
            patches=patches,
            prefusion_report=gate,
            embedder=embedder,
            diagnostic_only=diagnostic_only,
            pit_upper_bound=self._teacher_upper_bound(cfg, teacher),
            teacher=teacher,
            proper_noun_lexicon=proper_noun_lexicon,
            progress_callback=progress_callback,
        )
        fused_rule_sets = rule_fusion.fused_rule_sets()
        mutating_count = sum(
            tuple(sorted(rule.rule_hash for rule in fused_rule_sets[node.node_id]))
            != tuple(sorted(rule.rule_hash for rule in node.learned_rules))
            for node in prompt_state.nodes
        )
        atomic_accepted = (
            gate.accepted_for_atomic_step
            and rule_fusion.accepted_for_atomic_step
        )
        if diagnostic_only or not atomic_accepted:
            end_state = prompt_state
            applied_count = 0
            applied_mutating_count = 0
        else:
            end_state = self._prompts.apply_fused_rule_sets(
                cfg,
                prompt_state,
                fused_rule_sets,
            )
            applied_count = len(fused_rule_sets)
            applied_mutating_count = mutating_count
        if diagnostic_only and end_state.context_hash != prompt_state.context_hash:
            raise V3BackwardError("validation diagnostic_only 修改了 Prompt hash")
        self._emit_progress(
            cfg,
            progress_callback,
            "optimizer_step",
            {
                "prompt_start_hash": prompt_state.context_hash,
                "prompt_end_hash": end_state.context_hash,
                "prompt_state": end_state.to_dict(),
                "patches": [item.to_dict() for item in patches],
                "prefusion_gate_report": gate_dict,
                "rule_fusion_outputs": [
                    item.to_dict() for item in rule_fusion.outputs
                ],
                "rule_fusion_gate_report": rule_fusion.gate_report,
                "atomic_accepted": atomic_accepted,
                "applied_patch_count": applied_count,
                "mutating_patch_count": applied_mutating_count,
                "diagnostic_only": bool(diagnostic_only),
            },
        )

        invocations = (
            beta_invocation,
            *alpha_invocations,
            *workflow_invocations,
        )
        expected_calls = int(
            cfg.get(cfg, "training.call_contract.backward_per_train_window")
        )
        if len(invocations) != expected_calls:
            raise V3BackwardError(
                f"Backward 调用数漂移: {len(invocations)} != {expected_calls}"
            )
        packets = tuple(
            packet for output in outputs for packet in output.gradient_packets
        )
        backward_summaries = tuple(
            self._invocation_summary(cfg, item) for item in invocations
        )
        summaries = (
            *backward_summaries,
            *rule_fusion.invocation_summaries,
        )
        rule_fusion_identity_summaries = [
            {
                key: value
                for key, value in item.items()
                if key not in {"cache_hit", "wall_time_ms"}
            }
            for item in rule_fusion.all_invocation_summaries
        ]
        semantic_core = {
            "schema_version": "backward_result.v3",
            "run_identity": str(run_identity),
            "window_id": forward.window_id,
            "diagnostic_only": bool(diagnostic_only),
            "prompt_start_hash": prompt_state.context_hash,
            "prompt_end_hash": end_state.context_hash,
            "outputs": [item.to_dict() for item in outputs],
            "patches": [item.to_dict() for item in patches],
            "gradient_packets": [item.to_dict() for item in packets],
            "prefusion_gate_report": gate_dict,
            "rule_fusion_outputs": [
                item.to_dict() for item in rule_fusion.outputs
            ],
            "rule_fusion_gate_report": rule_fusion.gate_report,
            "rule_fusion_repair_history": [
                dict(item) for item in rule_fusion.repair_history
            ],
            "rule_fusion_all_invocation_summaries": [
                dict(item) for item in rule_fusion_identity_summaries
            ],
            "applied_patch_count": applied_count,
            "mutating_patch_count": applied_mutating_count,
        }
        return V3BackwardResult(
            schema_version="backward_result.v3",
            run_identity=str(run_identity),
            window_id=forward.window_id,
            diagnostic_only=bool(diagnostic_only),
            prompt_start_hash=prompt_state.context_hash,
            prompt_end_hash=end_state.context_hash,
            prompt_state=end_state,
            outputs=outputs,
            patches=patches,
            gradient_packets=packets,
            gate_report=gate_dict,
            rule_fusion_outputs=rule_fusion.outputs,
            rule_fusion_gate_report=rule_fusion.gate_report,
            rule_fusion_repair_history=rule_fusion.repair_history,
            rule_fusion_all_invocation_summaries=(
                rule_fusion.all_invocation_summaries
            ),
            barrier_traces=(
                beta_trace,
                alpha_trace,
                workflow_trace,
                rule_fusion.barrier_trace,
            ),
            invocation_summaries=summaries,
            logical_call_count=len(invocations) + rule_fusion.logical_call_count,
            backward_logical_call_count=len(invocations),
            rule_fusion_logical_call_count=rule_fusion.logical_call_count,
            cache_hit_count=(
                sum(item.cache_hit for item in invocations)
                + rule_fusion.cache_hit_count
            ),
            applied_patch_count=applied_count,
            mutating_patch_count=applied_mutating_count,
            output_hash=_hash_json(semantic_core),
        )

    def _emit_progress(
        self,
        cfg: V3ProjectConfig,
        callback: ProgressCallback | None,
        stage: str,
        payload: Mapping[str, Any],
    ) -> None:
        self.require_config(cfg)
        if callback is not None:
            callback(str(stage), dict(payload))

    def _run_barrier(
        self,
        cfg: V3ProjectConfig,
        *,
        stage: str,
        node_ids: Sequence[str],
        worker_count: int,
        task: BackwardTask,
    ) -> tuple[
        dict[str, tuple[V3BackwardOutput, V3CodexInvocation]],
        V3BarrierTrace,
    ]:
        self.require_config(cfg)
        nodes = tuple(map(str, node_ids))
        expected = len(nodes)
        if expected < 1 or len(set(nodes)) != expected:
            raise V3BackwardError(f"{stage} node_ids 必须非空且唯一")
        if worker_count != expected:
            raise V3BackwardError(
                f"{stage} worker_count 必须等于节点数: {worker_count} != {expected}"
            )
        barrier = threading.Barrier(
            expected,
            timeout=int(
                cfg.get(cfg, "runtime.concurrency.barrier_start_timeout_seconds")
            ),
        )
        meter = _ConcurrencyMeter()

        def wrapped(node_id: str) -> tuple[V3BackwardOutput, V3CodexInvocation]:
            meter.enter()
            try:
                barrier.wait()
                return task(node_id)
            finally:
                meter.leave()

        futures: dict[
            str,
            Future[tuple[V3BackwardOutput, V3CodexInvocation]],
        ] = {}
        with ThreadPoolExecutor(
            max_workers=worker_count,
            thread_name_prefix=f"v3-{stage}",
        ) as executor:
            for node_id in nodes:
                futures[node_id] = executor.submit(wrapped, node_id)
            results = {}
            errors: dict[str, BaseException] = {}
            for node_id in nodes:
                try:
                    results[node_id] = futures[node_id].result()
                except BaseException as exc:  # noqa: BLE001 - 聚合整层后失败关闭
                    errors[node_id] = exc
        trace = V3BarrierTrace(
            stage=stage,
            expected_count=expected,
            submitted_count=len(futures),
            succeeded_count=len(results),
            failed_count=len(errors),
            max_observed_concurrency=meter.maximum,
            node_ids=nodes,
        )
        if errors:
            raise V3BackwardBarrierError(stage, trace, errors)
        if len(results) != expected or meter.maximum != expected:
            raise V3BackwardError(
                f"{stage} barrier 并发证明失败: results={len(results)}, "
                f"peak={meter.maximum}, expected={expected}"
            )
        return results, trace

    def _beta_activation(
        self,
        cfg: V3ProjectConfig,
        *,
        run_identity: str,
        prompt_state: V3PromptState,
        forward: V3ForwardResult,
        teacher: V3WindowTeacherPack,
        rich_loss: V3RichLossBundle,
        selected_atoms: Sequence[V3ReactionAtomResult],
        allowed_atom_ids: Sequence[str],
        diagnostic_only: bool,
        node_id: str,
    ) -> tuple[V3BackwardOutput, V3CodexInvocation]:
        self.require_config(cfg)
        request = {
            "schema_version": "beta_backward_request.v3",
            "node_id": node_id,
            "window_id": forward.window_id,
            "diagnostic_only": bool(diagnostic_only),
            "current_node": self._current_node(cfg, prompt_state, node_id),
            "forward_artifacts": {
                "alpha_reports": [item.to_dict() for item in forward.alpha_outputs],
                "beta_conflicts": forward.beta_output.to_dict(),
            },
            "teacher_context": self._teacher_context(
                cfg,
                teacher=teacher,
                selected_atoms=selected_atoms,
            ),
            "rich_loss": rich_loss.backward_view(),
            "immutable_contract": self._immutable_contract(
                cfg,
                prompt_state=prompt_state,
                forward=forward,
                teacher=teacher,
                rich_loss=rich_loss,
            ),
        }
        return self._invoke_and_parse(
            cfg,
            run_identity=run_identity,
            stage="beta_backward",
            node_kind="beta",
            node_id=node_id,
            request=request,
            prompt_state=prompt_state,
            allowed_atom_ids=allowed_atom_ids,
            gradient_target_ids=self._schemas.alpha_node_ids(cfg),
            diagnostic_only=diagnostic_only,
            pit_upper_bound=self._teacher_upper_bound(cfg, teacher),
        )

    def _alpha_activation(
        self,
        cfg: V3ProjectConfig,
        *,
        run_identity: str,
        prompt_state: V3PromptState,
        forward: V3ForwardResult,
        teacher: V3WindowTeacherPack,
        rich_loss: V3RichLossBundle,
        selected_atoms: Sequence[V3ReactionAtomResult],
        allowed_atom_ids: Sequence[str],
        beta_gradient: V3GradientPacket,
        diagnostic_only: bool,
        node_id: str,
    ) -> tuple[V3BackwardOutput, V3CodexInvocation]:
        self.require_config(cfg)
        alpha = next(item for item in forward.alpha_outputs if item.node_id == node_id)
        report_ids = self._matched_teacher_report_ids(
            cfg,
            rich_loss=rich_loss,
            node_id=node_id,
        )
        identity_sidecar = [
            dict(item)
            for item in forward.alpha_identity_sidecar
            if item.get("source_alpha_node_id") == node_id
        ]
        request = {
            "schema_version": "alpha_backward_request.v3",
            "node_id": node_id,
            "window_id": forward.window_id,
            "diagnostic_only": bool(diagnostic_only),
            "current_node": self._current_node(cfg, prompt_state, node_id),
            "forward_artifacts": {
                "own_report": alpha.to_dict(),
                "identity_sidecar": identity_sidecar,
                "beta_conflicts": forward.beta_output.to_dict(),
                "beta_gradient_packet": beta_gradient.to_dict(),
                "peer_alpha_summaries": [
                    {
                        "node_id": item.node_id,
                        "output_hash": item.output_hash,
                        "claim_ids": [
                            claim.claim_id for claim in item.claim_attribution
                        ],
                    }
                    for item in forward.alpha_outputs
                    if item.node_id != node_id
                ],
            },
            "teacher_context": self._teacher_context(
                cfg,
                teacher=teacher,
                selected_atoms=selected_atoms,
                report_ids=report_ids,
            ),
            "rich_loss": rich_loss.backward_view(),
            "immutable_contract": self._immutable_contract(
                cfg,
                prompt_state=prompt_state,
                forward=forward,
                teacher=teacher,
                rich_loss=rich_loss,
            ),
        }
        return self._invoke_and_parse(
            cfg,
            run_identity=run_identity,
            stage="alpha_backward",
            node_kind="alpha",
            node_id=node_id,
            request=request,
            prompt_state=prompt_state,
            allowed_atom_ids=allowed_atom_ids,
            gradient_target_ids=self._schemas.workflow_node_ids(cfg),
            diagnostic_only=diagnostic_only,
            pit_upper_bound=self._teacher_upper_bound(cfg, teacher),
        )

    def _workflow_activation(
        self,
        cfg: V3ProjectConfig,
        *,
        run_identity: str,
        prompt_state: V3PromptState,
        forward: V3ForwardResult,
        teacher: V3WindowTeacherPack,
        rich_loss: V3RichLossBundle,
        selected_atoms: Sequence[V3ReactionAtomResult],
        allowed_atom_ids: Sequence[str],
        incoming_gradients: Sequence[V3GradientPacket],
        diagnostic_only: bool,
        node_id: str,
    ) -> tuple[V3BackwardOutput, V3CodexInvocation]:
        self.require_config(cfg)
        workflow = next(
            item for item in forward.workflow_outputs if item.node_id == node_id
        )
        relevant_blocks = [
            row.to_dict()
            for row in forward.fusion.private_sidecar
            if node_id in row.source_node_ids
        ]
        evidence_ids = {
            atom_id
            for packet in incoming_gradients
            for atom_id in packet.evidence_atom_ids
        }
        report_ids = {
            atom.document_id_hash
            for report in teacher.reports
            for atom in report.atoms
            if atom.atom_id in evidence_ids
        }
        request = {
            "schema_version": "workflow_backward_request.v3",
            "node_id": node_id,
            "window_id": forward.window_id,
            "diagnostic_only": bool(diagnostic_only),
            "current_node": self._current_node(cfg, prompt_state, node_id),
            "forward_artifacts": {
                "own_workflow_output": workflow.to_dict(),
                "relevant_private_sidecar": relevant_blocks,
                "incoming_alpha_gradients": [
                    item.to_dict() for item in incoming_gradients
                ],
            },
            "teacher_context": self._teacher_context(
                cfg,
                teacher=teacher,
                selected_atoms=selected_atoms,
                report_ids=tuple(sorted(report_ids)) or None,
            ),
            "rich_loss": rich_loss.backward_view(),
            "immutable_contract": self._immutable_contract(
                cfg,
                prompt_state=prompt_state,
                forward=forward,
                teacher=teacher,
                rich_loss=rich_loss,
            ),
        }
        return self._invoke_and_parse(
            cfg,
            run_identity=run_identity,
            stage="workflow_backward",
            node_kind="workflow",
            node_id=node_id,
            request=request,
            prompt_state=prompt_state,
            allowed_atom_ids=allowed_atom_ids,
            gradient_target_ids=(),
            diagnostic_only=diagnostic_only,
            pit_upper_bound=self._teacher_upper_bound(cfg, teacher),
        )

    def _invoke_and_parse(
        self,
        cfg: V3ProjectConfig,
        *,
        run_identity: str,
        stage: str,
        node_kind: str,
        node_id: str,
        request: Mapping[str, Any],
        prompt_state: V3PromptState,
        allowed_atom_ids: Sequence[str],
        gradient_target_ids: Sequence[str],
        diagnostic_only: bool,
        pit_upper_bound: str,
    ) -> tuple[V3BackwardOutput, V3CodexInvocation]:
        self.require_config(cfg)
        activation_request = {
            **dict(request),
            "allowed_teacher_atom_ids": list(allowed_atom_ids),
            "gradient_target_ids": list(gradient_target_ids),
        }
        if '"total_loss"' in _canonical_json(activation_request):
            raise V3BackwardError("Backward request 不得暴露 macro total_loss")
        prompt_node = prompt_state.by_id()[node_id]
        existing_rules = tuple(item.rule_hash for item in prompt_node.learned_rules)
        output_schema = self._schemas.specialize_backward(
            cfg,
            node_kind=node_kind,
            node_id=node_id,
            allowed_teacher_atom_ids=allowed_atom_ids,
            gradient_target_ids=gradient_target_ids,
            existing_rule_hashes=existing_rules,
            diagnostic_only=diagnostic_only,
        )
        layout: V3SandboxLayout = self._sandbox.materialize(
            cfg,
            run_id=(
                "bw-"
                + _hash_json(
                    {
                        "run_identity": str(run_identity),
                        "window_id": str(request["window_id"]),
                        "stage": stage,
                    }
                )[:20]
            ),
            node_id=node_id,
            pit_upper_bound=pit_upper_bound,
            public_input=activation_request,
            evidence_table=(),
            pit_market_snapshot={
                "schema_version": "backward_teacher_visible.v3",
                "teacher_upper_bound": pit_upper_bound,
                "records": [],
            },
        )
        try:
            invocation = self._runtime.invoke(
                cfg,
                activation_request,
                call_id=f"{activation_request['window_id']}.{stage}.{node_id}",
                node_id=node_id,
                model_role="backward",
                expected_schema=str(
                    cfg.get(
                        cfg,
                        f"workflow.output_contract.{node_kind}_backward_schema",
                    )
                ),
                output_schema=output_schema,
                system_prompt=self._prompts.backward_prompt(cfg, node_kind),
                layout=layout,
                ledger_path=self._runtime.ledger_path(
                    cfg,
                    run_identity=run_identity,
                    window_id=str(activation_request["window_id"]),
                    stage=stage,
                    node_id=node_id,
                ),
            )
        finally:
            self._sandbox.cleanup(cfg, layout)
        self._schemas.validate_instance(cfg, output_schema, invocation.payload)
        return (
            self._parse_output(
                cfg,
                payload=invocation.payload,
                invocation=invocation,
                node_kind=node_kind,
                node_id=node_id,
                allowed_atom_ids=allowed_atom_ids,
                gradient_target_ids=gradient_target_ids,
                diagnostic_only=diagnostic_only,
            ),
            invocation,
        )

    def _parse_output(
        self,
        cfg: V3ProjectConfig,
        *,
        payload: Mapping[str, Any],
        invocation: V3CodexInvocation,
        node_kind: str,
        node_id: str,
        allowed_atom_ids: Sequence[str],
        gradient_target_ids: Sequence[str],
        diagnostic_only: bool,
    ) -> V3BackwardOutput:
        self.require_config(cfg)
        if invocation.response_hash != _hash_json(dict(payload)):
            raise V3BackwardError(f"{node_id} Backward response_hash 不闭合")
        allowed = set(map(str, allowed_atom_ids))
        evidence_atom_ids = tuple(map(str, payload["evidence_atom_ids"]))
        if set(evidence_atom_ids) - allowed:
            raise V3BackwardError(f"{node_id} evidence_atom_ids 越界")
        raw_patch = payload["prompt_patch"]
        support = tuple(map(str, raw_patch["support_atom_ids"]))
        if set(support) - allowed:
            raise V3BackwardError(f"{node_id} prompt patch support atom 越界")
        patch = V3PromptPatch(
            node_id=node_id,
            operation=str(raw_patch["operation"]),
            information_structure=str(raw_patch["information_structure"]),
            operation_instruction=str(raw_patch["operation_instruction"]),
            evidence_inference_boundary=str(
                raw_patch["evidence_inference_boundary"]
            ),
            invalidation=str(raw_patch["invalidation"]),
            replace_rule_hash=str(raw_patch["replace_rule_hash"]),
            support_atom_ids=support,
        )
        packet_key = {
            "beta": "alpha_gradient_packets",
            "alpha": "workflow_gradient_packets",
        }.get(node_kind)
        raw_packets = () if packet_key is None else payload[packet_key]
        packets = []
        allowed_targets = set(map(str, gradient_target_ids))
        for raw in raw_packets:
            target = str(raw["target_node_id"])
            packet_atoms = tuple(map(str, raw["evidence_atom_ids"]))
            if target not in allowed_targets or set(packet_atoms) - allowed:
                raise V3BackwardError(f"{node_id} GradientPacket 越界")
            core = {
                "source_node_id": node_id,
                "target_node_id": target,
                "preserve": list(map(str, raw["preserve"])),
                "missing": list(map(str, raw["missing"])),
                "redundancy": list(map(str, raw["redundancy"])),
                "desired_delta": str(raw["desired_delta"]),
                "evidence_atom_ids": list(packet_atoms),
            }
            packets.append(
                V3GradientPacket(
                    source_node_id=node_id,
                    target_node_id=target,
                    preserve=tuple(core["preserve"]),
                    missing=tuple(core["missing"]),
                    redundancy=tuple(core["redundancy"]),
                    desired_delta=core["desired_delta"],
                    evidence_atom_ids=packet_atoms,
                    packet_hash=_hash_json(core),
                )
            )
        targets = [item.target_node_id for item in packets]
        if len(targets) != len(set(targets)):
            raise V3BackwardError(f"{node_id} GradientPacket target 重复")
        if node_kind == "beta" and set(targets) != allowed_targets:
            raise V3BackwardError("Beta Backward 必须覆盖四个 Alpha")
        if bool(payload["diagnostic_only"]) is not bool(diagnostic_only):
            raise V3BackwardError(f"{node_id} diagnostic_only 漂移")
        return V3BackwardOutput(
            node_id=node_id,
            node_kind=node_kind,
            diagnosis=str(payload["diagnosis"]),
            preserve_behaviors=tuple(map(str, payload["preserve_behaviors"])),
            missing_capabilities=tuple(map(str, payload["missing_capabilities"])),
            redundancy=tuple(map(str, payload["redundancy"])),
            desired_delta=str(payload["desired_delta"]),
            evidence_atom_ids=evidence_atom_ids,
            prompt_patch=patch,
            gradient_packets=tuple(packets),
            genericity_self_audit=dict(payload["genericity_self_audit"]),
            diagnostic_only=bool(diagnostic_only),
            raw_payload=dict(payload),
            output_hash=invocation.response_hash,
        )

    def _selected_error_atoms(
        self,
        cfg: V3ProjectConfig,
        rich_loss: V3RichLossBundle,
    ) -> tuple[V3ReactionAtomResult, ...]:
        self.require_config(cfg)
        epsilon = float(cfg.get(cfg, "loss.reaction.epsilon"))
        limit = int(
            cfg.get(cfg, "workflow.backward.max_teacher_atoms_per_activation")
        )
        return tuple(
            sorted(
                (
                    item
                    for item in rich_loss.reaction_atoms
                    if item.joint_residual > epsilon
                ),
                key=lambda item: (-item.joint_residual, item.atom_id),
            )[:limit]
        )

    def _teacher_context(
        self,
        cfg: V3ProjectConfig,
        *,
        teacher: V3WindowTeacherPack,
        selected_atoms: Sequence[V3ReactionAtomResult],
        report_ids: Sequence[str] | None = None,
    ) -> dict[str, Any]:
        self.require_config(cfg)
        selected_ids = {item.atom_id for item in selected_atoms}
        atom_limit = int(cfg.get(cfg, "workflow.backward.max_atom_text_chars"))
        reports = tuple(
            report
            for report in teacher.reports
            if report_ids is None or report.document_id_hash in set(report_ids)
        )
        if not reports:
            reports = tuple(teacher.reports)
        reaction_by_id = {item.atom_id: item for item in selected_atoms}
        atoms = []
        for report in teacher.reports:
            for atom in report.atoms:
                if atom.atom_id not in selected_ids:
                    continue
                text = atom.text
                if len(text) > atom_limit:
                    text = text[: atom_limit - 1].rstrip() + "…"
                atoms.append(
                    {
                        **atom.to_dict(),
                        "text": text,
                        "joint_residual": reaction_by_id[
                            atom.atom_id
                        ].joint_residual,
                        "fully_uncovered": reaction_by_id[
                            atom.atom_id
                        ].fully_uncovered,
                    }
                )
        return {
            "schema_version": teacher.schema_version,
            "window_id": teacher.window_id,
            "source_manifest_hash": teacher.source_manifest_hash,
            "teacher_payload_hash": teacher.payload_hash,
            "reports": [self._teacher_report(cfg, item) for item in reports],
            "selected_error_atoms": sorted(atoms, key=lambda item: item["atom_id"]),
        }

    def _teacher_report(
        self,
        cfg: V3ProjectConfig,
        report: V3TeacherReport,
    ) -> dict[str, Any]:
        self.require_config(cfg)
        return {
            "document_id_hash": report.document_id_hash,
            "publish_ts": report.publish_ts,
            "topic_codes": list(report.topic_codes),
            "source_schema": report.source_schema,
            "source_payload_hash": report.source_payload_hash,
            "source_record_hash": report.source_record_hash,
            "report_text": report.report_text,
        }

    def _matched_teacher_report_ids(
        self,
        cfg: V3ProjectConfig,
        *,
        rich_loss: V3RichLossBundle,
        node_id: str,
    ) -> tuple[str, ...]:
        self.require_config(cfg)
        matches = rich_loss.alpha_precision["report_matches"]
        selected = [
            str(item["target_report_id"])
            for item in matches
            if item["nearest_alpha_id"] == node_id
        ]
        if selected:
            return tuple(sorted(selected))
        candidates = []
        for item in matches:
            own = next(
                candidate
                for candidate in item["alpha_candidates"]
                if candidate["alpha_id"] == node_id
            )
            candidates.append(
                (
                    float(own["report_distance"]),
                    str(item["target_report_id"]),
                )
            )
        return (min(candidates)[1],)

    def _current_node(
        self,
        cfg: V3ProjectConfig,
        prompt_state: V3PromptState,
        node_id: str,
    ) -> dict[str, Any]:
        self.require_config(cfg)
        node = prompt_state.by_id()[node_id]
        return {
            "node_id": node.node_id,
            "node_kind": node.node_kind,
            "operator_id": node.operator_id,
            "prompt_hash": node.prompt_hash,
            "learned_rules": [item.to_dict() for item in node.learned_rules],
        }

    def _immutable_contract(
        self,
        cfg: V3ProjectConfig,
        *,
        prompt_state: V3PromptState,
        forward: V3ForwardResult,
        teacher: V3WindowTeacherPack,
        rich_loss: V3RichLossBundle,
    ) -> dict[str, Any]:
        self.require_config(cfg)
        return {
            "config_hash": cfg.config_hash,
            "prompt_start_context_hash": prompt_state.context_hash,
            "forward_output_hash": forward.output_hash,
            "teacher_payload_hash": teacher.payload_hash,
            "rich_loss_payload_hash": rich_loss.payload_hash,
            "macro_total_visible": False,
            "patch_scope": str(
                cfg.get(cfg, "workflow.backward.patch_scope")
            ),
            "prompt_gate_version": str(cfg.get(cfg, "prompt_gate.version")),
        }

    def _teacher_upper_bound(
        self,
        cfg: V3ProjectConfig,
        teacher: V3WindowTeacherPack,
    ) -> str:
        self.require_config(cfg)
        values = sorted(report.publish_ts for report in teacher.reports)
        if not values:
            raise V3BackwardError("Teacher 没有 publish_ts")
        return values[-1]

    def _validate_inputs(
        self,
        cfg: V3ProjectConfig,
        *,
        run_identity: str,
        prompt_state: V3PromptState,
        forward: V3ForwardResult,
        teacher: V3WindowTeacherPack,
        rich_loss: V3RichLossBundle,
        diagnostic_only: bool,
    ) -> None:
        self.require_config(cfg)
        if not str(run_identity).strip():
            raise V3BackwardError("run_identity 不得为空")
        self._prompts.validate_state(cfg, prompt_state)
        if len(prompt_state.nodes) != int(
            cfg.get(cfg, "workflow.backward.total_node_count")
        ):
            raise V3BackwardError("optimizer.zero_grad Prompt 节点数漂移")
        if not (forward.window_id == teacher.window_id == rich_loss.window_id):
            raise V3BackwardError("Forward/Teacher/RichLoss window_id 不一致")
        if rich_loss.schema_version != str(cfg.get(cfg, "loss.schema_version")):
            raise V3BackwardError("RichLoss schema_version 漂移")
        if "total_loss" in rich_loss.backward_view():
            raise V3BackwardError("RichLoss backward_view 泄露 total_loss")
        if diagnostic_only not in {True, False}:
            raise V3BackwardError("diagnostic_only 必须为 bool")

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
            "sandbox_profile_contract_hash": (
                invocation.sandbox_profile_contract_hash
            ),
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
        self.require_config(cfg)
        summary = self._invocation_summary(cfg, invocation)
        summary.pop("cache_hit", None)
        summary.pop("wall_time_ms", None)
        return summary
