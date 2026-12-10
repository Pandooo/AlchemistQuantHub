"""真实 Luna/Sol canary：验证模型、effort、schema、sandbox 与分层计算图。"""

from __future__ import annotations

import hashlib
import json
import os
import re
import threading
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from quant_core.data.adapter.cache_writer import CacheWriter

from .v3_backward import V3BackwardWorkflow
from .v3_config import V3ConfigBound, V3ProjectConfig
from .v3_fixture import build_v3_fixture_inputs
from .v3_loss import V3EmbeddingProvider, V3LossEngine
from .v3_prompt import V3PromptCompiler
from .v3_runtime import V3CodexRuntime
from .v3_sandbox import V3PitSandbox
from .v3_schema import V3NativeSchemaCompiler
from .v3_types import V3PromptState
from .v3_workflow import V3ForwardWorkflow


class V3CanaryError(RuntimeError):
    """真实 canary 身份、模型调用、合同或持久化失败。"""


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def _hash_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _hash_json(value: Any) -> str:
    return _hash_bytes(_canonical_json(value).encode("utf-8"))


def _require_sha256(value: str, *, label: str) -> str:
    rendered = str(value)
    if re.fullmatch(r"[0-9a-f]{64}", rendered) is None:
        raise V3CanaryError(f"{label} 必须为小写 SHA256")
    return rendered


