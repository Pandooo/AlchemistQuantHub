"""v3 金融业务评价：结构兼容门、别名归一与 embedding 一对一匹配。"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from typing import Any

import numpy as np
from scipy.optimize import linear_sum_assignment

from .v3_config import V3ConfigBound, V3ProjectConfig
from .v3_loss import V3EmbeddingProvider
from .v3_types import V3TeacherAtom, V3WindowTeacherPack, V3WindowTrace


class V3BusinessError(RuntimeError):
    """业务评价输入、结构兼容或 embedding 合同失败。"""


@dataclass(frozen=True)
class V3BusinessScoreCard:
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
        value["match_audit"] = {
            key: list(items) for key, items in self.match_audit.items()
        }
        return value


@dataclass(frozen=True)
class _BusinessAtom:
    atom_id: str
    text: str
    structure: dict[str, str]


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


def _normalize_text(value: Any) -> str:
    if isinstance(value, Mapping):
        text = _canonical_json(
            {
                str(key).strip().lower(): value[key]
                for key in sorted(value, key=lambda item: str(item))
            }
        )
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
        "invalidation": "失效",
        "failure": "失效",
        "constraint": "约束",
        "conflict": "矛盾",
        "increase": "上升",
        "decrease": "下降",
    }
    result = text.strip().lower()
    for source, target in aliases.items():
        result = result.replace(source, target)
    return re.sub(r"\s+", " ", result).strip()


def _mapping(value: Any) -> Mapping[str, Any]:
    if isinstance(value, Mapping):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            return {}
        return parsed if isinstance(parsed, Mapping) else {}
    return {}


_FIELD_ALIASES = {
    "entity": ("entity", "subject", "object", "asset", "对象", "主体"),
    "indicator": ("indicator", "metric", "measure", "指标"),
    "time": ("time", "date", "period", "as_of", "时间", "日期", "报告期"),
    "frequency": ("frequency", "freq", "频率", "周期"),
    "unit": ("unit", "单位"),
    "value_direction": (
        "value_direction",
        "direction",
        "trend",
        "变化方向",
        "方向",
    ),
    "comparison": ("comparison", "compare", "basis", "比较口径", "口径"),
}


def _structure(value: Any) -> dict[str, str]:
    raw = {str(key).strip().lower(): child for key, child in _mapping(value).items()}
    result: dict[str, str] = {}
    for canonical, aliases in _FIELD_ALIASES.items():
        for alias in aliases:
            child = raw.get(alias.lower())
            if child is None or not str(child).strip():
                continue
            result[canonical] = _normalize_text(child)
            break
    return result


def _atom(group: str, source: str, position: int, value: Any) -> _BusinessAtom:
    text = _normalize_text(value)
    if not text:
        raise V3BusinessError(f"{group} 业务原子文本为空")
    return _BusinessAtom(
        atom_id=_hash_json([group, source, position, text])[:24],
        text=text,
        structure=_structure(value),
    )


def _contains_condition(text: str) -> bool:
    lowered = text.casefold()
    return any(
        token in lowered
        for token in (
            "条件",
            "失效",
            "反转",
            "前提",
            "约束",
            "除非",
            "若",
            "当",
            "condition",
            "invalidation",
            "failure",
            "reversal",
            "assumption",
        )
    )


def _predicted_groups(trace: V3WindowTrace) -> dict[str, tuple[_BusinessAtom, ...]]:
    groups: dict[str, list[_BusinessAtom]] = {
        "data_coverage": [],
        "causal_edge": [],
        "complete_chain": [],
        "condition_and_failure": [],
        "core_conflict": [],
    }
    for output in trace.workflow_outputs:
        for position, value in enumerate(output.evidence):
            groups["data_coverage"].append(
                _atom("data_coverage", output.node_id, position, value)
            )
        for position, value in enumerate(output.causal_chains):
            causal = _atom("causal_edge", output.node_id, position, value)
            groups["causal_edge"].append(causal)
            # workflow 的该字段合同本身就是 causal_chains；完整链不靠关键词猜测。
            groups["complete_chain"].append(
                _atom("complete_chain", output.node_id, position, value)
            )
            if _contains_condition(causal.text):
                groups["condition_and_failure"].append(
                    _atom(
                        "condition_and_failure",
                        output.node_id,
                        position,
                        value,
                    )
                )
        for position, value in enumerate(output.conflicts):
            groups["core_conflict"].append(
                _atom("core_conflict", output.node_id, position, value)
            )
        for kind, values in (
            ("counter_evidence", output.counter_evidence),
            ("uncertainties", output.uncertainties),
            ("conclusions", output.conclusions),
        ):
            for position, value in enumerate(values):
                if _contains_condition(_normalize_text(value)):
                    groups["condition_and_failure"].append(
                        _atom(
                            "condition_and_failure",
                            f"{output.node_id}:{kind}",
                            position,
                            value,
                        )
                    )
    for output in trace.alpha_outputs:
        for position, value in enumerate(output.invalidation_conditions):
            groups["condition_and_failure"].append(
                _atom(
                    "condition_and_failure",
                    output.node_id,
                    position,
                    value,
                )
            )
    if trace.beta_output is not None:
        for position, conflict in enumerate(trace.beta_output.conflicts):
            payload = conflict.to_dict()
            groups["core_conflict"].append(
                _atom("core_conflict", trace.beta_output.node_id, position, payload)
            )
            groups["causal_edge"].append(
                _atom(
                    "causal_edge",
                    trace.beta_output.node_id,
                    position,
                    conflict.transmission_path,
                )
            )
            condition_payload = {
                "binding_constraint": conflict.binding_constraint,
                "invalidation_conditions": list(
                    conflict.invalidation_conditions
                ),
                "uncertainty": conflict.uncertainty,
            }
            groups["condition_and_failure"].append(
                _atom(
                    "condition_and_failure",
                    trace.beta_output.node_id,
                    position,
                    condition_payload,
                )
            )
    return {key: tuple(values) for key, values in groups.items()}


def _teacher_groups(
    teacher: V3WindowTeacherPack,
) -> dict[str, tuple[_BusinessAtom, ...]]:
    groups: dict[str, list[_BusinessAtom]] = {
        "data_coverage": [],
        "causal_edge": [],
        "complete_chain": [],
        "condition_and_failure": [],
        "core_conflict": [],
    }
    for report in teacher.reports:
        for item in report.atoms:
            atom = _teacher_atom(item)
            kind = item.atom_type
            if kind in {"evidence_items", "data_coverage_map"}:
                groups["data_coverage"].append(atom)
            if kind == "causal_edges":
                groups["causal_edge"].append(atom)
            if kind == "complete_chains":
                groups["complete_chain"].append(atom)
            if kind in {
                "conflict_cards",
                "conflict_hierarchy",
                "unresolved_conflicts",
                "evidence_conflicts",
            }:
                groups["core_conflict"].append(atom)
            if kind in {
                "assumptions",
                "invalidation_conditions",
                "reversal_signals",
                "logic_gaps",
            } or (kind in {"causal_edges", "complete_chains"} and _contains_condition(atom.text)):
                groups["condition_and_failure"].append(atom)
    return {key: tuple(values) for key, values in groups.items()}


def _teacher_atom(item: V3TeacherAtom) -> _BusinessAtom:
    return _BusinessAtom(
        atom_id=item.atom_id,
        text=_normalize_text(item.text),
        structure=_structure(item.text),
    )


def _unit_rows(values: np.ndarray) -> np.ndarray:
    result = np.asarray(values, dtype=np.float32)
    if result.ndim != 2 or not np.isfinite(result).all():
        raise V3BusinessError("业务评价 embedding 必须为有限二维矩阵")
    norms = np.linalg.norm(result, axis=1, keepdims=True)
    if np.any(norms <= 0):
        raise V3BusinessError("业务评价 embedding 含零范数")
    return (result / norms).astype(np.float32, copy=False)


def _compatible(
    target: _BusinessAtom,
    predicted: _BusinessAtom,
) -> tuple[bool, tuple[str, ...]]:
    shared = tuple(sorted(set(target.structure) & set(predicted.structure)))
    incompatible = tuple(
        field
        for field in shared
        if target.structure[field] != predicted.structure[field]
    )
    return not incompatible, incompatible


def _optimal_one_to_one(
    targets: Sequence[_BusinessAtom],
    predictions: Sequence[_BusinessAtom],
    similarities: np.ndarray,
    *,
    structure_gate: bool,
) -> tuple[float, tuple[dict[str, Any], ...]]:
    if not targets:
        return 1.0, ()
    if not predictions:
        return 0.0, ()
    if similarities.shape != (len(targets), len(predictions)):
        raise V3BusinessError("业务评价相似度矩阵 shape 漂移")
    score_matrix = np.clip(similarities, 0.0, 1.0)
    compatibility: dict[tuple[int, int], tuple[bool, tuple[str, ...]]] = {}
    if structure_gate:
        for row, target in enumerate(targets):
            for column, prediction in enumerate(predictions):
                compatible, conflicts = _compatible(target, prediction)
                compatibility[(row, column)] = (compatible, conflicts)
                if not compatible:
                    score_matrix[row, column] = 0.0
    target_rows, predicted_rows = linear_sum_assignment(-score_matrix)
    rows: list[dict[str, Any]] = []
    total = 0.0
    for target_row, predicted_row in zip(target_rows, predicted_rows, strict=True):
        similarity = float(score_matrix[target_row, predicted_row])
        total += similarity
        compatible, conflicts = compatibility.get(
            (int(target_row), int(predicted_row)),
            (True, ()),
        )
        rows.append(
            {
                "target_atom_id": targets[target_row].atom_id,
                "predicted_atom_id": predictions[predicted_row].atom_id,
                "cosine_similarity": similarity,
                "structure_compatible": compatible,
                "incompatible_fields": list(conflicts),
            }
        )
    rows.sort(key=lambda item: (item["target_atom_id"], item["predicted_atom_id"]))
    return total / len(targets), tuple(rows)


class V3BusinessEvaluator(V3ConfigBound):
    """业务 score 只做外部评价，不进入 Prompt backward。"""

    def __init__(
        self,
        cfg: V3ProjectConfig,
        *,
        embedder: V3EmbeddingProvider,
    ) -> None:
        super().__init__(cfg)
        self._embedder = embedder

    def evaluate(
        self,
        cfg: V3ProjectConfig,
        *,
        trace: V3WindowTrace,
        teacher_pack: V3WindowTeacherPack,
    ) -> V3BusinessScoreCard:
        self.require_config(cfg)
        if trace.window.window_id != teacher_pack.window_id:
            raise V3BusinessError("业务评价 trace/teacher window_id 漂移")
        business = dict(cfg.get(cfg, "evaluation.business_score"))
        logic = dict(cfg.get(cfg, "evaluation.logic_score"))
        if business != {
            "logic": 0.30,
            "core_conflict": 0.50,
            "data_coverage": 0.20,
        }:
            raise V3BusinessError("业务评价权重必须固定为30/50/20")
        if logic != {
            "causal_edge_match": 0.50,
            "complete_chain_match": 0.30,
            "condition_and_failure_match": 0.20,
        }:
            raise V3BusinessError("逻辑评价权重必须固定为50/30/20")
        predicted = _predicted_groups(trace)
        target = _teacher_groups(teacher_pack)
        scores: dict[str, float] = {}
        audits: dict[str, tuple[dict[str, Any], ...]] = {}
        for group in sorted(target):
            target_atoms = target[group]
            predicted_atoms = predicted[group]
            if target_atoms and predicted_atoms:
                target_vectors = _unit_rows(
                    self._embedder.encode(cfg, [item.text for item in target_atoms])
                )
                predicted_vectors = _unit_rows(
                    self._embedder.encode(
                        cfg,
                        [item.text for item in predicted_atoms],
                    )
                )
                similarity = np.clip(
                    target_vectors @ predicted_vectors.T,
                    -1.0,
                    1.0,
                )
            else:
                similarity = np.empty(
                    (len(target_atoms), len(predicted_atoms)),
                    dtype=np.float32,
                )
            score, audit = _optimal_one_to_one(
                target_atoms,
                predicted_atoms,
                similarity,
                structure_gate=group == "data_coverage",
            )
            scores[group] = float(score)
            audits[group] = audit
        logic_score = (
            float(logic["causal_edge_match"]) * scores["causal_edge"]
            + float(logic["complete_chain_match"]) * scores["complete_chain"]
            + float(logic["condition_and_failure_match"])
            * scores["condition_and_failure"]
        )
        total = (
            float(business["logic"]) * logic_score
            + float(business["core_conflict"]) * scores["core_conflict"]
            + float(business["data_coverage"]) * scores["data_coverage"]
        )
        core = {
            "schema_version": "business_score_card.v3",
            "window_id": teacher_pack.window_id,
            "data_coverage": scores["data_coverage"],
            "logic_reconstruction": logic_score,
            "core_conflict": scores["core_conflict"],
            "causal_edge": scores["causal_edge"],
            "complete_chain": scores["complete_chain"],
            "condition_and_failure": scores["condition_and_failure"],
            "total": total,
            "target_counts": {key: len(value) for key, value in target.items()},
            "predicted_counts": {
                key: len(value) for key, value in predicted.items()
            },
            "match_audit": {
                key: list(value) for key, value in audits.items()
            },
        }
        return V3BusinessScoreCard(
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
