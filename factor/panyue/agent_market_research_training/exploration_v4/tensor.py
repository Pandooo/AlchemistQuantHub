"""三个同构 matrix 到 X/Y Tensor Handle 的确定性编译与 PIT 工具。"""

from __future__ import annotations

import hashlib
import json
import threading
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import pandas as pd

from quant_core.matrix import MatrixAdapter

from .config import V4ConfigBound, V4ProjectConfig
from .contracts import (
    V4ContractError,
    V4FeatureTensor,
    V4TargetCell,
    V4TargetTensor,
    V4TensorCell,
    V4UnknownDocument,
    V4WindowSpec,
)


class V4TensorError(V4ContractError):
    """文档 matrix 轴、PIT、通道或 Tensor shape 不闭合。"""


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


def _timestamp(value: str, *, label: str) -> pd.Timestamp:
    try:
        result = pd.Timestamp(value)
    except (TypeError, ValueError) as exc:
        raise V4TensorError(f"{label} 不是合法时间: {value!r}") from exc
    if result.tzinfo is not None:
        result = result.tz_convert(None)
    return result


def _topic_axis(cfg: V4ProjectConfig) -> tuple[str, ...]:
    return tuple(
        str(item["topic_code"])
        for item in cfg.get(cfg, "data.topic_registry.axis")
    )


def _topic_labels(cfg: V4ProjectConfig) -> Mapping[str, str]:
    return {
        str(item["topic_code"]): str(item["label"])
        for item in cfg.get(cfg, "data.topic_registry.axis")
    }


@dataclass(frozen=True)
class V4TensorFrames:
    title: pd.DataFrame
    body: pd.DataFrame
    summary: pd.DataFrame


