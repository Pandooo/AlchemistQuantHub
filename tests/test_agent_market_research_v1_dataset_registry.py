from __future__ import annotations

from pathlib import Path

import pandas as pd

from factor.panyue.agent_market_research_training.exploration.config import (
    load_project_config,
)
from factor.panyue.agent_market_research_training.exploration.dataset_registry import (
    DatasetRegistryBuilder,
)


ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "factor/panyue/agent_market_research_training/config.yaml"


def _documents() -> pd.DataFrame:
    rows = []
    dates = pd.date_range(
        "2016-06-26",
        periods=12,
        freq="180D",
        tz="Asia/Shanghai",
    )
    for position, publish_ts in enumerate(dates):
        text = f"报告 {position}：盈利改善，估值保持稳定。"
        if position == 9:
            text = "报告 8：盈利改善，估值保持稳定。"
        rows.append(
            {
                "document_id": f"doc:{position:02d}",
                "source_document_type": "article",
                "source_root_id": str(position),
                "title": f"报告{position}",
                "uploader": "researcher",
                "publish_ts": publish_ts,
                "source_content_hash": f"{position:064x}",
                "primary_topic_code": "TOPIC_A",
                "secondary_topic_code": "",
                "quality_status": "usable",
                "clean_body": text,
                "summary_text": '{"summary":true}',
                "reference_text": '{"reference":true}',
                "config_hash": "",
                "corpus_config_hash": "",
                "topic_registry_version": "r" * 64,
            }
        )
    return pd.DataFrame(rows)


def test_document_registry_has_deterministic_clusters_and_time_split(
    tmp_path: Path,
) -> None:
    cfg = load_project_config(CONFIG)
    documents = _documents()
    documents["config_hash"] = cfg.config_hash
    documents["corpus_config_hash"] = cfg.corpus_config_hash
    builder = DatasetRegistryBuilder(cfg, root=tmp_path / "registry")
    artifacts = builder.build(
        cfg,
        documents,
        staging_manifest={
            "source_matrix_hash": "s" * 64,
            "topic_registry_version": "r" * 64,
        },
    )
    registry = artifacts.document_registry

    assert registry.loc["doc:08", "exact_cluster_id"] == registry.loc[
        "doc:09", "exact_cluster_id"
    ]
    assert registry.loc["doc:08", "is_exact_canonical"]
    assert not registry.loc["doc:09", "target_eligible"]
    assert set(registry["split"]) <= {
        "train",
        "early_stop_validation",
        "historical_test",
        "sealed_validation",
        "excluded",
    }
    train_dates = registry.loc[registry["split"].eq("train"), "publish_ts"]
    test_dates = registry.loc[
        registry["split"].eq("historical_test"),
        "publish_ts",
    ]
    assert not train_dates.empty
    assert not test_dates.empty
    early_stop_dates = registry.loc[
        registry["split"].eq("early_stop_validation"), "publish_ts"
    ]
    assert train_dates.max() <= pd.Timestamp("2021-03-31 23:59:59")
    assert early_stop_dates.min() >= pd.Timestamp("2021-04-01 00:00:00")
    assert early_stop_dates.max() <= pd.Timestamp("2021-06-30 23:59:59")
    assert test_dates.min() >= pd.Timestamp("2021-07-01 00:00:00")
    assert artifacts.split_manifest["training_end"] == (
        "2021-03-31T23:59:59"
    )
    assert artifacts.split_manifest["early_stop_validation_start"] == (
        "2021-04-01T00:00:00"
    )
    assert artifacts.split_manifest["historical_test_start"] == (
        "2021-07-01T00:00:00"
    )
    assert artifacts.split_manifest["near_duplicate_cross_split_count"] == 0
    assert len(artifacts.dataset_hash) == 64


def test_dataset_registry_persists_only_through_cache_writer(
    tmp_path: Path,
) -> None:
    cfg = load_project_config(CONFIG)
    documents = _documents()
    documents["config_hash"] = cfg.config_hash
    documents["corpus_config_hash"] = cfg.corpus_config_hash
    builder = DatasetRegistryBuilder(cfg, root=tmp_path / "registry")
    artifacts = builder.build(
        cfg,
        documents,
        staging_manifest={
            "source_matrix_hash": "s" * 64,
            "topic_registry_version": "r" * 64,
        },
    )
    root = builder.persist(cfg, artifacts)

    assert (root / "document_registry.parquet").is_file()
    assert (root / "document_split.parquet").is_file()
    assert (root / "split_manifest.json").is_file()


def test_dataset_registry_accepts_staging_document_id_as_index_and_column(
    tmp_path: Path,
) -> None:
    cfg = load_project_config(CONFIG)
    documents = _documents()
    documents["config_hash"] = cfg.config_hash
    documents["corpus_config_hash"] = cfg.corpus_config_hash
    documents = documents.set_index("document_id", drop=False)
    builder = DatasetRegistryBuilder(cfg, root=tmp_path / "registry")

    artifacts = builder.build(
        cfg,
        documents,
        staging_manifest={
            "source_matrix_hash": "s" * 64,
            "topic_registry_version": "r" * 64,
        },
    )

    assert len(artifacts.document_registry) == len(documents)
    assert artifacts.document_registry.index.name == "document_id"
