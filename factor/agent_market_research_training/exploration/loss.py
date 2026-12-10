"""L_fit + L_residual + L_orth 的确定性数值实现。"""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import json
import re
from typing import Any, Mapping, Protocol, Sequence

import numpy as np

from .config import ConfigBound, ProjectConfig
from .context_network import EmbeddingProvider, ReportPlan


class LossError(RuntimeError):
    """FeaturePack、匹配、embedding 或 loss 合同失败。"""


@dataclass(frozen=True)
class ExplainableAtom:
    atom_id: str
    atom_type: str
    text: str
    source_document_ids: tuple[str, ...]
    contributing_node_ids: tuple[str, ...]
    parent_node_ids: tuple[str, ...]
    has_condition_or_failure: bool = False


@dataclass(frozen=True)
class AtomMatch:
    predicted_atom_id: str
    target_atom_id: str
    match_kind: str
    score: float


class AtomMatcher(Protocol):
    def match(
        self,
        cfg: ProjectConfig,
        predicted: Sequence[ExplainableAtom],
        target: Sequence[ExplainableAtom],
    ) -> Sequence[AtomMatch]: ...


@dataclass(frozen=True)
class LossCard:
    schema_version: str
    fit: float
    residual: float
    orth: float
    total: float
    precision: float
    recall: float
    f1_symmetric: float
    matches: tuple[AtomMatch, ...]
    unmatched_predicted_atom_ids: tuple[str, ...]
    unmatched_target_atom_ids: tuple[str, ...]
    predicted_atoms: tuple[ExplainableAtom, ...]
    target_atoms: tuple[ExplainableAtom, ...]
    innovation_residual_atom_ids: tuple[str, ...]


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _stable_id(prefix: str, value: Any) -> str:
    digest = sha256(_canonical_json(value).encode("utf-8")).hexdigest()
    return f"{prefix}:{digest[:20]}"


