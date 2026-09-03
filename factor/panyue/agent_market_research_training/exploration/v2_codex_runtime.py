"""v2.1 Codex JSON runtime：原生 schema、双模型路由与逐调用恢复账本。"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from collections.abc import Callable, Mapping
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from typing import Any

from .v2_config import V2ConfigBound, V2ProjectConfig
from .v2_qoder_runtime import (
    V2PayloadValidator,
    V2QoderInvocation,
    V2QoderRuntimeError,
    V2RunCommand,
)

V2_CODEX_LEDGER_SCHEMA = "v2_codex_attempt_ledger.v1"
V2_CODEX_RUNTIME_SCHEMA = "v2_codex_native_json_runtime.v1"


class V2CodexRuntimeError(V2QoderRuntimeError):
    """Codex CLI、原生 JSON Schema、工具或恢复账本违反 v2.1 合同。"""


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
        (
            json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2)
            + "\n"
        ).encode("utf-8")
    )
    os.replace(temporary, path)


def _ledger_hash(value: Mapping[str, Any]) -> str:
    return _hash_text(
        _canonical_json(
            {key: item for key, item in value.items() if key != "ledger_hash"}
        )
    )


def _write_ledger(path: Path, value: dict[str, Any]) -> None:
    value["ledger_hash"] = _ledger_hash(value)
    _atomic_json(path, value)


def _read_json_lines(path: Path) -> tuple[dict[str, Any], ...]:
    if not path.is_file():
        return tuple()
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError as exc:
            raise V2CodexRuntimeError(f"工具审计不是 JSONL: {path}") from exc
        if not isinstance(value, dict):
            raise V2CodexRuntimeError(f"工具审计顶层不是对象: {path}")
        rows.append(value)
    return tuple(rows)


def _toml_string(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


class V2CodexRuntime(V2ConfigBound):
    """每个节点一次 ephemeral Codex activation；barrier 并发由 workflow 管理。"""

    def __init__(
        self,
        cfg: V2ProjectConfig,
        *,
        run_command: V2RunCommand = subprocess.run,
        executable: str = "codex",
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
            raise V2CodexRuntimeError(f"未知 model_role: {model_role!r}")
        if not system_prompt.strip() or not expected_schema.strip():
            raise V2CodexRuntimeError("system_prompt/expected_schema 不得为空")
        if allow_tools != (workspace_snapshot is not None):
            raise V2CodexRuntimeError(
                "allow_tools 与 workspace_snapshot 必须同步"
            )
        runtime_cfg = cfg.get("models.runtime")
        model_cfg = cfg.get(f"models.{model_role}")
        if (
            str(runtime_cfg["executor"]) != "codex"
            or str(model_cfg["executor"]) != "codex"
        ):
            raise V2CodexRuntimeError("v2.1 节点 executor 必须是 codex")
        if runtime_cfg["ephemeral"] is not True:
            raise V2CodexRuntimeError("Codex 必须使用 ephemeral 会话")
        if runtime_cfg["session_persistence"] is not False:
            raise V2CodexRuntimeError("Codex session persistence 必须关闭")
        if runtime_cfg["shell_tool_enabled"] is not False:
            raise V2CodexRuntimeError("Codex 节点不得开放 shell tool")

        model = str(model_cfg["model"])
        reasoning_effort = str(model_cfg["reasoning_effort"])
        cli_version = self._cli_version(cfg)
        expected_cli = str(runtime_cfg["expected_cli_version"])
        if cli_version != expected_cli:
            raise V2CodexRuntimeError(
                f"codex CLI version 漂移: expected={expected_cli!r}, "
                f"actual={cli_version!r}"
            )
        public_request = dict(request)
        if any(str(key).startswith("_") for key in public_request):
            raise V2CodexRuntimeError("公开 request 不得含私有下划线键")
        path = Path(ledger_path)
        schema_path, schema_hash = self._output_schema(
            cfg,
            expected_schema=expected_schema,
            request=public_request,
            ledger_path=path,
        )
        request_core = {
            "runtime_schema": V2_CODEX_RUNTIME_SCHEMA,
            "config_hash": cfg.config_hash,
            "model_role": model_role,
            "model": model,
            "reasoning_effort": reasoning_effort,
            "expected_schema": expected_schema,
            "output_schema_hash": schema_hash,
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
            "schema_version": V2_CODEX_LEDGER_SCHEMA,
            "config_hash": cfg.config_hash,
            "request_hash": request_hash,
            "system_prompt_hash": system_prompt_hash,
            "tool_contract_hash": tool_contract_hash,
            "model_role": model_role,
            "model": model,
            "reasoning_effort": reasoning_effort,
            "cli_version": cli_version,
            "expected_schema": expected_schema,
            "output_schema_hash": schema_hash,
        }
        ledger = self._load_or_initialize_ledger(cfg, path, identity)
        cached = ledger.get("successful_invocation")
        if isinstance(cached, Mapping):
            invocation = self._invocation_from_cache(cfg, cached)
            validated = dict(payload_validator(invocation.payload))
            if _hash_text(_canonical_json(validated)) != invocation.response_hash:
                raise V2CodexRuntimeError("cached response 经 validator 后漂移")
            return V2QoderInvocation(
                **{
                    **invocation.to_dict(),
                    "tool_audits": invocation.tool_audits,
                    "cache_hit": True,
                }
            )

        max_attempts = int(runtime_cfg["max_attempts"])
        timeout_seconds = int(runtime_cfg["timeout_seconds"])
        started_all = time.monotonic()
        start_attempt = len(ledger["attempts"]) + 1
        previous_validation_error = ""
        for attempt in range(start_attempt, max_attempts + 1):
            activation = self._activation(
                system_prompt=system_prompt,
                request=public_request,
                expected_schema=expected_schema,
                previous_validation_error=previous_validation_error,
            )
            attempt_record: dict[str, Any] = {
                "attempt": attempt,
                "status": "started",
                "activation_hash": _hash_text(activation),
                "started_at": datetime.utcnow().isoformat() + "Z",
            }
            ledger["attempts"].append(attempt_record)
            _write_ledger(path, ledger)
            workspace = Path(
                tempfile.mkdtemp(prefix=f"aqh_v2_codex_{model_role}_")
            )
            output_path = workspace / "last_message.json"
            attempt_started = time.monotonic()
            payload: dict[str, Any] | None = None
            try:
                mcp_override = self._materialize_mcp(
                    cfg,
                    workspace=workspace,
                    workspace_snapshot=workspace_snapshot,
                    allow_tools=allow_tools,
                )
                command = self._command(
                    cfg,
                    model=model,
                    reasoning_effort=reasoning_effort,
                    workspace=workspace,
                    output_path=output_path,
                    schema_path=schema_path,
                    mcp_override=mcp_override,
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
                            "stdout_hash": _hash_text(
                                str(completed.stdout or "")
                            ),
                            "stderr_hash": _hash_text(
                                str(completed.stderr or "")
                            ),
                            "stderr_tail": str(completed.stderr or "")[-1000:],
                            "wall_time_ms": int(
                                (time.monotonic() - attempt_started) * 1000
                            ),
                        }
                    )
                    _write_ledger(path, ledger)
                    continue
                try:
                    if not output_path.is_file():
                        raise V2CodexRuntimeError(
                            "Codex 未生成 output-last-message"
                        )
                    raw = output_path.read_text(encoding="utf-8").strip()
                    decoded = json.loads(raw)
                    if not isinstance(decoded, dict):
                        raise V2CodexRuntimeError(
                            "Codex 最终消息顶层必须为 JSON object"
                        )
                    payload = decoded
                    validated = dict(payload_validator(payload))
                    if validated.get("schema_version") != expected_schema:
                        raise V2CodexRuntimeError(
                            "payload schema_version 与节点合同不一致"
                        )
                    tool_audits = self._validate_tool_audits(
                        cfg,
                        workspace=workspace,
                        snapshot=workspace_snapshot,
                        allow_tools=allow_tools,
                    )
                except (
                    RuntimeError,
                    KeyError,
                    TypeError,
                    ValueError,
                    json.JSONDecodeError,
                ) as exc:
                    previous_validation_error = str(exc)[:1000]
                    attempt_record.update(
                        {
                            "status": "contract_error",
                            "error_class": type(exc).__name__,
                            "validation_error": previous_validation_error,
                            "error_hash": _hash_text(str(exc)),
                            "stdout_hash": _hash_text(
                                str(completed.stdout or "")
                            ),
                            "stderr_hash": _hash_text(
                                str(completed.stderr or "")
                            ),
                            "wall_time_ms": int(
                                (time.monotonic() - attempt_started) * 1000
                            ),
                        }
                    )
                    if payload is not None:
                        attempt_record["payload_keys"] = sorted(
                            map(str, payload)
                        )
                    _write_ledger(path, ledger)
                    continue

                envelope = {
                    "type": "result",
                    "subtype": "success",
                    "is_error": False,
                    "runtime_schema": V2_CODEX_RUNTIME_SCHEMA,
                    "reasoning_effort": reasoning_effort,
                    "output_schema_hash": schema_hash,
                }
                invocation = V2QoderInvocation(
                    payload=validated,
                    envelope=envelope,
                    model=model,
                    cli_version=cli_version,
                    request_hash=request_hash,
                    system_prompt_hash=system_prompt_hash,
                    response_hash=_hash_text(_canonical_json(validated)),
                    envelope_hash=_hash_text(_canonical_json(envelope)),
                    tool_contract_hash=tool_contract_hash,
                    tool_audits=tool_audits,
                    attempt_count=attempt,
                    wall_time_ms=int(
                        (time.monotonic() - started_all) * 1000
                    ),
                    cache_hit=False,
                    executor="codex",
                    reasoning_effort=reasoning_effort,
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
        raise V2CodexRuntimeError(
            "节点 activation 在冻结预算内未成功"
        )

    def _activation(
        self,
        *,
        system_prompt: str,
        request: Mapping[str, Any],
        expected_schema: str,
        previous_validation_error: str,
    ) -> str:
        correction = ""
        if previous_validation_error:
            correction = (
                "\n\n上次候选未通过确定性校验："
                + previous_validation_error
                + "。请修正内容并重新输出完整对象。"
            )
            reference = request.get("reference_contract")
            if isinstance(reference, Mapping) and isinstance(
                reference.get("allowed_document_hashes"),
                (list, tuple),
            ):
                correction += (
                    "所有卡片document_hashes只能逐字复制"
                    "request.reference_contract.allowed_document_hashes中的值；"
                    "不得使用content_hash、字段名、占位符或新构造的哈希。"
                )
        return (
            system_prompt.rstrip()
            + "\n\n# 冻结输入 JSON\n"
            + _canonical_json(request)
            + "\n\n最终消息只输出符合 "
            + expected_schema
            + " 原生 JSON Schema 的完整 JSON 对象；不要代码块、解释或前后缀。"
            + correction
            + "\n"
        )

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
            raise V2CodexRuntimeError("codex --version 失败")
        value = str(completed.stdout or "").strip()
        if not value:
            raise V2CodexRuntimeError("codex CLI version 为空")
        self._cli_version_cache = value
        return value

    def _output_schema(
        self,
        cfg: V2ProjectConfig,
        *,
        expected_schema: str,
        request: Mapping[str, Any],
        ledger_path: Path,
    ) -> tuple[Path, str]:
        self.require_config(cfg)
        paths = cfg.get("workflow.output_contract.schema_paths")
        relative = paths.get(expected_schema)
        if relative is None:
            raise V2CodexRuntimeError(
                f"未配置 output schema: {expected_schema}"
            )
        path = (cfg.project_root / str(relative)).resolve()
        try:
            path.relative_to(cfg.project_root.resolve())
        except ValueError as exc:
            raise V2CodexRuntimeError("output schema 越出项目根") from exc
        if not path.is_file():
            raise V2CodexRuntimeError(f"output schema 不存在: {path}")
        try:
            schema = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise V2CodexRuntimeError("output schema JSON 非法") from exc
        if (
            not isinstance(schema, dict)
            or schema.get("title") != expected_schema
            or schema.get("type") != "object"
            or schema.get("additionalProperties") is not False
        ):
            raise V2CodexRuntimeError("output schema 身份或 strict object 合同失败")
        if expected_schema != "semantic_node_output.v2":
            return path, sha256(path.read_bytes()).hexdigest()

        reference_cfg = cfg.get(
            "workflow.output_contract.semantic_reference_contract"
        )
        if reference_cfg["native_enum_enforced"] is not True:
            raise V2CodexRuntimeError("semantic document hash 原生 enum 必须启用")
        reference = request.get("reference_contract")
        if not isinstance(reference, Mapping):
            raise V2CodexRuntimeError("semantic request 缺 reference_contract")
        raw_allowed = reference.get("allowed_document_hashes")
        if not isinstance(raw_allowed, list) or not raw_allowed:
            raise V2CodexRuntimeError("semantic reference allowlist 必须为非空数组")
        allowed = [str(value) for value in raw_allowed]
        if (
            allowed != sorted(set(allowed))
            or any(re.fullmatch(r"[0-9a-f]{64}", value) is None for value in allowed)
        ):
            raise V2CodexRuntimeError(
                "semantic reference allowlist 必须为排序去重的小写 SHA256"
            )
        specialized_count = self._inject_document_hash_enum(
            schema,
            allowed=allowed,
        )
        if specialized_count != 4:
            raise V2CodexRuntimeError(
                "semantic schema document_hashes 专门化字段数漂移: "
                f"{specialized_count}"
            )
        schema_core_hash = _hash_text(_canonical_json(schema))
        try:
            window_root = ledger_path.parents[2]
        except IndexError as exc:
            raise V2CodexRuntimeError("ledger_path 不满足窗口目录合同") from exc
        specialized_path = (
            window_root
            / "output_schemas"
            / expected_schema
            / f"{ledger_path.stem}.{schema_core_hash}.schema.json"
        )
        if specialized_path.is_file():
            try:
                existing = json.loads(
                    specialized_path.read_text(encoding="utf-8")
                )
            except json.JSONDecodeError as exc:
                raise V2CodexRuntimeError(
                    "semantic 节点专属 schema artifact 非法"
                ) from exc
            if existing != schema:
                raise V2CodexRuntimeError(
                    "semantic 节点专属 schema artifact 漂移"
                )
        else:
            _atomic_json(specialized_path, schema)
        return (
            specialized_path,
            sha256(specialized_path.read_bytes()).hexdigest(),
        )

    def _inject_document_hash_enum(
        self,
        schema: dict[str, Any],
        *,
        allowed: list[str],
    ) -> int:
        count = 0

        def visit(value: Any) -> None:
            nonlocal count
            if isinstance(value, dict):
                properties = value.get("properties")
                if isinstance(properties, dict) and "document_hashes" in properties:
                    field = properties["document_hashes"]
                    if not isinstance(field, dict) or field.get("type") != "array":
                        raise V2CodexRuntimeError(
                            "semantic schema document_hashes 不是数组"
                        )
                    items = field.get("items")
                    if not isinstance(items, dict) or items.get("type") != "string":
                        raise V2CodexRuntimeError(
                            "semantic schema document_hashes.items 不是字符串"
                        )
                    items["enum"] = list(allowed)
                    count += 1
                for child in value.values():
                    visit(child)
            elif isinstance(value, list):
                for child in value:
                    visit(child)

        visit(schema)
        return count

    def _load_or_initialize_ledger(
        self,
        cfg: V2ProjectConfig,
        path: Path,
        identity: Mapping[str, Any],
    ) -> dict[str, Any]:
        self.require_config(cfg)
        if not path.is_file():
            value = {
                **identity,
                "attempts": [],
                "successful_invocation": None,
            }
            _write_ledger(path, value)
            return value
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise V2CodexRuntimeError("attempt ledger 非法") from exc
        if (
            not isinstance(value, dict)
            or value.get("ledger_hash") != _ledger_hash(value)
        ):
            raise V2CodexRuntimeError("attempt ledger hash 失败")
        for key, expected in identity.items():
            if value.get(key) != expected:
                raise V2CodexRuntimeError(
                    f"attempt ledger {key} 身份漂移"
                )
        attempts = value.get("attempts")
        if not isinstance(attempts, list):
            raise V2CodexRuntimeError("attempt ledger attempts 非法")
        if [item.get("attempt") for item in attempts] != list(
            range(1, len(attempts) + 1)
        ):
            raise V2CodexRuntimeError("attempt ledger 序号不连续")
        if attempts and attempts[-1].get("status") == "started":
            attempts[-1].update(
                {
                    "status": "interrupted",
                    "error_class": (
                        "process_interrupted_before_terminal_state"
                    ),
                }
            )
            _write_ledger(path, value)
        has_success = any(
            item.get("status") == "success" for item in attempts
        )
        if has_success != isinstance(
            value.get("successful_invocation"), Mapping
        ):
            raise V2CodexRuntimeError("attempt ledger success 状态不闭合")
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
                tool_audits=tuple(
                    dict(item) for item in value["tool_audits"]
                ),
                attempt_count=int(value["attempt_count"]),
                wall_time_ms=int(value["wall_time_ms"]),
                cache_hit=bool(value.get("cache_hit", False)),
                executor=str(value.get("executor") or "codex"),
                reasoning_effort=str(value["reasoning_effort"]),
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise V2CodexRuntimeError(
                "cached Codex invocation 结构非法"
            ) from exc

    def _tool_contract_hash(
        self,
        cfg: V2ProjectConfig,
        *,
        workspace_snapshot: Mapping[str, Any] | None,
        allow_tools: bool,
    ) -> str:
        self.require_config(cfg)
        core: dict[str, Any] = {
            "runtime": V2_CODEX_RUNTIME_SCHEMA,
            "disabled_features": list(
                cfg.get("models.runtime.disabled_features")
            ),
            "tools": [],
        }
        if allow_tools:
            if workspace_snapshot is None:
                raise V2CodexRuntimeError("工具合同缺 snapshot")
            source = Path(__file__).with_name("market_data_mcp.py")
            core.update(
                {
                    "tools": list(cfg.get("harness.tools.allowed")),
                    "market_news": dict(
                        cfg.get("harness.tools.market_news")
                    ),
                    "target_asof": str(
                        workspace_snapshot.get("target_asof") or ""
                    ),
                    "snapshot_hash": _hash_text(
                        _canonical_json(workspace_snapshot)
                    ),
                    "source_hash": sha256(source.read_bytes()).hexdigest(),
                }
            )
        return _hash_text(_canonical_json(core))

    def _materialize_mcp(
        self,
        cfg: V2ProjectConfig,
        *,
        workspace: Path,
        workspace_snapshot: Mapping[str, Any] | None,
        allow_tools: bool,
    ) -> str | None:
        self.require_config(cfg)
        if not allow_tools:
            return None
        if workspace_snapshot is None:
            raise V2CodexRuntimeError("新闻 MCP 缺 workspace snapshot")
        target_asof = str(workspace_snapshot.get("target_asof") or "")
        if not target_asof:
            raise V2CodexRuntimeError("新闻 MCP 缺 target_asof")
        news = cfg.get("harness.tools.market_news")
        server_name = str(news["server_name"])
        if not re.fullmatch(r"[A-Za-z0-9_-]+", server_name):
            raise V2CodexRuntimeError("新闻 MCP server_name 非法")
        project_root = cfg.project_root
        command = (project_root / str(news["command"])).resolve()
        source_config = (
            project_root / str(news["source_config"])
        ).resolve()
        if not command.is_file() or not source_config.is_file():
            raise V2CodexRuntimeError("新闻 MCP command/source config 不存在")
        audit_path = workspace / "audit/market_news_queries.jsonl"
        audit_path.parent.mkdir(parents=True, exist_ok=True)
        args = [
            "-m",
            str(news["module"]),
            "--config",
            str(source_config),
            "--experiment",
            str(news["source_experiment"]),
            "--transport",
            str(news["transport"]),
            "--max-as-of-exclusive",
            target_asof,
            "--audit-path",
            str(audit_path),
            "--max-calls",
            str(int(news["max_calls_per_node_window"])),
            "--project-root",
            str(project_root),
        ]
        args_toml = ",".join(_toml_string(item) for item in args)
        env_toml = (
            "{PYTHONPATH="
            + _toml_string(str(project_root))
            + ",PYTHONUTF8=\"1\"}"
        )
        return (
            f"mcp_servers.{server_name}="
            + "{command="
            + _toml_string(str(command))
            + ",args=["
            + args_toml
            + "],env="
            + env_toml
            + "}"
        )

    def _command(
        self,
        cfg: V2ProjectConfig,
        *,
        model: str,
        reasoning_effort: str,
        workspace: Path,
        output_path: Path,
        schema_path: Path,
        mcp_override: str | None,
    ) -> list[str]:
        self.require_config(cfg)
        runtime = cfg.get("models.runtime")
        command = [
            self._executable,
            "exec",
            "--ephemeral",
            "--ignore-user-config",
            "--ignore-rules",
            "--skip-git-repo-check",
            "--color",
            "never",
            "--sandbox",
            str(runtime["sandbox"]),
            "--model",
            model,
            "--config",
            f'model_reasoning_effort="{reasoning_effort}"',
            "--cd",
            str(workspace),
            "--output-schema",
            str(schema_path),
            "--output-last-message",
            str(output_path),
        ]
        for feature in runtime["disabled_features"]:
            command.extend(["--disable", str(feature)])
        if mcp_override is not None:
            command.extend(["--config", mcp_override])
        command.append("-")
        return command

    def _validate_tool_audits(
        self,
        cfg: V2ProjectConfig,
        *,
        workspace: Path,
        snapshot: Mapping[str, Any] | None,
        allow_tools: bool,
    ) -> tuple[dict[str, Any], ...]:
        self.require_config(cfg)
        news = _read_json_lines(
            workspace / "audit/market_news_queries.jsonl"
        )
        if not allow_tools:
            if news:
                raise V2CodexRuntimeError(
                    "no-tools 节点出现新闻 MCP 审计"
                )
            return tuple()
        if snapshot is None:
            raise V2CodexRuntimeError("工具审计缺 snapshot")
        limit = int(
            cfg.get(
                "harness.tools.market_news.max_calls_per_node_window"
            )
        )
        if len(news) > limit:
            raise V2CodexRuntimeError("新闻 MCP 调用超过窗口预算")
        target = datetime.fromisoformat(str(snapshot["target_asof"]))
        for item in news:
            if item.get("tool") != "search_market_news":
                raise V2CodexRuntimeError("新闻 MCP tool 身份漂移")
            resolved = datetime.fromisoformat(str(item["resolved_as_of"]))
            compare_target = target
            if resolved.tzinfo is not None and compare_target.tzinfo is None:
                compare_target = compare_target.replace(tzinfo=resolved.tzinfo)
            elif resolved.tzinfo is None and compare_target.tzinfo is not None:
                resolved = resolved.replace(tzinfo=compare_target.tzinfo)
            if not resolved < compare_target:
                raise V2CodexRuntimeError(
                    "新闻 MCP resolved_as_of 越过目标时点"
                )
        return tuple(dict(item) for item in news)
