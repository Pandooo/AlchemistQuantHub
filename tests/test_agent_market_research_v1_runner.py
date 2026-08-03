from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from factor.panyue.agent_market_research_training.exploration.config import (
    load_project_config,
)
from factor.panyue.agent_market_research_training.exploration.runner import (
    PreNewsRunner,
)

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "factor/panyue/agent_market_research_training/config.yaml"


class FakeReadiness:
    def evaluate(self, cfg):
        del cfg
        blocker = SimpleNamespace(
            check_id="matrix.title",
            status="MISSING_METADATA",
            detail="fixture missing title matrix",
        )
        return SimpleNamespace(
            formal_ready=False,
            blockers=(blocker,),
            to_dict=lambda: {
                "formal_ready": False,
                "blockers": [
                    {
                        "check_id": blocker.check_id,
                        "status": blocker.status,
                        "detail": blocker.detail,
                    }
                ],
            },
        )


class FakeFixture:
    def run(self, cfg):
        del cfg
        return {
            "passed": True,
            "formal_data_consumed": False,
            "report_plan_hash": "a" * 64,
            "checkpoint": {"checkpoint_hash": "b" * 64},
        }


class ReadyReadiness:
    def evaluate(self, cfg):
        del cfg
        return SimpleNamespace(
            formal_ready=True,
            blockers=tuple(),
            to_dict=lambda: {"formal_ready": True, "blockers": []},
        )


class FakeFormalInitializer:
    def run(self, cfg):
        del cfg
        return {
            "status": "AWAITING_EMBEDDING",
            "phase": "behavior_embedding",
            "job_id": "d" * 64,
            "input_count": 12,
        }


class FakeFormalTrainer:
    def run(self, cfg):
        del cfg
        return {
            "status": "TRAIN_COMPLETE",
            "completed_months": 61,
        }


class FakeCanary:
    def run(self, cfg):
        del cfg
        return {
            "passed": True,
            "model_vintage_hash": "c" * 64,
            "results": [{}, {}, {}],
        }


class FakeFormalFold:
    def __init__(self) -> None:
        self.calls = []

    def run_stage(self, cfg, *, stage):
        del cfg
        self.calls.append(stage)
        return {
            "status": (
                "HISTORICAL_TEST_ACCEPTED"
                if stage == "historical_test"
                else "AWAITING_POST_2022_ALIGNMENT"
            ),
            "stage": stage,
        }


def _runner(cfg):
    return PreNewsRunner(
        cfg,
        readiness_gate=FakeReadiness(),
        fixture_runner=FakeFixture(),
        canary_runner=FakeCanary(),
    )


def test_all_runs_fixture_then_stops_before_formal_training() -> None:
    cfg = load_project_config(CONFIG)
    outcome = _runner(cfg).run(cfg, stage="all")

    assert outcome.status == "BLOCKED_BEFORE_FORMAL_TRAIN"
    assert outcome.exit_code == 2
    assert outcome.detail["fixture_passed"]
    assert not outcome.detail["formal_training_started"]


def test_individual_pre_news_stages_are_explicit() -> None:
    cfg = load_project_config(CONFIG)
    runner = _runner(cfg)

    assert runner.run(cfg, stage="validate").status == "VALID"
    assert runner.run(cfg, stage="canary").status == "PASS"
    assert runner.run(cfg, stage="readiness").status == "BLOCKED"
    assert runner.run(cfg, stage="fixture_dry_run").status == "PASS"


def test_initialize_or_load_returns_explicit_embedding_handoff() -> None:
    cfg = load_project_config(CONFIG)
    outcome = PreNewsRunner(
        cfg,
        readiness_gate=ReadyReadiness(),
        fixture_runner=FakeFixture(),
        canary_runner=FakeCanary(),
        formal_initializer=FakeFormalInitializer(),
    ).run(cfg, stage="initialize_or_load")

    assert outcome.status == "AWAITING_EMBEDDING"
    assert outcome.exit_code == 4
    assert outcome.detail["phase"] == "behavior_embedding"


def test_train_routes_to_formal_monthly_coordinator() -> None:
    cfg = load_project_config(CONFIG)
    outcome = PreNewsRunner(
        cfg,
        readiness_gate=ReadyReadiness(),
        fixture_runner=FakeFixture(),
        canary_runner=FakeCanary(),
        formal_initializer=FakeFormalInitializer(),
        formal_trainer=FakeFormalTrainer(),
    ).run(cfg, stage="train")

    assert outcome.status == "TRAIN_COMPLETE"
    assert outcome.exit_code == 0
    assert outcome.detail["completed_months"] == 61


def test_later_formal_stage_routes_to_first_fold_coordinator() -> None:
    cfg = load_project_config(CONFIG)
    fold = FakeFormalFold()
    outcome = PreNewsRunner(
        cfg,
        readiness_gate=ReadyReadiness(),
        fixture_runner=FakeFixture(),
        canary_runner=FakeCanary(),
        formal_initializer=FakeFormalInitializer(),
        formal_trainer=FakeFormalTrainer(),
        formal_fold=fold,
    ).run(cfg, stage="historical_test")

    assert outcome.status == "HISTORICAL_TEST_ACCEPTED"
    assert outcome.exit_code == 0
    assert fold.calls == ["historical_test"]


def test_all_runs_through_align_and_stops_before_2023() -> None:
    cfg = load_project_config(CONFIG)
    fold = FakeFormalFold()
    outcome = PreNewsRunner(
        cfg,
        readiness_gate=ReadyReadiness(),
        fixture_runner=FakeFixture(),
        canary_runner=FakeCanary(),
        formal_initializer=FakeFormalInitializer(),
        formal_trainer=FakeFormalTrainer(),
        formal_fold=fold,
    ).run(cfg, stage="all")

    assert outcome.status == "AWAITING_POST_2022_ALIGNMENT"
    assert outcome.exit_code == 0
    assert outcome.detail["fixture_passed"]
    assert fold.calls == ["align"]
