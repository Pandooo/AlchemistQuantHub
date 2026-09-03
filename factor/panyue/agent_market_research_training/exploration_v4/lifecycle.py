"""v4 年度多 epoch、accepted checkpoint 与 2022 未见推理控制面。"""

from __future__ import annotations

import hashlib
import json
import math
import os
import statistics
import tempfile
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from .bundles import V4BundleInitializer
from .checkpoint import V4CheckpointManager
from .config import V4ConfigBound, V4ConfigError, V4ProjectConfig
from .contracts import V4SkillBundle, V4WindowResult
from .runtime import V4ModelRuntime
from .training import (
    V4EpochRunner,
    V4TrainingError,
    V4WindowExecutor,
    V4WindowPlanner,
    V4WindowProvider,
)


class V4LifecycleError(V4TrainingError):
    """年度控制状态、训练策略或未见推理生命周期不闭合。"""


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _hash_json(value: Any) -> str:
    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _atomic_json(path: Path, value: Mapping[str, Any]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(
        prefix=f".{path.name}.",
        suffix=".tmp",
        dir=path.parent,
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump(
                dict(value),
                handle,
                ensure_ascii=False,
                sort_keys=True,
                indent=2,
            )
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    except Exception:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise
    return path


def _read_hashed_json(
    path: Path,
    *,
    hash_field: str,
    expected_config_hash: str,
) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise V4LifecycleError(f"控制文件顶层不是 object: {path}")
    expected = str(payload.pop(hash_field, ""))
    if payload.get("config_hash") != expected_config_hash:
        raise V4LifecycleError(f"控制文件 config_hash 漂移: {path}")
    if expected != _hash_json(payload):
        raise V4LifecycleError(f"控制文件 hash 漂移: {path}")
    return {**payload, hash_field: expected}


@dataclass(frozen=True)
class V4TrainingPolicy:
    """进入正式训练前必须由 config 显式解析的停止与预算策略。"""

    max_epochs: int
    patience: int
    max_epoch_action: str
    provider_max_physical_turns: int | None
    provider_budget_action: str
    source: str = "config"

    @classmethod
    def from_config(
        cls,
        cfg: V4ProjectConfig,
    ) -> V4TrainingPolicy:
        try:
            max_epochs = int(cfg.get(cfg, "training.max_epochs"))
            patience = int(cfg.get(cfg, "training.early_stopping.patience"))
            max_epoch_action = str(cfg.get(cfg, "training.early_stopping.max_epoch_action"))
            provider_max = cfg.get(
                cfg,
                "training.provider_safety_budget.max_physical_turns",
            )
            provider_action = str(cfg.get(cfg, "training.provider_safety_budget.action"))
        except (V4ConfigError, TypeError, ValueError) as exc:
            raise V4LifecycleError(
                "config 缺正式训练策略：必须显式提供 max_epochs、patience、"
                "max_epoch_action 与 provider_safety_budget；不得在代码中暗设默认值"
            ) from exc
        provider_limit = None if provider_max is None else int(provider_max)
        policy = cls(
            max_epochs=max_epochs,
            patience=patience,
            max_epoch_action=max_epoch_action,
            provider_max_physical_turns=provider_limit,
            provider_budget_action=provider_action,
        )
        policy.validate()
        return policy

    def validate(self) -> None:
        if self.max_epochs <= 0:
            raise V4LifecycleError("training.max_epochs 必须 > 0")
        if self.patience <= 0:
            raise V4LifecycleError("training.early_stopping.patience 必须 > 0")
        if self.patience > self.max_epochs:
            raise V4LifecycleError("patience 不得大于 max_epochs")
        if not self.max_epoch_action:
            raise V4LifecycleError("max_epoch_action 不能为空")
        if self.provider_max_physical_turns is not None and self.provider_max_physical_turns <= 0:
            raise V4LifecycleError("provider max_physical_turns 必须为 null 或正整数")
        if not self.provider_budget_action:
            raise V4LifecycleError("provider budget action 不能为空")

    def identity(self) -> dict[str, Any]:
        return {
            "max_epochs": self.max_epochs,
            "patience": self.patience,
            "max_epoch_action": self.max_epoch_action,
            "provider_max_physical_turns": self.provider_max_physical_turns,
            "provider_budget_action": self.provider_budget_action,
            "source": self.source,
        }


class V4AnnualTrainingController(V4ConfigBound):
    """多 epoch 训练；候选只在 historical-test 严格改善时更新 accepted。"""

    def __init__(
        self,
        cfg: V4ProjectConfig,
        runtime: V4ModelRuntime,
        checkpoint: V4CheckpointManager,
        *,
        planner: V4WindowPlanner | None = None,
        policy: V4TrainingPolicy | None = None,
    ) -> None:
        super().__init__(cfg)
        self._runtime = runtime
        self._checkpoint = checkpoint
        self._planner = planner or V4WindowPlanner(cfg)
        self._epoch = V4EpochRunner(
            cfg,
            runtime,
            checkpoint,
            planner=self._planner,
        )
        self._policy = policy or V4TrainingPolicy.from_config(cfg)
        self._policy.validate()

    def run(
        self,
        cfg: V4ProjectConfig,
        *,
        model_year: int,
        provider: V4WindowProvider,
        checkpoint_identity: Mapping[str, Any],
    ) -> dict[str, Any]:
        self.require_config(cfg)
        if int(model_year) != int(cfg.get(cfg, "data.windows.first_model_year")):
            raise V4LifecycleError("首基线只允许运行 config.data.windows.first_model_year")
        completed = _read_hashed_json(
            self._result_path(model_year),
            hash_field="result_hash",
            expected_config_hash=cfg.config_hash,
        )
        if completed is not None:
            if int(completed.get("model_year", -1)) != int(model_year):
                raise V4LifecycleError("annual result model_year 漂移")
            result = completed.get("result")
            if not isinstance(result, dict):
                raise V4LifecycleError("annual result payload 缺失")
            return {
                **result,
                "annual_result_path": str(self._result_path(model_year)),
            }
        identity = self._annual_identity(
            cfg,
            model_year=model_year,
            checkpoint_identity=checkpoint_identity,
        )
        state = self._load_annual_resume(cfg, model_year)
        if state is None:
            accepted = self._checkpoint.accepted(cfg, model_year)
            state = {
                "annual_identity": identity,
                "annual_identity_hash": _hash_json(identity),
                "model_year": int(model_year),
                "next_epoch": 1,
                "patience": 0,
                "best_checkpoint_hash": (str(accepted["checkpoint_hash"]) if accepted is not None else None),
                "best_loss": (float(accepted["historical_test_loss"]) if accepted is not None else None),
                "epoch_records": [],
                "status": "V4_ANNUAL_TRAINING_IN_PROGRESS",
            }
            self._write_annual_resume(cfg, model_year, state)
        elif state.get("annual_identity_hash") != _hash_json(identity):
            raise V4LifecycleError("annual resume identity 漂移")

        while int(state["next_epoch"]) <= self._policy.max_epochs:
            self._enforce_provider_budget(cfg)
            epoch_number = int(state["next_epoch"])
            epoch_id = f"{int(model_year)}-epoch-{epoch_number:03d}"
            initial_bundles, parent_hash, start_source = self._epoch_start(
                cfg,
                model_year=model_year,
                best_checkpoint_hash=state.get("best_checkpoint_hash"),
            )
            candidate = self._epoch.run_epoch(
                cfg,
                epoch_id=epoch_id,
                model_year=model_year,
                initial_bundles=initial_bundles,
                provider=provider,
                checkpoint_identity=checkpoint_identity,
                parent_checkpoint_hash=parent_hash,
            )
            if not bool(candidate.get("completed")):
                state["status"] = str(candidate["status"])
                state["halted_epoch"] = epoch_number
                state["halted_window_id"] = candidate.get("halted_window_id")
                self._write_annual_resume(cfg, model_year, state)
                return self._public_state(cfg, state)

            loss = float(candidate["historical_test_loss"])
            previous_best = state.get("best_loss")
            improved = previous_best is None or loss < float(previous_best)
            if improved:
                self._epoch.accept_candidate(
                    cfg,
                    candidate,
                    previous_best_loss=(float(previous_best) if previous_best is not None else None),
                )
                state["best_loss"] = loss
                state["best_checkpoint_hash"] = str(candidate["checkpoint_hash"])
                state["patience"] = 0
                verdict = "ACCEPTED"
            else:
                state["patience"] = int(state["patience"]) + 1
                verdict = "REJECTED_ROLLBACK_BEST"
            state["epoch_records"].append(
                {
                    "epoch": epoch_number,
                    "epoch_id": epoch_id,
                    "start_source": start_source,
                    "candidate_checkpoint_hash": str(candidate["checkpoint_hash"]),
                    "historical_test_loss": loss,
                    "previous_best_loss": previous_best,
                    "verdict": verdict,
                    "patience_after": int(state["patience"]),
                    "epoch_result_path": candidate.get("epoch_result_path"),
                }
            )
            state["next_epoch"] = epoch_number + 1
            state["status"] = "V4_ANNUAL_TRAINING_IN_PROGRESS"
            self._write_annual_resume(cfg, model_year, state)

            if int(state["patience"]) >= self._policy.patience:
                state["status"] = "V4_ANNUAL_CHECKPOINT_ACCEPTED"
                state["stop_reason"] = "historical_test_patience_exhausted"
                return self._complete_annual(cfg, model_year, state)

        state["status"] = self._policy.max_epoch_action
        state["stop_reason"] = "max_epochs_reached_before_patience_stop"
        self._write_annual_resume(cfg, model_year, state)
        return self._public_state(cfg, state)

    def _annual_identity(
        self,
        cfg: V4ProjectConfig,
        *,
        model_year: int,
        checkpoint_identity: Mapping[str, Any],
    ) -> dict[str, Any]:
        self.require_config(cfg)
        if checkpoint_identity.get("config_hash") != cfg.config_hash:
            raise V4LifecycleError("annual checkpoint identity 缺 config_hash")
        return {
            "schema_version": "v4_annual_training_identity.v1",
            "config_hash": cfg.config_hash,
            "model_year": int(model_year),
            "checkpoint_identity": dict(checkpoint_identity),
            "training_policy": self._policy.identity(),
            "train_windows": [item.window_id for item in self._planner.windows(cfg, "train_update")],
            "historical_test_windows": [item.window_id for item in self._planner.windows(cfg, "historical_test")],
        }

    def _epoch_start(
        self,
        cfg: V4ProjectConfig,
        *,
        model_year: int,
        best_checkpoint_hash: Any,
    ) -> tuple[tuple[V4SkillBundle, ...], str | None, str]:
        self.require_config(cfg)
        if best_checkpoint_hash:
            checkpoint_hash = str(best_checkpoint_hash)
            bundles, _ = self._checkpoint.load(cfg, checkpoint_hash)
            return bundles, checkpoint_hash, "current_year_accepted_best"
        previous = self._checkpoint.accepted(cfg, int(model_year) - 1)
        if previous is not None:
            checkpoint_hash = str(previous["checkpoint_hash"])
            bundles, _ = self._checkpoint.load(cfg, checkpoint_hash)
            return bundles, checkpoint_hash, "previous_year_accepted"
        return (
            V4BundleInitializer(cfg).initialize(cfg),
            None,
            "v4_initialization",
        )

    def _telemetry(self, cfg: V4ProjectConfig) -> dict[str, int]:
        self.require_config(cfg)
        method = getattr(self._runtime, "telemetry", None)
        if method is None:
            return {
                "ledger_count": 0,
                "superseded_ledger_count": 0,
                "logical_agent_sessions": 0,
                "physical_model_turns": 0,
                "physical_turns": 0,
                "tool_calls": 0,
                "topic_shards": 0,
                "retry_attempts": 0,
                "input_tokens": 0,
                "output_tokens": 0,
                "returned_document_count": 0,
                "content_document_count": 0,
            }
        value = method(cfg)
        if not isinstance(value, Mapping):
            raise V4LifecycleError("runtime telemetry 返回值非法")
        return {
            "ledger_count": int(value.get("ledger_count", 0)),
            "superseded_ledger_count": int(value.get("superseded_ledger_count", 0)),
            "logical_agent_sessions": int(value.get("logical_agent_sessions", 0)),
            "physical_model_turns": int(value.get("physical_model_turns", value.get("physical_turns", 0))),
            "physical_turns": int(value.get("physical_turns", 0)),
            "tool_calls": int(value.get("tool_calls", 0)),
            "topic_shards": int(value.get("topic_shards", 0)),
            "retry_attempts": int(value.get("retry_attempts", 0)),
            "input_tokens": int(value.get("input_tokens", 0)),
            "output_tokens": int(value.get("output_tokens", 0)),
            "returned_document_count": int(
                value.get("returned_document_count", 0)
            ),
            "content_document_count": int(
                value.get("content_document_count", 0)
            ),
        }

    def _enforce_provider_budget(self, cfg: V4ProjectConfig) -> None:
        self.require_config(cfg)
        limit = self._policy.provider_max_physical_turns
        if limit is None:
            return
        telemetry = self._telemetry(cfg)
        if telemetry["physical_turns"] >= limit:
            raise V4LifecycleError(
                f"{self._policy.provider_budget_action}: provider physical turns "
                f"{telemetry['physical_turns']} >= {limit}"
            )

    def _resume_path(self, model_year: int) -> Path:
        return self._checkpoint.root / "annual" / f"{int(model_year)}.resume.json"

    def _result_path(self, model_year: int) -> Path:
        return self._checkpoint.root / "annual" / f"{int(model_year)}.result.json"

    def _write_annual_resume(
        self,
        cfg: V4ProjectConfig,
        model_year: int,
        state: Mapping[str, Any],
    ) -> Path:
        self.require_config(cfg)
        core = {
            "schema_version": "v4_annual_training_resume.v1",
            "config_hash": cfg.config_hash,
            "model_year": int(model_year),
            "state": dict(state),
        }
        return _atomic_json(
            self._resume_path(model_year),
            {**core, "resume_hash": _hash_json(core)},
        )

    def _load_annual_resume(
        self,
        cfg: V4ProjectConfig,
        model_year: int,
    ) -> dict[str, Any] | None:
        self.require_config(cfg)
        payload = _read_hashed_json(
            self._resume_path(model_year),
            hash_field="resume_hash",
            expected_config_hash=cfg.config_hash,
        )
        if payload is None:
            return None
        if int(payload.get("model_year", -1)) != int(model_year):
            raise V4LifecycleError("annual resume model_year 漂移")
        state = payload.get("state")
        if not isinstance(state, dict):
            raise V4LifecycleError("annual resume state 缺失")
        return state

    def _complete_annual(
        self,
        cfg: V4ProjectConfig,
        model_year: int,
        state: Mapping[str, Any],
    ) -> dict[str, Any]:
        self.require_config(cfg)
        accepted = self._checkpoint.accepted(cfg, model_year)
        if accepted is None:
            raise V4LifecycleError("年度停止时不存在 accepted checkpoint")
        if str(accepted["checkpoint_hash"]) != str(state.get("best_checkpoint_hash")):
            raise V4LifecycleError("年度 best 与 accepted pointer 不一致")
        public = self._public_state(cfg, state)
        core = {
            "schema_version": "v4_annual_training_result.v1",
            "config_hash": cfg.config_hash,
            "model_year": int(model_year),
            "result": public,
        }
        _atomic_json(
            self._result_path(model_year),
            {**core, "result_hash": _hash_json(core)},
        )
        self._resume_path(model_year).unlink(missing_ok=True)
        return {**public, "annual_result_path": str(self._result_path(model_year))}

    def _public_state(
        self,
        cfg: V4ProjectConfig,
        state: Mapping[str, Any],
    ) -> dict[str, Any]:
        self.require_config(cfg)
        return {
            "schema_version": "v4_annual_training_public_state.v1",
            "config_hash": cfg.config_hash,
            "model_year": int(state["model_year"]),
            "status": str(state["status"]),
            "stop_reason": state.get("stop_reason"),
            "best_checkpoint_hash": state.get("best_checkpoint_hash"),
            "best_historical_test_loss": state.get("best_loss"),
            "patience": int(state["patience"]),
            "next_epoch": int(state["next_epoch"]),
            "epoch_count": len(state["epoch_records"]),
            "epoch_records": list(state["epoch_records"]),
            "training_policy": self._policy.identity(),
            "runtime_telemetry": self._telemetry(cfg),
        }


class V4UnseenInferenceController(V4ConfigBound):
    """用 2021 accepted Bundle 逐月推理 2022；只评价、不 backward。"""

    def __init__(
        self,
        cfg: V4ProjectConfig,
        runtime: V4ModelRuntime,
        checkpoint: V4CheckpointManager,
        *,
        planner: V4WindowPlanner | None = None,
    ) -> None:
        super().__init__(cfg)
        self._runtime = runtime
        self._checkpoint = checkpoint
        self._planner = planner or V4WindowPlanner(cfg)
        self._executor = V4WindowExecutor(cfg, runtime, checkpoint)

    def run(
        self,
        cfg: V4ProjectConfig,
        *,
        model_year: int,
        provider: V4WindowProvider,
        checkpoint_identity: Mapping[str, Any],
    ) -> dict[str, Any]:
        self.require_config(cfg)
        configured_unseen_year = int(str(cfg.get(cfg, "data.windows.unseen_start"))[:4])
        completed_path = self._root / f"{configured_unseen_year}.result.json"
        completed = _read_hashed_json(
            completed_path,
            hash_field="result_hash",
            expected_config_hash=cfg.config_hash,
        )
        if completed is not None:
            result = completed.get("result")
            if not isinstance(result, dict):
                raise V4LifecycleError("unseen result payload 缺失")
            if int(result.get("model_year", -1)) != int(model_year):
                raise V4LifecycleError("unseen result model_year 漂移")
            return {**result, "result_path": str(completed_path)}
        accepted = self._checkpoint.accepted(cfg, model_year)
        if accepted is None:
            raise V4LifecycleError(f"{model_year} accepted checkpoint 不存在，禁止 2022 推理")
        checkpoint_hash = str(accepted["checkpoint_hash"])
        bundles, _ = self._checkpoint.load(cfg, checkpoint_hash)
        frozen_hashes = {bundle.node_id: bundle.bundle_hash for bundle in bundles}
        windows = self._planner.windows(cfg, "unseen")
        expected_year = configured_unseen_year
        if not windows or {int(item.target_start[:4]) for item in windows} != {expected_year}:
            raise V4LifecycleError("unseen windows 不是单一封版年度")
        state = self._load_resume(cfg, expected_year)
        identity = {
            "schema_version": "v4_unseen_identity.v1",
            "config_hash": cfg.config_hash,
            "model_year": int(model_year),
            "unseen_year": expected_year,
            "accepted_checkpoint_hash": checkpoint_hash,
            "accepted_bundle_hashes": frozen_hashes,
            "checkpoint_identity": dict(checkpoint_identity),
            "windows": [item.window_id for item in windows],
        }
        identity_hash = _hash_json(identity)
        if state is None:
            state = {
                "identity": identity,
                "identity_hash": identity_hash,
                "completed_windows": {},
                "status": "V4_2022_UNSEEN_INFERENCE_IN_PROGRESS",
            }
            self._write_resume(cfg, expected_year, state)
        elif state.get("identity_hash") != identity_hash:
            raise V4LifecycleError("unseen resume identity 漂移")

        for window in windows:
            if window.window_id in state["completed_windows"]:
                self._verify_window_artifact(
                    cfg,
                    expected_year,
                    window.window_id,
                    state["completed_windows"][window.window_id],
                )
                continue
            batch = provider.load(cfg, window)
            if dict(batch.checkpoint_identity) != dict(checkpoint_identity):
                raise V4LifecycleError("unseen provider identity 漂移")
            result = self._executor.execute(
                cfg,
                batch.feature,
                batch.target,
                bundles,
                update=False,
                parent_checkpoint_hash=checkpoint_hash,
                checkpoint_identity=batch.checkpoint_identity,
                tensor_tool=batch.tensor_tool,
            )
            current_hashes = {bundle.node_id: bundle.bundle_hash for bundle in bundles}
            if current_hashes != frozen_hashes:
                raise V4LifecycleError("unseen 推理期间 Bundle 被修改")
            artifact = self._window_payload(
                cfg,
                result,
                feature_hash=batch.feature.tensor_hash,
                target_hash=batch.target.tensor_hash,
                feature_document_count=len(batch.feature.cells),
                target_document_count=len(batch.target.cells),
                accepted_checkpoint_hash=checkpoint_hash,
                accepted_bundle_hashes=frozen_hashes,
                tensor_tool_coverage=batch.tensor_tool.coverage_status(cfg),
                unknown_coverage=batch.tensor_tool.unknown_coverage_status(cfg),
            )
            path = self._window_path(expected_year, window.window_id)
            artifact_hash = _hash_json(artifact)
            _atomic_json(path, {**artifact, "artifact_hash": artifact_hash})
            state["completed_windows"][window.window_id] = {
                "path": str(path),
                "artifact_hash": artifact_hash,
            }
            self._write_resume(cfg, expected_year, state)

        statistics_payload = self._compile_statistics(
            cfg,
            unseen_year=expected_year,
            windows=tuple(item.window_id for item in windows),
            accepted_checkpoint_hash=checkpoint_hash,
            accepted_bundle_hashes=frozen_hashes,
        )
        statistics_path = self._root / f"{expected_year}_statistics.json"
        _atomic_json(
            statistics_path,
            {
                **statistics_payload,
                "statistics_hash": _hash_json(statistics_payload),
            },
        )
        state["status"] = str(cfg.get(cfg, "project.post_inference_stop_status"))
        state["statistics_path"] = str(statistics_path)
        state["statistics_hash"] = _hash_json(statistics_payload)
        result = {
            "schema_version": "v4_unseen_result.v1",
            "config_hash": cfg.config_hash,
            "status": state["status"],
            "model_year": int(model_year),
            "unseen_year": expected_year,
            "accepted_checkpoint_hash": checkpoint_hash,
            "completed_window_count": len(state["completed_windows"]),
            "statistics_path": str(statistics_path),
            "statistics_hash": state["statistics_hash"],
        }
        core = {
            "schema_version": "v4_unseen_control_result.v1",
            "config_hash": cfg.config_hash,
            "result": result,
        }
        result_path = self._root / f"{expected_year}.result.json"
        _atomic_json(result_path, {**core, "result_hash": _hash_json(core)})
        self._resume_path(expected_year).unlink(missing_ok=True)
        return {**result, "result_path": str(result_path)}

    @property
    def _root(self) -> Path:
        return self._checkpoint.root / "unseen"

    def _resume_path(self, unseen_year: int) -> Path:
        return self._root / f"{int(unseen_year)}.resume.json"

    def _window_path(self, unseen_year: int, window_id: str) -> Path:
        safe = window_id.replace(":", "__")
        return self._root / str(int(unseen_year)) / f"{safe}.json"

    def _write_resume(
        self,
        cfg: V4ProjectConfig,
        unseen_year: int,
        state: Mapping[str, Any],
    ) -> Path:
        self.require_config(cfg)
        core = {
            "schema_version": "v4_unseen_resume.v1",
            "config_hash": cfg.config_hash,
            "unseen_year": int(unseen_year),
            "state": dict(state),
        }
        return _atomic_json(
            self._resume_path(unseen_year),
            {**core, "resume_hash": _hash_json(core)},
        )

    def _load_resume(
        self,
        cfg: V4ProjectConfig,
        unseen_year: int,
    ) -> dict[str, Any] | None:
        self.require_config(cfg)
        payload = _read_hashed_json(
            self._resume_path(unseen_year),
            hash_field="resume_hash",
            expected_config_hash=cfg.config_hash,
        )
        if payload is None:
            return None
        if int(payload.get("unseen_year", -1)) != int(unseen_year):
            raise V4LifecycleError("unseen resume year 漂移")
        state = payload.get("state")
        if not isinstance(state, dict):
            raise V4LifecycleError("unseen resume state 缺失")
        return state

    def _window_payload(
        self,
        cfg: V4ProjectConfig,
        result: V4WindowResult,
        *,
        feature_hash: str,
        target_hash: str,
        feature_document_count: int,
        target_document_count: int,
        accepted_checkpoint_hash: str,
        accepted_bundle_hashes: Mapping[str, str],
        tensor_tool_coverage: Mapping[str, Any],
        unknown_coverage: Mapping[str, Any],
    ) -> dict[str, Any]:
        self.require_config(cfg)
        if result.step is not None:
            raise V4LifecycleError("unseen window 出现 optimizer step")
        return {
            "schema_version": "v4_unseen_window.v1",
            "config_hash": cfg.config_hash,
            "window": asdict(result.window),
            "status": result.status,
            "accepted_checkpoint_hash": accepted_checkpoint_hash,
            "accepted_bundle_hashes": dict(accepted_bundle_hashes),
            "feature_tensor_hash": feature_hash,
            "target_tensor_hash": target_hash,
            "feature_document_count": int(feature_document_count),
            "target_document_count": int(target_document_count),
            "student": asdict(result.student),
            "target": (asdict(result.target) if result.target is not None else None),
            "loss": asdict(result.loss) if result.loss is not None else None,
            "tensor_tool_coverage": dict(tensor_tool_coverage),
            "unknown_coverage": dict(unknown_coverage),
        }

    def _load_window_artifact(
        self,
        cfg: V4ProjectConfig,
        unseen_year: int,
        window_id: str,
    ) -> dict[str, Any]:
        self.require_config(cfg)
        path = self._window_path(unseen_year, window_id)
        if not path.is_file():
            raise V4LifecycleError(f"unseen window artifact 不存在: {path}")
        payload = json.loads(path.read_text(encoding="utf-8"))
        expected = str(payload.pop("artifact_hash", ""))
        if payload.get("config_hash") != cfg.config_hash:
            raise V4LifecycleError("unseen window config 漂移")
        if expected != _hash_json(payload):
            raise V4LifecycleError("unseen window artifact hash 漂移")
        return {**payload, "artifact_hash": expected}

    def _verify_window_artifact(
        self,
        cfg: V4ProjectConfig,
        unseen_year: int,
        window_id: str,
        pointer: Mapping[str, Any],
    ) -> None:
        self.require_config(cfg)
        payload = self._load_window_artifact(cfg, unseen_year, window_id)
        if payload["artifact_hash"] != pointer.get("artifact_hash"):
            raise V4LifecycleError("unseen resume pointer hash 漂移")
        if str(self._window_path(unseen_year, window_id)) != pointer.get("path"):
            raise V4LifecycleError("unseen resume pointer path 漂移")

    def _compile_statistics(
        self,
        cfg: V4ProjectConfig,
        *,
        unseen_year: int,
        windows: Sequence[str],
        accepted_checkpoint_hash: str,
        accepted_bundle_hashes: Mapping[str, str],
    ) -> dict[str, Any]:
        self.require_config(cfg)
        artifacts = [self._load_window_artifact(cfg, unseen_year, window_id) for window_id in windows]
        if len(artifacts) != len(windows):
            raise V4LifecycleError("unseen statistics window 数量不闭合")
        losses: dict[str, list[float]] = defaultdict(list)
        topic_stats: dict[str, Counter[str]] = defaultdict(Counter)
        alpha_stats: dict[str, Counter[str]] = defaultdict(Counter)
        beta_stats: dict[str, Counter[str]] = defaultdict(Counter)
        node_coverage_stats: dict[str, Counter[str]] = defaultdict(Counter)
        topic_loss_values: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
        alpha_head_loss_values: dict[str, list[float]] = defaultdict(list)
        beta_head_loss_values: dict[str, list[float]] = defaultdict(list)
        beta_pair_loss_values: dict[str, list[float]] = defaultdict(list)
        atom_sources: Counter[str] = Counter()
        monthly: list[dict[str, Any]] = []
        total_sessions = 0
        total_turns = 0
        total_tools = 0
        total_shards = 0
        total_retries = 0
        total_input_tokens = 0
        total_output_tokens = 0
        total_unknown_reads = 0
        for artifact in artifacts:
            loss = artifact.get("loss")
            month = {
                "window_id": artifact["window"]["window_id"],
                "feature_document_count": int(artifact["feature_document_count"]),
                "target_document_count": int(artifact["target_document_count"]),
                "status": artifact["status"],
                "loss": None,
            }
            if isinstance(loss, Mapping):
                month["loss"] = {
                    key: float(loss[key])
                    for key in (
                        "semantic_mse",
                        "reaction",
                        "beta_correlation",
                        "total",
                    )
                }
                for key, value in month["loss"].items():
                    losses[key].append(float(value))
                for atom in loss.get("atoms", ()):
                    topic = str(atom["topic_code"])
                    source = str(atom["source_loss"])
                    topic_stats[topic]["atom_count"] += 1
                    atom_sources[source] += 1
                for item in loss.get("topic_losses", ()):
                    if not isinstance(item, Mapping):
                        continue
                    topic_code = str(item["topic_code"])
                    for key in (
                        "semantic_mse",
                        "reaction",
                        "beta_correlation",
                        "total",
                    ):
                        topic_loss_values[topic_code][key].append(float(item[key]))
                for item in loss.get("alpha_head_losses", ()):
                    if isinstance(item, Mapping):
                        alpha_head_loss_values[str(item["node_id"])].append(float(item["value"]))
                for item in loss.get("beta_head_losses", ()):
                    if isinstance(item, Mapping):
                        beta_head_loss_values[str(item["node_id"])].append(float(item["value"]))
                for item in loss.get("beta_pair_losses", ()):
                    if isinstance(item, Mapping):
                        pair = f"{item['left_node_id']}|{item['right_node_id']}"
                        beta_pair_loss_values[pair].append(float(item["overlap"]))
                month["topic_losses"] = list(loss.get("topic_losses", ()))
                month["alpha_head_losses"] = list(loss.get("alpha_head_losses", ()))
                month["beta_head_losses"] = list(loss.get("beta_head_losses", ()))
                month["beta_pair_losses"] = list(loss.get("beta_pair_losses", ()))
            for pass_name in ("student", "target"):
                pass_payload = artifact.get(pass_name)
                if not isinstance(pass_payload, Mapping):
                    continue
                total_sessions += int(pass_payload["logical_sessions"])
                total_turns += int(pass_payload["physical_turns"])
                total_tools += int(pass_payload["tool_calls"])
                total_shards += int(pass_payload["topic_shards"])
                total_retries += int(pass_payload["retry_attempts"])
                total_input_tokens += int(pass_payload["input_tokens"])
                total_output_tokens += int(pass_payload["output_tokens"])
                for coverage in pass_payload.get("coverage_by_node", ()):
                    if not isinstance(coverage, Mapping):
                        continue
                    node_id = str(coverage["node_id"])
                    node_coverage_stats[node_id]["activation_count"] += int(coverage["activation_count"])
                    node_coverage_stats[node_id]["tool_event_count"] += int(coverage["event_count"])
                    node_coverage_stats[node_id]["topic_count_sum"] += len(coverage.get("topic_codes", ()))
                    node_coverage_stats[node_id]["returned_document_count_sum"] += len(
                        coverage.get("returned_document_ids", ())
                    )
                    node_coverage_stats[node_id]["content_document_count_sum"] += len(
                        coverage.get("content_document_ids", ())
                    )
                    node_coverage_stats[node_id]["cell_count_sum"] += len(coverage.get("cell_keys", ()))
                for item in pass_payload.get("workflow", ()):
                    topic_stats[str(item["topic_code"])][f"{pass_name}_workflow_views"] += 1
                for item in pass_payload.get("beta", ()):
                    node_id = str(item["node_id"])
                    topic = str(item["topic_code"])
                    beta_stats[node_id][f"{pass_name}_views"] += 1
                    topic_stats[topic][f"{pass_name}_beta_views"] += 1
                for item in pass_payload.get("alpha", ()):
                    node_id = str(item["node_id"])
                    topic = str(item["topic_code"])
                    alpha_stats[node_id][f"{pass_name}_reports"] += 1
                    alpha_stats[node_id][f"{pass_name}_report_chars"] += len(str(item["report"]))
                    topic_stats[topic][f"{pass_name}_alpha_reports"] += 1
            total_unknown_reads += int(artifact.get("unknown_coverage", {}).get("event_count", 0))
            monthly.append(month)

        return {
            "schema_version": "v4_unseen_statistics.v1",
            "config_hash": cfg.config_hash,
            "unseen_year": int(unseen_year),
            "status": str(cfg.get(cfg, "project.post_inference_stop_status")),
            "accepted_checkpoint_hash": accepted_checkpoint_hash,
            "accepted_bundle_hashes": dict(accepted_bundle_hashes),
            "window_count": len(artifacts),
            "monthly": monthly,
            "loss_statistics": {key: self._distribution(values) for key, values in sorted(losses.items())},
            "topic_statistics": {key: dict(sorted(value.items())) for key, value in sorted(topic_stats.items())},
            "alpha_statistics": {key: dict(sorted(value.items())) for key, value in sorted(alpha_stats.items())},
            "beta_statistics": {key: dict(sorted(value.items())) for key, value in sorted(beta_stats.items())},
            "topic_loss_statistics": {
                topic_code: {key: self._distribution(values) for key, values in sorted(components.items())}
                for topic_code, components in sorted(topic_loss_values.items())
            },
            "alpha_head_loss_statistics": {
                node_id: self._distribution(values) for node_id, values in sorted(alpha_head_loss_values.items())
            },
            "beta_head_loss_statistics": {
                node_id: self._distribution(values) for node_id, values in sorted(beta_head_loss_values.items())
            },
            "beta_pair_overlap_statistics": {
                pair: self._distribution(values) for pair, values in sorted(beta_pair_loss_values.items())
            },
            "node_coverage_statistics": {
                node_id: dict(sorted(values.items())) for node_id, values in sorted(node_coverage_stats.items())
            },
            "atom_source_counts": dict(sorted(atom_sources.items())),
            "activation_telemetry": {
                "logical_sessions": total_sessions,
                "physical_turns_in_pass_results": total_turns,
                "tool_calls_in_pass_results": total_tools,
                "topic_shards_in_pass_results": total_shards,
                "retry_attempts_in_pass_results": total_retries,
                "input_tokens_in_pass_results": total_input_tokens,
                "output_tokens_in_pass_results": total_output_tokens,
                "unknown_read_events": total_unknown_reads,
                "runtime_ledger": self._runtime_telemetry(cfg),
            },
            "bundle_mutation_during_unseen": False,
        }

    def _runtime_telemetry(self, cfg: V4ProjectConfig) -> dict[str, Any]:
        self.require_config(cfg)
        method = getattr(self._runtime, "telemetry", None)
        if method is None:
            return {
                "available": False,
                "ledger_count": None,
                "superseded_ledger_count": None,
                "logical_agent_sessions": None,
                "physical_model_turns": None,
                "physical_turns": None,
                "tool_calls": None,
                "topic_shards": None,
                "retry_attempts": None,
                "input_tokens": None,
                "output_tokens": None,
                "returned_document_count": None,
                "content_document_count": None,
            }
        value = method(cfg)
        return {"available": True, **dict(value)}

    @staticmethod
    def _distribution(values: Sequence[float]) -> dict[str, Any]:
        if not values:
            return {"count": 0}
        ordered = sorted(map(float, values))

        def quantile(probability: float) -> float:
            if len(ordered) == 1:
                return ordered[0]
            position = probability * (len(ordered) - 1)
            left = math.floor(position)
            right = math.ceil(position)
            if left == right:
                return ordered[left]
            weight = position - left
            return ordered[left] * (1.0 - weight) + ordered[right] * weight

        return {
            "count": len(ordered),
            "mean": statistics.fmean(ordered),
            "median": statistics.median(ordered),
            "p10": quantile(0.10),
            "p25": quantile(0.25),
            "p75": quantile(0.75),
            "p90": quantile(0.90),
            "min": ordered[0],
            "max": ordered[-1],
        }


__all__ = [
    "V4AnnualTrainingController",
    "V4LifecycleError",
    "V4TrainingPolicy",
    "V4UnseenInferenceController",
]
