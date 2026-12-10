"""v4 无工具 Qoder JSON runtime，支持 request-hash resume。"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import tempfile
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .config import V4ConfigBound, V4ProjectConfig


class V4QoderRuntimeError(RuntimeError):
    """Qoder 进程、envelope 或输出 schema 违反冻结合同。"""


PayloadValidator = Callable[
    [V4ProjectConfig, Mapping[str, Any]], Mapping[str, Any]
]
RunCommand = Callable[..., subprocess.CompletedProcess[str]]


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _hash_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _atomic_json(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(
        json.dumps(value, ensure_ascii=False, sort_keys=True).encode("utf-8")
    )
    os.replace(tmp, path)


def _utc_now() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def _is_provider_failure(record: Mapping[str, Any]) -> bool:
    if record.get("status") in {"provider_error", "process_exit", "timeout"}:
        return True
    return (
        record.get("status") == "contract_error"
        and record.get("error_class") == "V4QoderRuntimeError"
        and str(record.get("validation_error") or "").startswith(
            ("Qoder envelope 不是 success result", "stdout 不含 JSON envelope")
        )
    )


def _attempt_failure_counts(
    attempts: Sequence[Mapping[str, Any]],
) -> tuple[int, int]:
    provider_failures = sum(_is_provider_failure(record) for record in attempts)
    contract_failures = sum(
        record.get("status") == "contract_error"
        and not _is_provider_failure(record)
        for record in attempts
    )
    return contract_failures, provider_failures


def _normalize_recovered_attempt_diagnostics(
    ledger: Mapping[str, Any],
) -> bool:
    """把恢复前错误迁入 original_*，避免 success 记录残留当前错误态。"""

    attempts = ledger.get("attempts")
    if not isinstance(attempts, list):
        return False
    changed = False
    for record in attempts:
        if (
            not isinstance(record, dict)
            or record.get("status") != "success"
            or record.get("recovered_by_deterministic_canonicalization") is not True
        ):
            continue
        for field in (
            "error_class",
            "validation_error",
            "payload_top_level_keys",
        ):
            if field not in record:
                continue
            record.setdefault(f"original_{field}", record[field])
            record.pop(field)
            changed = True
    return changed


@dataclass(frozen=True)
class V4QoderInvocation:
    payload: Mapping[str, Any]
    model: str
    cli_version: str
    request_hash: str
    system_prompt_hash: str
    response_hash: str
    envelope_hash: str
    attempt_count: int
    wall_time_ms: int
    cache_hit: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class V4QoderRuntime(V4ConfigBound):
    """年度 Topic 聚合专用 runtime；显式禁用全部工具和 session。"""

    def __init__(
        self,
        cfg: V4ProjectConfig,
        *,
        executable: str = "qodercli",
        run_command: RunCommand = subprocess.run,
    ) -> None:
        super().__init__(cfg)
        self._executable = executable
        self._run_command = run_command
        self._cli_version_cache: str | None = None

    def invoke(
        self,
        cfg: V4ProjectConfig,
        request: Mapping[str, Any],
        *,
        system_prompt: str,
        expected_schema: str,
        ledger_path: str | Path,
        payload_validator: PayloadValidator,
    ) -> V4QoderInvocation:
        self.require_config(cfg)
        runtime_cfg = cfg.get(cfg, "models.topic_aggregation")
        if str(runtime_cfg["executor"]) != "qodercli":
            raise V4QoderRuntimeError("Topic 聚合 executor 必须为 qodercli")
        if runtime_cfg["tools_enabled"] is not False:
            raise V4QoderRuntimeError("Topic 聚合必须禁用全部工具")
        if runtime_cfg["session_persistence"] is not False:
            raise V4QoderRuntimeError("Topic 聚合必须关闭 session persistence")
        if not system_prompt.strip() or not expected_schema.strip():
            raise V4QoderRuntimeError("system_prompt/expected_schema 不得为空")
        if any(str(key).startswith("_") for key in request):
            raise V4QoderRuntimeError("公开 request 不得含私有下划线键")

        cli_version = self.cli_version(cfg)
        expected_cli = str(runtime_cfg["expected_cli_version"])
        if cli_version != expected_cli:
            raise V4QoderRuntimeError(
                "qodercli version 漂移: "
                f"expected={expected_cli}, actual={cli_version}"
            )
        model = str(runtime_cfg["model"])
        request_core = {
            "schema_version": "v4_qoder_request.v1",
            "config_hash": cfg.config_hash,
            "model": model,
            "expected_schema": expected_schema,
            "request": dict(request),
        }
        request_hash = _hash_text(_canonical_json(request_core))
        prompt_hash = _hash_text(system_prompt)
        identity = {
            "schema_version": "v4_qoder_attempt_ledger.v1",
            "config_hash": cfg.config_hash,
            "request_hash": request_hash,
            "system_prompt_hash": prompt_hash,
            "model": model,
            "cli_version": cli_version,
            "expected_schema": expected_schema,
        }
        path = Path(ledger_path)
        ledger = self._load_or_initialize_ledger(cfg, path, identity)
        if _normalize_recovered_attempt_diagnostics(ledger):
            _atomic_json(path, ledger)
        cached = ledger.get("successful_invocation")
        if isinstance(cached, Mapping):
            payload = cached.get("payload")
            if not isinstance(payload, Mapping):
                raise V4QoderRuntimeError("cached invocation 缺 payload")
            validated = dict(payload_validator(cfg, payload))
            response_hash = _hash_text(_canonical_json(validated))
            if response_hash != cached.get("response_hash"):
                raise V4QoderRuntimeError("cached response 经 validator 后漂移")
            return V4QoderInvocation(
                payload=validated,
                model=model,
                cli_version=cli_version,
                request_hash=request_hash,
                system_prompt_hash=prompt_hash,
                response_hash=response_hash,
                envelope_hash=str(cached.get("envelope_hash") or ""),
                attempt_count=max(
                    int(cached.get("attempt_count") or 0),
                    len(ledger["attempts"]),
                ),
                wall_time_ms=int(cached.get("wall_time_ms") or 0),
                cache_hit=True,
            )

        for record in reversed(ledger["attempts"]):
            raw_payload = record.get("raw_payload")
            if not isinstance(raw_payload, Mapping):
                continue
            try:
                validated = dict(payload_validator(cfg, raw_payload))
                if validated.get("schema_version") != expected_schema:
                    continue
            except Exception:
                continue
            response_hash = _hash_text(_canonical_json(validated))
            invocation = V4QoderInvocation(
                payload=validated,
                model=model,
                cli_version=cli_version,
                request_hash=request_hash,
                system_prompt_hash=prompt_hash,
                response_hash=response_hash,
                envelope_hash=str(record.get("stdout_hash") or ""),
                attempt_count=len(ledger["attempts"]),
                wall_time_ms=int(record.get("wall_time_ms") or 0),
                cache_hit=True,
            )
            record.update(
                {
                    "original_status": record.get("status"),
                    "status": "success",
                    "recovered_by_deterministic_canonicalization": True,
                    "response_hash": response_hash,
                    "envelope_hash": invocation.envelope_hash,
                }
            )
            _normalize_recovered_attempt_diagnostics(ledger)
            ledger["successful_invocation"] = invocation.to_dict()
            _atomic_json(path, ledger)
            return invocation

        max_contract_attempts = int(runtime_cfg["max_attempts"])
        max_provider_attempts = int(runtime_cfg["max_model_request_retries"])
        base_activation = (
            "以下是年度 Topic 聚合器的唯一输入 JSON。"
            f"最终只输出符合 {expected_schema} 的 JSON 对象，不加 Markdown。\n"
            + _canonical_json(request)
        )
        started_all = time.monotonic()
        while True:
            contract_failures, provider_failures = _attempt_failure_counts(
                ledger["attempts"]
            )
            if contract_failures >= max_contract_attempts:
                raise V4QoderRuntimeError(
                    "Qoder request 已耗尽 contract attempts: "
                    f"{contract_failures}/{max_contract_attempts}"
                )
            if provider_failures >= max_provider_attempts:
                raise V4QoderRuntimeError(
                    "Qoder request 已耗尽 provider attempts: "
                    f"{provider_failures}/{max_provider_attempts}"
                )
            attempt = len(ledger["attempts"]) + 1
            activation = base_activation
            if ledger["attempts"]:
                previous = ledger["attempts"][-1]
                activation += (
                    "\n上一全新会话输出未通过确定性合同。只修复合同，不改变输入文档。"
                    "错误类型："
                    + str(previous.get("error_class") or "contract_error")
                    + "；错误："
                    + str(previous.get("validation_error") or "输出完整 JSON")[:1200]
                )
            record: dict[str, Any] = {
                "attempt": attempt,
                "status": "started",
                "started_at": _utc_now(),
                "activation_hash": _hash_text(activation),
            }
            ledger["attempts"].append(record)
            _atomic_json(path, ledger)
            attempt_started = time.monotonic()
            try:
                with tempfile.TemporaryDirectory(prefix="aqh_v4_topic_") as tmpdir:
                    command = self.command(
                        cfg,
                        system_prompt=system_prompt,
                        workspace=Path(tmpdir),
                    )
                    try:
                        completed = self._run_command(
                            command,
                            input=activation,
                            text=True,
                            capture_output=True,
                            check=False,
                            timeout=int(runtime_cfg["timeout_seconds"]),
                        )
                    except subprocess.TimeoutExpired:
                        record.update(
                            {
                                "status": "timeout",
                                "error_class": "timeout",
                                "wall_time_ms": int(
                                    (time.monotonic() - attempt_started) * 1000
                                ),
                            }
                        )
                        _atomic_json(path, ledger)
                        continue
                if completed.returncode != 0:
                    record.update(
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
                    _atomic_json(path, ledger)
                    continue
                try:
                    envelope = self.parse_envelope(cfg, completed.stdout)
                except Exception as exc:
                    record.update(
                        {
                            "status": "provider_error",
                            "error_class": type(exc).__name__,
                            "validation_error": str(exc)[:2000],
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
                    _atomic_json(path, ledger)
                    continue
                raw_payload: dict[str, Any] | None = None
                try:
                    raw_payload = self.parse_payload(cfg, envelope)
                    validated = dict(payload_validator(cfg, raw_payload))
                    if validated.get("schema_version") != expected_schema:
                        raise V4QoderRuntimeError(
                            "payload schema_version 与 expected_schema 不一致"
                        )
                except Exception as exc:
                    diagnostic: dict[str, Any] = {}
                    if raw_payload is not None:
                        diagnostic = {
                            "payload_top_level_keys": sorted(
                                map(str, raw_payload.keys())
                            ),
                            "raw_payload": raw_payload,
                        }
                    record.update(
                        {
                            "status": "contract_error",
                            "error_class": type(exc).__name__,
                            "validation_error": str(exc)[:2000],
                            "stdout_hash": _hash_text(str(completed.stdout or "")),
                            "stderr_hash": _hash_text(str(completed.stderr or "")),
                            "wall_time_ms": int(
                                (time.monotonic() - attempt_started) * 1000
                            ),
                            **diagnostic,
                        }
                    )
                    _atomic_json(path, ledger)
                    continue
                wall_time_ms = int((time.monotonic() - started_all) * 1000)
                invocation = V4QoderInvocation(
                    payload=validated,
                    model=model,
                    cli_version=cli_version,
                    request_hash=request_hash,
                    system_prompt_hash=prompt_hash,
                    response_hash=_hash_text(_canonical_json(validated)),
                    envelope_hash=_hash_text(_canonical_json(envelope)),
                    attempt_count=attempt,
                    wall_time_ms=wall_time_ms,
                    cache_hit=False,
                )
                record.update(
                    {
                        "status": "success",
                        "response_hash": invocation.response_hash,
                        "envelope_hash": invocation.envelope_hash,
                        "wall_time_ms": int(
                            (time.monotonic() - attempt_started) * 1000
                        ),
                    }
                )
                ledger["successful_invocation"] = invocation.to_dict()
                _atomic_json(path, ledger)
                return invocation
            except KeyboardInterrupt:
                record.update(
                    {
                        "status": "interrupted",
                        "error_class": "KeyboardInterrupt",
                        "wall_time_ms": int(
                            (time.monotonic() - attempt_started) * 1000
                        ),
                    }
                )
                _atomic_json(path, ledger)
                raise

    def cli_version(self, cfg: V4ProjectConfig) -> str:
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
            raise V4QoderRuntimeError("qodercli --version 失败")
        value = str(completed.stdout or "").strip().removeprefix("qodercli ")
        if not re.fullmatch(r"\d+\.\d+\.\d+", value):
            raise V4QoderRuntimeError(f"qodercli version 非法: {value!r}")
        self._cli_version_cache = value
        return value

    def command(
        self,
        cfg: V4ProjectConfig,
        *,
        system_prompt: str,
        workspace: Path,
    ) -> list[str]:
        self.require_config(cfg)
        runtime_cfg = cfg.get(cfg, "models.topic_aggregation")
        return [
            self._executable,
            "-p",
            "-m",
            str(runtime_cfg["model"]),
            "--no-session-persistence",
            "--permission-mode",
            str(runtime_cfg["permission_mode"]),
            "--tools",
            "",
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

    def parse_envelope(
        self,
        cfg: V4ProjectConfig,
        stdout: Any,
    ) -> dict[str, Any]:
        self.require_config(cfg)
        lines = [line.strip() for line in str(stdout or "").splitlines() if line.strip()]
        for line in reversed(lines):
            try:
                value = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(value, dict):
                continue
            if (
                value.get("type") != "result"
                or value.get("subtype") != "success"
                or value.get("is_error") is not False
            ):
                raise V4QoderRuntimeError("Qoder envelope 不是 success result")
            if value.get("permission_denials") not in (None, []):
                raise V4QoderRuntimeError("Qoder 出现 permission denial")
            return value
        raise V4QoderRuntimeError("stdout 不含 JSON envelope")

    def parse_payload(
        self,
        cfg: V4ProjectConfig,
        envelope: Mapping[str, Any],
    ) -> dict[str, Any]:
        self.require_config(cfg)
        raw = envelope.get("result")
        if not isinstance(raw, str):
            raise V4QoderRuntimeError("envelope.result 必须为字符串")
        candidate = raw.strip()
        fenced = re.fullmatch(r"```(?:json)?\s*([\s\S]*?)\s*```", candidate, re.I)
        if fenced:
            candidate = fenced.group(1).strip()
        else:
            embedded = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", candidate, re.I)
            if embedded and candidate.count("```") == 2:
                candidate = embedded.group(1).strip()
        try:
            payload = json.loads(candidate)
        except json.JSONDecodeError as exc:
            raise V4QoderRuntimeError("Qoder result 不是合法 JSON") from exc
        if not isinstance(payload, dict):
            raise V4QoderRuntimeError("Qoder result 顶层必须为对象")
        return payload

    def _load_or_initialize_ledger(
        self,
        cfg: V4ProjectConfig,
        path: Path,
        identity: Mapping[str, Any],
    ) -> dict[str, Any]:
        self.require_config(cfg)
        if not path.is_file():
            ledger = {**dict(identity), "attempts": []}
            _atomic_json(path, ledger)
            return ledger
        try:
            ledger = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise V4QoderRuntimeError(f"Qoder ledger 非法: {path}") from exc
        if not isinstance(ledger, dict):
            raise V4QoderRuntimeError("Qoder ledger 顶层必须为对象")
        for key, expected in identity.items():
            if ledger.get(key) != expected:
                raise V4QoderRuntimeError(f"Qoder ledger 身份漂移: {key}")
        attempts = ledger.get("attempts")
        if not isinstance(attempts, list):
            raise V4QoderRuntimeError("Qoder ledger attempts 非法")
        recovered_interruption = False
        for attempt in attempts:
            if attempt.get("status") == "started":
                attempt.update(
                    {
                        "status": "interrupted",
                        "error_class": "stale_started_attempt",
                        "recovered_at": _utc_now(),
                    }
                )
                recovered_interruption = True
        if recovered_interruption:
            _atomic_json(path, ledger)
        if [item.get("attempt") for item in attempts] != list(
            range(1, len(attempts) + 1)
        ):
            raise V4QoderRuntimeError("Qoder ledger attempt 序号不连续")
        successes = [item for item in attempts if item.get("status") == "success"]
        if len(successes) > 1:
            raise V4QoderRuntimeError("Qoder ledger 出现多个 success")
        if bool(successes) != isinstance(ledger.get("successful_invocation"), Mapping):
            raise V4QoderRuntimeError("Qoder ledger success 状态不闭合")
        return ledger


__all__ = [
    "V4QoderInvocation",
    "V4QoderRuntime",
    "V4QoderRuntimeError",
]
