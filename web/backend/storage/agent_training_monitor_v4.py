"""市场研究 Agent v4 Skill Bundle 网络训练过程的只读 Web 监控快照。

数据源: `.data/cache/panyue_agent_market_research_training_v4/runs/<config_hash>/`:
- `<stage>/latest.json` (architecture_fixture / runtime_canary / real_canary) — 阶段结果
- `<scope>/calls/<hh>/<identity_hash>.json` — v4_successful_activation_ledger.v2 (output 事实源)
- `<scope>/node_runtime/workspaces/<hh>/<hash>/attempt-*/input/request.json` — 物理 activation 的 input 事实源
- `<scope>/quarantine/closure_log.jsonl` — 闭合修复 / 隔离事件时间线

只读: 不触发训练、不修改 ledger / checkpoint / workspace。
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from collections.abc import Mapping
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from typing import Any

from quant_core.runtime.paths import data_root

V4_RUNS_ROOT = data_root() / "cache" / "panyue_agent_market_research_training_v4" / "runs"
STAGE_DIRS = ("architecture_fixture", "runtime_canary", "real_canary")
LEDGER_SCHEMA = "v4_successful_activation_ledger.v2"
ACTIVE_AGE_SECONDS = 15 * 60
_HASH_RE = re.compile(r"^[0-9a-f]{64}$")
_SCOPE_RE = re.compile(r"^[A-Za-z0-9_.-]+$")

ROLE_LABELS = {
    "workflow": "Workflow",
    "beta": "Beta",
    "alpha": "Alpha",
}


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _hash_json(value: Any) -> str:
    return hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return value if isinstance(value, dict) else None


def _iso_from_mtime(path: Path) -> str:
    return datetime.fromtimestamp(path.stat().st_mtime, tz=UTC).isoformat()


def _newest_run_root() -> Path:
    base = V4_RUNS_ROOT
    if not base.is_dir():
        raise FileNotFoundError(f"v4 runs 目录不存在: {base}")
    candidates = [child for child in base.iterdir() if child.is_dir()]
    if not candidates:
        raise FileNotFoundError(f"v4 runs 目录下没有任何 run: {base}")
    return max(candidates, key=lambda child: child.stat().st_mtime_ns)


def _parse_call_id(call_id: str) -> dict[str, str | None]:
    parts = call_id.split(":")
    window_id = ":".join(parts[:2]) if len(parts) >= 2 else call_id
    return {
        "window_id": window_id,
        "pass_kind": parts[2] if len(parts) > 2 else None,
        "role": parts[3] if len(parts) > 3 else None,
        "node_id": parts[4] if len(parts) > 4 else None,
        "topic_code": parts[5] if len(parts) > 5 else None,
    }


@lru_cache(maxsize=20000)
def _ledger_summary_cached(path_text: str, mtime_ns: int) -> dict[str, Any] | None:
    path = Path(path_text)
    record = _read_json(path)
    if record is None or record.get("schema_version") != LEDGER_SCHEMA:
        return None
    invocation = record.get("invocation") or {}
    identity = record.get("identity") or {}
    coverage = invocation.get("coverage") or {}
    payload = invocation.get("payload") or {}
    call = _parse_call_id(str(invocation.get("call_id") or identity.get("call_id") or ""))
    topic_codes = [str(item) for item in coverage.get("topic_codes") or ()]
    payload_topics = _payload_topic_codes(payload)
    return {
        "identity_hash": str(record.get("identity_hash") or path.stem),
        "call_id": str(invocation.get("call_id") or ""),
        "window_id": call["window_id"],
        "pass_kind": call["pass_kind"],
        "role": str(invocation.get("model_role") or call["role"] or ""),
        "node_id": str(invocation.get("node_id") or call["node_id"] or ""),
        "topic_code": call["topic_code"],
        "payload_schema": str(payload.get("schema_version") or ""),
        "payload_topics": payload_topics,
        "physical_turns": int(invocation.get("physical_turns") or 0),
        "tool_calls": int(invocation.get("tool_calls") or 0),
        "retry_attempts": int(invocation.get("retry_attempts") or 0),
        "topic_shards": int(invocation.get("topic_shards") or 0),
        "input_tokens": int(invocation.get("input_tokens") or 0),
        "output_tokens": int(invocation.get("output_tokens") or 0),
        "coverage_event_count": int(coverage.get("event_count") or 0),
        "coverage_returned_docs": len(coverage.get("returned_document_ids") or ()),
        "coverage_content_docs": len(coverage.get("content_document_ids") or ()),
        "coverage_topic_codes": topic_codes,
        "request_hash": str(identity.get("request_hash") or ""),
        "response_hash": str(invocation.get("response_hash") or ""),
        "logical_session_id": str(invocation.get("logical_session_id") or ""),
        "recorded_at": datetime.fromtimestamp(mtime_ns / 1e9, tz=UTC).isoformat(),
        "path": path_text,
    }


def _payload_topic_codes(payload: Mapping[str, Any]) -> list[str]:
    items = payload.get("items")
    if isinstance(items, list):
        return [str(item.get("topic_code")) for item in items if isinstance(item, dict) and item.get("topic_code")]
    topic = payload.get("topic_code")
    return [str(topic)] if topic else []


def _ledger_summaries(scope_dir: Path) -> list[dict[str, Any]]:
    calls_dir = scope_dir / "calls"
    if not calls_dir.is_dir():
        return []
    output = []
    for path in sorted(calls_dir.glob("*/*.json")):
        summary = _ledger_summary_cached(str(path), path.stat().st_mtime_ns)
        if summary is not None:
            output.append(summary)
    output.sort(key=lambda item: (item["recorded_at"], item["call_id"]))
    return output


def _quarantine_entries(scope_dir: Path) -> list[dict[str, Any]]:
    log_path = scope_dir / "quarantine" / "closure_log.jsonl"
    if not log_path.is_file():
        return []
    entries = []
    for line in log_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            entries.append(value)
    entries.sort(key=lambda item: str(item.get("recorded_at") or ""))
    return entries


def _stage_cards(run_root: Path) -> list[dict[str, Any]]:
    cards = []
    for stage_dir in STAGE_DIRS:
        latest = run_root / stage_dir / "latest.json"
        if not latest.is_file():
            cards.append({"stage": stage_dir, "status": "PENDING", "updated_at": None, "highlights": {}})
            continue
        payload = _read_json(latest) or {}
        result = payload.get("result") if isinstance(payload.get("result"), dict) else payload
        highlights: dict[str, Any] = {}
        for key in (
            "window_id",
            "cache_hit",
            "physical_turns",
            "replay_added_physical_calls",
            "bundle_count",
            "atom_count",
            "cli_version",
        ):
            if key in result:
                highlights[key] = result[key]
        loss = result.get("loss")
        if isinstance(loss, dict) and "total" in loss:
            highlights["loss_total"] = loss["total"]
        for counts_key in ("student_counts", "target_counts"):
            counts = result.get(counts_key)
            if isinstance(counts, dict):
                highlights[counts_key] = counts
        cards.append(
            {
                "stage": stage_dir,
                "status": str(result.get("status") or payload.get("status") or "UNKNOWN"),
                "updated_at": _iso_from_mtime(latest),
                "highlights": highlights,
            }
        )
    return cards


def _scope_rows(run_root: Path) -> list[dict[str, Any]]:
    rows = []
    for scope_dir in sorted(run_root.iterdir()):
        if not scope_dir.is_dir() or not (scope_dir / "calls").is_dir():
            continue
        ledgers = _ledger_summaries(scope_dir)
        for ledger in ledgers:
            ledger["scope"] = scope_dir.name
        quarantine = _quarantine_entries(scope_dir)
        for entry in quarantine:
            entry.setdefault("scope", scope_dir.name)
        rows.append(
            {
                "scope": scope_dir.name,
                "ledgers": ledgers,
                "quarantine": quarantine,
                "ledger_count": len(ledgers),
                "quarantine_count": len(quarantine),
            }
        )
    return rows


def _node_rows(ledgers: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for ledger in ledgers:
        grouped.setdefault((ledger["role"], ledger["node_id"]), []).append(ledger)
    rows = []
    for (role, node_id), items in sorted(grouped.items()):
        topics = sorted({topic for item in items for topic in item["payload_topics"]})
        rows.append(
            {
                "role": role,
                "role_label": ROLE_LABELS.get(role, role),
                "node_id": node_id,
                "calls": len(items),
                "physical_turns": sum(item["physical_turns"] for item in items),
                "input_tokens": sum(item["input_tokens"] for item in items),
                "output_tokens": sum(item["output_tokens"] for item in items),
                "windows": sorted({item["window_id"] for item in items if item["window_id"]}),
                "topics": topics,
                "coverage_events": sum(item["coverage_event_count"] for item in items),
                "coverage_content_docs": sum(item["coverage_content_docs"] for item in items),
                "last_call_id": items[-1]["call_id"],
                "last_recorded_at": items[-1]["recorded_at"],
            }
        )
    return rows


def training_monitor_snapshot_v4(*, run_root: Path | None = None) -> dict[str, Any]:
    """v4 run 总览快照: 阶段卡片 + 逐 scope 调用账本摘要 + 隔离/修复时间线。"""
    root = run_root if run_root is not None else _newest_run_root()
    if not root.is_dir():
        raise FileNotFoundError(f"v4 run 根目录不存在: {root}")
    scopes = _scope_rows(root)
    ledgers = [ledger for scope in scopes for ledger in scope["ledgers"]]
    quarantine = [entry for scope in scopes for entry in scope["quarantine"]]
    quarantine.sort(key=lambda item: str(item.get("recorded_at") or ""))
    role_counts = Counter(ledger["role"] for ledger in ledgers)
    last_activity = max((ledger["recorded_at"] for ledger in ledgers), default=None)
    last_quarantine = quarantine[-1]["recorded_at"] if quarantine else None
    activity_candidates = [value for value in (last_activity, last_quarantine) if value]
    last_activity_at = max(activity_candidates) if activity_candidates else None
    age_seconds = None
    if last_activity_at:
        age_seconds = (datetime.now(tz=UTC) - datetime.fromisoformat(last_activity_at)).total_seconds()
    stage_cards = _stage_cards(root)
    terminal_stage = next((card for card in reversed(stage_cards) if card["status"] not in ("PENDING", "UNKNOWN")), None)
    if age_seconds is not None and age_seconds <= ACTIVE_AGE_SECONDS:
        health = "ACTIVE"
        health_reason = "最近 15 分钟内有 activation / 修复活动"
    elif terminal_stage is not None and "PASSED" in terminal_stage["status"]:
        health = "COMPLETED"
        health_reason = f"{terminal_stage['stage']} 已通过"
    elif terminal_stage is not None and terminal_stage["status"] not in ("PENDING",):
        health = "ATTENTION"
        health_reason = f"{terminal_stage['stage']} 状态 {terminal_stage['status']}"
    else:
        health = "STALE_OR_INTERRUPTED"
        health_reason = "超过 15 分钟无活动且无终态阶段结果"
    return {
        "monitor_schema_version": "v4_training_monitor.v1",
        "runtime_generation": "v4",
        "snapshot_ts": datetime.now(tz=UTC).isoformat(),
        "config_hash": root.name,
        "run_root": str(root),
        "runtime_health": health,
        "runtime_health_reason": health_reason,
        "last_activity_at": last_activity_at,
        "last_activity_age_seconds": age_seconds,
        "stages": stage_cards,
        "summary": {
            "ledger_count": len(ledgers),
            "physical_turns": sum(ledger["physical_turns"] for ledger in ledgers),
            "input_tokens": sum(ledger["input_tokens"] for ledger in ledgers),
            "output_tokens": sum(ledger["output_tokens"] for ledger in ledgers),
            "tool_calls": sum(ledger["tool_calls"] for ledger in ledgers),
            "windows": sorted({ledger["window_id"] for ledger in ledgers if ledger["window_id"]}),
            "role_counts": dict(sorted(role_counts.items())),
            "quarantine_events": len(quarantine),
            "repair_rejected_rounds": sum(1 for entry in quarantine if entry.get("event") == "repair_round_rejected"),
            "quarantined_ledgers": sum(1 for entry in quarantine if entry.get("event") == "noncompliant_ledger_quarantined"),
        },
        "nodes": _node_rows(ledgers),
        "scopes": [
            {key: scope[key] for key in ("scope", "ledger_count", "quarantine_count", "quarantine")}
            for scope in scopes
        ],
        "ledgers": [
            {key: ledger[key] for key in ledger if key != "path"}
            for ledger in ledgers
        ],
    }


def _workspace_request_index(scope_dir: Path) -> dict[str, Path]:
    workspaces = scope_dir / "node_runtime" / "workspaces"
    index: dict[str, Path] = {}
    if not workspaces.is_dir():
        return index
    for request_path in sorted(workspaces.glob("*/*/attempt-*/input/request.json")):
        digest = _request_hash_cached(str(request_path), request_path.stat().st_mtime_ns)
        if digest:
            index.setdefault(digest, request_path)
    return index


@lru_cache(maxsize=20000)
def _request_hash_cached(path_text: str, mtime_ns: int) -> str | None:
    payload = _read_json(Path(path_text))
    if payload is None:
        return None
    return _hash_json(payload)


def _resolve_scope(run_root: Path, scope: str) -> Path:
    if not _SCOPE_RE.match(scope) or scope in (".", ".."):
        raise ValueError(f"非法 scope: {scope}")
    scope_dir = (run_root / scope).resolve()
    if not str(scope_dir).startswith(str(run_root.resolve())):
        raise ValueError(f"非法 scope: {scope}")
    if not scope_dir.is_dir():
        raise FileNotFoundError(f"scope 不存在: {scope}")
    return scope_dir


def training_v4_call_detail(
    *,
    scope: str,
    identity_hash: str,
    run_root: Path | None = None,
) -> dict[str, Any]:
    """单次成功 activation 的完整 input(request) / output(payload) + 修复历史。"""
    if not _HASH_RE.match(identity_hash):
        raise ValueError(f"非法 identity_hash: {identity_hash}")
    root = run_root if run_root is not None else _newest_run_root()
    scope_dir = _resolve_scope(root, scope)
    ledger_path = scope_dir / "calls" / identity_hash[:2] / f"{identity_hash}.json"
    if not ledger_path.is_file():
        raise FileNotFoundError(f"ledger 不存在: {scope}/{identity_hash}")
    ledger = _read_json(ledger_path)
    if ledger is None or ledger.get("schema_version") != LEDGER_SCHEMA:
        raise ValueError(f"ledger schema 非法: {scope}/{identity_hash}")
    identity = ledger.get("identity") or {}
    request_hash = str(identity.get("request_hash") or "")
    index = _workspace_request_index(scope_dir)
    request_path = index.get(request_hash)
    request = _read_json(request_path) if request_path else None
    repair_history = [
        entry
        for entry in _quarantine_entries(scope_dir)
        if entry.get("call_id") == (ledger.get("invocation") or {}).get("call_id")
    ]
    return {
        "schema_version": "v4_training_monitor_call_detail.v1",
        "scope": scope,
        "identity_hash": identity_hash,
        "ledger": ledger,
        "input": request,
        "input_workspace": str(request_path.relative_to(scope_dir)) if request_path else None,
        "input_note": None if request is not None else "无物理 workspace（ledger 回放命中或未物化），input 不可回放",
        "repair_history": repair_history,
    }


__all__ = [
    "V4_RUNS_ROOT",
    "training_monitor_snapshot_v4",
    "training_v4_call_detail",
]
