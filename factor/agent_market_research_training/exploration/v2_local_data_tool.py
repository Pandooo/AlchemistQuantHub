"""v2 隔离节点对当前六个月 PublicInputView 的单次只读检索。"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any


SNAPSHOT_PATH = Path("data/context_snapshot.json")
POLICY_PATH = Path("tool_policy.json")
AUDIT_PATH = Path("audit/local_data_queries.jsonl")


class V2LocalDataQueryError(RuntimeError):
    """快照、PIT、参数、调用预算或输出预算失败。"""


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _hash_json(value: Any) -> str:
    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _read_object(path: Path) -> dict[str, Any]:
    resolved = path.resolve()
    if resolved != Path.cwd().resolve() / path:
        raise V2LocalDataQueryError("工具文件越出隔离 workspace")
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise V2LocalDataQueryError(f"工具文件非法: {path}") from exc
    if not isinstance(value, dict):
        raise V2LocalDataQueryError(f"工具文件顶层必须为对象: {path}")
    return value


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="检索当前窗口只读 PublicInputView")
    parser.add_argument("--channel", action="append", default=[])
    parser.add_argument("--topic", action="append", default=[])
    parser.add_argument("--keyword", action="append", default=[])
    parser.add_argument("--document-id-hash", action="append", default=[])
    parser.add_argument("--match-mode", choices=("all", "any"), default="all")
    parser.add_argument("--lookback-days", type=int, default=30)
    parser.add_argument("--limit", type=int, default=20)
    return parser


def _bounded_result(
    base: dict[str, Any],
    records: list[dict[str, Any]],
    *,
    max_chars: int,
) -> dict[str, Any]:
    accepted: list[dict[str, Any]] = []
    truncated = False
    for record in records:
        candidate = {**base, "records": [*accepted, record], "truncated": False}
        if len(_canonical_json(candidate)) <= max_chars:
            accepted.append(record)
            continue
        truncated = True
        if accepted:
            break
        text = str(record.get("text") or "")
        low, high, best = 0, len(text), ""
        while low <= high:
            keep = (low + high) // 2
            head = (keep + 1) // 2
            tail = keep // 2
            shortened = (
                text[:head]
                + "\n[…v2 query result truncated…]\n"
                + (text[-tail:] if tail else "")
            )
            trial = {
                **base,
                "records": [{**record, "text": shortened}],
                "truncated": True,
            }
            if len(_canonical_json(trial)) <= max_chars:
                best = shortened
                low = keep + 1
            else:
                high = keep - 1
        if best:
            accepted.append(
                {**record, "text": best, "query_result_text_truncated": True}
            )
        break
    return {**base, "records": accepted, "truncated": truncated}


def run_query(argv: list[str] | None = None) -> dict[str, Any]:
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    args = _parser().parse_args(raw_argv)
    snapshot = _read_object(SNAPSHOT_PATH)
    policy = _read_object(POLICY_PATH)
    if snapshot.get("schema_version") != "v2_workspace_context_snapshot.v1":
        raise V2LocalDataQueryError("snapshot schema 漂移")
    if AUDIT_PATH.exists():
        raise V2LocalDataQueryError("本节点本窗口本地检索预算已用完")
    history_days = int(policy.get("max_lookback_days") or 0)
    if not 1 <= int(args.lookback_days) <= history_days:
        raise V2LocalDataQueryError(
            f"lookback_days 必须在 1..{history_days}"
        )
    if not 1 <= int(args.limit) <= int(policy.get("max_limit") or 0):
        raise V2LocalDataQueryError("limit 越界")
    max_chars = int(policy.get("max_result_chars") or 0)
    if max_chars <= 0:
        raise V2LocalDataQueryError("max_result_chars 非法")

    target_asof = datetime.fromisoformat(str(snapshot["target_asof"]))
    left = target_asof - timedelta(days=int(args.lookback_days))
    channels = {str(value) for value in args.channel}
    topics = {str(value) for value in args.topic}
    document_hashes = {str(value) for value in args.document_id_hash}
    keywords = tuple(
        str(value).strip().casefold()
        for value in args.keyword
        if str(value).strip()
    )
    query = {
        "channel": sorted(channels),
        "topic": sorted(topics),
        "keyword": list(keywords),
        "document_id_hash": sorted(document_hashes),
        "match_mode": args.match_mode,
        "lookback_days": int(args.lookback_days),
        "limit": int(args.limit),
        "bundle_hash": snapshot["bundle_hash"],
    }
    matched: list[dict[str, Any]] = []
    for raw in snapshot.get("records") or []:
        if not isinstance(raw, dict):
            raise V2LocalDataQueryError("snapshot records 含非对象")
        ann_date = datetime.fromisoformat(str(raw["ann_date"]))
        if not left <= ann_date < target_asof:
            continue
        if channels and str(raw.get("channel")) not in channels:
            continue
        record_topics = {
            item
            for item in str(raw.get("topic_code") or "").split("|")
            if item
        }
        if topics and not (topics & record_topics):
            continue
        if document_hashes and str(raw.get("document_id_hash")) not in document_hashes:
            continue
        haystack = str(raw.get("text") or "").casefold()
        hits = [keyword in haystack for keyword in keywords]
        if hits and not (all(hits) if args.match_mode == "all" else any(hits)):
            continue
        matched.append(dict(raw))
    matched.sort(
        key=lambda item: (
            str(item.get("ann_date") or ""),
            str(item.get("content_hash") or ""),
            str(item.get("document_id_hash") or ""),
        ),
        reverse=True,
    )
    matched_count = len(matched)
    base = {
        "schema_version": "v2_local_data_query_result.v1",
        "target_asof": snapshot["target_asof"],
        "resolved_window": {
            "left_inclusive": left.isoformat(),
            "right_exclusive": target_asof.isoformat(),
        },
        "query": query,
        "query_hash": _hash_json(query),
        "matched_count": matched_count,
    }
    result = _bounded_result(
        base,
        matched[: int(args.limit)],
        max_chars=max_chars,
    )
    result["returned_count"] = len(result["records"])
    result["returned_document_hashes"] = sorted(
        {str(item["document_id_hash"]) for item in result["records"]}
    )
    result["truncated"] = bool(
        result["truncated"] or matched_count > len(result["records"])
    )
    result["result_hash"] = _hash_json(result)
    audit = {
        "schema_version": "v2_workspace_tool_audit.v1",
        "tool": "local_data_query",
        "bundle_hash": snapshot["bundle_hash"],
        "target_asof": snapshot["target_asof"],
        "requested_argv": ["python3", "bin/query_local_data.py", *raw_argv],
        "query_hash": result["query_hash"],
        "result_hash": result["result_hash"],
        "returned_document_hashes": result["returned_document_hashes"],
        "returned_count": result["returned_count"],
    }
    AUDIT_PATH.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(
        AUDIT_PATH,
        os.O_WRONLY | os.O_CREAT | os.O_EXCL,
        0o600,
    )
    with os.fdopen(descriptor, "wb") as stream:
        stream.write((_canonical_json(audit) + "\n").encode("utf-8"))
    return result


def main(argv: list[str] | None = None) -> int:
    try:
        result = run_query(argv)
    except (V2LocalDataQueryError, OSError, ValueError, KeyError) as exc:
        payload = {
            "schema_version": "v2_local_data_query_error.v1",
            "error": str(exc),
        }
        sys.stdout.buffer.write((_canonical_json(payload) + "\n").encode("utf-8"))
        return 2
    sys.stdout.buffer.write((_canonical_json(result) + "\n").encode("utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
