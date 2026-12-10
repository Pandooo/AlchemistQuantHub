"""v2 Qoder JSON runtime：无会话、隔离工具、可恢复逐调用账本。"""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from typing import Any

from .v2_config import V2ConfigBound, V2ProjectConfig

V2_QODER_LEDGER_SCHEMA = "v2_qoder_attempt_ledger.v1"
V2_QODER_RUNTIME_SCHEMA = "v2_qoder_json_runtime.v1"
V2_RUNTIME_PLUGIN_NAME = "aqh-v2-workspace-guard"


class V2QoderRuntimeError(RuntimeError):
    """Qoder CLI、JSON envelope、工具或恢复账本违反 v2 合同。"""


V2PayloadValidator = Callable[[Mapping[str, Any]], Mapping[str, Any]]
V2RunCommand = Callable[..., subprocess.CompletedProcess[str]]


def _canonical_json(value: Any) -> str:
    if isinstance(value, Mapping):
        value = {str(key): item for key, item in value.items()}
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _hash_text(value: str) -> str:
    return sha256(value.encode("utf-8")).hexdigest()


def _atomic_json(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_bytes(
        (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode(
            "utf-8"
        )
    )
    os.replace(temporary, path)


def _ledger_hash(value: Mapping[str, Any]) -> str:
    return _hash_text(
        _canonical_json({key: item for key, item in value.items() if key != "ledger_hash"})
    )


def _write_ledger(path: Path, value: dict[str, Any]) -> None:
    value["ledger_hash"] = _ledger_hash(value)
    _atomic_json(path, value)


def _read_json_lines(path: Path) -> tuple[dict[str, Any], ...]:
    if not path.is_file():
        return tuple()
    values: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError as exc:
            raise V2QoderRuntimeError(f"工具审计不是 JSONL: {path}") from exc
        if not isinstance(value, dict):
            raise V2QoderRuntimeError(f"工具审计顶层不是对象: {path}")
        values.append(value)
    return tuple(values)


@dataclass(frozen=True)
class V2QoderInvocation:
    payload: dict[str, Any]
    envelope: dict[str, Any]
    model: str
    cli_version: str
    request_hash: str
    system_prompt_hash: str
    response_hash: str
    envelope_hash: str
    tool_contract_hash: str
    tool_audits: tuple[dict[str, Any], ...]
    attempt_count: int
    wall_time_ms: int
    cache_hit: bool
    executor: str = "qodercli"
    reasoning_effort: str | None = None

    def to_dict(self) -> dict[str, Any]:
        value = asdict(self)
        value["tool_audits"] = list(self.tool_audits)
        return value


class V2QoderRuntime(V2ConfigBound):
    """单节点激活边界；并行由 workflow 的 barrier runner 负责。"""

    def __init__(
        self,
        cfg: V2ProjectConfig,
        *,
        run_command: V2RunCommand = subprocess.run,
        executable: str = "qodercli",
    ) -> None:
        super().__init__(cfg)
        self._run_command = run_command
        self._executable = executable
        self._cli_version_cache: str | None = None

    def invoke(
        self,
        cfg: V2ProjectConfig,
        request: Mapping[str, Any],
        *,
        system_prompt: str,
        model_role: str,
        expected_schema: str,
        ledger_path: str | Path,
        payload_validator: V2PayloadValidator,
        workspace_snapshot: Mapping[str, Any] | None = None,
        allow_tools: bool,
    ) -> V2QoderInvocation:
        self.require_config(cfg)
        if model_role not in {"workspace", "generation", "backward"}:
            raise V2QoderRuntimeError(f"未知 model_role: {model_role!r}")
        if not system_prompt.strip() or not expected_schema.strip():
            raise V2QoderRuntimeError("system_prompt/expected_schema 不得为空")
        if allow_tools != (workspace_snapshot is not None):
            raise V2QoderRuntimeError("allow_tools 与 workspace_snapshot 必须同步")
        model_cfg = cfg.get(f"models.{model_role}")
        if model_cfg.get("inherit_workspace_runtime") is True:
            runtime_cfg = cfg.get("models.workspace")
            model = str(model_cfg["model"])
        else:
            runtime_cfg = model_cfg
            model = str(runtime_cfg["model"])
        if str(runtime_cfg["executor"]) != "qodercli":
            raise V2QoderRuntimeError("v2 节点 executor 必须是 qodercli")
        if str(runtime_cfg["permission_mode"]) != "dont_ask":
            raise V2QoderRuntimeError("permission_mode 必须是 dont_ask")
        if runtime_cfg["session_persistence"] is not False:
            raise V2QoderRuntimeError("session_persistence 必须关闭")
        cli_version = self._cli_version(cfg)
        expected_cli = str(runtime_cfg["expected_cli_version"])
        if cli_version != expected_cli:
            raise V2QoderRuntimeError(
                f"qodercli version 漂移: expected={expected_cli}, actual={cli_version}"
            )

        public_request = dict(request)
        if any(str(key).startswith("_") for key in public_request):
            raise V2QoderRuntimeError("公开 request 不得含私有下划线键")
        request_core = {
            "runtime_schema": V2_QODER_RUNTIME_SCHEMA,
            "config_hash": cfg.config_hash,
            "model_role": model_role,
            "model": model,
            "expected_schema": expected_schema,
            "request": public_request,
            "workspace_snapshot_hash": (
                _hash_text(_canonical_json(workspace_snapshot))
                if workspace_snapshot is not None
                else None
            ),
        }
        request_hash = _hash_text(_canonical_json(request_core))
        system_prompt_hash = _hash_text(system_prompt)
        tool_contract_hash = self._tool_contract_hash(
            cfg,
            workspace_snapshot=workspace_snapshot,
            allow_tools=allow_tools,
        )
        identity = {
            "schema_version": V2_QODER_LEDGER_SCHEMA,
            "config_hash": cfg.config_hash,
            "request_hash": request_hash,
            "system_prompt_hash": system_prompt_hash,
            "tool_contract_hash": tool_contract_hash,
            "model_role": model_role,
            "model": model,
            "cli_version": cli_version,
            "expected_schema": expected_schema,
        }
        path = Path(ledger_path)
        ledger = self._load_or_initialize_ledger(cfg, path, identity)
        cached = ledger.get("successful_invocation")
        if isinstance(cached, Mapping):
            invocation = self._invocation_from_cache(cfg, cached)
            if (
                invocation.request_hash != request_hash
                or invocation.system_prompt_hash != system_prompt_hash
                or invocation.tool_contract_hash != tool_contract_hash
            ):
                raise V2QoderRuntimeError("cached invocation 身份漂移")
            validated = dict(payload_validator(invocation.payload))
            if _hash_text(_canonical_json(validated)) != invocation.response_hash:
                raise V2QoderRuntimeError("cached response 经 validator 后漂移")
            return V2QoderInvocation(
                **{
                    **invocation.to_dict(),
                    "tool_audits": invocation.tool_audits,
                    "cache_hit": True,
                }
            )

        max_attempts = int(runtime_cfg["max_attempts"])
        timeout_seconds = int(runtime_cfg["timeout_seconds"])
        if len(ledger["attempts"]) >= max_attempts:
            raise V2QoderRuntimeError("节点 activation 已耗尽 max_attempts")
        prompt = (
            "以下是当前节点的唯一输入 JSON。严格遵守系统提示，禁止访问隐藏目标。"
            f"最终只输出符合 {expected_schema} 的 JSON 对象，不加 Markdown：\n"
            + _canonical_json(public_request)
        )
        started_all = time.monotonic()
        for attempt in range(len(ledger["attempts"]) + 1, max_attempts + 1):
            previous = ledger["attempts"][-1] if ledger["attempts"] else None
            activation = prompt
            if previous is not None:
                activation += (
                    "\n上一 activation 未通过确定性合同。不要引用上一输出或工具状态；"
                    "当前是全新会话。失败类型："
                    + str(previous.get("status") or "unknown")
                    + "；修正方向："
                    + str(previous.get("error_class") or "contract_validation")
                    + "；合同错误："
                    + str(previous.get("validation_error") or "按response_schema完整输出精确字段")
                    + "。请返回完整替换 JSON。"
                )
            attempt_record = {
                "attempt": attempt,
                "status": "started",
                "activation_hash": _hash_text(activation),
                "started_at": datetime.utcnow().isoformat() + "Z",
            }
            ledger["attempts"].append(attempt_record)
            _write_ledger(path, ledger)
            workspace = Path(tempfile.mkdtemp(prefix=f"aqh_v2_{model_role}_"))
            attempt_started = time.monotonic()
            payload: dict[str, Any] | None = None
            try:
                runtime_material = self._materialize_runtime(
                    cfg,
                    workspace=workspace,
                    workspace_snapshot=workspace_snapshot,
                    allow_tools=allow_tools,
                )
                command = self._command(
                    cfg,
                    runtime_cfg=runtime_cfg,
                    model=model,
                    system_prompt=system_prompt,
                    workspace=workspace,
                    runtime_material=runtime_material,
                    allow_tools=allow_tools,
                )
                try:
                    completed = self._run_command(
                        command,
                        input=activation,
                        text=True,
                        capture_output=True,
                        check=False,
                        timeout=timeout_seconds,
                    )
                except subprocess.TimeoutExpired:
                    attempt_record.update(
                        {
                            "status": "timeout",
                            "error_class": "timeout",
                            "wall_time_ms": int(
                                (time.monotonic() - attempt_started) * 1000
                            ),
                        }
                    )
                    _write_ledger(path, ledger)
                    continue
                if completed.returncode != 0:
                    attempt_record.update(
                        {
                            "status": "process_exit",
                            "error_class": f"exit_{completed.returncode}",
                            "stdout_hash": _hash_text(str(completed.stdout or "")),
                            "stderr_hash": _hash_text(str(completed.stderr or "")),
                            "wall_time_ms": int(
                                (time.monotonic() - attempt_started) * 1000
                            ),
                        }
                    )
                    _write_ledger(path, ledger)
                    continue
                try:
                    envelope = self._parse_envelope(cfg, completed.stdout)
                    payload = self._parse_payload(cfg, envelope)
                    validated = dict(payload_validator(payload))
                    if validated.get("schema_version") != expected_schema:
                        raise V2QoderRuntimeError(
                            "payload schema_version 与节点合同不一致"
                        )
                    tool_audits = self._validate_tool_audits(
                        cfg,
                        workspace=workspace,
                        snapshot=workspace_snapshot,
                        allow_tools=allow_tools,
                    )
                except (RuntimeError, KeyError, TypeError, ValueError) as exc:
                    validation_error = str(exc)[:1000]
                    attempt_record.update(
                        {
                            "status": "contract_error",
                            "error_class": type(exc).__name__,
                            "validation_error": validation_error,
                            "error_hash": _hash_text(str(exc)),
                            "stdout_hash": _hash_text(str(completed.stdout or "")),
                            "stderr_hash": _hash_text(str(completed.stderr or "")),
                            "wall_time_ms": int(
                                (time.monotonic() - attempt_started) * 1000
                            ),
                        }
                    )
                    if payload is not None:
                        attempt_record["payload_schema_version"] = payload.get(
                            "schema_version"
                        )
                        attempt_record["payload_keys"] = sorted(map(str, payload))
                    _write_ledger(path, ledger)
                    continue
                wall_time_ms = int((time.monotonic() - started_all) * 1000)
                invocation = V2QoderInvocation(
                    payload=validated,
                    envelope=dict(envelope),
                    model=model,
                    cli_version=cli_version,
                    request_hash=request_hash,
                    system_prompt_hash=system_prompt_hash,
                    response_hash=_hash_text(_canonical_json(validated)),
                    envelope_hash=_hash_text(_canonical_json(envelope)),
                    tool_contract_hash=tool_contract_hash,
                    tool_audits=tool_audits,
                    attempt_count=attempt,
                    wall_time_ms=wall_time_ms,
                    cache_hit=False,
                )
                attempt_record.update(
                    {
                        "status": "success",
                        "response_hash": invocation.response_hash,
                        "envelope_hash": invocation.envelope_hash,
                        "tool_audit_hash": _hash_text(
                            _canonical_json(tool_audits)
                        ),
                        "wall_time_ms": int(
                            (time.monotonic() - attempt_started) * 1000
                        ),
                    }
                )
                ledger["successful_invocation"] = invocation.to_dict()
                _write_ledger(path, ledger)
                return invocation
            finally:
                shutil.rmtree(workspace, ignore_errors=True)
        raise V2QoderRuntimeError("节点 activation 在冻结预算内未成功")

    def _cli_version(self, cfg: V2ProjectConfig) -> str:
        self.require_config(cfg)
        if self._cli_version_cache is not None:
            return self._cli_version_cache
        completed = self._run_command(
            [self._executable, "--version"],
            text=True,
            capture_output=True,
            check=False,
            timeout=30,
        )
        if completed.returncode != 0:
            raise V2QoderRuntimeError("qodercli --version 失败")
        value = str(completed.stdout or "").strip().removeprefix("qodercli ")
        if not re.fullmatch(r"\d+\.\d+\.\d+", value):
            raise V2QoderRuntimeError(f"qodercli version 非法: {value!r}")
        self._cli_version_cache = value
        return value

    def _load_or_initialize_ledger(
        self,
        cfg: V2ProjectConfig,
        path: Path,
        identity: Mapping[str, Any],
    ) -> dict[str, Any]:
        self.require_config(cfg)
        if not path.is_file():
            value = {**identity, "attempts": [], "successful_invocation": None}
            _write_ledger(path, value)
            return value
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise V2QoderRuntimeError("attempt ledger 非法") from exc
        if not isinstance(value, dict) or value.get("ledger_hash") != _ledger_hash(value):
            raise V2QoderRuntimeError("attempt ledger hash 失败")
        for key, expected in identity.items():
            if value.get(key) != expected:
                raise V2QoderRuntimeError(f"attempt ledger {key} 身份漂移")
        attempts = value.get("attempts")
        if not isinstance(attempts, list):
            raise V2QoderRuntimeError("attempt ledger attempts 非法")
        if [item.get("attempt") for item in attempts] != list(
            range(1, len(attempts) + 1)
        ):
            raise V2QoderRuntimeError("attempt ledger 序号不连续")
        if attempts and attempts[-1].get("status") == "started":
            attempts[-1].update(
                {
                    "status": "interrupted",
                    "error_class": "process_interrupted_before_terminal_state",
                }
            )
            _write_ledger(path, value)
        if any(item.get("status") == "success" for item in attempts) != isinstance(
            value.get("successful_invocation"), Mapping
        ):
            raise V2QoderRuntimeError("attempt ledger success 状态不闭合")
        return value

    def _invocation_from_cache(
        self,
        cfg: V2ProjectConfig,
        value: Mapping[str, Any],
    ) -> V2QoderInvocation:
        self.require_config(cfg)
        try:
            return V2QoderInvocation(
                payload=dict(value["payload"]),
                envelope=dict(value["envelope"]),
                model=str(value["model"]),
                cli_version=str(value["cli_version"]),
                request_hash=str(value["request_hash"]),
                system_prompt_hash=str(value["system_prompt_hash"]),
                response_hash=str(value["response_hash"]),
                envelope_hash=str(value["envelope_hash"]),
                tool_contract_hash=str(value["tool_contract_hash"]),
                tool_audits=tuple(dict(item) for item in value["tool_audits"]),
                attempt_count=int(value["attempt_count"]),
                wall_time_ms=int(value["wall_time_ms"]),
                cache_hit=bool(value.get("cache_hit", False)),
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise V2QoderRuntimeError("cached invocation 结构非法") from exc

    def _tool_contract_hash(
        self,
        cfg: V2ProjectConfig,
        *,
        workspace_snapshot: Mapping[str, Any] | None,
        allow_tools: bool,
    ) -> str:
        self.require_config(cfg)
        if not allow_tools:
            return _hash_text(
                _canonical_json(
                    {
                        "tools": [],
                        "settings_sources": [],
                        "runtime": V2_QODER_RUNTIME_SCHEMA,
                    }
                )
            )
        if workspace_snapshot is None:
            raise V2QoderRuntimeError("工具合同缺 snapshot")
        sources = (
            Path(__file__).with_name("v2_local_data_tool.py"),
            Path(__file__).with_name("v2_workspace_bash_guard.py"),
        )
        return _hash_text(
            _canonical_json(
                {
                    "runtime": V2_QODER_RUNTIME_SCHEMA,
                    "tools": list(cfg.get("harness.tools.allowed")),
                    "local_data": dict(cfg.get("harness.tools.local_data")),
                    "market_news": dict(cfg.get("harness.tools.market_news")),
                    "snapshot_hash": _hash_text(_canonical_json(workspace_snapshot)),
                    "source_hashes": {
                        path.name: sha256(path.read_bytes()).hexdigest()
                        for path in sources
                    },
                }
            )
        )

    def _materialize_runtime(
        self,
        cfg: V2ProjectConfig,
        *,
        workspace: Path,
        workspace_snapshot: Mapping[str, Any] | None,
        allow_tools: bool,
    ) -> dict[str, Any]:
        self.require_config(cfg)
        if not allow_tools:
            return {"mcp_config": None, "plugin_root": None}
        if workspace_snapshot is None:
            raise V2QoderRuntimeError("工具 workspace 缺 snapshot")
        bundle_hash = str(workspace_snapshot.get("bundle_hash") or "")
        target_asof = str(workspace_snapshot.get("target_asof") or "")
        records = workspace_snapshot.get("records")
        if len(bundle_hash) != 64 or not target_asof or not isinstance(records, list):
            raise V2QoderRuntimeError("workspace snapshot 身份非法")
        local_cfg = cfg.get("harness.tools.local_data")
        channels = sorted(
            {str(item.get("channel")) for item in records if item.get("channel")}
        )
        topics = sorted(
            {
                topic
                for item in records
                for topic in str(item.get("topic_code") or "").split("|")
                if topic
            }
        )
        document_hashes = sorted(
            {
                str(item.get("document_id_hash"))
                for item in records
                if item.get("document_id_hash")
            }
        )
        flag_contract = {
            "--channel": {
                "kind": "choice",
                "choices": channels,
                "max_count": int(local_cfg["max_channels"]),
            },
            "--topic": {
                "kind": "choice",
                "choices": topics,
                "max_count": int(local_cfg["max_topics"]),
            },
            "--keyword": {
                "kind": "text",
                "max_chars": int(local_cfg["max_keyword_chars"]),
                "max_count": int(local_cfg["max_keywords"]),
            },
            "--document-id-hash": {
                "kind": "hash",
                "choices": document_hashes,
                "max_count": int(local_cfg["max_document_hashes"]),
            },
            "--match-mode": {
                "kind": "choice",
                "choices": ["all", "any"],
                "max_count": 1,
            },
            "--lookback-days": {
                "kind": "int",
                "min": 1,
                "max": int(local_cfg["max_lookback_days"]),
                "max_count": 1,
            },
            "--limit": {
                "kind": "int",
                "min": 1,
                "max": int(local_cfg["max_limit"]),
                "max_count": 1,
            },
        }
        contract_core = {
            "schema_version": "v2_allowed_bash_contract.v1",
            "bundle_hash": bundle_hash,
            "argv_prefix": shlex.split(str(local_cfg["command"])),
            "flags": flag_contract,
        }
        contract = {**contract_core, "contract_hash": _hash_text(_canonical_json(contract_core))}
        self._write_json(cfg, workspace / "data/context_snapshot.json", workspace_snapshot)
        self._write_json(cfg, workspace / "data/allowed_bash_contract.json", contract)
        self._write_json(
            cfg,
            workspace / "tool_policy.json",
            {
                "schema_version": "v2_workspace_tool_policy.v1",
                "bundle_hash": bundle_hash,
                "max_result_chars": int(local_cfg["max_result_chars"]),
                "max_lookback_days": int(local_cfg["max_lookback_days"]),
                "max_limit": int(local_cfg["max_limit"]),
            },
        )
        local_target = workspace / "bin/query_local_data.py"
        local_target.parent.mkdir(parents=True, exist_ok=True)
        local_target.write_bytes(Path(__file__).with_name("v2_local_data_tool.py").read_bytes())
        local_target.chmod(0o500)
        plugin_root = workspace / V2_RUNTIME_PLUGIN_NAME
        self._write_json(
            cfg,
            plugin_root / ".qoder-plugin/plugin.json",
            {
                "name": V2_RUNTIME_PLUGIN_NAME,
                "version": "2.0.0",
                "description": "AQH v2 isolated parameterized Bash guard",
                "hooks": "./hooks/hooks.json",
            },
        )
        guard_target = plugin_root / "hooks/v2_workspace_bash_guard.py"
        guard_target.parent.mkdir(parents=True, exist_ok=True)
        guard_target.write_bytes(
            Path(__file__).with_name("v2_workspace_bash_guard.py").read_bytes()
        )
        guard_target.chmod(0o500)
        guard_command = (
            f"{shlex.quote(sys.executable)} "
            '"${QODER_PLUGIN_ROOT}/hooks/v2_workspace_bash_guard.py" '
            '"${QODER_PLUGIN_ROOT}/.."'
        )
        self._write_json(
            cfg,
            plugin_root / "hooks/hooks.json",
            {
                "hooks": {
                    "PreToolUse": [
                        {
                            "matcher": "Bash",
                            "hooks": [{"type": "command", "command": guard_command}],
                        }
                    ]
                }
            },
        )
        (workspace / "audit").mkdir(exist_ok=True)
        news_cfg = cfg.get("harness.tools.market_news")
        project_root = cfg.project_root
        source_config = project_root / str(news_cfg["source_config"])
        if not source_config.is_file():
            raise V2QoderRuntimeError(f"新闻 MCP source config 不存在: {source_config}")
        configured_python = project_root / str(news_cfg["command"])
        if not configured_python.is_file():
            raise V2QoderRuntimeError(f"新闻 MCP Python 不存在: {configured_python}")
        audit_path = workspace / "audit/market_news_queries.jsonl"
        server = {
            "command": str(configured_python),
            "args": [
                "-m",
                str(news_cfg["module"]),
                "--config",
                str(source_config),
                "--experiment",
                str(news_cfg["source_experiment"]),
                "--transport",
                str(news_cfg["transport"]),
                "--max-as-of-exclusive",
                target_asof,
                "--audit-path",
                str(audit_path),
                "--max-calls",
                str(int(news_cfg["max_calls_per_node_window"])),
                "--project-root",
                str(project_root),
            ],
            "env": {"PYTHONPATH": str(project_root), "PYTHONUTF8": "1"},
        }
        return {
            "mcp_config": {
                "mcpServers": {str(news_cfg["server_name"]): server}
            },
            "plugin_root": plugin_root,
        }

    def _command(
        self,
        cfg: V2ProjectConfig,
        *,
        runtime_cfg: Mapping[str, Any],
        model: str,
        system_prompt: str,
        workspace: Path,
        runtime_material: Mapping[str, Any],
        allow_tools: bool,
    ) -> list[str]:
        self.require_config(cfg)
        command = [
            self._executable,
            "-p",
            "-m",
            model,
            "--no-session-persistence",
            "--permission-mode",
            "dont_ask",
        ]
        if allow_tools:
            allowed = list(map(str, cfg.get("harness.tools.allowed")))
            mcp = cfg.get("harness.tools.market_news")
            command.extend(["--tools", "Bash"])
            command.extend(["--allowed-tools", ",".join(allowed)])
            command.extend(
                ["--allowed-mcp-server-names", str(mcp["server_name"])]
            )
            command.extend(
                [
                    "--mcp-config",
                    _canonical_json(runtime_material["mcp_config"]),
                    "--strict-mcp-config",
                    "--plugin-dir",
                    str(runtime_material["plugin_root"]),
                ]
            )
        else:
            command.extend(["--tools", ""])
        command.extend(
            [
                "--setting-sources",
                "",
                "-o",
                str(runtime_cfg["output_format"]),
                "--max-output-tokens",
                str(int(runtime_cfg["max_output_tokens"])),
                "--max-model-request-retries",
                str(int(runtime_cfg["max_model_request_retries"])),
                "--system-prompt",
                system_prompt,
                "-w",
                str(workspace),
            ]
        )
        return command

    def _parse_envelope(
        self,
        cfg: V2ProjectConfig,
        stdout: Any,
    ) -> dict[str, Any]:
        self.require_config(cfg)
        envelope: dict[str, Any] | None = None
        for line in reversed(
            [item.strip() for item in str(stdout or "").splitlines() if item.strip()]
        ):
            try:
                value = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(value, dict):
                envelope = value
                break
        if envelope is None:
            raise V2QoderRuntimeError("stdout 不含 JSON envelope")
        if (
            envelope.get("type") != "result"
            or envelope.get("subtype") != "success"
            or envelope.get("is_error") is not False
        ):
            raise V2QoderRuntimeError("Qoder envelope 不是 success result")
        if envelope.get("permission_denials") not in (None, []):
            raise V2QoderRuntimeError("Qoder 出现 permission denial")
        return envelope

    def _parse_payload(
        self,
        cfg: V2ProjectConfig,
        envelope: Mapping[str, Any],
    ) -> dict[str, Any]:
        self.require_config(cfg)
        raw = envelope.get("result")
        if not isinstance(raw, str):
            raise V2QoderRuntimeError("envelope.result 必须为字符串")
        candidate = raw.strip()
        fenced = re.fullmatch(r"```(?:json)?\s*([\s\S]*?)\s*```", candidate, re.I)
        if fenced:
            candidate = fenced.group(1).strip()
        try:
            payload = json.loads(candidate)
        except json.JSONDecodeError as exc:
            raise V2QoderRuntimeError("节点输出不是合法 JSON") from exc
        if not isinstance(payload, dict):
            raise V2QoderRuntimeError("节点输出顶层必须为对象")
        return payload

    def _validate_tool_audits(
        self,
        cfg: V2ProjectConfig,
        *,
        workspace: Path,
        snapshot: Mapping[str, Any] | None,
        allow_tools: bool,
    ) -> tuple[dict[str, Any], ...]:
        self.require_config(cfg)
        guard = _read_json_lines(workspace / "audit/bash_guard.jsonl")
        local = _read_json_lines(workspace / "audit/local_data_queries.jsonl")
        news = _read_json_lines(workspace / "audit/market_news_queries.jsonl")
        if not allow_tools:
            if guard or local or news:
                raise V2QoderRuntimeError("no-tools 节点出现工具审计")
            return tuple()
        if snapshot is None:
            raise V2QoderRuntimeError("工具审计缺 snapshot")
        local_limit = int(cfg.get("harness.tools.local_data.max_calls_per_node_window"))
        news_limit = int(cfg.get("harness.tools.market_news.max_calls_per_node_window"))
        if len(guard) > local_limit or len(local) > local_limit or len(news) > news_limit:
            raise V2QoderRuntimeError("节点工具调用超过窗口预算")
        if len(guard) != len(local):
            raise V2QoderRuntimeError("Bash guard 与本地检索审计不一一对应")
        if any(item.get("allowed") is not True for item in guard):
            raise V2QoderRuntimeError("节点尝试了被拒绝的 Bash")
        allowed_hashes = {
            str(item.get("document_id_hash"))
            for item in snapshot.get("records") or []
            if item.get("document_id_hash")
        }
        for item in local:
            if item.get("tool") != "local_data_query":
                raise V2QoderRuntimeError("本地检索 tool 身份漂移")
            returned = set(map(str, item.get("returned_document_hashes") or []))
            if not returned.issubset(allowed_hashes):
                raise V2QoderRuntimeError("本地检索返回快照外 document hash")
        target = datetime.fromisoformat(str(snapshot["target_asof"]))
        for item in news:
            if item.get("tool") != "search_market_news":
                raise V2QoderRuntimeError("新闻 MCP tool 身份漂移")
            resolved = datetime.fromisoformat(str(item["resolved_as_of"]))
            if resolved.tzinfo is not None and target.tzinfo is None:
                target = target.replace(tzinfo=resolved.tzinfo)
            elif resolved.tzinfo is None and target.tzinfo is not None:
                resolved = resolved.replace(tzinfo=target.tzinfo)
            if not resolved < target:
                raise V2QoderRuntimeError("新闻 MCP resolved_as_of 越过目标时点")
        return tuple(dict(item) for item in (*guard, *local, *news))

    def _write_json(
        self,
        cfg: V2ProjectConfig,
        path: Path,
        value: Any,
    ) -> None:
        self.require_config(cfg)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes((_canonical_json(value) + "\n").encode("utf-8"))
