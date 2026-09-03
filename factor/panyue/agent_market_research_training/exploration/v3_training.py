"""SPEC v3 单窗口 Forward/Loss/Backward 事务与可恢复 trace。"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Callable, Mapping, Sequence
from statistics import fmean
from typing import Any, Protocol

from .v3_backward import V3BackwardWorkflow
from .v3_business import V3BusinessEvaluator
from .v3_checkpoint import V3CheckpointManager
from .v3_config import V3ConfigBound, V3ProjectConfig
from .v3_loss import V3EmbeddingProvider, V3LossEngine
from .v3_types import (
    V3PromptState,
    V3PublicInputView,
    V3WindowSpec,
    V3WindowTeacherPack,
    V3WindowTrace,
)
from .v3_windows import V3WindowPlanner, window_manifest
from .v3_workflow import V3ForwardWorkflow


class V3TrainingError(RuntimeError):
    """训练阶段、隐藏 teacher、调用数、Prompt 冻结或 trace 合同失败。"""


ProgressCallback = Callable[[str, Mapping[str, Any]], None]
TeacherLoader = Callable[[V3ProjectConfig, V3WindowSpec], V3WindowTeacherPack]


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def _hash_json(value: Any) -> str:
    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


class V3WindowExecutor(V3ConfigBound):
    """把 8→4→1→loss→1→4→8→13 RuleFusion 闭合为单窗事务。"""

    def __init__(
        self,
        cfg: V3ProjectConfig,
        *,
        forward: V3ForwardWorkflow | None = None,
        loss: V3LossEngine | None = None,
        backward: V3BackwardWorkflow | None = None,
    ) -> None:
        super().__init__(cfg)
        self._forward = forward or V3ForwardWorkflow(cfg)
        self._loss = loss or V3LossEngine(cfg)
        self._backward = backward or V3BackwardWorkflow(cfg)

    def execute(
        self,
        cfg: V3ProjectConfig,
        *,
        run_identity: str,
        prompt_state: V3PromptState,
        public_input: V3PublicInputView,
        evidence_table: Sequence[Mapping[str, Any]],
        pit_market_snapshot: Mapping[str, Any],
        teacher_loader: TeacherLoader,
        embedder: V3EmbeddingProvider,
        proper_noun_lexicon: Sequence[str] = (),
        progress_callback: ProgressCallback | None = None,
    ) -> tuple[V3WindowTrace, V3PromptState]:
        """先完成无 teacher Forward，再解封目标并计算/传播 RichLoss。"""

        self.require_config(cfg)
        phase = str(public_input.window.phase)
        if phase not in {"train", "validation", "inference"}:
            raise V3TrainingError(f"未知 window phase: {phase}")
        prompt_start_hash = prompt_state.context_hash

        def emit(stage: str, payload: Mapping[str, Any]) -> None:
            if progress_callback is None:
                return
            progress_callback(
                str(stage),
                {
                    "window": public_input.window.to_dict(),
                    "prompt_start_hash": prompt_start_hash,
                    "stage_payload": dict(payload),
                },
            )

        # teacher 在这一调用返回前没有任何读取、校验或派生。
        forward = self._forward.run(
            cfg,
            run_identity=run_identity,
            prompt_state=prompt_state,
            public_input=public_input,
            evidence_table=evidence_table,
            pit_market_snapshot=pit_market_snapshot,
            progress_callback=emit,
        )
        teacher = teacher_loader(cfg, public_input.window)
        if not isinstance(teacher, V3WindowTeacherPack):
            raise V3TrainingError("teacher_loader 返回类型非法")
        self._validate_teacher_after_forward(
            cfg,
            teacher=teacher,
            public_input=public_input,
            forward_window_id=forward.window_id,
        )
        rich_loss = self._loss.evaluate(
            cfg,
            forward=forward,
            teacher=teacher,
            embedder=embedder,
        )
        emit(
            "embedding_and_loss",
            {
                "teacher_payload_hash": teacher.payload_hash,
                "teacher_source_manifest_hash": teacher.source_manifest_hash,
                "rich_loss": rich_loss.to_dict(),
            },
        )

        if phase == "inference":
            end_state = prompt_state
            backward_outputs = ()
            backward_invocations: tuple[dict[str, Any], ...] = ()
            backward_calls = 0
            applied = 0
            backward_barriers: tuple[int, ...] = ()
            rule_fusion_outputs = ()
            prefusion_gate_report: dict[str, Any] = {}
            rule_fusion_gate_report: dict[str, Any] = {}
            rule_fusion_repair_history: tuple[dict[str, Any], ...] = ()
            rule_fusion_all_invocations: tuple[dict[str, Any], ...] = ()
        else:
            diagnostic_only = phase == "validation"
            backward = self._backward.run(
                cfg,
                run_identity=run_identity,
                prompt_state=prompt_state,
                forward=forward,
                teacher=teacher,
                rich_loss=rich_loss,
                embedder=embedder,
                diagnostic_only=diagnostic_only,
                proper_noun_lexicon=proper_noun_lexicon,
                progress_callback=emit,
            )
            end_state = backward.prompt_state
            backward_outputs = backward.outputs
            backward_invocations = backward.invocation_summaries
            backward_calls = backward.logical_call_count
            applied = backward.applied_patch_count
            rule_fusion_outputs = backward.rule_fusion_outputs
            prefusion_gate_report = backward.gate_report
            rule_fusion_gate_report = backward.rule_fusion_gate_report
            rule_fusion_repair_history = (
                backward.rule_fusion_repair_history
            )
            rule_fusion_all_invocations = (
                backward.rule_fusion_all_invocation_summaries
            )
            backward_barriers = tuple(
                item.max_observed_concurrency
                for item in backward.barrier_traces
            )
            if diagnostic_only and (
                applied != 0
                or end_state.context_hash != prompt_state.context_hash
            ):
                raise V3TrainingError(
                    "validation diagnostic Backward 修改了 Prompt"
                )

        total_calls = forward.logical_call_count + backward_calls
        expected_path = {
            "train": "training.call_contract.train_window_total",
            "validation": "training.call_contract.validation_window_total",
            "inference": "training.call_contract.inference_window_total",
        }[phase]
        expected_calls = int(cfg.get(cfg, expected_path))
        if total_calls != expected_calls:
            raise V3TrainingError(
                f"{phase} window 调用数漂移: {total_calls} != {expected_calls}"
            )
        if phase == "inference" and end_state.context_hash != prompt_start_hash:
            raise V3TrainingError("inference 修改了 Prompt")

        barrier_concurrency = tuple(
            item.max_observed_concurrency for item in forward.barrier_traces
        ) + backward_barriers
        trace_core = {
            "window": public_input.window.to_dict(),
            "prompt_start_hash": prompt_start_hash,
            "prompt_end_hash": end_state.context_hash,
            "workflow_outputs": [
                item.to_dict() for item in forward.workflow_outputs
            ],
            "fusion": forward.fusion.to_dict(),
            "alpha_outputs": [item.to_dict() for item in forward.alpha_outputs],
            "beta_output": forward.beta_output.to_dict(),
            "rich_loss": rich_loss.to_dict(),
            "backward_outputs": [item.to_dict() for item in backward_outputs],
            "rule_fusion_outputs": [
                item.to_dict() for item in rule_fusion_outputs
            ],
            "prefusion_gate_report": prefusion_gate_report,
            "rule_fusion_gate_report": rule_fusion_gate_report,
            "rule_fusion_repair_history": [
                dict(item) for item in rule_fusion_repair_history
            ],
            "rule_fusion_all_invocation_summaries": [
                dict(item) for item in rule_fusion_all_invocations
            ],
            "invocation_summaries": [
                dict(item)
                for item in (
                    *forward.invocation_summaries,
                    *backward_invocations,
                )
            ],
            "applied_patch_count": applied,
            "model_call_count": total_calls,
            "barrier_concurrency": list(barrier_concurrency),
        }
        trace = V3WindowTrace(
            window=public_input.window,
            prompt_start_hash=prompt_start_hash,
            prompt_end_hash=end_state.context_hash,
            workflow_outputs=forward.workflow_outputs,
            fusion=forward.fusion,
            alpha_outputs=forward.alpha_outputs,
            beta_output=forward.beta_output,
            rich_loss=rich_loss,
            backward_outputs=backward_outputs,
            rule_fusion_outputs=rule_fusion_outputs,
            prefusion_gate_report=prefusion_gate_report,
            rule_fusion_gate_report=rule_fusion_gate_report,
            rule_fusion_repair_history=rule_fusion_repair_history,
            rule_fusion_all_invocation_summaries=(
                rule_fusion_all_invocations
            ),
            invocation_summaries=(
                *forward.invocation_summaries,
                *backward_invocations,
            ),
            applied_patch_count=applied,
            model_call_count=total_calls,
            barrier_concurrency=barrier_concurrency,
            trace_hash=_hash_json(trace_core),
        )
        return trace, end_state

    def _validate_teacher_after_forward(
        self,
        cfg: V3ProjectConfig,
        *,
        teacher: V3WindowTeacherPack,
        public_input: V3PublicInputView,
        forward_window_id: str,
    ) -> None:
        self.require_config(cfg)
        if (
            teacher.schema_version
            != str(cfg.get(cfg, "data.teacher.schema_version"))
        ):
            raise V3TrainingError("teacher schema_version 漂移")
        if teacher.window_id != forward_window_id:
            raise V3TrainingError("teacher/Forward window_id 不一致")
        if teacher.window_id != public_input.window.window_id:
            raise V3TrainingError("teacher/PublicInput window_id 不一致")
        if not teacher.reports:
            raise V3TrainingError("目标月 teacher 不得为空")
        target_start = public_input.window.target_start
        target_end = public_input.window.target_end
        for report in teacher.reports:
            publish_ts = str(report.publish_ts)
            if not (target_start <= publish_ts < target_end):
                raise V3TrainingError(
                    "teacher report publish_ts 越出目标月右开区间"
                )


class V3TrainingDataProvider(Protocol):
    """正式数据层接口；teacher_pack 只能由 WindowExecutor 在 Forward 后调用。"""

    def public_input(
        self,
        cfg: V3ProjectConfig,
        window: V3WindowSpec,
    ) -> V3PublicInputView: ...

    def evidence_table(
        self,
        cfg: V3ProjectConfig,
        public_input: V3PublicInputView,
    ) -> Sequence[Mapping[str, Any]]: ...

    def pit_market_snapshot(
        self,
        cfg: V3ProjectConfig,
        public_input: V3PublicInputView,
        evidence_table: Sequence[Mapping[str, Any]],
    ) -> Mapping[str, Any]: ...

    def teacher_pack(
        self,
        cfg: V3ProjectConfig,
        window: V3WindowSpec,
    ) -> V3WindowTeacherPack: ...


class V3FirstFoldTrainer(V3ConfigBound):
    """多 epoch 月序训练、2021 只读验证、strict-lower 接受与 patience=3。"""

    def __init__(
        self,
        cfg: V3ProjectConfig,
        *,
        executor: V3WindowExecutor,
        data_provider: V3TrainingDataProvider,
        checkpoint: V3CheckpointManager,
        embedder: V3EmbeddingProvider,
        business_evaluator: V3BusinessEvaluator | None = None,
        planner: V3WindowPlanner | None = None,
    ) -> None:
        super().__init__(cfg)
        self._executor = executor
        self._data = data_provider
        self._checkpoint = checkpoint
        self._embedder = embedder
        self._business = business_evaluator
        self._planner = planner or V3WindowPlanner(cfg)

    def train_first_fold(
        self,
        cfg: V3ProjectConfig,
        *,
        initial_prompt_state: V3PromptState,
        approval_artifact_hash: str,
        migration_manifest_hash: str,
    ) -> dict[str, Any]:
        """只接受已绑定的人审 artifact；可从 barrier/window resume 无损续训。"""

        self.require_config(cfg)
        self._require_hash(approval_artifact_hash, label="approval_artifact_hash")
        self._require_hash(migration_manifest_hash, label="migration_manifest_hash")
        annual_path = self._checkpoint.annual_checkpoint_path(cfg)
        if annual_path.is_file():
            annual = self._checkpoint.load_annual_checkpoint(cfg)
            if annual.get("approval_artifact_hash") != approval_artifact_hash:
                raise V3TrainingError("annual checkpoint approval identity 漂移")
            return annual

        state = self._checkpoint.load_training_resume(cfg)
        if state is None:
            state = self._initial_state(
                cfg,
                prompt=initial_prompt_state,
                approval_artifact_hash=approval_artifact_hash,
                migration_manifest_hash=migration_manifest_hash,
            )
            self._checkpoint.save_training_resume(cfg, state)
        self._validate_state(
            cfg,
            state,
            approval_artifact_hash=approval_artifact_hash,
            migration_manifest_hash=migration_manifest_hash,
        )

        while state["phase"] != "complete":
            if state["phase"] == "train":
                self._run_phase(cfg, state, phase="train")
                state["phase"] = "validation"
                state["next_window_index"] = 0
                state["current_window_id"] = None
                state["current_stage"] = None
                state["current_stage_artifacts"] = []
                self._checkpoint.save_training_resume(cfg, state)
                continue
            if state["phase"] == "validation":
                self._run_phase(cfg, state, phase="validation")
                stop = self._finish_epoch(cfg, state)
                if stop:
                    break
                continue
            raise V3TrainingError(f"非法 training phase: {state['phase']}")

        if state["status"] == "EARLY_STOPPED_ANNUAL_READY":
            annual_state = self._annual_state(cfg, state)
            self._checkpoint.finalize_annual_checkpoint(cfg, annual_state)
            return self._checkpoint.load_annual_checkpoint(cfg)
        return dict(state)

    def _run_phase(
        self,
        cfg: V3ProjectConfig,
        state: dict[str, Any],
        *,
        phase: str,
    ) -> None:
        self.require_config(cfg)
        windows = self._planner.for_phase(
            cfg,
            phase,
            include_skipped=False,
        )
        cursor = int(state["next_window_index"])
        trace_key = (
            "current_train_traces"
            if phase == "train"
            else "current_validation_traces"
        )
        if len(state[trace_key]) != cursor:
            raise V3TrainingError(
                f"{phase} trace 数与 cursor 不一致: "
                f"{len(state[trace_key])} != {cursor}"
            )
        current = self._checkpoint.prompt_state(
            cfg,
            state["candidate_prompt_state"],
        )
        for position in range(cursor, len(windows)):
            window = windows[position]
            window_id = window.window_id
            public_input = self._data.public_input(cfg, window)
            if public_input.window != window:
                raise V3TrainingError("DataProvider 返回的 window 合同漂移")
            evidence = tuple(self._data.evidence_table(cfg, public_input))
            snapshot = dict(
                self._data.pit_market_snapshot(
                    cfg,
                    public_input,
                    evidence,
                )
            )
            state.update(
                {
                    "current_window_id": window_id,
                    "current_stage": "window",
                    "current_stage_artifacts": [],
                    "active_window_start_prompt_state": current.to_dict(),
                    "pending_window_end_prompt_state": None,
                }
            )
            self._checkpoint.save_training_resume(cfg, state)

            def progress(
                stage: str,
                payload: Mapping[str, Any],
                _window_id: str = window_id,
            ) -> None:
                reference = self._checkpoint.save_stage_snapshot(
                    cfg,
                    epoch=int(state["epoch"]),
                    phase=phase,
                    window_id=_window_id,
                    stage=stage,
                    payload=payload,
                )
                references = {
                    str(item["stage"]): dict(item)
                    for item in state["current_stage_artifacts"]
                }
                existing = references.get(stage)
                if existing is not None and existing != reference:
                    raise V3TrainingError("同 stage resume reference 漂移")
                references[stage] = reference
                state["current_stage_artifacts"] = [
                    references[key] for key in sorted(references)
                ]
                state["current_stage"] = stage
                stage_payload = payload.get("stage_payload")
                if stage == "optimizer_step" and isinstance(
                    stage_payload,
                    Mapping,
                ):
                    pending = stage_payload.get("prompt_state")
                    if not isinstance(pending, Mapping):
                        raise V3TrainingError(
                            "optimizer_step resume 缺 end Prompt state"
                        )
                    state["pending_window_end_prompt_state"] = dict(pending)
                self._checkpoint.save_training_resume(cfg, state)

            trace, next_state = self._executor.execute(
                cfg,
                run_identity=self._checkpoint.identity_hash,
                prompt_state=current,
                public_input=public_input,
                evidence_table=evidence,
                pit_market_snapshot=snapshot,
                teacher_loader=self._data.teacher_pack,
                embedder=self._embedder,
                progress_callback=progress,
            )
            pending = state.get("pending_window_end_prompt_state")
            if phase == "train":
                if not isinstance(pending, Mapping):
                    raise V3TrainingError("train window 缺 optimizer_step resume")
                pending_state = self._checkpoint.prompt_state(cfg, pending)
                if pending_state.context_hash != next_state.context_hash:
                    raise V3TrainingError("optimizer_step/end Prompt hash 不一致")
            elif next_state.context_hash != current.context_hash:
                raise V3TrainingError("validation window 修改 Prompt")

            trace_reference = self._checkpoint.save_window_trace(
                cfg,
                epoch=int(state["epoch"]),
                phase=phase,
                window_id=window_id,
                trace=trace.to_dict(),
            )
            summary = self._trace_summary(cfg, trace, trace_reference)
            if self._business is not None:
                business = self._business.evaluate(
                    cfg,
                    trace=trace,
                    teacher_pack=self._data.teacher_pack(cfg, window),
                )
                summary["business_score"] = business.to_dict()
            state[trace_key].append(summary)
            state["stage_artifact_history"].append(
                {
                    "epoch": int(state["epoch"]),
                    "phase": phase,
                    "window_id": window_id,
                    "stages": list(state["current_stage_artifacts"]),
                    "trace": trace_reference,
                }
            )
            if phase == "train":
                patch_rows = self._patch_rows(cfg, trace, int(state["epoch"]))
                state["candidate_prompt_patch_history"].extend(patch_rows)
                state["attempted_prompt_patch_history"].extend(patch_rows)
            else:
                state["validation_diagnostic_history"].append(
                    {
                        "epoch": int(state["epoch"]),
                        "window_id": window_id,
                        "trace_hash": trace.trace_hash,
                        "backward_output_hashes": [
                            item.output_hash for item in trace.backward_outputs
                        ],
                        "rule_fusion_output_hashes": [
                            item.output_hash
                            for item in trace.rule_fusion_outputs
                        ],
                    }
                )
            state["candidate_prompt_state"] = next_state.to_dict()
            state["next_window_index"] = position + 1
            state["current_stage"] = "window_committed"
            state["active_window_start_prompt_state"] = None
            state["pending_window_end_prompt_state"] = None
            self._checkpoint.save_training_resume(cfg, state)
            current = next_state

    def _finish_epoch(
        self,
        cfg: V3ProjectConfig,
        state: dict[str, Any],
    ) -> bool:
        self.require_config(cfg)
        validation = list(state["current_validation_traces"])
        expected = len(
            self._planner.for_phase(
                cfg,
                "validation",
                include_skipped=False,
            )
        )
        if len(validation) != expected or expected < 1:
            raise V3TrainingError("validation window 未完整闭合")
        score = float(fmean(float(item["total_loss"]) for item in validation))
        if not math.isfinite(score):
            raise V3TrainingError("validation score 非有限")
        prior_best = state["best_validation_score"]
        accepted = prior_best is None or score < float(prior_best)
        candidate = self._checkpoint.prompt_state(
            cfg,
            state["candidate_prompt_state"],
        )
        epoch = int(state["epoch"])
        verdict = "ACCEPTED" if accepted else "REJECTED"
        candidate_state = {
            "epoch": epoch,
            "verdict": verdict,
            "validation_score": score,
            "prompt_state": candidate.to_dict(),
            "train_traces": list(state["current_train_traces"]),
            "validation_traces": validation,
            "prompt_patch_history": list(
                state["candidate_prompt_patch_history"]
            ),
        }
        self._checkpoint.save_epoch_candidate(
            cfg,
            epoch=epoch,
            state=candidate_state,
        )
        if accepted:
            state["best_prompt_state"] = candidate.to_dict()
            state["best_validation_score"] = score
            state["best_epoch"] = epoch
            state["best_prompt_patch_history"] = list(
                state["candidate_prompt_patch_history"]
            )
            state["patience"] = 0
            self._checkpoint.save_best_checkpoint(cfg, candidate_state)
        else:
            state["patience"] = int(state["patience"]) + 1
        state["history"].append(
            {
                "epoch": epoch,
                "verdict": verdict,
                "validation_score": score,
                "prior_best_validation_score": prior_best,
                "patience_after": int(state["patience"]),
                "train": self._aggregate_traces(
                    cfg,
                    state["current_train_traces"],
                ),
                "validation": self._aggregate_traces(cfg, validation),
            }
        )
        state["candidate_prompt_state"] = dict(state["best_prompt_state"])
        state["candidate_prompt_patch_history"] = list(
            state["best_prompt_patch_history"]
        )
        patience_limit = int(cfg.get(cfg, "training.early_stopping.patience"))
        max_epochs = int(cfg.get(cfg, "training.max_epochs"))
        if int(state["patience"]) >= patience_limit:
            state["status"] = "EARLY_STOPPED_ANNUAL_READY"
            state["phase"] = "complete"
            state["stop_reason"] = "validation_patience_exhausted"
            self._checkpoint.save_training_resume(cfg, state)
            return True
        if epoch >= max_epochs:
            state["status"] = str(
                cfg.get(cfg, "training.early_stopping.max_epoch_action")
            )
            state["phase"] = "complete"
            state["stop_reason"] = "max_epochs_reached_without_patience_stop"
            self._checkpoint.save_training_resume(cfg, state)
            return True
        state.update(
            {
                "epoch": epoch + 1,
                "phase": "train",
                "next_window_index": 0,
                "current_window_id": None,
                "current_stage": None,
                "current_stage_artifacts": [],
                "active_window_start_prompt_state": None,
                "pending_window_end_prompt_state": None,
                "current_train_traces": [],
                "current_validation_traces": [],
            }
        )
        self._checkpoint.save_training_resume(cfg, state)
        return False

    def _initial_state(
        self,
        cfg: V3ProjectConfig,
        *,
        prompt: V3PromptState,
        approval_artifact_hash: str,
        migration_manifest_hash: str,
    ) -> dict[str, Any]:
        self.require_config(cfg)
        return {
            "schema_version": "agent_prompt_network_training_state.v3",
            "status": "V3_FORMAL_TRAINING_IN_PROGRESS",
            "approval_artifact_hash": approval_artifact_hash,
            "migration_manifest_hash": migration_manifest_hash,
            "epoch": 1,
            "phase": "train",
            "next_window_index": 0,
            "current_window_id": None,
            "current_stage": None,
            "current_stage_artifacts": [],
            "active_window_start_prompt_state": None,
            "pending_window_end_prompt_state": None,
            "candidate_prompt_state": prompt.to_dict(),
            "best_prompt_state": prompt.to_dict(),
            "best_validation_score": None,
            "best_epoch": None,
            "patience": 0,
            "current_train_traces": [],
            "current_validation_traces": [],
            "candidate_prompt_patch_history": [],
            "best_prompt_patch_history": [],
            "attempted_prompt_patch_history": [],
            "validation_diagnostic_history": [],
            "stage_artifact_history": [],
            "history": [],
            "stop_reason": None,
        }

    def _validate_state(
        self,
        cfg: V3ProjectConfig,
        state: Mapping[str, Any],
        *,
        approval_artifact_hash: str,
        migration_manifest_hash: str,
    ) -> None:
        self.require_config(cfg)
        expected = set(
            self._initial_state(
                cfg,
                prompt=self._checkpoint.prompt_state(
                    cfg,
                    state["candidate_prompt_state"],
                ),
                approval_artifact_hash=approval_artifact_hash,
                migration_manifest_hash=migration_manifest_hash,
            )
        )
        if set(state) != expected:
            raise V3TrainingError("training resume 字段漂移")
        if (
            state["schema_version"]
            != "agent_prompt_network_training_state.v3"
        ):
            raise V3TrainingError("training resume schema 漂移")
        if state["approval_artifact_hash"] != approval_artifact_hash:
            raise V3TrainingError("training resume approval identity 漂移")
        if state["migration_manifest_hash"] != migration_manifest_hash:
            raise V3TrainingError("training resume migration identity 漂移")
        if state["phase"] not in {"train", "validation", "complete"}:
            raise V3TrainingError("training resume phase 非法")
        self._checkpoint.prompt_state(cfg, state["candidate_prompt_state"])
        self._checkpoint.prompt_state(cfg, state["best_prompt_state"])

    def _trace_summary(
        self,
        cfg: V3ProjectConfig,
        trace: V3WindowTrace,
        reference: Mapping[str, Any],
    ) -> dict[str, Any]:
        self.require_config(cfg)
        if trace.rich_loss is None:
            raise V3TrainingError("window trace 缺 RichLoss")
        return {
            "window_id": trace.window.window_id,
            "phase": trace.window.phase,
            "prompt_start_hash": trace.prompt_start_hash,
            "prompt_end_hash": trace.prompt_end_hash,
            "trace_hash": trace.trace_hash,
            "trace_reference": dict(reference),
            "component_losses": dict(trace.rich_loss.component_losses),
            "total_loss": float(trace.rich_loss.total_loss),
            "model_call_count": int(trace.model_call_count),
            "applied_patch_count": int(trace.applied_patch_count),
            "barrier_concurrency": list(trace.barrier_concurrency),
            "beta_marginal_improvement_mean": float(
                fmean(
                    item.beta_marginal_improvement
                    for item in trace.rich_loss.reaction_atoms
                )
            ),
            "beta_responsibility_entropy": float(
                trace.rich_loss.diversity["beta_responsibility_entropy"]
            ),
        }

    def _patch_rows(
        self,
        cfg: V3ProjectConfig,
        trace: V3WindowTrace,
        epoch: int,
    ) -> list[dict[str, Any]]:
        self.require_config(cfg)
        applied = trace.applied_patch_count > 0
        fusion_by_id = {
            item.node_id: item for item in trace.rule_fusion_outputs
        }
        return [
            {
                "epoch": int(epoch),
                "window_id": trace.window.window_id,
                "node_id": output.node_id,
                "node_kind": output.node_kind,
                "applied": applied,
                "prompt_patch": output.prompt_patch.to_dict(),
                "gradient_packets": [
                    item.to_dict() for item in output.gradient_packets
                ],
                "rule_fusion": (
                    fusion_by_id[output.node_id].to_dict()
                    if output.node_id in fusion_by_id
                    else None
                ),
                "prefusion_gate_report_hash": trace.prefusion_gate_report.get(
                    "report_hash"
                ),
                "postfusion_gate_report_hash": trace.rule_fusion_gate_report.get(
                    "report_hash"
                ),
                "output_hash": output.output_hash,
            }
            for output in trace.backward_outputs
        ]

    def _aggregate_traces(
        self,
        cfg: V3ProjectConfig,
        traces: Sequence[Mapping[str, Any]],
    ) -> dict[str, Any]:
        self.require_config(cfg)
        if not traces:
            raise V3TrainingError("epoch phase traces 不得为空")
        components = ("alpha", "reaction_residual", "diversity")
        result = {
            "window_count": len(traces),
            "mean_total_loss": float(
                fmean(float(item["total_loss"]) for item in traces)
            ),
            "mean_component_losses": {
                component: float(
                    fmean(
                        float(item["component_losses"][component])
                        for item in traces
                    )
                )
                for component in components
            },
            "model_call_count": sum(
                int(item["model_call_count"]) for item in traces
            ),
            "applied_patch_count": sum(
                int(item["applied_patch_count"]) for item in traces
            ),
        }
        if all(isinstance(item.get("business_score"), Mapping) for item in traces):
            business_fields = (
                "logic_reconstruction",
                "core_conflict",
                "data_coverage",
                "total",
            )
            result["mean_business_score"] = {
                field: float(
                    fmean(
                        float(item["business_score"][field])
                        for item in traces
                    )
                )
                for field in business_fields
            }
        return result

    def _annual_state(
        self,
        cfg: V3ProjectConfig,
        state: Mapping[str, Any],
    ) -> dict[str, Any]:
        self.require_config(cfg)
        if state["best_epoch"] is None or state["best_validation_score"] is None:
            raise V3TrainingError("annual 封版前缺 best checkpoint")
        best = self._checkpoint.load_best_checkpoint(cfg)
        if best is None:
            raise V3TrainingError("annual 封版前 best 文件不存在")
        prompt = self._checkpoint.prompt_state(cfg, best["prompt_state"])
        return {
            "approval_artifact_hash": state["approval_artifact_hash"],
            "migration_manifest_hash": state["migration_manifest_hash"],
            "best_epoch": int(state["best_epoch"]),
            "best_validation_score": float(state["best_validation_score"]),
            "patience": int(state["patience"]),
            "stop_reason": str(state["stop_reason"]),
            "prompt_state": prompt.to_dict(),
            "prompt_patch_history": list(state["best_prompt_patch_history"]),
            "attempted_prompt_patch_history": list(
                state["attempted_prompt_patch_history"]
            ),
            "validation_diagnostic_history": list(
                state["validation_diagnostic_history"]
            ),
            "stage_artifact_history": list(state["stage_artifact_history"]),
            "training_history": list(state["history"]),
            "window_manifest": window_manifest(cfg),
        }

    def _require_hash(self, value: str, *, label: str) -> None:
        if len(str(value)) != 64 or any(
            char not in "0123456789abcdef" for char in str(value)
        ):
            raise V3TrainingError(f"{label} 必须为小写 SHA256")
