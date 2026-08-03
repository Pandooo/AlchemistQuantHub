from __future__ import annotations

from pathlib import Path

from factor.panyue.agent_market_research_training.exploration.config import (
    load_project_config,
)
from factor.panyue.agent_market_research_training.exploration.formal_embedding import (
    FormalEmbeddingStore,
)
from factor.panyue.agent_market_research_training.exploration.formal_initialization import (
    FormalInitializationBuilder,
)

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "factor/panyue/agent_market_research_training/config.yaml"


def test_formal_initialization_job_reads_train_split_only(tmp_path: Path) -> None:
    cfg = load_project_config(CONFIG)
    builder = FormalInitializationBuilder(cfg, output_root=tmp_path / "initialization")
    source = builder.load_source(cfg)
    store = FormalEmbeddingStore(
        cfg,
        dataset_hash=source.dataset_hash,
        root=tmp_path / "embeddings",
    )
    job = builder.prepare_embedding_job(cfg, source=source, store=store)

    assert len(source.train_rows) == 798
    assert set(source.train_rows["topic_registry_version"]) == {
        source.topic_registry_version
    }
    assert job.input_count > len(source.train_rows) * 2
    assert job.reused_count >= 0
    assert job.input_path.is_file()
