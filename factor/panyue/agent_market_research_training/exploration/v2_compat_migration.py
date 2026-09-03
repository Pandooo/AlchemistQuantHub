"""v2.0→v2.1 已提交 Prompt 状态与 loss 量纲的确定性兼容迁移。"""

from __future__ import annotations

import copy
import hashlib
import json
import os
from collections import Counter
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .v2_checkpoint import V2CheckpointManager
from .v2_config import V2ConfigBound, V2ProjectConfig
from .v2_prompt import V2PromptCompiler


class V2CompatibilityMigrationError(RuntimeError):
    """源 checkpoint、稳定边界、Prompt rules 或目标迁移清单不闭合。"""


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _hash_json(value: Any) -> str:
    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _atomic_json(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_bytes(
        (
            json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2)
            + "\n"
        ).encode("utf-8")
    )
    os.replace(temporary, path)


def _read_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise V2CompatibilityMigrationError(f"迁移 JSON 不存在: {path}")
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise V2CompatibilityMigrationError(
            f"迁移 JSON 非法: {path}"
        ) from exc
    if not isinstance(value, dict):
        raise V2CompatibilityMigrationError(
            f"迁移 JSON 顶层必须为对象: {path}"
        )
    return value


def _signed_payload(value: Mapping[str, Any], hash_key: str) -> bool:
    unsigned = dict(value)
    actual = unsigned.pop(hash_key, None)
    return actual == _hash_json(unsigned)


