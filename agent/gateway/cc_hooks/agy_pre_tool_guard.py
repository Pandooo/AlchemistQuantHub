#!/usr/bin/env python3
"""Antigravity PreToolUse hook adapter (protojson camelCase contract).

Enforces core local + cloud hard guardrails:
1. Block direct read_file/write_file/edit_file on .data/matrix parquet/assets.
2. Block direct bash IO on .data/matrix parquet/assets.
3. Block forbidden cloud commands (kubectl exec, sudo on bastion, writes into /lakebase/public/).
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from matrix_access_guard import guard_bash, guard_read, guard_write

ROOT = Path(__file__).resolve().parents[3]

_CLOUD_BLOCK_PATTERNS: tuple[tuple[str, str], ...] = (
    (
        r"\bkubectl\s+exec\b",
        "[CLOUD GPU GUARD] 禁止使用 `kubectl exec` 直连 GPU Pod；请走 `aqh-gpu` 协作式整卡队列（auto-aliyun:aliyun-gpu-queue）。",
    ),
    (
        r"(?:aqh_bastion\.py|access\.py)\b.*\bsudo\b",
        "[CLOUD PERMISSION GUARD] 普通研究员账号无 sudo 权限，禁止在阿里云命令中调用 sudo。",
    ),
    (
        r"(?:>|>>|\btee\b|\brm\b|\bmv\b|\bcp\b|\bmkdir\b|\btouch\b|\bchmod\b|\bchown\b)[^\n;&|]*/lakebase/public(?:/|\b)",
        "[CLOUD WRITE GUARD] `/lakebase/public/` 为只读公共区，严禁写入、修改或删除。",
    ),
)


def _allow() -> dict:
    return {"decision": "allow"}


def _deny(reason: str) -> dict:
    return {"decision": "deny", "reason": reason}


def _check_cloud_command(command: str) -> str | None:
    for pattern, reason in _CLOUD_BLOCK_PATTERNS:
        if re.search(pattern, command):
            return reason
    return None


def evaluate(payload: dict) -> dict:
    tool_call = payload.get("toolCall") or {}
    tool_name = str(tool_call.get("name") or "")
    args = tool_call.get("args") or {}

    if tool_name == "read_file":
        path = str(args.get("Path") or args.get("path") or "")
        if path:
            decision = guard_read(path, ROOT)
            if decision.block:
                return _deny(decision.reason)
        return _allow()

    if tool_name in {"write_file", "edit_file"}:
        path = str(args.get("Path") or args.get("path") or "")
        if path:
            decision = guard_write(path, ROOT)
            if decision.block:
                return _deny(decision.reason)
        return _allow()

    if tool_name == "run_command":
        cmd = str(args.get("CommandLine") or args.get("command") or "")
        if cmd:
            decision = guard_bash(cmd)
            if decision.block:
                return _deny(decision.reason)
            cloud_reason = _check_cloud_command(cmd)
            if cloud_reason:
                return _deny(cloud_reason)
        return _allow()

    return _allow()


def main() -> None:
    try:
        payload = json.load(sys.stdin) if not sys.stdin.isatty() else {}
    except Exception:
        payload = {}
    result = evaluate(payload)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
