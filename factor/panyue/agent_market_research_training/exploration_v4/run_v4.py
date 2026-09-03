"""Agent Market Research Training v4 单一配置阶段入口。"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shlex
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from dataclasses import asdict
from pathlib import Path
from typing import Any

from factor.panyue.agent_market_research_training.exploration_v4.approval import (
    V4ApprovalManager,
)
from factor.panyue.agent_market_research_training.exploration_v4.config import (
    V4ProjectConfig,
    load_v4_config,
)
from factor.panyue.agent_market_research_training.exploration_v4.data import (
    V4DataManager,
)
from factor.panyue.agent_market_research_training.exploration_v4.fixture import (
    V4FixtureRunner,
)
from factor.panyue.agent_market_research_training.exploration_v4.formal import (
    V4RealCanaryRunner,
    V4TrainThrough2022Controller,
)
from factor.panyue.agent_market_research_training.exploration_v4.lineage import (
    V4ConfigLineage,
)
from factor.panyue.agent_market_research_training.exploration_v4.node_runtime import (
    V4NodeRuntime,
)
from factor.panyue.agent_market_research_training.exploration_v4.preflight import (
    V4PreflightCoordinator,
)
from factor.panyue.agent_market_research_training.exploration_v4.projection import (
    V4MatrixProjectionPublisher,
)
from factor.panyue.agent_market_research_training.exploration_v4.runtime import (
    V4LedgeredRuntime,
    v4_ledger_protocol_hash,
)
from factor.panyue.agent_market_research_training.exploration_v4.topic_embedding_audit import (
    V4TopicEmbeddingAudit,
)
from factor.panyue.agent_market_research_training.exploration_v4.topic_heldout import (
    V4HeldoutTopicClassifier,
)
from factor.panyue.agent_market_research_training.exploration_v4.topic_registry import (
    V4TopicAggregationPipeline,
)
from quant_core.runtime import resolve_cache_dir

STAGES = (
    "lineage-freeze",
    "lineage-rebind",
    "matrix-projection",
    "topic-audit",
    "topic-canary",
    "topic-registry",
    "topic-embedding-prepare",
    "topic-embedding-freeze",
    "topic-heldout-classification",
    "data-coverage",
    "matrix-audit",
    "preflight-through-alignment",
    "architecture-audit",
    "runtime-audit",
    "runtime-canary",
    "fixture",
    "real-canary",
    "cp5-evidence",
    "train-through-2022",
)


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _hash_json(value: Any) -> str:
    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _atomic_json(path: Path, value: dict[str, Any]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump(
                value,
                handle,
                ensure_ascii=False,
                sort_keys=True,
                indent=2,
            )
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    except Exception:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise
    return path


def _cp5_evidence(
    cfg: V4ProjectConfig,
    path: str | Path,
) -> dict[str, Any]:
    source = Path(path).expanduser().resolve()
    if not source.is_file():
        raise ValueError(f"CP5 expected evidence manifest 不存在: {source}")
    payload = json.loads(source.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("CP5 expected evidence manifest 顶层必须为 object")
    if payload.get("schema_version") != "v4_cp5_expected_evidence.v1":
        raise ValueError("CP5 expected evidence manifest schema 漂移")
    if payload.get("config_hash") != cfg.config_hash:
        raise ValueError("CP5 expected evidence manifest config 漂移")
    expected = str(payload.get("evidence_manifest_hash") or "")
    core = dict(payload)
    core.pop("evidence_manifest_hash", None)
    if expected != _hash_json(core):
        raise ValueError("CP5 expected evidence manifest hash 漂移")
    evidence = payload.get("evidence")
    if not isinstance(evidence, dict):
        raise ValueError("CP5 expected evidence manifest 缺 evidence")
    return dict(evidence)


def _stage_result(
    cfg: V4ProjectConfig,
    *,
    stage: str,
    result: dict[str, Any],
) -> dict[str, Any]:
    cfg.require_same(cfg)
    return {
        "schema_version": "v4_stage_result.v1",
        "stage": stage,
        "config_hash": cfg.config_hash,
        "result": result,
    }


def run_stage(
    cfg: V4ProjectConfig,
    *,
    stage: str,
    align_report: str | Path | None = None,
    fixture_result: str | Path | None = None,
    runtime_canary_result: str | Path | None = None,
    real_canary_result: str | Path | None = None,
    cp5_evidence_manifest: str | Path | None = None,
) -> dict[str, Any]:
    cfg.require_same(cfg)
    V4ApprovalManager(cfg).verify_cp0(cfg)
    fixture = V4FixtureRunner(cfg)
    if stage == "lineage-freeze":
        return _stage_result(
            cfg,
            stage=stage,
            result=V4ConfigLineage(cfg).freeze(cfg),
        )
    if stage == "lineage-rebind":
        return _stage_result(
            cfg,
            stage=stage,
            result=V4ConfigLineage(cfg).rebind(cfg),
        )
    if stage == "matrix-projection":
        return _stage_result(
            cfg,
            stage=stage,
            result=V4MatrixProjectionPublisher(cfg).publish(cfg),
        )
    if stage == "data-coverage":
        return _stage_result(
            cfg,
            stage=stage,
            result=V4DataManager(cfg).coverage_audit(cfg),
        )
    if stage == "matrix-audit":
        return _stage_result(
            cfg,
            stage=stage,
            result=V4DataManager(cfg).output_matrix_audit(cfg),
        )
    if stage == "preflight-through-alignment":
        return _stage_result(
            cfg,
            stage=stage,
            result=V4PreflightCoordinator(cfg).audit(cfg),
        )
    if stage == "architecture-audit":
        return _stage_result(cfg, stage=stage, result=fixture.audit(cfg))
    if stage == "runtime-audit":
        runtime = V4NodeRuntime(cfg)
        sandbox = runtime.sandbox_canary(cfg)
        return _stage_result(
            cfg,
            stage=stage,
            result={
                "schema_version": "v4_node_runtime_audit.v1",
                "status": "V4_NODE_RUNTIME_READY",
                "runtime_protocol_hash": runtime.protocol_hash(cfg),
                "cli_version": runtime.cli_version(cfg),
                "sandbox": sandbox,
            },
        )
    if stage == "runtime-canary":
        namespace = str(cfg.get(cfg, "project.cache_namespace"))
        root = resolve_cache_dir("panyue", "agent", namespace) / "runs" / cfg.config_hash / "runtime_canary"
        delegate = V4NodeRuntime(cfg, root=root)
        runtime = V4LedgeredRuntime(cfg, delegate, root=root / "calls")
        runtime_protocol_hash = runtime.protocol_hash(cfg)
        ledger_protocol_hash = v4_ledger_protocol_hash()
        attempt_path = root / "latest_attempt.json"
        _atomic_json(
            attempt_path,
            _stage_result(
                cfg,
                stage=stage,
                result={
                    "schema_version": "v4_node_runtime_canary_attempt.v1",
                    "config_hash": cfg.config_hash,
                    "status": "V4_NODE_RUNTIME_CANARY_RUNNING",
                    "runtime_protocol_hash": runtime_protocol_hash,
                    "ledger_protocol_hash": ledger_protocol_hash,
                },
            ),
        )
        request = {
            "schema_version": "reaction_evaluator_request.v4",
            "window_id": "runtime-canary",
            "evaluated_topics": ["CN_MACRO"],
            "student_reaction_view": {
                "beta": [],
                "alpha": [],
            },
            "target_reaction_view": {
                "beta": [],
                "alpha": [],
            },
            "student_evidence_by_topic": {"CN_MACRO": []},
        }
        try:
            invocation = runtime.invoke(
                cfg,
                request,
                call_id="runtime-canary:evaluator:reaction",
                node_id="reaction_judge",
                model_role="evaluator",
                bundle=None,
            )
        except Exception as exc:
            _atomic_json(
                attempt_path,
                _stage_result(
                    cfg,
                    stage=stage,
                    result={
                        "schema_version": "v4_node_runtime_canary_attempt.v1",
                        "config_hash": cfg.config_hash,
                        "status": "V4_NODE_RUNTIME_CANARY_FAILED",
                        "runtime_protocol_hash": runtime_protocol_hash,
                        "ledger_protocol_hash": ledger_protocol_hash,
                        "error_type": type(exc).__name__,
                        "error": str(exc),
                    },
                ),
            )
            raise
        stage_result = _stage_result(
            cfg,
            stage=stage,
            result={
                "schema_version": "v4_node_runtime_canary.v1",
                "config_hash": cfg.config_hash,
                "status": "V4_NODE_RUNTIME_CANARY_PASSED",
                "runtime_protocol_hash": runtime_protocol_hash,
                "ledger_protocol_hash": ledger_protocol_hash,
                "request_hash": invocation.request_hash,
                "response_hash": invocation.response_hash,
                "cache_hit": invocation.cache_hit,
                "physical_turns": invocation.physical_turns,
                "tool_calls": invocation.tool_calls,
                "logical_session_id": invocation.logical_session_id,
                "topic_shards": invocation.topic_shards,
                "retry_attempts": invocation.retry_attempts,
                "input_tokens": invocation.input_tokens,
                "output_tokens": invocation.output_tokens,
                "tool_coverage": asdict(invocation.coverage),
            },
        )
        _atomic_json(root / "latest.json", stage_result)
        _atomic_json(attempt_path, stage_result)
        return stage_result
    if stage == "fixture":
        namespace = str(cfg.get(cfg, "project.cache_namespace"))
        fixture_root = (
            resolve_cache_dir("panyue", "agent", namespace) / "runs" / cfg.config_hash / "architecture_fixture"
        )
        stage_result = _stage_result(
            cfg,
            stage=stage,
            result=fixture.run(cfg, root=fixture_root),
        )
        _atomic_json(fixture_root / "latest.json", stage_result)
        return stage_result
    if stage == "real-canary":
        return _stage_result(
            cfg,
            stage=stage,
            result=V4RealCanaryRunner(cfg).run(cfg),
        )
    if stage == "cp5-evidence":
        preflight = V4PreflightCoordinator(cfg)
        defaults = {
            "align_report": cfg.source_path.parent / "ALIGN_REPORT_v4.0.0.md",
            "fixture_result": preflight.run_root / "architecture_fixture" / "latest.json",
            "runtime_canary": preflight.run_root / "runtime_canary" / "latest.json",
            "real_canary": preflight.run_root / "real_canary" / "latest.json",
        }
        return _stage_result(
            cfg,
            stage=stage,
            result=preflight.write_cp5_expected_evidence(
                cfg,
                align_report=align_report or defaults["align_report"],
                fixture_result=fixture_result or defaults["fixture_result"],
                runtime_canary=(runtime_canary_result or defaults["runtime_canary"]),
                real_canary=real_canary_result or defaults["real_canary"],
            ),
        )
    if stage == "train-through-2022":
        if cp5_evidence_manifest is None:
            cp5_evidence_manifest = V4PreflightCoordinator(cfg).run_root / "preflight" / "cp5_expected_evidence.json"
        evidence = _cp5_evidence(cfg, cp5_evidence_manifest)
        return _stage_result(
            cfg,
            stage=stage,
            result=V4TrainThrough2022Controller(cfg).run(
                cfg,
                expected_cp5_evidence=evidence,
            ),
        )
    pipeline = V4TopicAggregationPipeline(cfg)
    if stage == "topic-audit":
        return _stage_result(cfg, stage=stage, result=pipeline.audit(cfg))
    if stage == "topic-canary":
        return _stage_result(cfg, stage=stage, result=pipeline.canary(cfg))
    if stage == "topic-registry":
        return _stage_result(cfg, stage=stage, result=pipeline.run(cfg))
    if stage == "topic-embedding-prepare":
        return _stage_result(
            cfg,
            stage=stage,
            result=V4TopicEmbeddingAudit(cfg).prepare(cfg),
        )
    if stage == "topic-embedding-freeze":
        return _stage_result(
            cfg,
            stage=stage,
            result=V4TopicEmbeddingAudit(cfg).freeze(cfg),
        )
    if stage == "topic-heldout-classification":
        return _stage_result(
            cfg,
            stage=stage,
            result=V4HeldoutTopicClassifier(cfg).run(cfg),
        )
    raise ValueError(f"未知 stage: {stage!r}")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--stage", required=True, choices=STAGES)
    parser.add_argument("--align-report", type=Path)
    parser.add_argument("--fixture-result", type=Path)
    parser.add_argument("--runtime-canary-result", type=Path)
    parser.add_argument("--real-canary-result", type=Path)
    parser.add_argument("--cp5-evidence-manifest", type=Path)
    parser.add_argument("--cloud-gpu", action="store_true")
    parser.add_argument("--detach", action="store_true")
    parser.add_argument("--worker", action="store_true")
    parser.add_argument("--remote-project-root")
    parser.add_argument("--bastion-session", default="rtx5000")
    return parser


def _dispatch_cloud(
    cfg: V4ProjectConfig,
    *,
    evidence_manifest: Path,
    remote_project_root: str,
    bastion_session: str,
) -> dict[str, Any]:
    """仅确认远端 detached job 已启动；绝不等待训练结束。"""

    evidence = _cp5_evidence(cfg, evidence_manifest)
    preflight = V4PreflightCoordinator(cfg)
    status = preflight.audit(cfg)
    if status.get("status") != "V4_PREFLIGHT_READY_FOR_FIXTURE_CANARY":
        raise ValueError(f"云投递前预检未通过: {status.get('status')}")
    preflight.verify_cp5(cfg, expected_evidence=evidence)
    root = cfg.project_root.resolve()
    config_relative = cfg.source_path.resolve().relative_to(root)
    evidence_relative = evidence_manifest.resolve().relative_to(root)
    remote_root = remote_project_root.rstrip("/")
    remote_command = " ".join(
        [
            "cd",
            shlex.quote(remote_root),
            "&&",
            ".venv/bin/python3",
            shlex.quote(str(Path(remote_root) / config_relative.parent / "exploration_v4" / "run_v4.py")),
            "--config",
            shlex.quote(str(Path(remote_root) / config_relative)),
            "--stage",
            "train-through-2022",
            "--worker",
            "--cp5-evidence-manifest",
            shlex.quote(str(Path(remote_root) / evidence_relative)),
        ]
    )
    job_id = f"amrt-v4-{cfg.config_hash[:12]}"
    bastion = root / "agent" / "skills" / "compute" / "aliyuncs" / "scripts" / "bastion.py"
    command = [
        sys.executable,
        str(bastion),
        "launch",
        "--job",
        job_id,
        remote_command,
        "--remote",
        "panyue",
        "--session",
        bastion_session,
    ]
    completed = subprocess.run(
        command,
        text=True,
        capture_output=True,
        check=False,
        timeout=30,
    )
    if completed.returncode != 0:
        raise RuntimeError("detached 云任务投递失败: " + str(completed.stderr or completed.stdout).strip())
    return {
        "schema_version": "v4_cloud_detached_dispatch.v1",
        "config_hash": cfg.config_hash,
        "status": "V4_FORMAL_TRAINING_DISPATCHED_DETACHED",
        "job_id": job_id,
        "bastion_session": bastion_session,
        "remote_command_hash": hashlib.sha256(remote_command.encode("utf-8")).hexdigest(),
        "launch_output": str(completed.stdout or "").strip(),
        "waited_for_training_completion": False,
    }


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    cfg = load_v4_config(args.config)
    if args.stage == "train-through-2022" and not args.worker:
        if not args.cloud_gpu or not args.detach:
            raise ValueError("train-through-2022 控制面必须使用 --cloud-gpu --detach；远端实际进程使用 --worker")
        if not args.remote_project_root:
            raise ValueError("云投递必须显式提供 --remote-project-root")
        evidence_path = args.cp5_evidence_manifest or (
            V4PreflightCoordinator(cfg).run_root / "preflight" / "cp5_expected_evidence.json"
        )
        result = _stage_result(
            cfg,
            stage=str(args.stage),
            result=_dispatch_cloud(
                cfg,
                evidence_manifest=Path(evidence_path).expanduser().resolve(),
                remote_project_root=str(args.remote_project_root),
                bastion_session=str(args.bastion_session),
            ),
        )
    else:
        if args.worker and args.stage != "train-through-2022":
            raise ValueError("--worker 只允许用于 train-through-2022")
        result = run_stage(
            cfg,
            stage=str(args.stage),
            align_report=args.align_report,
            fixture_result=args.fixture_result,
            runtime_canary_result=args.runtime_canary_result,
            real_canary_result=args.real_canary_result,
            cp5_evidence_manifest=args.cp5_evidence_manifest,
        )
    print(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
