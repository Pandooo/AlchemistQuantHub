"""v3 2022 未见推理年度统计、泛化差与 post-inference 对齐报告。"""

from __future__ import annotations

import hashlib
import json
import os
import threading
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from pathlib import Path
from statistics import fmean
from typing import Any

import numpy as np

from .v3_checkpoint import V3CheckpointManager
from .v3_config import V3ConfigBound, V3ProjectConfig


class V3StatisticsError(RuntimeError):
    """2022 月份、trace、ledger、统计或封版状态不闭合。"""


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


def _distribution(values: Sequence[float]) -> dict[str, float]:
    if not values:
        raise V3StatisticsError("分布统计输入为空")
    array = np.asarray(values, dtype=np.float64)
    if not np.isfinite(array).all():
        raise V3StatisticsError("分布统计含 NaN/Inf")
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
    if matrices.ndim != 3 or matrices.shape[1:] != (4, 4):
        raise V3StatisticsError("相关矩阵年度 stack 必须为 M×4×4")
    if not np.isfinite(matrices).all():
        raise V3StatisticsError("相关矩阵年度 stack 含 NaN/Inf")
    return {
        "monthly_mean_matrix": np.mean(matrices, axis=0).tolist(),
        "q10_matrix": np.quantile(matrices, 0.10, axis=0).tolist(),
        "q90_matrix": np.quantile(matrices, 0.90, axis=0).tolist(),
        "first_to_last_drift": (matrices[-1] - matrices[0]).tolist(),
    }


