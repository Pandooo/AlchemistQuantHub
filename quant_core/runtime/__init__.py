"""quant_core.runtime — 跨模块运行时

- Runner: 抽象基类, 任何业务 runner 必须继承实现 run()
- cache_dir: run 产物 cache 目录约定
"""

from quant_core.runtime.cache_dir import (
    CACHE_ROOT,
    factor_cache_dir,
    materialization_cache_dir,
    resolve as resolve_cache_dir,
    strategy_cache_dir,
    tmp_cache_dir,
)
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
    "factor_cache_dir",
    "strategy_cache_dir",
    "tmp_cache_dir",
    "materialization_cache_dir",
    # run progress
    "start_run",
    "checkpoint",
    "complete_run",
    "get_progress",
    "list_runs",
]
