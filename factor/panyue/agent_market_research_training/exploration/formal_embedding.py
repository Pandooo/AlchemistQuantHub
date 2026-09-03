"""v1.5 正式 embedding 批任务：本地建单、RTX 5000 编码、本地只读消费。"""

from __future__ import annotations

import argparse
import gzip
import io
import json
import os
import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from typing import Any

import numpy as np

from quant_core.data.adapter.cache_writer import CacheWriter

from .config import ConfigBound, ProjectConfig, load_project_config
from .embedding import EmbeddingModelSpec, SentenceTransformerEmbedder

FORMAL_EMBEDDING_SCHEMA = "formal_embedding_batch.v1.5"
FORMAL_EMBEDDING_CACHE_NAME = "market_research_training_v1_6_formal_embeddings"


class FormalEmbeddingError(RuntimeError):
    """正式向量批任务的身份、文件或 GPU 合同失败。"""


class FormalEmbeddingPending(FormalEmbeddingError):  # noqa: N818
    """所需文本尚未在 RTX 5000 生成。"""

    def __init__(self, missing_hashes: Sequence[str]) -> None:
        self.missing_hashes = tuple(missing_hashes)
        super().__init__(
            f"缺 {len(self.missing_hashes)} 个正式 RTX 5000 embedding"
        )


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


def normalize_embedding_text(value: str) -> str:
    text = str(value).strip()
    if not text:
        raise FormalEmbeddingError("正式 embedding 文本不得为空")
    return text


def embedding_text_hash(value: str) -> str:
    return _hash_bytes(normalize_embedding_text(value).encode("utf-8"))


