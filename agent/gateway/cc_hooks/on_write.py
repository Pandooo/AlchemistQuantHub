#!/usr/bin/env python3
"""CC Hook: PreToolUse/PostToolUse -> Write/Edit

PreToolUse 阻断 matrix/temp_matrix 资产直写。
PostToolUse 记录所有文件写入操作到 logs/writes.jsonl, 供脚手架新鲜度追踪使用。

用法 (在 .claude/settings.local.json 中配置):
  .venv/bin/python3 agent/gateway/cc_hooks/on_write.py
"""

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from matrix_access_guard import guard_write

ROOT = Path(__file__).resolve().parents[3]
LOG = ROOT / "logs" / "writes.jsonl"


def main():
    try:
        if not sys.stdin.isatty():
            payload = json.load(sys.stdin)
        else:
            payload = {}
    except Exception:
        payload = {}

    file_path = payload.get("tool_input", {}).get("file_path", "")
    hook_event = payload.get("hook_event_name", "")

    if hook_event == "PreToolUse" and file_path:
        decision = guard_write(file_path, ROOT)
        if decision.block:
            print(json.dumps({"decision": "block", "reason": decision.reason}, ensure_ascii=False))
        return

    LOG.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "event": "write",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "file": file_path,
    }
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")

    # entity awareness check
    if file_path:
        _check_entity_awareness(file_path)

    # matrix 资产写入兜底提示 (PreToolUse 正常会拦截; PostToolUse 只做记录和提醒)
    if file_path:
        decision = guard_write(file_path, ROOT)
        if decision.block:
            violation_record = {
                "event": "matrix_direct_write_violation",
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "file": file_path,
                "reason": decision.reason,
            }
            with open(LOG, "a", encoding="utf-8") as f:
                f.write(json.dumps(violation_record, ensure_ascii=False) + "\n")
            print(decision.reason)

    # matrix 命名校验
    if file_path and ".data/matrix/" in file_path:
        try:
            from matrix_naming_validator import validate
            result = validate(file_path, ROOT)
            if not result.is_valid:
                violation_record = {
                    "event": "matrix_naming_violation",
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "file": file_path,
                    "violations": result.violations,
                }
                with open(LOG, "a", encoding="utf-8") as f:
                    f.write(json.dumps(violation_record, ensure_ascii=False) + "\n")
                msg = "; ".join(result.violations)
                print(
                    f"⚠ MATRIX NAMING VIOLATION: {msg}. "
                    f"Matrix 文件必须遵循 <src>_<region>_<asset>_<cat>_<dt>_<ind> 命名规范。"
                    f"请使用 quant_core.data.matrix.MatrixBuilder 或 CLI 而非直接写入。"
                )
            elif result.warnings:
                for w in result.warnings:
                    print(f"⚠ MATRIX WARNING: {w}")
        except Exception:
            pass


def _check_entity_awareness(file_path: str):
    """反查路径索引, 如果文件属于某个实体则提醒 agent."""
    index_file = ROOT / ".data" / ".entity_path_index.json"
    if not index_file.exists():
        return
    try:
        index = json.loads(index_file.read_text(encoding="utf-8"))
    except Exception:
        return

    try:
        rel = str(Path(file_path).resolve().relative_to(ROOT))
    except (ValueError, OSError):
        return

    rel_lower = rel.lower()
    for prefix, info in index.items():
        if rel_lower.startswith(prefix.lower()):
            print(
                f"⚠ ENTITY AWARE: 此文件属于 {info['entity_type']} "
                f"实体 [{info['entity_code']}] ({info.get('display', '')}). "
                f"如果修改了实体的代码或产物, 请确保状态一致 — "
                f"运行 scan_entity('{info['entity_code']}') 或等待下次定时扫描."
            )
            return


if __name__ == "__main__":
    main()
