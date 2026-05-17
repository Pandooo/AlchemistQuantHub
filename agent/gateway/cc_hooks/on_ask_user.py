#!/usr/bin/env python3
"""CC Hook: PreToolUse -> AskUserQuestion

当 Claude Code 即将调用 AskUserQuestion 等待用户输入时触发 (PreToolUse)。
记录时间戳到状态文件, 启动后台计时器, 超时后通过 notifier 发送提醒。

必须配置在 PreToolUse 而非 PostToolUse — AskUserQuestion 的 PostToolUse
在用户回答之后才触发, 届时通知已无意义。

用法 (在 .claude/settings.local.json 中配置):
  .venv/bin/python3 agent/gateway/cc_hooks/on_ask_user.py --timeout 600
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

STATE_DIR = Path(__file__).resolve().parent / ".state"
STATE_DIR.mkdir(parents=True, exist_ok=True)

LOG_DIR = Path(__file__).resolve().parents[3] / "logs"
LOG_DIR.mkdir(parents=True, exist_ok=True)
NOTIFY_LOG = LOG_DIR / "gateway_notifications.jsonl"


def _write_state(data: dict) -> None:
    """写入状态文件, 以 CC 父进程 PID 为标识。"""
    pid = os.getppid()
    state_file = STATE_DIR / f"pid_{pid}.json"
    data["pid"] = pid
    data["updated_at"] = datetime.now().isoformat(timespec="seconds")
    state_file.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def _append_notification(message: str, level: str = "warning") -> None:
    """追加通知到日志文件。"""
    entry = {
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "level": level,
        "message": message,
        "context": {"source": "cc_hook", "hook": "on_ask_user"},
    }
    with open(NOTIFY_LOG, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def _timeout_watcher(timeout: int) -> None:
    """后台线程: 等待 timeout 秒后检查是否仍在等待, 是则发通知。"""
    time.sleep(timeout)
    pid = os.getppid()
    state_file = STATE_DIR / f"pid_{pid}.json"
    if state_file.exists():
        try:
            data = json.loads(state_file.read_text(encoding="utf-8"))
            if data.get("waiting_for_user"):
                minutes = timeout // 60
                msg = f"Claude Code 等待用户输入已超过 {minutes} 分钟, 请检查终端"
                _append_notification(msg, "warning")
                # 外部通知
                sys.path.insert(0, str(Path(__file__).parent))
                from notify import notify
                notify(msg, title="CC 等待超时")
        except Exception:
            pass


def _read_stdin_payload() -> dict:
    """从 stdin 读取 CC hook JSON payload。"""
    try:
        if not sys.stdin.isatty():
            return json.load(sys.stdin)
    except Exception:
        pass
    return {}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--timeout", type=int, default=600, help="超时阈值 (秒)")
    args = parser.parse_args()

    payload = _read_stdin_payload()
    tool_input = payload.get("tool_input", {})
    question = tool_input.get("question", "") or tool_input.get("text", "")

    _write_state({
        "waiting_for_user": True,
        "asked_at": datetime.now().isoformat(timespec="seconds"),
        "timeout": args.timeout,
        "question": question[:500] if question else "",
    })

    _append_notification(
        "Claude Code 正在等待用户输入 (AskUserQuestion)",
        level="info",
    )

    # 外部通知
    try:
        sys.path.insert(0, str(Path(__file__).parent))
        from notify import notify
        msg = "Claude Code 等待用户输入"
        q_display = ""
        if question:
            q_display = question[:200] + ("..." if len(question) > 200 else "")
            msg += f": {q_display}"
        notify(msg, title="CC 等待输入", body=q_display or "请检查终端")
    except Exception:
        pass

    # 启动超时监控线程 (守护线程, CC 进程结束时自动退出)
    watcher = threading.Thread(target=_timeout_watcher, args=(args.timeout,), daemon=True)
    watcher.start()


if __name__ == "__main__":
    main()
