"""冻结 TopicRegistry 上的 held-out 增量分类与只读审计。"""

from __future__ import annotations

import hashlib
import json
import os
import re
from collections import Counter
from collections.abc import Mapping, Sequence
from concurrent.futures import Future, ThreadPoolExecutor, as_completed
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from quant_core.data.adapter.cache_writer import CacheWriter
from quant_core.runtime import resolve_cache_dir

from .config import V4ConfigBound, V4ProjectConfig
from .data import V4DataManager, V4Document, V4DocumentSlice
from .lineage import require_topic_config_hash, resolve_topic_root
from .qoder_runtime import (
    V4QoderInvocation,
    V4QoderRuntime,
    V4QoderRuntimeError,
)


class V4HeldoutTopicError(RuntimeError):
    """held-out 分类越界、Registry 漂移或 Qoder 合同失败。"""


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


def _hash_tree(root: Path) -> str:
    if not root.is_dir():
        raise V4HeldoutTopicError(f"冻结目录不存在: {root}")
    payload = [
        {
            "path": str(path.relative_to(root)),
            "size": path.stat().st_size,
            "sha256": _hash_file(path),
        }
        for path in sorted(item for item in root.rglob("*") if item.is_file())
    ]
    return _hash_text(_canonical_json(payload))


def _atomic_json(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(
        json.dumps(value, ensure_ascii=False, sort_keys=True).encode("utf-8")
    )
    os.replace(tmp, path)


def _utc_now() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def _required_text(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise V4HeldoutTopicError(f"{field} 必须为非空字符串")
    return value.strip()


def _normalized_span(value: str) -> str:
    return re.sub(r"\s+", "", value).casefold()


class V4HeldoutTopicStore(V4ConfigBound):
    """使用 CacheWriter 保存 held-out map，训练 Registry 保持只读。"""

    def __init__(
        self,
        cfg: V4ProjectConfig,
        *,
        registry_root: str | Path | None = None,
        root: str | Path | None = None,
    ) -> None:
        super().__init__(cfg)
        namespace = str(cfg.get(cfg, "project.cache_namespace"))
        base = resolve_cache_dir("panyue", "agent", namespace)
        self.registry_root = (
            Path(registry_root)
            if registry_root is not None
            else resolve_topic_root(cfg, cache_root=base)
        )
        start = pd.Timestamp(
            cfg.get(cfg, "data.topic_registry.fit_cutoff")
        ).strftime("%Y%m%d")
        end = pd.Timestamp(
            cfg.get(cfg, "data.windows.unseen_end_exclusive")
        ).strftime("%Y%m%d")
        heldout_root = (
            Path(root)
            if root is not None
            else self.registry_root / "heldout" / f"{start}_{end}"
        )
        self.writer = CacheWriter(
            "panyue",
            "agent",
            namespace,
            root=heldout_root,
        )

    @property
    def root(self) -> Path:
        return self.writer.root

    def ledger_path(
        self,
        cfg: V4ProjectConfig,
        *,
        year: int,
        batch_id: str,
    ) -> Path:
        self.require_config(cfg)
        safe = "".join(
            char if char.isalnum() or char in "-_" else "_"
            for char in batch_id
        )
        return self.root / "ledgers" / str(year) / f"{safe}.json"

    def frozen_artifact_hashes(
        self,
        cfg: V4ProjectConfig,
    ) -> dict[str, str]:
        self.require_config(cfg)
        files = {
            "topic_registry_manifest": self.registry_root
            / "topic_registry_manifest.json",
            "topic_registry_freeze_manifest": self.registry_root
            / "topic_registry_freeze_manifest.json",
            "topic_registry": self.registry_root / "topic_registry.json",
            "document_topic_map": self.registry_root
            / "document_topic_map.parquet",
        }
        missing = [str(path) for path in files.values() if not path.is_file()]
        if missing:
            raise V4HeldoutTopicError(
                f"冻结 TopicRegistry 产物缺失: {missing}"
            )
        return {
            **{name: _hash_file(path) for name, path in files.items()},
            "annual_result_tree": _hash_tree(self.registry_root / "annual"),
            "qoder_ledger_tree": _hash_tree(self.registry_root / "ledgers"),
        }


class V4HeldoutTopicClassifier(V4ConfigBound):
    """将 fit cutoff 后文档投影到冻结八轴，不做 Topic discovery。"""

    def __init__(
        self,
        cfg: V4ProjectConfig,
        *,
        data_manager: V4DataManager | None = None,
        runtime: V4QoderRuntime | None = None,
        store: V4HeldoutTopicStore | None = None,
    ) -> None:
        super().__init__(cfg)
        self.data = data_manager if data_manager is not None else V4DataManager(cfg)
        self.runtime = runtime if runtime is not None else V4QoderRuntime(cfg)
        self.store = store if store is not None else V4HeldoutTopicStore(cfg)
        prompt_root = Path(__file__).parent / "prompts"
        self.prompt_path = (
            prompt_root / "heldout_topic_classification.system.v1.txt"
        )
        self.schema_path = (
            prompt_root / "heldout_topic_classification.v1.schema.json"
        )

    def run(self, cfg: V4ProjectConfig) -> dict[str, Any]:
        self.require_config(cfg)
        frozen_before = self.store.frozen_artifact_hashes(cfg)
        registry_manifest = self._load_frozen_registry(cfg)
        current_fit_hashes = dict(
            self.data.matrix_bundle(cfg).source_matrix_hashes
        )
        if current_fit_hashes != dict(registry_manifest["source_matrix_hashes"]):
            raise V4HeldoutTopicError(
                "当前 fit-cutoff 源 Matrix 与冻结 Registry source hash 不一致"
            )
        heldout = self.data.heldout_slice(cfg)
        self._assert_no_training_overlap(cfg, heldout)
        source_slice_hash = self._source_slice_hash(cfg, heldout)
        qoder_documents = tuple(
            document
            for document in heldout.documents
            if document.deterministic_status == "RESEARCH_ELIGIBLE"
        )
        batches = self._batches(cfg, qoder_documents)
        (self.store.root / "ledgers").mkdir(parents=True, exist_ok=True)
        invocation_audits: list[dict[str, Any]] = []
        payloads: list[dict[str, Any]] = []
        resume_path = self.store.root / "heldout_resume.json"
        resume_core: dict[str, Any] = {
            "schema_version": "v4_heldout_topic_resume.v1",
            "status": "RUNNING",
            "config_hash": cfg.config_hash,
            "registry_version": registry_manifest["registry_version"],
            "fit_cutoff": cfg.get(cfg, "data.topic_registry.fit_cutoff"),
            "unseen_end_exclusive": cfg.get(
                cfg, "data.windows.unseen_end_exclusive"
            ),
            "source_slice_hash": source_slice_hash,
            "batch_count": len(batches),
            "completed_batches": [],
        }
        _atomic_json(resume_path, resume_core)
        try:
            worker_count = min(
                int(cfg.get(cfg, "data.annual_aggregation.batch_worker_count")),
                max(1, len(batches)),
            )
            with ThreadPoolExecutor(max_workers=worker_count) as executor:
                futures: dict[
                    Future[tuple[dict[str, Any], dict[str, Any]]],
                    str,
                ] = {
                    executor.submit(
                        self._invoke_batch,
                        cfg,
                        year=year,
                        position=position,
                        documents=documents,
                        registry_manifest=registry_manifest,
                    ): self._batch_id(year, position, documents)
                    for year, position, documents in batches
                }
                for future in as_completed(futures):
                    payload, audit = future.result()
                    payloads.append(payload)
                    invocation_audits.append(audit)
                    resume_core["completed_batches"] = sorted(
                        [
                            {
                                "batch_id": item["call_id"],
                                "request_hash": item["request_hash"],
                                "response_hash": item["response_hash"],
                            }
                            for item in invocation_audits
                        ],
                        key=lambda item: item["batch_id"],
                    )
                    _atomic_json(resume_path, resume_core)
        except Exception as exc:
            failed = {
                **resume_core,
                "status": "FAILED_RESUMABLE",
                "error_class": type(exc).__name__,
                "error": str(exc)[:2000],
            }
            _atomic_json(resume_path, failed)
            raise

        assignments = {
            str(item["document_id"]): {
                **item,
                "_batch_id": str(payload["batch_id"]),
            }
            for payload in payloads
            for item in payload["documents"]
        }
        if set(assignments) != {
            document.document_id for document in qoder_documents
        }:
            raise V4HeldoutTopicError("held-out Qoder assignment 覆盖不闭合")
        audit_by_batch = {
            str(audit["call_id"]): audit for audit in invocation_audits
        }
        records = [
            self._record(
                cfg,
                document=document,
                assignment=assignments.get(document.document_id),
                audit_by_batch=audit_by_batch,
                registry_manifest=registry_manifest,
                source_slice_hash=source_slice_hash,
            )
            for document in heldout.documents
        ]
        records.sort(key=lambda item: (item["ann_date"], item["document_id"]))
        if len({item["document_id"] for item in records}) != len(records):
            raise V4HeldoutTopicError("held-out 输出 document_id 重复")
        allowed_topics = {
            str(item["topic_code"])
            for item in cfg.get(cfg, "data.topic_registry.axis")
        }
        observed_topics = {
            str(item["primary_topic_code"])
            for item in records
            if item["primary_topic_code"] is not None
        }
        if not observed_topics <= allowed_topics:
            raise V4HeldoutTopicError("held-out 输出创建了冻结轴之外 Topic")
        frozen_after_qoder = self.store.frozen_artifact_hashes(cfg)
        if frozen_after_qoder != frozen_before:
            raise V4HeldoutTopicError("held-out Qoder 运行改写了冻结训练产物")
        manifest = self._write_outputs(
            cfg,
            records=records,
            heldout=heldout,
            source_slice_hash=source_slice_hash,
            registry_manifest=registry_manifest,
            invocation_audits=invocation_audits,
            frozen_hashes=frozen_before,
        )
        frozen_after_write = self.store.frozen_artifact_hashes(cfg)
        if frozen_after_write != frozen_before:
            raise V4HeldoutTopicError("held-out 产物写入改写了冻结训练产物")
        completed_resume = {
            **resume_core,
            "status": "COMPLETE",
            "heldout_document_map_hash": manifest[
                "heldout_document_map_hash"
            ],
            "manifest_hash": manifest["manifest_hash"],
        }
        _atomic_json(resume_path, completed_resume)
        return manifest

    def _load_frozen_registry(
        self,
        cfg: V4ProjectConfig,
    ) -> dict[str, Any]:
        self.require_config(cfg)
        manifest_path = self.store.registry_root / "topic_registry_manifest.json"
        freeze_path = (
            self.store.registry_root / "topic_registry_freeze_manifest.json"
        )
        registry_path = self.store.registry_root / "topic_registry.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        freeze = json.loads(freeze_path.read_text(encoding="utf-8"))
        registry = json.loads(registry_path.read_text(encoding="utf-8"))
        if manifest.get("status") != "TOPIC_REGISTRY_FROZEN":
            raise V4HeldoutTopicError("TopicRegistry 尚未冻结")
        if freeze.get("status") != "TOPIC_REGISTRY_FROZEN":
            raise V4HeldoutTopicError("TopicRegistry freeze manifest 非冻结态")
        if manifest.get("embedding_audit_status") != "COMPLETE":
            raise V4HeldoutTopicError("TopicRegistry embedding audit 未完成")
        require_topic_config_hash(
            cfg,
            manifest.get("config_hash"),
            label="TopicRegistry manifest",
        )
        version = manifest.get("registry_version")
        if version != freeze.get("registry_version") or version != registry.get(
            "registry_version"
        ):
            raise V4HeldoutTopicError("TopicRegistry version 链不闭合")
        config_axis = [dict(item) for item in cfg.get(cfg, "data.topic_registry.axis")]
        if _canonical_json(manifest.get("topic_axis")) != _canonical_json(
            config_axis
        ):
            raise V4HeldoutTopicError("冻结 Topic axis 与 config 漂移")
        if _canonical_json(registry.get("topic_axis")) != _canonical_json(
            config_axis
        ):
            raise V4HeldoutTopicError("topic_registry.json Topic axis 漂移")
        return manifest

    def _assert_no_training_overlap(
        self,
        cfg: V4ProjectConfig,
        heldout: V4DocumentSlice,
    ) -> None:
        self.require_config(cfg)
        frame = pd.read_parquet(
            self.store.registry_root / "document_topic_map.parquet"
        )
        if "snapshot_year" not in frame or "document_id" not in frame:
            raise V4HeldoutTopicError("冻结 document map 缺主键字段")
        final_year = int(frame["snapshot_year"].max())
        training_ids = set(
            frame.loc[
                frame["snapshot_year"] == final_year,
                "document_id",
            ].astype(str)
        )
        heldout_ids = {document.document_id for document in heldout.documents}
        overlap = sorted(training_ids & heldout_ids)
        if overlap:
            raise V4HeldoutTopicError(
                f"held-out document_id 与训练期重叠: {overlap[:10]}"
            )

    def _source_slice_hash(
        self,
        cfg: V4ProjectConfig,
        heldout: V4DocumentSlice,
    ) -> str:
        self.require_config(cfg)
        return _hash_text(
            _canonical_json(
                {
                    "config_hash": cfg.config_hash,
                    "start_inclusive": heldout.start_inclusive,
                    "end_exclusive": heldout.end_exclusive,
                    "source_matrix_hashes": dict(
                        heldout.source_matrix_hashes
                    ),
                    "documents": [
                        (
                            document.document_id,
                            document.ann_date,
                            document.content_hash,
                            document.source_content_hash,
                        )
                        for document in heldout.documents
                    ],
                }
            )
        )

    def _batches(
        self,
        cfg: V4ProjectConfig,
        documents: Sequence[V4Document],
    ) -> list[tuple[int, int, tuple[V4Document, ...]]]:
        self.require_config(cfg)
        size = int(cfg.get(cfg, "data.annual_aggregation.batch_documents"))
        by_year: dict[int, list[V4Document]] = {}
        for document in documents:
            by_year.setdefault(document.slice_year, []).append(document)
        batches: list[tuple[int, int, tuple[V4Document, ...]]] = []
        for year in sorted(by_year):
            ordered = sorted(
                by_year[year], key=lambda item: (item.ann_date, item.document_id)
            )
            for position, offset in enumerate(range(0, len(ordered), size), 1):
                batches.append(
                    (year, position, tuple(ordered[offset : offset + size]))
                )
        return batches

    @staticmethod
    def _batch_id(
        year: int,
        position: int,
        documents: Sequence[V4Document],
    ) -> str:
        id_hash = _hash_text(
            "|".join(document.document_id for document in documents)
        )[:12]
        return f"H{year}_B{position:03d}_{id_hash}"

    def _invoke_batch(
        self,
        cfg: V4ProjectConfig,
        *,
        year: int,
        position: int,
        documents: Sequence[V4Document],
        registry_manifest: Mapping[str, Any],
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        self.require_config(cfg)
        batch_id = self._batch_id(year, position, documents)
        start = pd.Timestamp(cfg.get(cfg, "data.topic_registry.fit_cutoff"))
        end = pd.Timestamp(cfg.get(cfg, "data.windows.unseen_end_exclusive"))
        if any(
            not start <= pd.Timestamp(document.ann_date) < end
            or document.slice_year != year
            for document in documents
        ):
            raise V4HeldoutTopicError("held-out batch 时间边界漂移")
        request = {
            "schema_version": "heldout_topic_classification_request.v1",
            "batch_id": batch_id,
            "classification_mode": "frozen_registry_projection_only",
            "config_hash": cfg.config_hash,
            "registry_version": registry_manifest["registry_version"],
            "registry_freeze_hash": registry_manifest[
                "registry_freeze_hash"
            ],
            "heldout_start_inclusive": start.isoformat(),
            "heldout_end_exclusive": end.isoformat(),
            "request_year": year,
            "topic_discovery_allowed": False,
            "training_label_write_allowed": False,
            "topic_axis": [
                dict(item) for item in cfg.get(cfg, "data.topic_registry.axis")
            ],
            "documents": [
                document.public_aggregation_view() for document in documents
            ],
        }
        expected_ids = tuple(document.document_id for document in documents)
        digests = {
            document.document_id: document.digest for document in documents
        }

        def validate(
            inner_cfg: V4ProjectConfig,
            payload: Mapping[str, Any],
        ) -> Mapping[str, Any]:
            return self._validate_response(
                inner_cfg,
                payload,
                batch_id=batch_id,
                registry_version=str(registry_manifest["registry_version"]),
                registry_freeze_hash=str(
                    registry_manifest["registry_freeze_hash"]
                ),
                expected_document_ids=expected_ids,
                digests=digests,
            )

        invocation = self._invoke_with_repair_rounds(
            cfg,
            request,
            system_prompt=self.prompt_path.read_text(encoding="utf-8"),
            expected_schema="heldout_topic_classification.v1",
            ledger_path=self.store.ledger_path(
                cfg, year=year, batch_id=batch_id
            ),
            payload_validator=validate,
        )
        audit = {
            "call_id": batch_id,
            "year": year,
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
        return dict(invocation.payload), audit

    def _validate_response(
        self,
        cfg: V4ProjectConfig,
        payload: Mapping[str, Any],
        *,
        batch_id: str,
        registry_version: str,
        registry_freeze_hash: str | None = None,
        expected_document_ids: Sequence[str],
        digests: Mapping[str, str],
    ) -> dict[str, Any]:
        self.require_config(cfg)
        if not isinstance(payload, Mapping):
            raise V4HeldoutTopicError("held-out Qoder payload 非对象")
        canonical = dict(payload)
        canonical.setdefault(
            "schema_version", "heldout_topic_classification.v1"
        )
        canonical.setdefault("batch_id", batch_id)
        canonical.setdefault("registry_version", registry_version)
        if "classification_mode" in canonical:
            classification_mode = _required_text(
                canonical.pop("classification_mode"),
                "classification_mode",
            )
            if classification_mode != "frozen_registry_projection_only":
                raise V4HeldoutTopicError(
                    "held-out Qoder classification_mode 漂移"
                )
        if "request_year" in canonical:
            try:
                request_year = int(canonical.pop("request_year"))
                expected_year = int(batch_id[1:5])
            except (TypeError, ValueError) as exc:
                raise V4HeldoutTopicError(
                    "held-out Qoder request_year 非法"
                ) from exc
            if request_year != expected_year:
                raise V4HeldoutTopicError(
                    "held-out Qoder request_year 与 batch_id 不一致"
                )
        if "registry_freeze_hash" in canonical:
            returned_freeze_hash = _required_text(
                canonical.pop("registry_freeze_hash"),
                "registry_freeze_hash",
            )
            if (
                registry_freeze_hash is None
                or returned_freeze_hash != registry_freeze_hash
            ):
                raise V4HeldoutTopicError(
                    "held-out Qoder registry_freeze_hash 漂移"
                )
        expected_id_set = set(expected_document_ids)
        direct_document_keys = expected_id_set.intersection(canonical)
        if direct_document_keys:
            if direct_document_keys != expected_id_set:
                raise V4HeldoutTopicError(
                    "held-out Qoder document_id keyed map 覆盖不闭合"
                )
            direct_rows = []
            for document_id in expected_document_ids:
                value = canonical.pop(document_id)
                if not isinstance(value, Mapping):
                    raise V4HeldoutTopicError(
                        "held-out Qoder document_id keyed map 值非对象"
                    )
                row = dict(value)
                if "document_id" in row and row["document_id"] != document_id:
                    raise V4HeldoutTopicError(
                        "held-out Qoder document_id keyed map 内外键冲突"
                    )
                row["document_id"] = document_id
                direct_rows.append(row)
            if "documents" in canonical:
                raise V4HeldoutTopicError(
                    "held-out Qoder 同时返回 documents 与 keyed map"
                )
            canonical["documents"] = direct_rows
        document_aliases = [
            alias
            for alias in (
                "results",
                "responses",
                "outputs",
                "classifications",
                "classification_results",
                "decisions",
            )
            if alias in canonical
        ]
        if "documents" in canonical and document_aliases:
            raise V4HeldoutTopicError(
                "held-out Qoder 同时返回 documents 与其 alias"
            )
        if len(document_aliases) > 1:
            raise V4HeldoutTopicError(
                "held-out Qoder 同时返回多个 documents alias"
            )
        if "documents" not in canonical and document_aliases:
            canonical["documents"] = canonical.pop(document_aliases[0])
        expected_top = {
            "schema_version",
            "batch_id",
            "registry_version",
            "documents",
        }
        if set(canonical) != expected_top:
            raise V4HeldoutTopicError("held-out Qoder 顶层字段漂移")
        if canonical.get("schema_version") != "heldout_topic_classification.v1":
            raise V4HeldoutTopicError("held-out Qoder schema_version 漂移")
        if canonical.get("batch_id") != batch_id:
            raise V4HeldoutTopicError("held-out Qoder batch_id 漂移")
        if canonical.get("registry_version") != registry_version:
            raise V4HeldoutTopicError("held-out Qoder registry_version 漂移")
        rows = canonical.get("documents")
        if not isinstance(rows, list):
            raise V4HeldoutTopicError("held-out Qoder documents 非数组")
        expected_keys = {
            "document_id",
            "value_status",
            "primary_topic_code",
            "secondary_topic_code",
            "confidence",
            "classification_reason",
            "evidence_spans",
        }
        axis = {
            str(item["topic_code"])
            for item in cfg.get(cfg, "data.topic_registry.axis")
        }
        normalized: dict[str, dict[str, Any]] = {}
        for position, row in enumerate(rows):
            if not isinstance(row, Mapping) or set(row) != expected_keys:
                raise V4HeldoutTopicError(
                    f"held-out documents[{position}] 字段漂移"
                )
            document_id = _required_text(row["document_id"], "document_id")
            if document_id in normalized:
                raise V4HeldoutTopicError("held-out Qoder document_id 重复")
            status = _required_text(row["value_status"], "value_status")
            if status not in {
                "RESEARCH_ELIGIBLE",
                "UNKNOWN",
                "DROP_NOISE",
            }:
                raise V4HeldoutTopicError(f"held-out value_status 非法: {status}")
            primary = row["primary_topic_code"]
            secondary = row["secondary_topic_code"]
            if status == "RESEARCH_ELIGIBLE":
                primary = _required_text(primary, "primary_topic_code")
                if primary not in axis:
                    raise V4HeldoutTopicError(
                        f"held-out primary_topic_code 越过冻结轴: {primary}"
                    )
                if secondary is not None:
                    secondary = _required_text(
                        secondary, "secondary_topic_code"
                    )
                    if secondary not in axis or secondary == primary:
                        raise V4HeldoutTopicError(
                            "held-out secondary_topic_code 非法"
                        )
            elif primary is not None or secondary is not None:
                raise V4HeldoutTopicError(
                    "UNKNOWN/DROP_NOISE 不得携带 Topic code"
                )
            try:
                confidence = float(row["confidence"])
            except (TypeError, ValueError) as exc:
                raise V4HeldoutTopicError("held-out confidence 非数字") from exc
            if not 0.0 <= confidence <= 1.0:
                raise V4HeldoutTopicError("held-out confidence 越界")
            reason = _required_text(
                row["classification_reason"], "classification_reason"
            )
            spans = row["evidence_spans"]
            if not isinstance(spans, list) or len(spans) > 3:
                raise V4HeldoutTopicError("held-out evidence_spans 数量非法")
            digest_text = digests.get(document_id, "")
            if not spans and status in {"UNKNOWN", "DROP_NOISE"}:
                first_line = digest_text.splitlines()[0].strip()
                if first_line.startswith("标题："):
                    title = first_line.removeprefix("标题：").strip()
                    if title:
                        spans = [title]
            if not spans:
                raise V4HeldoutTopicError(
                    f"held-out evidence span 全部未命中输入: {document_id}"
                )
            digest = _normalized_span(digest_text)
            normalized_spans = []
            for span in spans:
                text = _required_text(span, "evidence_span")
                if (
                    _normalized_span(text) in digest
                    and text not in normalized_spans
                ):
                    normalized_spans.append(text)
            if not normalized_spans:
                raise V4HeldoutTopicError(
                    f"held-out evidence span 全部未命中输入: {document_id}"
                )
            normalized[document_id] = {
                "document_id": document_id,
                "value_status": status,
                "primary_topic_code": primary,
                "secondary_topic_code": secondary,
                "confidence": confidence,
                "classification_reason": reason,
                "evidence_spans": normalized_spans,
            }
        if set(normalized) != set(expected_document_ids):
            raise V4HeldoutTopicError("held-out Qoder 文档覆盖不闭合")
        return {
            "schema_version": "heldout_topic_classification.v1",
            "batch_id": batch_id,
            "registry_version": registry_version,
            "documents": [
                normalized[document_id] for document_id in expected_document_ids
            ],
        }

    def _record(
        self,
        cfg: V4ProjectConfig,
        *,
        document: V4Document,
        assignment: Mapping[str, Any] | None,
        audit_by_batch: Mapping[str, Mapping[str, Any]],
        registry_manifest: Mapping[str, Any],
        source_slice_hash: str,
    ) -> dict[str, Any]:
        self.require_config(cfg)
        if document.deterministic_status == "RESEARCH_ELIGIBLE":
            if assignment is None:
                raise V4HeldoutTopicError(
                    f"Qoder 文档缺 assignment: {document.document_id}"
                )
            batch_id = str(assignment.get("_batch_id") or "")
            if batch_id not in audit_by_batch:
                raise V4HeldoutTopicError("held-out assignment 缺 batch audit")
            audit = audit_by_batch[batch_id]
            status = str(assignment["value_status"])
            primary = assignment["primary_topic_code"]
            secondary = assignment["secondary_topic_code"]
            confidence = float(assignment["confidence"])
            reason = str(assignment["classification_reason"])
            spans = list(assignment["evidence_spans"])
            route = "qoder_frozen_registry_projection"
        else:
            batch_id = None
            audit = {}
            status = document.deterministic_status
            primary = None
            secondary = None
            confidence = None
            reason = document.deterministic_reason or "deterministic_gate"
            spans = [document.title] if document.title else []
            route = "deterministic_gate"
        return {
            "document_id": document.document_id,
            "ann_date": document.ann_date,
            "biz_date": document.biz_date,
            "heldout_year": document.slice_year,
            "title": document.title,
            "content_hash": document.content_hash,
            "source_content_hash": document.source_content_hash,
            "value_status": status,
            "primary_topic_code": primary,
            "secondary_topic_code": secondary,
            "confidence": confidence,
            "classification_reason": reason,
            "evidence_spans_json": json.dumps(spans, ensure_ascii=False),
            "unknown_reason": reason if status == "UNKNOWN" else None,
            "noise_reason": reason if status == "DROP_NOISE" else None,
            "qoder_route": route,
            "qoder_batch_id": batch_id,
            "qoder_request_hash": audit.get("request_hash"),
            "qoder_response_hash": audit.get("response_hash"),
            "qoder_prompt_hash": audit.get("system_prompt_hash"),
            "config_hash": cfg.config_hash,
            "topic_registry_version": registry_manifest["registry_version"],
            "frozen_document_topic_map_hash": registry_manifest[
                "document_topic_map_hash"
            ],
            "source_slice_hash": source_slice_hash,
        }

    def _write_outputs(
        self,
        cfg: V4ProjectConfig,
        *,
        records: Sequence[Mapping[str, Any]],
        heldout: V4DocumentSlice,
        source_slice_hash: str,
        registry_manifest: Mapping[str, Any],
        invocation_audits: Sequence[Mapping[str, Any]],
        frozen_hashes: Mapping[str, str],
    ) -> dict[str, Any]:
        self.require_config(cfg)
        record_payload = [dict(item) for item in records]
        unknown_payload = [
            item for item in record_payload if item["value_status"] == "UNKNOWN"
        ]
        drop_payload = [
            item
            for item in record_payload
            if item["value_status"] == "DROP_NOISE"
        ]
        map_hash = _hash_text(_canonical_json(record_payload))
        unknown_hash = _hash_text(_canonical_json(unknown_payload))
        drop_hash = _hash_text(_canonical_json(drop_payload))
        frame = pd.DataFrame(record_payload).set_index(
            "document_id", drop=False
        ).sort_index(kind="stable")
        unknown_frame = pd.DataFrame(unknown_payload, columns=frame.columns)
        if not unknown_frame.empty:
            unknown_frame = unknown_frame.set_index("document_id", drop=False)
        drop_frame = pd.DataFrame(drop_payload, columns=frame.columns)
        if not drop_frame.empty:
            drop_frame = drop_frame.set_index("document_id", drop=False)
        map_path = self.store.writer.write_indicator(
            "heldout_document_map", frame
        )
        unknown_path = self.store.writer.write_indicator(
            "heldout_unknown_catalog", unknown_frame
        )
        drop_path = self.store.writer.write_indicator(
            "heldout_drop_noise_catalog", drop_frame
        )
        audits = sorted(
            (dict(item) for item in invocation_audits),
            key=lambda item: item["call_id"],
        )
        audit_path = self.store.root / "heldout_qoder_invocations.json"
        _atomic_json(
            audit_path,
            {
                "schema_version": "v4_heldout_qoder_invocations.v1",
                "config_hash": cfg.config_hash,
                "registry_version": registry_manifest["registry_version"],
                "invocations": audits,
            },
        )
        status_counts = dict(
            sorted(Counter(item["value_status"] for item in record_payload).items())
        )
        topic_counts = dict(
            sorted(
                Counter(
                    str(item["primary_topic_code"])
                    for item in record_payload
                    if item["primary_topic_code"] is not None
                ).items()
            )
        )
        annual_counts: dict[str, dict[str, Any]] = {}
        for year in sorted({int(item["heldout_year"]) for item in record_payload}):
            rows = [
                item for item in record_payload if int(item["heldout_year"]) == year
            ]
            annual_counts[str(year)] = {
                "document_count": len(rows),
                "status_counts": dict(
                    sorted(Counter(item["value_status"] for item in rows).items())
                ),
                "topic_counts": dict(
                    sorted(
                        Counter(
                            str(item["primary_topic_code"])
                            for item in rows
                            if item["primary_topic_code"] is not None
                        ).items()
                    )
                ),
            }
        manifest_core = {
            "schema_version": "v4_heldout_topic_manifest.v1",
            "status": "HELDOUT_TOPIC_CLASSIFICATION_COMPLETE",
            "completed_at": _utc_now(),
            "config_hash": cfg.config_hash,
            "registry_version": registry_manifest["registry_version"],
            "registry_freeze_hash": registry_manifest["registry_freeze_hash"],
            "frozen_document_topic_map_hash": registry_manifest[
                "document_topic_map_hash"
            ],
            "frozen_annual_topic_cluster_ledger_hash": registry_manifest[
                "annual_topic_cluster_ledger_hash"
            ],
            "frozen_artifact_hashes_before_and_after": dict(frozen_hashes),
            "training_artifacts_unchanged": True,
            "topic_discovery_allowed": False,
            "topic_rename_allowed": False,
            "topic_merge_allowed": False,
            "training_label_write_allowed": False,
            "heldout_start_inclusive": heldout.start_inclusive,
            "heldout_end_exclusive": heldout.end_exclusive,
            "min_ann_date": heldout.min_ann_date,
            "max_ann_date": heldout.max_ann_date,
            "source_row_count_through_end": heldout.source_row_count_through_end,
            "source_matrix_hashes": dict(heldout.source_matrix_hashes),
            "source_slice_hash": source_slice_hash,
            "document_count": len(record_payload),
            "status_counts": status_counts,
            "topic_counts": topic_counts,
            "annual_counts": annual_counts,
            "heldout_document_map_hash": map_hash,
            "heldout_unknown_catalog_hash": unknown_hash,
            "heldout_drop_noise_catalog_hash": drop_hash,
            "heldout_document_map_file_sha256": _hash_file(map_path),
            "heldout_unknown_catalog_file_sha256": _hash_file(unknown_path),
            "heldout_drop_noise_catalog_file_sha256": _hash_file(drop_path),
            "qoder_model": cfg.get(cfg, "models.topic_aggregation.model"),
            "qodercli_version": self.runtime.cli_version(cfg),
            "qoder_batch_count": len(audits),
            "qoder_cache_hit_count": sum(bool(item["cache_hit"]) for item in audits),
            "qoder_attempt_count": sum(int(item["attempt_count"]) for item in audits),
            "qoder_invocation_audit_hash": _hash_file(audit_path),
            "heldout_qoder_ledger_tree_hash": _hash_tree(
                self.store.root / "ledgers"
            ),
            "classification_prompt_hash": _hash_file(self.prompt_path),
            "classification_schema_hash": _hash_file(self.schema_path),
            "topic_axis_hash": _hash_text(
                _canonical_json(
                    [
                        dict(item)
                        for item in cfg.get(cfg, "data.topic_registry.axis")
                    ]
                )
            ),
            "output_paths": {
                "document_map": str(map_path),
                "unknown_catalog": str(unknown_path),
                "drop_noise_catalog": str(drop_path),
                "qoder_invocations": str(audit_path),
                "resume": str(self.store.root / "heldout_resume.json"),
            },
        }
        manifest = {
            **manifest_core,
            "manifest_hash": _hash_text(_canonical_json(manifest_core)),
        }
        manifest_path = self.store.root / "heldout_classification_manifest.json"
        _atomic_json(manifest_path, manifest)
        return {**manifest, "manifest_path": str(manifest_path)}

    def _invoke_with_repair_rounds(
        self,
        cfg: V4ProjectConfig,
        request: Mapping[str, Any],
        *,
        system_prompt: str,
        expected_schema: str,
        ledger_path: Path,
        payload_validator: Any,
    ) -> V4QoderInvocation:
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
                if hard_call_limit is not None and attempts_used >= int(
                    hard_call_limit
                ):
                    raise V4HeldoutTopicError(
                        "held-out Qoder repair 达到 harness hard_call_limit"
                    ) from exc
                repair_prompt = (
                    system_prompt
                    + "\n\n前一不可变 ledger segment 已耗尽，但任务无 hard cap。"
                    "保持同一 held-out 输入、冻结八轴和全部强约束，只修复："
                    + self._last_ledger_feedback(active_path)[:1600]
                )
                round_number += 1

    @staticmethod
    def _last_ledger_feedback(path: Path) -> str:
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return "上一 segment 无可解析错误，请输出完整严格 JSON。"
        attempts = payload.get("attempts")
        if not isinstance(attempts, list) or not attempts:
            return "上一 segment 无错误记录，请输出完整严格 JSON。"
        last = attempts[-1]
        if not isinstance(last, Mapping):
            return "上一 segment 错误记录非法，请输出完整严格 JSON。"
        return (
            f"{last.get('error_class') or last.get('status') or 'contract_error'}: "
            f"{last.get('validation_error') or '输出完整严格 JSON'}"
        )

    @staticmethod
    def _repair_attempt_count(base_path: Path) -> int:
        paths = [
            base_path,
            *sorted(
                base_path.parent.glob(
                    f"{base_path.stem}__round_*{base_path.suffix}"
                )
            ),
        ]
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


__all__ = [
    "V4HeldoutTopicClassifier",
    "V4HeldoutTopicError",
    "V4HeldoutTopicStore",
]
