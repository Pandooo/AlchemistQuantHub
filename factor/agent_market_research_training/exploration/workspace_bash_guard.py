"""Qoder Workspace 的确定性 Bash PreToolUse 守卫。

该脚本只在隔离的样本 workspace 中运行。允许命令由运行器物化，模型无法通过
Prompt、用户级 settings 或通用 Bash 权限扩大命令面。
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path
from typing import Any


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _hash_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _append_audit(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = (_canonical_json(value) + "\n").encode("utf-8")
    descriptor = os.open(
        path,
        os.O_APPEND | os.O_CREAT | os.O_WRONLY,
        0o600,
    )
    try:
        os.write(descriptor, payload)
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _decision(*, allowed: bool, reason: str) -> dict[str, Any]:
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "allow" if allowed else "deny",
            "permissionDecisionReason": reason,
        }
    }


def main() -> int:
    workspace = (
        Path(sys.argv[1]).resolve()
        if len(sys.argv) == 2
        else Path.cwd().resolve()
    )
    contract_path = workspace / "data/allowed_bash_command.json"
    audit_path = workspace / "audit/bash_guard.jsonl"
    try:
        event = json.load(sys.stdin)
        contract = json.loads(contract_path.read_text(encoding="utf-8"))
        tool_name = str(event.get("tool_name") or "")
        tool_input = event.get("tool_input")
        command = (
            str(tool_input.get("command") or "")
            if isinstance(tool_input, dict)
            else ""
        )
        expected = str(contract.get("command") or "")
        expected_hash = str(contract.get("command_hash") or "")
        allowed = (
            tool_name == "Bash"
            and bool(expected)
            and len(expected_hash) == 64
            and _hash_text(expected) == expected_hash
            and command == expected
        )
        reason = (
            "AQH sample canonical Bash command matched"
            if allowed
            else "AQH Workspace only permits the exact sample canonical Bash command"
        )
        _append_audit(
            audit_path,
            {
                "schema_version": "workspace_bash_guard_audit.v1",
                "tool": tool_name,
                "command_hash": _hash_text(command),
                "expected_command_hash": expected_hash,
                "allowed": allowed,
                "bundle_hash": str(contract.get("bundle_hash") or ""),
            },
        )
        print(_canonical_json(_decision(allowed=allowed, reason=reason)))
        return 0
    except Exception as exc:  # pragma: no cover - fail-closed emergency path
        try:
            _append_audit(
                audit_path,
                {
                    "schema_version": "workspace_bash_guard_audit.v1",
                    "tool": "UNKNOWN",
                    "command_hash": _hash_text(""),
                    "expected_command_hash": "",
                    "allowed": False,
                    "bundle_hash": "",
                    "guard_error": type(exc).__name__,
                },
            )
        except Exception:
            pass
        print(
            _canonical_json(
                _decision(
                    allowed=False,
                    reason="AQH Workspace Bash guard failed closed",
                )
            )
        )
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
