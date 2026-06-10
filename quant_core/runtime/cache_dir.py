"""cache_dir — run 产物缓存目录约定

约定 (2026-06-10 两域拆分后):
- 因子/策略 standard 结果: {paths.factor|strategy.result}/<cat>/<name>/ (由 factor_standard pipeline / standardize 管理, 不经此模块)
- 因子/策略 research 临时结果: {paths.factor|strategy.result}/research/<user>/<name>/ (resolve 自动分流)
- 杂项缓存: .data/cache/<user>_<module>_<name>/<indicator>.parquet + meta.md
- 系统缓存 (materialization): .data/cache/_system_materialization/
- 临时缓存: .data/cache/_tmp/<runner>/<run_id>/
"""

from __future__ import annotations

from pathlib import Path

from quant_core.runtime.paths import misc_cache_root, research_result_dir

CACHE_ROOT = misc_cache_root()


def resolve(user: str, module: str, name: str) -> Path:
    """通用 cache 子目录解析。

    - module 为 factor/strategy → 两域 result 的 research 区: {paths.<module>.result}/research/<user>/<name>/
    - 其他 module → 杂项: .data/cache/<user>_<module>_<name>/
    """
    if not user or not module or not name:
        raise ValueError("user / module / name 都不能为空")
    if module in ("factor", "strategy"):
        return research_result_dir(module, user, name)
    return CACHE_ROOT / f"{user}_{module}_{name}"


def strategy_cache_dir(user: str, name: str) -> Path:
    return resolve(user, "strategy", name)


def tmp_cache_dir(runner: str, run_id: str) -> Path:
    return CACHE_ROOT / "_tmp" / runner / run_id


def materialization_cache_dir() -> Path:
    return CACHE_ROOT / "_system_materialization"
