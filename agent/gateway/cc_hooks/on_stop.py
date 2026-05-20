#!/usr/bin/env python3
"""CC Hook: Stop

当 Claude Code 进程正常结束或异常停止时触发。
写入停止标记文件, 由 gateway daemon 读取后清理状态。

用法 (在 .claude/settings.local.json 中配置):
  .venv/bin/python3 agent/gateway/cc_hooks/on_stop.py
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

STATE_DIR = Path(__file__).resolve().parent / ".state"
STATE_DIR.mkdir(parents=True, exist_ok=True)
LOG_DIR = Path(__file__).resolve().parents[3] / "logs"
LOG_DIR.mkdir(parents=True, exist_ok=True)
NOTIFY_LOG = LOG_DIR / "gateway_notifications.jsonl"


def _read_stdin_payload() -> dict:
    """从 stdin 读取 CC hook JSON payload。"""
    try:
        if not sys.stdin.isatty():
            return json.load(sys.stdin)
    except Exception:
        pass
    return {}


def main():
    payload = _read_stdin_payload()

    cc_pid = os.getpid()
    parent_pid = os.getppid()

    # 向上遍历进程树找到 PTY shell pid
    shell_pid = parent_pid
    try:
        result = subprocess.run(
            ["ps", "-o", "pid=,ppid=", "-ax"],
            capture_output=True, text=True, timeout=2,
        )
        pid_map = {}
        for line in result.stdout.strip().split("\n"):
            parts = line.split()
            if len(parts) == 2:
                try:
                    pid_map[int(parts[0])] = int(parts[1])
                except ValueError:
                    continue
        cur = parent_pid
        chain = [cur]
        while cur in pid_map and pid_map[cur] > 1:
            cur = pid_map[cur]
            chain.append(cur)
        shell_pid = chain[-1] if chain else parent_pid
    except Exception:
        pass

    # 写停止标记文件
    marker = STATE_DIR / f"stopped_{parent_pid}.json"
    marker.write_text(json.dumps({
        "cc_pid": parent_pid,
        "shell_pid": shell_pid,
        "stopped_at": datetime.now().isoformat(timespec="seconds"),
    }, ensure_ascii=False), encoding="utf-8")

    # 写通知日志
    entry = {
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "level": "info",
        "message": f"Claude Code 进程已停止 (cc_pid={parent_pid}, shell_pid={shell_pid})",
        "context": {"source": "cc_hook", "hook": "on_stop", "cc_pid": parent_pid, "shell_pid": shell_pid},
    }
    with open(NOTIFY_LOG, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")

    # 清理 parquet read guard 状态文件
    md_state = STATE_DIR / f"md_reads_{parent_pid}.json"
    if md_state.exists():
        md_state.unlink(missing_ok=True)

    # 外部通知
    try:
        sys.path.insert(0, str(Path(__file__).parent))
        from notify import notify
        stop_reason = payload.get("stop_reason", "") or payload.get("reason", "")
        now_str = datetime.now().strftime("%H:%M:%S")
        msg = f"[{now_str}] CC 已停止 (pid={parent_pid})"
        if stop_reason:
            msg += f" — {stop_reason}"
        notify(msg, title="CC 已停止")
    except Exception:
        pass


if __name__ == "__main__":
    main()
