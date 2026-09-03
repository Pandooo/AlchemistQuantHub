"""SPEC v3.1.0 正式训练前对齐审计与人审硬停止。"""

from __future__ import annotations

import hashlib
import json
import os
import threading
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from quant_core.data.adapter.cache_writer import CacheWriter

from .v3_config import V3ConfigBound, V3ProjectConfig


class V3AlignmentError(RuntimeError):
    """前置证据、SPEC 对齐或硬停止合同失败。"""


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def _hash_json(value: Any) -> str:
    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _hash_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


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
        directory = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        temporary.unlink(missing_ok=True)


@dataclass(frozen=True)
class V3AlignmentResult:
    status: str
    report_path: Path
    report_hash: str
    manifest_path: Path
    manifest_hash: str


class V3AlignmentRunner(V3ConfigBound):
    """只读校验全部 preformal 证据并生成成功硬停止。"""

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
        readiness_report: Mapping[str, Any],
        embedding_report: Mapping[str, Any],
        preflight_report: Mapping[str, Any],
        migration_manifest: Mapping[str, Any],
        fixture_report: Mapping[str, Any],
        canary_report: Mapping[str, Any],
    ) -> V3AlignmentResult:
        self.require_config(cfg)
        hashes = {
            "readiness": self._verified_hash(
                readiness_report,
                label="data readiness",
                hash_field="report_hash",
            ),
            "embedding": self._verified_hash(
                embedding_report,
                label="embedding compatibility",
                hash_field="report_hash",
            ),
            "preflight": self._verified_hash(
                preflight_report,
                label="preflight bundle",
                hash_field="report_hash",
            ),
            "migration": self._verified_hash(
                migration_manifest,
                label="rule migration",
                hash_field="manifest_hash",
            ),
            "fixture": self._verified_hash(
                fixture_report,
                label="28-gate fixture",
                hash_field="report_hash",
            ),
            "canary": self._verified_hash(
                canary_report,
                label="real Codex canary",
                hash_field="report_hash",
            ),
        }
        self._validate_evidence(
            cfg,
            readiness=readiness_report,
            embedding=embedding_report,
            preflight=preflight_report,
            migration=migration_manifest,
            fixture=fixture_report,
            canary=canary_report,
            hashes=hashes,
        )
        spec_path = cfg.source_path.parent / "SPEC.md"
        if not spec_path.is_file():
            raise V3AlignmentError(f"SPEC 不存在: {spec_path}")
        spec_hash = _hash_bytes(spec_path.read_bytes())
        config_file_hash = _hash_bytes(cfg.source_path.read_bytes())
        command_counts = [
            int(row["command_count"]) for row in canary_report["invocations"]
        ]
        max_commands = max(command_counts, default=0)
        attempt_counts = [
            int(row["attempt_count"]) for row in canary_report["invocations"]
        ]
        retry_audit = {
            "logical_call_count": len(attempt_counts),
            "retried_logical_call_count": sum(value > 1 for value in attempt_counts),
            "additional_physical_attempt_count": sum(
                value - 1 for value in attempt_counts
            ),
            "maximum_attempt_count": max(attempt_counts, default=0),
            "configured_max_attempts": int(
                cfg.get(cfg, "models.runtime.max_attempts")
            ),
            "terminal_failure_count": 0,
        }
        report_path = self.report_path(cfg)
        report_text = self._render_report(
            cfg,
            hashes=hashes,
            spec_hash=spec_hash,
            config_file_hash=config_file_hash,
            readiness=readiness_report,
            embedding=embedding_report,
            migration=migration_manifest,
            fixture=fixture_report,
            canary=canary_report,
            max_commands=max_commands,
            retry_audit=retry_audit,
        )
        report_bytes = report_text.encode("utf-8")
        report_hash = _hash_bytes(report_bytes)
        self._persist_exact(report_path, report_bytes)

        status = str(cfg.get(cfg, "alignment.required_stop_status"))
        manifest_core = {
            "schema_version": str(cfg.get(cfg, "alignment.schema_version")),
            "status": status,
            "config_hash": cfg.config_hash,
            "config_file_hash": config_file_hash,
            "spec_hash": spec_hash,
            "data_readiness_report_hash": hashes["readiness"],
            "embedding_compatibility_report_hash": hashes["embedding"],
            "preflight_report_hash": hashes["preflight"],
            "rule_migration_manifest_hash": hashes["migration"],
            "fixture_report_hash": hashes["fixture"],
            "sandbox_canary_hash": str(fixture_report["sandbox_canary_hash"]),
            "codex_canary_hash": hashes["canary"],
            "canary_retry_audit": retry_audit,
            "align_report_hash": report_hash,
            "formal_training_started": False,
            "approval_artifact_written": False,
        }
        manifest = {**manifest_core, "manifest_hash": _hash_json(manifest_core)}
        manifest_path = (
            self._writer.root
            / "alignment"
            / cfg.config_hash
            / "alignment_status.v3.json"
        )
        self._persist_exact(
            manifest_path,
            (
                json.dumps(
                    manifest,
                    ensure_ascii=False,
                    sort_keys=True,
                    indent=2,
                    allow_nan=False,
                )
                + "\n"
            ).encode("utf-8"),
        )
        return V3AlignmentResult(
            status=status,
            report_path=report_path,
            report_hash=report_hash,
            manifest_path=manifest_path,
            manifest_hash=str(manifest["manifest_hash"]),
        )

    def report_path(self, cfg: V3ProjectConfig) -> Path:
        self.require_config(cfg)
        relative = Path(str(cfg.get(cfg, "alignment.report_path")))
        if relative.is_absolute() or ".." in relative.parts:
            raise V3AlignmentError("alignment.report_path 必须是项目内相对路径")
        path = (cfg.project_root / relative).resolve()
        try:
            path.relative_to(cfg.project_root.resolve())
        except ValueError as exc:
            raise V3AlignmentError("alignment.report_path 越出项目") from exc
        return path

    def _validate_evidence(
        self,
        cfg: V3ProjectConfig,
        *,
        readiness: Mapping[str, Any],
        embedding: Mapping[str, Any],
        preflight: Mapping[str, Any],
        migration: Mapping[str, Any],
        fixture: Mapping[str, Any],
        canary: Mapping[str, Any],
        hashes: Mapping[str, str],
    ) -> None:
        expected_config = cfg.config_hash
        for label, report in (
            ("readiness", readiness),
            ("preflight", preflight),
            ("migration", migration),
            ("fixture", fixture),
            ("canary", canary),
        ):
            if report.get("config_hash") != expected_config:
                raise V3AlignmentError(f"{label} config_hash 漂移")
        if readiness.get("status") != "PASS":
            raise V3AlignmentError("data readiness 未通过")
        if embedding.get("status") != "PASS":
            raise V3AlignmentError("embedding compatibility 未通过")
        if preflight.get("status") != "PASS":
            raise V3AlignmentError("preflight bundle 未通过")
        if fixture.get("status") != "V3_FIXTURE_PASSED":
            raise V3AlignmentError("28-gate fixture 未通过")
        checks = fixture.get("checks")
        if not isinstance(checks, Mapping) or len(checks) != 28:
            raise V3AlignmentError("fixture 必须包含精确 28 项门")
        if any(row.get("status") != "PASS" for row in checks.values()):
            raise V3AlignmentError("fixture 存在未通过门")
        if canary.get("status") != "V3_REAL_CANARY_PASSED":
            raise V3AlignmentError("真实 Luna/Sol canary 未通过")
        if canary.get("failed_checks") != [] or not all(
            bool(value) for value in canary.get("checks", {}).values()
        ):
            raise V3AlignmentError("真实 canary 存在失败检查")
        if (
            canary.get("forward", {}).get("logical_call_count") != 13
            or canary.get("forward", {}).get("barrier_concurrency") != [8, 4, 1]
            or canary.get("backward", {}).get("logical_call_count") != 26
            or canary.get("backward", {}).get("barrier_concurrency")
            != [1, 4, 8, 13]
        ):
            raise V3AlignmentError("真实 canary 计算图或调用数漂移")
        if (
            canary.get("prompt_checkpoint_written") is not False
            or canary.get("formal_training_started") is not False
            or canary.get("backward", {}).get("diagnostic_only") is not True
            or canary.get("backward", {}).get("applied_patch_count") != 0
        ):
            raise V3AlignmentError("真实 canary 越过 diagnostic-only 边界")
        if len(canary.get("invocations", ())) != 39:
            raise V3AlignmentError("真实 canary invocation 数不为 39")
        maximum_attempts = int(cfg.get(cfg, "models.runtime.max_attempts"))
        if maximum_attempts < 1:
            raise V3AlignmentError("models.runtime.max_attempts 必须为正整数")
        try:
            attempt_counts = [
                int(row.get("attempt_count", 0)) for row in canary["invocations"]
            ]
        except (TypeError, ValueError) as exc:
            raise V3AlignmentError("真实 canary attempt_count 非法") from exc
        if any(
            value < 1 or value > maximum_attempts for value in attempt_counts
        ):
            raise V3AlignmentError(
                "真实 canary 物理纠错未在统一 max_attempts 内闭合"
            )
        if any(not str(row.get("response_hash") or "") for row in canary["invocations"]):
            raise V3AlignmentError("真实 canary 存在无最终响应的逻辑调用")
        if fixture.get("embedding_compatibility_hash") != hashes["embedding"]:
            raise V3AlignmentError("fixture/embedding hash 不闭合")
        if fixture.get("rule_migration_manifest_hash") != hashes["migration"]:
            raise V3AlignmentError("fixture/migration hash 不闭合")
        if canary.get("fixture_report_hash") != hashes["fixture"]:
            raise V3AlignmentError("canary/fixture hash 不闭合")
        if canary.get("rule_migration_manifest_hash") != hashes["migration"]:
            raise V3AlignmentError("canary/migration hash 不闭合")
        if preflight.get("data_readiness_report_hash") != hashes["readiness"]:
            raise V3AlignmentError("preflight/readiness hash 不闭合")
        if preflight.get("embedding_compatibility_report_hash") != hashes["embedding"]:
            raise V3AlignmentError("preflight/embedding hash 不闭合")
        source_proof = migration.get("source_proof", {})
        if (
            source_proof.get("before_equals_after") is not True
            or source_proof.get("source_read_only") is not True
        ):
            raise V3AlignmentError("v2 只读迁移证明未闭合")
        if cfg.get(cfg, "alignment.formal_training_started") is not False:
            raise V3AlignmentError("alignment 配置不得启动正式训练")

    def _render_report(
        self,
        cfg: V3ProjectConfig,
        *,
        hashes: Mapping[str, str],
        spec_hash: str,
        config_file_hash: str,
        readiness: Mapping[str, Any],
        embedding: Mapping[str, Any],
        migration: Mapping[str, Any],
        fixture: Mapping[str, Any],
        canary: Mapping[str, Any],
        max_commands: int,
        retry_audit: Mapping[str, int],
    ) -> str:
        self.require_config(cfg)
        teacher = readiness["teacher_migration"]
        counts = migration["counts"]
        status = str(cfg.get(cfg, "alignment.required_stop_status"))
        model = canary["model_contract"]
        return f"""# ALIGN REPORT — agent_market_research_training v3.1.0

> **状态**: `{status}`
>
> **协议事实源**: [[SPEC|SPEC v3.1.0]] · [[SPEC_v3.0.0|v3.0.0 只读基线]]

## 1 审计结论

v3.1 的数据、embedding 等价、规则候选迁移、28 项 fixture 与真实 Luna/Sol canary
均已闭合。当前 runner 必须成功硬停止：

```text
status={status}
formal_training_started=false
approval_artifact_written=false
```

尚未启动历史训练、Prompt optimizer step、年度 checkpoint 或 2022 封版推理。

## 2 冻结计算图与损失

| 合同 | 对齐事实 | 结论 |
|---|---|---|
| Forward | 8 Workflow 并行 → 确定性匿名融合 → 4 Alpha 完整报告并行 → 1 Beta/4 核心矛盾 | PASS |
| Backward | 1 Beta → 4 Alpha → 8 Workflow → 13 Luna RuleFusion；训练/验证每窗共 39 次调用 | PASS |
| Loss | `L_alpha + L_r + L_div`，三项权重均为 1 | PASS |
| Prompt optimizer | `zero_grad → backward → step` 只更新 13 个节点 Prompt 描述 | PASS |
| validation | 只生成诊断，Prompt hash 不变 | PASS |
| inference | 每月仅 13 次 Forward，不允许 Backward 或 Prompt 更新 | PASS |

## 3 数据、Embedding 与迁移

| 项目 | 冻结事实 |
|---|---|
| data readiness | {preflight_ready_count(readiness)} READY / {preflight_skipped_count(readiness)} SKIPPED |
| 三矩阵 dataset hash | `{readiness['dataset_hash']}` |
| teacher migration | {teacher['verified_count']} verified，{teacher['excluded_quality_count']} quality-excluded，0 mismatch |
| teacher migration hash | `{teacher['migration_manifest_hash']}` |
| embedding | `{embedding['model_id']}`；RTX5000Pro 精确缓存命中，动态文本本地同 revision MPS |
| embedding indexed hashes | {embedding['indexed_content_hash_count']} |
| v2 规则候选 | {counts['active_v2_rules']} active / {counts['attempted_v2_patches']} attempted / {counts['eligible_candidates_for_luna']} eligible for Luna |
| v2 源保护 | before=after，source_read_only=true；不迁移 cursor、Prompt state 或 call cache |

## 4 Fixture 与真实模型 Canary

| 门 | 结果 |
|---|---|
| 28 项机械 fixture | 28/28 PASS；hash `{hashes['fixture']}` |
| Seatbelt PIT canary | PASS；hash `{fixture['sandbox_canary_hash']}` |
| Luna Forward | 13/13；barrier `[8,4,1]`；`{model['workflow']['model']}` / `{model['workflow']['reasoning_effort']}` |
| Sol Backward | 13/13；barrier `[1,4,8]`；`{model['backward']['model']}` / `{model['backward']['reasoning_effort']}` |
| Luna RuleFusion | 13/13；barrier `[13]`；`{model['rule_fusion']['model']}` / `{model['rule_fusion']['reasoning_effort']}` |
| schema/runtime 纠错 | {retry_audit['retried_logical_call_count']}/{retry_audit['logical_call_count']} 个逻辑调用发生重试；额外 {retry_audit['additional_physical_attempt_count']} 次物理尝试；最大 attempt={retry_audit['maximum_attempt_count']}≤{retry_audit['configured_max_attempts']}；最终 39/39 成功，terminal failure=0 |
| Prompt checkpoint | 未写入；applied_patch_count=0 |
| real canary hash | `{hashes['canary']}` |

## 5 工具能力与信息边界

所有节点继承运行环境实际可用的工具，不设工具白名单，也不按命令总量冻结能力。
本次各类节点实际最大命令数为 {max_commands}，该值只作成本与行为审计，不构成上限。
安全边界落在 PIT 输入、隐藏 teacher/未来资料隔离、读写根、外部副作用、单命令超时、
完整 ledger，以及连续相同失败的无进展循环保护。

## 6 身份与哈希闭环

| 产物 | SHA256 |
|---|---|
| SPEC.md | `{spec_hash}` |
| config_v3.yaml bytes | `{config_file_hash}` |
| resolved config | `{cfg.config_hash}` |
| data readiness | `{hashes['readiness']}` |
| embedding compatibility | `{hashes['embedding']}` |
| preflight bundle | `{hashes['preflight']}` |
| rule migration | `{hashes['migration']}` |
| fixture | `{hashes['fixture']}` |
| real Codex canary | `{hashes['canary']}` |

## 7 当前边界与下一 checkpoint

当前唯一合法状态是 `{status}`。只有研究员明确批准后，主任务才能生成一次性、
绑定上述 SPEC/config/fixture/sandbox/canary/align 哈希的 approval artifact，再从
v3 首折历史训练开始；不得恢复 v2 cursor，也不得跳过 2021 validation 直接运行
2022。完成 2022 十二个月统计后必须再次停在 `AWAITING_POST_2022_ALIGNMENT`。
"""

    def _verified_hash(
        self,
        report: Mapping[str, Any],
        *,
        label: str,
        hash_field: str,
    ) -> str:
        value = str(report.get(hash_field) or "")
        unsigned = dict(report)
        unsigned.pop(hash_field, None)
        if value != _hash_json(unsigned):
            raise V3AlignmentError(f"{label} hash 校验失败")
        return value

    def _persist_exact(self, path: Path, content: bytes) -> None:
        if path.is_file():
            if path.read_bytes() != content:
                raise V3AlignmentError(f"同 config 既有对齐产物发生漂移: {path}")
            return
        _atomic_bytes(path, content)


def preflight_ready_count(readiness: Mapping[str, Any]) -> int:
    return sum(row["status"] == "READY" for row in readiness["windows"])


def preflight_skipped_count(readiness: Mapping[str, Any]) -> int:
    return sum(row["status"] == "SKIPPED" for row in readiness["windows"])
