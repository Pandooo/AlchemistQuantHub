"""v4 真实 canary、2021 accepted checkpoint 与 2022 封版推理编排。"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from .approval import V4ApprovalManager
from .bundles import V4BundleInitializer
from .checkpoint import V4CheckpointManager
from .closure_runtime import V4ClosureRuntime
from .config import V4ConfigBound, V4ProjectConfig
from .data import V4DataManager
from .identity import V4IdentityBuilder
from .lifecycle import (
    V4AnnualTrainingController,
    V4UnseenInferenceController,
)
from .node_runtime import V4NodeRuntime
from .preflight import V4PreflightCoordinator
from .runtime import V4LedgeredRuntime, V4ModelRuntime
from .training import (
    V4MatrixWindowProvider,
    V4WindowExecutor,
    V4WindowPlanner,
)


class V4FormalRunError(RuntimeError):
    """正式运行试图越过 Matrix、CP5、accepted 或封版边界。"""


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
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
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


def _json_object(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise V4FormalRunError(f"运行 artifact 不存在: {path}")
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise V4FormalRunError(f"运行 artifact JSON 非法: {path}") from exc
    if not isinstance(value, dict):
        raise V4FormalRunError(f"运行 artifact 顶层必须为 object: {path}")
    return value


class _V4FormalBase(V4ConfigBound):
    def __init__(
        self,
        cfg: V4ProjectConfig,
        *,
        runtime: V4ModelRuntime | None,
        checkpoint: V4CheckpointManager | None,
        run_scope: str,
    ) -> None:
        super().__init__(cfg)
        self._preflight = V4PreflightCoordinator(cfg)
        self._run_root = self._preflight.run_root
        # Topic scope 产物按 config 血缘继承，可能落在同指纹祖先 run 下。
        self._topic_root = self._preflight.topic_root
        if runtime is None:
            delegate = V4NodeRuntime(
                cfg,
                root=self._run_root / run_scope / "node_runtime",
            )
            ledgered = V4LedgeredRuntime(
                cfg,
                delegate,
                root=self._run_root / run_scope / "calls",
            )
            self._runtime: V4ModelRuntime = V4ClosureRuntime(
                cfg,
                ledgered=ledgered,
                delegate=delegate,
            )
        else:
            self._runtime = runtime
        self._checkpoint = checkpoint or V4CheckpointManager(
            cfg,
            root=self._run_root / run_scope / "training",
        )
        self._data = V4DataManager(cfg)

    def _ready_preflight(self, cfg: V4ProjectConfig) -> dict[str, Any]:
        self.require_config(cfg)
        result = self._preflight.audit(cfg)
        if result.get("status") != "V4_PREFLIGHT_READY_FOR_FIXTURE_CANARY":
            raise V4FormalRunError("正式执行前置条件未闭合: " + str(result.get("status")))
        matrix = result.get("output_matrix")
        if not isinstance(matrix, Mapping) or set(matrix.get("matrix_hashes", {})) != {
            "title",
            "body",
            "summary",
        }:
            raise V4FormalRunError("预检未提供三个冻结 Matrix hash")
        return result

    def _identity(
        self,
        cfg: V4ProjectConfig,
        preflight: Mapping[str, Any],
    ) -> dict[str, Any]:
        self.require_config(cfg)
        manifest = _json_object(self._topic_root / "topic_registry_manifest.json")
        matrix = preflight["output_matrix"]
        return V4IdentityBuilder(cfg).build(
            cfg,
            self._runtime,
            topic_registry_manifest=manifest,
            feature_matrix_hashes=matrix["matrix_hashes"],
        )

    def _provider(
        self,
        cfg: V4ProjectConfig,
        *,
        identity: Mapping[str, Any],
        registry_version: str,
    ) -> V4MatrixWindowProvider:
        self.require_config(cfg)
        catalog_paths = [self._topic_root / "unknown_catalog.parquet"]
        heldout_start = str(cfg.get(cfg, "data.topic_registry.fit_cutoff"))[:10].replace("-", "")
        heldout_end = str(cfg.get(cfg, "data.windows.unseen_end_exclusive"))[:10].replace("-", "")
        heldout = self._topic_root / "heldout" / f"{heldout_start}_{heldout_end}" / "heldout_unknown_catalog.parquet"
        if heldout.is_file():
            catalog_paths.append(heldout)
        unknown = self._data.unknown_documents(
            cfg,
            catalog_paths=catalog_paths,
            registry_version=registry_version,
        )
        return V4MatrixWindowProvider(
            cfg,
            identity,
            unknown_documents=unknown,
        )


class V4RealCanaryRunner(_V4FormalBase):
    """使用真实 Matrix/模型跑一个完整 update，产物与正式 checkpoint 隔离。"""

    def __init__(
        self,
        cfg: V4ProjectConfig,
        *,
        runtime: V4ModelRuntime | None = None,
        checkpoint: V4CheckpointManager | None = None,
    ) -> None:
        super().__init__(
            cfg,
            runtime=runtime,
            checkpoint=checkpoint,
            run_scope="real_canary",
        )

    def run(self, cfg: V4ProjectConfig) -> dict[str, Any]:
        self.require_config(cfg)
        preflight = self._ready_preflight(cfg)
        identity = self._identity(cfg, preflight)
        provider = self._provider(
            cfg,
            identity=identity,
            registry_version=str(identity["topic_registry_version"]),
        )
        windows = V4WindowPlanner(cfg).windows(cfg, "train_update")
        if not windows:
            raise V4FormalRunError("真实 canary 没有 train_update 窗口")
        window = windows[-1]
        batch = provider.load(cfg, window)
        bundles = V4BundleInitializer(cfg).initialize(cfg)
        result = V4WindowExecutor(cfg, self._runtime, self._checkpoint).execute(
            cfg,
            batch.feature,
            batch.target,
            bundles,
            update=True,
            parent_checkpoint_hash=None,
            checkpoint_identity=batch.checkpoint_identity,
            tensor_tool=batch.tensor_tool,
        )
        if result.status != "UPDATED" or result.step is None or not result.step.committed:
            raise V4FormalRunError(f"真实 canary 未通过 16/16 原子门: {result.status}")
        if len(result.student.workflow) != 64:
            raise V4FormalRunError("真实 canary Workflow 输出数不是 64")
        if len(result.student.beta) != 32 or len(result.student.alpha) != 32:
            raise V4FormalRunError("真实 canary Beta/Alpha 输出数不是 32/32")
        if result.target is None or result.loss is None:
            raise V4FormalRunError("真实 canary 缺 Target/Loss")
        core = {
            "schema_version": "v4_real_canary_result.v1",
            "config_hash": cfg.config_hash,
            "status": "V4_REAL_CANARY_PASSED",
            "window_id": window.window_id,
            "feature_tensor_hash": batch.feature.tensor_hash,
            "target_tensor_hash": batch.target.tensor_hash,
            "checkpoint_identity_hash": identity["checkpoint_identity_hash"],
            "harness_manifest_hash": identity["harness_manifest_hash"],
            "runtime_protocol_hash": identity["model_protocol_hash"],
            "checkpoint_hash": result.step.checkpoint_hash,
            "student_counts": {
                "workflow": len(result.student.workflow),
                "beta": len(result.student.beta),
                "alpha": len(result.student.alpha),
            },
            "target_counts": {
                "workflow": len(result.target.workflow),
                "beta": len(result.target.beta),
                "alpha": len(result.target.alpha),
            },
            "loss": {
                "semantic_mse": result.loss.semantic_mse,
                "reaction": result.loss.reaction,
                "beta_correlation": result.loss.beta_correlation,
                "total": result.loss.total,
            },
            "atom_count": len(result.loss.atoms),
            "runtime_telemetry": self._telemetry(cfg),
        }
        payload = {**core, "result_hash": _hash_json(core)}
        path = _atomic_json(self._run_root / "real_canary" / "latest.json", payload)
        return {**payload, "result_path": str(path)}

    def _telemetry(self, cfg: V4ProjectConfig) -> dict[str, Any]:
        self.require_config(cfg)
        method = getattr(self._runtime, "telemetry", None)
        return dict(method(cfg)) if method is not None else {"available": False}


class V4TrainThrough2022Controller(_V4FormalBase):
    """CP5 后执行首年度训练与 2022 unseen，并在 CP7 前硬停止。"""

    def __init__(
        self,
        cfg: V4ProjectConfig,
        *,
        runtime: V4ModelRuntime | None = None,
        checkpoint: V4CheckpointManager | None = None,
    ) -> None:
        super().__init__(
            cfg,
            runtime=runtime,
            checkpoint=checkpoint,
            run_scope="formal",
        )

    def run(
        self,
        cfg: V4ProjectConfig,
        *,
        expected_cp5_evidence: Mapping[str, Any],
    ) -> dict[str, Any]:
        self.require_config(cfg)
        preflight = self._ready_preflight(cfg)
        V4ApprovalManager(cfg).verify_cp5(
            cfg,
            expected_evidence=expected_cp5_evidence,
        )
        identity = self._identity(cfg, preflight)
        if expected_cp5_evidence.get("feature_matrix_hashes") != identity.get("feature_matrix_hashes"):
            raise V4FormalRunError("CP5 Matrix hash 与训练 identity 不一致")
        if expected_cp5_evidence.get("topic_registry_version") != identity.get("topic_registry_version"):
            raise V4FormalRunError("CP5 Registry 与训练 identity 不一致")
        provider = self._provider(
            cfg,
            identity=identity,
            registry_version=str(identity["topic_registry_version"]),
        )
        model_year = int(cfg.get(cfg, "data.windows.first_model_year"))
        annual = V4AnnualTrainingController(
            cfg,
            self._runtime,
            self._checkpoint,
        ).run(
            cfg,
            model_year=model_year,
            provider=provider,
            checkpoint_identity=identity,
        )
        if annual.get("status") != "V4_ANNUAL_CHECKPOINT_ACCEPTED":
            return self._persist_control(
                cfg,
                status=str(annual.get("status")),
                identity=identity,
                annual=annual,
                unseen=None,
            )
        unseen = V4UnseenInferenceController(
            cfg,
            self._runtime,
            self._checkpoint,
        ).run(
            cfg,
            model_year=model_year,
            provider=provider,
            checkpoint_identity=identity,
        )
        expected_status = str(cfg.get(cfg, "project.post_inference_stop_status"))
        if unseen.get("status") != expected_status:
            raise V4FormalRunError("2022 推理未停在共同 ALIGN checkpoint")
        if int(unseen.get("completed_window_count", 0)) != 12:
            raise V4FormalRunError("2022 未完成十二个月封版推理")
        return self._persist_control(
            cfg,
            status=expected_status,
            identity=identity,
            annual=annual,
            unseen=unseen,
        )

    def _persist_control(
        self,
        cfg: V4ProjectConfig,
        *,
        status: str,
        identity: Mapping[str, Any],
        annual: Mapping[str, Any],
        unseen: Mapping[str, Any] | None,
    ) -> dict[str, Any]:
        self.require_config(cfg)
        core = {
            "schema_version": "v4_train_through_2022_control.v1",
            "config_hash": cfg.config_hash,
            "status": status,
            "checkpoint_identity_hash": identity["checkpoint_identity_hash"],
            "annual": dict(annual),
            "unseen": dict(unseen) if unseen is not None else None,
            "automatic_post_2022_training": False,
        }
        payload = {**core, "control_hash": _hash_json(core)}
        path = _atomic_json(self._run_root / "formal" / "train_through_2022.json", payload)
        return {**payload, "control_path": str(path)}


__all__ = [
    "V4FormalRunError",
    "V4RealCanaryRunner",
    "V4TrainThrough2022Controller",
]
