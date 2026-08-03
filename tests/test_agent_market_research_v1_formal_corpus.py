from __future__ import annotations

from pathlib import Path

from factor.panyue.agent_market_research_training.exploration.config import (
    load_project_config,
)
from factor.panyue.agent_market_research_training.exploration.formal_corpus import (
    FormalCorpus,
)

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "factor/panyue/agent_market_research_training/config.yaml"


def test_formal_corpus_freezes_first_fold_split_counts() -> None:
    cfg = load_project_config(CONFIG)
    corpus = FormalCorpus(cfg)

    assert len(corpus.samples(cfg, split="train")) == 798
    assert len(corpus.samples(cfg, split="early_stop_validation")) == 94
    assert len(corpus.samples(cfg, split="historical_test")) == 150
    assert len(corpus.samples(cfg, split="sealed_validation")) == 672
    assert len(corpus.dataset_hash) == 64
    assert len(corpus.monthly_batches(cfg, split="train")) == 56
    assert len(
        corpus.monthly_batches(cfg, split="early_stop_validation")
    ) == 3
    assert corpus.replay_shortages(cfg) == {
        "2016-06": 1,
        "2016-11": 3,
        "2020-03": 1,
        "2020-06": 1,
        "2020-07": 2,
    }
