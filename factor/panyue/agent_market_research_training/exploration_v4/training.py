"""月度窗口规划与 Student/Target/Loss/Backward 单窗执行器。"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Protocol

import pandas as pd

from .backward import V4BundleOptimizer
from .bundles import V4BundleInitializer
from .checkpoint import V4CheckpointManager
from .config import V4ConfigBound, V4ProjectConfig
from .contracts import (
    V4FeatureTensor,
    V4SkillBundle,
    V4TargetTensor,
    V4UnknownDocument,
    V4WindowResult,
    V4WindowSpec,
)
from .loss import V4LossEngine
from .runtime import V4ModelRuntime
from .tensor import V4FeatureTensorCompiler, V4TensorTool
from .workflow import V4SkillBundleWorkflow


class V4TrainingError(RuntimeError):
    """窗口时间、身份、阶段或 checkpoint 生命周期失败。"""


@dataclass(frozen=True)
class V4WindowBatch:
    feature: V4FeatureTensor
    target: V4TargetTensor
    tensor_tool: V4TensorTool
    checkpoint_identity: Mapping[str, Any]


class V4WindowProvider(Protocol):
    def load(
        self,
        cfg: V4ProjectConfig,
        window: V4WindowSpec,
    ) -> V4WindowBatch: ...


class V4MatrixWindowProvider(V4ConfigBound):
    """正式窗口唯一数据入口：三个 v4 matrix + 独立 UNKNOWN 只读目录。"""

    def __init__(
        self,
        cfg: V4ProjectConfig,
        checkpoint_identity: Mapping[str, Any],
        *,
        unknown_documents: Sequence[V4UnknownDocument] = (),
        compiler: V4FeatureTensorCompiler | None = None,
    ) -> None:
        super().__init__(cfg)
        self._checkpoint_identity = dict(checkpoint_identity)
        self._unknown_documents = tuple(unknown_documents)
        self._compiler = compiler or V4FeatureTensorCompiler(cfg)
        if self._checkpoint_identity.get("config_hash") != cfg.config_hash:
            raise V4TrainingError("MatrixWindowProvider identity 缺 config_hash")
        required = tuple(key for key in map(str, cfg.get(cfg, "checkpoint.identity_fields")) if key != "bundle_hashes")
        missing = [key for key in required if key not in self._checkpoint_identity]
        if missing:
            raise V4TrainingError(f"MatrixWindowProvider checkpoint identity 缺字段: {missing}")

    def load(
        self,
        cfg: V4ProjectConfig,
        window: V4WindowSpec,
    ) -> V4WindowBatch:
        self.require_config(cfg)
        feature = self._compiler.compile_student(cfg, window)
        target = self._compiler.compile_target(cfg, window)
        tool = V4TensorTool(
            cfg,
            feature,
            unknown_documents=self._unknown_documents,
        )
        return V4WindowBatch(
            feature=feature,
            target=target,
            tensor_tool=tool,
            checkpoint_identity=self._checkpoint_identity,
        )


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _hash_json(value: Any) -> str:
    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


class V4WindowPlanner(V4ConfigBound):
    """用 config 的月界生成 train/test/unseen，禁止缩短六个月历史。"""

    def windows(
        self,
        cfg: V4ProjectConfig,
        phase: str,
    ) -> tuple[V4WindowSpec, ...]:
        self.require_config(cfg)
        ranges = {
            "train_update": (
                "data.windows.train_update_start",
                "data.windows.train_update_end_exclusive",
            ),
            "historical_test": (
                "data.windows.historical_test_start",
                "data.windows.historical_test_end_exclusive",
            ),
            "unseen": (
                "data.windows.unseen_start",
                "data.windows.unseen_end_exclusive",
            ),
        }
        if phase not in ranges:
            raise V4TrainingError(f"未知 phase: {phase}")
        start_key, end_key = ranges[phase]
        start = pd.Timestamp(cfg.get(cfg, start_key))
        end = pd.Timestamp(cfg.get(cfg, end_key))
        history_months = int(cfg.get(cfg, "data.windows.history_months"))
        horizon = int(cfg.get(cfg, "data.windows.target_horizon_months"))
        if history_months != 6 or horizon != 1:
            raise V4TrainingError("v4 首基线必须使用 6 个月 X、1 个月 Y")
        windows: list[V4WindowSpec] = []
        cursor = start
        while cursor < end:
            target_end = cursor + pd.DateOffset(months=horizon)
            if target_end > end:
                raise V4TrainingError("phase 终点不是完整目标月边界")
            history_start = cursor - pd.DateOffset(months=history_months)
            windows.append(
                V4WindowSpec(
                    window_id=f"{phase}:{cursor:%Y-%m}",
                    target_start=cursor.isoformat(),
                    target_end_exclusive=target_end.isoformat(),
                    history_start=history_start.isoformat(),
                    phase=phase,
                )
            )
            cursor = target_end
        return tuple(windows)


class V4WindowExecutor(V4ConfigBound):
    """完整执行一个训练/测试窗口，并把 update 限定在 train_update。"""

    def __init__(
        self,
        cfg: V4ProjectConfig,
        runtime: V4ModelRuntime,
        checkpoint: V4CheckpointManager,
    ) -> None:
        super().__init__(cfg)
        self._workflow = V4SkillBundleWorkflow(cfg, runtime)
        self._loss = V4LossEngine(cfg, runtime)
        self._optimizer = V4BundleOptimizer(cfg, runtime, checkpoint)
        self._checkpoint = checkpoint

    def execute(
        self,
        cfg: V4ProjectConfig,
        feature: V4FeatureTensor,
        target: V4TargetTensor,
        bundles: Sequence[V4SkillBundle],
        *,
        update: bool,
        parent_checkpoint_hash: str | None,
        checkpoint_identity: Mapping[str, Any],
        tensor_tool: V4TensorTool | None = None,
    ) -> V4WindowResult:
        self.require_config(cfg)
        self._validate_window(cfg, feature, target, update=update)
        tool = tensor_tool or V4TensorTool(cfg, feature)
        student = self._workflow.run_student(
            cfg,
            feature,
            bundles,
            tensor_tool=tool,
        )
        if not any(target.mask):
            return V4WindowResult(
                window=feature.window,
                student=student,
                target=None,
                loss=None,
                step=None,
                status="SKIPPED_NO_TARGET",
            )
        target_pass = self._workflow.run_target(cfg, target, bundles)
        loss = self._loss.evaluate(
            cfg,
            student,
            target_pass,
            target,
            unknown_content_hashes=feature.unknown_content_hashes,
        )
        if not update:
            return V4WindowResult(
                window=feature.window,
                student=student,
                target=target_pass,
                loss=loss,
                step=None,
                status="EVALUATED_NO_UPDATE",
            )

        identity = self._window_identity(
            cfg,
            feature,
            target,
            bundles,
            checkpoint_identity=checkpoint_identity,
            parent_checkpoint_hash=parent_checkpoint_hash,
        )
        self._optimizer.zero_grad(
            cfg,
            feature.window.window_id,
            bundles,
            window_identity=identity,
        )
        patches = self._optimizer.backward(
            cfg,
            feature.window.window_id,
            bundles,
            loss,
            unknown_content_hashes=feature.unknown_content_hashes,
            window_identity=identity,
        )
        target_terms = [
            value
            for cell in target.cells
            for value in (
                cell.document_id,
                cell.ann_date,
                cell.body,
                cell.summary,
                cell.topic_code,
            )
        ]
        step = self._optimizer.step(
            cfg,
            feature.window.window_id,
            bundles,
            patches,
            checkpoint_identity={
                **dict(checkpoint_identity),
                "config_hash": cfg.config_hash,
                "window_identity_hash": _hash_json(identity),
            },
            parent_checkpoint_hash=parent_checkpoint_hash,
            forbidden_memory_terms=target_terms,
        )
        return V4WindowResult(
            window=feature.window,
            student=student,
            target=target_pass,
            loss=loss,
            step=step,
            status="UPDATED" if step.committed else "STEP_REJECTED_ZERO_UPDATE",
        )

    def _window_identity(
        self,
        cfg: V4ProjectConfig,
        feature: V4FeatureTensor,
        target: V4TargetTensor,
        bundles: Sequence[V4SkillBundle],
        *,
        checkpoint_identity: Mapping[str, Any],
        parent_checkpoint_hash: str | None,
    ) -> dict[str, Any]:
        self.require_config(cfg)
        return {
            "config_hash": cfg.config_hash,
            "window_id": feature.window.window_id,
            "feature_tensor_hash": feature.tensor_hash,
            "target_tensor_hash": target.tensor_hash,
            "bundle_hashes": {bundle.node_id: bundle.bundle_hash for bundle in bundles},
            "parent_checkpoint_hash": parent_checkpoint_hash,
            "checkpoint_identity": dict(checkpoint_identity),
        }

    def _validate_window(
        self,
        cfg: V4ProjectConfig,
        feature: V4FeatureTensor,
        target: V4TargetTensor,
        *,
        update: bool,
    ) -> None:
        self.require_config(cfg)
        if feature.window != target.window:
            raise V4TrainingError("X/Y window identity 不一致")
        if feature.topic_axis != target.topic_axis:
            raise V4TrainingError("X/Y Topic axis 不一致")
        if feature.shape[0] != 2 or target.shape != (
            2,
            1,
            len(feature.topic_axis),
        ):
            raise V4TrainingError("X/Y shape 漂移")
        if update and feature.window.phase != "train_update":
            raise V4TrainingError("只有 train_update 窗口可更新 Bundle")
        target_start = pd.Timestamp(feature.window.target_start)
        if any(pd.Timestamp(cell.ann_date) >= target_start for cell in feature.cells):
            raise V4TrainingError("Student X 含 target_start 之后文档")
        target_end = pd.Timestamp(feature.window.target_end_exclusive)
        if any(not target_start <= pd.Timestamp(cell.ann_date) < target_end for cell in target.cells):
            raise V4TrainingError("Y 文档越过目标月")


class V4EpochRunner(V4ConfigBound):
    """顺序运行 train-update，再以同一候选 Bundle 只读评价 historical-test。"""

    def __init__(
        self,
        cfg: V4ProjectConfig,
        runtime: V4ModelRuntime,
        checkpoint: V4CheckpointManager,
        *,
        planner: V4WindowPlanner | None = None,
    ) -> None:
        super().__init__(cfg)
        self._checkpoint = checkpoint
        self._executor = V4WindowExecutor(cfg, runtime, checkpoint)
        self._planner = planner or V4WindowPlanner(cfg)

    def resolve_initial(
        self,
        cfg: V4ProjectConfig,
        *,
        epoch_id: str,
        model_year: int,
    ) -> dict[str, Any]:
        """active epoch resume 优先，其次上一年度 accepted，最后 v4 初始化。"""

        self.require_config(cfg)
        resume = self._checkpoint.load_epoch_resume(cfg, epoch_id)
        if resume is not None:
            state = resume["state"]
            start_hash = str(state["epoch_start_checkpoint_hash"])
            bundles, manifest = self._checkpoint.load(cfg, start_hash)
            return {
                "source": "active_epoch_resume",
                "bundles": bundles,
                "parent_checkpoint_hash": manifest.get("parent_checkpoint_hash"),
                "epoch_start_checkpoint_hash": start_hash,
            }
        previous = self._checkpoint.accepted(cfg, int(model_year) - 1)
        if previous is not None:
            checkpoint_hash = str(previous["checkpoint_hash"])
            bundles, _ = self._checkpoint.load(cfg, checkpoint_hash)
            return {
                "source": "previous_accepted_checkpoint",
                "bundles": bundles,
                "parent_checkpoint_hash": checkpoint_hash,
                "epoch_start_checkpoint_hash": None,
            }
        return {
            "source": "v4_initialization",
            "bundles": V4BundleInitializer(cfg).initialize(cfg),
            "parent_checkpoint_hash": None,
            "epoch_start_checkpoint_hash": None,
        }

    def run_epoch(
        self,
        cfg: V4ProjectConfig,
        *,
        epoch_id: str,
        model_year: int,
        initial_bundles: Sequence[V4SkillBundle],
        provider: V4WindowProvider,
        checkpoint_identity: Mapping[str, Any],
        parent_checkpoint_hash: str | None,
    ) -> dict[str, Any]:
        self.require_config(cfg)
        train_windows = self._planner.windows(cfg, "train_update")
        test_windows = self._planner.windows(cfg, "historical_test")
        epoch_identity = {
            "config_hash": cfg.config_hash,
            "epoch_id": str(epoch_id),
            "model_year": int(model_year),
            "train_windows": [item.window_id for item in train_windows],
            "test_windows": [item.window_id for item in test_windows],
            "initial_bundle_hashes": {bundle.node_id: bundle.bundle_hash for bundle in initial_bundles},
            "parent_checkpoint_hash": parent_checkpoint_hash,
            "checkpoint_identity": dict(checkpoint_identity),
        }
        epoch_identity_hash = _hash_json(epoch_identity)
        resume = self._checkpoint.load_epoch_resume(cfg, epoch_id)
        if resume is None:
            current_bundles = tuple(initial_bundles)
            _, current_checkpoint_hash = self._checkpoint.commit(
                cfg,
                current_bundles,
                checkpoint_kind="epoch_start",
                window_id=f"{epoch_id}:start",
                parent_checkpoint_hash=parent_checkpoint_hash,
                identity={
                    **dict(checkpoint_identity),
                    "config_hash": cfg.config_hash,
                    "epoch_identity_hash": epoch_identity_hash,
                },
                optimizer_state={
                    "stage": "epoch_start",
                    "model_year": int(model_year),
                },
            )
            state: dict[str, Any] = {
                "epoch_identity": epoch_identity,
                "epoch_identity_hash": epoch_identity_hash,
                "current_checkpoint_hash": current_checkpoint_hash,
                "epoch_start_checkpoint_hash": current_checkpoint_hash,
                "completed_train_windows": [],
                "train_results": {},
                "test_losses": {},
                "test_results": {},
                "status": "TRAINING",
            }
            self._checkpoint.write_epoch_resume(cfg, epoch_id, state)
        else:
            state = dict(resume["state"])
            state.setdefault("test_results", {})
            if state.get("epoch_identity_hash") != epoch_identity_hash:
                raise V4TrainingError("epoch resume identity 漂移")
            current_checkpoint_hash = str(state["current_checkpoint_hash"])
            current_bundles, _ = self._checkpoint.load(
                cfg,
                current_checkpoint_hash,
            )

        completed = set(map(str, state["completed_train_windows"]))
        for window in train_windows:
            if window.window_id in completed:
                continue
            batch = provider.load(cfg, window)
            self._require_provider_identity(
                cfg,
                checkpoint_identity,
                batch.checkpoint_identity,
            )
            result = self._executor.execute(
                cfg,
                batch.feature,
                batch.target,
                current_bundles,
                update=True,
                parent_checkpoint_hash=current_checkpoint_hash,
                checkpoint_identity=batch.checkpoint_identity,
                tensor_tool=batch.tensor_tool,
            )
            state["train_results"][window.window_id] = self._window_summary(
                cfg,
                result,
                coverage=batch.tensor_tool.coverage_status(cfg),
            )
            if result.status == "STEP_REJECTED_ZERO_UPDATE":
                state["status"] = "HALTED_STEP_REJECTED"
                state["halted_window_id"] = window.window_id
                self._checkpoint.write_epoch_resume(cfg, epoch_id, state)
                return self._epoch_public_result(
                    cfg,
                    epoch_id=epoch_id,
                    model_year=model_year,
                    state=state,
                    completed=False,
                )
            if result.step is not None and result.step.committed:
                current_checkpoint_hash = str(result.step.checkpoint_hash)
                current_bundles, _ = self._checkpoint.load(
                    cfg,
                    current_checkpoint_hash,
                )
                state["current_checkpoint_hash"] = current_checkpoint_hash
            state["completed_train_windows"].append(window.window_id)
            state["status"] = "TRAINING"
            self._checkpoint.write_epoch_resume(cfg, epoch_id, state)

        state["status"] = "HISTORICAL_TEST"
        self._checkpoint.write_epoch_resume(cfg, epoch_id, state)
        for window in test_windows:
            if window.window_id in state["test_losses"]:
                continue
            batch = provider.load(cfg, window)
            self._require_provider_identity(
                cfg,
                checkpoint_identity,
                batch.checkpoint_identity,
            )
            result = self._executor.execute(
                cfg,
                batch.feature,
                batch.target,
                current_bundles,
                update=False,
                parent_checkpoint_hash=current_checkpoint_hash,
                checkpoint_identity=batch.checkpoint_identity,
                tensor_tool=batch.tensor_tool,
            )
            state["test_losses"][window.window_id] = float(result.loss.total) if result.loss is not None else None
            state["test_results"][window.window_id] = self._window_summary(
                cfg,
                result,
                coverage=batch.tensor_tool.coverage_status(cfg),
            )
            self._checkpoint.write_epoch_resume(cfg, epoch_id, state)
        losses = [float(value) for value in state["test_losses"].values() if value is not None]
        if not losses:
            raise V4TrainingError("historical-test 全部窗口无目标，不能接受 checkpoint")
        state["historical_test_loss"] = sum(losses) / len(losses)
        state["status"] = "EPOCH_CANDIDATE_READY"
        result = self._epoch_public_result(
            cfg,
            epoch_id=epoch_id,
            model_year=model_year,
            state=state,
            completed=True,
        )
        path = self._checkpoint.complete_epoch(cfg, epoch_id, result)
        return {**result, "epoch_result_path": str(path)}

    def accept_candidate(
        self,
        cfg: V4ProjectConfig,
        candidate: Mapping[str, Any],
        *,
        previous_best_loss: float | None,
    ) -> Path:
        self.require_config(cfg)
        if candidate.get("status") != "EPOCH_CANDIDATE_READY":
            raise V4TrainingError("只有完整 historical-test candidate 可 accepted")
        return self._checkpoint.mark_accepted(
            cfg,
            int(candidate["model_year"]),
            str(candidate["checkpoint_hash"]),
            historical_test_loss=float(candidate["historical_test_loss"]),
            previous_best_loss=previous_best_loss,
        )

    def _require_provider_identity(
        self,
        cfg: V4ProjectConfig,
        expected: Mapping[str, Any],
        actual: Mapping[str, Any],
    ) -> None:
        self.require_config(cfg)
        if dict(expected) != dict(actual):
            raise V4TrainingError("WindowProvider checkpoint identity 漂移")

    def _window_summary(
        self,
        cfg: V4ProjectConfig,
        result: V4WindowResult,
        *,
        coverage: Mapping[str, Any],
    ) -> dict[str, Any]:
        self.require_config(cfg)
        loss = result.loss
        loss_payload = None
        if loss is not None:
            atom_sources: dict[str, int] = {}
            atom_targets: dict[str, int] = {}
            for atom in loss.atoms:
                atom_sources[atom.source_loss] = atom_sources.get(atom.source_loss, 0) + 1
                for node_id in atom.target_node_ids:
                    atom_targets[node_id] = atom_targets.get(node_id, 0) + 1
            loss_payload = {
                "semantic_mse": loss.semantic_mse,
                "reaction": loss.reaction,
                "beta_correlation": loss.beta_correlation,
                "total": loss.total,
                "topic_losses": [asdict(item) for item in loss.topic_losses],
                "alpha_head_losses": [asdict(item) for item in loss.alpha_head_losses],
                "beta_head_losses": [asdict(item) for item in loss.beta_head_losses],
                "beta_pair_losses": [asdict(item) for item in loss.beta_pair_losses],
                "atom_count": len(loss.atoms),
                "atom_source_counts": dict(sorted(atom_sources.items())),
                "atom_target_counts": dict(sorted(atom_targets.items())),
                "excluded_unknown_claims": loss.excluded_unknown_claims,
            }
        return {
            "status": result.status,
            "loss_total": loss.total if loss is not None else None,
            "loss": loss_payload,
            "checkpoint_hash": (result.step.checkpoint_hash if result.step is not None else None),
            "accepted_patch_hashes": (
                [list(item) for item in result.step.patch_hashes]
                if result.step is not None and result.step.committed
                else []
            ),
            "rejected_nodes": ([list(item) for item in result.step.rejected_nodes] if result.step is not None else []),
            "tensor_tool_coverage": dict(coverage),
            "student_activation": self._pass_telemetry(result.student),
            "target_activation": (self._pass_telemetry(result.target) if result.target is not None else None),
        }

    def _pass_telemetry(self, result: Any) -> dict[str, int]:
        return {
            "logical_sessions": int(result.logical_sessions),
            "physical_turns": int(result.physical_turns),
            "tool_calls": int(result.tool_calls),
            "topic_shards": int(result.topic_shards),
            "retry_attempts": int(result.retry_attempts),
            "input_tokens": int(result.input_tokens),
            "output_tokens": int(result.output_tokens),
        }

    def _aggregate_loss_diagnostics(
        self,
        results: Mapping[str, Any],
    ) -> dict[str, Any]:
        macro: dict[str, list[float]] = {
            key: []
            for key in (
                "semantic_mse",
                "reaction",
                "beta_correlation",
                "total",
            )
        }
        topic: dict[str, dict[str, list[float]]] = {}
        alpha: dict[str, list[float]] = {}
        beta: dict[str, list[float]] = {}
        pairs: dict[str, list[float]] = {}
        for summary in results.values():
            if not isinstance(summary, Mapping):
                continue
            loss = summary.get("loss")
            if not isinstance(loss, Mapping):
                continue
            for key in macro:
                macro[key].append(float(loss[key]))
            for item in loss.get("topic_losses", ()):
                if not isinstance(item, Mapping):
                    continue
                code = str(item["topic_code"])
                target = topic.setdefault(
                    code,
                    {key: [] for key in macro},
                )
                for key in macro:
                    target[key].append(float(item[key]))
            for item in loss.get("alpha_head_losses", ()):
                if isinstance(item, Mapping):
                    alpha.setdefault(str(item["node_id"]), []).append(float(item["value"]))
            for item in loss.get("beta_head_losses", ()):
                if isinstance(item, Mapping):
                    beta.setdefault(str(item["node_id"]), []).append(float(item["value"]))
            for item in loss.get("beta_pair_losses", ()):
                if not isinstance(item, Mapping):
                    continue
                key = f"{item['left_node_id']}|{item['right_node_id']}"
                pairs.setdefault(key, []).append(float(item["overlap"]))

        def aggregate(values: Sequence[float]) -> dict[str, float | int]:
            if not values:
                return {"count": 0}
            return {
                "count": len(values),
                "mean": sum(values) / len(values),
                "min": min(values),
                "max": max(values),
            }

        return {
            "macro": {key: aggregate(values) for key, values in macro.items()},
            "topic": {
                code: {key: aggregate(values) for key, values in components.items()}
                for code, components in sorted(topic.items())
            },
            "alpha_head": {key: aggregate(values) for key, values in sorted(alpha.items())},
            "beta_head": {key: aggregate(values) for key, values in sorted(beta.items())},
            "beta_pair_overlap": {key: aggregate(values) for key, values in sorted(pairs.items())},
        }

    def _epoch_public_result(
        self,
        cfg: V4ProjectConfig,
        *,
        epoch_id: str,
        model_year: int,
        state: Mapping[str, Any],
        completed: bool,
    ) -> dict[str, Any]:
        self.require_config(cfg)
        return {
            "schema_version": "v4_epoch_result.v1",
            "config_hash": cfg.config_hash,
            "epoch_id": str(epoch_id),
            "model_year": int(model_year),
            "status": str(state["status"]),
            "completed": bool(completed),
            "checkpoint_hash": str(state["current_checkpoint_hash"]),
            "completed_train_window_count": len(state["completed_train_windows"]),
            "historical_test_window_count": len(state["test_losses"]),
            "historical_test_loss": state.get("historical_test_loss"),
            "train_loss_diagnostics": self._aggregate_loss_diagnostics(state.get("train_results", {})),
            "historical_test_loss_diagnostics": self._aggregate_loss_diagnostics(state.get("test_results", {})),
            "halted_window_id": state.get("halted_window_id"),
        }


__all__ = [
    "V4EpochRunner",
    "V4MatrixWindowProvider",
    "V4TrainingError",
    "V4WindowBatch",
    "V4WindowExecutor",
    "V4WindowPlanner",
    "V4WindowProvider",
]
