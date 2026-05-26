"""check_pool — factor/strategy research catalog + manifest ↔ 实际目录一致."""
from __future__ import annotations

import json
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


def _read_catalog(path: Path, key: str) -> list[dict]:
    if not path.exists() or yaml is None:
        return []
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except Exception:
        return []
    items = data.get(key, []) or []
    return [it for it in items if isinstance(it, dict)]


def _paths_from_catalog(items: list[dict]) -> set[str]:
    return {str(it.get("path", "")).rstrip("/") for it in items if it.get("path")}


def _validate_manifest(repo_root: Path, research_path: str, domain: str) -> list[str]:
    violations: list[str] = []
    manifest_path = repo_root / research_path / "manifest.json"
    if not manifest_path.exists():
        return [f"{domain} research 缺 manifest.json: {research_path}"]
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        return [f"{domain} research manifest 解析失败: {research_path}: {exc}"]
    if manifest.get("domain") != domain:
        violations.append(
            f"{domain} research manifest domain={manifest.get('domain')!r} 与目录不一致: {research_path}"
        )
    pipeline_method = manifest.get("pipeline_method")
    if not isinstance(pipeline_method, dict):
        violations.append(f"{domain} research manifest 缺 pipeline_method: {research_path}")
        return violations
    for field in ("plugin", "method", "workflow_kind", "entry_command"):
        if not pipeline_method.get(field):
            violations.append(f"{domain} research manifest pipeline_method 缺字段 {field}: {research_path}")
    return violations


def _validate_catalog_items(repo_root: Path, items: list[dict], domain: str) -> list[str]:
    violations: list[str] = []
    for item in items:
        path = str(item.get("path", "")).rstrip("/")
        if not path:
            violations.append(f"{domain} catalog 条目缺 path")
            continue
        if not (repo_root / path).is_dir():
            violations.append(f"{domain} catalog 指向不存在目录: {path}")
        manifest_path = item.get("manifest_path")
        if not manifest_path:
            violations.append(f"{domain} catalog 条目缺 manifest_path: {path}")
        elif not (repo_root / str(manifest_path)).exists():
            violations.append(f"{domain} catalog manifest_path 不存在: {manifest_path}")
        pipeline_method = item.get("pipeline_method")
        if not isinstance(pipeline_method, dict):
            violations.append(f"{domain} catalog 条目缺 pipeline_method: {path}")
        else:
            for field in ("plugin", "method", "workflow_kind", "entry_command"):
                if not pipeline_method.get(field):
                    violations.append(f"{domain} catalog pipeline_method 缺字段 {field}: {path}")
    return violations


def run(repo_root: Path) -> dict:
    if yaml is None:
        return {"status": "SKIP", "reason": "yaml 未安装"}

    violations: list[str] = []

    # factor
    factor_idx = repo_root / "factor" / "research" / "catalog.yaml"
    factor_dirs = _scan_factor_dirs(repo_root)
    factor_items = _read_catalog(factor_idx, "factors")
    factor_declared = _paths_from_catalog(factor_items)
    ghosts = factor_declared - factor_dirs
    wild = factor_dirs - factor_declared
    for g in sorted(ghosts):
        violations.append(f"factor catalog 幽灵 (catalog 有但目录无): {g}")
    for w in sorted(wild):
        violations.append(f"factor 野生条目 (目录有但 catalog 无): {w}")
    violations.extend(_validate_catalog_items(repo_root, factor_items, "factor"))
    for path in sorted(factor_dirs):
        violations.extend(_validate_manifest(repo_root, path, "factor"))

    # strategy
    strategy_idx = repo_root / "strategy" / "research" / "catalog.yaml"
    strategy_dirs = _scan_strategy_dirs(repo_root)
    strategy_items = _read_catalog(strategy_idx, "strategies")
    strategy_declared = _paths_from_catalog(strategy_items)
    ghosts_s = strategy_declared - strategy_dirs
    wild_s = strategy_dirs - strategy_declared
    for g in sorted(ghosts_s):
        violations.append(f"strategy catalog 幽灵: {g}")
    for w in sorted(wild_s):
        violations.append(f"strategy 野生条目 (目录有但 catalog 无): {w}")
    violations.extend(_validate_catalog_items(repo_root, strategy_items, "strategy"))
    for path in sorted(strategy_dirs):
        violations.extend(_validate_manifest(repo_root, path, "strategy"))

    return {
        "status": "PASS" if not violations else "FAIL",
        "violations": violations,
        "factor_dir_count": len(factor_dirs),
        "strategy_dir_count": len(strategy_dirs),
        "factor_catalog_count": len(factor_declared),
        "strategy_catalog_count": len(strategy_declared),
    }
