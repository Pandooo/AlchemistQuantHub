"""check_pool — factor/strategy 池索引 (_path_index.yaml) ↔ 实际目录一致."""
from __future__ import annotations

from pathlib import Path

try:
    import yaml  # type: ignore
except ImportError:
    yaml = None  # type: ignore


def _scan_factor_dirs(repo_root: Path) -> set[str]:
    root = repo_root / "factor" / "research"
    found: set[str] = set()
    if not root.exists():
        return found
    for user_dir in root.iterdir():
        if not user_dir.is_dir() or user_dir.name.startswith(("_", ".")):
            continue
        for factor_dir in user_dir.iterdir():
            if factor_dir.is_dir() and (factor_dir / "SPEC.md").exists():
                found.add(f"factor/research/{user_dir.name}/{factor_dir.name}")
    return found


def _scan_strategy_dirs(repo_root: Path) -> set[str]:
    root = repo_root / "strategy" / "research"
    found: set[str] = set()
    if not root.exists():
        return found
    for user_dir in root.iterdir():
        if not user_dir.is_dir() or user_dir.name.startswith(("_", ".")):
            continue
        for cat_dir in user_dir.iterdir():
            if not cat_dir.is_dir():
                continue
            for s_dir in cat_dir.iterdir():
                if s_dir.is_dir() and (s_dir / "SPEC.md").exists():
                    found.add(
                        f"strategy/research/{user_dir.name}/{cat_dir.name}/{s_dir.name}"
                    )
    return found


def _read_index(path: Path, key: str) -> set[str]:
    if not path.exists() or yaml is None:
        return set()
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except Exception:
        return set()
    items = data.get(key, []) or []
    declared: set[str] = set()
    for it in items:
        p = it.get("path") if isinstance(it, dict) else None
        if p:
            declared.add(p.rstrip("/"))
    return declared


def run(repo_root: Path) -> dict:
    if yaml is None:
        return {"status": "SKIP", "reason": "yaml 未安装"}

    violations: list[str] = []

    # factor
    factor_idx = repo_root / "factor" / "research" / "_path_index.yaml"
    factor_dirs = _scan_factor_dirs(repo_root)
    factor_declared = _read_index(factor_idx, "factors")
    ghosts = factor_declared - factor_dirs
    wild = factor_dirs - factor_declared
    for g in sorted(ghosts):
        violations.append(f"factor 索引幽灵 (index 有但目录无): {g}")
    for w in sorted(wild):
        violations.append(f"factor 野生条目 (目录有但 index 无): {w}")

    # strategy
    strategy_idx = repo_root / "strategy" / "research" / "_path_index.yaml"
    strategy_dirs = _scan_strategy_dirs(repo_root)
    strategy_declared = _read_index(strategy_idx, "strategies")
    ghosts_s = strategy_declared - strategy_dirs
    wild_s = strategy_dirs - strategy_declared
    for g in sorted(ghosts_s):
        violations.append(f"strategy 索引幽灵: {g}")
    for w in sorted(wild_s):
        violations.append(f"strategy 野生条目: {w}")

    return {
        "status": "PASS" if not violations else "FAIL",
        "violations": violations,
        "factor_dir_count": len(factor_dirs),
        "strategy_dir_count": len(strategy_dirs),
    }
