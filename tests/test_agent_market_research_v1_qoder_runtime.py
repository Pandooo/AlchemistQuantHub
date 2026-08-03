from __future__ import annotations

import json
import shutil
import subprocess
import sys
from hashlib import sha256
from pathlib import Path

import pytest

from factor.panyue.agent_market_research_training.exploration.config import (
    load_project_config,
)
from factor.panyue.agent_market_research_training.exploration.qoder_runtime import (
    QoderJsonRuntime,
    QoderRuntimeError,
    _workspace_tool_audits,
    audit_retry_ledger,
)

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "factor/panyue/agent_market_research_training/config.yaml"


def test_qoder_decoder_uses_no_tools_no_session_and_parses_envelope() -> None:
    cfg = load_project_config(CONFIG)
    commands: list[list[str]] = []

    def fake_run(command, **kwargs):
        commands.append(list(command))
        if command[-1:] == ["--version"]:
            return subprocess.CompletedProcess(command, 0, "1.1.9\n", "")
        envelope = {
            "type": "result",
            "subtype": "success",
            "is_error": False,
            "result": json.dumps({"schema_version": "node_output.v1"}),
            "permission_denials": [],
            "usage": {
                "server_tool_use": {
                    "web_search_requests": 0,
                    "web_fetch_requests": 0,
                }
            },
        }
        return subprocess.CompletedProcess(
            command,
            0,
            json.dumps(envelope),
            "",
        )

    runtime = QoderJsonRuntime(cfg, run_command=fake_run)
    result = runtime.invoke(
        cfg,
        {
            "runtime": {
                "executor": "qodercli",
                "model": "DeepSeek-V4-Flash",
                "config_hash": cfg.config_hash,
            }
        },
        system_prompt="只输出 JSON。",
        role="decoder",
    )

    command = next(value for value in commands if "-p" in value)
    assert command[command.index("--tools") + 1] == ""
    assert "--no-session-persistence" in command
    assert command[command.index("--permission-mode") + 1] == "dont_ask"
    assert result.payload == {"schema_version": "node_output.v1"}
    assert result.cli_version == "1.1.9"


def test_qoder_runtime_rejects_wrong_model() -> None:
    cfg = load_project_config(CONFIG)
    runtime = QoderJsonRuntime(cfg, run_command=lambda *_args, **_kwargs: None)

    with pytest.raises(QoderRuntimeError, match="model"):
        runtime.invoke(
            cfg,
            {
                "runtime": {
                    "executor": "qodercli",
                    "model": "Kimi-K3",
                    "config_hash": cfg.config_hash,
                }
            },
            system_prompt="只输出 JSON。",
        )


def test_qoder_runtime_accepts_single_json_code_fence_as_transport_wrapper() -> None:
    cfg = load_project_config(CONFIG)

    def fake_run(command, **kwargs):
        if command[-1:] == ["--version"]:
            return subprocess.CompletedProcess(command, 0, "1.1.9\n", "")
        envelope = {
            "type": "result",
            "subtype": "success",
            "is_error": False,
            "result": '```json\n{"ok":true}\n```',
            "permission_denials": [],
        }
        return subprocess.CompletedProcess(
            command,
            0,
            json.dumps(envelope),
            "",
        )

    result = QoderJsonRuntime(cfg, run_command=fake_run).invoke(
        cfg,
        {
            "runtime": {
                "executor": "qodercli",
                "model": "DeepSeek-V4-Flash",
                "config_hash": cfg.config_hash,
            }
        },
        system_prompt="只输出 JSON。",
        role="decoder",
    )

    assert result.payload == {"ok": True}


def test_qoder_runtime_accepts_one_fenced_json_inside_transport_prose() -> None:
    cfg = load_project_config(CONFIG)

    def fake_run(command, **kwargs):
        if command[-1:] == ["--version"]:
            return subprocess.CompletedProcess(command, 0, "1.1.9\n", "")
        envelope = {
            "type": "result",
            "subtype": "success",
            "is_error": False,
            "result": '已完成结构化分析。\n```json\n{"ok":true}\n```',
            "permission_denials": [],
        }
        return subprocess.CompletedProcess(
            command,
            0,
            json.dumps(envelope),
            "",
        )

    result = QoderJsonRuntime(cfg, run_command=fake_run).invoke(
        cfg,
        {
            "runtime": {
                "executor": "qodercli",
                "model": "DeepSeek-V4-Flash",
                "config_hash": cfg.config_hash,
            }
        },
        system_prompt="只输出 JSON。",
        role="decoder",
    )

    assert result.payload == {"ok": True}


