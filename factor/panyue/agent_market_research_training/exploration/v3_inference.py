"""v3 accepted annual Prompt 的 2022 sealed 月度推理与独立恢复。"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping
from statistics import fmean
from typing import Any

from .v3_business import V3BusinessEvaluator
from .v3_checkpoint import V3CheckpointManager
from .v3_config import V3ConfigBound, V3ProjectConfig
from .v3_loss import V3EmbeddingProvider
from .v3_training import V3TrainingDataProvider, V3WindowExecutor
from .v3_types import (
    V3PromptState,
    V3WindowTeacherPack,
    V3WindowTrace,
)
from .v3_windows import V3WindowPlanner


class V3InferenceError(RuntimeError):
    """annual checkpoint、Prompt 冻结、resume 或 2022 调用合同失败。"""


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


def _require_sha256(value: Any, *, label: str) -> str:
    rendered = str(value)
    if re.fullmatch(r"[0-9a-f]{64}", rendered) is None:
        raise V3InferenceError(f"{label} 必须为小写 SHA256")
    return rendered


class V3SealedInferenceRunner(V3ConfigBound):
    """按月运行 8→4→1；teacher 仅在 Forward 后解封且 Prompt 永不更新。"""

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
        self._business = business_evaluator or V3BusinessEvaluator(
            cfg,
            embedder=embedder,
        )
        self._planner = planner or V3WindowPlanner(cfg)

    def infer_2022(
        self,
        cfg: V3ProjectConfig,
        *,
        approval_artifact_hash: str,
        annual_checkpoint: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        self.require_config(cfg)
        approval_hash = _require_sha256(
            approval_artifact_hash,
            label="approval_artifact_hash",
        )
        annual = (
            dict(annual_checkpoint)
            if annual_checkpoint is not None
            else self._checkpoint.load_annual_checkpoint(cfg)
        )
        prompt = self._validate_annual(
            cfg,
            annual=annual,
            approval_artifact_hash=approval_hash,
        )
        annual_hash = _hash_json(annual)
        annual_file_hash = self._checkpoint.annual_checkpoint_file_hash(cfg)
        state = self._checkpoint.load_inference_resume(cfg)
        if state is None:
            state = self._initial_state(
                cfg,
                approval_artifact_hash=approval_hash,
                annual_hash=annual_hash,
                annual_file_hash=annual_file_hash,
                prompt=prompt,
            )
            self._checkpoint.save_inference_resume(cfg, state)
        self._validate_resume(
            cfg,
            state=state,
            approval_artifact_hash=approval_hash,
            annual_hash=annual_hash,
            annual_file_hash=annual_file_hash,
            prompt=prompt,
        )
        if state["status"] == "V3_2022_INFERENCE_COMPLETE":
            return dict(state)

        windows = self._planner.for_phase(
            cfg,
            "inference",
            include_skipped=False,
        )
        cursor = int(state["next_window_index"])
        if len(state["monthly_traces"]) != cursor:
            raise V3InferenceError("inference monthly trace 数与 cursor 不一致")
        for position in range(cursor, len(windows)):
            window = windows[position]
            public_input = self._data.public_input(cfg, window)
            if public_input.window != window:
                raise V3InferenceError("DataProvider inference window 合同漂移")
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
                    "current_window_id": window.window_id,
                    "current_stage": "window",
                    "current_stage_artifacts": [],
                }
            )
            self._checkpoint.save_inference_resume(cfg, state)

            teacher_holder: list[V3WindowTeacherPack] = []

            def teacher_loader(
                loaded_cfg: V3ProjectConfig,
                loaded_window: Any,
                _holder: list[V3WindowTeacherPack] = teacher_holder,
            ) -> V3WindowTeacherPack:
                if _holder:
                    raise V3InferenceError("同一 inference window 重复解封 teacher")
                teacher = self._data.teacher_pack(loaded_cfg, loaded_window)
                _holder.append(teacher)
                return teacher

            def progress(
                stage: str,
                payload: Mapping[str, Any],
                _window_id: str = window.window_id,
            ) -> None:
                reference = self._checkpoint.save_inference_stage_snapshot(
                    cfg,
                    window_id=_window_id,
                    stage=stage,
                    payload=payload,
                )
                by_stage = {
                    str(item["stage"]): dict(item)
                    for item in state["current_stage_artifacts"]
                }
                existing = by_stage.get(stage)
                if existing is not None and existing != reference:
                    raise V3InferenceError("同 stage inference reference 漂移")
                by_stage[stage] = reference
                state["current_stage_artifacts"] = [
                    by_stage[key] for key in sorted(by_stage)
                ]
                state["current_stage"] = stage
                self._checkpoint.save_inference_resume(cfg, state)

            trace, end_prompt = self._executor.execute(
                cfg,
                run_identity=self._checkpoint.identity_hash,
                prompt_state=prompt,
                public_input=public_input,
                evidence_table=evidence,
                pit_market_snapshot=snapshot,
                teacher_loader=teacher_loader,
                embedder=self._embedder,
                progress_callback=progress,
            )
            if len(teacher_holder) != 1:
                raise V3InferenceError("inference teacher 解封次数不为 1")
            teacher = teacher_holder[0]
            self._validate_trace(cfg, trace=trace, prompt=prompt, end_prompt=end_prompt)
            business = self._business.evaluate(
                cfg,
                trace=trace,
                teacher_pack=teacher,
            )
            trace_reference = self._checkpoint.save_inference_window_trace(
                cfg,
                window_id=window.window_id,
                trace=trace.to_dict(),
            )
            business_reference = (
                self._checkpoint.save_inference_evaluation_artifact(
                    cfg,
                    window_id=window.window_id,
                    artifact_name="business_score",
                    payload=business.to_dict(),
                )
            )
            teacher_catalog = self._teacher_catalog(cfg, teacher, trace)
            teacher_reference = (
                self._checkpoint.save_inference_evaluation_artifact(
                    cfg,
                    window_id=window.window_id,
                    artifact_name="teacher_atom_catalog",
                    payload=teacher_catalog,
                )
            )
            summary = self._monthly_summary(
                cfg,
                trace=trace,
                public_input=public_input,
                teacher=teacher,
                business=business.to_dict(),
                trace_reference=trace_reference,
                business_reference=business_reference,
                teacher_reference=teacher_reference,
            )
            state["monthly_traces"].append(summary)
            state["stage_artifact_history"].append(
                {
                    "window_id": window.window_id,
                    "stages": list(state["current_stage_artifacts"]),
                    "trace": trace_reference,
                    "business_score": business_reference,
                    "teacher_atom_catalog": teacher_reference,
                }
            )
            state["model_call_count"] = int(state["model_call_count"]) + int(
                trace.model_call_count
            )
            state["next_window_index"] = position + 1
            state["current_window_id"] = None
            state["current_stage"] = "window_committed"
            state["current_stage_artifacts"] = []
            self._checkpoint.save_inference_resume(cfg, state)

        expected_calls = int(
            cfg.get(cfg, "training.call_contract.inference_year_calls")
        )
        if int(state["model_call_count"]) != expected_calls:
            raise V3InferenceError(
                "2022 inference 调用数漂移: "
                f"{state['model_call_count']} != {expected_calls}"
            )
        state["status"] = "V3_2022_INFERENCE_COMPLETE"
        state["prompt_context_hash"] = prompt.context_hash
        state["current_stage"] = "complete"
        self._checkpoint.save_inference_resume(cfg, state)
        return dict(state)

    def _initial_state(
        self,
        cfg: V3ProjectConfig,
        *,
        approval_artifact_hash: str,
        annual_hash: str,
        annual_file_hash: str,
        prompt: V3PromptState,
    ) -> dict[str, Any]:
        self.require_config(cfg)
        return {
            "schema_version": "agent_prompt_network_inference_state.v3",
            "status": "V3_2022_INFERENCE_RUNNING",
            "approval_artifact_hash": approval_artifact_hash,
            "annual_checkpoint_hash": annual_hash,
            "annual_checkpoint_file_hash": annual_file_hash,
            "prompt_context_hash": prompt.context_hash,
            "serving_contract": dict(cfg.get(cfg, "checkpoint.serving_contract")),
            "next_window_index": 0,
            "current_window_id": None,
            "current_stage": None,
            "current_stage_artifacts": [],
            "monthly_traces": [],
            "stage_artifact_history": [],
            "model_call_count": 0,
        }

    def _validate_annual(
        self,
        cfg: V3ProjectConfig,
        *,
        annual: Mapping[str, Any],
        approval_artifact_hash: str,
    ) -> V3PromptState:
        self.require_config(cfg)
        if annual.get("status") != "V3_ANNUAL_CHECKPOINT_ACCEPTED":
            raise V3InferenceError("未获得 accepted annual checkpoint")
        if annual.get("approval_artifact_hash") != approval_artifact_hash:
            raise V3InferenceError("annual checkpoint approval identity 漂移")
        if annual.get("serving_year") != int(cfg.get(cfg, "checkpoint.serving_year")):
            raise V3InferenceError("annual serving_year 漂移")
        if annual.get("serving_contract") != dict(
            cfg.get(cfg, "checkpoint.serving_contract")
        ):
            raise V3InferenceError("annual serving contract 漂移")
        return self._checkpoint.prompt_state(cfg, annual["prompt_state"])

    def _validate_resume(
        self,
        cfg: V3ProjectConfig,
        *,
        state: Mapping[str, Any],
        approval_artifact_hash: str,
        annual_hash: str,
        annual_file_hash: str,
        prompt: V3PromptState,
    ) -> None:
        self.require_config(cfg)
        expected = set(
            self._initial_state(
                cfg,
                approval_artifact_hash=approval_artifact_hash,
                annual_hash=annual_hash,
                annual_file_hash=annual_file_hash,
                prompt=prompt,
            )
        )
        if set(state) != expected:
            raise V3InferenceError("inference resume 字段漂移")
        if state["schema_version"] != "agent_prompt_network_inference_state.v3":
            raise V3InferenceError("inference resume schema 漂移")
        if state["status"] not in {
            "V3_2022_INFERENCE_RUNNING",
            "V3_2022_INFERENCE_COMPLETE",
        }:
            raise V3InferenceError("inference resume status 非法")
        expected_identity = (
            approval_artifact_hash,
            annual_hash,
            annual_file_hash,
            prompt.context_hash,
        )
        observed_identity = (
            state["approval_artifact_hash"],
            state["annual_checkpoint_hash"],
            state["annual_checkpoint_file_hash"],
            state["prompt_context_hash"],
        )
        if observed_identity != expected_identity:
            raise V3InferenceError("inference resume annual/Prompt 身份漂移")
        if state["serving_contract"] != dict(
            cfg.get(cfg, "checkpoint.serving_contract")
        ):
            raise V3InferenceError("inference resume serving contract 漂移")

    def _validate_trace(
        self,
        cfg: V3ProjectConfig,
        *,
        trace: V3WindowTrace,
        prompt: V3PromptState,
        end_prompt: V3PromptState,
    ) -> None:
        self.require_config(cfg)
        expected_calls = int(
            cfg.get(cfg, "training.call_contract.inference_window_total")
        )
        if (
            trace.window.phase != "inference"
            or trace.model_call_count != expected_calls
            or trace.barrier_concurrency != (8, 4, 1)
            or trace.backward_outputs
            or trace.applied_patch_count != 0
            or trace.prompt_start_hash != prompt.context_hash
            or trace.prompt_end_hash != prompt.context_hash
            or end_prompt.context_hash != prompt.context_hash
        ):
            raise V3InferenceError("2022 window 违反 13-call 或 Prompt frozen 合同")
        if len(trace.invocation_summaries) != expected_calls:
            raise V3InferenceError("2022 window invocation summary 数量漂移")

    def _teacher_catalog(
        self,
        cfg: V3ProjectConfig,
        teacher: V3WindowTeacherPack,
        trace: V3WindowTrace,
    ) -> dict[str, Any]:
        self.require_config(cfg)
        if trace.rich_loss is None:
            raise V3InferenceError("inference trace 缺 RichLoss")
        reaction = {item.atom_id: item for item in trace.rich_loss.reaction_atoms}
        rows = []
        for report in teacher.reports:
            for atom in report.atoms:
                result = reaction.get(atom.atom_id)
                if result is None:
                    raise V3InferenceError("teacher atom 缺 reaction result")
                rows.append(
                    {
                        "atom_id": atom.atom_id,
                        "document_id_hash": atom.document_id_hash,
                        "topic_codes": list(atom.topic_codes),
                        "section": atom.section,
                        "atom_type": atom.atom_type,
                        "standardized_concept": atom.standardized_concept,
                        "joint_residual": result.joint_residual,
                        "alpha_only_residual": result.alpha_only_residual,
                        "beta_marginal_improvement": (
                            result.beta_marginal_improvement
                        ),
                        "fully_uncovered": result.fully_uncovered,
                    }
                )
        core = {
            "schema_version": "teacher_atom_catalog.v3",
            "window_id": teacher.window_id,
            "teacher_payload_hash": teacher.payload_hash,
            "source_manifest_hash": teacher.source_manifest_hash,
            "reports": [
                {
                    "document_id_hash": report.document_id_hash,
                    "publish_ts": report.publish_ts,
                    "topic_codes": list(report.topic_codes),
                    "source_schema": report.source_schema,
                    "source_payload_hash": report.source_payload_hash,
                    "source_record_hash": report.source_record_hash,
                }
                for report in teacher.reports
            ],
            "atoms": rows,
        }
        return {**core, "catalog_hash": _hash_json(core)}

    def _monthly_summary(
        self,
        cfg: V3ProjectConfig,
        *,
        trace: V3WindowTrace,
        public_input: Any,
        teacher: V3WindowTeacherPack,
        business: Mapping[str, Any],
        trace_reference: Mapping[str, Any],
        business_reference: Mapping[str, Any],
        teacher_reference: Mapping[str, Any],
    ) -> dict[str, Any]:
        self.require_config(cfg)
        if trace.rich_loss is None:
            raise V3InferenceError("monthly summary 缺 RichLoss")
        invocations = tuple(trace.invocation_summaries)
        input_records = {
            key: len(values) for key, values in public_input.channels.items()
        }
        source_tokens = sum(
            record.source_estimated_tokens
            for values in public_input.channels.values()
            for record in values
        )
        visible_tokens = sum(public_input.channel_estimated_tokens.values())
        truncated_records = sum(
            record.truncated
            for values in public_input.channels.values()
            for record in values
        )
        reaction_atoms = trace.rich_loss.reaction_atoms
        return {
            "window_id": trace.window.window_id,
            "target_month": trace.window.target_month,
            "trace_hash": trace.trace_hash,
            "trace_reference": dict(trace_reference),
            "business_score_reference": dict(business_reference),
            "teacher_atom_catalog_reference": dict(teacher_reference),
            "prompt_context_hash": trace.prompt_start_hash,
            "teacher_report_count": len(teacher.reports),
            "teacher_atom_count": len(reaction_atoms),
            "input_record_counts": input_records,
            "input_token_counts": dict(public_input.channel_estimated_tokens),
            "input_source_estimated_tokens": int(source_tokens),
            "input_visible_estimated_tokens": int(visible_tokens),
            "truncated_record_count": int(truncated_records),
            "coverage_gaps": list(public_input.coverage_gaps),
            "command_count": sum(
                int(item.get("command_count") or 0) for item in invocations
            ),
            "attempt_count": sum(
                int(item.get("attempt_count") or 1) for item in invocations
            ),
            "retry_count": sum(
                max(0, int(item.get("attempt_count") or 1) - 1)
                for item in invocations
            ),
            "cache_hit_count": sum(bool(item.get("cache_hit")) for item in invocations),
            "model_call_count": trace.model_call_count,
            "barrier_concurrency": list(trace.barrier_concurrency),
            "component_losses": dict(trace.rich_loss.component_losses),
            "total_loss": trace.rich_loss.total_loss,
            "view_distances": dict(
                trace.rich_loss.alpha_precision[
                    "mean_nearest_component_distance"
                ]
            ),
            "mean_beta_marginal_improvement": float(
                fmean(item.beta_marginal_improvement for item in reaction_atoms)
            ),
            "beta_responsibility_entropy": float(
                trace.rich_loss.diversity["beta_responsibility_entropy"]
            ),
            "beta_normalized_entropy": float(
                trace.rich_loss.diversity["beta_normalized_entropy"]
            ),
            "beta_collapse": float(trace.rich_loss.diversity["beta_collapse"]),
            "business_score": dict(business),
        }
