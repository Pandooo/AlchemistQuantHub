from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from factor.panyue.agent_market_research_training.exploration.canary import (
    CANARY_CASES,
    ModelVintageCanary,
)
from factor.panyue.agent_market_research_training.exploration.config import (
    load_project_config,
)

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "factor/panyue/agent_market_research_training/config.yaml"


class FakeRuntime:
    def invoke(
        self,
        cfg,
        request,
        *,
        system_prompt,
        role="workspace",
        payload_validator=None,
    ):
        expected = next(
            case["expected"]
            for case in CANARY_CASES
            if case["case_id"] == request["case_id"]
        )
        required_tool = next(
            case["required_tool"]
            for case in CANARY_CASES
            if case["case_id"] == request["case_id"]
        )
        audits = (
            ()
            if required_tool == "none"
            else ({"tool": required_tool},)
        )
        source_ids = {
            "none": (),
            "local_data_query": ("D_A",),
            "search_market_news": ("ricequant:smartag:news:canary",),
        }[required_tool]
        payload = {
            "schema_version": "canary_response.v1",
            "case_id": request["case_id"],
            "answer": expected,
        }
        if payload_validator is not None:
            payload = payload_validator(payload, source_ids)
        return SimpleNamespace(
            payload=payload,
            response_hash="a" * 64,
            envelope_hash="b" * 64,
            wall_time_ms=1,
            tool_contract_hash="c" * 64,
            tool_audits=audits,
        )


def test_canary_persists_model_vintage_manifest(tmp_path: Path) -> None:
    cfg = load_project_config(CONFIG)
    canary = ModelVintageCanary(
        cfg,
        runtime=FakeRuntime(),
        root=tmp_path / "canary",
    )
    manifest = canary.run(cfg)

    assert manifest["passed"]
    assert len(manifest["results"]) == 5
    assert len(manifest["model_vintage_hash"]) == 64
    assert (tmp_path / "canary/canary_manifest.json").is_file()
    assert canary.load_manifest(cfg) == manifest
