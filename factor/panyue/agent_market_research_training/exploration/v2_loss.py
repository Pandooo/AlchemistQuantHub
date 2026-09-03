"""v2 RichLossBundle：动态多报告匹配、原子残差与 alpha/beta 全相关矩阵。"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from collections.abc import Sequence
from typing import Any, Protocol

import numpy as np

from .v2_config import V2ConfigBound, V2ProjectConfig
from .v2_types import (
    V2GenerationOutput,
    V2ResidualItem,
    V2RichLossBundle,
    V2SemanticOutput,
    V2WindowTeacherPack,
)


class V2LossError(RuntimeError):
    """向量、报告、动态匹配或 RichLossBundle 合同失败。"""


class V2EmbeddingSource(Protocol):
    def encode(
        self,
        cfg: V2ProjectConfig,
        texts: Sequence[str],
    ) -> np.ndarray: ...


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _hash_json(value: Any) -> str:
    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _unit_rows(values: np.ndarray) -> np.ndarray:
    vectors = np.asarray(values, dtype=np.float32)
    if vectors.ndim != 2 or not np.isfinite(vectors).all():
        raise V2LossError("embedding 必须为有限二维矩阵")
    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    if np.any(norms <= 0):
        raise V2LossError("embedding 含零范数")
    return (vectors / norms).astype(np.float32, copy=False)


def _cosine_matrix(values: np.ndarray) -> np.ndarray:
    unit = _unit_rows(values)
    result = np.clip(unit @ unit.T, -1.0, 1.0).astype(np.float32)
    np.fill_diagonal(result, 1.0)
    return result


def _off_diagonal_squared_mean(values: np.ndarray) -> float:
    if values.shape[0] < 2:
        return 0.0
    upper = values[np.triu_indices(values.shape[0], k=1)]
    return float(np.mean(np.square(upper, dtype=np.float32)))


class V2RichLossEvaluator(V2ConfigBound):
    """确定性 evaluator；LLM 不参与向量计算和标量聚合。"""

    def __init__(
        self,
        cfg: V2ProjectConfig,
        *,
        teacher_embeddings: V2EmbeddingSource,
        generated_embeddings: V2EmbeddingSource,
    ) -> None:
        super().__init__(cfg)
        self._teacher_embeddings = teacher_embeddings
        self._generated_embeddings = generated_embeddings

    def evaluate(
        self,
        cfg: V2ProjectConfig,
        *,
        window_id: str,
        generation_outputs: Sequence[V2GenerationOutput],
        teacher_pack: V2WindowTeacherPack,
        semantic_outputs: Sequence[V2SemanticOutput],
    ) -> V2RichLossBundle:
        self.require_config(cfg)
        heads = tuple(generation_outputs)
        expected_heads = int(cfg.get("workflow.generation.nodes_per_layer"))
        if len(heads) != expected_heads:
            raise V2LossError(
                f"generation heads 应为 {expected_heads}，实际 {len(heads)}"
            )
        if len({item.node_id for item in heads}) != len(heads):
            raise V2LossError("generation node_id 重复")
        if teacher_pack.window_id != window_id:
            raise V2LossError("teacher_pack.window_id 不一致")
        if not teacher_pack.reports:
            raise V2LossError("目标窗口没有 teacher-eligible 报告")

        alpha_vectors = _unit_rows(
            self._generated_embeddings.encode(
                cfg,
                [item.alpha_text for item in heads],
            )
        )
        beta_vectors = _unit_rows(
            self._generated_embeddings.encode(
                cfg,
                [item.beta_text for item in heads],
            )
        )
        combined_vectors = _unit_rows(
            self._generated_embeddings.encode(
                cfg,
                [item.combined_text for item in heads],
            )
        )

        atom_texts: list[str] = []
        atom_report_rows: list[tuple[int, int]] = []
        atom_objects = []
        report_ranges: list[tuple[int, int]] = []
        for report_index, report in enumerate(teacher_pack.reports):
            start = len(atom_texts)
            if not report.atoms:
                raise V2LossError(
                    f"teacher report 没有 meaningful atoms: {report.document_id_hash}"
                )
            for atom_index, atom in enumerate(report.atoms):
                atom_texts.append(atom.text)
                atom_report_rows.append((report_index, atom_index))
                atom_objects.append(atom)
            report_ranges.append((start, len(atom_texts)))
        atom_vectors = _unit_rows(
            self._teacher_embeddings.encode(cfg, atom_texts)
        )
        report_vectors: list[np.ndarray] = []
        for start, end in report_ranges:
            mean = np.mean(atom_vectors[start:end], axis=0, dtype=np.float32)
            norm = float(np.linalg.norm(mean))
            if not np.isfinite(norm) or norm <= 0:
                raise V2LossError("teacher report mean embedding 非法")
            report_vectors.append((mean / norm).astype(np.float32))
        teacher_report_vectors = np.stack(report_vectors, axis=0)

        # normalized embedding 的逐维 MSE；动态 nearest head 不形成持久标签。
        raw_report_mse = np.mean(
            np.square(
                teacher_report_vectors[:, None, :] - combined_vectors[None, :, :],
                dtype=np.float32,
            ),
            axis=2,
        )
        dimension_scale = int(cfg.get("loss.semantic_mse.dimension_scale"))
        if dimension_scale != int(cfg.get("models.embedding.output_dimension")):
            raise V2LossError("semantic MSE dimension scale 与 embedding 维数漂移")
        report_distance = raw_report_mse * np.float32(dimension_scale)
        nearest_report_heads = np.argmin(report_distance, axis=1)
        semantic_loss = float(
            np.mean(
                report_distance[
                    np.arange(len(report_distance)),
                    nearest_report_heads,
                ]
            )
        )
        raw_semantic_mse = float(
            np.mean(
                raw_report_mse[
                    np.arange(len(raw_report_mse)),
                    nearest_report_heads,
                ]
            )
        )

        atom_cosine = np.clip(atom_vectors @ combined_vectors.T, -1.0, 1.0)
        atom_distance = (1.0 - atom_cosine).astype(np.float32)
        nearest_atom_heads = np.argmin(atom_distance, axis=1)
        nearest_atom_distance = atom_distance[
            np.arange(len(atom_distance)), nearest_atom_heads
        ]
        residual_loss = float(np.mean(nearest_atom_distance))
        residual_items = tuple(
            V2ResidualItem(
                atom_id=atom.atom_id,
                section=atom.section,
                atom_type=atom.atom_type,
                nearest_head_id=heads[int(nearest_atom_heads[row])].node_id,
                distance=float(nearest_atom_distance[row]),
                text=atom.text,
                standardized_concept=atom.standardized_concept,
            )
            for row, atom in enumerate(atom_objects)
        )

        alpha_correlation = _cosine_matrix(alpha_vectors)
        beta_correlation = _cosine_matrix(beta_vectors)
        correlation_loss = float(
            (
                _off_diagonal_squared_mean(alpha_correlation)
                + _off_diagonal_squared_mean(beta_correlation)
            )
            / 2.0
        )
        weights = cfg.get("loss.weights")
        component_losses = {
            "semantic_mse": semantic_loss,
            "residual": residual_loss,
            "correlation": correlation_loss,
        }
        total_loss = float(
            component_losses["semantic_mse"] * float(weights["semantic_mse"])
            + component_losses["residual"] * float(weights["residual"])
            + component_losses["correlation"] * float(weights["correlation"])
        )

        head_ids = [item.node_id for item in heads]
        report_assignments = []
        for report_index, report in enumerate(teacher_pack.reports):
            head_index = int(nearest_report_heads[report_index])
            start, end = report_ranges[report_index]
            report_assignments.append(
                {
                    "teacher_report_id_hash": report.document_id_hash,
                    "head_distances": {
                        head_ids[index]: float(
                            report_distance[report_index, index]
                        )
                        for index in range(len(heads))
                    },
                    "head_raw_component_mse": {
                        head_ids[index]: float(
                            raw_report_mse[report_index, index]
                        )
                        for index in range(len(heads))
                    },
                    "nearest_head_id": head_ids[head_index],
                    "nearest_head_distance": float(
                        report_distance[report_index, head_index]
                    ),
                    "nearest_head_raw_component_mse": float(
                        raw_report_mse[report_index, head_index]
                    ),
                    "atom_count": end - start,
                    "matched_atom_ids": [
                        atom_objects[row].atom_id for row in range(start, end)
                    ],
                    "unmatched_atom_ids": [],
                }
            )
        semantic_mse = {
            "unit": str(cfg.get("loss.semantic_mse.unit")),
            "metric": str(cfg.get("loss.semantic_mse.metric")),
            "raw_audit_metric": str(
                cfg.get("loss.semantic_mse.raw_audit_metric")
            ),
            "dimension_scale": dimension_scale,
            "equivalent_metric": str(
                cfg.get("loss.semantic_mse.equivalent_metric")
            ),
            "assignment": str(
                cfg.get("loss.semantic_mse.multi_report_assignment")
            ),
            "persistent_head_label": False,
            "reports": report_assignments,
            "mean_nearest_report_mse": semantic_loss,
            "mean_nearest_raw_component_mse": raw_semantic_mse,
        }

        semantic_ids = {item.node_id for item in semantic_outputs}
        citation_counts: Counter[str] = Counter()
        invalid_semantic_refs: dict[str, list[str]] = {}
        head_attribution: list[dict[str, Any]] = []
        for head in heads:
            citation_counts.update(head.semantic_node_ids)
            invalid = sorted(set(head.semantic_node_ids) - semantic_ids)
            if invalid:
                invalid_semantic_refs[head.node_id] = invalid
            head_attribution.append(
                {
                    "head_id": head.node_id,
                    "semantic_node_ids": list(head.semantic_node_ids),
                    "evidence_refs": list(head.evidence_refs),
                    "invalidation_conditions": list(
                        head.invalidation_conditions
                    ),
                    "unresolved_residual": list(head.unresolved_residual),
                }
            )
        attribution = {
            "heads": head_attribution,
            "semantic_node_citation_count": {
                node_id: int(citation_counts[node_id])
                for node_id in sorted(semantic_ids)
            },
            "uncited_semantic_node_ids": sorted(
                node_id for node_id in semantic_ids if citation_counts[node_id] == 0
            ),
            "invalid_semantic_refs": invalid_semantic_refs,
            "atom_assignment_count_by_head": dict(
                sorted(
                    Counter(
                        heads[int(index)].node_id for index in nearest_atom_heads
                    ).items()
                )
            ),
            "report_assignment_count_by_head": dict(
                sorted(
                    Counter(
                        heads[int(index)].node_id for index in nearest_report_heads
                    ).items()
                )
            ),
            "atom_report_row_count": len(atom_report_rows),
        }
        core = {
            "schema_version": str(cfg.get("loss.schema_version")),
            "window_id": window_id,
            "semantic_mse": semantic_mse,
            "residual_items": [item.to_dict() for item in residual_items],
            "alpha_correlation_matrix": alpha_correlation.tolist(),
            "beta_correlation_matrix": beta_correlation.tolist(),
            "attribution": attribution,
            "component_losses": component_losses,
            "total_loss": total_loss,
        }
        payload_hash = _hash_json(core)
        return V2RichLossBundle(
            schema_version=str(cfg.get("loss.schema_version")),
            window_id=window_id,
            semantic_mse=semantic_mse,
            residual_items=residual_items,
            alpha_correlation_matrix=tuple(
                tuple(float(value) for value in row)
                for row in alpha_correlation
            ),
            beta_correlation_matrix=tuple(
                tuple(float(value) for value in row)
                for row in beta_correlation
            ),
            attribution=attribution,
            component_losses=component_losses,
            total_loss=total_loss,
            payload_hash=payload_hash,
        )
