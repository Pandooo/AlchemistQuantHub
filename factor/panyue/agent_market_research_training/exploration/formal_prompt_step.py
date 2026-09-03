"""自然月 backward 汇总、稀疏月归因与可恢复 PromptPatch 提议。"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, is_dataclass
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from quant_core.data.adapter.cache_writer import CacheWriter

from .backward import GradientBuffer, NodeGradientSummary
from .config import ConfigBound, ProjectConfig
from .formal_batch import FormalBatchResult
from .formal_replay import (
    DeterministicReplaySelector,
    ReplaySelection,
    ReplayShortageError,
)
from .initializer import ContextNetworkState
from .optimizer import PromptOptimizer, PromptPatch, _validate_patch

FORMAL_PROMPT_STEP_SCHEMA = "formal_prompt_step.v1.6"
FORMAL_PROMPT_STEP_CACHE_NAME = "market_research_training_v1_6_prompt_steps"


class FormalPromptStepError(RuntimeError):
    """月度梯度、replay 或 PromptPatch 中继合同失败。"""


@dataclass(frozen=True)
class FormalAttributionOnlyStep:
    schema_version: str
    batch_id: str
    context_hash: str
    required: int
    available: int
    gradients: tuple[NodeGradientSummary, ...]
    attribution_hash: str
    policy_status: str = "ATTRIBUTION_ONLY_NO_STEP"


@dataclass(frozen=True)
class FormalPromptStep:
    schema_version: str
    batch_id: str
    context_hash_before: str
    gradients: tuple[NodeGradientSummary, ...]
    replay: ReplaySelection
    patches: tuple[PromptPatch, ...]
    individual_candidate_states: tuple[tuple[str, ContextNetworkState], ...]
    joint_candidate_state: ContextNetworkState
    step_hash: str


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _hash_json(value: Any) -> str:
    return sha256(_canonical_json(value).encode()).hexdigest()


def _atomic_json(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(
        json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8",
    )
    tmp.replace(path)


def _invocation_audit(value: Any) -> Mapping[str, Any]:
    if value is None:
        return {}
    raw = asdict(value) if is_dataclass(value) else vars(value)
    allowed = {
        "model",
        "reasoning_effort",
        "request_hash",
        "response_hash",
        "envelope_hash",
        "wall_time_ms",
        "attempt_count",
        "system_prompt_hash",
        "output_schema_hash",
    }
    return {key: raw[key] for key in sorted(raw) if key in allowed}


class FormalPromptStepRunner(ConfigBound):
    """shortage 时不调用 Optimizer；合法月份每个受损节点至多一条 patch。"""

    def __init__(
        self,
        cfg: ProjectConfig,
        *,
        replay_selector: DeterministicReplaySelector,
        optimizer: PromptOptimizer | Any | None = None,
        output_root: str | Path | None = None,
    ) -> None:
        super().__init__(cfg)
        self.replay_selector = replay_selector
        self.optimizer = optimizer or PromptOptimizer(cfg)
        self.writer = CacheWriter(
            "panyue",
            "agent",
            FORMAL_PROMPT_STEP_CACHE_NAME,
            root=output_root,
        )

    def prepare(
        self,
        cfg: ProjectConfig,
        *,
        state: ContextNetworkState,
        batch: FormalBatchResult,
        model_vintage_hash: str,
    ) -> FormalPromptStep | FormalAttributionOnlyStep:
        self.require_config(cfg)
        if batch.stage != "train" or any(
            item.sample.split != "train" for item in batch.evaluations
        ):
            raise FormalPromptStepError("Prompt step 只能消费 train batch")
        if batch.state.context_hash != state.context_hash:
            raise FormalPromptStepError("batch 与月初 Prompt context_hash 不一致")
        gradient_buffer = GradientBuffer(cfg)
        gradient_buffer.zero_grad(cfg, batch_id=batch.batch_id)
        for evaluation in batch.evaluations:
            gradient_buffer.add(cfg, evaluation.gradients)
        summaries = gradient_buffer.summaries(cfg)
        if not summaries:
            raise FormalPromptStepError("train batch 没有可归因 PromptGradient")
        actionable = tuple(
            summary
            for summary in summaries
            if summary.actionable_event_count > 0
        )
        root = (
            self.writer.root
            / cfg.config_hash
            / state.dataset_hash
            / batch.batch_id
            / state.context_hash
            / model_vintage_hash
        )
        samples = tuple(item.sample for item in batch.evaluations)
        if not actionable:
            required = int(cfg.get("training.acceptance_replay_samples"))
            core = {
                "schema_version": "formal_attribution_only_step.v1.6",
                "config_hash": cfg.config_hash,
                "dataset_hash": state.dataset_hash,
                "model_vintage_hash": model_vintage_hash,
                "batch_id": batch.batch_id,
                "batch_hash": batch.batch_hash,
                "context_hash": state.context_hash,
                "required": required,
                "available": len(samples),
                "policy_status": "NO_ACTIONABLE_GRADIENT_NO_STEP",
                "gradient_summaries": [asdict(summary) for summary in summaries],
                "actionable_node_ids": [],
                "prompt_patch_count": 0,
                "replay_count": 0,
                "optimizer_step_executed": False,
            }
            attribution_hash = _hash_json(core)
            _atomic_json(
                root / "no_actionable_gradient.json",
                {**core, "attribution_hash": attribution_hash},
            )
            return FormalAttributionOnlyStep(
                schema_version="formal_attribution_only_step.v1.6",
                batch_id=batch.batch_id,
                context_hash=state.context_hash,
                required=required,
                available=len(samples),
                gradients=summaries,
                attribution_hash=attribution_hash,
                policy_status="NO_ACTIONABLE_GRADIENT_NO_STEP",
            )
        try:
            replay = self.replay_selector.select(
                cfg,
                samples=samples,
                batch_id=batch.batch_id,
                master_seed=state.master_seed,
            )
        except ReplayShortageError as exc:
            if cfg.get("training.replay_shortage_policy") != "attribution_only_no_step":
                raise FormalPromptStepError("未知 replay shortage policy") from exc
            core = {
                "schema_version": "formal_attribution_only_step.v1.6",
                "config_hash": cfg.config_hash,
                "dataset_hash": state.dataset_hash,
                "model_vintage_hash": model_vintage_hash,
                "batch_id": batch.batch_id,
                "batch_hash": batch.batch_hash,
                "context_hash": state.context_hash,
                "required": exc.required,
                "available": exc.available,
                "policy_status": "ATTRIBUTION_ONLY_NO_STEP",
                "gradient_summaries": [asdict(summary) for summary in summaries],
                "actionable_node_ids": [
                    summary.node_id for summary in actionable
                ],
                "prompt_patch_count": 0,
                "replay_count": 0,
                "optimizer_step_executed": False,
                "cross_month_fill": False,
                "sampling_with_replacement": False,
            }
            attribution_hash = _hash_json(core)
            _atomic_json(
                root / "attribution_only.json",
                {**core, "attribution_hash": attribution_hash},
            )
            return FormalAttributionOnlyStep(
                schema_version="formal_attribution_only_step.v1.6",
                batch_id=exc.batch_id,
                context_hash=state.context_hash,
                required=exc.required,
                available=exc.available,
                gradients=summaries,
                attribution_hash=attribution_hash,
            )
        path = root / "patches.json"
        if path.is_file():
            patches = self._load_patches(
                path,
                cfg=cfg,
                state=state,
                batch=batch,
                replay=replay,
                actionable=actionable,
                model_vintage_hash=model_vintage_hash,
            )
        else:
            patches = tuple(
                self.optimizer.step(
                    cfg,
                    state=state,
                    gradients=actionable,
                )
            )
            if len({patch.node_id for patch in patches}) != len(patches):
                raise FormalPromptStepError("PromptOptimizer 返回重复节点 patch")
            self._save_patches(
                path,
                cfg=cfg,
                state=state,
                batch=batch,
                replay=replay,
                summaries=actionable,
                patches=patches,
                model_vintage_hash=model_vintage_hash,
            )
        individual: list[tuple[str, ContextNetworkState]] = []
        joint = state
        for patch in patches:
            candidate = self.optimizer.apply(cfg, state=state, patch=patch)
            if candidate.context_hash == state.context_hash:
                raise FormalPromptStepError("单 patch 未改变 Prompt context_hash")
            individual.append((patch.node_id, candidate))
            joint = self.optimizer.apply(cfg, state=joint, patch=patch)
        core = {
            "schema_version": FORMAL_PROMPT_STEP_SCHEMA,
            "config_hash": cfg.config_hash,
            "dataset_hash": state.dataset_hash,
            "model_vintage_hash": model_vintage_hash,
            "batch_id": batch.batch_id,
            "batch_hash": batch.batch_hash,
            "context_hash_before": state.context_hash,
            "replay_selection_hash": replay.selection_hash,
            "gradient_ids": [
                gradient_id
                for summary in summaries
                for gradient_id in summary.gradient_ids
            ],
            "actionable_node_ids": [
                summary.node_id for summary in actionable
            ],
            "patches": [
                {
                    "node_id": patch.node_id,
                    "rule": patch.rule,
                    "gradient_ids": list(patch.gradient_ids),
                }
                for patch in patches
            ],
            "individual_context_hashes": {
                node_id: candidate.context_hash for node_id, candidate in individual
            },
            "joint_context_hash": joint.context_hash,
        }
        step_hash = _hash_json(core)
        _atomic_json(root / "step_manifest.json", {**core, "step_hash": step_hash})
        return FormalPromptStep(
            schema_version=FORMAL_PROMPT_STEP_SCHEMA,
            batch_id=batch.batch_id,
            context_hash_before=state.context_hash,
            gradients=summaries,
            replay=replay,
            patches=patches,
            individual_candidate_states=tuple(individual),
            joint_candidate_state=joint,
            step_hash=step_hash,
        )

    def _save_patches(
        self,
        path: Path,
        *,
        cfg: ProjectConfig,
        state: ContextNetworkState,
        batch: FormalBatchResult,
        replay: ReplaySelection,
        summaries: Sequence[NodeGradientSummary],
        patches: Sequence[PromptPatch],
        model_vintage_hash: str,
    ) -> None:
        payload = {
            "schema_version": "formal_prompt_patch_proposals.v1.6",
            "config_hash": cfg.config_hash,
            "dataset_hash": state.dataset_hash,
            "model_vintage_hash": model_vintage_hash,
            "batch_id": batch.batch_id,
            "batch_hash": batch.batch_hash,
            "context_hash": state.context_hash,
            "replay_selection_hash": replay.selection_hash,
            "gradient_summaries": [asdict(summary) for summary in summaries],
            "patches": [
                {
                    "schema_version": patch.schema_version,
                    "node_id": patch.node_id,
                    "operation": patch.operation,
                    "rule": patch.rule,
                    "rationale": patch.rationale,
                    "gradient_ids": list(patch.gradient_ids),
                    "invocation_audit": _invocation_audit(patch.invocation),
                }
                for patch in patches
            ],
        }
        payload["proposal_hash"] = _hash_json(payload)
        _atomic_json(path, payload)

    def _load_patches(
        self,
        path: Path,
        *,
        cfg: ProjectConfig,
        state: ContextNetworkState,
        batch: FormalBatchResult,
        replay: ReplaySelection,
        actionable: Sequence[NodeGradientSummary],
        model_vintage_hash: str,
    ) -> tuple[PromptPatch, ...]:
        saved = json.loads(path.read_text(encoding="utf-8"))
        proposal_hash = str(saved.pop("proposal_hash", ""))
        if proposal_hash != _hash_json(saved):
            raise FormalPromptStepError("PromptPatch proposal_hash 不一致")
        expected = {
            "schema_version": "formal_prompt_patch_proposals.v1.6",
            "config_hash": cfg.config_hash,
            "dataset_hash": state.dataset_hash,
            "model_vintage_hash": model_vintage_hash,
            "batch_id": batch.batch_id,
            "batch_hash": batch.batch_hash,
            "context_hash": state.context_hash,
            "replay_selection_hash": replay.selection_hash,
        }
        if {key: saved.get(key) for key in expected} != expected:
            raise FormalPromptStepError("PromptPatch proposal 身份漂移")
        expected_summaries = json.loads(
            _canonical_json([asdict(summary) for summary in actionable])
        )
        if saved.get("gradient_summaries") != expected_summaries:
            raise FormalPromptStepError("PromptPatch gradient summaries 漂移")
        by_node = {summary.node_id: summary for summary in actionable}
        result: list[PromptPatch] = []
        for raw in saved.get("patches", []):
            summary = by_node.get(str(raw.get("node_id") or ""))
            if summary is None:
                raise FormalPromptStepError("PromptPatch 指向未知梯度节点")
            validated = _validate_patch(
                {
                    key: raw[key]
                    for key in (
                        "schema_version",
                        "node_id",
                        "operation",
                        "rule",
                        "rationale",
                        "gradient_ids",
                    )
                },
                summary=summary,
                existing_rules=state.require_node(summary.node_id).learned_rules,
            )
            result.append(
                PromptPatch(
                    schema_version=str(validated["schema_version"]),
                    node_id=str(validated["node_id"]),
                    operation=str(validated["operation"]),
                    rule=str(validated["rule"]),
                    rationale=str(validated["rationale"]),
                    gradient_ids=tuple(validated["gradient_ids"]),
                    invocation=SimpleNamespace(**dict(raw.get("invocation_audit") or {})),
                )
            )
        return tuple(sorted(result, key=lambda item: item.node_id))