def test_qoder_runtime_retries_with_previous_error_only(
    tmp_path: Path,
) -> None:
    cfg = load_project_config(CONFIG)
    prompts: list[str] = []
    ledger_path = tmp_path / "retry_ledger.json"

    def fake_run(command, **kwargs):
        if command[-1:] == ["--version"]:
            return subprocess.CompletedProcess(command, 0, "1.1.9\n", "")
        prompts.append(kwargs["input"])
        payload = {"value": "wrong" if len(prompts) == 1 else "valid"}
        envelope = {
            "type": "result",
            "subtype": "success",
            "is_error": False,
            "result": json.dumps(payload),
            "permission_denials": [],
        }
        return subprocess.CompletedProcess(
            command,
            0,
            json.dumps(envelope),
            "",
        )

    def validate(payload, _returned_source_ids):
        if payload["value"] != "valid":
            raise ValueError("value schema invalid")
        return {"value": "normalized"}

    result = QoderJsonRuntime(cfg, run_command=fake_run).invoke(
        cfg,
        {
            "runtime": {
                "executor": "qodercli",
                "model": "DeepSeek-V4-Flash",
                "config_hash": cfg.config_hash,
            },
            "_attempt_ledger_path": str(ledger_path),
        },
        system_prompt="只输出 JSON。",
        role="decoder",
        payload_validator=validate,
    )

    ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
    assert prompts[0] != prompts[1]
    assert "qoder_retry_feedback.v1" not in prompts[0]
    assert "qoder_retry_feedback.v1" in prompts[1]
    assert "payload schema: value schema invalid" in prompts[1]
    assert '"value":"wrong"' not in prompts[1]
    assert ledger["attempts"][0]["retry_feedback"] is None
    assert ledger["attempts"][1]["retry_feedback"] == {
        "schema_version": "qoder_retry_feedback.v1",
        "attempt_number": 2,
        "previous_attempt_number": 1,
        "previous_status": "payload_schema_error",
        "previous_error": "payload schema: value schema invalid",
        "current_attempt_tool_state": "fresh_no_prior_tool_results",
        "required_response": "complete_replacement_only",
    }
    audit = audit_retry_ledger(cfg, ledger, role="decoder")
    assert audit["recovered_after_retry"] is True
    assert result.attempt_count == 2
    assert result.payload == {"value": "normalized"}


def test_qoder_runtime_redacts_business_values_from_retry_feedback(
    tmp_path: Path,
) -> None:
    cfg = load_project_config(CONFIG)
    prompts: list[str] = []
    ledger_path = tmp_path / "redacted_retry_ledger.json"
    sensitive_values = (
        "ricequant:smartag:news:7561508",
        "mac:article:000000000029954",
        "https://private.example/reports/hidden.html",
        "/srv/targets/hidden.json",
        "abcdef0123456789abcdef0123456789abcdef0123456789abcdef0123456789",
        "123456789012",
    )

    def fake_run(command, **kwargs):
        if command[-1:] == ["--version"]:
            return subprocess.CompletedProcess(command, 0, "1.1.9\n", "")
        prompts.append(kwargs["input"])
        envelope = {
            "type": "result",
            "subtype": "success",
            "is_error": False,
            "result": json.dumps({"ok": len(prompts) > 1}),
            "permission_denials": [],
        }
        return subprocess.CompletedProcess(command, 0, json.dumps(envelope), "")

    def validate(payload, _returned_source_ids):
        if payload["ok"] is not True:
            raise ValueError(
                "evidence 引用了不可见 document_id: "
                "['ricequant:smartag:news:7561508', "
                "'mac:article:000000000029954']; "
                "url=https://private.example/reports/hidden.html; "
                "path=/srv/targets/hidden.json; "
                "hash=abcdef0123456789abcdef0123456789"
                "abcdef0123456789abcdef0123456789; id=123456789012"
            )
        return payload

    QoderJsonRuntime(cfg, run_command=fake_run).invoke(
        cfg,
        {
            "runtime": {
                "executor": "qodercli",
                "model": "DeepSeek-V4-Flash",
                "config_hash": cfg.config_hash,
            },
            "_attempt_ledger_path": str(ledger_path),
        },
        system_prompt="只输出 JSON。",
        role="decoder",
        payload_validator=validate,
    )

    ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
    feedback_error = ledger["attempts"][1]["retry_feedback"]["previous_error"]
    for sensitive in sensitive_values:
        assert sensitive not in prompts[1]
        assert sensitive not in feedback_error
    assert "<redacted_document_id>" in feedback_error
    assert "<redacted_url>" in feedback_error
    assert "<redacted_path>" in feedback_error
    assert "<redacted_hash>" in feedback_error
    assert "<redacted_identifier>" in feedback_error
    audit_retry_ledger(cfg, ledger, role="decoder")


