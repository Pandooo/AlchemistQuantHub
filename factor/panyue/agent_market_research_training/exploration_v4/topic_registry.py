"""v4 年度 PIT Qoder Topic 聚合、三篇门与 UNKNOWN 旁路。"""

from __future__ import annotations

import hashlib
import json
import os
from collections import Counter
from collections.abc import Mapping, Sequence
from concurrent.futures import Future, ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from quant_core.data.adapter.cache_writer import CacheWriter
from quant_core.runtime import resolve_cache_dir

from .config import V4ConfigBound, V4ProjectConfig
from .data import V4DataManager, V4Document
from .lineage import resolve_topic_root
from .qoder_runtime import (
    V4QoderInvocation,
    V4QoderRuntime,
    V4QoderRuntimeError,
)


class V4TopicRegistryError(RuntimeError):
    """年度聚合响应、最少样本门或 Registry 身份失败。"""


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _hash_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _atomic_json(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(
        json.dumps(value, ensure_ascii=False, sort_keys=True).encode("utf-8")
    )
    os.replace(tmp, path)


def _utc_now() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def _snapshot_cutoff(cfg: V4ProjectConfig, snapshot_year: int) -> str:
    fit_cutoff = pd.Timestamp(cfg.get(cfg, "data.topic_registry.fit_cutoff"))
    year_end = pd.Timestamp(year=snapshot_year + 1, month=1, day=1)
    return min(fit_cutoff, year_end).isoformat()


def _snapshot_document_hash(documents: Sequence[V4Document]) -> str:
    payload = [
        (doc.document_id, doc.ann_date, doc.content_hash)
        for doc in sorted(
            documents,
            key=lambda item: (item.ann_date, item.document_id),
        )
    ]
    return _hash_text(_canonical_json(payload))


def _effective_topic_label(record: V4DocumentTopicRecord) -> str:
    """统一 Topic 与旁路状态，供跨快照漂移审计使用。"""

    return record.primary_topic_code or record.value_status


def _topic_drift_audit(
    results: Sequence[V4AnnualTopicResult],
) -> dict[str, Any]:
    """从年度累计快照确定性生成标签漂移与出生快照迁移审计。"""

    by_year = {
        result.slice_year: {
            record.document_id: record for record in result.records
        }
        for result in results
    }
    adjacent_snapshots: list[dict[str, Any]] = []
    for previous, current in zip(results, results[1:], strict=False):
        previous_records = by_year[previous.slice_year]
        current_records = by_year[current.slice_year]
        common_ids = sorted(previous_records.keys() & current_records.keys())
        transitions: Counter[tuple[str, str]] = Counter()
        topic_to_topic = 0
        topic_to_non_topic = 0
        non_topic_to_topic = 0
        non_topic_to_non_topic = 0
        for document_id in common_ids:
            before = previous_records[document_id]
            after = current_records[document_id]
            before_label = _effective_topic_label(before)
            after_label = _effective_topic_label(after)
            if before_label == after_label:
                continue
            transitions[(before_label, after_label)] += 1
            before_is_topic = before.primary_topic_code is not None
            after_is_topic = after.primary_topic_code is not None
            if before_is_topic and after_is_topic:
                topic_to_topic += 1
            elif before_is_topic:
                topic_to_non_topic += 1
            elif after_is_topic:
                non_topic_to_topic += 1
            else:
                non_topic_to_non_topic += 1
        changed = sum(transitions.values())
        adjacent_snapshots.append(
            {
                "from_snapshot_year": previous.slice_year,
                "to_snapshot_year": current.slice_year,
                "common_document_count": len(common_ids),
                "changed_document_count": changed,
                "changed_document_rate": (
                    changed / len(common_ids) if common_ids else 0.0
                ),
                "topic_to_topic_change_count": topic_to_topic,
                "topic_to_non_topic_change_count": topic_to_non_topic,
                "non_topic_to_topic_change_count": non_topic_to_topic,
                "non_topic_to_non_topic_change_count": non_topic_to_non_topic,
                "transitions": [
                    {
                        "from_label": before,
                        "to_label": after,
                        "document_count": count,
                    }
                    for (before, after), count in sorted(transitions.items())
                ],
            }
        )

    final_result = results[-1]
    final_records = by_year[final_result.slice_year]
    birth_transitions: Counter[tuple[str, str]] = Counter()
    birth_year_counts: Counter[int] = Counter()
    birth_year_changes: Counter[int] = Counter()
    for document_id, final_record in final_records.items():
        birth_year = pd.Timestamp(final_record.ann_date).year
        birth_record = by_year.get(birth_year, {}).get(document_id)
        if birth_record is None:
            raise V4TopicRegistryError(
                f"文档缺出生快照标签: {document_id} / {birth_year}"
            )
        before_label = _effective_topic_label(birth_record)
        after_label = _effective_topic_label(final_record)
        birth_transitions[(before_label, after_label)] += 1
        birth_year_counts[birth_year] += 1
        if before_label != after_label:
            birth_year_changes[birth_year] += 1
    birth_changed = sum(
        count
        for (before, after), count in birth_transitions.items()
        if before != after
    )
    birth_to_final = {
        "final_snapshot_year": final_result.slice_year,
        "document_count": len(final_records),
        "changed_document_count": birth_changed,
        "changed_document_rate": (
            birth_changed / len(final_records) if final_records else 0.0
        ),
        "by_birth_year": {
            str(year): {
                "document_count": count,
                "changed_document_count": birth_year_changes[year],
                "changed_document_rate": (
                    birth_year_changes[year] / count if count else 0.0
                ),
            }
            for year, count in sorted(birth_year_counts.items())
        },
        "migration_matrix": [
            {
                "birth_label": before,
                "final_label": after,
                "document_count": count,
            }
            for (before, after), count in sorted(birth_transitions.items())
        ],
    }
    return {
        "schema_version": "v4_topic_drift_audit.v1",
        "snapshot_mapping_key": ["snapshot_year", "document_id"],
        "adjacent_snapshots": adjacent_snapshots,
        "birth_to_final_snapshot": birth_to_final,
    }


def _required_text(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise V4TopicRegistryError(f"{field} 必须为非空字符串")
    return value.strip()


def _optional_code(value: Any, field: str, allowed: frozenset[str]) -> str | None:
    if value is None:
        return None
    code = _required_text(value, field)
    if code not in allowed:
        raise V4TopicRegistryError(f"{field} 非法: {code}")
    return code


@dataclass(frozen=True)
class V4AnnualCluster:
    slice_year: int
    topic_code: str
    cluster_id: str
    cluster_label: str
    cluster_rationale: str
    pre_gate_member_document_ids: tuple[str, ...]
    accepted_member_document_ids: tuple[str, ...]
    gate_status: str
    min_cluster_documents: int

    def to_dict(self) -> dict[str, Any]:
        return {
            **asdict(self),
            "snapshot_year": self.slice_year,
            "pre_gate_member_document_ids": list(
                self.pre_gate_member_document_ids
            ),
            "accepted_member_document_ids": list(
                self.accepted_member_document_ids
            ),
        }


@dataclass(frozen=True)
class V4DocumentTopicRecord:
    document_id: str
    ann_date: str
    biz_date: str
    slice_year: int
    title: str
    content_hash: str
    source_content_hash: str
    value_status: str
    primary_topic_code: str | None
    secondary_topic_code: str | None
    confidence: float | None
    classification_reason: str
    qoder_cluster_id: str | None
    annual_cluster_size: int
    unknown_reason: str | None
    noise_reason: str | None
    qoder_batch_id: str | None

    def to_dict(self) -> dict[str, Any]:
        return {**asdict(self), "snapshot_year": self.slice_year}


@dataclass(frozen=True)
class V4AnnualTopicResult:
    slice_year: int
    parent_state_hash: str
    state_hash: str
    records: tuple[V4DocumentTopicRecord, ...]
    clusters: tuple[V4AnnualCluster, ...]
    invocation_audits: tuple[Mapping[str, Any], ...]
    new_document_count: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": "annual_topic_result.v2",
            "slice_year": self.slice_year,
            "snapshot_year": self.slice_year,
            "new_document_count": self.new_document_count,
            "cumulative_document_count": len(self.records),
            "cumulative_document_hash": _hash_text(
                _canonical_json(
                    [
                        (
                            record.document_id,
                            record.ann_date,
                            record.content_hash,
                        )
                        for record in self.records
                    ]
                )
            ),
            "parent_state_hash": self.parent_state_hash,
            "state_hash": self.state_hash,
            "records": [record.to_dict() for record in self.records],
            "clusters": [cluster.to_dict() for cluster in self.clusters],
            "invocation_audits": [dict(item) for item in self.invocation_audits],
        }


class V4TopicRegistryBuilder(V4ConfigBound):
    """生成/验证 Qoder 请求并确定性应用年度最少三篇门。"""

    def axis(self, cfg: V4ProjectConfig) -> tuple[dict[str, Any], ...]:
        self.require_config(cfg)
        return tuple(dict(item) for item in cfg.get(cfg, "data.topic_registry.axis"))

    def build_batch_request(
        self,
        cfg: V4ProjectConfig,
        *,
        slice_year: int,
        batch_id: str,
        documents: Sequence[V4Document],
        parent_state_hash: str,
    ) -> dict[str, Any]:
        self.require_config(cfg)
        if not documents:
            raise V4TopicRegistryError("Qoder batch 不得为空")
        if len({doc.document_id for doc in documents}) != len(documents):
            raise V4TopicRegistryError("Qoder batch document_id 重复")
        if any(doc.slice_year > slice_year for doc in documents):
            raise V4TopicRegistryError("Qoder 累计快照混入未来年度文档")
        snapshot_cutoff = pd.Timestamp(_snapshot_cutoff(cfg, slice_year))
        if any(pd.Timestamp(doc.ann_date) >= snapshot_cutoff for doc in documents):
            raise V4TopicRegistryError("Qoder 累计快照混入 snapshot cutoff 之后文档")
        if any(doc.deterministic_status != "RESEARCH_ELIGIBLE" for doc in documents):
            raise V4TopicRegistryError("确定性 DROP/UNKNOWN 不得送入 Qoder batch")
        origin_years = sorted({doc.slice_year for doc in documents})
        return {
            "schema_version": "annual_topic_batch_request.v1",
            "slice_year": int(slice_year),
            "batch_id": batch_id,
            "pit_contract": {
                "snapshot_year": int(slice_year),
                "snapshot_cutoff_exclusive": snapshot_cutoff.isoformat(),
                "corpus_mode": cfg.get(
                    cfg, "data.annual_aggregation.corpus_mode"
                ),
                "snapshot_reclusters_all_visible_documents": cfg.get(
                    cfg,
                    "data.topic_registry.snapshot_reclusters_all_visible_documents",
                ),
                "document_origin_year_min": origin_years[0],
                "document_origin_year_max": origin_years[-1],
                "fit_cutoff_exclusive": cfg.get(
                    cfg, "data.topic_registry.fit_cutoff"
                ),
                "parent_state_hash": parent_state_hash,
                "future_documents_visible": False,
            },
            "frozen_topic_axis": list(self.axis(cfg)),
            "value_states": list(
                cfg.get(
                    cfg,
                    "data.topic_registry.noise.qoder_value_gate_states",
                )
            ),
            "documents": [doc.public_aggregation_view() for doc in documents],
            "required_output_schema": cfg.get(
                cfg, "data.annual_aggregation.map_schema"
            ),
        }

    def validate_batch_response(
        self,
        cfg: V4ProjectConfig,
        payload: Mapping[str, Any],
        *,
        slice_year: int,
        batch_id: str,
        expected_document_ids: Sequence[str],
        expected_document_titles: Mapping[str, str] | None = None,
    ) -> dict[str, Any]:
        self.require_config(cfg)
        payload = self._canonicalize_batch_transport(
            cfg,
            payload,
            slice_year=slice_year,
            batch_id=batch_id,
            expected_document_titles=expected_document_titles,
        )
        expected_keys = {"schema_version", "slice_year", "batch_id", "assignments"}
        if set(payload) != expected_keys:
            raise V4TopicRegistryError("batch response 顶层字段漂移")
        schema = str(cfg.get(cfg, "data.annual_aggregation.map_schema"))
        if payload.get("schema_version") != schema:
            raise V4TopicRegistryError("batch response schema_version 非法")
        if payload.get("slice_year") != slice_year:
            raise V4TopicRegistryError("batch response slice_year 漂移")
        if payload.get("batch_id") != batch_id:
            raise V4TopicRegistryError("batch response batch_id 漂移")
        assignments = payload.get("assignments")
        if not isinstance(assignments, list):
            raise V4TopicRegistryError("batch assignments 必须为数组")
        expected_ids = tuple(map(str, expected_document_ids))
        allowed_codes = frozenset(
            str(item["topic_code"]) for item in self.axis(cfg)
        )
        allowed_statuses = frozenset(
            map(
                str,
                cfg.get(
                    cfg,
                    "data.topic_registry.noise.qoder_value_gate_states",
                ),
            )
        )
        normalized: dict[str, dict[str, Any]] = {}
        assignment_keys = {
            "document_id",
            "value_status",
            "primary_topic_code",
            "secondary_topic_code",
            "confidence",
            "provisional_cluster_label",
            "classification_reason",
            "evidence_terms",
        }
        for position, item in enumerate(assignments):
            if not isinstance(item, Mapping) or set(item) != assignment_keys:
                raise V4TopicRegistryError(f"assignment[{position}] 字段漂移")
            document_id = _required_text(item["document_id"], "document_id")
            if document_id in normalized:
                raise V4TopicRegistryError("batch document_id 重复")
            status = _required_text(item["value_status"], "value_status")
            if status not in allowed_statuses:
                raise V4TopicRegistryError(f"value_status 非法: {status}")
            primary = _optional_code(
                item["primary_topic_code"], "primary_topic_code", allowed_codes
            )
            secondary = _optional_code(
                item["secondary_topic_code"], "secondary_topic_code", allowed_codes
            )
            if status == "RESEARCH_ELIGIBLE" and primary is None:
                raise V4TopicRegistryError("RESEARCH_ELIGIBLE 缺 primary_topic_code")
            if status != "RESEARCH_ELIGIBLE" and (primary or secondary):
                raise V4TopicRegistryError("UNKNOWN/DROP_NOISE 不得携带 Topic code")
            if primary is not None and secondary == primary:
                raise V4TopicRegistryError("primary/secondary Topic 重复")
            confidence = item["confidence"]
            if (
                isinstance(confidence, bool)
                or not isinstance(confidence, (int, float))
                or not 0 <= float(confidence) <= 1
            ):
                raise V4TopicRegistryError("confidence 必须在 [0,1]")
            label = item["provisional_cluster_label"]
            if label is not None and not isinstance(label, str):
                raise V4TopicRegistryError("provisional_cluster_label 类型非法")
            if status == "RESEARCH_ELIGIBLE" and not str(label or "").strip():
                raise V4TopicRegistryError("研究文档缺 provisional_cluster_label")
            reason = _required_text(
                item["classification_reason"], "classification_reason"
            )
            evidence = item["evidence_terms"]
            if not isinstance(evidence, list) or any(
                not isinstance(value, str) for value in evidence
            ):
                raise V4TopicRegistryError("evidence_terms 必须为字符串数组")
            normalized[document_id] = {
                "document_id": document_id,
                "value_status": status,
                "primary_topic_code": primary,
                "secondary_topic_code": secondary,
                "confidence": float(confidence),
                "provisional_cluster_label": str(label).strip() if label else None,
                "classification_reason": reason,
                "evidence_terms": [str(value).strip() for value in evidence],
            }
        if set(normalized) != set(expected_ids) or len(normalized) != len(expected_ids):
            missing = sorted(set(expected_ids) - set(normalized))
            extra = sorted(set(normalized) - set(expected_ids))
            raise V4TopicRegistryError(
                f"batch 文档覆盖不闭合: missing={missing[:10]}, extra={extra[:10]}"
            )
        return {
            "schema_version": schema,
            "slice_year": slice_year,
            "batch_id": batch_id,
            "assignments": [normalized[document_id] for document_id in expected_ids],
        }

    def _canonicalize_batch_transport(
        self,
        cfg: V4ProjectConfig,
        payload: Mapping[str, Any],
        *,
        slice_year: int,
        batch_id: str,
        expected_document_titles: Mapping[str, str] | None = None,
    ) -> dict[str, Any]:
        """只修复 Qoder 的无歧义传输别名，不修复任何分类语义。"""

        self.require_config(cfg)
        normalized = dict(payload)
        normalized.setdefault(
            "schema_version",
            str(cfg.get(cfg, "data.annual_aggregation.map_schema")),
        )
        normalized.setdefault("slice_year", slice_year)
        normalized.setdefault("batch_id", batch_id)
        if "snapshot_year" in normalized:
            if normalized.pop("snapshot_year") != slice_year:
                raise V4TopicRegistryError("batch snapshot_year 漂移")
        if "pit_contract" in normalized:
            pit_contract = normalized.pop("pit_contract")
            if (
                not isinstance(pit_contract, Mapping)
                or pit_contract.get("future_documents_visible") is not False
            ):
                raise V4TopicRegistryError("batch pit_contract 非法")
        assignment_aliases = [
            alias
            for alias in (
                "documents",
                "results",
                "classifications",
                "classification_results",
                "decisions",
            )
            if alias in normalized
        ]
        if "assignments" in normalized and assignment_aliases:
            raise V4TopicRegistryError("batch 同时包含 canonical 与 alias assignments")
        if len(assignment_aliases) > 1:
            raise V4TopicRegistryError("batch 同时包含多个 assignments alias")
        if assignment_aliases:
            normalized["assignments"] = normalized.pop(assignment_aliases[0])
        assignments = normalized.get("assignments")
        if not isinstance(assignments, list):
            return normalized
        canonical_assignments: list[Any] = []
        for item in assignments:
            if not isinstance(item, Mapping):
                canonical_assignments.append(item)
                continue
            canonical = dict(item)
            if "title" in canonical and expected_document_titles is not None:
                document_id = str(canonical.get("document_id") or "")
                expected_title = expected_document_titles.get(document_id)
                if expected_title is None or canonical.pop("title") != expected_title:
                    raise V4TopicRegistryError(
                        "assignment title 与请求文档漂移"
                    )
            value_aliases = [
                alias
                for alias in (
                    "value_state",
                    "classification",
                    "state",
                    "class",
                    "research_eligibility",
                    "research_eligible",
                    "verdict",
                    "category",
                    "decision",
                )
                if alias in canonical
            ]
            if "value_status" in canonical and value_aliases:
                raise V4TopicRegistryError(
                    "assignment 同时包含 canonical 与 alias value status"
                )
            if len(value_aliases) > 1:
                raise V4TopicRegistryError(
                    "assignment 同时包含多个 value status alias"
                )
            if "value_status" not in canonical and value_aliases:
                canonical["value_status"] = canonical.pop(value_aliases[0])
            canonical.setdefault("primary_topic_code", None)
            secondary_aliases = [
                alias
                for alias in ("secondary_topic_codes", "secondary")
                if alias in canonical
            ]
            if "secondary_topic_code" in canonical and secondary_aliases:
                raise V4TopicRegistryError(
                    "assignment 同时包含单值/多值 secondary Topic"
                )
            if len(secondary_aliases) > 1:
                raise V4TopicRegistryError(
                    "assignment 同时包含多个 secondary Topic alias"
                )
            if "secondary_topic_code" not in canonical and secondary_aliases:
                alias = secondary_aliases[0]
                raw_secondary = canonical.pop(alias)
                if alias == "secondary_topic_codes":
                    if (
                        not isinstance(raw_secondary, list)
                        or len(raw_secondary) > 1
                    ):
                        raise V4TopicRegistryError(
                            "secondary_topic_codes 仅允许零或一个元素"
                        )
                    raw_secondary = raw_secondary[0] if raw_secondary else None
                canonical["secondary_topic_code"] = raw_secondary
            canonical.setdefault("secondary_topic_code", None)
            if isinstance(canonical["secondary_topic_code"], list):
                raw_secondary_list = canonical["secondary_topic_code"]
                if len(raw_secondary_list) > 1:
                    raise V4TopicRegistryError(
                        "secondary_topic_code 数组仅允许零或一个元素"
                    )
                canonical["secondary_topic_code"] = (
                    raw_secondary_list[0] if raw_secondary_list else None
                )
            if (
                isinstance(canonical["secondary_topic_code"], str)
                and not canonical["secondary_topic_code"].strip()
            ):
                canonical["secondary_topic_code"] = None
            canonical_assignments.append(canonical)
        normalized["assignments"] = canonical_assignments
        return normalized

    def build_reconcile_request(
        self,
        cfg: V4ProjectConfig,
        *,
        slice_year: int,
        documents: Sequence[V4Document],
        batch_assignments: Mapping[str, Mapping[str, Any]],
        parent_state_hash: str,
        reconcile_scope: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        self.require_config(cfg)
        expected = tuple(doc.document_id for doc in documents)
        if len(set(expected)) != len(expected):
            raise V4TopicRegistryError("reconcile 累计快照 document_id 重复")
        if any(doc.slice_year > slice_year for doc in documents):
            raise V4TopicRegistryError("reconcile 累计快照混入未来年度文档")
        snapshot_cutoff = pd.Timestamp(_snapshot_cutoff(cfg, slice_year))
        if any(pd.Timestamp(doc.ann_date) >= snapshot_cutoff for doc in documents):
            raise V4TopicRegistryError(
                "reconcile 累计快照混入 snapshot cutoff 之后文档"
            )
        if set(expected) != set(batch_assignments):
            raise V4TopicRegistryError("reconcile 输入未覆盖全部 Qoder 文档")
        excerpt_chars = int(
            cfg.get(cfg, "data.annual_aggregation.reconcile_digest_chars")
        )
        candidates = []
        for doc in documents:
            assignment = batch_assignments[doc.document_id]
            candidates.append(
                {
                    "document_id": doc.document_id,
                    "ann_date": doc.ann_date,
                    "title": doc.title,
                    "digest_excerpt": doc.digest[:excerpt_chars],
                    "batch_id": assignment["batch_id"],
                    "batch_value_status": assignment["value_status"],
                    "batch_primary_topic_code": assignment["primary_topic_code"],
                    "batch_secondary_topic_code": assignment[
                        "secondary_topic_code"
                    ],
                    "batch_confidence": assignment["confidence"],
                    "batch_cluster_label": assignment[
                        "provisional_cluster_label"
                    ],
                    "batch_reason": assignment["classification_reason"],
                }
            )
        request = {
            "schema_version": "annual_topic_reconcile_request.v1",
            "slice_year": slice_year,
            "pit_contract": {
                "snapshot_year": int(slice_year),
                "snapshot_cutoff_exclusive": snapshot_cutoff.isoformat(),
                "corpus_mode": cfg.get(
                    cfg, "data.annual_aggregation.corpus_mode"
                ),
                "cumulative_document_count": len(documents),
                "cumulative_document_hash": _snapshot_document_hash(documents),
                "parent_state_hash": parent_state_hash,
                "future_documents_visible": False,
            },
            "frozen_topic_axis": list(self.axis(cfg)),
            "expected_document_ids": list(expected),
            "batch_candidates": candidates,
            "required_output_schema": cfg.get(
                cfg, "data.annual_aggregation.reduce_schema"
            ),
        }
        if reconcile_scope is not None:
            scope_keys = {
                "mode",
                "shard_id",
                "shard_count",
                "snapshot_document_count",
                "snapshot_document_hash",
            }
            if set(reconcile_scope) != scope_keys:
                raise V4TopicRegistryError("reconcile_scope 字段漂移")
            if reconcile_scope["mode"] != "snapshot_shard":
                raise V4TopicRegistryError("reconcile_scope mode 非法")
            shard_id = int(reconcile_scope["shard_id"])
            shard_count = int(reconcile_scope["shard_count"])
            snapshot_count = int(reconcile_scope["snapshot_document_count"])
            snapshot_hash = _required_text(
                reconcile_scope["snapshot_document_hash"],
                "snapshot_document_hash",
            )
            if not 1 <= shard_id <= shard_count:
                raise V4TopicRegistryError("reconcile_scope shard_id 非法")
            if snapshot_count < len(documents):
                raise V4TopicRegistryError(
                    "reconcile_scope snapshot_document_count 小于 shard"
                )
            request["reconcile_scope"] = {
                "mode": "snapshot_shard",
                "shard_id": shard_id,
                "shard_count": shard_count,
                "snapshot_document_count": snapshot_count,
                "snapshot_document_hash": snapshot_hash,
                "shard_document_count": len(documents),
                "shard_document_hash": _snapshot_document_hash(documents),
                "document_ids_visible_outside_shard": False,
            }
        return request

    def validate_reconcile_response(
        self,
        cfg: V4ProjectConfig,
        payload: Mapping[str, Any],
        *,
        slice_year: int,
        expected_document_ids: Sequence[str],
        reconcile_scope: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        self.require_config(cfg)
        payload = self._canonicalize_reconcile_transport(
            cfg,
            payload,
            slice_year=slice_year,
            reconcile_scope=reconcile_scope,
        )
        expected_top = {
            "schema_version",
            "slice_year",
            "topic_clusters",
            "unknown_documents",
            "drop_noise_documents",
        }
        if set(payload) != expected_top:
            raise V4TopicRegistryError("reconcile 顶层字段漂移")
        schema = str(cfg.get(cfg, "data.annual_aggregation.reduce_schema"))
        if payload.get("schema_version") != schema:
            raise V4TopicRegistryError("reconcile schema_version 非法")
        if payload.get("slice_year") != slice_year:
            raise V4TopicRegistryError("reconcile slice_year 漂移")
        axis = self.axis(cfg)
        axis_codes = tuple(str(item["topic_code"]) for item in axis)
        allowed_codes = frozenset(axis_codes)
        clusters = payload.get("topic_clusters")
        if not isinstance(clusters, list) or len(clusters) != len(axis_codes):
            raise V4TopicRegistryError("topic_clusters 必须恰好包含八项")
        normalized_clusters: list[dict[str, Any]] = []
        covered: list[str] = []
        cluster_keys = {
            "topic_code",
            "cluster_label",
            "cluster_rationale",
            "member_document_ids",
            "secondary_topics",
        }
        for position, (item, expected_code) in enumerate(
            zip(clusters, axis_codes, strict=True)
        ):
            if not isinstance(item, Mapping) or set(item) != cluster_keys:
                raise V4TopicRegistryError(f"topic_cluster[{position}] 字段漂移")
            code = _required_text(item["topic_code"], "topic_code")
            if code != expected_code:
                raise V4TopicRegistryError("topic_clusters 未按冻结 axis_order 输出")
            label = _required_text(item["cluster_label"], "cluster_label")
            rationale = _required_text(
                item["cluster_rationale"], "cluster_rationale"
            )
            members = item["member_document_ids"]
            if not isinstance(members, list) or any(
                not isinstance(value, str) or not value.strip() for value in members
            ):
                raise V4TopicRegistryError("member_document_ids 非法")
            member_ids = tuple(map(str, members))
            if len(member_ids) != len(set(member_ids)):
                raise V4TopicRegistryError("同一 topic cluster 内 document_id 重复")
            secondary = item["secondary_topics"]
            if not isinstance(secondary, Mapping):
                raise V4TopicRegistryError("secondary_topics 必须为对象")
            normalized_secondary: dict[str, str] = {}
            for document_id, raw_code in secondary.items():
                if str(document_id) not in member_ids:
                    raise V4TopicRegistryError("secondary_topics 含非成员文档")
                secondary_code = _required_text(raw_code, "secondary_topic_code")
                if secondary_code not in allowed_codes or secondary_code == code:
                    raise V4TopicRegistryError("secondary_topic_code 非法或与 primary 重复")
                normalized_secondary[str(document_id)] = secondary_code
            covered.extend(member_ids)
            normalized_clusters.append(
                {
                    "topic_code": code,
                    "cluster_label": label,
                    "cluster_rationale": rationale,
                    "member_document_ids": sorted(member_ids),
                    "secondary_topics": dict(sorted(normalized_secondary.items())),
                }
            )

        def normalize_residual(field: str) -> list[dict[str, str]]:
            raw = payload.get(field)
            if not isinstance(raw, list):
                raise V4TopicRegistryError(f"{field} 必须为数组")
            normalized: list[dict[str, str]] = []
            for position, item in enumerate(raw):
                if isinstance(item, str) and item.strip():
                    normalized.append(
                        {
                            "document_id": item.strip(),
                            "reason": f"qoder_reconcile_{field}_without_reason",
                        }
                    )
                    continue
                if not isinstance(item, Mapping) or set(item) != {
                    "document_id",
                    "reason",
                }:
                    raise V4TopicRegistryError(f"{field}[{position}] 字段漂移")
                normalized.append(
                    {
                        "document_id": _required_text(
                            item["document_id"], "document_id"
                        ),
                        "reason": _required_text(item["reason"], "reason"),
                    }
                )
            return sorted(normalized, key=lambda item: item["document_id"])

        unknown = normalize_residual("unknown_documents")
        noise = normalize_residual("drop_noise_documents")
        covered.extend(item["document_id"] for item in unknown)
        covered.extend(item["document_id"] for item in noise)
        expected = tuple(map(str, expected_document_ids))
        if len(covered) != len(set(covered)):
            raise V4TopicRegistryError("reconcile 文档被重复归类")
        if set(covered) != set(expected) or len(covered) != len(expected):
            missing = sorted(set(expected) - set(covered))
            extra = sorted(set(covered) - set(expected))
            raise V4TopicRegistryError(
                f"reconcile 文档覆盖不闭合: missing={missing[:10]}, extra={extra[:10]}"
            )
        return {
            "schema_version": schema,
            "slice_year": slice_year,
            "topic_clusters": normalized_clusters,
            "unknown_documents": unknown,
            "drop_noise_documents": noise,
        }

    def ensure_non_degenerate_reconcile(
        self,
        cfg: V4ProjectConfig,
        *,
        batch_assignments: Mapping[str, Mapping[str, Any]],
        reconcile: Mapping[str, Any],
    ) -> dict[str, Any]:
        """拒绝 map 有研究样本、reduce 却全量降为残余的语义坍缩。"""

        self.require_config(cfg)
        has_research_candidate = any(
            assignment.get("value_status") == "RESEARCH_ELIGIBLE"
            for assignment in batch_assignments.values()
        )
        member_count = sum(
            len(cluster["member_document_ids"])
            for cluster in reconcile["topic_clusters"]
        )
        if has_research_candidate and member_count == 0:
            raise V4TopicRegistryError(
                "reconcile semantic collapse: map 含 RESEARCH_ELIGIBLE，"
                "reduce 却将全部文档降为 UNKNOWN/DROP_NOISE"
            )
        return dict(reconcile)

    def global_merge_schema(self, cfg: V4ProjectConfig) -> str:
        self.require_config(cfg)
        reduce_schema = str(
            cfg.get(cfg, "data.annual_aggregation.reduce_schema")
        )
        marker = "_reconcile."
        if marker not in reduce_schema:
            raise V4TopicRegistryError("reduce_schema 无法派生 global merge schema")
        return reduce_schema.replace(marker, "_global_merge.", 1)

    def build_global_merge_request(
        self,
        cfg: V4ProjectConfig,
        *,
        slice_year: int,
        snapshot_documents: Sequence[V4Document],
        shard_reconciles: Sequence[Mapping[str, Any]],
        parent_state_hash: str,
    ) -> dict[str, Any]:
        """只暴露八轴 shard 原型，不把逐文档内容再次塞给模型。"""

        self.require_config(cfg)
        if len(shard_reconciles) < 2:
            raise V4TopicRegistryError("global merge 至少需要两个 shard")
        axis_codes = tuple(
            str(item["topic_code"]) for item in self.axis(cfg)
        )
        shard_prototypes: list[dict[str, Any]] = []
        for shard_id, reconcile in enumerate(shard_reconciles, start=1):
            clusters = reconcile.get("topic_clusters")
            if not isinstance(clusters, list):
                raise V4TopicRegistryError("shard reconcile 缺 topic_clusters")
            codes = tuple(str(item.get("topic_code")) for item in clusters)
            if codes != axis_codes:
                raise V4TopicRegistryError("shard reconcile Topic 轴漂移")
            shard_prototypes.append(
                {
                    "shard_id": shard_id,
                    "topic_prototypes": [
                        {
                            "topic_code": str(cluster["topic_code"]),
                            "cluster_label": str(cluster["cluster_label"]),
                            "cluster_rationale": str(
                                cluster["cluster_rationale"]
                            ),
                            "member_count": len(
                                cluster["member_document_ids"]
                            ),
                        }
                        for cluster in clusters
                    ],
                    "unknown_count": len(reconcile["unknown_documents"]),
                    "drop_noise_count": len(
                        reconcile["drop_noise_documents"]
                    ),
                }
            )
        return {
            "schema_version": "annual_topic_global_merge_request.v1",
            "slice_year": slice_year,
            "pit_contract": {
                "snapshot_year": slice_year,
                "snapshot_cutoff_exclusive": _snapshot_cutoff(cfg, slice_year),
                "corpus_mode": cfg.get(
                    cfg, "data.annual_aggregation.corpus_mode"
                ),
                "snapshot_document_count": len(snapshot_documents),
                "snapshot_document_hash": _snapshot_document_hash(
                    snapshot_documents
                ),
                "parent_state_hash": parent_state_hash,
                "future_documents_visible": False,
            },
            "reconcile_scope": {
                "mode": "hierarchical_prototype_merge",
                "shard_count": len(shard_reconciles),
                "document_ids_visible": False,
                "membership_merge": "deterministic_same_axis_union",
            },
            "frozen_topic_axis": list(self.axis(cfg)),
            "shard_prototypes": shard_prototypes,
            "required_output_schema": self.global_merge_schema(cfg),
        }

    def validate_global_merge_response(
        self,
        cfg: V4ProjectConfig,
        payload: Mapping[str, Any],
        *,
        slice_year: int,
    ) -> dict[str, Any]:
        """校验全局原型；该响应无权读取或重新分配 document_id。"""

        self.require_config(cfg)
        normalized = dict(payload)
        normalized.setdefault("schema_version", self.global_merge_schema(cfg))
        normalized.setdefault("slice_year", slice_year)
        if "snapshot_year" in normalized:
            if normalized.pop("snapshot_year") != slice_year:
                raise V4TopicRegistryError("global merge snapshot_year 漂移")
        if "axis_order" in normalized:
            expected_axis = [
                str(item["topic_code"]) for item in self.axis(cfg)
            ]
            if list(normalized.pop("axis_order")) != expected_axis:
                raise V4TopicRegistryError("global merge axis_order 漂移")
        expected_top = {"schema_version", "slice_year", "topic_clusters"}
        if set(normalized) != expected_top:
            raise V4TopicRegistryError("global merge 顶层字段漂移")
        if normalized["schema_version"] != self.global_merge_schema(cfg):
            raise V4TopicRegistryError("global merge schema_version 非法")
        if normalized["slice_year"] != slice_year:
            raise V4TopicRegistryError("global merge slice_year 漂移")
        clusters = normalized["topic_clusters"]
        axis = self.axis(cfg)
        if not isinstance(clusters, list) or len(clusters) != len(axis):
            raise V4TopicRegistryError("global merge 必须恰好输出八个原型")
        normalized_clusters: list[dict[str, str]] = []
        expected_keys = {"topic_code", "cluster_label", "cluster_rationale"}
        for position, (cluster, axis_item) in enumerate(
            zip(clusters, axis, strict=True)
        ):
            if not isinstance(cluster, Mapping):
                raise V4TopicRegistryError(
                    f"global merge topic_cluster[{position}] 类型非法"
                )
            canonical = dict(cluster)
            if "cluster_label" in canonical and "label" in canonical:
                raise V4TopicRegistryError(
                    "global merge 同时包含 cluster_label/label"
                )
            if "cluster_label" not in canonical and "label" in canonical:
                canonical["cluster_label"] = canonical.pop("label")
            if set(canonical) != expected_keys:
                raise V4TopicRegistryError(
                    f"global merge topic_cluster[{position}] 字段漂移"
                )
            code = _required_text(canonical["topic_code"], "topic_code")
            if code != str(axis_item["topic_code"]):
                raise V4TopicRegistryError("global merge Topic 轴顺序漂移")
            normalized_clusters.append(
                {
                    "topic_code": code,
                    "cluster_label": _required_text(
                        canonical["cluster_label"], "cluster_label"
                    ),
                    "cluster_rationale": _required_text(
                        canonical["cluster_rationale"],
                        "cluster_rationale",
                    ),
                }
            )
        return {
            "schema_version": self.global_merge_schema(cfg),
            "slice_year": slice_year,
            "topic_clusters": normalized_clusters,
        }

    def merge_shard_reconciles(
        self,
        cfg: V4ProjectConfig,
        *,
        slice_year: int,
        expected_document_ids: Sequence[str],
        shard_reconciles: Sequence[Mapping[str, Any]],
        global_merge: Mapping[str, Any],
    ) -> dict[str, Any]:
        """按冻结 topic_code 确定性并集 shard 成员，再做一次闭合校验。"""

        self.require_config(cfg)
        global_clusters = {
            str(cluster["topic_code"]): cluster
            for cluster in global_merge["topic_clusters"]
        }
        shard_clusters = [
            {
                str(cluster["topic_code"]): cluster
                for cluster in reconcile["topic_clusters"]
            }
            for reconcile in shard_reconciles
        ]
        merged_clusters: list[dict[str, Any]] = []
        for axis_item in self.axis(cfg):
            code = str(axis_item["topic_code"])
            members: list[str] = []
            secondary: dict[str, str] = {}
            for clusters in shard_clusters:
                cluster = clusters[code]
                members.extend(map(str, cluster["member_document_ids"]))
                for document_id, secondary_code in cluster[
                    "secondary_topics"
                ].items():
                    if (
                        document_id in secondary
                        and secondary[document_id] != secondary_code
                    ):
                        raise V4TopicRegistryError(
                            "跨 shard secondary_topic_code 冲突"
                        )
                    secondary[str(document_id)] = str(secondary_code)
            prototype = global_clusters[code]
            merged_clusters.append(
                {
                    "topic_code": code,
                    "cluster_label": str(prototype["cluster_label"]),
                    "cluster_rationale": str(
                        prototype["cluster_rationale"]
                    ),
                    "member_document_ids": sorted(members),
                    "secondary_topics": dict(sorted(secondary.items())),
                }
            )
        merged = {
            "schema_version": str(
                cfg.get(cfg, "data.annual_aggregation.reduce_schema")
            ),
            "slice_year": slice_year,
            "topic_clusters": merged_clusters,
            "unknown_documents": [
                dict(item)
                for reconcile in shard_reconciles
                for item in reconcile["unknown_documents"]
            ],
            "drop_noise_documents": [
                dict(item)
                for reconcile in shard_reconciles
                for item in reconcile["drop_noise_documents"]
            ],
        }
        return self.validate_reconcile_response(
            cfg,
            merged,
            slice_year=slice_year,
            expected_document_ids=expected_document_ids,
        )

    def _canonicalize_reconcile_transport(
        self,
        cfg: V4ProjectConfig,
        payload: Mapping[str, Any],
        *,
        slice_year: int,
        reconcile_scope: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        """补齐请求已冻结的元字段，并修复无歧义 reconcile 别名。"""

        self.require_config(cfg)
        normalized = dict(payload)
        wrapper_aliases = {
            "annual_topic_reconcile",
            "annual_topic_reconcile.v1",
        }
        if len(normalized) == 1 and next(iter(normalized)) in wrapper_aliases:
            wrapped = next(iter(normalized.values()))
            if not isinstance(wrapped, Mapping):
                raise V4TopicRegistryError("reconcile wrapper 必须为对象")
            normalized = dict(wrapped)
        normalized.setdefault(
            "schema_version",
            str(cfg.get(cfg, "data.annual_aggregation.reduce_schema")),
        )
        normalized.setdefault("slice_year", slice_year)
        if "snapshot_year" in normalized:
            if normalized.pop("snapshot_year") != slice_year:
                raise V4TopicRegistryError("reconcile snapshot_year 漂移")
        if "corpus_mode" in normalized:
            expected_corpus_mode = cfg.get(
                cfg, "data.annual_aggregation.corpus_mode"
            )
            if normalized.pop("corpus_mode") != expected_corpus_mode:
                raise V4TopicRegistryError("reconcile corpus_mode 漂移")
        if "reconcile_scope" in normalized:
            nested_scope = normalized.pop("reconcile_scope")
            if reconcile_scope is None or not isinstance(nested_scope, Mapping):
                raise V4TopicRegistryError("reconcile_scope 非法或越界")
            if dict(nested_scope) != dict(reconcile_scope):
                raise V4TopicRegistryError("reconcile_scope 内容漂移")
        shard_metadata_fields = {
            "mode",
            "shard_id",
            "shard_count",
            "snapshot_document_count",
            "snapshot_document_hash",
            "shard_document_count",
            "shard_document_hash",
            "document_ids_visible_outside_shard",
        }
        present_shard_metadata = shard_metadata_fields.intersection(normalized)
        if present_shard_metadata and reconcile_scope is None:
            raise V4TopicRegistryError("非 shard reconcile 携带 shard 元字段")
        if reconcile_scope is not None:
            for field in present_shard_metadata:
                actual = normalized.pop(field)
                expected = reconcile_scope.get(field)
                if actual != expected:
                    raise V4TopicRegistryError(
                        f"reconcile shard 元字段漂移: {field}"
                    )
            if "snapshot_shard_id" in normalized:
                if normalized.pop("snapshot_shard_id") != reconcile_scope.get(
                    "shard_id"
                ):
                    raise V4TopicRegistryError(
                        "reconcile snapshot_shard_id 漂移"
                    )
            if "cumulative_document_count" in normalized:
                if normalized.pop(
                    "cumulative_document_count"
                ) != reconcile_scope.get("shard_document_count"):
                    raise V4TopicRegistryError(
                        "reconcile cumulative_document_count 漂移"
                    )
            if "cumulative_document_hash" in normalized:
                if normalized.pop(
                    "cumulative_document_hash"
                ) != reconcile_scope.get("shard_document_hash"):
                    raise V4TopicRegistryError(
                        "reconcile cumulative_document_hash 漂移"
                    )
        if "reconcile_coverage" in normalized:
            coverage = normalized.pop("reconcile_coverage")
            if not isinstance(coverage, Mapping):
                raise V4TopicRegistryError("reconcile_coverage 必须为对象")
        if "axis_order" in normalized:
            expected_axis = [
                str(item["topic_code"]) for item in self.axis(cfg)
            ]
            if list(normalized.pop("axis_order")) != expected_axis:
                raise V4TopicRegistryError("reconcile 顶层 axis_order 漂移")
        if "pit_contract" in normalized:
            pit_contract = normalized.pop("pit_contract")
            if (
                not isinstance(pit_contract, Mapping)
                or pit_contract.get("future_documents_visible") is not False
            ):
                raise V4TopicRegistryError("reconcile pit_contract 非法")
        clusters = normalized.get("topic_clusters")
        if not isinstance(clusters, list):
            return normalized
        axis_by_code = {
            str(item["topic_code"]): dict(item) for item in self.axis(cfg)
        }
        canonical_clusters: list[Any] = []
        for item in clusters:
            if not isinstance(item, Mapping):
                canonical_clusters.append(item)
                continue
            canonical = dict(item)
            code = str(canonical.get("topic_code") or "")
            if "axis_order" in canonical:
                expected_order = axis_by_code.get(code, {}).get("axis_order")
                if canonical.pop("axis_order") != expected_order:
                    raise V4TopicRegistryError("topic cluster axis_order 漂移")
            member_aliases = [
                alias
                for alias in (
                    "members",
                    "document_ids",
                    "documents",
                    "member_documents",
                )
                if alias in canonical
            ]
            if "member_document_ids" in canonical and member_aliases:
                raise V4TopicRegistryError(
                    "topic cluster 同时包含 canonical 与 alias members"
                )
            if len(member_aliases) > 1:
                raise V4TopicRegistryError("topic cluster 同时包含多个 members alias")
            if "member_document_ids" not in canonical and member_aliases:
                canonical["member_document_ids"] = canonical.pop(
                    member_aliases[0]
                )
            member_secondary: dict[str, str] = {}
            raw_members = canonical.get("member_document_ids")
            if isinstance(raw_members, list) and any(
                isinstance(member, Mapping) for member in raw_members
            ):
                member_ids: list[str] = []
                allowed_member_fields = {
                    "document_id",
                    "primary_topic_code",
                    "secondary_topic_code",
                    "assignment_rationale",
                    "rationale",
                }
                for member in raw_members:
                    if not isinstance(member, Mapping):
                        raise V4TopicRegistryError(
                            "topic cluster members 不得混用对象与 ID"
                        )
                    canonical_member = dict(member)
                    if "id" in canonical_member:
                        if "document_id" in canonical_member:
                            raise V4TopicRegistryError(
                                "topic cluster member 同时包含 id/document_id"
                            )
                        canonical_member["document_id"] = (
                            canonical_member.pop("id")
                        )
                    rationale_aliases = [
                        alias
                        for alias in ("reconcile_reason", "member_reason")
                        if alias in canonical_member
                    ]
                    if "rationale" in canonical_member and rationale_aliases:
                        raise V4TopicRegistryError(
                            "topic cluster member 同时包含 rationale alias"
                        )
                    if len(rationale_aliases) > 1:
                        raise V4TopicRegistryError(
                            "topic cluster member 同时包含多个 rationale alias"
                        )
                    if rationale_aliases:
                        canonical_member["rationale"] = canonical_member.pop(
                            rationale_aliases[0]
                        )
                    if not set(canonical_member).issubset(
                        allowed_member_fields
                    ):
                        raise V4TopicRegistryError(
                            "topic cluster member 对象字段漂移"
                        )
                    document_id = _required_text(
                        canonical_member.get("document_id"), "document_id"
                    )
                    if "primary_topic_code" in canonical_member:
                        primary_code = _required_text(
                            canonical_member["primary_topic_code"],
                            "primary_topic_code",
                        )
                        if primary_code != code:
                            raise V4TopicRegistryError(
                                "member primary_topic_code 与 cluster 冲突"
                            )
                    for rationale_field in (
                        "assignment_rationale",
                        "rationale",
                    ):
                        if rationale_field in canonical_member:
                            _required_text(
                                canonical_member[rationale_field],
                                rationale_field,
                            )
                    member_ids.append(document_id)
                    secondary_code = canonical_member.get(
                        "secondary_topic_code"
                    )
                    if (
                        isinstance(secondary_code, str)
                        and not secondary_code.strip()
                    ):
                        secondary_code = None
                    if secondary_code is not None:
                        member_secondary[document_id] = _required_text(
                            secondary_code,
                            "secondary_topic_code",
                        )
                canonical["member_document_ids"] = member_ids
            if "cluster_label" in canonical and "label" in canonical:
                raise V4TopicRegistryError(
                    "topic cluster 同时包含 cluster_label/label"
                )
            if "cluster_label" in canonical and "topic_label" in canonical:
                raise V4TopicRegistryError(
                    "topic cluster 同时包含 cluster_label/topic_label"
                )
            if "label" in canonical and "topic_label" in canonical:
                raise V4TopicRegistryError(
                    "topic cluster 同时包含 label/topic_label"
                )
            if "cluster_label" not in canonical and "label" in canonical:
                canonical["cluster_label"] = canonical.pop("label")
            if "cluster_label" not in canonical and "topic_label" in canonical:
                canonical["cluster_label"] = canonical.pop("topic_label")
            if "cluster_label" not in canonical:
                if code in axis_by_code:
                    canonical["cluster_label"] = str(axis_by_code[code]["label"])
            secondary_map_aliases = [
                alias
                for alias in (
                    "document_secondary_topic_codes",
                    "secondary_topic_codes",
                )
                if alias in canonical
            ]
            if "secondary_topics" in canonical and secondary_map_aliases:
                raise V4TopicRegistryError(
                    "topic cluster 同时包含 canonical 与 alias secondary map"
                )
            if len(secondary_map_aliases) > 1:
                raise V4TopicRegistryError(
                    "topic cluster 同时包含多个 secondary map alias"
                )
            if "secondary_topics" not in canonical and secondary_map_aliases:
                canonical["secondary_topics"] = canonical.pop(
                    secondary_map_aliases[0]
                )
            if member_secondary:
                if "secondary_topics" in canonical:
                    existing_secondary = canonical["secondary_topics"]
                    if not isinstance(existing_secondary, Mapping):
                        raise V4TopicRegistryError(
                            "secondary_topics 必须为对象"
                        )
                    merged_secondary = dict(existing_secondary)
                    for document_id, secondary_code in member_secondary.items():
                        existing = merged_secondary.get(document_id)
                        if existing is not None and existing != secondary_code:
                            raise V4TopicRegistryError(
                                "member secondary 与 secondary_topics 冲突"
                            )
                        merged_secondary[document_id] = secondary_code
                    canonical["secondary_topics"] = merged_secondary
                else:
                    canonical["secondary_topics"] = member_secondary
            if (
                "secondary_topics" in canonical
                and "secondary_topic_code" in canonical
            ):
                raise V4TopicRegistryError(
                    "topic cluster 同时包含单值/映射 secondary Topic"
                )
            if (
                "secondary_topics" not in canonical
                and "secondary_topic_code" in canonical
            ):
                secondary = canonical.pop("secondary_topic_code")
                if secondary is not None:
                    raise V4TopicRegistryError(
                        "年度 cluster 的非空单值 secondary Topic 无法无损映射"
                    )
                canonical["secondary_topics"] = {}
            if "secondary_topics" not in canonical:
                canonical["secondary_topics"] = {}
            canonical_clusters.append(canonical)
        normalized["topic_clusters"] = canonical_clusters
        if (
            "document_secondary_topics" in normalized
            and "secondary_topics" in normalized
        ):
            raise V4TopicRegistryError(
                "reconcile 同时包含两个顶层 secondary mapping"
            )
        if (
            "document_secondary_topics" not in normalized
            and "secondary_topics" in normalized
        ):
            normalized["document_secondary_topics"] = normalized.pop(
                "secondary_topics"
            )
        if "document_secondary_topics" in normalized:
            raw_secondary_topics = normalized.pop("document_secondary_topics")
            if not isinstance(raw_secondary_topics, Mapping):
                raise V4TopicRegistryError(
                    "document_secondary_topics 必须为对象"
                )
            cluster_by_member: dict[str, dict[str, Any]] = {}
            for cluster in canonical_clusters:
                primary_code = str(cluster.get("topic_code") or "")
                for document_id in cluster.get("member_document_ids", []):
                    document_id = str(document_id)
                    if document_id in cluster_by_member:
                        raise V4TopicRegistryError(
                            "document_secondary_topics 主成员重复"
                        )
                    cluster_by_member[document_id] = cluster
                if primary_code not in axis_by_code:
                    raise V4TopicRegistryError(
                        "document_secondary_topics primary Topic 非法"
                    )
            for raw_document_id, raw_secondary_code in raw_secondary_topics.items():
                document_id = str(raw_document_id)
                cluster = cluster_by_member.get(document_id)
                if cluster is None:
                    raise V4TopicRegistryError(
                        "document_secondary_topics 含非成员文档"
                    )
                secondary_code = _required_text(
                    raw_secondary_code, "secondary_topic_code"
                )
                primary_code = str(cluster["topic_code"])
                if (
                    secondary_code not in axis_by_code
                    or secondary_code == primary_code
                ):
                    raise V4TopicRegistryError(
                        "document_secondary_topics secondary Topic 非法"
                    )
                secondary_topics = cluster.get("secondary_topics")
                if not isinstance(secondary_topics, Mapping):
                    raise V4TopicRegistryError("secondary_topics 必须为对象")
                existing = secondary_topics.get(document_id)
                if existing is not None and existing != secondary_code:
                    raise V4TopicRegistryError(
                        "document_secondary_topics 与 cluster 冲突"
                    )
                cluster["secondary_topics"] = {
                    **dict(secondary_topics),
                    document_id: secondary_code,
                }
        if "document_secondary_topic_mapping" in normalized:
            raw_secondary_mapping = normalized.pop(
                "document_secondary_topic_mapping"
            )
            if not isinstance(raw_secondary_mapping, Mapping):
                raise V4TopicRegistryError(
                    "document_secondary_topic_mapping 必须为对象"
                )
            expected_secondary_mapping = {
                str(document_id): str(secondary_code)
                for cluster in canonical_clusters
                for document_id, secondary_code in cluster[
                    "secondary_topics"
                ].items()
            }
            actual_secondary_mapping = {
                str(document_id): str(secondary_code)
                for document_id, secondary_code in raw_secondary_mapping.items()
            }
            if actual_secondary_mapping != expected_secondary_mapping:
                raise V4TopicRegistryError(
                    "document_secondary_topic_mapping 与 cluster 冲突"
                )
        for residual_field in (
            "unknown_documents",
            "drop_noise_documents",
        ):
            residuals = normalized.get(residual_field)
            if not isinstance(residuals, list):
                continue
            canonical_residuals: list[Any] = []
            for residual in residuals:
                if not isinstance(residual, Mapping):
                    canonical_residuals.append(residual)
                    continue
                canonical_residual = dict(residual)
                if "id" in canonical_residual:
                    if "document_id" in canonical_residual:
                        raise V4TopicRegistryError(
                            f"{residual_field} 同时包含 id/document_id"
                        )
                    canonical_residual["document_id"] = (
                        canonical_residual.pop("id")
                    )
                if (
                    "reason" in canonical_residual
                    and "rationale" in canonical_residual
                ):
                    raise V4TopicRegistryError(
                        f"{residual_field} 同时包含 reason/rationale"
                    )
                if (
                    "reason" not in canonical_residual
                    and "rationale" in canonical_residual
                ):
                    canonical_residual["reason"] = canonical_residual.pop(
                        "rationale"
                    )
                canonical_residuals.append(canonical_residual)
            normalized[residual_field] = canonical_residuals
        return normalized

    def finalize_year(
        self,
        cfg: V4ProjectConfig,
        *,
        slice_year: int,
        all_documents: Sequence[V4Document],
        batch_assignments: Mapping[str, Mapping[str, Any]],
        reconcile: Mapping[str, Any] | None,
        parent_state_hash: str,
        invocation_audits: Sequence[Mapping[str, Any]],
    ) -> V4AnnualTopicResult:
        self.require_config(cfg)
        if any(doc.slice_year > slice_year for doc in all_documents):
            raise V4TopicRegistryError("年度累计快照混入未来年度文档")
        snapshot_cutoff = pd.Timestamp(_snapshot_cutoff(cfg, slice_year))
        if any(
            pd.Timestamp(doc.ann_date) >= snapshot_cutoff
            for doc in all_documents
        ):
            raise V4TopicRegistryError("年度累计快照混入 cutoff 之后文档")
        docs = {doc.document_id: doc for doc in all_documents}
        if len(docs) != len(all_documents):
            raise V4TopicRegistryError("年度文档 ID 重复")
        min_documents = int(
            cfg.get(cfg, "data.topic_registry.min_cluster_documents")
        )
        records: dict[str, V4DocumentTopicRecord] = {}
        clusters: list[V4AnnualCluster] = []

        for doc in all_documents:
            if doc.deterministic_status == "DROP_NOISE":
                records[doc.document_id] = V4DocumentTopicRecord(
                    document_id=doc.document_id,
                    ann_date=doc.ann_date,
                    biz_date=doc.biz_date,
                    slice_year=slice_year,
                    title=doc.title,
                    content_hash=doc.content_hash,
                    source_content_hash=doc.source_content_hash,
                    value_status="DROP_NOISE",
                    primary_topic_code=None,
                    secondary_topic_code=None,
                    confidence=None,
                    classification_reason=str(doc.deterministic_reason),
                    qoder_cluster_id=None,
                    annual_cluster_size=0,
                    unknown_reason=None,
                    noise_reason=doc.deterministic_reason,
                    qoder_batch_id=None,
                )
            elif doc.deterministic_status == "UNKNOWN":
                records[doc.document_id] = V4DocumentTopicRecord(
                    document_id=doc.document_id,
                    ann_date=doc.ann_date,
                    biz_date=doc.biz_date,
                    slice_year=slice_year,
                    title=doc.title,
                    content_hash=doc.content_hash,
                    source_content_hash=doc.source_content_hash,
                    value_status="UNKNOWN",
                    primary_topic_code=None,
                    secondary_topic_code=None,
                    confidence=None,
                    classification_reason=str(doc.deterministic_reason),
                    qoder_cluster_id=None,
                    annual_cluster_size=0,
                    unknown_reason=doc.deterministic_reason,
                    noise_reason=None,
                    qoder_batch_id=None,
                )

        eligible_ids = {
            doc.document_id
            for doc in all_documents
            if doc.deterministic_status == "RESEARCH_ELIGIBLE"
        }
        if eligible_ids:
            if reconcile is None:
                raise V4TopicRegistryError("有 Qoder 文档但缺年度 reconcile")
            if set(batch_assignments) != eligible_ids:
                raise V4TopicRegistryError("batch assignment 未覆盖年度 Qoder 文档")
            unknown_reasons = {
                str(item["document_id"]): str(item["reason"])
                for item in reconcile["unknown_documents"]
            }
            noise_reasons = {
                str(item["document_id"]): str(item["reason"])
                for item in reconcile["drop_noise_documents"]
            }
            for cluster in reconcile["topic_clusters"]:
                topic_code = str(cluster["topic_code"])
                member_ids = tuple(sorted(map(str, cluster["member_document_ids"])))
                passed = len(member_ids) >= min_documents
                accepted = member_ids if passed else tuple()
                cluster_id = f"{slice_year}:{topic_code}"
                clusters.append(
                    V4AnnualCluster(
                        slice_year=slice_year,
                        topic_code=topic_code,
                        cluster_id=cluster_id,
                        cluster_label=str(cluster["cluster_label"]),
                        cluster_rationale=str(cluster["cluster_rationale"]),
                        pre_gate_member_document_ids=member_ids,
                        accepted_member_document_ids=accepted,
                        gate_status=(
                            "ACCEPTED" if passed else "BELOW_MIN_TO_UNKNOWN"
                        ),
                        min_cluster_documents=min_documents,
                    )
                )
                secondary = dict(cluster["secondary_topics"])
                for document_id in member_ids:
                    doc = docs[document_id]
                    assignment = batch_assignments[document_id]
                    if passed:
                        records[document_id] = V4DocumentTopicRecord(
                            document_id=document_id,
                            ann_date=doc.ann_date,
                            biz_date=doc.biz_date,
                            slice_year=slice_year,
                            title=doc.title,
                            content_hash=doc.content_hash,
                            source_content_hash=doc.source_content_hash,
                            value_status="RESEARCH_ELIGIBLE",
                            primary_topic_code=topic_code,
                            secondary_topic_code=secondary.get(document_id),
                            confidence=float(assignment["confidence"]),
                            classification_reason=str(
                                assignment["classification_reason"]
                            ),
                            qoder_cluster_id=cluster_id,
                            annual_cluster_size=len(member_ids),
                            unknown_reason=None,
                            noise_reason=None,
                            qoder_batch_id=str(assignment["batch_id"]),
                        )
                    else:
                        records[document_id] = V4DocumentTopicRecord(
                            document_id=document_id,
                            ann_date=doc.ann_date,
                            biz_date=doc.biz_date,
                            slice_year=slice_year,
                            title=doc.title,
                            content_hash=doc.content_hash,
                            source_content_hash=doc.source_content_hash,
                            value_status="UNKNOWN",
                            primary_topic_code=None,
                            secondary_topic_code=None,
                            confidence=float(assignment["confidence"]),
                            classification_reason=str(
                                assignment["classification_reason"]
                            ),
                            qoder_cluster_id=cluster_id,
                            annual_cluster_size=len(member_ids),
                            unknown_reason="annual_cluster_below_min_documents",
                            noise_reason=None,
                            qoder_batch_id=str(assignment["batch_id"]),
                        )
            for document_id, reason in unknown_reasons.items():
                doc = docs[document_id]
                assignment = batch_assignments[document_id]
                records[document_id] = V4DocumentTopicRecord(
                    document_id=document_id,
                    ann_date=doc.ann_date,
                    biz_date=doc.biz_date,
                    slice_year=slice_year,
                    title=doc.title,
                    content_hash=doc.content_hash,
                    source_content_hash=doc.source_content_hash,
                    value_status="UNKNOWN",
                    primary_topic_code=None,
                    secondary_topic_code=None,
                    confidence=float(assignment["confidence"]),
                    classification_reason=str(assignment["classification_reason"]),
                    qoder_cluster_id=None,
                    annual_cluster_size=0,
                    unknown_reason=reason,
                    noise_reason=None,
                    qoder_batch_id=str(assignment["batch_id"]),
                )
            for document_id, reason in noise_reasons.items():
                doc = docs[document_id]
                assignment = batch_assignments[document_id]
                records[document_id] = V4DocumentTopicRecord(
                    document_id=document_id,
                    ann_date=doc.ann_date,
                    biz_date=doc.biz_date,
                    slice_year=slice_year,
                    title=doc.title,
                    content_hash=doc.content_hash,
                    source_content_hash=doc.source_content_hash,
                    value_status="DROP_NOISE",
                    primary_topic_code=None,
                    secondary_topic_code=None,
                    confidence=float(assignment["confidence"]),
                    classification_reason=str(assignment["classification_reason"]),
                    qoder_cluster_id=None,
                    annual_cluster_size=0,
                    unknown_reason=None,
                    noise_reason=reason,
                    qoder_batch_id=str(assignment["batch_id"]),
                )
        else:
            for item in self.axis(cfg):
                topic_code = str(item["topic_code"])
                clusters.append(
                    V4AnnualCluster(
                        slice_year=slice_year,
                        topic_code=topic_code,
                        cluster_id=f"{slice_year}:{topic_code}",
                        cluster_label=str(item["label"]),
                        cluster_rationale="年度无可送入 Qoder 的研究文档",
                        pre_gate_member_document_ids=tuple(),
                        accepted_member_document_ids=tuple(),
                        gate_status="BELOW_MIN_TO_UNKNOWN",
                        min_cluster_documents=min_documents,
                    )
                )

        if set(records) != set(docs) or len(records) != len(docs):
            missing = sorted(set(docs) - set(records))
            extra = sorted(set(records) - set(docs))
            raise V4TopicRegistryError(
                f"年度最终记录覆盖不闭合: missing={missing[:10]}, extra={extra[:10]}"
            )
        ordered_records = tuple(records[key] for key in sorted(records))
        if len(clusters) != len(self.axis(cfg)):
            raise V4TopicRegistryError("年度 cluster 数不等于冻结 Topic 轴")
        state_payload = {
            "slice_year": slice_year,
            "snapshot_year": slice_year,
            "snapshot_cutoff_exclusive": snapshot_cutoff.isoformat(),
            "new_document_count": sum(
                doc.slice_year == slice_year for doc in all_documents
            ),
            "cumulative_document_count": len(all_documents),
            "cumulative_document_hash": _snapshot_document_hash(all_documents),
            "parent_state_hash": parent_state_hash,
            "records": [record.to_dict() for record in ordered_records],
            "clusters": [cluster.to_dict() for cluster in clusters],
        }
        state_hash = _hash_text(_canonical_json(state_payload))
        return V4AnnualTopicResult(
            slice_year=slice_year,
            parent_state_hash=parent_state_hash,
            state_hash=state_hash,
            records=ordered_records,
            clusters=tuple(clusters),
            invocation_audits=tuple(dict(item) for item in invocation_audits),
            new_document_count=sum(
                doc.slice_year == slice_year for doc in all_documents
            ),
        )


class V4TopicRegistryStore(V4ConfigBound):
    """CacheWriter 管理的 v4 Topic Registry staging 与调用账本。"""

    def __init__(
        self,
        cfg: V4ProjectConfig,
        *,
        root: str | Path | None = None,
    ) -> None:
        super().__init__(cfg)
        namespace = str(cfg.get(cfg, "project.cache_namespace"))
        self.base_root: Path | None = None
        if root is None:
            self.base_root = resolve_cache_dir("panyue", "agent", namespace)
            run_root = resolve_topic_root(cfg, cache_root=self.base_root)
        else:
            run_root = Path(root)
        self.writer = CacheWriter(
            "panyue",
            "agent",
            namespace,
            root=run_root,
        )

    @property
    def root(self) -> Path:
        return self.writer.root

    def ledger_path(
        self,
        cfg: V4ProjectConfig,
        *,
        slice_year: int,
        call_id: str,
    ) -> Path:
        self.require_config(cfg)
        safe = "".join(char if char.isalnum() or char in "-_" else "_" for char in call_id)
        return self.root / "ledgers" / str(slice_year) / f"{safe}.json"

    def write_audit_plan(
        self,
        cfg: V4ProjectConfig,
        plan: Mapping[str, Any],
    ) -> Path:
        self.require_config(cfg)
        path = self.root / "topic_audit_plan.json"
        _atomic_json(path, dict(plan))
        return path

    def write_annual_result(
        self,
        cfg: V4ProjectConfig,
        result: V4AnnualTopicResult,
    ) -> Path:
        self.require_config(cfg)
        path = self.root / "annual" / f"{result.slice_year}.json"
        _atomic_json(path, result.to_dict())
        return path

    def finalize_qoder_staging(
        self,
        cfg: V4ProjectConfig,
        *,
        results: Sequence[V4AnnualTopicResult],
        source_matrix_hashes: Mapping[str, str],
        prompt_paths: Sequence[Path],
        qodercli_version: str,
    ) -> dict[str, Any]:
        self.require_config(cfg)
        if not results:
            raise V4TopicRegistryError("没有年度结果可封版")
        expected_years = list(range(results[0].slice_year, results[-1].slice_year + 1))
        actual_years = [result.slice_year for result in results]
        if actual_years != expected_years:
            raise V4TopicRegistryError("年度结果不是连续升序")
        for previous, current in zip(results, results[1:], strict=False):
            if current.parent_state_hash != previous.state_hash:
                raise V4TopicRegistryError("年度 Registry 父子 hash 不闭合")
            previous_ids = {record.document_id for record in previous.records}
            current_ids = {record.document_id for record in current.records}
            if not previous_ids < current_ids:
                raise V4TopicRegistryError(
                    "累计快照文档集合必须在每个新年度严格扩展"
                )
            if current.new_document_count != len(current_ids - previous_ids):
                raise V4TopicRegistryError("累计快照新增文档计数不闭合")
            previous_meta = {
                record.document_id: (
                    record.ann_date,
                    record.biz_date,
                    record.content_hash,
                    record.source_content_hash,
                )
                for record in previous.records
            }
            current_meta = {
                record.document_id: (
                    record.ann_date,
                    record.biz_date,
                    record.content_hash,
                    record.source_content_hash,
                )
                for record in current.records
            }
            if any(
                current_meta[document_id] != metadata
                for document_id, metadata in previous_meta.items()
            ):
                raise V4TopicRegistryError("历史文档内容在累计快照间发生漂移")

        records = [record for result in results for record in result.records]
        record_keys = {
            (record.slice_year, record.document_id) for record in records
        }
        if len(record_keys) != len(records):
            raise V4TopicRegistryError(
                "(snapshot_year, document_id) 映射键重复"
            )
        if any(
            record.slice_year != result.slice_year
            for result in results
            for record in result.records
        ):
            raise V4TopicRegistryError("记录 snapshot_year 与年度结果不一致")
        clusters = [cluster for result in results for cluster in result.clusters]
        axis = [dict(item) for item in cfg.get(cfg, "data.topic_registry.axis")]
        document_payload = [record.to_dict() for record in records]
        cluster_payload = [cluster.to_dict() for cluster in clusters]
        document_map_hash = _hash_text(_canonical_json(document_payload))
        annual_cluster_ledger_hash = _hash_text(_canonical_json(cluster_payload))
        unknown_payload = [
            record.to_dict() for record in records if record.value_status == "UNKNOWN"
        ]
        noise_payload = [
            record.to_dict()
            for record in records
            if record.value_status == "DROP_NOISE"
        ]
        unknown_catalog_hash = _hash_text(_canonical_json(unknown_payload))
        drift_audit = _topic_drift_audit(results)
        topic_drift_audit_hash = _hash_text(_canonical_json(drift_audit))
        prompt_hashes = {str(path): _hash_file(path) for path in prompt_paths}
        registry_core = {
            "schema_version": cfg.get(
                cfg, "data.topic_registry.schema_version"
            ),
            "topic_axis": axis,
            "fit_cutoff": cfg.get(cfg, "data.topic_registry.fit_cutoff"),
            "clustering_mode": cfg.get(
                cfg, "data.topic_registry.clustering_mode"
            ),
            "snapshot_mapping_key": list(
                cfg.get(cfg, "data.topic_registry.snapshot_mapping_key")
            ),
            "snapshot_reclusters_all_visible_documents": cfg.get(
                cfg,
                "data.topic_registry.snapshot_reclusters_all_visible_documents",
            ),
            "min_cluster_documents": cfg.get(
                cfg, "data.topic_registry.min_cluster_documents"
            ),
            "min_cluster_documents_scope": cfg.get(
                cfg, "data.topic_registry.min_cluster_documents_scope"
            ),
            "weekly_work_report_policy": cfg.get(
                cfg,
                "data.topic_registry.noise.weekly_work_report_policy",
            ),
            "unknown_policy": dict(
                cfg.get(cfg, "data.topic_registry.unknown")
            ),
            "source_matrix_hashes": dict(source_matrix_hashes),
            "qodercli_version": qodercli_version,
            "qoder_model": cfg.get(cfg, "models.topic_aggregation.model"),
            "prompt_hashes": prompt_hashes,
            "document_topic_map_hash": document_map_hash,
            "annual_topic_cluster_ledger_hash": annual_cluster_ledger_hash,
            "unknown_catalog_hash": unknown_catalog_hash,
        }
        registry_version = _hash_text(_canonical_json(registry_core))

        document_frame = pd.DataFrame(document_payload).set_index(
            ["snapshot_year", "document_id"], drop=False
        ).sort_index(kind="stable")
        document_frame["config_hash"] = cfg.config_hash
        document_frame["topic_registry_version"] = registry_version
        topic_frame = pd.DataFrame(axis).set_index("topic_code", drop=False)
        topic_frame["config_hash"] = cfg.config_hash
        topic_frame["topic_registry_version"] = registry_version
        cluster_frame = pd.DataFrame(cluster_payload).set_index(
            "cluster_id", drop=False
        ).sort_index(kind="stable")
        cluster_frame["config_hash"] = cfg.config_hash
        cluster_frame["topic_registry_version"] = registry_version
        unknown_frame = pd.DataFrame(unknown_payload)
        if unknown_frame.empty:
            unknown_frame = pd.DataFrame(columns=list(document_frame.columns))
        else:
            unknown_frame = unknown_frame.set_index(
                ["snapshot_year", "document_id"], drop=False
            )
            unknown_frame["config_hash"] = cfg.config_hash
            unknown_frame["topic_registry_version"] = registry_version
        noise_frame = pd.DataFrame(noise_payload)
        if noise_frame.empty:
            noise_frame = pd.DataFrame(columns=list(document_frame.columns))
        else:
            noise_frame = noise_frame.set_index(
                ["snapshot_year", "document_id"], drop=False
            )
            noise_frame["config_hash"] = cfg.config_hash
            noise_frame["topic_registry_version"] = registry_version

        self.writer.write_indicator("document_topic_map", document_frame)
        self.writer.write_indicator("topic_registry", topic_frame)
        self.writer.write_indicator("annual_clusters", cluster_frame)
        self.writer.write_indicator("unknown_catalog", unknown_frame)
        self.writer.write_indicator("drop_noise", noise_frame)
        self.writer.finalize(
            lineage={
                "data_sources": list(
                    map(str, cfg.get(cfg, "data.source_matrices").values())
                )
            },
            version="v4.0.0-qoder-staging",
            code_hash=_hash_file(Path(__file__)),
            extra={
                "schema_version": "v4_topic_registry_qoder_staging.v1",
                "config_hash": cfg.config_hash,
                "registry_version": registry_version,
                "document_topic_map_hash": document_map_hash,
                "annual_topic_cluster_ledger_hash": annual_cluster_ledger_hash,
                "unknown_catalog_hash": unknown_catalog_hash,
                "topic_drift_audit_hash": topic_drift_audit_hash,
                "embedding_audit_status": "PENDING",
            },
        )
        try:
            cache_root = str(self.root.relative_to(cfg.project_root))
        except ValueError:
            cache_root = str(self.root)
        manifest = {
            "schema_version": "v4_topic_registry_manifest.v1",
            "status": "QODER_AGGREGATED_AWAITING_EMBEDDING_AUDIT",
            "created_at": _utc_now(),
            "config_hash": cfg.config_hash,
            "registry_version": registry_version,
            **registry_core,
            "document_counts": dict(
                sorted(
                    Counter(
                        record.value_status for record in results[-1].records
                    ).items()
                )
            ),
            "snapshot_assignment_counts": dict(
                sorted(Counter(record.value_status for record in records).items())
            ),
            "annual_snapshot_counts": {
                str(result.slice_year): {
                    "new_document_count": result.new_document_count,
                    "cumulative_document_count": len(result.records),
                }
                for result in results
            },
            "annual_state_hashes": {
                str(result.slice_year): result.state_hash for result in results
            },
            "cache_root": cache_root,
            "embedding_audit_status": "PENDING",
            "topic_drift_audit_path": "topic_drift_audit.json",
            "topic_drift_audit_hash": topic_drift_audit_hash,
        }
        _atomic_json(self.root / "topic_drift_audit.json", drift_audit)
        _atomic_json(self.root / "topic_registry_manifest.json", manifest)
        _atomic_json(
            self.root / "topic_registry.json",
            {**registry_core, "registry_version": registry_version},
        )
        if self.base_root is not None:
            _atomic_json(
                self.base_root / "qoder_staging_pointer.json",
                {
                    "schema_version": "v4_topic_registry_staging_pointer.v1",
                    "status": manifest["status"],
                    "config_hash": cfg.config_hash,
                    "registry_version": registry_version,
                    "relative_run_path": str(self.root.relative_to(self.base_root)),
                    "document_topic_map_hash": document_map_hash,
                    "annual_topic_cluster_ledger_hash": annual_cluster_ledger_hash,
                    "unknown_catalog_hash": unknown_catalog_hash,
                    "topic_drift_audit_hash": topic_drift_audit_hash,
                },
            )
        return manifest


class V4TopicAggregationPipeline(V4ConfigBound):
    """年度 PIT 扩展窗顺序、快照内并行的 Qoder Topic 聚合主流程。"""

    def __init__(
        self,
        cfg: V4ProjectConfig,
        *,
        data_manager: V4DataManager | None = None,
        runtime: V4QoderRuntime | None = None,
        store: V4TopicRegistryStore | None = None,
    ) -> None:
        super().__init__(cfg)
        self.data = data_manager if data_manager is not None else V4DataManager(cfg)
        self.runtime = runtime if runtime is not None else V4QoderRuntime(cfg)
        self.store = store if store is not None else V4TopicRegistryStore(cfg)
        self.builder = V4TopicRegistryBuilder(cfg)
        prompt_root = Path(__file__).parent / "prompts"
        self.batch_prompt_path = prompt_root / "annual_topic_batch.system.v1.txt"
        self.reconcile_prompt_path = (
            prompt_root / "annual_topic_reconcile.system.v1.txt"
        )
        self.shard_reconcile_prompt_path = (
            prompt_root / "annual_topic_reconcile_shard.system.v1.txt"
        )
        self.global_merge_prompt_path = (
            prompt_root / "annual_topic_global_merge.system.v1.txt"
        )

    def audit(self, cfg: V4ProjectConfig) -> dict[str, Any]:
        self.require_config(cfg)
        plan = self.data.audit_plan(cfg)
        self.store.write_audit_plan(cfg, plan)
        return plan

    def run(self, cfg: V4ProjectConfig) -> dict[str, Any]:
        self.require_config(cfg)
        plan = self.audit(cfg)
        documents = self.data.train_documents(cfg)
        by_year: dict[int, list[V4Document]] = {}
        for document in documents:
            by_year.setdefault(document.slice_year, []).append(document)
        parent_state_hash = _hash_text("v4_topic_registry_genesis")
        results: list[V4AnnualTopicResult] = []
        cumulative_documents: list[V4Document] = []
        for year in sorted(by_year):
            cumulative_documents.extend(by_year[year])
            snapshot_documents = tuple(
                sorted(
                    cumulative_documents,
                    key=lambda doc: (doc.ann_date, doc.document_id),
                )
            )
            result = self._run_year(
                cfg,
                slice_year=year,
                documents=snapshot_documents,
                parent_state_hash=parent_state_hash,
            )
            self.store.write_annual_result(cfg, result)
            results.append(result)
            parent_state_hash = result.state_hash
        bundle = self.data.matrix_bundle(cfg)
        manifest = self.store.finalize_qoder_staging(
            cfg,
            results=results,
            source_matrix_hashes=bundle.source_matrix_hashes,
            prompt_paths=(
                self.batch_prompt_path,
                self.reconcile_prompt_path,
                self.shard_reconcile_prompt_path,
                self.global_merge_prompt_path,
            ),
            qodercli_version=self.runtime.cli_version(cfg),
        )
        return {"audit_plan": plan, "manifest": manifest}

    def canary(self, cfg: V4ProjectConfig) -> dict[str, Any]:
        """用真实文档验证 Qoder map/reconcile/三篇门，不生成 Registry。"""

        self.require_config(cfg)
        year = int(cfg.get(cfg, "data.annual_aggregation.canary_year"))
        limit = int(cfg.get(cfg, "data.annual_aggregation.canary_documents"))
        candidates = tuple(
            doc
            for doc in self.data.train_documents(cfg)
            if doc.slice_year == year
            and doc.deterministic_status == "RESEARCH_ELIGIBLE"
        )[:limit]
        if len(candidates) != limit:
            raise V4TopicRegistryError(
                f"Topic canary 需要 {limit} 篇，实际 {len(candidates)}"
            )
        parent_state_hash = _hash_text("v4_topic_registry_genesis")
        payload, audit = self._invoke_batch(
            cfg,
            slice_year=year,
            position=0,
            documents=candidates,
            parent_state_hash=parent_state_hash,
        )
        batch_assignments = {
            str(item["document_id"]): {
                **dict(item),
                "batch_id": str(payload["batch_id"]),
            }
            for item in payload["assignments"]
        }
        reconcile, reconcile_audit = self._invoke_reconcile(
            cfg,
            slice_year=year,
            documents=candidates,
            batch_assignments=batch_assignments,
            parent_state_hash=parent_state_hash,
            call_id="canary_annual_reconcile",
            prompt_path=self.reconcile_prompt_path,
        )
        result = self.builder.finalize_year(
            cfg,
            slice_year=year,
            all_documents=candidates,
            batch_assignments=batch_assignments,
            reconcile=reconcile,
            parent_state_hash=parent_state_hash,
            invocation_audits=(audit, reconcile_audit),
        )
        return {
            "schema_version": "v4_topic_canary.v1",
            "status": "PASS",
            "slice_year": year,
            "document_count": len(candidates),
            "value_status_counts": dict(
                sorted(
                    Counter(
                        str(item["value_status"])
                        for item in payload["assignments"]
                    ).items()
                )
            ),
            "final_value_status_counts": dict(
                sorted(Counter(item.value_status for item in result.records).items())
            ),
            "cluster_gate_counts": dict(
                sorted(Counter(item.gate_status for item in result.clusters).items())
            ),
            "assignments": payload["assignments"],
            "clusters": [item.to_dict() for item in result.clusters],
            "invocation_audits": [dict(item) for item in result.invocation_audits],
        }

    def _run_year(
        self,
        cfg: V4ProjectConfig,
        *,
        slice_year: int,
        documents: Sequence[V4Document],
        parent_state_hash: str,
    ) -> V4AnnualTopicResult:
        self.require_config(cfg)
        eligible = tuple(
            doc
            for doc in documents
            if doc.deterministic_status == "RESEARCH_ELIGIBLE"
        )
        batch_assignments: dict[str, dict[str, Any]] = {}
        invocation_audits: list[dict[str, Any]] = []
        reconcile: Mapping[str, Any] | None = None
        if eligible:
            batch_size = int(
                cfg.get(cfg, "data.annual_aggregation.batch_documents")
            )
            batches = tuple(
                eligible[start : start + batch_size]
                for start in range(0, len(eligible), batch_size)
            )
            workers = min(
                int(cfg.get(cfg, "data.annual_aggregation.batch_worker_count")),
                len(batches),
            )
            futures: dict[Future[tuple[dict[str, Any], dict[str, Any]]], str] = {}
            with ThreadPoolExecutor(
                max_workers=workers,
                thread_name_prefix=f"topic-{slice_year}",
            ) as executor:
                for position, batch in enumerate(batches, start=1):
                    future = executor.submit(
                        self._invoke_batch,
                        cfg,
                        slice_year=slice_year,
                        position=position,
                        documents=batch,
                        parent_state_hash=parent_state_hash,
                    )
                    futures[future] = f"{slice_year}-batch-{position:03d}"
                batch_results: list[tuple[dict[str, Any], dict[str, Any]]] = []
                for future in as_completed(futures):
                    try:
                        batch_results.append(future.result())
                    except Exception as exc:
                        raise V4TopicRegistryError(
                            f"年度批次失败 {futures[future]}: {exc}"
                        ) from exc
            for payload, audit in sorted(
                batch_results, key=lambda item: str(item[0]["batch_id"])
            ):
                invocation_audits.append(audit)
                for assignment in payload["assignments"]:
                    document_id = str(assignment["document_id"])
                    if document_id in batch_assignments:
                        raise V4TopicRegistryError("跨 batch document_id 重复")
                    batch_assignments[document_id] = {
                        **dict(assignment),
                        "batch_id": str(payload["batch_id"]),
                    }
            configured_workers = int(
                cfg.get(cfg, "data.annual_aggregation.batch_worker_count")
            )
            if len(batches) <= 2 * configured_workers:
                reconcile, audit = self._invoke_reconcile(
                    cfg,
                    slice_year=slice_year,
                    call_id="annual_reconcile",
                    documents=eligible,
                    batch_assignments=batch_assignments,
                    parent_state_hash=parent_state_hash,
                    prompt_path=self.reconcile_prompt_path,
                )
                invocation_audits.append(audit)
            else:
                reconcile, hierarchical_audits = (
                    self._run_hierarchical_reconcile(
                        cfg,
                        slice_year=slice_year,
                        eligible=eligible,
                        batches=batches,
                        batch_assignments=batch_assignments,
                        parent_state_hash=parent_state_hash,
                    )
                )
                invocation_audits.extend(hierarchical_audits)
        return self.builder.finalize_year(
            cfg,
            slice_year=slice_year,
            all_documents=documents,
            batch_assignments=batch_assignments,
            reconcile=reconcile,
            parent_state_hash=parent_state_hash,
            invocation_audits=invocation_audits,
        )

    def _run_hierarchical_reconcile(
        self,
        cfg: V4ProjectConfig,
        *,
        slice_year: int,
        eligible: Sequence[V4Document],
        batches: Sequence[Sequence[V4Document]],
        batch_assignments: Mapping[str, Mapping[str, Any]],
        parent_state_hash: str,
    ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        """逐 shard 串行复核，最后只让 Qoder 合并八轴原型。"""

        self.require_config(cfg)
        batches_per_shard = int(
            cfg.get(cfg, "data.annual_aggregation.batch_worker_count")
        )
        shard_batches = tuple(
            batches[start : start + batches_per_shard]
            for start in range(0, len(batches), batches_per_shard)
        )
        snapshot_hash = _snapshot_document_hash(eligible)
        reconciles: list[dict[str, Any]] = []
        audits: list[dict[str, Any]] = []
        for shard_id, grouped_batches in enumerate(shard_batches, start=1):
            shard_documents = tuple(
                document
                for batch in grouped_batches
                for document in batch
            )
            shard_assignments = {
                document.document_id: batch_assignments[document.document_id]
                for document in shard_documents
            }
            call_id = f"annual_reconcile_shard_{shard_id:03d}"
            reconcile, audit = self._invoke_reconcile(
                cfg,
                slice_year=slice_year,
                documents=shard_documents,
                batch_assignments=shard_assignments,
                parent_state_hash=parent_state_hash,
                call_id=call_id,
                prompt_path=self.shard_reconcile_prompt_path,
                reconcile_scope={
                    "mode": "snapshot_shard",
                    "shard_id": shard_id,
                    "shard_count": len(shard_batches),
                    "snapshot_document_count": len(eligible),
                    "snapshot_document_hash": snapshot_hash,
                },
            )
            reconciles.append(reconcile)
            audits.append(audit)

        global_request = self.builder.build_global_merge_request(
            cfg,
            slice_year=slice_year,
            snapshot_documents=eligible,
            shard_reconciles=reconciles,
            parent_state_hash=parent_state_hash,
        )

        def validate_global_merge(
            inner_cfg: V4ProjectConfig,
            payload: Mapping[str, Any],
        ) -> Mapping[str, Any]:
            return self.builder.validate_global_merge_response(
                inner_cfg,
                payload,
                slice_year=slice_year,
            )

        global_invocation = self._invoke_qoder_with_repair_rounds(
            cfg,
            global_request,
            system_prompt=self.global_merge_prompt_path.read_text(
                encoding="utf-8"
            ),
            expected_schema=self.builder.global_merge_schema(cfg),
            ledger_path=self.store.ledger_path(
                cfg,
                slice_year=slice_year,
                call_id="annual_global_merge",
            ),
            payload_validator=validate_global_merge,
        )
        audits.append(
            self._invocation_audit(
                cfg,
                global_invocation,
                call_id=f"{slice_year}:annual_global_merge",
            )
        )
        merged = self.builder.merge_shard_reconciles(
            cfg,
            slice_year=slice_year,
            expected_document_ids=tuple(
                document.document_id for document in eligible
            ),
            shard_reconciles=reconciles,
            global_merge=global_invocation.payload,
        )
        return merged, audits

    def _invoke_reconcile(
        self,
        cfg: V4ProjectConfig,
        *,
        slice_year: int,
        documents: Sequence[V4Document],
        batch_assignments: Mapping[str, Mapping[str, Any]],
        parent_state_hash: str,
        call_id: str,
        prompt_path: Path,
        reconcile_scope: Mapping[str, Any] | None = None,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        self.require_config(cfg)
        request = self.builder.build_reconcile_request(
            cfg,
            slice_year=slice_year,
            documents=documents,
            batch_assignments=batch_assignments,
            parent_state_hash=parent_state_hash,
            reconcile_scope=reconcile_scope,
        )
        expected_ids = tuple(document.document_id for document in documents)

        def validate_reconcile(
            inner_cfg: V4ProjectConfig,
            payload: Mapping[str, Any],
        ) -> Mapping[str, Any]:
            validated = self.builder.validate_reconcile_response(
                inner_cfg,
                payload,
                slice_year=slice_year,
                expected_document_ids=expected_ids,
                reconcile_scope=(
                    request.get("reconcile_scope")
                    if isinstance(request.get("reconcile_scope"), Mapping)
                    else None
                ),
            )
            return self.builder.ensure_non_degenerate_reconcile(
                inner_cfg,
                batch_assignments=batch_assignments,
                reconcile=validated,
            )

        invocation = self._invoke_qoder_with_repair_rounds(
            cfg,
            request,
            system_prompt=prompt_path.read_text(encoding="utf-8"),
            expected_schema=str(
                cfg.get(cfg, "data.annual_aggregation.reduce_schema")
            ),
            ledger_path=self.store.ledger_path(
                cfg,
                slice_year=slice_year,
                call_id=call_id,
            ),
            payload_validator=validate_reconcile,
        )
        return (
            dict(invocation.payload),
            self._invocation_audit(
                cfg,
                invocation,
                call_id=f"{slice_year}:{call_id}",
            ),
        )

    def _invoke_qoder_with_repair_rounds(
        self,
        cfg: V4ProjectConfig,
        request: Mapping[str, Any],
        *,
        system_prompt: str,
        expected_schema: str,
        ledger_path: Path,
        payload_validator: Any,
    ) -> V4QoderInvocation:
        """单 segment 三次耗尽后保留账本，在新 segment 继续同一请求。"""

        self.require_config(cfg)
        base_path = Path(ledger_path)
        hard_call_limit = cfg.get(cfg, "harness.tools.hard_call_limit")
        round_number = 1
        repair_prompt = system_prompt
        while True:
            active_path = (
                base_path
                if round_number == 1
                else base_path.with_name(
                    f"{base_path.stem}__round_{round_number:03d}"
                    f"{base_path.suffix}"
                )
            )
            try:
                return self.runtime.invoke(
                    cfg,
                    request,
                    system_prompt=repair_prompt,
                    expected_schema=expected_schema,
                    ledger_path=active_path,
                    payload_validator=payload_validator,
                )
            except V4QoderRuntimeError as exc:
                message = str(exc)
                if not message.startswith(
                    (
                        "Qoder request 已耗尽 contract attempts",
                        "Qoder request 已耗尽 provider attempts",
                    )
                ):
                    raise
                attempts_used = self._repair_attempt_count(base_path)
                if (
                    hard_call_limit is not None
                    and attempts_used >= int(hard_call_limit)
                ):
                    raise V4TopicRegistryError(
                        "Qoder repair rounds 达到 harness hard_call_limit"
                    ) from exc
                feedback = self._last_ledger_feedback(active_path)
                repair_prompt = (
                    system_prompt
                    + "\n\n前一不可变 ledger segment 已耗尽，但任务无 hard cap。"
                    "保持同一输入和全部强约束，只修复以下最后错误："
                    + feedback[:1600]
                )
                round_number += 1

    @staticmethod
    def _last_ledger_feedback(path: Path) -> str:
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return "上一 segment 未提供可解析错误，请输出完整严格 JSON。"
        attempts = payload.get("attempts")
        if not isinstance(attempts, list) or not attempts:
            return "上一 segment 未提供错误，请输出完整严格 JSON。"
        last = attempts[-1]
        if not isinstance(last, Mapping):
            return "上一 segment 错误记录非法，请输出完整严格 JSON。"
        return (
            f"{last.get('error_class') or last.get('status') or 'contract_error'}: "
            f"{last.get('validation_error') or '输出完整严格 JSON'}"
        )

    @staticmethod
    def _repair_attempt_count(base_path: Path) -> int:
        paths = [base_path, *sorted(base_path.parent.glob(
            f"{base_path.stem}__round_*{base_path.suffix}"
        ))]
        count = 0
        for path in paths:
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            attempts = payload.get("attempts")
            if isinstance(attempts, list):
                count += len(attempts)
        return count

    def _invoke_batch(
        self,
        cfg: V4ProjectConfig,
        *,
        slice_year: int,
        position: int,
        documents: Sequence[V4Document],
        parent_state_hash: str,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        self.require_config(cfg)
        id_hash = _hash_text("|".join(doc.document_id for doc in documents))[:12]
        batch_id = f"Y{slice_year}_B{position:03d}_{id_hash}"
        request = self.builder.build_batch_request(
            cfg,
            slice_year=slice_year,
            batch_id=batch_id,
            documents=documents,
            parent_state_hash=parent_state_hash,
        )
        expected_ids = tuple(doc.document_id for doc in documents)

        def validate_batch(
            inner_cfg: V4ProjectConfig,
            payload: Mapping[str, Any],
        ) -> Mapping[str, Any]:
            return self.builder.validate_batch_response(
                inner_cfg,
                payload,
                slice_year=slice_year,
                batch_id=batch_id,
                expected_document_ids=expected_ids,
                expected_document_titles={
                    document.document_id: document.title
                    for document in documents
                },
            )

        invocation = self._invoke_qoder_with_repair_rounds(
            cfg,
            request,
            system_prompt=self.batch_prompt_path.read_text(encoding="utf-8"),
            expected_schema=str(cfg.get(cfg, "data.annual_aggregation.map_schema")),
            ledger_path=self.store.ledger_path(
                cfg,
                slice_year=slice_year,
                call_id=batch_id,
            ),
            payload_validator=validate_batch,
        )
        return (
            dict(invocation.payload),
            self._invocation_audit(cfg, invocation, call_id=batch_id),
        )

    def _invocation_audit(
        self,
        cfg: V4ProjectConfig,
        invocation: V4QoderInvocation,
        *,
        call_id: str,
    ) -> dict[str, Any]:
        self.require_config(cfg)
        return {
            "call_id": call_id,
            "model": invocation.model,
            "cli_version": invocation.cli_version,
            "request_hash": invocation.request_hash,
            "system_prompt_hash": invocation.system_prompt_hash,
            "response_hash": invocation.response_hash,
            "envelope_hash": invocation.envelope_hash,
            "attempt_count": invocation.attempt_count,
            "wall_time_ms": invocation.wall_time_ms,
            "cache_hit": invocation.cache_hit,
        }


__all__ = [
    "V4AnnualCluster",
    "V4AnnualTopicResult",
    "V4DocumentTopicRecord",
    "V4TopicAggregationPipeline",
    "V4TopicRegistryBuilder",
    "V4TopicRegistryError",
    "V4TopicRegistryStore",
]
