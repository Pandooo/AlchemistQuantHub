from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from factor.panyue.agent_market_research_training.exploration.config import (
    load_project_config,
)
from factor.panyue.agent_market_research_training.exploration.context_bundle import (
    ContextBundleBuilder,
    ContextBundleError,
)

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "factor/panyue/agent_market_research_training/config.yaml"


def _frame(channel: str) -> pd.DataFrame:
    index = pd.MultiIndex.from_tuples(
        [
            (
                pd.Timestamp("2021-06-01 09:00:00"),
                pd.Timestamp("2021-06-01 09:00:00"),
                "history:1",
            ),
            (
                pd.Timestamp("2021-06-30 09:00:00"),
                pd.Timestamp("2021-06-30 09:00:00"),
                "target:1",
            ),
            (
                pd.Timestamp("2021-06-30 09:00:00"),
                pd.Timestamp("2021-06-30 09:00:00"),
                "same_time:1",
            ),
        ],
        names=["ann_date", "biz_date", "document_id"],
    )
    return pd.DataFrame(
        {
            "TOPIC_A": [
                f"{channel}历史材料",
                f"{channel}目标材料",
                f"{channel}同刻材料",
            ],
            "UNKNOWN": [pd.NA, pd.NA, pd.NA],
        },
        index=index,
    )


def test_context_bundle_is_right_open_and_hides_target_identity() -> None:
    cfg = load_project_config(CONFIG)
    frames = {channel: _frame(channel) for channel in cfg.get("data.matrices")}
    bundle = ContextBundleBuilder(cfg).build_from_frames(
        cfg,
        frames=frames,
        target_document_id="target:1",
        target_asof="2021-06-30 09:00:00",
        primary_topic_code="TOPIC_A",
        secondary_topic_code=None,
        generic_task="分析当前市场核心矛盾。",
        excluded_document_ids=["duplicate:1"],
    )
    payload = bundle.to_model_payload()

    assert {record.document_id for record in bundle.records} == {"history:1"}
    assert "target_document_id" not in payload
    assert "target:1" not in str(payload)
    assert all(pd.Timestamp(record.ann_date) < pd.Timestamp(bundle.target_asof) for record in bundle.records)
    assert len(bundle.bundle_hash) == 64


def test_context_bundle_rejects_passive_news_as_a_fifth_channel() -> None:
    cfg = load_project_config(CONFIG)
    frames = {channel: _frame(channel) for channel in cfg.get("data.matrices")}
    frames["news"] = _frame("news")

    with pytest.raises(ContextBundleError, match="四矩阵 channel"):
        ContextBundleBuilder(cfg).build_from_frames(
            cfg,
            frames=frames,
            target_document_id="target:1",
            target_asof="2021-06-30 09:00:00",
            primary_topic_code="TOPIC_A",
            secondary_topic_code=None,
            generic_task="分析当前市场核心矛盾。",
            excluded_document_ids=(),
        )
