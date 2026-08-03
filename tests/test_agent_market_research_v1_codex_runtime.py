from __future__ import annotations

import json
from pathlib import Path
import subprocess

import pytest

from factor.panyue.agent_market_research_training.exploration.codex_runtime import (
    CodexJsonRuntime,
    CodexRuntimeError,
)
from factor.panyue.agent_market_research_training.exploration.config import (
    load_project_config,
)


ROOT = Path(__file__).resolve().parents[1]
PROJECT = ROOT / "factor/panyue/agent_market_research_training"


def test_codex_runtime_is_ephemeral_schema_constrained_and_config_bound(
    tmp_path: Path,
) -> None:
    cfg = load_project_config(PROJECT / "config.yaml")
    commands: list[list[str]] = []

    def fake_run(command, **kwargs):
        commands.append(list(command))
        if command[-1:] == ["--version"]:
            return subprocess.CompletedProcess(command, 0, "codex-cli test\n", "")
        output_index = command.index("--output-last-message") + 1
        Path(command[output_index]).write_text(
            json.dumps({"ok": True}), encoding="utf-8"
        )
        return subprocess.CompletedProcess(command, 0, "", "")

    schema = tmp_path / "schema.json"
    schema.write_text(
        '{"type":"object","properties":{"ok":{"type":"boolean"}},"required":["ok"]}',
        encoding="utf-8",
    )
    prompt = tmp_path / "prompt.txt"
    prompt.write_text("只输出 JSON。", encoding="utf-8")
    runtime = CodexJsonRuntime(cfg, run_command=fake_run)
    result = runtime.invoke(
        cfg,
        {
            "runtime": {
                "model": "gpt-5.6-terra",
                "reasoning_effort": "xhigh",
                "config_hash": cfg.config_hash,
            },
            "input": {"x": 1},
        },
        system_prompt_path=prompt,
        output_schema_path=schema,
    )

    assert result.payload == {"ok": True}
    command = commands[0]
    assert "--ephemeral" in command
    assert "--ignore-rules" in command
    assert command[command.index("--sandbox") + 1] == "read-only"
    assert "--ask-for-approval" not in command
    assert command[command.index("--model") + 1] == "gpt-5.6-terra"


def test_codex_runtime_rejects_wrong_control_model(tmp_path: Path) -> None:
    cfg = load_project_config(PROJECT / "config.yaml")
    runtime = CodexJsonRuntime(cfg, run_command=lambda *_args, **_kwargs: None)
    prompt = tmp_path / "prompt.txt"
    schema = tmp_path / "schema.json"
    prompt.write_text("x", encoding="utf-8")
    schema.write_text('{"type":"object"}', encoding="utf-8")

    with pytest.raises(CodexRuntimeError, match="允许角色"):
        runtime.invoke(
            cfg,
            {
                "runtime": {
                    "model": "gpt-5.6-sol",
                    "reasoning_effort": "xhigh",
                    "config_hash": cfg.config_hash,
                }
            },
            system_prompt_path=prompt,
            output_schema_path=schema,
        )
