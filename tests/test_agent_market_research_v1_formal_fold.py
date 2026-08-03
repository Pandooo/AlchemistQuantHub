from __future__ import annotations

from collections import OrderedDict
from pathlib import Path
from types import SimpleNamespace

import pytest

from factor.panyue.agent_market_research_training.exploration.config import (
    load_project_config,
)
from factor.panyue.agent_market_research_training.exploration.formal_acceptance import (
    FormalStateComparisonResult,
)
from factor.panyue.agent_market_research_training.exploration.formal_corpus import (
    FormalSample,
)
from factor.panyue.agent_market_research_training.exploration.formal_fold import (
    FormalFirstFoldCoordinator,
    FormalFoldResolution,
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
            vector=tuple(
                1.0 if position == index % 8 else 0.0 for position in range(8)
            ),
        )
        for index in range(16)
    ]


def _states(cfg):
    initial = PromptInitializer(cfg).initialize(
        cfg,
        dataset_hash="a" * 64,
        topic_registry_version="b" * 64,
        embedding_model="fixture_hash_embedding.v1",
        layer_1_records=_records("input"),
        layer_2_records=_records("target"),
        fixture_mode=True,
    )
    trained = initial.replace_node(
        initial.require_node("layer2_node01").with_rule("提高证据覆盖并检查边界。")
    )
    return initial, trained


def _sample(index: int, *, split: str) -> FormalSample:
    return FormalSample(
        document_id=f"doc:{index}",
        publish_ts=f"2022-01-{index + 1:02d} 12:00:00",
        primary_topic_code=f"TOPIC_{index % 2}",
        secondary_topic_code=None,
        split=split,
        feature_pack={"sections": {}},
    )


class FakeInitializer:
    def __init__(self, state) -> None:
        self.state = state

    def resolve(self, cfg):
        del cfg
        return SimpleNamespace(state=self.state, detail={"status": "PASS"})


class FakeTrainer:
    def __init__(self, state) -> None:
        self.state = state

    def resolve(self, cfg):
        del cfg
        return SimpleNamespace(
            state=self.state,
            detail={
                "status": "TRAIN_COMPLETE",
                "accepted_month_steps": 2,
                "month_records": [
                    {
                        "batch_id": "2021-05",
                        "tool_audit_ledger_hash": "1" * 64,
                    },
                    {
                        "batch_id": "2021-06",
                        "tool_audit_ledger_hash": "2" * 64,
                    },
                ],
            },
        )


class FakeCanary:
    def load_manifest(self, cfg):
        del cfg
        return {
            "model_vintage_hash": "c" * 64,
            "results": [
                {"tool_contract_hash": "d" * 64},
                {"tool_contract_hash": "d" * 64},
            ],
        }


class FakeCorpus:
    dataset_hash = "a" * 64

    def __init__(self) -> None:
        self.historical = tuple(
            _sample(index, split="historical_test") for index in range(4)
        )
        self.sealed = tuple(
            _sample(index, split="sealed_validation") for index in range(2)
        )

    def samples(self, cfg, *, split):
        del cfg
        return self.historical if split == "historical_test" else self.sealed

    def monthly_batches(self, cfg, *, split):
        del cfg
        assert split == "sealed_validation"
        return OrderedDict({"2022-01": self.sealed})


class FakeAcceptance:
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
    ):
        del cfg, model_vintage_hash
        acceptance = CheckpointAcceptance(
            verdict="ACCEPTED",
            mean_delta_total=-0.1,
            ci_lower=-0.2,
            ci_upper=-0.01,
            component_mean_delta={"fit": -0.1, "residual": 0.0, "orth": 0.0},
            severe_failure_rate_delta=0.0,
            hard_gates_passed=True,
            observation_count=len(samples) * 3,
        )
        return FormalStateComparisonResult(
            schema_version="formal_state_comparison.v1.4",
            batch_id=batch_id,
            candidate_id=candidate_id,
            baseline_state=baseline_state,
            candidate_state=candidate_state.with_beta_behavior_centers(
                [[1.0] + [0.0] * 7 for _ in range(4)]
            ),
            acceptance=acceptance,
            hard_gates={"schema": True, "pit": True},
            sample_count=len(samples),
            repeats=3,
            baseline_tool_audit_ledger_hash="e" * 64,
            candidate_tool_audit_ledger_hash="f" * 64,
            comparison_hash="9" * 64,
        )


class FakeCheckpointStore:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.saved = None

    def save_checkpoint(self, cfg, **kwargs):
        del cfg
        self.saved = kwargs
        path = self.root / "ctx_annual_fixture"
        path.mkdir(parents=True)
        return path, "8" * 64


