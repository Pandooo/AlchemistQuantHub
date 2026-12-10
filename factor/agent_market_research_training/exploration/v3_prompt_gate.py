"""SPEC v3 PromptPatch 通用性、防记忆与原子 step 门。"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Any

import numpy as np

from .v3_config import V3ConfigBound, V3ProjectConfig
from .v3_loss import V3EmbeddingProvider
from .v3_types import (
    V3MethodRule,
    V3PromptPatch,
    V3PromptState,
    V3RichLossBundle,
    V3TeacherAtom,
    V3WindowTeacherPack,
)


class V3PromptGateError(RuntimeError):
    """Prompt gate 输入、embedding 或原子决策合同失败。"""


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _hash_json(value: Any) -> str:
    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _normalize_sequence(value: str) -> str:
    return re.sub(r"[^\w\u4e00-\u9fff]+", "", str(value).casefold())


def _rule_text(patch: V3PromptPatch) -> str:
    return (
        f"当遇到{patch.information_structure.strip()}，"
        f"应{patch.operation_instruction.strip()}；"
        "证据与推断边界："
        f"{patch.evidence_inference_boundary.strip()}；"
        f"失效条件：{patch.invalidation.strip()}。"
    )


@dataclass(frozen=True)
class V3PromptGateDecision:
    node_id: str
    operation: str
    status: str
    reasons: tuple[str, ...]
    checks: Mapping[str, Any]
    candidate_rule_hash: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "node_id": self.node_id,
            "operation": self.operation,
            "status": self.status,
            "reasons": list(self.reasons),
            "checks": dict(self.checks),
            "candidate_rule_hash": self.candidate_rule_hash,
        }


@dataclass(frozen=True)
class V3PromptGateReport:
    schema_version: str
    overall_status: str
    decisions: tuple[V3PromptGateDecision, ...]
    proper_noun_lexicon_hash: str
    embedding_model_id: str
    accepted_for_atomic_step: bool
    deferred_patch_count: int
    rejected_patch_count: int
    report_hash: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "overall_status": self.overall_status,
            "decisions": [item.to_dict() for item in self.decisions],
            "proper_noun_lexicon_hash": self.proper_noun_lexicon_hash,
            "embedding_model_id": self.embedding_model_id,
            "accepted_for_atomic_step": self.accepted_for_atomic_step,
            "deferred_patch_count": self.deferred_patch_count,
            "rejected_patch_count": self.rejected_patch_count,
            "report_hash": self.report_hash,
        }


class V3PromptGate(V3ConfigBound):
    """只接受通用方法规则；一个节点失败则整个窗口不 step。"""

    def __init__(self, cfg: V3ProjectConfig) -> None:
        super().__init__(cfg)

    def evaluate(
        self,
        cfg: V3ProjectConfig,
        *,
        prompt_state: V3PromptState,
        patches: Sequence[V3PromptPatch],
        teacher: V3WindowTeacherPack,
        rich_loss: V3RichLossBundle,
        embedder: V3EmbeddingProvider,
        proper_noun_lexicon: Sequence[str] = (),
        self_audits: Mapping[str, Mapping[str, Any]] | None = None,
    ) -> V3PromptGateReport:
        self.require_config(cfg)
        rows = tuple(patches)
        state_by_id = prompt_state.by_id()
        if len(rows) != len(state_by_id) or {item.node_id for item in rows} != set(
            state_by_id
        ):
            raise V3PromptGateError("Prompt gate 必须收到 13 个唯一节点 patch")
        atom_by_id = self._atom_index(cfg, teacher)
        positive_atoms = {
            item.atom_id
            for item in rich_loss.reaction_atoms
            if item.joint_residual > float(cfg.get(cfg, "loss.reaction.epsilon"))
        }
        if not positive_atoms.issubset(atom_by_id):
            raise V3PromptGateError("RichLoss 正残差 atom 不在 Teacher pack")
        lexicon = self._proper_noun_lexicon(
            cfg,
            teacher=teacher,
            supplied=proper_noun_lexicon,
        )
        teacher_texts = self._teacher_texts(cfg, teacher)
        candidate_texts = {
            patch.node_id: _rule_text(patch)
            for patch in rows
            if patch.operation in {"add", "replace"}
        }
        semantic = self._semantic_redundancy(
            cfg,
            prompt_state=prompt_state,
            patches=rows,
            candidate_texts=candidate_texts,
            embedder=embedder,
        )
        all_topics = {
            topic
            for report in teacher.reports
            for topic in report.topic_codes
            if topic
        }
        decisions = []
        audits = {} if self_audits is None else dict(self_audits)
        for patch in sorted(rows, key=lambda item: item.node_id):
            decision = self._evaluate_one(
                cfg,
                patch=patch,
                node_kind=state_by_id[patch.node_id].node_kind,
                existing_rule_hashes={
                    item.rule_hash
                    for item in state_by_id[patch.node_id].learned_rules
                },
                atom_by_id=atom_by_id,
                positive_atoms=positive_atoms,
                all_topics=all_topics,
                lexicon=lexicon,
                teacher_texts=teacher_texts,
                semantic=semantic.get(patch.node_id, {}),
                self_audit=audits.get(patch.node_id, {}),
            )
            decisions.append(decision)
        rejected = sum(item.status == "REJECTED" for item in decisions)
        deferred = sum(item.status == "DEFERRED" for item in decisions)
        if rejected:
            overall = "REJECTED_ATOMIC"
        elif deferred:
            overall = "DEFERRED_ATOMIC"
        else:
            overall = "ACCEPTED_ATOMIC"
        core = {
            "schema_version": str(cfg.get(cfg, "prompt_gate.version")),
            "overall_status": overall,
            "decisions": [item.to_dict() for item in decisions],
            "proper_noun_lexicon_hash": _hash_json(list(lexicon)),
            "embedding_model_id": str(embedder.model_id),
            "accepted_for_atomic_step": overall == "ACCEPTED_ATOMIC",
            "deferred_patch_count": deferred,
            "rejected_patch_count": rejected,
        }
        return V3PromptGateReport(
            schema_version=str(cfg.get(cfg, "prompt_gate.version")),
            overall_status=overall,
            decisions=tuple(decisions),
            proper_noun_lexicon_hash=core["proper_noun_lexicon_hash"],
            embedding_model_id=str(embedder.model_id),
            accepted_for_atomic_step=overall == "ACCEPTED_ATOMIC",
            deferred_patch_count=deferred,
            rejected_patch_count=rejected,
            report_hash=_hash_json(core),
        )

    def _evaluate_one(
        self,
        cfg: V3ProjectConfig,
        *,
        patch: V3PromptPatch,
        node_kind: str,
        existing_rule_hashes: set[str],
        atom_by_id: Mapping[str, V3TeacherAtom],
        positive_atoms: set[str],
        all_topics: set[str],
        lexicon: Sequence[str],
        teacher_texts: Sequence[str],
        semantic: Mapping[str, Any],
        self_audit: Mapping[str, Any],
    ) -> V3PromptGateDecision:
        self.require_config(cfg)
        operation = patch.operation
        reasons: list[str] = []
        checks: dict[str, Any] = {"node_kind": node_kind}
        parts = (
            patch.information_structure.strip(),
            patch.operation_instruction.strip(),
            patch.evidence_inference_boundary.strip(),
            patch.invalidation.strip(),
        )
        support = tuple(patch.support_atom_ids)
        if len(support) != len(set(support)):
            reasons.append("support_atom_ids_duplicate")
        unknown = sorted(set(support) - set(atom_by_id))
        non_error = sorted(set(support) - positive_atoms)
        if unknown:
            reasons.append("unknown_support_atom")
        if non_error:
            reasons.append("support_atom_not_positive_residual")
        checks["unknown_support_atom_ids"] = unknown
        checks["non_error_support_atom_ids"] = non_error

        if operation == "preserve_only":
            if any(parts) or patch.replace_rule_hash or support:
                reasons.append("preserve_only_must_be_empty")
            candidate_hash = ""
        elif operation == "delete":
            if any(parts):
                reasons.append("delete_rule_body_must_be_empty")
            if patch.replace_rule_hash not in existing_rule_hashes:
                reasons.append("delete_rule_hash_not_found")
            candidate_hash = ""
        elif operation in {"add", "replace"}:
            if any(not value for value in parts):
                reasons.append("four_part_rule_incomplete")
            if operation == "add" and patch.replace_rule_hash:
                reasons.append("add_replace_hash_must_be_empty")
            if operation == "replace" and patch.replace_rule_hash not in existing_rule_hashes:
                reasons.append("replace_rule_hash_not_found")
            payload = {
                "information_structure": parts[0],
                "operation": parts[1],
                "evidence_inference_boundary": parts[2],
                "invalidation": parts[3],
            }
            candidate_hash = _hash_json(payload)
            rendered = _rule_text(patch)
            checks.update(
                self._content_checks(
                    cfg,
                    rendered=rendered,
                    lexicon=lexicon,
                    teacher_texts=teacher_texts,
                )
            )
            reasons.extend(
                key for key, passed in checks["content_gate"].items() if not passed
            )
            max_similarity = float(
                semantic.get("max_similarity", 0.0)
            )
            checks["max_same_layer_semantic_similarity"] = max_similarity
            checks["max_similarity_source"] = semantic.get("source")
            checks["requires_semantic_fusion"] = max_similarity > float(
                cfg.get(cfg, "prompt_gate.max_existing_rule_cosine_similarity")
            )
        else:
            raise V3PromptGateError(f"未知 patch operation: {operation}")

        if operation != "preserve_only":
            truthful_failures = sorted(
                key
                for key in (
                    "contains_named_entity",
                    "contains_date_or_number",
                    "copies_teacher_text",
                )
                if bool(self_audit.get(key))
            )
            checks["genericity_self_audit"] = dict(self_audit)
            if truthful_failures:
                reasons.append("model_genericity_self_audit_failed")
            atoms = [atom_by_id[item] for item in support if item in atom_by_id]
            documents = {atom.document_id_hash for atom in atoms}
            topics = {topic for atom in atoms for topic in atom.topic_codes if topic}
            signatures = {
                _normalize_sequence(atom.standardized_concept or atom.text)
                for atom in atoms
            }
            checks.update(
                {
                    "support_atom_count": len(set(support)),
                    "support_document_count": len(documents),
                    "support_topic_count": len(topics),
                    "independent_support_signature_count": len(signatures),
                }
            )
            if len(set(support)) < int(
                cfg.get(cfg, "prompt_gate.min_support_atoms")
            ):
                reasons.append("insufficient_support_atoms")
            if len(documents) < int(
                cfg.get(cfg, "prompt_gate.min_support_documents")
            ):
                reasons.append("insufficient_support_documents")
            if len(signatures) < int(
                cfg.get(cfg, "prompt_gate.min_support_atoms")
            ):
                reasons.append("support_atoms_not_independent")
            if len(all_topics) >= 2 and len(topics) < int(
                cfg.get(cfg, "prompt_gate.min_support_topics_when_available")
            ):
                reasons.append("insufficient_cross_topic_support")

        hard_reasons = tuple(sorted(set(reasons)))
        if hard_reasons:
            status = "REJECTED"
        elif operation != "preserve_only" and len(all_topics) < 2:
            status = "DEFERRED"
            hard_reasons = (str(cfg.get(cfg, "prompt_gate.single_topic_action")),)
        else:
            status = "ACCEPTED"
        return V3PromptGateDecision(
            node_id=patch.node_id,
            operation=operation,
            status=status,
            reasons=hard_reasons,
            checks=checks,
            candidate_rule_hash=candidate_hash,
        )

    def audit_fused_rule_content(
        self,
        cfg: V3ProjectConfig,
        *,
        rule: V3MethodRule,
        teacher: V3WindowTeacherPack | None,
        proper_noun_lexicon: Sequence[str] = (),
    ) -> dict[str, Any]:
        """复用 PreFusion 的防记忆规则审计，不向 RuleFusion 模型暴露 teacher。"""

        self.require_config(cfg)
        if teacher is None:
            lexicon = tuple(
                sorted(
                    {
                        str(item).strip()
                        for item in proper_noun_lexicon
                        if str(item).strip()
                    }
                )
            )
            teacher_texts: tuple[str, ...] = ()
        else:
            lexicon = self._proper_noun_lexicon(
                cfg,
                teacher=teacher,
                supplied=proper_noun_lexicon,
            )
            teacher_texts = self._teacher_texts(cfg, teacher)
        audit = self._content_checks(
            cfg,
            rendered=rule.rendered,
            lexicon=lexicon,
            teacher_texts=teacher_texts,
        )
        audit["accepted"] = all(audit["content_gate"].values())
        return audit

    def _content_checks(
        self,
        cfg: V3ProjectConfig,
        *,
        rendered: str,
        lexicon: Sequence[str],
        teacher_texts: Sequence[str],
    ) -> dict[str, Any]:
        self.require_config(cfg)
        normalized = _normalize_sequence(rendered)
        max_chars = int(cfg.get(cfg, "prompt_gate.max_rule_chars"))
        exact_n = int(cfg.get(cfg, "prompt_gate.exact_ngram_length"))
        maximum_ratio = 0.0
        exact_copy = False
        candidate_ngrams = {
            normalized[index : index + exact_n]
            for index in range(max(0, len(normalized) - exact_n + 1))
        }
        for teacher in teacher_texts:
            teacher_normalized = _normalize_sequence(teacher)
            maximum_ratio = max(
                maximum_ratio,
                SequenceMatcher(
                    None,
                    normalized,
                    teacher_normalized,
                    autojunk=False,
                ).ratio(),
            )
            if candidate_ngrams and any(
                ngram in teacher_normalized for ngram in candidate_ngrams
            ):
                exact_copy = True
        named_entities = sorted(
            term
            for term in lexicon
            if len(term) >= 2 and term.casefold() in rendered.casefold()
        )
        generic_entity_patterns = (
            r"《[^》]{2,80}》",
            r"\b[A-Z][A-Za-z&.-]+(?:\s+[A-Z][A-Za-z&.-]+)+\b",
            r"(?:^|[，。；：、\s])"
            r"[\u4e00-\u9fff]{2,12}(?:银行|证券|基金|集团|委员会|交易所|研究所)"
            r"(?=$|[，。；：、\s])",
        )
        generic_entity_hits = sorted(
            match.group(0).strip()
            for pattern in generic_entity_patterns
            for match in re.finditer(pattern, rendered)
        )
        content_gate = {
            "rule_length": len(rendered) <= max_chars,
            "numeric_literal": re.search(r"[0-9０-９]", rendered) is None,
            "path_or_url": re.search(
                r"(?:https?://|file://|(?:^|\s)[./~][^\s]+|[A-Za-z]:\\)",
                rendered,
                flags=re.IGNORECASE,
            )
            is None,
            "hash_or_id": re.search(
                r"\b[0-9a-f]{16,}\b|\b(?:node|doc|claim|atom|rpt|blk)[_-]",
                rendered,
                flags=re.IGNORECASE,
            )
            is None,
            "named_entity": not named_entities and not generic_entity_hits,
            "teacher_exact_ngram": not exact_copy,
            "teacher_sequence_similarity": maximum_ratio
            <= float(cfg.get(cfg, "prompt_gate.max_teacher_sequence_similarity")),
        }
        return {
            "content_gate": content_gate,
            "named_entity_hits": [*named_entities, *generic_entity_hits],
            "max_teacher_sequence_similarity": maximum_ratio,
            "teacher_exact_ngram_hit": exact_copy,
        }

    def _semantic_redundancy(
        self,
        cfg: V3ProjectConfig,
        *,
        prompt_state: V3PromptState,
        patches: Sequence[V3PromptPatch],
        candidate_texts: Mapping[str, str],
        embedder: V3EmbeddingProvider,
    ) -> dict[str, dict[str, Any]]:
        self.require_config(cfg)
        if not candidate_texts:
            return {}
        state_by_id = prompt_state.by_id()
        records: list[tuple[str, str, str, str]] = []
        for node_id, text in sorted(candidate_texts.items()):
            records.append((f"candidate:{node_id}", node_id, "candidate", text))
        for node in prompt_state.nodes:
            for rule in node.learned_rules:
                records.append(
                    (
                        f"existing:{node.node_id}:{rule.rule_hash}",
                        node.node_id,
                        "existing",
                        rule.rendered,
                    )
                )
        raw = np.asarray(
            embedder.encode(cfg, [item[3] for item in records]),
            dtype=np.float64,
        )
        if raw.ndim != 2 or raw.shape[0] != len(records) or not np.isfinite(raw).all():
            raise V3PromptGateError("Prompt gate embedding shape/finite 合同失败")
        norms = np.linalg.norm(raw, axis=1)
        if np.any(norms <= 0):
            raise V3PromptGateError("Prompt gate embedding 含零向量")
        vectors = raw / norms[:, None]
        by_key = {record[0]: vectors[index] for index, record in enumerate(records)}
        patch_by_id = {item.node_id: item for item in patches}
        result: dict[str, dict[str, Any]] = {}
        for node_id in sorted(candidate_texts):
            node_kind = state_by_id[node_id].node_kind
            candidate = by_key[f"candidate:{node_id}"]
            comparisons = []
            for key, peer_node, peer_kind, _ in records:
                if key == f"candidate:{node_id}":
                    continue
                if state_by_id[peer_node].node_kind != node_kind:
                    continue
                if peer_kind == "existing":
                    replaced = patch_by_id[node_id].replace_rule_hash
                    if replaced and key.endswith(f":{replaced}"):
                        continue
                similarity = float(np.clip(candidate.dot(by_key[key]), -1.0, 1.0))
                comparisons.append((similarity, key))
            if comparisons:
                similarity, source = max(comparisons, key=lambda item: (item[0], item[1]))
            else:
                similarity, source = 0.0, None
            result[node_id] = {
                "max_similarity": similarity,
                "source": source,
            }
        return result

    def _atom_index(
        self,
        cfg: V3ProjectConfig,
        teacher: V3WindowTeacherPack,
    ) -> dict[str, V3TeacherAtom]:
        self.require_config(cfg)
        result = {}
        for report in teacher.reports:
            for atom in report.atoms:
                if atom.atom_id in result:
                    raise V3PromptGateError(f"Teacher atom_id 重复: {atom.atom_id}")
                result[atom.atom_id] = atom
        return result

    def _proper_noun_lexicon(
        self,
        cfg: V3ProjectConfig,
        *,
        teacher: V3WindowTeacherPack,
        supplied: Sequence[str],
    ) -> tuple[str, ...]:
        self.require_config(cfg)
        values = {str(item).strip() for item in supplied if str(item).strip()}
        for report in teacher.reports:
            values.update(str(item).strip() for item in report.topic_codes if str(item).strip())
            self._collect_named_feature_values(cfg, report.feature_pack, values)
        generic_allowlist = {
            "市场",
            "资产",
            "行业",
            "公司",
            "银行",
            "基金",
            "政府",
            "央行",
            "交易所",
            "需求",
            "供给",
            "盈利",
            "估值",
            "流动性",
            "风险",
            "证据",
            "数据",
            "因果",
            "结论",
        }
        return tuple(sorted(item for item in values - generic_allowlist if len(item) >= 2))

    def _collect_named_feature_values(
        self,
        cfg: V3ProjectConfig,
        value: Any,
        output: set[str],
    ) -> None:
        self.require_config(cfg)
        named_keys = {
            "entity",
            "entities",
            "institution",
            "institutions",
            "company",
            "companies",
            "asset_name",
            "author",
            "organization",
            "proper_nouns",
        }
        if isinstance(value, Mapping):
            for key, child in value.items():
                if str(key).casefold() in named_keys:
                    if isinstance(child, str) and child.strip():
                        output.add(child.strip())
                    elif isinstance(child, (list, tuple)):
                        output.update(
                            str(item).strip()
                            for item in child
                            if isinstance(item, str) and item.strip()
                        )
                else:
                    self._collect_named_feature_values(cfg, child, output)
        elif isinstance(value, (list, tuple)):
            for child in value:
                self._collect_named_feature_values(cfg, child, output)

    def _teacher_texts(
        self,
        cfg: V3ProjectConfig,
        teacher: V3WindowTeacherPack,
    ) -> tuple[str, ...]:
        self.require_config(cfg)
        values = []
        for report in teacher.reports:
            values.append(report.report_text)
            for atom in report.atoms:
                values.extend([atom.text, atom.standardized_concept])
        return tuple(item for item in values if str(item).strip())
