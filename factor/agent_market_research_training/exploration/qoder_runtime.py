"""Qoder 1.1.9 的无会话隔离执行边界；Workspace 仅开放双只读工具。"""

from __future__ import annotations

import json
import re
import shlex
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from typing import Any

from .config import ConfigBound, ProjectConfig
from .provider_circuit import (
    ProviderCircuitBreaker,
    ProviderCircuitOpenError,
)

ATTEMPT_LEDGER_SCHEMA = "qoder_attempt_ledger.v2"
BASH_GUARD_AUDIT_FILE = "audit/bash_guard.jsonl"
RETRY_FEEDBACK_SCHEMA = "qoder_retry_feedback.v1"
RUNTIME_PLUGIN_NAME = "aqh-workspace-guard"
RUNTIME_PROTOCOL_VERSION = "qoder_json_runtime.v1.6.1-p3"

_STRUCTURED_SOURCE_DOCUMENT_ID_RE = re.compile(
    r"(?i)(?<![a-z0-9_])(?:[a-z][a-z0-9_-]*:){2,}"
    r"[a-z0-9][a-z0-9_.-]*(?![a-z0-9_.-])"
)
_LEGACY_MAC_DOCUMENT_ID_RE = re.compile(
    r"(?i)\bmac(?::|_)(?:article|report)(?::|_)[a-z0-9_-]+\b"
)
_URL_RE = re.compile(r"(?i)\b[a-z][a-z0-9+.-]*://[^\s,;]+")
_LONG_NUMERIC_IDENTIFIER_RE = re.compile(r"\b[0-9]{8,}\b")
_LONG_HASH_RE = re.compile(r"\b[a-fA-F0-9]{32,}\b")
_ABSOLUTE_PATH_RE = re.compile(r"(?:[A-Za-z]:\\|/)[^\s,;]+")

_RETRY_REDACTION_POLICY = {
    "redact_source_document_ids": True,
    "redact_urls": True,
    "redact_paths": True,
    "redact_long_hashes": True,
    "redact_long_numeric_identifiers": True,
}


class QoderRuntimeError(RuntimeError):
    """Qoder 命令、envelope 或节点 JSON 违反冻结合同。"""


RunCommand = Callable[..., subprocess.CompletedProcess[str]]
PayloadValidator = Callable[
    [Mapping[str, Any], Sequence[str]],
    Mapping[str, Any],
]


def _jsonable(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, tuple):
        return [_jsonable(item) for item in value]
    if isinstance(value, list):
        return [_jsonable(item) for item in value]
    return value


