#!/usr/bin/env python3
"""CC Hook: PostToolUse -> Write/Edit

记录所有文件写入操作到 logs/writes.jsonl, 供脚手架新鲜度追踪使用。

用法 (在 .claude/settings.local.json 中配置):
  .venv/bin/python3 agent/gateway/cc_hooks/on_write.py
"""

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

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

    LOG.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "event": "write",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "file": file_path,
    }
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
