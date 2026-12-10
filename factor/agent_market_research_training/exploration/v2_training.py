"""v2 epoch训练、validation早停、annual封版与2022冻结推理。"""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Mapping, Sequence
from pathlib import Path
from statistics import fmean
from typing import Any

from .v2_business import V2BusinessEvaluator
from .v2_checkpoint import V2CheckpointManager
from .v2_config import V2ConfigBound, V2ProjectConfig
from .v2_data import V2DataManager
from .v2_prompt import V2PromptCompiler
from .v2_qoder_runtime import V2QoderRuntimeError
from .v2_types import V2PromptState, V2WindowSpec, V2WindowTrace
from .v2_windows import V2WindowPlanner, window_manifest
from .v2_workflow import V2WorkflowRunner


class V2TrainingError(RuntimeError):
    """训练游标、early stopping、Prompt冻结或checkpoint合同失败。"""


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _hash_json(value: Any) -> str:
    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _atomic_json(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_bytes((json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8"))
    os.replace(temporary, path)


def _trace_summary(trace: V2WindowTrace) -> dict[str, Any]:
    if trace.rich_loss is None:
        raise V2TrainingError("已完成窗口缺 RichLossBundle")
    return {
        "window_id": trace.window.window_id,
        "phase": trace.window.phase,
        "target_month": trace.window.target_month,
        "trace_hash": trace.trace_hash,
        "prompt_start_hash": trace.prompt_start_hash,
        "prompt_end_hash": trace.prompt_end_hash,
        "rich_loss_payload_hash": trace.rich_loss.payload_hash,
        "component_losses": dict(trace.rich_loss.component_losses),
        "total_loss": float(trace.rich_loss.total_loss),
        "alpha_correlation_matrix": [list(row) for row in trace.rich_loss.alpha_correlation_matrix],
        "beta_correlation_matrix": [list(row) for row in trace.rich_loss.beta_correlation_matrix],
        "residual_count": len(trace.rich_loss.residual_items),
        "model_call_count": trace.model_call_count,
        "applied_patch_count": trace.applied_patch_count,
        "directions": [item.to_dict() for item in trace.directions],
    }


def _patch_rows(epoch: int, trace: V2WindowTrace) -> list[dict[str, Any]]:
    if trace.rich_loss is None:
        raise V2TrainingError("PromptPatch来源窗口缺 RichLossBundle")
    return [
        {
            "epoch": epoch,
            "window_id": trace.window.window_id,
            "node_id": item.node_id,
            "prompt_patch": item.proposed_prompt_patch,
            "direction_hash": item.output_hash,
            "rich_loss_payload_hash": trace.rich_loss.payload_hash,
        }
        for item in trace.directions
        if item.proposed_prompt_patch.strip() and not item.diagnostic_only
    ]


class V2TrainingEngine(V2ConfigBound):
    """每个epoch从current best开始，validation只诊断，三次拒绝后封版。"""

    def __init__(
        self,
        cfg: V2ProjectConfig,
        *,
        workflow: V2WorkflowRunner,
        data_manager: V2DataManager,
        prompt_compiler: V2PromptCompiler,
        checkpoint: V2CheckpointManager,
        business_evaluator: V2BusinessEvaluator,
        capacity_report: Mapping[str, Any],
        embedding_manifest: Mapping[str, Any],
    ) -> None:
        super().__init__(cfg)
        self._workflow = workflow
        self._data = data_manager
        self._prompts = prompt_compiler
        self._checkpoint = checkpoint
        self._business = business_evaluator
        self._capacity_report = dict(capacity_report)
        self._embedding_manifest = dict(embedding_manifest)

    def train(self, cfg: V2ProjectConfig) -> dict[str, Any]:
        self.require_config(cfg)
        annual_path = self._checkpoint.annual_checkpoint_path(cfg)
        if annual_path.is_file():
            return {
                "status": "ANNUAL_ACCEPTED",
                "resumed": True,
                "annual_checkpoint": str(annual_path),
                "state": self._checkpoint.load_annual_checkpoint(cfg),
            }
        state = self._checkpoint.load_training_resume(cfg)
        if state is None:
            state = self._initial_state(cfg)
            self._checkpoint.save_training_resume(cfg, state)
        elif "activation_recovery_history" not in state:
            state["activation_recovery_history"] = []
            self._checkpoint.save_training_resume(cfg, state)
        self._validate_resume(cfg, state)
        if state["phase"] == "complete":
            return {
                "status": str(state["status"]),
                "best_epoch": state["best_epoch"],
                "best_validation_score": state["best_validation_score"],
                "epochs_completed": int(state["epoch"]),
            }
        planner = V2WindowPlanner(cfg)
        train_windows = planner.for_phase(cfg, "train", include_skipped=False)
        validation_windows = planner.for_phase(cfg, "validation", include_skipped=False)
        max_epochs = int(cfg.get("training.max_epochs"))
        patience_limit = int(cfg.get("training.early_stopping.patience"))

        while int(state["epoch"]) <= max_epochs:
            epoch = int(state["epoch"])
            candidate = self._checkpoint.prompt_state(cfg, state["candidate_prompt_state"])
            if state["phase"] == "train":
                candidate = self._run_phase(
                    cfg,
                    epoch=epoch,
                    windows=train_windows,
                    phase="train",
                    cursor=int(state["next_window_index"]),
                    prompt_state=candidate,
                    state=state,
                )
                state["candidate_prompt_state"] = candidate.to_dict()
                state["phase"] = "validation"
                state["next_window_index"] = 0
                self._checkpoint.save_training_resume(cfg, state)

            if state["phase"] != "validation":
                raise V2TrainingError(f"未知训练phase: {state['phase']!r}")
            candidate = self._run_phase(
                cfg,
                epoch=epoch,
                windows=validation_windows,
                phase="validation",
                cursor=int(state["next_window_index"]),
                prompt_state=candidate,
                state=state,
            )
            if candidate.context_hash != str(state["candidate_prompt_state"]["context_hash"]):
                raise V2TrainingError("validation改变了候选Prompt")
            validation_rows = list(state["current_validation_traces"])
            if len(validation_rows) != len(validation_windows):
                raise V2TrainingError("validation窗口数量不闭合")
            score = fmean(float(item["total_loss"]) for item in validation_rows)
            best_score = state["best_validation_score"]
            accepted = best_score is None or score < float(best_score)
            candidate_checkpoint = self._candidate_checkpoint_state(
                cfg,
                state=state,
                candidate=candidate,
                validation_score=score,
                accepted=accepted,
            )
            self._checkpoint.save_epoch_candidate(cfg, epoch, candidate_checkpoint)
            if accepted:
                state["best_prompt_state"] = candidate.to_dict()
                state["best_prompt_patch_history"] = list(state["prompt_patch_history"])
                state["best_validation_score"] = score
                state["best_epoch"] = epoch
                state["patience"] = 0
                verdict = "ACCEPTED"
                self._checkpoint.save_best_checkpoint(cfg, candidate_checkpoint)
            else:
                state["patience"] = int(state["patience"]) + 1
                verdict = "REJECTED"
            state["history"].append(
                {
                    "epoch": epoch,
                    "validation_score": score,
                    "verdict": verdict,
                    "patience_after": int(state["patience"]),
                    "candidate_prompt_hash": candidate.context_hash,
                    "best_prompt_hash": state["best_prompt_state"]["context_hash"],
                    "candidate_patch_history_hash": _hash_json(state["prompt_patch_history"]),
                    "train_traces": list(state["current_train_traces"]),
                    "validation_traces": validation_rows,
                }
            )
            converged = int(state["patience"]) >= patience_limit
            if converged:
                annual_state = self._annual_checkpoint_state(
                    cfg,
                    state=state,
                    stop_reason="patience_converged",
                )
                path = self._checkpoint.finalize_annual_checkpoint(cfg, annual_state)
                return {
                    "status": "ANNUAL_ACCEPTED",
                    "resumed": False,
                    "annual_checkpoint": str(path),
                    "best_epoch": state["best_epoch"],
                    "best_validation_score": state["best_validation_score"],
                    "epochs_completed": epoch,
                }
            if epoch >= max_epochs:
                state["status"] = str(cfg.get("training.early_stopping.max_epoch_action"))
                state["phase"] = "complete"
                self._checkpoint.save_training_resume(cfg, state)
                return {
                    "status": state["status"],
                    "best_epoch": state["best_epoch"],
                    "best_validation_score": state["best_validation_score"],
                    "epochs_completed": epoch,
                }
            state["epoch"] = epoch + 1
            state["phase"] = "train"
            state["next_window_index"] = 0
            state["candidate_prompt_state"] = dict(state["best_prompt_state"])
            state["prompt_patch_history"] = list(state["best_prompt_patch_history"])
            state["current_train_traces"] = []
            state["current_validation_traces"] = []
            state["status"] = "RUNNING"
            self._checkpoint.save_training_resume(cfg, state)
        raise V2TrainingError("训练循环越过max_epochs")

    def _run_phase(
        self,
        cfg: V2ProjectConfig,
        *,
        epoch: int,
        windows: Sequence[V2WindowSpec],
        phase: str,
        cursor: int,
        prompt_state: V2PromptState,
        state: dict[str, Any],
    ) -> V2PromptState:
        self.require_config(cfg)
        if not 0 <= cursor <= len(windows):
            raise V2TrainingError(f"{phase} cursor越界")
        trace_key = "current_train_traces" if phase == "train" else "current_validation_traces"
        if len(state[trace_key]) != cursor:
            raise V2TrainingError(f"{phase} resume trace数量与cursor不一致")
        current = prompt_state
        for position in range(cursor, len(windows)):
            window = windows[position]
            while True:
                try:
                    trace, next_state = self._workflow.execute_window(
                        cfg,
                        epoch=epoch,
                        window=window,
                        prompt_state=current,
                    )
                    break
                except V2QoderRuntimeError:
                    if phase != "train":
                        raise
                    recovery = self._recover_exhausted_forward_activations(
                        cfg,
                        epoch=epoch,
                        window=window,
                        prompt_state=current,
                        state=state,
                    )
                    if recovery is None:
                        raise
                    current = self._checkpoint.prompt_state(
                        cfg,
                        state["candidate_prompt_state"],
                    )
            summary = _trace_summary(trace)
            if phase == "validation":
                if next_state.context_hash != current.context_hash:
                    raise V2TrainingError("validation Prompt hash发生变化")
                teacher = self._data.teacher_pack(cfg, window)
                card = self._business.evaluate(
                    cfg,
                    semantic_outputs=trace.semantic_outputs,
                    generation_outputs=trace.generation_outputs,
                    teacher_pack=teacher,
                )
                summary["business_score"] = card.to_dict()
                _atomic_json(
                    self._checkpoint.root
                    / "epochs"
                    / f"epoch_{epoch:03d}"
                    / phase
                    / window.window_id
                    / "business_score.json",
                    card.to_dict(),
                )
            else:
                patch_rows = _patch_rows(epoch, trace)
                state["prompt_patch_history"].extend(patch_rows)
                state["attempted_prompt_patch_history"].extend(patch_rows)
            state[trace_key].append(summary)
            state["candidate_prompt_state"] = next_state.to_dict()
            state["next_window_index"] = position + 1
            self._checkpoint.save_training_resume(cfg, state)
            current = next_state
        return current

    def _initial_state(self, cfg: V2ProjectConfig) -> dict[str, Any]:
        self.require_config(cfg)
        initial = self._prompts.initialize(cfg)
        return {
            "schema_version": "agent_workflow_training_state.v2.1",
            "status": "RUNNING",
            "epoch": 1,
            "phase": "train",
            "next_window_index": 0,
            "candidate_prompt_state": initial.to_dict(),
            "best_prompt_state": initial.to_dict(),
            "best_validation_score": None,
            "best_epoch": None,
            "patience": 0,
            "current_train_traces": [],
            "current_validation_traces": [],
            "prompt_patch_history": [],
            "best_prompt_patch_history": [],
            "attempted_prompt_patch_history": [],
            "activation_recovery_history": [],
            "compatibility_migration": None,
            "history": [],
        }

    def _validate_resume(
        self,
        cfg: V2ProjectConfig,
        state: Mapping[str, Any],
    ) -> None:
        self.require_config(cfg)
        required = {
            "schema_version",
            "status",
            "epoch",
            "phase",
            "next_window_index",
            "candidate_prompt_state",
            "best_prompt_state",
            "best_validation_score",
            "best_epoch",
            "patience",
            "current_train_traces",
            "current_validation_traces",
            "prompt_patch_history",
            "best_prompt_patch_history",
            "attempted_prompt_patch_history",
            "activation_recovery_history",
            "compatibility_migration",
            "history",
        }
        if set(state) != required:
            raise V2TrainingError("training resume字段漂移")
        if state["schema_version"] != "agent_workflow_training_state.v2.1":
            raise V2TrainingError("training resume schema漂移")
        if state["phase"] not in {"train", "validation", "complete"}:
            raise V2TrainingError("training resume phase非法")
        self._checkpoint.prompt_state(cfg, state["candidate_prompt_state"])
        self._checkpoint.prompt_state(cfg, state["best_prompt_state"])

    def _recover_exhausted_forward_activations(
        self,
        cfg: V2ProjectConfig,
        *,
        epoch: int,
        window: V2WindowSpec,
        prompt_state: V2PromptState,
        state: dict[str, Any],
    ) -> dict[str, Any] | None:
        """对合同预算失稳的训练 Forward 节点执行单规则回溯。"""

        self.require_config(cfg)
        window_root = (
            self._checkpoint.root
            / "epochs"
            / f"epoch_{epoch:03d}"
            / window.phase
            / window.window_id
        )
        max_attempts = int(cfg.get("models.runtime.max_attempts"))
        exhausted: list[dict[str, Any]] = []
        for stage in ("semantic", "generation"):
            call_root = window_root / "calls" / stage
            if not call_root.is_dir():
                continue
            for path in sorted(call_root.glob("*.json")):
                try:
                    ledger = json.loads(path.read_text(encoding="utf-8"))
                except json.JSONDecodeError as exc:
                    raise V2TrainingError(f"恢复前 attempt ledger 非法: {path}") from exc
                if not isinstance(ledger, dict):
                    raise V2TrainingError(f"恢复前 attempt ledger 顶层非法: {path}")
                unsigned = {key: value for key, value in ledger.items() if key != "ledger_hash"}
                ledger_hash = str(ledger.get("ledger_hash") or "")
                if ledger_hash != _hash_json(unsigned):
                    raise V2TrainingError(f"恢复前 attempt ledger hash失败: {path}")
                attempts = ledger.get("attempts")
                if not isinstance(attempts, list):
                    raise V2TrainingError(f"恢复前 attempt ledger attempts非法: {path}")
                if ledger.get("successful_invocation") is not None or len(attempts) < max_attempts:
                    continue
                statuses = [str(item.get("status") or "") for item in attempts]
                allowed = {"contract_error", "timeout"}
                contract_errors = statuses.count("contract_error")
                censored_timeouts = statuses.count("timeout")
                observable_attempts = len(attempts) - censored_timeouts
                if (
                    len(attempts) != max_attempts
                    or not set(statuses).issubset(allowed)
                    or observable_attempts <= 0
                    or contract_errors * 4 < observable_attempts * 3
                ):
                    return None
                exhausted.append(
                    {
                        "stage": stage,
                        "node_id": path.stem,
                        "path": path,
                        "ledger": ledger,
                        "ledger_hash": ledger_hash,
                        "attempt_count": len(attempts),
                        "status_counts": {
                            status: statuses.count(status) for status in sorted(set(statuses))
                        },
                        "observable_attempt_count": observable_attempts,
                        "censored_timeout_count": censored_timeouts,
                        "contract_error_ratio_observed": (
                            contract_errors / observable_attempts
                        ),
                    }
                )
        if not exhausted:
            return None
        stages = {str(item["stage"]) for item in exhausted}
        if len(stages) != 1:
            return None
        node_ids = tuple(sorted(str(item["node_id"]) for item in exhausted))
        if len(set(node_ids)) != len(node_ids):
            raise V2TrainingError("同一恢复批次 node_id 重复")
        by_id = prompt_state.by_id()
        if any(node_id not in by_id or not by_id[node_id].learned_rules for node_id in node_ids):
            return None

        recovered_state, removed_rules = self._prompts.rollback_last_rules(
            cfg,
            prompt_state,
            node_ids,
        )
        active_history = list(state["prompt_patch_history"])
        removed_rows: dict[str, dict[str, Any]] = {}
        for node_id in node_ids:
            removed_rule = removed_rules[node_id]
            for index in range(len(active_history) - 1, -1, -1):
                row = active_history[index]
                if row.get("node_id") == node_id and row.get("prompt_patch") == removed_rule:
                    removed_rows[node_id] = dict(active_history.pop(index))
                    break
            else:
                raise V2TrainingError(f"恢复节点 {node_id} 找不到来源 PromptPatch")

        archive_rows: list[dict[str, Any]] = []
        for item in exhausted:
            path = item["path"]
            archive_path = (
                window_root
                / "calls"
                / "recovery"
                / "superseded"
                / str(item["stage"])
                / f"{item['node_id']}.{item['ledger_hash']}.json"
            )
            archive_path.parent.mkdir(parents=True, exist_ok=True)
            if archive_path.exists():
                if archive_path.read_bytes() != path.read_bytes():
                    raise V2TrainingError(f"恢复归档路径冲突: {archive_path}")
                path.unlink()
            else:
                os.replace(path, archive_path)
            archive_rows.append(
                {
                    "stage": item["stage"],
                    "node_id": item["node_id"],
                    "ledger_hash": item["ledger_hash"],
                    "attempt_count": item["attempt_count"],
                    "status_counts": item["status_counts"],
                    "observable_attempt_count": item["observable_attempt_count"],
                    "censored_timeout_count": item["censored_timeout_count"],
                    "contract_error_ratio_observed": item[
                        "contract_error_ratio_observed"
                    ],
                    "archive_path": str(archive_path.relative_to(self._checkpoint.root)),
                    "removed_rule": removed_rules[str(item["node_id"])],
                    "source_patch": removed_rows[str(item["node_id"])],
                    "prompt_hash_before": by_id[str(item["node_id"])].prompt_hash,
                    "prompt_hash_after": recovered_state.by_id()[str(item["node_id"])].prompt_hash,
                }
            )

        recovery_core = {
            "schema_version": "prompt_activation_recovery.v1",
            "epoch": epoch,
            "phase": window.phase,
            "window_id": window.window_id,
            "reason": "forward_contract_budget_exhausted",
            "policy": "rollback_one_unvalidated_rule_per_failed_node",
            "context_hash_before": prompt_state.context_hash,
            "context_hash_after": recovered_state.context_hash,
            "nodes": archive_rows,
        }
        recovery = {**recovery_core, "recovery_hash": _hash_json(recovery_core)}
        history = list(state["activation_recovery_history"])
        history.append(recovery)
        state["candidate_prompt_state"] = recovered_state.to_dict()
        state["prompt_patch_history"] = active_history
        state["activation_recovery_history"] = history
        _atomic_json(
            window_root
            / "calls"
            / "recovery"
            / f"recovery_{len(history):03d}.json",
            recovery,
        )
        self._checkpoint.save_training_resume(cfg, state)
        return recovery

    def _candidate_checkpoint_state(
        self,
        cfg: V2ProjectConfig,
        *,
        state: Mapping[str, Any],
        candidate: V2PromptState,
        validation_score: float,
        accepted: bool,
    ) -> dict[str, Any]:
        self.require_config(cfg)
        return {
            "epoch": int(state["epoch"]),
            "verdict": "ACCEPTED" if accepted else "REJECTED",
            "validation_score": float(validation_score),
            "prompt_state": candidate.to_dict(),
            "train_traces": list(state["current_train_traces"]),
            "validation_traces": list(state["current_validation_traces"]),
            "prompt_patch_history": list(state["prompt_patch_history"]),
            "activation_recovery_history": list(state["activation_recovery_history"]),
            "compatibility_migration": state["compatibility_migration"],
        }

    def _annual_checkpoint_state(
        self,
        cfg: V2ProjectConfig,
        *,
        state: Mapping[str, Any],
        stop_reason: str,
    ) -> dict[str, Any]:
        self.require_config(cfg)
        best = self._checkpoint.load_best_checkpoint(cfg)
        if best is None:
            raise V2TrainingError("annual封版前缺best checkpoint")
        prompt_state = self._checkpoint.prompt_state(cfg, best["prompt_state"])
        rendered = {node.node_id: self._prompts.render(cfg, prompt_state, node.node_id) for node in prompt_state.nodes}
        initial = self._prompts.initialize(cfg)
        generation_initial = [item.prompt_hash for item in initial.nodes if item.node_kind == "generation"]
        if len(set(generation_initial)) != 1:
            raise V2TrainingError("annual封版时生成头初始同构证明失败")
        return {
            "status": "ANNUAL_ACCEPTED",
            "annual_role": str(cfg.get("checkpoint.annual_role")),
            "serving_year": int(cfg.get("checkpoint.serving_year")),
            "stop_reason": stop_reason,
            "best_epoch": int(state["best_epoch"]),
            "best_validation_score": float(state["best_validation_score"]),
            "patience": int(state["patience"]),
            "prompt_state": prompt_state.to_dict(),
            "rendered_system_prompts": rendered,
            "semantic_operator_cores": {
                item.node_id: item.operator_id for item in initial.nodes if item.node_kind == "semantic"
            },
            "generation_initial_prompt_hash": generation_initial[0],
            "prompt_patch_history": list(state["best_prompt_patch_history"]),
            "attempted_prompt_patch_history": list(state["attempted_prompt_patch_history"]),
            "activation_recovery_history": list(state["activation_recovery_history"]),
            "compatibility_migration": state["compatibility_migration"],
            "training_history": list(state["history"]),
            "window_manifest": window_manifest(cfg),
            "embedding_capacity_report": self._capacity_report,
            "embedding_manifest": self._embedding_manifest,
        }


class V2InferenceEngine(V2ConfigBound):
    """annual accepted Prompt完全冻结，逐月执行2022无Backward推理。"""

    def __init__(
        self,
        cfg: V2ProjectConfig,
        *,
        workflow: V2WorkflowRunner,
        data_manager: V2DataManager,
        checkpoint: V2CheckpointManager,
        business_evaluator: V2BusinessEvaluator,
    ) -> None:
        super().__init__(cfg)
        self._workflow = workflow
        self._data = data_manager
        self._checkpoint = checkpoint
        self._business = business_evaluator

    def infer_2022(self, cfg: V2ProjectConfig) -> dict[str, Any]:
        self.require_config(cfg)
        annual = self._checkpoint.load_annual_checkpoint(cfg)
        prompt = self._checkpoint.prompt_state(cfg, annual["prompt_state"])
        state = self._checkpoint.load_inference_resume(cfg)
        if state is None:
            state = {
                "schema_version": "agent_workflow_inference_state.v2.1",
                "status": "RUNNING",
                "annual_checkpoint_hash": _hash_json(annual),
                "prompt_context_hash": prompt.context_hash,
                "next_window_index": 0,
                "monthly_traces": [],
            }
            self._checkpoint.save_inference_resume(cfg, state)
        self._validate_inference_resume(cfg, state, annual, prompt)
        windows = V2WindowPlanner(cfg).for_phase(cfg, "inference", include_skipped=False)
        cursor = int(state["next_window_index"])
        if len(state["monthly_traces"]) != cursor:
            raise V2TrainingError("inference resume trace数量与cursor不一致")
        for position in range(cursor, len(windows)):
            window = windows[position]
            trace, end_prompt = self._workflow.execute_window(
                cfg,
                epoch=int(annual["best_epoch"]),
                window=window,
                prompt_state=prompt,
            )
            if (
                end_prompt.context_hash != prompt.context_hash
                or trace.prompt_start_hash != prompt.context_hash
                or trace.prompt_end_hash != prompt.context_hash
                or trace.directions
                or trace.applied_patch_count
            ):
                raise V2TrainingError("2022推理违反Prompt冻结或Backward禁用")
            teacher = self._data.teacher_pack(cfg, window)
            card = self._business.evaluate(
                cfg,
                semantic_outputs=trace.semantic_outputs,
                generation_outputs=trace.generation_outputs,
                teacher_pack=teacher,
            )
            public = self._data.compile_public_input(cfg, window)
            summary = _trace_summary(trace)
            summary.update(
                {
                    "teacher_report_count": len(teacher.reports),
                    "input_record_counts": {key: len(values) for key, values in public.channels.items()},
                    "input_token_counts": dict(public.channel_estimated_tokens),
                    "truncated_record_counts": {
                        key: sum(item.truncated for item in values) for key, values in public.channels.items()
                    },
                    "coverage_gaps": list(public.coverage_gaps),
                    "business_score": card.to_dict(),
                }
            )
            window_root = (
                self._checkpoint.root
                / "epochs"
                / f"epoch_{int(annual['best_epoch']):03d}"
                / "inference"
                / window.window_id
            )
            _atomic_json(window_root / "business_score.json", card.to_dict())
            state["monthly_traces"].append(summary)
            state["next_window_index"] = position + 1
            self._checkpoint.save_inference_resume(cfg, state)
        state["status"] = "INFERENCE_COMPLETE"
        state["prompt_context_hash"] = prompt.context_hash
        self._checkpoint.save_inference_resume(cfg, state)
        return dict(state)

    def _validate_inference_resume(
        self,
        cfg: V2ProjectConfig,
        state: Mapping[str, Any],
        annual: Mapping[str, Any],
        prompt: V2PromptState,
    ) -> None:
        self.require_config(cfg)
        expected = {
            "schema_version",
            "status",
            "annual_checkpoint_hash",
            "prompt_context_hash",
            "next_window_index",
            "monthly_traces",
        }
        if set(state) != expected:
            raise V2TrainingError("inference resume字段漂移")
        if state["schema_version"] != "agent_workflow_inference_state.v2.1":
            raise V2TrainingError("inference resume schema漂移")
        if state["annual_checkpoint_hash"] != _hash_json(annual):
            raise V2TrainingError("inference annual checkpoint漂移")
        if state["prompt_context_hash"] != prompt.context_hash:
            raise V2TrainingError("inference Prompt hash漂移")
