"""cache_dir — run 产物缓存目录约定

约定 (cache 子目录式):
- 因子缓存: .data/cache/<user>_factor_<name>/<indicator>.parquet + meta.md
- 策略缓存: .data/cache/<user>_strategy_<name>/<indicator>.parquet + meta.md
- 系统缓存 (replay/materialization): .data/cache/_replay/, .data/cache/_system_materialization/
- 临时缓存: .data/cache/_tmp/<runner>/<run_id>/
"""

from __future__ import annotations

from pathlib import Path

CACHE_ROOT = Path(".data/cache")


def resolve(user: str, module: str, name: str) -> Path:
    """通用 cache 子目录解析: <user>_<module>_<name>/"""
    if not user or not module or not name:
        raise ValueError("user / module / name 都不能为空")
    return CACHE_ROOT / f"{user}_{module}_{name}"


def factor_cache_dir(user: str, name: str) -> Path:
    return resolve(user, "factor", name)


def strategy_cache_dir(user: str, name: str) -> Path:
    return resolve(user, "strategy", name)


def tmp_cache_dir(runner: str, run_id: str) -> Path:
    return CACHE_ROOT / "_tmp" / runner / run_id


def replay_cache_dir() -> Path:
    return CACHE_ROOT / "_replay"


def materialization_cache_dir() -> Path:
    return CACHE_ROOT / "_system_materialization"
