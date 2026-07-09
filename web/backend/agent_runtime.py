"""Agent runtime helpers for Web-dispatched Claude/Codex tasks."""

from __future__ import annotations

import os
import shutil
import subprocess
from typing import Literal

from fastapi import HTTPException

from data.pipeline.base.config import get_config

AgentEngine = Literal["claude", "codex"]


def get_default_agent_engine() -> AgentEngine:
    raw = str(get_config().get("agent", "default_engine", default="codex") or "codex").lower()
    return "claude" if raw == "claude" else "codex"


def agent_runtime_payload() -> dict:
    return {
        "default_engine": get_default_agent_engine(),
        "engines": [
            {"value": "codex", "label": "Codex", "command": "codex exec"},
            {"value": "claude", "label": "Claude", "command": "claude -p"},
        ],
    }


def resolve_cli(engine: AgentEngine) -> str:
    env_name = "CLAUDE_CLI" if engine == "claude" else "CODEX_CLI"
    cli = os.environ.get(env_name, "claude" if engine == "claude" else "codex")
    resolved = shutil.which(cli)
    if not resolved:
        raise HTTPException(500, f"{engine} CLI 未找到 (期望命令 `{cli}`, 可用 env {env_name} 覆盖)")
    return resolved


def one_shot_cmd(engine: AgentEngine, prompt: str, *, model: str = "sonnet") -> list[str]:
    cli = resolve_cli(engine)
    if engine == "claude":
        return [
            cli,
            "--model",
            model,
            "-p",
            prompt,
            "--output-format",
            "json",
            "--no-session-persistence",
            "--permission-mode",
            "default",
        ]
    return [cli, "exec", prompt]


def detached_cmd(
    engine: AgentEngine,
    prompt: str,
    *,
    model: str,
    session_id: str | None,
) -> list[str]:
    cli = resolve_cli(engine)
    if engine == "claude":
        if not session_id:
            raise ValueError("claude detached command requires session_id")
        return [
            cli,
            "--model",
            model,
            "--session-id",
            session_id,
            "--permission-mode",
            "acceptEdits",
            "--output-format",
            "stream-json",
            "--verbose",
            "-p",
            prompt,
        ]
    return [cli, "exec", prompt]


def extract_agent_text(engine: AgentEngine, stdout: str) -> str:
    if engine != "claude":
        return stdout.strip()
    import json

    try:
        wrapper = json.loads(stdout)
        return str(wrapper.get("result", "")).strip()
    except json.JSONDecodeError:
        return stdout.strip()


def run_one_shot(
    engine: AgentEngine,
    prompt: str,
    *,
    cwd: str,
    model: str = "sonnet",
    timeout: int = 120,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        one_shot_cmd(engine, prompt, model=model),
        cwd=cwd,
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def resume_command(engine: AgentEngine, session_id: str) -> str:
    if engine == "claude":
        return f"claude --resume {session_id}"
    return "codex exec"
