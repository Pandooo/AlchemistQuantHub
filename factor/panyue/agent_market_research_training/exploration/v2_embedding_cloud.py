"""v2 teacher atom 正式 embedding：本地建单、RTX5000 分片、回收后只读消费。"""

from __future__ import annotations

import argparse
import gzip
import io
import json
import os
import platform
import shutil
import subprocess
import sys
import time
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np

from .v2_config import (
    V2ConfigBound,
    V2ProjectConfig,
    canonical_mapping_hash_excluding,
    load_v2_config,
)

if TYPE_CHECKING:
    from .v2_data import V2TeacherMigration


V2_CLOUD_EMBEDDING_SCHEMA = "teacher_embedding_cloud.v2"
MODULE_NAME = "factor.panyue.agent_market_research_training.exploration.v2_embedding_cloud"


class V2CloudEmbeddingError(RuntimeError):
    """正式 teacher embedding 的身份、设备、分片或向量合同失败。"""


class V2CloudEmbeddingPending(V2CloudEmbeddingError):  # noqa: N818
    """正式 teacher embedding 尚未完整回收。"""


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _hash_bytes(value: bytes) -> str:
    return sha256(value).hexdigest()


def _hash_json(value: Any) -> str:
    return _hash_bytes(_canonical_json(value).encode("utf-8"))


def _normalize_text(value: str) -> str:
    text = str(value).strip()
    if not text:
        raise V2CloudEmbeddingError("embedding 文本不得为空")
    return text


def _text_hash(value: str) -> str:
    return _hash_bytes(_normalize_text(value).encode("utf-8"))


