"""Agent Market Research Training v2 单一配置阶段入口。"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import yaml

from factor.panyue.agent_market_research_training.exploration.v2_business import (
    V2BusinessEvaluator,
)
from factor.panyue.agent_market_research_training.exploration.v2_checkpoint import (
    V2CheckpointManager,
)
from factor.panyue.agent_market_research_training.exploration.v2_codex_runtime import (
    V2CodexRuntime,
)
from factor.panyue.agent_market_research_training.exploration.v2_compat_migration import (
    V2CompatibilityMigrator,
)
from factor.panyue.agent_market_research_training.exploration.v2_config import (
    V2ProjectConfig,
    load_v2_config,
)
from factor.panyue.agent_market_research_training.exploration.v2_data import (
    V2DataManager,
)
from factor.panyue.agent_market_research_training.exploration.v2_embedding import (
    V2LocalEmbeddingEngine,
    stratified_embedding_fixture,
)
from factor.panyue.agent_market_research_training.exploration.v2_embedding_cloud import (
    V2TeacherEmbeddingStore,
)
from factor.panyue.agent_market_research_training.exploration.v2_fixture import (
    run_v2_fixture,
    run_v2_codex_canary,
)
from factor.panyue.agent_market_research_training.exploration.v2_loss import (
    V2RichLossEvaluator,
)
from factor.panyue.agent_market_research_training.exploration.v2_prompt import (
    V2PromptCompiler,
)
from factor.panyue.agent_market_research_training.exploration.v2_statistics import (
    V2AnnualStatistics,
)
from factor.panyue.agent_market_research_training.exploration.v2_training import (
    V2InferenceEngine,
    V2TrainingEngine,
)
from factor.panyue.agent_market_research_training.exploration.v2_windows import (
    window_manifest,
)
from factor.panyue.agent_market_research_training.exploration.v2_workflow import (
    V2WorkflowRunner,
)

STAGES = (
    "validate",
    "readiness",
    "embedding-capacity",
    "prepare-embedding",
    "import-compatible-embedding",
    "validate-embedding",
    "cross-device-canary",
    "fixture",
    "codex-canary",
    "train-through-2022",
)


class V2RunError(RuntimeError):
    """阶段前置门、产物hash或formal stop合同失败。"""


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _hash_json(value: Any) -> str:
    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _atomic_json(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_bytes((json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8"))
    os.replace(temporary, path)


def _read_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise V2RunError(f"前置产物不存在: {path}")
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise V2RunError(f"前置产物JSON非法: {path}") from exc
    if not isinstance(value, dict):
        raise V2RunError(f"前置产物顶层不是对象: {path}")
    return value


def _read_config_mapping(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise V2RunError(f"兼容源配置不存在: {path}")
    raw_text = path.read_text(encoding="utf-8")
    try:
        value = json.loads(raw_text)
    except json.JSONDecodeError:
        value = yaml.safe_load(raw_text)
    if not isinstance(value, dict):
        raise V2RunError(f"兼容源配置顶层必须为对象: {path}")
    if value.get("schema_version") == "v2_embedding_resolved_config.v1":
        resolved = value.get("resolved_config")
        if not isinstance(resolved, dict):
            raise V2RunError("兼容源resolved_config必须为对象")
        snapshot_core = {
            "schema_version": value["schema_version"],
            "config_hash": value.get("config_hash"),
            "resolved_config": resolved,
        }
        if (
            value.get("snapshot_hash") != _hash_json(snapshot_core)
            or value.get("config_hash") != _hash_json(resolved)
        ):
            raise V2RunError("兼容源resolved config snapshot hash失败")
        return resolved
    return value


def _require_report(
    cfg: V2ProjectConfig,
    path: Path,
    *,
    schema: str,
) -> dict[str, Any]:
    cfg.require_hash(cfg.config_hash)
    value = _read_json(path)
    report_hash = value.get("report_hash")
    unsigned = dict(value)
    unsigned.pop("report_hash", None)
    if (
        value.get("schema_version") != schema
        or value.get("config_hash") not in (None, cfg.config_hash)
        or value.get("status", "PASS") != "PASS"
        or report_hash != _hash_json(unsigned)
    ):
        raise V2RunError(f"前置报告合同失败: {path}")
    return value


def _data_store(
    cfg: V2ProjectConfig,
) -> tuple[V2DataManager, V2TeacherEmbeddingStore, Any, Any]:
    cfg.require_hash(cfg.config_hash)
    data = V2DataManager(cfg)
    bundle = data.matrix_bundle(cfg)
    teacher = data.teacher_migration(cfg)
    store = V2TeacherEmbeddingStore(
        cfg,
        dataset_hash=bundle.dataset_hash,
        migration_manifest_hash=teacher.migration_manifest_hash,
    )
    job = store.prepare_teacher_job(cfg, teacher)
    return data, store, teacher, job


def _capacity_report_path(
    cfg: V2ProjectConfig,
    store: V2TeacherEmbeddingStore,
) -> Path:
    cfg.require_hash(cfg.config_hash)
    return store.root / "capacity_report.json"


def _run_capacity(
    cfg: V2ProjectConfig,
    *,
    store: V2TeacherEmbeddingStore,
    teacher: Any,
) -> dict[str, Any]:
    cfg.require_hash(cfg.config_hash)
    path = _capacity_report_path(cfg, store)
    if path.is_file():
        return _require_report(cfg, path, schema=str(cfg.get("models.embedding.capacity_gate.protocol_version")))
    texts = tuple(atom.text for report in teacher.reports_by_document_id.values() for atom in report.atoms)
    unique_count = len({str(value).strip() for value in texts if str(value).strip()})
    engine = V2LocalEmbeddingEngine(cfg)
    report = engine.capacity_gate(
        cfg,
        stratified_embedding_fixture(cfg, texts),
        total_unique_text_count=unique_count,
    ).to_dict()
    _atomic_json(path, report)
    return report


def _reuse_compatible_capacity_report(
    cfg: V2ProjectConfig,
    *,
    store: V2TeacherEmbeddingStore,
    teacher: Any,
    source_config_hash: str,
    source_result_root: Path,
) -> dict[str, Any]:
    """复用同一embedding域的容量实测；逐项复核后保留原测量值。"""

    cfg.require_hash(cfg.config_hash)
    if len(source_config_hash) != 64:
        raise V2RunError("source_config_hash 必须为 SHA256")
    source_capacity_path = source_result_root.parents[2] / "capacity_report.json"
    source = _require_report(
        cfg,
        source_capacity_path,
        schema=str(cfg.get("models.embedding.capacity_gate.protocol_version")),
    )
    texts = tuple(
        atom.text
        for report in teacher.reports_by_document_id.values()
        for atom in report.atoms
    )
    normalized = tuple(str(value).strip() for value in texts if str(value).strip())
    fixture = stratified_embedding_fixture(cfg, normalized)
    expected = {
        "verdict": "REMOTE_GPU_REQUIRED",
        "model_id": (
            f"{cfg.get('models.embedding.model')}@"
            f"{cfg.get('models.embedding.revision')}"
        ),
        "device": str(cfg.get("models.embedding.preferred_execution.device")),
        "fixture_count": int(
            cfg.get("models.embedding.capacity_gate.fixture_text_count")
        ),
        "total_unique_text_count": len(set(normalized)),
        "output_dimension": int(cfg.get("models.embedding.output_dimension")),
        "fixture_hash": _hash_json(fixture),
    }
    mismatches = {
        key: {"expected": expected_value, "actual": source.get(key)}
        for key, expected_value in expected.items()
        if source.get(key) != expected_value
    }
    if mismatches:
        raise V2RunError(f"兼容容量报告身份漂移: {mismatches}")
    target_path = _capacity_report_path(cfg, store)
    if target_path.is_file():
        target = _require_report(
            cfg,
            target_path,
            schema=str(cfg.get("models.embedding.capacity_gate.protocol_version")),
        )
        if target != source:
            raise V2RunError("目标容量报告已存在但与兼容源测量不一致")
    else:
        _atomic_json(target_path, source)
        target = _require_report(
            cfg,
            target_path,
            schema=str(cfg.get("models.embedding.capacity_gate.protocol_version")),
        )
    provenance_core = {
        "schema_version": "compatible_embedding_capacity_import.v1",
        "config_hash": cfg.config_hash,
        "source_config_hash": source_config_hash,
        "source_capacity_report_hash": str(source["report_hash"]),
        "source_capacity_file_sha256": hashlib.sha256(
            source_capacity_path.read_bytes()
        ).hexdigest(),
        "target_capacity_report_hash": str(target["report_hash"]),
        "verified_fields": expected,
        "measurement_reexecuted": False,
        "status": "PASS",
    }
    provenance = {
        **provenance_core,
        "report_hash": _hash_json(provenance_core),
    }
    provenance_path = store.root / "capacity_compatible_import.json"
    if provenance_path.is_file():
        existing = _require_report(
            cfg,
            provenance_path,
            schema="compatible_embedding_capacity_import.v1",
        )
        if existing != provenance:
            raise V2RunError("容量报告兼容导入审计已存在但内容漂移")
    else:
        _atomic_json(provenance_path, provenance)
    return provenance


def _manifest_path(cfg: V2ProjectConfig) -> Path:
    cfg.require_hash(cfg.config_hash)
    return cfg.source_path.parent / "manifest.json"


def _update_manifest(
    cfg: V2ProjectConfig,
    *,
    status: str,
    pause_reason: str | None,
    align_report_path: str | None = None,
) -> None:
    cfg.require_hash(cfg.config_hash)
    path = _manifest_path(cfg)
    value = _read_json(path)
    value["status"] = status
    value["pause_reason"] = pause_reason
    if align_report_path is not None:
        value["align_report_path"] = align_report_path
    _atomic_json(path, value)


def _formal_components(
    cfg: V2ProjectConfig,
) -> tuple[
    V2DataManager,
    V2TeacherEmbeddingStore,
    Any,
    Any,
    dict[str, Any],
    dict[str, Any],
    V2LocalEmbeddingEngine,
    V2CheckpointManager,
    V2WorkflowRunner,
    V2BusinessEvaluator,
]:
    cfg.require_hash(cfg.config_hash)
    data, store, teacher, job = _data_store(cfg)
    readiness = data.readiness(cfg)
    if readiness["status"] != "PASS":
        raise V2RunError(f"data readiness失败: {readiness['errors']}")
    capacity = _require_report(
        cfg,
        _capacity_report_path(cfg, store),
        schema=str(cfg.get("models.embedding.capacity_gate.protocol_version")),
    )
    if capacity["verdict"] != "REMOTE_GPU_REQUIRED":
        raise V2RunError("当前冻结config要求复用已判定的REMOTE_GPU_REQUIRED路径")
    embedding_manifest = store.validate_result(cfg, job)
    _require_report(
        cfg,
        job.result_root / "cross_device_canary.json",
        schema="cross_device_embedding_canary.v2",
    )
    gate_root = store.root / "gates"
    _require_report(
        cfg,
        gate_root / "fixture/fixture_report.json",
        schema="agent_workflow_fixture.v2",
    )
    _require_report(
        cfg,
        gate_root / "codex_canary/codex_canary_report.json",
        schema="agent_workflow_codex_canary.v2.1",
    )
    local = V2LocalEmbeddingEngine(cfg)
    prompts = V2PromptCompiler(cfg)
    checkpoint = V2CheckpointManager(
        cfg,
        dataset_hash=data.matrix_bundle(cfg).dataset_hash,
        teacher_migration_manifest_hash=teacher.migration_manifest_hash,
        embedding_capacity_report_hash=str(capacity["report_hash"]),
        embedding_result_hash=str(embedding_manifest["result_hash"]),
        prompt_compiler=prompts,
    )
    V2CompatibilityMigrator(
        cfg,
        checkpoint=checkpoint,
        prompt_compiler=prompts,
    ).ensure(cfg)
    loss = V2RichLossEvaluator(
        cfg,
        teacher_embeddings=store,
        generated_embeddings=local,
    )
    business = V2BusinessEvaluator(
        cfg,
        teacher_embeddings=store,
        predicted_embeddings=local,
    )
    workflow = V2WorkflowRunner(
        cfg,
        runtime=V2CodexRuntime(cfg),
        data_manager=data,
        prompt_compiler=prompts,
        loss_evaluator=loss,
        artifact_root=checkpoint.root,
    )
    return (
        data,
        store,
        teacher,
        job,
        capacity,
        embedding_manifest,
        local,
        checkpoint,
        workflow,
        business,
    )


def run_stage(
    cfg: V2ProjectConfig,
    *,
    stage: str,
    compatible_source_config: Path | None = None,
    compatible_source_embedding_result: Path | None = None,
) -> dict[str, Any]:
    cfg.require_hash(cfg.config_hash)
    if stage == "validate":
        prompts = V2PromptCompiler(cfg)
        initial = prompts.initialize(cfg)
        return {
            "status": "PASS",
            "stage": stage,
            "config_hash": cfg.config_hash,
            "window_manifest": window_manifest(cfg),
            "prompt_context_hash": initial.context_hash,
            "node_count": len(initial.nodes),
            "generation_initial_prompt_hash_count": len(
                {item.prompt_hash for item in initial.nodes if item.node_kind == "generation"}
            ),
        }
    data, store, teacher, job = _data_store(cfg)
    if stage == "readiness":
        report = data.readiness(cfg)
        _atomic_json(store.root / "readiness.json", report)
        return report
    if stage == "embedding-capacity":
        return _run_capacity(cfg, store=store, teacher=teacher)
    if stage == "prepare-embedding":
        capacity = _run_capacity(cfg, store=store, teacher=teacher)
        if capacity["verdict"] != "REMOTE_GPU_REQUIRED":
            raise V2RunError("capacity verdict未授权远端fallback")
        return {
            "status": "READY_FOR_REMOTE",
            "stage": stage,
            "config_hash": cfg.config_hash,
            "job": job.to_dict(),
            "capacity_report": capacity,
        }
    if stage == "import-compatible-embedding":
        source_root = job.job_root / "compatible_source"
        source_config_path = compatible_source_config or (
            source_root / "config_v2_c189.yaml"
        )
        source_config = _read_config_mapping(source_config_path)
        source_models = source_config.get("models")
        if not isinstance(source_models, dict) or not isinstance(
            source_models.get("embedding"),
            dict,
        ):
            raise V2RunError("兼容源配置缺 models.embedding 对象")
        source_config_hash = _hash_json(source_config)
        source_result_root = Path(
            compatible_source_embedding_result or source_root / "result"
        )
        manifest = store.import_compatible_result(
            cfg,
            job,
            source_config_hash=source_config_hash,
            source_embedding_config=source_models["embedding"],
            source_result_root=source_result_root,
        )
        capacity_reuse = _reuse_compatible_capacity_report(
            cfg,
            store=store,
            teacher=teacher,
            source_config_hash=source_config_hash,
            source_result_root=source_result_root,
        )
        return {
            "status": "PASS",
            "stage": stage,
            "source_config_hash": source_config_hash,
            "target_config_hash": cfg.config_hash,
            "result_hash": manifest["result_hash"],
            "compatible_import": manifest["compatible_import"],
            "capacity_reuse": capacity_reuse,
        }
    if stage == "validate-embedding":
        return store.validate_result(cfg, job)
    if stage == "cross-device-canary":
        return store.validate_cross_device_canary(
            cfg,
            job,
            local_embeddings=V2LocalEmbeddingEngine(cfg),
        )
    gate_root = store.root / "gates"
    if stage == "fixture":
        return run_v2_fixture(cfg, artifact_root=gate_root / "fixture")
    if stage == "codex-canary":
        return run_v2_codex_canary(
            cfg,
            artifact_root=gate_root / "codex_canary",
            local_embeddings=V2LocalEmbeddingEngine(cfg),
        )
    if stage != "train-through-2022":
        raise V2RunError(f"未知stage: {stage}")
    (
        data,
        _store,
        _teacher,
        _job,
        capacity,
        embedding_manifest,
        _local,
        checkpoint,
        workflow,
        business,
    ) = _formal_components(cfg)
    _update_manifest(
        cfg,
        status="v2_formal_training_in_progress",
        pause_reason=None,
    )
    training = V2TrainingEngine(
        cfg,
        workflow=workflow,
        data_manager=data,
        prompt_compiler=V2PromptCompiler(cfg),
        checkpoint=checkpoint,
        business_evaluator=business,
        capacity_report=capacity,
        embedding_manifest=embedding_manifest,
    ).train(cfg)
    if training["status"] != "ANNUAL_ACCEPTED":
        _update_manifest(
            cfg,
            status=str(training["status"]),
            pause_reason="max_epochs reached before patience convergence",
        )
        return {"stage": stage, "training": training}
    inference = V2InferenceEngine(
        cfg,
        workflow=workflow,
        data_manager=data,
        checkpoint=checkpoint,
        business_evaluator=business,
    ).infer_2022(cfg)
    statistics = V2AnnualStatistics(cfg, checkpoint=checkpoint).build_2022(cfg, inference_state=inference)
    final_status = str(cfg.get("project.formal_stop.status"))
    _update_manifest(
        cfg,
        status=final_status,
        pause_reason="等待研究员对齐2022未见推理结果",
        align_report_path=("factor/panyue/agent_market_research_training/ALIGN_REPORT_v2.md"),
    )
    return {
        "status": final_status,
        "stage": stage,
        "training": training,
        "inference_months": len(inference["monthly_traces"]),
        "statistics_hash": statistics["statistics_hash"],
        "run_identity_hash": checkpoint.identity.identity_hash,
    }


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="运行v2可恢复训练研究阶段")
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--experiment", default=None)
    parser.add_argument("--stage", required=True, choices=STAGES)
    parser.add_argument("--compatible-source-config", type=Path, default=None)
    parser.add_argument(
        "--compatible-source-embedding-result",
        type=Path,
        default=None,
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    cfg = load_v2_config(args.config, experiment=args.experiment)
    result = run_stage(
        cfg,
        stage=str(args.stage),
        compatible_source_config=args.compatible_source_config,
        compatible_source_embedding_result=args.compatible_source_embedding_result,
    )
    print(
        json.dumps(
            result,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
