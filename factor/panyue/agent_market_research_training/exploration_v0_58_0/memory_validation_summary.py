#!/usr/bin/env python3
"""确定性汇总冻结 memory 消融并生成不越级的生命周期决策。"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from quant_core.data.adapter.cache_writer import CacheWriter
from quant_core.runtime.cache_dir import resolve as resolve_cache_dir

BASELINE_ARM = "keyword_context_no_memory"
MEMORY_ARM = "keyword_context_l1_validation"
L2_MIN_TOTAL_GAIN = 0.01
MAX_MAIN_COMPONENT_REGRESSION = 0.02
MIN_CITATION_GROUNDED_RATE = 0.95
RESEARCH_MIN_TOTAL_GAIN = 0.05
SUMMARY_VERSION = "memory_validation_summary.v1"

DEFAULT_EVALUATION_ROOT = resolve_cache_dir(
    "panyue",
    "agent",
    "market_research_training_r1_validation_2023_codex_sol_xhigh_semantic_evaluation",
)
DEFAULT_MEMORY_ROOT = resolve_cache_dir(
    "panyue",
    "agent",
    "market_research_training_r1_train_2021_codex_sol_xhigh_l1_memory_v1",
)
DEFAULT_GENERATION_ROOT = resolve_cache_dir(
    "panyue",
    "agent",
    "market_research_training_r1_validation_2023_codex_sol_xhigh_generation",
)
DEFAULT_OUTPUT_ROOT = resolve_cache_dir(
    "panyue",
    "agent",
    "market_research_training_r1_validation_2023_memory_decision",
)


def _json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )


def summarize_memory_validation(
    *,
    evaluation_root: Path = DEFAULT_EVALUATION_ROOT,
    memory_root: Path = DEFAULT_MEMORY_ROOT,
    generation_root: Path = DEFAULT_GENERATION_ROOT,
    output_root: Path = DEFAULT_OUTPUT_ROOT,
) -> dict[str, Any]:
    scorecards = pd.read_parquet(evaluation_root / "scorecards.parquet")
    if set(scorecards["arm"].astype(str)) != {BASELINE_ARM, MEMORY_ARM}:
        raise ValueError("scorecards必须且只能包含冻结no-memory/memory两臂")
    indexed = scorecards.set_index(scorecards["arm"].astype(str))
    baseline = indexed.loc[BASELINE_ARM]
    memory = indexed.loc[MEMORY_ARM]
    if not bool(baseline["hard_gate_pass"]) or not bool(memory["hard_gate_pass"]):
        raise RuntimeError("任一生成臂未通过hard gate，拒绝汇总能力增益")

    delta_data = float(memory["s_data"] - baseline["s_data"])
    delta_logic = float(memory["s_logic"] - baseline["s_logic"])
    delta_conflict = float(memory["s_conflict"] - baseline["s_conflict"])
    delta_total = float(memory["s_total"] - baseline["s_total"])
    delta_loss = float(memory["loss"] - baseline["loss"])
    delta_citation = float(memory["citation_grounded_rate"] - baseline["citation_grounded_rate"])
    l2_total_gate = delta_total >= L2_MIN_TOTAL_GAIN
    component_gate = (
        min(
            delta_data,
            delta_logic,
            delta_conflict,
        )
        >= -MAX_MAIN_COMPONENT_REGRESSION
    )
    citation_gate = float(memory["citation_grounded_rate"]) >= MIN_CITATION_GROUNDED_RATE
    research_gain_gate = delta_total >= RESEARCH_MIN_TOTAL_GAIN
    bundle_validation_pass = bool(l2_total_gate and component_gate and citation_gate)
    status = "positive" if bundle_validation_pass else "failed_to_improve"
    created_at = datetime.now(UTC).isoformat()

    summary = pd.DataFrame(
        [
            {
                "summary_version": SUMMARY_VERSION,
                "baseline_arm": BASELINE_ARM,
                "memory_arm": MEMORY_ARM,
                "baseline_s_data": float(baseline["s_data"]),
                "memory_s_data": float(memory["s_data"]),
                "delta_s_data": delta_data,
                "baseline_s_logic": float(baseline["s_logic"]),
                "memory_s_logic": float(memory["s_logic"]),
                "delta_s_logic": delta_logic,
                "baseline_s_conflict": float(baseline["s_conflict"]),
                "memory_s_conflict": float(memory["s_conflict"]),
                "delta_s_conflict": delta_conflict,
                "baseline_s_total": float(baseline["s_total"]),
                "memory_s_total": float(memory["s_total"]),
                "delta_s_total": delta_total,
                "baseline_loss": float(baseline["loss"]),
                "memory_loss": float(memory["loss"]),
                "delta_loss": delta_loss,
                "baseline_citation_grounded_rate": float(baseline["citation_grounded_rate"]),
                "memory_citation_grounded_rate": float(memory["citation_grounded_rate"]),
                "delta_citation_grounded_rate": delta_citation,
                "delta_s_edge": float(memory["s_edge"] - baseline["s_edge"]),
                "delta_s_chain": float(memory["s_chain"] - baseline["s_chain"]),
                "delta_s_condition": float(memory["s_condition"] - baseline["s_condition"]),
                "delta_s_conflict_forces": float(memory["s_conflict_forces"] - baseline["s_conflict_forces"]),
                "delta_s_conflict_constraint": float(
                    memory["s_conflict_constraint"] - baseline["s_conflict_constraint"]
                ),
                "delta_s_conflict_dominance": float(memory["s_conflict_dominance"] - baseline["s_conflict_dominance"]),
                "delta_s_conflict_reversal": float(memory["s_conflict_reversal"] - baseline["s_conflict_reversal"]),
                "l2_total_gain_gate": l2_total_gate,
                "main_component_regression_gate": component_gate,
                "citation_grounded_gate": citation_gate,
                "research_total_gain_gate": research_gain_gate,
                "bundle_validation_pass": bundle_validation_pass,
                "status": status,
                "created_at": created_at,
            }
        ]
    )

    memories = pd.read_parquet(memory_root / "training_memories.parquet")
    injected = pd.read_parquet(generation_root / "injected_memories.parquet")
    injected_ids = set(injected["memory_id"].astype(str))
    if injected_ids != set(memories["memory_id"].astype(str)):
        raise ValueError("冻结生成没有注入完整memory snapshot")
    decisions = memories[
        [
            "memory_id",
            "lifecycle_state",
            "half_life_days",
            "success_count",
            "failure_count",
            "validation_folds_json",
        ]
    ].copy()
    decisions = decisions.rename(
        columns={
            "lifecycle_state": "state_before",
            "half_life_days": "half_life_before",
            "success_count": "success_count_before",
            "failure_count": "failure_count_before",
            "validation_folds_json": "validation_folds_before_json",
        }
    )
    decisions["state_after"] = decisions["state_before"]
    decisions["half_life_after"] = decisions["half_life_before"]
    decisions["success_count_after"] = decisions["success_count_before"]
    decisions["failure_count_after"] = decisions["failure_count_before"]
    decisions["validation_folds_after_json"] = decisions["validation_folds_before_json"]
    decisions["decision"] = "retain_L1_no_individual_attribution"
    decisions["individual_state_mutation_allowed"] = False
    decisions["bundle_status"] = status
    decisions["reason"] = "冻结bundle未提升总分且核心矛盾退化；单次bundle结果不能归因到单条memory"
    decisions["created_at"] = created_at

    event = pd.DataFrame(
        [
            {
                "event_id": "memory_validation_"
                + hashlib.sha256(
                    (
                        str(memory["retrieval_snapshot"])
                        + "|"
                        + _json(sorted(injected_ids))
                        + "|"
                        + f"{delta_total:.12f}"
                    ).encode("utf-8")
                ).hexdigest()[:24],
                "event_scope": "bundle",
                "validation_fold": "2023",
                "memory_ids_json": _json(sorted(injected_ids)),
                "status": status,
                "delta_s_total": delta_total,
                "delta_s_data": delta_data,
                "delta_s_logic": delta_logic,
                "delta_s_conflict": delta_conflict,
                "delta_loss": delta_loss,
                "individual_attribution": False,
                "same_fold_rerun_allowed": False,
                "next_evidence": ("new_independent_sample_or_predeclared_leave_one_out_on_future_validation"),
                "created_at": created_at,
            }
        ]
    )

    writer = CacheWriter(
        "panyue",
        "agent",
        "market_research_training_r1_validation_2023_memory_decision",
        root=output_root,
    )
    writer.write_indicator("memory_ablation_summary", summary)
    writer.write_indicator("memory_lifecycle_decisions", decisions)
    writer.write_indicator("memory_validation_event", event)
    code_hash = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    meta_path = writer.finalize(
        version=SUMMARY_VERSION,
        code_hash=code_hash,
        extra={
            "status": status,
            "delta_s_total": delta_total,
            "delta_s_data": delta_data,
            "delta_s_logic": delta_logic,
            "delta_s_conflict": delta_conflict,
            "memory_count": len(memories),
            "individual_state_mutation_allowed": False,
        },
    )
    navigation = (
        "> 导航: "
        "[[cache/panyue_agent_market_research_training_r1_validation_2023_"
        "codex_sol_xhigh_semantic_evaluation/meta|← 2023结构评价]] · "
        "[[cache/panyue_agent_market_research_training_r1_train_2021_"
        "codex_sol_xhigh_l1_memory_v1/meta|冻结L1 snapshot]]\n\n"
    )
    meta_text = meta_path.read_text(encoding="utf-8")
    if not meta_text.startswith("> 导航:"):
        meta_path.write_text(navigation + meta_text, encoding="utf-8")
    return {
        "output_root": output_root,
        "status": status,
        "delta_s_data": delta_data,
        "delta_s_logic": delta_logic,
        "delta_s_conflict": delta_conflict,
        "delta_s_total": delta_total,
        "delta_loss": delta_loss,
        "bundle_validation_pass": bundle_validation_pass,
        "memory_count": len(memories),
        "lifecycle_decision": "retain_L1_no_individual_attribution",
    }


__all__ = [
    "BASELINE_ARM",
    "DEFAULT_EVALUATION_ROOT",
    "DEFAULT_GENERATION_ROOT",
    "DEFAULT_MEMORY_ROOT",
    "DEFAULT_OUTPUT_ROOT",
    "MEMORY_ARM",
    "SUMMARY_VERSION",
    "summarize_memory_validation",
]
