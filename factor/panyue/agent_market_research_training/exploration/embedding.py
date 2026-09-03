"""冻结 SentenceTransformer provider；正式向量在 RTX PRO 5000 生成。"""

from __future__ import annotations

import gc
import os
import platform
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from importlib.metadata import version
from pathlib import Path
from typing import Any

import numpy as np

from quant_core.runtime import resolve_cache_dir

from .config import ConfigBound, ProjectConfig


class EmbeddingError(RuntimeError):
    """模型身份、运行环境或向量输出违反冻结合同。"""


@dataclass(frozen=True)
class EmbeddingModelSpec:
    model: str
    revision: str
    backend: str
    device: str
    output_dimension: int
    max_sequence_tokens: int
    batch_size: int
    normalize_embeddings: bool

    @property
    def model_id(self) -> str:
        return (
            f"{self.model}@{self.revision}"
            f"#dim={self.output_dimension}"
            f"#max_tokens={self.max_sequence_tokens}"
        )

    @classmethod
    def from_config(
        cls,
        cfg: ProjectConfig,
        *,
        model: str | None = None,
        revision: str | None = None,
        device: str | None = None,
    ) -> EmbeddingModelSpec:
        selected_model = model or cfg.get("models.embedding.model")
        selected_revision = revision or cfg.get("models.embedding.revision")
        if not selected_model or not selected_revision:
            raise EmbeddingError("embedding model/revision 尚未冻结")
        return cls(
            model=str(selected_model),
            revision=str(selected_revision),
            backend=str(cfg.get("models.embedding.backend")),
            device=str(device or cfg.get("models.embedding.device")),
            output_dimension=int(
                cfg.get("models.embedding.output_dimension")
            ),
            max_sequence_tokens=int(
                cfg.get("models.embedding.max_sequence_tokens")
            ),
            batch_size=int(cfg.get("models.embedding.batch_size")),
            normalize_embeddings=bool(
                cfg.get("models.embedding.normalize_embeddings")
            ),
        )


