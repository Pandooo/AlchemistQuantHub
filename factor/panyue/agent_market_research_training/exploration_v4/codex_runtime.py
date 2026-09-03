"""v4 Codex Sol/xhigh activation runtime 与节点 workspace 物化。"""

from __future__ import annotations

import hashlib
import json
import os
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
from .runtime import (
    V4RuntimeError,
    invocation_coverage_from_events,
    invocation_logical_session_id,
    invocation_topic_shards,
)
from .tensor import V4TensorTool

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
        (
            json.dumps(
                dict(value),
                ensure_ascii=False,
                sort_keys=True,
                indent=2,
            )
            + "\n"
        ).encode("utf-8"),
    )


def _atomic_jsonl(path: Path, values: Sequence[Mapping[str, Any]]) -> None:
    _atomic_bytes(
        path,
        "".join(_canonical_json(value) + "\n" for value in values).encode(),
    )


class V4CodexRuntime(V4ConfigBound):
    """每次 activation 建独立 workspace；外层 ledger 只复用成功 identity。"""

    def __init__(
        self,
        cfg: V4ProjectConfig,
        *,
        run_command: RunCommand = subprocess.run,
        executable: str | None = None,
        root: str | Path | None = None,
        source_codex_home: str | Path | None = None,
        native_executable: str | Path | None = None,
    ) -> None:
        super().__init__(cfg)
        self._run_command = run_command
        self._executable = str(executable or cfg.get(cfg, "models.workflow.executor"))
        if root is None:
            namespace = str(cfg.get(cfg, "project.cache_namespace"))
            base = resolve_cache_dir("panyue", "agent", namespace)
            self._root = base / "runs" / cfg.config_hash / "codex_runtime"
        else:
            self._root = Path(root).expanduser().resolve()
        self._schemas = V4NativeSchemaCompiler(cfg)
        self._source_codex_home = (
            Path(source_codex_home).expanduser().resolve()
            if source_codex_home is not None
            else Path(os.environ.get("CODEX_HOME", str(Path.home() / ".codex"))).resolve()
        )
        self._native_executable = (
            Path(native_executable).expanduser().resolve() if native_executable is not None else None
        )
        self._snapshots: dict[str, dict[str, Any]] = {}
        self._lock = threading.Lock()
        self._cli_version_cache: str | None = None

    @property
    def root(self) -> Path:
        return self._root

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

    def protocol_hash(self, cfg: V4ProjectConfig) -> str:
        self.require_config(cfg)
        tool_source = Path(__file__).with_name("tensor_tool_cli.py").read_text(encoding="utf-8")
        runtime_source = Path(__file__).read_text(encoding="utf-8")
        sandbox_template = self._sandbox_template(cfg)
        models = {
            role: dict(cfg.get(cfg, f"models.{role}"))
            for role in (
                "workflow",
                "beta",
                "alpha",
                "target_pass",
                "evaluator",
                "optimizer",
            )
        }
        return _hash_json(
            {
                "schema_version": "v4_codex_runtime_protocol.v1",
                "cli_version": self.cli_version(cfg),
                "models": models,
                "native_schema_protocol_hash": self._schemas.protocol_hash(cfg),
                "tensor_tool_source_hash": _hash_text(tool_source),
                "runtime_source_hash": _hash_text(runtime_source),
                "sandbox_template_hash": _hash_text(sandbox_template),
                "sandbox_architecture": ("outer_exact_process_filtered_client_network"),
                "command_contract": self._command_contract(cfg),
                "activation_contract": "v4_skill_bundle_activation.v1",
            }
        )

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
            raise V4RuntimeError("codex --version 失败")
        version = str(completed.stdout or "").strip()
        if not version.startswith("codex-cli "):
            raise V4RuntimeError(f"无法识别 Codex CLI 版本: {version!r}")
        self._cli_version_cache = version
        return version

    def sandbox_canary(self, cfg: V4ProjectConfig) -> dict[str, Any]:
        """不调用模型，验证外层 Seatbelt 的允许/拒绝边界。"""

        self.require_config(cfg)
        with tempfile.TemporaryDirectory(
            prefix="aqh-v4-sandbox-canary-",
            dir="/private/tmp",
        ) as directory:
            root = Path(directory).resolve()
            for name in ("input", "tools", "scratch", "audit"):
                (root / name).mkdir()
            _atomic_bytes(root / "input" / "allowed.txt", b"allowed\n")
            client_root, profile, _ = self._prepare_sandbox(cfg, root)
            try:
                probes: dict[str, tuple[list[str], bool]] = {
                    "input_read": (["/bin/cat", "input/allowed.txt"], True),
                    "project_read_denied": (
                        ["/bin/cat", str(cfg.project_root / "AGENTS.md")],
                        False,
                    ),
                    "raw_read_denied": (
                        ["/bin/ls", str(cfg.project_root / ".data" / "raw")],
                        False,
                    ),
                    "scratch_write": (
                        ["/bin/sh", "-c", "printf ok > scratch/write.txt"],
                        True,
                    ),
                    "input_write_denied": (
                        ["/bin/sh", "-c", "printf bad > input/write.txt"],
                        False,
                    ),
                    "child_auth_read_denied": (
                        ["/bin/cat", str(client_root / "auth.json")],
                        False,
                    ),
                }
                checks: dict[str, bool] = {}
                details: dict[str, Any] = {}
                for name, (command, expected) in probes.items():
                    completed = subprocess.run(
                        ["/usr/bin/sandbox-exec", "-p", profile, "--", *command],
                        cwd=root,
                        env=self._environment(cfg, root, client_root),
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
                        "stdout_hash": _hash_text(str(completed.stdout or "")),
                        "stderr_hash": _hash_text(str(completed.stderr or "")),
                    }
                verdict = "PASS" if all(checks.values()) else "FAIL"
                result = {
                    "schema_version": "v4_outer_sandbox_canary.v1",
                    "config_hash": cfg.config_hash,
                    "checks": checks,
                    "details": details,
                    "profile_hash": _hash_text(profile),
                    "verdict": verdict,
                }
                result["report_hash"] = _hash_json(result)
                if verdict != "PASS":
                    failed = sorted(name for name, passed in checks.items() if not passed)
                    raise V4RuntimeError(f"v4 Seatbelt canary 失败: {failed}")
                return result
            finally:
                self._cleanup_client_root(cfg, client_root)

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
        identity = {
            "schema_version": "v4_codex_physical_activation.v1",
            "config_hash": cfg.config_hash,
            "call_id": call_id,
            "node_id": node_id,
            "model_role": model_role,
            "model": str(model_cfg["model"]),
            "reasoning_effort": str(model_cfg["reasoning_effort"]),
            "bundle_hash": bundle.bundle_hash if bundle else None,
            "request_hash": _hash_json(request_payload),
            "runtime_protocol_hash": self.protocol_hash(cfg),
        }
        activation_hash = _hash_json(identity)
        attempt_root = self._next_attempt_root(cfg, activation_hash)
        attempt_number = int(attempt_root.name.rsplit("-", 1)[1])
        self._materialize(
            cfg,
            attempt_root,
            request=request_payload,
            output_schema=output_schema,
            bundle=bundle,
            model_role=model_role,
        )
        client_root, profile_text, native_executable = self._prepare_sandbox(
            cfg,
            attempt_root,
        )
        prompt = self._activation(
            cfg,
            request_schema=request_schema,
            node_id=node_id,
            model_role=model_role,
            bundle=bundle,
        )
        output_path = attempt_root / "scratch" / "last_message.json"
        command = self.command(
            cfg,
            workspace=attempt_root,
            schema_path=attempt_root / "input" / "output_schema.json",
            output_path=output_path,
            model=str(model_cfg["model"]),
            reasoning_effort=str(model_cfg["reasoning_effort"]),
            profile_text=profile_text,
            native_executable=native_executable,
        )
        started = time.monotonic()
        timeout = self._optional_runtime_value(cfg, "timeout_seconds")
        try:
            try:
                completed = self._run_command(
                    command,
                    cwd=attempt_root,
                    input=prompt,
                    text=True,
                    capture_output=True,
                    check=False,
                    timeout=int(timeout) if timeout is not None else None,
                    env=self._environment(cfg, attempt_root, client_root),
                )
            except subprocess.TimeoutExpired as exc:
                raise V4RuntimeError(f"Codex activation 超时: {call_id}") from exc
        finally:
            self._cleanup_client_root(cfg, client_root)
        wall_time_ms = int((time.monotonic() - started) * 1000)
        events = self._parse_events(cfg, str(completed.stdout or ""))
        if completed.returncode != 0:
            self._write_audit(
                cfg,
                attempt_root,
                identity=identity,
                command=command,
                events=events,
                wall_time_ms=wall_time_ms,
                returncode=completed.returncode,
                stderr=str(completed.stderr or ""),
                payload=None,
                request=request_payload,
                attempt_number=attempt_number,
            )
            failure = self._event_failure_message(cfg, events)
            suffix = f"; provider={failure}" if failure else ""
            raise V4RuntimeError(
                f"Codex activation 退出 {completed.returncode}: {call_id}{suffix}"
            )
        if not output_path.is_file():
            raise V4RuntimeError(f"Codex 未写 output-last-message: {call_id}")
        try:
            raw_payload = json.loads(output_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise V4RuntimeError(f"Codex 最终消息不是 JSON: {call_id}") from exc
        if not isinstance(raw_payload, Mapping):
            raise V4RuntimeError("Codex 最终消息必须为 object")
        payload = self._schemas.validate(cfg, request_schema, raw_payload)
        self._write_audit(
            cfg,
            attempt_root,
            identity=identity,
            command=command,
            events=events,
            wall_time_ms=wall_time_ms,
            returncode=completed.returncode,
            stderr=str(completed.stderr or ""),
            payload=payload,
            request=request_payload,
            attempt_number=attempt_number,
        )
        attempt_totals = self._attempt_totals(cfg, attempt_root.parent)
        coverage = self._attempt_coverage(cfg, attempt_root.parent)
        return V4Invocation(
            call_id=call_id,
            node_id=node_id,
            model_role=model_role,
            payload=payload,
            request_hash=str(identity["request_hash"]),
            response_hash=_hash_json(payload),
            cache_hit=False,
            physical_turns=attempt_totals["physical_model_turns"],
            tool_calls=attempt_totals["tool_calls"],
            logical_session_id=invocation_logical_session_id(
                request_payload,
                call_id=call_id,
                node_id=node_id,
                model_role=model_role,
            ),
            topic_shards=invocation_topic_shards(request_payload),
            retry_attempts=attempt_totals["retry_attempts"],
            input_tokens=attempt_totals["input_tokens"],
            output_tokens=attempt_totals["output_tokens"],
            coverage=coverage,
        )

    def command(
        self,
        cfg: V4ProjectConfig,
        *,
        workspace: Path,
        schema_path: Path,
        output_path: Path,
        model: str,
        reasoning_effort: str,
        profile_text: str,
        native_executable: Path,
    ) -> list[str]:
        self.require_config(cfg)
        return [
            "/usr/bin/sandbox-exec",
            "-p",
            profile_text,
            "--",
            str(native_executable),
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
            "--dangerously-bypass-approvals-and-sandbox",
            "--cd",
            str(workspace),
            "--output-schema",
            str(schema_path),
            "--output-last-message",
            str(output_path),
            "--json",
            "-",
        ]

    def _command_contract(self, cfg: V4ProjectConfig) -> list[str]:
        self.require_config(cfg)
        return [
            "exec",
            "ephemeral",
            "ignore_user_config",
            "ignore_rules",
            "outer_seatbelt",
            "codex_nested_sandbox_disabled",
            "native_output_schema",
            "jsonl_events",
        ]

    def _model_config(
        self,
        cfg: V4ProjectConfig,
        model_role: str,
    ) -> Mapping[str, Any]:
        self.require_config(cfg)
        if model_role not in {
            "workflow",
            "beta",
            "alpha",
            "target_pass",
            "evaluator",
            "optimizer",
        }:
            raise V4RuntimeError(f"未知 Codex model_role: {model_role}")
        value = cfg.get(cfg, f"models.{model_role}")
        if str(value["executor"]) != "codex":
            raise V4RuntimeError(f"{model_role} executor 必须为 codex")
        return value

    def _optional_runtime_value(
        self,
        cfg: V4ProjectConfig,
        key: str,
    ) -> Any:
        self.require_config(cfg)
        models = cfg.to_dict(cfg).get("models", {})
        runtime = models.get("runtime", {}) if isinstance(models, dict) else {}
        return runtime.get(key) if isinstance(runtime, dict) else None

    def _next_attempt_root(
        self,
        cfg: V4ProjectConfig,
        activation_hash: str,
    ) -> Path:
        self.require_config(cfg)
        parent = self._root / "workspaces" / activation_hash[:2] / activation_hash
        with self._lock:
            parent.mkdir(parents=True, exist_ok=True)
            attempts = sorted(
                int(path.name.split("-", 1)[1])
                for path in parent.glob("attempt-*")
                if path.is_dir() and path.name.split("-", 1)[1].isdigit()
            )
            attempt = (attempts[-1] + 1) if attempts else 1
            root = parent / f"attempt-{attempt:04d}"
            root.mkdir()
        return root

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
        for name in ("input", "bundle", "tools", "scratch", "audit"):
            if name == "bundle":
                continue
            (root / name).mkdir()
        _atomic_json(root / "input" / "request.json", request)
        _atomic_json(root / "input" / "output_schema.json", output_schema)
        if bundle is not None:
            self._write_bundle(cfg, root / "input" / "bundle", bundle)
        if model_role == "workflow" and request.get("pass_kind") == "student":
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
                    "运行 `python3 tools/tensor_tool.py --help` 查看全部 PIT "
                    "只读命令。30 次仅为 telemetry 提醒，不是 hard cap。\n"
                ).encode(),
            )
        _atomic_bytes(
            root / "input" / "HARNESS.md",
            (
                "# AQH v4 isolated activation\n\n"
                "只允许读取 input/bundle/tools，写入 scratch/audit。"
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
                _atomic_bytes(
                    root / directory / relative,
                    content.encode("utf-8"),
                )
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

    def _activation(
        self,
        cfg: V4ProjectConfig,
        *,
        request_schema: str,
        node_id: str,
        model_role: str,
        bundle: V4SkillBundle | None,
    ) -> str:
        self.require_config(cfg)
        seed = bundle.node_seed if bundle else _hash_json([node_id, model_role])
        tool_note = (
            "若 tools/ 存在，可自由组合和反复调用；没有固定调用上限。"
            if model_role == "workflow"
            else "只处理 input/request.json 已授权的信息。"
        )
        return (
            "你正在执行 AQH v4 的单个隔离 activation。\n"
            "先阅读 input/HARNESS.md、input/request.json、"
            "input/output_schema.json；若 input/bundle/SKILL.md 存在，"
            "再完整阅读该文件及其资产。\n"
            f"节点={node_id}；角色={model_role}；确定性初始化种子={seed}。\n"
            f"{tool_note}\n"
            "禁止访问当前 workspace 外的路径，禁止猜测目标、未来数据或其他节点私有状态。"
            "不得把报告答案、专有实体结论或目标原句写入长期方法。\n"
            "最终消息只输出符合 input/output_schema.json 的 JSON 对象，不加 Markdown、"
            f"解释或前后缀。当前 request schema={request_schema}。\n"
        )

    def _environment(
        self,
        cfg: V4ProjectConfig,
        root: Path,
        client_root: Path,
    ) -> dict[str, str]:
        self.require_config(cfg)
        env = dict(os.environ)
        env.update(
            {
                "HOME": str(root / "scratch"),
                "CODEX_HOME": str(client_root),
                "TMPDIR": str(root / "scratch"),
                "PYTHONDONTWRITEBYTECODE": "1",
                "AQH_V4_WORKSPACE": str(root),
            }
        )
        return env

    def _sandbox_template(self, cfg: V4ProjectConfig) -> str:
        self.require_config(cfg)
        path = (
            cfg.project_root / "factor/panyue/agent_market_research_training/"
            "exploration/prompts/pit_research_sandbox.v1.sbpl"
        )
        if not path.is_file():
            raise V4RuntimeError(f"冻结 Seatbelt 模板不存在: {path}")
        return path.read_text(encoding="utf-8")

    def _prepare_sandbox(
        self,
        cfg: V4ProjectConfig,
        root: Path,
    ) -> tuple[Path, str, Path]:
        self.require_config(cfg)
        if not Path("/usr/bin/sandbox-exec").is_file():
            raise V4RuntimeError("macOS sandbox-exec 不存在")
        native = self._resolve_codex_native(cfg)
        client_root = Path(
            tempfile.mkdtemp(
                prefix="aqh-v4-client-",
                dir="/private/tmp",
            )
        ).resolve()
        source_home = self._source_codex_home
        auth = source_home / "auth.json"
        if not auth.is_file():
            self._cleanup_client_root(cfg, client_root)
            raise V4RuntimeError(f"Codex auth.json 不存在: {auth}")
        shutil.copyfile(auth, client_root / "auth.json")
        model_cache = source_home / "models_cache.json"
        if model_cache.is_file():
            shutil.copyfile(model_cache, client_root / "models_cache.json")
        else:
            _atomic_json(client_root / "models_cache.json", {})
        replacements = {
            "@@WORKSPACE_ROOT@@": root,
            "@@INPUT_ROOT@@": root / "input",
            "@@TOOLS_ROOT@@": root / "tools",
            "@@SCRATCH_ROOT@@": root / "scratch",
            "@@AUDIT_ROOT@@": root / "audit",
            "@@CLIENT_ROOT@@": client_root,
            "@@AUTH_FILE@@": client_root / "auth.json",
            "@@MODEL_CACHE_FILE@@": client_root / "models_cache.json",
            "@@CODEX_NATIVE_EXECUTABLE@@": native,
        }
        profile = self._sandbox_template(cfg)
        for placeholder, value in replacements.items():
            rendered = str(value.resolve()).replace("\\", "\\\\").replace('"', '\\"')
            profile = profile.replace(placeholder, rendered)
        if re.search(r"@@[A-Z][A-Z_]+@@", profile):
            self._cleanup_client_root(cfg, client_root)
            raise V4RuntimeError("Seatbelt profile 存在未替换 placeholder")
        _atomic_bytes(
            root / "audit" / "sandbox_profile.sbpl",
            profile.encode(),
        )
        _atomic_json(
            root / "audit" / "sandbox_manifest.json",
            {
                "schema_version": "v4_outer_sandbox_manifest.v1",
                "profile_hash": _hash_text(profile),
                "native_executable": str(native),
                "workspace_root": str(root),
                "project_root_visible": False,
                "raw_visible": False,
                "input_writable": False,
                "scratch_writable": True,
            },
        )
        return client_root, profile, native

    def _resolve_codex_native(self, cfg: V4ProjectConfig) -> Path:
        self.require_config(cfg)
        if self._native_executable is not None:
            if not self._native_executable.is_file():
                raise V4RuntimeError(f"Codex native executable 不存在: {self._native_executable}")
            return self._native_executable
        launcher_value = shutil.which(self._executable)
        if launcher_value is None:
            raise V4RuntimeError(f"Codex executable 不存在: {self._executable}")
        launcher = Path(launcher_value).resolve()
        candidates: list[Path] = []
        if launcher.name == "codex.js" and launcher.parent.name == "bin":
            candidates.extend(
                path.resolve()
                for path in launcher.parent.parent.glob("node_modules/@openai/codex-darwin-*/vendor/*/bin/codex")
                if path.is_file()
            )
        if launcher.name == "codex" and launcher.is_file():
            candidates.append(launcher)
        unique = tuple(sorted(set(candidates)))
        if len(unique) != 1:
            raise V4RuntimeError("Codex native executable 必须唯一: " + str([str(item) for item in unique]))
        return unique[0]

    def _cleanup_client_root(
        self,
        cfg: V4ProjectConfig,
        client_root: Path,
    ) -> None:
        self.require_config(cfg)
        resolved = client_root.resolve()
        if resolved.parent != Path("/private/tmp") or not resolved.name.startswith("aqh-v4-client-"):
            raise V4RuntimeError(f"拒绝清理非法 client_root: {resolved}")
        if resolved.exists():
            shutil.rmtree(resolved)

    def _parse_events(
        self,
        cfg: V4ProjectConfig,
        raw: str,
    ) -> tuple[dict[str, Any], ...]:
        self.require_config(cfg)
        events: list[dict[str, Any]] = []
        for line in raw.splitlines():
            if not line.strip():
                continue
            try:
                value = json.loads(line)
            except json.JSONDecodeError as exc:
                raise V4RuntimeError("Codex --json 输出含非法 JSONL") from exc
            if not isinstance(value, dict):
                raise V4RuntimeError("Codex --json 事件必须为 object")
            events.append(value)
        return tuple(events)

    def _event_tool_count(
        self,
        cfg: V4ProjectConfig,
        events: Sequence[Mapping[str, Any]],
    ) -> int:
        self.require_config(cfg)
        identifiers: set[str] = set()
        for position, event in enumerate(events):
            item = event.get("item")
            if not isinstance(item, Mapping):
                continue
            item_type = str(item.get("type") or "")
            if item_type not in {
                "command_execution",
                "shell_command",
                "command",
                "mcp_tool_call",
                "mcp_call",
                "tool_call",
                "dynamic_tool_call",
            }:
                continue
            identifiers.add(str(item.get("id") or f"event-{position}"))
        return len(identifiers)

    def _event_failure_message(
        self,
        cfg: V4ProjectConfig,
        events: Sequence[Mapping[str, Any]],
    ) -> str:
        """从结构化事件提取可审计 provider 原因，避免只留下退出码。"""

        self.require_config(cfg)
        for event in reversed(events):
            message: Any = None
            event_type = str(event.get("type") or "")
            if event_type == "error":
                message = event.get("message")
            elif event_type == "turn.failed":
                error = event.get("error")
                message = error.get("message") if isinstance(error, Mapping) else error
            if message is None:
                continue
            normalized = re.sub(r"\s+", " ", str(message)).strip()
            if normalized:
                return normalized[:1000]
        return ""

    def _event_usage(
        self,
        cfg: V4ProjectConfig,
        events: Sequence[Mapping[str, Any]],
    ) -> dict[str, int]:
        """读取 Codex turn.completed 的累计 usage；最后一条是本次 exec 事实源。"""

        self.require_config(cfg)
        usage: Mapping[str, Any] = {}
        completed_turns = 0
        for event in events:
            if str(event.get("type") or "") != "turn.completed":
                continue
            completed_turns += 1
            candidate = event.get("usage")
            if isinstance(candidate, Mapping):
                usage = candidate

        def metric(name: str) -> int:
            raw = usage.get(name, 0)
            if isinstance(raw, bool):
                raise V4RuntimeError(f"Codex usage.{name} 不能为 bool")
            try:
                value = int(raw)
            except (TypeError, ValueError) as exc:
                raise V4RuntimeError(f"Codex usage.{name} 非整数") from exc
            if value < 0:
                raise V4RuntimeError(f"Codex usage.{name} 不能为负数")
            return value

        return {
            "physical_model_turns": max(1, completed_turns),
            "input_tokens": metric("input_tokens"),
            "cached_input_tokens": metric("cached_input_tokens"),
            "cache_write_input_tokens": metric("cache_write_input_tokens"),
            "output_tokens": metric("output_tokens"),
            "reasoning_output_tokens": metric("reasoning_output_tokens"),
        }

    def _attempt_totals(
        self,
        cfg: V4ProjectConfig,
        activation_root: Path,
    ) -> dict[str, int]:
        """把同一 activation 的失败尝试与最终成功尝试汇总到成功 ledger。"""

        self.require_config(cfg)
        audits: list[Mapping[str, Any]] = []
        for path in sorted(activation_root.glob("attempt-*/audit/activation_audit.json")):
            value = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(value, Mapping):
                raise V4RuntimeError(f"Codex activation audit 非 object: {path}")
            audits.append(value)
        if not audits:
            raise V4RuntimeError("Codex 成功 activation 缺 audit")
        return {
            "physical_model_turns": sum(int(item.get("physical_model_turns", 0)) for item in audits),
            "tool_calls": sum(int(item.get("tool_call_count", 0)) for item in audits),
            "retry_attempts": max(0, len(audits) - 1),
            "input_tokens": sum(int(item.get("input_tokens", 0)) for item in audits),
            "output_tokens": sum(int(item.get("output_tokens", 0)) for item in audits),
        }

    def _attempt_coverage(
        self,
        cfg: V4ProjectConfig,
        activation_root: Path,
    ) -> V4InvocationCoverage:
        self.require_config(cfg)
        events: list[Mapping[str, Any]] = []
        for path in sorted(activation_root.glob("attempt-*/audit/tensor_tool_events.jsonl")):
            rows = tuple(json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip())
            if any(not isinstance(row, Mapping) for row in rows):
                raise V4RuntimeError(f"TensorTool coverage ledger 非 object: {path}")
            events.extend(rows)
        return invocation_coverage_from_events(events)

    def _tool_events(
        self,
        cfg: V4ProjectConfig,
        root: Path,
    ) -> tuple[dict[str, Any], ...]:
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
        events: Sequence[Mapping[str, Any]],
        wall_time_ms: int,
        returncode: int,
        stderr: str,
        payload: Mapping[str, Any] | None,
        request: Mapping[str, Any],
        attempt_number: int,
    ) -> None:
        self.require_config(cfg)
        tool_events = self._tool_events(cfg, root)
        _atomic_jsonl(root / "audit" / "codex_events.jsonl", events)
        advisory_start = int(cfg.get(cfg, "harness.tools.advisory_threshold_start"))
        tool_count = max(len(tool_events), self._event_tool_count(cfg, events))
        usage = self._event_usage(cfg, events)
        coverage = invocation_coverage_from_events(tool_events)
        threshold = advisory_start
        while tool_count > threshold:
            threshold *= 2
        audit = {
            "schema_version": "v4_codex_activation_audit.v2",
            "config_hash": cfg.config_hash,
            "identity": dict(identity),
            "command_hash": _hash_json(list(command)),
            "event_ledger_hash": _hash_json(list(events)),
            "event_count": len(events),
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
            **usage,
            "wall_time_ms": int(wall_time_ms),
            "returncode": int(returncode),
            "stderr_hash": _hash_text(stderr),
            "response_hash": _hash_json(payload) if payload is not None else None,
        }
        audit["audit_hash"] = _hash_json(audit)
        _atomic_json(root / "audit" / "activation_audit.json", audit)


__all__ = ["V4CodexRuntime"]