def test_historical_test_and_seal_create_first_annual_checkpoint(tmp_path) -> None:
    cfg = load_project_config(CONFIG)
    initial, trained = _states(cfg)
    checkpoint = FakeCheckpointStore(tmp_path / "checkpoints")
    coordinator = FormalFirstFoldCoordinator(
        cfg,
        formal_initializer=FakeInitializer(initial),
        formal_trainer=FakeTrainer(trained),
        canary=FakeCanary(),
        corpus=FakeCorpus(),
        acceptance_runner=FakeAcceptance(),
        batch_runner=SimpleNamespace(),
        checkpoint_store=checkpoint,
        matrix_version_resolver=lambda cfg: {"title": "7" * 64},
        output_root=tmp_path / "fold",
        align_report_path=tmp_path / "ALIGN_REPORT.md",
    )

    historical = coordinator.resolve_historical_test(cfg)
    sealed = coordinator.resolve_seal(cfg)

    assert historical.detail["status"] == "HISTORICAL_TEST_ACCEPTED"
    assert sealed.detail["status"] == "ANNUAL_CHECKPOINT_ACCEPTED"
    assert sealed.detail["serving_year"] == 2022
    assert checkpoint.saved["checkpoint_role"] == "annual_accepted"
    assert checkpoint.saved["serving_year"] == 2022
    assert checkpoint.saved["parent_checkpoint_id"] is None
    assert checkpoint.saved["optimizer_step"] == 2
    assert checkpoint.saved["tool_contract_hash"] == "d" * 64


class FakeBusinessScore:
    def __init__(self, value: float) -> None:
        self.value = value

    def to_dict(self):
        return {
            "schema_version": "business_score_card.v1.4",
            "config_hash": "fixture",
            "data_coverage": self.value,
            "logic_reconstruction": self.value + 0.1,
            "core_conflict": self.value + 0.2,
            "causal_edge": self.value,
            "complete_chain": self.value,
            "condition_and_failure": self.value,
            "total": self.value + 0.15,
            "target_counts": {},
            "matched_target_counts": {},
            "score_hash": "0" * 64,
        }


class FakeBatchRunner:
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
        assert stage == "sealed_inference"
        assert not allow_backward
        evaluations = []
        for index, sample in enumerate(samples):
            value = 0.2 + index * 0.2
            evaluations.append(
                SimpleNamespace(
                    sample=sample,
                    trace=SimpleNamespace(trace_hash=str(index) * 64),
                    plan=SimpleNamespace(plan_hash=str(index + 1) * 64),
                    evaluation_hash=str(index + 2) * 64,
                    gradients=tuple(),
                    loss=SimpleNamespace(
                        fit=value,
                        residual=value + 0.1,
                        orth=value + 0.2,
                        total=value + 0.3,
                        precision=value,
                        recall=value + 0.1,
                        f1_symmetric=value + 0.05,
                    ),
                    business_score=FakeBusinessScore(value),
                )
            )
        return SimpleNamespace(
            state=state,
            evaluations=tuple(evaluations),
            batch_hash="3" * 64,
            tool_audit_ledger_hash="4" * 64,
        )


class SealedCoordinator(FormalFirstFoldCoordinator):
    def __init__(self, *args, sealed_state, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.sealed_state = sealed_state

    def resolve_seal(self, cfg):
        del cfg
        return FormalFoldResolution(
            state=self.sealed_state,
            detail={
                "status": "ANNUAL_CHECKPOINT_ACCEPTED",
                "checkpoint_id": "ctx_annual_fixture",
                "checkpoint_hash": "8" * 64,
            },
        )


def test_sealed_inference_statistics_and_align_stop_are_immutable(tmp_path) -> None:
    cfg = load_project_config(CONFIG)
    _, trained = _states(cfg)
    state = trained.with_beta_behavior_centers(
        [[1.0] + [0.0] * 7 for _ in range(4)]
    )
    align_path = tmp_path / "ALIGN_REPORT.md"
    coordinator = SealedCoordinator(
        cfg,
        sealed_state=state,
        canary=FakeCanary(),
        corpus=FakeCorpus(),
        acceptance_runner=SimpleNamespace(),
        batch_runner=FakeBatchRunner(),
        output_root=tmp_path / "fold",
        align_report_path=align_path,
    )

    result = coordinator.resolve_align(cfg)

    assert result.detail["status"] == "AWAITING_POST_2022_ALIGNMENT"
    assert result.detail["sample_count"] == 2
    assert not result.detail["next_fold_started"]
    assert align_path.is_file()
    report = align_path.read_text(encoding="utf-8")
    assert "sealed samples: `2`" in report
    assert "2023 Fold" in report
    statistics = coordinator.resolve_evaluate(cfg).detail
    assert statistics["context_update_count"] == 0
    assert statistics["gradient_count"] == 0
    assert statistics["overall"]["loss.total"]["mean"] == pytest.approx(0.6)
