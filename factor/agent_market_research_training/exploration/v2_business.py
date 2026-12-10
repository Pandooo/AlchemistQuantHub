"""v2 金融业务评价：结构兼容门 + 冻结 embedding 一对一连续匹配。"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from typing import Any

import numpy as np
from scipy.optimize import linear_sum_assignment

from .v2_config import V2ConfigBound, V2ProjectConfig
from .v2_loss import V2EmbeddingSource
from .v2_types import (
    V2GenerationOutput,
    V2SemanticOutput,
    V2TeacherAtom,
    V2WindowTeacherPack,
)


class V2BusinessError(RuntimeError):
    """业务评价输入、结构兼容或 embedding 合同失败。"""


@dataclass(frozen=True)
class V2BusinessScoreCard:
    schema_version: str
    window_id: str
    data_coverage: float
    logic_reconstruction: float
    core_conflict: float
    causal_edge: float
    complete_chain: float
    condition_and_failure: float
    total: float
    target_counts: dict[str, int]
    predicted_counts: dict[str, int]
    match_audit: dict[str, tuple[dict[str, Any], ...]]
    score_hash: str

    def to_dict(self) -> dict[str, Any]:
        value = asdict(self)
        value["match_audit"] = {key: list(items) for key, items in self.match_audit.items()}
        return value


@dataclass(frozen=True)
class _PredictedAtom:
    atom_id: str
    text: str


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _hash_json(value: Any) -> str:
    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _normalize_text(value: Any) -> str:
    if isinstance(value, Mapping):
        normalized = {str(key).strip().lower(): value[key] for key in sorted(value, key=lambda item: str(item))}
        text = _canonical_json(normalized)
    elif isinstance(value, (list, tuple)):
        text = _canonical_json(list(value))
    else:
        text = str(value)
    aliases = {
        "同比增长": "同比",
        "同比下降": "同比",
        "环比增长": "环比",
        "环比下降": "环比",
        "year over year": "同比",
        "year-on-year": "同比",
        "month over month": "环比",
        "month-on-month": "环比",
        "失效条件": "失效",
        "无效条件": "失效",
        "invalidation": "失效",
        "constraint": "约束",
        "conflict": "矛盾",
    }
    result = text.strip().lower()
    for source, target in aliases.items():
        result = result.replace(source, target)
    return re.sub(r"\s+", " ", result).strip()


def _contains_condition(value: str) -> bool:
    text = value.lower()
    return any(
        token in text
        for token in (
            "condition",
            "invalidation",
            "failure",
            "reversal",
            "assumption",
            "条件",
            "失效",
            "反转",
            "前提",
            "约束",
            "除非",
            "若",
            "当",
        )
    )


def _predicted_atom(group: str, node_id: str, position: int, value: Any) -> _PredictedAtom:
    text = _normalize_text(value)
    if not text:
        raise V2BusinessError(f"{group} predicted atom 文本为空")
    return _PredictedAtom(
        atom_id=_hash_json([group, node_id, position, text])[:24],
        text=text,
    )


def _predicted_groups(
    semantic_outputs: Sequence[V2SemanticOutput],
    generation_outputs: Sequence[V2GenerationOutput],
) -> dict[str, tuple[_PredictedAtom, ...]]:
    groups: dict[str, list[_PredictedAtom]] = {
        "data_coverage": [],
        "causal_edge": [],
        "complete_chain": [],
        "condition_and_failure": [],
        "core_conflict": [],
    }
    for output in semantic_outputs:
        for position, value in enumerate(output.evidence):
            groups["data_coverage"].append(_predicted_atom("data_coverage", output.node_id, position, value))
        for position, value in enumerate(output.conflicts):
            groups["core_conflict"].append(_predicted_atom("core_conflict", output.node_id, position, value))
        for position, value in enumerate(output.causal_links):
            atom = _predicted_atom("causal_edge", output.node_id, position, value)
            groups["causal_edge"].append(atom)
            text = atom.text
            if "chain" in text or "链" in text or text.count("→") >= 2 or text.count("->") >= 2:
                groups["complete_chain"].append(_predicted_atom("complete_chain", output.node_id, position, value))
            if _contains_condition(text):
                groups["condition_and_failure"].append(
                    _predicted_atom("condition_and_failure", output.node_id, position, value)
                )
    for output in generation_outputs:
        for position, value in enumerate(output.invalidation_conditions):
            groups["condition_and_failure"].append(
                _predicted_atom("condition_and_failure", output.node_id, position, value)
            )
    return {key: tuple(values) for key, values in groups.items()}


def _teacher_groups(
    teacher_pack: V2WindowTeacherPack,
) -> dict[str, tuple[V2TeacherAtom, ...]]:
    groups: dict[str, list[V2TeacherAtom]] = {
        "data_coverage": [],
        "causal_edge": [],
        "complete_chain": [],
        "condition_and_failure": [],
        "core_conflict": [],
    }
    for report in teacher_pack.reports:
        for atom in report.atoms:
            atom_type = atom.atom_type
            if atom_type in {"evidence_items", "data_coverage_map"}:
                groups["data_coverage"].append(atom)
            if atom_type == "causal_edges":
                groups["causal_edge"].append(atom)
            if atom_type == "complete_chains":
                groups["complete_chain"].append(atom)
            if atom_type in {
                "conflict_cards",
                "conflict_hierarchy",
                "unresolved_conflicts",
                "evidence_conflicts",
            }:
                groups["core_conflict"].append(atom)
            if atom_type in {"invalidation_conditions", "reversal_signals"} or (
                atom_type in {"causal_edges", "complete_chains"} and _contains_condition(atom.text)
            ):
                groups["condition_and_failure"].append(atom)
    return {key: tuple(values) for key, values in groups.items()}


def _unit_rows(values: np.ndarray) -> np.ndarray:
    result = np.asarray(values, dtype=np.float32)
    if result.ndim != 2 or not np.isfinite(result).all():
        raise V2BusinessError("业务评价 embedding 必须为有限二维矩阵")
    norms = np.linalg.norm(result, axis=1, keepdims=True)
    if np.any(norms <= 0):
        raise V2BusinessError("业务评价 embedding 含零范数")
    return (result / norms).astype(np.float32, copy=False)


def _optimal_one_to_one(
    target_ids: Sequence[str],
    predicted_ids: Sequence[str],
    similarities: np.ndarray,
) -> tuple[float, tuple[dict[str, Any], ...]]:
    if not target_ids:
        return 1.0, tuple()
    if not predicted_ids:
        return 0.0, tuple()
    if similarities.shape != (len(target_ids), len(predicted_ids)):
        raise V2BusinessError("业务评价相似度矩阵 shape 漂移")
    score_matrix = np.clip(similarities, 0.0, 1.0)
    target_rows, predicted_rows = linear_sum_assignment(-score_matrix)
    rows: list[dict[str, Any]] = []
    total = 0.0
    for target_row, predicted_row in zip(target_rows, predicted_rows, strict=True):
        similarity = float(score_matrix[target_row, predicted_row])
        total += similarity
        rows.append(
            {
                "target_atom_id": target_ids[target_row],
                "predicted_atom_id": predicted_ids[predicted_row],
                "cosine_similarity": similarity,
            }
        )
    rows.sort(key=lambda item: (item["target_atom_id"], item["predicted_atom_id"]))
    return total / len(target_ids), tuple(rows)


class V2BusinessEvaluator(V2ConfigBound):
    """业务 score 只消费结构化输出与冻结向量，不参与 Prompt backward。"""

    def __init__(
        self,
        cfg: V2ProjectConfig,
        *,
        teacher_embeddings: V2EmbeddingSource,
        predicted_embeddings: V2EmbeddingSource,
    ) -> None:
        super().__init__(cfg)
        self._teacher_embeddings = teacher_embeddings
        self._predicted_embeddings = predicted_embeddings

    def evaluate(
        self,
        cfg: V2ProjectConfig,
        *,
        semantic_outputs: Sequence[V2SemanticOutput],
        generation_outputs: Sequence[V2GenerationOutput],
        teacher_pack: V2WindowTeacherPack,
    ) -> V2BusinessScoreCard:
        self.require_config(cfg)
        business = dict(cfg.get("evaluation.business_score"))
        logic = dict(cfg.get("evaluation.logic_score"))
        if business != {
            "logic": 0.30,
            "core_conflict": 0.50,
            "data_coverage": 0.20,
        }:
            raise V2BusinessError("业务评价权重必须固定为30/50/20")
        if logic != {
            "causal_edge_match": 0.50,
            "complete_chain_match": 0.30,
            "condition_and_failure_match": 0.20,
        }:
            raise V2BusinessError("逻辑评价权重必须固定为50/30/20")
        predicted = _predicted_groups(semantic_outputs, generation_outputs)
        target = _teacher_groups(teacher_pack)
        scores: dict[str, float] = {}
        audits: dict[str, tuple[dict[str, Any], ...]] = {}
        for group in sorted(target):
            target_atoms = target[group]
            predicted_atoms = predicted[group]
            if target_atoms and predicted_atoms:
                target_vectors = _unit_rows(self._teacher_embeddings.encode(cfg, [item.text for item in target_atoms]))
                predicted_vectors = _unit_rows(
                    self._predicted_embeddings.encode(cfg, [item.text for item in predicted_atoms])
                )
                similarity = np.clip(target_vectors @ predicted_vectors.T, -1.0, 1.0)
            else:
                similarity = np.empty((len(target_atoms), len(predicted_atoms)), dtype=np.float32)
            score, audit = _optimal_one_to_one(
                [item.atom_id for item in target_atoms],
                [item.atom_id for item in predicted_atoms],
                similarity,
            )
            scores[group] = float(score)
            audits[group] = audit
        logic_score = (
            float(logic["causal_edge_match"]) * scores["causal_edge"]
            + float(logic["complete_chain_match"]) * scores["complete_chain"]
            + float(logic["condition_and_failure_match"]) * scores["condition_and_failure"]
        )
        total = (
            float(business["logic"]) * logic_score
            + float(business["core_conflict"]) * scores["core_conflict"]
            + float(business["data_coverage"]) * scores["data_coverage"]
        )
        core = {
            "schema_version": "business_score_card.v2",
            "window_id": teacher_pack.window_id,
            "data_coverage": scores["data_coverage"],
            "logic_reconstruction": logic_score,
            "core_conflict": scores["core_conflict"],
            "causal_edge": scores["causal_edge"],
            "complete_chain": scores["complete_chain"],
            "condition_and_failure": scores["condition_and_failure"],
            "total": total,
            "target_counts": {key: len(value) for key, value in target.items()},
            "predicted_counts": {key: len(value) for key, value in predicted.items()},
            "match_audit": {key: list(value) for key, value in audits.items()},
        }
        return V2BusinessScoreCard(
            schema_version=str(core["schema_version"]),
            window_id=teacher_pack.window_id,
            data_coverage=float(scores["data_coverage"]),
            logic_reconstruction=float(logic_score),
            core_conflict=float(scores["core_conflict"]),
            causal_edge=float(scores["causal_edge"]),
            complete_chain=float(scores["complete_chain"]),
            condition_and_failure=float(scores["condition_and_failure"]),
            total=float(total),
            target_counts=dict(core["target_counts"]),
            predicted_counts=dict(core["predicted_counts"]),
            match_audit=audits,
            score_hash=_hash_json(core),
        )
