"""v4 Topic 聚合的 MatrixAdapter-only PIT 文档视图。"""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd

from quant_core.matrix import MatrixAdapter

from .config import V4ConfigBound, V4ProjectConfig
from .contracts import V4UnknownDocument
from .lineage import accepted_topic_config_hashes


class V4DataError(RuntimeError):
    """v4 数据轴、PIT、正文或 hash 合同失败。"""


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _hash_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _text(value: Any) -> str:
    if value is None:
        return ""
    try:
        if bool(pd.isna(value)):
            return ""
    except (TypeError, ValueError):
        pass
    return str(value).strip()


def _unique_nonempty(values: Sequence[Any]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(_text(value) for value in values if _text(value)))


def _single_channel_text(
    channel: str,
    index: tuple[Any, ...],
    row: pd.Series,
) -> str:
    values = _unique_nonempty(row.tolist())
    if len(values) > 1:
        raise V4DataError(f"{channel} 同一文档出现不一致的多 Topic 文本: {index[2]}")
    return values[0] if values else ""


def _frame_hash(frame: pd.DataFrame, channel: str) -> str:
    digest = hashlib.sha256()
    digest.update(channel.encode("utf-8"))
    digest.update(_canonical_json(list(map(str, frame.columns))).encode("utf-8"))
    for index, row in frame.sort_index(kind="stable").iterrows():
        digest.update(_canonical_json([str(value) for value in index]).encode("utf-8"))
        digest.update(_hash_text(_single_channel_text(channel, index, row)).encode("ascii"))
    return digest.hexdigest()


def _identity_hash(frame: pd.DataFrame) -> str:
    digest = hashlib.sha256()
    for index, row in frame.sort_index(kind="stable").iterrows():
        digest.update(
            _canonical_json(
                {
                    "index": [str(value) for value in index],
                    "canonical_content_hash": _text(row["canonical_content_hash"]),
                    "publish_ts": _text(row["publish_ts"]),
                }
            ).encode("utf-8")
        )
    return digest.hexdigest()


def _normalize_title(value: str) -> str:
    return re.sub(r"\s+", "", value).casefold()


def _flatten_strings(value: Any, *, ignored_keys: frozenset[str]) -> list[str]:
    out: list[str] = []
    if isinstance(value, Mapping):
        for key, child in value.items():
            if str(key) in ignored_keys:
                continue
            out.extend(_flatten_strings(child, ignored_keys=ignored_keys))
    elif isinstance(value, (list, tuple)):
        for child in value:
            out.extend(_flatten_strings(child, ignored_keys=ignored_keys))
    elif isinstance(value, str):
        normalized = re.sub(r"\s+", " ", value).strip()
        if normalized:
            out.append(normalized)
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        out.append(str(value))
    return out


def _head_tail(value: str, max_chars: int) -> str:
    if len(value) <= max_chars:
        return value
    marker = "\n...[deterministic_head_tail]...\n"
    remaining = max_chars - len(marker)
    if remaining <= 2:
        return value[:max_chars]
    head = math.ceil(remaining / 2)
    tail = remaining - head
    return value[:head] + marker + value[-tail:]


@dataclass(frozen=True)
class V4Document:
    document_id: str
    ann_date: str
    biz_date: str
    slice_year: int
    title: str
    body: str
    summary: str
    digest: str
    content_hash: str
    source_content_hash: str
    deterministic_status: str
    deterministic_reason: str | None

    def public_aggregation_view(self) -> dict[str, Any]:
        return {
            "document_id": self.document_id,
            "ann_date": self.ann_date,
            "title": self.title,
            "digest": self.digest,
        }


@dataclass(frozen=True)
class V4MatrixBundle:
    frames: Mapping[str, pd.DataFrame]
    source_identity: pd.DataFrame
    source_matrix_hashes: Mapping[str, str]
    min_ann_date: str
    max_ann_date: str


@dataclass(frozen=True)
class V4DocumentSlice:
    """冻结时间边界内的独立文档切片与精确源 hash。"""

    start_inclusive: str
    end_exclusive: str
    documents: tuple[V4Document, ...]
    source_matrix_hashes: Mapping[str, str]
    source_row_count_through_end: int
    min_ann_date: str
    max_ann_date: str


