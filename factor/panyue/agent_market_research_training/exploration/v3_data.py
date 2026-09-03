"""v3 三矩阵 PIT 输入、可见证据快照与只读 HiddenTeacher 迁移。"""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections import Counter, defaultdict, deque
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd

from quant_core.matrix import MatrixAdapter
from quant_core.runtime import resolve_cache_dir

from .v3_config import V3ConfigBound, V3ProjectConfig
from .v3_types import (
    V3ContextRecord,
    V3PublicInputView,
    V3TeacherAtom,
    V3TeacherReport,
    V3WindowSpec,
    V3WindowTeacherPack,
)


class V3DataError(RuntimeError):
    """matrix、PIT、缓存等价性或 HiddenTeacher 合同失败。"""


def _jsonable(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {str(key): _jsonable(child) for key, child in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(child) for child in value]
    if isinstance(value, pd.Timestamp):
        return value.isoformat()
    return value


def _canonical_json(value: Any) -> str:
    return json.dumps(
        _jsonable(value),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _hash_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _hash_text(value: str) -> str:
    return _hash_bytes(value.encode("utf-8"))


def _hash_json(value: Any) -> str:
    return _hash_text(_canonical_json(value))


def _hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _document_hash(value: str) -> str:
    return _hash_text(f"document:{value}")


def _nonempty_text(value: Any) -> str:
    if value is None:
        return ""
    try:
        if bool(pd.isna(value)):
            return ""
    except (TypeError, ValueError):
        pass
    return str(value).strip()


def _estimate_tokens(value: str) -> int:
    cjk = sum(
        "\u3400" <= char <= "\u9fff" or "\uf900" <= char <= "\ufaff"
        for char in value
    )
    remainder = "".join(
        " "
        if "\u3400" <= char <= "\u9fff" or "\uf900" <= char <= "\ufaff"
        else char
        for char in value
    )
    words = len(remainder.split())
    punctuation = sum(
        not char.isspace() and not char.isalnum() for char in remainder
    )
    return max(1, int(math.ceil(cjk / 1.5 + words * 1.25 + punctuation / 4)))


def _truncate_to_tokens(value: str, budget: int) -> tuple[str, int, bool]:
    source_tokens = _estimate_tokens(value)
    if source_tokens <= budget:
        return value, source_tokens, False
    if budget <= 16:
        raise V3DataError("单条可见 token 预算过小")
    marker = "\n...[deterministic_head_tail_truncated]...\n"
    low = 1
    high = max(1, len(value) // 2)
    best = ""
    while low <= high:
        keep = (low + high) // 2
        candidate = value[:keep] + marker + value[-keep:]
        tokens = _estimate_tokens(candidate)
        if tokens <= budget:
            best = candidate
            low = keep + 1
        else:
            high = keep - 1
    if not best:
        raise V3DataError("无法在 token 预算内生成 head-tail 文本")
    return best, _estimate_tokens(best), True


@dataclass(frozen=True)
class V3MatrixBundle:
    frames: dict[str, pd.DataFrame]
    source_identity: pd.DataFrame
    dataset_hash: str
    physical_min_ann: str
    physical_max_ann: str


@dataclass(frozen=True)
class V3TeacherAssetMigration:
    reports_by_document_id: dict[str, V3TeacherReport]
    publish_ts_by_document_id: dict[str, pd.Timestamp]
    migration_manifest_hash: str
    v2_equivalence_manifest_hash: str
    source_pointer_hash: str
    source_staging_manifest_hash: str
    source_documents_file_hash: str
    feature_pack_identity_hash: str
    teacher_atom_identity_hash: str
    verified_count: int
    excluded_quality_count: int
    mismatch_count: int
    mismatch_document_hashes: tuple[str, ...]
    mismatch_reason_counts: dict[str, int]
    mismatch_samples: tuple[dict[str, Any], ...]
    source_run_path: str


class V3DataManager(V3ConfigBound):
    """只经 MatrixAdapter 构建 Forward 输入，并机械迁移已发布 teacher。"""

    def __init__(
        self,
        cfg: V3ProjectConfig,
        *,
        adapter: MatrixAdapter | None = None,
    ) -> None:
        super().__init__(cfg)
        self._adapter = adapter if adapter is not None else MatrixAdapter()
        self._bundle: V3MatrixBundle | None = None
        self._teacher: V3TeacherAssetMigration | None = None
        self._teacher_pack_accesses: list[str] = []

    def matrix_bundle(self, cfg: V3ProjectConfig) -> V3MatrixBundle:
        self.require_config(cfg)
        if self._bundle is not None:
            return self._bundle
        inference_year = int(cfg.get(cfg, "data.windows.inference.year"))
        cutoff = f"{inference_year}-12-31 23:59:59"
        frames: dict[str, pd.DataFrame] = {}
        for channel, matrix_name in cfg.get(cfg, "data.matrices").items():
            frame = self._adapter.get_matrix(
                str(matrix_name),
                T=cutoff,
                keep_ann=True,
            )
            frames[str(channel)] = frame.sort_index(kind="stable")
        expected_channels = tuple(
            map(str, cfg.get(cfg, "data.teacher.source_channels"))
        )
        if set(frames) != set(expected_channels):
            raise V3DataError("title/body/reference channel 合同漂移")
        axes = [
            (tuple(frame.index), tuple(map(str, frame.columns)))
            for frame in frames.values()
        ]
        if not axes or any(axis != axes[0] for axis in axes[1:]):
            raise V3DataError("title/body/reference 三矩阵轴不完全同构")
        expected_names = tuple(
            map(str, cfg.get(cfg, "data.matrix_contract.index_names"))
        )
        for channel, frame in frames.items():
            if tuple(map(str, frame.index.names)) != expected_names:
                raise V3DataError(
                    f"{channel} index 应为 {expected_names}，"
                    f"实际 {tuple(frame.index.names)}"
                )
        configured = set(map(str, cfg.get(cfg, "data.matrices").values()))
        forbidden = set(map(str, cfg.get(cfg, "data.forbidden_matrices")))
        if configured & forbidden:
            raise V3DataError("训练矩阵命中 summary 禁用集合")

        migration = cfg.get(cfg, "data.teacher.compatible_v2_assets")
        source_identity = self._adapter.get_matrix(
            str(migration["source_identity_matrix"]),
            T=cutoff,
            keep_ann=True,
        ).sort_index(kind="stable")
        required_source = {"canonical_content_hash", "publish_ts"}
        missing = required_source - set(map(str, source_identity.columns))
        if missing:
            raise V3DataError(f"source identity matrix 缺字段: {sorted(missing)}")

        digest = hashlib.sha256()
        for channel in sorted(frames):
            frame = frames[channel]
            digest.update(channel.encode("utf-8"))
            for index, row in frame.iterrows():
                digest.update(
                    _canonical_json([str(value) for value in index]).encode("utf-8")
                )
                for column in frame.columns:
                    value = _nonempty_text(row[column])
                    digest.update(str(column).encode("utf-8"))
                    digest.update(_hash_text(value).encode("ascii"))
        dataset_hash = digest.hexdigest()
        expected_hash = str(migration["expected_three_matrix_dataset_hash"])
        if dataset_hash != expected_hash:
            raise V3DataError(
                "三矩阵 dataset hash 与 v2 冻结资产不一致: "
                f"expected={expected_hash}, actual={dataset_hash}"
            )
        first = next(iter(frames.values()))
        ann = pd.to_datetime(first.index.get_level_values("ann_date"))
        if len(ann) == 0:
            raise V3DataError("训练矩阵为空")
        self._bundle = V3MatrixBundle(
            frames=frames,
            source_identity=source_identity,
            dataset_hash=dataset_hash,
            physical_min_ann=pd.Timestamp(ann.min()).isoformat(),
            physical_max_ann=pd.Timestamp(ann.max()).isoformat(),
        )
        return self._bundle

    def public_input(
        self,
        cfg: V3ProjectConfig,
        window: V3WindowSpec,
    ) -> V3PublicInputView:
        self.require_config(cfg)
        if window.skipped:
            raise V3DataError(f"{window.window_id} 是 SKIPPED 窗口")
        bundle = self.matrix_bundle(cfg)
        context_start = pd.Timestamp(window.context_start)
        context_end = pd.Timestamp(window.context_end)
        target_start = pd.Timestamp(window.target_start)
        if context_end != target_start:
            raise V3DataError("context_end 必须等于 target_start")
        channel_budget = int(
            cfg.get(cfg, "data.context_compiler.channel_token_budget")
        )
        channels: dict[str, tuple[V3ContextRecord, ...]] = {}
        token_totals: dict[str, int] = {}
        for channel in cfg.get(cfg, "data.teacher.source_channels"):
            channel_name = str(channel)
            candidates = self._context_candidates(
                cfg,
                channel=channel_name,
                frame=bundle.frames[channel_name],
                context_start=context_start,
                context_end=context_end,
            )
            records = self._select_with_budget(
                cfg,
                candidates,
                target_start=target_start,
                budget=channel_budget,
            )
            if any(pd.Timestamp(item.ann_date) >= target_start for item in records):
                raise V3DataError("PublicInputView 出现 ann_date PIT 越界")
            channels[channel_name] = tuple(records)
            token_totals[channel_name] = sum(
                item.estimated_tokens for item in records
            )
            if token_totals[channel_name] > channel_budget:
                raise V3DataError(f"{channel_name} token 预算越界")
        total_budget = int(
            cfg.get(cfg, "data.context_compiler.total_token_budget")
        )
        if sum(token_totals.values()) > total_budget:
            raise V3DataError("PublicInputView 总 token 预算越界")

        coverage_gaps: list[str] = []
        physical_min = pd.Timestamp(bundle.physical_min_ann)
        if context_start < physical_min:
            coverage_gaps.append(
                "matrix_history_missing:"
                f"[{context_start.isoformat()},{physical_min.isoformat()})"
            )
        core = {
            "schema_version": "public_input_view.v3",
            "window": window.to_dict(),
            "channels": {
                key: [record.to_dict() for record in records]
                for key, records in channels.items()
            },
            "channel_estimated_tokens": token_totals,
            "coverage_gaps": coverage_gaps,
            "dataset_hash": bundle.dataset_hash,
        }
        return V3PublicInputView(
            schema_version="public_input_view.v3",
            window=window,
            channels=channels,
            channel_estimated_tokens=token_totals,
            coverage_gaps=tuple(coverage_gaps),
            dataset_hash=bundle.dataset_hash,
            payload_hash=_hash_json(core),
        )

    def evidence_table(
        self,
        cfg: V3ProjectConfig,
        public_input: V3PublicInputView,
    ) -> tuple[dict[str, Any], ...]:
        self.require_config(cfg)
        self._validate_public_input_identity(cfg, public_input)
        full_text_by_identity = self._selected_full_text_lookup(
            cfg,
            public_input=public_input,
            channel="reference",
        )
        rows: list[dict[str, Any]] = []
        for record in public_input.channels.get("reference", ()):
            full_text = full_text_by_identity.get(
                (record.document_id_hash, record.content_hash)
            )
            if full_text is None:
                raise V3DataError(
                    "reference 选中记录无法按 document/content hash 回查"
                )
            try:
                payload = json.loads(full_text)
            except json.JSONDecodeError as exc:
                raise V3DataError(
                    f"reference JSON 非法: {record.content_hash}"
                ) from exc
            values = payload if isinstance(payload, list) else [payload]
            for position, item in enumerate(values):
                if not isinstance(item, Mapping):
                    raise V3DataError("reference evidence item 必须为对象")
                source_text = _nonempty_text(
                    item.get("surface_text")
                    or item.get("standardized_concept")
                    or item.get("value_or_direction")
                )
                source_evidence_id = _nonempty_text(item.get("evidence_id"))
                identity = {
                    "document_id_hash": record.document_id_hash,
                    "topic_code": record.topic_code,
                    "source_evidence_id": source_evidence_id,
                    "position": position,
                    "item": _jsonable(item),
                }
                rows.append(
                    {
                        "evidence_id": _hash_json(identity),
                        "ann_date": record.ann_date,
                        "biz_date": record.biz_date,
                        "document_id_hash": record.document_id_hash,
                        "topic_code": record.topic_code,
                        "entity": _nonempty_text(item.get("entity_scope")),
                        "indicator": _nonempty_text(item.get("indicator")),
                        "value": _nonempty_text(item.get("value_or_direction")),
                        "unit": _nonempty_text(item.get("unit")),
                        "comparison": _nonempty_text(item.get("comparison_basis")),
                        "source_text_hash": _hash_text(source_text),
                    }
                )
        columns = tuple(map(str, cfg.get(cfg, "data.evidence_table.columns")))
        for row in rows:
            if tuple(row) != columns:
                raise V3DataError("evidence table 字段顺序或集合漂移")
        rows.sort(
            key=lambda item: (
                item["ann_date"],
                item["document_id_hash"],
                item["topic_code"],
                item["evidence_id"],
            )
        )
        return tuple(rows)

    def pit_market_snapshot(
        self,
        cfg: V3ProjectConfig,
        public_input: V3PublicInputView,
        evidence_table: Sequence[Mapping[str, Any]],
    ) -> dict[str, Any]:
        self.require_config(cfg)
        self._validate_public_input_identity(cfg, public_input)
        target = pd.Timestamp(public_input.window.target_start)
        visible_dates = [
            pd.Timestamp(record.ann_date)
            for records in public_input.channels.values()
            for record in records
        ]
        if not visible_dates:
            raise V3DataError("PIT snapshot 没有可见历史记录")
        as_of = max(visible_dates)
        if as_of >= target:
            raise V3DataError("PIT snapshot as_of 越界")
        records = []
        for row in evidence_table:
            ann = pd.Timestamp(str(row.get("ann_date") or ""))
            if ann >= target:
                raise V3DataError("PIT snapshot evidence 越界")
            value = _nonempty_text(row.get("value"))
            records.append(
                {
                    **dict(row),
                    "numeric_observations": self._numeric_observations(
                        cfg,
                        value,
                    ),
                }
            )
        core = {
            "schema_version": str(
                cfg.get(cfg, "data.pit_market_snapshot.version")
            ),
            "as_of": as_of.isoformat(),
            "source": str(
                cfg.get(cfg, "data.pit_market_snapshot.baseline_source")
            ),
            "external_matrix_allowlist": list(
                cfg.get(
                    cfg,
                    "data.pit_market_snapshot.external_matrix_allowlist",
                )
            ),
            "records": records,
        }
        return {**core, "payload_hash": _hash_json(core)}

    def teacher_migration(
        self,
        cfg: V3ProjectConfig,
    ) -> V3TeacherAssetMigration:
        self.require_config(cfg)
        if self._teacher is not None:
            return self._teacher
        bundle = self.matrix_bundle(cfg)
        migration = cfg.get(cfg, "data.teacher.compatible_v2_assets")
        if migration["enabled"] is not True:
            raise V3DataError("v3 已冻结为复用经验证 v2 teacher 资产")
        source_cache = migration["source_cache"]
        root = resolve_cache_dir(
            str(source_cache["user"]),
            str(source_cache["module"]),
            str(source_cache["name"]),
        )
        pointer_path = root / str(migration["published_run_pointer"])
        pointer = self._read_json(pointer_path)
        if pointer.get("schema_version") != migration["expected_pointer_schema"]:
            raise V3DataError("published_run schema 漂移")
        self._verify_source_identity_fields(cfg, pointer, label="published_run")
        relative = Path(str(pointer.get("relative_run_path") or ""))
        if relative.is_absolute() or ".." in relative.parts:
            raise V3DataError("teacher published_run 路径越界")
        run_root = (root / relative).resolve()
        try:
            run_root.relative_to(root.resolve())
        except ValueError as exc:
            raise V3DataError("teacher published_run 路径越界") from exc
        documents_path = run_root / str(migration["documents_filename"])
        manifest_path = run_root / str(migration["staging_manifest_filename"])
        if not documents_path.is_file():
            raise V3DataError(f"teacher documents 不存在: {documents_path}")
        manifest = self._read_json(manifest_path)
        if manifest.get("schema_version") != migration["expected_staging_schema"]:
            raise V3DataError("staging manifest schema 漂移")
        self._verify_source_identity_fields(cfg, manifest, label="staging_manifest")
        if manifest.get("source_document_count") != migration["expected_document_count"]:
            raise V3DataError("staging manifest 文档数漂移")
        if manifest.get("complete_record_count") != migration["expected_document_count"]:
            raise V3DataError("staging manifest complete 数漂移")
        if manifest.get("incomplete_record_count") != 0:
            raise V3DataError("staging manifest 存在未完成记录")

        wanted_columns = [
            "document_id",
            "publish_ts",
            "clean_body",
            "title",
            "reference_text",
            "feature_pack_json",
            "source_content_hash",
            "source_record_hash",
            "quality_status",
            "primary_topic_code",
            "secondary_topic_code",
            "status",
            "schema_version",
            "corpus_config_hash",
            "pipeline_contract_hash",
            "topic_registry_version",
        ]
        documents = pd.read_parquet(documents_path, columns=wanted_columns)
        expected_count = int(migration["expected_document_count"])
        if len(documents) != expected_count:
            raise V3DataError(
                f"teacher 记录数应为 {expected_count}，实际 {len(documents)}"
            )

        reports: dict[str, V3TeacherReport] = {}
        publish: dict[str, pd.Timestamp] = {}
        excluded_quality_count = 0
        mismatch: list[str] = []
        mismatch_reasons: Counter[str] = Counter()
        mismatch_samples: list[dict[str, Any]] = []
        audit_rows: list[dict[str, Any]] = []
        feature_identities: list[dict[str, Any]] = []
        atom_identities: list[dict[str, Any]] = []
        source_lookup = self._source_identity_lookup(bundle.source_identity)
        eligible_quality = set(map(str, migration["eligible_quality_status"]))
        excluded_quality = set(map(str, migration["excluded_quality_status"]))
        sample_limit = int(migration["mismatch_sample_limit"])
        target_schema = str(migration["target_feature_pack_envelope_schema"])

        for row in documents.to_dict("records"):
            document_id = str(row.get("document_id") or "")
            document_hash = _document_hash(document_id)
            reasons: list[str] = []
            if not document_id:
                reasons.append("missing_document_id")
            topics = tuple(
                sorted(
                    {
                        value
                        for value in (
                            _nonempty_text(row.get("primary_topic_code")),
                            _nonempty_text(row.get("secondary_topic_code")),
                        )
                        if value
                    }
                )
            )
            if not topics:
                reasons.append("missing_topic_code")
            expected_by_channel = {
                "title": _nonempty_text(row.get("title")),
                "body": _nonempty_text(row.get("clean_body")),
                "reference": _nonempty_text(row.get("reference_text")),
            }
            for channel, expected_value in expected_by_channel.items():
                actual = self._document_topic_values(
                    bundle.frames[channel],
                    document_id,
                )
                expected = (
                    {topic: expected_value for topic in topics}
                    if expected_value
                    else {}
                )
                if actual != expected:
                    reasons.append(f"{channel}_matrix_mismatch")
            source = source_lookup.get(document_id)
            if source is None:
                reasons.append("source_identity_missing")
            else:
                if _nonempty_text(source["canonical_content_hash"]) != str(
                    row.get("source_content_hash") or ""
                ):
                    reasons.append("source_content_hash_mismatch")
                if pd.Timestamp(source["publish_ts"]) != pd.Timestamp(
                    row["publish_ts"]
                ):
                    reasons.append("publish_ts_mismatch")
            if row.get("status") != "complete":
                reasons.append("staging_status_not_complete")
            if row.get("schema_version") != migration["expected_staging_schema"]:
                reasons.append("staging_row_schema_mismatch")
            for field, expected in (
                ("corpus_config_hash", migration["expected_corpus_config_hash"]),
                (
                    "pipeline_contract_hash",
                    migration["expected_pipeline_contract_hash"],
                ),
                (
                    "topic_registry_version",
                    migration["expected_topic_registry_version"],
                ),
            ):
                if row.get(field) != expected:
                    reasons.append(f"{field}_mismatch")

            quality = str(row.get("quality_status") or "")
            if quality in excluded_quality:
                if reasons:
                    self._record_mismatch(
                        document_hash,
                        reasons,
                        mismatch,
                        mismatch_reasons,
                        mismatch_samples,
                        sample_limit,
                    )
                    audit_rows.append(
                        {
                            "document_id_hash": document_hash,
                            "status": migration["mismatch_action"],
                            "quality_status": quality,
                            "reasons": sorted(set(reasons)),
                        }
                    )
                else:
                    excluded_quality_count += 1
                    audit_rows.append(
                        {
                            "document_id_hash": document_hash,
                            "status": "EXCLUDED_QUALITY",
                            "quality_status": quality,
                        }
                    )
                continue
            if quality not in eligible_quality:
                reasons.append("unknown_quality_status")
            try:
                source_feature_pack = json.loads(str(row["feature_pack_json"]))
            except (json.JSONDecodeError, TypeError):
                source_feature_pack = {}
                reasons.append("feature_pack_json_invalid")
            source_schema = str(
                migration["accepted_source_feature_pack_schema"]
            )
            if source_feature_pack.get("schema_version") != source_schema:
                reasons.append("source_schema_mismatch")
            canonical_source = {
                "schema_version": source_feature_pack.get("schema_version"),
                "document_id": source_feature_pack.get("document_id"),
                "sections": source_feature_pack.get("sections"),
            }
            source_payload_hash = _hash_json(canonical_source)
            if source_payload_hash != str(
                source_feature_pack.get("payload_hash") or ""
            ):
                reasons.append("payload_hash_mismatch")
            if source_feature_pack.get("document_id") != document_id:
                reasons.append("feature_document_id_mismatch")
            sections = source_feature_pack.get("sections")
            if not isinstance(sections, Mapping):
                reasons.append("feature_sections_invalid")
                sections = {}

            if reasons:
                self._record_mismatch(
                    document_hash,
                    reasons,
                    mismatch,
                    mismatch_reasons,
                    mismatch_samples,
                    sample_limit,
                )
                audit_rows.append(
                    {
                        "document_id_hash": document_hash,
                        "status": migration["mismatch_action"],
                        "reasons": sorted(set(reasons)),
                    }
                )
                continue

            envelope_core = {
                "schema_version": target_schema,
                "source_schema_version": source_schema,
                "source_payload_hash": source_payload_hash,
                "document_id_hash": document_hash,
                "sections": _jsonable(sections),
            }
            envelope_hash = _hash_json(envelope_core)
            feature_pack = {**envelope_core, "payload_hash": envelope_hash}
            atoms = self._feature_atoms(
                cfg,
                document_hash=document_hash,
                topic_codes=topics,
                sections=sections,
            )
            if not atoms:
                raise V3DataError(f"teacher {document_hash} 没有可用语义原子")
            report_text = _nonempty_text(row.get("clean_body"))
            if not report_text:
                raise V3DataError(f"teacher {document_hash} 正文为空")
            report = V3TeacherReport(
                document_id_hash=document_hash,
                publish_ts=pd.Timestamp(row["publish_ts"]).isoformat(),
                topic_codes=topics,
                source_schema=target_schema,
                source_payload_hash=envelope_hash,
                source_record_hash=str(row["source_record_hash"]),
                report_text=report_text,
                feature_pack=feature_pack,
                atoms=atoms,
            )
            reports[document_id] = report
            publish[document_id] = pd.Timestamp(row["publish_ts"])
            feature_identities.append(
                {
                    "document_id_hash": document_hash,
                    "source_payload_hash": source_payload_hash,
                    "envelope_payload_hash": envelope_hash,
                }
            )
            atom_identities.extend(
                {
                    "atom_id": atom.atom_id,
                    "document_id_hash": atom.document_id_hash,
                    "topic_codes": list(atom.topic_codes),
                    "section": atom.section,
                    "atom_type": atom.atom_type,
                    "text_hash": _hash_text(atom.text),
                    "concept_hash": _hash_text(atom.standardized_concept),
                }
                for atom in atoms
            )
            audit_rows.append(
                {
                    "document_id_hash": document_hash,
                    "status": "VERIFIED_MIGRATED",
                    "source_payload_hash": source_payload_hash,
                    "source_record_hash": str(row["source_record_hash"]),
                }
            )

        v2_equivalence_hash = _hash_json(
            {
                "protocol": migration["v2_teacher_migration_protocol"],
                "atom_projection": _jsonable(
                    cfg.get(cfg, "data.teacher.atom_projection")
                ),
                "source_run": str(relative),
                "source_pointer": pointer,
                "rows": sorted(
                    audit_rows,
                    key=lambda item: item["document_id_hash"],
                ),
            }
        )
        expected_v2_hash = str(
            migration["expected_v2_teacher_migration_manifest_hash"]
        )
        if v2_equivalence_hash != expected_v2_hash:
            raise V3DataError(
                "teacher/atom 与 v2 冻结迁移不等价: "
                f"expected={expected_v2_hash}, actual={v2_equivalence_hash}"
            )
        source_pointer_hash = _hash_json(pointer)
        source_manifest_hash = _hash_json(manifest)
        documents_file_hash = _hash_file(documents_path)
        feature_identity_hash = _hash_json(
            sorted(feature_identities, key=lambda item: item["document_id_hash"])
        )
        atom_identity_hash = _hash_json(
            sorted(atom_identities, key=lambda item: item["atom_id"])
        )
        migration_core = {
            "schema_version": "v3_teacher_asset_migration.v1",
            "protocol": migration["protocol_version"],
            "dataset_hash": bundle.dataset_hash,
            "source_run": str(relative),
            "source_pointer_hash": source_pointer_hash,
            "source_staging_manifest_hash": source_manifest_hash,
            "source_documents_file_hash": documents_file_hash,
            "v2_equivalence_manifest_hash": v2_equivalence_hash,
            "feature_pack_identity_hash": feature_identity_hash,
            "teacher_atom_identity_hash": atom_identity_hash,
            "verified_count": len(reports),
            "excluded_quality_count": excluded_quality_count,
            "mismatch_document_hashes": sorted(mismatch),
        }
        self._teacher = V3TeacherAssetMigration(
            reports_by_document_id=reports,
            publish_ts_by_document_id=publish,
            migration_manifest_hash=_hash_json(migration_core),
            v2_equivalence_manifest_hash=v2_equivalence_hash,
            source_pointer_hash=source_pointer_hash,
            source_staging_manifest_hash=source_manifest_hash,
            source_documents_file_hash=documents_file_hash,
            feature_pack_identity_hash=feature_identity_hash,
            teacher_atom_identity_hash=atom_identity_hash,
            verified_count=len(reports),
            excluded_quality_count=excluded_quality_count,
            mismatch_count=len(mismatch),
            mismatch_document_hashes=tuple(sorted(mismatch)),
            mismatch_reason_counts=dict(sorted(mismatch_reasons.items())),
            mismatch_samples=tuple(mismatch_samples),
            source_run_path=str(relative),
        )
        if len(reports) != int(migration["expected_eligible_document_count"]):
            raise V3DataError("teacher eligible 数量漂移")
        if excluded_quality_count != int(
            migration["expected_excluded_document_count"]
        ):
            raise V3DataError("teacher excluded 数量漂移")
        if mismatch:
            raise V3DataError(
                f"teacher 迁移存在 {len(mismatch)} 篇不等价记录: "
                f"{mismatch_samples[:3]}"
            )
        return self._teacher

    def teacher_pack(
        self,
        cfg: V3ProjectConfig,
        window: V3WindowSpec,
    ) -> V3WindowTeacherPack:
        self.require_config(cfg)
        if window.skipped:
            raise V3DataError("SKIPPED 窗口不得构建 teacher")
        migration = self.teacher_migration(cfg)
        start = pd.Timestamp(window.target_start)
        end = pd.Timestamp(window.target_end)
        reports = tuple(
            migration.reports_by_document_id[document_id]
            for document_id, publish_ts in sorted(
                migration.publish_ts_by_document_id.items(),
                key=lambda item: (item[1], item[0]),
            )
            if start <= publish_ts < end
            and document_id in migration.reports_by_document_id
        )
        if not reports:
            raise V3DataError(f"{window.window_id} target month 无 teacher 报告")
        core = {
            "schema_version": str(cfg.get(cfg, "data.teacher.schema_version")),
            "window_id": window.window_id,
            "reports": [
                {
                    "document_id_hash": report.document_id_hash,
                    "publish_ts": report.publish_ts,
                    "topic_codes": list(report.topic_codes),
                    "source_schema": report.source_schema,
                    "source_payload_hash": report.source_payload_hash,
                    "source_record_hash": report.source_record_hash,
                    "report_text_hash": _hash_text(report.report_text),
                    "atom_ids": [atom.atom_id for atom in report.atoms],
                }
                for report in reports
            ],
            "source_manifest_hash": migration.migration_manifest_hash,
        }
        self._teacher_pack_accesses.append(window.window_id)
        return V3WindowTeacherPack(
            schema_version=str(cfg.get(cfg, "data.teacher.schema_version")),
            window_id=window.window_id,
            reports=reports,
            source_manifest_hash=migration.migration_manifest_hash,
            payload_hash=_hash_json(core),
        )

    def teacher_pack_accesses(
        self,
        cfg: V3ProjectConfig,
    ) -> tuple[str, ...]:
        self.require_config(cfg)
        return tuple(self._teacher_pack_accesses)

    def readiness(self, cfg: V3ProjectConfig) -> dict[str, Any]:
        self.require_config(cfg)
        from .v3_windows import V3WindowPlanner

        bundle = self.matrix_bundle(cfg)
        migration = self.teacher_migration(cfg)
        planner = V3WindowPlanner(cfg)
        rows: list[dict[str, Any]] = []
        errors: list[str] = []
        for window in planner.all_windows(cfg):
            if window.skipped:
                rows.append(
                    {
                        "window_id": window.window_id,
                        "status": "SKIPPED",
                        "reason": window.skip_reason,
                        "model_calls": 0,
                    }
                )
                continue
            public = self.public_input(cfg, window)
            evidence = self.evidence_table(cfg, public)
            snapshot = self.pit_market_snapshot(cfg, public, evidence)
            try:
                target = self.teacher_pack(cfg, window)
                target_count = len(target.reports)
            except V3DataError as exc:
                target_count = 0
                errors.append(str(exc))
            rows.append(
                {
                    "window_id": window.window_id,
                    "status": "READY" if target_count else "FAIL",
                    "input_records": {
                        key: len(value) for key, value in public.channels.items()
                    },
                    "input_tokens": public.channel_estimated_tokens,
                    "coverage_gaps": list(public.coverage_gaps),
                    "evidence_rows": len(evidence),
                    "snapshot_hash": snapshot["payload_hash"],
                    "target_reports": target_count,
                }
            )
        return {
            "schema_version": "v3_data_readiness.v1",
            "status": "PASS" if not errors else "FAIL",
            "config_hash": cfg.config_hash,
            "dataset_hash": bundle.dataset_hash,
            "matrix_shapes": {
                key: list(value.shape) for key, value in bundle.frames.items()
            },
            "matrix_columns": list(
                map(str, next(iter(bundle.frames.values())).columns)
            ),
            "physical_min_ann": bundle.physical_min_ann,
            "physical_max_ann": bundle.physical_max_ann,
            "teacher_migration": {
                "verified_count": migration.verified_count,
                "excluded_quality_count": migration.excluded_quality_count,
                "mismatch_count": migration.mismatch_count,
                "migration_manifest_hash": migration.migration_manifest_hash,
                "v2_equivalence_manifest_hash": (
                    migration.v2_equivalence_manifest_hash
                ),
                "feature_pack_identity_hash": (
                    migration.feature_pack_identity_hash
                ),
                "teacher_atom_identity_hash": (
                    migration.teacher_atom_identity_hash
                ),
                "source_run_path": migration.source_run_path,
            },
            "windows": rows,
            "errors": errors,
        }

    def _context_candidates(
        self,
        cfg: V3ProjectConfig,
        *,
        channel: str,
        frame: pd.DataFrame,
        context_start: pd.Timestamp,
        context_end: pd.Timestamp,
    ) -> list[dict[str, Any]]:
        self.require_config(cfg)
        ann = pd.to_datetime(frame.index.get_level_values("ann_date"))
        visible = frame.loc[(ann >= context_start) & (ann < context_end)]
        dedup: dict[tuple[str, str], dict[str, Any]] = {}
        for index, row in visible.iterrows():
            ann_date = pd.Timestamp(index[0])
            biz_date = pd.Timestamp(index[1])
            document_id = str(index[2])
            by_content: dict[str, list[str]] = defaultdict(list)
            content_by_hash: dict[str, str] = {}
            for topic_code in frame.columns:
                text = _nonempty_text(row[topic_code])
                if not text:
                    continue
                content_hash = _hash_text(text)
                by_content[content_hash].append(str(topic_code))
                content_by_hash[content_hash] = text
            for content_hash, topic_codes in by_content.items():
                key = (document_id, content_hash)
                candidate = {
                    "channel": channel,
                    "ann_date": ann_date,
                    "biz_date": biz_date,
                    "document_id_hash": _document_hash(document_id),
                    "topic_code": "|".join(sorted(set(topic_codes))),
                    "content_hash": content_hash,
                    "text": content_by_hash[content_hash],
                    "source_estimated_tokens": _estimate_tokens(
                        content_by_hash[content_hash]
                    ),
                }
                previous = dedup.get(key)
                if previous is None or (
                    candidate["ann_date"],
                    candidate["content_hash"],
                ) > (previous["ann_date"], previous["content_hash"]):
                    dedup[key] = candidate
        return list(dedup.values())

    def _select_with_budget(
        self,
        cfg: V3ProjectConfig,
        candidates: list[dict[str, Any]],
        *,
        target_start: pd.Timestamp,
        budget: int,
    ) -> list[V3ContextRecord]:
        self.require_config(cfg)
        bands = len(cfg.get(cfg, "data.context_compiler.recency_month_bands"))
        groups: dict[tuple[int, str], deque[dict[str, Any]]] = {}
        for candidate in candidates:
            ann = pd.Timestamp(candidate["ann_date"])
            month_distance = (
                (target_start.year - ann.year) * 12
                + target_start.month
                - ann.month
            )
            band = min(max(month_distance - 1, 0), bands - 1)
            key = (band, str(candidate["topic_code"]))
            groups.setdefault(key, deque()).append(candidate)
        for key, values in list(groups.items()):
            groups[key] = deque(
                sorted(
                    values,
                    key=lambda item: (
                        -pd.Timestamp(item["ann_date"]).value,
                        item["content_hash"],
                    ),
                )
            )
        ordered_keys = sorted(groups)
        selected: list[V3ContextRecord] = []
        remaining = budget
        minimum_record_budget = 16
        while remaining > minimum_record_budget and any(
            groups[key] for key in ordered_keys
        ):
            progressed = False
            for key in ordered_keys:
                if not groups[key] or remaining <= minimum_record_budget:
                    continue
                candidate = groups[key].popleft()
                visible_text, visible_tokens, truncated = _truncate_to_tokens(
                    str(candidate["text"]),
                    remaining,
                )
                selected.append(
                    V3ContextRecord(
                        channel=str(candidate["channel"]),
                        ann_date=pd.Timestamp(
                            candidate["ann_date"]
                        ).isoformat(),
                        biz_date=pd.Timestamp(
                            candidate["biz_date"]
                        ).isoformat(),
                        document_id_hash=str(candidate["document_id_hash"]),
                        topic_code=str(candidate["topic_code"]),
                        content_hash=str(candidate["content_hash"]),
                        text=visible_text,
                        estimated_tokens=visible_tokens,
                        source_estimated_tokens=int(
                            candidate["source_estimated_tokens"]
                        ),
                        truncated=truncated,
                    )
                )
                remaining -= visible_tokens
                progressed = True
            if not progressed:
                break
        return selected

    def _feature_atoms(
        self,
        cfg: V3ProjectConfig,
        *,
        document_hash: str,
        topic_codes: tuple[str, ...],
        sections: Mapping[str, Any],
    ) -> tuple[V3TeacherAtom, ...]:
        self.require_config(cfg)
        atoms: list[V3TeacherAtom] = []
        projection = cfg.get(cfg, "data.teacher.atom_projection")
        included = set(map(str, projection["include_fields"]))
        excluded = set(map(str, projection["excluded_audit_fields"]))

        def sanitize(value: Any) -> Any:
            if isinstance(value, Mapping):
                return {
                    str(key): sanitize(child)
                    for key, child in value.items()
                    if str(key) not in excluded
                }
            if isinstance(value, (list, tuple)):
                return [sanitize(child) for child in value]
            return value

        def concept(value: Any, text: str) -> str:
            if not isinstance(value, Mapping):
                return text
            return _nonempty_text(
                value.get("standardized_concept")
                or value.get("claim")
                or value.get("dominant_force")
                or value.get("current_dominant_view")
                or value.get("surface_text")
                or value.get("relation")
                or text
            )

        def emit(
            field_name: str,
            value: Any,
            path: tuple[str, ...],
            section: str,
        ) -> None:
            values = value if isinstance(value, list) else [value]
            for index, child in enumerate(values):
                cleaned = sanitize(child)
                text = (
                    _canonical_json(cleaned)
                    if isinstance(cleaned, (Mapping, list, tuple))
                    else _nonempty_text(cleaned)
                )
                if not text or text.casefold() in {
                    "null",
                    "unknown",
                    "unresolved",
                    "[]",
                    "{}",
                }:
                    continue
                atom_id = _hash_json(
                    [document_hash, list(path), field_name, index, cleaned]
                )[:24]
                atoms.append(
                    V3TeacherAtom(
                        atom_id=atom_id,
                        document_id_hash=document_hash,
                        topic_codes=topic_codes,
                        section=section,
                        atom_type=field_name,
                        text=text,
                        standardized_concept=concept(cleaned, text),
                    )
                )

        def visit(value: Any, path: tuple[str, ...], section: str) -> None:
            if isinstance(value, Mapping):
                for key, child in value.items():
                    name = str(key)
                    if name in excluded:
                        continue
                    if name in included:
                        emit(name, child, (*path, name), section)
                    else:
                        visit(child, (*path, name), section)
            elif isinstance(value, (list, tuple)):
                for index, child in enumerate(value):
                    visit(child, (*path, str(index)), section)

        for section, payload in sections.items():
            visit(payload, (str(section),), str(section))
        unique = {atom.atom_id: atom for atom in atoms}
        return tuple(unique[key] for key in sorted(unique))

    def _selected_full_text_lookup(
        self,
        cfg: V3ProjectConfig,
        *,
        public_input: V3PublicInputView,
        channel: str,
    ) -> dict[tuple[str, str], str]:
        self.require_config(cfg)
        selected = {
            (record.document_id_hash, record.content_hash)
            for record in public_input.channels.get(channel, ())
        }
        if not selected:
            return {}
        frame = self.matrix_bundle(cfg).frames[channel]
        start = pd.Timestamp(public_input.window.context_start)
        end = pd.Timestamp(public_input.window.context_end)
        ann = pd.to_datetime(frame.index.get_level_values("ann_date"))
        visible = frame.loc[(ann >= start) & (ann < end)]
        output: dict[tuple[str, str], str] = {}
        for index, row in visible.iterrows():
            document_hash = _document_hash(str(index[2]))
            for raw in row.tolist():
                text = _nonempty_text(raw)
                if not text:
                    continue
                key = (document_hash, _hash_text(text))
                if key not in selected:
                    continue
                previous = output.get(key)
                if previous is not None and previous != text:
                    raise V3DataError("selected content hash 出现碰撞")
                output[key] = text
        missing = selected - set(output)
        if missing:
            raise V3DataError(
                f"{channel} 有 {len(missing)} 条选中记录无法回查完整 cell"
            )
        return output

    def _source_identity_lookup(
        self,
        frame: pd.DataFrame,
    ) -> dict[str, dict[str, Any]]:
        values: dict[str, dict[str, Any]] = {}
        for index, row in frame.iterrows():
            document_id = str(index[2])
            candidate = {
                "canonical_content_hash": row["canonical_content_hash"],
                "publish_ts": row["publish_ts"],
            }
            previous = values.get(document_id)
            if previous is not None and previous != candidate:
                raise V3DataError(f"source identity 重复冲突: {document_id}")
            values[document_id] = candidate
        return values

    def _document_topic_values(
        self,
        frame: pd.DataFrame,
        document_id: str,
    ) -> dict[str, str]:
        ids = frame.index.get_level_values("document_id").astype(str)
        positions = [index for index, value in enumerate(ids) if value == document_id]
        output: dict[str, str] = {}
        for position in positions:
            row = frame.iloc[position]
            for topic, raw in row.items():
                text = _nonempty_text(raw)
                if not text:
                    continue
                prior = output.get(str(topic))
                if prior is not None and prior != text:
                    raise V3DataError(
                        f"document/topic 多版本冲突: {document_id}/{topic}"
                    )
                output[str(topic)] = text
        return output

    def _verify_source_identity_fields(
        self,
        cfg: V3ProjectConfig,
        value: Mapping[str, Any],
        *,
        label: str,
    ) -> None:
        self.require_config(cfg)
        migration = cfg.get(cfg, "data.teacher.compatible_v2_assets")
        for field, expected in (
            ("source_matrix_hash", migration["expected_source_matrix_hash"]),
            ("corpus_config_hash", migration["expected_corpus_config_hash"]),
            (
                "pipeline_contract_hash",
                migration["expected_pipeline_contract_hash"],
            ),
            (
                "topic_registry_version",
                migration["expected_topic_registry_version"],
            ),
        ):
            if value.get(field) != expected:
                raise V3DataError(f"{label}.{field} 漂移")

    def _record_mismatch(
        self,
        document_hash: str,
        reasons: Sequence[str],
        mismatch: list[str],
        counters: Counter[str],
        samples: list[dict[str, Any]],
        sample_limit: int,
    ) -> None:
        mismatch.append(document_hash)
        unique = sorted(set(map(str, reasons)))
        counters.update(unique)
        if len(samples) < sample_limit:
            samples.append(
                {"document_id_hash": document_hash, "reasons": unique}
            )

    def _validate_public_input_identity(
        self,
        cfg: V3ProjectConfig,
        public_input: V3PublicInputView,
    ) -> None:
        self.require_config(cfg)
        if public_input.schema_version != "public_input_view.v3":
            raise V3DataError("PublicInputView schema 漂移")
        bundle = self.matrix_bundle(cfg)
        if public_input.dataset_hash != bundle.dataset_hash:
            raise V3DataError("PublicInputView dataset hash 漂移")
        target = pd.Timestamp(public_input.window.target_start)
        for records in public_input.channels.values():
            if any(pd.Timestamp(record.ann_date) >= target for record in records):
                raise V3DataError("PublicInputView PIT 越界")

    def _numeric_observations(
        self,
        cfg: V3ProjectConfig,
        text: str,
    ) -> list[dict[str, Any]]:
        self.require_config(cfg)
        if cfg.get(
            cfg,
            "data.pit_market_snapshot.numeric_evidence_parser",
        ) != "deterministic_financial_value_parser.v1":
            raise V3DataError("numeric evidence parser 合同漂移")
        pattern = re.compile(
            r"(?<![A-Za-z0-9])([+-]?\d+(?:\.\d+)?)\s*"
            r"(个百分点|万亿元|亿元|万元|基点|bps|bp|%|％|万亿|亿|万|元)?",
            flags=re.IGNORECASE,
        )
        scales = {
            "%": 0.01,
            "％": 0.01,
            "个百分点": 0.01,
            "基点": 0.0001,
            "bp": 0.0001,
            "bps": 0.0001,
            "万": 1e4,
            "万元": 1e4,
            "亿": 1e8,
            "亿元": 1e8,
            "万亿": 1e12,
            "万亿元": 1e12,
            "元": 1.0,
            "": 1.0,
        }
        rows = []
        for match in pattern.finditer(text):
            raw_value = match.group(1)
            unit = (match.group(2) or "").casefold()
            value = float(raw_value)
            rows.append(
                {
                    "raw": match.group(0),
                    "value": value,
                    "unit": unit,
                    "normalized_value": value * scales[unit],
                }
            )
        return rows

    def _read_json(self, path: Path) -> dict[str, Any]:
        if not path.is_file():
            raise V3DataError(f"JSON 不存在: {path}")
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise V3DataError(f"JSON 非法: {path}") from exc
        if not isinstance(value, dict):
            raise V3DataError(f"JSON 顶层不是对象: {path}")
        return value
