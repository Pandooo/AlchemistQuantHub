"""Agent Market Research Training v3 单一配置阶段入口。"""

from __future__ import annotations

import argparse
import hashlib
import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from factor.panyue.agent_market_research_training.exploration.v3_alignment import (
    V3AlignmentRunner,
)
from factor.panyue.agent_market_research_training.exploration.v3_approval import (
    V3ApprovalManager,
)
from factor.panyue.agent_market_research_training.exploration.v3_backward import (
    V3BackwardWorkflow,
)
from factor.panyue.agent_market_research_training.exploration.v3_business import (
    V3BusinessEvaluator,
)
from factor.panyue.agent_market_research_training.exploration.v3_canary import (
    V3RealCanaryRunner,
)
from factor.panyue.agent_market_research_training.exploration.v3_checkpoint import (
    V3CheckpointManager,
)
from factor.panyue.agent_market_research_training.exploration.v3_config import (
    V3ProjectConfig,
    load_v3_config,
)
from factor.panyue.agent_market_research_training.exploration.v3_fixture import (
    V3FixtureRunner,
)
from factor.panyue.agent_market_research_training.exploration.v3_inference import (
    V3SealedInferenceRunner,
)
from factor.panyue.agent_market_research_training.exploration.v3_loss import (
    V3LossEngine,
)
from factor.panyue.agent_market_research_training.exploration.v3_preflight import (
    V3PreflightResult,
    V3PreflightRunner,
)
from factor.panyue.agent_market_research_training.exploration.v3_rule_migration import (
    V3RuleMigration,
)
from factor.panyue.agent_market_research_training.exploration.v3_runtime import (
    V3CodexRuntime,
)
from factor.panyue.agent_market_research_training.exploration.v3_sandbox import (
    V3PitSandbox,
)
from factor.panyue.agent_market_research_training.exploration.v3_schema import (
    V3NativeSchemaCompiler,
)
from factor.panyue.agent_market_research_training.exploration.v3_statistics import (
    V3AnnualStatistics,
)
from factor.panyue.agent_market_research_training.exploration.v3_training import (
    V3FirstFoldTrainer,
    V3WindowExecutor,
)
from factor.panyue.agent_market_research_training.exploration.v3_workflow import (
    V3ForwardWorkflow,
)

STAGES = (
    "readiness",
    "preflight-through-alignment",
    "train-through-2022",
)


class V3RunError(RuntimeError):
    """阶段、前置产物或人工批准合同失败。"""


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def _hash_json(value: Any) -> str:
    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _read_hashed_report(
    path: Path,
    *,
    label: str,
    hash_field: str,
    config_hash: str,
    expected_status: str,
) -> dict[str, Any]:
    if not path.is_file():
        raise V3RunError(f"{label} 不存在: {path}")
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise V3RunError(f"{label} JSON 非法: {path}") from exc
    if not isinstance(value, dict):
        raise V3RunError(f"{label} 顶层必须为对象")
    observed_hash = str(value.get(hash_field) or "")
    unsigned = dict(value)
    unsigned.pop(hash_field, None)
    if observed_hash != _hash_json(unsigned):
        raise V3RunError(f"{label} hash 校验失败")
    if value.get("config_hash") != config_hash:
        raise V3RunError(f"{label} config_hash 漂移")
    if value.get("status") != expected_status:
        raise V3RunError(f"{label} status 未通过: {value.get('status')}")
    return value


def _readiness_summary(
    cfg: V3ProjectConfig,
    preflight: V3PreflightResult,
) -> dict[str, Any]:
    cfg.require_hash(cfg.config_hash)
    status = preflight.status_report
    return {
        "schema_version": "v3_stage_result.v1",
        "stage": "readiness",
        "status": "PASS",
        "config_hash": cfg.config_hash,
        "dataset_hash": status["dataset_hash"],
        "teacher_migration_manifest_hash": status[
            "teacher_migration_manifest_hash"
        ],
        "ready_window_count": status["ready_window_count"],
        "skipped_window_count": status["skipped_window_count"],
        "data_readiness_report_hash": status["data_readiness_report_hash"],
        "embedding_compatibility_report_hash": status[
            "embedding_compatibility_report_hash"
        ],
        "formal_training_started": False,
    }