class V4DataManager(V4ConfigBound):
    """加载三同构旧内容视图，为 v4 重新分类提供 PIT 安全输入。"""

    def __init__(
        self,
        cfg: V4ProjectConfig,
        *,
        adapter: MatrixAdapter | None = None,
    ) -> None:
        super().__init__(cfg)
        self._adapter = adapter if adapter is not None else MatrixAdapter()
        self._bundle: V4MatrixBundle | None = None
        self._documents: tuple[V4Document, ...] | None = None

    def matrix_bundle(self, cfg: V4ProjectConfig) -> V4MatrixBundle:
        self.require_config(cfg)
        if self._bundle is not None:
            return self._bundle
        fit_cutoff = pd.Timestamp(cfg.get(cfg, "data.topic_registry.fit_cutoff"))
        query_asof = fit_cutoff - pd.Timedelta(nanoseconds=1)
        configured = cfg.get(cfg, "data.source_matrices")
        frames: dict[str, pd.DataFrame] = {}
        for channel in ("title", "body", "summary"):
            frame = self._adapter.get_matrix(
                str(configured[channel]),
                T=query_asof,
                keep_ann=True,
            ).sort_index(kind="stable")
            frames[channel] = frame
        expected_index_names = tuple(map(str, cfg.get(cfg, "data.matrix_contract.index_names")))
        axes = []
        for channel, frame in frames.items():
            if tuple(map(str, frame.index.names)) != expected_index_names:
                raise V4DataError(f"{channel} index 应为 {expected_index_names}，实际 {tuple(frame.index.names)}")
            if not frame.index.is_unique:
                raise V4DataError(f"{channel} 文档事件索引不唯一")
            axes.append((tuple(frame.index), tuple(map(str, frame.columns))))
        if not axes or any(axis != axes[0] for axis in axes[1:]):
            raise V4DataError("title/body/summary 三矩阵轴不完全同构")
        if not axes[0][0]:
            raise V4DataError("Topic fit cutoff 前文档集合为空")

        identity = self._adapter.get_matrix(
            str(configured["source_identity"]),
            T=query_asof,
            keep_ann=True,
        ).sort_index(kind="stable")
        if tuple(identity.index) != axes[0][0]:
            raise V4DataError("source identity 与三文本 matrix 文档轴不一致")
        required_identity = {"canonical_content_hash", "publish_ts"}
        missing = required_identity - set(map(str, identity.columns))
        if missing:
            raise V4DataError(f"source identity 缺字段: {sorted(missing)}")

        ann = pd.to_datetime(frames["title"].index.get_level_values("ann_date"))
        if bool((ann >= fit_cutoff).any()):
            raise V4DataError("MatrixAdapter 返回了 fit_cutoff 之后文档")
        hashes = {channel: _frame_hash(frame, channel) for channel, frame in frames.items()}
        identity_digest = hashlib.sha256()
        for index, row in identity.iterrows():
            identity_digest.update(
                _canonical_json(
                    {
                        "index": [str(value) for value in index],
                        "canonical_content_hash": _text(row["canonical_content_hash"]),
                        "publish_ts": _text(row["publish_ts"]),
                    }
                ).encode("utf-8")
            )
        hashes["source_identity"] = identity_digest.hexdigest()
        self._bundle = V4MatrixBundle(
            frames=frames,
            source_identity=identity,
            source_matrix_hashes=hashes,
            min_ann_date=pd.Timestamp(ann.min()).isoformat(),
            max_ann_date=pd.Timestamp(ann.max()).isoformat(),
        )
        return self._bundle

    def train_documents(self, cfg: V4ProjectConfig) -> tuple[V4Document, ...]:
        self.require_config(cfg)
        if self._documents is not None:
            return self._documents
        bundle = self.matrix_bundle(cfg)
        frames = bundle.frames
        documents: list[V4Document] = []
        for position, index in enumerate(frames["title"].index):
            index_tuple = tuple(index)
            title = _single_channel_text("title", index_tuple, frames["title"].iloc[position])
            body = _single_channel_text("body", index_tuple, frames["body"].iloc[position])
            summary = _single_channel_text("summary", index_tuple, frames["summary"].iloc[position])
            document_id = str(index_tuple[2])
            ann_date = pd.Timestamp(index_tuple[0])
            biz_date = pd.Timestamp(index_tuple[1])
            if ann_date != biz_date:
                raise V4DataError(f"文档 ann_date != biz_date: {document_id}")
            identity_row = bundle.source_identity.iloc[position]
            source_hash = _text(identity_row["canonical_content_hash"])
            if not source_hash:
                raise V4DataError(f"文档缺 source content hash: {document_id}")
            deterministic_status, reason = self._deterministic_gate(cfg, title)
            digest = self._document_digest(
                cfg,
                title=title,
                body=body,
                summary=summary,
            )
            if not title and not body and not summary:
                deterministic_status = "UNKNOWN"
                reason = "empty_all_channels"
            documents.append(
                V4Document(
                    document_id=document_id,
                    ann_date=ann_date.isoformat(),
                    biz_date=biz_date.isoformat(),
                    slice_year=int(ann_date.year),
                    title=title,
                    body=body,
                    summary=summary,
                    digest=digest,
                    content_hash=_hash_text(_canonical_json({"title": title, "body": body, "summary": summary})),
                    source_content_hash=source_hash,
                    deterministic_status=deterministic_status,
                    deterministic_reason=reason,
                )
            )
        first_year = int(cfg.get(cfg, "data.topic_registry.first_slice_year"))
        selected = tuple(doc for doc in documents if doc.slice_year >= first_year)
        if len(selected) != len(documents):
            raise V4DataError("fit corpus 含 first_slice_year 之前文档")
        if len({doc.document_id for doc in selected}) != len(selected):
            raise V4DataError("document_id 在 fit corpus 内重复")
        self._documents = selected
        return selected

    def heldout_slice(self, cfg: V4ProjectConfig) -> V4DocumentSlice:
        """读取 fit cutoff 后的 held-out 文档，不触碰训练期 Registry。"""

        self.require_config(cfg)
        start = pd.Timestamp(cfg.get(cfg, "data.topic_registry.fit_cutoff"))
        end = pd.Timestamp(cfg.get(cfg, "data.windows.unseen_end_exclusive"))
        if start >= end:
            raise V4DataError("held-out 时间边界非法")
        query_asof = end - pd.Timedelta(nanoseconds=1)
        configured = cfg.get(cfg, "data.source_matrices")
        frames = {
            channel: self._adapter.get_matrix(
                str(configured[channel]),
                T=query_asof,
                keep_ann=True,
            ).sort_index(kind="stable")
            for channel in ("title", "body", "summary")
        }
        expected_index_names = tuple(map(str, cfg.get(cfg, "data.matrix_contract.index_names")))
        first = frames["title"]
        if first.empty:
            raise V4DataError("unseen_end 前源文档为空")
        for channel, frame in frames.items():
            if tuple(map(str, frame.index.names)) != expected_index_names:
                raise V4DataError(f"{channel} held-out index 漂移: {frame.index.names}")
            if not frame.index.is_unique:
                raise V4DataError(f"{channel} held-out 文档事件索引不唯一")
            if tuple(frame.index) != tuple(first.index):
                raise V4DataError(f"{channel} held-out index 与 title 不同构")
            if tuple(map(str, frame.columns)) != tuple(map(str, first.columns)):
                raise V4DataError(f"{channel} held-out columns 与 title 不同构")

        identity = self._adapter.get_matrix(
            str(configured["source_identity"]),
            T=query_asof,
            keep_ann=True,
        ).sort_index(kind="stable")
        if tuple(identity.index) != tuple(first.index):
            raise V4DataError("held-out source identity 与文本轴不一致")
        required_identity = {"canonical_content_hash", "publish_ts"}
        missing = required_identity - set(map(str, identity.columns))
        if missing:
            raise V4DataError(f"held-out source identity 缺字段: {sorted(missing)}")

        ann = pd.DatetimeIndex(pd.to_datetime(first.index.get_level_values("ann_date")))
        biz = pd.DatetimeIndex(pd.to_datetime(first.index.get_level_values("biz_date")))
        if not ann.equals(biz):
            raise V4DataError("held-out 源文档存在 ann_date != biz_date")
        selected_mask = (ann >= start) & (ann < end)
        sliced_frames = {channel: frame.loc[selected_mask].copy() for channel, frame in frames.items()}
        sliced_identity = identity.loc[selected_mask].copy()
        if sliced_frames["title"].empty:
            raise V4DataError("held-out 文档切片为空")

        documents: list[V4Document] = []
        for position, index in enumerate(sliced_frames["title"].index):
            index_tuple = tuple(index)
            title = _single_channel_text("title", index_tuple, sliced_frames["title"].iloc[position])
            body = _single_channel_text("body", index_tuple, sliced_frames["body"].iloc[position])
            summary = _single_channel_text("summary", index_tuple, sliced_frames["summary"].iloc[position])
            document_id = str(index_tuple[2])
            ann_date = pd.Timestamp(index_tuple[0])
            biz_date = pd.Timestamp(index_tuple[1])
            identity_row = sliced_identity.iloc[position]
            source_hash = _text(identity_row["canonical_content_hash"])
            if not source_hash:
                raise V4DataError(f"held-out 文档缺 source content hash: {document_id}")
            deterministic_status, reason = self._deterministic_gate(cfg, title)
            digest = self._document_digest(
                cfg,
                title=title,
                body=body,
                summary=summary,
            )
            if not title and not body and not summary:
                deterministic_status = "UNKNOWN"
                reason = "empty_all_channels"
            documents.append(
                V4Document(
                    document_id=document_id,
                    ann_date=ann_date.isoformat(),
                    biz_date=biz_date.isoformat(),
                    slice_year=int(ann_date.year),
                    title=title,
                    body=body,
                    summary=summary,
                    digest=digest,
                    content_hash=_hash_text(_canonical_json({"title": title, "body": body, "summary": summary})),
                    source_content_hash=source_hash,
                    deterministic_status=deterministic_status,
                    deterministic_reason=reason,
                )
            )
        ordered = tuple(sorted(documents, key=lambda item: (item.ann_date, item.document_id)))
        if len({document.document_id for document in ordered}) != len(ordered):
            raise V4DataError("document_id 在 held-out 切片内重复")
        if any(not start <= pd.Timestamp(document.ann_date) < end for document in ordered):
            raise V4DataError("held-out 切片混入边界外文档")
        source_hashes = {channel: _frame_hash(frame, channel) for channel, frame in sliced_frames.items()}
        source_hashes["source_identity"] = _identity_hash(sliced_identity)
        selected_ann = pd.DatetimeIndex(pd.to_datetime(sliced_frames["title"].index.get_level_values("ann_date")))
        return V4DocumentSlice(
            start_inclusive=start.isoformat(),
            end_exclusive=end.isoformat(),
            documents=ordered,
            source_matrix_hashes=source_hashes,
            source_row_count_through_end=len(first),
            min_ann_date=pd.Timestamp(selected_ann.min()).isoformat(),
            max_ann_date=pd.Timestamp(selected_ann.max()).isoformat(),
        )

    def coverage_audit(self, cfg: V4ProjectConfig) -> dict[str, Any]:
        """审计冻结首窗六个月历史，不因缺数自动缩短窗口或改起点。"""

        self.require_config(cfg)
        configured = cfg.get(cfg, "data.source_matrices")
        unseen_end = pd.Timestamp(cfg.get(cfg, "data.windows.unseen_end_exclusive"))
        as_of = unseen_end - pd.Timedelta(nanoseconds=1)
        frames = {
            channel: self._adapter.get_matrix(
                str(configured[channel]),
                T=as_of,
                keep_ann=True,
            ).sort_index(kind="stable")
            for channel in ("title", "body", "summary")
        }
        first = frames["title"]
        if first.empty:
            raise V4DataError("源 matrix 在 unseen_end 前为空")
        if any(tuple(frame.index) != tuple(first.index) for frame in frames.values()):
            raise V4DataError("全区间 title/body/summary index 不同构")
        ann = pd.to_datetime(first.index.get_level_values("ann_date"))
        actual_start = pd.Timestamp(ann.min())
        actual_end = pd.Timestamp(ann.max())
        train_start = pd.Timestamp(cfg.get(cfg, "data.windows.train_update_start"))
        history_months = int(cfg.get(cfg, "data.windows.history_months"))
        required_start = train_start - pd.DateOffset(months=history_months)
        first_window_ready = actual_start <= required_start
        gap_days = max(0, int((actual_start - required_start).days))
        status = "V4_DATA_COVERAGE_READY" if first_window_ready else "AWAITING_DATA_COVERAGE_DECISION"
        return {
            "schema_version": "v4_data_coverage_audit.v1",
            "config_hash": cfg.config_hash,
            "status": status,
            "required_history_start": required_start.isoformat(),
            "actual_source_start": actual_start.isoformat(),
            "actual_source_end": actual_end.isoformat(),
            "first_train_target_start": train_start.isoformat(),
            "history_months": history_months,
            "first_window_ready": first_window_ready,
            "leading_gap_days": gap_days,
            "source_row_count": len(first),
            "source_matrix_hashes_through_fit_cutoff": dict(self.matrix_bundle(cfg).source_matrix_hashes),
            "automatic_parameter_compromise": False,
        }

    def _select_projection_snapshot(
        self,
        cfg: V4ProjectConfig,
        frame: pd.DataFrame,
    ) -> pd.DataFrame:
        """多快照 catalog 按冻结的静态投影口径降为一行一文档。

        同一份报告可能在多个累计快照里都判为 UNKNOWN，判定理由文本每次不同；
        模型侧的 UNKNOWN 只读目录必须与三个静态 Matrix 用同一口径选快照，
        否则同文档会出现互相冲突的身份。
        """

        self.require_config(cfg)
        working = frame.reset_index(drop=True) if "snapshot_year" in frame.columns else frame
        if "snapshot_year" not in working.columns:
            return working.copy()
        policy = str(cfg.get(cfg, "data.matrix_contract.projection_policy"))
        if policy == "birth_snapshot_primary":
            ascending = True
        elif policy == "final_fit_snapshot_primary":
            ascending = False
        else:
            raise V4DataError(f"未支持的静态投影口径: {policy}")
        working = working.copy()
        working["snapshot_year"] = pd.to_numeric(working["snapshot_year"], errors="raise").astype("int64")
        working["document_id"] = working["document_id"].astype(str)
        return (
            working.sort_values(
                ["snapshot_year", "document_id"],
                ascending=[ascending, True],
                kind="stable",
            )
            .drop_duplicates("document_id", keep="first")
            .reset_index(drop=True)
        )

    def unknown_documents(
        self,
        cfg: V4ProjectConfig,
        *,
        catalog_paths: Sequence[str | Path],
        registry_version: str,
    ) -> tuple[V4UnknownDocument, ...]:
        """从冻结 UNKNOWN catalog 恢复只读正文；不把 UNKNOWN 投影到模型轴。"""

        self.require_config(cfg)
        catalogs: list[pd.DataFrame] = []
        for value in catalog_paths:
            path = Path(value).expanduser().resolve()
            if not path.is_file():
                continue
            frame = pd.read_parquet(path)
            required = {
                "document_id",
                "ann_date",
                "biz_date",
                "content_hash",
                "unknown_reason",
                "value_status",
                "config_hash",
                "topic_registry_version",
            }
            missing = required - set(map(str, frame.columns))
            if missing:
                raise V4DataError(f"UNKNOWN catalog 缺字段 {sorted(missing)}: {path}")
            frame = frame.loc[frame["value_status"].astype(str) == "UNKNOWN"]
            if not frame.empty:
                catalogs.append(self._select_projection_snapshot(cfg, frame))
        if not catalogs:
            return ()
        catalog = pd.concat(catalogs, ignore_index=True)
        accepted = set(accepted_topic_config_hashes(cfg))
        if not set(map(str, catalog["config_hash"].dropna().unique())) <= accepted:
            raise V4DataError("UNKNOWN catalog config_hash 漂移且不在 topic 血缘内")
        if set(map(str, catalog["topic_registry_version"].dropna().unique())) != {str(registry_version)}:
            raise V4DataError("UNKNOWN catalog registry_version 漂移")
        duplicated = catalog["document_id"].astype(str).duplicated(keep=False)
        if bool(duplicated.any()):
            conflicts = []
            for document_id, group in catalog.loc[duplicated].groupby("document_id", sort=True):
                identity = {
                    (
                        str(row.ann_date),
                        str(row.biz_date),
                        str(row.content_hash),
                        str(row.unknown_reason),
                    )
                    for row in group.itertuples(index=False)
                }
                if len(identity) > 1:
                    conflicts.append(str(document_id))
            if conflicts:
                raise V4DataError(f"UNKNOWN catalog 同文档身份冲突: {conflicts[:8]}")
            catalog = catalog.drop_duplicates("document_id", keep="last")

        from .projection import (
            V4ProjectionError,
            load_unknown_catalog_content_hash_amendment,
        )

        try:
            amendments = load_unknown_catalog_content_hash_amendment(cfg)
        except V4ProjectionError as exc:
            raise V4DataError(str(exc)) from exc
        catalog_ids = set(map(str, catalog["document_id"]))
        unknown_amendments = {key[0] for key in amendments} - catalog_ids
        if unknown_amendments:
            raise V4DataError(
                f"UNKNOWN 指纹修订对象不在目录内: {sorted(unknown_amendments)[:8]}"
            )

        unseen_end = pd.Timestamp(cfg.get(cfg, "data.windows.unseen_end_exclusive"))
        as_of = unseen_end - pd.Timedelta(nanoseconds=1)
        configured = cfg.get(cfg, "data.source_matrices")
        frames = {
            channel: self._adapter.get_matrix(
                str(configured[channel]),
                T=as_of,
                keep_ann=True,
            ).sort_index(kind="stable")
            for channel in ("title", "body", "summary")
        }
        first = frames["title"]
        if any(tuple(frame.index) != tuple(first.index) for frame in frames.values()):
            raise V4DataError("恢复 UNKNOWN 时源 matrix 三通道 index 不同构")
        positions: dict[tuple[pd.Timestamp, pd.Timestamp, str], int] = {}
        for position, index in enumerate(first.index):
            key = (
                pd.Timestamp(index[0]),
                pd.Timestamp(index[1]),
                str(index[2]),
            )
            if key in positions:
                raise V4DataError(f"源 matrix UNKNOWN 定位键重复: {key[2]}")
            positions[key] = position

        documents: list[V4UnknownDocument] = []
        for row in catalog.sort_values(["ann_date", "document_id"], kind="stable").itertuples(index=False):
            key = (
                pd.Timestamp(row.ann_date),
                pd.Timestamp(row.biz_date),
                str(row.document_id),
            )
            position = positions.get(key)
            if position is None:
                raise V4DataError(f"UNKNOWN 文档无法回勾源 matrix: {row.document_id}")
            index = tuple(first.index[position])
            title = _single_channel_text("title", index, frames["title"].iloc[position])
            body = _single_channel_text("body", index, frames["body"].iloc[position])
            summary = _single_channel_text("summary", index, frames["summary"].iloc[position])
            content_hash = _hash_text(_canonical_json({"title": title, "body": body, "summary": summary}))
            if content_hash != str(row.content_hash):
                amended = amendments.get(
                    (str(row.document_id), str(row.content_hash))
                )
                if amended is None or content_hash != amended:
                    raise V4DataError(f"UNKNOWN 文档内容 hash 漂移: {row.document_id}")
            documents.append(
                V4UnknownDocument(
                    document_id=str(row.document_id),
                    ann_date=pd.Timestamp(row.ann_date).isoformat(),
                    biz_date=pd.Timestamp(row.biz_date).isoformat(),
                    title=title,
                    body=body,
                    summary=summary,
                    unknown_reason=str(row.unknown_reason),
                    content_hash=content_hash,
                    registry_version=str(registry_version),
                )
            )
        return tuple(documents)

    def output_matrix_audit(self, cfg: V4ProjectConfig) -> dict[str, Any]:
        """审计三个 v4 输出 matrix 的同构、primary-only 与 PIT 合同。"""

        self.require_config(cfg)
        configured = cfg.get(cfg, "data.output_matrices")
        matrix_root = cfg.project_root / ".data" / "matrix"
        metadata_hashes: dict[str, str] = {}
        missing_metadata: list[str] = []
        for channel in ("title", "body", "summary"):
            name = str(configured[channel])
            path = matrix_root / f"{name}.md"
            if not path.is_file():
                missing_metadata.append(str(path))
                continue
            metadata_hashes[channel] = hashlib.sha256(path.read_bytes()).hexdigest()
        if missing_metadata:
            return {
                "schema_version": "v4_output_matrix_audit.v1",
                "config_hash": cfg.config_hash,
                "status": "AWAITING_V4_MATRIX_BUILD",
                "missing_metadata": missing_metadata,
                "metadata_hashes": metadata_hashes,
            }

        unseen_end = pd.Timestamp(cfg.get(cfg, "data.windows.unseen_end_exclusive"))
        as_of = unseen_end - pd.Timedelta(nanoseconds=1)
        frames: dict[str, pd.DataFrame] = {}
        for channel in ("title", "body", "summary"):
            name = str(configured[channel])
            try:
                frames[channel] = self._adapter.get_matrix(
                    name,
                    T=as_of,
                    keep_ann=True,
                ).sort_index(kind="stable")
            except (FileNotFoundError, KeyError, ValueError) as exc:
                return {
                    "schema_version": "v4_output_matrix_audit.v1",
                    "config_hash": cfg.config_hash,
                    "status": "AWAITING_V4_MATRIX_BUILD",
                    "missing_matrix": name,
                    "error": f"{type(exc).__name__}: {exc}",
                    "metadata_hashes": metadata_hashes,
                }
        expected_index = tuple(map(str, cfg.get(cfg, "data.matrix_contract.index_names")))
        expected_axis = tuple(str(item["topic_code"]) for item in cfg.get(cfg, "data.topic_registry.axis"))
        first = frames["title"]
        if first.empty:
            raise V4DataError("v4 output matrix 为空")
        for channel, frame in frames.items():
            if tuple(map(str, frame.index.names)) != expected_index:
                raise V4DataError(f"{channel} v4 index 漂移: {frame.index.names}")
            # matrix 层列序为字典序且无语义；这里只校验列集合，
            # 张量编译端再按 config axis_order 显式重排。
            if set(map(str, frame.columns)) != set(expected_axis):
                raise V4DataError(f"{channel} v4 Topic 列集合漂移: {frame.columns.tolist()}")
            if not frame.index.is_unique:
                raise V4DataError(f"{channel} v4 index 不唯一")
            if tuple(frame.index) != tuple(first.index):
                raise V4DataError(f"{channel} v4 index 与 title 不同构")

        ann = pd.DatetimeIndex(pd.to_datetime(first.index.get_level_values("ann_date")))
        biz = pd.DatetimeIndex(pd.to_datetime(first.index.get_level_values("biz_date")))
        if not ann.equals(biz):
            raise V4DataError("v4 matrix 存在 ann_date != biz_date")
        primary_columns: dict[str, tuple[str | None, ...]] = {}
        nonempty_counts: dict[str, int] = {}
        empty_row_counts: dict[str, int] = {}
        for channel, frame in frames.items():
            primary: list[str | None] = []
            nonempty = 0
            empty_rows = 0
            for index, row in frame.iterrows():
                columns = tuple(str(column) for column, value in row.items() if _text(value))
                if len(columns) > 1:
                    raise V4DataError(f"{channel} 非 primary-only: {index[2]} -> {columns}")
                primary.append(columns[0] if columns else None)
                nonempty += len(columns)
                empty_rows += int(not columns)
            primary_columns[channel] = tuple(primary)
            nonempty_counts[channel] = nonempty
            empty_row_counts[channel] = empty_rows
        # 三通道必须投影到同一个 primary Topic；但源报告本身可能缺正文或缺摘要，
        # config 的 empty_cell_policy=preserve 要求保留空单元格而不是伪造文本，
        # 因此只在"两个通道都有文本"时要求 Topic 一致，并单独统计通道缺文本行。
        channel_only_rows: dict[str, int] = {}
        conflicts: list[str] = []
        for position, document_id in enumerate(map(str, first.index.get_level_values("document_id"))):
            observed = {channel: primary_columns[channel][position] for channel in frames}
            present = {value for value in observed.values() if value is not None}
            if len(present) > 1:
                conflicts.append(f"{document_id}:{sorted(present)}")
        if conflicts:
            raise V4DataError(f"title/body/summary primary Topic 冲突: {conflicts[:8]}")
        for channel in frames:
            channel_only_rows[channel] = sum(
                1
                for position in range(len(first))
                if primary_columns[channel][position] is None
                and any(primary_columns[other][position] is not None for other in frames if other != channel)
            )
        matrix_hashes = {channel: _frame_hash(frame, channel) for channel, frame in frames.items()}
        train_start = pd.Timestamp(cfg.get(cfg, "data.windows.train_update_start"))
        required_start = train_start - pd.DateOffset(months=int(cfg.get(cfg, "data.windows.history_months")))
        return {
            "schema_version": "v4_output_matrix_audit.v1",
            "config_hash": cfg.config_hash,
            "status": ("V4_OUTPUT_MATRIX_READY" if ann.min() <= required_start else "AWAITING_DATA_COVERAGE_DECISION"),
            "row_count": len(first),
            "min_ann_date": pd.Timestamp(ann.min()).isoformat(),
            "max_ann_date": pd.Timestamp(ann.max()).isoformat(),
            "required_history_start": required_start.isoformat(),
            "matrix_hashes": matrix_hashes,
            "metadata_hashes": metadata_hashes,
            "nonempty_cell_counts": nonempty_counts,
            "empty_row_counts": empty_row_counts,
            "channel_missing_text_rows": channel_only_rows,
            "index_names": list(expected_index),
            "topic_axis": list(expected_axis),
            "primary_projection_only": True,
            "ann_equals_biz": True,
        }

    def audit_plan(self, cfg: V4ProjectConfig) -> dict[str, Any]:
        self.require_config(cfg)
        documents = self.train_documents(cfg)
        batch_size = int(cfg.get(cfg, "data.annual_aggregation.batch_documents"))
        years: dict[str, Any] = {}
        cumulative: list[V4Document] = []
        for year in sorted({doc.slice_year for doc in documents}):
            new_documents = sorted(
                (doc for doc in documents if doc.slice_year == year),
                key=lambda doc: (doc.ann_date, doc.document_id),
            )
            cumulative.extend(new_documents)
            cumulative.sort(key=lambda doc: (doc.ann_date, doc.document_id))
            new_qoder_eligible = [doc for doc in new_documents if doc.deterministic_status == "RESEARCH_ELIGIBLE"]
            cumulative_qoder_eligible = [doc for doc in cumulative if doc.deterministic_status == "RESEARCH_ELIGIBLE"]
            new_reasons = Counter(
                doc.deterministic_reason or "none"
                for doc in new_documents
                if doc.deterministic_status != "RESEARCH_ELIGIBLE"
            )
            cumulative_reasons = Counter(
                doc.deterministic_reason or "none"
                for doc in cumulative
                if doc.deterministic_status != "RESEARCH_ELIGIBLE"
            )
            new_payload = [(doc.document_id, doc.ann_date, doc.content_hash) for doc in new_documents]
            cumulative_payload = [(doc.document_id, doc.ann_date, doc.content_hash) for doc in cumulative]
            years[str(year)] = {
                "snapshot_year": year,
                "new_document_count": len(new_documents),
                "cumulative_document_count": len(cumulative),
                "new_qoder_eligible_count": len(new_qoder_eligible),
                "cumulative_qoder_eligible_count": len(cumulative_qoder_eligible),
                "new_deterministic_noise_count": sum(doc.deterministic_status == "DROP_NOISE" for doc in new_documents),
                "cumulative_deterministic_noise_count": sum(
                    doc.deterministic_status == "DROP_NOISE" for doc in cumulative
                ),
                "new_deterministic_unknown_count": sum(doc.deterministic_status == "UNKNOWN" for doc in new_documents),
                "cumulative_deterministic_unknown_count": sum(
                    doc.deterministic_status == "UNKNOWN" for doc in cumulative
                ),
                "batch_count": math.ceil(len(cumulative_qoder_eligible) / batch_size),
                "new_document_hash": _hash_text(_canonical_json(new_payload)),
                "cumulative_document_hash": _hash_text(_canonical_json(cumulative_payload)),
                "new_deterministic_reason_counts": dict(sorted(new_reasons.items())),
                "cumulative_deterministic_reason_counts": dict(sorted(cumulative_reasons.items())),
            }
        bundle = self.matrix_bundle(cfg)
        return {
            "schema_version": "annual_topic_audit_plan.v2",
            "config_hash": cfg.config_hash,
            "clustering_mode": cfg.get(cfg, "data.topic_registry.clustering_mode"),
            "snapshot_mapping_key": list(cfg.get(cfg, "data.topic_registry.snapshot_mapping_key")),
            "fit_cutoff": cfg.get(cfg, "data.topic_registry.fit_cutoff"),
            "source_matrix_hashes": dict(bundle.source_matrix_hashes),
            "unique_document_count": len(documents),
            "snapshot_assignment_count": sum(item["cumulative_document_count"] for item in years.values()),
            "years": years,
        }

    def _deterministic_gate(
        self,
        cfg: V4ProjectConfig,
        title: str,
    ) -> tuple[str, str | None]:
        self.require_config(cfg)
        normalized = _normalize_title(title)
        weekly = tuple(
            _normalize_title(str(value))
            for value in cfg.get(
                cfg,
                "data.topic_registry.noise.weekly_work_title_substrings",
            )
        )
        if any(pattern in normalized for pattern in weekly):
            return "DROP_NOISE", "weekly_work_report"
        deterministic = tuple(
            _normalize_title(str(value))
            for value in cfg.get(
                cfg,
                "data.topic_registry.noise.deterministic_noise_titles",
            )
        )
        if any(pattern == normalized for pattern in deterministic):
            return "DROP_NOISE", "deterministic_noise_title"
        return "RESEARCH_ELIGIBLE", None

    def _document_digest(
        self,
        cfg: V4ProjectConfig,
        *,
        title: str,
        body: str,
        summary: str,
    ) -> str:
        self.require_config(cfg)
        total_limit = int(cfg.get(cfg, "data.annual_aggregation.max_document_digest_chars"))
        section_limit = int(cfg.get(cfg, "data.annual_aggregation.max_section_digest_chars"))
        body_limit = int(cfg.get(cfg, "data.annual_aggregation.body_fallback_chars"))
        blocks = [f"标题：{title or '[缺标题]'}"]
        payload: Any = None
        if summary:
            try:
                payload = json.loads(summary)
            except json.JSONDecodeError:
                payload = None
        section_order = (
            "primary_request_and_intent",
            "key_market_concepts_and_regime",
            "core_conflicts",
            "causal_logic_and_problem_solving",
            "conclusions_and_market_mapping",
            "errors_revisions_invalidations_and_pending_questions",
            "current_state_provenance_and_handoff",
        )
        ignored = frozenset(
            {
                "source_span_ids",
                "source_span_index",
                "evidence_refs",
                "causal_chain_refs",
                "conflict_refs",
                "provenance",
            }
        )
        if isinstance(payload, Mapping):
            for key in section_order:
                if key not in payload:
                    continue
                strings = _flatten_strings(payload[key], ignored_keys=ignored)
                if not strings:
                    continue
                text = _head_tail("；".join(dict.fromkeys(strings)), section_limit)
                blocks.append(f"{key}：{text}")
        if len(blocks) == 1 and body:
            blocks.append("正文摘录：" + _head_tail(body, body_limit))
        return _head_tail("\n".join(blocks), total_limit)


__all__ = [
    "V4DataError",
    "V4DataManager",
    "V4Document",
    "V4DocumentSlice",
    "V4MatrixBundle",
]
