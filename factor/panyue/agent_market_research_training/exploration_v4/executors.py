"""v4 节点执行器适配层：把不同 CLI agent 抽象成同一个 activation 合同。

节点 runtime 只依赖本模块的 :class:`V4NodeExecutor` 协议，因此把 forward /
loss / backward 从 qodercli 换到 codex、claude 或后续任何 CLI agent，只需在
config 里改 ``models.node_runtime.executor``，不改 harness 代码。

每个适配器负责三件事，且只负责这三件事：
1. 用统一语义（模型、工具面、权限模式、系统提示、workspace）拼出命令行；
2. 从 stdout 里定位该 CLI 的成功 envelope；
3. 从 envelope 取出模型最终文本与 usage 计数。

工具面由 config 逐 role 声明，不在代码里写死：``tools: []`` 表示完全禁用，
``tools: [default]`` 表示放开该 CLI 的全部内置工具，其余为显式白名单。
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

ALL_TOOLS = "default"


class V4ExecutorError(RuntimeError):
    """CLI 执行器 envelope、版本或命令合同不闭合。"""


@dataclass(frozen=True)
class V4ExecutorRequest:
    """一次物理 activation 的执行器无关参数。"""

    executable: str
    model: str
    tools: tuple[str, ...]
    tools_enabled: bool
    permission_mode: str
    system_prompt: str
    workspace: str
    max_output_tokens: int
    max_model_request_retries: int
    reasoning_effort: str | None = None
    output_schema_path: str | None = None
    output_message_path: str | None = None


class V4NodeExecutor(Protocol):
    """CLI agent 适配器合同。"""

    name: str
    version_prefix: str
    command_contract: tuple[str, ...]

    def command(self, request: V4ExecutorRequest) -> list[str]: ...

    def version_command(self, executable: str) -> list[str]: ...

    def parse_version(self, stdout: str) -> str: ...

    def parse_envelope(self, stdout: str) -> dict[str, Any]: ...

    def parse_text(self, envelope: Mapping[str, Any]) -> str: ...

    def usage(self, envelope: Mapping[str, Any]) -> dict[str, int]: ...


def _last_json_object(stdout: Any, *, predicate) -> dict[str, Any] | None:
    for line in reversed([line.strip() for line in str(stdout or "").splitlines() if line.strip()]):
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict) and predicate(value):
            return value
    return None


def _non_negative_int(usage: Mapping[str, Any], name: str) -> int:
    raw = usage.get(name, 0)
    if isinstance(raw, bool):
        raise V4ExecutorError(f"usage.{name} 不能为 bool")
    try:
        value = int(raw)
    except (TypeError, ValueError) as exc:
        raise V4ExecutorError(f"usage.{name} 非整数") from exc
    if value < 0:
        raise V4ExecutorError(f"usage.{name} 不能为负数")
    return value


def extract_json_object(text: str) -> dict[str, Any]:
    """从模型最终文本取出唯一 JSON 对象，容忍单个 ``json`` 代码块包裹。"""

    candidate = str(text or "").strip()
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
        raise V4ExecutorError("模型最终消息不是合法 JSON") from exc
    if not isinstance(payload, dict):
        raise V4ExecutorError("模型最终消息顶层必须为对象")
    return payload


class _PrintJsonExecutor:
    """``-p`` 单轮 + ``--output-format json`` result envelope 的共同实现。"""

    name = "print_json"
    version_prefix = ""
    command_contract: tuple[str, ...] = ()
    tools_flag = "--tools"
    system_prompt_flag = "--system-prompt"
    workspace_flag = "-w"

    def version_command(self, executable: str) -> list[str]:
        return [executable, "--version"]

    def parse_version(self, stdout: str) -> str:
        value = str(stdout or "").strip().removeprefix(self.version_prefix).strip()
        match = re.search(r"\d+\.\d+\.\d+", value)
        if match is None:
            raise V4ExecutorError(f"{self.name} version 非法: {value!r}")
        return match.group(0)

    def parse_envelope(self, stdout: str) -> dict[str, Any]:
        envelope = _last_json_object(stdout, predicate=lambda value: value.get("type") == "result")
        if envelope is None:
            raise V4ExecutorError("stdout 不含 JSON result envelope")
        if envelope.get("subtype") != "success" or envelope.get("is_error") is not False:
            raise V4ExecutorError(f"envelope 不是 success result: subtype={envelope.get('subtype')!r}")
        if envelope.get("permission_denials") not in (None, []):
            raise V4ExecutorError("出现 permission denial")
        return envelope

    def parse_text(self, envelope: Mapping[str, Any]) -> str:
        raw = envelope.get("result")
        if not isinstance(raw, str):
            raise V4ExecutorError("envelope.result 必须为字符串")
        return raw

    def usage(self, envelope: Mapping[str, Any]) -> dict[str, int]:
        usage = envelope.get("usage")
        usage = usage if isinstance(usage, Mapping) else {}
        try:
            turns = max(1, int(envelope.get("num_turns", 1)))
        except (TypeError, ValueError) as exc:
            raise V4ExecutorError("envelope num_turns 非整数") from exc
        return {
            "physical_model_turns": turns,
            "input_tokens": (
                _non_negative_int(usage, "input_tokens") + _non_negative_int(usage, "cache_read_input_tokens")
            ),
            "output_tokens": _non_negative_int(usage, "output_tokens"),
        }

    @staticmethod
    def _tools_argument(request: V4ExecutorRequest) -> str:
        if not request.tools_enabled:
            return ""
        return ",".join(request.tools)


class V4QoderExecutor(_PrintJsonExecutor):
    """qodercli 1.1.x 非交互 JSON 模式。"""

    name = "qodercli"
    version_prefix = "qodercli "
    command_contract = (
        "print_non_interactive",
        "no_session_persistence",
        "no_setting_sources",
        "strict_mcp_config_empty",
        "explicit_tool_allowlist",
        "workspace_cwd_only",
        "json_result_envelope",
    )

    def command(self, request: V4ExecutorRequest) -> list[str]:
        command = [
            request.executable,
            "-p",
            "-m",
            request.model,
            "--no-session-persistence",
            "--permission-mode",
            request.permission_mode,
            self.tools_flag,
            self._tools_argument(request),
            "--setting-sources",
            "",
            "--strict-mcp-config",
            "-o",
            "json",
            "--max-output-tokens",
            str(int(request.max_output_tokens)),
            "--max-model-request-retries",
            str(int(request.max_model_request_retries)),
            self.system_prompt_flag,
            request.system_prompt,
            self.workspace_flag,
            request.workspace,
        ]
        if request.reasoning_effort:
            command.extend(["--reasoning-effort", request.reasoning_effort])
        return command


class V4ClaudeExecutor(_PrintJsonExecutor):
    """Claude Code CLI 非交互 JSON 模式。"""

    name = "claude"
    version_prefix = ""
    command_contract = (
        "print_non_interactive",
        "explicit_tool_allowlist",
        "workspace_cwd_only",
        "json_result_envelope",
    )
    tools_flag = "--allowedTools"
    system_prompt_flag = "--append-system-prompt"

    def command(self, request: V4ExecutorRequest) -> list[str]:
        command = [
            request.executable,
            "-p",
            "--model",
            request.model,
            "--output-format",
            "json",
            "--permission-mode",
            request.permission_mode,
            self.system_prompt_flag,
            request.system_prompt,
        ]
        if request.tools_enabled and ALL_TOOLS not in request.tools:
            command.extend([self.tools_flag, ",".join(request.tools)])
        if not request.tools_enabled:
            command.extend(["--disallowedTools", "Bash,Read,Write,Edit,Glob,Grep,WebFetch,WebSearch"])
        return command


class V4CodexExecutor:
    """codex exec 原生 output-schema 模式。"""

    name = "codex"
    version_prefix = "codex-cli "
    command_contract = (
        "exec",
        "ephemeral",
        "ignore_user_config",
        "ignore_rules",
        "native_output_schema",
        "jsonl_events",
    )

    def command(self, request: V4ExecutorRequest) -> list[str]:
        if not request.output_schema_path or not request.output_message_path:
            raise V4ExecutorError("codex 执行器需要 output_schema_path 与 output_message_path")
        command = [
            request.executable,
            "exec",
            "--ephemeral",
            "--ignore-user-config",
            "--ignore-rules",
            "--skip-git-repo-check",
            "--color",
            "never",
            "--model",
            request.model,
        ]
        if request.reasoning_effort:
            command.extend(["--config", f'model_reasoning_effort="{request.reasoning_effort}"'])
        command.extend(
            [
                "--dangerously-bypass-approvals-and-sandbox",
                "--cd",
                request.workspace,
                "--output-schema",
                request.output_schema_path,
                "--output-last-message",
                request.output_message_path,
                "--json",
                "-",
            ]
        )
        return command

    def version_command(self, executable: str) -> list[str]:
        return [executable, "--version"]

    def parse_version(self, stdout: str) -> str:
        value = str(stdout or "").strip()
        match = re.search(r"\d+\.\d+\.\d+", value)
        if match is None:
            raise V4ExecutorError(f"codex version 非法: {value!r}")
        return match.group(0)

    def parse_envelope(self, stdout: str) -> dict[str, Any]:
        events: list[dict[str, Any]] = []
        for line in str(stdout or "").splitlines():
            if not line.strip():
                continue
            try:
                value = json.loads(line)
            except json.JSONDecodeError as exc:
                raise V4ExecutorError("codex --json 输出含非法 JSONL") from exc
            if not isinstance(value, dict):
                raise V4ExecutorError("codex --json 事件必须为 object")
            events.append(value)
        completed = [event for event in events if str(event.get("type") or "") == "turn.completed"]
        if not completed:
            failure = ""
            for event in reversed(events):
                if str(event.get("type") or "") in {"error", "turn.failed"}:
                    error = event.get("error")
                    failure = str(
                        error.get("message") if isinstance(error, Mapping) else (error or event.get("message"))
                    )
                    break
            raise V4ExecutorError(f"codex 未产生 turn.completed: {failure[:400]}")
        return {"type": "result", "events": events, "completed_turns": len(completed)}

    def parse_text(self, envelope: Mapping[str, Any]) -> str:
        raise V4ExecutorError("codex 最终消息由 --output-last-message 文件承载，不从 stdout 取")

    def usage(self, envelope: Mapping[str, Any]) -> dict[str, int]:
        events = envelope.get("events")
        usage: Mapping[str, Any] = {}
        for event in events if isinstance(events, Sequence) else ():
            if isinstance(event, Mapping) and str(event.get("type") or "") == "turn.completed":
                candidate = event.get("usage")
                if isinstance(candidate, Mapping):
                    usage = candidate
        return {
            "physical_model_turns": max(1, int(envelope.get("completed_turns", 1))),
            "input_tokens": (
                _non_negative_int(usage, "input_tokens") + _non_negative_int(usage, "cached_input_tokens")
            ),
            "output_tokens": _non_negative_int(usage, "output_tokens"),
        }


_REGISTRY: dict[str, V4NodeExecutor] = {
    executor.name: executor  # type: ignore[misc]
    for executor in (V4QoderExecutor(), V4ClaudeExecutor(), V4CodexExecutor())
}


def available_executors() -> tuple[str, ...]:
    return tuple(sorted(_REGISTRY))


def resolve_executor(name: str) -> V4NodeExecutor:
    executor = _REGISTRY.get(str(name))
    if executor is None:
        raise V4ExecutorError(f"未注册的节点执行器: {name!r}；可选 {available_executors()}")
    return executor


__all__ = [
    "ALL_TOOLS",
    "V4ClaudeExecutor",
    "V4CodexExecutor",
    "V4ExecutorError",
    "V4ExecutorRequest",
    "V4NodeExecutor",
    "V4QoderExecutor",
    "available_executors",
    "extract_json_object",
    "resolve_executor",
]
