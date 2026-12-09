"""quant_core.runtime — 跨模块运行时

- Runner: 抽象基类, 任何业务 runner 必须继承实现 run()
- cache_dir: run 产物 cache 目录约定
"""

from quant_core.runtime.cache_dir import (
    CACHE_ROOT,
    materialization_cache_dir,
    resolve as resolve_cache_dir,
    strategy_cache_dir,
    tmp_cache_dir,
)
from quant_core.runtime.checkpoint_registry import (
    CheckpointAuditFinding,
    CheckpointRegistryReport,
    MissingCheckpointSeed,
    ModelCheckpointRecord,
    audit_checkpoint_metadata,
    parse_checkpoint_filename,
    scan_checkpoint_dir,
    write_checkpoint_registry,
)
from quant_core.runtime.gpu_parallel import (
    GPUDeviceSpec,
    GPUParallelPlan,
    GPUProcessSlot,
    GPUTaskAssignment,
    GPUWorkloadSpec,
    detect_nvidia_smi,
    estimate_torch_sequence_vram_mb,
    plan_gpu_parallelism,
)
from quant_core.runtime.model_update import (
    ModelBlockedRange,
    ModelInferenceRange,
    ModelTrainingTask,
    ModelUpdatePlanner,
    ModelUpdatePlan,
    ModelYearAlias,
    plan_model_update,
)
from quant_core.runtime.paths import current_user
from quant_core.runtime.run_progress import (
    checkpoint,
    complete_run,
    get_progress,
    list_runs,
    start_run,
)
from quant_core.runtime.runner_base import Runner

__all__ = [
    "Runner",
    "CACHE_ROOT",
    "resolve_cache_dir",
    "strategy_cache_dir",
    "tmp_cache_dir",
    "materialization_cache_dir",
    # model checkpoint registry
    "ModelCheckpointRecord",
    "MissingCheckpointSeed",
    "CheckpointAuditFinding",
    "CheckpointRegistryReport",
    "audit_checkpoint_metadata",
    "parse_checkpoint_filename",
    "scan_checkpoint_dir",
    "write_checkpoint_registry",
    # gpu parallel planning
    "GPUDeviceSpec",
    "GPUWorkloadSpec",
    "GPUProcessSlot",
    "GPUTaskAssignment",
    "GPUParallelPlan",
    "detect_nvidia_smi",
    "estimate_torch_sequence_vram_mb",
    "plan_gpu_parallelism",
    # model update planning
    "ModelInferenceRange",
    "ModelTrainingTask",
    "ModelBlockedRange",
    "ModelYearAlias",
    "ModelUpdatePlan",
    "ModelUpdatePlanner",
    "plan_model_update",
    # user identity
    "current_user",
    # run progress
    "start_run",
    "checkpoint",
    "complete_run",
    "get_progress",
    "list_runs",
]
