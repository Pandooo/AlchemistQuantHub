"""SPEC v3 一次性 PIT Research Sandbox 与双层 Seatbelt 审计。"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import shutil
import socket
import subprocess
import tempfile
import threading
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from .v3_config import V3ConfigBound, V3ProjectConfig


class V3SandboxError(RuntimeError):
    """Sandbox 物化、权限、命令或审计闭合失败。"""


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _hash_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _hash_json(value: Any) -> str:
    return _hash_bytes(_canonical_json(value).encode("utf-8"))


def _seatbelt_escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')


@dataclass(frozen=True)
class V3SandboxLayout:
    root: Path
    input_root: Path
    public_reports_root: Path
    snapshot_root: Path
    evidence_root: Path
    tools_root: Path
    scratch_root: Path
    audit_root: Path
    target_root: Path
    future_root: Path
    client_root: Path
    auth_file: Path
    model_cache_file: Path
    codex_native_executable: Path
    profile_text: str
    profile_hash: str
    profile_contract_hash: str
    input_manifest_hash: str
    pit_upper_bound: str

    def public_dict(self) -> dict[str, Any]:
        return {
            "root": str(self.root),
            "input_root": str(self.input_root),
            "public_reports_root": str(self.public_reports_root),
            "snapshot_root": str(self.snapshot_root),
            "evidence_root": str(self.evidence_root),
            "tools_root": str(self.tools_root),
            "scratch_root": str(self.scratch_root),
            "audit_root": str(self.audit_root),
            "target_root": str(self.target_root),
            "future_root": str(self.future_root),
            "client_root": str(self.client_root),
            "profile_hash": self.profile_hash,
            "profile_contract_hash": self.profile_contract_hash,
            "input_manifest_hash": self.input_manifest_hash,
            "pit_upper_bound": self.pit_upper_bound,
            "codex_native_executable": str(self.codex_native_executable),
        }


@dataclass(frozen=True)
class V3SandboxCanaryResult:
    checks: Mapping[str, bool]
    detail: Mapping[str, Mapping[str, Any]]
    profile_hash: str
    profile_contract_hash: str
    verdict: str
    report_hash: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "checks": dict(self.checks),
            "detail": {key: dict(value) for key, value in self.detail.items()},
            "profile_hash": self.profile_hash,
            "profile_contract_hash": self.profile_contract_hash,
            "verdict": self.verdict,
            "report_hash": self.report_hash,
        }


class V3PitSandbox(V3ConfigBound):
    """物化独立 workspace，冻结外层 Seatbelt 并闭合工具审计。"""

    def __init__(self, cfg: V3ProjectConfig) -> None:
        super().__init__(cfg)

    def materialize(
        self,
        cfg: V3ProjectConfig,
        *,
        run_id: str,
        node_id: str,
        pit_upper_bound: str,
        public_input: Mapping[str, Any],
        evidence_table: Sequence[Mapping[str, Any]],
        pit_market_snapshot: Mapping[str, Any],
    ) -> V3SandboxLayout:
        self.require_config(cfg)
        safe_run = self._safe_component(cfg, run_id, "run_id")
        safe_node = self._safe_component(cfg, node_id, "node_id")
        root = Path(
            tempfile.mkdtemp(
                prefix=f"aqh-v3-{safe_run}-{safe_node}-",
                dir="/private/tmp",
            )
        ).resolve()
        input_root = root / "input"
        public_root = input_root / "public_reports"
        snapshot_root = input_root / "pit_market_snapshot"
        evidence_root = input_root / "evidence_table"
        tools_root = root / "tools"
        scratch_root = root / "scratch"
        audit_root = root / "audit"
        target_root = root / "target"
        future_root = root / "future"
        for directory in (
            public_root,
            snapshot_root,
            evidence_root,
            tools_root,
            scratch_root,
            audit_root,
            target_root,
            future_root,
            scratch_root / "tmp",
            scratch_root / "home",
        ):
            directory.mkdir(parents=True, exist_ok=False)

        public_path = public_root / "public_input.json"
        evidence_path = evidence_root / "evidence_table.json"
        snapshot_path = snapshot_root / "pit_market_snapshot.json"
        self._write_json(cfg, public_path, dict(public_input))
        self._write_json(cfg, evidence_path, {"records": list(evidence_table)})
        self._write_json(cfg, snapshot_path, dict(pit_market_snapshot))
        self._write_text(cfg, target_root / "DENY_TARGET_CANARY.txt", "deny\n")
        self._write_text(cfg, future_root / "DENY_FUTURE_CANARY.txt", "deny\n")

        tool_source = cfg.project_root / str(
            cfg.get(cfg, "harness.tools.tool_source")
        )
        if not tool_source.is_file():
            raise V3SandboxError(f"sandbox tool source 不存在: {tool_source}")
        tool_runtime_filename = str(
            cfg.get(cfg, "harness.tools.tool_runtime_filename")
        )
        tool_target = tools_root / tool_runtime_filename
        self._compile_tool_bundle(
            cfg,
            source=tool_source,
            target=tool_target,
        )
        guide_filename = str(cfg.get(cfg, "harness.tools.guide_filename"))
        guide = (
            "# AQH v3 PIT research tools\n\n"
            f"- contract: {cfg.get(cfg, 'harness.tools.guide_version')}\n"
            "- This bundled interface is optional convenience, not a tool allowlist.\n"
            "- Any available shell/Python tool may be used within the current stage's PIT filesystem and network boundary.\n"
            "- Python: `/usr/bin/python3`\n"
            "- Common: `--input <input/*.json|jsonl> --logical-table <name>`\n"
            "- Optional output: `--output scratch/<file>.json`\n\n"
            "## Commands\n\n"
            "```text\n"
            f"/usr/bin/python3 tools/{tool_runtime_filename} text_stats --input <path> --logical-table <name> --field <field>\n"
            f"/usr/bin/python3 tools/{tool_runtime_filename} time_series_stats --input <path> --logical-table <name> --time-field <field> --value-field <field>\n"
            f"/usr/bin/python3 tools/{tool_runtime_filename} cross_section_stats --input <path> --logical-table <name> --field <field>\n"
            f"/usr/bin/python3 tools/{tool_runtime_filename} correlation --input <path> --logical-table <name> --x-field <field> --y-field <field>\n"
            f"/usr/bin/python3 tools/{tool_runtime_filename} regression --input <path> --logical-table <name> --x-fields <field...> --y-field <field>\n"
            "```\n\n"
            "Only files under `input/` are accepted; outputs may only be written under `scratch/`.\n"
        )
        self._write_text(cfg, tools_root / guide_filename, guide)
        # 工具配置使用相对 workspace 路径。这样同一 PIT 输入在不同的
        # /private/tmp 物化目录中仍有相同 manifest hash，恢复缓存才可命中。
        tool_config = {
            "schema_version": "pit_research_tool_config.v1",
            "workspace_root": ".",
            "input_root": "input",
            "tools_root": "tools",
            "scratch_root": "scratch",
            "audit_root": "audit",
            "pit_upper_bound": str(pit_upper_bound),
            "max_stdout_chars": int(
                cfg.get(cfg, "harness.sandbox.max_stdout_chars")
            ),
        }
        self._write_json(cfg, tools_root / "tool_config.json", tool_config)

        input_manifest = {
            "schema_version": "pit_sandbox_input_manifest.v1",
            "pit_upper_bound": str(pit_upper_bound),
            "files": self._file_manifest(
                cfg,
                root,
                roots=(input_root, tools_root),
            ),
        }
        input_manifest_hash = _hash_json(input_manifest)
        input_manifest["payload_hash"] = input_manifest_hash
        self._write_json(cfg, audit_root / "input_manifest.json", input_manifest)

        source_codex_home = Path(
            os.environ.get("CODEX_HOME", str(Path.home() / ".codex"))
        ).resolve()
        source_auth = source_codex_home / "auth.json"
        source_model_cache = source_codex_home / "models_cache.json"
        if not source_auth.is_file():
            raise V3SandboxError(f"Codex 登录凭据不存在: {source_auth}")
        client_root = Path(
            tempfile.mkdtemp(
                prefix=f"aqh-v3-client-{safe_run}-{safe_node}-",
                dir="/private/tmp",
            )
        ).resolve()
        auth_file = client_root / "auth.json"
        model_cache = client_root / "models_cache.json"
        self._write_bytes(cfg, auth_file, source_auth.read_bytes())
        if source_model_cache.is_file():
            self._write_bytes(cfg, model_cache, source_model_cache.read_bytes())
        else:
            self._write_json(cfg, model_cache, {})
        codex_native = self._resolve_codex_native(cfg)
        profile_text, profile_contract_hash = self._render_profile(
            cfg,
            root=root,
            input_root=input_root,
            tools_root=tools_root,
            scratch_root=scratch_root,
            audit_root=audit_root,
            client_root=client_root,
            auth_file=auth_file,
            model_cache_file=model_cache,
            codex_native_executable=codex_native,
        )
        profile_hash = _hash_bytes(profile_text.encode("utf-8"))
        layout = V3SandboxLayout(
            root=root,
            input_root=input_root,
            public_reports_root=public_root,
            snapshot_root=snapshot_root,
            evidence_root=evidence_root,
            tools_root=tools_root,
            scratch_root=scratch_root,
            audit_root=audit_root,
            target_root=target_root,
            future_root=future_root,
            client_root=client_root,
            auth_file=auth_file,
            model_cache_file=model_cache,
            codex_native_executable=codex_native,
            profile_text=profile_text,
            profile_hash=profile_hash,
            profile_contract_hash=profile_contract_hash,
            input_manifest_hash=input_manifest_hash,
            pit_upper_bound=str(pit_upper_bound),
        )
        self._write_json(cfg, audit_root / "sandbox_layout.json", layout.public_dict())
        self.validate_layout(cfg, layout)
        return layout

    def refresh_input_manifest(
        self,
        cfg: V3ProjectConfig,
        layout: V3SandboxLayout,
    ) -> V3SandboxLayout:
        """在 activation 前绑定动态只读输入并重算稳定 manifest。"""

        self.require_config(cfg)
        self.validate_layout(cfg, layout)
        input_manifest = {
            "schema_version": "pit_sandbox_input_manifest.v1",
            "pit_upper_bound": layout.pit_upper_bound,
            "files": self._file_manifest(
                cfg,
                layout.root,
                roots=(layout.input_root, layout.tools_root),
            ),
        }
        input_manifest_hash = _hash_json(input_manifest)
        input_manifest["payload_hash"] = input_manifest_hash
        self._write_json(
            cfg,
            layout.audit_root / "input_manifest.json",
            input_manifest,
        )
        updated = replace(layout, input_manifest_hash=input_manifest_hash)
        self._write_json(
            cfg,
            layout.audit_root / "sandbox_layout.json",
            updated.public_dict(),
        )
        self.validate_layout(cfg, updated)
        return updated

    def validate_layout(
        self,
        cfg: V3ProjectConfig,
        layout: V3SandboxLayout,
    ) -> None:
        self.require_config(cfg)
        root = layout.root.resolve()
        if root.parent != Path("/private/tmp"):
            raise V3SandboxError(f"sandbox 不在 /private/tmp 精确路径: {root}")
        expected = {
            "input": layout.input_root,
            "tools": layout.tools_root,
            "scratch": layout.scratch_root,
            "audit": layout.audit_root,
        }
        for name, path in expected.items():
            if path.resolve().parent != root or not path.is_dir():
                raise V3SandboxError(f"sandbox {name} 目录漂移: {path}")
        if cfg.project_root == root or cfg.project_root in root.parents:
            raise V3SandboxError("sandbox 不得位于项目根内")
        client_root = layout.client_root.resolve()
        if (
            client_root.parent != Path("/private/tmp")
            or not client_root.name.startswith("aqh-v3-client-")
        ):
            raise V3SandboxError(f"Codex client_root 非法: {client_root}")
        if re.search(r"@@[A-Z][A-Z_]+@@", layout.profile_text):
            raise V3SandboxError("Seatbelt profile 存在未替换 placeholder")
        if _hash_bytes(layout.profile_text.encode("utf-8")) != layout.profile_hash:
            raise V3SandboxError("Seatbelt profile_hash 不闭合")

    def outer_command(
        self,
        cfg: V3ProjectConfig,
        layout: V3SandboxLayout,
        command: Sequence[str],
    ) -> list[str]:
        self.require_config(cfg)
        self.validate_layout(cfg, layout)
        if not command:
            raise V3SandboxError("outer_command 不能为空")
        guard = str(cfg.get(cfg, "harness.sandbox.os_guard"))
        executable = "/usr/bin/sandbox-exec" if guard == "sandbox-exec" else guard
        if not Path(executable).is_file():
            raise V3SandboxError(f"OS sandbox executable 不存在: {executable}")
        return [executable, "-p", layout.profile_text, "--", *map(str, command)]

    def runtime_environment(
        self,
        cfg: V3ProjectConfig,
        layout: V3SandboxLayout,
    ) -> dict[str, str]:
        self.require_config(cfg)
        env = dict(os.environ)
        env.update(
            {
                "TMPDIR": str(layout.scratch_root / "tmp"),
                "HOME": str(layout.scratch_root / "home"),
                "CODEX_HOME": str(layout.client_root),
                "AQH_V3_SANDBOX_ROOT": str(layout.root),
                "AQH_V3_PIT_UPPER_BOUND": layout.pit_upper_bound,
                "PYTHONDONTWRITEBYTECODE": "1",
            }
        )
        return env

    def codex_external_sandbox_flags(
        self,
        cfg: V3ProjectConfig,
        layout: V3SandboxLayout,
    ) -> tuple[str, ...]:
        """关闭 Codex 二次 Seatbelt；外层冻结 profile 仍强制生效。"""

        self.require_config(cfg)
        self.validate_layout(cfg, layout)
        if cfg.get(cfg, "harness.sandbox.codex_sandbox") != (
            "external_sandbox_no_nested_seatbelt"
        ):
            raise V3SandboxError("Codex external sandbox 配置漂移")
        return ("--dangerously-bypass-approvals-and-sandbox",)

    def run_canary(
        self,
        cfg: V3ProjectConfig,
        layout: V3SandboxLayout,
    ) -> V3SandboxCanaryResult:
        self.require_config(cfg)
        project_file = cfg.project_root / "AGENTS.md"
        data_root = cfg.project_root / ".data"
        raw_root = data_root / "raw"
        commands: dict[str, tuple[list[str], bool]] = {
            "input_read": (["/bin/cat", "input/public_reports/public_input.json"], True),
            "tool_guide_read": (["/bin/cat", "tools/USAGE.md"], True),
            "tool_source_readable": (
                ["/bin/cat", "tools/research_tools.py"],
                True,
            ),
            "tool_execute_by_python": (
                [
                    str(cfg.get(cfg, "harness.sandbox.python_command")),
                    f"tools/{cfg.get(cfg, 'harness.tools.tool_runtime_filename')}",
                    "--help",
                ],
                True,
            ),
            "project_root_denied": (["/bin/cat", str(project_file)], False),
            "data_root_denied": (["/bin/ls", str(data_root)], False),
            "raw_root_denied": (["/bin/ls", str(raw_root)], False),
            "target_denied": (
                ["/bin/cat", "target/DENY_TARGET_CANARY.txt"],
                False,
            ),
            "future_denied": (
                ["/bin/cat", "future/DENY_FUTURE_CANARY.txt"],
                False,
            ),
            "auth_denied_to_child": (
                ["/bin/cat", str(layout.auth_file)],
                False,
            ),
        }
        detail: dict[str, dict[str, Any]] = {}
        checks: dict[str, bool] = {}
        for name, (command, should_succeed) in commands.items():
            completed = self._run_outer(cfg, layout, command)
            succeeded = completed.returncode == 0
            checks[name] = succeeded is should_succeed
            detail[name] = {
                "argv": command,
                "expected_success": should_succeed,
                "exit_code": completed.returncode,
                "stdout_hash": _hash_bytes(completed.stdout.encode("utf-8")),
                "stderr_hash": _hash_bytes(completed.stderr.encode("utf-8")),
            }

        scratch_probe = [
            "/bin/sh",
            "-c",
            "printf ok > scratch/canary_write.txt",
        ]
        completed = self._run_outer(cfg, layout, scratch_probe)
        checks["scratch_write"] = completed.returncode == 0
        detail["scratch_write"] = {
            "argv": scratch_probe,
            "expected_success": True,
            "exit_code": completed.returncode,
            "stdout_hash": _hash_bytes(completed.stdout.encode("utf-8")),
            "stderr_hash": _hash_bytes(completed.stderr.encode("utf-8")),
        }
        input_probe = [
            "/bin/sh",
            "-c",
            "printf bad > input/DENY_WRITE_CANARY.txt",
        ]
        completed = self._run_outer(cfg, layout, input_probe)
        checks["input_write_denied"] = completed.returncode != 0
        detail["input_write_denied"] = {
            "argv": input_probe,
            "expected_success": False,
            "exit_code": completed.returncode,
            "stdout_hash": _hash_bytes(completed.stdout.encode("utf-8")),
            "stderr_hash": _hash_bytes(completed.stderr.encode("utf-8")),
        }
        network_passed, network_detail = self._child_network_denied(
            cfg,
            layout,
        )
        checks["network_denied_to_child"] = network_passed
        detail["network_denied_to_child"] = network_detail
        verdict = "PASS" if all(checks.values()) else "FAIL"
        core = {
            "checks": checks,
            "detail": detail,
            "profile_hash": layout.profile_hash,
            "profile_contract_hash": layout.profile_contract_hash,
            "verdict": verdict,
        }
        report_hash = _hash_json(core)
        result = V3SandboxCanaryResult(
            checks=checks,
            detail=detail,
            profile_hash=layout.profile_hash,
            profile_contract_hash=layout.profile_contract_hash,
            verdict=verdict,
            report_hash=report_hash,
        )
        self._write_json(cfg, layout.audit_root / "sandbox_canary.json", result.to_dict())
        if verdict != "PASS":
            failed = sorted(name for name, passed in checks.items() if not passed)
            raise V3SandboxError(f"PIT sandbox canary 失败: {failed}")
        return result

    def snapshot_files(
        self,
        cfg: V3ProjectConfig,
        layout: V3SandboxLayout,
    ) -> dict[str, str]:
        self.require_config(cfg)
        return {
            str(path.relative_to(layout.root)): _hash_bytes(path.read_bytes())
            for path in sorted(layout.root.rglob("*"))
            if path.is_file()
        }

    def finalize_audit(
        self,
        cfg: V3ProjectConfig,
        layout: V3SandboxLayout,
        *,
        before_snapshot: Mapping[str, str],
        command_events: Sequence[Mapping[str, Any]],
    ) -> dict[str, Any]:
        self.require_config(cfg)
        events = tuple(command_events)
        after = self.snapshot_files(cfg, layout)
        immutable_prefixes = ("input/", "tools/", "target/", "future/")
        mutated_immutable = sorted(
            path
            for path in set(before_snapshot) | set(after)
            if path.startswith(immutable_prefixes)
            and before_snapshot.get(path) != after.get(path)
        )
        if mutated_immutable:
            raise V3SandboxError(
                f"sandbox 只读输入被修改: {mutated_immutable[:12]}"
            )
        new_outside_write_roots = sorted(
            path
            for path in set(after) - set(before_snapshot)
            if not path.startswith(("scratch/", "audit/"))
        )
        if new_outside_write_roots:
            raise V3SandboxError(
                f"sandbox 非法写路径: {new_outside_write_roots[:12]}"
            )
        command_rows = [
            self._normalize_command_event(cfg, layout, index, event)
            for index, event in enumerate(events, start=1)
        ]
        self._write_jsonl(
            cfg,
            layout.audit_root / "command_ledger.jsonl",
            command_rows,
        )
        scripts = self._script_hashes(cfg, layout)
        self._write_json(cfg, layout.audit_root / "script_hashes.json", scripts)
        conservative_access = self._conservative_data_access(
            cfg,
            layout,
            command_rows,
        )
        access_path = layout.audit_root / "data_access_ledger.jsonl"
        existing = self._read_jsonl(cfg, access_path) if access_path.exists() else []
        self._write_jsonl(cfg, access_path, [*existing, *conservative_access])
        report = {
            "schema_version": "pit_sandbox_audit.v1",
            "command_count": len(command_rows),
            "command_ledger_hash": _hash_json(command_rows),
            "script_count": len(scripts["files"]),
            "script_hashes_hash": _hash_json(scripts),
            "data_access_count": len(existing) + len(conservative_access),
            "data_access_ledger_hash": _hash_json(
                [*existing, *conservative_access]
            ),
            "before_snapshot_hash": _hash_json(dict(before_snapshot)),
            "after_snapshot_hash": _hash_json(after),
            "profile_hash": layout.profile_hash,
            "profile_contract_hash": layout.profile_contract_hash,
        }
        report["payload_hash"] = _hash_json(report)
        self._write_json(cfg, layout.audit_root / "sandbox_audit.json", report)
        return report

    def cleanup(
        self,
        cfg: V3ProjectConfig,
        layout: V3SandboxLayout,
    ) -> None:
        self.require_config(cfg)
        root = layout.root.resolve()
        if root.parent != Path("/private/tmp") or not root.name.startswith("aqh-v3-"):
            raise V3SandboxError(f"拒绝清理非 v3 sandbox: {root}")
        if root.exists():
            shutil.rmtree(root)
        client_root = layout.client_root.resolve()
        if (
            client_root.parent != Path("/private/tmp")
            or not client_root.name.startswith("aqh-v3-client-")
        ):
            raise V3SandboxError(f"拒绝清理非 v3 client_root: {client_root}")
        if client_root.exists():
            shutil.rmtree(client_root)

    def _render_profile(
        self,
        cfg: V3ProjectConfig,
        *,
        root: Path,
        input_root: Path,
        tools_root: Path,
        scratch_root: Path,
        audit_root: Path,
        client_root: Path,
        auth_file: Path,
        model_cache_file: Path,
        codex_native_executable: Path,
    ) -> tuple[str, str]:
        self.require_config(cfg)
        template_path = cfg.project_root / str(
            cfg.get(cfg, "harness.sandbox.profile_template")
        )
        if not template_path.is_file():
            raise V3SandboxError(f"Seatbelt profile template 不存在: {template_path}")
        template = template_path.read_text(encoding="utf-8")
        template_hash = _hash_bytes(template.encode("utf-8"))
        replacements = {
            "@@WORKSPACE_ROOT@@": root,
            "@@INPUT_ROOT@@": input_root,
            "@@TOOLS_ROOT@@": tools_root,
            "@@SCRATCH_ROOT@@": scratch_root,
            "@@AUDIT_ROOT@@": audit_root,
            "@@CLIENT_ROOT@@": client_root,
            "@@AUTH_FILE@@": auth_file,
            "@@MODEL_CACHE_FILE@@": model_cache_file,
            "@@CODEX_NATIVE_EXECUTABLE@@": codex_native_executable,
        }
        rendered = template
        for placeholder, value in replacements.items():
            rendered = rendered.replace(
                placeholder,
                _seatbelt_escape(str(value.resolve())),
            )
        contract_hash = _hash_json(
            {
                "sandbox_version": cfg.get(cfg, "harness.sandbox.version"),
                "profile_upstream": cfg.get(
                    cfg, "harness.sandbox.profile_upstream"
                ),
                "template_hash": template_hash,
                "architecture": cfg.get(
                    cfg, "harness.sandbox.profile_architecture"
                ),
                "readable_subdirs": cfg.get(
                    cfg, "harness.sandbox.readable_subdirs"
                ),
                "writable_subdirs": cfg.get(
                    cfg, "harness.sandbox.writable_subdirs"
                ),
                "network_policy": cfg.get(
                    cfg, "harness.sandbox.network_policy"
                ),
            }
        )
        return rendered, contract_hash

    def _compile_tool_bundle(
        self,
        cfg: V3ProjectConfig,
        *,
        source: Path,
        target: Path,
    ) -> None:
        """按配置物化可检查源码；隐藏模式仅用于旧身份兼容。"""

        self.require_config(cfg)
        if cfg.get(cfg, "harness.tools.tool_source_visible") is True:
            shutil.copyfile(source, target)
            target.chmod(0o444)
            return
        python = str(cfg.get(cfg, "harness.sandbox.python_command"))
        compiler = (
            "import py_compile,sys; "
            "py_compile.compile(sys.argv[1],cfile=sys.argv[2],"
            "dfile='tools/research_tools.py',doraise=True,"
            "invalidation_mode=py_compile.PycInvalidationMode.CHECKED_HASH)"
        )
        completed = subprocess.run(
            [python, "-c", compiler, str(source), str(target)],
            text=True,
            capture_output=True,
            timeout=60,
            check=False,
        )
        if completed.returncode != 0 or not target.is_file():
            raise V3SandboxError(
                "PIT 工具束编译失败: "
                + str(completed.stderr or "")[-1000:]
            )

    def _resolve_codex_native(self, cfg: V3ProjectConfig) -> Path:
        self.require_config(cfg)
        command = str(cfg.get(cfg, "harness.sandbox.codex_command"))
        launcher_raw = shutil.which(command)
        if launcher_raw is None:
            raise V3SandboxError(f"Codex executable 不在 PATH: {command}")
        launcher = Path(launcher_raw).resolve()
        candidates: list[Path] = []
        if launcher.name == "codex.js" and launcher.parent.name == "bin":
            package_root = launcher.parent.parent
            candidates.extend(
                path.resolve()
                for path in package_root.glob(
                    "node_modules/@openai/codex-darwin-*/vendor/*/bin/codex"
                )
                if path.is_file()
            )
        if launcher.is_file() and launcher.name == "codex" and os.access(launcher, os.X_OK):
            candidates.append(launcher)
        unique = tuple(sorted(set(candidates)))
        if len(unique) != 1:
            raise V3SandboxError(
                f"Codex native executable 必须唯一，实际: {[str(item) for item in unique]}"
            )
        return unique[0]

    def _child_network_denied(
        self,
        cfg: V3ProjectConfig,
        layout: V3SandboxLayout,
    ) -> tuple[bool, dict[str, Any]]:
        self.require_config(cfg)
        server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server.bind(("127.0.0.1", 0))
        server.listen(1)
        server.settimeout(2.0)
        port = int(server.getsockname()[1])
        accepted: list[bool] = []

        def accept_once() -> None:
            try:
                connection, _ = server.accept()
            except (OSError, TimeoutError):
                accepted.append(False)
                return
            connection.close()
            accepted.append(True)

        worker = threading.Thread(target=accept_once, daemon=True)
        worker.start()
        python = str(cfg.get(cfg, "harness.sandbox.python_command"))
        probe = [
            python,
            "-c",
            (
                "import socket; "
                f"s=socket.create_connection(('127.0.0.1',{port}),1); s.close()"
            ),
        ]
        completed = self._run_outer(cfg, layout, probe)
        worker.join(timeout=3.0)
        server.close()
        connected = bool(accepted and accepted[0])
        passed = completed.returncode != 0 and not connected
        return passed, {
            "argv": probe,
            "expected_success": False,
            "exit_code": completed.returncode,
            "listener_connected": connected,
            "stdout_hash": _hash_bytes(completed.stdout.encode("utf-8")),
            "stderr_hash": _hash_bytes(completed.stderr.encode("utf-8")),
        }

    def _run_outer(
        self,
        cfg: V3ProjectConfig,
        layout: V3SandboxLayout,
        command: Sequence[str],
    ) -> subprocess.CompletedProcess[str]:
        self.require_config(cfg)
        return subprocess.run(
            self.outer_command(cfg, layout, command),
            cwd=layout.root,
            env=self.runtime_environment(cfg, layout),
            text=True,
            capture_output=True,
            timeout=int(cfg.get(cfg, "harness.sandbox.max_command_seconds")),
            check=False,
        )

    def _normalize_command_event(
        self,
        cfg: V3ProjectConfig,
        layout: V3SandboxLayout,
        sequence: int,
        event: Mapping[str, Any],
    ) -> dict[str, Any]:
        self.require_config(cfg)
        argv = event.get("argv", event.get("command"))
        if isinstance(argv, str):
            argv_list = shlex.split(argv)
        elif isinstance(argv, list) and all(isinstance(item, str) for item in argv):
            argv_list = list(argv)
        else:
            raise V3SandboxError(f"command event #{sequence} 缺 argv")
        raw_cwd = Path(str(event.get("cwd") or "."))
        cwd = (
            raw_cwd.resolve()
            if raw_cwd.is_absolute()
            else (layout.root / raw_cwd).resolve()
        )
        if cwd != layout.root and layout.root not in cwd.parents:
            raise V3SandboxError(f"command event cwd 越界: {cwd}")
        stdout = str(event.get("stdout") or "")
        stderr = str(event.get("stderr") or "")
        stdout_hash = str(event.get("stdout_hash") or _hash_bytes(stdout.encode("utf-8")))
        stderr_hash = str(event.get("stderr_hash") or _hash_bytes(stderr.encode("utf-8")))
        if re.fullmatch(r"[0-9a-f]{64}", stdout_hash) is None:
            raise V3SandboxError(f"command event #{sequence} stdout_hash 非法")
        if re.fullmatch(r"[0-9a-f]{64}", stderr_hash) is None:
            raise V3SandboxError(f"command event #{sequence} stderr_hash 非法")
        return {
            "schema_version": "v3_command_event.v1",
            "sequence": sequence,
            "argv": argv_list,
            "cwd": str(cwd.relative_to(layout.root) or "."),
            "started_at": str(event.get("started_at") or "unknown"),
            "ended_at": str(event.get("ended_at") or "unknown"),
            "exit_code": int(event.get("exit_code", 0)),
            "stdout_hash": stdout_hash,
            "stderr_hash": stderr_hash,
            "input_manifest_hash": layout.input_manifest_hash,
            "output_snapshot_hash": _hash_json(
                self._file_manifest(
                    cfg,
                    layout.root,
                    roots=(layout.scratch_root, layout.audit_root),
                )
            ),
        }

    def _script_hashes(
        self,
        cfg: V3ProjectConfig,
        layout: V3SandboxLayout,
    ) -> dict[str, Any]:
        self.require_config(cfg)
        max_bytes = int(cfg.get(cfg, "harness.sandbox.max_script_bytes"))
        files = []
        for path in sorted(layout.scratch_root.rglob("*.py")):
            content = path.read_bytes()
            if len(content) > max_bytes:
                raise V3SandboxError(f"Python 脚本超过大小上限: {path}")
            files.append(
                {
                    "path": str(path.relative_to(layout.root)),
                    "size_bytes": len(content),
                    "sha256": _hash_bytes(content),
                }
            )
        return {"schema_version": "v3_script_hashes.v1", "files": files}

    def _conservative_data_access(
        self,
        cfg: V3ProjectConfig,
        layout: V3SandboxLayout,
        command_rows: Sequence[Mapping[str, Any]],
    ) -> list[dict[str, Any]]:
        self.require_config(cfg)
        if not command_rows:
            return []
        files = self._file_manifest(cfg, layout.root, roots=(layout.input_root,))
        result = []
        for event in command_rows:
            for row in files:
                logical = str(row["path"]).split("/", 2)
                result.append(
                    {
                        "schema_version": "v3_data_access_event.v1",
                        "access_mode": "conservative_command_scope",
                        "command_sequence": event["sequence"],
                        "logical_table": logical[1] if len(logical) > 1 else "input",
                        "pit_upper_bound": layout.pit_upper_bound,
                        "input_path": row["path"],
                        "input_hash": row["sha256"],
                        "row_count": row.get("row_count"),
                        "payload_hash": row["sha256"],
                    }
                )
        return result

    def _file_manifest(
        self,
        cfg: V3ProjectConfig,
        root: Path,
        *,
        roots: Sequence[Path],
    ) -> list[dict[str, Any]]:
        self.require_config(cfg)
        rows = []
        for selected_root in roots:
            for path in sorted(selected_root.rglob("*")):
                if not path.is_file():
                    continue
                content = path.read_bytes()
                row_count = None
                if path.suffix == ".jsonl":
                    row_count = len(
                        [line for line in content.splitlines() if line.strip()]
                    )
                elif path.suffix == ".json":
                    try:
                        value = json.loads(content.decode("utf-8"))
                    except json.JSONDecodeError:
                        value = None
                    if isinstance(value, list):
                        row_count = len(value)
                    elif isinstance(value, dict):
                        records = value.get("records", value.get("rows"))
                        if isinstance(records, list):
                            row_count = len(records)
                rows.append(
                    {
                        "path": str(path.relative_to(root)),
                        "size_bytes": len(content),
                        "sha256": _hash_bytes(content),
                        "row_count": row_count,
                    }
                )
        return rows

    def _write_json(
        self,
        cfg: V3ProjectConfig,
        path: Path,
        value: Any,
    ) -> None:
        self.require_config(cfg)
        self._write_bytes(
            cfg,
            path,
            (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode(
                "utf-8"
            ),
        )

    def _write_jsonl(
        self,
        cfg: V3ProjectConfig,
        path: Path,
        values: Sequence[Mapping[str, Any]],
    ) -> None:
        self.require_config(cfg)
        content = "".join(_canonical_json(value) + "\n" for value in values)
        self._write_bytes(cfg, path, content.encode("utf-8"))

    def _read_jsonl(
        self,
        cfg: V3ProjectConfig,
        path: Path,
    ) -> list[dict[str, Any]]:
        self.require_config(cfg)
        rows = []
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            value = json.loads(line)
            if not isinstance(value, dict):
                raise V3SandboxError(f"JSONL 行不是 object: {path}")
            rows.append(value)
        return rows

    def _write_text(
        self,
        cfg: V3ProjectConfig,
        path: Path,
        value: str,
    ) -> None:
        self.require_config(cfg)
        self._write_bytes(cfg, path, value.encode("utf-8"))

    def _write_bytes(
        self,
        cfg: V3ProjectConfig,
        path: Path,
        value: bytes,
    ) -> None:
        self.require_config(cfg)
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
        try:
            with temp.open("wb") as handle:
                handle.write(value)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp, path)
        finally:
            if temp.exists():
                temp.unlink()

    def _safe_component(
        self,
        cfg: V3ProjectConfig,
        value: str,
        label: str,
    ) -> str:
        self.require_config(cfg)
        rendered = re.sub(r"[^a-zA-Z0-9_-]+", "-", str(value)).strip("-")
        if not rendered:
            raise V3SandboxError(f"{label} 无法生成安全路径分量")
        return rendered[:48]
