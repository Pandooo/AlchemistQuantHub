"""v4 正式节点 runtime：执行器无关地驱动 forward / loss / backward。

与只做 Topic 聚合的 :mod:`qoder_runtime` 不同，本 runtime 承载 8 Workflow /
4 Beta / 4 Alpha / Target / 6 Evaluator / 16 Optimizer 的物理 activation：每次调用
建独立 workspace，只物化该节点被授权的信息，需要取数的角色另挂 PIT 只读
TensorTool。输出必须逐字满足冻结的 JSON Schema，合同失败与 provider 失败分别计数
重试，全部尝试留审计。

具体 CLI agent（qodercli / claude / codex / 后续任何执行器）由
:mod:`executors` 适配，config 的 ``models.node_runtime.executor`` 决定用哪个；
每个 role 的工具面由 config 的 ``models.<role>.tools`` 显式声明，代码不写死。
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict
from pathlib import Path
from typing import Any

from quant_core.runtime import resolve_cache_dir

from .codex_schema import V4NativeSchemaCompiler
from .config import V4ConfigBound, V4ProjectConfig
from .contracts import V4Invocation, V4InvocationCoverage, V4SkillBundle
from .executors import (
    ALL_TOOLS,
    V4ExecutorError,
    V4ExecutorRequest,
    extract_json_object,
    resolve_executor,
)
from .runtime import (
    V4RuntimeError,
    invocation_coverage_from_events,
    invocation_logical_session_id,
    invocation_topic_shards,
)
from .tensor import V4TensorTool

RunCommand = Callable[..., subprocess.CompletedProcess[str]]

NODE_ROLES = (
    "workflow",
    "beta",
    "alpha",
    "target_pass",
    "evaluator",
    "optimizer",
)
SANDBOX_TEMPLATE = "v4_node_sandbox.v1.sbpl"
SANDBOX_EXEC = "/usr/bin/sandbox-exec"


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _hash_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _hash_json(value: Any) -> str:
    return _hash_text(_canonical_json(value))


def _atomic_bytes(path: Path, value: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(
        prefix=f".{path.name}.",
        suffix=".tmp",
        dir=path.parent,
    )
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(value)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    except Exception:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise


def _atomic_json(path: Path, value: Mapping[str, Any]) -> None:
    _atomic_bytes(
        path,
        (json.dumps(dict(value), ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8"),
    )


def _atomic_jsonl(path: Path, values: Sequence[Mapping[str, Any]]) -> None:
    _atomic_bytes(path, "".join(_canonical_json(value) + "\n" for value in values).encode())


class V4NodeRuntime(V4ConfigBound):
    """每次 activation 一个隔离 workspace；成功响应由外层 ledger 去重计费。"""

    def __init__(
        self,
        cfg: V4ProjectConfig,
        *,
        run_command: RunCommand = subprocess.run,
        executable: str | None = None,
        root: str | Path | None = None,
        client_home: str | Path | None = None,
    ) -> None:
        super().__init__(cfg)
        self._run_command = run_command
        self._executor = resolve_executor(str(cfg.get(cfg, "models.node_runtime.executor")))
        self._executable = str(executable or cfg.get(cfg, "models.node_runtime.executable"))
        if root is None:
            namespace = str(cfg.get(cfg, "project.cache_namespace"))
            base = resolve_cache_dir("panyue", "agent", namespace)
            self._root = base / "runs" / cfg.config_hash / "node_runtime"
        else:
            self._root = Path(root).expanduser().resolve()
        self._schemas = V4NativeSchemaCompiler(cfg)
        self._client_home = (
            Path(client_home).expanduser().resolve()
            if client_home is not None
            else Path(str(cfg.get(cfg, "models.node_runtime.client_home"))).expanduser().resolve()
        )
        self._snapshots: dict[str, dict[str, Any]] = {}
        self._lock = threading.Lock()
        self._cli_version_cache: str | None = None

    @property
    def root(self) -> Path:
        return self._root

    # ------------------------------------------------------------------
    # 协议身份
    # ------------------------------------------------------------------
    @property
    def executor_name(self) -> str:
        return str(self._executor.name)

    def cli_version(self, cfg: V4ProjectConfig) -> str:
        self.require_config(cfg)
        if self._cli_version_cache is not None:
            return self._cli_version_cache
        completed = self._run_command(
            self._executor.version_command(self._executable),
            text=True,
            capture_output=True,
            check=False,
            timeout=30,
        )
        if completed.returncode != 0:
            raise V4RuntimeError(f"{self.executor_name} --version 失败")
        try:
            value = self._executor.parse_version(str(completed.stdout or ""))
        except V4ExecutorError as exc:
            raise V4RuntimeError(str(exc)) from exc
        expected = str(cfg.get(cfg, "models.node_runtime.expected_cli_version"))
        if value != expected:
            raise V4RuntimeError(f"{self.executor_name} version 漂移: expected={expected}, actual={value}")
        self._cli_version_cache = value
        return value

    def sandbox_mode(self, cfg: V4ProjectConfig) -> str:
        """config 冻结的沙箱策略字符串（跨平台稳定，进 protocol identity）。"""

        self.require_config(cfg)
        return str(cfg.get(cfg, "models.node_runtime.sandbox_mode"))

    def sandbox_active(self, cfg: V4ProjectConfig) -> bool:
        """当前平台是否真正启用了外层 Seatbelt。"""

        self.require_config(cfg)
        if self.sandbox_mode(cfg) == "workspace_only":
            return False
        return platform.system() == "Darwin" and Path(SANDBOX_EXEC).is_file()

    def protocol_hash(self, cfg: V4ProjectConfig) -> str:
        self.require_config(cfg)
        tool_source = Path(__file__).with_name("tensor_tool_cli.py").read_text(encoding="utf-8")
        runtime_source = Path(__file__).read_text(encoding="utf-8")
        models = {role: dict(cfg.get(cfg, f"models.{role}")) for role in NODE_ROLES}
        return _hash_json(
            {
                "schema_version": "v4_node_runtime_protocol.v1",
                "executor": self.executor_name,
                "cli_version": self.cli_version(cfg),
                "models": models,
                "node_runtime": dict(cfg.get(cfg, "models.node_runtime")),
                "native_schema_protocol_hash": self._schemas.protocol_hash(cfg),
                "tensor_tool_source_hash": _hash_text(tool_source),
                "runtime_source_hash": _hash_text(runtime_source),
                "sandbox_template_hash": _hash_text(self._sandbox_template(cfg)),
                "sandbox_mode": self.sandbox_mode(cfg),
                "command_contract": self._command_contract(cfg),
                "activation_contract": "v4_skill_bundle_activation.v1",
            }
        )

    def _command_contract(self, cfg: V4ProjectConfig) -> list[str]:
        self.require_config(cfg)
        return [
            *self._executor.command_contract,
            "local_schema_validation_with_retry",
            self.sandbox_mode(cfg),
        ]

    def register_tensor_tool(
        self,
        cfg: V4ProjectConfig,
        tensor_tool: V4TensorTool,
    ) -> str:
        self.require_config(cfg)
        snapshot = tensor_tool.workspace_snapshot(cfg)
        tensor_hash = str(snapshot["tensor_hash"])
        with self._lock:
            previous = self._snapshots.get(tensor_hash)
            if previous is not None and previous != snapshot:
                raise V4RuntimeError("相同 tensor_hash 对应不同 workspace snapshot")
            self._snapshots[tensor_hash] = snapshot
        return str(snapshot["snapshot_hash"])

    # ------------------------------------------------------------------
    # 物理 activation
    # ------------------------------------------------------------------
    def invoke(
        self,
        cfg: V4ProjectConfig,
        request: Mapping[str, Any],
        *,
        call_id: str,
        node_id: str,
        model_role: str,
        bundle: V4SkillBundle | None,
    ) -> V4Invocation:
        self.require_config(cfg)
        request_payload = dict(request)
        request_schema = str(request_payload.get("schema_version") or "")
        output_schema = self._schemas.compile(cfg, request_schema)
        model_cfg = self._model_config(cfg, model_role)
        runtime_cfg = cfg.get(cfg, "models.node_runtime")
        identity = {
            "schema_version": "v4_qoder_physical_activation.v1",
            "config_hash": cfg.config_hash,
            "call_id": call_id,
            "node_id": node_id,
            "model_role": model_role,
            "model": str(model_cfg["model"]),
            "tools": list(self.role_tools(cfg, model_role)),
            "bundle_hash": bundle.bundle_hash if bundle else None,
            "request_hash": _hash_json(request_payload),
            "runtime_protocol_hash": self.protocol_hash(cfg),
        }
        activation_hash = _hash_json(identity)
        activation_root = self._activation_root(cfg, activation_hash)

        max_contract_attempts = int(runtime_cfg["max_attempts"])
        max_provider_attempts = int(runtime_cfg["max_model_request_retries"])
        contract_failures = 0
        provider_failures = 0
        last_error = ""
        while True:
            if contract_failures >= max_contract_attempts:
                raise V4RuntimeError(f"Qoder activation 耗尽 contract attempts: {call_id}; last={last_error[:400]}")
            if provider_failures >= max_provider_attempts:
                raise V4RuntimeError(f"Qoder activation 耗尽 provider attempts: {call_id}; last={last_error[:400]}")
            attempt_root, attempt_number = self._next_attempt_root(cfg, activation_root)
            self._materialize(
                cfg,
                attempt_root,
                request=request_payload,
                output_schema=output_schema,
                bundle=bundle,
                model_role=model_role,
            )
            prompt = self._activation(
                cfg,
                request=request_payload,
                output_schema=output_schema,
                request_schema=request_schema,
                node_id=node_id,
                model_role=model_role,
                bundle=bundle,
                previous_error=last_error,
            )
            command = self.command(
                cfg,
                workspace=attempt_root,
                model_role=model_role,
                system_prompt=self._system_prompt(cfg, model_role=model_role),
            )
            started = time.monotonic()
            try:
                completed = self._run_command(
                    command,
                    cwd=attempt_root,
                    input=prompt,
                    text=True,
                    capture_output=True,
                    check=False,
                    timeout=int(runtime_cfg["timeout_seconds"]),
                    env=self._environment(cfg, attempt_root),
                )
            except subprocess.TimeoutExpired:
                provider_failures += 1
                last_error = "timeout"
                self._write_audit(
                    cfg,
                    attempt_root,
                    identity=identity,
                    command=command,
                    envelope=None,
                    status="timeout",
                    error=last_error,
                    wall_time_ms=int((time.monotonic() - started) * 1000),
                    returncode=None,
                    payload=None,
                    request=request_payload,
                    attempt_number=attempt_number,
                )
                continue
            wall_time_ms = int((time.monotonic() - started) * 1000)
            if completed.returncode != 0:
                provider_failures += 1
                last_error = f"exit_{completed.returncode}: {str(completed.stderr or '')[:400]}"
                self._write_audit(
                    cfg,
                    attempt_root,
                    identity=identity,
                    command=command,
                    envelope=None,
                    status="process_exit",
                    error=last_error,
                    wall_time_ms=wall_time_ms,
                    returncode=completed.returncode,
                    payload=None,
                    request=request_payload,
                    attempt_number=attempt_number,
                )
                continue
            try:
                envelope = self.parse_envelope(cfg, completed.stdout)
            except V4RuntimeError as exc:
                provider_failures += 1
                last_error = str(exc)
                self._write_audit(
                    cfg,
                    attempt_root,
                    identity=identity,
                    command=command,
                    envelope=None,
                    status="provider_error",
                    error=last_error,
                    wall_time_ms=wall_time_ms,
                    returncode=completed.returncode,
                    payload=None,
                    request=request_payload,
                    attempt_number=attempt_number,
                )
                continue
            try:
                raw_payload = self.parse_payload(cfg, envelope, workspace=attempt_root)
                payload = self._schemas.validate(cfg, request_schema, raw_payload)
            except Exception as exc:
                contract_failures += 1
                last_error = f"{type(exc).__name__}: {exc}"
                self._write_audit(
                    cfg,
                    attempt_root,
                    identity=identity,
                    command=command,
                    envelope=envelope,
                    status="contract_error",
                    error=last_error,
                    wall_time_ms=wall_time_ms,
                    returncode=completed.returncode,
                    payload=None,
                    request=request_payload,
                    attempt_number=attempt_number,
                )
                continue
            self._write_audit(
                cfg,
                attempt_root,
                identity=identity,
                command=command,
                envelope=envelope,
                status="success",
                error="",
                wall_time_ms=wall_time_ms,
                returncode=completed.returncode,
                payload=payload,
                request=request_payload,
                attempt_number=attempt_number,
            )
            totals = self._attempt_totals(cfg, activation_root)
            coverage = self._attempt_coverage(cfg, activation_root)
            return V4Invocation(
                call_id=call_id,
                node_id=node_id,
                model_role=model_role,
                payload=payload,
                request_hash=str(identity["request_hash"]),
                response_hash=_hash_json(payload),
                cache_hit=False,
                physical_turns=totals["physical_model_turns"],
                tool_calls=totals["tool_calls"],
                logical_session_id=invocation_logical_session_id(
                    request_payload,
                    call_id=call_id,
                    node_id=node_id,
                    model_role=model_role,
                ),
                topic_shards=invocation_topic_shards(request_payload),
                retry_attempts=totals["retry_attempts"],
                input_tokens=totals["input_tokens"],
                output_tokens=totals["output_tokens"],
                coverage=coverage,
            )

    # ------------------------------------------------------------------
    # 命令与环境
    # ------------------------------------------------------------------
    def command(
        self,
        cfg: V4ProjectConfig,
        *,
        workspace: Path,
        model_role: str,
        system_prompt: str,
    ) -> list[str]:
        self.require_config(cfg)
        runtime_cfg = cfg.get(cfg, "models.node_runtime")
        model_cfg = self._model_config(cfg, model_role)
        tools = self.role_tools(cfg, model_role)
        tools_enabled = bool(tools)
        if tools_enabled and not self.sandbox_active(cfg):
            raise V4RuntimeError(
                f"{model_role} 声明了工具面 {list(tools)}，但外层 Seatbelt 未生效；"
                "在无 sandbox-exec 的平台上必须先提供等价隔离，不允许裸跑"
            )
        permission_mode = str(runtime_cfg["tool_permission_mode"] if tools_enabled else runtime_cfg["permission_mode"])
        request = V4ExecutorRequest(
            # Seatbelt 用 execvp 且不继承调用者的 PATH 解析，必须给绝对真实路径；
            # 同一路径也是 profile 里凭证/网络 filter 的 process-path。
            executable=str(self._resolved_executable()),
            model=str(model_cfg["model"]),
            tools=tools,
            tools_enabled=tools_enabled,
            permission_mode=permission_mode,
            system_prompt=system_prompt,
            workspace=str(workspace),
            max_output_tokens=int(runtime_cfg["max_output_tokens"]),
            max_model_request_retries=int(runtime_cfg["max_model_request_retries"]),
            reasoning_effort=(str(model_cfg["reasoning_effort"]) if model_cfg.get("reasoning_effort") else None),
            output_schema_path=str(workspace / "input" / "output_schema.json"),
            output_message_path=str(workspace / "scratch" / "last_message.json"),
        )
        try:
            base = self._executor.command(request)
        except V4ExecutorError as exc:
            raise V4RuntimeError(str(exc)) from exc
        if not self.sandbox_active(cfg):
            return base
        profile = self._render_sandbox_profile(cfg, workspace)
        _atomic_bytes(workspace / "audit" / "sandbox_profile.sbpl", profile.encode())
        return [SANDBOX_EXEC, "-p", profile, "--", *base]

    def role_tools(self, cfg: V4ProjectConfig, model_role: str) -> tuple[str, ...]:
        """该 role 的工具面，完全由 config 声明；空列表表示硬禁用。"""

        self.require_config(cfg)
        declared = self._model_config(cfg, model_role)["tools"]
        names = tuple(str(item).strip() for item in declared if str(item).strip())
        if ALL_TOOLS in names and len(names) != 1:
            raise V4RuntimeError(f"{model_role} 的 tools 声明了 {ALL_TOOLS} 就不能再列具体工具")
        return names

    def _environment(self, cfg: V4ProjectConfig, root: Path) -> dict[str, str]:
        self.require_config(cfg)
        env = dict(os.environ)
        env.update(
            {
                "TMPDIR": str(root / "scratch"),
                "PYTHONDONTWRITEBYTECODE": "1",
                "AQH_V4_WORKSPACE": str(root),
            }
        )
        return env

    def _sandbox_template(self, cfg: V4ProjectConfig) -> str:
        self.require_config(cfg)
        path = Path(__file__).with_name("prompts") / SANDBOX_TEMPLATE
        if not path.is_file():
            raise V4RuntimeError(f"冻结 Seatbelt 模板不存在: {path}")
        return path.read_text(encoding="utf-8")

    def _resolved_executable(self) -> Path:
        located = shutil.which(self._executable)
        if located is None:
            candidate = Path(self._executable).expanduser()
            if candidate.is_file():
                return candidate.resolve()
            raise V4RuntimeError(f"qodercli executable 不存在: {self._executable}")
        return Path(located).resolve()

    def _render_sandbox_profile(self, cfg: V4ProjectConfig, root: Path) -> str:
        self.require_config(cfg)
        executable = self._resolved_executable()
        replacements = {
            "@@WORKSPACE_ROOT@@": root,
            "@@INPUT_ROOT@@": root / "input",
            "@@TOOLS_ROOT@@": root / "tools",
            "@@SCRATCH_ROOT@@": root / "scratch",
            "@@AUDIT_ROOT@@": root / "audit",
            "@@CLIENT_ROOT@@": self._client_home,
            "@@CLIENT_EXECUTABLE@@": executable,
        }
        profile = self._sandbox_template(cfg)
        for placeholder, value in replacements.items():
            rendered = str(Path(value).resolve()).replace("\\", "\\\\").replace('"', '\\"')
            profile = profile.replace(placeholder, rendered)
        if re.search(r"@@[A-Z][A-Z_]+@@", profile):
            raise V4RuntimeError("Seatbelt profile 存在未替换 placeholder")
        return profile

    def sandbox_canary(self, cfg: V4ProjectConfig) -> dict[str, Any]:
        """不调用模型，验证 workspace 边界；未启用 Seatbelt 时如实标注。"""

        self.require_config(cfg)
        if not self.sandbox_active(cfg):
            return {
                "schema_version": "v4_qoder_node_sandbox_canary.v1",
                "config_hash": cfg.config_hash,
                "sandbox_mode": self.sandbox_mode(cfg),
                "sandbox_active": False,
                "verdict": "WORKSPACE_ONLY",
                "checks": {},
            }
        with tempfile.TemporaryDirectory(prefix="aqh-v4-qoder-canary-", dir="/private/tmp") as directory:
            root = Path(directory).resolve()
            for name in ("input", "tools", "scratch", "audit"):
                (root / name).mkdir()
            _atomic_bytes(root / "input" / "allowed.txt", b"allowed\n")
            profile = self._render_sandbox_profile(cfg, root)
            probes: dict[str, tuple[list[str], bool]] = {
                "input_read": (["/bin/cat", "input/allowed.txt"], True),
                "project_read_denied": (["/bin/cat", str(cfg.project_root / "AGENTS.md")], False),
                "raw_read_denied": (["/bin/ls", str(cfg.project_root / ".data" / "raw")], False),
                "scratch_write": (["/bin/sh", "-c", "printf ok > scratch/write.txt"], True),
                "input_write_denied": (["/bin/sh", "-c", "printf bad > input/write.txt"], False),
            }
            checks: dict[str, bool] = {}
            details: dict[str, Any] = {}
            for name, (probe, expected) in probes.items():
                completed = subprocess.run(
                    [SANDBOX_EXEC, "-p", profile, "--", *probe],
                    cwd=root,
                    env=self._environment(cfg, root),
                    text=True,
                    capture_output=True,
                    check=False,
                    timeout=30,
                )
                succeeded = completed.returncode == 0
                checks[name] = succeeded is expected
                details[name] = {
                    "expected_success": expected,
                    "returncode": completed.returncode,
                }
            verdict = "PASS" if all(checks.values()) else "FAIL"
            result = {
                "schema_version": "v4_qoder_node_sandbox_canary.v1",
                "config_hash": cfg.config_hash,
                "sandbox_mode": self.sandbox_mode(cfg),
                "sandbox_active": True,
                "checks": checks,
                "details": details,
                "profile_hash": _hash_text(profile),
                "verdict": verdict,
            }
            if verdict != "PASS":
                failed = sorted(name for name, passed in checks.items() if not passed)
                raise V4RuntimeError(f"v4 Qoder Seatbelt canary 失败: {failed}")
            return result

    # ------------------------------------------------------------------
    # workspace 物化
    # ------------------------------------------------------------------
    def _model_config(self, cfg: V4ProjectConfig, model_role: str) -> Mapping[str, Any]:
        self.require_config(cfg)
        if model_role not in NODE_ROLES:
            raise V4RuntimeError(f"未知 Qoder model_role: {model_role}")
        value = cfg.get(cfg, f"models.{model_role}")
        expected = str(cfg.get(cfg, "models.node_runtime.executor"))
        if str(value["executor"]) != expected:
            raise V4RuntimeError(f"{model_role} executor 必须为 {expected}")
        return value

    def _activation_root(self, cfg: V4ProjectConfig, activation_hash: str) -> Path:
        self.require_config(cfg)
        return self._root / "workspaces" / activation_hash[:2] / activation_hash

    def _next_attempt_root(
        self,
        cfg: V4ProjectConfig,
        activation_root: Path,
    ) -> tuple[Path, int]:
        self.require_config(cfg)
        with self._lock:
            activation_root.mkdir(parents=True, exist_ok=True)
            attempts = sorted(
                int(path.name.split("-", 1)[1])
                for path in activation_root.glob("attempt-*")
                if path.is_dir() and path.name.split("-", 1)[1].isdigit()
            )
            attempt = (attempts[-1] + 1) if attempts else 1
            root = activation_root / f"attempt-{attempt:04d}"
            root.mkdir()
        return root, attempt

    def _materialize(
        self,
        cfg: V4ProjectConfig,
        root: Path,
        *,
        request: Mapping[str, Any],
        output_schema: Mapping[str, Any],
        bundle: V4SkillBundle | None,
        model_role: str,
    ) -> None:
        self.require_config(cfg)
        for name in ("input", "tools", "scratch", "audit"):
            (root / name).mkdir(exist_ok=True)
        _atomic_json(root / "input" / "request.json", request)
        _atomic_json(root / "input" / "output_schema.json", output_schema)
        if bundle is not None:
            self._write_bundle(cfg, root / "input" / "bundle", bundle)
        if bool(self.role_tools(cfg, model_role)) and request.get("pass_kind") == "student":
            handle = request.get("feature_tensor_handle")
            if not isinstance(handle, Mapping):
                raise V4RuntimeError("Student Workflow 缺 FeatureTensorHandle")
            tensor_hash = str(handle.get("tensor_hash") or "")
            with self._lock:
                snapshot = self._snapshots.get(tensor_hash)
            if snapshot is None:
                raise V4RuntimeError(f"未注册 FeatureTensor workspace snapshot: {tensor_hash}")
            _atomic_json(root / "input" / "tensor_snapshot.json", snapshot)
            source = Path(__file__).with_name("tensor_tool_cli.py")
            _atomic_bytes(root / "tools" / "tensor_tool.py", source.read_bytes())
            _atomic_bytes(
                root / "tools" / "USAGE.md",
                (
                    "# TensorTool v4\n\n"
                    "运行 `python3 tools/tensor_tool.py --help` 查看全部 PIT 只读命令。"
                    "30 次仅为 telemetry 提醒，不是 hard cap。\n"
                ).encode(),
            )
        _atomic_bytes(
            root / "input" / "HARNESS.md",
            (
                "# AQH v4 isolated activation\n\n"
                "只允许读取 input/、tools/，写入 scratch/、audit/。"
                "不得读取父目录、项目目录、raw、目标或未来资料。\n"
            ).encode(),
        )

    def _write_bundle(
        self,
        cfg: V4ProjectConfig,
        root: Path,
        bundle: V4SkillBundle,
    ) -> None:
        self.require_config(cfg)
        skill = (
            "# Skill Bundle\n\n"
            "<!-- FROZEN_ROLE_CONTRACT_START -->\n"
            + bundle.role_contract.rstrip()
            + "\n<!-- FROZEN_ROLE_CONTRACT_END -->\n\n"
            "<!-- TRAINABLE_METHOD_BLOCK_START -->\n"
            + bundle.method_block.rstrip()
            + "\n<!-- TRAINABLE_METHOD_BLOCK_END -->\n"
        )
        _atomic_bytes(root / "SKILL.md", skill.encode("utf-8"))
        for directory, values in (
            ("references", bundle.references),
            ("scripts", bundle.scripts),
            ("templates", bundle.templates),
        ):
            for name, content in values:
                relative = Path(name)
                if relative.is_absolute() or ".." in relative.parts:
                    raise V4RuntimeError(f"Bundle workspace 路径非法: {name}")
                _atomic_bytes(root / directory / relative, content.encode("utf-8"))
        _atomic_json(
            root / "bundle.json",
            {
                "node_id": bundle.node_id,
                "layer": bundle.layer,
                "node_seed": bundle.node_seed,
                "operator_prototype": bundle.operator_prototype,
                "beta_binding": bundle.beta_binding,
                "bundle_hash": bundle.bundle_hash,
            },
        )

    def _system_prompt(self, cfg: V4ProjectConfig, *, model_role: str) -> str:
        self.require_config(cfg)
        return (
            "你是 AQH v4 Skill Bundle Network 的单个隔离节点执行体。"
            f"当前角色={model_role}。"
            "只使用当前 workspace 内被授权的信息，不猜测目标、未来数据或其他节点私有状态。"
            "最终消息必须是且只是一个符合 input/output_schema.json 的 JSON 对象，"
            "不加 Markdown 代码块、说明、前后缀。"
        )

    def _activation(
        self,
        cfg: V4ProjectConfig,
        *,
        request: Mapping[str, Any],
        output_schema: Mapping[str, Any],
        request_schema: str,
        node_id: str,
        model_role: str,
        bundle: V4SkillBundle | None,
        previous_error: str,
    ) -> str:
        """无工具角色把授权信息内联进 activation；有工具角色才指向 workspace 文件。"""

        self.require_config(cfg)
        seed = bundle.node_seed if bundle else _hash_json([node_id, model_role])
        tools_enabled = bool(self.role_tools(cfg, model_role))
        retry_note = ""
        if previous_error:
            retry_note = (
                "\n上一次输出未通过确定性输出合同，只修复合同，不改变判断依据。错误：" + previous_error[:1200] + "\n"
            )
        header = (
            "你正在执行 AQH v4 的单个隔离 activation。\n"
            f"节点={node_id}；角色={model_role}；确定性初始化种子={seed}。\n"
            "只使用下面被授权的信息，禁止访问 workspace 外的路径，"
            "不得把报告答案、专有实体结论或目标原句写入长期方法。\n"
        )
        if tools_enabled:
            body = (
                "先阅读 input/HARNESS.md、input/request.json、input/output_schema.json；"
                "若 input/bundle/SKILL.md 存在，再完整阅读该文件及其资产。\n"
                "tools/ 下的 TensorTool 可自由组合并反复调用，没有固定调用上限；"
                "它是本节点获取 PIT 文本的唯一通道。\n"
            )
        else:
            sections = [
                "本节点没有任何工具，下面就是全部授权输入，不要尝试读取文件。\n",
                "## REQUEST\n" + _canonical_json(dict(request)) + "\n",
                "## OUTPUT_SCHEMA\n" + _canonical_json(dict(output_schema)) + "\n",
            ]
            if bundle is not None:
                sections.append(
                    "## SKILL_BUNDLE\n"
                    "### FROZEN_ROLE_CONTRACT\n"
                    + bundle.role_contract.rstrip()
                    + "\n### TRAINABLE_METHOD_BLOCK\n"
                    + bundle.method_block.rstrip()
                    + "\n"
                )
            body = "\n".join(sections)
        return (
            header + body + retry_note + "最终消息只输出一个满足上述 OUTPUT_SCHEMA 的 JSON 对象，"
            "不要输出 Markdown 代码块、解释、工具调用或任何前后缀。"
            f"当前 request schema={request_schema}。\n"
        )

    # ------------------------------------------------------------------
    # 输出解析
    # ------------------------------------------------------------------
    def parse_envelope(self, cfg: V4ProjectConfig, stdout: Any) -> dict[str, Any]:
        self.require_config(cfg)
        try:
            return self._executor.parse_envelope(str(stdout or ""))
        except V4ExecutorError as exc:
            raise V4RuntimeError(str(exc)) from exc

    def parse_payload(
        self,
        cfg: V4ProjectConfig,
        envelope: Mapping[str, Any],
        *,
        workspace: Path | None = None,
    ) -> dict[str, Any]:
        """优先读执行器写出的最终消息文件，否则从 envelope 文本里取 JSON。"""

        self.require_config(cfg)
        if workspace is not None:
            message_path = workspace / "scratch" / "last_message.json"
            if message_path.is_file():
                try:
                    payload = json.loads(message_path.read_text(encoding="utf-8"))
                except json.JSONDecodeError as exc:
                    raise V4RuntimeError("执行器最终消息文件不是合法 JSON") from exc
                if not isinstance(payload, dict):
                    raise V4RuntimeError("执行器最终消息文件顶层必须为对象")
                return payload
        try:
            return extract_json_object(self._executor.parse_text(envelope))
        except V4ExecutorError as exc:
            raise V4RuntimeError(str(exc)) from exc

    def _envelope_usage(self, envelope: Mapping[str, Any] | None) -> dict[str, int]:
        if envelope is None:
            return {"physical_model_turns": 1, "input_tokens": 0, "output_tokens": 0}
        try:
            return self._executor.usage(envelope)
        except V4ExecutorError as exc:
            raise V4RuntimeError(str(exc)) from exc

    # ------------------------------------------------------------------
    # 审计与汇总
    # ------------------------------------------------------------------
    def _tool_events(self, cfg: V4ProjectConfig, root: Path) -> tuple[dict[str, Any], ...]:
        self.require_config(cfg)
        path = root / "audit" / "tensor_tool_events.jsonl"
        if not path.exists():
            return ()
        rows = tuple(json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip())
        if any(not isinstance(row, dict) for row in rows):
            raise V4RuntimeError("TensorTool ledger 含非 object")
        return rows

    def _write_audit(
        self,
        cfg: V4ProjectConfig,
        root: Path,
        *,
        identity: Mapping[str, Any],
        command: Sequence[str],
        envelope: Mapping[str, Any] | None,
        status: str,
        error: str,
        wall_time_ms: int,
        returncode: int | None,
        payload: Mapping[str, Any] | None,
        request: Mapping[str, Any],
        attempt_number: int,
    ) -> None:
        self.require_config(cfg)
        tool_events = self._tool_events(cfg, root)
        if envelope is not None:
            _atomic_json(root / "audit" / "qoder_envelope.json", dict(envelope))
        _atomic_jsonl(root / "audit" / "tensor_tool_events.jsonl", tool_events)
        usage = (
            self._envelope_usage(envelope)
            if status == "success"
            else {
                "physical_model_turns": 1,
                "input_tokens": 0,
                "output_tokens": 0,
            }
        )
        advisory_start = int(cfg.get(cfg, "harness.tools.advisory_threshold_start"))
        tool_count = len(tool_events)
        threshold = advisory_start
        while tool_count > threshold:
            threshold *= 2
        coverage = invocation_coverage_from_events(tool_events)
        audit = {
            "schema_version": "v4_qoder_activation_audit.v1",
            "config_hash": cfg.config_hash,
            "identity": dict(identity),
            "status": status,
            "error": error[:2000],
            "command_hash": _hash_json(list(command)),
            "envelope_hash": _hash_json(dict(envelope)) if envelope is not None else None,
            "tool_event_hash": _hash_json(list(tool_events)),
            "tool_call_count": tool_count,
            "tool_advisory_next_threshold": threshold,
            "tool_hard_limit": None,
            "tool_coverage": asdict(coverage),
            "logical_session_id": invocation_logical_session_id(
                request,
                call_id=str(identity["call_id"]),
                node_id=str(identity["node_id"]),
                model_role=str(identity["model_role"]),
            ),
            "topic_shards": invocation_topic_shards(request),
            "attempt_number": int(attempt_number),
            "is_retry_attempt": int(attempt_number) > 1,
            "sandbox_active": self.sandbox_active(cfg),
            **usage,
            "wall_time_ms": int(wall_time_ms),
            "returncode": returncode,
            "response_hash": _hash_json(payload) if payload is not None else None,
        }
        audit["audit_hash"] = _hash_json(audit)
        _atomic_json(root / "audit" / "activation_audit.json", audit)

    def _attempt_totals(self, cfg: V4ProjectConfig, activation_root: Path) -> dict[str, int]:
        """把同一 activation 的失败尝试与最终成功尝试汇总为一次可计费成本。"""

        self.require_config(cfg)
        audits: list[Mapping[str, Any]] = []
        for path in sorted(activation_root.glob("attempt-*/audit/activation_audit.json")):
            value = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(value, Mapping):
                raise V4RuntimeError(f"Qoder activation audit 非 object: {path}")
            audits.append(value)
        if not audits:
            raise V4RuntimeError("Qoder 成功 activation 缺 audit")
        return {
            "physical_model_turns": sum(int(item.get("physical_model_turns", 0)) for item in audits),
            "tool_calls": sum(int(item.get("tool_call_count", 0)) for item in audits),
            "retry_attempts": max(0, len(audits) - 1),
            "input_tokens": sum(int(item.get("input_tokens", 0)) for item in audits),
            "output_tokens": sum(int(item.get("output_tokens", 0)) for item in audits),
        }

    def _attempt_coverage(self, cfg: V4ProjectConfig, activation_root: Path) -> V4InvocationCoverage:
        self.require_config(cfg)
        events: list[Mapping[str, Any]] = []
        for path in sorted(activation_root.glob("attempt-*/audit/tensor_tool_events.jsonl")):
            rows = tuple(json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip())
            if any(not isinstance(row, Mapping) for row in rows):
                raise V4RuntimeError(f"TensorTool coverage ledger 非 object: {path}")
            events.extend(rows)
        return invocation_coverage_from_events(events)


__all__ = ["V4NodeRuntime"]
