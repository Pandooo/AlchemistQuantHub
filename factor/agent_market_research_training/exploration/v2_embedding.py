"""Qwen3本地MPS embedding与容量门；不可控时只给远端GPU verdict。"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import numpy as np

from quant_core.runtime import resolve_cache_dir

from .v2_config import V2ConfigBound, V2ProjectConfig


class V2EmbeddingError(RuntimeError):
    """本地模型、向量、容量或稳定性合同失败。"""


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _hash_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _rss_mb() -> float:
    completed = subprocess.run(
        ["ps", "-o", "rss=", "-p", str(os.getpid())],
        check=True,
        capture_output=True,
        text=True,
    )
    return float(completed.stdout.strip()) / 1024.0


def _system_memory_mb() -> float:
    page_size = int(os.sysconf("SC_PAGE_SIZE"))
    physical_pages = int(os.sysconf("SC_PHYS_PAGES"))
    return page_size * physical_pages / (1024.0 * 1024.0)


@dataclass(frozen=True)
class V2EmbeddingCapacityReport:
    schema_version: str
    verdict: str
    model_id: str
    device: str
    fixture_count: int
    total_unique_text_count: int
    model_load_seconds: float
    fixture_encode_seconds: float
    texts_per_second: float
    estimated_total_minutes: float
    rss_before_mb: float
    rss_after_mb: float
    rss_delta_mb: float
    system_memory_percent_after: float
    mps_allocated_mb: float
    repeat_max_abs_delta: float
    output_dimension: int
    reasons: tuple[str, ...]
    fixture_hash: str
    report_hash: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class V2LocalEmbeddingEngine(V2ConfigBound):
    """单进程单模型；encode接口供loss与teacher cache共用。"""

    def __init__(self, cfg: V2ProjectConfig) -> None:
        super().__init__(cfg)
        self._model: Any | None = None
        self._model_load_seconds = 0.0
        self._memory_cache: dict[str, np.ndarray] = {}

    @property
    def model_id(self) -> str:
        raise AttributeError("model_id需要显式传入cfg，请调用model_identity(cfg)")

    def model_identity(self, cfg: V2ProjectConfig) -> str:
        self.require_config(cfg)
        embedding = cfg.get("models.embedding")
        return f"{embedding['model']}@{embedding['revision']}"

    def encode(
        self,
        cfg: V2ProjectConfig,
        texts: list[str] | tuple[str, ...],
    ) -> np.ndarray:
        self.require_config(cfg)
        normalized = tuple(str(text).strip() for text in texts)
        if any(not text for text in normalized):
            raise V2EmbeddingError("embedding文本不得为空")
        if not normalized:
            dimension = int(cfg.get("models.embedding.output_dimension"))
            return np.empty((0, dimension), dtype=np.float32)
        missing_texts: list[str] = []
        missing_hashes: list[str] = []
        for text in normalized:
            key = _hash_text(text)
            if key not in self._memory_cache:
                missing_texts.append(text)
                missing_hashes.append(key)
        if missing_texts:
            model = self._load_model(cfg)
            batch_size = int(cfg.get("models.embedding.batch_size"))
            vectors = model.encode(
                missing_texts,
                batch_size=batch_size,
                show_progress_bar=False,
                convert_to_numpy=True,
                normalize_embeddings=bool(
                    cfg.get("models.embedding.normalize_embeddings")
                ),
            )
            values = self._postprocess_vectors(
                cfg,
                np.asarray(vectors, dtype=np.float32),
            )
            self._validate_vectors(cfg, values, expected_rows=len(missing_texts))
            for key, vector in zip(missing_hashes, values, strict=True):
                self._memory_cache[key] = vector.copy()
        result = np.stack(
            [self._memory_cache[_hash_text(text)] for text in normalized],
            axis=0,
        ).astype(np.float32, copy=False)
        self._validate_vectors(cfg, result, expected_rows=len(normalized))
        return result

    def capacity_gate(
        self,
        cfg: V2ProjectConfig,
        fixture_texts: list[str] | tuple[str, ...],
        *,
        total_unique_text_count: int,
    ) -> V2EmbeddingCapacityReport:
        self.require_config(cfg)
        expected_fixture = int(
            cfg.get("models.embedding.capacity_gate.fixture_text_count")
        )
        fixture = tuple(str(text).strip() for text in fixture_texts)
        if len(fixture) != expected_fixture or any(not text for text in fixture):
            raise V2EmbeddingError(
                f"capacity fixture必须恰有{expected_fixture}条非空文本"
            )
        if total_unique_text_count < len(set(fixture)):
            raise V2EmbeddingError("total_unique_text_count小于fixture唯一文本数")
        rss_before = _rss_mb()
        load_start = time.perf_counter()
        self._load_model(cfg)
        model_load_seconds = time.perf_counter() - load_start
        warmup_count = int(
            cfg.get("models.embedding.capacity_gate.warmup_count")
        )
        self.encode(cfg, fixture[:warmup_count])
        encode_start = time.perf_counter()
        first = self._encode_uncached_for_repeat(cfg, fixture)
        fixture_seconds = time.perf_counter() - encode_start
        repeat = self._encode_uncached_for_repeat(cfg, fixture[:warmup_count])
        repeat_delta = float(
            np.max(np.abs(first[:warmup_count] - repeat))
        )
        rss_after = _rss_mb()
        total_memory = _system_memory_mb()
        memory_percent = 100.0 * rss_after / total_memory
        texts_per_second = len(fixture) / max(fixture_seconds, 1.0e-9)
        estimated_minutes = total_unique_text_count / texts_per_second / 60.0
        mps_allocated = 0.0
        try:
            import torch

            if hasattr(torch, "mps") and hasattr(
                torch.mps,
                "current_allocated_memory",
            ):
                mps_allocated = float(torch.mps.current_allocated_memory()) / (
                    1024.0 * 1024.0
                )
        except (ImportError, RuntimeError):
            mps_allocated = 0.0
        gate = cfg.get("models.embedding.capacity_gate")
        reasons: list[str] = []
        if estimated_minutes > float(gate["max_estimated_fold_wall_minutes"]):
            reasons.append(
                "estimated_wall_minutes_exceeded:"
                f"{estimated_minutes:.3f}>{gate['max_estimated_fold_wall_minutes']}"
            )
        if rss_after > float(gate["max_process_rss_mb"]):
            reasons.append(
                f"rss_mb_exceeded:{rss_after:.3f}>{gate['max_process_rss_mb']}"
            )
        if memory_percent > float(gate["max_system_memory_percent"]):
            reasons.append(
                "system_memory_percent_exceeded:"
                f"{memory_percent:.3f}>{gate['max_system_memory_percent']}"
            )
        if repeat_delta > float(gate["max_abs_repeat_delta"]):
            reasons.append(
                "repeat_delta_exceeded:"
                f"{repeat_delta:.8g}>{gate['max_abs_repeat_delta']}"
            )
        verdict = "LOCAL_ACCEPTED" if not reasons else "REMOTE_GPU_REQUIRED"
        fixture_hash = _hash_text(_canonical_json(fixture))
        payload = {
            "schema_version": str(gate["protocol_version"]),
            "verdict": verdict,
            "model_id": self.model_identity(cfg),
            "device": cfg.get(
                "models.embedding.preferred_execution.device"
            ),
            "fixture_count": len(fixture),
            "total_unique_text_count": total_unique_text_count,
            "model_load_seconds": model_load_seconds,
            "fixture_encode_seconds": fixture_seconds,
            "texts_per_second": texts_per_second,
            "estimated_total_minutes": estimated_minutes,
            "rss_before_mb": rss_before,
            "rss_after_mb": rss_after,
            "rss_delta_mb": rss_after - rss_before,
            "system_memory_percent_after": memory_percent,
            "mps_allocated_mb": mps_allocated,
            "repeat_max_abs_delta": repeat_delta,
            "output_dimension": int(first.shape[1]),
            "reasons": reasons,
            "fixture_hash": fixture_hash,
        }
        report_hash = _hash_text(_canonical_json(payload))
        return V2EmbeddingCapacityReport(
            schema_version=str(gate["protocol_version"]),
            verdict=verdict,
            model_id=self.model_identity(cfg),
            device=str(cfg.get("models.embedding.preferred_execution.device")),
            fixture_count=len(fixture),
            total_unique_text_count=total_unique_text_count,
            model_load_seconds=model_load_seconds,
            fixture_encode_seconds=fixture_seconds,
            texts_per_second=texts_per_second,
            estimated_total_minutes=estimated_minutes,
            rss_before_mb=rss_before,
            rss_after_mb=rss_after,
            rss_delta_mb=rss_after - rss_before,
            system_memory_percent_after=memory_percent,
            mps_allocated_mb=mps_allocated,
            repeat_max_abs_delta=repeat_delta,
            output_dimension=int(first.shape[1]),
            reasons=tuple(reasons),
            fixture_hash=fixture_hash,
            report_hash=report_hash,
        )

    def _load_model(self, cfg: V2ProjectConfig) -> Any:
        self.require_config(cfg)
        if self._model is not None:
            return self._model
        try:
            import torch
            from sentence_transformers import SentenceTransformer
        except ImportError as exc:
            raise V2EmbeddingError(
                "缺sentence-transformers/torch embedding依赖"
            ) from exc
        device = str(cfg.get("models.embedding.preferred_execution.device"))
        if device != "mps":
            raise V2EmbeddingError(f"本地正式设备必须为mps，实际{device!r}")
        if not torch.backends.mps.is_available():
            raise V2EmbeddingError("config要求MPS，但torch.backends.mps不可用")
        embedding = cfg.get("models.embedding")
        cache = embedding["local_model_cache"]
        cache_root = resolve_cache_dir(
            str(cache["user"]),
            str(cache["module"]),
            str(cache["name"]),
        )
        model_path = (
            cache_root
            / f"models--{str(embedding['model']).replace('/', '--')}"
            / "snapshots"
            / str(embedding["revision"])
        )
        if not model_path.is_dir():
            raise V2EmbeddingError(f"本地冻结embedding snapshot不存在: {model_path}")
        started = time.perf_counter()
        model = SentenceTransformer(
            str(model_path),
            device=device,
            trust_remote_code=False,
            local_files_only=True,
            truncate_dim=int(embedding["output_dimension"]),
        )
        model.max_seq_length = int(embedding["max_sequence_tokens"])
        model.eval()
        dimension_getter = getattr(
            model,
            "get_embedding_dimension",
            model.get_sentence_embedding_dimension,
        )
        dimension = int(dimension_getter())
        if dimension != int(embedding["output_dimension"]):
            raise V2EmbeddingError(
                "embedding维数漂移: "
                f"expected={embedding['output_dimension']}, actual={dimension}"
            )
        self._model = model
        self._model_load_seconds = time.perf_counter() - started
        return model

    def _encode_uncached_for_repeat(
        self,
        cfg: V2ProjectConfig,
        texts: tuple[str, ...],
    ) -> np.ndarray:
        self.require_config(cfg)
        model = self._load_model(cfg)
        values = model.encode(
            list(texts),
            batch_size=int(cfg.get("models.embedding.batch_size")),
            show_progress_bar=False,
            convert_to_numpy=True,
            normalize_embeddings=bool(
                cfg.get("models.embedding.normalize_embeddings")
            ),
        )
        result = self._postprocess_vectors(
            cfg,
            np.asarray(values, dtype=np.float32),
        )
        self._validate_vectors(cfg, result, expected_rows=len(texts))
        return result

    def _postprocess_vectors(
        self,
        cfg: V2ProjectConfig,
        values: np.ndarray,
    ) -> np.ndarray:
        self.require_config(cfg)
        result = np.asarray(values, dtype=np.float32)
        if not np.isfinite(result).all():
            raise V2EmbeddingError("embedding含NaN/Inf")
        if bool(cfg.get("models.embedding.normalize_embeddings")):
            norms = np.linalg.norm(result, axis=1, keepdims=True)
            if np.any(norms <= 0):
                raise V2EmbeddingError("embedding含零范数")
            result = result / norms
        return result.astype(np.float32, copy=False)

    def _validate_vectors(
        self,
        cfg: V2ProjectConfig,
        values: np.ndarray,
        *,
        expected_rows: int,
    ) -> None:
        self.require_config(cfg)
        expected_dimension = int(cfg.get("models.embedding.output_dimension"))
        if values.shape != (expected_rows, expected_dimension):
            raise V2EmbeddingError(
                f"向量shape应为{(expected_rows, expected_dimension)}，实际{values.shape}"
            )
        if not np.isfinite(values).all():
            raise V2EmbeddingError("embedding含NaN/Inf")
        norms = np.linalg.norm(values, axis=1)
        if np.any(norms <= 0):
            raise V2EmbeddingError("embedding含零范数")
        if bool(cfg.get("models.embedding.normalize_embeddings")) and not np.allclose(
            norms,
            1.0,
            atol=1.0e-4,
            rtol=1.0e-4,
        ):
            raise V2EmbeddingError("embedding未满足冻结L2归一")


def stratified_embedding_fixture(
    cfg: V2ProjectConfig,
    texts: list[str] | tuple[str, ...],
) -> tuple[str, ...]:
    """按文本长度分位稳定抽取容量fixture。"""

    cfg.require_hash(cfg.config_hash)
    unique = sorted(
        {str(text).strip() for text in texts if str(text).strip()},
        key=lambda value: (len(value), _hash_text(value)),
    )
    count = int(cfg.get("models.embedding.capacity_gate.fixture_text_count"))
    if len(unique) < count:
        raise V2EmbeddingError(f"唯一文本不足capacity fixture: {len(unique)}<{count}")
    if count == 1:
        return (unique[len(unique) // 2],)
    indexes = [
        round(index * (len(unique) - 1) / (count - 1))
        for index in range(count)
    ]
    fixture = tuple(unique[index] for index in indexes)
    if len(set(fixture)) != count:
        raise V2EmbeddingError("长度分层fixture出现重复")
    return fixture
