from __future__ import annotations

from collections import OrderedDict
from pathlib import Path
from types import SimpleNamespace

from factor.panyue.agent_market_research_training.exploration.config import (
    load_project_config,
)
from factor.panyue.agent_market_research_training.exploration.formal_acceptance import (
    FormalAcceptanceResult,
)
from factor.panyue.agent_market_research_training.exploration.formal_prompt_step import (
    FormalAttributionOnlyStep,
)
from factor.panyue.agent_market_research_training.exploration.formal_training import (
    FormalTrainingCoordinator,
)
from factor.panyue.agent_market_research_training.exploration.initializer import (
    PromptInitializer,
    PrototypeRecord,
)
from factor.panyue.agent_market_research_training.exploration.optimizer import (
    CheckpointAcceptance,
)

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "factor/panyue/agent_market_research_training/config.yaml"


def _records(prefix: str) -> list[PrototypeRecord]:
    return [
        PrototypeRecord(
            document_id=f"{prefix}:{index:02d}",
            representation_text=f"{prefix} {index}",
            vector=tuple(1.0 if position == index % 8 else 0.0 for position in range(8)),
        )
        for index in range(16)
    ]


def _state(cfg):
    return PromptInitializer(cfg).initialize(
        cfg,
        dataset_hash="a" * 64,
        topic_registry_version="b" * 64,
        embedding_model="fixture_hash_embedding.v1",
        layer_1_records=_records("input"),
        layer_2_records=_records("target"),
        fixture_mode=True,
    )


class FakeInitializer:
    def __init__(self, state) -> None:
        self.state = state

    def resolve(self, cfg):
        del cfg
        return SimpleNamespace(state=self.state, detail={"status": "PASS"})


class FakeCanary:
    def load_manifest(self, cfg):
        del cfg
        return {"model_vintage_hash": "c" * 64}


class FakeCorpus:
    dataset_hash = "a" * 64

    def __init__(self, month_sizes=(4, 4)) -> None:
        self.month_sizes = month_sizes

    def monthly_batches(self, cfg, *, split):
        del cfg
        assert split == "train"
        return OrderedDict(
            (
                f"2020-{month:02d}",
                tuple(SimpleNamespace(document_id=f"doc:{month}:{index}") for index in range(size)),
            )
            for month, size in enumerate(self.month_sizes, start=1)
        )

    def samples(self, cfg, *, split):
        del cfg
        assert split == "early_stop_validation"
        return tuple(
            SimpleNamespace(
                document_id=f"validation:{index}",
                split=split,
            )
            for index in range(4)
        )


class FakeBatchRunner:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def run_or_prepare_embedding(
        self,
        cfg,
        *,
        state,
        samples,
        stage,
        batch_id,
        model_vintage_hash,
        allow_backward,
    ):
        del cfg, model_vintage_hash
        assert stage == "train"
        assert allow_backward
        self.calls.append(batch_id)
        return SimpleNamespace(
            state=state,
            samples=samples,
            batch_hash=(batch_id.replace("-", "") + "d" * 64)[:64],
            tool_audit_ledger_hash="e" * 64,
        )


class FakePromptRunner:
    def __init__(self, *, shortage=False) -> None:
        self.shortage = shortage

    def prepare(self, cfg, *, state, batch, model_vintage_hash):
        del cfg, model_vintage_hash
        if self.shortage:
            return FormalAttributionOnlyStep(
                schema_version="formal_attribution_only_step.v1",
                batch_id="2020-01",
                context_hash=state.context_hash,
                required=4,
                available=1,
                gradients=(SimpleNamespace(node_id="layer2_node01"),),
                attribution_hash="9" * 64,
            )
        return SimpleNamespace(
            batch_id="unused",
            batch=batch,
            step_hash="f" * 64,
            gradients=tuple(),
            patches=tuple(),
        )


