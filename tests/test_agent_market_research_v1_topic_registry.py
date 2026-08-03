from __future__ import annotations

from copy import deepcopy
from pathlib import Path

import pytest

from factor.panyue.agent_market_research_training.exploration.config import (
    load_project_config,
)
from factor.panyue.agent_market_research_training.exploration.topic_registry import (
    TopicRegistry,
    TopicRegistryBuilder,
    TopicRegistryError,
)


ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "factor/panyue/agent_market_research_training/config.yaml"


def _response() -> dict:
    return {
        "schema_version": "topic_registry_discovery.v1",
        "groups": [
            {
                "canonical_label": "A股策略",
                "description": "A股市场走势、风格与配置研究。",
                "aliases": ["股票策略周报", "市场思考"],
            },
            {
                "canonical_label": "宏观与利率",
                "description": "国内宏观、利率与流动性研究。",
                "aliases": ["宏观与利率周报"],
            },
        ],
        "unknown_labels": ["测试123"],
    }


def test_topic_registry_covers_source_labels_and_round_trips() -> None:
    cfg = load_project_config(CONFIG)
    builder = TopicRegistryBuilder(cfg)
    counts = {
        "股票策略周报": 10,
        "市场思考": 4,
        "宏观与利率周报": 8,
        "测试123": 1,
    }

    registry = builder.materialize(
        cfg,
        counts,
        _response(),
        effective_from="2016-06-26T00:00:00+08:00",
    )

    assert registry.codes[-1] == "UNKNOWN"
    assert len(registry.codes) == 3
    assert TopicRegistry.from_dict(registry.to_dict()) == registry
    assert all(code.startswith("TOPIC_") for code in registry.codes[:-1])


def test_topic_registry_rejects_missing_or_duplicate_source_label() -> None:
    cfg = load_project_config(CONFIG)
    builder = TopicRegistryBuilder(cfg)
    counts = {
        "股票策略周报": 10,
        "市场思考": 4,
        "宏观与利率周报": 8,
        "测试123": 1,
    }
    response = deepcopy(_response())
    response["groups"][1]["aliases"] = ["市场思考"]

    with pytest.raises(TopicRegistryError, match="重复归并"):
        builder.materialize(
            cfg,
            counts,
            response,
            effective_from="2016-06-26T00:00:00+08:00",
        )


def test_topic_registry_request_is_config_bound() -> None:
    cfg = load_project_config(CONFIG)
    transfer = load_project_config(CONFIG, experiment="glm_5_2_transfer")
    builder = TopicRegistryBuilder(cfg)

    with pytest.raises(Exception, match="config_hash"):
        builder.build_discovery_request(transfer, {"股票策略周报": 1})