class V4FeatureTensorCompiler(V4ConfigBound):
    """只从 MatrixAdapter 读取 v4 matrix，并编译隔离的 X 与 Y。"""

    def __init__(
        self,
        cfg: V4ProjectConfig,
        *,
        adapter: MatrixAdapter | None = None,
    ) -> None:
        super().__init__(cfg)
        self._adapter = adapter if adapter is not None else MatrixAdapter()

    def compile_student(
        self,
        cfg: V4ProjectConfig,
        window: V4WindowSpec,
    ) -> V4FeatureTensor:
        self.require_config(cfg)
        target_start = _timestamp(window.target_start, label="target_start")
        frames = self._load_frames(cfg, target_start - pd.Timedelta(nanoseconds=1))
        return self.compile_student_from_frames(cfg, window, frames)

    def compile_target(
        self,
        cfg: V4ProjectConfig,
        window: V4WindowSpec,
    ) -> V4TargetTensor:
        self.require_config(cfg)
        target_end = _timestamp(
            window.target_end_exclusive,
            label="target_end_exclusive",
        )
        frames = self._load_frames(cfg, target_end - pd.Timedelta(nanoseconds=1))
        return self.compile_target_from_frames(cfg, window, frames)

    def compile_student_from_frames(
        self,
        cfg: V4ProjectConfig,
        window: V4WindowSpec,
        frames: V4TensorFrames,
        *,
        unknown_content_hashes: Sequence[str] = (),
    ) -> V4FeatureTensor:
        self.require_config(cfg)
        axis = self._validate_frames(cfg, frames)
        history_start = _timestamp(window.history_start, label="history_start")
        target_start = _timestamp(window.target_start, label="target_start")
        records = self._records(cfg, frames)
        selected = [
            record
            for record in records
            if history_start <= record["ann_date"] < target_start
        ]
        by_topic: dict[str, list[dict[str, Any]]] = {code: [] for code in axis}
        for record in selected:
            by_topic[record["topic_code"]].append(record)
        for values in by_topic.values():
            values.sort(key=lambda item: (-item["ann_date"].value, item["document_id"]))
        width = max((len(values) for values in by_topic.values()), default=0)
        cells: list[V4TensorCell] = []
        mask: list[tuple[int, ...]] = []
        for report_index in range(width):
            mask_row: list[int] = []
            for topic_code in axis:
                values = by_topic[topic_code]
                if report_index >= len(values):
                    mask_row.append(0)
                    continue
                record = values[report_index]
                mask_row.append(1)
                cells.append(
                    V4TensorCell(
                        topic_code=topic_code,
                        report_no=report_index + 1,
                        document_id=record["document_id"],
                        ann_date=record["ann_date"].isoformat(),
                        body=record["fused_body"],
                        summary=record["summary"],
                        body_hash=_hash_text(record["fused_body"]),
                        summary_hash=_hash_text(record["summary"]),
                    )
                )
            mask.append(tuple(mask_row))
        payload = {
            "window_id": window.window_id,
            "topic_axis": list(axis),
            "shape": [2, width, len(axis)],
            "cells": [
                {
                    "topic_code": cell.topic_code,
                    "report_no": cell.report_no,
                    "document_id": cell.document_id,
                    "ann_date": cell.ann_date,
                    "body_hash": cell.body_hash,
                    "summary_hash": cell.summary_hash,
                }
                for cell in cells
            ],
            "mask": [list(row) for row in mask],
            "unknown_content_hashes": sorted(set(map(str, unknown_content_hashes))),
        }
        return V4FeatureTensor(
            window=window,
            topic_axis=axis,
            cells=tuple(cells),
            mask=tuple(mask),
            shape=(2, width, len(axis)),
            tensor_hash=_hash_text(_canonical_json(payload)),
            unknown_content_hashes=tuple(
                sorted(set(map(str, unknown_content_hashes)))
            ),
        )

    def compile_target_from_frames(
        self,
        cfg: V4ProjectConfig,
        window: V4WindowSpec,
        frames: V4TensorFrames,
    ) -> V4TargetTensor:
        self.require_config(cfg)
        axis = self._validate_frames(cfg, frames)
        target_start = _timestamp(window.target_start, label="target_start")
        target_end = _timestamp(
            window.target_end_exclusive,
            label="target_end_exclusive",
        )
        records = self._records(cfg, frames)
        by_topic: dict[str, list[dict[str, Any]]] = {code: [] for code in axis}
        for record in records:
            if target_start <= record["ann_date"] < target_end:
                by_topic[record["topic_code"]].append(record)
        cells: list[V4TargetCell] = []
        mask: list[int] = []
        for topic_code in axis:
            candidates = sorted(
                by_topic[topic_code],
                key=lambda item: (-item["ann_date"].value, item["document_id"]),
            )
            if not candidates:
                mask.append(0)
                continue
            record = candidates[0]
            mask.append(1)
            cells.append(
                V4TargetCell(
                    topic_code=topic_code,
                    document_id=record["document_id"],
                    ann_date=record["ann_date"].isoformat(),
                    body=record["fused_body"],
                    summary=record["summary"],
                    body_hash=_hash_text(record["fused_body"]),
                    summary_hash=_hash_text(record["summary"]),
                )
            )
        payload = {
            "window_id": window.window_id,
            "topic_axis": list(axis),
            "shape": [2, 1, len(axis)],
            "cells": [
                {
                    "topic_code": cell.topic_code,
                    "document_id": cell.document_id,
                    "ann_date": cell.ann_date,
                    "body_hash": cell.body_hash,
                    "summary_hash": cell.summary_hash,
                }
                for cell in cells
            ],
            "mask": mask,
        }
        return V4TargetTensor(
            window=window,
            topic_axis=axis,
            cells=tuple(cells),
            mask=tuple(mask),
            shape=(2, 1, len(axis)),
            tensor_hash=_hash_text(_canonical_json(payload)),
        )

    def _load_frames(
        self,
        cfg: V4ProjectConfig,
        as_of: pd.Timestamp,
    ) -> V4TensorFrames:
        self.require_config(cfg)
        names = cfg.get(cfg, "data.output_matrices")
        axis = _topic_axis(cfg)
        loaded: dict[str, pd.DataFrame] = {}
        for channel in ("title", "body", "summary"):
            frame = self._adapter.get_matrix(
                str(names[channel]),
                T=as_of,
                keep_ann=True,
            ).sort_index(kind="stable")
            # matrix 层按列名字典序落盘/读回，列顺序无语义；
            # 张量轴序由 config 的 axis_order 决定，这里显式重排。
            if set(map(str, frame.columns)) != set(axis):
                raise V4TensorError(f"{channel} Topic 列集合与冻结八轴不一致")
            loaded[channel] = frame.reindex(columns=list(axis))
        return V4TensorFrames(**loaded)

    def _validate_frames(
        self,
        cfg: V4ProjectConfig,
        frames: V4TensorFrames,
    ) -> tuple[str, ...]:
        self.require_config(cfg)
        axis = _topic_axis(cfg)
        expected_index = tuple(
            map(str, cfg.get(cfg, "data.matrix_contract.index_names"))
        )
        values = (frames.title, frames.body, frames.summary)
        first_index = tuple(values[0].index)
        for channel, frame in zip(("title", "body", "summary"), values, strict=True):
            if tuple(map(str, frame.index.names)) != expected_index:
                raise V4TensorError(f"{channel} index 合同漂移")
            if not frame.index.is_unique:
                raise V4TensorError(f"{channel} index 不唯一")
            if tuple(map(str, frame.columns)) != axis:
                raise V4TensorError(f"{channel} Topic axis 漂移")
            if tuple(frame.index) != first_index:
                raise V4TensorError("title/body/summary index 不同构")
        return axis

    def _records(
        self,
        cfg: V4ProjectConfig,
        frames: V4TensorFrames,
    ) -> list[dict[str, Any]]:
        self.require_config(cfg)
        labels = _topic_labels(cfg)
        records: list[dict[str, Any]] = []
        for position, index in enumerate(frames.body.index):
            title_row = frames.title.iloc[position]
            body_row = frames.body.iloc[position]
            summary_row = frames.summary.iloc[position]
            populated = {
                str(column)
                for row in (title_row, body_row, summary_row)
                for column, value in row.items()
                if _text(value)
            }
            if not populated:
                continue
            if len(populated) != 1:
                raise V4TensorError(
                    f"文档 primary Topic 不唯一: document_id={index[2]}"
                )
            topic_code = next(iter(populated))
            title = _text(title_row[topic_code])
            body = _text(body_row[topic_code])
            summary = _text(summary_row[topic_code])
            if not body or not summary:
                raise V4TensorError(
                    f"正文/八段缺失: document_id={index[2]}, topic={topic_code}"
                )
            ann_date = pd.Timestamp(index[0])
            biz_date = pd.Timestamp(index[1])
            if ann_date != biz_date:
                raise V4TensorError(f"ann_date != biz_date: {index[2]}")
            header = f"[{labels[topic_code]}]*[{title}]*[{ann_date:%Y-%m-%d}]"
            records.append(
                {
                    "topic_code": topic_code,
                    "document_id": str(index[2]),
                    "ann_date": ann_date,
                    "fused_body": f"{header}\n\n{body}",
                    "summary": summary,
                }
            )
        return records