def _normalized(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip().casefold()


class StrictExactAtomMatcher:
    """Fixture/下界 matcher：同类型、归一文本完全一致的一对一匹配。"""

    def match(
        self,
        cfg: ProjectConfig,
        predicted: Sequence[ExplainableAtom],
        target: Sequence[ExplainableAtom],
    ) -> Sequence[AtomMatch]:
        del cfg
        target_by_key: dict[tuple[str, str], list[ExplainableAtom]] = {}
        for atom in target:
            target_by_key.setdefault(
                (atom.atom_type, _normalized(atom.text)),
                [],
            ).append(atom)
        matches: list[AtomMatch] = []
        for atom in predicted:
            candidates = target_by_key.get(
                (atom.atom_type, _normalized(atom.text)),
                [],
            )
            if not candidates:
                continue
            target_atom = candidates.pop(0)
            matches.append(
                AtomMatch(
                    predicted_atom_id=atom.atom_id,
                    target_atom_id=target_atom.atom_id,
                    match_kind="exact_normalized_text",
                    score=1.0,
                )
            )
        return matches


class LossEngine(ConfigBound):
    """数值 loss；LLM matcher 只能提供候选对，不能计算总分。"""

    def __init__(
        self,
        cfg: ProjectConfig,
        *,
        embedder: EmbeddingProvider,
        matcher: AtomMatcher,
    ) -> None:
        super().__init__(cfg)
        self.embedder = embedder
        self.matcher = matcher

    def evaluate(
        self,
        cfg: ProjectConfig,
        *,
        plan: ReportPlan,
        target_feature_pack: Mapping[str, Any],
        beta_vectors: Sequence[Sequence[float]],
        innovation_residual_atom_ids: Sequence[str] = (),
    ) -> LossCard:
        self.require_config(cfg)
        weights = cfg.get("loss.weights")
        if weights != {"fit": 1.0, "residual": 1.0, "orth": 1.0}:
            raise LossError("v1.4 loss 三项必须等权为 1")
        predicted = tuple(_plan_atoms(plan))
        target = target_atoms(target_feature_pack)
        matches = tuple(self.matcher.match(cfg, predicted, target))
        _validate_one_to_one(matches, predicted, target)
        matched_pred = {match.predicted_atom_id for match in matches}
        matched_target = {match.target_atom_id for match in matches}
        precision = len(matches) / len(predicted) if predicted else (1.0 if not target else 0.0)
        recall = len(matches) / len(target) if target else (1.0 if not predicted else 0.0)
        f1 = (
            2.0 * precision * recall / (precision + recall)
            if precision + recall
            else 0.0
        )
        residual = 1.0 - f1
        fit = self._fit_loss(cfg, plan, target_feature_pack)
        beta = np.asarray(beta_vectors, dtype=np.float64)
        if beta.ndim != 2 or beta.shape[0] != int(
            cfg.get("network.beta_head_count")
        ):
            raise LossError("beta behavior centers 必须严格对应四个能力头")
        orth = _orth_loss(beta, remove_common_component=True)
        total = fit + residual + orth
        values = np.asarray([fit, residual, orth, total], dtype=np.float64)
        if not np.isfinite(values).all():
            raise LossError("loss 含非有限值")
        return LossCard(
            schema_version="context_loss.v1",
            fit=float(fit),
            residual=float(residual),
            orth=float(orth),
            total=float(total),
            precision=float(precision),
            recall=float(recall),
            f1_symmetric=float(f1),
            matches=matches,
            unmatched_predicted_atom_ids=tuple(
                atom.atom_id for atom in predicted if atom.atom_id not in matched_pred
            ),
            unmatched_target_atom_ids=tuple(
                atom.atom_id for atom in target if atom.atom_id not in matched_target
            ),
            predicted_atoms=predicted,
            target_atoms=target,
            innovation_residual_atom_ids=tuple(innovation_residual_atom_ids),
        )

    def _fit_loss(
        self,
        cfg: ProjectConfig,
        plan: ReportPlan,
        target: Mapping[str, Any],
    ) -> float:
        predicted_thesis, target_thesis = fit_thesis_texts(plan, target)
        if not predicted_thesis and not target_thesis:
            return 0.0
        if not predicted_thesis or not target_thesis:
            return 1.0
        vectors = np.asarray(
            self.embedder.encode(cfg, [predicted_thesis, target_thesis]),
            dtype=np.float64,
        )
        if vectors.shape[0] != 2 or vectors.ndim != 2:
            raise LossError("fit embedding shape 非法")
        norms = np.linalg.norm(vectors, axis=1)
        if np.any(norms <= 0) or not np.isfinite(vectors).all():
            raise LossError("fit embedding 非有限或零向量")
        cosine = float(vectors[0].dot(vectors[1]) / (norms[0] * norms[1]))
        return float(1.0 - np.clip(cosine, -1.0, 1.0))


def fit_thesis_texts(
    plan: ReportPlan,
    target: Mapping[str, Any],
) -> tuple[str, str]:
    """返回 L_fit 的预测/老师主旨文本，供远端 embedding 预批处理。"""

    predicted_thesis = "\n".join(
        [
            *(str(item.get("claim") or "") for item in plan.conclusions),
            *(
                str(item.get("binding_constraint") or "")
                for item in plan.conflicts
            ),
        ]
    ).strip()
    sections = _sections(target)
    current = sections["current_state_provenance_and_handoff"]
    conclusions = sections["conclusions_and_market_mapping"]
    target_thesis = "\n".join(
        [
            str(current.get("current_dominant_view") or ""),
            *(
                str(item.get("claim") or "")
                for item in conclusions.get("conclusions", [])
            ),
        ]
    ).strip()
    return predicted_thesis, target_thesis


def _sections(target: Mapping[str, Any]) -> Mapping[str, Any]:
    sections = target.get("sections")
    if not isinstance(sections, Mapping):
        raise LossError("target FeaturePack 缺 sections")
    required = {
        "reference_data_and_evidence",
        "core_conflicts",
        "causal_logic_and_problem_solving",
        "conclusions_and_market_mapping",
        "current_state_provenance_and_handoff",
    }
    if not required.issubset(sections):
        raise LossError("target FeaturePack 缺 loss 所需八段")
    return sections


def _plan_atoms(plan: ReportPlan) -> list[ExplainableAtom]:
    atoms: list[ExplainableAtom] = []
    for atom_type, items, text_fields in (
        ("evidence", plan.evidence, ("claim",)),
        (
            "conflict",
            plan.conflicts,
            (
                "force_a",
                "force_b",
                "binding_constraint",
                "dominant_force",
                "transmission_path",
                "horizon",
            ),
        ),
        (
            "causal_edge",
            plan.causal_edges,
            (
                "source_node",
                "relation",
                "target_node",
                "conditions",
                "failure_conditions",
            ),
        ),
        (
            "causal_chain",
            plan.causal_chains,
            ("chain", "conditions", "failure_conditions"),
        ),
        ("conclusion", plan.conclusions, ("claim", "horizon")),
    ):
        for item in items:
            text = _atom_text(item, text_fields)
            stable_id = str(item.get("stable_atom_id") or _stable_id(atom_type, item))
            atoms.append(
                ExplainableAtom(
                    atom_id=stable_id,
                    atom_type=atom_type,
                    text=text,
                    source_document_ids=tuple(
                        map(str, item.get("source_document_ids", []))
                    ),
                    contributing_node_ids=tuple(
                        map(str, item.get("contributing_node_ids", []))
                    ),
                    parent_node_ids=tuple(
                        map(str, item.get("parent_node_ids", []))
                    ),
                )
            )
    return atoms


def target_atoms(target: Mapping[str, Any]) -> tuple[ExplainableAtom, ...]:
    """把八段 FeaturePack 投影为 loss/backward 共用的可解释目标原子。"""

    return tuple(_target_atoms(target))


def _target_atoms(target: Mapping[str, Any]) -> list[ExplainableAtom]:
    sections = _sections(target)
    evidence = sections["reference_data_and_evidence"]
    conflicts = sections["core_conflicts"]
    causal = sections["causal_logic_and_problem_solving"]
    conclusions = sections["conclusions_and_market_mapping"]
    atoms: list[ExplainableAtom] = []

    for item in evidence.get("evidence_items", []):
        text = _atom_text(
            item,
            (
                "surface_text",
                "standardized_concept",
                "entity_scope",
                "indicator",
                "time_range",
                "frequency",
                "unit",
                "value_or_direction",
                "comparison_basis",
                "evidence_role",
            ),
        )
        atoms.append(_target_atom("evidence", item, text, "evidence_id"))
    for item in conflicts.get("conflict_cards", []):
        text = _atom_text(
            item,
            (
                "force_a",
                "force_b",
                "binding_constraint",
                "dominant_force",
                "transmission_path",
                "time_horizon",
                "resolution",
                "reversal_signals",
            ),
        )
        atoms.append(_target_atom("conflict", item, text, "conflict_id"))
    for item in causal.get("causal_edges", []):
        text = _atom_text(
            item,
            (
                "source_node",
                "relation",
                "target_node",
                "sign",
                "lag",
                "conditions",
                "failure_conditions",
            ),
        )
        atoms.append(
            _target_atom(
                "causal_edge",
                item,
                text,
                "edge_id",
                has_condition_or_failure=bool(
                    item.get("conditions")
                    or item.get("failure_conditions")
                ),
            )
        )
    for position, chain in enumerate(causal.get("complete_chains", [])):
        payload = {"chain": chain}
        atoms.append(
            ExplainableAtom(
                atom_id=f"target:causal_chain:{position:04d}",
                atom_type="causal_chain",
                text=str(chain),
                source_document_ids=tuple(),
                contributing_node_ids=tuple(),
                parent_node_ids=tuple(),
            )
        )
    for item in conclusions.get("conclusions", []):
        text = _atom_text(item, ("claim", "horizon"))
        atoms.append(_target_atom("conclusion", item, text, "conclusion_id"))
    return atoms


def _target_atom(
    atom_type: str,
    item: Mapping[str, Any],
    text: str,
    id_field: str,
    *,
    has_condition_or_failure: bool = False,
) -> ExplainableAtom:
    raw_id = str(item.get(id_field) or "")
    if not raw_id:
        raw_id = _stable_id(f"target:{atom_type}", item)
    return ExplainableAtom(
        atom_id=f"target:{atom_type}:{raw_id}",
        atom_type=atom_type,
        text=text,
        source_document_ids=tuple(),
        contributing_node_ids=tuple(),
        parent_node_ids=tuple(),
        has_condition_or_failure=has_condition_or_failure,
    )


def _atom_text(item: Mapping[str, Any], fields: Sequence[str]) -> str:
    values: list[str] = []
    for field in fields:
        value = item.get(field)
        if isinstance(value, list):
            values.extend(str(child) for child in value if str(child).strip())
        elif value is not None and str(value).strip():
            values.append(str(value))
    return " | ".join(values)


def _validate_one_to_one(
    matches: Sequence[AtomMatch],
    predicted: Sequence[ExplainableAtom],
    target: Sequence[ExplainableAtom],
) -> None:
    pred_ids = {atom.atom_id for atom in predicted}
    target_ids = {atom.atom_id for atom in target}
    seen_pred: set[str] = set()
    seen_target: set[str] = set()
    for match in matches:
        if match.predicted_atom_id not in pred_ids:
            raise LossError("matcher 返回未知 predicted atom")
        if match.target_atom_id not in target_ids:
            raise LossError("matcher 返回未知 target atom")
        if match.predicted_atom_id in seen_pred or match.target_atom_id in seen_target:
            raise LossError("matcher 违反一对一约束")
        if not 0.0 <= match.score <= 1.0:
            raise LossError("matcher score 超界")
        seen_pred.add(match.predicted_atom_id)
        seen_target.add(match.target_atom_id)


def beta_behavior_centers(
    alpha_embeddings: Sequence[Sequence[Sequence[Sequence[float]]]],
) -> np.ndarray:
    """由 probe×repeat×head×dimension 的行为输出形成四个稳定 β 中心。"""

    values = np.asarray(alpha_embeddings, dtype=np.float64)
    if values.ndim != 4 or values.shape[0] == 0 or values.shape[1] < 2:
        raise LossError("alpha behavior 必须为 probe×repeat×head×dimension")
    if not np.isfinite(values).all():
        raise LossError("alpha behavior 含非有限值")
    centers = values.mean(axis=(0, 1))
    common = centers.mean(axis=0, keepdims=True)
    residual = centers - common
    norms = np.linalg.norm(residual, axis=1, keepdims=True)
    if np.any(norms <= 1e-12):
        raise LossError("β behavior center 在去公共分量后退化")
    return residual / norms


def batch_beta_behavior_centers(
    alpha_embeddings: Sequence[Sequence[Sequence[float]]],
) -> np.ndarray:
    """由 sample×head×dimension 的自然月行为形成四个 β 中心。"""

    values = np.asarray(alpha_embeddings, dtype=np.float64)
    if values.ndim != 3 or values.shape[0] == 0 or values.shape[1] != 4:
        raise LossError("月度 alpha behavior 必须为 sample×4×dimension")
    if not np.isfinite(values).all():
        raise LossError("月度 alpha behavior 含非有限值")
    centers = values.mean(axis=0)
    residual = centers - centers.mean(axis=0, keepdims=True)
    norms = np.linalg.norm(residual, axis=1, keepdims=True)
    if np.any(norms <= 1e-12):
        raise LossError("月度 β behavior center 在去公共分量后退化")
    return residual / norms


def _orth_loss(
    beta_vectors: Sequence[Sequence[float]],
    *,
    remove_common_component: bool = False,
) -> float:
    beta = np.asarray(beta_vectors, dtype=np.float64)
    if beta.ndim != 2 or beta.shape[0] < 2 or beta.shape[1] == 0:
        raise LossError("beta_vectors 必须至少 2×1")
    if not np.isfinite(beta).all():
        raise LossError("beta_vectors 含非有限值")
    if remove_common_component:
        beta = beta - beta.mean(axis=0, keepdims=True)
    norms = np.linalg.norm(beta, axis=1, keepdims=True)
    if np.any(norms <= 0):
        raise LossError("beta_vectors 含零向量")
    normalized = beta / norms
    cosine = normalized @ normalized.T
    mask = ~np.eye(beta.shape[0], dtype=bool)
    return float(np.mean(np.square(cosine[mask])))
