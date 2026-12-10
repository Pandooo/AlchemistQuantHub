"""v4 Registry、Matrix、Harness、模型协议到 checkpoint identity 的编译。"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from .config import V4ConfigBound, V4ProjectConfig
from .lineage import V4LineageError, require_topic_config_hash
from .runtime import V4ModelRuntime


class V4IdentityError(ValueError):
    """Checkpoint identity 缺资产、hash 或 config lineage。"""


def _hash_json(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()


def _hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


class V4IdentityBuilder(V4ConfigBound):
    """不读取 raw；把已冻结 artifact hash 编译为单一训练身份。"""

    def build(
        self,
        cfg: V4ProjectConfig,
        runtime: V4ModelRuntime,
        *,
        topic_registry_manifest: Mapping[str, Any],
        feature_matrix_hashes: Mapping[str, str],
    ) -> dict[str, Any]:
        self.require_config(cfg)
        registry = dict(topic_registry_manifest)
        try:
            require_topic_config_hash(
                cfg,
                registry.get("config_hash"),
                label="TopicRegistry manifest",
            )
        except V4LineageError as exc:
            raise V4IdentityError(str(exc)) from exc
        required_registry = (
            "registry_version",
            "annual_topic_cluster_ledger_hash",
            "unknown_catalog_hash",
            "document_topic_map_hash",
        )
        missing = [key for key in required_registry if not registry.get(key)]
        if missing:
            raise V4IdentityError(f"TopicRegistry manifest 缺字段: {missing}")
        matrices = {str(key): str(value) for key, value in feature_matrix_hashes.items()}
        if set(matrices) != {"title", "body", "summary"}:
            raise V4IdentityError("feature_matrix_hashes 必须严格为 title/body/summary")
        if any(len(value) != 64 for value in matrices.values()):
            raise V4IdentityError("feature matrix hash 必须为 SHA256")
        harness_manifest = self.harness_manifest(cfg)
        identity = {
            "config_hash": cfg.config_hash,
            "topic_registry_version": str(registry["registry_version"]),
            "document_topic_map_hash": str(registry["document_topic_map_hash"]),
            "annual_topic_cluster_ledger_hash": str(registry["annual_topic_cluster_ledger_hash"]),
            "unknown_catalog_hash": str(registry["unknown_catalog_hash"]),
            "feature_matrix_hashes": matrices,
            "harness_manifest_hash": str(harness_manifest["manifest_hash"]),
            "model_protocol_hash": runtime.protocol_hash(cfg),
        }
        identity["checkpoint_identity_hash"] = _hash_json(identity)
        return identity

    def harness_manifest(self, cfg: V4ProjectConfig) -> dict[str, Any]:
        self.require_config(cfg)
        root = Path(__file__).parent
        names = (
            "bundles.py",
            "tensor.py",
            "tensor_tool_cli.py",
            "workflow.py",
            "loss.py",
            "backward.py",
            "checkpoint.py",
            "training.py",
            "lifecycle.py",
            "formal.py",
            "preflight.py",
            "run_v4.py",
            "runtime.py",
            "node_runtime.py",
            "codex_schema.py",
            "lineage.py",
            "projection.py",
            "contracts.py",
            "config.py",
            "identity.py",
            "prompts/bundle_blueprints.v1.json",
        )
        files: dict[str, str] = {}
        for name in names:
            path = root / name
            if not path.is_file():
                raise V4IdentityError(f"Harness 资产不存在: {path}")
            files[name] = _hash_file(path)
        core = {
            "schema_version": "v4_harness_manifest.v1",
            "config_hash": cfg.config_hash,
            "scoped_config_hash": cfg.scoped_hash(
                cfg,
                (
                    "workflow",
                    "models",
                    "harness",
                    "loss",
                    "checkpoint",
                    "data.windows",
                ),
            ),
            "files": files,
        }
        return {**core, "manifest_hash": _hash_json(core)}


__all__ = ["V4IdentityBuilder", "V4IdentityError"]
