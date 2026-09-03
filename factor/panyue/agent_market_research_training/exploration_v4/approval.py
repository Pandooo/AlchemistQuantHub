"""v4 CP0 Topic ontology 审批 artifact 校验。"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from .config import V4ConfigBound, V4ProjectConfig


class V4ApprovalError(RuntimeError):
    """CP0/CP5 artifact 缺失、漂移或与 config 不一致。"""


def _hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


class V4ApprovalManager(V4ConfigBound):
    """任何 v4 Topic 写入前验证研究员 CP0 决议。"""

    def verify_cp0(self, cfg: V4ProjectConfig) -> dict[str, Any]:
        self.require_config(cfg)
        configured = cfg.get(cfg, "approvals.cp0_topic_ontology")
        path = cfg.project_root / str(configured["artifact"])
        if not path.is_file():
            raise V4ApprovalError(f"CP0 approval artifact 不存在: {path}")
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise V4ApprovalError("CP0 approval artifact JSON 非法") from exc
        if not isinstance(payload, dict):
            raise V4ApprovalError("CP0 approval artifact 顶层必须为对象")
        expected = {
            "schema_version": "research_approval.v1",
            "checkpoint": str(configured["checkpoint"]),
            "spec_version": "v4.0.0",
            "status": str(configured["status"]),
        }
        for key, value in expected.items():
            if payload.get(key) != value:
                raise V4ApprovalError(f"CP0 approval {key} 漂移")
        decision = payload.get("decision")
        evidence = payload.get("evidence")
        if not isinstance(decision, dict) or not isinstance(evidence, dict):
            raise V4ApprovalError("CP0 approval 缺 decision/evidence")
        axis = tuple(
            str(item["topic_code"])
            for item in cfg.get(cfg, "data.topic_registry.axis")
        )
        if tuple(map(str, decision.get("topic_axis_order") or ())) != axis:
            raise V4ApprovalError("CP0 approval Topic axis 与 config 不一致")
        aggregation = decision.get("aggregation")
        unknown = decision.get("unknown_policy")
        if not isinstance(aggregation, dict) or not isinstance(unknown, dict):
            raise V4ApprovalError("CP0 approval 聚合/UNKNOWN 决议缺失")
        decision_checks = {
            "aggregation.executor": (
                aggregation.get("executor"),
                cfg.get(cfg, "models.topic_aggregation.executor"),
            ),
            "aggregation.model": (
                aggregation.get("model"),
                cfg.get(cfg, "models.topic_aggregation.model"),
            ),
            "aggregation.min_cluster_documents": (
                aggregation.get("min_cluster_documents"),
                cfg.get(cfg, "data.topic_registry.min_cluster_documents"),
            ),
            "aggregation.corpus_mode": (
                aggregation.get("corpus_mode"),
                cfg.get(cfg, "data.annual_aggregation.corpus_mode"),
            ),
            "aggregation.min_cluster_documents_scope": (
                aggregation.get("min_cluster_documents_scope"),
                cfg.get(
                    cfg,
                    "data.topic_registry.min_cluster_documents_scope",
                ),
            ),
            "aggregation.snapshot_reclusters_all_visible_documents": (
                aggregation.get("snapshot_reclusters_all_visible_documents"),
                cfg.get(
                    cfg,
                    "data.topic_registry.snapshot_reclusters_all_visible_documents",
                ),
            ),
            "decision.classification_scope": (
                decision.get("classification_scope"),
                cfg.get(cfg, "data.topic_registry.classification_scope"),
            ),
            "unknown.participates_in_loss": (
                unknown.get("participates_in_loss"),
                cfg.get(
                    cfg,
                    "data.topic_registry.unknown.participates_in_loss",
                ),
            ),
            "unknown.participates_in_backward": (
                unknown.get("participates_in_backward"),
                cfg.get(
                    cfg,
                    "data.topic_registry.unknown.participates_in_backward",
                ),
            ),
        }
        for label, (actual, expected_value) in decision_checks.items():
            if actual != expected_value:
                raise V4ApprovalError(
                    f"CP0 approval {label} 与 config 不一致: "
                    f"{actual!r} != {expected_value!r}"
                )
        for path_field, hash_field in (
            ("spec_path", "spec_sha256"),
            ("topic_audit_path", "topic_audit_sha256"),
        ):
            source = cfg.project_root / str(evidence.get(path_field) or "")
            if not source.is_file():
                raise V4ApprovalError(f"CP0 evidence 文件不存在: {source}")
            actual_hash = _hash_file(source)
            if actual_hash != evidence.get(hash_field):
                raise V4ApprovalError(
                    f"CP0 evidence hash 漂移: {path_field}; "
                    f"expected={evidence.get(hash_field)}, actual={actual_hash}"
                )
        return payload

    def cp5_path(self, cfg: V4ProjectConfig) -> Path:
        """CP5 使用稳定项目约定路径，不从会话或环境变量猜测。"""

        self.require_config(cfg)
        return (
            cfg.source_path.parent
            / "approvals"
            / "FORMAL_TRAINING_APPROVAL_v4.0.0.json"
        )

    def verify_cp5(
        self,
        cfg: V4ProjectConfig,
        *,
        expected_evidence: Mapping[str, Any],
    ) -> dict[str, Any]:
        """验证人工 CP5 与本次 config/Registry/Matrix/ALIGN 身份完全绑定。"""

        self.require_config(cfg)
        if not bool(cfg.get(cfg, "project.formal_training_requires_human_approval")):
            raise V4ApprovalError("v4 正式训练不得关闭 CP5 人工批准")
        path = self.cp5_path(cfg)
        if not path.is_file():
            raise V4ApprovalError(
                "CP5 approval artifact 不存在；正式训练必须停在 "
                f"{cfg.get(cfg, 'project.pre_training_stop_status')}: {path}"
            )
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise V4ApprovalError("CP5 approval artifact JSON 非法") from exc
        if not isinstance(payload, dict):
            raise V4ApprovalError("CP5 approval artifact 顶层必须为对象")
        expected_header = {
            "schema_version": "research_approval.v1",
            "checkpoint": "CP5_FORMAL_TRAINING_APPROVAL",
            "spec_version": "v4.0.0",
            "status": "approved",
        }
        for key, value in expected_header.items():
            if payload.get(key) != value:
                raise V4ApprovalError(f"CP5 approval {key} 漂移")
        decision = payload.get("decision")
        evidence = payload.get("evidence")
        if not isinstance(decision, dict) or not isinstance(evidence, dict):
            raise V4ApprovalError("CP5 approval 缺 decision/evidence")
        if decision.get("formal_training_authorized") is not True:
            raise V4ApprovalError("CP5 未授权 formal_training")
        if decision.get("cloud_dispatch_mode") != "detached":
            raise V4ApprovalError("CP5 cloud_dispatch_mode 必须为 detached")
        expected = {"config_hash": cfg.config_hash, **dict(expected_evidence)}
        if evidence != expected:
            missing = sorted(set(expected) - set(evidence))
            extra = sorted(set(evidence) - set(expected))
            drift = sorted(
                key
                for key in set(expected) & set(evidence)
                if evidence[key] != expected[key]
            )
            raise V4ApprovalError(
                "CP5 evidence 与当前冻结身份不一致: "
                f"missing={missing}, extra={extra}, drift={drift}"
            )
        return payload


__all__ = ["V4ApprovalError", "V4ApprovalManager"]