def _atomic_bytes(path: Path, value: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_bytes(value)
    os.replace(temporary, path)


def _atomic_json(path: Path, value: Mapping[str, Any]) -> None:
    _atomic_bytes(
        path,
        (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8"),
    )


def _gzip_json(value: Mapping[str, Any]) -> bytes:
    buffer = io.BytesIO()
    with gzip.GzipFile(fileobj=buffer, mode="wb", mtime=0, filename="") as stream:
        stream.write(_canonical_json(value).encode("utf-8"))
    return buffer.getvalue()


def _read_gzip_json(path: Path) -> dict[str, Any]:
    try:
        with gzip.open(path, "rt", encoding="utf-8") as stream:
            value = json.load(stream)
    except (OSError, json.JSONDecodeError) as exc:
        raise V2CloudEmbeddingError(f"embedding input 非法: {path}") from exc
    if not isinstance(value, dict):
        raise V2CloudEmbeddingError("embedding input 顶层必须为对象")
    return value


def _now() -> str:
    return datetime.now(UTC).isoformat()


@dataclass(frozen=True)
class V2TeacherEmbeddingJob:
    job_id: str
    job_root: Path
    input_path: Path
    result_root: Path
    config_hash: str
    dataset_hash: str
    migration_manifest_hash: str
    input_count: int
    input_payload_hash: str
    input_file_sha256: str
    shard_count: int

    def to_dict(self) -> dict[str, Any]:
        value = asdict(self)
        for key in ("job_root", "input_path", "result_root"):
            value[key] = str(value[key])
        return value


@dataclass(frozen=True)
class V2RemoteGpuSnapshot:
    index: int
    uuid: str
    name: str
    memory_total_mb: int
    memory_used_mb: int
    memory_free_mb: int
    driver_version: str


def probe_remote_gpus(cfg: V2ProjectConfig) -> tuple[V2RemoteGpuSnapshot, ...]:
    """只读探测 config 允许的 RTX5000；不干预既有 GPU 进程。"""

    cfg.require_hash(cfg.config_hash)
    completed = subprocess.run(
        [
            "nvidia-smi",
            "--query-gpu=index,uuid,name,memory.total,memory.used,memory.free,driver_version",
            "--format=csv,noheader,nounits",
        ],
        check=False,
        capture_output=True,
        text=True,
        timeout=30,
    )
    if completed.returncode != 0:
        raise V2CloudEmbeddingError(f"nvidia-smi 失败: {completed.stderr.strip()}")
    allowed = {int(value) for value in cfg.get("models.embedding.remote_fallback.gpu_slots")}
    snapshots: list[V2RemoteGpuSnapshot] = []
    for line in completed.stdout.splitlines():
        parts = [part.strip() for part in line.split(",")]
        if len(parts) != 7:
            raise V2CloudEmbeddingError(f"nvidia-smi 输出非法: {line!r}")
        index = int(parts[0])
        if index not in allowed:
            continue
        snapshots.append(
            V2RemoteGpuSnapshot(
                index=index,
                uuid=parts[1],
                name=parts[2],
                memory_total_mb=int(parts[3]),
                memory_used_mb=int(parts[4]),
                memory_free_mb=int(parts[5]),
                driver_version=parts[6],
            )
        )
    if {item.index for item in snapshots} != allowed:
        raise V2CloudEmbeddingError(
            "配置 GPU slots 与实际不一致: "
            f"expected={sorted(allowed)}, actual={sorted(item.index for item in snapshots)}"
        )
    if any("RTX PRO 5000" not in item.name for item in snapshots):
        raise V2CloudEmbeddingError(f"远端不是冻结的 RTX PRO 5000: {[item.name for item in snapshots]}")
    return tuple(sorted(snapshots, key=lambda item: item.index))


def select_remote_gpu(
    cfg: V2ProjectConfig,
    snapshots: Sequence[V2RemoteGpuSnapshot],
) -> V2RemoteGpuSnapshot:
    """按空闲显存降序、index升序确定性选择单个执行 GPU。"""

    cfg.require_hash(cfg.config_hash)
    if int(cfg.get("models.embedding.remote_fallback.process_count")) != 1:
        raise V2CloudEmbeddingError("v2 基线冻结为单模型单进程")
    reserve = int(cfg.get("models.embedding.remote_fallback.gpu_reserve_mb"))
    eligible = [item for item in snapshots if item.memory_free_mb >= reserve]
    if not eligible:
        raise V2CloudEmbeddingError(f"无 GPU 满足 {reserve}MiB 显存保留门")
    return sorted(eligible, key=lambda item: (-item.memory_free_mb, item.index))[0]


class V2TeacherEmbeddingStore(V2ConfigBound):
    """按 content hash 管理 teacher atom 向量；动态生成文本不进入此库。"""

    def __init__(
        self,
        cfg: V2ProjectConfig,
        *,
        dataset_hash: str,
        migration_manifest_hash: str,
        root: str | Path | None = None,
    ) -> None:
        super().__init__(cfg)
        # 远端 worker 不需要 CacheWriter；延迟导入避免把 pandas/quant_core
        # 数据栈带进纯 CUDA 推理进程。
        from quant_core.data.adapter.cache_writer import CacheWriter

        for label, value in (
            ("dataset_hash", dataset_hash),
            ("migration_manifest_hash", migration_manifest_hash),
        ):
            if len(str(value)) != 64:
                raise V2CloudEmbeddingError(f"{label} 必须为 SHA256")
        cache = cfg.get("models.embedding.formal_cache")
        self.writer = CacheWriter(
            str(cache["user"]),
            str(cache["module"]),
            str(cache["name"]),
            root=root,
        )
        self.dataset_hash = str(dataset_hash)
        self.migration_manifest_hash = str(migration_manifest_hash)
        self.root = self.writer.root / cfg.config_hash / self.dataset_hash / self.migration_manifest_hash
        self.root.mkdir(parents=True, exist_ok=True)
        self._index: dict[str, tuple[Path, int]] | None = None
        self._arrays: dict[Path, np.ndarray] = {}

    def prepare_teacher_job(
        self,
        cfg: V2ProjectConfig,
        teacher: V2TeacherMigration,
    ) -> V2TeacherEmbeddingJob:
        self.require_config(cfg)
        if teacher.migration_manifest_hash != self.migration_manifest_hash:
            raise V2CloudEmbeddingError("teacher migration hash 与 store 不一致")
        by_hash: dict[str, str] = {}
        for report in teacher.reports_by_document_id.values():
            for atom in report.atoms:
                text = _normalize_text(atom.text)
                digest = _text_hash(text)
                previous = by_hash.setdefault(digest, text)
                if previous != text:
                    raise V2CloudEmbeddingError("SHA256 碰撞")
        records = [{"text_hash": digest, "text": by_hash[digest]} for digest in sorted(by_hash)]
        embedding = cfg.get("models.embedding")
        remote = embedding["remote_fallback"]
        shard_size = int(remote["shard_text_count"])
        shard_count = (len(records) + shard_size - 1) // shard_size
        identity = {
            "schema_version": V2_CLOUD_EMBEDDING_SCHEMA,
            "config_hash": cfg.config_hash,
            "dataset_hash": self.dataset_hash,
            "migration_manifest_hash": self.migration_manifest_hash,
            "model": str(embedding["model"]),
            "revision": str(embedding["revision"]),
            "output_dimension": int(embedding["output_dimension"]),
            "dtype": str(embedding["dtype"]),
            "normalization": "explicit_float32_l2",
            "input_count": len(records),
            "text_hash_sequence_hash": _hash_json([item["text_hash"] for item in records]),
            "shard_text_count": shard_size,
            "shard_count": shard_count,
        }
        job_id = _hash_json(identity)
        core = {**identity, "job_id": job_id, "texts": records}
        payload_hash = _hash_json(core)
        payload = {**core, "input_payload_hash": payload_hash}
        encoded = _gzip_json(payload)
        job_root = self.root / "jobs" / job_id
        input_path = job_root / "input.json.gz"
        if input_path.is_file() and input_path.read_bytes() != encoded:
            raise V2CloudEmbeddingError("同 job_id input bytes 漂移")
        if not input_path.is_file():
            _atomic_bytes(input_path, encoded)
        local_job = {
            **identity,
            "job_id": job_id,
            "input_payload_hash": payload_hash,
            "input_file_sha256": _hash_bytes(encoded),
            "input_path": str(input_path),
            "result_root": str(job_root / "result"),
            "capacity_verdict_required": "REMOTE_GPU_REQUIRED",
            "backend": str(remote["backend"]),
        }
        local_job["manifest_hash"] = _hash_json(local_job)
        _atomic_json(job_root / "local_job.json", local_job)
        config_snapshot_core = {
            "schema_version": "v2_embedding_resolved_config.v1",
            "config_hash": cfg.config_hash,
            "resolved_config": cfg.to_dict(),
        }
        _atomic_json(
            job_root / "resolved_config.json",
            {
                **config_snapshot_core,
                "snapshot_hash": _hash_json(config_snapshot_core),
            },
        )
        return V2TeacherEmbeddingJob(
            job_id=job_id,
            job_root=job_root,
            input_path=input_path,
            result_root=job_root / "result",
            config_hash=cfg.config_hash,
            dataset_hash=self.dataset_hash,
            migration_manifest_hash=self.migration_manifest_hash,
            input_count=len(records),
            input_payload_hash=payload_hash,
            input_file_sha256=_hash_bytes(encoded),
            shard_count=shard_count,
        )

    def validate_result(
        self,
        cfg: V2ProjectConfig,
        job: V2TeacherEmbeddingJob,
        *,
        result_root: str | Path | None = None,
    ) -> dict[str, Any]:
        self.require_config(cfg)
        root = Path(result_root) if result_root is not None else job.result_root
        manifest_path = root / "manifest.json"
        if not manifest_path.is_file():
            raise V2CloudEmbeddingPending(f"缺远端 manifest: {manifest_path}")
        manifest = _read_json(manifest_path)
        expected = {
            "schema_version": V2_CLOUD_EMBEDDING_SCHEMA,
            "config_hash": cfg.config_hash,
            "dataset_hash": self.dataset_hash,
            "migration_manifest_hash": self.migration_manifest_hash,
            "job_id": job.job_id,
            "input_payload_hash": job.input_payload_hash,
            "input_count": job.input_count,
            "backend": "aliyuncs_rtx5000",
            "output_dimension": int(cfg.get("models.embedding.output_dimension")),
        }
        mismatches = {key: (value, manifest.get(key)) for key, value in expected.items() if manifest.get(key) != value}
        if mismatches:
            raise V2CloudEmbeddingError(f"远端 embedding manifest 身份漂移: {mismatches}")
        shard_manifests = manifest.get("shards")
        if not isinstance(shard_manifests, list) or len(shard_manifests) != job.shard_count:
            raise V2CloudEmbeddingError("远端 shard manifest 数量不一致")
        observed_hashes: list[str] = []
        observed_rows = 0
        for item in shard_manifests:
            if not isinstance(item, dict):
                raise V2CloudEmbeddingError("shard manifest 必须为对象")
            unsigned_shard = dict(item)
            shard_manifest_hash = unsigned_shard.pop("shard_manifest_hash", None)
            if shard_manifest_hash != _hash_json(unsigned_shard):
                raise V2CloudEmbeddingError("shard_manifest_hash 校验失败")
            shard_path = root / str(item["vector_file"])
            hashes, vectors = _load_verified_shard(cfg, item, shard_path)
            observed_hashes.extend(hashes)
            observed_rows += len(hashes)
        if observed_rows != job.input_count:
            raise V2CloudEmbeddingError("远端 shard 总行数不一致")
        if observed_hashes != sorted(observed_hashes):
            raise V2CloudEmbeddingError("远端 shard hash 全序漂移")
        if len(set(observed_hashes)) != len(observed_hashes):
            raise V2CloudEmbeddingError("远端 shard 出现重复 text_hash")
        if _hash_json(observed_hashes) != manifest.get("text_hash_sequence_hash"):
            raise V2CloudEmbeddingError("远端 text hash 序列校验失败")
        unsigned = dict(manifest)
        result_hash = unsigned.pop("result_hash", None)
        if result_hash != _hash_json(unsigned):
            raise V2CloudEmbeddingError("远端 result_hash 校验失败")
        self._index = None
        self._arrays.clear()
        return manifest

    def validate_cross_device_canary(
        self,
        cfg: V2ProjectConfig,
        job: V2TeacherEmbeddingJob,
        *,
        local_embeddings: Any,
        result_root: str | Path | None = None,
    ) -> dict[str, Any]:
        """固定首N条比较CUDA与MPS；只比较余弦距离，不要求逐位相等。"""

        self.require_config(cfg)
        root = Path(result_root) if result_root is not None else job.result_root
        manifest = self.validate_result(cfg, job, result_root=root)
        canary_path = root / str(manifest["runtime"]["canary_file"])
        expected_file_hash = str(manifest["runtime"]["canary_file_sha256"])
        if not canary_path.is_file() or _hash_bytes(canary_path.read_bytes()) != expected_file_hash:
            raise V2CloudEmbeddingError("跨设备canary文件缺失或hash失败")
        try:
            with np.load(canary_path, allow_pickle=False) as archive:
                remote_hashes = [value.decode("ascii") for value in np.asarray(archive["text_hashes"]).tolist()]
                remote_vectors = np.asarray(archive["vectors"], dtype=np.float32)
        except (KeyError, OSError, ValueError) as exc:
            raise V2CloudEmbeddingError("跨设备canary NPZ非法") from exc
        payload = _read_gzip_json(job.input_path)
        records = payload.get("texts")
        if not isinstance(records, list):
            raise V2CloudEmbeddingError("teacher input缺texts")
        count = int(manifest["runtime"]["canary_count"])
        expected_records = records[:count]
        expected_hashes = [str(item["text_hash"]) for item in expected_records]
        if remote_hashes != expected_hashes:
            raise V2CloudEmbeddingError("跨设备canary text hash顺序漂移")
        local_vectors = np.asarray(
            local_embeddings.encode(
                cfg,
                [str(item["text"]) for item in expected_records],
            ),
            dtype=np.float32,
        )
        _validate_vectors(cfg, remote_vectors, count)
        _validate_vectors(cfg, local_vectors, count)
        cosine = np.clip(
            np.sum(remote_vectors * local_vectors, axis=1, dtype=np.float32),
            -1.0,
            1.0,
        )
        distances = (1.0 - cosine).astype(np.float32)
        maximum = float(np.max(distances)) if len(distances) else 0.0
        tolerance = float(cfg.get("models.embedding.remote_fallback.max_cross_device_cosine_distance"))
        passed = maximum <= tolerance
        core = {
            "schema_version": "cross_device_embedding_canary.v2",
            "config_hash": cfg.config_hash,
            "job_id": job.job_id,
            "embedding_result_hash": str(manifest["result_hash"]),
            "canary_count": count,
            "text_hashes": expected_hashes,
            "max_cosine_distance": maximum,
            "mean_cosine_distance": float(np.mean(distances)) if len(distances) else 0.0,
            "tolerance": tolerance,
            "status": "PASS" if passed else "FAIL",
        }
        report = {**core, "report_hash": _hash_json(core)}
        _atomic_json(root / "cross_device_canary.json", report)
        if not passed:
            raise V2CloudEmbeddingError(f"CUDA/MPS canary余弦距离越界: {maximum}>{tolerance}")
        return report

    def import_compatible_result(
        self,
        cfg: V2ProjectConfig,
        job: V2TeacherEmbeddingJob,
        *,
        source_config_hash: str,
        source_embedding_config: Mapping[str, Any],
        source_result_root: str | Path,
    ) -> dict[str, Any]:
        """复用embedding域配置完全相同的已验证CUDA结果，重签当前run identity。"""

        self.require_config(cfg)
        if len(source_config_hash) != 64:
            raise V2CloudEmbeddingError("source_config_hash 必须为 SHA256")
        if source_config_hash == cfg.config_hash:
            raise V2CloudEmbeddingError("兼容导入只用于不同run config identity")
        ignored_path = "models.embedding.remote_fallback.max_cross_device_cosine_distance"
        source_scope = {"models": {"embedding": dict(source_embedding_config)}}
        target_scope = {"models": {"embedding": cfg.to_dict()["models"]["embedding"]}}
        source_embedding_scope_hash = canonical_mapping_hash_excluding(
            source_scope,
            (ignored_path,),
        )
        target_embedding_scope_hash = canonical_mapping_hash_excluding(
            target_scope,
            (ignored_path,),
        )
        if source_embedding_scope_hash != target_embedding_scope_hash:
            raise V2CloudEmbeddingError(
                "源/目标models.embedding除跨设备门限外存在配置差异"
            )
        target_root = job.result_root
        if (target_root / "manifest.json").is_file():
            return self.validate_result(cfg, job)
        source_root = Path(source_result_root)
        source_manifest = _read_json(source_root / "manifest.json")
        if source_manifest.get("config_hash") != source_config_hash:
            raise V2CloudEmbeddingError("源result与source config hash不一致")
        input_payload = _read_gzip_json(job.input_path)
        input_records = input_payload.get("texts")
        if not isinstance(input_records, list):
            raise V2CloudEmbeddingError("目标teacher input缺texts")
        expected_hashes = [str(item["text_hash"]) for item in input_records]
        expected_identity = {
            "schema_version": V2_CLOUD_EMBEDDING_SCHEMA,
            "dataset_hash": self.dataset_hash,
            "migration_manifest_hash": self.migration_manifest_hash,
            "input_count": job.input_count,
            "model": str(cfg.get("models.embedding.model")),
            "revision": str(cfg.get("models.embedding.revision")),
            "output_dimension": int(cfg.get("models.embedding.output_dimension")),
            "dtype": str(cfg.get("models.embedding.dtype")),
            "normalization": "explicit_float32_l2",
            "text_hash_sequence_hash": _hash_json(expected_hashes),
        }
        mismatches = {
            key: (expected, source_manifest.get(key))
            for key, expected in expected_identity.items()
            if source_manifest.get(key) != expected
        }
        if mismatches:
            raise V2CloudEmbeddingError(f"源embedding结果不兼容: {mismatches}")
        source_unsigned = dict(source_manifest)
        source_result_hash = source_unsigned.pop("result_hash", None)
        if source_result_hash != _hash_json(source_unsigned):
            raise V2CloudEmbeddingError("源embedding result_hash失败")
        source_shards = source_manifest.get("shards")
        if not isinstance(source_shards, list) or len(source_shards) != job.shard_count:
            raise V2CloudEmbeddingError("源embedding shard数量不一致")
        target_root.mkdir(parents=True, exist_ok=True)
        target_shards: list[dict[str, Any]] = []
        observed_hashes: list[str] = []
        for source_item in source_shards:
            if not isinstance(source_item, dict):
                raise V2CloudEmbeddingError("源shard manifest必须为对象")
            unsigned_source_shard = dict(source_item)
            source_shard_hash = unsigned_source_shard.pop("shard_manifest_hash", None)
            if source_shard_hash != _hash_json(unsigned_source_shard):
                raise V2CloudEmbeddingError("源shard_manifest_hash失败")
            source_vector = source_root / str(source_item["vector_file"])
            hashes, vectors = _load_verified_shard(cfg, source_item, source_vector)
            observed_hashes.extend(hashes)
            target_vector = target_root / source_vector.name
            self._link_or_copy_verified(
                cfg,
                source=source_vector,
                target=target_vector,
                expected_sha256=str(source_item["vector_file_sha256"]),
            )
            target_core = {
                "schema_version": V2_CLOUD_EMBEDDING_SCHEMA,
                "job_id": job.job_id,
                "shard_index": int(source_item["shard_index"]),
                "start_row": int(source_item["start_row"]),
                "end_row": int(source_item["end_row"]),
                "row_count": int(source_item["row_count"]),
                "text_hashes": hashes,
                "vector_file": target_vector.name,
                "vector_file_sha256": str(source_item["vector_file_sha256"]),
            }
            target_item = {
                **target_core,
                "shard_manifest_hash": _hash_json(target_core),
            }
            _atomic_json(
                target_root / f"shard_{int(source_item['shard_index']):05d}.json",
                target_item,
            )
            target_shards.append(target_item)
            del vectors
        if observed_hashes != expected_hashes:
            raise V2CloudEmbeddingError("源shard text hash全序与目标input不一致")
        source_runtime = source_manifest.get("runtime")
        if not isinstance(source_runtime, dict):
            raise V2CloudEmbeddingError("源embedding runtime缺失")
        canary_name = str(source_runtime["canary_file"])
        canary_hash = str(source_runtime["canary_file_sha256"])
        self._link_or_copy_verified(
            cfg,
            source=source_root / canary_name,
            target=target_root / canary_name,
            expected_sha256=canary_hash,
        )
        compatibility = {
            "mode": "verified_embedding_scope_reuse",
            "source_config_hash": source_config_hash,
            "source_result_hash": str(source_result_hash),
            "embedding_scope_hash": target_embedding_scope_hash,
            "ignored_config_paths": [ignored_path],
            "source_cross_device_tolerance": float(
                source_embedding_config["remote_fallback"][
                    "max_cross_device_cosine_distance"
                ]
            ),
            "target_cross_device_tolerance": float(
                cfg.get(
                    "models.embedding.remote_fallback.max_cross_device_cosine_distance"
                )
            ),
            "reencoded": False,
            "imported_at": _now(),
        }
        runtime = {**source_runtime, "compatible_import": compatibility}
        target_manifest = {
            "schema_version": V2_CLOUD_EMBEDDING_SCHEMA,
            "config_hash": cfg.config_hash,
            "dataset_hash": self.dataset_hash,
            "migration_manifest_hash": self.migration_manifest_hash,
            "job_id": job.job_id,
            "input_payload_hash": job.input_payload_hash,
            "input_count": job.input_count,
            "backend": "aliyuncs_rtx5000",
            "model": str(cfg.get("models.embedding.model")),
            "revision": str(cfg.get("models.embedding.revision")),
            "output_dimension": int(cfg.get("models.embedding.output_dimension")),
            "dtype": str(cfg.get("models.embedding.dtype")),
            "normalization": "explicit_float32_l2",
            "text_hash_sequence_hash": _hash_json(observed_hashes),
            "shards": sorted(target_shards, key=lambda item: int(item["shard_index"])),
            "runtime": runtime,
            "completed_at": str(source_manifest.get("completed_at") or _now()),
            "compatible_import": compatibility,
        }
        target_manifest["result_hash"] = _hash_json(target_manifest)
        _atomic_json(target_root / "manifest.json", target_manifest)
        validated = self.validate_result(cfg, job)
        report_core = {
            "schema_version": "compatible_embedding_import.v2",
            "config_hash": cfg.config_hash,
            "job_id": job.job_id,
            "source_result_hash": str(source_result_hash),
            "target_result_hash": str(validated["result_hash"]),
            "embedding_scope_hash": compatibility["embedding_scope_hash"],
            "input_count": job.input_count,
            "shard_count": job.shard_count,
            "status": "PASS",
        }
        _atomic_json(
            target_root / "compatible_import.json",
            {**report_core, "report_hash": _hash_json(report_core)},
        )
        return validated

    def _link_or_copy_verified(
        self,
        cfg: V2ProjectConfig,
        *,
        source: Path,
        target: Path,
        expected_sha256: str,
    ) -> None:
        self.require_config(cfg)
        if not source.is_file() or _hash_bytes(source.read_bytes()) != expected_sha256:
            raise V2CloudEmbeddingError(f"兼容源文件hash失败: {source}")
        if target.is_file():
            if _hash_bytes(target.read_bytes()) != expected_sha256:
                raise V2CloudEmbeddingError(f"兼容目标文件hash漂移: {target}")
            return
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_suffix(target.suffix + ".tmp")
        try:
            os.link(source, temporary)
        except OSError:
            shutil.copy2(source, temporary)
        os.replace(temporary, target)

    def encode(
        self,
        cfg: V2ProjectConfig,
        texts: Sequence[str],
    ) -> np.ndarray:
        self.require_config(cfg)
        if not texts:
            return np.empty(
                (0, int(cfg.get("models.embedding.output_dimension"))),
                dtype=np.float32,
            )
        index = self._build_index(cfg)
        hashes = [_text_hash(value) for value in texts]
        missing = sorted({digest for digest in hashes if digest not in index})
        if missing:
            raise V2CloudEmbeddingPending(f"teacher cache 缺 {len(missing)} 个 content hash")
        rows: list[np.ndarray] = []
        for digest in hashes:
            path, row = index[digest]
            matrix = self._arrays.get(path)
            if matrix is None:
                _, matrix = _load_npz(path)
                self._arrays[path] = matrix
            rows.append(matrix[row])
        result = np.asarray(rows, dtype=np.float32)
        _validate_vectors(cfg, result, len(hashes))
        return result

    def _build_index(
        self,
        cfg: V2ProjectConfig,
    ) -> dict[str, tuple[Path, int]]:
        self.require_config(cfg)
        if self._index is not None:
            return self._index
        locations: dict[str, tuple[Path, int]] = {}
        manifests = sorted(self.root.glob("jobs/*/result/manifest.json"))
        for manifest_path in manifests:
            manifest = _read_json(manifest_path)
            if (
                manifest.get("schema_version") != V2_CLOUD_EMBEDDING_SCHEMA
                or manifest.get("config_hash") != cfg.config_hash
                or manifest.get("dataset_hash") != self.dataset_hash
                or manifest.get("migration_manifest_hash") != self.migration_manifest_hash
            ):
                continue
            for item in manifest.get("shards", []):
                path = manifest_path.parent / str(item["vector_file"])
                hashes, _ = _load_verified_shard(cfg, item, path)
                for row, digest in enumerate(hashes):
                    previous = locations.setdefault(digest, (path, row))
                    if previous != (path, row):
                        raise V2CloudEmbeddingError(f"同 content hash 存在多份正式向量: {digest}")
        self._index = locations
        return locations


def _read_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise V2CloudEmbeddingError(f"JSON 不存在: {path}")
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise V2CloudEmbeddingError(f"JSON 非法: {path}") from exc
    if not isinstance(value, dict):
        raise V2CloudEmbeddingError(f"JSON 顶层必须为对象: {path}")
    return value


def _load_npz(path: Path) -> tuple[list[str], np.ndarray]:
    try:
        with np.load(path, allow_pickle=False) as archive:
            hashes = [
                value.decode("ascii") if isinstance(value, bytes) else str(value)
                for value in archive["text_hashes"].tolist()
            ]
            vectors = np.asarray(archive["vectors"], dtype=np.float32)
    except (OSError, KeyError, ValueError) as exc:
        raise V2CloudEmbeddingError(f"vector shard 非法: {path}") from exc
    return hashes, vectors


def _validate_vectors(
    cfg: V2ProjectConfig,
    vectors: np.ndarray,
    expected_rows: int,
) -> None:
    cfg.require_hash(cfg.config_hash)
    dimension = int(cfg.get("models.embedding.output_dimension"))
    if vectors.shape != (expected_rows, dimension):
        raise V2CloudEmbeddingError(f"vector shape 漂移: expected={(expected_rows, dimension)}, actual={vectors.shape}")
    if vectors.dtype != np.float32 or not np.isfinite(vectors).all():
        raise V2CloudEmbeddingError("vector 必须为有限 float32")
    norms = np.linalg.norm(vectors, axis=1)
    if not np.allclose(norms, 1.0, atol=1.0e-5, rtol=1.0e-5):
        raise V2CloudEmbeddingError("vector 未满足显式 L2 归一化")


def _load_verified_shard(
    cfg: V2ProjectConfig,
    manifest: Mapping[str, Any],
    vector_path: Path,
) -> tuple[list[str], np.ndarray]:
    cfg.require_hash(cfg.config_hash)
    if not vector_path.is_file():
        raise V2CloudEmbeddingPending(f"缺 shard: {vector_path}")
    vector_bytes = vector_path.read_bytes()
    if _hash_bytes(vector_bytes) != manifest.get("vector_file_sha256"):
        raise V2CloudEmbeddingError(f"shard 文件哈希失败: {vector_path}")
    hashes, vectors = _load_npz(vector_path)
    if len(hashes) != int(manifest.get("row_count", -1)):
        raise V2CloudEmbeddingError("shard row_count 不一致")
    if hashes != list(manifest.get("text_hashes", [])):
        raise V2CloudEmbeddingError("shard text_hashes 不一致")
    _validate_vectors(cfg, vectors, len(hashes))
    return hashes, vectors


def _validate_input(
    cfg: V2ProjectConfig,
    input_path: Path,
) -> tuple[dict[str, Any], list[dict[str, str]]]:
    cfg.require_hash(cfg.config_hash)
    payload = _read_gzip_json(input_path)
    embedding = cfg.get("models.embedding")
    expected = {
        "schema_version": V2_CLOUD_EMBEDDING_SCHEMA,
        "config_hash": cfg.config_hash,
        "model": str(embedding["model"]),
        "revision": str(embedding["revision"]),
        "output_dimension": int(embedding["output_dimension"]),
        "dtype": "float32",
        "normalization": "explicit_float32_l2",
    }
    mismatches = {key: (value, payload.get(key)) for key, value in expected.items() if payload.get(key) != value}
    if mismatches:
        raise V2CloudEmbeddingError(f"远端 input 身份漂移: {mismatches}")
    unsigned = dict(payload)
    payload_hash = unsigned.pop("input_payload_hash", None)
    if payload_hash != _hash_json(unsigned):
        raise V2CloudEmbeddingError("input_payload_hash 校验失败")
    records = payload.get("texts")
    if not isinstance(records, list):
        raise V2CloudEmbeddingError("input texts 必须为数组")
    normalized: list[dict[str, str]] = []
    for item in records:
        if not isinstance(item, dict) or set(item) != {"text_hash", "text"}:
            raise V2CloudEmbeddingError("input text record 字段非法")
        text = _normalize_text(str(item["text"]))
        digest = _text_hash(text)
        if digest != item["text_hash"]:
            raise V2CloudEmbeddingError("input text_hash 不一致")
        normalized.append({"text_hash": digest, "text": text})
    hashes = [item["text_hash"] for item in normalized]
    if hashes != sorted(hashes) or len(hashes) != len(set(hashes)):
        raise V2CloudEmbeddingError("input records 必须按 hash 唯一排序")
    if len(normalized) != int(payload.get("input_count", -1)):
        raise V2CloudEmbeddingError("input_count 不一致")
    if _hash_json(hashes) != payload.get("text_hash_sequence_hash"):
        raise V2CloudEmbeddingError("input text hash sequence 漂移")
    return payload, normalized


def _model_snapshot(
    cfg: V2ProjectConfig,
    model_cache: Path,
) -> Path:
    cfg.require_hash(cfg.config_hash)
    embedding = cfg.get("models.embedding")
    snapshot = (
        model_cache / f"models--{str(embedding['model']).replace('/', '--')}" / "snapshots" / str(embedding["revision"])
    )
    if not snapshot.is_dir():
        raise V2CloudEmbeddingError(f"冻结模型 snapshot 不存在: {snapshot}")
    return snapshot


def _postprocess(
    cfg: V2ProjectConfig,
    values: np.ndarray,
) -> np.ndarray:
    cfg.require_hash(cfg.config_hash)
    vectors = np.asarray(values, dtype=np.float32)
    if not np.isfinite(vectors).all():
        raise V2CloudEmbeddingError("模型输出含 NaN/Inf")
    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    if np.any(norms <= 0):
        raise V2CloudEmbeddingError("模型输出含零范数")
    return (vectors / norms).astype(np.float32, copy=False)


def run_remote_worker(
    cfg: V2ProjectConfig,
    *,
    input_path: str | Path,
    result_root: str | Path,
    model_cache: str | Path,
    physical_gpu_index: int,
) -> dict[str, Any]:
    """单 CUDA context 逐 shard 编码；完整 shard 自动续跑。"""

    cfg.require_hash(cfg.config_hash)
    visible = os.getenv("CUDA_VISIBLE_DEVICES")
    if visible != str(physical_gpu_index):
        raise V2CloudEmbeddingError(
            f"CUDA_VISIBLE_DEVICES 与物理卡不一致: expected={physical_gpu_index}, actual={visible!r}"
        )
    payload, records = _validate_input(cfg, Path(input_path))
    root = Path(result_root)
    root.mkdir(parents=True, exist_ok=True)
    embedding = cfg.get("models.embedding")
    remote = embedding["remote_fallback"]
    try:
        import torch
        from sentence_transformers import SentenceTransformer
    except ImportError as exc:
        raise V2CloudEmbeddingError("远端 embedding 依赖缺失") from exc
    if not torch.cuda.is_available():
        raise V2CloudEmbeddingError("CUDA 不可用")
    snapshot = _model_snapshot(cfg, Path(model_cache))
    started = time.perf_counter()
    model = SentenceTransformer(
        str(snapshot),
        device="cuda:0",
        trust_remote_code=False,
        local_files_only=True,
        truncate_dim=int(embedding["output_dimension"]),
    )
    model.max_seq_length = int(embedding["max_sequence_tokens"])
    model.eval()
    load_seconds = time.perf_counter() - started
    batch_size = int(remote["batch_size"])
    canary_count = min(int(remote["cross_device_canary_count"]), len(records))
    canary_texts = [item["text"] for item in records[:canary_count]]
    first_canary = _postprocess(
        cfg,
        model.encode(
            canary_texts,
            batch_size=batch_size,
            show_progress_bar=False,
            convert_to_numpy=True,
            normalize_embeddings=False,
        ),
    )
    repeat_canary = _postprocess(
        cfg,
        model.encode(
            canary_texts,
            batch_size=batch_size,
            show_progress_bar=False,
            convert_to_numpy=True,
            normalize_embeddings=False,
        ),
    )
    repeat_delta = float(np.max(np.abs(first_canary - repeat_canary)))
    if repeat_delta > float(remote["max_abs_repeat_delta"]):
        raise V2CloudEmbeddingError(f"CUDA repeat delta 越界: {repeat_delta}")
    canary_buffer = io.BytesIO()
    np.savez_compressed(
        canary_buffer,
        text_hashes=np.asarray(
            [item["text_hash"].encode("ascii") for item in records[:canary_count]],
            dtype="S64",
        ),
        vectors=first_canary,
    )
    canary_bytes = canary_buffer.getvalue()
    _atomic_bytes(root / "cross_device_canary.npz", canary_bytes)
    shard_size = int(remote["shard_text_count"])
    shard_count = int(payload["shard_count"])
    shard_manifests: list[dict[str, Any]] = []
    resumed: list[int] = []
    encoded_rows = 0
    encode_started = time.perf_counter()
    for shard_index in range(shard_count):
        start = shard_index * shard_size
        end = min(start + shard_size, len(records))
        shard_records = records[start:end]
        vector_name = f"shard_{shard_index:05d}.npz"
        manifest_name = f"shard_{shard_index:05d}.json"
        vector_path = root / vector_name
        manifest_path = root / manifest_name
        if vector_path.is_file() and manifest_path.is_file():
            existing = _read_json(manifest_path)
            try:
                _load_verified_shard(cfg, existing, vector_path)
            except V2CloudEmbeddingError:
                pass
            else:
                expected_hashes = [item["text_hash"] for item in shard_records]
                if (
                    existing.get("job_id") == payload["job_id"]
                    and existing.get("shard_index") == shard_index
                    and existing.get("text_hashes") == expected_hashes
                ):
                    shard_manifests.append(existing)
                    resumed.append(shard_index)
                    continue
        texts = [item["text"] for item in shard_records]
        values = model.encode(
            texts,
            batch_size=batch_size,
            show_progress_bar=False,
            convert_to_numpy=True,
            normalize_embeddings=False,
        )
        vectors = _postprocess(cfg, np.asarray(values, dtype=np.float32))
        _validate_vectors(cfg, vectors, len(texts))
        buffer = io.BytesIO()
        np.savez_compressed(
            buffer,
            text_hashes=np.asarray(
                [item["text_hash"].encode("ascii") for item in shard_records],
                dtype="S64",
            ),
            vectors=vectors,
        )
        vector_bytes = buffer.getvalue()
        _atomic_bytes(vector_path, vector_bytes)
        shard_core = {
            "schema_version": V2_CLOUD_EMBEDDING_SCHEMA,
            "job_id": payload["job_id"],
            "shard_index": shard_index,
            "start_row": start,
            "end_row": end,
            "row_count": len(shard_records),
            "text_hashes": [item["text_hash"] for item in shard_records],
            "vector_file": vector_name,
            "vector_file_sha256": _hash_bytes(vector_bytes),
        }
        shard_core["shard_manifest_hash"] = _hash_json(shard_core)
        _atomic_json(manifest_path, shard_core)
        shard_manifests.append(shard_core)
        encoded_rows += len(shard_records)
    shard_manifests.sort(key=lambda item: int(item["shard_index"]))
    text_hashes = [digest for item in shard_manifests for digest in item["text_hashes"]]
    runtime = {
        "hostname": platform.node(),
        "python": platform.python_version(),
        "python_executable": sys.executable,
        "torch": str(torch.__version__),
        "cuda": str(torch.version.cuda),
        "sentence_transformers": _package_version("sentence-transformers"),
        "transformers": _package_version("transformers"),
        "numpy": str(np.__version__),
        "physical_gpu_index": physical_gpu_index,
        "cuda_visible_devices": visible,
        "gpu_name": str(torch.cuda.get_device_name(0)),
        "model_load_seconds": load_seconds,
        "encode_seconds": time.perf_counter() - encode_started,
        "max_cuda_memory_allocated_bytes": int(torch.cuda.max_memory_allocated()),
        "max_cuda_memory_reserved_bytes": int(torch.cuda.max_memory_reserved()),
        "repeat_max_abs_delta": repeat_delta,
        "canary_count": canary_count,
        "canary_file": "cross_device_canary.npz",
        "canary_file_sha256": _hash_bytes(canary_bytes),
        "resumed_shards": resumed,
        "newly_encoded_rows": encoded_rows,
    }
    manifest = {
        "schema_version": V2_CLOUD_EMBEDDING_SCHEMA,
        "config_hash": cfg.config_hash,
        "dataset_hash": payload["dataset_hash"],
        "migration_manifest_hash": payload["migration_manifest_hash"],
        "job_id": payload["job_id"],
        "input_payload_hash": payload["input_payload_hash"],
        "input_count": len(records),
        "backend": "aliyuncs_rtx5000",
        "model": str(embedding["model"]),
        "revision": str(embedding["revision"]),
        "output_dimension": int(embedding["output_dimension"]),
        "dtype": "float32",
        "normalization": "explicit_float32_l2",
        "text_hash_sequence_hash": _hash_json(text_hashes),
        "shards": shard_manifests,
        "runtime": runtime,
        "completed_at": _now(),
    }
    manifest["result_hash"] = _hash_json(manifest)
    _atomic_json(root / "manifest.json", manifest)
    return manifest


def _package_version(name: str) -> str:
    from importlib.metadata import version

    return version(name)


def run_remote_launcher(
    cfg: V2ProjectConfig,
    *,
    input_path: str | Path,
    result_root: str | Path,
    model_cache: str | Path,
) -> dict[str, Any]:
    """探测空闲卡后启动一个隔离 worker；launcher 自身不加载模型。"""

    cfg.require_hash(cfg.config_hash)
    snapshots = probe_remote_gpus(cfg)
    selected = select_remote_gpu(cfg, snapshots)
    env = os.environ.copy()
    env.update(
        {
            "CUDA_VISIBLE_DEVICES": str(selected.index),
            "OMP_NUM_THREADS": str(cfg.get("models.embedding.remote_fallback.worker_threads")),
            "MKL_NUM_THREADS": str(cfg.get("models.embedding.remote_fallback.worker_threads")),
            "TOKENIZERS_PARALLELISM": "false",
            "PYTHONHASHSEED": str(cfg.get("initializer.master_seed")),
        }
    )
    command = [
        sys.executable,
        "-m",
        MODULE_NAME,
        "worker",
        "--config",
        str(cfg.source_path),
        "--input",
        str(Path(input_path)),
        "--result-root",
        str(Path(result_root)),
        "--model-cache",
        str(Path(model_cache)),
        "--physical-gpu-index",
        str(selected.index),
    ]
    completed = subprocess.run(
        command,
        check=False,
        env=env,
        text=True,
    )
    if completed.returncode != 0:
        raise V2CloudEmbeddingError(f"远端 embedding worker exit={completed.returncode}")
    manifest = _read_json(Path(result_root) / "manifest.json")
    allocation = {
        "schema_version": "teacher_embedding_gpu_allocation.v2",
        "config_hash": cfg.config_hash,
        "selected_gpu": asdict(selected),
        "all_gpus": [asdict(item) for item in snapshots],
        "process_count": 1,
        "selection_strategy": cfg.get("models.embedding.remote_fallback.selected_gpu_strategy"),
        "result_hash": manifest.get("result_hash"),
    }
    allocation["allocation_hash"] = _hash_json(allocation)
    _atomic_json(Path(result_root) / "gpu_allocation.json", allocation)
    return manifest


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="v2 RTX5000 teacher embedding")
    subparsers = parser.add_subparsers(dest="command", required=True)
    for name in ("run", "worker"):
        child = subparsers.add_parser(name)
        child.add_argument("--config", required=True)
        child.add_argument("--experiment")
        child.add_argument("--input", required=True)
        child.add_argument("--result-root", required=True)
        child.add_argument("--model-cache", required=True)
        if name == "worker":
            child.add_argument("--physical-gpu-index", type=int, required=True)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    cfg = load_v2_config(args.config, experiment=args.experiment)
    if args.command == "worker":
        manifest = run_remote_worker(
            cfg,
            input_path=args.input,
            result_root=args.result_root,
            model_cache=args.model_cache,
            physical_gpu_index=args.physical_gpu_index,
        )
    else:
        manifest = run_remote_launcher(
            cfg,
            input_path=args.input,
            result_root=args.result_root,
            model_cache=args.model_cache,
        )
    print(_canonical_json(manifest))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
