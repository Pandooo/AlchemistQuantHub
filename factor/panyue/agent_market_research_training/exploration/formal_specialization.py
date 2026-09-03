"""首 Fold 固定 train-only probe：v1.6.1 通用 2×8/稠密 4×8 可训练性 G0 v3。"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, is_dataclass
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pandas as pd

from quant_core.data.adapter.cache_writer import CacheWriter
from quant_core.runtime import resolve_cache_dir

from .config import ConfigBound, ProjectConfig
from .context_bundle import ContextBundle, ContextBundleBuilder, ContextRecord
from .context_network import (
    ContextNetwork,
    NodeResult,
    build_node_request,
    dense_beta_project,
)
from .formal_embedding import EmbeddingBatchJob, FormalEmbeddingStore
from .formal_initialization import TrainingInitializationSource
from .initializer import MAX_INITIALIZER_CANDIDATES, ContextNetworkState
from .qoder_runtime import (
    QoderRuntimeError,
    audit_retry_ledger,
    classify_provider_transient_error,
    request_identity_hash,
    workspace_runtime_protocol_hash,
)
from .specialization import (
    BehaviorSpecializationGate,
    accept_specialization_report,
)

FORMAL_SPECIALIZATION_SCHEMA = "formal_initialization_trainability_g0.v1.6.1"
FORMAL_SPECIALIZATION_CACHE_NAME = (
    "market_research_training_v1_6_specialization"
)
PROBE_NODE_RESUME_SCHEMA = "formal_probe_node_resume.v1.6"
LEGACY_PROBE_NODE_RESUME_SCHEMA = "formal_probe_node_resume.v1.5"


class FormalSpecializationError(RuntimeError):
    """固定 probe、Trace、覆盖或行为向量合同失败。"""


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _hash_json(value: Any) -> str:
    return sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _atomic_json(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(
        json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8",
    )
    tmp.replace(path)


@dataclass(frozen=True)
class ProbeExecution:
    probe_id: str
    repeat: int
    bundle: ContextBundle
    layer_1: tuple[NodeResult, ...]
    layer_2: tuple[NodeResult, ...]


@dataclass(frozen=True)
class SpecializationPending:
    stage: str
    embedding_job: EmbeddingBatchJob
    probe_count: int
    repeat_count: int


@dataclass(frozen=True)
class SpecializationCandidateSelection:
    """v1.5 只有一个固定通用算子基；G0 失败即关闭。"""

    candidate_index: int
    parent_failed_context_hash: str | None = None
    parent_failed_artifact_hash: str | None = None
    parent_failed_behavior_report_hash: str | None = None

    def lineage(self) -> dict[str, Any]:
        return {
            "candidate_policy": "single_universal_basis_fail_closed",
            "seed_family": "universal_context_initializer.v2",
            "parent_failed_context_hash": self.parent_failed_context_hash,
            "parent_failed_artifact_hash": self.parent_failed_artifact_hash,
            "parent_failed_behavior_report_hash": (self.parent_failed_behavior_report_hash),
        }


def _retry_recoverability_audit(
    cfg: ProjectConfig,
    *,
    root: Path,
    probe_ids: Sequence[str],
    repeats: int,
    state: ContextNetworkState,
    executions: Sequence[ProbeExecution],
) -> Mapping[str, Any]:
    if cfg.get(
        "initializer.specialization_probe.retry_recoverability_audit_required"
    ) is not True:
        raise FormalSpecializationError("G0 v3 retry recoverability 门不得关闭")
    status_counts: Counter[str] = Counter()
    success_attempt_histogram: Counter[str] = Counter()
    origin_counts: Counter[str] = Counter()
    attempts_by_origin: Counter[str] = Counter()
    ledger_identities: list[Mapping[str, Any]] = []
    recovered_node_count = 0
    total_attempt_count = 0
    max_success_attempt = 0
    result_lookup = {
        (execution.probe_id, execution.repeat, result.node_id): result
        for execution in executions
        for result in (*execution.layer_1, *execution.layer_2)
    }
    cache_root = root.parents[3].resolve()
    source_config_hash = str(
        cfg.get(
            "runtime.provider_circuit_breaker.migration.source_config_hash"
        )
    )
    for probe_id in probe_ids:
        probe_root = (
            root
            / "probe_node_resume"
            / str(probe_id).replace(":", "_")
        )
        for repeat in range(repeats):
            repeat_root = probe_root / f"repeat_{repeat:02d}"
            for layer_id, nodes in (
                (1, state.layer_1),
                (2, state.layer_2),
            ):
                for node in nodes:
                    resume_path = (
                        repeat_root
                        / f"layer_{layer_id}"
                        / f"{node.node_id}.json"
                    )
                    if not resume_path.is_file():
                        raise FormalSpecializationError(
                            "G0 v3 缺 node resume: "
                            f"probe={probe_id}, repeat={repeat}, node={node.node_id}"
                        )
                    resume = _read_hashed_json(
                        resume_path,
                        hash_field="resume_hash",
                    )
                    origin = str(resume.get("result_origin") or "")
                    expected_config_hash = cfg.config_hash
                    if origin == "verified_runtime_control_reuse":
                        lineage = resume.get("reuse_lineage")
                        if not isinstance(lineage, Mapping):
                            raise FormalSpecializationError("复用 resume 缺 lineage")
                        unsigned_lineage = dict(lineage)
                        lineage_hash = unsigned_lineage.pop("lineage_hash", None)
                        if lineage_hash != _hash_json(unsigned_lineage):
                            raise FormalSpecializationError("reuse lineage hash 漂移")
                        relative = Path(str(lineage.get("source_ledger_path") or ""))
                        path = (cache_root / relative).resolve()
                        if cache_root not in path.parents:
                            raise FormalSpecializationError("source ledger 路径越界")
                        if sha256(path.read_bytes()).hexdigest() != lineage.get(
                            "source_ledger_sha256"
                        ):
                            raise FormalSpecializationError("source ledger 字节漂移")
                        expected_config_hash = source_config_hash
                    elif origin == "live_p3":
                        path = (
                            repeat_root
                            / "attempt_ledger"
                            / f"layer_{layer_id}"
                            / f"{node.node_id}.json"
                        )
                    else:
                        raise FormalSpecializationError(
                            f"G0 v3 未知 result_origin: {origin!r}"
                        )
                    if not path.is_file():
                        raise FormalSpecializationError(
                            "G0 v3 缺 retry ledger: "
                            f"probe={probe_id}, repeat={repeat}, node={node.node_id}"
                        )
                    try:
                        ledger = _read_hashed_json(path, hash_field="ledger_hash")
                        node_audit = audit_retry_ledger(
                            cfg,
                            ledger,
                            role="workspace",
                            expected_config_hash=expected_config_hash,
                        )
                    except (FormalSpecializationError, QoderRuntimeError) as exc:
                        raise FormalSpecializationError(
                            "G0 v3 retry ledger 审计失败: "
                            f"probe={probe_id}, repeat={repeat}, "
                            f"node={node.node_id}: {exc}"
                        ) from exc
                    result = result_lookup.get(
                        (str(probe_id), repeat, node.node_id)
                    )
                    if result is None:
                        raise FormalSpecializationError(
                            "G0 v3 retry ledger 缺对应节点结果"
                        )
                    invocation = result.invocation
                    saved_invocation = ledger.get("successful_invocation")
                    if not isinstance(saved_invocation, Mapping) or (
                        saved_invocation.get("request_hash")
                        != getattr(invocation, "request_hash", None)
                        or saved_invocation.get("system_prompt_hash")
                        != getattr(invocation, "system_prompt_hash", None)
                        or saved_invocation.get("attempt_audit_hash")
                        != getattr(invocation, "attempt_audit_hash", None)
                        or int(saved_invocation.get("attempt_count", -1))
                        != int(getattr(invocation, "attempt_count", -2))
                    ):
                        raise FormalSpecializationError(
                            "G0 v3 retry ledger 与节点 Trace 未勾稽"
                        )
                    attempt_count = int(node_audit["attempt_count"])
                    total_attempt_count += attempt_count
                    attempts_by_origin[origin] += attempt_count
                    origin_counts[origin] += 1
                    success_attempt = int(node_audit["success_attempt"])
                    max_success_attempt = max(max_success_attempt, success_attempt)
                    success_attempt_histogram[str(success_attempt)] += 1
                    if bool(node_audit["recovered_after_retry"]):
                        recovered_node_count += 1
                    status_counts.update(node_audit["status_counts"])
                    ledger_identities.append(
                        {
                            "probe_id": str(probe_id),
                            "repeat": repeat,
                            "layer_id": layer_id,
                            "node_id": node.node_id,
                            "result_origin": origin,
                            "ledger_config_hash": expected_config_hash,
                            "ledger_hash": str(ledger["ledger_hash"]),
                        }
                    )
    expected_node_ledger_count = len(probe_ids) * repeats * len(state.nodes)
    if len(ledger_identities) != expected_node_ledger_count:
        raise FormalSpecializationError("G0 v3 retry ledger 数量不完整")
    migration = cfg.get("runtime.provider_circuit_breaker.migration")
    migration_applies = bool(
        isinstance(migration, Mapping)
        and cfg.experiment == migration.get("source_experiment")
    )
    if migration_applies:
        inventory = _read_hashed_json(
            root / "migration" / "source_inventory.json",
            hash_field="artifact_hash",
        )
        if (
            inventory.get("successful_node_count")
            != origin_counts["verified_runtime_control_reuse"]
            or inventory.get("legacy_outage_node_count")
            != cfg.get(
                "runtime.provider_circuit_breaker.migration."
                "expected_legacy_outage_node_count"
            )
        ):
            raise FormalSpecializationError(
                "G0 v3 p2 inventory 与 source/live 血缘不一致"
            )
    else:
        if origin_counts["verified_runtime_control_reuse"]:
            raise FormalSpecializationError("模型消融实验禁止复用 baseline 节点")
        inventory = {
            "legacy_outage_node_count": 0,
            "legacy_outage_set_hash": _hash_json([]),
        }
    report: dict[str, Any] = {
        "schema_version": "g0_retry_recoverability_audit.v2",
        "config_hash": cfg.config_hash,
        "dataset_hash": state.dataset_hash,
        "context_hash": state.context_hash,
        "passed": True,
        "expected_node_ledger_count": expected_node_ledger_count,
        "audited_node_ledger_count": len(ledger_identities),
        "result_origin_counts": dict(sorted(origin_counts.items())),
        "attempt_counts_by_result_origin": dict(
            sorted(attempts_by_origin.items())
        ),
        "legacy_outage_node_count": inventory["legacy_outage_node_count"],
        "legacy_outage_set_hash": inventory["legacy_outage_set_hash"],
        "total_success_lineage_attempt_count": total_attempt_count,
        "recovered_node_count": recovered_node_count,
        "max_success_attempt": max_success_attempt,
        "success_attempt_histogram": dict(
            sorted(success_attempt_histogram.items())
        ),
        "status_counts": dict(sorted(status_counts.items())),
        "ledger_set_hash": _hash_json(ledger_identities),
    }
    report["artifact_hash"] = _hash_json(report)
    _atomic_json(root / "retry_recoverability_audit.json", report)
    return report


def select_specialization_candidate(
    cfg: ProjectConfig,
    *,
    dataset_hash: str,
    output_root: str | Path | None = None,
) -> SpecializationCandidateSelection:
    """固定选择唯一候选 0；G0 FAIL 后直接 fail closed。"""

    root = (
        Path(output_root)
        if output_root is not None
        else resolve_cache_dir(
            "panyue",
            "agent",
            FORMAL_SPECIALIZATION_CACHE_NAME,
        )
    )
    context_root = root / cfg.config_hash / dataset_hash / "contexts"
    reports: dict[int, dict[str, Any]] = {}
    for path in sorted(context_root.glob("*/specialization_report.json")):
        value = json.loads(path.read_text(encoding="utf-8"))
        artifact_hash = value.get("artifact_hash")
        unsigned = dict(value)
        unsigned.pop("artifact_hash", None)
        if artifact_hash != _hash_json(unsigned):
            raise FormalSpecializationError(f"specialization_report artifact_hash 非法: {path}")
        if (
            value.get("config_hash") != cfg.config_hash
            or value.get("dataset_hash") != dataset_hash
            or value.get("context_hash_before") != path.parent.name
        ):
            raise FormalSpecializationError(f"specialization_report 身份漂移: {path}")
        raw_index = value.get("specialization_candidate_index", 0)
        if (
            isinstance(raw_index, bool)
            or not isinstance(raw_index, int)
            or not 0 <= raw_index < MAX_INITIALIZER_CANDIDATES
        ):
            raise FormalSpecializationError(f"specialization candidate_index 非法: {path}")
        if raw_index in reports:
            raise FormalSpecializationError(f"同一 specialization candidate 出现多个正式结果: {raw_index}")
        if value.get("status") not in {"PASS", "FAIL"}:
            raise FormalSpecializationError(f"specialization status 非法: {path}")
        reports[raw_index] = value

    configured = int(
        cfg.get("initializer.specialization_probe.initial_candidate_index")
    )
    if configured != 0 or configured >= MAX_INITIALIZER_CANDIDATES:
        raise FormalSpecializationError("v1.5 必须固定唯一 candidate_index=0")
    unexpected = set(reports) - {configured}
    if unexpected:
        raise FormalSpecializationError(
            f"v1.5 namespace 出现非唯一候选: {sorted(unexpected)}"
        )
    current = reports.get(configured)
    if current is not None and current["status"] == "FAIL":
        raise FormalSpecializationError(
            "v1.5 固定通用算子基的 G0 已失败，禁止回退或生成额外候选"
        )
    return SpecializationCandidateSelection(candidate_index=configured)


def _invocation_payload(value: Any) -> Mapping[str, Any]:
    if is_dataclass(value):
        return asdict(value)
    fields = (
        "payload",
        "envelope",
        "model",
        "cli_version",
        "system_prompt_hash",
        "request_hash",
        "response_hash",
        "envelope_hash",
        "wall_time_ms",
        "attempt_count",
        "command_contract",
        "tool_contract_hash",
        "tool_audits",
        "returned_source_document_ids",
        "attempt_audit_hash",
    )
    return {field: getattr(value, field) for field in fields if hasattr(value, field)}


def _node_payload(result: NodeResult) -> Mapping[str, Any]:
    return {
        "node_id": result.node_id,
        "layer_id": result.layer_id,
        "parent_node_ids": list(result.parent_node_ids),
        "payload": dict(result.payload),
        "payload_hash": result.payload_hash,
        "invocation": _invocation_payload(result.invocation),
    }


def _node_from_payload(value: Mapping[str, Any]) -> NodeResult:
    payload = dict(value["payload"])
    if _hash_json(payload) != value["payload_hash"]:
        raise FormalSpecializationError("probe node payload_hash 不一致")
    return NodeResult(
        node_id=str(value["node_id"]),
        layer_id=int(value["layer_id"]),
        parent_node_ids=tuple(map(str, value["parent_node_ids"])),
        payload=payload,
        payload_hash=str(value["payload_hash"]),
        invocation=SimpleNamespace(**dict(value.get("invocation") or {})),
    )


def _load_node_resume(
    root: Path,
    *,
    cfg: ProjectConfig,
    state: ContextNetworkState,
    bundle: ContextBundle,
    probe_id: str,
    repeat: int,
    layer_id: int,
    node_ids: Sequence[str],
    parent_payload_hash: str,
    system_prompt_hash: str,
    node_prompt_hashes: Mapping[str, str],
) -> tuple[NodeResult, ...]:
    results: list[NodeResult] = []
    for node_id in node_ids:
        path = root / f"layer_{layer_id}" / f"{node_id}.json"
        if not path.is_file():
            continue
        saved = json.loads(path.read_text(encoding="utf-8"))
        resume_hash = saved.pop("resume_hash", None)
        if resume_hash != _hash_json(saved):
            raise FormalSpecializationError("probe node resume_hash 不一致")
        schema_version = saved.get("schema_version")
        if schema_version not in {
            PROBE_NODE_RESUME_SCHEMA,
            LEGACY_PROBE_NODE_RESUME_SCHEMA,
        }:
            raise FormalSpecializationError("probe node resume schema 非法")
        expected = {
            "schema_version": schema_version,
            "config_hash": cfg.config_hash,
            "dataset_hash": state.dataset_hash,
            "context_hash": state.context_hash,
            "bundle_hash": bundle.bundle_hash,
            "probe_id": probe_id,
            "repeat": repeat,
            "layer_id": layer_id,
            "node_id": node_id,
            "parent_payload_hash": parent_payload_hash,
            "system_prompt_hash": system_prompt_hash,
            "node_prompt_hash": node_prompt_hashes.get(node_id),
        }
        if not isinstance(expected["node_prompt_hash"], str) or len(expected["node_prompt_hash"]) != 64:
            raise FormalSpecializationError(f"probe node prompt hash 非法: {node_id}")
        actual = {key: saved.get(key) for key in expected}
        if actual != expected:
            raise FormalSpecializationError(f"probe node resume 身份漂移: {node_id}")
        if schema_version == PROBE_NODE_RESUME_SCHEMA and saved.get(
            "result_origin"
        ) not in {"live_p3", "verified_runtime_control_reuse"}:
            raise FormalSpecializationError(
                f"probe node result_origin 非法: {node_id}"
            )
        results.append(_node_from_payload(saved["node_result"]))
    return tuple(results)


def _save_node_resume(
    root: Path,
    *,
    cfg: ProjectConfig,
    state: ContextNetworkState,
    bundle: ContextBundle,
    probe_id: str,
    repeat: int,
    result: NodeResult,
    parent_payload_hash: str,
    system_prompt_hash: str,
    node_prompt_hashes: Mapping[str, str],
    result_origin: str = "live_p3",
    reuse_lineage: Mapping[str, Any] | None = None,
) -> None:
    node_prompt_hash = node_prompt_hashes.get(result.node_id)
    if not isinstance(node_prompt_hash, str) or len(node_prompt_hash) != 64:
        raise FormalSpecializationError(f"probe node prompt hash 非法: {result.node_id}")
    payload = {
        "schema_version": PROBE_NODE_RESUME_SCHEMA,
        "config_hash": cfg.config_hash,
        "dataset_hash": state.dataset_hash,
        "context_hash": state.context_hash,
        "bundle_hash": bundle.bundle_hash,
        "probe_id": probe_id,
        "repeat": repeat,
        "layer_id": result.layer_id,
        "node_id": result.node_id,
        "parent_payload_hash": parent_payload_hash,
        "system_prompt_hash": system_prompt_hash,
        "node_prompt_hash": node_prompt_hash,
        "result_origin": result_origin,
        "node_result": _node_payload(result),
    }
    if result_origin == "verified_runtime_control_reuse":
        if not isinstance(reuse_lineage, Mapping):
            raise FormalSpecializationError("复用节点缺 reuse_lineage")
        payload["reuse_lineage"] = dict(reuse_lineage)
    elif result_origin != "live_p3" or reuse_lineage is not None:
        raise FormalSpecializationError("probe node result_origin/lineage 组合非法")
    payload["resume_hash"] = _hash_json(payload)
    _atomic_json(
        root / f"layer_{result.layer_id}" / f"{result.node_id}.json",
        payload,
    )


def _bundle_payload(bundle: ContextBundle) -> Mapping[str, Any]:
    return {
        "schema_version": bundle.schema_version,
        "config_hash": bundle.config_hash,
        "target_document_id": bundle.target_document_id,
        "target_asof": bundle.target_asof,
        "primary_topic_code": bundle.primary_topic_code,
        "secondary_topic_code": bundle.secondary_topic_code,
        "generic_task": bundle.generic_task,
        "records": [asdict(record) for record in bundle.records],
        "bundle_hash": bundle.bundle_hash,
        "compiler_audit": dict(bundle.compiler_audit),
    }


def _bundle_from_payload(value: Mapping[str, Any]) -> ContextBundle:
    return ContextBundle(
        schema_version=str(value["schema_version"]),
        config_hash=str(value["config_hash"]),
        target_document_id=str(value["target_document_id"]),
        target_asof=str(value["target_asof"]),
        primary_topic_code=str(value["primary_topic_code"]),
        secondary_topic_code=(str(value["secondary_topic_code"]) if value.get("secondary_topic_code") else None),
        generic_task=str(value["generic_task"]),
        records=tuple(ContextRecord(**dict(record)) for record in value["records"]),
        bundle_hash=str(value["bundle_hash"]),
        compiler_audit=dict(value.get("compiler_audit") or {}),
    )


def _bundle_with_config_hash(
    bundle: ContextBundle,
    *,
    config_hash: str,
) -> ContextBundle:
    """只替换运行控制身份并重算 bundle hash；正文/PIT 编译结果不变。"""

    identity = {
        "schema_version": bundle.schema_version,
        "config_hash": config_hash,
        "target_asof": bundle.target_asof,
        "primary_topic_code": bundle.primary_topic_code,
        "secondary_topic_code": bundle.secondary_topic_code,
        "generic_task": bundle.generic_task,
        "records": [asdict(record) for record in bundle.records],
        "compiler_audit": dict(bundle.compiler_audit),
    }
    return ContextBundle(
        schema_version=bundle.schema_version,
        config_hash=config_hash,
        target_document_id=bundle.target_document_id,
        target_asof=bundle.target_asof,
        primary_topic_code=bundle.primary_topic_code,
        secondary_topic_code=bundle.secondary_topic_code,
        generic_task=bundle.generic_task,
        records=bundle.records,
        bundle_hash=_hash_json(identity),
        compiler_audit=dict(bundle.compiler_audit),
    )


def _read_hashed_json(path: Path, *, hash_field: str) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise FormalSpecializationError(f"JSON 非法: {path}") from exc
    if not isinstance(value, dict):
        raise FormalSpecializationError(f"JSON 顶层非对象: {path}")
    actual_hash = value.get(hash_field)
    unsigned = dict(value)
    unsigned.pop(hash_field, None)
    if actual_hash != _hash_json(unsigned):
        raise FormalSpecializationError(f"{hash_field} 校验失败: {path}")
    return value


def _target_exclusions(
    registry: pd.DataFrame,
    document_id: str,
) -> tuple[str, ...]:
    rows = registry.loc[registry["document_id"].astype(str).eq(document_id)]
    if len(rows) != 1:
        raise FormalSpecializationError(f"probe registry 未唯一命中: {document_id}")
    row = rows.iloc[0]
    mask = pd.Series(False, index=registry.index)
    for field in ("exact_cluster_id", "near_cluster_id"):
        value = row.get(field)
        if pd.notna(value) and str(value).strip():
            mask |= registry[field].astype(str).eq(str(value))
    values = set(registry.loc[mask, "document_id"].astype(str))
    values.add(document_id)
    return tuple(sorted(values))


def _eligible_probe_rows(
    source: TrainingInitializationSource,
    *,
    master_seed: int,
    count: int,
    context_days: int,
) -> pd.DataFrame:
    rows = source.train_rows.copy()
    rows["publish_ts_parsed"] = pd.to_datetime(rows["publish_ts"])
    rows = rows.loc[rows["quality_status"].eq("usable")].copy()
    eligible: list[int] = []
    for index, row in rows.iterrows():
        left = row["publish_ts_parsed"] - pd.Timedelta(days=context_days)
        prior = rows.loc[
            rows["publish_ts_parsed"].ge(left)
            & rows["publish_ts_parsed"].lt(row["publish_ts_parsed"])
            & rows["primary_topic_code"].eq(row["primary_topic_code"])
        ]
        if not prior.empty:
            eligible.append(index)
    rows = rows.loc[eligible].copy()
    if len(rows) < count:
        raise FormalSpecializationError("具备同 Topic 历史上下文的 train probe 不足")
    rows["seed_rank"] = rows["document_id"].map(
        lambda value: sha256(f"{master_seed}|specialization_probe|{value}".encode()).hexdigest()
    )
    selected: list[pd.Series] = []
    for _, group in rows.sort_values(["primary_topic_code", "seed_rank"], kind="stable").groupby(
        "primary_topic_code", sort=True
    ):
        selected.append(group.iloc[0])
        if len(selected) == count:
            break
    if len(selected) < count:
        used = {str(row.document_id) for row in selected}
        remaining = rows.loc[~rows["document_id"].astype(str).isin(used)].sort_values("seed_rank", kind="stable")
        selected.extend(remaining.iloc[: count - len(selected)].itertuples(index=False))
    result = pd.DataFrame([row._asdict() if hasattr(row, "_asdict") else row.to_dict() for row in selected])
    if len(result) != count or result["document_id"].nunique() != count:
        raise FormalSpecializationError("固定 probe 选择未得到唯一目标")
    return result.sort_values("document_id", kind="stable").reset_index(drop=True)


def _has_semantic_contribution(result: NodeResult) -> bool:
    return any(
        bool(result.payload[field])
        for field in (
            "evidence",
            "conflicts",
            "causal_edges",
            "causal_chains",
            "conclusions",
            "unresolved_conflicts",
        )
    )


class FormalSpecializationRunner(ConfigBound):
    """Probe Trace 可逐条 resume；正式向量缺失时返回可调度批任务。"""

    def __init__(
        self,
        cfg: ProjectConfig,
        *,
        network: ContextNetwork,
        context_builder: ContextBundleBuilder | None = None,
        output_root: str | Path | None = None,
    ) -> None:
        super().__init__(cfg)
        self.network = network
        self.context_builder = context_builder or ContextBundleBuilder(cfg)
        self.writer = CacheWriter(
            "panyue",
            "agent",
            FORMAL_SPECIALIZATION_CACHE_NAME,
            root=output_root,
        )

    def _migration(self, cfg: ProjectConfig) -> Mapping[str, Any]:
        migration = cfg.get("runtime.provider_circuit_breaker.migration")
        if (
            not isinstance(migration, Mapping)
            or migration.get("enabled") is not True
            or migration.get("policy") != "verified_runtime_control_only"
        ):
            raise FormalSpecializationError("p2→p3 迁移配置未冻结")
        if cfg.runtime_control_base_hash != migration.get("source_config_hash"):
            raise FormalSpecializationError("p2→p3 runtime-control base hash 漂移")
        return migration

    @staticmethod
    def _migration_applies(cfg: ProjectConfig) -> bool:
        migration = cfg.get("runtime.provider_circuit_breaker.migration")
        return bool(
            isinstance(migration, Mapping)
            and migration.get("enabled") is True
            and cfg.experiment == migration.get("source_experiment")
        )

    def _source_context_root(
        self,
        cfg: ProjectConfig,
        state: ContextNetworkState,
    ) -> Path:
        migration = self._migration(cfg)
        if state.dataset_hash != migration.get("source_dataset_hash"):
            raise FormalSpecializationError("p2→p3 dataset_hash 漂移")
        if state.context_hash != migration.get("source_context_hash"):
            raise FormalSpecializationError("p2→p3 context_hash 漂移")
        return (
            self.writer.root
            / str(migration["source_config_hash"])
            / state.dataset_hash
            / "contexts"
            / state.context_hash
        )

    def _audit_p2_source_inventory(
        self,
        cfg: ProjectConfig,
        *,
        state: ContextNetworkState,
        target_root: Path,
    ) -> Mapping[str, Any]:
        """全量确认 82 个成功与 6 个历史 outage；不改变任何 p2 文件。"""

        migration = self._migration(cfg)
        source_root = self._source_context_root(cfg, state)
        source_node_root = source_root / "probe_node_resume"
        if not source_node_root.is_dir():
            raise FormalSpecializationError("p2 specialization 来源不存在")
        resume_paths = sorted(
            source_node_root.glob("*/repeat_*/layer_*/*.json")
        )
        ledger_paths = sorted(
            source_node_root.glob(
                "*/repeat_*/attempt_ledger/layer_*/*.json"
            )
        )
        resume_by_key: dict[tuple[str, str, str, str], Path] = {}
        for path in resume_paths:
            parts = path.relative_to(source_node_root).parts
            if len(parts) != 4:
                raise FormalSpecializationError(f"p2 resume 路径非法: {path}")
            key = (parts[0], parts[1], parts[2], parts[3])
            resume_by_key[key] = path
        ledger_by_key: dict[tuple[str, str, str, str], Path] = {}
        for path in ledger_paths:
            parts = path.relative_to(source_node_root).parts
            if len(parts) != 5 or parts[2] != "attempt_ledger":
                raise FormalSpecializationError(f"p2 ledger 路径非法: {path}")
            key = (parts[0], parts[1], parts[3], parts[4])
            ledger_by_key[key] = path
        if set(resume_by_key) - set(ledger_by_key):
            raise FormalSpecializationError("p2 成功 resume 缺对应 ledger")

        source_config_hash = str(migration["source_config_hash"])
        source_runtime_hash = str(migration["source_runtime_protocol_hash"])
        system_prompt_hash = sha256(
            self.network.system_prompt.encode("utf-8")
        ).hexdigest()
        success_entries: list[Mapping[str, Any]] = []
        outage_entries: list[Mapping[str, Any]] = []
        for key, ledger_path in ledger_by_key.items():
            ledger = _read_hashed_json(ledger_path, hash_field="ledger_hash")
            expected_identity = {
                "config_hash": source_config_hash,
                "runtime_protocol_hash": source_runtime_hash,
                "role": "workspace",
                "model": cfg.get("models.workspace.model"),
                "cli_version": cfg.get("models.workspace.expected_cli_version"),
                "max_attempts": cfg.get("models.workspace.max_attempts"),
                "system_prompt_hash": system_prompt_hash,
            }
            actual_identity = {
                field: ledger.get(field) for field in expected_identity
            }
            if actual_identity != expected_identity:
                raise FormalSpecializationError(
                    f"p2 ledger 运行身份漂移: {ledger_path}"
                )
            has_success = isinstance(ledger.get("successful_invocation"), Mapping)
            try:
                audit = audit_retry_ledger(
                    cfg,
                    ledger,
                    role="workspace",
                    require_success=has_success,
                    expected_config_hash=source_config_hash,
                )
            except QoderRuntimeError as exc:
                raise FormalSpecializationError(
                    f"p2 ledger retry 血缘失败: {ledger_path}: {exc}"
                ) from exc
            resume_path = resume_by_key.get(key)
            if has_success:
                if resume_path is None:
                    raise FormalSpecializationError("p2 成功 ledger 缺 node resume")
                saved = _read_hashed_json(
                    resume_path,
                    hash_field="resume_hash",
                )
                if (
                    saved.get("schema_version") != LEGACY_PROBE_NODE_RESUME_SCHEMA
                    or saved.get("config_hash") != source_config_hash
                    or saved.get("dataset_hash") != state.dataset_hash
                    or saved.get("context_hash") != state.context_hash
                ):
                    raise FormalSpecializationError(
                        f"p2 node resume 身份漂移: {resume_path}"
                    )
                success_entries.append(
                    {
                        "key": list(key),
                        "resume_sha256": sha256(resume_path.read_bytes()).hexdigest(),
                        "ledger_hash": ledger["ledger_hash"],
                        "success_attempt": audit["success_attempt"],
                    }
                )
                continue
            if resume_path is not None:
                raise FormalSpecializationError("p2 失败 ledger 不得有 node resume")
            tail = 0
            for attempt in reversed(list(ledger.get("attempts") or [])):
                envelope = attempt.get("envelope")
                if not isinstance(envelope, Mapping):
                    break
                if classify_provider_transient_error(cfg, envelope) is None:
                    break
                tail += 1
            minimum_tail = int(
                migration["minimum_consecutive_transient_tail"]
            )
            if tail < minimum_tail:
                raise FormalSpecializationError(
                    f"p2 非成功 ledger 不满足 outage 尾部: {ledger_path}"
                )
            outage_entries.append(
                {
                    "key": list(key),
                    "ledger_hash": ledger["ledger_hash"],
                    "attempt_count": audit["attempt_count"],
                    "provider_transient_tail": tail,
                }
            )

        expected_successes = int(migration["expected_successful_node_count"])
        expected_outages = int(migration["expected_legacy_outage_node_count"])
        if len(success_entries) != expected_successes:
            raise FormalSpecializationError(
                f"p2 成功节点数漂移: {len(success_entries)} != {expected_successes}"
            )
        if len(outage_entries) != expected_outages:
            raise FormalSpecializationError(
                f"p2 outage 节点数漂移: {len(outage_entries)} != {expected_outages}"
            )
        report: dict[str, Any] = {
            "schema_version": "p2_runtime_control_source_inventory.v1",
            "policy": "verified_runtime_control_only",
            "target_config_hash": cfg.config_hash,
            "runtime_control_base_hash": cfg.runtime_control_base_hash,
            "dataset_hash": state.dataset_hash,
            "context_hash": state.context_hash,
            "source_config_hash": source_config_hash,
            "source_runtime_protocol_hash": source_runtime_hash,
            "source_context_path": str(source_root.relative_to(self.writer.root)),
            "successful_node_count": len(success_entries),
            "legacy_outage_node_count": len(outage_entries),
            "successful_node_set_hash": _hash_json(success_entries),
            "legacy_outage_set_hash": _hash_json(outage_entries),
            "legacy_outages": outage_entries,
            "source_files_mutated": 0,
        }
        report["artifact_hash"] = _hash_json(report)
        _atomic_json(target_root / "migration" / "source_inventory.json", report)
        return report

    def _migrate_p2_layer_results(
        self,
        cfg: ProjectConfig,
        *,
        state: ContextNetworkState,
        bundle: ContextBundle,
        probe_id: str,
        repeat: int,
        target_node_root: Path,
        layer_id: int,
        parent_results: Sequence[NodeResult],
    ) -> None:
        """逐节点五重勾稽后写 target resume 引用；旧文件始终只读。"""

        migration = self._migration(cfg)
        source_config_hash = str(migration["source_config_hash"])
        source_runtime_hash = str(migration["source_runtime_protocol_hash"])
        source_bundle = _bundle_with_config_hash(
            bundle,
            config_hash=source_config_hash,
        )
        source_node_root = (
            self._source_context_root(cfg, state)
            / "probe_node_resume"
            / probe_id.replace(":", "_")
            / f"repeat_{repeat:02d}"
        )
        nodes = state.layer_1 if layer_id == 1 else state.layer_2
        parent_payload_hash = _hash_json(
            [result.payload for result in parent_results]
        )
        system_prompt_hash = sha256(
            self.network.system_prompt.encode("utf-8")
        ).hexdigest()
        for node in nodes:
            target_path = (
                target_node_root
                / f"layer_{layer_id}"
                / f"{node.node_id}.json"
            )
            if target_path.is_file():
                continue
            source_resume_path = (
                source_node_root
                / f"layer_{layer_id}"
                / f"{node.node_id}.json"
            )
            if not source_resume_path.is_file():
                continue
            saved = _read_hashed_json(
                source_resume_path,
                hash_field="resume_hash",
            )
            expected_resume = {
                "schema_version": LEGACY_PROBE_NODE_RESUME_SCHEMA,
                "config_hash": source_config_hash,
                "dataset_hash": state.dataset_hash,
                "context_hash": state.context_hash,
                "bundle_hash": source_bundle.bundle_hash,
                "probe_id": probe_id,
                "repeat": repeat,
                "layer_id": layer_id,
                "node_id": node.node_id,
                "parent_payload_hash": parent_payload_hash,
                "system_prompt_hash": system_prompt_hash,
                "node_prompt_hash": state.prompt_hashes[node.node_id],
            }
            if {key: saved.get(key) for key in expected_resume} != expected_resume:
                raise FormalSpecializationError(
                    f"p2 node resume 精确身份漂移: {source_resume_path}"
                )
            source_result = _node_from_payload(saved["node_result"])
            request = build_node_request(
                cfg,
                bundle=source_bundle,
                state=state,
                node=node,
                parent_results=parent_results,
                runtime_config_hash=source_config_hash,
            )
            source_request_hash = request_identity_hash(request)
            snapshot = request.get("_workspace_snapshot")
            if not isinstance(snapshot, Mapping):
                raise FormalSpecializationError("p2 request 缺 workspace snapshot")
            rebuilt_runtime_hash = workspace_runtime_protocol_hash(
                cfg,
                snapshot,
                runtime_protocol_version=str(
                    migration["source_runtime_protocol_version"]
                ),
            )
            if rebuilt_runtime_hash != source_runtime_hash:
                raise FormalSpecializationError("p2 runtime protocol 无法精确重建")
            source_ledger_path = (
                source_node_root
                / "attempt_ledger"
                / f"layer_{layer_id}"
                / f"{node.node_id}.json"
            )
            ledger = _read_hashed_json(
                source_ledger_path,
                hash_field="ledger_hash",
            )
            expected_ledger = {
                "config_hash": source_config_hash,
                "request_hash": source_request_hash,
                "system_prompt_hash": system_prompt_hash,
                "runtime_protocol_hash": source_runtime_hash,
                "role": "workspace",
                "model": cfg.get("models.workspace.model"),
                "cli_version": cfg.get("models.workspace.expected_cli_version"),
                "max_attempts": cfg.get("models.workspace.max_attempts"),
            }
            if {key: ledger.get(key) for key in expected_ledger} != expected_ledger:
                raise FormalSpecializationError(
                    f"p2 ledger/request 身份漂移: {source_ledger_path}"
                )
            try:
                audit_retry_ledger(
                    cfg,
                    ledger,
                    role="workspace",
                    expected_config_hash=source_config_hash,
                )
            except QoderRuntimeError as exc:
                raise FormalSpecializationError(
                    f"p2 成功 ledger 审计失败: {source_ledger_path}: {exc}"
                ) from exc
            invocation_payload = _invocation_payload(source_result.invocation)
            if ledger.get("successful_invocation") != invocation_payload:
                raise FormalSpecializationError("p2 resume 与 ledger invocation 不同源")
            if (
                invocation_payload.get("request_hash") != source_request_hash
                or invocation_payload.get("system_prompt_hash") != system_prompt_hash
                or invocation_payload.get("tool_contract_hash") != source_runtime_hash
                or invocation_payload.get("model") != cfg.get("models.workspace.model")
                or invocation_payload.get("cli_version")
                != cfg.get("models.workspace.expected_cli_version")
                or invocation_payload.get("response_hash")
                != _hash_json(source_result.payload)
            ):
                raise FormalSpecializationError("p2 invocation/payload 精确血缘漂移")
            inherited_source_ids = {
                str(source_id)
                for result in parent_results
                for atom_type in (
                    "evidence",
                    "conflicts",
                    "causal_edges",
                    "causal_chains",
                    "conclusions",
                )
                for atom in result.payload[atom_type]
                for source_id in atom["source_document_ids"]
            }
            validated = self.network._validate_precomputed_result(
                source_result,
                expected_node=node,
                expected_parent_ids=tuple(
                    result.node_id for result in parent_results
                ),
                allowed_source_ids=(
                    set(bundle.allowed_source_document_ids)
                    | inherited_source_ids
                ),
            )
            lineage = {
                "schema_version": "verified_runtime_control_reuse.v1",
                "policy": "verified_runtime_control_only",
                "source_config_hash": source_config_hash,
                "target_config_hash": cfg.config_hash,
                "runtime_control_base_hash": cfg.runtime_control_base_hash,
                "source_bundle_hash": source_bundle.bundle_hash,
                "target_bundle_hash": bundle.bundle_hash,
                "source_request_hash": source_request_hash,
                "source_runtime_protocol_hash": source_runtime_hash,
                "source_resume_path": str(
                    source_resume_path.relative_to(self.writer.root)
                ),
                "source_resume_sha256": sha256(
                    source_resume_path.read_bytes()
                ).hexdigest(),
                "source_ledger_path": str(
                    source_ledger_path.relative_to(self.writer.root)
                ),
                "source_ledger_sha256": sha256(
                    source_ledger_path.read_bytes()
                ).hexdigest(),
                "source_ledger_hash": ledger["ledger_hash"],
                "payload_hash": validated.payload_hash,
                "source_files_mutated": 0,
                "new_model_invocation_count": 0,
            }
            lineage["lineage_hash"] = _hash_json(lineage)
            _save_node_resume(
                target_node_root,
                cfg=cfg,
                state=state,
                bundle=bundle,
                probe_id=probe_id,
                repeat=repeat,
                result=validated,
                parent_payload_hash=parent_payload_hash,
                system_prompt_hash=system_prompt_hash,
                node_prompt_hashes=state.prompt_hashes,
                result_origin="verified_runtime_control_reuse",
                reuse_lineage=lineage,
            )

    def run_or_prepare_embedding(
        self,
        cfg: ProjectConfig,
        *,
        source: TrainingInitializationSource,
        registry: pd.DataFrame,
        state: ContextNetworkState,
        store: FormalEmbeddingStore,
    ) -> ContextNetworkState | SpecializationPending:
        self.require_config(cfg)
        count = int(cfg.get("training.acceptance_replay_samples"))
        repeats = int(cfg.get("initializer.specialization_probe.repeats"))
        probes = _eligible_probe_rows(
            source,
            master_seed=state.master_seed,
            count=count,
            context_days=int(cfg.get("data.sample.context_days")),
        )
        root = self.writer.root / cfg.config_hash / state.dataset_hash / "contexts" / state.context_hash
        source_inventory = (
            self._audit_p2_source_inventory(
                cfg,
                state=state,
                target_root=root,
            )
            if self._migration_applies(cfg)
            else None
        )
        selection = {
            "schema_version": FORMAL_SPECIALIZATION_SCHEMA,
            "config_hash": cfg.config_hash,
            "dataset_hash": state.dataset_hash,
            "master_seed": state.master_seed,
            "specialization_candidate_index": state.initialization_manifest["specialization_candidate_index"],
            "specialization_candidate_lineage": state.initialization_manifest.get(
                "specialization_candidate_lineage", {}
            ),
            "selection_rule": (
                "one_seeded_usable_document_per_primary_topic_then_seed_rank;"
                "requires_prior_same_topic_within_context_window"
            ),
            "probe_count_source": "training.acceptance_replay_samples",
            "probe_ids": list(probes["document_id"].astype(str)),
            "repeats": repeats,
        }
        selection["selection_hash"] = _hash_json(selection)
        _atomic_json(root / "probe_selection.json", selection)
        executions: list[ProbeExecution] = []
        for probe in probes.itertuples(index=False):
            document_id = str(probe.document_id)
            bundle = self.context_builder.build(
                cfg,
                target_document_id=document_id,
                target_asof=str(probe.publish_ts),
                primary_topic_code=str(probe.primary_topic_code),
                secondary_topic_code=(
                    str(probe.secondary_topic_code) if getattr(probe, "secondary_topic_code", None) else None
                ),
                generic_task=("基于目标时点前可见材料，分析证据、核心矛盾、因果链、条件边界与市场结论。"),
                excluded_document_ids=_target_exclusions(registry, document_id),
            )
            if not bundle.records:
                raise FormalSpecializationError(f"probe 上下文为空: {document_id}")
            for repeat in range(repeats):
                path = root / "probe_runs" / document_id.replace(":", "_") / f"repeat_{repeat:02d}.json"
                if path.is_file():
                    saved = json.loads(path.read_text(encoding="utf-8"))
                    if (
                        saved.get("config_hash") != cfg.config_hash
                        or saved.get("context_hash") != state.context_hash
                        or saved.get("node_prompt_hashes") != state.prompt_hashes
                    ):
                        raise FormalSpecializationError("probe resume 身份漂移")
                    execution = ProbeExecution(
                        probe_id=document_id,
                        repeat=repeat,
                        bundle=_bundle_from_payload(saved["bundle"]),
                        layer_1=tuple(_node_from_payload(value) for value in saved["layer_1"]),
                        layer_2=tuple(_node_from_payload(value) for value in saved["layer_2"]),
                    )
                else:
                    node_resume_root = (
                        root / "probe_node_resume" / document_id.replace(":", "_") / f"repeat_{repeat:02d}"
                    )
                    system_prompt_hash = sha256(self.network.system_prompt.encode("utf-8")).hexdigest()
                    if self._migration_applies(cfg):
                        self._migrate_p2_layer_results(
                            cfg,
                            state=state,
                            bundle=bundle,
                            probe_id=document_id,
                            repeat=repeat,
                            target_node_root=node_resume_root,
                            layer_id=1,
                            parent_results=tuple(),
                        )
                    layer_1_resume = _load_node_resume(
                        node_resume_root,
                        cfg=cfg,
                        state=state,
                        bundle=bundle,
                        probe_id=document_id,
                        repeat=repeat,
                        layer_id=1,
                        node_ids=[node.node_id for node in state.layer_1],
                        parent_payload_hash=_hash_json([]),
                        system_prompt_hash=system_prompt_hash,
                        node_prompt_hashes=state.prompt_hashes,
                    )
                    layer_2_resume: tuple[NodeResult, ...] = tuple()
                    if len(layer_1_resume) == len(state.layer_1):
                        if self._migration_applies(cfg):
                            self._migrate_p2_layer_results(
                                cfg,
                                state=state,
                                bundle=bundle,
                                probe_id=document_id,
                                repeat=repeat,
                                target_node_root=node_resume_root,
                                layer_id=2,
                                parent_results=layer_1_resume,
                            )
                        layer_2_resume = _load_node_resume(
                            node_resume_root,
                            cfg=cfg,
                            state=state,
                            bundle=bundle,
                            probe_id=document_id,
                            repeat=repeat,
                            layer_id=2,
                            node_ids=[node.node_id for node in state.layer_2],
                            parent_payload_hash=_hash_json([result.payload for result in layer_1_resume]),
                            system_prompt_hash=system_prompt_hash,
                            node_prompt_hashes=state.prompt_hashes,
                        )

                    def save_node(
                        result: NodeResult,
                        parent_payload_hash: str,
                        *,
                        _resume_root: Path = node_resume_root,
                        _bundle: ContextBundle = bundle,
                        _document_id: str = document_id,
                        _repeat: int = repeat,
                        _system_prompt_hash: str = system_prompt_hash,
                    ) -> None:
                        _save_node_resume(
                            _resume_root,
                            cfg=cfg,
                            state=state,
                            bundle=_bundle,
                            probe_id=_document_id,
                            repeat=_repeat,
                            result=result,
                            parent_payload_hash=parent_payload_hash,
                            system_prompt_hash=_system_prompt_hash,
                            node_prompt_hashes=state.prompt_hashes,
                        )

                    layer_1, layer_2 = self.network.run_nodes(
                        cfg,
                        bundle=bundle,
                        state=state,
                        precomputed_layer_1=layer_1_resume,
                        precomputed_layer_2=layer_2_resume,
                        on_node_result=save_node,
                        attempt_ledger_root=(
                            node_resume_root / "attempt_ledger"
                        ),
                    )
                    execution = ProbeExecution(
                        probe_id=document_id,
                        repeat=repeat,
                        bundle=bundle,
                        layer_1=layer_1,
                        layer_2=layer_2,
                    )
                    trace = {
                        "schema_version": FORMAL_SPECIALIZATION_SCHEMA,
                        "config_hash": cfg.config_hash,
                        "dataset_hash": state.dataset_hash,
                        "context_hash": state.context_hash,
                        "node_prompt_hashes": state.prompt_hashes,
                        "probe_id": document_id,
                        "repeat": repeat,
                        "bundle": _bundle_payload(bundle),
                        "layer_1": [_node_payload(value) for value in layer_1],
                        "layer_2": [_node_payload(value) for value in layer_2],
                    }
                    trace["trace_hash"] = _hash_json(trace)
                    _atomic_json(path, trace)
                executions.append(execution)

        retry_recoverability_audit = _retry_recoverability_audit(
            cfg,
            root=root,
            probe_ids=tuple(map(str, selection["probe_ids"])),
            repeats=repeats,
            state=state,
            executions=executions,
        )
        behavior_texts: list[str] = []
        ordered = sorted(executions, key=lambda item: (item.probe_id, item.repeat))
        for execution in ordered:
            layer_1_texts, layer_2_texts = self.network.behavior_texts(
                cfg,
                state=state,
                layer_1=execution.layer_1,
                layer_2=execution.layer_2,
            )
            behavior_texts.extend((*layer_1_texts, *layer_2_texts))
        prompt_texts = [node.render_prompt(initializer_version=state.initializer_version) for node in state.nodes]
        job = store.create_job(
            cfg,
            job_label=f"specialization_{selection['selection_hash']}",
            texts=(*behavior_texts, *prompt_texts),
        )
        if job.input_count:
            return SpecializationPending(
                stage="behavior_embedding",
                embedding_job=job,
                probe_count=count,
                repeat_count=repeats,
            )

        dimension = int(cfg.get("models.embedding.output_dimension"))
        l1 = np.empty((count, repeats, 8, dimension), dtype=np.float32)
        heads = np.empty((count, repeats, 4, dimension), dtype=np.float32)
        l2_nodes = np.empty((count, repeats, 8, dimension), dtype=np.float32)
        probe_ids = tuple(sorted(probes["document_id"].astype(str)))
        by_key = {(item.probe_id, item.repeat): item for item in ordered}
        node_ids = tuple(node.node_id for node in state.nodes)
        liveness = np.zeros((count, repeats, len(node_ids)), dtype=bool)
        for probe_index, probe_id in enumerate(probe_ids):
            for repeat in range(repeats):
                execution = by_key[(probe_id, repeat)]
                l1_texts, l2_texts = self.network.behavior_texts(
                    cfg,
                    state=state,
                    layer_1=execution.layer_1,
                    layer_2=execution.layer_2,
                )
                l1[probe_index, repeat] = store.encode(cfg, l1_texts)
                l2_nodes[probe_index, repeat] = store.encode(cfg, l2_texts)
                heads[probe_index, repeat], _ = dense_beta_project(
                    cfg,
                    state,
                    l2_nodes[probe_index, repeat],
                )
                all_results = (*execution.layer_1, *execution.layer_2)
                if tuple(result.node_id for result in all_results) != node_ids:
                    raise FormalSpecializationError("probe 16节点顺序漂移")
                liveness[probe_index, repeat] = [
                    _has_semantic_contribution(result)
                    for result in all_results
                ]

        report = BehaviorSpecializationGate(cfg).evaluate(
            cfg,
            state=state,
            probe_ids=probe_ids,
            layer_1_embeddings=l1,
            alpha_head_embeddings=heads,
            layer_2_node_embeddings=l2_nodes,
            node_liveness=liveness,
            deterministic_quality_contract_passed=True,
            master_seed=state.master_seed,
            prompt_embeddings=store.encode(cfg, prompt_texts),
        )
        node_liveness_totals = {
            node_id: int(liveness[:, :, node_index].sum())
            for node_index, node_id in enumerate(node_ids)
        }
        accepted = (
            accept_specialization_report(
                state,
                report,
                node_coverage=node_liveness_totals,
            )
            if report.passed
            else None
        )
        final = {
            "schema_version": FORMAL_SPECIALIZATION_SCHEMA,
            "config_hash": cfg.config_hash,
            "dataset_hash": state.dataset_hash,
            "selection_hash": selection["selection_hash"],
            "context_hash_before": state.context_hash,
            "specialization_candidate_index": state.initialization_manifest["specialization_candidate_index"],
            "specialization_candidate_lineage": state.initialization_manifest.get(
                "specialization_candidate_lineage", {}
            ),
            "capability_projection_version": state.initialization_manifest["capability_projection_version"],
            "prompt_template_version": state.initialization_manifest["prompt_template_version"],
            "context_hash_after": (accepted.context_hash if accepted is not None else None),
            "status": "PASS" if report.passed else "FAIL",
            "gate_name": "G0_INIT_TRAINABILITY.v3",
            "teacher_target_coverage_evaluated": False,
            "node_liveness_totals": node_liveness_totals,
            "retry_recoverability_audit": dict(
                retry_recoverability_audit
            ),
            "p2_runtime_control_source_inventory": (
                dict(source_inventory)
                if source_inventory is not None
                else None
            ),
            "report": report.to_dict(),
        }
        final["artifact_hash"] = _hash_json(final)
        _atomic_json(root / "specialization_report.json", final)
        if not report.passed:
            raise FormalSpecializationError("G0 初始化可训练性硬门未通过")
        if accepted is None:
            raise FormalSpecializationError("G0 通过但 accepted state 缺失")
        return accepted