def _run_preflight_through_alignment(
    cfg: V3ProjectConfig,
    preflight: V3PreflightResult,
) -> dict[str, Any]:
    cfg.require_hash(cfg.config_hash)
    migration = V3RuleMigration(cfg).migrate(
        cfg,
        teacher_assets=preflight.data_manager.teacher_migration(cfg),
        embedder=preflight.embedder,
    )
    fixture_runner = V3FixtureRunner(cfg)
    fixture_path = fixture_runner.output_path(cfg)
    if fixture_path.is_file():
        fixture_report = _read_hashed_report(
            fixture_path,
            label="28-gate fixture",
            hash_field="report_hash",
            config_hash=cfg.config_hash,
            expected_status="V3_FIXTURE_PASSED",
        )
        if (
            fixture_report.get("embedding_compatibility_hash")
            != preflight.embedding_report["report_hash"]
            or fixture_report.get("rule_migration_manifest_hash")
            != migration.manifest_hash
        ):
            raise V3RunError("既有 fixture 的 preflight/migration 身份漂移")
    else:
        fixture_report = fixture_runner.run(
            cfg,
            initial_prompt_state=migration.prompt_state,
            dataset_hash=str(preflight.readiness_report["dataset_hash"]),
            teacher_migration_hash=str(
                preflight.readiness_report["teacher_migration"][
                    "migration_manifest_hash"
                ]
            ),
            embedding_compatibility=preflight.embedding_report,
            rule_migration_manifest=migration.manifest,
        ).report

    canary_runner = V3RealCanaryRunner(cfg)
    canary_path = canary_runner.output_path(cfg)
    if canary_path.is_file():
        canary_report = _read_hashed_report(
            canary_path,
            label="real Luna/Sol canary",
            hash_field="report_hash",
            config_hash=cfg.config_hash,
            expected_status="V3_REAL_CANARY_PASSED",
        )
        if (
            canary_report.get("fixture_report_hash")
            != fixture_report["report_hash"]
            or canary_report.get("rule_migration_manifest_hash")
            != migration.manifest_hash
            or canary_report.get("prompt_context_hash")
            != migration.prompt_state.context_hash
        ):
            raise V3RunError("既有 real canary 的 fixture/migration/Prompt 身份漂移")
    else:
        canary_report = canary_runner.run(
            cfg,
            prompt_state=migration.prompt_state,
            embedder=preflight.embedder,
            fixture_report=fixture_report,
            rule_migration_manifest_hash=migration.manifest_hash,
        ).report

    alignment = V3AlignmentRunner(cfg).run(
        cfg,
        readiness_report=preflight.readiness_report,
        embedding_report=preflight.embedding_report,
        preflight_report=preflight.status_report,
        migration_manifest=migration.manifest,
        fixture_report=fixture_report,
        canary_report=canary_report,
    )
    alignment_manifest = _read_hashed_report(
        alignment.manifest_path,
        label="v3 alignment manifest",
        hash_field="manifest_hash",
        config_hash=cfg.config_hash,
        expected_status=alignment.status,
    )
    return {
        "schema_version": "v3_stage_result.v1",
        "stage": "preflight-through-alignment",
        "status": alignment.status,
        "config_hash": cfg.config_hash,
        "preflight_report_hash": preflight.status_report["report_hash"],
        "rule_migration_manifest_hash": migration.manifest_hash,
        "fixture_report_hash": fixture_report["report_hash"],
        "sandbox_canary_hash": fixture_report["sandbox_canary_hash"],
        "codex_canary_hash": canary_report["report_hash"],
        "align_report_hash": alignment.report_hash,
        "align_report_path": str(alignment.report_path),
        "alignment_manifest_hash": alignment.manifest_hash,
        "alignment_manifest_path": str(alignment.manifest_path),
        "spec_hash": alignment_manifest["spec_hash"],
        "formal_training_started": False,
        "approval_artifact_written": False,
    }


def _approval_path(cfg: V3ProjectConfig) -> Path:
    cfg.require_hash(cfg.config_hash)
    return V3ApprovalManager(cfg).path(cfg)


def _approval_bindings(
    cfg: V3ProjectConfig,
    alignment: dict[str, Any],
) -> dict[str, str]:
    cfg.require_hash(cfg.config_hash)
    return {
        "spec_hash": str(alignment["spec_hash"]),
        "config_hash": cfg.config_hash,
        "fixture_report_hash": str(alignment["fixture_report_hash"]),
        "sandbox_canary_hash": str(alignment["sandbox_canary_hash"]),
        "codex_canary_hash": str(alignment["codex_canary_hash"]),
        "align_report_hash": str(alignment["align_report_hash"]),
    }