def test_qoder_runtime_resume_turns_interrupted_attempt_into_feedback(
    tmp_path: Path,
) -> None:
    cfg = load_project_config(CONFIG)
    ledger_path = tmp_path / "interrupted_ledger.json"

    def interrupted(command, **kwargs):
        if command[-1:] == ["--version"]:
            return subprocess.CompletedProcess(command, 0, "1.1.9\n", "")
        raise KeyboardInterrupt

    request = {
        "runtime": {
            "executor": "qodercli",
            "model": "DeepSeek-V4-Flash",
            "config_hash": cfg.config_hash,
        },
        "_attempt_ledger_path": str(ledger_path),
    }
    with pytest.raises(KeyboardInterrupt):
        QoderJsonRuntime(cfg, run_command=interrupted).invoke(
            cfg,
            request,
            system_prompt="只输出 JSON。",
            role="decoder",
        )

    prompts: list[str] = []

    def recovered(command, **kwargs):
        if command[-1:] == ["--version"]:
            return subprocess.CompletedProcess(command, 0, "1.1.9\n", "")
        prompts.append(kwargs["input"])
        envelope = {
            "type": "result",
            "subtype": "success",
            "is_error": False,
            "result": json.dumps({"ok": True}),
            "permission_denials": [],
        }
        return subprocess.CompletedProcess(
            command,
            0,
            json.dumps(envelope),
            "",
        )

    result = QoderJsonRuntime(cfg, run_command=recovered).invoke(
        cfg,
        request,
        system_prompt="只输出 JSON。",
        role="decoder",
    )
    ledger = json.loads(ledger_path.read_text(encoding="utf-8"))

    assert result.attempt_count == 2
    assert len(prompts) == 1
    assert "ended before a terminal ledger state" in prompts[0]
    assert audit_retry_ledger(cfg, ledger, role="decoder")["passed"] is True


