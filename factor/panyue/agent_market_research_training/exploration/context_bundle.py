"""四个报告矩阵的严格 PIT 窗口编译与目标/重复簇隔离。"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from hashlib import sha256
import json
import math
from typing import Any, Mapping, Protocol, Sequence

import pandas as pd

from quant_core.matrix import MatrixAdapter

from .config import ConfigBound, ProjectConfig


CONTEXT_BUNDLE_SCHEMA = "context_bundle.v1"


class ContextBundleError(RuntimeError):
    """矩阵轴、PIT、目标隔离或 bundle 合同失败。"""


class MatrixReader(Protocol):
    def get_matrix(self, name: str, **kwargs: Any) -> pd.DataFrame: ...


@dataclass(frozen=True)
class ContextRecord:
    channel: str
    ann_date: str
    biz_date: str
    document_id: str
    topic_code: str
    text: str
    content_hash: str
    matched_topic_codes: tuple[str, ...] = tuple()
    estimated_tokens: int = 0
    original_chars: int = 0
    truncated: bool = False
    recency_band: str = ""


@dataclass(frozen=True)
class ContextBundle:
    schema_version: str
    config_hash: str
    target_document_id: str
    target_asof: str
    primary_topic_code: str
    secondary_topic_code: str | None
    generic_task: str
    records: tuple[ContextRecord, ...]
    bundle_hash: str
    compiler_audit: Mapping[str, Any] = field(default_factory=dict)

    @property
    def allowed_source_document_ids(self) -> tuple[str, ...]:
        return tuple(sorted({record.document_id for record in self.records}))

    def to_model_payload(
        self,
        *,
        include_records: bool = True,
    ) -> dict[str, Any]:
        """生成节点可见载荷；故意不含 target_document_id。"""
        payload = {
            "schema_version": self.schema_version,
            "target_asof": self.target_asof,
            "topic": {
                "primary_topic_code": self.primary_topic_code,
                "secondary_topic_code": self.secondary_topic_code,
            },
            "generic_task": self.generic_task,
            "allowed_source_document_ids": list(
                self.allowed_source_document_ids
            ),
            "snapshot": {
                "query_command": "python3 bin/query_local_data.py",
                "record_count": len(self.records),
                "channels": sorted({record.channel for record in self.records}),
                "topics": sorted(
                    {
                        topic
                        for record in self.records
                        for topic in (
                            record.matched_topic_codes
                            or (record.topic_code,)
                        )
                    }
                ),
                "compiler_audit": dict(self.compiler_audit),
            },
            "bundle_hash": self.bundle_hash,
        }
        if include_records:
            payload["records"] = [asdict(record) for record in self.records]
        return payload

    def to_workspace_snapshot(self) -> dict[str, Any]:
        """供隔离 Bash 工具物化；同样不含目标 document_id 或目标正文。"""

        return {
            "schema_version": "sample_context_snapshot.v1",
            "config_hash": self.config_hash,
            "bundle_hash": self.bundle_hash,
            "target_asof": self.target_asof,
            "topic": {
                "primary_topic_code": self.primary_topic_code,
                "secondary_topic_code": self.secondary_topic_code,
            },
            "generic_task": self.generic_task,
            "records": [asdict(record) for record in self.records],
            "allowed_source_document_ids": list(
                self.allowed_source_document_ids
            ),
            "compiler_audit": dict(self.compiler_audit),
        }


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _hash_text(value: str) -> str:
    return sha256(value.encode("utf-8")).hexdigest()


def _text(value: Any) -> str:
    if value is None:
        return ""
    try:
        if bool(pd.isna(value)):
            return ""
    except (TypeError, ValueError):
        pass
    return str(value)


def _estimated_tokens(text: str) -> int:
    """保守、确定性的 CJK token 估计：UTF-8 每三字节约一个 token。"""

    if not text:
        return 0
    return max(1, math.ceil(len(text.encode("utf-8")) / 3))


def _head_tail(text: str, token_budget: int) -> tuple[str, bool, int]:
    if token_budget <= 0:
        return "", bool(text), 0
    estimated = _estimated_tokens(text)
    if estimated <= token_budget:
        return text, False, estimated
    low, high = 1, len(text)
    best = ""
    while low <= high:
        keep = (low + high) // 2
        head = (keep + 1) // 2
        tail = keep // 2
        candidate = (
            text[:head]
            + "\n[…确定性head-tail截断…]\n"
            + (text[-tail:] if tail else "")
        )
        candidate_tokens = _estimated_tokens(candidate)
        if candidate_tokens <= token_budget:
            best = candidate
            low = keep + 1
        else:
            high = keep - 1
    if not best:
        return "", True, 0
    return best, True, _estimated_tokens(best)


def _recency_band(
    *,
    ann_date: pd.Timestamp,
    asof: pd.Timestamp,
    bands: Sequence[Sequence[int]],
) -> str | None:
    age_days = (asof - ann_date).total_seconds() / 86400.0
    for position, (left, right) in enumerate(bands):
        is_last = position == len(bands) - 1
        if float(left) <= age_days < float(right) or (
            is_last and math.isclose(age_days, float(right))
        ):
            return f"[{left},{right}{']' if is_last else ')'}"
    return None


class ContextBundleBuilder(ConfigBound):
    """只经 MatrixAdapter 读取四矩阵并编译右开 30 日窗口。"""

    def __init__(
        self,
        cfg: ProjectConfig,
        *,
        adapter: MatrixReader | None = None,
    ) -> None:
        super().__init__(cfg)
        self.adapter = adapter or MatrixAdapter()

    def build(
        self,
        cfg: ProjectConfig,
        *,
        target_document_id: str,
        target_asof: str | pd.Timestamp,
        primary_topic_code: str,
        secondary_topic_code: str | None,
        generic_task: str,
        excluded_document_ids: Sequence[str],
    ) -> ContextBundle:
        self.require_config(cfg)
        asof = pd.Timestamp(target_asof)
        frames = {
            channel: self.adapter.get_matrix(
                matrix_name,
                T=asof,
                keep_ann=True,
            )
            for channel, matrix_name in cfg.get("data.matrices").items()
        }
        return self.build_from_frames(
            cfg,
            frames=frames,
            target_document_id=target_document_id,
            target_asof=asof,
            primary_topic_code=primary_topic_code,
            secondary_topic_code=secondary_topic_code,
            generic_task=generic_task,
            excluded_document_ids=excluded_document_ids,
        )

    def build_from_frames(
        self,
        cfg: ProjectConfig,
        *,
        frames: Mapping[str, pd.DataFrame],
        target_document_id: str,
        target_asof: str | pd.Timestamp,
        primary_topic_code: str,
        secondary_topic_code: str | None,
        generic_task: str,
        excluded_document_ids: Sequence[str],
    ) -> ContextBundle:
        self.require_config(cfg)
        expected_channels = tuple(cfg.get("data.matrices"))
        if tuple(frames) != expected_channels:
            raise ContextBundleError(
                f"四矩阵 channel 顺序不一致: {tuple(frames)!r}"
            )
        if not target_document_id or not primary_topic_code or not generic_task:
            raise ContextBundleError("target/topic/generic_task 不得为空")
        asof = pd.Timestamp(target_asof)
        context_days = int(cfg.get("data.sample.context_days"))
        left = asof - pd.Timedelta(days=context_days)
        excluded = set(map(str, excluded_document_ids))
        excluded.add(str(target_document_id))

        columns: tuple[str, ...] | None = None
        document_axes: tuple[tuple[Any, ...], ...] | None = None
        records: list[ContextRecord] = []
        channel_audits: dict[str, Any] = {}
        target_topics = tuple(
            dict.fromkeys(
                topic
                for topic in (
                    str(primary_topic_code),
                    (
                        str(secondary_topic_code)
                        if secondary_topic_code
                        else None
                    ),
                )
                if topic
            )
        )
        bands = tuple(
            tuple(map(int, pair))
            for pair in cfg.get(
                "data.context_compiler.recency_bands_days"
            )
        )
        channel_budget = int(
            cfg.get("data.context_compiler.channel_token_budget")
        )
        record_budget = channel_budget // len(bands)
        for channel, frame in frames.items():
            if frame.index.names != ["ann_date", "biz_date", "document_id"]:
                raise ContextBundleError(
                    f"{channel} index 必须为 ann_date,biz_date,document_id"
                )
            if not frame.index.is_unique:
                raise ContextBundleError(f"{channel} matrix index 不唯一")
            current_columns = tuple(map(str, frame.columns))
            if columns is None:
                columns = current_columns
            elif current_columns != columns:
                raise ContextBundleError("四矩阵 Topic columns 未逐项对齐")
            missing_topics = set(target_topics) - set(current_columns)
            if missing_topics:
                raise ContextBundleError(
                    f"{channel} 缺目标 Topic columns: {sorted(missing_topics)}"
                )
            current_axis = tuple(frame.index)
            if document_axes is None:
                document_axes = current_axis
            elif current_axis != document_axes:
                raise ContextBundleError("四个资料矩阵 index 未逐项对齐")

            ann = pd.DatetimeIndex(
                pd.to_datetime(frame.index.get_level_values("ann_date"))
            )
            visible = frame.loc[(ann >= left) & (ann < asof)]
            latest_rows: list[tuple[tuple[Any, ...], pd.Series]] = []
            if not visible.empty:
                flat = visible.reset_index().sort_values(
                    ["ann_date", "biz_date", "document_id"],
                    kind="stable",
                )
                latest = flat.drop_duplicates(
                    "document_id",
                    keep="last",
                ).set_index(["ann_date", "biz_date", "document_id"])
                latest_rows = list(latest.sort_index(kind="stable").iterrows())

            candidates: list[dict[str, Any]] = []
            for index, row in latest_rows:
                document_id = str(index[2])
                if document_id in excluded:
                    continue
                by_content: dict[str, dict[str, Any]] = {}
                for topic_code in target_topics:
                    value = _text(row[topic_code])
                    if not value.strip():
                        continue
                    content_hash = _hash_text(value)
                    item = by_content.setdefault(
                        content_hash,
                        {
                            "ann_date": pd.Timestamp(index[0]),
                            "biz_date": pd.Timestamp(index[1]),
                            "document_id": document_id,
                            "text": value,
                            "content_hash": content_hash,
                            "matched_topics": [],
                        },
                    )
                    item["matched_topics"].append(topic_code)
                candidates.extend(by_content.values())

            # 文档+内容精确去重，并按四时间带轮转选择。
            deduplicated: dict[tuple[str, str], dict[str, Any]] = {}
            for item in candidates:
                key = (item["document_id"], item["content_hash"])
                existing = deduplicated.get(key)
                if existing is None:
                    deduplicated[key] = item
                else:
                    existing["matched_topics"] = sorted(
                        set(existing["matched_topics"])
                        | set(item["matched_topics"])
                    )
            band_names = [
                f"[{left_band},{right_band}{']' if position == len(bands) - 1 else ')'}"
                for position, (left_band, right_band) in enumerate(bands)
            ]
            buckets: dict[str, list[dict[str, Any]]] = {
                name: [] for name in band_names
            }
            for item in deduplicated.values():
                band = _recency_band(
                    ann_date=item["ann_date"],
                    asof=asof,
                    bands=bands,
                )
                if band is not None:
                    buckets[band].append(item)
            for items in buckets.values():
                items.sort(
                    key=lambda item: (
                        -item["ann_date"].value,
                        item["content_hash"],
                        item["document_id"],
                    )
                )

            channel_records: list[ContextRecord] = []
            remaining = channel_budget
            while remaining > 0 and any(buckets.values()):
                progressed = False
                for band_name in band_names:
                    if not buckets[band_name] or remaining <= 0:
                        continue
                    item = buckets[band_name].pop(0)
                    text, truncated, tokens = _head_tail(
                        item["text"],
                        min(record_budget, remaining),
                    )
                    if not text:
                        continue
                    topics = tuple(sorted(set(item["matched_topics"])))
                    channel_records.append(
                        ContextRecord(
                            channel=channel,
                            ann_date=item["ann_date"].isoformat(),
                            biz_date=item["biz_date"].isoformat(),
                            document_id=item["document_id"],
                            topic_code=topics[0],
                            text=text,
                            content_hash=item["content_hash"],
                            matched_topic_codes=topics,
                            estimated_tokens=tokens,
                            original_chars=len(item["text"]),
                            truncated=truncated,
                            recency_band=band_name,
                        )
                    )
                    remaining -= tokens
                    progressed = True
                if not progressed:
                    break
            records.extend(channel_records)
            channel_audits[channel] = {
                "visible_version_rows": len(visible),
                "latest_document_rows": len(latest_rows),
                "candidate_records": len(candidates),
                "deduplicated_records": len(deduplicated),
                "selected_records": len(channel_records),
                "estimated_tokens": sum(
                    record.estimated_tokens for record in channel_records
                ),
                "token_budget": channel_budget,
                "truncated_records": sum(
                    int(record.truncated) for record in channel_records
                ),
                "band_selected_counts": {
                    band_name: sum(
                        record.recency_band == band_name
                        for record in channel_records
                    )
                    for band_name in band_names
                },
            }
        records_tuple = tuple(records)
        if any(
            pd.Timestamp(record.ann_date) >= asof for record in records_tuple
        ):
            raise ContextBundleError("ContextBundle 含 target_asof 同刻或未来记录")
        if excluded & {record.document_id for record in records_tuple}:
            raise ContextBundleError("ContextBundle 含目标或 duplicate cluster 文档")
        compiler_audit = {
            "compiler_version": cfg.get("data.context_compiler.version"),
            "window_left_inclusive": left.isoformat(),
            "window_right_exclusive": asof.isoformat(),
            "target_topics": list(target_topics),
            "channel_token_budget": channel_budget,
            "total_estimated_tokens": sum(
                record.estimated_tokens for record in records_tuple
            ),
            "total_token_budget": int(
                cfg.get("data.context_compiler.total_token_budget")
            ),
            "target_or_duplicate_record_count": 0,
            "same_or_future_record_count": 0,
            "channels": channel_audits,
        }
        if compiler_audit["total_estimated_tokens"] > compiler_audit[
            "total_token_budget"
        ]:
            raise ContextBundleError("ContextCompiler 总 token 预算越界")
        model_identity = {
            "schema_version": CONTEXT_BUNDLE_SCHEMA,
            "config_hash": cfg.config_hash,
            "target_asof": asof.isoformat(),
            "primary_topic_code": primary_topic_code,
            "secondary_topic_code": secondary_topic_code,
            "generic_task": generic_task,
            "records": [asdict(record) for record in records_tuple],
            "compiler_audit": compiler_audit,
        }
        bundle_hash = _hash_text(_canonical_json(model_identity))
        return ContextBundle(
            schema_version=CONTEXT_BUNDLE_SCHEMA,
            config_hash=cfg.config_hash,
            target_document_id=str(target_document_id),
            target_asof=asof.isoformat(),
            primary_topic_code=primary_topic_code,
            secondary_topic_code=secondary_topic_code,
            generic_task=generic_task,
            records=records_tuple,
            bundle_hash=bundle_hash,
            compiler_audit=compiler_audit,
        )
