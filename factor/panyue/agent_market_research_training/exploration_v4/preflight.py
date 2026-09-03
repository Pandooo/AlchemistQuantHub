"""v4 CP0→CP5 预检、状态持久化与正式训练证据绑定。"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from quant_core.runtime import resolve_cache_dir

from .approval import V4ApprovalManager
from .config import V4ConfigBound, V4ProjectConfig
from .data import V4DataManager
from .fixture import V4FixtureRunner
from .identity import V4IdentityBuilder
from .lifecycle import V4LifecycleError, V4TrainingPolicy
from .lineage import V4ConfigLineage, V4LineageError, resolve_topic_root
from .node_runtime import V4NodeRuntime
from .runtime import (
    V4DeterministicFixtureRuntime,
    invocation_coverage_from_payload,
    v4_ledger_protocol_hash,
)


class V4PreflightError(RuntimeError):
    """预检 artifact 缺失、漂移或试图绕过人工门。"""


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _hash_json(value: Any) -> str:
    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _atomic_json(path: Path, value: Mapping[str, Any]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(
        prefix=f".{path.name}.",
        suffix=".tmp",
        dir=path.parent,
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump(
                dict(value),
                handle,
                ensure_ascii=False,
                sort_keys=True,
                indent=2,
            )
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    except Exception:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise
    return path


def _json_object(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise V4PreflightError(f"artifact 不存在: {path}")
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise V4PreflightError(f"artifact JSON 非法: {path}") from exc
    if not isinstance(value, dict):
        raise V4PreflightError(f"artifact 顶层必须为 object: {path}")
    return value


class V4PreflightCoordinator(V4ConfigBound):
    """按状态机顺序审计，不在数据/CP5 门前触发正式训练。"""

    def __init__(self, cfg: V4ProjectConfig) -> None:
        super().__init__(cfg)
        namespace = str(cfg.get(cfg, "project.cache_namespace"))
        cache_root = resolve_cache_dir("panyue", "agent", namespace)
        self._run_root = cache_root / "runs" / cfg.config_hash
        self._lineage = V4ConfigLineage(cfg, cache_root=cache_root)
        self._topic_root = resolve_topic_root(cfg, cache_root=cache_root)

    @property
    def run_root(self) -> Path:
        return self._run_root

    @property
    def topic_root(self) -> Path:
        """Topic scope 产物所在 run（可能继承自同指纹祖先 config）。"""

        return self._topic_root

    def audit(self, cfg: V4ProjectConfig) -> dict[str, Any]:
        self.require_config(cfg)
        cp0 = V4ApprovalManager(cfg).verify_cp0(cfg)
        lineage = self._lineage_status(cfg)
        registry = self._registry_identity(cfg)
        coverage = V4DataManager(cfg).coverage_audit(cfg)
        matrix = V4DataManager(cfg).output_matrix_audit(cfg)
        architecture = V4FixtureRunner(cfg).audit(cfg)
        try:
            policy = V4TrainingPolicy.from_config(cfg)
            policy_result: dict[str, Any] = {
                "status": "V4_TRAINING_POLICY_READY",
                "policy": policy.identity(),
            }
        except V4LifecycleError as exc:
            policy_result = {
                "status": "AWAITING_TRAINING_CONFIG_DECISION",
                "error": str(exc),
            }
        status = self._resolve_status(
            coverage=coverage,
            matrix=matrix,
            policy=policy_result,
        )
        metadata_gap = not (cfg.project_root / ".data" / "README.md").is_file()
        result = {
            "schema_version": "v4_preflight_status.v1",
            "config_hash": cfg.config_hash,
            "status": status,
            "cp0": {
                "approval_id": cp0.get("approval_id"),
                "status": cp0.get("status"),
                "artifact_hash": _hash_file(
                    cfg.project_root / str(cfg.get(cfg, "approvals.cp0_topic_ontology.artifact"))
                ),
            },
            "config_lineage": lineage,
            "topic_registry": registry,
            "data_coverage": coverage,
            "output_matrix": matrix,
            "architecture": architecture,
            "training_policy": policy_result,
            "metadata_gaps": {
                ".data/README.md": metadata_gap,
            },
            "formal_training_started": False,
            "automatic_parameter_compromise": False,
        }
        core = dict(result)
        result["preflight_hash"] = _hash_json(core)
        _atomic_json(
            self._run_root / "preflight" / "preflight_status.json",
            result,
        )
        return result

    def cp5_expected_evidence(
        self,
        cfg: V4ProjectConfig,
        *,
        align_report: str | Path,
        fixture_result: str | Path,
        runtime_canary: str | Path,
        real_canary: str | Path,
    ) -> dict[str, Any]:
        """冻结 CP5 必须逐字绑定的证据；任何缺项都 fail closed。"""

        self.require_config(cfg)
        preflight = self.audit(cfg)
        if preflight["status"] != "V4_PREFLIGHT_READY_FOR_FIXTURE_CANARY":
            raise V4PreflightError(f"预检尚未就绪，不能生成 CP5 evidence: {preflight['status']}")
        matrix = preflight["output_matrix"]
        paths = {
            "align_report_sha256": Path(align_report).expanduser().resolve(),
            "fixture_result_sha256": Path(fixture_result).expanduser().resolve(),
            "runtime_canary_sha256": Path(runtime_canary).expanduser().resolve(),
            "real_canary_sha256": Path(real_canary).expanduser().resolve(),
        }
        missing = [str(path) for path in paths.values() if not path.is_file()]
        if missing:
            raise V4PreflightError(f"CP5 evidence 文件缺失: {missing}")
        self._validate_cp5_artifacts(
            cfg,
            preflight=preflight,
            fixture_path=paths["fixture_result_sha256"],
            runtime_canary_path=paths["runtime_canary_sha256"],
            real_canary_path=paths["real_canary_sha256"],
        )
        return {
            "spec_sha256": _hash_file(cfg.source_path.parent / "SPEC.md"),
            "topic_registry_version": preflight["topic_registry"]["registry_version"],
            "topic_registry_freeze_hash": preflight["topic_registry"]["freeze_hash"],
            "feature_matrix_hashes": dict(matrix["matrix_hashes"]),
            "preflight_hash": str(preflight["preflight_hash"]),
            **{key: _hash_file(path) for key, path in paths.items()},
        }

    def _validate_cp5_artifacts(
        self,
        cfg: V4ProjectConfig,
        *,
        preflight: Mapping[str, Any],
        fixture_path: Path,
        runtime_canary_path: Path,
        real_canary_path: Path,
    ) -> None:
        """拒绝陈旧、失败或与当前 harness/model protocol 不一致的 canary。"""

        self.require_config(cfg)
        fixture = self._artifact_result(
            fixture_path,
            expected_stage="fixture",
        )
        runtime_canary = self._artifact_result(
            runtime_canary_path,
            expected_stage="runtime-canary",
        )
        real_canary = self._artifact_result(
            real_canary_path,
            expected_stage="real-canary",
        )
        for label, artifact, expected_status in (
            ("fixture", fixture, "V4_FIXTURE_PASSED"),
            ("runtime-canary", runtime_canary, "V4_NODE_RUNTIME_CANARY_PASSED"),
            ("real-canary", real_canary, "V4_REAL_CANARY_PASSED"),
        ):
            if artifact.get("config_hash") != cfg.config_hash:
                raise V4PreflightError(f"{label} config_hash 漂移")
            if artifact.get("status") != expected_status:
                raise V4PreflightError(f"{label} 状态非法: {artifact.get('status')}")

        identity_builder = V4IdentityBuilder(cfg)
        current_harness_hash = str(identity_builder.harness_manifest(cfg)["manifest_hash"])
        if fixture.get("harness_manifest_hash") != current_harness_hash:
            raise V4PreflightError("fixture harness_manifest_hash 已陈旧")
        if real_canary.get("harness_manifest_hash") != current_harness_hash:
            raise V4PreflightError("real-canary harness_manifest_hash 已陈旧")

        fixture_protocol = V4DeterministicFixtureRuntime(cfg).protocol_hash(cfg)
        if fixture.get("runtime_protocol_hash") != fixture_protocol:
            raise V4PreflightError("fixture runtime_protocol_hash 已陈旧")
        node_runtime = V4NodeRuntime(cfg)
        model_protocol = node_runtime.protocol_hash(cfg)
        if runtime_canary.get("runtime_protocol_hash") != model_protocol:
            raise V4PreflightError("runtime-canary model protocol 已陈旧")
        if real_canary.get("runtime_protocol_hash") != model_protocol:
            raise V4PreflightError("real-canary model protocol 已陈旧")
        if runtime_canary.get("ledger_protocol_hash") != v4_ledger_protocol_hash():
            raise V4PreflightError("runtime-canary ledger protocol 已陈旧")
        coverage = runtime_canary.get("tool_coverage")
        if not isinstance(coverage, Mapping):
            raise V4PreflightError("runtime-canary 缺 tool_coverage")
        try:
            invocation_coverage_from_payload(coverage)
        except Exception as exc:
            raise V4PreflightError("runtime-canary tool_coverage 非法") from exc

        registry = _json_object(self._topic_root / "topic_registry_manifest.json")
        matrix_hashes = preflight.get("output_matrix", {}).get("matrix_hashes")
        if not isinstance(matrix_hashes, Mapping):
            raise V4PreflightError("preflight 缺 feature matrix hashes")
        expected_identity = identity_builder.build(
            cfg,
            node_runtime,
            topic_registry_manifest=registry,
            feature_matrix_hashes={str(key): str(value) for key, value in matrix_hashes.items()},
        )
        if real_canary.get("checkpoint_identity_hash") != expected_identity["checkpoint_identity_hash"]:
            raise V4PreflightError("real-canary checkpoint identity 已陈旧")

    @staticmethod
    def _artifact_result(
        path: Path,
        *,
        expected_stage: str,
    ) -> dict[str, Any]:
        value = _json_object(path)
        if value.get("schema_version") != "v4_stage_result.v1":
            return value
        if value.get("stage") != expected_stage:
            raise V4PreflightError(f"CP5 artifact stage 错位: {path}")
        result = value.get("result")
        if not isinstance(result, dict):
            raise V4PreflightError(f"CP5 artifact result 非 object: {path}")
        return result

    def write_cp5_expected_evidence(
        self,
        cfg: V4ProjectConfig,
        *,
        align_report: str | Path,
        fixture_result: str | Path,
        runtime_canary: str | Path,
        real_canary: str | Path,
    ) -> dict[str, Any]:
        """原子冻结 CP5 证据清单，供本地批准与云端 worker 使用。"""

        self.require_config(cfg)
        evidence = self.cp5_expected_evidence(
            cfg,
            align_report=align_report,
            fixture_result=fixture_result,
            runtime_canary=runtime_canary,
            real_canary=real_canary,
        )
        core = {
            "schema_version": "v4_cp5_expected_evidence.v1",
            "config_hash": cfg.config_hash,
            "evidence": evidence,
        }
        payload = {**core, "evidence_manifest_hash": _hash_json(core)}
        path = _atomic_json(
            self._run_root / "preflight" / "cp5_expected_evidence.json",
            payload,
        )
        return {**payload, "evidence_manifest_path": str(path)}

    def verify_cp5(
        self,
        cfg: V4ProjectConfig,
        *,
        expected_evidence: Mapping[str, Any],
    ) -> dict[str, Any]:
        self.require_config(cfg)
        return V4ApprovalManager(cfg).verify_cp5(
            cfg,
            expected_evidence=expected_evidence,
        )

    def _lineage_status(self, cfg: V4ProjectConfig) -> dict[str, Any]:
        """记录 Topic scope 是自产还是按 scope 指纹继承自祖先 config。"""

        self.require_config(cfg)
        try:
            binding = self._lineage.resolve(cfg, "topic")
        except V4LineageError as exc:
            raise V4PreflightError(f"Topic scope 血缘不闭合: {exc}") from exc
        return {
            "schema_version": "v4_preflight_lineage.v1",
            "topic_scope_hash": binding.scope_hash,
            "topic_source_config_hash": binding.source_config_hash,
            "topic_inherited": binding.inherited,
            "topic_run_root": str(binding.run_root),
            "lineage_path": str(self._lineage.lineage_path),
        }

    def _registry_identity(self, cfg: V4ProjectConfig) -> dict[str, Any]:
        self.require_config(cfg)
        manifest_path = self._topic_root / "topic_registry_manifest.json"
        freeze_path = self._topic_root / "topic_registry_freeze_manifest.json"
        manifest = _json_object(manifest_path)
        freeze = _json_object(freeze_path)
        accepted = self._lineage.accepted_config_hashes(cfg, "topic")
        if manifest.get("config_hash") not in accepted:
            raise V4PreflightError("TopicRegistry manifest config_hash 漂移且不在 topic 血缘内")
        if freeze.get("config_hash") not in accepted:
            raise V4PreflightError("TopicRegistry freeze config_hash 漂移且不在 topic 血缘内")
        if manifest.get("status") != "TOPIC_REGISTRY_FROZEN":
            raise V4PreflightError("TopicRegistry 尚未冻结")
        if freeze.get("status") != "TOPIC_REGISTRY_FROZEN":
            raise V4PreflightError("TopicRegistry freeze 状态非法")
        shared = (
            "registry_version",
            "document_topic_map_hash",
            "annual_topic_cluster_ledger_hash",
            "unknown_catalog_hash",
            "embedding_audit_hash",
        )
        drift = [key for key in shared if manifest.get(key) != freeze.get(key)]
        if drift:
            raise V4PreflightError(f"TopicRegistry freeze 字段漂移: {drift}")
        return {
            "status": "TOPIC_REGISTRY_FROZEN",
            "registry_version": str(manifest["registry_version"]),
            "document_topic_map_hash": str(manifest["document_topic_map_hash"]),
            "annual_topic_cluster_ledger_hash": str(manifest["annual_topic_cluster_ledger_hash"]),
            "unknown_catalog_hash": str(manifest["unknown_catalog_hash"]),
            "embedding_audit_hash": str(manifest["embedding_audit_hash"]),
            "freeze_hash": str(freeze["freeze_hash"]),
            "manifest_sha256": _hash_file(manifest_path),
            "freeze_manifest_sha256": _hash_file(freeze_path),
        }

    @staticmethod
    def _resolve_status(
        *,
        coverage: Mapping[str, Any],
        matrix: Mapping[str, Any],
        policy: Mapping[str, Any],
    ) -> str:
        if coverage.get("status") != "V4_DATA_COVERAGE_READY":
            return str(coverage.get("status"))
        if matrix.get("status") != "V4_OUTPUT_MATRIX_READY":
            return str(matrix.get("status"))
        if policy.get("status") != "V4_TRAINING_POLICY_READY":
            return str(policy.get("status"))
        return "V4_PREFLIGHT_READY_FOR_FIXTURE_CANARY"


def required_cp5_evidence_fields() -> Sequence[str]:
    return (
        "config_hash",
        "spec_sha256",
        "topic_registry_version",
        "topic_registry_freeze_hash",
        "feature_matrix_hashes",
        "preflight_hash",
        "align_report_sha256",
        "fixture_result_sha256",
        "runtime_canary_sha256",
        "real_canary_sha256",
    )


__all__ = [
    "V4PreflightCoordinator",
    "V4PreflightError",
    "required_cp5_evidence_fields",
]
