from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from factor.panyue.agent_market_research_training.exploration.config import (
    load_project_config,
)
from factor.panyue.agent_market_research_training.exploration.embedding import (
    EmbeddingModelSpec,
    SentenceTransformerEmbedder,
)
from factor.panyue.agent_market_research_training.exploration.embedding_selection import (
    EmbeddingSelectionRecord,
    EmbeddingSelector,
    build_selection_bundle,
    build_train_selection_records,
    read_selection_bundle,
    write_selection_bundle,
)

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "factor/panyue/agent_market_research_training/config.yaml"


class FakeEmbedder:
    def __init__(self, cfg, spec):
        del cfg
        self.spec = spec

    @property
    def runtime_manifest(self):
        return {
            "model": self.spec.model,
            "revision": self.spec.revision,
            "fixture": True,
        }

    def encode(self, cfg, texts):
        del cfg
        vectors = []
        good = self.spec.model.startswith("Qwen/")
        for text in texts:
            document = int(text.rsplit("-", 1)[-1])
            topic = 0 if document < 6 else 1
            is_title = text.startswith("title-")
            if good:
                vector = np.zeros(16, dtype=np.float32)
                vector[topic] = 4.0
                vector[2 + document] = 1.0
            else:
                shifted = (
                    (document + 3) % 12
                    if is_title
                    else document
                )
                vector = np.zeros(16, dtype=np.float32)
                vector[2 + shifted] = 1.0
            vector /= np.linalg.norm(vector)
            vectors.append(vector)
        return np.asarray(vectors)


class UnnormalizedSentenceModel:
    def encode(self, texts, **kwargs):
        del kwargs
        vectors = np.zeros((len(texts), 1024), dtype=np.float32)
        vectors[:, 0] = 1.0027599
        return vectors


def _records():
    return tuple(
        EmbeddingSelectionRecord(
            document_id=f"doc-{position:02d}",
            topic_code="TOPIC_A" if position < 6 else "TOPIC_B",
            title=f"title-doc-{position:02d}",
            summary=f"summary-doc-{position:02d}",
        )
        for position in range(12)
    )


def test_embedding_selection_is_train_only_stable_and_maximin(
    tmp_path: Path,
) -> None:
    cfg = load_project_config(CONFIG)
    selector = EmbeddingSelector(
        cfg,
        embedder_factory=lambda active_cfg, spec: FakeEmbedder(
            active_cfg,
            spec,
        ),
        output_root=tmp_path / "selection",
    )

    manifest = selector.run(
        cfg,
        records=_records(),
        dataset_hash="d" * 64,
    )

    assert manifest["winner"]["model"] == "Qwen/Qwen3-Embedding-0.6B"
    assert manifest["test_or_sealed_document_count"] == 0
    assert manifest["train_record_count"] == 12
    assert all(item["stable"] for item in manifest["candidate_scores"])
    assert (
        tmp_path / "selection" / "embedding_selection.json"
    ).is_file()


def test_embedding_provider_normalizes_final_truncated_vectors(
    tmp_path: Path,
    monkeypatch,
) -> None:
    cfg = load_project_config(CONFIG)
    candidate = cfg.get("models.embedding.selection.candidates")[0]
    spec = EmbeddingModelSpec.from_config(
        cfg,
        model=candidate["model"],
        revision=candidate["revision"],
        device="cpu",
    )
    embedder = SentenceTransformerEmbedder(
        cfg,
        spec=spec,
        cache_root=tmp_path / "models",
    )
    monkeypatch.setattr(
        embedder,
        "_load_model",
        lambda active_cfg: UnnormalizedSentenceModel(),
    )

    vectors = embedder.encode(cfg, ["a", "b"])

    assert vectors.shape == (2, 1024)
    assert np.allclose(np.linalg.norm(vectors, axis=1), 1.0)


def test_selection_record_builder_excludes_non_train_documents() -> None:
    cfg = load_project_config(CONFIG)
    documents = pd.DataFrame(
        [
            {
                "document_id": "train-a",
                "title": "标题A",
                "summary_text": "摘要A",
                "primary_topic_code": "TOPIC_A",
            },
            {
                "document_id": "train-b",
                "title": "标题B",
                "summary_text": "摘要B",
                "primary_topic_code": "TOPIC_A",
            },
            {
                "document_id": "train-c",
                "title": "标题C",
                "summary_text": "摘要C",
                "primary_topic_code": "TOPIC_B",
            },
            {
                "document_id": "train-d",
                "title": "标题D",
                "summary_text": "摘要D",
                "primary_topic_code": "TOPIC_B",
            },
            {
                "document_id": "test-x",
                "title": "未来标题",
                "summary_text": "未来摘要",
                "primary_topic_code": "TOPIC_B",
            },
        ]
    )
    registry = pd.DataFrame(
        [
            {
                "document_id": document_id,
                "split": "train" if document_id.startswith("train") else "historical_test",
                "target_eligible": True,
            }
            for document_id in documents["document_id"]
        ]
    )

    records = build_train_selection_records(cfg, documents, registry)

    assert {record.document_id for record in records} == {
        "train-a",
        "train-b",
        "train-c",
        "train-d",
    }


def test_selection_record_builder_accepts_document_id_index_and_column() -> None:
    cfg = load_project_config(CONFIG)
    documents = pd.DataFrame(
        [
            {
                "document_id": f"doc-{position}",
                "title": f"标题{position}",
                "summary_text": f"摘要{position}",
                "primary_topic_code": "TOPIC_A" if position < 2 else "TOPIC_B",
            }
            for position in range(4)
        ]
    ).set_index("document_id", drop=False)
    registry = pd.DataFrame(
        [
            {
                "document_id": f"doc-{position}",
                "split": "train",
                "target_eligible": True,
            }
            for position in range(4)
        ]
    ).set_index("document_id", drop=False)

    records = build_train_selection_records(cfg, documents, registry)

    assert len(records) == 4


def test_train_only_selection_bundle_roundtrip(tmp_path: Path) -> None:
    cfg = load_project_config(CONFIG)
    bundle = build_selection_bundle(
        cfg,
        records=_records(),
        dataset_hash="a" * 64,
    )
    path = write_selection_bundle(
        cfg,
        bundle=bundle,
        path=tmp_path / "selection_input.json.gz",
    )

    loaded, records = read_selection_bundle(cfg, path=path)

    assert loaded["bundle_hash"] == bundle["bundle_hash"]
    assert loaded["test_or_sealed_document_count"] == 0
    assert records == _records()
