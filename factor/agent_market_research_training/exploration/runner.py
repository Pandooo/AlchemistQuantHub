"""v1.6 一键阶段编排：多 epoch 首 Fold 到 2022 align 全链可恢复。"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pandas as pd

from .canary import ModelVintageCanary
from .config import ConfigBound, ProjectConfig
from .fixture_dry_run import FixtureDryRun
from .provider_circuit import ProviderCircuitOpenError
from .readiness import ReadinessGate

if TYPE_CHECKING:
    from .initializer import ContextNetworkState

PRE_NEWS_STAGES = (
    "validate",
    "canary",
    "readiness",
    "fixture_dry_run",
    "all",
)
FORMAL_STAGES = (
    "initialize_or_load",
    "train",
    "historical_test",
    "seal",
    "sealed_inference",
    "evaluate",
    "align",
)
ALL_STAGES = (*PRE_NEWS_STAGES, *FORMAL_STAGES)


class RunnerError(RuntimeError):
    """阶段名或阶段对象违反 v1.6 执行合同。"""


@dataclass(frozen=True)
class StageOutcome:
    schema_version: str
    stage: str
    status: str
    exit_code: int
    config_hash: str
    experiment: str
    detail: Mapping[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "stage": self.stage,
            "status": self.status,
            "exit_code": self.exit_code,
            "config_hash": self.config_hash,
            "experiment": self.experiment,
            "detail": dict(self.detail),
        }


@dataclass(frozen=True)
class FormalInitializationResolution:
    """正式初始化状态；embedding 缺失时 state 为 None 且 detail 可直接交接。"""

    state: ContextNetworkState | None
    detail: Mapping[str, Any]


class FormalInitializationCoordinator(ConfigBound):
    """首 Fold train-only 初始化与行为专业化的可恢复协调器。"""

    def run(self, cfg: ProjectConfig) -> Mapping[str, Any]:
        return self.resolve(cfg).detail

    def resolve(
        self,
        cfg: ProjectConfig,
    ) -> FormalInitializationResolution:
        """返回可供 Fold runner 直接消费的 accepted 初始状态。"""

        self.require_config(cfg)
        from .context_network import ContextNetwork
        from .formal_embedding import FormalEmbeddingStore
        from .formal_initialization import FormalInitializationBuilder
        from .formal_specialization import (
            FormalSpecializationRunner,
            SpecializationPending,
            select_specialization_candidate,
        )

        builder = FormalInitializationBuilder(cfg)
        source = builder.load_source(cfg)
        store = FormalEmbeddingStore(
            cfg,
            dataset_hash=source.dataset_hash,
        )
        candidate = select_specialization_candidate(
            cfg,
            dataset_hash=source.dataset_hash,
        )
        initialization_job = builder.prepare_embedding_job(
            cfg,
            source=source,
            store=store,
        )
        if initialization_job.input_count:
            return FormalInitializationResolution(
                state=None,
                detail=_embedding_pending_detail(
                    initialization_job,
                    phase="train_only_initialization_embedding",
                ),
            )
        initialized = builder.initialize(
            cfg,
            source=source,
            store=store,
            candidate_index=candidate.candidate_index,
            candidate_lineage=candidate.lineage(),
        )
        registry = pd.read_parquet(builder.dataset_registry_root / "document_registry.parquet")
        specialized = FormalSpecializationRunner(
            cfg,
            network=ContextNetwork(cfg, embedder=store),
        ).run_or_prepare_embedding(
            cfg,
            source=source,
            registry=registry,
            state=initialized.state,
            store=store,
        )
        if isinstance(specialized, SpecializationPending):
            return FormalInitializationResolution(
                state=None,
                detail={
                    **_embedding_pending_detail(
                        specialized.embedding_job,
                        phase=specialized.stage,
                    ),
                    "probe_count": specialized.probe_count,
                    "repeat_count": specialized.repeat_count,
                    "initial_context_hash": initialized.state.context_hash,
                    "specialization_candidate_index": (candidate.candidate_index),
                    "specialization_candidate_lineage": candidate.lineage(),
                },
            )
        return FormalInitializationResolution(
            state=specialized,
            detail={
                "status": "PASS",
                "dataset_hash": source.dataset_hash,
                "train_rows": len(source.train_rows),
                "initial_context_hash": initialized.state.context_hash,
                "accepted_context_hash": specialized.context_hash,
                "specialization_status": specialized.specialization_status,
                "specialization_candidate_index": candidate.candidate_index,
                "specialization_candidate_lineage": candidate.lineage(),
            },
        )


def _embedding_pending_detail(job: Any, *, phase: str) -> dict[str, Any]:
    return {
        "status": "AWAITING_EMBEDDING",
        "phase": phase,
        "job_id": job.job_id,
        "input_count": job.input_count,
        "reused_count": job.reused_count,
        "input_path": str(Path(job.input_path)),
        "input_bytes": Path(job.input_path).stat().st_size,
    }


class PreNewsRunner(ConfigBound):
    """兼容类名；v1.6 允许显式进入正式 initialize_or_load。"""

    def __init__(
        self,
        cfg: ProjectConfig,
        *,
        readiness_gate: ReadinessGate | Any | None = None,
        fixture_runner: FixtureDryRun | Any | None = None,
        canary_runner: ModelVintageCanary | Any | None = None,
        formal_initializer: FormalInitializationCoordinator | Any | None = None,
        formal_trainer: Any | None = None,
        formal_fold: Any | None = None,
    ) -> None:
        super().__init__(cfg)
        self.readiness_gate = readiness_gate or ReadinessGate(cfg)
        self.fixture_runner = fixture_runner or FixtureDryRun(cfg)
        self.canary_runner = canary_runner or ModelVintageCanary(cfg)
        self.formal_initializer = formal_initializer or FormalInitializationCoordinator(cfg)
        if formal_trainer is None:
            from .formal_training import FormalTrainingCoordinator

            formal_trainer = FormalTrainingCoordinator(
                cfg,
                formal_initializer=self.formal_initializer,
                canary=self.canary_runner,
            )
        self.formal_trainer = formal_trainer
        if formal_fold is None:
            from .formal_fold import FormalFirstFoldCoordinator

            formal_fold = FormalFirstFoldCoordinator(
                cfg,
                formal_initializer=self.formal_initializer,
                formal_trainer=self.formal_trainer,
                canary=self.canary_runner,
            )
        self.formal_fold = formal_fold

    def run(
        self,
        cfg: ProjectConfig,
        *,
        stage: str,
    ) -> StageOutcome:
        self.require_config(cfg)
        if stage not in ALL_STAGES:
            raise RunnerError(f"未知 stage: {stage!r}")
        if stage == "validate":
            return self._outcome(
                cfg,
                stage=stage,
                status="VALID",
                exit_code=0,
                detail={
                    "spec_version": cfg.get("project.spec_version"),
                    "research_only": cfg.get("project.research_only"),
                    "matrix_count": len(cfg.get("data.matrices")),
                    "network_shape": [
                        cfg.get("network.layers"),
                        cfg.get("network.nodes_per_layer"),
                    ],
                },
            )
        if stage == "canary":
            try:
                manifest = self.canary_runner.run(cfg)
            except ProviderCircuitOpenError as exc:
                return self._provider_pause_outcome(cfg, stage, exc)
            return self._outcome(
                cfg,
                stage=stage,
                status="PASS",
                exit_code=0,
                detail={
                    "passed": manifest["passed"],
                    "model_vintage_hash": manifest["model_vintage_hash"],
                    "result_count": len(manifest["results"]),
                },
            )
        if stage == "readiness":
            report = self.readiness_gate.evaluate(cfg)
            return self._readiness_outcome(cfg, stage, report)
        if stage == "fixture_dry_run":
            manifest = self.fixture_runner.run(cfg)
            return self._outcome(
                cfg,
                stage=stage,
                status="PASS",
                exit_code=0,
                detail={
                    "passed": manifest["passed"],
                    "formal_data_consumed": manifest["formal_data_consumed"],
                    "report_plan_hash": manifest["report_plan_hash"],
                    "checkpoint_hash": manifest["checkpoint"]["checkpoint_hash"],
                },
            )

        if stage == "initialize_or_load":
            report = self.readiness_gate.evaluate(cfg)
            if not report.formal_ready:
                return self._formal_blocked_outcome(cfg, stage, report)
            try:
                detail = self.formal_initializer.run(cfg)
            except ProviderCircuitOpenError as exc:
                return self._provider_pause_outcome(cfg, stage, exc)
            status = str(detail.get("status") or "")
            if status == "PASS":
                return self._outcome(
                    cfg,
                    stage=stage,
                    status="PASS",
                    exit_code=0,
                    detail=detail,
                )
            if status == "AWAITING_EMBEDDING":
                return self._outcome(
                    cfg,
                    stage=stage,
                    status=status,
                    exit_code=4,
                    detail=detail,
                )
            raise RunnerError(f"正式初始化返回未知状态: {status!r}")

        if stage == "train":
            report = self.readiness_gate.evaluate(cfg)
            if not report.formal_ready:
                return self._formal_blocked_outcome(cfg, stage, report)
            try:
                detail = self.formal_trainer.run(cfg)
            except ProviderCircuitOpenError as exc:
                return self._provider_pause_outcome(cfg, stage, exc)
            status = str(detail.get("status") or "")
            exit_codes = {
                "TRAIN_COMPLETE": 0,
                "AWAITING_EMBEDDING": 4,
                "AWAITING_MAX_EPOCH_ALIGNMENT": 8,
            }
            if status not in exit_codes:
                raise RunnerError(f"正式训练返回未知状态: {status!r}")
            return self._outcome(
                cfg,
                stage=stage,
                status=status,
                exit_code=exit_codes[status],
                detail=detail,
            )

        if stage in {
            "historical_test",
            "seal",
            "sealed_inference",
            "evaluate",
            "align",
        }:
            report = self.readiness_gate.evaluate(cfg)
            if not report.formal_ready:
                return self._formal_blocked_outcome(cfg, stage, report)
            try:
                detail = self.formal_fold.run_stage(cfg, stage=stage)
            except ProviderCircuitOpenError as exc:
                return self._provider_pause_outcome(cfg, stage, exc)
            status = str(detail.get("status") or "")
            return self._outcome(
                cfg,
                stage=stage,
                status=status,
                exit_code=self._formal_exit_code(status),
                detail=detail,
            )

        report = self.readiness_gate.evaluate(cfg)
        fixture = None
        if stage == "all":
            fixture = self.fixture_runner.run(cfg)
        if not report.formal_ready:
            return self._outcome(
                cfg,
                stage=stage,
                status="BLOCKED_BEFORE_FORMAL_TRAIN",
                exit_code=2,
                detail={
                    "formal_ready": False,
                    "blockers": [
                        {
                            "check_id": item.check_id,
                            "status": item.status,
                            "detail": item.detail,
                        }
                        for item in report.blockers
                    ],
                    "fixture_passed": (fixture["passed"] if fixture is not None else None),
                    "formal_training_started": False,
                },
            )
        try:
            self.canary_runner.run(cfg)
            detail = self.formal_fold.run_stage(cfg, stage="align")
        except ProviderCircuitOpenError as exc:
            return self._provider_pause_outcome(cfg, stage, exc)
        status = str(detail.get("status") or "")
        return self._outcome(
            cfg,
            stage=stage,
            status=status,
            exit_code=self._formal_exit_code(status),
            detail={
                **dict(detail),
                "formal_ready": True,
                "fixture_passed": (fixture["passed"] if fixture is not None else None),
            },
        )

    @staticmethod
    def _formal_exit_code(status: str) -> int:
        if status == "AWAITING_PROVIDER_RECOVERY":
            return 9
        if status == "AWAITING_EMBEDDING":
            return 4
        if status == "AWAITING_MAX_EPOCH_ALIGNMENT":
            return 8
        if status in {
            "HISTORICAL_TEST_REJECTED",
            "HISTORICAL_TEST_INCONCLUSIVE",
        }:
            return 7
        if status in {
            "HISTORICAL_TEST_ACCEPTED",
            "ANNUAL_CHECKPOINT_ACCEPTED",
            "SEALED_INFERENCE_COMPLETE",
            "SEALED_EVALUATION_COMPLETE",
            "AWAITING_POST_2022_ALIGNMENT",
        }:
            return 0
        raise RunnerError(f"正式 Fold 返回未知状态: {status!r}")

    def _provider_pause_outcome(
        self,
        cfg: ProjectConfig,
        stage: str,
        exc: ProviderCircuitOpenError,
    ) -> StageOutcome:
        return self._outcome(
            cfg,
            stage=stage,
            status="AWAITING_PROVIDER_RECOVERY",
            exit_code=9,
            detail={
                **dict(exc.detail),
                "formal_training_restarted_from_scratch": False,
                "completed_results_discarded": False,
            },
        )

    def _formal_blocked_outcome(
        self,
        cfg: ProjectConfig,
        stage: str,
        report: Any,
    ) -> StageOutcome:
        return self._outcome(
            cfg,
            stage=stage,
            status="BLOCKED_BEFORE_FORMAL_TRAIN",
            exit_code=2,
            detail={
                "formal_ready": False,
                "blockers": [
                    {
                        "check_id": item.check_id,
                        "status": item.status,
                        "detail": item.detail,
                    }
                    for item in report.blockers
                ],
                "formal_training_started": False,
            },
        )

    def _readiness_outcome(
        self,
        cfg: ProjectConfig,
        stage: str,
        report: Any,
    ) -> StageOutcome:
        return self._outcome(
            cfg,
            stage=stage,
            status="READY" if report.formal_ready else "BLOCKED",
            exit_code=0,
            detail=report.to_dict(),
        )

    @staticmethod
    def _outcome(
        cfg: ProjectConfig,
        *,
        stage: str,
        status: str,
        exit_code: int,
        detail: Mapping[str, Any],
    ) -> StageOutcome:
        return StageOutcome(
            schema_version="agent_context_network_stage_outcome.v1.6",
            stage=stage,
            status=status,
            exit_code=exit_code,
            config_hash=cfg.config_hash,
            experiment=cfg.experiment,
            detail=detail,
        )
