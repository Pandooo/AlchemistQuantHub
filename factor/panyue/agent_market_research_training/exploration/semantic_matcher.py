"""DeepSeek-V4-Flash 语义原子匹配器；模型只判配对，数值 loss 仍由 LossEngine 计算。"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np

from .config import ConfigBound, ProjectConfig
from .loss import AtomMatch, ExplainableAtom
from .qoder_control_runtime import QoderControlInvocation, QoderControlJsonRuntime


SEMANTIC_MATCH_SCHEMA = "semantic_atom_matches.v1"
_PROMPT_DIR = Path(__file__).with_name("prompts")
MATCH_PROMPT_PATH = _PROMPT_DIR / "semantic_atom_match.system.v1.txt"
MATCH_SCHEMA_PATH = _PROMPT_DIR / "semantic_atom_match.v1.schema.json"
ALLOWED_MATCH_KINDS = frozenset(
    {
        "semantic_equivalent",
        "same_concept_different_expression",
        "same_causal_relation",
        "same_conflict_or_binding_constraint",
        "same_evidence_fact",
    }
)


class SemanticMatcherError(RuntimeError):
    """语义 matcher 的输入、模型输出或一对一合同失败。"""


def _atom_payload(atom: ExplainableAtom) -> dict[str, Any]:
    return {
        "atom_id": atom.atom_id,
        "atom_type": atom.atom_type,
        "text": atom.text,
        "source_document_ids": list(atom.source_document_ids),
    }


class SemanticAtomMatcher(ConfigBound):
    """冻结 DeepSeek-V4-Flash judge 只返回可信语义配对，不产生覆盖率或 loss 数值。"""

    def __init__(
        self,
        cfg: ProjectConfig,
        *,
        runtime: QoderControlJsonRuntime | None = None,
    ) -> None:
        super().__init__(cfg)
        self.runtime = runtime or QoderControlJsonRuntime(
            cfg,
            allowed_roles=("semantic_judge",),
        )
        self.last_invocation: QoderControlInvocation | Any | None = None
        self.last_audit: tuple[Mapping[str, Any], ...] = tuple()

    def match(
        self,
        cfg: ProjectConfig,
        predicted: Sequence[ExplainableAtom],
        target: Sequence[ExplainableAtom],
    ) -> Sequence[AtomMatch]:
        self.require_config(cfg)
        self.last_invocation = None
        self.last_audit = tuple()
        if not predicted or not target:
            return tuple()
        _require_unique_atoms(predicted, side="predicted")
        _require_unique_atoms(target, side="target")
        request = {
            "schema_version": SEMANTIC_MATCH_SCHEMA,
            "runtime": {
                "executor": "qodercli",
                "model": cfg.get("models.control.semantic_judge.model"),
                "reasoning_effort": cfg.get(
                    "models.control.semantic_judge.reasoning_effort"
                ),
                "config_hash": cfg.config_hash,
            },
            "constraints": {
                "same_atom_type_required": True,
                "one_to_one_required": True,
                "topical_similarity_alone_is_not_a_match": True,
                "return_only_accepted_matches": True,
                "loss_calculation_forbidden": True,
            },
            "predicted_atoms": [_atom_payload(atom) for atom in predicted],
            "target_atoms": [_atom_payload(atom) for atom in target],
        }
        invocation = self.runtime.invoke(
            cfg,
            request,
            system_prompt_path=MATCH_PROMPT_PATH,
            output_schema_path=MATCH_SCHEMA_PATH,
        )
        matches, audit = _validate_response(
            invocation.payload,
            predicted=predicted,
            target=target,
        )
        self.last_invocation = invocation
        self.last_audit = audit
        return matches


def _require_unique_atoms(
    atoms: Sequence[ExplainableAtom],
    *,
    side: str,
) -> None:
    ids = [atom.atom_id for atom in atoms]
    if len(ids) != len(set(ids)) or any(not atom_id for atom_id in ids):
        raise SemanticMatcherError(f"{side} atom_id 为空或重复")
    if any(not atom.atom_type or not atom.text.strip() for atom in atoms):
        raise SemanticMatcherError(f"{side} atom_type/text 为空")


def _validate_response(
    response: Mapping[str, Any],
    *,
    predicted: Sequence[ExplainableAtom],
    target: Sequence[ExplainableAtom],
) -> tuple[tuple[AtomMatch, ...], tuple[Mapping[str, Any], ...]]:
    if set(response) != {"schema_version", "matches"}:
        raise SemanticMatcherError("semantic matcher 顶层字段不匹配")
    if response["schema_version"] != SEMANTIC_MATCH_SCHEMA:
        raise SemanticMatcherError("semantic matcher schema_version 非法")
    raw_matches = response["matches"]
    if not isinstance(raw_matches, list):
        raise SemanticMatcherError("semantic matcher matches 必须为数组")
    predicted_by_id = {atom.atom_id: atom for atom in predicted}
    target_by_id = {atom.atom_id: atom for atom in target}
    used_predicted: set[str] = set()
    used_target: set[str] = set()
    matches: list[AtomMatch] = []
    audit: list[Mapping[str, Any]] = []
    for position, raw in enumerate(raw_matches):
        if not isinstance(raw, Mapping) or set(raw) != {
            "predicted_atom_id",
            "target_atom_id",
            "match_kind",
            "confidence",
            "reason",
        }:
            raise SemanticMatcherError(
                f"semantic matcher matches[{position}] 字段非法"
            )
        predicted_id = str(raw["predicted_atom_id"])
        target_id = str(raw["target_atom_id"])
        if predicted_id not in predicted_by_id or target_id not in target_by_id:
            raise SemanticMatcherError("semantic matcher 返回未知 atom_id")
        if predicted_id in used_predicted or target_id in used_target:
            raise SemanticMatcherError("semantic matcher 违反一对一约束")
        if (
            predicted_by_id[predicted_id].atom_type
            != target_by_id[target_id].atom_type
        ):
            raise SemanticMatcherError("semantic matcher 跨 atom_type 配对")
        match_kind = str(raw["match_kind"])
        if match_kind not in ALLOWED_MATCH_KINDS:
            raise SemanticMatcherError("semantic matcher match_kind 非法")
        confidence = float(raw["confidence"])
        if not np.isfinite(confidence) or not 0.0 <= confidence <= 1.0:
            raise SemanticMatcherError("semantic matcher confidence 越界")
        reason = str(raw["reason"]).strip()
        if not reason:
            raise SemanticMatcherError("semantic matcher reason 为空")
        used_predicted.add(predicted_id)
        used_target.add(target_id)
        matches.append(
            AtomMatch(
                predicted_atom_id=predicted_id,
                target_atom_id=target_id,
                match_kind=match_kind,
                score=confidence,
            )
        )
        audit.append(
            {
                "predicted_atom_id": predicted_id,
                "target_atom_id": target_id,
                "match_kind": match_kind,
                "confidence": confidence,
                "reason": reason,
            }
        )
    return tuple(matches), tuple(audit)
