"""check_pool — factor/strategy research StateIndex ↔ 实际目录一致."""
from __future__ import annotations

import json
import sys
from pathlib import Path


def _scan_factor_dirs(repo_root: Path) -> set[str]:
    root = repo_root / "factor"
    found: set[str] = set()
    if not root.exists():
        return found
    for user_dir in root.iterdir():
        if not user_dir.is_dir() or user_dir.name.startswith(("_", ".")):
            continue
        for factor_dir in user_dir.iterdir():
            if factor_dir.is_dir() and (factor_dir / "SPEC.md").exists():
                found.add(f"factor/{user_dir.name}/{factor_dir.name}")
    return found


def _scan_strategy_dirs(repo_root: Path) -> set[str]:
    root = repo_root / "strategy"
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
                        f"strategy/{user_dir.name}/{cat_dir.name}/{s_dir.name}"
                    )
    return found


def _query_state_index(repo_root: Path, entity_type: str) -> list[dict]:
    """从 StateIndex 查询指定类型的所有实体."""
    try:
        if str(repo_root) not in sys.path:
            sys.path.insert(0, str(repo_root))
        from quant_core.state_index.query import list_entities
        return list_entities(entity_type, active_only=True)  # retired/withdrawn 不算幽灵
    except Exception:
        return []


def _paths_from_state_index(entities: list[dict]) -> set[str]:
    """从 StateIndex 实体列表提取 source_path 集合."""
    return {
        str(e.get("source_path", "")).rstrip("/")
        for e in entities
        if e.get("source_path")
    }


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


def _validate_state_index_entities(repo_root: Path, entities: list[dict], domain: str) -> list[str]:
    """校验 StateIndex 中注册的实体: 目录存在性 + manifest 存在性."""
    violations: list[str] = []
    for entity in entities:
        path = str(entity.get("source_path", "")).rstrip("/")
        if not path:
            violations.append(f"{domain} StateIndex 条目缺 source_path: {entity.get('entity_code')}")
            continue
        if not (repo_root / path).is_dir():
            violations.append(f"{domain} StateIndex 指向不存在目录: {path}")
        manifest_path = repo_root / path / "manifest.json"
        if not manifest_path.exists():
            violations.append(f"{domain} StateIndex 条目缺 manifest.json: {path}")
    return violations


def run(repo_root: Path) -> dict:
    violations: list[str] = []

    # factor: 对比 StateIndex 注册 vs 文件系统实际目录
    factor_dirs = _scan_factor_dirs(repo_root)
    factor_entities = _query_state_index(repo_root, "factor_research")
    factor_declared = _paths_from_state_index(factor_entities)
    ghosts = factor_declared - factor_dirs
    wild = factor_dirs - factor_declared
    for g in sorted(ghosts):
        violations.append(f"factor StateIndex 幽灵 (StateIndex 有但目录无): {g}")
    for w in sorted(wild):
        violations.append(f"factor 野生条目 (目录有但 StateIndex 无): {w}")
    violations.extend(_validate_state_index_entities(repo_root, factor_entities, "factor"))
    for path in sorted(factor_dirs):
        violations.extend(_validate_manifest(repo_root, path, "factor"))

    # strategy: 对比 StateIndex 注册 vs 文件系统实际目录
    strategy_dirs = _scan_strategy_dirs(repo_root)
    strategy_entities = _query_state_index(repo_root, "strategy_research")
    strategy_declared = _paths_from_state_index(strategy_entities)
    ghosts_s = strategy_declared - strategy_dirs
    wild_s = strategy_dirs - strategy_declared
    for g in sorted(ghosts_s):
        violations.append(f"strategy StateIndex 幽灵: {g}")
    for w in sorted(wild_s):
        violations.append(f"strategy 野生条目 (目录有但 StateIndex 无): {w}")
    violations.extend(_validate_state_index_entities(repo_root, strategy_entities, "strategy"))
    for path in sorted(strategy_dirs):
        violations.extend(_validate_manifest(repo_root, path, "strategy"))

    return {
        "status": "PASS" if not violations else "FAIL",
        "violations": violations,
        "factor_dir_count": len(factor_dirs),
        "strategy_dir_count": len(strategy_dirs),
        "factor_index_count": len(factor_declared),
        "strategy_index_count": len(strategy_declared),
    }
