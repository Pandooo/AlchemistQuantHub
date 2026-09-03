"""把 v2 learned rules 只读提取为经严格门控的 v3 初始方法规则。"""

from __future__ import annotations

import hashlib
import json
import os
import re
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

import numpy as np

from quant_core.runtime import resolve_cache_dir

from .v3_config import V3ConfigBound, V3ProjectConfig
from .v3_data import V3TeacherAssetMigration
from .v3_loss import V3EmbeddingProvider
from .v3_prompt import V3PromptCompiler
from .v3_rule_fusion import V3RuleFusionWorkflow
from .v3_types import V3MethodRule, V3PromptState, V3TeacherAtom


class V3RuleMigrationError(RuntimeError):
    """v2 源身份、证据支持、语义门或只读证明失败。"""


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _hash_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _hash_text(value: str) -> str:
    return _hash_bytes(value.encode("utf-8"))


def _hash_json(value: Any) -> str:
    return _hash_text(_canonical_json(value))


def _hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _normalize(value: str) -> str:
    return re.sub(r"[^\w\u4e00-\u9fff]+", "", value.casefold())


def _atomic_json(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    content = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        indent=2,
    ).encode("utf-8")
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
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


@dataclass(frozen=True)
class V3RuleMigrationResult:
    prompt_state: V3PromptState
    manifest: dict[str, Any]
    manifest_path: Path
    manifest_hash: str


