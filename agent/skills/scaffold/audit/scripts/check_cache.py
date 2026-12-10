"""check_cache — result 域与杂项 cache 子目录都能反查到 standard 包 / research 条目.

两域拆分后 (2026-06-10):
- {paths.<module>.result}/<cat>/<name>/          → 反查 standard code 域
- {paths.<module>.result}/research/<user>/<name>/ → 反查 factor/<name>/ 或 strategy/<cat>/<name>/ research 目录
- .data/cache/<user>_<module>_<name>/             → 杂项 legacy, 反查 research/standard
"""
from __future__ import annotations

import sys
from pathlib import Path


def _paths(repo_root: Path):
    if str(repo_root) not in sys.path:
        sys.path.insert(0, str(repo_root))
    from quant_core.runtime import paths
    return paths


def _collect_known_names(repo_root: Path) -> set[tuple[str, str]]:
    """收集所有合法的 (module, name) 对 — standard 来自 code 域, research 来自 author 直隔离目录."""
    known: set[tuple[str, str]] = set()
    qp = _paths(repo_root)
    for module, code_root in (("factor", qp.factor_code_root()), ("strategy", qp.strategy_code_root())):
        if not code_root.exists():
            continue
        if module == "factor":
            # factor code 域自 2026-09-18 起扁平: <factor_code>/v{N}/
            for name_dir in code_root.iterdir():
                if name_dir.is_dir():
                    known.add((module, name_dir.name))
        else:
            for cat_dir in code_root.iterdir():
                if not cat_dir.is_dir():
                    continue
                for name_dir in cat_dir.iterdir():
                    if name_dir.is_dir():
                        known.add((module, name_dir.name))
    for module in ("factor", "strategy", "model"):
        res_root = repo_root / module  # 一级目录即 research
        if not res_root.exists():
            continue
        for user_dir in res_root.iterdir():
            if not user_dir.is_dir() or user_dir.name.startswith(("_", ".")):
                continue
            if module == "strategy":
                for cat_dir in user_dir.iterdir():
                    if not cat_dir.is_dir():
                        continue
                    for s_dir in cat_dir.iterdir():
                        if s_dir.is_dir():
                            known.add((module, s_dir.name))
            else:
                for f_dir in user_dir.iterdir():
                    if f_dir.is_dir():
                        known.add((module, f_dir.name))
    return known


def run(repo_root: Path) -> dict:
    qp = _paths(repo_root)
    known = _collect_known_names(repo_root)
    orphans: list[str] = []
    cache_count = 0

    # 1) 两域 result: standard 区 + research 区
    for module, result_root in (("factor", qp.factor_result_root()), ("strategy", qp.strategy_result_root())):
        if not result_root.exists():
            continue
        for cat_dir in result_root.iterdir():
            if not cat_dir.is_dir() or cat_dir.name.startswith(("_", ".")):
                continue
            if cat_dir.name == "research":
                for user_dir in cat_dir.iterdir():
                    if not user_dir.is_dir():
                        continue
                    for name_dir in user_dir.iterdir():
                        if not name_dir.is_dir():
                            continue
                        cache_count += 1
                        if (module, name_dir.name) not in known:
                            orphans.append(
                                f"{module}/result/research/{user_dir.name}/{name_dir.name} "
                                f"反查不到 research 项目 {module}/{user_dir.name}/{name_dir.name}"
                            )
                continue
            for name_dir in cat_dir.iterdir():
                if not name_dir.is_dir() or name_dir.name.startswith(("_", ".")):
                    continue
                cache_count += 1
                if (module, name_dir.name) not in known:
                    orphans.append(
                        f"{module}/result/{cat_dir.name}/{name_dir.name} 反查不到 standard 包 "
                        f"(code 域无 {module}/{name_dir.name})"
                    )

    # 2) 杂项 cache (legacy <user>_<module>_<name>)
    cache_root = repo_root / ".data" / "cache"
    if cache_root.exists():
        for entry in cache_root.iterdir():
            if not entry.is_dir() or entry.name.startswith(("_", ".")):
                continue
            if entry.name in {"factor", "strategy", "model"}:
                # 旧两级布局残留 — Stage 6 清理前保留提示
                orphans.append(
                    f".data/cache/{entry.name}/ 是迁移前旧布局残留, 验证后应清理 "
                    "(新落点: .data/<module>/result/)"
                )
                continue
            cache_count += 1
            parts = entry.name.split("_", 2)
            if len(parts) < 3:
                orphans.append(
                    f"{entry.name} 既不是两域 result 布局, 也不符合杂项 <user>_<module>_<name> 命名"
                )
                continue
            _user, module, name = parts
            if module in ("factor", "strategy") :
                orphans.append(
                    f".data/cache/{entry.name} 属 factor/strategy 域, 应迁移到 "
                    f".data/{module}/result/research/{_user}/{name}/"
                )
            elif (module, name) not in known:
                orphans.append(
                    f"{entry.name} 反查不到 {module}/{name} (research 或 standard 都无)"
                )

    return {
        "status": "PASS" if not orphans else "FAIL",
        "violations": orphans,
        "cache_count": cache_count,
        "orphan_count": len(orphans),
    }
