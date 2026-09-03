"""Context checkpoint 原子封版与 sample/month/epoch `.resume` 中继。"""

from __future__ import annotations

import json
import os
import shutil
import tempfile
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from hashlib import sha256
from pathlib import Path
from typing import Any

import pandas as pd

from quant_core.runtime import resolve_cache_dir

from .backward import NodeGradientSummary
from .config import ConfigBound, ProjectConfig
from .initializer import (
    IMMUTABLE_CONTRACT,
    OUTPUT_ARRAY_FIELDS,
    ContextNetworkState,
    NodeContext,
)

CHECKPOINT_SCHEMA = "context_checkpoint.v1.6"
CHECKPOINT_CACHE_NAME = "market_research_training_v1_6_checkpoints"


class CheckpointError(RuntimeError):
    """checkpoint/resume 身份、哈希或原子写合同失败。"""


class ResumeIdentityMismatch(CheckpointError):
    """active resume 完整但不属于当前运行身份。"""


@dataclass(frozen=True)
class ResumeSnapshot:
    """已完成内容哈希校验的 active resume 原始快照。"""

    payload: Mapping[str, Any]
    raw_bytes: bytes
    raw_sha256: str


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _hash_bytes(value: bytes) -> str:
    return sha256(value).hexdigest()


def _hash_text(value: str) -> str:
    return _hash_bytes(value.encode("utf-8"))


def _atomic_json(path: Path, value: Any) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(_canonical_json(value), encoding="utf-8")
    os.replace(tmp, path)


