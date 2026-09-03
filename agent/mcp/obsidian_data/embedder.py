"""Qwen3-Embedding-0.6B 冻结选型加载/编码 (与 agent_market_research config_v4 同一冻结合同)."""

from __future__ import annotations

import numpy as np

MODEL_ID = "Qwen/Qwen3-Embedding-0.6B"
MODEL_REVISION = "97b0c614be4d77ee51c0cef4e5f07c00f9eb65b3"
DIM = 1024

_model = None


def _device() -> str:
    import os

    forced = os.environ.get("AQH_EMBED_DEVICE")
    if forced:
        return forced
    try:
        import torch

        if torch.cuda.is_available():
            return "cuda"
        if torch.backends.mps.is_available():
            return "mps"
    except Exception:  # noqa: BLE001 — torch 缺失时回退 cpu
        pass
    return "cpu"


def load_model():
    global _model
    if _model is not None:
        return _model
    try:
        from sentence_transformers import SentenceTransformer
    except ImportError as e:
        raise SystemExit(
            "缺少 sentence-transformers — 先跑: uv sync --all-extras"
        ) from e
    device = _device()
    # CPU 无原生 bf16 算子 (ARM NEON 模拟 ~40x 减速), 强制 fp32
    kwargs = {"model_kwargs": {"dtype": "float32"}} if device == "cpu" else {}
    _model = SentenceTransformer(
        MODEL_ID, revision=MODEL_REVISION, device=device, **kwargs
    )
    return _model


def encode_docs(texts: list[str], batch_size: int = 128) -> np.ndarray:
    model = load_model()
    vecs = model.encode(
        texts,
        batch_size=batch_size,
        normalize_embeddings=True,
        convert_to_numpy=True,
        show_progress_bar=False,
    )
    return np.asarray(vecs, dtype=np.float32)


def encode_query(query: str) -> np.ndarray:
    model = load_model()
    vec = model.encode(
        query,
        prompt_name="query",
        normalize_embeddings=True,
        convert_to_numpy=True,
        show_progress_bar=False,
    )
    return np.asarray(vec, dtype=np.float32)
