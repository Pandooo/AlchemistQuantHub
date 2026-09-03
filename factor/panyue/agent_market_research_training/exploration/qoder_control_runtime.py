"""隔离、无会话的 qodercli 控制面 JSON 调用边界（SPEC v4.3.0 决策 7）。"""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import tempfile
import time
from typing import Any, Callable, Mapping

import jsonschema

from .config import ConfigBound, ProjectConfig
from .qoder_runtime import (
    QoderRuntimeError,
    _last_json_object,
    _validate_envelope,
)


class QoderControlRuntimeError(RuntimeError):
    """qodercli 控制面调用失败或输出不符合 JSON 合同。"""


RunCommand = Callable[..., subprocess.CompletedProcess[str]]


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _hash_text(value: str) -> str:
    return sha256(value.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class QoderControlInvocation:
    payload: Mapping[str, Any]
    model: str
    reasoning_effort: str
    cli_version: str
    prompt_hash: str
    request_hash: str
    response_hash: str
    wall_time_ms: int
    command_contract: tuple[str, ...]


class QoderControlJsonRuntime(ConfigBound):
    """只允许给冻结控制模型发出 envelope + Schema 内嵌提示、无工具调用。"""

    def __init__(
        self,
        cfg: ProjectConfig,
        *,
        run_command: RunCommand = subprocess.run,
        executable: str = "qodercli",
        allowed_roles: tuple[str, ...] = (
            "data_cleaner_labeler",
            "target_extractor",
        ),
    ) -> None:
        super().__init__(cfg)
        self._run_command = run_command
        self._executable = executable
        if not allowed_roles:
            raise QoderControlRuntimeError("allowed_roles 不得为空")
        self._allowed_roles = allowed_roles

    def invoke(
        self,
        cfg: ProjectConfig,
        request: Mapping[str, Any],
        *,
        system_prompt_path: str | Path,
        output_schema_path: str | Path,
    ) -> QoderControlInvocation:
        self.require_config(cfg)
        runtime = request.get("runtime")
        if not isinstance(runtime, Mapping):
            raise QoderControlRuntimeError("request.runtime 必须存在")
        if str(runtime.get("executor") or "") != "qodercli":
            raise QoderControlRuntimeError("request.runtime.executor 必须是 qodercli")
        model = str(runtime.get("model") or "")
        effort = str(runtime.get("reasoning_effort") or "")
        allowed = {
            (
                str(cfg.get(f"models.control.{role}.model")),
                str(cfg.get(f"models.control.{role}.reasoning_effort")),
            )
            for role in self._allowed_roles
        }
        if (model, effort) not in allowed:
            raise QoderControlRuntimeError(
                "qodercli control model/effort 不在当前 runtime 的允许角色内: "
                f"allowed_roles={self._allowed_roles!r}"
            )
        if runtime.get("config_hash") != cfg.config_hash:
            raise QoderControlRuntimeError("request config_hash 与当前 run 不一致")

        prompt_path = Path(system_prompt_path).resolve()
        schema_path = Path(output_schema_path).resolve()
        if not prompt_path.is_file() or not schema_path.is_file():
            raise QoderControlRuntimeError("system prompt 或 output schema 不存在")
        system_prompt = prompt_path.read_text(encoding="utf-8").rstrip()
        try:
            output_schema = json.loads(schema_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise QoderControlRuntimeError("output schema 不是合法 JSON") from exc
        if not isinstance(output_schema, Mapping):
            raise QoderControlRuntimeError("output schema 顶层必须是 JSON object")

        canonical_request = _canonical_json(request)
        user_prompt = (
            "以下是本次冻结输入 JSON：\n"
            + canonical_request
            + "\n\n你的输出必须是且仅是一个 JSON object，严格符合以下 JSON Schema，"
            + "不得输出任何解释、前言、后缀或 Markdown 围栏：\n"
            + _canonical_json(output_schema)
            + "\n"
        )
        request_hash = _hash_text(canonical_request)
        system_prompt_hash = _hash_text(system_prompt)
        prompt_hash = _hash_text(system_prompt + "\n\n" + user_prompt)

        timeout_seconds = int(cfg.get("models.control.runtime.timeout_seconds"))
        max_attempts = int(cfg.get("models.control.runtime.max_attempts"))
        max_output_tokens = int(cfg.get("models.control.runtime.max_output_tokens"))
        max_model_request_retries = int(
            cfg.get("models.control.runtime.max_model_request_retries")
        )
        if timeout_seconds <= 0 or max_attempts <= 0:
            raise QoderControlRuntimeError(
                "控制模型 timeout/max_attempts 必须为正整数"
            )

        cli_version = self._cli_version()
        expected_cli = str(cfg.get("models.control.runtime.expected_cli_version"))
        if cli_version != expected_cli:
            raise QoderControlRuntimeError(
                "qodercli CLI version 漂移: "
                f"expected={expected_cli}, actual={cli_version}"
            )

        started_all = time.monotonic()
        payload: Mapping[str, Any] | None = None
        raw_response = ""
        errors: list[str] = []
        with tempfile.TemporaryDirectory(prefix="aqh_qoder_control_") as tmp:
            workspace = Path(tmp)
            command = [
                self._executable,
                "-p",
                "-m",
                model,
                "--no-session-persistence",
                "--permission-mode",
                "dont_ask",
                "--tools",
                "",
                "--setting-sources",
                "",
                "-o",
                "json",
                "--max-output-tokens",
                str(max_output_tokens),
                "--max-model-request-retries",
                str(max_model_request_retries),
                "--system-prompt",
                system_prompt,
                "-w",
                str(workspace),
            ]
            for attempt in range(1, max_attempts + 1):
                try:
                    completed = self._run_command(
                        command,
                        input=user_prompt,
                        text=True,
                        capture_output=True,
                        check=False,
                        timeout=timeout_seconds,
                    )
                except subprocess.TimeoutExpired:
                    errors.append(f"attempt={attempt}: timeout>{timeout_seconds}s")
                    continue
                if completed.returncode != 0:
                    stderr = str(completed.stderr or "")[-4000:]
                    errors.append(
                        f"attempt={attempt}: exit={completed.returncode}: {stderr}"
                    )
                    continue
                try:
                    envelope = _last_json_object(str(completed.stdout or ""))
                    decoded = _validate_envelope(envelope, allow_tools=False)
                except QoderRuntimeError as exc:
                    errors.append(f"attempt={attempt}: envelope 校验失败: {exc}")
                    continue
                raw_response = _canonical_json(decoded)
                try:
                    jsonschema.validate(
                        instance=dict(decoded),
                        schema=output_schema,
                    )
                except jsonschema.ValidationError as exc:
                    errors.append(
                        "attempt={}: payload 不符合 output schema: {}".format(
                            attempt,
                            str(exc.message)[:512],
                        )
                    )
                    continue
                payload = decoded
                break

        wall_time_ms = int((time.monotonic() - started_all) * 1000)
        if payload is None:
            raise QoderControlRuntimeError(
                "qodercli control 调用在冻结重试预算内失败: "
                + " | ".join(errors)
            )
        public_contract = tuple(
            (
                f"sha256:{system_prompt_hash}"
                if arg == system_prompt
                else arg
            )
            for arg in command
            if arg != str(workspace)
        )
        return QoderControlInvocation(
            payload=payload,
            model=model,
            reasoning_effort=effort,
            cli_version=cli_version,
            prompt_hash=prompt_hash,
            request_hash=request_hash,
            response_hash=_hash_text(raw_response),
            wall_time_ms=wall_time_ms,
            command_contract=public_contract,
        )

    def _cli_version(self) -> str:
        completed = self._run_command(
            [self._executable, "--version"],
            text=True,
            capture_output=True,
            check=False,
        )
        if completed.returncode != 0:
            raise QoderControlRuntimeError("无法读取 qodercli version")
        raw = str(completed.stdout or "").strip()
        if not raw:
            raise QoderControlRuntimeError("qodercli version 为空")
        return raw.removeprefix("qodercli ").strip()
