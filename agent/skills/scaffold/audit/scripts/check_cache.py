"""check_cache — .data/cache/<key>/ 都能反查到 standard 包 / research 池条目."""
from __future__ import annotations

from pathlib import Path


def _collect_known_names(repo_root: Path) -> set[tuple[str, str]]:
    """收集所有合法的 (module, name) 对.

    module ∈ {factor, strategy}, name 来自 standard 路径 + research 目录.
    """
    known: set[tuple[str, str]] = set()
    for module in ("factor", "strategy"):
        std_root = repo_root / module / "standard"
        if std_root.exists():
            for cat_dir in std_root.iterdir():
                if not cat_dir.is_dir():
                    continue
                for name_dir in cat_dir.iterdir():
                    if name_dir.is_dir():
                        known.add((module, name_dir.name))
        res_root = repo_root / module / "research"
        if res_root.exists():
            for user_dir in res_root.iterdir():
                if not user_dir.is_dir() or user_dir.name.startswith(("_", ".")):
                    continue
                if module == "factor":
                    for f_dir in user_dir.iterdir():
                        if f_dir.is_dir():
                            known.add((module, f_dir.name))
                else:
                    for cat_dir in user_dir.iterdir():
                        if not cat_dir.is_dir():
                            continue
                        for s_dir in cat_dir.iterdir():
                            if s_dir.is_dir():
                                known.add((module, s_dir.name))
    return known


def run(repo_root: Path) -> dict:
    cache_root = repo_root / ".data" / "cache"
    if not cache_root.exists():
        return {"status": "SKIP", "reason": ".data/cache/ 不存在 (空环境)"}

    known = _collect_known_names(repo_root)
    orphans: list[str] = []
    cache_count = 0

    for entry in cache_root.iterdir():
        if not entry.is_dir() or entry.name.startswith(("_", ".")):
            continue
        cache_count += 1
        # 命名约定: <user>_<module>_<name>
        parts = entry.name.split("_", 2)
        if len(parts) < 3:
            orphans.append(f"{entry.name} 不符合 <user>_<module>_<name> 命名")
            continue
        _user, module, name = parts
        if (module, name) not in known:
            orphans.append(
                f"{entry.name} 反查不到 {module}/{name} (research 或 standard 都无)"
            )

    return {
        "status": "PASS" if not orphans else "FAIL",
        "violations": orphans,
        "cache_count": cache_count,
        "orphan_count": len(orphans),
    }