def _atomic_json(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    content = (
        json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            indent=2,
            allow_nan=False,
        )
        + "\n"
    ).encode("utf-8")
    temporary = path.with_name(
        f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp"
    )
    try:
        with temporary.open("wb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
        directory = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        temporary.unlink(missing_ok=True)


@dataclass(frozen=True)
class V3CanaryResult:
    report: dict[str, Any]
    report_path: Path
    report_hash: str


class V3RealCanaryRunner(V3ConfigBound):
    """以合成 PIT 输入真实执行 13 Forward + 13 diagnostic Backward。"""

    def __init__(self, cfg: V3ProjectConfig) -> None:
        super().__init__(cfg)
        artifact = cfg.get(cfg, "runtime.artifacts")
        self._writer = CacheWriter(
            str(artifact["user"]),
            str(artifact["module"]),
            str(artifact["name"]),
        )

    def run(
        self,
        cfg: V3ProjectConfig,
        *,
        prompt_state: V3PromptState,
        embedder: V3EmbeddingProvider,
        fixture_report: Mapping[str, Any],
        rule_migration_manifest_hash: str,
    ) -> V3CanaryResult:
        self.require_config(cfg)
        if cfg.get(cfg, "canary.use_fixture_inputs") is not True:
            raise V3CanaryError("真实 canary 必须使用隔离合成输入")
        if cfg.get(cfg, "canary.backward_diagnostic_only") is not True:
            raise V3CanaryError("真实 canary Backward 必须 diagnostic_only")
        if cfg.get(cfg, "canary.prompt_checkpoint_write_allowed") is not False:
            raise V3CanaryError("真实 canary 禁止写 Prompt checkpoint")
        if fixture_report.get("status") != "V3_FIXTURE_PASSED":
            raise V3CanaryError("28 门 fixture 未通过，禁止真实 canary")
        fixture_hash = _require_sha256(
            str(fixture_report.get("report_hash") or ""),
            label="fixture_report.report_hash",
        )
        migration_hash = _require_sha256(
            rule_migration_manifest_hash,
            label="rule_migration_manifest_hash",
        )
        V3PromptCompiler(cfg).validate_state(cfg, prompt_state)

        inputs = build_v3_fixture_inputs(cfg)
        public_input = replace(
            inputs.public_input,
            window=replace(
                inputs.public_input.window,
                phase="validation",
                backward_mode="diagnostic_only",
            ),
        )
        sandbox = V3PitSandbox(cfg)
        schemas = V3NativeSchemaCompiler(cfg)
        runtime = V3CodexRuntime(
            cfg,
            sandbox=sandbox,
            schema_compiler=schemas,
        )
        run_identity = (
            f"v3-real-canary-{cfg.config_hash}-{prompt_state.context_hash[:16]}"
        )
        forward = V3ForwardWorkflow(
            cfg,
            sandbox=sandbox,
            schemas=schemas,
            runtime=runtime,
        ).run(
            cfg,
            run_identity=run_identity,
            prompt_state=prompt_state,
            public_input=public_input,
            evidence_table=inputs.evidence_table,
            pit_market_snapshot=inputs.pit_market_snapshot,
        )
        rich_loss = V3LossEngine(cfg).evaluate(
            cfg,
            forward=forward,
            teacher=inputs.teacher,
            embedder=embedder,
        )
        backward = V3BackwardWorkflow(
            cfg,
            sandbox=sandbox,
            schemas=schemas,
            runtime=runtime,
        ).run(
            cfg,
            run_identity=run_identity,
            prompt_state=prompt_state,
            forward=forward,
            teacher=inputs.teacher,
            rich_loss=rich_loss,
            embedder=embedder,
            diagnostic_only=True,
        )
        forward_rows = tuple(dict(item) for item in forward.invocation_summaries)
        backward_rows = tuple(
            dict(item) for item in backward.invocation_summaries
        )
        all_rows = (*forward_rows, *backward_rows)
        expected_total = int(cfg.get(cfg, "canary.expected_logical_call_count"))
        if len(all_rows) != expected_total:
            raise V3CanaryError(
                f"真实 canary 调用数漂移: {len(all_rows)} != {expected_total}"
            )

        checks = self._checks(
            cfg,
            prompt_state=prompt_state,
            forward=forward,
            backward=backward,
            forward_rows=forward_rows,
            backward_rows=backward_rows,
        )
        failed = sorted(name for name, passed in checks.items() if not passed)
        stable_invocations = [self._stable_invocation(cfg, row) for row in all_rows]
        core = {
            "schema_version": str(cfg.get(cfg, "canary.schema_version")),
            "config_hash": cfg.config_hash,
            "run_identity": run_identity,
            "fixture_report_hash": fixture_hash,
            "sandbox_canary_hash": str(fixture_report["sandbox_canary_hash"]),
            "rule_migration_manifest_hash": migration_hash,
            "prompt_context_hash": prompt_state.context_hash,
            "model_contract": {
                role: {
                    "executor": str(cfg.get(cfg, f"models.{role}.executor")),
                    "model": str(cfg.get(cfg, f"models.{role}.model")),
                    "reasoning_effort": str(
                        cfg.get(cfg, f"models.{role}.reasoning_effort")
                    ),
                }
                for role in (
                    "workflow",
                    "alpha",
                    "beta",
                    "backward",
                    "rule_fusion",
                )
            },
            "checks": checks,
            "failed_checks": failed,
            "forward": {
                "logical_call_count": forward.logical_call_count,
                "barrier_concurrency": [
                    item.max_observed_concurrency
                    for item in forward.barrier_traces
                ],
                "output_hash": forward.output_hash,
            },
            "backward": {
                "logical_call_count": backward.logical_call_count,
                "barrier_concurrency": [
                    item.max_observed_concurrency
                    for item in backward.barrier_traces
                ],
                "diagnostic_only": backward.diagnostic_only,
                "applied_patch_count": backward.applied_patch_count,
                "gate_status": backward.gate_report["overall_status"],
                "output_hash": backward.output_hash,
            },
            "rich_loss_payload_hash": rich_loss.payload_hash,
            "invocations": stable_invocations,
            "status": "V3_REAL_CANARY_PASSED" if not failed else "V3_REAL_CANARY_FAILED",
            "formal_training_started": False,
            "prompt_checkpoint_written": False,
        }
        report_hash = _hash_json(core)
        report = {**core, "report_hash": report_hash}
        output = self.output_path(cfg)
        if output.is_file():
            existing = json.loads(output.read_text(encoding="utf-8"))
            if existing != report:
                raise V3CanaryError(
                    "同 config 既有真实 canary 与恢复结果不一致"
                )
        else:
            _atomic_json(output, report)
        if failed:
            raise V3CanaryError(f"真实 canary 未通过: {failed}")
        return V3CanaryResult(
            report=report,
            report_path=output,
            report_hash=report_hash,
        )

    def output_path(self, cfg: V3ProjectConfig) -> Path:
        self.require_config(cfg)
        filename = str(cfg.get(cfg, "canary.output_filename"))
        if Path(filename).name != filename:
            raise V3CanaryError("canary.output_filename 非安全文件名")
        return self._writer.root / "canary" / cfg.config_hash / filename

    def _checks(
        self,
        cfg: V3ProjectConfig,
        *,
        prompt_state: V3PromptState,
        forward: Any,
        backward: Any,
        forward_rows: tuple[dict[str, Any], ...],
        backward_rows: tuple[dict[str, Any], ...],
    ) -> dict[str, bool]:
        self.require_config(cfg)
        forward_roles = Counter(str(row["model_role"]) for row in forward_rows)
        forward_models = all(
            row["model"] == cfg.get(cfg, f"models.{row['model_role']}.model")
            and row["reasoning_effort"]
            == cfg.get(cfg, f"models.{row['model_role']}.reasoning_effort")
            for row in forward_rows
        )
        backward_patch_rows = tuple(
            row for row in backward_rows if row["model_role"] == "backward"
        )
        rule_fusion_rows = tuple(
            row for row in backward_rows if row["model_role"] == "rule_fusion"
        )
        backward_models = all(
            row["model"] == cfg.get(cfg, "models.backward.model")
            and row["reasoning_effort"]
            == cfg.get(cfg, "models.backward.reasoning_effort")
            for row in backward_patch_rows
        )
        rule_fusion_models = all(
            row["model"] == cfg.get(cfg, "models.rule_fusion.model")
            and row["reasoning_effort"]
            == cfg.get(cfg, "models.rule_fusion.reasoning_effort")
            for row in rule_fusion_rows
        )
        schema_closed = all(
            re.fullmatch(r"[0-9a-f]{64}", str(row["output_schema_hash"]))
            and re.fullmatch(
                r"[0-9a-f]{64}",
                str(row["native_output_schema_hash"]),
            )
            and re.fullmatch(r"[0-9a-f]{64}", str(row["response_hash"]))
            for row in (*forward_rows, *backward_rows)
        )
        sandbox_closed = all(
            re.fullmatch(
                r"[0-9a-f]{64}",
                str(row["sandbox_profile_contract_hash"]),
            )
            and re.fullmatch(
                r"[0-9a-f]{64}",
                str(row["sandbox_input_manifest_hash"]),
            )
            and re.fullmatch(
                r"[0-9a-f]{64}",
                str(row["sandbox_audit_hash"]),
            )
            for row in (*forward_rows, *backward_rows)
        )
        backward_node_counts = Counter(
            "beta"
            if row["node_id"].startswith("beta_")
            else "alpha"
            if row["node_id"].startswith("alpha_")
            else "workflow"
            for row in backward_patch_rows
        )
        return {
            "forward_role_counts": forward_roles
            == {"workflow": 8, "alpha": 4, "beta": 1},
            "forward_luna_model_and_effort": forward_models,
            "backward_sol_model_and_effort": backward_models,
            "rule_fusion_luna_model_and_effort": rule_fusion_models,
            "backward_node_counts": backward_node_counts
            == {"beta": 1, "alpha": 4, "workflow": 8},
            "rule_fusion_node_count": len(rule_fusion_rows) == 13,
            "native_schema_and_response_hashes": schema_closed,
            "dynamic_reference_contract_validated": not (
                forward.fusion.model_visible_payload().get("source_node_id")
            )
            and len(forward.beta_output.conflicts) == 4,
            "sandbox_audit_closed": sandbox_closed,
            "forward_barrier_8_4_1": tuple(
                item.max_observed_concurrency for item in forward.barrier_traces
            )
            == (8, 4, 1),
            "backward_barrier_1_4_8_then_rule_fusion_13": tuple(
                item.max_observed_concurrency for item in backward.barrier_traces
            )
            == (1, 4, 8, 13),
            "diagnostic_prompt_unchanged": backward.diagnostic_only
            and backward.applied_patch_count == 0
            and backward.prompt_start_hash == backward.prompt_end_hash
            and backward.prompt_end_hash == prompt_state.context_hash,
            "all_node_tool_use_audited_without_fixed_cap": (
                cfg.get(cfg, "harness.sandbox.command_count_policy")
                == "observe_only"
                and cfg.get(cfg, "harness.sandbox.hard_command_count_limit")
                is None
                and all(
                    0 <= int(row["command_count"])
                    for row in (*forward_rows, *backward_rows)
                )
            ),
            "executor_is_codex": all(
                row["executor"] == "codex"
                for row in (*forward_rows, *backward_rows)
            ),
        }

    def _stable_invocation(
        self,
        cfg: V3ProjectConfig,
        row: Mapping[str, Any],
    ) -> dict[str, Any]:
        self.require_config(cfg)
        fields = (
            "call_id",
            "node_id",
            "model_role",
            "model",
            "reasoning_effort",
            "cli_version",
            "config_hash",
            "request_hash",
            "system_prompt_hash",
            "output_schema_hash",
            "native_output_schema_hash",
            "response_hash",
            "command_contract_hash",
            "sandbox_profile_contract_hash",
            "sandbox_input_manifest_hash",
            "event_ledger_hash",
            "sandbox_audit_hash",
            "attempt_count",
            "command_count",
            "executor",
        )
        return {field: row[field] for field in fields}
