"""v2 Qoder workspace Bash PreToolUse：仅允许一次参数化只读查询。"""

from __future__ import annotations

import hashlib
import json
import os
import shlex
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
    descriptor = os.open(path, os.O_APPEND | os.O_CREAT | os.O_WRONLY, 0o600)
    try:
        os.write(descriptor, (_canonical_json(value) + "\n").encode("utf-8"))
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _decision(allowed: bool, reason: str) -> dict[str, Any]:
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "allow" if allowed else "deny",
            "permissionDecisionReason": reason,
        }
    }


def _valid_command(command: str, contract: dict[str, Any]) -> tuple[bool, str]:
    if any(char in command for char in (";", "&", "|", "<", ">", "`", "$", "\n", "\r", "\x00")):
        return False, "shell metacharacter rejected"
    try:
        argv = shlex.split(command, posix=True)
    except ValueError:
        return False, "shell parse failed"
    prefix = list(map(str, contract.get("argv_prefix") or []))
    if argv[: len(prefix)] != prefix:
        return False, "command prefix rejected"
    values = argv[len(prefix) :]
    flags = contract.get("flags")
    if not isinstance(flags, dict):
        return False, "flag contract missing"
    seen: dict[str, int] = {}
    index = 0
    while index < len(values):
        flag = values[index]
        rule = flags.get(flag)
        if not isinstance(rule, dict) or index + 1 >= len(values):
            return False, f"flag rejected: {flag}"
        value = values[index + 1]
        if value.startswith("-") or any(
            char in value
            for char in "\\*?[]{}()~\n\r\x00"
        ):
            return False, f"flag value rejected: {flag}"
        seen[flag] = seen.get(flag, 0) + 1
        if seen[flag] > int(rule.get("max_count") or 1):
            return False, f"flag count exceeded: {flag}"
        kind = str(rule.get("kind") or "")
        if kind == "choice" and value not in set(map(str, rule.get("choices") or [])):
            return False, f"choice rejected: {flag}"
        if kind == "int":
            try:
                numeric = int(value)
            except ValueError:
                return False, f"integer rejected: {flag}"
            if not int(rule["min"]) <= numeric <= int(rule["max"]):
                return False, f"integer range rejected: {flag}"
        if kind == "text":
            if not value.strip() or len(value) > int(rule["max_chars"]):
                return False, f"text rejected: {flag}"
        if kind == "hash" and (
            len(value) != 64
            or any(char not in "0123456789abcdef" for char in value.lower())
            or value not in set(map(str, rule.get("choices") or []))
        ):
            return False, f"hash rejected: {flag}"
        index += 2
    return True, "AQH v2 read-only query contract matched"


def main() -> int:
    workspace = Path(sys.argv[1]).resolve() if len(sys.argv) == 2 else Path.cwd().resolve()
    audit_path = workspace / "audit/bash_guard.jsonl"
    try:
        event = json.load(sys.stdin)
        contract = json.loads(
            (workspace / "data/allowed_bash_contract.json").read_text(encoding="utf-8")
        )
        tool_name = str(event.get("tool_name") or "")
        tool_input = event.get("tool_input")
        command = str(tool_input.get("command") or "") if isinstance(tool_input, dict) else ""
        valid, reason = _valid_command(command, contract)
        allowed = tool_name == "Bash" and valid
        _append_audit(
            audit_path,
            {
                "schema_version": "v2_workspace_bash_guard_audit.v1",
                "tool": tool_name,
                "command_hash": _hash_text(command),
                "contract_hash": str(contract.get("contract_hash") or ""),
                "allowed": allowed,
                "reason": reason,
                "bundle_hash": str(contract.get("bundle_hash") or ""),
            },
        )
        print(_canonical_json(_decision(allowed, reason)))
        return 0
    except Exception as exc:  # pragma: no cover - fail-closed hook boundary
        try:
            _append_audit(
                audit_path,
                {
                    "schema_version": "v2_workspace_bash_guard_audit.v1",
                    "tool": "UNKNOWN",
                    "command_hash": _hash_text(""),
                    "contract_hash": "",
                    "allowed": False,
                    "reason": type(exc).__name__,
                    "bundle_hash": "",
                },
            )
        except Exception:
            pass
        print(_canonical_json(_decision(False, "AQH v2 Bash guard failed closed")))
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
