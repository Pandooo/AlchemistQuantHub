"""v3 Qwen embedding provider：复用 RTX5000 teacher cache，缺失项本地确定性补算。"""

from __future__ import annotations

import hashlib
import io
import json
import os
import threading
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import numpy as np

from quant_core.data.adapter.cache_writer import CacheWriter
from quant_core.runtime import resolve_cache_dir

from .v3_config import V3ConfigBound, V3ProjectConfig


class V3EmbeddingError(RuntimeError):
    """模型身份、RTX5000 缓存、动态缓存或向量数值合同失败。"""


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _hash_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _hash_json(value: Any) -> str:
    return _hash_bytes(_canonical_json(value).encode("utf-8"))


def _hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _normalize_text(value: str) -> str:
    text = str(value).strip()
    if not text:
        raise V3EmbeddingError("embedding 文本不得为空")
    return text


def _text_hash(value: str) -> str:
    return _hash_bytes(_normalize_text(value).encode("utf-8"))


def _atomic_bytes(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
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


class V3HybridEmbeddingProvider(V3ConfigBound):
    """精确 cache hit 复用 5000Pro；动态 Alpha/Beta/组合文本走本地 MPS。"""

    def __init__(
        self,
        cfg: V3ProjectConfig,
        *,
        root: str | Path | None = None,
    ) -> None:
        super().__init__(cfg)
        embedding = cfg.get(cfg, "models.embedding")
        self.model_id = (
            f"{embedding['model']}@{embedding['revision']}"
            f"#dim={embedding['output_dimension']}"
            f"#max_tokens={embedding['max_sequence_tokens']}"
        )
        formal = embedding["formal_cache"]
        self._writer = CacheWriter(
            str(formal["user"]),
            str(formal["module"]),
            str(formal["name"]),
            root=root,
        )
        self._dynamic_root = (
            self._writer.root
            / "dynamic"
            / str(embedding["revision"])
            / f"dim_{int(embedding['output_dimension'])}"
        )
        self._v2_index: dict[str, tuple[Path, int, str]] | None = None
        self._v3_index: dict[str, tuple[Path, int, str]] | None = None
        self._v2_arrays: dict[Path, np.ndarray] = {}
        self._model: Any | None = None
        self._model_lock = threading.Lock()
        self._last_audit: dict[str, Any] = {}

    def encode(
        self,
        cfg: V3ProjectConfig,
        texts: Sequence[str],
    ) -> np.ndarray:
        self.require_config(cfg)
        values = tuple(_normalize_text(value) for value in texts)
        dimension = int(cfg.get(cfg, "models.embedding.output_dimension"))
        if not values:
            return np.empty((0, dimension), dtype=np.float32)
        index = self._build_v2_index(cfg)
        v3_index = self._build_v3_index(cfg)
        vectors: list[np.ndarray | None] = [None] * len(values)
        local_positions: dict[str, list[int]] = {}
        source_counts = {
            "rtx5000_v2": 0,
            "rtx5000_v3": 0,
            "dynamic_cache": 0,
            "local_mps": 0,
        }
        for position, text in enumerate(values):
            digest = _text_hash(text)
            source = index.get(digest)
            if source is not None:
                path, row, expected_file_hash = source
                matrix = self._load_v2_shard(
                    cfg,
                    path=path,
                    expected_file_hash=expected_file_hash,
                )
                vectors[position] = matrix[row]
                source_counts["rtx5000_v2"] += 1
                continue
            source = v3_index.get(digest)
            if source is not None:
                path, row, expected_file_hash = source
                matrix = self._load_v2_shard(
                    cfg,
                    path=path,
                    expected_file_hash=expected_file_hash,
                )
                vectors[position] = matrix[row]
                source_counts["rtx5000_v3"] += 1
                continue
            cached = self._dynamic_vector(cfg, digest)
            if cached is not None:
                vectors[position] = cached
                source_counts["dynamic_cache"] += 1
                continue
            local_positions.setdefault(digest, []).append(position)
        if local_positions:
            unique_hashes = sorted(local_positions)
            local_limit = int(
                cfg.get(cfg, "models.embedding.remote_fallback.batch_size")
            )
            if len(unique_hashes) > local_limit:
                raise V3EmbeddingError(
                    "REMOTE_GPU_REQUIRED: 单次缺失静态表示超过本地动态上限 "
                    f"{len(unique_hashes)} > {local_limit}"
                )
            text_by_hash = {_text_hash(value): value for value in values}
            generated = self._encode_local(
                cfg,
                [text_by_hash[digest] for digest in unique_hashes],
            )
            for row, digest in enumerate(unique_hashes):
                vector = generated[row]
                self._save_dynamic_vector(cfg, digest, vector)
                for position in local_positions[digest]:
                    vectors[position] = vector
                    source_counts["local_mps"] += 1
        if any(value is None for value in vectors):
            raise V3EmbeddingError("embedding 路由后仍有缺失向量")
        result = np.asarray(vectors, dtype=np.float32)
        self._validate_vectors(cfg, result, expected_rows=len(values))
        self._last_audit = {
            "schema_version": "v3_embedding_encode_audit.v1",
            "model_id": self.model_id,
            "input_count": len(values),
            "unique_content_hash_count": len({_text_hash(value) for value in values}),
            "source_counts": source_counts,
            "input_sequence_hash": _hash_json([_text_hash(value) for value in values]),
            "output_bytes_hash": _hash_bytes(result.tobytes(order="C")),
        }
        self._last_audit["audit_hash"] = _hash_json(self._last_audit)
        return result

    def last_audit(self, cfg: V3ProjectConfig) -> dict[str, Any]:
        self.require_config(cfg)
        return dict(self._last_audit)

    def compatibility_report(self, cfg: V3ProjectConfig) -> dict[str, Any]:
        self.require_config(cfg)
        index = self._build_v2_index(cfg)
        manifest = self._compatible_manifest(cfg)
        core = {
            "schema_version": "v3_embedding_compatibility.v1",
            "status": "PASS",
            "model_id": self.model_id,
            "source_backend": manifest["backend"],
            "source_result_hash": manifest["result_hash"],
            "source_input_count": manifest["input_count"],
            "indexed_content_hash_count": len(index),
            "normalization": manifest["normalization"],
            "dataset_hash": manifest["dataset_hash"],
            "teacher_migration_manifest_hash": manifest[
                "migration_manifest_hash"
            ],
        }
        return {**core, "report_hash": _hash_json(core)}

    def _build_v2_index(
        self,
        cfg: V3ProjectConfig,
    ) -> dict[str, tuple[Path, int, str]]:
        self.require_config(cfg)
        if self._v2_index is not None:
            return self._v2_index
        manifest = self._compatible_manifest(cfg)
        manifest_path = Path(str(manifest["_manifest_path"]))
        locations: dict[str, tuple[Path, int, str]] = {}
        observed = []
        for shard in manifest["shards"]:
            if not isinstance(shard, Mapping):
                raise V3EmbeddingError("RTX5000 shard manifest 非对象")
            unsigned = dict(shard)
            shard_hash = unsigned.pop("shard_manifest_hash", None)
            if shard_hash != _hash_json(unsigned):
                raise V3EmbeddingError("RTX5000 shard manifest hash 失败")
            hashes = list(map(str, shard.get("text_hashes") or ()))
            if len(hashes) != int(shard["row_count"]):
                raise V3EmbeddingError("RTX5000 shard text hash 数漂移")
            path = manifest_path.parent / str(shard["vector_file"])
            expected_file_hash = str(shard["vector_file_sha256"])
            for row, digest in enumerate(hashes):
                if len(digest) != 64:
                    raise V3EmbeddingError("RTX5000 content hash 非 SHA256")
                location = (path, row, expected_file_hash)
                previous = locations.setdefault(digest, location)
                if previous != location:
                    raise V3EmbeddingError("RTX5000 content hash 重复冲突")
            observed.extend(hashes)
        if len(observed) != int(manifest["input_count"]):
            raise V3EmbeddingError("RTX5000 manifest input_count 不闭合")
        if _hash_json(observed) != manifest["text_hash_sequence_hash"]:
            raise V3EmbeddingError("RTX5000 text hash sequence 漂移")
        self._v2_index = locations
        return locations

    def _build_v3_index(
        self,
        cfg: V3ProjectConfig,
    ) -> dict[str, tuple[Path, int, str]]:
        """只接受已由 importer 完整校验并写入 receipt 的不可变 shard。"""

        self.require_config(cfg)
        if self._v3_index is not None:
            return self._v3_index
        locations: dict[str, tuple[Path, int, str]] = {}
        receipts = sorted(
            (self._writer.root / "remote_requests").glob(
                "*/import_receipt.json"
            )
        )
        for receipt_path in receipts:
            receipt = self._read_json(receipt_path)
            unsigned_receipt = dict(receipt)
            receipt_hash = unsigned_receipt.pop("receipt_hash", None)
            if receipt_hash != _hash_json(unsigned_receipt):
                raise V3EmbeddingError("v3 remote import receipt hash 失败")
            if (
                receipt.get("schema_version")
                != "v3_remote_embedding_import.v2"
                or receipt.get("status") != "PASS"
                or receipt.get("config_hash") != cfg.config_hash
            ):
                raise V3EmbeddingError("v3 remote import receipt 身份漂移")
            relative = Path(str(receipt.get("result_manifest_relative_path") or ""))
            if relative.is_absolute() or ".." in relative.parts:
                raise V3EmbeddingError("v3 remote result manifest 相对路径非法")
            manifest_path = (self._writer.root / relative).resolve()
            try:
                manifest_path.relative_to(self._writer.root.resolve())
            except ValueError as exc:
                raise V3EmbeddingError("v3 remote result manifest 越界") from exc
            manifest = self._read_json(manifest_path)
            unsigned_manifest = dict(manifest)
            result_hash = unsigned_manifest.pop("result_hash", None)
            if (
                result_hash != _hash_json(unsigned_manifest)
                or result_hash != receipt.get("remote_result_hash")
                or manifest.get("job_id") != receipt.get("job_id")
                or manifest.get("source_cross_device_canary_hash")
                != receipt.get("source_cross_device_canary_hash")
                or manifest.get("status") != "PASS"
                or manifest.get("v3_config_hash") != cfg.config_hash
                or manifest.get("model")
                != cfg.get(cfg, "models.embedding.model")
                or manifest.get("revision")
                != cfg.get(cfg, "models.embedding.revision")
                or int(manifest.get("output_dimension", -1))
                != int(cfg.get(cfg, "models.embedding.output_dimension"))
            ):
                raise V3EmbeddingError("v3 remote result manifest 身份漂移")
            observed: list[str] = []
            for expected_index, shard in enumerate(manifest.get("shards") or ()):
                if not isinstance(shard, Mapping):
                    raise V3EmbeddingError("v3 remote shard manifest 非对象")
                unsigned_shard = dict(shard)
                shard_hash = unsigned_shard.pop("shard_manifest_hash", None)
                if (
                    shard_hash != _hash_json(unsigned_shard)
                    or int(shard.get("shard_index", -1)) != expected_index
                    or shard.get("job_id") != manifest.get("job_id")
                ):
                    raise V3EmbeddingError("v3 remote shard manifest 身份漂移")
                hashes = list(map(str, shard.get("text_hashes") or ()))
                if len(hashes) != int(shard.get("row_count", -1)):
                    raise V3EmbeddingError("v3 remote shard 行数不闭合")
                vector_path = (
                    manifest_path.parent / str(shard["vector_file"])
                ).resolve()
                try:
                    vector_path.relative_to(manifest_path.parent.resolve())
                except ValueError as exc:
                    raise V3EmbeddingError(
                        "v3 remote vector shard 路径越界"
                    ) from exc
                expected_file_hash = str(shard["vector_file_sha256"])
                if (
                    not vector_path.is_file()
                    or _hash_file(vector_path) != expected_file_hash
                ):
                    raise V3EmbeddingError("v3 remote vector shard hash 失败")
                for row, digest in enumerate(hashes):
                    if not re_full_sha256(digest):
                        raise V3EmbeddingError("v3 remote content hash 非 SHA256")
                    location = (vector_path, row, expected_file_hash)
                    previous = locations.setdefault(digest, location)
                    if previous != location:
                        raise V3EmbeddingError("v3 remote content hash 重复冲突")
                observed.extend(hashes)
            if (
                len(observed) != int(manifest.get("input_count", -1))
                or len(observed) != int(receipt.get("input_count", -1))
                or len(observed) != int(receipt.get("registered_static_count", -1))
                or _hash_json(observed) != manifest.get("text_hash_sequence_hash")
                or _hash_json(observed) != receipt.get("text_hash_sequence_hash")
            ):
                raise V3EmbeddingError("v3 remote static index 不闭合")
        self._v3_index = locations
        return locations

    def _compatible_manifest(self, cfg: V3ProjectConfig) -> dict[str, Any]:
        self.require_config(cfg)
        embedding = cfg.get(cfg, "models.embedding")
        source = embedding["compatible_v2_cache"]
        root = resolve_cache_dir(
            str(source["user"]),
            str(source["module"]),
            str(source["name"]),
        )
        base = (
            root
            / str(source["expected_source_config_hash"])
            / str(source["expected_dataset_hash"])
            / str(source["expected_teacher_migration_manifest_hash"])
        )
        candidates = []
        for path in sorted(base.glob("jobs/*/result/manifest.json")):
            value = self._read_json(path)
            if value.get("result_hash") == source["expected_result_hash"]:
                candidates.append((path, value))
        if len(candidates) != 1:
            raise V3EmbeddingError(
                f"RTX5000 compatible result 应唯一，实际 {len(candidates)}"
            )
        path, manifest = candidates[0]
        unsigned = dict(manifest)
        result_hash = unsigned.pop("result_hash", None)
        if result_hash != _hash_json(unsigned):
            raise V3EmbeddingError("RTX5000 result_hash 校验失败")
        expected = {
            "schema_version": "teacher_embedding_cloud.v2",
            "config_hash": str(source["expected_source_config_hash"]),
            "dataset_hash": str(source["expected_dataset_hash"]),
            "migration_manifest_hash": str(
                source["expected_teacher_migration_manifest_hash"]
            ),
            "model": str(embedding["model"]),
            "revision": str(embedding["revision"]),
            "output_dimension": int(embedding["output_dimension"]),
            "dtype": str(embedding["dtype"]),
            "normalization": "explicit_float32_l2",
            "backend": str(source["expected_backend"]),
            "input_count": int(source["expected_input_count"]),
            "result_hash": str(source["expected_result_hash"]),
        }
        mismatches = {
            key: {"expected": value, "actual": manifest.get(key)}
            for key, value in expected.items()
            if manifest.get(key) != value
        }
        if mismatches:
            raise V3EmbeddingError(
                f"RTX5000 compatible manifest 身份漂移: {mismatches}"
            )
        return {**manifest, "_manifest_path": str(path)}

    def _load_v2_shard(
        self,
        cfg: V3ProjectConfig,
        *,
        path: Path,
        expected_file_hash: str,
    ) -> np.ndarray:
        self.require_config(cfg)
        cached = self._v2_arrays.get(path)
        if cached is not None:
            return cached
        if not path.is_file() or _hash_file(path) != expected_file_hash:
            raise V3EmbeddingError(f"RTX5000 vector shard hash 失败: {path}")
        try:
            with np.load(path, allow_pickle=False) as archive:
                matrix = np.asarray(archive["vectors"], dtype=np.float32)
        except (OSError, KeyError, ValueError) as exc:
            raise V3EmbeddingError(f"RTX5000 vector shard 非法: {path}") from exc
        self._validate_vectors(cfg, matrix, expected_rows=matrix.shape[0])
        self._v2_arrays[path] = matrix
        return matrix

    def _dynamic_path(self, cfg: V3ProjectConfig, digest: str) -> Path:
        self.require_config(cfg)
        if not re_full_sha256(digest):
            raise V3EmbeddingError("dynamic content hash 非 SHA256")
        return self._dynamic_root / digest[:2] / f"{digest}.npy"

    def _dynamic_vector(
        self,
        cfg: V3ProjectConfig,
        digest: str,
    ) -> np.ndarray | None:
        self.require_config(cfg)
        path = self._dynamic_path(cfg, digest)
        if not path.is_file():
            return None
        try:
            value = np.asarray(np.load(path, allow_pickle=False), dtype=np.float32)
        except (OSError, ValueError) as exc:
            raise V3EmbeddingError(f"dynamic vector 非法: {path}") from exc
        if value.ndim != 1:
            raise V3EmbeddingError("dynamic vector 必须是一维")
        self._validate_vectors(cfg, value[None, :], expected_rows=1)
        return value

    def _save_dynamic_vector(
        self,
        cfg: V3ProjectConfig,
        digest: str,
        vector: np.ndarray,
    ) -> None:
        self.require_config(cfg)
        path = self._dynamic_path(cfg, digest)
        value = np.asarray(vector, dtype=np.float32)
        self._validate_vectors(cfg, value[None, :], expected_rows=1)
        buffer = io.BytesIO()
        np.save(buffer, value, allow_pickle=False)
        content = buffer.getvalue()
        if path.is_file():
            existing = path.read_bytes()
            if existing != content:
                raise V3EmbeddingError("同 content hash dynamic vector bytes 漂移")
            return
        _atomic_bytes(path, content)

    def _encode_local(
        self,
        cfg: V3ProjectConfig,
        texts: Sequence[str],
    ) -> np.ndarray:
        self.require_config(cfg)
        with self._model_lock:
            model = self._local_model(cfg)
            try:
                raw = model.encode(
                    list(texts),
                    batch_size=int(cfg.get(cfg, "models.embedding.batch_size")),
                    show_progress_bar=False,
                    convert_to_numpy=True,
                    normalize_embeddings=False,
                )
            except Exception as exc:  # noqa: BLE001
                raise V3EmbeddingError("本地 Qwen embedding 执行失败") from exc
        matrix = np.asarray(raw, dtype=np.float32)
        if matrix.ndim != 2:
            raise V3EmbeddingError("本地 Qwen embedding 维度非法")
        norms = np.linalg.norm(matrix.astype(np.float64), axis=1)
        if np.any(~np.isfinite(norms)) or np.any(norms <= 0):
            raise V3EmbeddingError("本地 Qwen embedding 含非有限或零向量")
        matrix = np.asarray(matrix / norms[:, None], dtype=np.float32)
        self._validate_vectors(cfg, matrix, expected_rows=len(texts))
        return matrix

    def _local_model(self, cfg: V3ProjectConfig) -> Any:
        self.require_config(cfg)
        if self._model is not None:
            return self._model
        embedding = cfg.get(cfg, "models.embedding")
        cache = embedding["local_model_cache"]
        root = resolve_cache_dir(
            str(cache["user"]),
            str(cache["module"]),
            str(cache["name"]),
        )
        repository = str(embedding["model"]).replace("/", "--")
        snapshot = (
            root
            / f"models--{repository}"
            / "snapshots"
            / str(embedding["revision"])
        )
        if not snapshot.is_dir() or not (snapshot / "model.safetensors").exists():
            raise V3EmbeddingError(f"本地 Qwen revision 不完整: {snapshot}")
        preferred = cfg.get(cfg, "models.embedding.preferred_execution")
        if preferred["backend"] != "local_mps" or preferred["device"] != "mps":
            raise V3EmbeddingError("v3 baseline embedding 本地后端必须为 MPS")
        try:
            import torch
            from sentence_transformers import SentenceTransformer
        except ImportError as exc:
            raise V3EmbeddingError("缺 torch 或 sentence-transformers") from exc
        if not torch.backends.mps.is_available():
            raise V3EmbeddingError("MPS 不可用，禁止静默退回 CPU")
        try:
            model = SentenceTransformer(str(snapshot), device="mps")
        except Exception as exc:  # noqa: BLE001
            raise V3EmbeddingError("加载本地 Qwen revision 失败") from exc
        model.max_seq_length = int(embedding["max_sequence_tokens"])
        self._model = model
        return model

    def _validate_vectors(
        self,
        cfg: V3ProjectConfig,
        value: np.ndarray,
        *,
        expected_rows: int,
    ) -> None:
        self.require_config(cfg)
        expected_dimension = int(
            cfg.get(cfg, "models.embedding.output_dimension")
        )
        if value.shape != (expected_rows, expected_dimension):
            raise V3EmbeddingError(
                f"embedding shape 漂移: {value.shape} != "
                f"({expected_rows}, {expected_dimension})"
            )
        if value.dtype != np.float32 or not np.isfinite(value).all():
            raise V3EmbeddingError("embedding 必须为 finite float32")
        norms = np.linalg.norm(value.astype(np.float64), axis=1)
        if not np.allclose(norms, 1.0, rtol=2e-4, atol=2e-4):
            raise V3EmbeddingError("embedding 未满足显式 L2 normalization")

    def _read_json(self, path: Path) -> dict[str, Any]:
        if not path.is_file():
            raise V3EmbeddingError(f"JSON 不存在: {path}")
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise V3EmbeddingError(f"JSON 非法: {path}") from exc
        if not isinstance(value, dict):
            raise V3EmbeddingError(f"JSON 顶层不是对象: {path}")
        return value


def re_full_sha256(value: str) -> bool:
    return len(value) == 64 and all(char in "0123456789abcdef" for char in value)
