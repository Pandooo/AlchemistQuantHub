from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from factor.panyue.agent_market_research_training.exploration.config import (
    load_project_config,
)
from factor.panyue.agent_market_research_training.exploration.context_network import (
    ReportPlan,
)
from factor.panyue.agent_market_research_training.exploration.decoder import (
    DecoderError,
    FrozenReportDecoder,
)


ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "factor/panyue/agent_market_research_training/config.yaml"


def _plan(cfg) -> ReportPlan:
    return ReportPlan(
        schema_version="report_plan.v1",
        config_hash=cfg.config_hash,
        checkpoint_context_hash="a" * 64,
        bundle_hash="b" * 64,
        target_asof="2021-06-30T09:00:00",
        primary_topic_code="TOPIC_A",
        secondary_topic_code=None,
        evidence=(
            {
                "stable_atom_id": "evidence:1",
                "claim": "流动性边际改善",
                "source_document_ids": ["history:1"],
            },
        ),
        conflicts=tuple(),
        causal_edges=tuple(),
        causal_chains=tuple(),
        conclusions=tuple(),
        unresolved_conflicts=tuple(),
        alpha_heads=tuple(),
        aggregate_embedding=(1.0, 0.0),
        beta_head_node_ids=tuple(
            f"layer2_node{index:02d}" for index in range(1, 9)
        ),
        plan_hash="c" * 64,
    )


class FakeRuntime:
    def __init__(self, *, source_id: str = "history:1") -> None:
        self.source_id = source_id

    def invoke(self, cfg, request, *, system_prompt, role="decoder"):
        assert role == "decoder"
        assert "--" not in system_prompt
        payload = {
            "schema_version": "market_research_report.v1",
            "plan_hash": request["report_plan"]["plan_hash"],
            "report_markdown": (
                "# 市场报告\n\n流动性边际改善 "
                f"[{self.source_id}]"
            ),
            "used_source_document_ids": [self.source_id],
        }
        return SimpleNamespace(payload=payload)


def test_frozen_decoder_preserves_plan_identity_and_citations() -> None:
    cfg = load_project_config(CONFIG)
    report = FrozenReportDecoder(
        cfg,
        runtime=FakeRuntime(),
    ).decode(cfg, plan=_plan(cfg))

    assert report.plan_hash == "c" * 64
    assert report.used_source_document_ids == ("history:1",)
    assert report.decoder_model == "DeepSeek-V4-Flash"


def test_frozen_decoder_rejects_source_outside_report_plan() -> None:
    cfg = load_project_config(CONFIG)
    with pytest.raises(DecoderError, match="ReportPlan 外"):
        FrozenReportDecoder(
            cfg,
            runtime=FakeRuntime(source_id="target:1"),
        ).decode(cfg, plan=_plan(cfg))