class V2CompatibilityMigrator(V2ConfigBound):
    """只迁移 SPEC §7.3 固定的八窗口稳定边界。"""

    def __init__(
        self,
        cfg: V2ProjectConfig,
        *,
        checkpoint: V2CheckpointManager,
        prompt_compiler: V2PromptCompiler,
    ) -> None:
        super().__init__(cfg)
        self._checkpoint = checkpoint
        self._prompts = prompt_compiler

    def ensure(self, cfg: V2ProjectConfig) -> dict[str, Any] | None:
        self.require_config(cfg)
        migration = cfg.get("checkpoint.compatibility_migration")
        if migration["enabled"] is not True:
            return None
        manifest_path = self._checkpoint.root / str(
            migration["manifest_filename"]
        )
        if manifest_path.is_file():
            manifest = self._validate_manifest(cfg, manifest_path)
            state = self._load_target_state(cfg)
            self._validate_target_record(
                cfg,
                state=state,
                manifest=manifest,
            )
            return manifest

        target_resume = self._checkpoint.active_resume_path(cfg)
        if target_resume.is_file():
            raise V2CompatibilityMigrationError(
                "目标 resume 已存在但 compatibility manifest 缺失"
            )
        if self._checkpoint.annual_checkpoint_path(cfg).is_file():
            raise V2CompatibilityMigrationError(
                "目标 annual checkpoint 已存在但 compatibility manifest 缺失"
            )

        source_root = (
            cfg.project_root / str(migration["source_run_root"])
        ).resolve()
        try:
            source_root.relative_to(cfg.project_root.resolve())
        except ValueError as exc:
            raise V2CompatibilityMigrationError(
                "兼容源路径越出项目根"
            ) from exc
        if source_root.name != str(migration["source_identity_hash"]):
            raise V2CompatibilityMigrationError("兼容源目录身份漂移")
        source_resume_path = source_root / str(
            migration["source_resume_filename"]
        )
        source_bytes_before = source_resume_path.read_bytes()
        source_file_sha256 = hashlib.sha256(source_bytes_before).hexdigest()
        source = _read_json(source_resume_path)
        self._validate_source_checkpoint(cfg, source)
        source_state = source["state"]

        discarded = self._discarded_recovery(cfg, source_state)
        restored_source_prompt = self._restore_discarded_rules(
            source_state["candidate_prompt_state"],
            discarded,
        )
        candidate = self._prompts.rehydrate_learned_rules(
            cfg,
            restored_source_prompt,
        )
        initial = self._prompts.initialize(cfg)
        attempted_history = [
            dict(item)
            for item in source_state["attempted_prompt_patch_history"]
        ]
        effective_history = self._effective_prompt_history(
            candidate_state=candidate.to_dict(),
            attempted_history=attempted_history,
        )
        effective_rule_count = sum(
            len(item.learned_rules) for item in candidate.nodes
        )
        if (
            effective_rule_count
            != int(migration["expected_effective_rule_count"])
            or len(effective_history) != effective_rule_count
        ):
            raise V2CompatibilityMigrationError(
                "迁移后有效 Prompt rule 数量漂移"
            )
        migrated_traces = [
            self._migrate_trace_summary(cfg, item)
            for item in source_state["current_train_traces"]
        ]
        retained_recovery_count = int(migration["retain_recovery_count"])
        retained_recoveries = [
            copy.deepcopy(item)
            for item in source_state["activation_recovery_history"][
                :retained_recovery_count
            ]
        ]
        inflight_inventory = self._inflight_inventory(
            source_root,
            str(migration["discarded_inflight_window"]),
        )
        migration_core = {
            "protocol_version": str(migration["protocol_version"]),
            "source_identity_hash": str(migration["source_identity_hash"]),
            "source_checkpoint_hash": str(
                migration["source_checkpoint_hash"]
            ),
            "source_resume_file_sha256": source_file_sha256,
            "source_boundary": {
                "epoch": int(source_state["epoch"]),
                "phase": str(source_state["phase"]),
                "next_window_index": int(
                    source_state["next_window_index"]
                ),
                "last_completed_window": str(
                    source_state["current_train_traces"][-1]["window_id"]
                ),
            },
            "migrated_window_count": len(migrated_traces),
            "migrated_window_summary_hashes": [
                _hash_json(item) for item in migrated_traces
            ],
            "source_active_rule_count": sum(
                len(item["learned_rules"])
                for item in source_state["candidate_prompt_state"]["nodes"]
            ),
            "restored_rule_count": len(discarded["nodes"]),
            "effective_rule_count": effective_rule_count,
            "attempted_rule_count": len(attempted_history),
            "retained_recovery_hashes": [
                str(item["recovery_hash"]) for item in retained_recoveries
            ],
            "discarded_recovery_hash": str(discarded["recovery_hash"]),
            "discarded_inflight_window": str(
                migration["discarded_inflight_window"]
            ),
            "discarded_inflight_inventory_hash": _hash_json(
                inflight_inventory
            ),
            "loss_calibration": {
                "metric": "dimension_scaled_component_mse",
                "semantic_mse_scale": int(
                    migration["semantic_mse_scale"]
                ),
                "equivalent_metric": "squared_l2_for_unit_vectors",
            },
            "target_identity_hash": (
                self._checkpoint.identity.identity_hash
            ),
            "target_prompt_context_hash": candidate.context_hash,
        }
        migration_record = {
            **migration_core,
            "migration_core_hash": _hash_json(migration_core),
        }
        target_state = {
            "schema_version": "agent_workflow_training_state.v2.1",
            "status": "RUNNING",
            "epoch": int(source_state["epoch"]),
            "phase": "train",
            "next_window_index": int(source_state["next_window_index"]),
            "candidate_prompt_state": candidate.to_dict(),
            "best_prompt_state": initial.to_dict(),
            "best_validation_score": None,
            "best_epoch": None,
            "patience": 0,
            "current_train_traces": migrated_traces,
            "current_validation_traces": [],
            "prompt_patch_history": effective_history,
            "best_prompt_patch_history": [],
            "attempted_prompt_patch_history": attempted_history,
            "activation_recovery_history": retained_recoveries,
            "compatibility_migration": migration_record,
            "history": [],
        }
        target_resume_path = self._checkpoint.save_training_resume(
            cfg,
            target_state,
        )
        target_resume = _read_json(target_resume_path)
        source_bytes_after = source_resume_path.read_bytes()
        if source_bytes_after != source_bytes_before:
            raise V2CompatibilityMigrationError(
                "兼容迁移期间源 resume 被修改"
            )
        manifest_core = {
            "schema_version": "v2_compatibility_migration_manifest.v1",
            "config_hash": cfg.config_hash,
            "migration": migration_record,
            "target_resume_checkpoint_hash": str(
                target_resume["checkpoint_hash"]
            ),
            "target_resume_path": str(
                target_resume_path.relative_to(self._checkpoint.root)
            ),
            "discarded_inflight_inventory": inflight_inventory,
            "source_resume_unchanged": True,
            "created_at": datetime.now(UTC).isoformat(),
        }
        manifest = {
            **manifest_core,
            "manifest_hash": _hash_json(manifest_core),
        }
        _atomic_json(manifest_path, manifest)
        return manifest

    def _validate_source_checkpoint(
        self,
        cfg: V2ProjectConfig,
        source: Mapping[str, Any],
    ) -> None:
        self.require_config(cfg)
        migration = cfg.get("checkpoint.compatibility_migration")
        if not _signed_payload(source, "checkpoint_hash"):
            raise V2CompatibilityMigrationError(
                "源 resume checkpoint hash 失败"
            )
        if (
            source.get("schema_version")
            != "agent_workflow_training_resume.v2"
            or source.get("identity_hash")
            != migration["source_identity_hash"]
            or source.get("checkpoint_hash")
            != migration["source_checkpoint_hash"]
        ):
            raise V2CompatibilityMigrationError(
                "源 resume schema/identity/checkpoint 漂移"
            )
        state = source.get("state")
        if not isinstance(state, dict):
            raise V2CompatibilityMigrationError("源 resume state 非对象")
        checks = {
            "epoch": int(migration["expected_epoch"]),
            "phase": str(migration["expected_phase"]),
            "next_window_index": int(
                migration["expected_next_window_index"]
            ),
        }
        for key, expected in checks.items():
            if state.get(key) != expected:
                raise V2CompatibilityMigrationError(
                    f"源稳定边界 {key} 漂移"
                )
        traces = state.get("current_train_traces")
        if (
            not isinstance(traces, list)
            or len(traces)
            != int(migration["expected_completed_window_count"])
            or traces[-1].get("window_id")
            != migration["expected_last_completed_window"]
        ):
            raise V2CompatibilityMigrationError(
                "源已提交窗口边界漂移"
            )
        attempted = state.get("attempted_prompt_patch_history")
        if (
            not isinstance(attempted, list)
            or len(attempted)
            != int(migration["expected_attempted_rule_count"])
        ):
            raise V2CompatibilityMigrationError(
                "源 attempted PromptPatch 数量漂移"
            )

    def _discarded_recovery(
        self,
        cfg: V2ProjectConfig,
        source_state: Mapping[str, Any],
    ) -> dict[str, Any]:
        self.require_config(cfg)
        migration = cfg.get("checkpoint.compatibility_migration")
        recoveries = source_state.get("activation_recovery_history")
        if not isinstance(recoveries, list) or not recoveries:
            raise V2CompatibilityMigrationError("源恢复历史为空")
        discarded = recoveries[-1]
        if (
            not isinstance(discarded, dict)
            or discarded.get("recovery_hash")
            != migration["discarded_recovery_hash"]
            or discarded.get("window_id")
            != migration["discarded_inflight_window"]
            or not _signed_payload(discarded, "recovery_hash")
        ):
            raise V2CompatibilityMigrationError(
                "待丢弃 recovery 身份或自哈希失败"
            )
        if len(recoveries) - 1 != int(migration["retain_recovery_count"]):
            raise V2CompatibilityMigrationError(
                "源 retained recovery 数量漂移"
            )
        nodes = discarded.get("nodes")
        if not isinstance(nodes, list) or not nodes:
            raise V2CompatibilityMigrationError(
                "待丢弃 recovery 不含回滚节点"
            )
        return discarded

    def _restore_discarded_rules(
        self,
        source_prompt: Mapping[str, Any],
        discarded_recovery: Mapping[str, Any],
    ) -> dict[str, Any]:
        restored = copy.deepcopy(dict(source_prompt))
        nodes = restored.get("nodes")
        if not isinstance(nodes, list):
            raise V2CompatibilityMigrationError(
                "源 candidate Prompt nodes 非数组"
            )
        by_id = {
            str(item["node_id"]): item
            for item in nodes
            if isinstance(item, dict) and item.get("node_id")
        }
        for item in discarded_recovery["nodes"]:
            node_id = str(item["node_id"])
            rule = str(item["removed_rule"])
            if node_id not in by_id:
                raise V2CompatibilityMigrationError(
                    f"恢复规则节点不存在: {node_id}"
                )
            rules = by_id[node_id].get("learned_rules")
            if not isinstance(rules, list) or rule in rules:
                raise V2CompatibilityMigrationError(
                    f"恢复规则已存在或结构非法: {node_id}"
                )
            source_patch = item.get("source_patch")
            if (
                not isinstance(source_patch, dict)
                or source_patch.get("node_id") != node_id
                or source_patch.get("prompt_patch") != rule
            ):
                raise V2CompatibilityMigrationError(
                    f"恢复规则缺闭合 source_patch: {node_id}"
                )
            rules.append(rule)
        return restored

    def _effective_prompt_history(
        self,
        *,
        candidate_state: Mapping[str, Any],
        attempted_history: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        remaining: Counter[tuple[str, str]] = Counter()
        nodes = candidate_state.get("nodes")
        if not isinstance(nodes, list):
            raise V2CompatibilityMigrationError(
                "目标 candidate Prompt nodes 非数组"
            )
        for item in nodes:
            for rule in item["learned_rules"]:
                remaining[(str(item["node_id"]), str(rule))] += 1
        effective: list[dict[str, Any]] = []
        for row in attempted_history:
            key = (str(row.get("node_id")), str(row.get("prompt_patch")))
            if remaining[key] > 0:
                effective.append(dict(row))
                remaining[key] -= 1
        missing = {key: count for key, count in remaining.items() if count}
        if missing:
            raise V2CompatibilityMigrationError(
                f"有效 Prompt rules 找不到 attempted 来源: {missing}"
            )
        return effective

    def _migrate_trace_summary(
        self,
        cfg: V2ProjectConfig,
        source_trace: Mapping[str, Any],
    ) -> dict[str, Any]:
        self.require_config(cfg)
        migration = cfg.get("checkpoint.compatibility_migration")
        row = copy.deepcopy(dict(source_trace))
        components = row.get("component_losses")
        if not isinstance(components, dict):
            raise V2CompatibilityMigrationError(
                "源 trace 缺 component_losses"
            )
        raw = float(components["semantic_mse"])
        residual = float(components["residual"])
        correlation = float(components["correlation"])
        source_total = float(row["total_loss"])
        if abs(source_total - (raw + residual + correlation)) > 1e-6:
            raise V2CompatibilityMigrationError(
                "源 trace 三项等权 total 不闭合"
            )
        scale = int(migration["semantic_mse_scale"])
        calibrated = raw * scale
        calibrated_total = calibrated + residual + correlation
        source_summary_hash = _hash_json(row)
        row["component_losses"] = {
            "semantic_mse": calibrated,
            "residual": residual,
            "correlation": correlation,
        }
        row["total_loss"] = calibrated_total
        row["loss_scale_migration"] = {
            "source_summary_hash": source_summary_hash,
            "source_semantic_component_mse": raw,
            "source_total_loss": source_total,
            "dimension_scale": scale,
            "calibrated_semantic_squared_l2": calibrated,
            "calibrated_total_loss": calibrated_total,
            "source_rich_loss_payload_hash": str(
                row["rich_loss_payload_hash"]
            ),
            "source_prompt_start_hash": str(row["prompt_start_hash"]),
            "source_prompt_end_hash": str(row["prompt_end_hash"]),
        }
        row["migrated_summary_hash"] = _hash_json(row)
        return row

    def _inflight_inventory(
        self,
        source_root: Path,
        window_id: str,
    ) -> list[dict[str, Any]]:
        calls = (
            source_root
            / "epochs"
            / "epoch_001"
            / "train"
            / window_id
            / "calls"
        )
        if not calls.is_dir():
            raise V2CompatibilityMigrationError(
                "待丢弃窗口 calls 目录不存在"
            )
        rows = [
            {
                "path": str(path.relative_to(source_root)),
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                "bytes": path.stat().st_size,
            }
            for path in sorted(calls.rglob("*.json"))
        ]
        if not rows:
            raise V2CompatibilityMigrationError(
                "待丢弃窗口没有调用账本"
            )
        return rows

    def _validate_manifest(
        self,
        cfg: V2ProjectConfig,
        path: Path,
    ) -> dict[str, Any]:
        self.require_config(cfg)
        value = _read_json(path)
        if (
            not _signed_payload(value, "manifest_hash")
            or value.get("schema_version")
            != "v2_compatibility_migration_manifest.v1"
            or value.get("config_hash") != cfg.config_hash
            or value.get("migration", {}).get("target_identity_hash")
            != self._checkpoint.identity.identity_hash
        ):
            raise V2CompatibilityMigrationError(
                "compatibility manifest 合同失败"
            )
        return value

    def _load_target_state(self, cfg: V2ProjectConfig) -> dict[str, Any]:
        self.require_config(cfg)
        if self._checkpoint.active_resume_path(cfg).is_file():
            state = self._checkpoint.load_training_resume(cfg)
        elif self._checkpoint.annual_checkpoint_path(cfg).is_file():
            state = self._checkpoint.load_annual_checkpoint(cfg)
        else:
            raise V2CompatibilityMigrationError(
                "compatibility manifest 存在但目标 checkpoint 缺失"
            )
        if state is None:
            raise V2CompatibilityMigrationError("目标 state 为空")
        return state

    def _validate_target_record(
        self,
        cfg: V2ProjectConfig,
        *,
        state: Mapping[str, Any],
        manifest: Mapping[str, Any],
    ) -> None:
        self.require_config(cfg)
        record = state.get("compatibility_migration")
        expected = manifest.get("migration")
        if not isinstance(record, dict) or record != expected:
            raise V2CompatibilityMigrationError(
                "目标 state 与 compatibility manifest 漂移"
            )
        core = dict(record)
        actual = core.pop("migration_core_hash", None)
        if actual != _hash_json(core):
            raise V2CompatibilityMigrationError(
                "目标 compatibility migration core hash 失败"
            )
