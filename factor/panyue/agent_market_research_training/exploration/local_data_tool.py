"""样本隔离 Workspace 内的单次只读报告矩阵快照查询 CLI。"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timedelta
from hashlib import sha256
from pathlib import Path
from typing import Any

SNAPSHOT_PATH = Path("data/context_snapshot.json")
POLICY_PATH = Path("tool_policy.json")
AUDIT_PATH = Path("audit/local_data_queries.jsonl")


class LocalDataQueryError(RuntimeError):
    """快照、查询边界、调用次数或输出预算非法。"""


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _hash_json(value: Any) -> str:
    return sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _read_object(path: Path) -> dict[str, Any]:
    resolved = path.resolve()
    root = Path.cwd().resolve()
    if resolved != root / path:
        raise LocalDataQueryError("快照路径越出当前样本 Workspace")
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise LocalDataQueryError(f"{path} 顶层必须是对象")
    return value


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "查询当前样本严格 PIT 的四矩阵快照；每个节点每个样本最多执行一次。"
        )
    )
    parser.add_argument("--channel", action="append", default=[])
    parser.add_argument("--topic", action="append", default=[])
    parser.add_argument("--keyword", action="append", default=[])
    parser.add_argument("--match-mode", choices=("all", "any"), default="all")
    parser.add_argument("--lookback-days", type=int, default=30)
    parser.add_argument("--document-id", action="append", default=[])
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
        if not accepted:
            compact = dict(record)
            text = str(compact.get("text") or "")
            low, high = 0, len(text)
            best = ""
            while low <= high:
                keep = (low + high) // 2
                head = (keep + 1) // 2
                tail = keep // 2
                reduced = (
                    text[:head]
                    + "\n[…查询结果截断…]\n"
                    + (text[-tail:] if tail else "")
                )
                trial = {
                    **base,
                    "records": [{**compact, "text": reduced}],
                    "truncated": True,
                }
                if len(_canonical_json(trial)) <= max_chars:
                    best = reduced
                    low = keep + 1
                else:
                    high = keep - 1
            if best:
                compact["text"] = best
                compact["query_result_text_truncated"] = True
                accepted.append(compact)
        break
    return {**base, "records": accepted, "truncated": truncated}


def run_query(argv: list[str] | None = None) -> dict[str, Any]:
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    args = _parser().parse_args(raw_argv)
    snapshot = _read_object(SNAPSHOT_PATH)
    policy = _read_object(POLICY_PATH)
    if snapshot.get("schema_version") != "sample_context_snapshot.v1":
        raise LocalDataQueryError("snapshot schema_version 非法")
    if int(args.lookback_days) < 1 or int(args.lookback_days) > 30:
        raise LocalDataQueryError("lookback_days 必须在 1..30")
    if int(args.limit) < 1 or int(args.limit) > 100:
        raise LocalDataQueryError("limit 必须在 1..100")
    max_chars = int(policy.get("max_result_chars") or 0)
    if max_chars <= 0:
        raise LocalDataQueryError("tool_policy.max_result_chars 非法")
    if AUDIT_PATH.exists():
        raise LocalDataQueryError("本节点本样本的本地资料查询预算已用完")

    target_asof = datetime.fromisoformat(str(snapshot["target_asof"]))
    left = target_asof - timedelta(days=int(args.lookback_days))
    channels = {str(value) for value in args.channel}
    topics = {str(value) for value in args.topic}
    document_ids = {str(value) for value in args.document_id}
    keywords = tuple(
        str(value).strip().casefold()
        for value in args.keyword
        if str(value).strip()
    )
    query = {
        "channel": sorted(channels),
        "topic": sorted(topics),
        "keyword": list(keywords),
        "match_mode": args.match_mode,
        "lookback_days": int(args.lookback_days),
        "document_id": sorted(document_ids),
        "limit": int(args.limit),
        "bundle_hash": snapshot["bundle_hash"],
    }
    matched: list[dict[str, Any]] = []
    for raw in snapshot.get("records") or []:
        if not isinstance(raw, dict):
            raise LocalDataQueryError("snapshot.records 含非对象")
        ann_date = datetime.fromisoformat(str(raw["ann_date"]))
        if not left <= ann_date < target_asof:
            continue
        if channels and str(raw.get("channel")) not in channels:
            continue
        record_topics = {
            str(value)
            for value in (
                raw.get("matched_topic_codes")
                or [raw.get("topic_code")]
            )
            if value
        }
        if topics and not (topics & record_topics):
            continue
        if document_ids and str(raw.get("document_id")) not in document_ids:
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
            str(item.get("document_id") or ""),
        ),
        reverse=True,
    )
    matched_count = len(matched)
    selected = matched[: int(args.limit)]
    base = {
        "schema_version": "local_data_query_result.v1",
        "target_asof": snapshot["target_asof"],
        "resolved_window": {
            "left_inclusive": left.isoformat(),
            "right_exclusive": target_asof.isoformat(),
        },
        "query": query,
        "query_hash": _hash_json(query),
        "matched_count": matched_count,
    }
    result = _bounded_result(base, selected, max_chars=max_chars)
    result["returned_count"] = len(result["records"])
    result["returned_document_ids"] = sorted(
        {str(item["document_id"]) for item in result["records"]}
    )
    result["truncated"] = bool(
        result["truncated"] or matched_count > len(result["records"])
    )
    result["result_hash"] = _hash_json(result)

    audit = {
        "schema_version": "workspace_tool_audit.v1",
        "tool": "local_data_query",
        "bundle_hash": snapshot["bundle_hash"],
        "target_asof": snapshot["target_asof"],
        "requested_argv": [
            "python3",
            "bin/query_local_data.py",
            *raw_argv,
        ],
        "query_hash": result["query_hash"],
        "result_hash": result["result_hash"],
        "returned_document_ids": result["returned_document_ids"],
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
    except (LocalDataQueryError, OSError, ValueError, KeyError) as exc:
        payload = {
            "schema_version": "local_data_query_error.v1",
            "error": str(exc),
        }
        sys.stdout.buffer.write((_canonical_json(payload) + "\n").encode("utf-8"))
        return 2
    sys.stdout.buffer.write((_canonical_json(result) + "\n").encode("utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