def _train_through_2022(
    cfg: V3ProjectConfig,
    *,
    preflight: V3PreflightResult,
    alignment: dict[str, Any],
) -> dict[str, Any]:
    cfg.require_hash(cfg.config_hash)
    approval_path = _approval_path(cfg)
    if not approval_path.is_file():
        return {
            "schema_version": "v3_stage_result.v1",
            "stage": "train-through-2022",
            "status": str(cfg.get(cfg, "project.pre_training_stop_status")),
            "config_hash": cfg.config_hash,
            "approval_artifact_path": str(approval_path),
            "approval_artifact_written": False,
            "formal_training_started": False,
        }
    approval = V3ApprovalManager(cfg).load_and_validate(
        cfg,
        expected_bindings=_approval_bindings(cfg, alignment),
        expected_alignment_manifest_hash=str(
            alignment["alignment_manifest_hash"]
        ),
    )
    migration = V3RuleMigration(cfg).migrate(
        cfg,
        teacher_assets=preflight.data_manager.teacher_migration(cfg),
        embedder=preflight.embedder,
    )
    teacher = preflight.readiness_report["teacher_migration"]
    schemas = V3NativeSchemaCompiler(cfg)
    sandbox = V3PitSandbox(cfg)
    runtime = V3CodexRuntime(
        cfg,
        sandbox=sandbox,
        schema_compiler=schemas,
    )
    forward = V3ForwardWorkflow(
        cfg,
        sandbox=sandbox,
        schemas=schemas,
        runtime=runtime,
    )
    backward = V3BackwardWorkflow(
        cfg,
        sandbox=sandbox,
        schemas=schemas,
        runtime=runtime,
    )
    executor = V3WindowExecutor(
        cfg,
        forward=forward,
        loss=V3LossEngine(cfg),
        backward=backward,
    )
    checkpoint = V3CheckpointManager(
        cfg,
        dataset_hash=str(preflight.readiness_report["dataset_hash"]),
        teacher_hash=str(teacher["teacher_atom_identity_hash"]),
        embedding_manifest_hash=str(preflight.embedding_report["report_hash"]),
        rule_migration_manifest_hash=migration.manifest_hash,
        schema_compiler=schemas,
    )
    business = V3BusinessEvaluator(cfg, embedder=preflight.embedder)
    trainer = V3FirstFoldTrainer(
        cfg,
        executor=executor,
        data_provider=preflight.data_manager,
        checkpoint=checkpoint,
        embedder=preflight.embedder,
        business_evaluator=business,
    )
    annual = trainer.train_first_fold(
        cfg,
        initial_prompt_state=migration.prompt_state,
        approval_artifact_hash=str(approval["artifact_hash"]),
        migration_manifest_hash=migration.manifest_hash,
    )
    if annual.get("status") != "V3_ANNUAL_CHECKPOINT_ACCEPTED":
        return {
            "schema_version": "v3_stage_result.v1",
            "stage": "train-through-2022",
            "status": str(annual.get("status")),
            "config_hash": cfg.config_hash,
            "run_identity_hash": checkpoint.identity_hash,
            "run_root": str(checkpoint.root),
            "approval_artifact_hash": str(approval["artifact_hash"]),
            "formal_training_started": True,
            "annual_checkpoint_accepted": False,
            "inference_started": False,
        }
    inference = V3SealedInferenceRunner(
        cfg,
        executor=executor,
        data_provider=preflight.data_manager,
        checkpoint=checkpoint,
        embedder=preflight.embedder,
        business_evaluator=business,
    ).infer_2022(
        cfg,
        approval_artifact_hash=str(approval["artifact_hash"]),
        annual_checkpoint=annual,
    )
    statistics = V3AnnualStatistics(
        cfg,
        checkpoint=checkpoint,
    ).build_2022(cfg, inference_state=inference)
    return {
        "schema_version": "v3_stage_result.v1",
        "stage": "train-through-2022",
        "status": str(statistics["status"]),
        "config_hash": cfg.config_hash,
        "run_identity_hash": checkpoint.identity_hash,
        "run_root": str(checkpoint.root),
        "approval_artifact_hash": str(approval["artifact_hash"]),
        "formal_training_started": True,
        "annual_checkpoint_accepted": True,
        "annual_checkpoint_path": str(checkpoint.annual_checkpoint_path(cfg)),
        "inference_status": str(inference["status"]),
        "inference_month_count": len(inference["monthly_traces"]),
        "statistics_hash": str(statistics["statistics_hash"]),
        "statistics_path": str(checkpoint.root / "statistics_2022.v3.json"),
    }


def run_stage(
    cfg: V3ProjectConfig,
    *,
    stage: str,
) -> dict[str, Any]:
    cfg.require_hash(cfg.config_hash)
    preflight = V3PreflightRunner(cfg).run(cfg)
    if stage == "readiness":
        return _readiness_summary(cfg, preflight)
    if stage == "preflight-through-alignment":
        return _run_preflight_through_alignment(cfg, preflight)
    if stage == "train-through-2022":
        alignment = _run_preflight_through_alignment(cfg, preflight)
        return _train_through_2022(
            cfg,
            preflight=preflight,
            alignment=alignment,
        )
    raise V3RunError(f"未知 stage: {stage}")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--stage", choices=STAGES, required=True)
    parser.add_argument("--experiment")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    cfg = load_v3_config(
        None,
        args.config,
        experiment=args.experiment,
    )
    result = run_stage(cfg, stage=str(args.stage))
    print(
        json.dumps(
            result,
            ensure_ascii=False,
            sort_keys=True,
            indent=2,
            allow_nan=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
