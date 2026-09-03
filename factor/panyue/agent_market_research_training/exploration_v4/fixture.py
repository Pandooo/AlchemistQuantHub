"""v4 16→Target→6 Evaluator→16 Backward→atomic step 合成闭环。"""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any

import pandas as pd

from .bundles import V4BundleInitializer
from .checkpoint import V4CheckpointManager
from .closure_runtime import V4ClosureRuntime
from .config import V4ConfigBound, V4ProjectConfig
from .contracts import V4WindowSpec
from .identity import V4IdentityBuilder
from .runtime import V4DeterministicFixtureRuntime, V4LedgeredRuntime
from .tensor import V4FeatureTensorCompiler, V4TensorFrames, V4TensorTool
from .training import V4WindowExecutor, V4WindowPlanner


class V4FixtureError(RuntimeError):
    """合成主链未满足 v4 canary 的结构性要求。"""


class V4FixtureRunner(V4ConfigBound):
    """fixture 不评价金融智能，只证明主体 harness 可执行、可恢复、可审计。"""

    def run(
        self,
        cfg: V4ProjectConfig,
        *,
        root: str | Path | None = None,
    ) -> dict[str, Any]:
        self.require_config(cfg)
        temporary: tempfile.TemporaryDirectory[str] | None = None
        if root is None:
            temporary = tempfile.TemporaryDirectory(prefix="aqh-v4-fixture-")
            checkpoint_root = Path(temporary.name)
        else:
            checkpoint_root = Path(root).expanduser().resolve()
        try:
            frames, window = self._frames(cfg)
            compiler = V4FeatureTensorCompiler(cfg)
            unknown_hash = "f" * 64
            feature = compiler.compile_student_from_frames(
                cfg,
                window,
                frames,
                unknown_content_hashes=(unknown_hash,),
            )
            target = compiler.compile_target_from_frames(cfg, window, frames)
            bundles = V4BundleInitializer(cfg).initialize(cfg)
            delegate = V4DeterministicFixtureRuntime(cfg)
            runtime = V4ClosureRuntime(
                cfg,
                ledgered=V4LedgeredRuntime(
                    cfg,
                    delegate,
                    root=checkpoint_root / "calls",
                ),
                delegate=delegate,
            )
            checkpoint = V4CheckpointManager(cfg, root=checkpoint_root)
            executor = V4WindowExecutor(cfg, runtime, checkpoint)
            identity = self._checkpoint_identity(cfg, runtime)
            result = executor.execute(
                cfg,
                feature,
                target,
                bundles,
                update=True,
                parent_checkpoint_hash=None,
                checkpoint_identity=identity,
                tensor_tool=V4TensorTool(cfg, feature),
            )
            first_physical_calls = delegate.physical_calls
            replay_delegate = V4DeterministicFixtureRuntime(cfg)
            replay_runtime = V4ClosureRuntime(
                cfg,
                ledgered=V4LedgeredRuntime(
                    cfg,
                    replay_delegate,
                    root=checkpoint_root / "calls",
                ),
                delegate=replay_delegate,
            )
            replay_executor = V4WindowExecutor(cfg, replay_runtime, checkpoint)
            replay = replay_executor.execute(
                cfg,
                feature,
                target,
                bundles,
                update=True,
                parent_checkpoint_hash=None,
                checkpoint_identity=identity,
                tensor_tool=V4TensorTool(cfg, feature),
            )
            self._validate(
                cfg,
                result=result,
                replay=replay,
                physical_calls_before_replay=first_physical_calls,
                replay_physical_calls=replay_delegate.physical_calls,
                checkpoint=checkpoint,
                unknown_hash=unknown_hash,
            )
            assert result.loss is not None
            assert result.step is not None
            return {
                "schema_version": "v4_architecture_fixture_result.v1",
                "config_hash": cfg.config_hash,
                "status": "V4_FIXTURE_PASSED",
                "window_id": window.window_id,
                "feature_shape": list(feature.shape),
                "target_shape": list(target.shape),
                "student_counts": {
                    "workflow": len(result.student.workflow),
                    "beta": len(result.student.beta),
                    "alpha": len(result.student.alpha),
                },
                "target_counts": {
                    "workflow": len(result.target.workflow) if result.target else 0,
                    "beta": len(result.target.beta) if result.target else 0,
                    "alpha": len(result.target.alpha) if result.target else 0,
                },
                "loss": {
                    "semantic_mse": result.loss.semantic_mse,
                    "reaction": result.loss.reaction,
                    "beta_correlation": result.loss.beta_correlation,
                    "total": result.loss.total,
                },
                "atom_count": len(result.loss.atoms),
                "bundle_count": len(bundles),
                "harness_manifest_hash": identity["harness_manifest_hash"],
                "runtime_protocol_hash": identity["model_protocol_hash"],
                "checkpoint_hash": result.step.checkpoint_hash,
                "checkpoint_path": result.step.checkpoint_path,
                "physical_calls": first_physical_calls,
                "activation_telemetry": runtime.telemetry(cfg),
                "replay_added_physical_calls": (replay_delegate.physical_calls),
                "resume_reused": replay_delegate.physical_calls == 0,
            }
        finally:
            if temporary is not None:
                temporary.cleanup()

    def audit(self, cfg: V4ProjectConfig) -> dict[str, Any]:
        self.require_config(cfg)
        bundles = V4BundleInitializer(cfg).initialize(cfg)
        planner = V4WindowPlanner(cfg)
        phases = {phase: planner.windows(cfg, phase) for phase in ("train_update", "historical_test", "unseen")}
        return {
            "schema_version": "v4_architecture_audit.v1",
            "config_hash": cfg.config_hash,
            "bundle_count": len(bundles),
            "layer_counts": {
                layer: sum(1 for bundle in bundles if bundle.layer == layer) for layer in ("workflow", "beta", "alpha")
            },
            "window_counts": {phase: len(windows) for phase, windows in phases.items()},
            "first_windows": {phase: windows[0].window_id if windows else None for phase, windows in phases.items()},
            "last_windows": {phase: windows[-1].window_id if windows else None for phase, windows in phases.items()},
            "initializer_generator_hash": V4BundleInitializer(cfg).generator_hash,
            "implemented_contracts": [
                "feature_tensor_and_pit_tools",
                "8_workflow_4_beta_4_alpha_dual_pass",
                "six_evaluators_equal_weight_loss",
                "six_evaluator_parallel_barriers",
                "sixteen_optimizer_atomic_step",
                "window_and_epoch_resume",
                "accepted_checkpoint_strict_improvement",
                "annual_multi_epoch_patience_and_rollback",
                "sealed_2022_read_only_inference_statistics",
                "cp5_preflight_evidence_gate",
                "real_matrix_model_canary",
                "formal_train_through_2022_control",
                "detached_cloud_dispatch_without_completion_wait",
                "unknown_read_only_source_matrix_restore",
                "ledgered_codex_runtime",
                "full_activation_cost_telemetry",
                "per_node_tensor_access_coverage",
                "topic_and_head_loss_diagnostics",
                "outer_seatbelt_workspace",
            ],
            "status": "V4_ARCHITECTURE_IMPLEMENTED_CP3",
        }

    def _frames(
        self,
        cfg: V4ProjectConfig,
    ) -> tuple[V4TensorFrames, V4WindowSpec]:
        self.require_config(cfg)
        axis = tuple(str(item["topic_code"]) for item in cfg.get(cfg, "data.topic_registry.axis"))
        rows: list[tuple[pd.Timestamp, pd.Timestamp, str]] = []
        channel_values = {
            "title": [],
            "body": [],
            "summary": [],
        }
        for phase, ann_date in (
            ("history", pd.Timestamp("2021-05-15")),
            ("target", pd.Timestamp("2021-06-15")),
        ):
            for index, topic_code in enumerate(axis, start=1):
                document_id = f"fixture-{phase}-{index:02d}"
                rows.append((ann_date, ann_date, document_id))
                values = {code: "" for code in axis}
                title_values = dict(values)
                body_values = dict(values)
                summary_values = dict(values)
                title_values[topic_code] = f"{topic_code} {phase} 标题"
                body_values[topic_code] = f"{topic_code} {phase} 正文：驱动、约束、数据和失效条件。"
                summary_values[topic_code] = (
                    f'{{"schema":"report_feature_pack.v4","topic":"{topic_code}","phase":"{phase}"}}'
                )
                channel_values["title"].append(title_values)
                channel_values["body"].append(body_values)
                channel_values["summary"].append(summary_values)
        index = pd.MultiIndex.from_tuples(
            rows,
            names=["ann_date", "biz_date", "document_id"],
        )
        frames = V4TensorFrames(
            title=pd.DataFrame(channel_values["title"], index=index, columns=axis),
            body=pd.DataFrame(channel_values["body"], index=index, columns=axis),
            summary=pd.DataFrame(
                channel_values["summary"],
                index=index,
                columns=axis,
            ),
        )
        window = V4WindowSpec(
            window_id="train_update:2021-06:fixture",
            target_start="2021-06-01T00:00:00",
            target_end_exclusive="2021-07-01T00:00:00",
            history_start="2020-12-01T00:00:00",
            phase="train_update",
        )
        return frames, window

    def _checkpoint_identity(
        self,
        cfg: V4ProjectConfig,
        runtime: V4LedgeredRuntime,
    ) -> dict[str, Any]:
        self.require_config(cfg)
        return V4IdentityBuilder(cfg).build(
            cfg,
            runtime,
            topic_registry_manifest={
                "config_hash": cfg.config_hash,
                "registry_version": "fixture-registry-v4",
                "document_topic_map_hash": "0" * 64,
                "annual_topic_cluster_ledger_hash": "1" * 64,
                "unknown_catalog_hash": "2" * 64,
            },
            feature_matrix_hashes={
                "title": "3" * 64,
                "body": "4" * 64,
                "summary": "5" * 64,
            },
        )

    def _validate(
        self,
        cfg: V4ProjectConfig,
        *,
        result: Any,
        replay: Any,
        physical_calls_before_replay: int,
        replay_physical_calls: int,
        checkpoint: V4CheckpointManager,
        unknown_hash: str,
    ) -> None:
        self.require_config(cfg)
        if result.status != "UPDATED" or replay.status != "UPDATED":
            raise V4FixtureError("fixture 未完成原子 update")
        if len(result.student.workflow) != 64:
            raise V4FixtureError("Student Workflow 应输出 64 项")
        if len(result.student.beta) != 32 or len(result.student.alpha) != 32:
            raise V4FixtureError("Student Beta/Alpha 应各输出 32 项")
        if result.target is None:
            raise V4FixtureError("Target Pass 缺失")
        if len(result.target.workflow) != 64:
            raise V4FixtureError("Target Workflow 应输出 64 项")
        if len(result.target.beta) != 32 or len(result.target.alpha) != 32:
            raise V4FixtureError("Target Beta/Alpha 应各输出 32 项")
        if result.loss is None or abs(result.loss.total - 0.3625) > 1e-12:
            raise V4FixtureError("fixture 三项等权 loss 聚合错误")
        if any(unknown_hash in atom.evidence_hashes for atom in result.loss.atoms):
            raise V4FixtureError("UNKNOWN hash 穿透梯度防火墙")
        if result.step is None or not result.step.committed:
            raise V4FixtureError("16/16 Bundle 未原子提交")
        if physical_calls_before_replay < 0 or replay_physical_calls != 0:
            raise V4FixtureError("相同 identity replay 重复产生物理模型调用")
        if checkpoint.latest(cfg) is None:
            raise V4FixtureError("checkpoint latest 指针缺失")


__all__ = ["V4FixtureError", "V4FixtureRunner"]
