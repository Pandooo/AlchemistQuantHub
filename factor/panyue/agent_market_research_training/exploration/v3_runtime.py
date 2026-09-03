"""SPEC v3 Codex 节点调用事务：PIT 沙箱、原生 Schema、恢复缓存与审计。"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import subprocess
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from quant_core.runtime import resolve_cache_dir

from .v3_config import V3ConfigBound, V3ProjectConfig
from .v3_sandbox import V3PitSandbox, V3SandboxError, V3SandboxLayout
from .v3_schema import V3NativeSchemaCompiler, V3SchemaError

V3_CODEX_RUNTIME_SCHEMA = "v3_codex_native_json_runtime.v1"
V3_ATTEMPT_LEDGER_SCHEMA = "v3_codex_attempt_ledger.v1"


class V3CodexRuntimeError(RuntimeError):
    """Codex 版本、调用、恢复缓存、Schema 或 sandbox 审计失败。"""


RunCommand = Callable[..., subprocess.CompletedProcess[str]]


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _hash_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _hash_text(value: str) -> str:
    return _hash_bytes(value.encode("utf-8"))


def _hash_json(value: Any) -> str:
    return _hash_text(_canonical_json(value))


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _ledger_hash(value: Mapping[str, Any]) -> str:
    return _hash_json(
        {key: item for key, item in value.items() if key != "ledger_hash"}
    )


def _atomic_bytes(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(
        f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp"
    )
    try:
        with temporary.open("wb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
        directory_fd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    finally:
        if temporary.exists():
            temporary.unlink()


def _atomic_json(path: Path, value: Mapping[str, Any]) -> None:
    _atomic_bytes(
        path,
        (
            json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2)
            + "\n"
        ).encode("utf-8"),
    )


def _atomic_jsonl(path: Path, values: Sequence[Mapping[str, Any]]) -> None:
    content = "".join(_canonical_json(value) + "\n" for value in values)
    _atomic_bytes(path, content.encode("utf-8"))


def _write_ledger(path: Path, value: dict[str, Any]) -> None:
    value["ledger_hash"] = _ledger_hash(value)
    _atomic_json(path, value)


def _safe_component(value: str, *, label: str) -> str:
    rendered = re.sub(r"[^a-zA-Z0-9_.-]+", "-", str(value)).strip("-.")
    if not rendered:
        raise V3CodexRuntimeError(f"{label} 无法生成安全路径分量")
    return rendered[:96]


@dataclass(frozen=True)
class V3CodexInvocation:
    """一次逻辑调用的可恢复结果；cache hit 不增加模型调用计数。"""

    payload: Mapping[str, Any]
    call_id: str
    node_id: str
    model_role: str
    model: str
    reasoning_effort: str
    cli_version: str
    config_hash: str
    request_hash: str
    system_prompt_hash: str
    output_schema_hash: str
    native_output_schema_hash: str
    response_hash: str
    command_contract_hash: str
    sandbox_profile_contract_hash: str
    sandbox_input_manifest_hash: str
    event_ledger_hash: str
    event_ledger_hashes: tuple[str, ...]
    usage: Mapping[str, Any]
    command_events: tuple[Mapping[str, Any], ...]
    sandbox_audit: Mapping[str, Any]
    audit_artifact_hashes: Mapping[str, str]
    attempt_count: int
    wall_time_ms: int
    cache_hit: bool
    mcp_events: tuple[Mapping[str, Any], ...] = ()
    executor: str = "codex"

    def to_dict(self) -> dict[str, Any]:
        return {
            "payload": dict(self.payload),
            "call_id": self.call_id,
            "node_id": self.node_id,
            "model_role": self.model_role,
            "model": self.model,
            "reasoning_effort": self.reasoning_effort,
            "cli_version": self.cli_version,
            "config_hash": self.config_hash,
            "request_hash": self.request_hash,
            "system_prompt_hash": self.system_prompt_hash,
            "output_schema_hash": self.output_schema_hash,
            "native_output_schema_hash": self.native_output_schema_hash,
            "response_hash": self.response_hash,
            "command_contract_hash": self.command_contract_hash,
            "sandbox_profile_contract_hash": (
                self.sandbox_profile_contract_hash
            ),
            "sandbox_input_manifest_hash": self.sandbox_input_manifest_hash,
            "event_ledger_hash": self.event_ledger_hash,
            "event_ledger_hashes": list(self.event_ledger_hashes),
            "usage": dict(self.usage),
            "command_events": [dict(item) for item in self.command_events],
            "sandbox_audit": dict(self.sandbox_audit),
            "audit_artifact_hashes": dict(self.audit_artifact_hashes),
            "attempt_count": self.attempt_count,
            "wall_time_ms": self.wall_time_ms,
            "cache_hit": self.cache_hit,
            "mcp_events": [dict(item) for item in self.mcp_events],
            "executor": self.executor,
        }


class V3CodexRuntime(V3ConfigBound):
    """每个节点一次 ephemeral activation；层间 barrier 由 workflow 管理。"""

    def __init__(
        self,
        cfg: V3ProjectConfig,
        *,
        run_command: RunCommand = subprocess.run,
        executable: str | None = None,
        sandbox: V3PitSandbox | None = None,
        schema_compiler: V3NativeSchemaCompiler | None = None,
    ) -> None:
        super().__init__(cfg)
        self._run_command = run_command
        self._executable = str(
            executable or cfg.get(cfg, "harness.sandbox.codex_command")
        )
        self._sandbox = sandbox or V3PitSandbox(cfg)
        self._schemas = schema_compiler or V3NativeSchemaCompiler(cfg)
        self._cli_version_cache: str | None = None

    def runtime_root(
        self,
        cfg: V3ProjectConfig,
        run_identity: str,
    ) -> Path:
        """通过 quant_core 的杂项 cache resolver 解析 v3 run 根。"""

        self.require_config(cfg)
        artifact = cfg.get(cfg, "runtime.artifacts")
        root = resolve_cache_dir(
            str(artifact["user"]),
            str(artifact["module"]),
            str(artifact["name"]),
        )
        return root / _safe_component(run_identity, label="run_identity")

    def ledger_path(
        self,
        cfg: V3ProjectConfig,
        *,
        run_identity: str,
        window_id: str,
        stage: str,
        node_id: str,
    ) -> Path:
        self.require_config(cfg)
        return (
            self.runtime_root(cfg, run_identity)
            / "calls"
            / _safe_component(window_id, label="window_id")
            / _safe_component(stage, label="stage")
            / f"{_safe_component(node_id, label='node_id')}.attempts.json"
        )

    def invoke(
        self,
        cfg: V3ProjectConfig,
        request: Mapping[str, Any],
        *,
        call_id: str,
        node_id: str,
        model_role: str,
        expected_schema: str,
        output_schema: Mapping[str, Any],
        system_prompt: str,
        layout: V3SandboxLayout,
        ledger_path: str | Path,
    ) -> V3CodexInvocation:
        """执行或恢复一个逻辑调用，成功身份相同则绝不重复计费。"""

        self.require_config(cfg)
        self._validate_call_contract(
            cfg,
            request=request,
            call_id=call_id,
            node_id=node_id,
            model_role=model_role,
            expected_schema=expected_schema,
            output_schema=output_schema,
            system_prompt=system_prompt,
            layout=layout,
        )
        cli_version = self._cli_version(cfg)
        model_cfg = cfg.get(cfg, f"models.{model_role}")
        model = str(model_cfg["model"])
        reasoning_effort = str(model_cfg["reasoning_effort"])
        allow_shell = bool(model_cfg["shell_tool_enabled"])

        safe_call = _safe_component(call_id, label="call_id")
        schema_core_hash = self._schemas.schema_hash(cfg, output_schema)
        native_schema = self._schemas.native_schema(cfg, output_schema)
        native_schema_hash = self._schemas.schema_hash(cfg, native_schema)
        schema_path = (
            layout.input_root
            / "output_schemas"
            / f"{safe_call}.{native_schema_hash}.schema.json"
        )
        schema_file_hash = self._schemas.persist_schema(
            cfg,
            native_schema,
            schema_path,
        )
        layout = self._sandbox.refresh_input_manifest(cfg, layout)
        command_contract = self._command_contract(
            cfg,
            model=model,
            reasoning_effort=reasoning_effort,
            allow_shell=allow_shell,
        )
        request_hash = _hash_json(dict(request))
        system_prompt_hash = _hash_text(system_prompt)
        identity = {
            "schema_version": V3_ATTEMPT_LEDGER_SCHEMA,
            "runtime_schema": V3_CODEX_RUNTIME_SCHEMA,
            "config_hash": cfg.config_hash,
            "call_id": str(call_id),
            "node_id": str(node_id),
            "model_role": model_role,
            "model": model,
            "reasoning_effort": reasoning_effort,
            "cli_version": cli_version,
            "expected_schema": expected_schema,
            "request_hash": request_hash,
            "system_prompt_hash": system_prompt_hash,
            "output_schema_hash": schema_core_hash,
            "native_output_schema_hash": native_schema_hash,
            "output_schema_file_hash": schema_file_hash,
            "command_contract_hash": _hash_json(command_contract),
            "sandbox_profile_contract_hash": layout.profile_contract_hash,
            "sandbox_input_manifest_hash": layout.input_manifest_hash,
        }
        path = Path(ledger_path).expanduser().resolve()
        self._validate_ledger_path(cfg, layout, path)
        ledger = self._load_or_initialize_ledger(cfg, path, identity)
        cached = ledger.get("successful_invocation")
        if isinstance(cached, Mapping):
            invocation = self._invocation_from_cache(cfg, cached)
            self._schemas.validate_instance(cfg, output_schema, invocation.payload)
            if invocation.response_hash != _hash_json(invocation.payload):
                raise V3CodexRuntimeError("cached response hash 漂移")
            return replace(invocation, cache_hit=True)

        max_attempts = int(cfg.get(cfg, "models.runtime.max_attempts"))
        timeout_seconds = int(cfg.get(cfg, "models.runtime.timeout_seconds"))
        before_snapshot = self._sandbox.snapshot_files(cfg, layout)
        started_all = time.monotonic()
        prior_attempts = ledger["attempts"]
        start_attempt = len(prior_attempts) + 1
        previous_validation_error = self._last_validation_error(
            cfg,
            prior_attempts,
        )
        all_command_events: list[dict[str, Any]] = []
        all_mcp_events: list[dict[str, Any]] = []
        event_hashes: list[str] = [
            str(item["event_ledger_hash"])
            for item in prior_attempts
            if item.get("event_ledger_hash")
        ]
        for prior in prior_attempts:
            events = prior.get("command_events")
            if isinstance(events, list):
                all_command_events.extend(dict(item) for item in events)
            mcp_events = prior.get("mcp_events")
            if isinstance(mcp_events, list):
                all_mcp_events.extend(dict(item) for item in mcp_events)

        for attempt in range(start_attempt, max_attempts + 1):
            activation = self._activation(
                cfg,
                system_prompt=system_prompt,
                request=request,
                expected_schema=expected_schema,
                previous_validation_error=previous_validation_error,
            )
            output_path = (
                layout.scratch_root
                / "activations"
                / safe_call
                / f"attempt-{attempt:02d}.last.json"
            )
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.unlink(missing_ok=True)
            command = self._command(
                cfg,
                model=model,
                reasoning_effort=reasoning_effort,
                layout=layout,
                schema_path=schema_path,
                output_path=output_path,
                allow_shell=allow_shell,
            )
            attempt_record: dict[str, Any] = {
                "attempt": attempt,
                "status": "started",
                "activation_hash": _hash_text(activation),
                "started_at": _utc_now(),
                "command_contract_hash": identity["command_contract_hash"],
            }
            ledger["attempts"].append(attempt_record)
            _write_ledger(path, ledger)
            attempt_started = time.monotonic()

            completed: subprocess.CompletedProcess[str] | None = None
            raw_stdout = ""
            raw_stderr = ""
            timed_out = False
            try:
                completed = self._run_command(
                    self._sandbox.outer_command(cfg, layout, command),
                    input=activation,
                    text=True,
                    capture_output=True,
                    check=False,
                    timeout=timeout_seconds,
                    cwd=layout.root,
                    env=self._sandbox.runtime_environment(cfg, layout),
                )
                raw_stdout = str(completed.stdout or "")
                raw_stderr = str(completed.stderr or "")
            except subprocess.TimeoutExpired as exc:
                timed_out = True
                raw_stdout = self._timeout_stream(cfg, exc.stdout)
                raw_stderr = self._timeout_stream(cfg, exc.stderr)

            try:
                raw_events = self._parse_jsonl_events(
                    cfg,
                    raw_stdout,
                    strict=not timed_out and completed is not None and completed.returncode == 0,
                )
            except V3CodexRuntimeError as exc:
                self._record_attempt_error(
                    cfg,
                    ledger,
                    path,
                    attempt_record,
                    status="event_contract_error",
                    error=exc,
                    raw_stdout=raw_stdout,
                    raw_stderr=raw_stderr,
                    started=attempt_started,
                )
                self._finalize_failure_audit(
                    cfg,
                    layout=layout,
                    before_snapshot=before_snapshot,
                    command_events=all_command_events,
                    ledger_path=path,
                    ledger=ledger,
                    error=exc,
                )
                raise

            command_events = self._extract_command_events(
                cfg,
                raw_events,
                attempt=attempt,
                layout=layout,
            )
            all_command_events.extend(command_events)
            mcp_events = self._extract_mcp_events(
                cfg,
                raw_events,
                attempt=attempt,
                layout=layout,
                model_role=model_role,
            )
            all_mcp_events.extend(mcp_events)
            if command_events and not allow_shell:
                error = V3CodexRuntimeError(
                    f"{model_role} 节点出现 shell command event，按合同失败关闭"
                )
                attempt_record["command_events"] = [
                    self._public_command_event(cfg, item)
                    for item in command_events
                ]
                self._record_attempt_error(
                    cfg,
                    ledger,
                    path,
                    attempt_record,
                    status="forbidden_shell_event",
                    error=error,
                    raw_stdout=raw_stdout,
                    raw_stderr=raw_stderr,
                    started=attempt_started,
                )
                self._finalize_failure_audit(
                    cfg,
                    layout=layout,
                    before_snapshot=before_snapshot,
                    command_events=all_command_events,
                    ledger_path=path,
                    ledger=ledger,
                    error=error,
                )
                raise error
            if self._no_progress_loop_detected(cfg, all_command_events):
                error = V3CodexRuntimeError(
                    "节点连续重复相同命令与输出且没有形成新证据或产物"
                )
                attempt_record["command_events"] = [
                    self._public_command_event(cfg, item)
                    for item in command_events
                ]
                self._record_attempt_error(
                    cfg,
                    ledger,
                    path,
                    attempt_record,
                    status="no_progress_loop_detected",
                    error=error,
                    raw_stdout=raw_stdout,
                    raw_stderr=raw_stderr,
                    started=attempt_started,
                )
                self._finalize_failure_audit(
                    cfg,
                    layout=layout,
                    before_snapshot=before_snapshot,
                    command_events=all_command_events,
                    ledger_path=path,
                    ledger=ledger,
                    error=error,
                )
                raise error

            sanitized_events = tuple(
                self._sanitize_event(cfg, event) for event in raw_events
            )
            event_path = self._event_ledger_path(cfg, path, attempt)
            _atomic_jsonl(event_path, sanitized_events)
            event_hash = _hash_json(sanitized_events)
            event_hashes.append(event_hash)
            attempt_record.update(
                {
                    "event_ledger_hash": event_hash,
                    "event_ledger_path": str(event_path.relative_to(path.parent)),
                    "command_events": [
                        self._public_command_event(cfg, item)
                        for item in command_events
                    ],
                    "mcp_events": [dict(item) for item in mcp_events],
                    "stdout_hash": _hash_text(raw_stdout),
                    "stderr_hash": _hash_text(raw_stderr),
                }
            )

            if timed_out:
                error = V3CodexRuntimeError(
                    f"activation timeout>{timeout_seconds}s"
                )
                self._record_attempt_error(
                    cfg,
                    ledger,
                    path,
                    attempt_record,
                    status="timeout",
                    error=error,
                    raw_stdout=raw_stdout,
                    raw_stderr=raw_stderr,
                    started=attempt_started,
                )
                continue
            assert completed is not None
            if completed.returncode != 0:
                event_failure = self._event_failure_message(cfg, raw_events)
                error = V3CodexRuntimeError(
                    f"codex exit={completed.returncode}"
                    + (f": {event_failure}" if event_failure else "")
                )
                self._record_attempt_error(
                    cfg,
                    ledger,
                    path,
                    attempt_record,
                    status="process_exit",
                    error=error,
                    raw_stdout=raw_stdout,
                    raw_stderr=raw_stderr,
                    started=attempt_started,
                )
                if self._is_non_retryable_provider_error(
                    cfg,
                    event_failure,
                ):
                    attempt_record["status"] = "non_retryable_provider_error"
                    _write_ledger(path, ledger)
                    self._finalize_failure_audit(
                        cfg,
                        layout=layout,
                        before_snapshot=before_snapshot,
                        command_events=all_command_events,
                        ledger_path=path,
                        ledger=ledger,
                        error=error,
                    )
                    raise error
                continue

            try:
                payload = self._load_and_validate_payload(
                    cfg,
                    output_path=output_path,
                    output_schema=output_schema,
                    expected_schema=expected_schema,
                    raw_events=raw_events,
                )
            except (V3CodexRuntimeError, V3SchemaError, json.JSONDecodeError) as exc:
                previous_validation_error = str(exc)[:1000]
                self._record_attempt_error(
                    cfg,
                    ledger,
                    path,
                    attempt_record,
                    status="contract_error",
                    error=exc,
                    raw_stdout=raw_stdout,
                    raw_stderr=raw_stderr,
                    started=attempt_started,
                )
                continue

            try:
                sandbox_audit = self._sandbox.finalize_audit(
                    cfg,
                    layout,
                    before_snapshot=before_snapshot,
                    command_events=all_command_events,
                )
            except (V3SandboxError, OSError, ValueError) as exc:
                self._record_attempt_error(
                    cfg,
                    ledger,
                    path,
                    attempt_record,
                    status="sandbox_audit_error",
                    error=exc,
                    raw_stdout=raw_stdout,
                    raw_stderr=raw_stderr,
                    started=attempt_started,
                )
                error = V3CodexRuntimeError(
                    f"sandbox audit fail-closed: {exc}"
                )
                self._finalize_failure_audit(
                    cfg,
                    layout=layout,
                    before_snapshot=before_snapshot,
                    command_events=all_command_events,
                    ledger_path=path,
                    ledger=ledger,
                    error=error,
                )
                raise error from exc
            audit_hashes = self._persist_audit_bundle(
                cfg,
                layout=layout,
                ledger_path=path,
                schema_path=schema_path,
                full_schema=output_schema,
            )
            usage = self._extract_usage(cfg, raw_events)
            invocation = V3CodexInvocation(
                payload=payload,
                call_id=str(call_id),
                node_id=str(node_id),
                model_role=model_role,
                model=model,
                reasoning_effort=reasoning_effort,
                cli_version=cli_version,
                config_hash=cfg.config_hash,
                request_hash=request_hash,
                system_prompt_hash=system_prompt_hash,
                output_schema_hash=schema_core_hash,
                native_output_schema_hash=native_schema_hash,
                response_hash=_hash_json(payload),
                command_contract_hash=str(identity["command_contract_hash"]),
                sandbox_profile_contract_hash=layout.profile_contract_hash,
                sandbox_input_manifest_hash=layout.input_manifest_hash,
                event_ledger_hash=_hash_json(event_hashes),
                event_ledger_hashes=tuple(event_hashes),
                usage=usage,
                command_events=tuple(
                    self._public_command_event(cfg, item)
                    for item in all_command_events
                ),
                mcp_events=tuple(dict(item) for item in all_mcp_events),
                sandbox_audit=sandbox_audit,
                audit_artifact_hashes=audit_hashes,
                attempt_count=attempt,
                wall_time_ms=int((time.monotonic() - started_all) * 1000),
                cache_hit=False,
            )
            attempt_record.update(
                {
                    "status": "success",
                    "response_hash": invocation.response_hash,
                    "sandbox_audit_hash": sandbox_audit["payload_hash"],
                    "usage": dict(usage),
                    "wall_time_ms": int(
                        (time.monotonic() - attempt_started) * 1000
                    ),
                    "ended_at": _utc_now(),
                }
            )
            ledger["successful_invocation"] = invocation.to_dict()
            ledger["terminal_error"] = None
            _write_ledger(path, ledger)
            return invocation

        error = V3CodexRuntimeError(
            "节点 activation 在冻结 max_attempts 内未成功"
        )
        self._finalize_failure_audit(
            cfg,
            layout=layout,
            before_snapshot=before_snapshot,
            command_events=all_command_events,
            ledger_path=path,
            ledger=ledger,
            error=error,
        )
        raise error

    def _validate_call_contract(
        self,
        cfg: V3ProjectConfig,
        *,
        request: Mapping[str, Any],
        call_id: str,
        node_id: str,
        model_role: str,
        expected_schema: str,
        output_schema: Mapping[str, Any],
        system_prompt: str,
        layout: V3SandboxLayout,
    ) -> None:
        self.require_config(cfg)
        if model_role not in {
            "workflow",
            "alpha",
            "beta",
            "backward",
            "rule_fusion",
        }:
            raise V3CodexRuntimeError(f"未知 model_role: {model_role!r}")
        runtime = cfg.get(cfg, "models.runtime")
        model = cfg.get(cfg, f"models.{model_role}")
        if str(runtime["executor"]) != "codex" or str(model["executor"]) != "codex":
            raise V3CodexRuntimeError("v3 节点 executor 必须为 codex")
        if runtime["ephemeral"] is not True or runtime["session_persistence"] is not False:
            raise V3CodexRuntimeError("v3 Codex 必须是无会话 ephemeral 调用")
        expected_shell = bool(model["shell_tool_enabled"])
        sandbox_shell = cfg.get(
            cfg,
            f"harness.sandbox.{model_role}_shell_enabled",
        )
        if bool(sandbox_shell) is not expected_shell:
            raise V3CodexRuntimeError(f"sandbox {model_role} shell 配置漂移")
        if not str(call_id).strip() or not str(node_id).strip():
            raise V3CodexRuntimeError("call_id/node_id 不得为空")
        if not system_prompt.strip():
            raise V3CodexRuntimeError("system_prompt 不得为空")
        if any(str(key).startswith("_") for key in request):
            raise V3CodexRuntimeError("模型 request 顶层不得含私有下划线键")
        if str(request.get("node_id") or "") != str(node_id):
            raise V3CodexRuntimeError("request.node_id 与调用节点不一致")
        if output_schema.get("title") != expected_schema:
            raise V3CodexRuntimeError("output_schema title 与 expected_schema 不一致")
        if (
            output_schema.get("type") != "object"
            or output_schema.get("additionalProperties") is not False
        ):
            raise V3CodexRuntimeError("output_schema 顶层必须为 strict object")
        self._sandbox.validate_layout(cfg, layout)

    def _cli_version(self, cfg: V3ProjectConfig) -> str:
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
            raise V3CodexRuntimeError("codex --version 失败")
        value = str(completed.stdout or "").strip()
        expected = str(cfg.get(cfg, "models.runtime.expected_cli_version"))
        if value != expected:
            raise V3CodexRuntimeError(
                f"codex CLI version 漂移: expected={expected!r}, actual={value!r}"
            )
        self._cli_version_cache = value
        return value

    def _command_contract(
        self,
        cfg: V3ProjectConfig,
        *,
        model: str,
        reasoning_effort: str,
        allow_shell: bool,
    ) -> tuple[str, ...]:
        self.require_config(cfg)
        command = list(
            self._command_contract_without_external_flag(
                cfg,
                model=model,
                reasoning_effort=reasoning_effort,
                allow_shell=allow_shell,
            )[:-1]
        )
        if cfg.get(cfg, "harness.sandbox.codex_sandbox") != (
            "external_sandbox_no_nested_seatbelt"
        ):
            raise V3CodexRuntimeError("Codex external sandbox 配置漂移")
        command.append("--dangerously-bypass-approvals-and-sandbox")
        command.append("-")
        return tuple(command)

    def _command(
        self,
        cfg: V3ProjectConfig,
        *,
        model: str,
        reasoning_effort: str,
        layout: V3SandboxLayout,
        schema_path: Path,
        output_path: Path,
        allow_shell: bool,
    ) -> list[str]:
        self.require_config(cfg)
        contract = list(
            self._command_contract_without_external_flag(
                cfg,
                model=model,
                reasoning_effort=reasoning_effort,
                allow_shell=allow_shell,
            )
        )
        replacements = {
            "<PIT_WORKSPACE>": str(layout.root),
            "<DYNAMIC_SCHEMA>": str(schema_path),
            "<LAST_MESSAGE>": str(output_path),
        }
        command = [replacements.get(item, item) for item in contract[:-1]]
        command.extend(self._sandbox.codex_external_sandbox_flags(cfg, layout))
        command.append("-")
        return command

    def _command_contract_without_external_flag(
        self,
        cfg: V3ProjectConfig,
        *,
        model: str,
        reasoning_effort: str,
        allow_shell: bool,
    ) -> tuple[str, ...]:
        self.require_config(cfg)
        command = [
            self._executable,
            "exec",
            "--ephemeral",
            "--ignore-user-config",
            "--ignore-rules",
            "--skip-git-repo-check",
            "--color",
            "never",
            "--model",
            model,
            "--config",
            f'model_reasoning_effort="{reasoning_effort}"',
            "--cd",
            "<PIT_WORKSPACE>",
            "--output-schema",
            "<DYNAMIC_SCHEMA>",
            "--output-last-message",
            "<LAST_MESSAGE>",
            "--json",
        ]
        if cfg.get(cfg, "models.runtime.feature_policy") != "inherit_all_available":
            raise V3CodexRuntimeError("Codex feature policy 必须开放继承可用能力")
        command.extend(["--enable" if allow_shell else "--disable", "shell_tool"])
        command.append("-")
        return tuple(command)

    def _activation(
        self,
        cfg: V3ProjectConfig,
        *,
        system_prompt: str,
        request: Mapping[str, Any],
        expected_schema: str,
        previous_validation_error: str,
    ) -> str:
        self.require_config(cfg)
        correction = ""
        if previous_validation_error:
            correction = (
                "\n\n# 确定性复核反馈\n上次候选未通过："
                + previous_validation_error[:1000]
                + "。只修正合同错误，重新输出完整对象。"
            )
        return (
            system_prompt.rstrip()
            + "\n\n# 本次冻结 Activation JSON\n"
            + _canonical_json(dict(request))
            + "\n\n# 输出纪律\n最终消息只输出符合 "
            + expected_schema
            + " 原生 JSON Schema 的完整 JSON 对象；不得使用代码块、解释或前后缀。"
            + correction
            + "\n"
        )

    def _parse_jsonl_events(
        self,
        cfg: V3ProjectConfig,
        raw: str,
        *,
        strict: bool,
    ) -> tuple[dict[str, Any], ...]:
        self.require_config(cfg)
        rows: list[dict[str, Any]] = []
        invalid: list[str] = []
        for line in raw.splitlines():
            if not line.strip():
                continue
            try:
                value = json.loads(line)
            except json.JSONDecodeError:
                invalid.append(_hash_text(line))
                continue
            if not isinstance(value, dict):
                invalid.append(_hash_text(line))
                continue
            rows.append(value)
        if invalid:
            raise V3CodexRuntimeError(
                f"Codex JSONL 含 {len(invalid)} 个非法事件行: {invalid[:3]}"
            )
        if strict:
            event_types = {str(item.get("type") or "") for item in rows}
            if "thread.started" not in event_types or "turn.completed" not in event_types:
                raise V3CodexRuntimeError(
                    "Codex 成功进程缺 thread.started/turn.completed 事件"
                )
        return tuple(rows)

    def _extract_command_events(
        self,
        cfg: V3ProjectConfig,
        events: Sequence[Mapping[str, Any]],
        *,
        attempt: int,
        layout: V3SandboxLayout,
    ) -> list[dict[str, Any]]:
        self.require_config(cfg)
        merged: dict[str, dict[str, Any]] = {}
        order: list[str] = []
        for sequence, event in enumerate(events, start=1):
            item = event.get("item")
            if not isinstance(item, Mapping):
                continue
            if str(item.get("type") or "") not in {
                "command_execution",
                "shell_command",
                "command",
            }:
                continue
            command = item.get("argv", item.get("command"))
            if command is None:
                raise V3CodexRuntimeError("command_execution 事件缺 command/argv")
            key = str(item.get("id") or _hash_json([attempt, command]))
            raw_cwd = Path(str(item.get("cwd") or "."))
            resolved_cwd = (
                raw_cwd.resolve()
                if raw_cwd.is_absolute()
                else (layout.root / raw_cwd).resolve()
            )
            if (
                resolved_cwd != layout.root
                and layout.root not in resolved_cwd.parents
            ):
                raise V3CodexRuntimeError(
                    f"command_execution cwd 越出 PIT workspace: {resolved_cwd}"
                )
            relative_cwd = str(resolved_cwd.relative_to(layout.root))
            if relative_cwd == ".":
                relative_cwd = "."
            if key not in merged:
                merged[key] = {
                    "event_id": key,
                    "attempt": attempt,
                    "argv": self._event_argv(cfg, command),
                    "cwd": relative_cwd,
                    "started_at": str(event.get("timestamp") or "unknown"),
                    "ended_at": "unknown",
                    "exit_code": -1,
                    "stdout": "",
                    "stderr": "",
                    "event_sequence": sequence,
                }
                order.append(key)
            row = merged[key]
            aggregate = item.get("aggregated_output", item.get("output"))
            if aggregate is not None:
                row["stdout"] = str(aggregate)
            if item.get("stdout") is not None:
                row["stdout"] = str(item["stdout"])
            if item.get("stderr") is not None:
                row["stderr"] = str(item["stderr"])
            if item.get("exit_code") is not None:
                row["exit_code"] = int(item["exit_code"])
            if str(event.get("type") or "") == "item.completed":
                row["ended_at"] = str(event.get("timestamp") or "unknown")
        return [merged[key] for key in order]

    def _extract_mcp_events(
        self,
        cfg: V3ProjectConfig,
        events: Sequence[Mapping[str, Any]],
        *,
        attempt: int,
        layout: V3SandboxLayout,
        model_role: str,
    ) -> list[dict[str, Any]]:
        """从 Codex JSONL 提取无内容泄漏的 market-news MCP 审计。"""

        self.require_config(cfg)
        merged: dict[str, dict[str, Any]] = {}
        order: list[str] = []
        news = cfg.get(cfg, "harness.tools.market_news")
        expected_server = str(news["server_name"])
        expected_tool = str(news["tool_name"])
        mcp_types = {
            "mcp_tool_call",
            "mcp_call",
            "tool_call",
            "dynamic_tool_call",
        }
        for sequence, event in enumerate(events, start=1):
            item = event.get("item")
            if not isinstance(item, Mapping):
                continue
            item_type = str(item.get("type") or "")
            if item_type not in mcp_types:
                continue
            server = str(
                item.get("server_name")
                or item.get("server")
                or item.get("mcp_server")
                or ""
            )
            tool = str(
                item.get("tool_name")
                or item.get("tool")
                or item.get("name")
                or ""
            )
            is_market_news = server == expected_server and tool == expected_tool
            key = str(
                item.get("id")
                or _hash_json([attempt, server, tool, item.get("arguments")])
            )
            arguments = item.get("arguments", item.get("input"))
            output = item.get("result", item.get("output"))
            if key not in merged:
                merged[key] = {
                    "event_id": key,
                    "attempt": int(attempt),
                    "server_name": server,
                    "tool_name": tool,
                    "status": str(item.get("status") or "started"),
                    "arguments_hash": _hash_json(arguments),
                    "result_hash": _hash_json(output),
                    "result_count": self._mcp_result_count(cfg, output),
                    "pit_upper_bound": str(layout.pit_upper_bound),
                    "pit_contract": (
                        "market_news_resolved_as_of"
                        if is_market_news
                        else "outer_sandbox_information_boundary"
                    ),
                    "time_violation": (
                        self._mcp_time_violation(
                            cfg,
                            output,
                            pit_upper_bound=str(layout.pit_upper_bound),
                        )
                        if is_market_news
                        else False
                    ),
                    "event_sequence": int(sequence),
                }
                order.append(key)
            else:
                row = merged[key]
                row.update(
                    {
                        "status": str(item.get("status") or row["status"]),
                        "result_hash": _hash_json(output),
                        "result_count": self._mcp_result_count(cfg, output),
                        "time_violation": (
                            self._mcp_time_violation(
                                cfg,
                                output,
                                pit_upper_bound=str(layout.pit_upper_bound),
                            )
                            if is_market_news
                            else False
                        ),
                    }
                )
        rows = [merged[key] for key in order]
        if any(bool(item["time_violation"]) for item in rows):
            raise V3CodexRuntimeError("market-news MCP 返回结果出现 PIT 时间越界")
        return rows

    def _no_progress_loop_detected(
        self,
        cfg: V3ProjectConfig,
        events: Sequence[Mapping[str, Any]],
    ) -> bool:
        """只识别连续完全相同的失败，不把命令总量当成能力上限。"""

        self.require_config(cfg)
        guard = cfg.get(cfg, "harness.sandbox.no_progress_loop_guard")
        if guard["enabled"] is not True:
            return False
        limit = int(guard["consecutive_repeat_limit"])
        if len(events) < limit:
            return False
        tail = tuple(events[-limit:])
        if any(int(item.get("exit_code", 0)) == 0 for item in tail):
            return False
        signatures = {
            _hash_json(
                {
                    "argv": item.get("argv"),
                    "cwd": item.get("cwd"),
                    "exit_code": item.get("exit_code"),
                    "stdout": item.get("stdout"),
                    "stderr": item.get("stderr"),
                }
            )
            for item in tail
        }
        return len(signatures) == 1

    def _mcp_result_count(
        self,
        cfg: V3ProjectConfig,
        value: Any,
    ) -> int:
        self.require_config(cfg)
        parsed = self._parse_possible_json(cfg, value)
        if isinstance(parsed, list):
            return len(parsed)
        if isinstance(parsed, Mapping):
            for key in ("items", "results", "news", "records", "data"):
                child = parsed.get(key)
                if isinstance(child, list):
                    return len(child)
            for key in ("result_count", "count", "total"):
                child = parsed.get(key)
                if isinstance(child, int) and child >= 0:
                    return child
        return 0

    def _mcp_time_violation(
        self,
        cfg: V3ProjectConfig,
        value: Any,
        *,
        pit_upper_bound: str,
    ) -> bool:
        self.require_config(cfg)
        target = self._iso_date(cfg, pit_upper_bound)
        parsed = self._parse_possible_json(cfg, value)
        date_keys = {
            "ann_date",
            "publish_date",
            "publish_time",
            "news_ts",
            "news_original_ts",
            "resolved_as_of",
            "as_of",
        }

        def visit(item: Any) -> bool:
            if isinstance(item, Mapping):
                for key, child in item.items():
                    if str(key) in date_keys and isinstance(child, str):
                        observed = self._iso_date(cfg, child, strict=False)
                        if observed is not None and observed >= target:
                            return True
                    if visit(child):
                        return True
            elif isinstance(item, (list, tuple)):
                return any(visit(child) for child in item)
            return False

        return visit(parsed)

    def _parse_possible_json(
        self,
        cfg: V3ProjectConfig,
        value: Any,
    ) -> Any:
        self.require_config(cfg)
        if not isinstance(value, str):
            return value
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return value

    def _iso_date(
        self,
        cfg: V3ProjectConfig,
        value: str,
        *,
        strict: bool = True,
    ) -> date | None:
        self.require_config(cfg)
        rendered = str(value).strip().replace("Z", "+00:00")
        try:
            return datetime.fromisoformat(rendered).date()
        except ValueError:
            try:
                return date.fromisoformat(rendered[:10])
            except ValueError as exc:
                if strict:
                    raise V3CodexRuntimeError(
                        f"MCP PIT 时间非法: {value!r}"
                    ) from exc
                return None

    def _event_argv(
        self,
        cfg: V3ProjectConfig,
        value: Any,
    ) -> list[str]:
        self.require_config(cfg)
        if isinstance(value, str):
            try:
                return shlex.split(value)
            except ValueError as exc:
                raise V3CodexRuntimeError("command event shell 语法非法") from exc
        if isinstance(value, list) and all(isinstance(item, str) for item in value):
            return list(value)
        raise V3CodexRuntimeError("command event argv 必须为字符串或字符串数组")

    def _sanitize_event(
        self,
        cfg: V3ProjectConfig,
        event: Mapping[str, Any],
    ) -> dict[str, Any]:
        self.require_config(cfg)
        result: dict[str, Any] = {"type": str(event.get("type") or "unknown")}
        if event.get("thread_id") is not None:
            result["thread_id"] = str(event["thread_id"])
        if isinstance(event.get("usage"), Mapping):
            result["usage"] = self._numeric_usage(cfg, event["usage"])
        item = event.get("item")
        if isinstance(item, Mapping):
            sanitized: dict[str, Any] = {
                "id": str(item.get("id") or ""),
                "type": str(item.get("type") or "unknown"),
            }
            for key in ("status", "exit_code"):
                if item.get(key) is not None:
                    sanitized[key] = item[key]
            command = item.get("argv", item.get("command"))
            if command is not None:
                sanitized["argv"] = self._event_argv(cfg, command)
            for source, prefix in (
                ("text", "text"),
                ("aggregated_output", "output"),
                ("output", "output"),
                ("stdout", "stdout"),
                ("stderr", "stderr"),
            ):
                if item.get(source) is None:
                    continue
                rendered = str(item[source])
                sanitized[f"{prefix}_hash"] = _hash_text(rendered)
                sanitized[f"{prefix}_chars"] = len(rendered)
            result["item"] = sanitized
        if event.get("error") is not None:
            rendered = _canonical_json(event["error"])
            result["error_hash"] = _hash_text(rendered)
            if isinstance(event["error"], Mapping):
                error = event["error"]
                result["error"] = {
                    key: str(error[key])[:1000]
                    for key in ("type", "code", "message")
                    if error.get(key) is not None
                }
        if event.get("message") is not None:
            rendered = str(event["message"])
            result["message"] = rendered[:1000]
            result["message_hash"] = _hash_text(rendered)
        return result

    def _event_failure_message(
        self,
        cfg: V3ProjectConfig,
        events: Sequence[Mapping[str, Any]],
    ) -> str:
        self.require_config(cfg)
        messages: list[str] = []
        for event in events:
            if event.get("message") is not None:
                messages.append(str(event["message"]))
            error = event.get("error")
            if isinstance(error, Mapping):
                parts = [
                    str(error[key])
                    for key in ("type", "code", "message")
                    if error.get(key) is not None
                ]
                if parts:
                    messages.append(": ".join(parts))
            elif error is not None:
                messages.append(str(error))
        return " | ".join(messages)[-2000:]

    def _is_non_retryable_provider_error(
        self,
        cfg: V3ProjectConfig,
        message: str,
    ) -> bool:
        self.require_config(cfg)
        normalized = str(message).lower()
        markers = tuple(
            str(item).lower()
            for item in cfg.get(
                cfg,
                "models.runtime.non_retryable_error_markers",
            )
        )
        return bool(normalized) and any(marker in normalized for marker in markers)

    def _load_and_validate_payload(
        self,
        cfg: V3ProjectConfig,
        *,
        output_path: Path,
        output_schema: Mapping[str, Any],
        expected_schema: str,
        raw_events: Sequence[Mapping[str, Any]],
    ) -> dict[str, Any]:
        self.require_config(cfg)
        if not output_path.is_file():
            raise V3CodexRuntimeError("Codex 未生成 output-last-message")
        raw = output_path.read_text(encoding="utf-8").strip()
        payload = json.loads(raw)
        if not isinstance(payload, dict):
            raise V3CodexRuntimeError("最终消息顶层必须为 JSON object")
        if payload.get("schema_version") != expected_schema:
            raise V3CodexRuntimeError("payload.schema_version 漂移")
        self._schemas.validate_instance(cfg, output_schema, payload)
        message_hashes = []
        for event in raw_events:
            item = event.get("item")
            if (
                isinstance(item, Mapping)
                and item.get("type") == "agent_message"
                and item.get("text") is not None
            ):
                message_hashes.append(_hash_text(str(item["text"]).strip()))
        if not message_hashes or message_hashes[-1] != _hash_text(raw):
            raise V3CodexRuntimeError(
                "output-last-message 与最后 agent_message 事件不闭合"
            )
        return payload

    def _extract_usage(
        self,
        cfg: V3ProjectConfig,
        events: Sequence[Mapping[str, Any]],
    ) -> dict[str, Any]:
        self.require_config(cfg)
        usage: dict[str, Any] | None = None
        for event in events:
            if event.get("type") == "turn.completed" and isinstance(
                event.get("usage"), Mapping
            ):
                usage = self._numeric_usage(cfg, event["usage"])
        if usage is None:
            raise V3CodexRuntimeError("turn.completed 缺 usage")
        return usage

    def _numeric_usage(
        self,
        cfg: V3ProjectConfig,
        value: Mapping[str, Any],
    ) -> dict[str, Any]:
        self.require_config(cfg)
        result: dict[str, Any] = {}
        for key, item in value.items():
            if isinstance(item, bool) or not isinstance(item, (int, float)):
                raise V3CodexRuntimeError(f"usage.{key} 必须为数值")
            result[str(key)] = item
        return result

    def _public_command_event(
        self,
        cfg: V3ProjectConfig,
        event: Mapping[str, Any],
    ) -> dict[str, Any]:
        self.require_config(cfg)
        return {
            "event_id": str(event["event_id"]),
            "attempt": int(event["attempt"]),
            "argv": list(event["argv"]),
            "cwd": str(event["cwd"]),
            "exit_code": int(event["exit_code"]),
            "stdout_hash": _hash_text(str(event.get("stdout") or "")),
            "stderr_hash": _hash_text(str(event.get("stderr") or "")),
        }

    def _load_or_initialize_ledger(
        self,
        cfg: V3ProjectConfig,
        path: Path,
        identity: Mapping[str, Any],
    ) -> dict[str, Any]:
        self.require_config(cfg)
        if not path.is_file():
            value = {
                **dict(identity),
                "attempts": [],
                "successful_invocation": None,
                "terminal_error": None,
            }
            _write_ledger(path, value)
            return value
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise V3CodexRuntimeError(f"attempt ledger 非法: {path}") from exc
        if not isinstance(value, dict) or value.get("ledger_hash") != _ledger_hash(value):
            raise V3CodexRuntimeError("attempt ledger hash 失败")
        for key, expected in identity.items():
            if value.get(key) != expected:
                raise V3CodexRuntimeError(f"attempt ledger {key} 身份漂移")
        attempts = value.get("attempts")
        if not isinstance(attempts, list):
            raise V3CodexRuntimeError("attempt ledger attempts 非法")
        expected_sequence = list(range(1, len(attempts) + 1))
        if [item.get("attempt") for item in attempts] != expected_sequence:
            raise V3CodexRuntimeError("attempt ledger 序号不连续")
        if attempts and attempts[-1].get("status") == "started":
            attempts[-1].update(
                {
                    "status": "interrupted",
                    "error_class": "process_interrupted_before_terminal_state",
                    "ended_at": _utc_now(),
                }
            )
            _write_ledger(path, value)
        successes = [item for item in attempts if item.get("status") == "success"]
        if len(successes) > 1:
            raise V3CodexRuntimeError("同一逻辑调用存在多个 success")
        if bool(successes) != isinstance(value.get("successful_invocation"), Mapping):
            raise V3CodexRuntimeError("attempt ledger success 状态不闭合")
        return value

    def _invocation_from_cache(
        self,
        cfg: V3ProjectConfig,
        value: Mapping[str, Any],
    ) -> V3CodexInvocation:
        self.require_config(cfg)
        try:
            invocation = V3CodexInvocation(
                payload=dict(value["payload"]),
                call_id=str(value["call_id"]),
                node_id=str(value["node_id"]),
                model_role=str(value["model_role"]),
                model=str(value["model"]),
                reasoning_effort=str(value["reasoning_effort"]),
                cli_version=str(value["cli_version"]),
                config_hash=str(value["config_hash"]),
                request_hash=str(value["request_hash"]),
                system_prompt_hash=str(value["system_prompt_hash"]),
                output_schema_hash=str(value["output_schema_hash"]),
                native_output_schema_hash=str(
                    value["native_output_schema_hash"]
                ),
                response_hash=str(value["response_hash"]),
                command_contract_hash=str(value["command_contract_hash"]),
                sandbox_profile_contract_hash=str(
                    value["sandbox_profile_contract_hash"]
                ),
                sandbox_input_manifest_hash=str(
                    value["sandbox_input_manifest_hash"]
                ),
                event_ledger_hash=str(value["event_ledger_hash"]),
                event_ledger_hashes=tuple(map(str, value["event_ledger_hashes"])),
                usage=dict(value["usage"]),
                command_events=tuple(
                    dict(item) for item in value["command_events"]
                ),
                sandbox_audit=dict(value["sandbox_audit"]),
                audit_artifact_hashes=dict(value["audit_artifact_hashes"]),
                attempt_count=int(value["attempt_count"]),
                wall_time_ms=int(value["wall_time_ms"]),
                cache_hit=bool(value.get("cache_hit", False)),
                mcp_events=tuple(
                    dict(item) for item in value.get("mcp_events", ())
                ),
                executor=str(value.get("executor") or "codex"),
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise V3CodexRuntimeError("cached invocation 结构非法") from exc
        if invocation.config_hash != cfg.config_hash:
            raise V3CodexRuntimeError("cached invocation config_hash 漂移")
        return invocation

    def _record_attempt_error(
        self,
        cfg: V3ProjectConfig,
        ledger: dict[str, Any],
        path: Path,
        attempt_record: dict[str, Any],
        *,
        status: str,
        error: BaseException,
        raw_stdout: str,
        raw_stderr: str,
        started: float,
    ) -> None:
        self.require_config(cfg)
        attempt_record.update(
            {
                "status": status,
                "error_class": type(error).__name__,
                "error_hash": _hash_text(str(error)),
                "validation_error": str(error)[:1000],
                "stdout_hash": _hash_text(raw_stdout),
                "stderr_hash": _hash_text(raw_stderr),
                "wall_time_ms": int((time.monotonic() - started) * 1000),
                "ended_at": _utc_now(),
            }
        )
        _write_ledger(path, ledger)

    def _last_validation_error(
        self,
        cfg: V3ProjectConfig,
        attempts: Sequence[Mapping[str, Any]],
    ) -> str:
        self.require_config(cfg)
        for item in reversed(attempts):
            if item.get("validation_error"):
                return str(item["validation_error"])[:1000]
        return ""

    def _event_ledger_path(
        self,
        cfg: V3ProjectConfig,
        ledger_path: Path,
        attempt: int,
    ) -> Path:
        self.require_config(cfg)
        return (
            ledger_path.parent
            / "events"
            / f"{ledger_path.stem}.attempt-{attempt:02d}.jsonl"
        )

    def _persist_audit_bundle(
        self,
        cfg: V3ProjectConfig,
        *,
        layout: V3SandboxLayout,
        ledger_path: Path,
        schema_path: Path,
        full_schema: Mapping[str, Any],
    ) -> dict[str, str]:
        self.require_config(cfg)
        target = ledger_path.parent / "audit" / ledger_path.stem
        sources = {
            "input_manifest.json": layout.audit_root / "input_manifest.json",
            "sandbox_audit.json": layout.audit_root / "sandbox_audit.json",
            "command_ledger.jsonl": layout.audit_root / "command_ledger.jsonl",
            "script_hashes.json": layout.audit_root / "script_hashes.json",
            "data_access_ledger.jsonl": (
                layout.audit_root / "data_access_ledger.jsonl"
            ),
            "native_output_schema.json": schema_path,
        }
        hashes: dict[str, str] = {}
        for name, source in sources.items():
            content = source.read_bytes() if source.is_file() else b""
            destination = target / name
            _atomic_bytes(destination, content)
            hashes[name] = _hash_bytes(content)
        full_path = target / "full_output_schema.json"
        full_content = (
            json.dumps(
                dict(full_schema),
                ensure_ascii=False,
                sort_keys=True,
                indent=2,
            )
            + "\n"
        ).encode("utf-8")
        _atomic_bytes(full_path, full_content)
        hashes["full_output_schema.json"] = _hash_bytes(full_content)
        return hashes

    def _finalize_failure_audit(
        self,
        cfg: V3ProjectConfig,
        *,
        layout: V3SandboxLayout,
        before_snapshot: Mapping[str, str],
        command_events: Sequence[Mapping[str, Any]],
        ledger_path: Path,
        ledger: dict[str, Any],
        error: BaseException,
    ) -> None:
        self.require_config(cfg)
        try:
            audit = self._sandbox.finalize_audit(
                cfg,
                layout,
                before_snapshot=before_snapshot,
                command_events=command_events,
            )
            audit_hash = str(audit["payload_hash"])
        except (V3SandboxError, OSError, ValueError) as audit_error:
            audit_hash = _hash_text(str(audit_error))
        ledger["terminal_error"] = {
            "error_class": type(error).__name__,
            "error_hash": _hash_text(str(error)),
            "sandbox_audit_or_error_hash": audit_hash,
            "at": _utc_now(),
        }
        _write_ledger(ledger_path, ledger)

    def _validate_ledger_path(
        self,
        cfg: V3ProjectConfig,
        layout: V3SandboxLayout,
        path: Path,
    ) -> None:
        self.require_config(cfg)
        for forbidden in (layout.root.resolve(), layout.client_root.resolve()):
            if path == forbidden or forbidden in path.parents:
                raise V3CodexRuntimeError("attempt ledger 必须持久化在 sandbox 外")
        path.parent.mkdir(parents=True, exist_ok=True)

    def _timeout_stream(
        self,
        cfg: V3ProjectConfig,
        value: str | bytes | None,
    ) -> str:
        self.require_config(cfg)
        if value is None:
            return ""
        if isinstance(value, bytes):
            return value.decode("utf-8", errors="replace")
        return str(value)