def _atomic_bytes(path: Path, value: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(value)
    os.replace(tmp, path)


def _atomic_json(path: Path, value: Mapping[str, Any]) -> None:
    _atomic_bytes(
        path,
        (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode(
            "utf-8"
        ),
    )


def _gzip_json(value: Mapping[str, Any]) -> bytes:
    buffer = io.BytesIO()
    with gzip.GzipFile(fileobj=buffer, mode="wb", mtime=0, filename="") as stream:
        stream.write(_canonical_json(value).encode("utf-8"))
    return buffer.getvalue()


def _read_gzip_json(path: Path) -> Mapping[str, Any]:
    try:
        with gzip.open(path, "rt", encoding="utf-8") as stream:
            value = json.load(stream)
    except (OSError, json.JSONDecodeError) as exc:
        raise FormalEmbeddingError(f"embedding input 非法: {path}") from exc
    if not isinstance(value, Mapping):
        raise FormalEmbeddingError("embedding input 顶层必须是对象")
    return value


@dataclass(frozen=True)
class EmbeddingBatchJob:
    job_id: str
    job_label: str
    job_root: Path
    input_path: Path
    result_root: Path
    input_count: int
    reused_count: int
    input_payload_hash: str


class FormalEmbeddingStore(ConfigBound):
    """按文本 SHA256 查询已回收批结果；不允许本机正式 fallback。"""

    def __init__(
        self,
        cfg: ProjectConfig,
        *,
        dataset_hash: str,
        root: str | Path | None = None,
    ) -> None:
        super().__init__(cfg)
        if len(dataset_hash) != 64:
            raise FormalEmbeddingError("dataset_hash 必须是 SHA256")
        self.dataset_hash = dataset_hash
        self.writer = CacheWriter(
            "panyue",
            "agent",
            FORMAL_EMBEDDING_CACHE_NAME,
            root=root,
        )
        self.root = self.writer.root / cfg.config_hash / dataset_hash
        self.root.mkdir(parents=True, exist_ok=True)
        self.spec = EmbeddingModelSpec.from_config(cfg)
        self._experiment = cfg.experiment
        self._runtime_control_base_hash = cfg.runtime_control_base_hash
        self._migration = cfg.get(
            "runtime.provider_circuit_breaker.migration"
        )
        self._locations: dict[str, tuple[Path, int]] | None = None
        self._arrays: dict[Path, np.ndarray] = {}

    @property
    def model_id(self) -> str:
        return self.spec.model_id

    def create_job(
        self,
        cfg: ProjectConfig,
        *,
        job_label: str,
        texts: Sequence[str],
    ) -> EmbeddingBatchJob:
        self.require_config(cfg)
        if not job_label.strip():
            raise FormalEmbeddingError("job_label 不得为空")
        by_hash: dict[str, str] = {}
        for raw in texts:
            text = normalize_embedding_text(raw)
            digest = embedding_text_hash(text)
            previous = by_hash.setdefault(digest, text)
            if previous != text:
                raise FormalEmbeddingError("SHA256 碰撞")
        available = set(self._index())
        missing = sorted(set(by_hash) - available)
        requested = sorted(by_hash)
        records = [
            {"text_hash": digest, "text": by_hash[digest]}
            for digest in missing
        ]
        identity = {
            "schema_version": FORMAL_EMBEDDING_SCHEMA,
            "config_hash": cfg.config_hash,
            "dataset_hash": self.dataset_hash,
            "model": self.spec.model,
            "revision": self.spec.revision,
            "model_id": self.spec.model_id,
            "job_label": job_label,
            "requested_text_hashes": requested,
            "text_hashes": missing,
        }
        job_id = _hash_json(identity)
        payload = {
            **identity,
            "job_id": job_id,
            "texts": records,
            "input_count": len(records),
            "reused_count": len(by_hash) - len(records),
        }
        payload_hash = _hash_json(payload)
        payload["input_payload_hash"] = payload_hash
        job_root = self.root / "jobs" / job_id
        input_path = job_root / "input.json.gz"
        encoded = _gzip_json(payload)
        if input_path.is_file() and input_path.read_bytes() != encoded:
            raise FormalEmbeddingError("同 job_id 的 input bytes 漂移")
        if not input_path.is_file():
            _atomic_bytes(input_path, encoded)
        _atomic_json(
            job_root / "local_job.json",
            {
                "schema_version": FORMAL_EMBEDDING_SCHEMA,
                "job_id": job_id,
                "job_label": job_label,
                "input_path": str(input_path),
                "input_file_sha256": _hash_bytes(encoded),
                "input_payload_hash": payload_hash,
                "input_count": len(records),
                "reused_count": len(by_hash) - len(records),
                "formal_backend": cfg.get(
                    "models.embedding.formal_execution.backend"
                ),
            },
        )
        return EmbeddingBatchJob(
            job_id=job_id,
            job_label=job_label,
            job_root=job_root,
            input_path=input_path,
            result_root=job_root / "result",
            input_count=len(records),
            reused_count=len(by_hash) - len(records),
            input_payload_hash=payload_hash,
        )

    def validate_result(
        self,
        cfg: ProjectConfig,
        *,
        job: EmbeddingBatchJob | None = None,
        result_root: str | Path | None = None,
    ) -> Mapping[str, Any]:
        self.require_config(cfg)
        root = Path(result_root) if result_root is not None else job.result_root
        manifest_path = root / "manifest.json"
        vectors_path = root / "vectors.npz"
        if not manifest_path.is_file() or not vectors_path.is_file():
            raise FormalEmbeddingPending((job.job_id if job else str(root),))
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise FormalEmbeddingError("formal embedding manifest 非法") from exc
        expected = {
            "schema_version": FORMAL_EMBEDDING_SCHEMA,
            "config_hash": cfg.config_hash,
            "dataset_hash": self.dataset_hash,
            "model": self.spec.model,
            "revision": self.spec.revision,
            "model_id": self.spec.model_id,
            "backend": "aliyuncs_rtx5000",
        }
        mismatches = {
            key: (value, manifest.get(key))
            for key, value in expected.items()
            if manifest.get(key) != value
        }
        if mismatches:
            raise FormalEmbeddingError(f"formal embedding manifest 身份漂移: {mismatches}")
        if manifest.get("vector_file_sha256") != _hash_bytes(vectors_path.read_bytes()):
            raise FormalEmbeddingError("formal embedding vectors 文件哈希不一致")
        hashes, vectors = _load_vectors(vectors_path)
        if len(hashes) != int(manifest.get("input_count", -1)):
            raise FormalEmbeddingError("formal embedding 行数与 manifest 不一致")
        if vectors.shape != (len(hashes), self.spec.output_dimension):
            raise FormalEmbeddingError("formal embedding shape 不一致")
        if len(set(hashes)) != len(hashes):
            raise FormalEmbeddingError("formal embedding text_hash 重复")
        if not np.isfinite(vectors).all():
            raise FormalEmbeddingError("formal embedding 含非有限值")
        norms = np.linalg.norm(vectors, axis=1)
        if len(hashes) and not np.allclose(norms, 1.0, atol=1e-5, rtol=1e-5):
            raise FormalEmbeddingError("formal embedding 未归一化")
        self._locations = None
        self._arrays.clear()
        return manifest

    def missing_hashes(
        self,
        cfg: ProjectConfig,
        texts: Sequence[str],
    ) -> tuple[str, ...]:
        self.require_config(cfg)
        index = self._index()
        return tuple(
            sorted(
                {
                    embedding_text_hash(text)
                    for text in texts
                    if embedding_text_hash(text) not in index
                }
            )
        )

    def encode(
        self,
        cfg: ProjectConfig,
        texts: Sequence[str],
    ) -> np.ndarray:
        self.require_config(cfg)
        if not texts:
            return np.empty((0, self.spec.output_dimension), dtype=np.float32)
        hashes = [embedding_text_hash(text) for text in texts]
        index = self._index()
        missing = [digest for digest in hashes if digest not in index]
        if missing:
            raise FormalEmbeddingPending(sorted(set(missing)))
        rows: list[np.ndarray] = []
        for digest in hashes:
            path, row = index[digest]
            matrix = self._arrays.get(path)
            if matrix is None:
                _, matrix = _load_vectors(path)
                self._arrays[path] = matrix
            rows.append(matrix[row])
        return np.asarray(rows, dtype=np.float32)

    def _index(self) -> dict[str, tuple[Path, int]]:
        if self._locations is not None:
            return self._locations
        locations: dict[str, tuple[Path, int]] = {}
        self._index_verified_source_vectors(locations)
        for manifest_path in sorted(self.root.glob("jobs/*/result/manifest.json")):
            vectors_path = manifest_path.parent / "vectors.npz"
            if not vectors_path.is_file():
                continue
            try:
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                continue
            if (
                manifest.get("schema_version") != FORMAL_EMBEDDING_SCHEMA
                or manifest.get("config_hash") != self.config_hash
                or manifest.get("dataset_hash") != self.dataset_hash
                or manifest.get("model_id") != self.spec.model_id
                or manifest.get("backend") != "aliyuncs_rtx5000"
                or manifest.get("vector_file_sha256")
                != _hash_bytes(vectors_path.read_bytes())
            ):
                continue
            hashes, vectors = _load_vectors(vectors_path)
            if vectors.shape != (len(hashes), self.spec.output_dimension):
                continue
            for row, digest in enumerate(hashes):
                previous = locations.setdefault(digest, (vectors_path, row))
                if previous != (vectors_path, row):
                    old = self._arrays.get(previous[0])
                    if old is None:
                        _, old = _load_vectors(previous[0])
                    if not np.array_equal(old[previous[1]], vectors[row]):
                        raise FormalEmbeddingError(
                            f"同一文本哈希出现不同正式向量: {digest}"
                        )
        self._locations = locations
        return locations

    def _index_verified_source_vectors(
        self,
        locations: dict[str, tuple[Path, int]],
    ) -> None:
        """只读挂载 p2 正式向量；身份或字节任一漂移即拒绝迁移。"""

        migration = self._migration
        if not isinstance(migration, Mapping) or migration.get("enabled") is not True:
            return
        if migration.get("policy") != "verified_runtime_control_only":
            raise FormalEmbeddingError("正式向量迁移 policy 非法")
        if self._experiment != migration.get("source_experiment"):
            return
        source_config_hash = str(migration.get("source_config_hash") or "")
        source_dataset_hash = str(migration.get("source_dataset_hash") or "")
        source_job_id = str(migration.get("source_embedding_job_id") or "")
        if self._runtime_control_base_hash != source_config_hash:
            raise FormalEmbeddingError("p2 向量迁移的 runtime-control base hash 漂移")
        if self.dataset_hash != source_dataset_hash:
            return

        result_root = (
            self.writer.root
            / source_config_hash
            / source_dataset_hash
            / "jobs"
            / source_job_id
            / "result"
        )
        manifest_path = result_root / "manifest.json"
        vectors_path = result_root / "vectors.npz"
        if not manifest_path.is_file() or not vectors_path.is_file():
            raise FormalEmbeddingError("p2 正式向量来源不完整，禁止重算替代迁移")
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise FormalEmbeddingError("p2 正式向量 manifest 非法") from exc

        expected = {
            "schema_version": FORMAL_EMBEDDING_SCHEMA,
            "config_hash": source_config_hash,
            "dataset_hash": source_dataset_hash,
            "job_id": source_job_id,
            "input_count": int(migration.get("source_embedding_input_count", -1)),
            "model": self.spec.model,
            "revision": self.spec.revision,
            "model_id": self.spec.model_id,
            "backend": "aliyuncs_rtx5000",
            "output_dimension": self.spec.output_dimension,
            "result_hash": str(migration.get("source_embedding_result_hash") or ""),
            "vector_file_sha256": str(
                migration.get("source_embedding_vector_sha256") or ""
            ),
        }
        mismatches = {
            key: (value, manifest.get(key))
            for key, value in expected.items()
            if manifest.get(key) != value
        }
        if mismatches:
            raise FormalEmbeddingError(
                f"p2 正式向量 manifest 身份漂移: {mismatches}"
            )
        unsigned_manifest = dict(manifest)
        result_hash = unsigned_manifest.pop("result_hash", None)
        if result_hash != _hash_json(unsigned_manifest):
            raise FormalEmbeddingError("p2 正式向量 result_hash 校验失败")
        vector_bytes = vectors_path.read_bytes()
        if _hash_bytes(vector_bytes) != expected["vector_file_sha256"]:
            raise FormalEmbeddingError("p2 正式向量文件字节漂移")

        hashes, vectors = _load_vectors(vectors_path)
        expected_count = expected["input_count"]
        if len(hashes) != expected_count:
            raise FormalEmbeddingError("p2 正式向量行数漂移")
        if vectors.shape != (expected_count, self.spec.output_dimension):
            raise FormalEmbeddingError("p2 正式向量 shape 漂移")
        if len(set(hashes)) != len(hashes):
            raise FormalEmbeddingError("p2 正式向量 text_hash 重复")
        if not np.isfinite(vectors).all():
            raise FormalEmbeddingError("p2 正式向量含非有限值")
        norms = np.linalg.norm(vectors, axis=1)
        if len(hashes) and not np.allclose(norms, 1.0, atol=1e-5, rtol=1e-5):
            raise FormalEmbeddingError("p2 正式向量未归一化")

        for row, digest in enumerate(hashes):
            if len(digest) != 64:
                raise FormalEmbeddingError("p2 正式向量 text_hash 非 SHA256")
            locations[digest] = (vectors_path, row)

        lineage: dict[str, Any] = {
            "schema_version": "formal_embedding_external_index.v1",
            "policy": "verified_runtime_control_only",
            "target_config_hash": self.config_hash,
            "runtime_control_base_hash": self._runtime_control_base_hash,
            "dataset_hash": self.dataset_hash,
            "source_config_hash": source_config_hash,
            "source_job_id": source_job_id,
            "source_manifest_path": str(manifest_path.relative_to(self.writer.root)),
            "source_manifest_sha256": _hash_bytes(manifest_path.read_bytes()),
            "source_result_hash": result_hash,
            "source_vector_path": str(vectors_path.relative_to(self.writer.root)),
            "source_vector_sha256": _hash_bytes(vector_bytes),
            "source_input_count": len(hashes),
            "source_text_hash_sequence_hash": _hash_json(list(hashes)),
            "copied_vector_bytes": 0,
            "recomputed_vector_count": 0,
        }
        lineage["artifact_hash"] = _hash_json(lineage)
        _atomic_json(self.root / "migration" / "p2_embedding_reuse.json", lineage)


def _load_vectors(path: Path) -> tuple[tuple[str, ...], np.ndarray]:
    try:
        with np.load(path, allow_pickle=False) as archive:
            hashes = tuple(str(value) for value in archive["text_hashes"].tolist())
            vectors = np.asarray(archive["vectors"], dtype=np.float32)
    except (OSError, KeyError, ValueError) as exc:
        raise FormalEmbeddingError(f"formal embedding npz 非法: {path}") from exc
    return hashes, vectors


def _runtime_snapshot() -> Mapping[str, Any]:
    completed = subprocess.run(
        [
            "nvidia-smi",
            "--query-gpu=index,name,memory.total,memory.used,memory.free,driver_version",
            "--format=csv,noheader,nounits",
        ],
        text=True,
        capture_output=True,
        check=False,
        timeout=30,
    )
    if completed.returncode != 0:
        raise FormalEmbeddingError("RTX 5000 nvidia-smi 探针失败")
    rows = [line.strip() for line in completed.stdout.splitlines() if line.strip()]
    if not rows or not any("RTX PRO 5000" in row for row in rows):
        raise FormalEmbeddingError(f"正式 embedding 未运行在 RTX PRO 5000: {rows}")
    return {
        "hostname": os.uname().nodename,
        "cuda_visible_devices": os.getenv("CUDA_VISIBLE_DEVICES"),
        "gpus": rows,
    }


def run_worker(
    cfg: ProjectConfig,
    *,
    dataset_hash: str,
    input_path: str | Path,
    result_root: str | Path,
    model_cache: str | Path | None = None,
) -> Mapping[str, Any]:
    if cfg.get("models.embedding.formal_execution.backend") != "aliyuncs_rtx5000":
        raise FormalEmbeddingError("正式 embedding backend 必须是 aliyuncs_rtx5000")
    if cfg.get("models.embedding.formal_execution.worker_device") != "cuda":
        raise FormalEmbeddingError("正式 embedding worker_device 必须是 cuda")
    payload = _read_gzip_json(Path(input_path))
    spec = EmbeddingModelSpec.from_config(cfg, device="cuda:0")
    expected = {
        "schema_version": FORMAL_EMBEDDING_SCHEMA,
        "config_hash": cfg.config_hash,
        "dataset_hash": dataset_hash,
        "model": spec.model,
        "revision": spec.revision,
        "model_id": spec.model_id,
    }
    mismatches = {
        key: (value, payload.get(key))
        for key, value in expected.items()
        if payload.get(key) != value
    }
    if mismatches:
        raise FormalEmbeddingError(f"formal embedding input 身份漂移: {mismatches}")
    records = payload.get("texts")
    if not isinstance(records, list):
        raise FormalEmbeddingError("formal embedding texts 必须是数组")
    hashes: list[str] = []
    texts: list[str] = []
    for item in records:
        if not isinstance(item, Mapping) or set(item) != {"text_hash", "text"}:
            raise FormalEmbeddingError("formal embedding text record 字段非法")
        text = normalize_embedding_text(str(item["text"]))
        digest = embedding_text_hash(text)
        if digest != item["text_hash"]:
            raise FormalEmbeddingError("formal embedding text_hash 不一致")
        hashes.append(digest)
        texts.append(text)
    if hashes != sorted(hashes) or len(hashes) != len(set(hashes)):
        raise FormalEmbeddingError("formal embedding records 必须按 hash 唯一排序")
    if int(payload.get("input_count", -1)) != len(texts):
        raise FormalEmbeddingError("formal embedding input_count 不一致")
    runtime = _runtime_snapshot()
    embedder = SentenceTransformerEmbedder(
        cfg,
        spec=spec,
        cache_root=model_cache,
    )
    vectors = embedder.encode(cfg, texts)
    root = Path(result_root)
    root.mkdir(parents=True, exist_ok=True)
    buffer = io.BytesIO()
    np.savez_compressed(
        buffer,
        text_hashes=np.asarray(hashes, dtype=f"<U{max((len(v) for v in hashes), default=1)}"),
        vectors=vectors,
    )
    vector_bytes = buffer.getvalue()
    vector_path = root / "vectors.npz"
    _atomic_bytes(vector_path, vector_bytes)
    core = {
        "schema_version": FORMAL_EMBEDDING_SCHEMA,
        "config_hash": cfg.config_hash,
        "dataset_hash": dataset_hash,
        "job_id": payload.get("job_id"),
        "job_label": payload.get("job_label"),
        "input_payload_hash": payload.get("input_payload_hash"),
        "input_count": len(texts),
        "model": spec.model,
        "revision": spec.revision,
        "model_id": spec.model_id,
        "backend": "aliyuncs_rtx5000",
        "output_dimension": spec.output_dimension,
        "vector_file_sha256": _hash_bytes(vector_bytes),
        "runtime": {
            **runtime,
            "embedder": embedder.runtime_manifest,
        },
        "completed_at": datetime.now(UTC).isoformat(),
    }
    core["result_hash"] = _hash_json(core)
    _atomic_json(root / "manifest.json", core)
    embedder.close(cfg)
    return core


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="AQH v1.5 正式 RTX 5000 embedding 批任务")
    parser.add_argument("--config", required=True)
    parser.add_argument("--experiment", default="flash_baseline")
    subparsers = parser.add_subparsers(dest="command", required=True)
    worker = subparsers.add_parser("worker")
    worker.add_argument("--dataset-hash", required=True)
    worker.add_argument("--input", required=True)
    worker.add_argument("--result-root", required=True)
    worker.add_argument("--model-cache")
    return parser


def main() -> int:
    args = _parser().parse_args()
    cfg = load_project_config(args.config, experiment=args.experiment)
    if args.command == "worker":
        manifest = run_worker(
            cfg,
            dataset_hash=args.dataset_hash,
            input_path=args.input,
            result_root=args.result_root,
            model_cache=args.model_cache,
        )
        print(_canonical_json(manifest))
        return 0
    raise AssertionError(args.command)


if __name__ == "__main__":
    raise SystemExit(main())