class FakeAcceptanceRunner:
    def __init__(self) -> None:
        self.calls = 0
        self.compare_calls = 0

    def run_or_prepare_embedding(self, cfg, *, state, step, model_vintage_hash):
        del cfg, step, model_vintage_hash
        self.calls += 1
        return FormalAcceptanceResult(
            schema_version="formal_checkpoint_acceptance.v1.4",
            batch_id=f"batch-{self.calls}",
            state_before=state,
            state_after=state,
            verdict="INCONCLUSIVE",
            selected_patch_node_ids=tuple(),
            individual=tuple(),
            joint=None,
            acceptance_hash=(str(self.calls) * 64)[:64],
        )

    def compare_states_or_prepare_embedding(
        self,
        cfg,
        *,
        baseline_state,
        candidate_state,
        samples,
        batch_id,
        model_vintage_hash,
        candidate_id,
        required_split,
    ):
        del cfg, batch_id, model_vintage_hash, candidate_id
        assert required_split == "early_stop_validation"
        self.compare_calls += 1
        acceptance = CheckpointAcceptance(
            verdict="INCONCLUSIVE",
            mean_delta_total=0.0,
            ci_lower=0.0,
            ci_upper=0.0,
            component_mean_delta={"fit": 0.0, "residual": 0.0, "orth": 0.0},
            severe_failure_rate_delta=0.0,
            hard_gates_passed=True,
            observation_count=12,
        )
        return SimpleNamespace(
            acceptance=acceptance,
            candidate_state=candidate_state,
            baseline_state=baseline_state,
            sample_count=len(samples),
            repeats=3,
            hard_gates={"schema": True},
            comparison_hash=(str(self.compare_calls) * 64)[:64],
        )


class FakeCheckpointStore:
    def __init__(self) -> None:
        self.resume = None
        self.saved: list[dict] = []

    def load_resume(self, cfg, **identity):
        del cfg, identity
        return self.resume

    def save_resume(self, cfg, *, state, cursor, gradients, **identity):
        del cfg, gradients
        self.saved.append(dict(cursor))
        self.resume = (state, dict(cursor), tuple())


def test_formal_training_runs_months_and_persists_atomic_resume(tmp_path) -> None:
    cfg = load_project_config(CONFIG)
    state = _state(cfg)
    batch_runner = FakeBatchRunner()
    acceptance_runner = FakeAcceptanceRunner()
    checkpoint_store = FakeCheckpointStore()
    result = FormalTrainingCoordinator(
        cfg,
        formal_initializer=FakeInitializer(state),
        canary=FakeCanary(),
        corpus=FakeCorpus(),
        batch_runner=batch_runner,
        prompt_step_runner=FakePromptRunner(),
        acceptance_runner=acceptance_runner,
        checkpoint_store=checkpoint_store,
        output_root=tmp_path,
    ).resolve(cfg)

    assert result.state is state
    assert result.detail["status"] == "TRAIN_COMPLETE"
    assert result.detail["epochs_completed"] == 3
    assert result.detail["completed_months"] == 6
    assert batch_runner.calls == [
        "epoch_0001__2020-01",
        "epoch_0001__2020-02",
        "epoch_0002__2020-01",
        "epoch_0002__2020-02",
        "epoch_0003__2020-01",
        "epoch_0003__2020-02",
    ]
    assert acceptance_runner.calls == 6
    assert acceptance_runner.compare_calls == 3
    assert checkpoint_store.saved[-1]["epoch_index"] == 3
    assert checkpoint_store.saved[-1]["next_month_index"] == 0


def test_formal_training_sparse_month_attributes_without_step_and_continues(
    tmp_path,
) -> None:
    cfg = load_project_config(CONFIG)
    state = _state(cfg)
    acceptance_runner = FakeAcceptanceRunner()
    checkpoint_store = FakeCheckpointStore()
    result = FormalTrainingCoordinator(
        cfg,
        formal_initializer=FakeInitializer(state),
        canary=FakeCanary(),
        corpus=FakeCorpus(month_sizes=(1,)),
        batch_runner=FakeBatchRunner(),
        prompt_step_runner=FakePromptRunner(shortage=True),
        acceptance_runner=acceptance_runner,
        checkpoint_store=checkpoint_store,
        output_root=tmp_path,
    ).resolve(cfg)

    assert result.state is state
    assert result.detail["status"] == "TRAIN_COMPLETE"
    assert result.detail["completed_months"] == 3
    month = result.detail["month_records"][0]
    assert month["acceptance_verdict"] == "ATTRIBUTION_ONLY_NO_STEP"
    assert month["required"] == 4
    assert month["available"] == 1
    assert not month["optimizer_step_executed"]
    assert not month["replay_executed"]
    assert month["context_hash_before"] == month["context_hash_after"]
    assert acceptance_runner.calls == 0
    assert acceptance_runner.compare_calls == 3
    assert checkpoint_store.saved[-1]["epoch_index"] == 3
