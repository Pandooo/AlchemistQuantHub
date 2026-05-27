#!/usr/bin/env python3
"""CC Hook: PostToolUse -> Bash

从 Bash command 中提取路径, 对 factor/ strategy/ .data/ 开头的路径触发实体反查.
不匹配时静默退出 (0ms 开销).
"""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]

_PATH_RE = re.compile(
    r"""(?:^|[\s"'=])"""
    r"""((?:factor|strategy|\.data)/[^\s"'|;&><]+)""",
)

_IGNORE_COMMANDS = {"ls", "cat", "head", "tail", "find", "grep", "wc", "file", "stat", "du"}


def main():
    try:
        if not sys.stdin.isatty():
            payload = json.load(sys.stdin)
        else:
            return
    except Exception:
        return

    command = payload.get("tool_input", {}).get("command", "")
    if not command:
        return

    first_word = command.strip().split()[0] if command.strip() else ""
    if first_word in _IGNORE_COMMANDS:
        return

    paths = _PATH_RE.findall(command)
    if not paths:
        return

    index_file = ROOT / ".data" / ".entity_path_index.json"
    if not index_file.exists():
        return
    try:
        index = json.loads(index_file.read_text(encoding="utf-8"))
    except Exception:
        return

    seen = set()
    for p in paths:
        p_clean = p.rstrip("/")
        p_lower = p_clean.lower()
        for prefix, info in index.items():
            if p_lower.startswith(prefix.lower()):
                key = info["entity_code"]
                if key not in seen:
                    seen.add(key)
                    print(
                        f"⚠ ENTITY AWARE: 路径 {p_clean} 属于 {info['entity_type']} "
                        f"实体 [{info['entity_code']}] ({info.get('display', '')}). "
                        f"如果此操作修改了实体产物, 请确保状态一致."
                    )
                break


if __name__ == "__main__":
    main()
