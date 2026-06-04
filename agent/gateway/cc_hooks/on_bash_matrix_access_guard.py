#!/usr/bin/env python3
"""CC Hook: PreToolUse -> Bash

Block direct matrix/temp_matrix parquet IO in Bash commands.  Metadata grep and
standard ``python -m quant_core.data.matrix`` CLI usage remain allowed.
"""

from __future__ import annotations

import json
import sys

from matrix_access_guard import guard_bash


def main() -> None:
    try:
        payload = json.load(sys.stdin) if not sys.stdin.isatty() else {}
    except Exception:
        payload = {}
    command = payload.get("tool_input", {}).get("command", "")
    if not command:
        return
    decision = guard_bash(command)
    if decision.block:
        print(json.dumps({"decision": "block", "reason": decision.reason}, ensure_ascii=False))


if __name__ == "__main__":
    main()
