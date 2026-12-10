"""隔离 Codex workspace 内运行的无依赖、只读 TensorTool CLI。"""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime
from pathlib import Path
from typing import Any


class TensorToolCliError(RuntimeError):
    pass


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _hash(value: Any) -> str:
    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _time(value: str) -> datetime:
    normalized = str(value).replace("Z", "+00:00")
    return datetime.fromisoformat(normalized)


def _load(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    expected = str(value.pop("snapshot_hash", ""))
    if value.get("schema_version") != "feature_tensor_workspace_snapshot.v4":
        raise TensorToolCliError("snapshot schema_version 非法")
    if expected != _hash(value):
        raise TensorToolCliError("snapshot_hash 漂移")
    return {**value, "snapshot_hash": expected}


def _require_topic(snapshot: dict[str, Any], topic_code: str) -> None:
    if topic_code not in snapshot["topic_axis"]:
        raise TensorToolCliError("未知 Topic")


def _require_before_target(snapshot: dict[str, Any], value: str) -> None:
    if _time(value) > _time(snapshot["window"]["target_start"]):
        raise TensorToolCliError("查询越过 target_start")


def _cells(snapshot: dict[str, Any]) -> list[dict[str, Any]]:
    return list(snapshot.get("cells") or ())


def _unknown(snapshot: dict[str, Any]) -> list[dict[str, Any]]:
    return list(snapshot.get("unknown_documents") or ())


def _run(snapshot: dict[str, Any], args: argparse.Namespace) -> Any:
    command = args.command
    if command == "list_reports":
        _require_topic(snapshot, args.topic_code)
        return [
            {
                key: item[key]
                for key in (
                    "report_no",
                    "document_id",
                    "ann_date",
                    "body_hash",
                    "summary_hash",
                )
            }
            for item in _cells(snapshot)
            if item["topic_code"] == args.topic_code
        ]
    if command == "read_cell":
        _require_topic(snapshot, args.topic_code)
        if args.channel not in {"body", "summary"}:
            raise TensorToolCliError("channel 只能为 body/summary")
        match = next(
            (
                item
                for item in _cells(snapshot)
                if item["topic_code"] == args.topic_code and int(item["report_no"]) == int(args.report_no)
            ),
            None,
        )
        if match is None:
            raise TensorToolCliError("Tensor cell 不存在")
        content = str(match[args.channel])
        return {
            "topic_code": args.topic_code,
            "report_no": int(args.report_no),
            "channel": args.channel,
            "document_id": match["document_id"],
            "ann_date": match["ann_date"],
            "content": content,
            "content_hash": hashlib.sha256(content.encode("utf-8")).hexdigest(),
        }
    if command == "search_tensor":
        needle = args.query.casefold().strip()
        if not needle:
            raise TensorToolCliError("query 不能为空")
        topics = args.topic_code or list(snapshot["topic_axis"])
        channels = args.channel or ["body", "summary"]
        for topic_code in topics:
            _require_topic(snapshot, topic_code)
        if any(channel not in {"body", "summary"} for channel in channels):
            raise TensorToolCliError("channel 只能为 body/summary")
        rows = []
        for item in _cells(snapshot):
            if item["topic_code"] not in topics:
                continue
            for channel in channels:
                content = str(item[channel])
                if needle in content.casefold():
                    rows.append(
                        {
                            "topic_code": item["topic_code"],
                            "report_no": item["report_no"],
                            "document_id": item["document_id"],
                            "ann_date": item["ann_date"],
                            "channel": channel,
                            "content_hash": hashlib.sha256(content.encode("utf-8")).hexdigest(),
                        }
                    )
        return rows
    if command == "read_timeline":
        _require_before_target(snapshot, args.end)
        topics = args.topic_code or list(snapshot["topic_axis"])
        for topic_code in topics:
            _require_topic(snapshot, topic_code)
        start = _time(args.start)
        end = _time(args.end)
        return [
            {
                key: item[key]
                for key in (
                    "topic_code",
                    "report_no",
                    "document_id",
                    "ann_date",
                    "body_hash",
                    "summary_hash",
                )
            }
            for item in sorted(
                _cells(snapshot),
                key=lambda row: (row["ann_date"], row["document_id"]),
            )
            if item["topic_code"] in topics and start <= _time(item["ann_date"]) < end
        ]
    if command == "read_document":
        match = next(
            (item for item in _cells(snapshot) if item["document_id"] == args.document_id),
            None,
        )
        if match is None:
            raise TensorToolCliError("document_id 不在当前 X Handle")
        return match
    if command == "list_unknown_reports":
        _require_before_target(snapshot, args.end)
        start = _time(args.start)
        end = _time(args.end)
        return [
            {
                key: item[key]
                for key in (
                    "document_id",
                    "ann_date",
                    "title",
                    "unknown_reason",
                    "content_hash",
                )
            }
            for item in _unknown(snapshot)
            if start <= _time(item["ann_date"]) < end
        ]
    if command == "search_unknown":
        _require_before_target(snapshot, args.end)
        needle = args.query.casefold().strip()
        if not needle:
            raise TensorToolCliError("UNKNOWN query 不能为空")
        start = _time(args.start)
        end = _time(args.end)
        return [
            {key: item[key] for key in ("document_id", "ann_date", "title", "content_hash")}
            for item in _unknown(snapshot)
            if start <= _time(item["ann_date"]) < end
            and needle in f"{item['title']}\n{item['body']}\n{item['summary']}".casefold()
        ]
    if command == "read_unknown_document":
        match = next(
            (item for item in _unknown(snapshot) if item["document_id"] == args.document_id),
            None,
        )
        if match is None:
            raise TensorToolCliError("UNKNOWN document 不存在")
        return match
    if command in {"coverage_status", "unknown_coverage_status"}:
        return {"delegated_to_runtime_audit": True}
    raise TensorToolCliError(f"未知 command: {command}")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--snapshot",
        type=Path,
        default=Path("input/tensor_snapshot.json"),
    )
    parser.add_argument(
        "--ledger",
        type=Path,
        default=Path("audit/tensor_tool_events.jsonl"),
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    item = subparsers.add_parser("list_reports")
    item.add_argument("--topic-code", required=True)
    item = subparsers.add_parser("read_cell")
    item.add_argument("--topic-code", required=True)
    item.add_argument("--report-no", type=int, required=True)
    item.add_argument("--channel", required=True)
    item = subparsers.add_parser("search_tensor")
    item.add_argument("--query", required=True)
    item.add_argument("--topic-code", action="append", default=[])
    item.add_argument("--channel", action="append", default=[])
    item = subparsers.add_parser("read_timeline")
    item.add_argument("--start", required=True)
    item.add_argument("--end", required=True)
    item.add_argument("--topic-code", action="append", default=[])
    item = subparsers.add_parser("read_document")
    item.add_argument("--document-id", required=True)
    item = subparsers.add_parser("list_unknown_reports")
    item.add_argument("--start", required=True)
    item.add_argument("--end", required=True)
    item = subparsers.add_parser("search_unknown")
    item.add_argument("--query", required=True)
    item.add_argument("--start", required=True)
    item.add_argument("--end", required=True)
    item = subparsers.add_parser("read_unknown_document")
    item.add_argument("--document-id", required=True)
    subparsers.add_parser("coverage_status")
    subparsers.add_parser("unknown_coverage_status")
    return parser


def _audit_arguments(args: argparse.Namespace) -> dict[str, Any]:
    safe: dict[str, Any] = {}
    for key, value in vars(args).items():
        if key in {"snapshot", "ledger", "command"} or value in (None, [], ""):
            continue
        if key == "query":
            safe["query_hash"] = _hash(str(value))
        elif isinstance(value, Path):
            continue
        else:
            safe[key] = value
    return safe


def _coverage_fields(
    command: str,
    args: argparse.Namespace,
    result: Any,
) -> dict[str, Any]:
    if isinstance(result, list):
        items = [item for item in result if isinstance(item, dict)]
    elif isinstance(result, dict):
        items = [result]
    else:
        items = []
    arguments = _audit_arguments(args)
    raw_topic_codes = arguments.get("topic_code")
    argument_topics = raw_topic_codes if isinstance(raw_topic_codes, list) else [raw_topic_codes]
    topic_codes = {
        str(value)
        for value in (
            *argument_topics,
            *(item.get("topic_code") for item in items),
        )
        if value is not None and str(value).strip()
    }
    returned_document_ids = {
        str(item["document_id"])
        for item in items
        if item.get("document_id") is not None and str(item.get("document_id")).strip()
    }
    content_tools = {"read_cell", "read_document", "read_unknown_document"}
    content_document_ids = returned_document_ids if command in content_tools else set()
    cell_keys = {
        _canonical_json(
            {
                key: item[key]
                for key in (
                    "topic_code",
                    "report_no",
                    "document_id",
                    "channel",
                )
                if item.get(key) is not None
            }
        )
        for item in items
        if item.get("document_id") is not None
    }
    return {
        "arguments": arguments,
        "topic_codes": sorted(topic_codes),
        "returned_document_ids": sorted(returned_document_ids),
        "content_document_ids": sorted(content_document_ids),
        "cell_keys": sorted(cell_keys),
        "result_count": len(items),
    }


def main() -> int:
    args = _parser().parse_args()
    snapshot = _load(args.snapshot)
    result = _run(snapshot, args)
    coverage = _coverage_fields(args.command, args, result)
    event = {
        "schema_version": "tensor_tool_event.v4",
        "tool": args.command,
        "arguments_hash": _hash({key: value for key, value in vars(args).items() if key not in {"snapshot", "ledger"}}),
        "result_hash": _hash(result),
        "tensor_hash": snapshot["tensor_hash"],
        "target_start": snapshot["window"]["target_start"],
        **coverage,
    }
    args.ledger.parent.mkdir(parents=True, exist_ok=True)
    with args.ledger.open("a", encoding="utf-8") as handle:
        handle.write(_canonical_json(event) + "\n")
    print(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