def _canonical_json(value: Any) -> str:
    return json.dumps(
        _jsonable(value),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _hash_text(value: str) -> str:
    return sha256(value.encode("utf-8")).hexdigest()


def _retry_feedback_policy(
    cfg: ProjectConfig,
    *,
    role: str,
) -> Mapping[str, Any]:
    policy = cfg.get(f"models.{role}.retry_feedback")
    if not isinstance(policy, Mapping):
        raise QoderRuntimeError(f"{role} retry_feedback 配置非法")
    for key, expected in _RETRY_REDACTION_POLICY.items():
        if policy.get(key) is not expected:
            raise QoderRuntimeError(
                f"{role} retry_feedback.{key} 必须固定为 {expected!r}"
            )
    return policy


def _sanitize_retry_error(
    *,
    status: str,
    error: Any,
    policy: Mapping[str, Any],
) -> str:
    """只保留可操作的校验方向，不把失败 payload 或隐藏标识带入新会话。"""

    fixed = {
        "started": "previous activation ended before a terminal ledger state",
        "timeout": "previous activation exceeded the frozen timeout",
        "process_exit": "previous activation process exited unsuccessfully",
        "envelope_parse_error": "previous response did not contain one valid result envelope",
        "envelope_error": "previous result envelope violated the frozen envelope contract",
        "provider_transient_error": (
            "previous activation reached a zero-payload provider transport failure; "
            "the current session has no prior tool state"
        ),
    }
    if status in fixed:
        return fixed[status]
    value = re.sub(r"\s+", " ", str(error or status)).strip()
    value = _URL_RE.sub("<redacted_url>", value)
    value = _STRUCTURED_SOURCE_DOCUMENT_ID_RE.sub(
        "<redacted_document_id>",
        value,
    )
    value = _LEGACY_MAC_DOCUMENT_ID_RE.sub("<redacted_document_id>", value)
    value = _LONG_NUMERIC_IDENTIFIER_RE.sub(
        "<redacted_identifier>",
        value,
    )
    value = _LONG_HASH_RE.sub("<redacted_hash>", value)
    value = _ABSOLUTE_PATH_RE.sub("<redacted_path>", value)
    if not value:
        value = f"previous activation failed validation: {status}"
    return value[: int(policy["max_error_chars"])]


def _unredacted_retry_value_kinds(value: str) -> list[str]:
    checks = (
        ("structured_source_document_id", _STRUCTURED_SOURCE_DOCUMENT_ID_RE),
        ("legacy_mac_document_id", _LEGACY_MAC_DOCUMENT_ID_RE),
        ("url", _URL_RE),
        ("absolute_path", _ABSOLUTE_PATH_RE),
        ("long_hash", _LONG_HASH_RE),
        ("long_numeric_identifier", _LONG_NUMERIC_IDENTIFIER_RE),
    )
    return [name for name, pattern in checks if pattern.search(value)]


def _retry_feedback(
    cfg: ProjectConfig,
    *,
    role: str,
    attempt: int,
    previous: Mapping[str, Any] | None,
) -> Mapping[str, Any] | None:
    if attempt == 1:
        if previous is not None:
            raise QoderRuntimeError("attempt 1 不得存在上一尝试")
        return None
    if previous is None or int(previous.get("attempt", -1)) != attempt - 1:
        raise QoderRuntimeError("重试反馈缺少紧邻上一尝试")
    if previous.get("status") == "success":
        raise QoderRuntimeError("成功尝试之后不得继续 activation")
    policy = _retry_feedback_policy(cfg, role=role)
    if policy.get("enabled") is not True:
        raise QoderRuntimeError("retry_feedback 不得关闭")
    max_chars = int(policy.get("max_error_chars", 0))
    if max_chars <= 0:
        raise QoderRuntimeError("retry_feedback.max_error_chars 必须为正整数")
    return {
        "schema_version": str(policy["schema_version"]),
        "attempt_number": attempt,
        "previous_attempt_number": attempt - 1,
        "previous_status": str(previous.get("status") or "unknown"),
        "previous_error": _sanitize_retry_error(
            status=str(previous.get("status") or "unknown"),
            error=previous.get("error"),
            policy=policy,
        ),
        "current_attempt_tool_state": "fresh_no_prior_tool_results",
        "required_response": "complete_replacement_only",
    }


def _activation_prompt(
    base_prompt: str,
    feedback: Mapping[str, Any] | None,
) -> str:
    if feedback is None:
        return base_prompt
    return (
        base_prompt
        + "上一完整 activation 未通过冻结合同。以下仅是确定性错误反馈；"
        "上一轮 payload 与工具结果均不可用、不可引用。请在当前新会话中重新调用"
        "必要工具，并返回完整替换 JSON：\n"
        + _canonical_json(feedback)
        + "\n"
    )


def request_identity_hash(request: Mapping[str, Any]) -> str:
    """计算 Qoder 可见 request + 私有样本快照身份；attempt 路径不参与。"""

    public_request = {
        str(key): value
        for key, value in request.items()
        if not str(key).startswith("_")
    }
    identity: dict[str, Any] = {"request": public_request}
    workspace_snapshot = request.get("_workspace_snapshot")
    if workspace_snapshot is not None:
        if not isinstance(workspace_snapshot, Mapping):
            raise QoderRuntimeError("_workspace_snapshot 必须是 mapping")
        identity["workspace_snapshot_hash"] = _hash_text(
            _canonical_json(workspace_snapshot)
        )
    return _hash_text(_canonical_json(identity))


def classify_provider_transient_error(
    cfg: ProjectConfig,
    envelope: Mapping[str, Any],
) -> Mapping[str, Any] | None:
    """只识别冻结的零 payload/零 token 供应商传输签名。"""

    policy = cfg.get("runtime.provider_circuit_breaker.trigger")
    if not isinstance(policy, Mapping):
        raise QoderRuntimeError("provider circuit trigger 配置非法")
    raw_result = envelope.get("result")
    result_empty = raw_result is None or raw_result == ""
    usage = envelope.get("usage")
    permission_denials = envelope.get("permission_denials") or []
    errors = envelope.get("errors")
    if not isinstance(usage, Mapping) or not isinstance(errors, list):
        return None
    try:
        input_tokens = int(usage.get("input_tokens", -1))
        output_tokens = int(usage.get("output_tokens", -1))
    except (TypeError, ValueError):
        return None
    error_texts = [str(value) for value in errors if str(value).strip()]
    signatures = tuple(map(str, policy.get("error_substrings") or ()))
    matched = next(
        (
            signature
            for signature in signatures
            if any(signature.casefold() in value.casefold() for value in error_texts)
        ),
        None,
    )
    if not (
        envelope.get("type") == policy.get("envelope_type")
        and envelope.get("subtype") == policy.get("envelope_subtype")
        and envelope.get("is_error") is policy.get("is_error")
        and (
            result_empty
            if policy.get("result_must_be_empty") is True
            else True
        )
        and input_tokens
        == int(policy.get("input_tokens_must_equal", -2))
        and output_tokens
        == int(policy.get("output_tokens_must_equal", -2))
        and len(permission_denials)
        == int(policy.get("permission_denial_count_must_equal", -1))
        and matched is not None
    ):
        return None
    return {
        "classification": "strict_zero_payload_zero_token_provider_transport",
        "matched_error_signature": matched,
        "provider_errors_hash": _hash_text(_canonical_json(error_texts)),
        "envelope_hash": _hash_text(_canonical_json(envelope)),
        "input_tokens": 0,
        "output_tokens": 0,
        "permission_denial_count": 0,
        "result_type": type(raw_result).__name__,
    }


@dataclass(frozen=True)
class QoderInvocation:
    payload: Mapping[str, Any]
    envelope: Mapping[str, Any]
    model: str
    cli_version: str
    system_prompt_hash: str
    request_hash: str
    response_hash: str
    envelope_hash: str
    wall_time_ms: int
    attempt_count: int
    command_contract: tuple[str, ...]
    tool_contract_hash: str
    tool_audits: tuple[Mapping[str, Any], ...]
    returned_source_document_ids: tuple[str, ...]
    attempt_audit_hash: str


def _atomic_json(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes((_canonical_json(value) + "\n").encode("utf-8"))
    tmp.replace(path)


def _attempt_ledger_core(value: Mapping[str, Any]) -> dict[str, Any]:
    return {
        str(key): item
        for key, item in value.items()
        if key != "ledger_hash"
    }


def _write_attempt_ledger(
    path: Path | None,
    value: dict[str, Any],
) -> None:
    value["ledger_hash"] = _hash_text(
        _canonical_json(_attempt_ledger_core(value))
    )
    if path is not None:
        _atomic_json(path, value)


def _load_attempt_ledger(
    path: Path | None,
    *,
    identity: Mapping[str, Any],
) -> dict[str, Any]:
    if path is None or not path.is_file():
        value = {
            "schema_version": ATTEMPT_LEDGER_SCHEMA,
            **dict(identity),
            "attempts": [],
            "successful_invocation": None,
        }
        _write_attempt_ledger(path, value)
        return value
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise QoderRuntimeError("Qoder attempt ledger 不是合法 JSON") from exc
    if not isinstance(value, dict):
        raise QoderRuntimeError("Qoder attempt ledger 顶层必须是对象")
    ledger_hash = value.get("ledger_hash")
    if ledger_hash != _hash_text(
        _canonical_json(_attempt_ledger_core(value))
    ):
        raise QoderRuntimeError("Qoder attempt ledger hash 不一致")
    expected = {
        "schema_version": ATTEMPT_LEDGER_SCHEMA,
        **dict(identity),
    }
    if {key: value.get(key) for key in expected} != expected:
        raise QoderRuntimeError("Qoder attempt ledger 身份漂移")
    attempts = value.get("attempts")
    if not isinstance(attempts, list) or any(
        not isinstance(item, Mapping) for item in attempts
    ):
        raise QoderRuntimeError("Qoder attempt ledger attempts 非法")
    if [item.get("attempt") for item in attempts] != list(
        range(1, len(attempts) + 1)
    ):
        raise QoderRuntimeError("Qoder attempt ledger 序号不连续")
    if len(attempts) > int(identity["max_attempts"]):
        raise QoderRuntimeError("Qoder attempt ledger 超过冻结预算")
    success = value.get("successful_invocation")
    success_records = [
        item for item in attempts if item.get("status") == "success"
    ]
    if (success is None) != (not success_records):
        raise QoderRuntimeError("Qoder attempt ledger success 状态不一致")
    if len(success_records) > 1:
        raise QoderRuntimeError("Qoder attempt ledger 出现多个 success")
    return value


def audit_retry_ledger(
    cfg: ProjectConfig,
    value: Mapping[str, Any],
    *,
    role: str = "workspace",
    require_success: bool = True,
    expected_config_hash: str | None = None,
) -> Mapping[str, Any]:
    """独立复核 feedback 血缘；不信任 ledger 自报的反馈对象或 hash。"""

    if role not in {"workspace", "decoder"}:
        raise QoderRuntimeError(f"未知 retry audit role: {role!r}")
    if value.get("schema_version") != ATTEMPT_LEDGER_SCHEMA:
        raise QoderRuntimeError("retry audit ledger schema 漂移")
    ledger_config_hash = expected_config_hash or cfg.config_hash
    if value.get("config_hash") != ledger_config_hash:
        raise QoderRuntimeError("retry audit ledger config_hash 漂移")
    if value.get("role") != role:
        raise QoderRuntimeError("retry audit ledger role 漂移")
    if value.get("ledger_hash") != _hash_text(
        _canonical_json(_attempt_ledger_core(value))
    ):
        raise QoderRuntimeError("retry audit ledger hash 不一致")
    attempts = value.get("attempts")
    if not isinstance(attempts, list) or not attempts:
        raise QoderRuntimeError("retry audit 缺 attempt")
    if [item.get("attempt") for item in attempts] != list(
        range(1, len(attempts) + 1)
    ):
        raise QoderRuntimeError("retry audit attempt 序号不连续")
    status_counts: dict[str, int] = {}
    for index, item in enumerate(attempts):
        if not isinstance(item, Mapping):
            raise QoderRuntimeError("retry audit attempt 非对象")
        attempt = index + 1
        expected_feedback = _retry_feedback(
            cfg,
            role=role,
            attempt=attempt,
            previous=(attempts[index - 1] if index else None),
        )
        actual_feedback = item.get("retry_feedback")
        if actual_feedback != expected_feedback:
            raise QoderRuntimeError(
                f"retry audit attempt={attempt} feedback 漂移"
            )
        if actual_feedback is not None:
            previous_error = str(actual_feedback.get("previous_error") or "")
            unredacted = _unredacted_retry_value_kinds(previous_error)
            if unredacted:
                raise QoderRuntimeError(
                    "retry audit previous_error 仍含可识别业务值: "
                    + ",".join(unredacted)
                )
        expected_hash = (
            _hash_text(_canonical_json(expected_feedback))
            if expected_feedback is not None
            else None
        )
        expected_source_attempt = attempt - 1 if attempt > 1 else None
        expected_source_status = (
            str(attempts[index - 1].get("status"))
            if index
            else None
        )
        expected_schema = RETRY_FEEDBACK_SCHEMA if index else None
        actual_identity = (
            item.get("retry_feedback_schema_version"),
            item.get("retry_feedback_source_attempt"),
            item.get("retry_feedback_source_status"),
            item.get("retry_feedback_hash"),
        )
        expected_identity = (
            expected_schema,
            expected_source_attempt,
            expected_source_status,
            expected_hash,
        )
        if actual_identity != expected_identity:
            raise QoderRuntimeError(
                f"retry audit attempt={attempt} feedback identity 漂移"
            )
        if item.get("tool_state_initial") != "fresh_no_prior_tool_results":
            raise QoderRuntimeError(
                f"retry audit attempt={attempt} 未声明新工具状态"
            )
        activation_hash = str(item.get("activation_input_hash") or "")
        if not re.fullmatch(r"[a-f0-9]{64}", activation_hash):
            raise QoderRuntimeError(
                f"retry audit attempt={attempt} activation input hash 非法"
            )
        status = str(item.get("status") or "")
        status_counts[status] = status_counts.get(status, 0) + 1
    success_attempts = [
        int(item["attempt"])
        for item in attempts
        if item.get("status") == "success"
    ]
    if len(success_attempts) > 1:
        raise QoderRuntimeError("retry audit 出现多个 success")
    if success_attempts and success_attempts[0] != len(attempts):
        raise QoderRuntimeError("retry audit success 后仍有额外 attempt")
    success_payload = value.get("successful_invocation")
    if require_success and not success_attempts:
        raise QoderRuntimeError("retry audit ledger 尚未成功")
    if (success_payload is None) != (not success_attempts):
        raise QoderRuntimeError("retry audit success payload 状态不一致")
    if isinstance(success_payload, Mapping) and (
        success_payload.get("attempt_audit_hash")
        != _attempt_audit_hash(value)
    ):
        raise QoderRuntimeError("retry audit invocation audit hash 漂移")
    return {
        "schema_version": "qoder_retry_recoverability_audit.v1",
        "passed": True,
        "attempt_count": len(attempts),
        "success_attempt": (
            success_attempts[0] if success_attempts else None
        ),
        "recovered_after_retry": bool(
            success_attempts and success_attempts[0] > 1
        ),
        "status_counts": dict(sorted(status_counts.items())),
    }


def _attempt_audit_hash(value: Mapping[str, Any]) -> str:
    return _hash_text(
        _canonical_json(
            {
                key: item
                for key, item in value.items()
                if key
                not in {
                    "ledger_hash",
                    "successful_invocation",
                }
            }
        )
    )


def _invocation_payload(value: QoderInvocation) -> dict[str, Any]:
    return {
        "payload": dict(value.payload),
        "envelope": dict(value.envelope),
        "model": value.model,
        "cli_version": value.cli_version,
        "system_prompt_hash": value.system_prompt_hash,
        "request_hash": value.request_hash,
        "response_hash": value.response_hash,
        "envelope_hash": value.envelope_hash,
        "wall_time_ms": value.wall_time_ms,
        "attempt_count": value.attempt_count,
        "command_contract": list(value.command_contract),
        "tool_contract_hash": value.tool_contract_hash,
        "tool_audits": [dict(item) for item in value.tool_audits],
        "returned_source_document_ids": list(
            value.returned_source_document_ids
        ),
        "attempt_audit_hash": value.attempt_audit_hash,
    }


def _invocation_from_payload(value: Mapping[str, Any]) -> QoderInvocation:
    try:
        return QoderInvocation(
            payload=dict(value["payload"]),
            envelope=dict(value["envelope"]),
            model=str(value["model"]),
            cli_version=str(value["cli_version"]),
            system_prompt_hash=str(value["system_prompt_hash"]),
            request_hash=str(value["request_hash"]),
            response_hash=str(value["response_hash"]),
            envelope_hash=str(value["envelope_hash"]),
            wall_time_ms=int(value["wall_time_ms"]),
            attempt_count=int(value["attempt_count"]),
            command_contract=tuple(map(str, value["command_contract"])),
            tool_contract_hash=str(value["tool_contract_hash"]),
            tool_audits=tuple(dict(item) for item in value["tool_audits"]),
            returned_source_document_ids=tuple(
                map(str, value["returned_source_document_ids"])
            ),
            attempt_audit_hash=str(value["attempt_audit_hash"]),
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise QoderRuntimeError("Qoder cached invocation 结构非法") from exc


class QoderJsonRuntime(ConfigBound):
    """执行一个 Workspace/Decoder 节点并对外只返回结构化结果。"""

    def __init__(
        self,
        cfg: ProjectConfig,
        *,
        run_command: RunCommand = subprocess.run,
        executable: str = "qodercli",
        provider_circuit: ProviderCircuitBreaker | None = None,
    ) -> None:
        super().__init__(cfg)
        self._run_command = run_command
        self._executable = executable
        self.provider_circuit = (
            provider_circuit
            if provider_circuit is not None
            else (
                ProviderCircuitBreaker(cfg)
                if run_command is subprocess.run
                else None
            )
        )

    def invoke(
        self,
        cfg: ProjectConfig,
        request: Mapping[str, Any],
        *,
        system_prompt: str,
        role: str = "workspace",
        payload_validator: PayloadValidator | None = None,
    ) -> QoderInvocation:
        self.require_config(cfg)
        if role not in {"workspace", "decoder"}:
            raise QoderRuntimeError(f"未知 Qoder role: {role!r}")
        runtime = request.get("runtime")
        if not isinstance(runtime, Mapping):
            raise QoderRuntimeError("request.runtime 必须存在")
        expected = cfg.get(f"models.{role}")
        model = str(runtime.get("model") or "")
        if runtime.get("executor") != "qodercli" or model != expected["model"]:
            raise QoderRuntimeError("Qoder executor/model 与 resolved config 不一致")
        if runtime.get("config_hash") != cfg.config_hash:
            raise QoderRuntimeError("Qoder request config_hash 不一致")
        workspace_tools = role == "workspace"
        configured_tools = tuple(map(str, expected["tools"]))
        if workspace_tools:
            required_tools = (
                "Bash",
                "mcp__aqh_market_data__search_market_news",
            )
            if configured_tools != required_tools:
                raise QoderRuntimeError("Workspace Qoder 双工具白名单漂移")
        elif configured_tools:
            raise QoderRuntimeError("Decoder Qoder tools 必须为空")
        if expected["session_persistence"] is not False:
            raise QoderRuntimeError("Qoder session_persistence 必须为 false")
        if expected["permission_mode"] != "dont_ask":
            raise QoderRuntimeError("Qoder permission_mode 必须为 dont_ask")
        if expected["output_format"] != "json":
            raise QoderRuntimeError("Qoder output_format 必须为 json")
        if not isinstance(system_prompt, str) or not system_prompt.strip():
            raise QoderRuntimeError("Qoder system_prompt 不得为空")

        recovery_canary = request.get("_provider_recovery_canary") is True
        if self.provider_circuit is not None:
            self.provider_circuit.require_closed(
                cfg,
                recovery_canary=recovery_canary,
            )

        public_request = {
            str(key): value
            for key, value in request.items()
            if not str(key).startswith("_")
        }
        workspace_snapshot = request.get("_workspace_snapshot")
        if workspace_tools and not isinstance(workspace_snapshot, Mapping):
            raise QoderRuntimeError("Workspace request 缺样本级 _workspace_snapshot")
        if not workspace_tools and workspace_snapshot is not None:
            raise QoderRuntimeError("Decoder 不得接收 Workspace snapshot")
        base_prompt = (
            "以下是本次输入 JSON 数据。请按系统合同处理：\n"
            + _canonical_json(public_request)
            + "\n"
        )
        request_hash = request_identity_hash(request)
        system_prompt_hash = _hash_text(system_prompt)
        max_attempts = int(expected["max_attempts"])
        timeout_seconds = int(expected["timeout_seconds"])
        if max_attempts <= 0 or timeout_seconds <= 0:
            raise QoderRuntimeError("Qoder max_attempts/timeout_seconds 必须为正整数")

        cli_version = self._cli_version()
        expected_cli = str(expected["expected_cli_version"])
        if cli_version != expected_cli:
            raise QoderRuntimeError(
                f"Qoder CLI version 漂移: expected={expected_cli}, actual={cli_version}"
            )
        ledger_path_value = request.get("_attempt_ledger_path")
        ledger_path = (
            Path(str(ledger_path_value)).resolve()
            if ledger_path_value is not None
            else None
        )
        runtime_protocol_hash = _runtime_protocol_hash(
            cfg,
            role=role,
            snapshot=workspace_snapshot,
        )
        ledger_identity = {
            "config_hash": cfg.config_hash,
            "request_hash": request_hash,
            "system_prompt_hash": system_prompt_hash,
            "runtime_protocol_hash": runtime_protocol_hash,
            "role": role,
            "model": model,
            "cli_version": cli_version,
            "max_attempts": max_attempts,
        }
        ledger = _load_attempt_ledger(
            ledger_path,
            identity=ledger_identity,
        )
        if ledger["attempts"]:
            audit_retry_ledger(
                cfg,
                ledger,
                role=role,
                require_success=False,
            )
        cached = ledger.get("successful_invocation")
        if isinstance(cached, Mapping):
            invocation = _invocation_from_payload(cached)
            if (
                invocation.request_hash != request_hash
                or invocation.system_prompt_hash != system_prompt_hash
                or invocation.model != model
                or invocation.cli_version != cli_version
                or invocation.attempt_audit_hash
                != _attempt_audit_hash(ledger)
            ):
                raise QoderRuntimeError("Qoder cached invocation 身份漂移")
            payload = invocation.payload
            if payload_validator is not None:
                payload = payload_validator(
                    payload,
                    invocation.returned_source_document_ids,
                )
            if _hash_text(_canonical_json(payload)) != invocation.response_hash:
                raise QoderRuntimeError("Qoder cached invocation payload 漂移")
            return invocation

        errors = [
            f"attempt={item.get('attempt')}: {item.get('status')}: "
            f"{item.get('error', '')}"
            for item in ledger["attempts"]
        ]
        if len(ledger["attempts"]) >= max_attempts:
            raise QoderRuntimeError(
                "Qoder 原子尝试账本已耗尽冻结预算: " + " | ".join(errors)
            )

        started_all = time.monotonic()
        with tempfile.TemporaryDirectory(prefix=f"aqh_qoder_{role}_") as tmp:
            run_root = Path(tmp)
            start_attempt = len(ledger["attempts"]) + 1
            for attempt in range(start_attempt, max_attempts + 1):
                if self.provider_circuit is not None:
                    self.provider_circuit.require_closed(
                        cfg,
                        recovery_canary=recovery_canary,
                    )
                previous_attempt = (
                    ledger["attempts"][-1]
                    if ledger["attempts"]
                    else None
                )
                feedback = _retry_feedback(
                    cfg,
                    role=role,
                    attempt=attempt,
                    previous=previous_attempt,
                )
                activation_prompt = _activation_prompt(
                    base_prompt,
                    feedback,
                )
                workspace = run_root / f"attempt_{attempt:02d}"
                workspace.mkdir()
                mcp_config: Mapping[str, Any] | None = None
                runtime_plugin: Path | None = None
                allowed_bash_command: str | None = None
                tool_contract_hash = _hash_text("decoder:no-tools")
                if workspace_tools:
                    (
                        mcp_config,
                        runtime_plugin,
                        allowed_bash_command,
                        tool_contract_hash,
                    ) = _materialize_workspace(
                        cfg,
                        workspace=workspace,
                        snapshot=workspace_snapshot,
                    )
                command = _command(
                    executable=self._executable,
                    model=model,
                    role=role,
                    expected=expected,
                    system_prompt=system_prompt,
                    workspace=workspace,
                    mcp_config=mcp_config,
                    runtime_plugin=runtime_plugin,
                    allowed_bash_command=allowed_bash_command,
                )
                public_contract = _public_command_contract(
                    command,
                    workspace=workspace,
                    system_prompt_hash=system_prompt_hash,
                    tool_contract_hash=tool_contract_hash,
                )
                attempt_record: dict[str, Any] = {
                    "attempt": attempt,
                    "status": "started",
                    "activation_input_hash": _hash_text(
                        activation_prompt
                    ),
                    "tool_state_initial": (
                        "fresh_no_prior_tool_results"
                    ),
                    "retry_feedback": (
                        dict(feedback) if feedback is not None else None
                    ),
                    "retry_feedback_schema_version": (
                        str(feedback["schema_version"])
                        if feedback is not None
                        else None
                    ),
                    "retry_feedback_source_attempt": (
                        int(feedback["previous_attempt_number"])
                        if feedback is not None
                        else None
                    ),
                    "retry_feedback_source_status": (
                        str(feedback["previous_status"])
                        if feedback is not None
                        else None
                    ),
                    "retry_feedback_hash": (
                        _hash_text(_canonical_json(feedback))
                        if feedback is not None
                        else None
                    ),
                    "command_contract_hash": _hash_text(
                        _canonical_json(public_contract)
                    ),
                    "tool_contract_hash": tool_contract_hash,
                }
                ledger["attempts"].append(attempt_record)
                _write_attempt_ledger(ledger_path, ledger)
                attempt_started = time.monotonic()

                try:
                    completed = self._run_command(
                        command,
                        input=activation_prompt,
                        text=True,
                        capture_output=True,
                        check=False,
                        timeout=timeout_seconds,
                    )
                except subprocess.TimeoutExpired:
                    error = f"timeout>{timeout_seconds}s"
                    attempt_record.update(
                        {
                            "status": "timeout",
                            "error": error,
                            "wall_time_ms": int(
                                (time.monotonic() - attempt_started) * 1000
                            ),
                            **_attempt_workspace_audit_summary(workspace),
                        }
                    )
                    _write_attempt_ledger(ledger_path, ledger)
                    errors.append(f"attempt={attempt}: {error}")
                    continue
                stdout = str(completed.stdout or "")
                stderr = str(completed.stderr or "")
                if completed.returncode != 0:
                    error = (
                        f"exit={completed.returncode}: {stderr[-2000:]}"
                    )
                    attempt_record.update(
                        {
                            "status": "process_exit",
                            "error": error,
                            "stdout_hash": _hash_text(stdout),
                            "stderr_hash": _hash_text(stderr),
                            "wall_time_ms": int(
                                (time.monotonic() - attempt_started) * 1000
                            ),
                            **_attempt_workspace_audit_summary(workspace),
                        }
                    )
                    _write_attempt_ledger(ledger_path, ledger)
                    errors.append(f"attempt={attempt}: {error}")
                    continue
                try:
                    candidate_envelope = _last_json_object(stdout)
                except QoderRuntimeError as exc:
                    error = str(exc)
                    attempt_record.update(
                        {
                            "status": "envelope_parse_error",
                            "error": error,
                            "stdout_hash": _hash_text(stdout),
                            "stderr_hash": _hash_text(stderr),
                            "wall_time_ms": int(
                                (time.monotonic() - attempt_started) * 1000
                            ),
                            **_attempt_workspace_audit_summary(workspace),
                        }
                    )
                    _write_attempt_ledger(ledger_path, ledger)
                    errors.append(f"attempt={attempt}: {error}")
                    continue
                provider_transient = classify_provider_transient_error(
                    cfg,
                    candidate_envelope,
                )
                if provider_transient is not None:
                    attempt_record.update(
                        {
                            "status": "provider_transient_error",
                            "error": (
                                "strict zero-payload zero-token provider "
                                "transport failure"
                            ),
                            "provider_transient": dict(provider_transient),
                            "envelope_hash": str(
                                provider_transient["envelope_hash"]
                            ),
                            "wall_time_ms": int(
                                (time.monotonic() - attempt_started) * 1000
                            ),
                            **_attempt_workspace_audit_summary(workspace),
                        }
                    )
                    _write_attempt_ledger(ledger_path, ledger)
                    trigger = {
                        "role": role,
                        "model": model,
                        "request_hash": request_hash,
                        "system_prompt_hash": system_prompt_hash,
                        "attempt": attempt,
                        "attempt_ledger_hash": ledger["ledger_hash"],
                        **dict(provider_transient),
                    }
                    if self.provider_circuit is not None:
                        state = self.provider_circuit.open(
                            cfg,
                            trigger=trigger,
                        )
                        raise ProviderCircuitOpenError(
                            "检测到供应商零 payload/零 token 传输故障，run-wide circuit 已打开",
                            detail=self.provider_circuit.outcome_detail(
                                cfg,
                                state=state,
                            ),
                        )
                    raise QoderRuntimeError(
                        "检测到供应商零 payload/零 token 传输故障"
                    )
                try:
                    candidate_payload = _validate_envelope(
                        candidate_envelope,
                        allow_tools=workspace_tools,
                    )
                except QoderRuntimeError as exc:
                    error = str(exc)
                    attempt_record.update(
                        {
                            "status": "envelope_error",
                            "error": error,
                            "envelope": dict(candidate_envelope),
                            "envelope_hash": _hash_text(
                                _canonical_json(candidate_envelope)
                            ),
                            "wall_time_ms": int(
                                (time.monotonic() - attempt_started) * 1000
                            ),
                            **_attempt_workspace_audit_summary(workspace),
                        }
                    )
                    _write_attempt_ledger(ledger_path, ledger)
                    errors.append(f"attempt={attempt}: {error}")
                    continue
                tool_audits: tuple[Mapping[str, Any], ...] = tuple()
                returned_source_ids: tuple[str, ...] = tuple()
                if workspace_tools:
                    try:
                        (
                            tool_audits,
                            returned_source_ids,
                        ) = _workspace_tool_audits(
                            cfg,
                            workspace=workspace,
                            snapshot=workspace_snapshot,
                        )
                    except QoderRuntimeError as exc:
                        error = str(exc)
                        attempt_record.update(
                            {
                                "status": "tool_audit_error",
                                "error": error,
                                "payload": dict(candidate_payload),
                                "payload_hash": _hash_text(
                                    _canonical_json(candidate_payload)
                                ),
                                "envelope_hash": _hash_text(
                                    _canonical_json(candidate_envelope)
                                ),
                                "wall_time_ms": int(
                                    (time.monotonic() - attempt_started)
                                    * 1000
                                ),
                                **_attempt_workspace_audit_summary(
                                    workspace
                                ),
                            }
                        )
                        _write_attempt_ledger(ledger_path, ledger)
                        errors.append(f"attempt={attempt}: {error}")
                        continue
                if payload_validator is not None:
                    try:
                        candidate_payload = payload_validator(
                            candidate_payload,
                            returned_source_ids,
                        )
                    except (TypeError, ValueError, RuntimeError) as exc:
                        error = f"payload schema: {exc}"
                        attempt_record.update(
                            {
                                "status": "payload_schema_error",
                                "error": error,
                                "payload": dict(candidate_payload),
                                "payload_hash": _hash_text(
                                    _canonical_json(candidate_payload)
                                ),
                                "envelope_hash": _hash_text(
                                    _canonical_json(candidate_envelope)
                                ),
                                "wall_time_ms": int(
                                    (time.monotonic() - attempt_started)
                                    * 1000
                                ),
                                **_attempt_workspace_audit_summary(
                                    workspace
                                ),
                            }
                        )
                        _write_attempt_ledger(ledger_path, ledger)
                        errors.append(f"attempt={attempt}: {error}")
                        continue

                response_hash = _hash_text(
                    _canonical_json(candidate_payload)
                )
                envelope_hash = _hash_text(
                    _canonical_json(candidate_envelope)
                )
                attempt_record.update(
                    {
                        "status": "success",
                        "response_hash": response_hash,
                        "envelope_hash": envelope_hash,
                        "tool_audit_hash": _hash_text(
                            _canonical_json(tool_audits)
                        ),
                        "wall_time_ms": int(
                            (time.monotonic() - attempt_started) * 1000
                        ),
                        **_attempt_workspace_audit_summary(workspace),
                    }
                )
                invocation = QoderInvocation(
                    payload=candidate_payload,
                    envelope=candidate_envelope,
                    model=model,
                    cli_version=cli_version,
                    system_prompt_hash=system_prompt_hash,
                    request_hash=request_hash,
                    response_hash=response_hash,
                    envelope_hash=envelope_hash,
                    wall_time_ms=int(
                        (time.monotonic() - started_all) * 1000
                    ),
                    attempt_count=attempt,
                    command_contract=public_contract,
                    tool_contract_hash=tool_contract_hash,
                    tool_audits=tool_audits,
                    returned_source_document_ids=returned_source_ids,
                    attempt_audit_hash=_attempt_audit_hash(ledger),
                )
                ledger["successful_invocation"] = _invocation_payload(
                    invocation
                )
                _write_attempt_ledger(ledger_path, ledger)
                return invocation

        raise QoderRuntimeError(
            "Qoder 在冻结重试预算内失败: " + " | ".join(errors)
        )

    def _cli_version(self) -> str:
        completed = self._run_command(
            [self._executable, "--version"],
            text=True,
            capture_output=True,
            check=False,
        )
        if completed.returncode != 0:
            raise QoderRuntimeError("无法读取 qodercli version")
        raw = str(completed.stdout or "").strip()
        if not raw:
            raise QoderRuntimeError("qodercli version 为空")
        return raw.removeprefix("qodercli ").strip()


def _write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes((_canonical_json(value) + "\n").encode("utf-8"))


def _project_root(cfg: ProjectConfig) -> Path:
    for candidate in (cfg.source_path.parent, *cfg.source_path.parents):
        if (candidate / "factor").is_dir() and (candidate / "quant_core").is_dir():
            return candidate
    raise QoderRuntimeError("无法从 config_path 定位 AQH project root")


def _canonical_local_command(
    cfg: ProjectConfig,
    snapshot: Mapping[str, Any],
) -> str:
    query_contract = snapshot.get("tool_query_contract")
    if (
        not isinstance(query_contract, Mapping)
        or query_contract.get("schema_version")
        != "sample_tool_query_contract.v1"
    ):
        raise QoderRuntimeError("Workspace snapshot 缺 canonical tool query contract")
    local_contract = query_contract.get("local_data")
    if not isinstance(local_contract, Mapping):
        raise QoderRuntimeError("canonical local_data contract 非法")
    argv = local_contract.get("argv")
    if (
        not isinstance(argv, list)
        or not argv
        or any(not isinstance(value, str) or not value for value in argv)
    ):
        raise QoderRuntimeError("canonical local_data argv 非法")
    configured = shlex.split(
        str(cfg.get("models.workspace.tool_policy.local_data.command"))
    )
    if argv[: len(configured)] != configured:
        raise QoderRuntimeError("canonical local_data argv 命令前缀漂移")
    return shlex.join(argv)


def _workspace_contract(
    cfg: ProjectConfig,
    snapshot: Mapping[str, Any],
    *,
    runtime_protocol_version: str = RUNTIME_PROTOCOL_VERSION,
) -> tuple[str, Mapping[str, Any]]:
    allowed_command = _canonical_local_command(cfg, snapshot)
    local_policy = cfg.get("models.workspace.tool_policy.local_data")
    news_policy = cfg.get("models.workspace.tool_policy.market_news")
    local_tool_source = Path(__file__).with_name("local_data_tool.py")
    guard_source = Path(__file__).with_name("workspace_bash_guard.py")
    mcp_cfg = cfg.get("models.workspace.mcp")
    runtime_plugin_manifest = _runtime_plugin_manifest()
    runtime_plugin_hooks = _runtime_plugin_hooks()
    contract = {
        "schema_version": "workspace_tool_contract.v1",
        "runtime_protocol_version": runtime_protocol_version,
        "tools": list(cfg.get("models.workspace.tools")),
        "builtin_tools": list(cfg.get("models.workspace.builtin_tools")),
        "allowed_tools": list(cfg.get("models.workspace.allowed_tools")),
        "allowed_mcp_server_names": list(
            cfg.get("models.workspace.allowed_mcp_server_names")
        ),
        "strict_mcp_config": bool(
            cfg.get("models.workspace.strict_mcp_config")
        ),
        "settings_sources": [],
        "bash_permission_rule": f"Bash({allowed_command})",
        "allowed_tools_cli_encoding": "single_comma_joined_argument",
        "allowed_bash_command_hash": _hash_text(allowed_command),
        "bash_guard_audit_file": BASH_GUARD_AUDIT_FILE,
        "bash_guard_delivery": "ephemeral_qoder_plugin.v1",
        "runtime_plugin_name": RUNTIME_PLUGIN_NAME,
        "runtime_plugin_manifest_hash": _hash_text(
            _canonical_json(runtime_plugin_manifest)
        ),
        "runtime_plugin_hooks_hash": _hash_text(
            _canonical_json(runtime_plugin_hooks)
        ),
        "bash_guard_sha256": _hash_text(
            guard_source.read_text(encoding="utf-8")
        ),
        "local_tool_sha256": _hash_text(
            local_tool_source.read_text(encoding="utf-8")
        ),
        "local_policy": dict(local_policy),
        "news_policy": dict(news_policy),
        "max_model_request_retries": int(
            cfg.get("models.workspace.max_model_request_retries")
        ),
        "retry_feedback": dict(
            _retry_feedback_policy(cfg, role="workspace")
        ),
        "mcp_server": {
            "name": str(mcp_cfg["server_name"]),
            "module": str(mcp_cfg["module"]),
            "transport": str(mcp_cfg["transport"]),
            "tool_name": str(mcp_cfg["tool_name"]),
        },
    }
    if runtime_protocol_version == RUNTIME_PROTOCOL_VERSION:
        contract["provider_circuit_breaker"] = dict(
            cfg.get("runtime.provider_circuit_breaker")
        )
    elif runtime_protocol_version != str(
        cfg.get(
            "runtime.provider_circuit_breaker.migration."
            "source_runtime_protocol_version"
        )
    ):
        raise QoderRuntimeError(
            f"未知 runtime protocol version: {runtime_protocol_version!r}"
        )
    return allowed_command, contract


def _runtime_plugin_manifest() -> Mapping[str, Any]:
    return {
        "name": RUNTIME_PLUGIN_NAME,
        "version": "1.0.0",
        "description": "AQH isolated Workspace exact Bash guard.",
        "hooks": "./hooks/hooks.json",
    }


def _runtime_plugin_hooks() -> Mapping[str, Any]:
    guard_command = (
        f"{shlex.quote(sys.executable)} "
        '"${QODER_PLUGIN_ROOT}/hooks/workspace_bash_guard.py" '
        '"${QODER_PLUGIN_ROOT}/.."'
    )
    return {
        "hooks": {
            "PreToolUse": [
                {
                    "matcher": "Bash",
                    "hooks": [
                        {
                            "type": "command",
                            "command": guard_command,
                        }
                    ],
                }
            ]
        }
    }


def _runtime_protocol_hash(
    cfg: ProjectConfig,
    *,
    role: str,
    snapshot: Mapping[str, Any] | None,
) -> str:
    if role == "workspace":
        if not isinstance(snapshot, Mapping):
            raise QoderRuntimeError("Workspace runtime protocol 缺 snapshot")
        _, contract = _workspace_contract(cfg, snapshot)
        return _hash_text(_canonical_json(contract))
    return _hash_text(
        _canonical_json(
            {
                "runtime_protocol_version": RUNTIME_PROTOCOL_VERSION,
                "role": "decoder",
                "settings_sources": [],
                "tools": [],
                "max_model_request_retries": int(
                    cfg.get("models.decoder.max_model_request_retries")
                ),
                "retry_feedback": dict(
                    _retry_feedback_policy(cfg, role="decoder")
                ),
                "provider_circuit_breaker": dict(
                    cfg.get("runtime.provider_circuit_breaker")
                ),
            }
        )
    )


def workspace_runtime_protocol_hash(
    cfg: ProjectConfig,
    snapshot: Mapping[str, Any],
    *,
    runtime_protocol_version: str = RUNTIME_PROTOCOL_VERSION,
) -> str:
    """供一次性迁移独立重建 p2/p3 Workspace tool/runtime 身份。"""

    _, contract = _workspace_contract(
        cfg,
        snapshot,
        runtime_protocol_version=runtime_protocol_version,
    )
    return _hash_text(_canonical_json(contract))


def _materialize_workspace(
    cfg: ProjectConfig,
    *,
    workspace: Path,
    snapshot: Mapping[str, Any],
) -> tuple[Mapping[str, Any], Path, str, str]:
    bundle_hash = str(snapshot.get("bundle_hash") or "")
    target_asof = str(snapshot.get("target_asof") or "")
    if len(bundle_hash) != 64 or not target_asof:
        raise QoderRuntimeError("Workspace snapshot 缺 bundle_hash/target_asof")
    local_policy = cfg.get("models.workspace.tool_policy.local_data")
    news_policy = cfg.get("models.workspace.tool_policy.market_news")
    allowed_command, contract = _workspace_contract(cfg, snapshot)
    _write_json(workspace / "data/context_snapshot.json", snapshot)
    _write_json(
        workspace / "data/allowed_bash_command.json",
        {
            "schema_version": "workspace_allowed_bash_command.v1",
            "bundle_hash": bundle_hash,
            "command": allowed_command,
            "command_hash": _hash_text(allowed_command),
        },
    )
    _write_json(
        workspace / "tool_policy.json",
        {
            "schema_version": "workspace_tool_policy.v1",
            "bundle_hash": bundle_hash,
            "max_result_chars": int(local_policy["max_result_chars"]),
            "max_calls": int(local_policy["max_calls_per_node_sample"]),
        },
    )
    local_tool_source = Path(__file__).with_name("local_data_tool.py")
    local_tool_target = workspace / "bin/query_local_data.py"
    local_tool_target.parent.mkdir(parents=True, exist_ok=True)
    local_tool_target.write_bytes(local_tool_source.read_bytes())
    local_tool_target.chmod(0o500)

    plugin_root = workspace / RUNTIME_PLUGIN_NAME
    _write_json(
        plugin_root / ".qoder-plugin/plugin.json",
        _runtime_plugin_manifest(),
    )
    _write_json(
        plugin_root / "hooks/hooks.json",
        _runtime_plugin_hooks(),
    )
    guard_source = Path(__file__).with_name("workspace_bash_guard.py")
    guard_target = plugin_root / "hooks/workspace_bash_guard.py"
    guard_target.write_bytes(guard_source.read_bytes())
    guard_target.chmod(0o500)
    (workspace / "audit").mkdir()

    project_root = _project_root(cfg)
    mcp_cfg = cfg.get("models.workspace.mcp")
    server_name = str(mcp_cfg["server_name"])
    audit_path = workspace / str(news_policy["audit_file"])
    server = {
        "command": sys.executable,
        "args": [
            "-m",
            str(mcp_cfg["module"]),
            "--config",
            str(cfg.source_path),
            "--experiment",
            cfg.experiment,
            "--transport",
            "stdio",
            "--max-as-of-exclusive",
            target_asof,
            "--audit-path",
            str(audit_path),
            "--max-calls",
            str(int(news_policy["max_calls_per_node_sample"])),
            "--project-root",
            str(project_root),
        ],
        "env": {
            "PYTHONPATH": str(project_root),
            "PYTHONUTF8": "1",
        },
    }
    inline = {"mcpServers": {server_name: server}}
    return (
        inline,
        plugin_root,
        allowed_command,
        _hash_text(_canonical_json(contract)),
    )


def _command(
    *,
    executable: str,
    model: str,
    role: str,
    expected: Mapping[str, Any],
    system_prompt: str,
    workspace: Path,
    mcp_config: Mapping[str, Any] | None,
    runtime_plugin: Path | None,
    allowed_bash_command: str | None,
) -> list[str]:
    command = [
        executable,
        "-p",
        "-m",
        model,
        "--no-session-persistence",
        "--permission-mode",
        "dont_ask",
    ]
    if role == "workspace":
        command.extend(["--tools", *map(str, expected["builtin_tools"])])
        permission_rules: list[str] = []
        for tool in expected["allowed_tools"]:
            permission_rule = str(tool)
            if permission_rule == "Bash":
                if not allowed_bash_command:
                    raise QoderRuntimeError(
                        "Workspace command 缺 canonical Bash rule"
                    )
                permission_rule = f"Bash({allowed_bash_command})"
            permission_rules.append(permission_rule)
        if not permission_rules:
            raise QoderRuntimeError("Workspace command 工具白名单为空")
        command.extend(["--allowed-tools", ",".join(permission_rules)])
        for server_name in expected["allowed_mcp_server_names"]:
            command.extend(
                ["--allowed-mcp-server-names", str(server_name)]
            )
        if mcp_config is None or runtime_plugin is None:
            raise QoderRuntimeError(
                "Workspace command 缺 mcp_config/runtime_plugin"
            )
        if runtime_plugin != workspace / RUNTIME_PLUGIN_NAME:
            raise QoderRuntimeError("Workspace runtime plugin 路径漂移")
        command.extend(
            [
                "--mcp-config",
                _canonical_json(mcp_config),
                "--strict-mcp-config",
                "--plugin-dir",
                str(runtime_plugin),
            ]
        )
    else:
        command.extend(["--tools", ""])
    command.extend(["--setting-sources", ""])
    command.extend(
        [
            "-o",
            "json",
            "--max-output-tokens",
            str(int(expected["max_output_tokens"])),
            "--max-model-request-retries",
            str(int(expected["max_model_request_retries"])),
            "--system-prompt",
            system_prompt,
            "-w",
            str(workspace),
        ]
    )
    return command


def _public_command_contract(
    command: Sequence[str],
    *,
    workspace: Path,
    system_prompt_hash: str,
    tool_contract_hash: str,
) -> tuple[str, ...]:
    result: list[str] = []
    sensitive = {
        "--system-prompt": f"sha256:{system_prompt_hash}",
        "--mcp-config": f"sha256:{tool_contract_hash}",
    }
    index = 0
    while index < len(command):
        value = str(command[index])
        if value in sensitive:
            if index + 1 >= len(command):
                raise QoderRuntimeError(
                    f"Qoder command {value} 缺参数"
                )
            result.extend([value, sensitive[value]])
            index += 2
            continue
        if value == "-w":
            if index + 1 >= len(command):
                raise QoderRuntimeError("Qoder command -w 缺参数")
            if Path(str(command[index + 1])) != workspace:
                raise QoderRuntimeError("Qoder command workspace 漂移")
            result.extend(["-w", "<isolated-node-workspace>"])
            index += 2
            continue
        if value == "--plugin-dir":
            if index + 1 >= len(command):
                raise QoderRuntimeError("Qoder command --plugin-dir 缺参数")
            expected_plugin = workspace / RUNTIME_PLUGIN_NAME
            if Path(str(command[index + 1])) != expected_plugin:
                raise QoderRuntimeError("Qoder command runtime plugin 漂移")
            result.extend(["--plugin-dir", "<isolated-runtime-plugin>"])
            index += 2
            continue
        result.append(value)
        index += 1
    return tuple(result)


def _attempt_workspace_audit_summary(workspace: Path) -> dict[str, Any]:
    summary: dict[str, Any] = {}
    files = {
        "bash_guard": workspace / BASH_GUARD_AUDIT_FILE,
        "local_data": workspace / "audit/local_data_queries.jsonl",
        "market_news": workspace / "audit/market_news_queries.jsonl",
    }
    for label, path in files.items():
        if path.is_file():
            payload = path.read_bytes()
            summary[f"{label}_audit_hash"] = sha256(payload).hexdigest()
            summary[f"{label}_audit_count"] = len(
                [line for line in payload.splitlines() if line.strip()]
            )
        else:
            summary[f"{label}_audit_hash"] = _hash_text("")
            summary[f"{label}_audit_count"] = 0
    return summary


def _read_audit(path: Path) -> tuple[Mapping[str, Any], ...]:
    if not path.is_file():
        return tuple()
    lines = [line for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    values: list[Mapping[str, Any]] = []
    for line in lines:
        try:
            value = json.loads(line)
        except json.JSONDecodeError as exc:
            raise QoderRuntimeError(f"工具 audit 不是 JSONL: {path}") from exc
        if not isinstance(value, Mapping):
            raise QoderRuntimeError(f"工具 audit 顶层不是对象: {path}")
        values.append(value)
    return tuple(values)


def _workspace_tool_audits(
    cfg: ProjectConfig,
    *,
    workspace: Path,
    snapshot: Mapping[str, Any],
) -> tuple[tuple[Mapping[str, Any], ...], tuple[str, ...]]:
    query_contract = snapshot.get("tool_query_contract")
    if (
        not isinstance(query_contract, Mapping)
        or query_contract.get("schema_version")
        != "sample_tool_query_contract.v1"
    ):
        raise QoderRuntimeError("Workspace snapshot 缺 canonical tool query contract")
    local_contract = query_contract.get("local_data")
    news_contract = query_contract.get("market_news")
    if not isinstance(local_contract, Mapping) or not isinstance(
        news_contract, Mapping
    ):
        raise QoderRuntimeError("canonical tool query contract 结构非法")
    expected_local_hash = str(local_contract.get("query_hash") or "")
    expected_local_argv = local_contract.get("argv")
    expected_news_args = news_contract.get("arguments")
    if (
        len(expected_local_hash) != 64
        or not isinstance(expected_local_argv, list)
        or not isinstance(expected_news_args, Mapping)
    ):
        raise QoderRuntimeError("canonical tool query contract 内容非法")
    local_policy = cfg.get("models.workspace.tool_policy.local_data")
    news_policy = cfg.get("models.workspace.tool_policy.market_news")
    guard = _read_audit(workspace / BASH_GUARD_AUDIT_FILE)
    local = _read_audit(workspace / str(local_policy["audit_file"]))
    news = _read_audit(workspace / str(news_policy["audit_file"]))
    if len(guard) > int(local_policy["max_calls_per_node_sample"]):
        raise QoderRuntimeError("Bash 守卫记录超过单节点单样本预算")
    if len(local) > int(local_policy["max_calls_per_node_sample"]):
        raise QoderRuntimeError("本地资料查询超过单节点单样本预算")
    if len(news) > int(news_policy["max_calls_per_node_sample"]):
        raise QoderRuntimeError("新闻查询超过单节点单样本预算")
    allowed_snapshot_ids = {
        str(value)
        for value in snapshot.get("allowed_source_document_ids") or []
    }
    target_asof = _timestamp(str(snapshot["target_asof"]))
    returned: set[str] = set()
    expected_command = shlex.join(map(str, expected_local_argv))
    expected_command_hash = _hash_text(expected_command)
    if len(guard) != len(local):
        raise QoderRuntimeError("Bash 守卫账本与本地查询 audit 未一一对应")
    for item in guard:
        if (
            item.get("schema_version")
            != "workspace_bash_guard_audit.v1"
            or item.get("tool") != "Bash"
            or item.get("allowed") is not True
            or item.get("command_hash") != expected_command_hash
            or item.get("expected_command_hash") != expected_command_hash
            or item.get("bundle_hash") != snapshot.get("bundle_hash")
        ):
            raise QoderRuntimeError("Bash 守卫出现拒绝、漏记或命令身份漂移")
    for item in local:
        if item.get("tool") != "local_data_query":
            raise QoderRuntimeError("本地资料 audit tool 非法")
        if str(item.get("query_hash") or "") != expected_local_hash:
            raise QoderRuntimeError("本地资料 canonical query 漂移")
        if item.get("requested_argv") != expected_local_argv:
            raise QoderRuntimeError("本地资料 canonical argv 漂移")
        ids = {str(value) for value in item.get("returned_document_ids") or []}
        if not ids.issubset(allowed_snapshot_ids):
            raise QoderRuntimeError("本地资料 audit 返回了快照外 document_id")
        returned.update(ids)
    for item in news:
        if item.get("tool") != "search_market_news":
            raise QoderRuntimeError("新闻 audit tool 非法")
        actual_news_args = {
            "as_of": str(item.get("requested_as_of") or ""),
            "lookback_days": item.get("requested_lookback_days"),
            "keywords": item.get("requested_keywords"),
            "match_mode": str(item.get("requested_match_mode") or ""),
            "limit": item.get("requested_limit"),
        }
        if actual_news_args != dict(expected_news_args):
            raise QoderRuntimeError("新闻 canonical query 漂移")
        resolved = _timestamp(str(item.get("resolved_as_of") or ""))
        if not resolved < target_asof:
            raise QoderRuntimeError("新闻 audit resolved_as_of 未严格早于目标")
        returned.update(
            str(value)
            for value in item.get("returned_document_ids") or []
        )
    compact = tuple(
        {
            key: value
            for key, value in item.items()
            if key
            in {
                "schema_version",
                "tool",
                "bundle_hash",
                "target_asof",
                "target_asof_exclusive",
                "resolved_as_of",
                "requested_argv",
                "query_hash",
                "result_hash",
                "corpus_version",
                "requested_as_of",
                "requested_lookback_days",
                "requested_keywords",
                "requested_match_mode",
                "requested_limit",
                "returned_document_ids",
                "returned_count",
                "allowed",
                "command_hash",
                "expected_command_hash",
            }
        }
        for item in (*guard, *local, *news)
    )
    return compact, tuple(sorted(returned))


def _timestamp(value: str) -> Any:
    try:
        import pandas as pd

        result = pd.Timestamp(value)
    except (TypeError, ValueError) as exc:
        raise QoderRuntimeError(f"工具 audit 时间非法: {value!r}") from exc
    if result.tzinfo is None:
        result = result.tz_localize("Asia/Shanghai")
    return result


def _last_json_object(stdout: Any) -> Mapping[str, Any]:
    lines = [line.strip() for line in str(stdout or "").splitlines() if line.strip()]
    for line in reversed(lines):
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(value, Mapping):
            return value
    raise QoderRuntimeError("stdout 不含 JSON envelope")


def _validate_envelope(
    envelope: Mapping[str, Any],
    *,
    allow_tools: bool = False,
) -> Mapping[str, Any]:
    if (
        envelope.get("type") != "result"
        or envelope.get("subtype") != "success"
        or envelope.get("is_error") is not False
    ):
        raw_result = envelope.get("result")
        summary = {
            "type": envelope.get("type"),
            "subtype": envelope.get("subtype"),
            "is_error": envelope.get("is_error"),
            "num_turns": envelope.get("num_turns"),
            "result_type": type(raw_result).__name__,
            "result_hash": _hash_text(str(raw_result or "")),
            "result_preview": str(raw_result or "")[:500],
            "permission_denial_count": len(
                envelope.get("permission_denials") or []
            ),
        }
        raise QoderRuntimeError(
            "Qoder envelope 不是 success result: "
            + _canonical_json(summary)
        )
    permission_denials = envelope.get("permission_denials")
    if permission_denials not in (None, []):
        raise QoderRuntimeError("Qoder 节点出现 permission denial")
    usage = envelope.get("usage")
    if isinstance(usage, Mapping):
        server_tools = usage.get("server_tool_use")
        if not allow_tools and isinstance(server_tools, Mapping) and any(
            int(value or 0) != 0 for value in server_tools.values()
        ):
            raise QoderRuntimeError("Qoder 节点违反 no-tools 合同")
    raw_result = envelope.get("result")
    if not isinstance(raw_result, str):
        raise QoderRuntimeError("Qoder envelope.result 必须是 JSON 字符串")
    candidate = raw_result.strip()
    if candidate.startswith("```") and candidate.endswith("```"):
        lines = candidate.splitlines()
        if len(lines) >= 3 and lines[0].strip().casefold() in {
            "```json",
            "```",
        }:
            candidate = "\n".join(lines[1:-1]).strip()
    else:
        fenced = re.findall(
            r"```(?:json)?\s*([\s\S]*?)\s*```",
            candidate,
            flags=re.IGNORECASE,
        )
        if len(fenced) == 1:
            candidate = fenced[0].strip()
    try:
        payload = json.loads(candidate)
    except json.JSONDecodeError as exc:
        raise QoderRuntimeError(
            "Qoder result 不是合法 JSON: "
            f"{raw_result[:500]!r}"
        ) from exc
    if not isinstance(payload, Mapping):
        raise QoderRuntimeError("Qoder result 顶层必须是 JSON object")
    return payload