class SentenceTransformerEmbedder(ConfigBound):
    """只加载精确 revision；正式 encode 与候选选型共享同一实现。"""

    def __init__(
        self,
        cfg: ProjectConfig,
        *,
        spec: EmbeddingModelSpec | None = None,
        cache_root: str | Path | None = None,
    ) -> None:
        super().__init__(cfg)
        self.spec = spec or EmbeddingModelSpec.from_config(cfg)
        self.cache_root = (
            Path(cache_root)
            if cache_root is not None
            else resolve_cache_dir(
                "panyue",
                "agent",
                "market_research_training_embedding_models",
            )
        )
        self.cache_root.mkdir(parents=True, exist_ok=True)
        self._model: Any | None = None

    @property
    def model_id(self) -> str:
        return self.spec.model_id

    @property
    def runtime_manifest(self) -> dict[str, Any]:
        manifest = {
            "model": self.spec.model,
            "revision": self.spec.revision,
            "model_id": self.spec.model_id,
            "backend": self.spec.backend,
            "device": self.spec.device,
            "output_dimension": self.spec.output_dimension,
            "max_sequence_tokens": self.spec.max_sequence_tokens,
            "batch_size": self.spec.batch_size,
            "normalize_embeddings": self.spec.normalize_embeddings,
            "sentence_transformers_version": version(
                "sentence-transformers"
            ),
            "transformers_version": version("transformers"),
            "torch_version": version("torch"),
            "python_version": platform.python_version(),
            "python_executable": sys.executable,
            "cuda_visible_devices": os.getenv("CUDA_VISIBLE_DEVICES"),
        }
        try:
            import torch
        except ImportError:
            return manifest
        manifest["torch_cuda_version"] = torch.version.cuda
        manifest["cuda_available"] = bool(torch.cuda.is_available())
        if self.spec.device.startswith("cuda") and torch.cuda.is_available():
            device = torch.device(self.spec.device)
            properties = torch.cuda.get_device_properties(device)
            manifest.update(
                {
                    "cuda_device_name": properties.name,
                    "cuda_device_capability": list(
                        torch.cuda.get_device_capability(device)
                    ),
                    "cuda_device_total_memory": int(
                        properties.total_memory
                    ),
                }
            )
        return manifest

    def encode(
        self,
        cfg: ProjectConfig,
        texts: Sequence[str],
    ) -> np.ndarray:
        self.require_config(cfg)
        if not texts:
            return np.empty(
                (0, self.spec.output_dimension),
                dtype=np.float32,
            )
        normalized = [str(text).strip() for text in texts]
        if any(not text for text in normalized):
            raise EmbeddingError("正式 embedding 输入不得为空")
        model = self._load_model(cfg)
        vectors = np.asarray(
            model.encode(
                normalized,
                batch_size=self.spec.batch_size,
                show_progress_bar=False,
                precision="float32",
                convert_to_numpy=True,
                normalize_embeddings=self.spec.normalize_embeddings,
                truncate_dim=self.spec.output_dimension,
                device=self.spec.device,
            ),
            dtype=np.float32,
        )
        expected = (len(normalized), self.spec.output_dimension)
        if vectors.shape != expected:
            raise EmbeddingError(
                f"embedding shape 非法: expected={expected}, actual={vectors.shape}"
            )
        if not np.isfinite(vectors).all():
            raise EmbeddingError("embedding 含非有限值")
        if self.spec.normalize_embeddings:
            # SentenceTransformer 模型对 normalize/truncate 的内部顺序并不
            # 完全一致。合同定义的是最终 1024 维向量，因此在裁剪后显式
            # 归一化，避免不同候选因实现细节获得不一致的余弦尺度。
            norms = np.linalg.norm(vectors, axis=1, keepdims=True)
            if not np.isfinite(norms).all() or np.any(norms <= 0.0):
                raise EmbeddingError("embedding 归一化前含零范数或非有限范数")
            vectors = np.asarray(vectors / norms, dtype=np.float32)
            final_norms = np.linalg.norm(vectors, axis=1)
            if not np.allclose(
                final_norms,
                1.0,
                atol=1e-5,
                rtol=1e-5,
            ):
                raise EmbeddingError("embedding 未按合同归一化")
        return vectors

    def close(self, cfg: ProjectConfig) -> None:
        """显式释放当前候选，保证下一候选加载前至多常驻一个模型。"""

        self.require_config(cfg)
        self._model = None
        gc.collect()
        try:
            import torch
        except ImportError:
            return
        if torch.cuda.is_available():
            torch.cuda.empty_cache()

    def _load_model(self, cfg: ProjectConfig) -> Any:
        self.require_config(cfg)
        if self._model is not None:
            return self._model
        if self.spec.backend != "sentence_transformers":
            raise EmbeddingError(
                f"不支持 embedding backend: {self.spec.backend}"
            )
        try:
            import torch
            from sentence_transformers import SentenceTransformer
        except ImportError as exc:
            raise EmbeddingError(
                "缺 embedding optional dependency；运行 "
                "`uv sync --extra embedding --extra dev`"
            ) from exc
        if self.spec.device != "cpu" and not self.spec.device.startswith(
            "cuda"
        ):
            raise EmbeddingError(
                f"embedding device 只允许 cpu/cuda: {self.spec.device}"
            )
        if self.spec.device.startswith("cuda") and not torch.cuda.is_available():
            raise EmbeddingError("配置要求 CUDA，但 torch.cuda.is_available()=False")
        determinism = cfg.get("models.embedding.selection.determinism")
        seed = int(determinism["seed"])
        torch.manual_seed(seed)
        if torch.cuda.is_available():
            torch.cuda.manual_seed_all(seed)
        torch.use_deterministic_algorithms(
            bool(determinism["deterministic_algorithms"])
        )
        torch.backends.cudnn.benchmark = bool(
            determinism["cudnn_benchmark"]
        )
        if hasattr(torch.backends, "cuda"):
            torch.backends.cuda.matmul.allow_tf32 = bool(
                determinism["allow_tf32"]
            )
        if hasattr(torch.backends, "cudnn"):
            torch.backends.cudnn.allow_tf32 = bool(
                determinism["allow_tf32"]
            )
        model = SentenceTransformer(
            self.spec.model,
            device=self.spec.device,
            cache_folder=str(self.cache_root),
            revision=self.spec.revision,
            trust_remote_code=False,
            truncate_dim=self.spec.output_dimension,
        )
        model.max_seq_length = self.spec.max_sequence_tokens
        model.eval()
        dimension = int(model.get_sentence_embedding_dimension())
        if dimension < self.spec.output_dimension:
            raise EmbeddingError(
                "模型原生维度小于冻结输出维度: "
                f"{dimension} < {self.spec.output_dimension}"
            )
        self._model = model
        return model
