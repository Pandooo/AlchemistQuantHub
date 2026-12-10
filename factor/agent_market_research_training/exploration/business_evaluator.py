"""v1.4 金融业务评价：数据 20%、逻辑 30%、核心矛盾 50%。"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from hashlib import sha256
import json
from typing import Any

from .config import ConfigBound, ProjectConfig
from .loss import ExplainableAtom, LossCard


@dataclass(frozen=True)
class BusinessScoreCard:
    schema_version: str
    config_hash: str
    data_coverage: float
    logic_reconstruction: float
    core_conflict: float
    causal_edge: float
    complete_chain: float
    condition_and_failure: float
    total: float
    target_counts: dict[str, int]
    matched_target_counts: dict[str, int]
    score_hash: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _recall(
    atoms: list[ExplainableAtom],
    matched_ids: set[str],
) -> float:
    if not atoms:
        return 1.0
    return sum(atom.atom_id in matched_ids for atom in atoms) / len(atoms)


class BusinessEvaluator(ConfigBound):
    """只消费已通过一对一语义匹配的 LossCard，不让 LLM 直接计算分数。"""

    def __init__(self, cfg: ProjectConfig) -> None:
        super().__init__(cfg)

    def evaluate(
        self,
        cfg: ProjectConfig,
        *,
        loss: LossCard,
    ) -> BusinessScoreCard:
        self.require_config(cfg)
        business = cfg.get("evaluation.business_score.weights")
        logic_weights = cfg.get("evaluation.logic_score.weights")
        if business != {
            "data_coverage": 0.2,
            "logic_reconstruction": 0.3,
            "core_conflict": 0.5,
        }:
            raise ValueError("业务评价权重必须固定为 20/30/50")
        if logic_weights != {
            "causal_edge": 0.5,
            "complete_chain": 0.3,
            "condition_and_failure": 0.2,
        }:
            raise ValueError("逻辑评价权重必须固定为 50/30/20")
        matched = {item.target_atom_id for item in loss.matches}
        groups = {
            atom_type: [
                atom
                for atom in loss.target_atoms
                if atom.atom_type == atom_type
            ]
            for atom_type in (
                "evidence",
                "causal_edge",
                "causal_chain",
                "conflict",
            )
        }
        condition_atoms = [
            atom
            for atom in (*groups["causal_edge"], *groups["causal_chain"])
            if atom.has_condition_or_failure
        ]
        data_score = _recall(groups["evidence"], matched)
        edge_score = _recall(groups["causal_edge"], matched)
        chain_score = _recall(groups["causal_chain"], matched)
        condition_score = _recall(condition_atoms, matched)
        conflict_score = _recall(groups["conflict"], matched)
        logic_score = (
            float(logic_weights["causal_edge"]) * edge_score
            + float(logic_weights["complete_chain"]) * chain_score
            + float(logic_weights["condition_and_failure"])
            * condition_score
        )
        total = (
            float(business["data_coverage"]) * data_score
            + float(business["logic_reconstruction"]) * logic_score
            + float(business["core_conflict"]) * conflict_score
        )
        target_counts = {
            "evidence": len(groups["evidence"]),
            "causal_edge": len(groups["causal_edge"]),
            "causal_chain": len(groups["causal_chain"]),
            "condition_and_failure": len(condition_atoms),
            "conflict": len(groups["conflict"]),
        }
        matched_counts = {
            key: sum(atom.atom_id in matched for atom in atoms)
            for key, atoms in {
                **groups,
                "condition_and_failure": condition_atoms,
            }.items()
        }
        core = {
            "schema_version": "business_score_card.v1.4",
            "config_hash": cfg.config_hash,
            "data_coverage": data_score,
            "logic_reconstruction": logic_score,
            "core_conflict": conflict_score,
            "causal_edge": edge_score,
            "complete_chain": chain_score,
            "condition_and_failure": condition_score,
            "total": total,
            "target_counts": target_counts,
            "matched_target_counts": matched_counts,
        }
        score_hash = sha256(_canonical_json(core).encode("utf-8")).hexdigest()
        return BusinessScoreCard(
            schema_version=str(core["schema_version"]),
            config_hash=cfg.config_hash,
            data_coverage=float(data_score),
            logic_reconstruction=float(logic_score),
            core_conflict=float(conflict_score),
            causal_edge=float(edge_score),
            complete_chain=float(chain_score),
            condition_and_failure=float(condition_score),
            total=float(total),
            target_counts=target_counts,
            matched_target_counts=matched_counts,
            score_hash=score_hash,
        )
