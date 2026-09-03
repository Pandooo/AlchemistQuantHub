"""v2 2022未见推理年度统计、泛化差与ALIGN报告。"""

from __future__ import annotations

import hashlib
import json
import os
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from pathlib import Path
from statistics import fmean
from typing import Any

import numpy as np

from .v2_checkpoint import V2CheckpointManager
from .v2_config import V2ConfigBound, V2ProjectConfig


class V2StatisticsError(RuntimeError):
    """2022窗口、trace、统计或封版状态不闭合。"""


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


def _atomic_text(path: Path, value: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_bytes(value.encode("utf-8"))
    os.replace(temporary, path)


def _read_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise V2StatisticsError(f"统计依赖JSON不存在: {path}")
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise V2StatisticsError(f"统计依赖JSON非法: {path}") from exc
    if not isinstance(value, dict):
        raise V2StatisticsError(f"统计依赖JSON顶层不是对象: {path}")
    return value


def _distribution(values: Sequence[float]) -> dict[str, float]:
    if not values:
        raise V2StatisticsError("分布统计输入为空")
    array = np.asarray(values, dtype=np.float64)
    if not np.isfinite(array).all():
        raise V2StatisticsError("分布统计含NaN/Inf")
    return {
        "mean": float(np.mean(array)),
        "median": float(np.median(array)),
        "q10": float(np.quantile(array, 0.10)),
        "q25": float(np.quantile(array, 0.25)),
        "q75": float(np.quantile(array, 0.75)),
        "q90": float(np.quantile(array, 0.90)),
        "min": float(np.min(array)),
        "max": float(np.max(array)),
    }


def _matrix_statistics(values: Sequence[Sequence[Sequence[float]]]) -> dict[str, Any]:
    matrices = np.asarray(values, dtype=np.float64)
    if matrices.ndim != 3 or matrices.shape[1] != matrices.shape[2]:
        raise V2StatisticsError("相关矩阵年度stack非法")
    if not np.isfinite(matrices).all():
        raise V2StatisticsError("相关矩阵年度stack含NaN/Inf")
    return {
        "monthly_mean_matrix": np.mean(matrices, axis=0).tolist(),
        "q10_matrix": np.quantile(matrices, 0.10, axis=0).tolist(),
        "q90_matrix": np.quantile(matrices, 0.90, axis=0).tolist(),
        "first_to_last_drift": (matrices[-1] - matrices[0]).tolist(),
    }


class V2AnnualStatistics(V2ConfigBound):
    """从冻结annual checkpoint与12个月trace生成可审计年度统计。"""

    def __init__(
        self,
        cfg: V2ProjectConfig,
        *,
        checkpoint: V2CheckpointManager,
        align_report_path: str | Path | None = None,
    ) -> None:
        super().__init__(cfg)
        self._checkpoint = checkpoint
        self._align_report_path = (
            Path(align_report_path)
            if align_report_path is not None
            else cfg.source_path.parent / "ALIGN_REPORT_v2.md"
        )

    def build_2022(
        self,
        cfg: V2ProjectConfig,
        *,
        inference_state: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        self.require_config(cfg)
        annual = self._checkpoint.load_annual_checkpoint(cfg)
        state = dict(inference_state) if inference_state is not None else self._checkpoint.load_inference_resume(cfg)
        if state is None or state.get("status") != "INFERENCE_COMPLETE":
            raise V2StatisticsError("2022推理尚未完整完成")
        monthly = list(state.get("monthly_traces") or [])
        expected_months = int(cfg.get("evaluation.annual_statistics.monthly_coverage"))
        if len(monthly) != expected_months:
            raise V2StatisticsError(f"2022月度trace应为{expected_months}，实际{len(monthly)}")
        if len({item["target_month"] for item in monthly}) != expected_months:
            raise V2StatisticsError("2022月度trace月份重复")

        loss_keys = ("semantic_mse", "residual", "correlation")
        loss_distribution = {
            key: _distribution([float(item["component_losses"][key]) for item in monthly]) for key in loss_keys
        }
        loss_distribution["total"] = _distribution([float(item["total_loss"]) for item in monthly])
        alpha_statistics = _matrix_statistics([item["alpha_correlation_matrix"] for item in monthly])
        beta_statistics = _matrix_statistics([item["beta_correlation_matrix"] for item in monthly])

        teacher_reports = sum(int(item["teacher_report_count"]) for item in monthly)
        input_records = sum(sum(map(int, item["input_record_counts"].values())) for item in monthly)
        truncated_records = sum(sum(map(int, item["truncated_record_counts"].values())) for item in monthly)
        head_report_counts: Counter[str] = Counter()
        head_atom_counts: Counter[str] = Counter()
        residual_type: Counter[str] = Counter()
        residual_section: Counter[str] = Counter()
        residual_concepts: dict[str, list[float]] = defaultdict(list)
        semantic_citations: Counter[str] = Counter()
        uncited_nodes: Counter[str] = Counter()
        tool_stats = Counter()
        error_stats = Counter()
        citation_stats = Counter()
        trace_hashes: list[str] = []

        best_epoch = int(annual["best_epoch"])
        for item in monthly:
            window_id = str(item["window_id"])
            trace_path = (
                self._checkpoint.root / "epochs" / f"epoch_{best_epoch:03d}" / "inference" / window_id / "trace.json"
            )
            trace = _read_json(trace_path)
            if trace.get("trace_hash") != item.get("trace_hash"):
                raise V2StatisticsError(f"{window_id} trace_hash漂移")
            trace_hashes.append(str(trace["trace_hash"]))
            loss = trace.get("rich_loss") or {}
            attribution = loss.get("attribution") or {}
            head_report_counts.update(
                {key: int(value) for key, value in (attribution.get("report_assignment_count_by_head") or {}).items()}
            )
            head_atom_counts.update(
                {key: int(value) for key, value in (attribution.get("atom_assignment_count_by_head") or {}).items()}
            )
            semantic_citations.update(
                {key: int(value) for key, value in (attribution.get("semantic_node_citation_count") or {}).items()}
            )
            uncited_nodes.update(attribution.get("uncited_semantic_node_ids") or [])
            for residual in loss.get("residual_items") or []:
                residual_type[str(residual.get("atom_type"))] += 1
                residual_section[str(residual.get("section"))] += 1
                concept = str(residual.get("standardized_concept") or "")[:240]
                residual_concepts[concept].append(float(residual.get("distance")))
            for output in trace.get("semantic_outputs") or []:
                citation_stats["semantic_output_count"] += 1
                if output.get("cited_document_hashes"):
                    citation_stats["semantic_with_citation"] += 1
            for output in trace.get("generation_outputs") or []:
                citation_stats["generation_output_count"] += 1
                if output.get("evidence_refs"):
                    citation_stats["generation_with_evidence_refs"] += 1
            invocations = trace.get("invocations") or {}
            for stage in ("semantic", "generation", "backward"):
                for invocation in invocations.get(stage) or []:
                    tool_stats["model_calls"] += 1
                    tool_stats["retry_attempts"] += max(0, int(invocation.get("attempt_count") or 1) - 1)
                    if invocation.get("cache_hit"):
                        tool_stats["cache_hits"] += 1
                    for audit in invocation.get("tool_audits") or []:
                        tool = str(audit.get("tool") or "")
                        if tool == "local_data_query":
                            tool_stats["local_data_calls"] += 1
                            if audit.get("returned_document_hashes"):
                                tool_stats["local_data_hits"] += 1
                        elif tool == "search_market_news":
                            tool_stats["news_calls"] += 1
                            if int(audit.get("result_count") or 0) > 0:
                                tool_stats["news_hits"] += 1
                        elif "allowed" in audit:
                            tool_stats["bash_guard_calls"] += 1
                            if audit.get("allowed") is not True:
                                tool_stats["time_or_policy_violations"] += 1
            calls_root = trace_path.parent / "calls"
            for ledger_path in calls_root.glob("*/*.json"):
                ledger = _read_json(ledger_path)
                for attempt in ledger.get("attempts") or []:
                    status = str(attempt.get("status") or "unknown")
                    if status != "success":
                        error_stats[status] += 1
                        error_class = str(attempt.get("error_class") or "unknown")
                        error_stats[f"class:{error_class}"] += 1

        top_residuals = sorted(
            (
                {
                    "standardized_concept": concept,
                    "count": len(distances),
                    "mean_distance": fmean(distances),
                    "max_distance": max(distances),
                }
                for concept, distances in residual_concepts.items()
                if concept
            ),
            key=lambda item: (-item["count"], -item["mean_distance"], item["standardized_concept"]),
        )[:50]
        business_fields = (
            "logic_reconstruction",
            "core_conflict",
            "data_coverage",
            "total",
        )
        business_distribution = {
            key: _distribution([float(item["business_score"][key]) for item in monthly]) for key in business_fields
        }
        validation_gap = self._validation_gap(cfg, annual, monthly)
        statistics_core = {
            "schema_version": "agent_workflow_annual_statistics.v2",
            "year": int(cfg.get("evaluation.annual_statistics.year")),
            "config_hash": cfg.config_hash,
            "run_identity_hash": self._checkpoint.identity.identity_hash,
            "annual_checkpoint_hash": _hash_json(annual),
            "prompt_context_hash": str(state["prompt_context_hash"]),
            "monthly": monthly,
            "coverage": {
                "months": len(monthly),
                "empty_months": [item["target_month"] for item in monthly if int(item["teacher_report_count"]) == 0],
                "teacher_report_count": teacher_reports,
                "input_record_count": input_records,
                "truncated_record_count": truncated_records,
                "truncated_record_rate": (truncated_records / input_records if input_records else 0.0),
            },
            "loss_distribution": loss_distribution,
            "alpha_correlation": alpha_statistics,
            "beta_correlation": beta_statistics,
            "head_dynamic_coverage": {
                "reports": dict(sorted(head_report_counts.items())),
                "atoms": dict(sorted(head_atom_counts.items())),
                "fixed_role_interpretation_allowed": False,
            },
            "residuals": {
                "by_atom_type": dict(sorted(residual_type.items())),
                "by_section": dict(sorted(residual_section.items())),
                "top_uncovered_patterns": top_residuals,
            },
            "tools": dict(sorted(tool_stats.items())),
            "errors": dict(sorted(error_stats.items())),
            "citation_completeness": {
                **dict(sorted(citation_stats.items())),
                "semantic_rate": (
                    citation_stats["semantic_with_citation"] / citation_stats["semantic_output_count"]
                    if citation_stats["semantic_output_count"]
                    else 0.0
                ),
                "generation_rate": (
                    citation_stats["generation_with_evidence_refs"] / citation_stats["generation_output_count"]
                    if citation_stats["generation_output_count"]
                    else 0.0
                ),
            },
            "business_score_distribution": business_distribution,
            "validation_generalization_gap": validation_gap,
            "node_contribution": {
                "semantic_citation_count": dict(sorted(semantic_citations.items())),
                "uncited_window_count": dict(sorted(uncited_nodes.items())),
                "accepted_prompt_patch_history": list(annual.get("prompt_patch_history") or []),
                "attempted_prompt_patch_history": list(annual.get("attempted_prompt_patch_history") or []),
            },
            "trace_hash_sequence_hash": _hash_json(trace_hashes),
            "status": str(cfg.get("project.formal_stop.status")),
        }
        statistics_hash = _hash_json(statistics_core)
        result = {**statistics_core, "statistics_hash": statistics_hash}
        output_path = self._checkpoint.root / "statistics_2022.json"
        _atomic_json(output_path, result)
        align_path = self._align_report_path
        _atomic_text(align_path, self._align_markdown(cfg, result, output_path))
        completion = {
            "schema_version": "agent_workflow_formal_stop.v2",
            "status": str(cfg.get("project.formal_stop.status")),
            "statistics_path": str(output_path),
            "statistics_hash": statistics_hash,
            "align_report_path": str(align_path),
            "annual_checkpoint_path": str(self._checkpoint.annual_checkpoint_path(cfg)),
        }
        completion["completion_hash"] = _hash_json(completion)
        _atomic_json(self._checkpoint.root / "formal_stop.json", completion)
        return result

    def _validation_gap(
        self,
        cfg: V2ProjectConfig,
        annual: Mapping[str, Any],
        monthly: Sequence[Mapping[str, Any]],
    ) -> dict[str, Any]:
        self.require_config(cfg)
        best_epoch = int(annual["best_epoch"])
        history = [item for item in annual.get("training_history") or [] if int(item["epoch"]) == best_epoch]
        if len(history) != 1:
            raise V2StatisticsError("annual training_history缺best epoch唯一记录")
        validation = list(history[0]["validation_traces"])
        loss_keys = ("semantic_mse", "residual", "correlation")
        result: dict[str, Any] = {}
        for key in loss_keys:
            validation_mean = fmean(float(item["component_losses"][key]) for item in validation)
            inference_mean = fmean(float(item["component_losses"][key]) for item in monthly)
            result[key] = {
                "validation_mean": validation_mean,
                "inference_mean": inference_mean,
                "inference_minus_validation": inference_mean - validation_mean,
            }
        validation_total = fmean(float(item["total_loss"]) for item in validation)
        inference_total = fmean(float(item["total_loss"]) for item in monthly)
        result["total"] = {
            "validation_mean": validation_total,
            "inference_mean": inference_total,
            "inference_minus_validation": inference_total - validation_total,
        }
        for key in (
            "logic_reconstruction",
            "core_conflict",
            "data_coverage",
            "total",
        ):
            validation_business = fmean(float(item["business_score"][key]) for item in validation)
            inference_business = fmean(float(item["business_score"][key]) for item in monthly)
            result[f"business_{key}"] = {
                "validation_mean": validation_business,
                "inference_mean": inference_business,
                "inference_minus_validation": inference_business - validation_business,
            }
        return result

    def _align_markdown(
        self,
        cfg: V2ProjectConfig,
        statistics: Mapping[str, Any],
        statistics_path: Path,
    ) -> str:
        self.require_config(cfg)
        coverage = statistics["coverage"]
        losses = statistics["loss_distribution"]
        business = statistics["business_score_distribution"]
        return (
            "# Agent Market Research Training v2 — 2022 ALIGN REPORT\n\n"
            f"- SPEC: v{cfg.get('project.spec_version')}\n"
            f"- config_hash: `{cfg.config_hash}`\n"
            f"- run_identity: `{self._checkpoint.identity.identity_hash}`\n"
            f"- 状态: **{statistics['status']}**\n"
            f"- 统计事实源: `{statistics_path}`\n\n"
            "## 年度闭合\n\n"
            f"- 月份: {coverage['months']}\n"
            f"- teacher报告: {coverage['teacher_report_count']}\n"
            f"- 输入材料: {coverage['input_record_count']}\n"
            f"- 截断率: {coverage['truncated_record_rate']:.4%}\n"
            f"- L_total均值/中位数: {losses['total']['mean']:.6f} / "
            f"{losses['total']['median']:.6f}\n"
            f"- 业务总分均值/中位数: {business['total']['mean']:.6f} / "
            f"{business['total']['median']:.6f}\n\n"
            "## 下一检查点\n\n"
            "本阶段已按合同停在2022未见推理后；在研究员完成2022结果对齐前，不进入后续年份滚动训练。\n"
        )