def test_qoder_workspace_exposes_only_bash_and_news_mcp() -> None:
    cfg = load_project_config(CONFIG)
    commands: list[list[str]] = []
    plugin_manifests: list[dict[str, object]] = []
    plugin_hooks: list[dict[str, object]] = []

    def fake_run(command, **kwargs):
        commands.append(list(command))
        if command[-1:] == ["--version"]:
            return subprocess.CompletedProcess(command, 0, "1.1.9\n", "")
        plugin_root = Path(command[command.index("--plugin-dir") + 1])
        plugin_manifests.append(
            json.loads(
                (plugin_root / ".qoder-plugin/plugin.json").read_text(
                    encoding="utf-8"
                )
            )
        )
        plugin_hooks.append(
            json.loads(
                (plugin_root / "hooks/hooks.json").read_text(
                    encoding="utf-8"
                )
            )
        )
        envelope = {
            "type": "result",
            "subtype": "success",
            "is_error": False,
            "result": '{"ok":true}',
            "permission_denials": [],
        }
        return subprocess.CompletedProcess(command, 0, json.dumps(envelope), "")

    snapshot = {
        "schema_version": "sample_context_snapshot.v1",
        "config_hash": cfg.config_hash,
        "bundle_hash": "a" * 64,
        "target_asof": "2021-06-30T09:00:00",
        "records": [],
        "allowed_source_document_ids": [],
        "tool_query_contract": {
            "schema_version": "sample_tool_query_contract.v1",
            "local_data": {
                "argv": [
                    "python3",
                    "bin/query_local_data.py",
                    "--lookback-days",
                    "30",
                    "--match-mode",
                    "all",
                    "--limit",
                    "20",
                ],
                "query_hash": "b" * 64,
            },
            "market_news": {
                "arguments": {
                    "as_of": "2021-06-30T08:59:59.999999999",
                    "lookback_days": 30,
                    "keywords": [],
                    "match_mode": "all",
                    "limit": 20,
                }
            },
        },
    }
    result = QoderJsonRuntime(cfg, run_command=fake_run).invoke(
        cfg,
        {
            "runtime": {
                "executor": "qodercli",
                "model": "DeepSeek-V4-Flash",
                "config_hash": cfg.config_hash,
            },
            "_workspace_snapshot": snapshot,
        },
        system_prompt="只输出 JSON。",
        role="workspace",
    )

    command = next(value for value in commands if "-p" in value)
    assert command[command.index("--tools") + 1] == "Bash"
    assert command.count("--allowed-tools") == 1
    allowed_tools = command[command.index("--allowed-tools") + 1]
    assert allowed_tools == (
        "Bash(python3 bin/query_local_data.py --lookback-days 30 "
        "--match-mode all --limit 20),"
        "mcp__aqh_market_data__search_market_news"
    )
    assert "--strict-mcp-config" in command
    assert command[command.index("--setting-sources") + 1] == ""
    assert command[command.index("--max-model-request-retries") + 1] == "1"
    assert "--settings" not in command
    assert "--plugin-dir" in command
    assert plugin_manifests == [
        {
            "name": "aqh-workspace-guard",
            "version": "1.0.0",
            "description": "AQH isolated Workspace exact Bash guard.",
            "hooks": "./hooks/hooks.json",
        }
    ]
    assert set(plugin_hooks[0]["hooks"]) == {"PreToolUse"}
    assert result.tool_audits == ()


def test_workspace_audit_rejects_canonical_local_query_drift(
    tmp_path: Path,
) -> None:
    cfg = load_project_config(CONFIG)
    snapshot = {
        "bundle_hash": "c" * 64,
        "target_asof": "2021-06-30T09:00:00",
        "allowed_source_document_ids": [],
        "tool_query_contract": {
            "schema_version": "sample_tool_query_contract.v1",
            "local_data": {
                "argv": ["python3", "bin/query_local_data.py"],
                "query_hash": "a" * 64,
            },
            "market_news": {
                "arguments": {
                    "as_of": "2021-06-30T08:59:59.999999999",
                    "lookback_days": 30,
                    "keywords": [],
                    "match_mode": "all",
                    "limit": 20,
                }
            },
        },
    }
    audit_dir = tmp_path / "audit"
    audit_dir.mkdir()
    command = "python3 bin/query_local_data.py"
    command_hash = sha256(command.encode("utf-8")).hexdigest()
    (audit_dir / "bash_guard.jsonl").write_text(
        json.dumps(
            {
                "schema_version": "workspace_bash_guard_audit.v1",
                "tool": "Bash",
                "command_hash": command_hash,
                "expected_command_hash": command_hash,
                "allowed": True,
                "bundle_hash": "c" * 64,
            }
        )
        + "\n",
        encoding="utf-8",
    )
    (audit_dir / "local_data_queries.jsonl").write_text(
        json.dumps(
            {
                "schema_version": "workspace_tool_audit.v1",
                "tool": "local_data_query",
                "requested_argv": ["python3", "bin/query_local_data.py"],
                "query_hash": "b" * 64,
                "returned_document_ids": [],
            }
        )
        + "\n",
        encoding="utf-8",
    )

    with pytest.raises(QoderRuntimeError, match="canonical query"):
        _workspace_tool_audits(
            cfg,
            workspace=tmp_path,
            snapshot=snapshot,
        )