class V4TensorTool(V4ConfigBound):
    """只暴露当前 X Handle 的可寻址 cell，并记录完整 coverage。"""

    def __init__(
        self,
        cfg: V4ProjectConfig,
        tensor: V4FeatureTensor,
        *,
        unknown_documents: Sequence[V4UnknownDocument] = (),
    ) -> None:
        super().__init__(cfg)
        self._tensor = tensor
        self._cells = {
            (cell.topic_code, cell.report_no): cell for cell in tensor.cells
        }
        self._by_document = {cell.document_id: cell for cell in tensor.cells}
        boundary = _timestamp(tensor.window.target_start, label="target_start")
        self._unknown = {
            item.document_id: item
            for item in unknown_documents
            if _timestamp(item.ann_date, label="unknown.ann_date") < boundary
        }
        self._events: list[dict[str, Any]] = []
        self._lock = threading.Lock()

    def catalog(self, cfg: V4ProjectConfig) -> dict[str, Any]:
        self.require_config(cfg)
        counts = {
            topic_code: sum(
                1 for cell in self._tensor.cells if cell.topic_code == topic_code
            )
            for topic_code in self._tensor.topic_axis
        }
        return {
            "schema_version": "feature_tensor_handle.v4",
            "window_id": self._tensor.window.window_id,
            "history_start": self._tensor.window.history_start,
            "target_start": self._tensor.window.target_start,
            "shape": list(self._tensor.shape),
            "topic_axis": list(self._tensor.topic_axis),
            "report_counts": counts,
            "tensor_hash": self._tensor.tensor_hash,
            "available_tools": [
                "list_reports",
                "read_cell",
                "search_tensor",
                "read_timeline",
                "read_document",
                "coverage_status",
                "list_unknown_reports",
                "search_unknown",
                "read_unknown_document",
                "unknown_coverage_status",
            ],
        }

    def workspace_snapshot(self, cfg: V4ProjectConfig) -> dict[str, Any]:
        """物化给隔离节点的只读 X/UNKNOWN 快照，不含任何 Y 信息。"""

        self.require_config(cfg)
        cells = [
            {
                "topic_code": cell.topic_code,
                "report_no": cell.report_no,
                "document_id": cell.document_id,
                "ann_date": cell.ann_date,
                "body": cell.body,
                "summary": cell.summary,
                "body_hash": cell.body_hash,
                "summary_hash": cell.summary_hash,
            }
            for cell in sorted(
                self._tensor.cells,
                key=lambda item: (
                    item.topic_code,
                    item.report_no,
                    item.document_id,
                ),
            )
        ]
        unknown = [
            {
                "document_id": item.document_id,
                "ann_date": item.ann_date,
                "biz_date": item.biz_date,
                "title": item.title,
                "body": item.body,
                "summary": item.summary,
                "unknown_reason": item.unknown_reason,
                "content_hash": item.content_hash,
                "registry_version": item.registry_version,
            }
            for item in sorted(
                self._unknown.values(),
                key=lambda value: (value.ann_date, value.document_id),
            )
        ]
        payload = {
            "schema_version": "feature_tensor_workspace_snapshot.v4",
            "config_hash": cfg.config_hash,
            "window": {
                "window_id": self._tensor.window.window_id,
                "history_start": self._tensor.window.history_start,
                "target_start": self._tensor.window.target_start,
            },
            "topic_axis": list(self._tensor.topic_axis),
            "tensor_hash": self._tensor.tensor_hash,
            "cells": cells,
            "unknown_documents": unknown,
        }
        payload["snapshot_hash"] = _hash_text(_canonical_json(payload))
        return payload

    def list_reports(
        self,
        cfg: V4ProjectConfig,
        topic_code: str,
    ) -> tuple[dict[str, Any], ...]:
        self.require_config(cfg)
        self._require_topic(topic_code)
        result = tuple(
            {
                "report_no": cell.report_no,
                "document_id": cell.document_id,
                "ann_date": cell.ann_date,
                "body_hash": cell.body_hash,
                "summary_hash": cell.summary_hash,
            }
            for cell in self._tensor.cells
            if cell.topic_code == topic_code
        )
        self._record("list_reports", {"topic_code": topic_code}, result)
        return result

    def read_cell(
        self,
        cfg: V4ProjectConfig,
        topic_code: str,
        report_no: int,
        channel: str,
    ) -> dict[str, Any]:
        self.require_config(cfg)
        if channel not in {"body", "summary"}:
            raise V4TensorError("channel 只能为 body/summary")
        cell = self._cells.get((topic_code, int(report_no)))
        if cell is None:
            raise V4TensorError("Tensor cell 不存在")
        value = cell.body if channel == "body" else cell.summary
        result = {
            "topic_code": topic_code,
            "report_no": report_no,
            "channel": channel,
            "document_id": cell.document_id,
            "ann_date": cell.ann_date,
            "content": value,
            "content_hash": _hash_text(value),
        }
        self._record(
            "read_cell",
            {"topic_code": topic_code, "report_no": report_no, "channel": channel},
            result,
        )
        return result

    def search_tensor(
        self,
        cfg: V4ProjectConfig,
        query: str,
        topic_codes: Sequence[str],
        channels: Sequence[str],
    ) -> tuple[dict[str, Any], ...]:
        self.require_config(cfg)
        needle = query.casefold().strip()
        if not needle:
            raise V4TensorError("query 不能为空")
        selected_topics = tuple(map(str, topic_codes)) or self._tensor.topic_axis
        selected_channels = tuple(map(str, channels)) or ("body", "summary")
        for topic_code in selected_topics:
            self._require_topic(topic_code)
        if any(channel not in {"body", "summary"} for channel in selected_channels):
            raise V4TensorError("channels 只能包含 body/summary")
        result: list[dict[str, Any]] = []
        for cell in self._tensor.cells:
            if cell.topic_code not in selected_topics:
                continue
            for channel in selected_channels:
                content = cell.body if channel == "body" else cell.summary
                if needle in content.casefold():
                    result.append(
                        {
                            "topic_code": cell.topic_code,
                            "report_no": cell.report_no,
                            "document_id": cell.document_id,
                            "ann_date": cell.ann_date,
                            "channel": channel,
                            "content_hash": _hash_text(content),
                        }
                    )
        output = tuple(result)
        self._record(
            "search_tensor",
            {
                "query_hash": _hash_text(query),
                "topic_codes": list(selected_topics),
                "channels": list(selected_channels),
            },
            output,
        )
        return output

    def read_document(
        self,
        cfg: V4ProjectConfig,
        document_id: str,
    ) -> dict[str, Any]:
        self.require_config(cfg)
        cell = self._by_document.get(str(document_id))
        if cell is None:
            raise V4TensorError("document_id 不在当前 X Handle")
        result = {
            "document_id": cell.document_id,
            "ann_date": cell.ann_date,
            "topic_code": cell.topic_code,
            "body": cell.body,
            "summary": cell.summary,
            "body_hash": cell.body_hash,
            "summary_hash": cell.summary_hash,
        }
        self._record("read_document", {"document_id": document_id}, result)
        return result

    def read_timeline(
        self,
        cfg: V4ProjectConfig,
        start: str,
        end: str,
        topic_codes: Sequence[str],
    ) -> tuple[dict[str, Any], ...]:
        self.require_config(cfg)
        start_ts = _timestamp(start, label="timeline.start")
        end_ts = _timestamp(end, label="timeline.end")
        target_start = _timestamp(
            self._tensor.window.target_start,
            label="target_start",
        )
        if end_ts > target_start:
            raise V4TensorError("timeline 越过 target_start")
        selected = tuple(map(str, topic_codes)) or self._tensor.topic_axis
        output = tuple(
            {
                "topic_code": cell.topic_code,
                "report_no": cell.report_no,
                "document_id": cell.document_id,
                "ann_date": cell.ann_date,
                "body_hash": cell.body_hash,
                "summary_hash": cell.summary_hash,
            }
            for cell in sorted(
                self._tensor.cells,
                key=lambda item: (item.ann_date, item.document_id),
            )
            if cell.topic_code in selected
            and start_ts <= _timestamp(cell.ann_date, label="cell.ann_date") < end_ts
        )
        self._record(
            "read_timeline",
            {"start": start, "end": end, "topic_codes": list(selected)},
            output,
        )
        return output

    def list_unknown_reports(
        self,
        cfg: V4ProjectConfig,
        start: str,
        end: str,
    ) -> tuple[dict[str, Any], ...]:
        self.require_config(cfg)
        start_ts = _timestamp(start, label="unknown.start")
        end_ts = _timestamp(end, label="unknown.end")
        self._require_unknown_boundary(end_ts)
        output = tuple(
            {
                "document_id": item.document_id,
                "ann_date": item.ann_date,
                "title": item.title,
                "unknown_reason": item.unknown_reason,
                "content_hash": item.content_hash,
            }
            for item in sorted(
                self._unknown.values(),
                key=lambda value: (value.ann_date, value.document_id),
            )
            if start_ts <= _timestamp(item.ann_date, label="unknown.ann_date") < end_ts
        )
        self._record("list_unknown_reports", {"start": start, "end": end}, output)
        return output

    def search_unknown(
        self,
        cfg: V4ProjectConfig,
        query: str,
        start: str,
        end: str,
    ) -> tuple[dict[str, Any], ...]:
        self.require_config(cfg)
        needle = query.casefold().strip()
        if not needle:
            raise V4TensorError("UNKNOWN query 不能为空")
        catalog = self.list_unknown_reports(cfg, start, end)
        allowed = {item["document_id"] for item in catalog}
        output = tuple(
            {
                "document_id": item.document_id,
                "ann_date": item.ann_date,
                "title": item.title,
                "content_hash": item.content_hash,
            }
            for item in self._unknown.values()
            if item.document_id in allowed
            and needle in f"{item.title}\n{item.body}\n{item.summary}".casefold()
        )
        self._record(
            "search_unknown",
            {"query_hash": _hash_text(query), "start": start, "end": end},
            output,
        )
        return output

    def read_unknown_document(
        self,
        cfg: V4ProjectConfig,
        document_id: str,
    ) -> dict[str, Any]:
        self.require_config(cfg)
        item = self._unknown.get(str(document_id))
        if item is None:
            raise V4TensorError("UNKNOWN document 不存在或越过 PIT")
        result = {
            "document_id": item.document_id,
            "ann_date": item.ann_date,
            "biz_date": item.biz_date,
            "title": item.title,
            "body": item.body,
            "summary": item.summary,
            "unknown_reason": item.unknown_reason,
            "content_hash": item.content_hash,
            "registry_version": item.registry_version,
        }
        self._record("read_unknown_document", {"document_id": document_id}, result)
        return result

    def coverage_status(self, cfg: V4ProjectConfig) -> dict[str, Any]:
        self.require_config(cfg)
        with self._lock:
            events = tuple(self._events)
        read_ids = {
            event["arguments"].get("document_id")
            for event in events
            if event["tool"] in {"read_document", "read_unknown_document"}
        }
        return {
            "event_count": len(events),
            "event_hash": _hash_text(_canonical_json(events)),
            "read_document_count": len({value for value in read_ids if value}),
            "events": events,
        }

    def unknown_coverage_status(self, cfg: V4ProjectConfig) -> dict[str, Any]:
        self.require_config(cfg)
        with self._lock:
            events = tuple(
                event for event in self._events if "unknown" in event["tool"]
            )
        return {
            "event_count": len(events),
            "event_hash": _hash_text(_canonical_json(events)),
            "events": events,
        }

    def _require_topic(self, topic_code: str) -> None:
        if topic_code not in self._tensor.topic_axis:
            raise V4TensorError(f"未知 Topic: {topic_code}")

    def _require_unknown_boundary(self, end_ts: pd.Timestamp) -> None:
        target_start = _timestamp(
            self._tensor.window.target_start,
            label="target_start",
        )
        if end_ts > target_start:
            raise V4TensorError("UNKNOWN 查询越过 target_start")

    def _record(self, tool: str, arguments: Any, result: Any) -> None:
        event = {
            "tool": tool,
            "arguments": arguments,
            "result_hash": _hash_text(_canonical_json(result)),
        }
        with self._lock:
            self._events.append(event)


__all__ = [
    "V4FeatureTensorCompiler",
    "V4TensorError",
    "V4TensorFrames",
    "V4TensorTool",
]
