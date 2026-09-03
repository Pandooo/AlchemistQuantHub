#!/usr/bin/env python3
"""隔离、无会话且带工具污染门的 Codex 文本执行器。"""

from __future__ import annotations

import json
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

DEFAULT_TRAINING_LLM_EXECUTOR = "codex"
DEFAULT_TRAINING_LLM_MODEL = "gpt-5.6-sol"
DEFAULT_TRAINING_LLM_REASONING_EFFORT = "xhigh"
CODEX_TEXT_INPUT_PROTOCOL = "codex_stdin_ephemeral.v1"

# 传输 error 可以与 HTTPS 回退后的合法回答同时出现；它不是工具访问。
SAFE_CODEX_ITEM_TYPES = frozenset({"agent_message", "reasoning", "error"})


@dataclass(frozen=True)
class CodexTextResult:
    text: str
    thread_id: str
    item_types: tuple[str, ...]
    tool_item_types: tuple[str, ...]
    usage: dict[str, int]
    elapsed_seconds: float
    stderr: str

    @property
    def audit(self) -> dict[str, Any]:
        return {
            "input_protocol": CODEX_TEXT_INPUT_PROTOCOL,
            "thread_id": self.thread_id,
            "item_types": list(self.item_types),
            "tool_item_types": list(self.tool_item_types),
            "context_contaminated": bool(self.tool_item_types),
            "usage": self.usage,
            "elapsed_seconds": self.elapsed_seconds,
        }


def build_codex_text_command(
    *,
    executable: str,
    model: str,
    reasoning_effort: str,
    output_path: Path,
) -> list[str]:
    if not executable.strip():
        raise ValueError("Codex executable 不能为空")
    if not model.strip():
        raise ValueError("Codex model 不能为空")
    if not reasoning_effort.strip():
        raise ValueError("Codex reasoning effort 不能为空")
    return [
        executable,
        "-c",
        f"model_reasoning_effort={reasoning_effort}",
        "--model",
        model,
        "exec",
        "--ephemeral",
        "--sandbox",
        "read-only",
        "--skip-git-repo-check",
        "--json",
        "--color",
        "never",
        "--output-last-message",
        str(output_path),
        "-",
    ]


def parse_codex_events(stdout: str) -> dict[str, Any]:
    thread_id = ""
    item_types: set[str] = set()
    tool_item_types: set[str] = set()
    usage: dict[str, int] = {}
    for line_number, line in enumerate(stdout.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Codex JSON事件流第{line_number}行不是合法JSON") from exc
        if not isinstance(event, dict):
            raise ValueError(f"Codex JSON事件流第{line_number}行不是object")
        if event.get("type") == "thread.started":
            candidate = event.get("thread_id")
            if isinstance(candidate, str):
                thread_id = candidate
        item = event.get("item")
        if isinstance(item, dict):
            item_type = item.get("type")
            if isinstance(item_type, str):
                item_types.add(item_type)
                if item_type not in SAFE_CODEX_ITEM_TYPES:
                    tool_item_types.add(item_type)
        if event.get("type") == "turn.completed":
            candidate_usage = event.get("usage")
            if isinstance(candidate_usage, dict):
                usage = {str(key): int(value) for key, value in candidate_usage.items() if isinstance(value, int)}
    return {
        "thread_id": thread_id,
        "item_types": tuple(sorted(item_types)),
        "tool_item_types": tuple(sorted(tool_item_types)),
        "usage": usage,
    }


def invoke_codex_text(
    prompt: str,
    *,
    executable: str = DEFAULT_TRAINING_LLM_EXECUTOR,
    model: str = DEFAULT_TRAINING_LLM_MODEL,
    reasoning_effort: str = DEFAULT_TRAINING_LLM_REASONING_EFFORT,
    timeout_seconds: int = 600,
) -> CodexTextResult:
    if not prompt.strip():
        raise ValueError("Codex prompt 不能为空")
    if timeout_seconds <= 0:
        raise ValueError("Codex timeout_seconds 必须 > 0")
    with tempfile.TemporaryDirectory(prefix="aqh_codex_text_") as directory:
        isolated_cwd = Path(directory)
        output_path = isolated_cwd / "final_message.txt"
        command = build_codex_text_command(
            executable=executable,
            model=model,
            reasoning_effort=reasoning_effort,
            output_path=output_path,
        )
        started = time.monotonic()
        completed = subprocess.run(
            command,
            cwd=isolated_cwd,
            input=prompt,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
        )
        elapsed_seconds = time.monotonic() - started
        if completed.returncode != 0:
            raise RuntimeError(f"codex returncode={completed.returncode}: {completed.stderr.strip()[-2000:]}")
        audit = parse_codex_events(completed.stdout)
        if audit["tool_item_types"]:
            raise RuntimeError(f"Codex发生上下文污染，拒绝结果: tool_item_types={list(audit['tool_item_types'])}")
        if not output_path.is_file():
            raise ValueError("Codex成功退出但没有 output-last-message")
        text = output_path.read_text(encoding="utf-8").strip()
        if not text:
            raise ValueError("Codex最终消息为空")
        return CodexTextResult(
            text=text,
            thread_id=str(audit["thread_id"]),
            item_types=tuple(audit["item_types"]),
            tool_item_types=tuple(audit["tool_item_types"]),
            usage=dict(audit["usage"]),
            elapsed_seconds=elapsed_seconds,
            stderr=completed.stderr,
        )
