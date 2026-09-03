"""三矩阵PIT编译、WindowTeacherPack迁移与数据readiness。"""

from __future__ import annotations

import hashlib
import json
import math
from collections import Counter, defaultdict, deque
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd

from quant_core.matrix import MatrixAdapter
from quant_core.runtime import resolve_cache_dir

from .v2_config import V2ConfigBound, V2ProjectConfig
from .v2_types import (
    V2ContextRecord,
    V2PublicInputView,
    V2TeacherAtom,
    V2TeacherReport,
    V2WindowSpec,
    V2WindowTeacherPack,
)


class V2DataError(RuntimeError):
    """matrix、PIT、三轴同构或teacher迁移失败。"""


def _canonical_json(value: Any) -> str:
    def jsonable(item: Any) -> Any:
        if isinstance(item, Mapping):
            return {str(key): jsonable(child) for key, child in item.items()}
        if isinstance(item, (list, tuple)):
            return [jsonable(child) for child in item]
        return item

    return json.dumps(
        jsonable(value),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _hash_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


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
    cjk = len(
        [
            char
            for char in value
            if "\u3400" <= char <= "\u9fff"
            or "\uf900" <= char <= "\ufaff"
        ]
    )
    non_cjk = remainders = "".join(
        " " if (
            "\u3400" <= char <= "\u9fff"
            or "\uf900" <= char <= "\ufaff"
        ) else char
        for char in value
    )
    words = len(non_cjk.split())
    punctuation = sum(
        1
        for char in remainders
        if not char.isspace() and not char.isalnum()
    )
    return max(1, int(math.ceil(cjk / 1.5 + words * 1.25 + punctuation / 4)))


def _truncate_to_tokens(value: str, budget: int) -> tuple[str, int, bool]:
    source_tokens = _estimate_tokens(value)
    if source_tokens <= budget:
        return value, source_tokens, False
    if budget <= 16:
        raise V2DataError("单条可见token预算过小")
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
        raise V2DataError("无法在token预算内生成head-tail文本")
    return best, _estimate_tokens(best), True


@dataclass(frozen=True)
class V2MatrixBundle:
    frames: dict[str, pd.DataFrame]
    source_identity: pd.DataFrame
    dataset_hash: str
    physical_min_ann: str
    physical_max_ann: str


@dataclass(frozen=True)
class V2TeacherMigration:
    reports_by_document_id: dict[str, V2TeacherReport]
    publish_ts_by_document_id: dict[str, pd.Timestamp]
    migration_manifest_hash: str
    verified_count: int
    excluded_quality_count: int
    mismatch_count: int
    mismatch_document_hashes: tuple[str, ...]
    mismatch_reason_counts: dict[str, int]
    mismatch_samples: tuple[dict[str, Any], ...]
    source_run_path: str


class V2DataManager(V2ConfigBound):
    """MatrixAdapter唯一入口；teacher只从已验证staging标签缓存迁移。"""

    def __init__(
        self,
        cfg: V2ProjectConfig,
        *,
        adapter: MatrixAdapter | None = None,
    ) -> None:
        super().__init__(cfg)
        self._adapter = adapter if adapter is not None else MatrixAdapter()
        self._bundle: V2MatrixBundle | None = None
        self._teacher: V2TeacherMigration | None = None

    def matrix_bundle(self, cfg: V2ProjectConfig) -> V2MatrixBundle:
        self.require_config(cfg)
        if self._bundle is not None:
            return self._bundle
        cutoff = f"{int(cfg.get('data.windows.inference.year'))}-12-31 23:59:59"
        frames: dict[str, pd.DataFrame] = {}
        for channel, matrix_name in cfg.get("data.matrices").items():
            frame = self._adapter.get_matrix(
                str(matrix_name),
                T=cutoff,
                keep_ann=True,
            )
            frames[str(channel)] = frame.sort_index(kind="stable")
        axes = [
            (tuple(frame.index), tuple(map(str, frame.columns)))
            for frame in frames.values()
        ]
        if not axes or any(axis != axes[0] for axis in axes[1:]):
            raise V2DataError("title/body/reference三矩阵轴不完全同构")
        expected_names = tuple(map(str, cfg.get("data.matrix_contract.index_names")))
        for channel, frame in frames.items():
            if tuple(map(str, frame.index.names)) != expected_names:
                raise V2DataError(
                    f"{channel} index应为{expected_names}，实际{frame.index.names}"
                )
        forbidden = set(map(str, cfg.get("data.forbidden_matrices")))
        if forbidden & set(map(str, cfg.get("data.matrices").values())):
            raise V2DataError("训练矩阵列表命中summary禁用集合")
        migration_cfg = cfg.get(
            "data.teacher.compatible_feature_pack_migration"
        )
        source_identity = self._adapter.get_matrix(
            str(migration_cfg["source_identity_matrix"]),
            T=cutoff,
            keep_ann=True,
        ).sort_index(kind="stable")
        required_source = {"canonical_content_hash", "publish_ts"}
        missing_source = required_source - set(map(str, source_identity.columns))
        if missing_source:
            raise V2DataError(f"source identity matrix缺字段: {sorted(missing_source)}")
        digest = hashlib.sha256()
        for channel in sorted(frames):
            frame = frames[channel]
            digest.update(channel.encode("utf-8"))
            for index, row in frame.iterrows():
                digest.update(_canonical_json([str(value) for value in index]).encode("utf-8"))
                for column in frame.columns:
                    value = _nonempty_text(row[column])
                    digest.update(str(column).encode("utf-8"))
                    digest.update(_hash_text(value).encode("ascii"))
        first_frame = next(iter(frames.values()))
        ann = pd.to_datetime(first_frame.index.get_level_values("ann_date"))
        self._bundle = V2MatrixBundle(
            frames=frames,
            source_identity=source_identity,
            dataset_hash=digest.hexdigest(),
            physical_min_ann=pd.Timestamp(ann.min()).isoformat(),
            physical_max_ann=pd.Timestamp(ann.max()).isoformat(),
        )
        return self._bundle

    def compile_public_input(
        self,
        cfg: V2ProjectConfig,
        window: V2WindowSpec,
    ) -> V2PublicInputView:
        self.require_config(cfg)
        if window.skipped:
            raise V2DataError(f"{window.window_id} 是SKIPPED窗口，不得编译Agent输入")
        bundle = self.matrix_bundle(cfg)
        context_start = pd.Timestamp(window.context_start)
        context_end = pd.Timestamp(window.context_end)
        channel_budget = int(cfg.get("data.context_compiler.channel_token_budget"))
        channels: dict[str, tuple[V2ContextRecord, ...]] = {}
        token_totals: dict[str, int] = {}
        for channel, frame in bundle.frames.items():
            candidates = self._context_candidates(
                cfg,
                channel=channel,
                frame=frame,
                context_start=context_start,
                context_end=context_end,
            )
            records = self._select_with_budget(
                cfg,
                candidates,
                target_start=context_end,
                budget=channel_budget,
            )
            channels[channel] = tuple(records)
            token_totals[channel] = sum(item.estimated_tokens for item in records)
            if token_totals[channel] > channel_budget:
                raise V2DataError(f"{channel} token预算越界")
        if sum(token_totals.values()) > int(
            cfg.get("data.context_compiler.total_token_budget")
        ):
            raise V2DataError("PublicInputView总token预算越界")
        coverage_gaps: list[str] = []
        physical_min = pd.Timestamp(bundle.physical_min_ann)
        if context_start < physical_min:
            coverage_gaps.append(
                f"matrix_history_missing:[{context_start.isoformat()},{physical_min.isoformat()})"
            )
        payload_without_hash = {
            "schema_version": "public_input_view.v2",
            "window": window.to_dict(),
            "channels": {
                key: [record.to_dict() for record in records]
                for key, records in channels.items()
            },
            "channel_estimated_tokens": token_totals,
            "coverage_gaps": coverage_gaps,
            "dataset_hash": bundle.dataset_hash,
        }
        payload_hash = _hash_text(_canonical_json(payload_without_hash))
        return V2PublicInputView(
            schema_version="public_input_view.v2",
            window=window,
            channels=channels,
            channel_estimated_tokens=token_totals,
            coverage_gaps=tuple(coverage_gaps),
            dataset_hash=bundle.dataset_hash,
            payload_hash=payload_hash,
        )

    def teacher_migration(self, cfg: V2ProjectConfig) -> V2TeacherMigration:
        self.require_config(cfg)
        if self._teacher is not None:
            return self._teacher
        bundle = self.matrix_bundle(cfg)
        migration = cfg.get("data.teacher.compatible_feature_pack_migration")
        if migration["enabled"] is not True:
            raise V2DataError("当前v2要求启用已验证teacher迁移")
        root = resolve_cache_dir(
            "panyue",
            "agent",
            str(migration["published_staging_namespace"]).removeprefix(
                "panyue_agent_"
            ),
        )
        pointer_path = root / str(migration["published_run_pointer"])
        pointer = self._read_json(pointer_path)
        relative = Path(str(pointer.get("relative_run_path") or ""))
        if relative.is_absolute() or ".." in relative.parts:
            raise V2DataError("teacher published_run路径越界")
        run_root = (root / relative).resolve()
        try:
            run_root.relative_to(root.resolve())
        except ValueError as exc:
            raise V2DataError("teacher published_run路径越界") from exc
        documents_path = run_root / "documents.parquet"
        if not documents_path.is_file():
            raise V2DataError(f"teacher documents不存在: {documents_path}")
        documents = pd.read_parquet(documents_path)
        expected_count = int(migration["expected_document_count"])
        if len(documents) != expected_count:
            raise V2DataError(
                f"teacher记录数应为{expected_count}，实际{len(documents)}"
            )
        reports: dict[str, V2TeacherReport] = {}
        publish: dict[str, pd.Timestamp] = {}
        excluded_quality_count = 0
        mismatch: list[str] = []
        mismatch_reasons: Counter[str] = Counter()
        mismatch_samples: list[dict[str, Any]] = []
        audit_rows: list[dict[str, Any]] = []
        title = bundle.frames["title"]
        body = bundle.frames["body"]
        reference = bundle.frames["reference"]
        source_lookup = self._source_identity_lookup(bundle.source_identity)
        eligible_quality = set(map(str, migration["eligible_quality_status"]))
        excluded_quality = set(map(str, migration["excluded_quality_status"]))
        for row in documents.to_dict("records"):
            document_id = str(row.get("document_id") or "")
            document_hash = _document_hash(document_id)
            reasons: list[str] = []
            if not document_id:
                reasons.append("missing_document_id")
            matrix_values = {}
            for channel, frame in (
                ("title", title),
                ("body", body),
                ("reference", reference),
            ):
                values = self._document_values(frame, document_id)
                matrix_values[channel] = values
                expected_value = _nonempty_text(
                    row["clean_body"] if channel == "body" else row[
                        "reference_text" if channel == "reference" else "title"
                    ]
                )
                if values != ({expected_value} if expected_value else set()):
                    reasons.append(f"{channel}_matrix_mismatch")
            source = source_lookup.get(document_id)
            if source is None:
                reasons.append("source_identity_missing")
            else:
                if _nonempty_text(source["canonical_content_hash"]) != str(
                    row.get("source_content_hash") or ""
                ):
                    reasons.append("source_content_hash_mismatch")
                if pd.Timestamp(source["publish_ts"]) != pd.Timestamp(row["publish_ts"]):
                    reasons.append("publish_ts_mismatch")
            quality_status = str(row.get("quality_status") or "")
            if quality_status in excluded_quality:
                if reasons:
                    mismatch.append(document_hash)
                    mismatch_reasons.update(reasons)
                    if len(mismatch_samples) < 20:
                        mismatch_samples.append(
                            {
                                "document_id_hash": document_hash,
                                "reasons": sorted(reasons),
                            }
                        )
                    audit_rows.append(
                        {
                            "document_id_hash": document_hash,
                            "status": migration["mismatch_action"],
                            "quality_status": quality_status,
                            "reasons": reasons,
                        }
                    )
                else:
                    excluded_quality_count += 1
                    audit_rows.append(
                        {
                            "document_id_hash": document_hash,
                            "status": "EXCLUDED_QUALITY",
                            "quality_status": quality_status,
                        }
                    )
                continue
            if quality_status not in eligible_quality:
                reasons.append("unknown_quality_status")
            try:
                feature_pack = json.loads(str(row["feature_pack_json"]))
            except (json.JSONDecodeError, TypeError):
                feature_pack = {}
                reasons.append("feature_pack_json_invalid")
            if feature_pack.get("schema_version") != migration["accepted_source_schema"]:
                reasons.append("source_schema_mismatch")
            canonical_payload = {
                "schema_version": feature_pack.get("schema_version"),
                "document_id": feature_pack.get("document_id"),
                "sections": feature_pack.get("sections"),
            }
            payload_hash = _hash_text(_canonical_json(canonical_payload))
            if payload_hash != str(feature_pack.get("payload_hash") or ""):
                reasons.append("payload_hash_mismatch")
            if feature_pack.get("document_id") != document_id:
                reasons.append("feature_document_id_mismatch")
            if reasons:
                mismatch.append(document_hash)
                mismatch_reasons.update(reasons)
                if len(mismatch_samples) < 20:
                    mismatch_samples.append(
                        {
                            "document_id_hash": document_hash,
                            "reasons": sorted(reasons),
                        }
                    )
                audit_rows.append(
                    {
                        "document_id_hash": document_hash,
                        "status": migration["mismatch_action"],
                        "reasons": reasons,
                    }
                )
                continue
            sections = feature_pack["sections"]
            atoms = self._feature_atoms(cfg, document_hash, sections)
            report_text = "\n".join(
                f"[{atom.section}/{atom.atom_type}] {atom.text}"
                for atom in atoms
            )
            report = V2TeacherReport(
                document_id_hash=document_hash,
                publish_ts=pd.Timestamp(row["publish_ts"]).isoformat(),
                source_schema=str(feature_pack["schema_version"]),
                source_payload_hash=payload_hash,
                source_record_hash=str(row["source_record_hash"]),
                report_text=report_text,
                atoms=atoms,
            )
            reports[document_id] = report
            publish[document_id] = pd.Timestamp(row["publish_ts"])
            audit_rows.append(
                {
                    "document_id_hash": document_hash,
                    "status": "VERIFIED_MIGRATED",
                    "source_payload_hash": payload_hash,
                    "source_record_hash": str(row["source_record_hash"]),
                }
            )
        migration_hash = _hash_text(
            _canonical_json(
                {
                    "protocol": migration["protocol_version"],
                    "atom_projection": cfg.get("data.teacher.atom_projection"),
                    "source_run": str(relative),
                    "source_pointer": pointer,
                    "rows": sorted(
                        audit_rows,
                        key=lambda item: item["document_id_hash"],
                    ),
                }
            )
        )
        self._teacher = V2TeacherMigration(
            reports_by_document_id=reports,
            publish_ts_by_document_id=publish,
            migration_manifest_hash=migration_hash,
            verified_count=len(reports),
            excluded_quality_count=excluded_quality_count,
            mismatch_count=len(mismatch),
            mismatch_document_hashes=tuple(sorted(mismatch)),
            mismatch_reason_counts=dict(sorted(mismatch_reasons.items())),
            mismatch_samples=tuple(mismatch_samples),
            source_run_path=str(relative),
        )
        if self._teacher.verified_count != int(
            migration["expected_eligible_document_count"]
        ):
            raise V2DataError(
                "teacher eligible数量漂移: "
                f"expected={migration['expected_eligible_document_count']}, "
                f"actual={self._teacher.verified_count}"
            )
        if self._teacher.excluded_quality_count != int(
            migration["expected_excluded_document_count"]
        ):
            raise V2DataError(
                "teacher质量排除数量漂移: "
                f"expected={migration['expected_excluded_document_count']}, "
                f"actual={self._teacher.excluded_quality_count}"
            )
        return self._teacher

    def teacher_pack(
        self,
        cfg: V2ProjectConfig,
        window: V2WindowSpec,
    ) -> V2WindowTeacherPack:
        self.require_config(cfg)
        if window.skipped:
            raise V2DataError("SKIPPED窗口不得构建teacher")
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
            raise V2DataError(f"{window.window_id} target month无teacher报告")
        payload = {
            "schema_version": str(cfg.get("data.teacher.schema_version")),
            "window_id": window.window_id,
            "report_hashes": [
                {
                    "document_id_hash": report.document_id_hash,
                    "source_payload_hash": report.source_payload_hash,
                    "source_record_hash": report.source_record_hash,
                }
                for report in reports
            ],
            "migration_manifest_hash": migration.migration_manifest_hash,
        }
        return V2WindowTeacherPack(
            schema_version=str(cfg.get("data.teacher.schema_version")),
            window_id=window.window_id,
            reports=reports,
            migration_manifest_hash=migration.migration_manifest_hash,
            payload_hash=_hash_text(_canonical_json(payload)),
        )

    def readiness(self, cfg: V2ProjectConfig) -> dict[str, Any]:
        self.require_config(cfg)
        bundle = self.matrix_bundle(cfg)
        teacher = self.teacher_migration(cfg)
        from .v2_windows import V2WindowPlanner

        planner = V2WindowPlanner(cfg)
        rows: list[dict[str, Any]] = []
        errors: list[str] = []
        for window in planner.all_windows(cfg):
            if window.skipped:
                rows.append(
                    {
                        "window_id": window.window_id,
                        "status": "SKIPPED",
                        "reason": window.skip_reason,
                        "agent_calls": 0,
                    }
                )
                continue
            public = self.compile_public_input(cfg, window)
            try:
                target = self.teacher_pack(cfg, window)
                target_count = len(target.reports)
            except V2DataError as exc:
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
                    "target_reports": target_count,
                }
            )
        if teacher.mismatch_count:
            errors.append(
                f"teacher迁移有{teacher.mismatch_count}篇NEEDS_REEXTRACTION"
            )
        return {
            "schema_version": "v2_data_readiness.v1",
            "status": "PASS" if not errors else "FAIL",
            "config_hash": cfg.config_hash,
            "dataset_hash": bundle.dataset_hash,
            "matrix_shapes": {
                key: list(value.shape) for key, value in bundle.frames.items()
            },
            "matrix_columns": list(map(str, next(iter(bundle.frames.values())).columns)),
            "physical_min_ann": bundle.physical_min_ann,
            "physical_max_ann": bundle.physical_max_ann,
            "teacher_migration": {
                "verified_count": teacher.verified_count,
                "excluded_quality_count": teacher.excluded_quality_count,
                "mismatch_count": teacher.mismatch_count,
                "mismatch_document_hashes": list(
                    teacher.mismatch_document_hashes
                ),
                "mismatch_reason_counts": teacher.mismatch_reason_counts,
                "mismatch_samples": list(teacher.mismatch_samples),
                "migration_manifest_hash": teacher.migration_manifest_hash,
                "source_run_path": teacher.source_run_path,
            },
            "windows": rows,
            "errors": errors,
        }

    def _context_candidates(
        self,
        cfg: V2ProjectConfig,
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
                ) > (
                    previous["ann_date"],
                    previous["content_hash"],
                ):
                    dedup[key] = candidate
        return list(dedup.values())

    def _select_with_budget(
        self,
        cfg: V2ProjectConfig,
        candidates: list[dict[str, Any]],
        *,
        target_start: pd.Timestamp,
        budget: int,
    ) -> list[V2ContextRecord]:
        self.require_config(cfg)
        bands = len(cfg.get("data.context_compiler.recency_month_bands"))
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
        selected: list[V2ContextRecord] = []
        remaining = budget
        minimum_record_budget = 16
        while (
            remaining > minimum_record_budget
            and any(groups[key] for key in ordered_keys)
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
                    V2ContextRecord(
                        channel=str(candidate["channel"]),
                        ann_date=pd.Timestamp(candidate["ann_date"]).isoformat(),
                        biz_date=pd.Timestamp(candidate["biz_date"]).isoformat(),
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

    def _source_identity_lookup(
        self,
        frame: pd.DataFrame,
    ) -> dict[str, dict[str, Any]]:
        values: dict[str, dict[str, Any]] = {}
        for index, row in frame.iterrows():
            document_id = str(index[2])
            values[document_id] = {
                "canonical_content_hash": row["canonical_content_hash"],
                "publish_ts": row["publish_ts"],
            }
        return values

    def _document_values(
        self,
        frame: pd.DataFrame,
        document_id: str,
    ) -> set[str]:
        ids = frame.index.get_level_values("document_id").astype(str)
        positions = [index for index, value in enumerate(ids) if value == document_id]
        values: set[str] = set()
        for position in positions:
            row = frame.iloc[position]
            values.update(
                text
                for text in (_nonempty_text(value) for value in row.tolist())
                if text
            )
        return values

    def _feature_atoms(
        self,
        cfg: V2ProjectConfig,
        document_hash: str,
        sections: dict[str, Any],
    ) -> tuple[V2TeacherAtom, ...]:
        self.require_config(cfg)
        atoms: list[V2TeacherAtom] = []
        projection = cfg.get("data.teacher.atom_projection")
        included = set(map(str, projection["include_fields"]))
        excluded = set(map(str, projection["excluded_audit_fields"]))

        def sanitize(value: Any) -> Any:
            if isinstance(value, dict):
                return {
                    str(key): sanitize(child)
                    for key, child in value.items()
                    if str(key) not in excluded
                }
            if isinstance(value, list):
                return [sanitize(child) for child in value]
            return value

        def concept(value: Any, text: str) -> str:
            if not isinstance(value, dict):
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
                    if isinstance(cleaned, (dict, list))
                    else _nonempty_text(cleaned)
                )
                if not text or text.lower() in {"null", "unknown", "unresolved", "[]", "{}"}:
                    continue
                atom_id = _hash_text(
                    _canonical_json(
                        [document_hash, list(path), field_name, index, cleaned]
                    )
                )[:24]
                atoms.append(
                    V2TeacherAtom(
                        atom_id=atom_id,
                        section=section,
                        atom_type=field_name,
                        text=text,
                        standardized_concept=concept(cleaned, text),
                    )
                )

        def visit(value: Any, path: tuple[str, ...], section: str) -> None:
            if isinstance(value, dict):
                for key, child in value.items():
                    name = str(key)
                    if name in excluded:
                        continue
                    if name in included:
                        emit(name, child, (*path, name), section)
                    else:
                        visit(child, (*path, name), section)
            elif isinstance(value, list):
                for index, child in enumerate(value):
                    visit(child, (*path, str(index)), section)

        for section, payload in sections.items():
            visit(payload, (str(section),), str(section))
        unique: dict[str, V2TeacherAtom] = {}
        for atom in atoms:
            unique[atom.atom_id] = atom
        return tuple(unique[key] for key in sorted(unique))

    def _read_json(self, path: Path) -> dict[str, Any]:
        if not path.is_file():
            raise V2DataError(f"JSON不存在: {path}")
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise V2DataError(f"JSON非法: {path}") from exc
        if not isinstance(value, dict):
            raise V2DataError(f"JSON顶层不是对象: {path}")
        return value