def test_workspace_bash_guard_allows_only_exact_command(
    tmp_path: Path,
) -> None:
    source = (
        ROOT
        / "factor/panyue/agent_market_research_training/exploration"
        / "workspace_bash_guard.py"
    )
    target = tmp_path / "bin/workspace_bash_guard.py"
    target.parent.mkdir()
    shutil.copyfile(source, target)
    (tmp_path / "data").mkdir()
    expected = "python3 bin/query_local_data.py --limit 20"
    (tmp_path / "data/allowed_bash_command.json").write_text(
        json.dumps(
            {
                "schema_version": "workspace_allowed_bash_command.v1",
                "bundle_hash": "d" * 64,
                "command": expected,
                "command_hash": sha256(expected.encode()).hexdigest(),
            }
        ),
        encoding="utf-8",
    )

    allowed = subprocess.run(
        [sys.executable, str(target), str(tmp_path)],
        input=json.dumps(
            {
                "hook_event_name": "PreToolUse",
                "tool_name": "Bash",
                "tool_input": {"command": expected},
            }
        ),
        text=True,
        capture_output=True,
        check=False,
    )
    denied = subprocess.run(
        [sys.executable, str(target), str(tmp_path)],
        input=json.dumps(
            {
                "hook_event_name": "PreToolUse",
                "tool_name": "Bash",
                "tool_input": {"command": "python3 -c 'print(1)'"},
            }
        ),
        text=True,
        capture_output=True,
        check=False,
    )

    assert allowed.returncode == denied.returncode == 0
    assert (
        json.loads(allowed.stdout)["hookSpecificOutput"]
        ["permissionDecision"]
        == "allow"
    )
    assert (
        json.loads(denied.stdout)["hookSpecificOutput"]
        ["permissionDecision"]
        == "deny"
    )
    audit = [
        json.loads(line)
        for line in (tmp_path / "audit/bash_guard.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
    ]
    assert [item["allowed"] for item in audit] == [True, False]


def test_qoder_attempt_ledger_replays_success_without_model_recall(
    tmp_path: Path,
) -> None:
    cfg = load_project_config(CONFIG)
    ledger_path = tmp_path / "attempt_ledger.json"
    model_calls = 0

    def fake_run(command, **kwargs):
        nonlocal model_calls
        if command[-1:] == ["--version"]:
            return subprocess.CompletedProcess(command, 0, "1.1.9\n", "")
        model_calls += 1
        value = "wrong" if model_calls == 1 else "valid"
        envelope = {
            "type": "result",
            "subtype": "success",
            "is_error": False,
            "result": json.dumps({"value": value}),
            "permission_denials": [],
        }
        return subprocess.CompletedProcess(
            command,
            0,
            json.dumps(envelope),
            "",
        )

    def validate(payload, _returned_source_ids):
        if payload["value"] != "valid":
            raise ValueError("invalid value")
        return payload

    request = {
        "runtime": {
            "executor": "qodercli",
            "model": "DeepSeek-V4-Flash",
            "config_hash": cfg.config_hash,
        },
        "_attempt_ledger_path": str(ledger_path),
    }
    first = QoderJsonRuntime(cfg, run_command=fake_run).invoke(
        cfg,
        request,
        system_prompt="只输出 JSON。",
        role="decoder",
        payload_validator=validate,
    )

    def cached_only(command, **kwargs):
        if command[-1:] == ["--version"]:
            return subprocess.CompletedProcess(command, 0, "1.1.9\n", "")
        raise AssertionError("缓存命中后不得再次调用模型")

    replay = QoderJsonRuntime(cfg, run_command=cached_only).invoke(
        cfg,
        request,
        system_prompt="只输出 JSON。",
        role="decoder",
        payload_validator=validate,
    )
    ledger = json.loads(ledger_path.read_text(encoding="utf-8"))

    assert model_calls == 2
    assert [item["status"] for item in ledger["attempts"]] == [
        "payload_schema_error",
        "success",
    ]
    assert first.response_hash == replay.response_hash
    assert first.attempt_audit_hash == replay.attempt_audit_hash
