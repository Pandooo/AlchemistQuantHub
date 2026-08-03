from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from factor.panyue.agent_market_research_training.exploration.config import (
    load_project_config,
)
from factor.panyue.agent_market_research_training.exploration.formal_embedding import (
    FORMAL_EMBEDDING_SCHEMA,
    FormalEmbeddingPending,
    FormalEmbeddingStore,
    embedding_text_hash,
)

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "factor/panyue/agent_market_research_training/config.yaml"
DATASET_HASH = "a" * 64


def test_formal_embedding_job_is_deterministic_and_result_is_reused(tmp_path: Path) -> None:
    cfg = load_project_config(CONFIG)
    store = FormalEmbeddingStore(cfg, dataset_hash=DATASET_HASH, root=tmp_path / "cache")
    first = store.create_job(cfg, job_label="fixture", texts=["甲", "乙", "甲"])
    second = store.create_job(cfg, job_label="fixture", texts=["乙", "甲"])

    assert first.job_id == second.job_id
    assert first.input_path.read_bytes() == second.input_path.read_bytes()
    with pytest.raises(FormalEmbeddingPending):
        store.encode(cfg, ["甲"])

    hashes = sorted((embedding_text_hash("甲"), embedding_text_hash("乙")))
    vectors = np.zeros((2, 1024), dtype=np.float32)
    vectors[0, 0] = 1.0
    vectors[1, 1] = 1.0
    first.result_root.mkdir(parents=True)
    vector_path = first.result_root / "vectors.npz"
    np.savez_compressed(
        vector_path,
        text_hashes=np.asarray(hashes, dtype="<U64"),
        vectors=vectors,
    )
    from hashlib import sha256

    manifest = {
        "schema_version": FORMAL_EMBEDDING_SCHEMA,
        "config_hash": cfg.config_hash,
        "dataset_hash": DATASET_HASH,
        "model": cfg.get("models.embedding.model"),
        "revision": cfg.get("models.embedding.revision"),
        "model_id": store.model_id,
        "backend": "aliyuncs_rtx5000",
        "input_count": 2,
        "vector_file_sha256": sha256(vector_path.read_bytes()).hexdigest(),
    }
    (first.result_root / "manifest.json").write_text(
        json.dumps(manifest), encoding="utf-8"
    )
    store.validate_result(cfg, job=first)

    encoded = store.encode(cfg, ["乙", "甲"])
    by_hash = {digest: vectors[row] for row, digest in enumerate(hashes)}
    assert np.array_equal(encoded[0], by_hash[embedding_text_hash("乙")])
    assert np.array_equal(encoded[1], by_hash[embedding_text_hash("甲")])

    reused_subset = store.create_job(cfg, job_label="fixture", texts=["甲"])
    reused_full = store.create_job(cfg, job_label="fixture", texts=["甲", "乙"])
    assert reused_subset.input_count == 0
    assert reused_full.input_count == 0
    assert reused_subset.job_id != reused_full.job_id
