"""quant_core.runtime — 跨模块运行时

- RunRecord: 标准化运行记录 schema
- TaskState: 任务状态枚举
- Runner: 抽象基类, 任何业务 runner 必须继承并 emit RunRecord
- cache_dir: run 产物缓存目录约定
"""

from quant_core.runtime.cache_dir import (
    CACHE_ROOT,
    factor_cache_dir,
    materialization_cache_dir,
    replay_cache_dir,
    resolve as resolve_cache_dir,
    strategy_cache_dir,
    tmp_cache_dir,
)
from quant_core.runtime.run_record import LINEAGE_REQUIRED_KEYS, RunRecord
from quant_core.runtime.runner_base import Runner
from quant_core.runtime.task_state import TaskState

__all__ = [
    "RunRecord",
    "TaskState",
    "Runner",
    "LINEAGE_REQUIRED_KEYS",
    "CACHE_ROOT",
    "resolve_cache_dir",
    "factor_cache_dir",
    "strategy_cache_dir",
    "tmp_cache_dir",
    "replay_cache_dir",
    "materialization_cache_dir",
]