class V3RuleMigration(V3ConfigBound):
    """不恢复 v2 Prompt；只迁移有跨文档、跨 Topic 证据的方法规则。"""

    def __init__(
        self,
        cfg: V3ProjectConfig,
        *,
        prompt_compiler: V3PromptCompiler | None = None,
        rule_fusion: V3RuleFusionWorkflow | None = None,
    ) -> None:
        super().__init__(cfg)
        self._prompts = prompt_compiler or V3PromptCompiler(cfg)
        self._rule_fusion = rule_fusion or V3RuleFusionWorkflow(
            cfg,
            prompts=self._prompts,
        )

    def migrate(
        self,
        cfg: V3ProjectConfig,
        *,
        teacher_assets: V3TeacherAssetMigration,
        embedder: V3EmbeddingProvider,
    ) -> V3RuleMigrationResult:
        self.require_config(cfg)
        migration = cfg.get(cfg, "migration.v2_candidate_rules")
        if migration["enabled"] is not True:
            raise V3RuleMigrationError("v2 candidate rule migration 未启用")
        if any(
            bool(migration[key])
            for key in (
                "migrate_training_cursor",
                "migrate_prompt_state_directly",
                "migrate_call_cache",
            )
        ):
            raise V3RuleMigrationError("v3 禁止恢复 v2 cursor/Prompt/cache")
        source_root = self._project_path(
            cfg,
            str(migration["source_run_root"]),
        )
        source_spec = self._project_path(
            cfg,
            str(migration["source_spec_path"]),
        )
        resume_path = source_root / str(migration["source_resume_filename"])
        source_before = self._source_snapshot(
            cfg,
            source_root=source_root,
            source_spec=source_spec,
        )
        self._validate_expected_source_hashes(
            cfg,
            resume_path=resume_path,
            source_spec=source_spec,
        )
        resume = self._read_json(resume_path)
        self._validate_resume(cfg, resume)
        state = resume["state"]
        active_rows, active_keys = self._active_rules(cfg, state)
        attempted = self._attempted_rows(cfg, state)
        direction_by_key = self._direction_index(
            cfg,
            source_root=source_root,
            attempted=attempted,
        )
        atom_by_id = self._atom_index(cfg, teacher_assets)
        teacher_text_by_document = {
            report.document_id_hash: (
                report.report_text,
                *(atom.text for atom in report.atoms),
                *(atom.standardized_concept for atom in report.atoms),
            )
            for report in teacher_assets.reports_by_document_id.values()
        }

        candidates = []
        for row in active_rows:
            key = (row["source_node_id"], row["source_rule"])
            history = direction_by_key.get(key)
            if history is None:
                raise V3RuleMigrationError(
                    f"active rule 无唯一 v2 direction: {row['source_rule_hash']}"
                )
            candidates.append(
                self._candidate(
                    cfg,
                    row=row,
                    history=history,
                    atom_by_id=atom_by_id,
                    teacher_text_by_document=teacher_text_by_document,
                )
            )
        eligible, dedup_audits = self._semantic_dedup(
            cfg,
            candidates=candidates,
            embedder=embedder,
        )
        eligible_by_source_hash = {
            item["fusion_source_hash"]: item for item in eligible
        }
        for candidate in candidates:
            dedup = dedup_audits.get(candidate["fusion_source_hash"])
            if dedup is not None:
                candidate.update(dedup)
            elif candidate["fusion_source_hash"] in eligible_by_source_hash:
                candidate["status"] = "ELIGIBLE_FOR_LUNA_FUSION"

        initial = self._prompts.initialize(cfg)
        candidate_sources = self._candidate_sources_by_node(
            cfg,
            prompt_state=initial,
            eligible=eligible,
        )
        fusion = self._rule_fusion.run_initialization(
            cfg,
            run_identity=f"migration-{cfg.config_hash}",
            prompt_state=initial,
            candidate_sources_by_node=candidate_sources,
            embedder=embedder,
        )
        if not fusion.accepted_for_atomic_step:
            raise V3RuleMigrationError(
                "v2 候选的 13-call Luna RuleFusion 未通过 PostFusion Gate"
            )
        migrated_state = self._prompts.apply_fused_rule_sets(
            cfg,
            initial,
            fusion.fused_rule_sets(),
        )
        attempted_only = [
            {
                "source_node_id": str(item["node_id"]),
                "source_rule": str(item["prompt_patch"]),
                "source_rule_hash": _hash_text(str(item["prompt_patch"])),
                "window_id": str(item["window_id"]),
                "epoch": int(item["epoch"]),
                "direction_hash": str(item["direction_hash"]),
                "status": "PRESERVED_ATTEMPT_NOT_ACTIVE_AT_V2_BARRIER",
            }
            for item in attempted
            if (str(item["node_id"]), str(item["prompt_patch"]))
            not in active_keys
        ]
        source_after = self._source_snapshot(
            cfg,
            source_root=source_root,
            source_spec=source_spec,
        )
        if source_after != source_before:
            raise V3RuleMigrationError("v2 源 artifact 在迁移过程中发生变化")
        status_counts: dict[str, int] = defaultdict(int)
        for row in candidates:
            status_counts[str(row["status"])] += 1
        manifest_core = {
            "schema_version": "v2_rule_candidate_migration.v2",
            "protocol_version": str(migration["protocol_version"]),
            "config_hash": cfg.config_hash,
            "teacher_asset_migration_hash": (
                teacher_assets.migration_manifest_hash
            ),
            "v2_teacher_equivalence_hash": (
                teacher_assets.v2_equivalence_manifest_hash
            ),
            "embedding_model_id": str(embedder.model_id),
            "semantic_dedup_threshold": float(
                migration["semantic_dedup_threshold"]
            ),
            "source_proof": {
                "expected_identity": str(
                    migration["expected_source_identity"]
                ),
                "resume_file_hash": source_before["resume_file_hash"],
                "source_spec_file_hash": source_before["source_spec_file_hash"],
                "source_tree_hash": source_before["source_tree_hash"],
                "source_tree_file_count": source_before["source_tree_file_count"],
                "before_equals_after": True,
                "source_read_only": True,
            },
            "non_reuse_proof": {
                "training_cursor_migrated": False,
                "prompt_state_directly_migrated": False,
                "call_cache_migrated": False,
                "v2_output_or_loss_migrated": False,
                "learned_rules_used_as_candidates_only": True,
            },
            "counts": {
                "source_prompt_nodes": int(
                    migration["expected_source_prompt_node_count"]
                ),
                "active_v2_rules": len(active_rows),
                "attempted_v2_patches": len(attempted),
                "attempted_not_active": len(attempted_only),
                "eligible_candidates_for_luna": len(eligible),
                "initial_rule_fusion_calls": fusion.logical_call_count,
                "initial_rule_fusion_activation_ledgers": len(
                    fusion.all_invocation_summaries
                ),
                "initial_rule_fusion_repair_rounds": len(
                    fusion.repair_history
                ),
                "candidate_status_counts": dict(sorted(status_counts.items())),
                "v3_rules_by_node": {
                    node.node_id: len(node.learned_rules)
                    for node in migrated_state.nodes
                },
            },
            "candidates": candidates,
            "attempted_not_active": attempted_only,
            "eligible_candidates": eligible,
            "initial_rule_fusion": {
                "output_hash": fusion.output_hash,
                "logical_call_count": fusion.logical_call_count,
                "barrier_trace": fusion.barrier_trace.to_dict(),
                "outputs": [item.to_dict() for item in fusion.outputs],
                "gate_report": fusion.gate_report,
                "repair_history": [
                    dict(item) for item in fusion.repair_history
                ],
                "final_stable_call_identities": [
                    {
                        key: row[key]
                        for key in (
                            "call_id",
                            "node_id",
                            "model_role",
                            "model",
                            "reasoning_effort",
                            "config_hash",
                            "request_hash",
                            "system_prompt_hash",
                            "output_schema_hash",
                            "native_output_schema_hash",
                            "response_hash",
                            "command_contract_hash",
                            "sandbox_profile_contract_hash",
                            "sandbox_input_manifest_hash",
                        )
                    }
                    for row in fusion.invocation_summaries
                ],
                "stable_call_identities": [
                    {
                        key: row[key]
                        for key in (
                            "call_id",
                            "node_id",
                            "model_role",
                            "model",
                            "reasoning_effort",
                            "config_hash",
                            "request_hash",
                            "system_prompt_hash",
                            "output_schema_hash",
                            "native_output_schema_hash",
                            "response_hash",
                            "command_contract_hash",
                            "sandbox_profile_contract_hash",
                            "sandbox_input_manifest_hash",
                        )
                    }
                    for row in fusion.all_invocation_summaries
                ],
            },
            "initial_empty_prompt_context_hash": initial.context_hash,
            "migrated_prompt_context_hash": migrated_state.context_hash,
        }
        manifest_hash = _hash_json(manifest_core)
        manifest = {**manifest_core, "manifest_hash": manifest_hash}
        path = self.output_path(cfg)
        if path.is_file():
            existing = self._read_json(path)
            if existing != manifest:
                raise V3RuleMigrationError(
                    "同 config 的既有 migration manifest 与重算结果不一致"
                )
        else:
            _atomic_json(path, manifest)
        return V3RuleMigrationResult(
            prompt_state=migrated_state,
            manifest=manifest,
            manifest_path=path,
            manifest_hash=manifest_hash,
        )

    def output_path(self, cfg: V3ProjectConfig) -> Path:
        self.require_config(cfg)
        artifacts = cfg.get(cfg, "runtime.artifacts")
        root = resolve_cache_dir(
            str(artifacts["user"]),
            str(artifacts["module"]),
            str(artifacts["name"]),
        )
        filename = str(
            cfg.get(cfg, "migration.v2_candidate_rules.output_filename")
        )
        if Path(filename).name != filename:
            raise V3RuleMigrationError("migration output_filename 非安全文件名")
        return root / "migrations" / cfg.config_hash / filename

    def _active_rules(
        self,
        cfg: V3ProjectConfig,
        state: Mapping[str, Any],
    ) -> tuple[list[dict[str, Any]], set[tuple[str, str]]]:
        self.require_config(cfg)
        prompt = state.get("candidate_prompt_state")
        if not isinstance(prompt, Mapping):
            raise V3RuleMigrationError("v2 resume 缺 candidate_prompt_state")
        nodes = prompt.get("nodes")
        if not isinstance(nodes, list):
            raise V3RuleMigrationError("v2 candidate Prompt nodes 非法")
        expected_nodes = int(
            cfg.get(
                cfg,
                "migration.v2_candidate_rules.expected_source_prompt_node_count",
            )
        )
        if len(nodes) != expected_nodes:
            raise V3RuleMigrationError("v2 source Prompt node 数漂移")
        rows = []
        keys: set[tuple[str, str]] = set()
        for node_position, node in enumerate(nodes):
            if not isinstance(node, Mapping):
                raise V3RuleMigrationError("v2 source Prompt node 非对象")
            node_id = str(node.get("node_id") or "")
            node_kind = str(node.get("node_kind") or "")
            operator_id = node.get("operator_id")
            rules = node.get("learned_rules")
            if not isinstance(rules, list):
                raise V3RuleMigrationError("v2 source learned_rules 非列表")
            for rule_position, raw in enumerate(rules):
                rule = str(raw).strip()
                key = (node_id, rule)
                if not rule or key in keys:
                    raise V3RuleMigrationError("v2 active rule 为空或重复")
                keys.add(key)
                rows.append(
                    {
                        "source_node_id": node_id,
                        "source_node_kind": node_kind,
                        "source_operator_id": (
                            None if operator_id is None else str(operator_id)
                        ),
                        "source_node_position": node_position,
                        "source_rule_position": rule_position,
                        "source_rule": rule,
                        "source_rule_hash": _hash_text(rule),
                    }
                )
        expected_rules = int(
            cfg.get(
                cfg,
                "migration.v2_candidate_rules.expected_active_rule_count",
            )
        )
        if len(rows) != expected_rules:
            raise V3RuleMigrationError("v2 active rule 数漂移")
        return rows, keys

    def _attempted_rows(
        self,
        cfg: V3ProjectConfig,
        state: Mapping[str, Any],
    ) -> list[dict[str, Any]]:
        self.require_config(cfg)
        raw = state.get("attempted_prompt_patch_history")
        if not isinstance(raw, list) or any(
            not isinstance(item, Mapping) for item in raw
        ):
            raise V3RuleMigrationError("v2 attempted patch history 非法")
        rows = [dict(item) for item in raw]
        expected = int(
            cfg.get(
                cfg,
                "migration.v2_candidate_rules.expected_attempted_patch_count",
            )
        )
        if len(rows) != expected:
            raise V3RuleMigrationError("v2 attempted patch 数漂移")
        keys = [
            (str(item.get("node_id")), str(item.get("prompt_patch")))
            for item in rows
        ]
        if len(keys) != len(set(keys)):
            raise V3RuleMigrationError("v2 attempted node/patch 重复")
        return rows

    def _direction_index(
        self,
        cfg: V3ProjectConfig,
        *,
        source_root: Path,
        attempted: Sequence[Mapping[str, Any]],
    ) -> dict[tuple[str, str], dict[str, Any]]:
        self.require_config(cfg)
        output: dict[tuple[str, str], dict[str, Any]] = {}
        trace_cache: dict[tuple[int, str], tuple[dict[str, Any], dict[str, Any]]] = {}
        for history in attempted:
            epoch = int(history["epoch"])
            window_id = str(history["window_id"])
            cache_key = (epoch, window_id)
            if cache_key not in trace_cache:
                phase = window_id.split(":", 1)[0]
                window_root = (
                    source_root
                    / "epochs"
                    / f"epoch_{epoch:03d}"
                    / phase
                    / window_id
                )
                trace = self._read_json(window_root / "trace.json")
                rich_loss = self._read_json(window_root / "rich_loss.json")
                if trace.get("window", {}).get("window_id") != window_id:
                    raise V3RuleMigrationError("v2 trace window identity 漂移")
                if rich_loss.get("window_id") != window_id:
                    raise V3RuleMigrationError("v2 rich loss window identity 漂移")
                trace_cache[cache_key] = (trace, rich_loss)
            trace, rich_loss = trace_cache[cache_key]
            directions = trace.get("directions")
            if not isinstance(directions, list):
                raise V3RuleMigrationError("v2 trace directions 非列表")
            matches = [
                item
                for item in directions
                if isinstance(item, Mapping)
                and item.get("output_hash") == history.get("direction_hash")
            ]
            if len(matches) != 1:
                raise V3RuleMigrationError("v2 direction hash 未唯一命中")
            direction = dict(matches[0])
            if direction.get("node_id") != history.get("node_id"):
                raise V3RuleMigrationError("v2 direction node identity 漂移")
            if direction.get("proposed_prompt_patch") != history.get(
                "prompt_patch"
            ):
                raise V3RuleMigrationError("v2 direction patch 文本漂移")
            if rich_loss.get("payload_hash") != history.get(
                "rich_loss_payload_hash"
            ):
                raise V3RuleMigrationError("v2 direction RichLoss hash 漂移")
            residuals = rich_loss.get("residual_items")
            if not isinstance(residuals, list):
                raise V3RuleMigrationError("v2 residual_items 非列表")
            positive_ids = {
                str(item.get("atom_id"))
                for item in residuals
                if isinstance(item, Mapping)
                and float(item.get("distance") or 0.0) > 0.0
            }
            support = tuple(map(str, direction.get("evidence_atom_ids") or ()))
            direction["positive_residual_support_atom_ids"] = [
                atom_id for atom_id in support if atom_id in positive_ids
            ]
            direction["window_id"] = window_id
            direction["epoch"] = epoch
            direction["rich_loss_payload_hash"] = str(
                rich_loss["payload_hash"]
            )
            key = (str(history["node_id"]), str(history["prompt_patch"]))
            if key in output:
                raise V3RuleMigrationError("v2 direction node/patch 重复")
            output[key] = direction
        return output

    def _candidate(
        self,
        cfg: V3ProjectConfig,
        *,
        row: Mapping[str, Any],
        history: Mapping[str, Any],
        atom_by_id: Mapping[str, V3TeacherAtom],
        teacher_text_by_document: Mapping[str, Sequence[str]],
    ) -> dict[str, Any]:
        self.require_config(cfg)
        migration = cfg.get(cfg, "migration.v2_candidate_rules")
        source_kind = str(row["source_node_kind"])
        if source_kind == "semantic":
            operator = str(row["source_operator_id"])
            target_operator = migration["semantic_operator_map"].get(operator)
            if target_operator is None:
                raise V3RuleMigrationError(
                    f"v2 operator 无 v3 映射: {operator}"
                )
            target_group = str(target_operator)
        elif source_kind == "generation":
            target_group = "alpha_shared"
        else:
            raise V3RuleMigrationError(f"未知 v2 node_kind: {source_kind}")
        support = tuple(
            dict.fromkeys(
                map(
                    str,
                    history.get("positive_residual_support_atom_ids") or (),
                )
            )
        )
        unknown = sorted(set(support) - set(atom_by_id))
        atoms = [atom_by_id[item] for item in support if item in atom_by_id]
        documents = {atom.document_id_hash for atom in atoms}
        topics = {topic for atom in atoms for topic in atom.topic_codes if topic}
        signatures = {
            _normalize(atom.standardized_concept or atom.text) for atom in atoms
        }
        operation = self._normalize_operation(cfg, str(row["source_rule"]))
        scaffold = migration["method_rule_scaffold"][target_group]
        rule_payload = {
            "information_structure": str(scaffold["information_structure"]),
            "operation": operation,
            "evidence_inference_boundary": str(
                scaffold["evidence_inference_boundary"]
            ),
            "invalidation": str(scaffold["invalidation"]),
        }
        rendered = (
            f"当遇到{rule_payload['information_structure']}，"
            f"应{rule_payload['operation']}；"
            f"证据与推断边界：{rule_payload['evidence_inference_boundary']}；"
            f"失效条件：{rule_payload['invalidation']}。"
        )
        reasons = self._content_reasons(
            cfg,
            rendered=rendered,
            operation=operation,
        )
        if unknown:
            reasons.append("unknown_support_atom")
        if len(support) < int(migration["minimum_support_atoms"]):
            reasons.append("insufficient_support_atoms")
        if len(documents) < int(migration["minimum_support_documents"]):
            reasons.append("insufficient_support_documents")
        if len(topics) < int(migration["minimum_support_topics"]):
            reasons.append("insufficient_cross_topic_support")
        if len(signatures) < int(migration["minimum_support_atoms"]):
            reasons.append("support_atoms_not_independent")
        copy_audit = self._teacher_copy_audit(
            cfg,
            rendered=rendered,
            document_hashes=documents,
            teacher_text_by_document=teacher_text_by_document,
        )
        if copy_audit["exact_ngram_hit"]:
            reasons.append("teacher_exact_ngram")
        if copy_audit["max_sequence_similarity"] > float(
            cfg.get(cfg, "prompt_gate.max_teacher_sequence_similarity")
        ):
            reasons.append("teacher_sequence_similarity")
        status = "ELIGIBLE_FOR_SEMANTIC_DEDUP" if not reasons else "REJECTED"
        return {
            **dict(row),
            "fusion_source_hash": _hash_json(
                {
                    "source_node_id": str(row["source_node_id"]),
                    "source_rule_position": int(row["source_rule_position"]),
                    "source_rule_hash": str(row["source_rule_hash"]),
                    "source_direction_hash": str(history["output_hash"]),
                }
            ),
            "source_window_id": str(history["window_id"]),
            "source_epoch": int(history["epoch"]),
            "source_direction_hash": str(history["output_hash"]),
            "source_rich_loss_payload_hash": str(
                history["rich_loss_payload_hash"]
            ),
            "target_group": target_group,
            "target_node_policy": (
                "single_workflow_operator"
                if target_group != "alpha_shared"
                else str(migration["generation_target_policy"])
            ),
            "support_atom_ids": list(support),
            "support_document_hashes": sorted(documents),
            "support_topic_codes": sorted(topics),
            "independent_support_signature_count": len(signatures),
            "normalized_rule": rule_payload,
            "normalized_rule_hash": _hash_json(rule_payload),
            "rendered_rule": rendered,
            "teacher_copy_audit": copy_audit,
            "gate_reasons": sorted(set(reasons)),
            "status": status,
        }

    def _semantic_dedup(
        self,
        cfg: V3ProjectConfig,
        *,
        candidates: Sequence[dict[str, Any]],
        embedder: V3EmbeddingProvider,
    ) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
        self.require_config(cfg)
        eligible = [
            item
            for item in candidates
            if item["status"] == "ELIGIBLE_FOR_SEMANTIC_DEDUP"
        ]
        if not eligible:
            return [], {}
        raw = np.asarray(
            embedder.encode(cfg, [item["rendered_rule"] for item in eligible]),
            dtype=np.float64,
        )
        if (
            raw.ndim != 2
            or raw.shape[0] != len(eligible)
            or raw.shape[1] < 2
            or not np.isfinite(raw).all()
        ):
            raise V3RuleMigrationError("migration embedding shape/finite 非法")
        norms = np.linalg.norm(raw, axis=1)
        if np.any(norms <= 0):
            raise V3RuleMigrationError("migration embedding 含零向量")
        vectors = raw / norms[:, None]
        threshold = float(
            cfg.get(
                cfg,
                "migration.v2_candidate_rules.semantic_dedup_threshold",
            )
        )
        prior_indices: list[int] = []
        audits: dict[str, dict[str, Any]] = {}
        for index, candidate in enumerate(eligible):
            peers = [
                prior
                for prior in prior_indices
                if eligible[prior]["target_group"] == candidate["target_group"]
            ]
            similarities = [
                (float(np.clip(vectors[index].dot(vectors[prior]), -1.0, 1.0)), prior)
                for prior in peers
            ]
            maximum, duplicate_index = (
                max(similarities, key=lambda item: (item[0], -item[1]))
                if similarities
                else (0.0, -1)
            )
            representative = (
                eligible[duplicate_index] if duplicate_index >= 0 else None
            )
            audits[candidate["fusion_source_hash"]] = {
                "status": (
                    "ELIGIBLE_FOR_LUNA_FUSION_OVERLAP"
                    if maximum > threshold
                    else "ELIGIBLE_FOR_LUNA_FUSION_DISTINCT"
                ),
                "semantic_overlap_diagnostic_only": True,
                "semantic_nearest_fusion_source_hash": (
                    representative["fusion_source_hash"]
                    if representative is not None
                    else None
                ),
                "semantic_similarity": maximum,
            }
            prior_indices.append(index)
        normalized = []
        for candidate in eligible:
            rule = dict(candidate["normalized_rule"])
            normalized.append(
                {
                    "fusion_source_hash": candidate["fusion_source_hash"],
                    "source_rule_hash": candidate["source_rule_hash"],
                    "source_node_id": candidate["source_node_id"],
                    "target_group": candidate["target_group"],
                    "target_node_policy": candidate["target_node_policy"],
                    "rule": rule,
                    "rule_hash": _hash_text(_canonical_json(rule)),
                    "support_atom_ids": list(candidate["support_atom_ids"]),
                    "support_document_hashes": list(
                        candidate["support_document_hashes"]
                    ),
                    "support_topic_codes": list(
                        candidate["support_topic_codes"]
                    ),
                }
            )
        return normalized, audits

    def _candidate_sources_by_node(
        self,
        cfg: V3ProjectConfig,
        *,
        prompt_state: V3PromptState,
        eligible: Sequence[Mapping[str, Any]],
    ) -> dict[str, tuple[tuple[str, V3MethodRule], ...]]:
        """把硬门合格的 v2 来源映射到 8 Workflow + 4 Alpha；Beta 无直迁。"""

        self.require_config(cfg)
        rows: dict[str, list[tuple[str, V3MethodRule]]] = {
            node.node_id: [] for node in prompt_state.nodes
        }
        for candidate in eligible:
            group = str(candidate["target_group"])
            if group == "alpha_shared":
                targets = tuple(
                    node.node_id
                    for node in prompt_state.nodes
                    if node.node_kind == "alpha"
                )
            else:
                targets = tuple(
                    node.node_id
                    for node in prompt_state.nodes
                    if node.node_kind == "workflow" and node.operator_id == group
                )
            if not targets:
                raise V3RuleMigrationError(f"v3 target group 无节点: {group}")
            payload = dict(candidate["rule"])
            rule = V3MethodRule(
                information_structure=str(payload["information_structure"]),
                operation=str(payload["operation"]),
                evidence_inference_boundary=str(
                    payload["evidence_inference_boundary"]
                ),
                invalidation=str(payload["invalidation"]),
                rule_hash=str(candidate["rule_hash"]),
            )
            source_hash = str(candidate["fusion_source_hash"])
            for node_id in targets:
                rows[node_id].append((source_hash, rule))
        result = {
            node_id: tuple(sorted(values, key=lambda item: item[0]))
            for node_id, values in rows.items()
        }
        for node_id, values in result.items():
            hashes = [item[0] for item in values]
            if len(hashes) != len(set(hashes)):
                raise V3RuleMigrationError(
                    f"{node_id} v2 fusion source hash 重复"
                )
        return result

    def _normalize_operation(self, cfg: V3ProjectConfig, raw: str) -> str:
        self.require_config(cfg)
        migration = cfg.get(cfg, "migration.v2_candidate_rules")
        value = raw.strip()
        replacements = sorted(
            migration["normalization_replacements"].items(),
            key=lambda item: (-len(str(item[0])), str(item[0])),
        )
        for source, target in replacements:
            value = re.sub(
                re.escape(str(source)),
                str(target),
                value,
                flags=re.IGNORECASE,
            )
        sensitive = [
            *map(str, migration["source_specific_terms"]),
            *map(str, migration["forbidden_legacy_terms"]),
        ]

        def parenthetical(match: re.Match[str]) -> str:
            content = match.group(1)
            if re.search(r"[0-9０-９]", content) or any(
                term.casefold() in content.casefold() for term in sensitive
            ):
                return ""
            return match.group(0)

        value = re.sub(r"[（(]([^（）()]*)[）)]", parenthetical, value)
        value = re.sub(r"\s+", "", value)
        value = re.sub(r"[；;。]+$", "", value)
        return value

    def _content_reasons(
        self,
        cfg: V3ProjectConfig,
        *,
        rendered: str,
        operation: str,
    ) -> list[str]:
        self.require_config(cfg)
        migration = cfg.get(cfg, "migration.v2_candidate_rules")
        reasons = []
        if not operation:
            reasons.append("empty_normalized_operation")
        if len(rendered) > int(cfg.get(cfg, "prompt_gate.max_rule_chars")):
            reasons.append("rule_length")
        if re.search(r"[0-9０-９]", rendered):
            reasons.append("numeric_literal")
        if re.search(r"[一二三四五六七八九十百千万两]+(?:类|项|条|个|层|域|头|节点|出口)", rendered):
            reasons.append("numeric_quantifier")
        if re.search(
            r"(?:https?://|file://|(?:^|\s)[./~][^\s]+|[A-Za-z]:\\)",
            rendered,
            flags=re.IGNORECASE,
        ):
            reasons.append("path_or_url")
        if re.search(
            r"\b[0-9a-f]{16,}\b|\b(?:node|doc|claim|atom|rpt|blk)[_-]",
            rendered,
            flags=re.IGNORECASE,
        ):
            reasons.append("hash_or_id")
        for label, terms in (
            ("legacy_internal_term", migration["forbidden_legacy_terms"]),
            ("source_specific_entity", migration["source_specific_terms"]),
            ("fixed_topic_role", migration["fixed_topic_terms"]),
        ):
            hits = [
                str(term)
                for term in terms
                if str(term).casefold() in rendered.casefold()
            ]
            if hits:
                reasons.append(label)
        if re.search(r"《[^》]+》", rendered):
            reasons.append("named_report")
        if re.search(
            r"(?:^|[，。；：、\s])"
            r"[\u4e00-\u9fff]{2,12}(?:银行|证券|基金|集团|委员会|交易所|研究所)"
            r"(?=$|[，。；：、\s])",
            rendered,
        ):
            reasons.append("named_institution")
        return sorted(set(reasons))

    def _teacher_copy_audit(
        self,
        cfg: V3ProjectConfig,
        *,
        rendered: str,
        document_hashes: set[str],
        teacher_text_by_document: Mapping[str, Sequence[str]],
    ) -> dict[str, Any]:
        self.require_config(cfg)
        normalized = _normalize(rendered)
        ngram_length = int(cfg.get(cfg, "prompt_gate.exact_ngram_length"))
        ngrams = {
            normalized[index : index + ngram_length]
            for index in range(max(0, len(normalized) - ngram_length + 1))
        }
        exact = False
        maximum = 0.0
        compared = 0
        for document_hash in sorted(document_hashes):
            for teacher in teacher_text_by_document.get(document_hash, ()):
                teacher_normalized = _normalize(str(teacher))
                if not teacher_normalized:
                    continue
                compared += 1
                if ngrams and any(ngram in teacher_normalized for ngram in ngrams):
                    exact = True
                maximum = max(
                    maximum,
                    SequenceMatcher(
                        None,
                        normalized,
                        teacher_normalized,
                        autojunk=False,
                    ).ratio(),
                )
        return {
            "compared_support_text_count": compared,
            "exact_ngram_hit": exact,
            "max_sequence_similarity": maximum,
        }

    def _atom_index(
        self,
        cfg: V3ProjectConfig,
        teacher_assets: V3TeacherAssetMigration,
    ) -> dict[str, V3TeacherAtom]:
        self.require_config(cfg)
        output = {}
        for report in teacher_assets.reports_by_document_id.values():
            for atom in report.atoms:
                if atom.atom_id in output:
                    raise V3RuleMigrationError(
                        f"teacher atom_id 重复: {atom.atom_id}"
                    )
                output[atom.atom_id] = atom
        return output

    def _validate_resume(
        self,
        cfg: V3ProjectConfig,
        resume: Mapping[str, Any],
    ) -> None:
        self.require_config(cfg)
        migration = cfg.get(cfg, "migration.v2_candidate_rules")
        expected_identity = str(migration["expected_source_identity"])
        if resume.get("schema_version") != "agent_workflow_training_resume.v2":
            raise V3RuleMigrationError("v2 resume schema 漂移")
        if resume.get("identity_hash") != expected_identity:
            raise V3RuleMigrationError("v2 resume identity_hash 漂移")
        identity = resume.get("identity")
        if not isinstance(identity, Mapping):
            raise V3RuleMigrationError("v2 resume identity 非对象")
        if identity.get("identity_hash") != expected_identity:
            raise V3RuleMigrationError("v2 inner identity_hash 漂移")
        if resume.get("checkpoint_hash") != migration[
            "expected_source_checkpoint_hash"
        ]:
            raise V3RuleMigrationError("v2 checkpoint hash 漂移")
        if not isinstance(resume.get("state"), Mapping):
            raise V3RuleMigrationError("v2 resume state 非对象")

    def _validate_expected_source_hashes(
        self,
        cfg: V3ProjectConfig,
        *,
        resume_path: Path,
        source_spec: Path,
    ) -> None:
        self.require_config(cfg)
        migration = cfg.get(cfg, "migration.v2_candidate_rules")
        actual_resume = _hash_file(resume_path)
        actual_spec = _hash_file(source_spec)
        if actual_resume != migration["expected_source_resume_file_hash"]:
            raise V3RuleMigrationError("v2 source resume 文件 hash 漂移")
        if actual_spec != migration["expected_source_spec_file_hash"]:
            raise V3RuleMigrationError("v2 source SPEC 文件 hash 漂移")

    def _source_snapshot(
        self,
        cfg: V3ProjectConfig,
        *,
        source_root: Path,
        source_spec: Path,
    ) -> dict[str, Any]:
        self.require_config(cfg)
        migration = cfg.get(cfg, "migration.v2_candidate_rules")
        resume = source_root / str(migration["source_resume_filename"])
        files = []
        for path in sorted(item for item in source_root.rglob("*") if item.is_file()):
            files.append(
                {
                    "path": path.relative_to(source_root).as_posix(),
                    "size": path.stat().st_size,
                    "sha256": _hash_file(path),
                }
            )
        return {
            "resume_file_hash": _hash_file(resume),
            "source_spec_file_hash": _hash_file(source_spec),
            "source_tree_file_count": len(files),
            "source_tree_hash": _hash_json(files),
        }

    def _project_path(self, cfg: V3ProjectConfig, raw: str) -> Path:
        self.require_config(cfg)
        path = Path(raw)
        if path.is_absolute() or ".." in path.parts:
            raise V3RuleMigrationError("migration source path 必须是项目内相对路径")
        resolved = (cfg.project_root / path).resolve()
        try:
            resolved.relative_to(cfg.project_root.resolve())
        except ValueError as exc:
            raise V3RuleMigrationError("migration source path 越出项目") from exc
        if not resolved.exists():
            raise V3RuleMigrationError(f"migration source 不存在: {resolved}")
        return resolved

    def _read_json(self, path: Path) -> dict[str, Any]:
        if not path.is_file():
            raise V3RuleMigrationError(f"JSON 不存在: {path}")
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise V3RuleMigrationError(f"JSON 非法: {path}") from exc
        if not isinstance(value, dict):
            raise V3RuleMigrationError(f"JSON 顶层不是对象: {path}")
        return value
