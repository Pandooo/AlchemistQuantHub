"""RTX5000Pro Topic embedding 描述性审计与 Registry 冻结门。"""

from __future__ import annotations

import argparse
import base64
import gzip
import hashlib
import io
import json
import math
import os
import platform
import subprocess
import sys
import time
from collections import defaultdict
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np

from .config import V4ConfigBound, V4ProjectConfig, load_v4_config
from .lineage import require_topic_config_hash

if TYPE_CHECKING:
    from .data import V4DataManager


class V4TopicEmbeddingAuditError(RuntimeError):
    """Embedding 请求、远端结果或 Registry freeze 身份不闭合。"""


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _hash_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _hash_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _now() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def _atomic_bytes(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(content)
    os.replace(tmp, path)


def _atomic_json(path: Path, value: Mapping[str, Any]) -> None:
    _atomic_bytes(
        path,
        json.dumps(value, ensure_ascii=False, sort_keys=True).encode("utf-8"),
    )


def _read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise V4TopicEmbeddingAuditError(f"JSON 不可读: {path}") from exc
    if not isinstance(value, dict):
        raise V4TopicEmbeddingAuditError(f"JSON 根必须为对象: {path}")
    return value


def _read_gzip_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(gzip.decompress(path.read_bytes()).decode("utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise V4TopicEmbeddingAuditError(f"gzip JSON 不可读: {path}") from exc
    if not isinstance(value, dict):
        raise V4TopicEmbeddingAuditError(f"gzip JSON 根必须为对象: {path}")
    return value


def _embedding_identity(cfg: V4ProjectConfig) -> dict[str, Any]:
    embedding = cfg.get(cfg, "models.embedding")
    return {
        "backend": str(embedding["backend"]),
        "formal_backend": str(embedding["formal_backend"]),
        "model": str(embedding["model"]),
        "revision": str(embedding["revision"]),
        "output_dimension": int(embedding["output_dimension"]),
        "dtype": str(embedding["dtype"]),
        "normalize_embeddings": bool(embedding["normalize_embeddings"]),
        "input_representation": "v4_qoder_document_digest",
        "input_representation_config": {
            "max_document_digest_chars": int(
                cfg.get(
                    cfg,
                    "data.annual_aggregation.max_document_digest_chars",
                )
            ),
            "max_section_digest_chars": int(
                cfg.get(
                    cfg,
                    "data.annual_aggregation.max_section_digest_chars",
                )
            ),
            "body_fallback_chars": int(
                cfg.get(cfg, "data.annual_aggregation.body_fallback_chars")
            ),
        },
        "audit_role": str(embedding["topic_audit_role"]),
        "label_override_allowed": bool(embedding["label_override_allowed"]),
    }


def _validate_embedding_identity(cfg: V4ProjectConfig) -> dict[str, Any]:
    identity = _embedding_identity(cfg)
    expected = {
        "backend": "sentence_transformers",
        "formal_backend": "aliyuncs_rtx5000pro",
        "model": "Qwen/Qwen3-Embedding-0.6B",
        "revision": "97b0c614be4d77ee51c0cef4e5f07c00f9eb65b3",
        "output_dimension": 1024,
        "dtype": "float32",
        "normalize_embeddings": True,
        "audit_role": "descriptive_cohesion_overlap_drift_only",
        "label_override_allowed": False,
    }
    mismatches = {
        key: (value, identity.get(key))
        for key, value in expected.items()
        if identity.get(key) != value
    }
    if mismatches:
        raise V4TopicEmbeddingAuditError(
            f"冻结 embedding config 漂移: {mismatches}"
        )
    return identity


def _normalize_vectors(
    vectors: np.ndarray,
    *,
    expected_rows: int,
    dimension: int,
) -> np.ndarray:
    matrix = np.asarray(vectors, dtype=np.float32)
    if matrix.shape != (expected_rows, dimension):
        raise V4TopicEmbeddingAuditError(
            f"embedding shape 漂移: {matrix.shape} != "
            f"({expected_rows}, {dimension})"
        )
    if not np.isfinite(matrix).all():
        raise V4TopicEmbeddingAuditError("embedding 含 NaN/Inf")
    norms = np.linalg.norm(matrix.astype(np.float64), axis=1)
    if np.any(norms <= 0):
        raise V4TopicEmbeddingAuditError("embedding 含零向量")
    normalized = np.asarray(matrix / norms[:, None], dtype=np.float32)
    final_norms = np.linalg.norm(normalized.astype(np.float64), axis=1)
    if not np.allclose(final_norms, 1.0, rtol=2e-4, atol=2e-4):
        raise V4TopicEmbeddingAuditError("embedding L2 归一化失败")
    return normalized


def _stats(values: Sequence[float]) -> dict[str, float | int | None]:
    array = np.asarray(list(values), dtype=np.float64)
    if not len(array):
        return {
            "count": 0,
            "mean": None,
            "minimum": None,
            "p05": None,
            "median": None,
            "p95": None,
            "maximum": None,
        }
    return {
        "count": int(len(array)),
        "mean": float(np.mean(array)),
        "minimum": float(np.min(array)),
        "p05": float(np.quantile(array, 0.05)),
        "median": float(np.median(array)),
        "p95": float(np.quantile(array, 0.95)),
        "maximum": float(np.max(array)),
    }


def _descriptive_audit(
    *,
    request: Mapping[str, Any],
    vectors: np.ndarray,
) -> dict[str, Any]:
    """计算簇内凝聚、跨簇最近邻污染与跨年度标签漂移支持度。"""

    documents = list(request["documents"])
    assignments = list(request["snapshot_assignments"])
    document_ids = [str(item["document_id"]) for item in documents]
    position = {document_id: index for index, document_id in enumerate(document_ids)}
    if len(position) != len(document_ids):
        raise V4TopicEmbeddingAuditError("embedding document_id 重复")
    similarity = np.asarray(vectors @ vectors.T, dtype=np.float32)
    np.fill_diagonal(similarity, -np.inf)
    by_year: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for item in assignments:
        by_year[int(item["snapshot_year"])].append(dict(item))

    annual: dict[str, Any] = {}
    centroid_by_year: dict[int, dict[str, np.ndarray]] = {}
    for year in sorted(by_year):
        eligible = [
            item
            for item in by_year[year]
            if item["value_status"] == "RESEARCH_ELIGIBLE"
            and item["primary_topic_code"] is not None
        ]
        topics: dict[str, list[str]] = defaultdict(list)
        for item in eligible:
            topics[str(item["primary_topic_code"])].append(
                str(item["document_id"])
            )
        centroids: dict[str, np.ndarray] = {}
        cohesion: dict[str, Any] = {}
        nearest: dict[str, Any] = {}
        contaminated_total = 0
        for topic_code, ids in sorted(topics.items()):
            indices = np.asarray([position[item] for item in ids], dtype=np.int64)
            centroid = np.mean(vectors[indices].astype(np.float64), axis=0)
            norm = float(np.linalg.norm(centroid))
            if not math.isfinite(norm) or norm <= 0:
                raise V4TopicEmbeddingAuditError(
                    f"年度 Topic centroid 非法: {year}/{topic_code}"
                )
            centroid = np.asarray(centroid / norm, dtype=np.float32)
            centroids[topic_code] = centroid
            cohesion[topic_code] = {
                "document_count": len(ids),
                "cosine_to_centroid": _stats(
                    np.asarray(vectors[indices] @ centroid, dtype=np.float64)
                ),
            }
            same_set = set(map(int, indices))
            other_indices = np.asarray(
                [
                    position[str(item["document_id"])]
                    for item in eligible
                    if str(item["primary_topic_code"]) != topic_code
                ],
                dtype=np.int64,
            )
            same_best: list[float] = []
            other_best: list[float] = []
            contaminated = 0
            for index in indices:
                peers = np.asarray(
                    sorted(same_set - {int(index)}),
                    dtype=np.int64,
                )
                if not len(peers) or not len(other_indices):
                    continue
                same_value = float(np.max(similarity[index, peers]))
                other_value = float(np.max(similarity[index, other_indices]))
                same_best.append(same_value)
                other_best.append(other_value)
                contaminated += other_value > same_value
            contaminated_total += contaminated
            nearest[topic_code] = {
                "comparable_document_count": len(same_best),
                "nearest_same_topic_cosine": _stats(same_best),
                "nearest_other_topic_cosine": _stats(other_best),
                "nearest_other_exceeds_same_count": contaminated,
                "nearest_other_exceeds_same_rate": (
                    contaminated / len(same_best) if same_best else None
                ),
            }
        centroid_by_year[year] = centroids
        centroid_pairs = []
        for left_index, left in enumerate(sorted(centroids)):
            for right in sorted(centroids)[left_index + 1 :]:
                centroid_pairs.append(
                    {
                        "left_topic_code": left,
                        "right_topic_code": right,
                        "cosine": float(centroids[left] @ centroids[right]),
                    }
                )
        comparable = sum(
            int(item["comparable_document_count"])
            for item in nearest.values()
        )
        annual[str(year)] = {
            "eligible_document_count": len(eligible),
            "cluster_count": len(topics),
            "intra_cluster_cohesion": cohesion,
            "nearest_neighbor_contamination": nearest,
            "nearest_other_exceeds_same_count": contaminated_total,
            "nearest_other_exceeds_same_rate": (
                contaminated_total / comparable if comparable else None
            ),
            "inter_topic_centroid_cosine": centroid_pairs,
        }

    topic_to_topic_margins: list[float] = []
    topic_to_topic_changes = 0
    adjacent_drift: list[dict[str, Any]] = []
    years = sorted(by_year)
    for before_year, after_year in zip(years, years[1:], strict=False):
        before = {
            str(item["document_id"]): item for item in by_year[before_year]
        }
        after = {str(item["document_id"]): item for item in by_year[after_year]}
        margins: list[float] = []
        for document_id in sorted(before.keys() & after.keys()):
            old = before[document_id]
            new = after[document_id]
            old_topic = old.get("primary_topic_code")
            new_topic = new.get("primary_topic_code")
            if not old_topic or not new_topic or old_topic == new_topic:
                continue
            topic_to_topic_changes += 1
            centroids = centroid_by_year[after_year]
            if old_topic not in centroids or new_topic not in centroids:
                continue
            vector = vectors[position[document_id]]
            margin = float(
                vector @ centroids[str(new_topic)]
                - vector @ centroids[str(old_topic)]
            )
            margins.append(margin)
            topic_to_topic_margins.append(margin)
        adjacent_drift.append(
            {
                "from_snapshot_year": before_year,
                "to_snapshot_year": after_year,
                "topic_to_topic_changed_document_count": sum(
                    bool(old.get("primary_topic_code"))
                    and bool(after[document_id].get("primary_topic_code"))
                    and old.get("primary_topic_code")
                    != after[document_id].get("primary_topic_code")
                    for document_id, old in before.items()
                    if document_id in after
                ),
                "embedding_comparable_count": len(margins),
                "new_topic_minus_old_topic_centroid_cosine": _stats(margins),
                "positive_margin_count": sum(value > 0 for value in margins),
            }
        )
    return {
        "schema_version": "v4_topic_embedding_audit.v1",
        "status": "COMPLETE_DESCRIPTIVE",
        "audit_role": request["embedding_identity"]["audit_role"],
        "label_override_allowed": False,
        "document_count": len(documents),
        "snapshot_assignment_count": len(assignments),
        "annual": annual,
        "cross_year_label_drift": {
            "adjacent_snapshots": adjacent_drift,
            "topic_to_topic_changed_document_count": topic_to_topic_changes,
            "embedding_comparable_count": len(topic_to_topic_margins),
            "new_topic_minus_old_topic_centroid_cosine": _stats(
                topic_to_topic_margins
            ),
            "positive_margin_count": sum(
                value > 0 for value in topic_to_topic_margins
            ),
        },
        "interpretation_contract": {
            "descriptive_only": True,
            "may_override_qoder_label": False,
            "may_bypass_min_cluster_documents": False,
            "threshold_search_performed": False,
        },
    }


class V4TopicEmbeddingAudit(V4ConfigBound):
    """准备请求、导入远端审计并冻结 Registry manifest。"""

    def __init__(
        self,
        cfg: V4ProjectConfig,
        *,
        root: str | Path | None = None,
        data_manager: V4DataManager | None = None,
    ) -> None:
        super().__init__(cfg)
        if root is None:
            from .topic_registry import V4TopicRegistryStore

            resolved_root = V4TopicRegistryStore(cfg).root
        else:
            resolved_root = Path(root)
        self.root = (
            resolved_root
        )
        self.data = data_manager

    @property
    def audit_root(self) -> Path:
        return self.root / "embedding_audit"

    def prepare(self, cfg: V4ProjectConfig) -> dict[str, Any]:
        self.require_config(cfg)
        import pandas as pd

        if self.data is None:
            from .data import V4DataManager

            self.data = V4DataManager(cfg)
        identity = _validate_embedding_identity(cfg)
        manifest_path = self.root / "topic_registry_manifest.json"
        manifest = _read_json(manifest_path)
        allowed_status = {
            "QODER_AGGREGATED_AWAITING_EMBEDDING_AUDIT",
            "TOPIC_REGISTRY_FROZEN",
        }
        if manifest.get("status") not in allowed_status:
            raise V4TopicEmbeddingAuditError(
                f"Registry staging 状态非法: {manifest.get('status')!r}"
            )
        require_topic_config_hash(
            cfg,
            manifest.get("config_hash"),
            label="Registry manifest",
        )
        document_map_path = self.root / "document_topic_map.parquet"
        if not document_map_path.is_file():
            raise V4TopicEmbeddingAuditError("缺 document_topic_map.parquet")
        frame = pd.read_parquet(document_map_path).reset_index(drop=True)
        if frame.duplicated(["snapshot_year", "document_id"]).any():
            raise V4TopicEmbeddingAuditError("Registry snapshot/document key 重复")
        documents = self.data.train_documents(cfg)
        by_id = {document.document_id: document for document in documents}
        final_year = int(frame["snapshot_year"].max())
        final = frame[frame["snapshot_year"] == final_year]
        if set(final["document_id"].astype(str)) != set(by_id):
            raise V4TopicEmbeddingAuditError("最终快照与 embedding 文档集合不闭合")
        for row in final.itertuples(index=False):
            document = by_id[str(row.document_id)]
            if str(row.content_hash) != document.content_hash:
                raise V4TopicEmbeddingAuditError(
                    f"文档内容 hash 漂移: {row.document_id}"
                )
        document_payload = []
        for document_id in sorted(by_id):
            document = by_id[document_id]
            document_payload.append(
                {
                    "document_id": document_id,
                    "content_hash": document.content_hash,
                    "digest_hash": _hash_text(document.digest),
                    "text": document.digest,
                }
            )
        assignment_payload = []
        for row in frame.sort_values(
            ["snapshot_year", "document_id"], kind="stable"
        ).itertuples(index=False):
            primary = row.primary_topic_code
            if pd.isna(primary):
                primary = None
            assignment_payload.append(
                {
                    "snapshot_year": int(row.snapshot_year),
                    "document_id": str(row.document_id),
                    "value_status": str(row.value_status),
                    "primary_topic_code": (
                        str(primary) if primary is not None else None
                    ),
                }
            )
        request_core = {
            "schema_version": "v4_topic_embedding_request.v1",
            "config_hash": cfg.config_hash,
            "registry_version": str(manifest["registry_version"]),
            "document_topic_map_hash": str(
                manifest["document_topic_map_hash"]
            ),
            "annual_topic_cluster_ledger_hash": str(
                manifest["annual_topic_cluster_ledger_hash"]
            ),
            "unknown_catalog_hash": str(manifest["unknown_catalog_hash"]),
            "topic_drift_audit_hash": str(
                manifest["topic_drift_audit_hash"]
            ),
            "embedding_identity": identity,
            "document_count": len(document_payload),
            "snapshot_assignment_count": len(assignment_payload),
            "document_id_sequence_hash": _hash_text(
                _canonical_json(
                    [item["document_id"] for item in document_payload]
                )
            ),
            "digest_hash_sequence_hash": _hash_text(
                _canonical_json(
                    [item["digest_hash"] for item in document_payload]
                )
            ),
            "documents": document_payload,
            "snapshot_assignments": assignment_payload,
        }
        request_hash = _hash_text(_canonical_json(request_core))
        request = {**request_core, "request_hash": request_hash}
        request_bytes = gzip.compress(
            json.dumps(
                request,
                ensure_ascii=False,
                sort_keys=True,
            ).encode("utf-8"),
            compresslevel=9,
            mtime=0,
        )
        request_path = self.audit_root / "request.json.gz"
        _atomic_bytes(request_path, request_bytes)
        request_manifest_core = {
            "schema_version": "v4_topic_embedding_request_manifest.v1",
            "status": "EMBEDDING_REQUEST_READY",
            "config_hash": cfg.config_hash,
            "registry_version": manifest["registry_version"],
            "request_hash": request_hash,
            "request_file_sha256": _hash_bytes(request_bytes),
            "document_count": len(document_payload),
            "snapshot_assignment_count": len(assignment_payload),
            "embedding_identity": identity,
        }
        request_manifest = {
            **request_manifest_core,
            "manifest_hash": _hash_text(_canonical_json(request_manifest_core)),
        }
        _atomic_json(
            self.audit_root / "request_manifest.json",
            request_manifest,
        )
        return {
            **request_manifest,
            "request_path": str(request_path),
        }

    def import_envelope(
        self,
        cfg: V4ProjectConfig,
        encoded_output: str,
    ) -> dict[str, Any]:
        self.require_config(cfg)
        marker = "__V4_TOPIC_EMBEDDING_ENVELOPE__"
        candidates = [
            line[len(marker) :].strip()
            for line in encoded_output.splitlines()
            if line.startswith(marker)
        ]
        if not candidates:
            raise V4TopicEmbeddingAuditError("远端输出缺 embedding envelope marker")
        try:
            envelope = json.loads(base64.b64decode(candidates[-1]).decode("utf-8"))
        except (ValueError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise V4TopicEmbeddingAuditError("远端 embedding envelope 非法") from exc
        if not isinstance(envelope, dict):
            raise V4TopicEmbeddingAuditError("远端 embedding envelope 根非对象")
        unsigned = dict(envelope)
        observed_hash = unsigned.pop("envelope_hash", None)
        if observed_hash != _hash_text(_canonical_json(unsigned)):
            raise V4TopicEmbeddingAuditError("远端 embedding envelope hash 失败")
        result = envelope.get("result_manifest")
        audit = envelope.get("embedding_audit")
        if not isinstance(result, dict) or not isinstance(audit, dict):
            raise V4TopicEmbeddingAuditError("远端 envelope 缺 result/audit")
        request = _read_gzip_json(self.audit_root / "request.json.gz")
        if result.get("request_hash") != request.get("request_hash"):
            raise V4TopicEmbeddingAuditError("远端结果 request hash 漂移")
        _atomic_json(self.audit_root / "remote_result_manifest.json", result)
        _atomic_json(self.audit_root / "topic_embedding_audit.json", audit)
        _atomic_json(self.audit_root / "remote_result_envelope.json", envelope)
        return {
            "status": "REMOTE_RESULT_IMPORTED",
            "result_hash": result.get("result_hash"),
            "embedding_audit_hash": audit.get("embedding_audit_hash"),
            "envelope_hash": observed_hash,
        }

    def freeze(self, cfg: V4ProjectConfig) -> dict[str, Any]:
        self.require_config(cfg)
        identity = _validate_embedding_identity(cfg)
        request = _read_gzip_json(self.audit_root / "request.json.gz")
        result = _read_json(self.audit_root / "remote_result_manifest.json")
        audit = _read_json(self.audit_root / "topic_embedding_audit.json")
        manifest_path = self.root / "topic_registry_manifest.json"
        manifest = _read_json(manifest_path)
        require_topic_config_hash(
            cfg,
            manifest.get("config_hash"),
            label="Registry manifest",
        )
        expected_result = {
            "status": "PASS",
            "config_hash": cfg.config_hash,
            "request_hash": request["request_hash"],
            "registry_version": manifest["registry_version"],
            "backend": "aliyuncs_rtx5000pro",
            "model": identity["model"],
            "revision": identity["revision"],
            "output_dimension": identity["output_dimension"],
            "dtype": identity["dtype"],
            "normalization": "explicit_float32_l2",
            "document_count": request["document_count"],
        }
        mismatches = {
            key: (value, result.get(key))
            for key, value in expected_result.items()
            if result.get(key) != value
        }
        if mismatches:
            raise V4TopicEmbeddingAuditError(
                f"远端 embedding result 身份漂移: {mismatches}"
            )
        result_unsigned = dict(result)
        result_hash = result_unsigned.pop("result_hash", None)
        if result_hash != _hash_text(_canonical_json(result_unsigned)):
            raise V4TopicEmbeddingAuditError("远端 embedding result hash 失败")
        audit_unsigned = dict(audit)
        audit_hash = audit_unsigned.pop("embedding_audit_hash", None)
        if audit_hash != _hash_text(_canonical_json(audit_unsigned)):
            raise V4TopicEmbeddingAuditError("embedding audit hash 失败")
        if audit.get("status") != "COMPLETE_DESCRIPTIVE":
            raise V4TopicEmbeddingAuditError("embedding audit 未完成")
        if audit.get("label_override_allowed") is not False:
            raise V4TopicEmbeddingAuditError("embedding audit 越权允许标签覆盖")
        if int(audit.get("document_count", -1)) != int(
            request["document_count"]
        ):
            raise V4TopicEmbeddingAuditError("embedding audit 文档覆盖不闭合")
        runtime = result.get("runtime")
        if not isinstance(runtime, dict) or "RTX PRO 5000" not in str(
            runtime.get("gpu_name")
        ):
            raise V4TopicEmbeddingAuditError("embedding 未证明运行在 RTX PRO 5000")
        preserved = {
            key: manifest[key]
            for key in (
                "registry_version",
                "document_topic_map_hash",
                "annual_topic_cluster_ledger_hash",
                "unknown_catalog_hash",
                "topic_drift_audit_hash",
            )
        }
        freeze_core = {
            "schema_version": "v4_topic_registry_freeze.v1",
            "status": "TOPIC_REGISTRY_FROZEN",
            "config_hash": cfg.config_hash,
            **preserved,
            "embedding_identity": identity,
            "embedding_request_hash": request["request_hash"],
            "embedding_result_hash": result_hash,
            "embedding_audit_hash": audit_hash,
            "label_override_applied": False,
            "document_topic_map_rewritten": False,
            "qoder_ledger_replayed": False,
        }
        freeze_hash = _hash_text(_canonical_json(freeze_core))
        freeze_manifest = {**freeze_core, "freeze_hash": freeze_hash}
        _atomic_json(
            self.root / "topic_registry_freeze_manifest.json",
            freeze_manifest,
        )
        frozen_manifest = {
            **manifest,
            "status": "TOPIC_REGISTRY_FROZEN",
            "embedding_audit_status": "COMPLETE",
            "embedding_model_and_preprocess": identity,
            "embedding_request_hash": request["request_hash"],
            "embedding_result_manifest_path": (
                "embedding_audit/remote_result_manifest.json"
            ),
            "embedding_result_hash": result_hash,
            "embedding_audit_path": (
                "embedding_audit/topic_embedding_audit.json"
            ),
            "embedding_audit_hash": audit_hash,
            "registry_freeze_manifest_path": (
                "topic_registry_freeze_manifest.json"
            ),
            "registry_freeze_hash": freeze_hash,
        }
        _atomic_json(manifest_path, frozen_manifest)
        for key, value in preserved.items():
            if frozen_manifest.get(key) != value:
                raise V4TopicEmbeddingAuditError(
                    f"freeze 后 Registry 事实 hash 漂移: {key}"
                )
        return freeze_manifest


def _validate_remote_request(
    cfg: V4ProjectConfig,
    request_path: Path,
) -> dict[str, Any]:
    request = _read_gzip_json(request_path)
    unsigned = dict(request)
    observed_hash = unsigned.pop("request_hash", None)
    if observed_hash != _hash_text(_canonical_json(unsigned)):
        raise V4TopicEmbeddingAuditError("embedding request hash 失败")
    expected = {
        "schema_version": "v4_topic_embedding_request.v1",
        "config_hash": cfg.config_hash,
        "embedding_identity": _validate_embedding_identity(cfg),
    }
    mismatches = {
        key: (value, request.get(key))
        for key, value in expected.items()
        if request.get(key) != value
    }
    if mismatches:
        raise V4TopicEmbeddingAuditError(
            f"embedding request 身份漂移: {mismatches}"
        )
    documents = request.get("documents")
    if not isinstance(documents, list) or len(documents) != int(
        request.get("document_count", -1)
    ):
        raise V4TopicEmbeddingAuditError("embedding request 文档计数不闭合")
    ids = []
    digests = []
    for item in documents:
        if not isinstance(item, dict):
            raise V4TopicEmbeddingAuditError("embedding request 文档非对象")
        text = str(item.get("text") or "")
        digest_hash = _hash_text(text)
        if digest_hash != item.get("digest_hash"):
            raise V4TopicEmbeddingAuditError("embedding request digest hash 漂移")
        ids.append(str(item.get("document_id") or ""))
        digests.append(digest_hash)
    if ids != sorted(ids) or len(ids) != len(set(ids)):
        raise V4TopicEmbeddingAuditError("embedding request 文档必须唯一排序")
    if _hash_text(_canonical_json(ids)) != request.get(
        "document_id_sequence_hash"
    ):
        raise V4TopicEmbeddingAuditError("embedding request document 序列漂移")
    if _hash_text(_canonical_json(digests)) != request.get(
        "digest_hash_sequence_hash"
    ):
        raise V4TopicEmbeddingAuditError("embedding request digest 序列漂移")
    return request


def _gpu_snapshot(physical_gpu_index: int) -> dict[str, Any]:
    completed = subprocess.run(
        [
            "nvidia-smi",
            "--query-gpu=index,uuid,name,memory.total,memory.used,memory.free",
            "--format=csv,noheader,nounits",
        ],
        check=False,
        capture_output=True,
        text=True,
        timeout=30,
    )
    if completed.returncode != 0:
        raise V4TopicEmbeddingAuditError(completed.stderr.strip())
    rows = []
    for line in completed.stdout.splitlines():
        parts = [part.strip() for part in line.split(",")]
        if len(parts) != 6:
            raise V4TopicEmbeddingAuditError("nvidia-smi GPU 输出漂移")
        rows.append(
            {
                "physical_gpu_index": int(parts[0]),
                "gpu_uuid": parts[1],
                "gpu_name": parts[2],
                "memory_total_mb": int(parts[3]),
                "memory_used_mb": int(parts[4]),
                "memory_free_mb": int(parts[5]),
            }
        )
    selected = next(
        (
            row
            for row in rows
            if int(row["physical_gpu_index"]) == physical_gpu_index
        ),
        None,
    )
    if selected is None or "RTX PRO 5000" not in str(selected["gpu_name"]):
        raise V4TopicEmbeddingAuditError("远端执行面不是指定 RTX PRO 5000")
    if int(selected["memory_free_mb"]) < 60000:
        raise V4TopicEmbeddingAuditError("RTX PRO 5000 空闲显存低于安全门")
    return selected


def _encode_adaptive(
    *,
    model: Any,
    texts: Sequence[str],
    lengths: Sequence[int],
    dimension: int,
) -> tuple[np.ndarray, list[dict[str, int]]]:
    groups: dict[int, list[int]] = defaultdict(list)
    for index, length in enumerate(lengths):
        bucket = 1 << (int(length) - 1).bit_length()
        groups[bucket].append(index)
    output = np.empty((len(texts), dimension), dtype=np.float32)
    plan = []
    for bucket in sorted(groups, reverse=True):
        positions = groups[bucket]
        batch_size = max(1, min(64, (4 * 8192 * 8192) // (bucket * bucket)))
        encoded = model.encode(
            [texts[index] for index in positions],
            batch_size=batch_size,
            show_progress_bar=False,
            convert_to_numpy=True,
            normalize_embeddings=False,
        )
        output[np.asarray(positions, dtype=np.int64)] = _normalize_vectors(
            encoded,
            expected_rows=len(positions),
            dimension=dimension,
        )
        plan.append(
            {
                "token_bucket_ceiling": bucket,
                "batch_size": int(batch_size),
                "text_count": len(positions),
            }
        )
    return (
        _normalize_vectors(
            output,
            expected_rows=len(texts),
            dimension=dimension,
        ),
        plan,
    )


def run_remote_worker(
    cfg: V4ProjectConfig,
    *,
    request_path: str | Path,
    result_root: str | Path,
    model_cache: str | Path,
    physical_gpu_index: int,
) -> dict[str, Any]:
    """在资产002 RTX5000Pro 上编码并生成小型可导回审计 envelope。"""

    request = _validate_remote_request(cfg, Path(request_path))
    visible = os.getenv("CUDA_VISIBLE_DEVICES")
    if visible != str(physical_gpu_index):
        raise V4TopicEmbeddingAuditError(
            "CUDA_VISIBLE_DEVICES 必须等于 physical_gpu_index"
        )
    gpu = _gpu_snapshot(physical_gpu_index)
    try:
        import torch
        from sentence_transformers import SentenceTransformer
    except ImportError as exc:
        raise V4TopicEmbeddingAuditError("远端 embedding 依赖缺失") from exc
    if not torch.cuda.is_available():
        raise V4TopicEmbeddingAuditError("远端 CUDA 不可用")
    identity = request["embedding_identity"]
    snapshot = (
        Path(model_cache)
        / f"models--{str(identity['model']).replace('/', '--')}"
        / "snapshots"
        / str(identity["revision"])
    )
    if not (snapshot / "model.safetensors").is_file():
        raise V4TopicEmbeddingAuditError(f"冻结模型 snapshot 不完整: {snapshot}")
    started = time.perf_counter()
    model = SentenceTransformer(
        str(snapshot),
        device="cuda:0",
        trust_remote_code=False,
        local_files_only=True,
        truncate_dim=int(identity["output_dimension"]),
    )
    model.eval()
    model_load_seconds = time.perf_counter() - started
    texts = [str(item["text"]) for item in request["documents"]]
    tokenized = model.tokenizer(
        texts,
        add_special_tokens=True,
        truncation=False,
        padding=False,
        return_attention_mask=False,
        return_token_type_ids=False,
    )
    lengths = [len(row) for row in tokenized["input_ids"]]
    model_max = int(model.max_seq_length)
    if not lengths or max(lengths) > model_max:
        raise V4TopicEmbeddingAuditError(
            f"Qoder digest 超出模型上下文: max={max(lengths)}, model={model_max}"
        )
    canary_count = min(16, len(texts))
    canary_lengths = lengths[:canary_count]
    first, _ = _encode_adaptive(
        model=model,
        texts=texts[:canary_count],
        lengths=canary_lengths,
        dimension=int(identity["output_dimension"]),
    )
    repeated, _ = _encode_adaptive(
        model=model,
        texts=texts[:canary_count],
        lengths=canary_lengths,
        dimension=int(identity["output_dimension"]),
    )
    repeat_delta = float(np.max(np.abs(first - repeated)))
    if repeat_delta > 1e-6:
        raise V4TopicEmbeddingAuditError(
            f"RTX5000Pro repeat canary 漂移: {repeat_delta}"
        )
    encode_started = time.perf_counter()
    vectors, batch_plan = _encode_adaptive(
        model=model,
        texts=texts,
        lengths=lengths,
        dimension=int(identity["output_dimension"]),
    )
    encode_seconds = time.perf_counter() - encode_started
    audit_core = _descriptive_audit(request=request, vectors=vectors)
    audit_hash = _hash_text(_canonical_json(audit_core))
    audit = {**audit_core, "embedding_audit_hash": audit_hash}
    vector_buffer = io.BytesIO()
    np.savez_compressed(
        vector_buffer,
        document_ids=np.asarray(
            [str(item["document_id"]).encode("utf-8") for item in request["documents"]]
        ),
        vectors=vectors,
    )
    vector_bytes = vector_buffer.getvalue()
    root = Path(result_root)
    _atomic_bytes(root / "document_embeddings.npz", vector_bytes)
    result_core = {
        "schema_version": "v4_topic_embedding_result.v1",
        "status": "PASS",
        "config_hash": cfg.config_hash,
        "request_hash": request["request_hash"],
        "registry_version": request["registry_version"],
        "backend": "aliyuncs_rtx5000pro",
        "model": identity["model"],
        "revision": identity["revision"],
        "output_dimension": identity["output_dimension"],
        "dtype": "float32",
        "normalization": "explicit_float32_l2",
        "input_representation": identity["input_representation"],
        "document_count": len(texts),
        "document_id_sequence_hash": request["document_id_sequence_hash"],
        "digest_hash_sequence_hash": request["digest_hash_sequence_hash"],
        "vector_file": "document_embeddings.npz",
        "vector_file_sha256": _hash_bytes(vector_bytes),
        "embedding_audit_hash": audit_hash,
        "runtime": {
            **gpu,
            "hostname": platform.node(),
            "python": platform.python_version(),
            "python_executable": sys.executable,
            "torch": str(torch.__version__),
            "cuda": str(torch.version.cuda),
            "sentence_transformers": version("sentence-transformers"),
            "transformers": version("transformers"),
            "numpy": str(np.__version__),
            "cuda_visible_devices": visible,
            "model_max_sequence_tokens": model_max,
            "maximum_observed_tokens": max(lengths),
            "token_length": _stats(lengths),
            "adaptive_batch_plan": batch_plan,
            "model_load_seconds": model_load_seconds,
            "encode_seconds": encode_seconds,
            "repeat_canary_count": canary_count,
            "repeat_max_abs_delta": repeat_delta,
            "max_cuda_memory_allocated_bytes": int(
                torch.cuda.max_memory_allocated()
            ),
            "max_cuda_memory_reserved_bytes": int(
                torch.cuda.max_memory_reserved()
            ),
        },
        "completed_at": _now(),
    }
    result_hash = _hash_text(_canonical_json(result_core))
    result = {**result_core, "result_hash": result_hash}
    envelope_core = {
        "schema_version": "v4_topic_embedding_result_envelope.v1",
        "result_manifest": result,
        "embedding_audit": audit,
    }
    envelope = {
        **envelope_core,
        "envelope_hash": _hash_text(_canonical_json(envelope_core)),
    }
    _atomic_json(root / "result_manifest.json", result)
    _atomic_json(root / "topic_embedding_audit.json", audit)
    _atomic_json(root / "result_envelope.json", envelope)
    return result


def export_remote_envelope(path: str | Path) -> str:
    envelope = _read_json(Path(path))
    encoded = base64.b64encode(
        json.dumps(envelope, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).decode("ascii")
    return "__V4_TOPIC_EMBEDDING_ENVELOPE__" + encoded


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    prepare = subparsers.add_parser("prepare")
    prepare.add_argument("--config", type=Path, required=True)
    worker = subparsers.add_parser("worker")
    worker.add_argument("--config", type=Path, required=True)
    worker.add_argument("--request", type=Path, required=True)
    worker.add_argument("--result-root", type=Path, required=True)
    worker.add_argument("--model-cache", type=Path, required=True)
    worker.add_argument("--physical-gpu-index", type=int, required=True)
    export = subparsers.add_parser("export-envelope")
    export.add_argument("--path", type=Path, required=True)
    import_result = subparsers.add_parser("import-envelope")
    import_result.add_argument("--config", type=Path, required=True)
    freeze = subparsers.add_parser("freeze")
    freeze.add_argument("--config", type=Path, required=True)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.command == "export-envelope":
        print(export_remote_envelope(args.path))
        return 0
    cfg = load_v4_config(args.config)
    if args.command == "prepare":
        runner = V4TopicEmbeddingAudit(cfg)
        result = runner.prepare(cfg)
    elif args.command == "worker":
        result = run_remote_worker(
            cfg,
            request_path=args.request,
            result_root=args.result_root,
            model_cache=args.model_cache,
            physical_gpu_index=int(args.physical_gpu_index),
        )
    elif args.command == "import-envelope":
        runner = V4TopicEmbeddingAudit(cfg)
        result = runner.import_envelope(cfg, sys.stdin.read())
    elif args.command == "freeze":
        runner = V4TopicEmbeddingAudit(cfg)
        result = runner.freeze(cfg)
    else:  # pragma: no cover - argparse guarantees commands
        raise AssertionError(args.command)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
