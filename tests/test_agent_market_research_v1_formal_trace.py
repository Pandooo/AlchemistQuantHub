from __future__ import annotations

from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from factor.panyue.agent_market_research_training.exploration.config import (
    load_project_config,
)
from factor.panyue.agent_market_research_training.exploration.context_bundle import (
    ContextBundle,
)
from factor.panyue.agent_market_research_training.exploration.context_network import (
    ContextNetwork,
)
from factor.panyue.agent_market_research_training.exploration.formal_corpus import (
    FormalSample,
)
from factor.panyue.agent_market_research_training.exploration.formal_trace import (
    FormalTraceRunner,
)
from factor.panyue.agent_market_research_training.exploration.initializer import (
    PromptInitializer,
    PrototypeRecord,
)

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "factor/panyue/agent_market_research_training/config.yaml"


class DummyEmbedder:
    model_id = "fixture"

    def encode(self, cfg, texts):
        del cfg
        return np.ones((len(texts), 4), dtype=np.float32)


class CountingRuntime:
    def __init__(self) -> None:
        self.calls = 0

    def invoke(self, cfg, request, *, system_prompt, role="workspace"):
        del cfg, role
        self.calls += 1
        return SimpleNamespace(
            payload={
                "schema_version": "node_output.v1",
                "node_id": request["node_id"],
                "layer_id": request["layer_id"],
                "parent_node_ids": request["parent_node_ids"],
                "evidence": [],
                "conflicts": [],
                "causal_edges": [],
                "causal_chains": [],
                "conclusions": [],
                "unresolved_conflicts": [],
            },
            system_prompt_hash=sha256(system_prompt.encode("utf-8")).hexdigest(),
            returned_source_document_ids=tuple(),
        )


class FakeCorpus:
    def __init__(self, dataset_hash: str, bundle: ContextBundle) -> None:
        self.dataset_hash = dataset_hash
        self.bundle = bundle

    def build_bundle(self, cfg, *, sample):
        del cfg, sample
        return self.bundle


def _records(prefix: str) -> list[PrototypeRecord]:
    values: list[PrototypeRecord] = []
    for index in range(16):
        vector = [0.0] * 8
        vector[index % 8] = 1.0
        vector[(index + 1) % 8] = 0.1
        values.append(
            PrototypeRecord(
                document_id=f"{prefix}:{index:02d}",
                representation_text=f"{prefix} {index}",
                vector=tuple(vector),
            )
        )
    return values


def test_formal_trace_reuses_full_2x8_result_without_runtime_calls(tmp_path) -> None:
    cfg = load_project_config(CONFIG)
    dataset_hash = "a" * 64
    state = PromptInitializer(cfg).initialize(
        cfg,
        dataset_hash=dataset_hash,
        topic_registry_version="b" * 64,
        embedding_model="fixture_hash_embedding.v1",
        layer_1_records=_records("input"),
        layer_2_records=_records("target"),
        fixture_mode=True,
    )
    bundle = ContextBundle(
        schema_version="context_bundle.v1",
        config_hash=cfg.config_hash,
        target_document_id="hidden:sample",
        target_asof="2020-01-15 12:00:00",
        primary_topic_code="TOPIC_A",
        secondary_topic_code=None,
        generic_task="分析。",
        records=tuple(),
        bundle_hash="c" * 64,
        compiler_audit={},
    )
    sample = FormalSample(
        document_id="mac:article:fixture",
        publish_ts="2020-01-15 12:00:00",
        primary_topic_code="TOPIC_A",
        secondary_topic_code=None,
        split="train",
        feature_pack={},
    )
    runtime = CountingRuntime()
    network = ContextNetwork(cfg, runtime=runtime, embedder=DummyEmbedder())
    runner = FormalTraceRunner(
        cfg,
        network=network,
        corpus=FakeCorpus(dataset_hash, bundle),
        output_root=tmp_path,
    )

    first = runner.run(
        cfg,
        state=state,
        sample=sample,
        stage="train",
        batch_id="2020-01",
    )
    assert runtime.calls == 16
    assert len(first.layer_1) == len(first.layer_2) == 8

    second = runner.run(
        cfg,
        state=state,
        sample=sample,
        stage="train",
        batch_id="2020-01",
    )
    assert runtime.calls == 16
    assert second.trace_hash == first.trace_hash

    layer_2_state = state.replace_node(
        state.layer_2[0].with_rule("提高边际证据覆盖。")
    )
    runner.run(
        cfg,
        state=layer_2_state,
        sample=sample,
        stage="acceptance",
        batch_id="2020-01",
        candidate_id="layer-two-patch",
        baseline_state=state,
        baseline_trace=first,
    )
    assert runtime.calls == 17

    layer_1_state = state.replace_node(
        state.layer_1[0].with_rule("提高上游因果证据质量。")
    )
    runner.run(
        cfg,
        state=layer_1_state,
        sample=sample,
        stage="acceptance",
        batch_id="2020-01",
        candidate_id="layer-one-patch",
        baseline_state=state,
        baseline_trace=first,
    )
    assert runtime.calls == 26