def _atomic_bytes(path: Path, value: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.",
        suffix=".tmp",
        dir=path.parent,
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(value)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _write_immutable_bytes(path: Path, value: bytes) -> None:
    if path.is_file():
        if path.read_bytes() != value:
            raise CheckpointError(f"不可变迁移产物发生漂移: {path}")
        return
    _atomic_bytes(path, value)
    if path.read_bytes() != value:
        raise CheckpointError(f"不可变迁移产物写后校验失败: {path}")


def _state_payload(state: ContextNetworkState) -> dict[str, Any]:
    return {
        "schema_version": state.schema_version,
        "config_hash": state.config_hash,
        "dataset_hash": state.dataset_hash,
        "topic_registry_version": state.topic_registry_version,
        "embedding_model": state.embedding_model,
        "master_seed": state.master_seed,
        "initializer_version": state.initializer_version,
        "layer_1": [_node_payload(node) for node in state.layer_1],
        "layer_2": [_node_payload(node) for node in state.layer_2],
        "beta_prototypes": [list(vector) for vector in state.beta_prototypes],
        "layer_2_head_membership": {head_id: list(node_ids) for head_id, node_ids in state.layer_2_head_membership},
        "beta_behavior_centers": [list(vector) for vector in state.beta_behavior_centers],
        "initialization_manifest": state.initialization_manifest,
    }


def _node_payload(node: NodeContext) -> dict[str, Any]:
    return {
        "layer_id": node.layer_id,
        "node_id": node.node_id,
        "node_seed": node.node_seed,
        "immutable_contract": node.immutable_contract,
        "prototype_context": node.prototype_context,
        "learned_rules": list(node.learned_rules),
        "prototype_document_ids": list(node.prototype_document_ids),
        "cluster_size": node.cluster_size,
        "operator_id": node.operator_id,
        "allowed_output_fields": list(node.allowed_output_fields),
        "prompt_template_version": node.prompt_template_version,
        "output_item_limits": [[field, limit] for field, limit in node.output_item_limits],
    }


def _state_from_payload(value: Mapping[str, Any]) -> ContextNetworkState:
    def node(raw: Mapping[str, Any]) -> NodeContext:
        return NodeContext(
            layer_id=int(raw["layer_id"]),
            node_id=str(raw["node_id"]),
            node_seed=int(raw["node_seed"]),
            immutable_contract=str(raw["immutable_contract"]),
            prototype_context=str(raw["prototype_context"]),
            learned_rules=tuple(map(str, raw["learned_rules"])),
            prototype_document_ids=tuple(map(str, raw["prototype_document_ids"])),
            cluster_size=int(raw["cluster_size"]),
            operator_id=str(raw.get("operator_id", "legacy_unspecified")),
            allowed_output_fields=tuple(
                map(
                    str,
                    raw.get("allowed_output_fields", OUTPUT_ARRAY_FIELDS),
                )
            ),
            prompt_template_version=str(raw.get("prompt_template_version", "node_prompt_template.v1")),
            output_item_limits=(
                tuple((str(field), int(limit)) for field, limit in raw["output_item_limits"].items())
                if isinstance(raw.get("output_item_limits"), Mapping)
                else tuple((str(field), int(limit)) for field, limit in raw.get("output_item_limits", []))
            ),
        )

    state = ContextNetworkState(
        schema_version=str(value["schema_version"]),
        config_hash=str(value["config_hash"]),
        dataset_hash=str(value["dataset_hash"]),
        topic_registry_version=str(value["topic_registry_version"]),
        embedding_model=str(value["embedding_model"]),
        master_seed=int(value["master_seed"]),
        initializer_version=str(value["initializer_version"]),
        layer_1=tuple(node(raw) for raw in value["layer_1"]),
        layer_2=tuple(node(raw) for raw in value["layer_2"]),
        beta_prototypes=tuple(tuple(map(float, vector)) for vector in value["beta_prototypes"]),
        initialization_manifest=dict(value["initialization_manifest"]),
        layer_2_head_membership=tuple(
            (str(head_id), tuple(map(str, node_ids))) for head_id, node_ids in value["layer_2_head_membership"].items()
        ),
        beta_behavior_centers=tuple(tuple(map(float, vector)) for vector in value.get("beta_behavior_centers", [])),
    )
    if any(item.immutable_contract != IMMUTABLE_CONTRACT for item in state.nodes):
        raise CheckpointError("checkpoint immutable_contract 漂移")
    return state


class ContextCheckpointStore(ConfigBound):
    """正式 checkpoint 只新增不可变目录；resume 使用原子单文件覆盖。"""

    def __init__(
        self,
        cfg: ProjectConfig,
        *,
        root: str | Path | None = None,
    ) -> None:
        super().__init__(cfg)
        self.root = (
            Path(root)
            if root is not None
            else resolve_cache_dir(
                "panyue",
                "agent",
                CHECKPOINT_CACHE_NAME,
            )
        )
        self.root.mkdir(parents=True, exist_ok=True)
        self.resume_path = self.root / ".resume.json"

    def save_checkpoint(
        self,
        cfg: ProjectConfig,
        *,
        state: ContextNetworkState,
        matrix_versions: Mapping[str, str],
        model_vintage: Mapping[str, Any],
        loss_and_evaluator: Mapping[str, Any],
        optimizer_audit: Sequence[Mapping[str, Any]],
        optimizer_step: int,
        train_asof: str,
        label_cutoff: str,
        serving_start: str,
        serving_end: str,
        checkpoint_role: str = "fixture",
        serving_year: int | None = None,
        parent_checkpoint_id: str | None = None,
        parent_checkpoint_hash: str | None = None,
        tool_contract_hash: str | None = None,
        tool_audit_ledger_hash: str | None = None,
    ) -> tuple[Path, str]:
        self.require_config(cfg)
        _validate_state_identity(cfg, state)
        if (parent_checkpoint_id is None) != (parent_checkpoint_hash is None):
            raise CheckpointError("parent checkpoint id/hash 必须同时为空或同时存在")
        if checkpoint_role == str(cfg.get("checkpoint.annual_role")):
            if serving_year is None:
                raise CheckpointError("annual_accepted checkpoint 必须声明 serving_year")
            if len(state.beta_behavior_centers) != int(cfg.get("network.beta_head_count")):
                raise CheckpointError("annual_accepted 缺四个 beta behavior centers")
        elif serving_year is not None:
            raise CheckpointError("非 annual_accepted checkpoint 不得声明 serving_year")
        resolved_tool_contract_hash = (
            str(tool_contract_hash) if tool_contract_hash is not None else _hash_text("fixture:no-tools")
        )
        if len(resolved_tool_contract_hash) != 64:
            raise CheckpointError("tool_contract_hash 必须为 SHA256")
        head_manifest = {
            "alpha_head_count": int(cfg.get("network.alpha_head_count")),
            "beta_head_count": int(cfg.get("network.beta_head_count")),
            "nodes_per_beta_head": int(cfg.get("network.nodes_per_beta_head")),
            "layer_2_head_membership": {head_id: list(node_ids) for head_id, node_ids in state.layer_2_head_membership},
            "beta_projection_manifest_hash": state.initialization_manifest.get(
                "beta_projection_manifest_hash"
            ),
        }
        if not isinstance(head_manifest["beta_projection_manifest_hash"], str) or len(
            head_manifest["beta_projection_manifest_hash"]
        ) != 64:
            raise CheckpointError("checkpoint 缺 beta_projection_manifest_hash")
        head_manifest_hash = _hash_text(_canonical_json(head_manifest))
        identity = {
            "schema_version": CHECKPOINT_SCHEMA,
            "config_hash": cfg.config_hash,
            "dataset_hash": state.dataset_hash,
            "context_hash": state.context_hash,
            "optimizer_step": int(optimizer_step),
            "train_asof": train_asof,
            "label_cutoff": label_cutoff,
            "serving_start": serving_start,
            "serving_end": serving_end,
            "checkpoint_role": checkpoint_role,
            "serving_year": serving_year,
            "parent_checkpoint_id": parent_checkpoint_id,
            "parent_checkpoint_hash": parent_checkpoint_hash,
            "tool_contract_hash": resolved_tool_contract_hash,
            "tool_audit_ledger_hash": tool_audit_ledger_hash,
            "head_manifest_hash": head_manifest_hash,
            "beta_projection_manifest_hash": head_manifest[
                "beta_projection_manifest_hash"
            ],
            "topic_registry_version": state.topic_registry_version,
            "matrix_versions": dict(matrix_versions),
            "model_vintage": dict(model_vintage),
        }
        checkpoint_id = "ctx_" + _hash_text(_canonical_json(identity))[:20]
        target_root = self.root
        if checkpoint_role == str(cfg.get("checkpoint.annual_role")):
            target_root = self.root / checkpoint_role / f"serving_year={int(serving_year)}"
            target_root.mkdir(parents=True, exist_ok=True)
        target = target_root / checkpoint_id
        if target.exists():
            _, manifest = self.load_checkpoint(cfg, checkpoint_id)
            if manifest.get("identity") != identity:
                raise CheckpointError(f"checkpoint_id 碰撞或既有目录漂移: {checkpoint_id}")
            self.delete_resume(cfg)
            return target, str(manifest["checkpoint_hash"])

        temp = Path(
            tempfile.mkdtemp(
                prefix=f".{checkpoint_id}.tmp.",
                dir=self.root,
            )
        )
        try:
            self._write_checkpoint_tree(
                temp,
                cfg=cfg,
                state=state,
                identity=identity,
                matrix_versions=matrix_versions,
                model_vintage=model_vintage,
                loss_and_evaluator=loss_and_evaluator,
                optimizer_audit=optimizer_audit,
                head_manifest=head_manifest,
            )
            artifact_hashes = _tree_hashes(temp)
            manifest_core = {
                "schema_version": CHECKPOINT_SCHEMA,
                "checkpoint_id": checkpoint_id,
                "identity": identity,
                "context_hash": state.context_hash,
                "node_context_hashes": {node.node_id: _hash_text(node.trainable_context) for node in state.nodes},
                "artifact_hashes": artifact_hashes,
            }
            checkpoint_hash = _hash_text(_canonical_json(manifest_core))
            _atomic_json(
                temp / "checkpoint_manifest.json",
                {
                    **manifest_core,
                    "checkpoint_hash": checkpoint_hash,
                },
            )
            os.replace(temp, target)
        except Exception:
            shutil.rmtree(temp, ignore_errors=True)
            raise
        self.delete_resume(cfg)
        return target, checkpoint_hash

    def save_resume(
        self,
        cfg: ProjectConfig,
        *,
        state: ContextNetworkState,
        checkpoint_hash: str,
        model_vintage_hash: str,
        cursor: Mapping[str, Any],
        gradients: Sequence[NodeGradientSummary],
    ) -> Path:
        self.require_config(cfg)
        payload = self._resume_payload(
            cfg,
            state=state,
            checkpoint_hash=checkpoint_hash,
            model_vintage_hash=model_vintage_hash,
            cursor=cursor,
            gradients=gradients,
        )
        _atomic_json(self.resume_path, payload)
        return self.resume_path

    def read_resume_snapshot(
        self,
        cfg: ProjectConfig,
    ) -> ResumeSnapshot | None:
        """读取并校验 hash，但刻意不套用当前 run identity。"""

        self.require_config(cfg)
        if not self.resume_path.is_file():
            return None
        raw_bytes = self.resume_path.read_bytes()
        try:
            loaded = json.loads(raw_bytes.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise CheckpointError("resume 不是合法 UTF-8 JSON") from exc
        if not isinstance(loaded, Mapping):
            raise CheckpointError("resume JSON 顶层不是对象")
        payload = dict(loaded)
        resume_hash = payload.get("resume_hash")
        core = {key: value for key, value in payload.items() if key != "resume_hash"}
        if resume_hash != _hash_text(_canonical_json(core)):
            raise CheckpointError("resume_hash 校验失败")
        return ResumeSnapshot(
            payload=payload,
            raw_bytes=raw_bytes,
            raw_sha256=_hash_bytes(raw_bytes),
        )

    def replace_resume_with_migration(
        self,
        cfg: ProjectConfig,
        *,
        source_snapshot: ResumeSnapshot,
        state: ContextNetworkState,
        checkpoint_hash: str,
        model_vintage_hash: str,
        cursor: Mapping[str, Any],
        gradients: Sequence[NodeGradientSummary],
        evidence: Mapping[str, Any],
    ) -> Mapping[str, Any]:
        """逐字归档旧 resume，再原子写入当前身份 resume；可安全重放。"""

        self.require_config(cfg)
        target_payload = self._resume_payload(
            cfg,
            state=state,
            checkpoint_hash=checkpoint_hash,
            model_vintage_hash=model_vintage_hash,
            cursor=cursor,
            gradients=gradients,
        )
        target_bytes = _canonical_json(target_payload).encode("utf-8")
        migration_core = {
            "schema_version": "verified_structural_noop_resume_migration.v1",
            "policy": "verified_structural_noop_prefix_reuse",
            "source": {
                "identity": dict(source_snapshot.payload.get("identity") or {}),
                "resume_hash": source_snapshot.payload.get("resume_hash"),
                "resume_sha256": source_snapshot.raw_sha256,
            },
            "target": {
                "identity": dict(target_payload["identity"]),
                "resume_hash": target_payload["resume_hash"],
                "resume_sha256": _hash_bytes(target_bytes),
                "cursor_hash": _hash_text(_canonical_json(cursor)),
                "gradient_summary_count": len(tuple(gradients)),
            },
            "evidence": json.loads(_canonical_json(evidence)),
        }
        migration_id = _hash_text(_canonical_json(migration_core))
        migration_root = self.root / "resume_migrations" / migration_id
        source_archive = migration_root / "source.resume.json"
        manifest_core = {
            **migration_core,
            "migration_id": migration_id,
            "source_archive": str(source_archive.relative_to(self.root)),
        }
        manifest = {
            **manifest_core,
            "migration_manifest_hash": _hash_text(_canonical_json(manifest_core)),
        }
        manifest_path = migration_root / "migration_manifest.json"

        active_bytes = (
            self.resume_path.read_bytes() if self.resume_path.is_file() else b""
        )
        if active_bytes not in {source_snapshot.raw_bytes, target_bytes}:
            raise CheckpointError(
                "active resume 在迁移提交前发生漂移，拒绝覆盖"
            )
        _write_immutable_bytes(source_archive, source_snapshot.raw_bytes)
        _write_immutable_bytes(
            manifest_path,
            _canonical_json(manifest).encode("utf-8"),
        )
        reused_existing_target = active_bytes == target_bytes
        if not reused_existing_target:
            if self.resume_path.read_bytes() != source_snapshot.raw_bytes:
                raise CheckpointError(
                    "active resume 在源归档后发生漂移，拒绝覆盖"
                )
            _atomic_bytes(self.resume_path, target_bytes)
        if self.resume_path.read_bytes() != target_bytes:
            raise CheckpointError("迁移后的 active resume 写后校验失败")
        return {
            "schema_version": migration_core["schema_version"],
            "migration_id": migration_id,
            "manifest_path": str(manifest_path),
            "source_archive_path": str(source_archive),
            "source_resume_sha256": source_snapshot.raw_sha256,
            "target_resume_sha256": _hash_bytes(target_bytes),
            "target_resume_hash": target_payload["resume_hash"],
            "reused_existing_target": reused_existing_target,
        }

    @staticmethod
    def _resume_payload(
        cfg: ProjectConfig,
        *,
        state: ContextNetworkState,
        checkpoint_hash: str,
        model_vintage_hash: str,
        cursor: Mapping[str, Any],
        gradients: Sequence[NodeGradientSummary],
    ) -> dict[str, Any]:
        _validate_state_identity(cfg, state)
        payload = {
            "schema_version": "context_resume.v1.6",
            "identity": {
                "config_hash": cfg.config_hash,
                "dataset_hash": state.dataset_hash,
                "checkpoint_hash": checkpoint_hash,
                "model_vintage": model_vintage_hash,
            },
            "cursor": dict(cursor),
            "state": _state_payload(state),
            "gradient_summaries": [asdict(summary) for summary in gradients],
        }
        payload["resume_hash"] = _hash_text(_canonical_json(payload))
        return payload

    def warm_start_from_accepted(
        self,
        cfg: ProjectConfig,
        *,
        parent_checkpoint_id: str,
        expected_parent_serving_year: int,
        new_dataset_hash: str,
        new_topic_registry_version: str,
        new_beta_prototypes: Sequence[Sequence[float]] | None = None,
    ) -> tuple[ContextNetworkState, Mapping[str, Any]]:
        """只继承上一年度 accepted 的 16 个 Prompt、固定 head map 与血缘。"""

        self.require_config(cfg)
        parent, manifest = self.load_checkpoint(cfg, parent_checkpoint_id)
        identity = manifest.get("identity")
        if not isinstance(identity, Mapping):
            raise CheckpointError("parent checkpoint 缺 identity")
        if identity.get("checkpoint_role") != cfg.get("checkpoint.annual_role"):
            raise CheckpointError("parent checkpoint 不是 annual_accepted")
        if int(identity.get("serving_year") or -1) != int(expected_parent_serving_year):
            raise CheckpointError("parent serving_year 不符合年度滚动顺序")
        beta = parent.beta_prototypes
        if new_beta_prototypes is not None:
            requested_beta = tuple(
                tuple(map(float, vector)) for vector in new_beta_prototypes
            )
            if requested_beta != beta:
                raise CheckpointError("年度热启动必须冻结继承上一 checkpoint 的 beta 投影")
        nodes = tuple(
            NodeContext(
                layer_id=node.layer_id,
                node_id=node.node_id,
                node_seed=node.node_seed,
                immutable_contract=node.immutable_contract,
                prototype_context=node.prototype_context,
                learned_rules=node.learned_rules,
                prototype_document_ids=tuple(),
                cluster_size=0,
                operator_id=node.operator_id,
                allowed_output_fields=node.allowed_output_fields,
                prompt_template_version=node.prompt_template_version,
                output_item_limits=node.output_item_limits,
            )
            for node in parent.nodes
        )
        prompt_hashes = {
            node.node_id: _hash_text(node.render_prompt(initializer_version=parent.initializer_version))
            for node in nodes
        }
        warm_manifest = {
            "schema_version": "annual_warm_start.v1",
            "parent_checkpoint_id": parent_checkpoint_id,
            "parent_checkpoint_hash": manifest["checkpoint_hash"],
            "parent_serving_year": int(expected_parent_serving_year),
            "carried_fields": [
                "node_prompts",
                "universal_operator_basis",
                "beta_projection",
                "layer_2_head_membership",
                "checkpoint_lineage",
            ],
            "reset_fields": list(cfg.get("training.annual_warm_start.reset_fields")),
            "prompt_hashes": prompt_hashes,
        }
        initialization_manifest = {
            **parent.initialization_manifest,
            "config_hash": cfg.config_hash,
            "dataset_hash": str(new_dataset_hash),
            "topic_registry_version": str(new_topic_registry_version),
            "warm_start": warm_manifest,
        }
        initialization_manifest["initialization_hash"] = _hash_text(
            _canonical_json(
                {
                    key: value
                    for key, value in initialization_manifest.items()
                    if key != "initialization_hash"
                }
            )
        )
        state = ContextNetworkState(
            schema_version=parent.schema_version,
            config_hash=cfg.config_hash,
            dataset_hash=str(new_dataset_hash),
            topic_registry_version=str(new_topic_registry_version),
            embedding_model=parent.embedding_model,
            master_seed=parent.master_seed,
            initializer_version=parent.initializer_version,
            layer_1=nodes[:8],
            layer_2=nodes[8:],
            beta_prototypes=beta,
            initialization_manifest=initialization_manifest,
            layer_2_head_membership=parent.layer_2_head_membership,
            beta_behavior_centers=tuple(),
        )
        _validate_state_identity(cfg, state)
        return state, warm_manifest

    def load_resume(
        self,
        cfg: ProjectConfig,
        *,
        dataset_hash: str,
        checkpoint_hash: str,
        model_vintage_hash: str,
    ) -> tuple[ContextNetworkState, Mapping[str, Any], tuple[dict[str, Any], ...]] | None:
        self.require_config(cfg)
        snapshot = self.read_resume_snapshot(cfg)
        if snapshot is None:
            return None
        payload = snapshot.payload
        expected = {
            "config_hash": cfg.config_hash,
            "dataset_hash": dataset_hash,
            "checkpoint_hash": checkpoint_hash,
            "model_vintage": model_vintage_hash,
        }
        if payload.get("identity") != expected:
            raise ResumeIdentityMismatch("resume 身份不一致，禁止跨 run 续跑")
        state = _state_from_payload(payload["state"])
        _validate_state_identity(cfg, state)
        return (
            state,
            dict(payload["cursor"]),
            tuple(dict(item) for item in payload["gradient_summaries"]),
        )

    def load_checkpoint(
        self,
        cfg: ProjectConfig,
        checkpoint_id: str,
    ) -> tuple[ContextNetworkState, Mapping[str, Any]]:
        self.require_config(cfg)
        root = self.root / checkpoint_id
        if not root.is_dir():
            candidates = [path for path in self.root.rglob(checkpoint_id) if path.is_dir()]
            if len(candidates) != 1:
                raise CheckpointError(f"无法唯一定位 checkpoint_id: {checkpoint_id}")
            root = candidates[0]
        manifest = _read_json(root / "checkpoint_manifest.json")
        artifact_hashes = manifest.get("artifact_hashes")
        if artifact_hashes != _tree_hashes(
            root,
            exclude={"checkpoint_manifest.json"},
        ):
            raise CheckpointError("checkpoint artifact hash 漂移")
        manifest_core = {key: value for key, value in manifest.items() if key != "checkpoint_hash"}
        if manifest.get("checkpoint_hash") != _hash_text(_canonical_json(manifest_core)):
            raise CheckpointError("checkpoint_hash 校验失败")
        state = _state_from_payload(_read_json(root / "state.json"))
        _validate_state_identity(cfg, state)
        if state.context_hash != manifest.get("context_hash"):
            raise CheckpointError("checkpoint context_hash 漂移")
        return state, manifest

    def delete_resume(self, cfg: ProjectConfig) -> None:
        self.require_config(cfg)
        self.resume_path.unlink(missing_ok=True)

    def _write_checkpoint_tree(
        self,
        root: Path,
        *,
        cfg: ProjectConfig,
        state: ContextNetworkState,
        identity: Mapping[str, Any],
        matrix_versions: Mapping[str, str],
        model_vintage: Mapping[str, Any],
        loss_and_evaluator: Mapping[str, Any],
        optimizer_audit: Sequence[Mapping[str, Any]],
        head_manifest: Mapping[str, Any],
    ) -> None:
        _atomic_json(
            root / "graph_manifest.json",
            {
                "architecture_version": cfg.get("network.architecture_version"),
                "layers": 2,
                "nodes_per_layer": 8,
                "connectivity": "full",
                "layer_1_node_ids": [node.node_id for node in state.layer_1],
                "layer_2_node_ids": [node.node_id for node in state.layer_2],
                "layer_2_head_membership": {
                    head_id: list(node_ids) for head_id, node_ids in state.layer_2_head_membership
                },
            },
        )
        _atomic_json(root / "resolved_config.json", cfg.to_dict())
        _atomic_json(
            root / "initialization_manifest.json",
            state.initialization_manifest,
        )
        _atomic_json(root / "state.json", _state_payload(state))
        nodes_root = root / "nodes"
        nodes_root.mkdir()
        for node in state.nodes:
            node_root = nodes_root / node.node_id
            node_root.mkdir()
            (node_root / "immutable_contract_hash.txt").write_text(
                _hash_text(node.immutable_contract) + "\n",
                encoding="utf-8",
            )
            (node_root / "trainable_context.md").write_text(
                node.trainable_context + "\n",
                encoding="utf-8",
            )
            _atomic_json(
                node_root / "prototype_index.json",
                {
                    "node_id": node.node_id,
                    "node_seed": node.node_seed,
                    "operator_id": node.operator_id,
                    "prototype_document_ids": list(node.prototype_document_ids),
                    "cluster_size": node.cluster_size,
                },
            )
        _atomic_json(root / "head_manifest.json", dict(head_manifest))
        beta_rows = state.current_beta_vectors
        pd.DataFrame(
            beta_rows,
            index=[head_id for head_id, _ in state.layer_2_head_membership],
        ).to_parquet(root / "beta_behavior_centers.parquet")
        _atomic_json(
            root / "topic_registry_version.json",
            {"topic_registry_version": state.topic_registry_version},
        )
        _atomic_json(root / "matrix_versions.json", dict(matrix_versions))
        _atomic_json(root / "model_vintage.json", dict(model_vintage))
        _atomic_json(root / "loss_and_evaluator.json", dict(loss_and_evaluator))
        audit_path = root / "optimizer_audit.jsonl"
        audit_path.write_text(
            "".join(_canonical_json(item) + "\n" for item in optimizer_audit),
            encoding="utf-8",
        )
        _atomic_json(root / "checkpoint_identity.json", dict(identity))


def _validate_state_identity(
    cfg: ProjectConfig,
    state: ContextNetworkState,
) -> None:
    if state.config_hash != cfg.config_hash:
        raise CheckpointError("state config_hash 不一致")
    if len(state.layer_1) != 8 or len(state.layer_2) != 8:
        raise CheckpointError("checkpoint state 不是固定 2×8")
    expected = {
        str(head_id): tuple(map(str, node_ids))
        for head_id, node_ids in cfg.get("network.layer_2_head_membership").items()
    }
    if state.head_membership != expected:
        raise CheckpointError("checkpoint head map 与 config 不一致")
    if len(state.beta_prototypes) != int(cfg.get("network.beta_head_count")):
        raise CheckpointError("checkpoint beta prototype 数不是 4")
    expected_operators = tuple(
        str(item["operator_id"])
        for item in cfg.get("initializer.universal_operator_basis.operators")
    )
    if (
        tuple(node.operator_id for node in state.layer_1) != expected_operators
        or tuple(node.operator_id for node in state.layer_2) != expected_operators
    ):
        raise CheckpointError("checkpoint 通用算子身份或顺序漂移")
    for left, right in zip(state.layer_1, state.layer_2, strict=True):
        if (
            left.operator_id != right.operator_id
            or left.prototype_context != right.prototype_context
            or left.allowed_output_fields != right.allowed_output_fields
        ):
            raise CheckpointError("checkpoint 两层对应算子核心不一致")


def _read_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise CheckpointError(f"checkpoint 缺文件: {path}")
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise CheckpointError(f"checkpoint JSON 顶层不是对象: {path}")
    return value


def _tree_hashes(
    root: Path,
    *,
    exclude: set[str] | None = None,
) -> dict[str, str]:
    excluded = exclude or set()
    result: dict[str, str] = {}
    for path in sorted(value for value in root.rglob("*") if value.is_file()):
        relative = path.relative_to(root).as_posix()
        if relative in excluded:
            continue
        result[relative] = _hash_bytes(path.read_bytes())
    return result
