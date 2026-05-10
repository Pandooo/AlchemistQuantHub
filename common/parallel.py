"""无感多进程/多线程并行计算工具。

自动检测 GIL 状态，选择最优并行策略：
- free-threaded Python (3.13t+): 用线程池，零序列化开销
- 标准 Python: 用进程池，绕过 GIL

用法:

    from common.parallel import pmap, pstarmap, papply

    # ① 替换 for 循环 — 最常用
    # 之前: results = [fn(x) for x in items]
    # 之后:
    results = pmap(fn, items)

    # ② 替换多参数 for 循环
    # 之前: results = [fn(a, b) for a, b in arg_pairs]
    # 之后:
    results = pstarmap(fn, arg_pairs)

    # ③ 替换 df.groupby().apply()
    # 之前: result = df.groupby("date").apply(fn)
    # 之后:
    result = papply(df, "date", fn)
"""

from __future__ import annotations

import multiprocessing as mp
import os
import sys
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor, as_completed
from contextlib import contextmanager
from typing import Any, Callable, Iterable, TypeVar

import pandas as pd

T = TypeVar("T")
R = TypeVar("R")

# ── GIL 检测 ──────────────────────────────────────────────────────────

GIL_DISABLED: bool = (
    hasattr(sys, "_is_gil_enabled") and not sys._is_gil_enabled()
)
"""True = free-threaded Python, 可以用线程做 CPU 密集计算。"""


# ── 配置 ──────────────────────────────────────────────────────────────

def cpu_count() -> int:
    """可用 CPU 核心数，优先读 ALCH_MAX_WORKERS 环境变量。"""
    override = os.environ.get("ALCH_MAX_WORKERS")
    if override:
        return int(override)
    return os.cpu_count() or 4


def default_workers() -> int:
    """默认 worker 数 = CPU - 2（留给系统/主进程），最少 2。"""
    return max(2, cpu_count() - 2)


def _pick_pool_class():
    """根据 GIL 状态选择最优执行器。"""
    return ThreadPoolExecutor if GIL_DISABLED else ProcessPoolExecutor


# ── 核心 API ──────────────────────────────────────────────────────────

@contextmanager
def get_pool(max_workers: int | None = None):
    """获取线程/进程池（自动选择）。"""
    n = max_workers or default_workers()
    PoolClass = _pick_pool_class()
    with PoolClass(max_workers=n) as pool:
        yield pool


def pmap(
    fn: Callable[[T], R],
    items: Iterable[T],
    max_workers: int | None = None,
) -> list[R]:
    """并行 map — 替换 [fn(x) for x in items]。

    fn 必须是 top-level 函数（进程池需要可 pickle）。
    free-threaded Python 下用线程，无此限制。
    """
    items_list = list(items)
    if len(items_list) <= 1:
        return [fn(items_list[0])] if items_list else []

    n = min(max_workers or default_workers(), len(items_list))
    PoolClass = _pick_pool_class()

    with PoolClass(max_workers=n) as pool:
        return list(pool.map(fn, items_list))


def pstarmap(
    fn: Callable[..., R],
    args_list: Iterable[tuple[Any, ...]],
    max_workers: int | None = None,
) -> list[R]:
    """并行 starmap — 替换 [fn(*args) for args in arg_pairs]。"""
    args_list = list(args_list)
    if len(args_list) <= 1:
        return [fn(*args_list[0])] if args_list else []

    n = min(max_workers or default_workers(), len(args_list))
    PoolClass = _pick_pool_class()

    with PoolClass(max_workers=n) as pool:
        futures = [pool.submit(fn, *args) for args in args_list]
        return [f.result() for f in futures]


def papply(
    df: pd.DataFrame,
    by: str | list[str],
    fn: Callable[[pd.DataFrame], Any],
    max_workers: int | None = None,
) -> pd.DataFrame:
    """并行 groupby-apply — 替换 df.groupby(by).apply(fn)。

    将每个 group 分发到独立 worker，结果自动 concat。
    始终使用线程池（numpy/pandas 内部释放 GIL，线程即可并行；
    且 fn 通常是 lambda/闭包，无法跨进程 pickle）。
    """
    groups = list(df.groupby(by))

    if len(groups) <= 1:
        if not groups:
            return pd.DataFrame()
        _, sub_df = groups[0]
        return fn(sub_df)

    n = min(max_workers or default_workers(), len(groups))

    # 始终用线程池：避免 pickle 问题，numpy 操作会释放 GIL
    with ThreadPoolExecutor(max_workers=n) as pool:
        results = list(pool.map(lambda args: fn(args[1]), groups))

    # 尝试 concat
    if results and isinstance(results[0], (pd.DataFrame, pd.Series)):
        keys = [k for k, _ in groups]
        return pd.concat(results, keys=keys)
    return pd.DataFrame({"key": [k for k, _ in groups], "result": results})


# ── 向后兼容别名 ──────────────────────────────────────────────────────

parallel_map = pmap
parallel_starmap = pstarmap
