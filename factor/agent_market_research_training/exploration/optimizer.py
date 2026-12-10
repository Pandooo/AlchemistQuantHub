"""PromptOptimizer 提议、原子 patch 与配对 bootstrap 接受门。"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from concurrent.futures import Future, ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from .backward import NodeGradientSummary
from .qoder_control_runtime import (
    QoderControlInvocation,
    QoderControlJsonRuntime,
)
from .config import ConfigBound, ProjectConfig
from .initializer import ContextNetworkState

PROMPT_PATCH_SCHEMA = "prompt_patch.v1"
_PROMPT_DIR = Path(__file__).with_name("prompts")
PATCH_PROMPT_PATH = _PROMPT_DIR / "prompt_patch.system.v1.txt"
PATCH_SCHEMA_PATH = _PROMPT_DIR / "prompt_patch.v1.schema.json"


class OptimizerError(RuntimeError):
    """PromptPatch、原子更新或 checkpoint 接受合同失败。"""


@dataclass(frozen=True)
class PromptPatch:
    schema_version: str
    node_id: str
    operation: str
    rule: str
    rationale: str
    gradient_ids: tuple[str, ...]
    invocation: QoderControlInvocation | Any


@dataclass(frozen=True)
class EvaluationRecord:
    fit: float
    residual: float
    orth: float
    total: float
    severe_failure: bool


@dataclass(frozen=True)
class CheckpointAcceptance:
    verdict: str
    mean_delta_total: float
    ci_lower: float
    ci_upper: float
    component_mean_delta: Mapping[str, float]
    severe_failure_rate_delta: float
    hard_gates_passed: bool
    observation_count: int


class PromptOptimizer(ConfigBound):
    """DeepSeek-V4-Flash 每个受损节点最多提出一条原子规则。"""

    def __init__(
        self,
        cfg: ProjectConfig,
        *,
        runtime: QoderControlJsonRuntime | None = None,
    ) -> None:
        super().__init__(cfg)
        self.runtime = runtime or QoderControlJsonRuntime(
            cfg,
            allowed_roles=("optimizer",),
        )

    def step(
        self,
        cfg: ProjectConfig,
        *,
        state: ContextNetworkState,
        gradients: Sequence[NodeGradientSummary],
    ) -> tuple[PromptPatch, ...]:
        self.require_config(cfg)
        if state.config_hash != cfg.config_hash:
            raise OptimizerError("Context state config_hash 不一致")
        if int(cfg.get("training.max_patch_per_node_step")) != 1:
            raise OptimizerError("v1.2 单节点单步只能有一个 patch")
        workers = int(cfg.get("models.control.runtime.workers"))
        futures: dict[Future[PromptPatch], str] = {}
        patches: dict[str, PromptPatch] = {}
        with ThreadPoolExecutor(
            max_workers=workers,
            thread_name_prefix="aqh-prompt-optimizer",
        ) as executor:
            for summary in gradients:
                node = state.require_node(summary.node_id)
                future = executor.submit(
                    self._propose_one,
                    cfg,
                    node_trainable_context=node.trainable_context,
                    existing_rules=node.learned_rules,
                    summary=summary,
                )
                futures[future] = summary.node_id
            for future in as_completed(futures):
                patch = future.result()
                if patch.node_id in patches:
                    raise OptimizerError(
                        f"同一步重复 patch 节点: {patch.node_id}"
                    )
                patches[patch.node_id] = patch
        return tuple(patches[node_id] for node_id in sorted(patches))

    def apply(
        self,
        cfg: ProjectConfig,
        *,
        state: ContextNetworkState,
        patch: PromptPatch,
    ) -> ContextNetworkState:
        self.require_config(cfg)
        node = state.require_node(patch.node_id)
        if patch.operation != "append_learned_rule":
            raise OptimizerError("v1.2 只支持 append_learned_rule")
        if patch.rule in node.learned_rules:
            raise OptimizerError("PromptPatch 重复已有规则")
        forbidden_terms = tuple(
            str(term)
            for term in cfg.get(
                "initializer.universal_operator_basis.forbidden_prompt_terms"
            )
        )
        if any(term in patch.rule for term in forbidden_terms):
            raise OptimizerError("PromptPatch rule 含域内禁词")
        return state.replace_node(node.with_rule(patch.rule))

    def _propose_one(
        self,
        cfg: ProjectConfig,
        *,
        node_trainable_context: str,
        existing_rules: Sequence[str],
        summary: NodeGradientSummary,
    ) -> PromptPatch:
        request = {
            "schema_version": PROMPT_PATCH_SCHEMA,
            "runtime": {
                "executor": "qodercli",
                "model": cfg.get("models.control.optimizer.model"),
                "reasoning_effort": cfg.get(
                    "models.control.optimizer.reasoning_effort"
                ),
                "config_hash": cfg.config_hash,
            },
            "input": {
                "node_id": summary.node_id,
                "current_trainable_context": node_trainable_context,
                "existing_rules": list(existing_rules),
                "loss_types": list(summary.loss_types),
                "event_count": summary.event_count,
                "actionable_event_count": summary.actionable_event_count,
                "positive_constraint_count": summary.positive_constraint_count,
                "loss_type_counts": [
                    {"loss_type": key, "count": count}
                    for key, count in summary.loss_type_counts
                ],
                "desired_behavior_delta_counts": [
                    {"behavior": key, "count": count}
                    for key, count in summary.desired_behavior_delta_counts
                ],
                "redundant_with_nodes": list(
                    summary.redundant_with_nodes
                ),
                "desired_behavior_deltas": list(
                    summary.desired_behavior_deltas
                ),
                "gradient_ids": list(summary.gradient_ids),
            },
        }
        invocation = self.runtime.invoke(
            cfg,
            request,
            system_prompt_path=PATCH_PROMPT_PATH,
            output_schema_path=PATCH_SCHEMA_PATH,
        )
        payload = _validate_patch(
            invocation.payload,
            summary=summary,
            existing_rules=existing_rules,
            forbidden_terms=cfg.get(
                "initializer.universal_operator_basis.forbidden_prompt_terms"
            ),
        )
        return PromptPatch(
            schema_version=PROMPT_PATCH_SCHEMA,
            node_id=payload["node_id"],
            operation=payload["operation"],
            rule=payload["rule"],
            rationale=payload["rationale"],
            gradient_ids=tuple(payload["gradient_ids"]),
            invocation=invocation,
        )


class CheckpointAcceptanceGate(ConfigBound):
    """旧/新同样本交错重复后的确定性配对接受门。"""

    def __init__(self, cfg: ProjectConfig) -> None:
        super().__init__(cfg)

    def evaluate(
        self,
        cfg: ProjectConfig,
        *,
        old: Sequence[EvaluationRecord],
        new: Sequence[EvaluationRecord],
        bootstrap_seed: int,
        hard_gates: Mapping[str, bool],
    ) -> CheckpointAcceptance:
        self.require_config(cfg)
        if len(old) != len(new) or not old:
            raise OptimizerError("旧/新评价必须非空且逐项配对")
        repeats = int(
            cfg.get(
                "training.checkpoint_acceptance.repeats_per_sample_per_checkpoint"
            )
        )
        if len(old) % repeats != 0:
            raise OptimizerError("评价条数不是 checkpoint repeats 的整数倍")
        arrays = {
            field: np.asarray(
                [
                    getattr(new_record, field) - getattr(old_record, field)
                    for old_record, new_record in zip(old, new, strict=True)
                ],
                dtype=np.float64,
            )
            for field in ("fit", "residual", "orth", "total")
        }
        if not all(np.isfinite(values).all() for values in arrays.values()):
            raise OptimizerError("checkpoint paired loss 含非有限值")
        delta_total = arrays["total"]
        mean_delta = float(delta_total.mean())
        resamples = int(
            cfg.get("training.checkpoint_acceptance.bootstrap_resamples")
        )
        confidence = float(
            cfg.get("training.checkpoint_acceptance.confidence_level")
        )
        rng = np.random.Generator(np.random.PCG64(bootstrap_seed))
        indices = rng.integers(
            0,
            len(delta_total),
            size=(resamples, len(delta_total)),
        )
        boot = delta_total[indices].mean(axis=1)
        alpha = 1.0 - confidence
        ci_lower, ci_upper = np.quantile(
            boot,
            [alpha / 2.0, 1.0 - alpha / 2.0],
        )
        component_delta = {
            field: float(arrays[field].mean())
            for field in ("fit", "residual", "orth")
        }
        old_severe = np.mean([record.severe_failure for record in old])
        new_severe = np.mean([record.severe_failure for record in new])
        severe_delta = float(new_severe - old_severe)
        gates_pass = bool(hard_gates) and all(hard_gates.values())
        tolerance = float(
            cfg.get(
                "training.checkpoint_acceptance.component_regression_tolerance"
            )
        )
        severe_tolerance = float(
            cfg.get(
                "training.checkpoint_acceptance.severe_failure_rate_tolerance"
            )
        )
        hard_reject = (
            not gates_pass
            or any(delta > tolerance for delta in component_delta.values())
            or severe_delta > severe_tolerance
        )
        if hard_reject:
            verdict = "REJECTED"
        elif (
            mean_delta
            < float(
                cfg.get(
                    "training.checkpoint_acceptance.mean_delta_loss_must_be_below"
                )
            )
            and ci_upper
            < float(
                cfg.get(
                    "training.checkpoint_acceptance.confidence_interval_upper_bound_must_be_below"
                )
            )
        ):
            verdict = "ACCEPTED"
        else:
            verdict = "INCONCLUSIVE"
        return CheckpointAcceptance(
            verdict=verdict,
            mean_delta_total=mean_delta,
            ci_lower=float(ci_lower),
            ci_upper=float(ci_upper),
            component_mean_delta=component_delta,
            severe_failure_rate_delta=severe_delta,
            hard_gates_passed=gates_pass,
            observation_count=len(old),
        )


def _validate_patch(
    value: Mapping[str, Any],
    *,
    summary: NodeGradientSummary,
    existing_rules: Sequence[str],
    forbidden_terms: Sequence[str] = (),
) -> dict[str, Any]:
    fields = {
        "schema_version",
        "node_id",
        "operation",
        "rule",
        "rationale",
        "gradient_ids",
    }
    if not isinstance(value, Mapping) or set(value) != fields:
        raise OptimizerError("PromptPatch 字段不匹配")
    if value["schema_version"] != PROMPT_PATCH_SCHEMA:
        raise OptimizerError("PromptPatch schema_version 非法")
    if value["node_id"] != summary.node_id:
        raise OptimizerError("PromptPatch node_id 不匹配")
    if value["operation"] != "append_learned_rule":
        raise OptimizerError("PromptPatch operation 非法")
    rule = value["rule"]
    rationale = value["rationale"]
    gradient_ids = value["gradient_ids"]
    if not isinstance(rule, str) or not rule.strip() or len(rule) > 500:
        raise OptimizerError("PromptPatch rule 非法")
    if not isinstance(rationale, str) or not rationale.strip():
        raise OptimizerError("PromptPatch rationale 非法")
    if not isinstance(gradient_ids, list) or gradient_ids != list(
        summary.gradient_ids
    ):
        raise OptimizerError("PromptPatch gradient_ids 必须逐项复制输入")
    if rule.strip() in existing_rules:
        raise OptimizerError("PromptPatch rule 与已有规则重复")
    if re.search(r"\d", rule):
        raise OptimizerError("PromptPatch rule 含数字，可能记忆样本或节点身份")
    lowered = rule.casefold()
    forbidden = {
        *summary.source_report_ids,
        *summary.positive_examples,
        *summary.negative_examples,
        *summary.gradient_ids,
    }
    if any(value and value.casefold() in lowered for value in forbidden):
        raise OptimizerError("PromptPatch rule 含样本专有标识")
    hits = tuple(
        str(term) for term in forbidden_terms if str(term) and str(term) in rule
    )
    if hits:
        raise OptimizerError(f"PromptPatch rule 含域内禁词: {hits}")
    return {
        "schema_version": PROMPT_PATCH_SCHEMA,
        "node_id": summary.node_id,
        "operation": "append_learned_rule",
        "rule": rule.strip(),
        "rationale": rationale.strip(),
        "gradient_ids": list(gradient_ids),
    }