def _atomic_exact(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_file():
        if path.read_bytes() != content:
            raise V3StatisticsError(f"既有年度统计产物内容漂移: {path}")
        return
    temporary = path.with_name(
        f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp"
    )
    try:
        with temporary.open("wb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
        directory = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        temporary.unlink(missing_ok=True)


def _atomic_json_exact(path: Path, value: Mapping[str, Any]) -> None:
    _atomic_exact(
        path,
        (
            json.dumps(
                value,
                ensure_ascii=False,
                sort_keys=True,
                indent=2,
                allow_nan=False,
            )
            + "\n"
        ).encode("utf-8"),
    )


class V3AnnualStatistics(V3ConfigBound):
    """从冻结 annual checkpoint 与 12 个月 v3 trace 生成可审计统计。"""

    def __init__(
        self,
        cfg: V3ProjectConfig,
        *,
        checkpoint: V3CheckpointManager,
        align_report_path: str | Path | None = None,
    ) -> None:
        super().__init__(cfg)
        self._checkpoint = checkpoint
        self._align_report_path = (
            Path(align_report_path)
            if align_report_path is not None
            else cfg.source_path.parent / "ALIGN_REPORT_2022_v3.0.0.md"
        )

    def build_2022(
        self,
        cfg: V3ProjectConfig,
        *,
        inference_state: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        self.require_config(cfg)
        annual = self._checkpoint.load_annual_checkpoint(cfg)
        state = (
            dict(inference_state)
            if inference_state is not None
            else self._checkpoint.load_inference_resume(cfg)
        )
        if state is None or state.get("status") != "V3_2022_INFERENCE_COMPLETE":
            raise V3StatisticsError("2022 inference 尚未完整完成")
        if state.get("prompt_context_hash") != annual["prompt_state"]["context_hash"]:
            raise V3StatisticsError("2022 inference/annual Prompt hash 漂移")
        monthly = list(state.get("monthly_traces") or [])
        expected_months = int(
            cfg.get(cfg, "evaluation.annual_statistics.monthly_coverage")
        )
        expected_targets = tuple(
            f"{int(cfg.get(cfg, 'data.windows.inference.year')):04d}-{int(month):02d}"
            for month in cfg.get(cfg, "data.windows.inference.target_months")
        )
        observed_targets = tuple(str(item["target_month"]) for item in monthly)
        if len(monthly) != expected_months or observed_targets != expected_targets:
            raise V3StatisticsError(
                "2022 月度 trace 非完整严格时间序列: "
                f"observed={observed_targets}, expected={expected_targets}"
            )

        bundles = [self._load_month(cfg, item) for item in monthly]
        traces = [item["trace"] for item in bundles]
        catalogs = [item["catalog"] for item in bundles]
        loss_distribution = self._loss_distribution(cfg, traces)
        view_distribution = self._view_distribution(cfg, traces)
        correlations = self._correlations(cfg, traces)
        alpha_coverage = self._alpha_coverage(cfg, traces)
        beta_statistics = self._beta_statistics(cfg, monthly, traces)
        residuals = self._residual_statistics(cfg, traces, catalogs)
        attribution = self._attribution_statistics(cfg, traces)
        tools, citations = self._tool_and_citation_statistics(cfg, traces)
        errors = self._runtime_errors(cfg, traces)
        business_distribution = self._business_distribution(cfg, monthly)
        validation_gap = self._validation_gap(
            cfg,
            annual=annual,
            monthly=monthly,
        )
        node_learning = self._node_learning(
            cfg,
            annual=annual,
            alpha_coverage=alpha_coverage,
            beta_statistics=beta_statistics,
            attribution=attribution,
        )
        coverage = self._coverage(cfg, monthly)
        trace_hashes = [str(item["trace_hash"]) for item in monthly]
        status = str(cfg.get(cfg, "project.post_inference_stop_status"))
        core = {
            "schema_version": "agent_prompt_network_annual_statistics.v3",
            "year": int(cfg.get(cfg, "evaluation.annual_statistics.year")),
            "status": status,
            "config_hash": cfg.config_hash,
            "run_identity_hash": self._checkpoint.identity_hash,
            "approval_artifact_hash": str(state["approval_artifact_hash"]),
            "annual_checkpoint_hash": str(state["annual_checkpoint_hash"]),
            "annual_checkpoint_file_hash": str(
                state["annual_checkpoint_file_hash"]
            ),
            "prompt_context_hash": str(state["prompt_context_hash"]),
            "monthly": monthly,
            "coverage": coverage,
            "loss_distribution": loss_distribution,
            "view_distance_distribution": view_distribution,
            "correlations": correlations,
            "alpha_dynamic_coverage": alpha_coverage,
            "beta_statistics": beta_statistics,
            "residuals": residuals,
            "attribution": attribution,
            "tools": tools,
            "citation_completeness": citations,
            "errors": errors,
            "business_score_distribution": business_distribution,
            "validation_generalization_gap": validation_gap,
            "node_prompt_learning": node_learning,
            "training_observability": {
                "history": list(annual.get("training_history") or []),
                "best_epoch": int(annual["best_epoch"]),
                "best_validation_score": float(
                    annual["best_validation_score"]
                ),
                "patience": int(annual["patience"]),
                "stop_reason": str(annual["stop_reason"]),
            },
            "trace_hash_sequence_hash": _hash_json(trace_hashes),
        }
        result = {**core, "statistics_hash": _hash_json(core)}
        output_path = self._checkpoint.root / "statistics_2022.v3.json"
        _atomic_json_exact(output_path, result)
        report = self._render_align_report(cfg, result, output_path)
        _atomic_exact(self._align_report_path, report.encode("utf-8"))
        completion_core = {
            "schema_version": "agent_prompt_network_formal_stop.v3",
            "status": status,
            "config_hash": cfg.config_hash,
            "run_identity_hash": self._checkpoint.identity_hash,
            "statistics_path": str(output_path),
            "statistics_hash": result["statistics_hash"],
            "align_report_path": str(self._align_report_path),
            "align_report_hash": hashlib.sha256(report.encode("utf-8")).hexdigest(),
            "annual_checkpoint_path": str(
                self._checkpoint.annual_checkpoint_path(cfg)
            ),
        }
        completion = {
            **completion_core,
            "completion_hash": _hash_json(completion_core),
        }
        _atomic_json_exact(self._checkpoint.root / "formal_stop.v3.json", completion)
        return result

    def _load_month(
        self,
        cfg: V3ProjectConfig,
        summary: Mapping[str, Any],
    ) -> dict[str, Any]:
        self.require_config(cfg)
        trace = self._checkpoint.load_inference_window_trace(
            cfg,
            summary["trace_reference"],
        )
        if trace.get("trace_hash") != summary.get("trace_hash"):
            raise V3StatisticsError("monthly trace_hash/reference 漂移")
        business = self._checkpoint.load_inference_evaluation_artifact(
            cfg,
            summary["business_score_reference"],
        )
        if business != summary.get("business_score"):
            raise V3StatisticsError("monthly business score/reference 漂移")
        catalog = self._checkpoint.load_inference_evaluation_artifact(
            cfg,
            summary["teacher_atom_catalog_reference"],
        )
        if catalog.get("window_id") != summary.get("window_id"):
            raise V3StatisticsError("teacher atom catalog/window_id 漂移")
        return {"trace": trace, "business": business, "catalog": catalog}

    def _loss_distribution(
        self,
        cfg: V3ProjectConfig,
        traces: Sequence[Mapping[str, Any]],
    ) -> dict[str, Any]:
        self.require_config(cfg)
        result = {
            key: _distribution(
                [float(trace["rich_loss"]["component_losses"][key]) for trace in traces]
            )
            for key in ("alpha", "reaction_residual", "diversity")
        }
        result["total"] = _distribution(
            [float(trace["rich_loss"]["total_loss"]) for trace in traces]
        )
        return result

    def _view_distribution(
        self,
        cfg: V3ProjectConfig,
        traces: Sequence[Mapping[str, Any]],
    ) -> dict[str, Any]:
        self.require_config(cfg)
        return {
            view: _distribution(
                [
                    float(
                        trace["rich_loss"]["alpha_precision"]
                        ["mean_nearest_component_distance"][view]
                    )
                    for trace in traces
                ]
            )
            for view in ("semantic", "logic", "evidence", "style")
        }

    def _correlations(
        self,
        cfg: V3ProjectConfig,
        traces: Sequence[Mapping[str, Any]],
    ) -> dict[str, Any]:
        self.require_config(cfg)
        keys = {
            "alpha_raw": "alpha_raw_correlation",
            "beta_raw": "beta_raw_correlation",
            "alpha_residual": "alpha_residual_correlation",
            "beta_residual": "beta_residual_correlation",
        }
        return {
            label: _matrix_statistics(
                [trace["rich_loss"]["diversity"][key] for trace in traces]
            )
            for label, key in keys.items()
        }

    def _alpha_coverage(
        self,
        cfg: V3ProjectConfig,
        traces: Sequence[Mapping[str, Any]],
    ) -> dict[str, Any]:
        self.require_config(cfg)
        annual: Counter[str] = Counter()
        monthly: list[dict[str, Any]] = []
        for trace in traces:
            counts: Counter[str] = Counter(
                str(item["nearest_alpha_id"])
                for item in trace["rich_loss"]["alpha_precision"]["report_matches"]
            )
            annual.update(counts)
            monthly.append(
                {
                    "target_month": trace["window"]["target_month"],
                    "nearest_report_count_by_alpha": dict(sorted(counts.items())),
                }
            )
        return {
            "annual_nearest_report_count_by_alpha": dict(sorted(annual.items())),
            "monthly": monthly,
            "fixed_role_interpretation_allowed": False,
        }

    def _beta_statistics(
        self,
        cfg: V3ProjectConfig,
        monthly: Sequence[Mapping[str, Any]],
        traces: Sequence[Mapping[str, Any]],
    ) -> dict[str, Any]:
        self.require_config(cfg)
        rows = []
        responsibility: defaultdict[str, list[float]] = defaultdict(list)
        marginal_values = []
        entropy_values = []
        collapse_values = []
        for summary, trace in zip(monthly, traces, strict=True):
            diversity = trace["rich_loss"]["diversity"]
            beta_ids = list(map(str, diversity["beta_ids"]))
            means = list(map(float, diversity["beta_mean_responsibility"]))
            distribution = list(
                map(float, diversity["beta_responsibility_distribution"])
            )
            if not (len(beta_ids) == len(means) == len(distribution) == 4):
                raise V3StatisticsError("Beta 责任向量必须为 4 维")
            for beta_id, value in zip(beta_ids, means, strict=True):
                responsibility[beta_id].append(value)
            reaction_atoms = trace["rich_loss"]["reaction_atoms"]
            marginal = float(
                fmean(
                    float(item["beta_marginal_improvement"])
                    for item in reaction_atoms
                )
            )
            entropy = float(diversity["beta_responsibility_entropy"])
            collapse = float(diversity["beta_collapse"])
            marginal_values.append(marginal)
            entropy_values.append(entropy)
            collapse_values.append(collapse)
            rows.append(
                {
                    "target_month": summary["target_month"],
                    "beta_ids": beta_ids,
                    "mean_responsibility": means,
                    "responsibility_distribution": distribution,
                    "entropy": entropy,
                    "normalized_entropy": float(
                        diversity["beta_normalized_entropy"]
                    ),
                    "collapse": collapse,
                    "mean_marginal_improvement": marginal,
                }
            )
        collapse_rank = sorted(
            (
                {
                    "target_month": row["target_month"],
                    "collapse": row["collapse"],
                    "normalized_entropy": row["normalized_entropy"],
                }
                for row in rows
            ),
            key=lambda item: (-item["collapse"], item["target_month"]),
        )
        return {
            "monthly": rows,
            "annual_mean_responsibility_by_beta": {
                key: float(fmean(values))
                for key, values in sorted(responsibility.items())
            },
            "entropy_distribution": _distribution(entropy_values),
            "marginal_improvement_distribution": _distribution(marginal_values),
            "collapse_distribution": _distribution(collapse_values),
            "collapse_months_ranked_desc": collapse_rank,
            "collapse_threshold_applied": False,
        }

    def _residual_statistics(
        self,
        cfg: V3ProjectConfig,
        traces: Sequence[Mapping[str, Any]],
        catalogs: Sequence[Mapping[str, Any]],
    ) -> dict[str, Any]:
        self.require_config(cfg)
        by_type: Counter[str] = Counter()
        by_section: Counter[str] = Counter()
        concepts: defaultdict[str, list[float]] = defaultdict(list)
        residual_values = []
        uncovered = []
        for trace, catalog in zip(traces, catalogs, strict=True):
            reaction = {
                str(item["atom_id"]): item
                for item in trace["rich_loss"]["reaction_atoms"]
            }
            for atom in catalog["atoms"]:
                atom_id = str(atom["atom_id"])
                result = reaction.get(atom_id)
                if result is None:
                    raise V3StatisticsError("catalog atom 缺 reaction result")
                distance = float(result["joint_residual"])
                by_type[str(atom["atom_type"])] += 1
                by_section[str(atom["section"])] += 1
                concept = str(atom.get("standardized_concept") or "")[:320]
                if concept:
                    concepts[concept].append(distance)
                residual_values.append(distance)
                if bool(result["fully_uncovered"]):
                    uncovered.append(
                        {
                            "target_month": trace["window"]["target_month"],
                            "atom_id": atom_id,
                            "atom_type": str(atom["atom_type"]),
                            "section": str(atom["section"]),
                            "standardized_concept": concept,
                            "joint_residual": distance,
                        }
                    )
        patterns = sorted(
            (
                {
                    "standardized_concept": concept,
                    "count": len(values),
                    "mean_joint_residual": float(fmean(values)),
                    "max_joint_residual": float(max(values)),
                }
                for concept, values in concepts.items()
            ),
            key=lambda item: (
                -item["mean_joint_residual"],
                -item["count"],
                item["standardized_concept"],
            ),
        )[:50]
        return {
            "by_atom_type": dict(sorted(by_type.items())),
            "by_section": dict(sorted(by_section.items())),
            "joint_residual_distribution": _distribution(residual_values),
            "fully_uncovered_count": len(uncovered),
            "fully_uncovered_atoms": uncovered,
            "top_uncovered_patterns": patterns,
        }

    def _attribution_statistics(
        self,
        cfg: V3ProjectConfig,
        traces: Sequence[Mapping[str, Any]],
    ) -> dict[str, Any]:
        self.require_config(cfg)
        workflow_to_alpha: Counter[str] = Counter()
        alpha_to_beta: Counter[str] = Counter()
        beta_to_atom: Counter[str] = Counter()
        unused_blocks: Counter[str] = Counter()
        unused_claims: Counter[str] = Counter()
        monthly = []
        for trace in traces:
            value = trace["rich_loss"]["attribution"]
            if value.get("contract_errors"):
                raise V3StatisticsError("attribution 存在 contract_errors")
            for row in value["workflow_block_to_alpha_claim"]:
                for node_id in row["source_node_ids"]:
                    workflow_to_alpha[str(node_id)] += len(row["alpha_claim_ids"])
            for claim_id, conflicts in value["alpha_claim_to_beta_conflict"].items():
                alpha_prefix = str(claim_id).split("_c", maxsplit=1)[0]
                alpha_to_beta[alpha_prefix] += len(conflicts)
            for beta_id, atoms in value["beta_conflict_to_teacher_atom"].items():
                beta_to_atom[str(beta_id)] += len(atoms)
            unused_blocks.update(map(str, value["unused_anonymous_block_ids"]))
            unused_claims.update(map(str, value["unused_alpha_claim_ids"]))
            monthly.append(
                {
                    "target_month": trace["window"]["target_month"],
                    "workflow_block_rows": len(
                        value["workflow_block_to_alpha_claim"]
                    ),
                    "alpha_claim_count": len(
                        value["alpha_claim_to_beta_conflict"]
                    ),
                    "beta_conflict_count": len(
                        value["beta_conflict_to_teacher_atom"]
                    ),
                    "unused_block_count": len(
                        value["unused_anonymous_block_ids"]
                    ),
                    "unused_claim_count": len(value["unused_alpha_claim_ids"]),
                }
            )
        return {
            "monthly": monthly,
            "workflow_node_to_alpha_claim_count": dict(
                sorted(workflow_to_alpha.items())
            ),
            "alpha_namespace_to_beta_conflict_count": dict(
                sorted(alpha_to_beta.items())
            ),
            "beta_conflict_to_atom_count": dict(sorted(beta_to_atom.items())),
            "unused_block_window_count": dict(sorted(unused_blocks.items())),
            "unused_claim_window_count": dict(sorted(unused_claims.items())),
        }

    def _tool_and_citation_statistics(
        self,
        cfg: V3ProjectConfig,
        traces: Sequence[Mapping[str, Any]],
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        self.require_config(cfg)
        stats: Counter[str] = Counter()
        citations: Counter[str] = Counter()
        months_with_news: set[str] = set()
        for trace in traces:
            month = str(trace["window"]["target_month"])
            for invocation in trace["invocation_summaries"]:
                stats["model_calls"] += 1
                stats["commands"] += int(invocation.get("command_count") or 0)
                stats["retry_attempts"] += max(
                    0,
                    int(invocation.get("attempt_count") or 1) - 1,
                )
                for event in invocation.get("mcp_events") or []:
                    stats["news_calls"] += 1
                    if int(event.get("result_count") or 0) > 0:
                        stats["news_hits"] += 1
                    if bool(event.get("time_violation")):
                        stats["news_time_violations"] += 1
                    months_with_news.add(month)
            for output in trace["workflow_outputs"]:
                citations["workflow_output_count"] += 1
                if output.get("source_document_hashes"):
                    citations["workflow_with_document_citation"] += 1
            for output in trace["alpha_outputs"]:
                citations["alpha_output_count"] += 1
                if output.get("evidence_refs") or output.get("causal_refs"):
                    citations["alpha_with_fusion_refs"] += 1
            beta = trace.get("beta_output") or {}
            for conflict in beta.get("conflicts") or []:
                citations["beta_conflict_count"] += 1
                if conflict.get("alpha_claim_refs"):
                    citations["beta_with_alpha_refs"] += 1
        news_calls = stats["news_calls"]
        result = {
            **dict(sorted(stats.items())),
            "news_call_rate_per_workflow_activation": (
                news_calls / (len(traces) * 8) if traces else 0.0
            ),
            "news_hit_rate": (
                stats["news_hits"] / news_calls if news_calls else 0.0
            ),
            "months_with_news": sorted(months_with_news),
            "news_stateful": False,
        }
        citation = {
            **dict(sorted(citations.items())),
            "workflow_document_citation_rate": (
                citations["workflow_with_document_citation"]
                / citations["workflow_output_count"]
                if citations["workflow_output_count"]
                else 0.0
            ),
            "alpha_fusion_reference_rate": (
                citations["alpha_with_fusion_refs"]
                / citations["alpha_output_count"]
                if citations["alpha_output_count"]
                else 0.0
            ),
            "beta_alpha_reference_rate": (
                citations["beta_with_alpha_refs"]
                / citations["beta_conflict_count"]
                if citations["beta_conflict_count"]
                else 0.0
            ),
            "news_citation_separately_identifiable": False,
        }
        return result, citation

    def _runtime_errors(
        self,
        cfg: V3ProjectConfig,
        traces: Sequence[Mapping[str, Any]],
    ) -> dict[str, Any]:
        self.require_config(cfg)
        call_ids = {
            str(invocation["call_id"])
            for trace in traces
            for invocation in trace["invocation_summaries"]
        }
        ledgers: dict[str, Mapping[str, Any]] = {}
        for path in (self._checkpoint.root / "calls").glob("*/*/*.attempts.json"):
            try:
                value = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise V3StatisticsError(f"attempt ledger 非法: {path}") from exc
            if not isinstance(value, dict):
                raise V3StatisticsError(f"attempt ledger 顶层非法: {path}")
            observed_hash = str(value.get("ledger_hash") or "")
            unsigned = dict(value)
            unsigned.pop("ledger_hash", None)
            if observed_hash != _hash_json(unsigned):
                raise V3StatisticsError(f"attempt ledger 自哈希失败: {path}")
            call_id = str(value.get("call_id") or "")
            if call_id in call_ids:
                if call_id in ledgers:
                    raise V3StatisticsError(f"逻辑调用存在重复 ledger: {call_id}")
                ledgers[call_id] = value
        missing = sorted(call_ids - set(ledgers))
        if missing:
            raise V3StatisticsError(
                f"2022 runtime ledger 不完整: missing={missing[:5]}, count={len(missing)}"
            )
        status_counts: Counter[str] = Counter()
        class_counts: Counter[str] = Counter()
        categories: Counter[str] = Counter()
        for value in ledgers.values():
            for attempt in value.get("attempts") or []:
                status = str(attempt.get("status") or "unknown")
                if status == "success":
                    continue
                error_class = str(attempt.get("error_class") or "unknown")
                status_counts[status] += 1
                class_counts[error_class] += 1
                normalized = f"{status} {attempt.get('validation_error', '')}".lower()
                if "schema" in normalized or "semantic" in normalized:
                    categories["schema_or_semantic"] += 1
                if "sandbox" in normalized or "forbidden" in normalized:
                    categories["sandbox_or_policy"] += 1
                if "timeout" in normalized:
                    categories["timeout"] += 1
                if any(
                    token in normalized
                    for token in ("provider", "quota", "rate limit", "overloaded")
                ):
                    categories["provider"] += 1
        return {
            "ledger_count": len(ledgers),
            "expected_logical_call_count": len(call_ids),
            "failed_attempt_count": sum(status_counts.values()),
            "status_counts": dict(sorted(status_counts.items())),
            "error_class_counts": dict(sorted(class_counts.items())),
            "category_counts": dict(sorted(categories.items())),
        }

    def _business_distribution(
        self,
        cfg: V3ProjectConfig,
        monthly: Sequence[Mapping[str, Any]],
    ) -> dict[str, Any]:
        self.require_config(cfg)
        return {
            field: _distribution(
                [float(item["business_score"][field]) for item in monthly]
            )
            for field in (
                "logic_reconstruction",
                "core_conflict",
                "data_coverage",
                "causal_edge",
                "complete_chain",
                "condition_and_failure",
                "total",
            )
        }

    def _validation_gap(
        self,
        cfg: V3ProjectConfig,
        *,
        annual: Mapping[str, Any],
        monthly: Sequence[Mapping[str, Any]],
    ) -> dict[str, Any]:
        self.require_config(cfg)
        best_epoch = int(annual["best_epoch"])
        history = [
            item
            for item in annual.get("training_history") or []
            if int(item["epoch"]) == best_epoch
        ]
        if len(history) != 1:
            raise V3StatisticsError("training history 缺 best epoch 唯一记录")
        validation = history[0]["validation"]
        result = {}
        for key in ("alpha", "reaction_residual", "diversity"):
            validation_mean = float(validation["mean_component_losses"][key])
            inference_mean = float(
                fmean(float(item["component_losses"][key]) for item in monthly)
            )
            result[key] = {
                "validation_mean": validation_mean,
                "inference_mean": inference_mean,
                "inference_minus_validation": inference_mean - validation_mean,
            }
        validation_total = float(validation["mean_total_loss"])
        inference_total = float(fmean(float(item["total_loss"]) for item in monthly))
        result["total"] = {
            "validation_mean": validation_total,
            "inference_mean": inference_total,
            "inference_minus_validation": inference_total - validation_total,
        }
        validation_business = validation.get("mean_business_score")
        if not isinstance(validation_business, Mapping):
            raise V3StatisticsError("best validation 缺外部业务评分")
        for key in (
            "logic_reconstruction",
            "core_conflict",
            "data_coverage",
            "total",
        ):
            validation_mean = float(validation_business[key])
            inference_mean = float(
                fmean(float(item["business_score"][key]) for item in monthly)
            )
            result[f"business_{key}"] = {
                "validation_mean": validation_mean,
                "inference_mean": inference_mean,
                "inference_minus_validation": inference_mean - validation_mean,
            }
        return result

    def _node_learning(
        self,
        cfg: V3ProjectConfig,
        *,
        annual: Mapping[str, Any],
        alpha_coverage: Mapping[str, Any],
        beta_statistics: Mapping[str, Any],
        attribution: Mapping[str, Any],
    ) -> dict[str, Any]:
        self.require_config(cfg)
        accepted = list(annual.get("prompt_patch_history") or [])
        attempted = list(annual.get("attempted_prompt_patch_history") or [])
        patch_counts: Counter[str] = Counter()
        applied_counts: Counter[str] = Counter()
        for row in attempted:
            node = str(row["node_id"])
            patch_counts[node] += 1
            if bool(row.get("applied")):
                applied_counts[node] += 1
        workflow_contribution = dict(
            attribution["workflow_node_to_alpha_claim_count"]
        )
        alpha_contribution = dict(
            alpha_coverage["annual_nearest_report_count_by_alpha"]
        )
        beta_contribution = dict(
            beta_statistics["annual_mean_responsibility_by_beta"]
        )
        observed_nodes = set(patch_counts) | set(workflow_contribution) | set(
            alpha_contribution
        )
        low_observation = sorted(
            node
            for node in observed_nodes
            if float(
                workflow_contribution.get(
                    node,
                    alpha_contribution.get(node, 0.0),
                )
            )
            == 0.0
        )
        return {
            "accepted_prompt_patch_history": accepted,
            "attempted_prompt_patch_history": attempted,
            "attempted_patch_count_by_node": dict(sorted(patch_counts.items())),
            "applied_patch_count_by_node": dict(sorted(applied_counts.items())),
            "workflow_contribution": workflow_contribution,
            "alpha_dynamic_report_coverage": alpha_contribution,
            "beta_mean_responsibility": beta_contribution,
            "low_observation_or_contribution_nodes": low_observation,
            "invalidation_signals": {
                "unused_block_window_count": attribution[
                    "unused_block_window_count"
                ],
                "unused_claim_window_count": attribution[
                    "unused_claim_window_count"
                ],
                "beta_collapse_months_ranked": beta_statistics[
                    "collapse_months_ranked_desc"
                ],
            },
        }

    def _coverage(
        self,
        cfg: V3ProjectConfig,
        monthly: Sequence[Mapping[str, Any]],
    ) -> dict[str, Any]:
        self.require_config(cfg)
        records = sum(
            sum(map(int, item["input_record_counts"].values())) for item in monthly
        )
        truncated = sum(int(item["truncated_record_count"]) for item in monthly)
        source_tokens = sum(
            int(item["input_source_estimated_tokens"]) for item in monthly
        )
        visible_tokens = sum(
            int(item["input_visible_estimated_tokens"]) for item in monthly
        )
        return {
            "months": len(monthly),
            "empty_teacher_months": [
                item["target_month"]
                for item in monthly
                if int(item["teacher_report_count"]) == 0
            ],
            "teacher_report_count": sum(
                int(item["teacher_report_count"]) for item in monthly
            ),
            "teacher_atom_count": sum(
                int(item["teacher_atom_count"]) for item in monthly
            ),
            "input_record_count": records,
            "truncated_record_count": truncated,
            "truncated_record_rate": truncated / records if records else 0.0,
            "source_estimated_tokens": source_tokens,
            "visible_estimated_tokens": visible_tokens,
            "token_truncation_rate": (
                1.0 - visible_tokens / source_tokens if source_tokens else 0.0
            ),
            "sandbox_command_count": sum(
                int(item["command_count"]) for item in monthly
            ),
        }

    def _render_align_report(
        self,
        cfg: V3ProjectConfig,
        statistics: Mapping[str, Any],
        output_path: Path,
    ) -> str:
        self.require_config(cfg)
        loss = statistics["loss_distribution"]
        business = statistics["business_score_distribution"]
        coverage = statistics["coverage"]
        errors = statistics["errors"]
        tools = statistics["tools"]
        lines = [
            "# Agent Market Research Training — 2022 v3 对齐报告",
            "",
            f"- 状态：`{statistics['status']}`",
            f"- config hash：`{statistics['config_hash']}`",
            f"- run identity：`{statistics['run_identity_hash']}`",
            f"- Prompt checkpoint：`{statistics['prompt_context_hash']}`",
            f"- 年度统计：`{output_path}`",
            "",
            "## 覆盖与运行合同",
            "",
            f"- 2022 月份：{coverage['months']} / 12；空 teacher 月：{coverage['empty_teacher_months']}",
            f"- teacher 报告 / atom：{coverage['teacher_report_count']} / {coverage['teacher_atom_count']}",
            f"- 输入记录：{coverage['input_record_count']}；token 截断率：{coverage['token_truncation_rate']:.4%}",
            f"- sandbox 命令：{coverage['sandbox_command_count']}；news MCP：{tools.get('news_calls', 0)}",
            f"- runtime ledger：{errors['ledger_count']} / {errors['expected_logical_call_count']}；失败尝试：{errors['failed_attempt_count']}",
            "",
            "## Loss 与业务分",
            "",
            "| 指标 | 年均 | 中位数 | q10 | q90 |",
            "|---|---:|---:|---:|---:|",
        ]
        for key in ("alpha", "reaction_residual", "diversity", "total"):
            row = loss[key]
            lines.append(
                f"| L_{key} | {row['mean']:.6f} | {row['median']:.6f} | {row['q10']:.6f} | {row['q90']:.6f} |"
            )
        for key in (
            "logic_reconstruction",
            "core_conflict",
            "data_coverage",
            "total",
        ):
            row = business[key]
            lines.append(
                f"| S_{key} | {row['mean']:.6f} | {row['median']:.6f} | {row['q10']:.6f} | {row['q90']:.6f} |"
            )
        lines.extend(
            [
                "",
                "## 停止点",
                "",
                "2022 未见推理与统计已经闭合。按 SPEC v3.0.0，本轮停在 post-2022 alignment；未自动滚动到 2023，也未修改 accepted Prompt。",
                "",
            ]
        )
        return "\n".join(lines)

