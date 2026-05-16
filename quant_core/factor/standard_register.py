"""标准因子注册与管线派生 — 公共 API。

上收自 agent/skills/factor/standard/scripts/register_pipeline.py 和
rebuild_pipeline_registry.py 的核心逻辑, 使 skill 脚本变薄壳。

派生链:
  factor.py + MANIFEST.json (事实源)
    → catalog.yaml (FactorRegistry.rebuild_catalog)
    → registry.yaml (rebuild_pipeline_registry, 本模块)
    → .data/cache/factor/ (FactorStandardPipeline)
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

import yaml


def _project_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _default_registry_path() -> Path:
    return _project_root() / "data" / "pipeline" / "sources" / "factor_standard" / "registry.yaml"


def _default_catalog_path() -> Path:
    return _project_root() / "factor" / "standard" / "catalog.yaml"


def _load_registry(path: Path) -> dict:
    if not path.exists():
        return {"factors": []}
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {"factors": []}


def _save_registry(reg: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(reg, allow_unicode=True, sort_keys=False), encoding="utf-8")


def check_incremental_ready(factor_py: Path) -> bool:
    """检查 factor.py 是否支持增量 (BaseFactor 范式或老环境变量范式)。"""
    text = factor_py.read_text(encoding="utf-8")
    if "BaseFactor" in text and "(BaseFactor)" in text:
        return True
    return all(v in text for v in (
        "AQH_FACTOR_START_YEAR", "AQH_FACTOR_END_YEAR",
        "AQH_FACTOR_EVAL_START", "AQH_FACTOR_EVAL_END",
    ))


def parse_factor_dependencies(factor_py: Path) -> list[dict]:
    """从 BaseFactor.definition().dependencies 解析依赖。"""
    from quant_core.factor import load_factor_classes

    deps: list[dict] = []
    for cls in load_factor_classes(factor_py):
        for dep in cls.definition().dependencies:
            deps.append({
                "field": dep.field,
                "window": int(dep.window),
                "pit_anchor": dep.pit_anchor,
                "as_industry_dummy": bool(dep.as_industry_dummy),
                "sparse_ffill": bool(dep.sparse_ffill),
                "intraday_1min": bool(dep.intraday_1min),
            })
    return deps


def parse_cache_inputs(factor_py: Path) -> list[dict]:
    """从 factor.py 解析 CacheRef(...) 声明。"""
    text = factor_py.read_text(encoding="utf-8")
    pattern = re.compile(
        r"CacheRef\(\s*user\s*=\s*[\"']([^\"']+)[\"']\s*,"
        r"\s*factor_name\s*=\s*[\"']([^\"']+)[\"']\s*,"
        r"\s*indicator\s*=\s*[\"']([^\"']+)[\"']\s*\)"
    )
    return [{"user": m.group(1), "factor_name": m.group(2), "indicator": m.group(3)}
            for m in pattern.finditer(text)]


def register_factor_to_pipeline(
    standard_path: Path,
    user: str,
    schedule: str = "0 21 * * *",
    *,
    dry_run: bool = False,
    registry_path: Path | None = None,
) -> dict:
    """从 factor.py + MANIFEST.json 生成 registry entry 并写入 registry.yaml。

    Parameters
    ----------
    standard_path : Path
        标准包目录 (含 factor.py + MANIFEST.json)
    user : str
        因子发布者
    schedule : str
        cron 表达式 (默认每日 21:00)
    dry_run : bool
        仅生成 entry 不写入
    registry_path : Path, optional
        自定义 registry.yaml 路径

    Returns
    -------
    dict
        生成的 registry entry
    """
    root = _project_root()
    standard_path = Path(standard_path)
    if not standard_path.is_absolute():
        standard_path = root / standard_path
    standard_path = standard_path.resolve()

    factor_py = standard_path / "factor.py"
    manifest_path = standard_path / "MANIFEST.json"
    if not all(p.exists() for p in (factor_py, manifest_path)):
        raise FileNotFoundError(f"标准包不完整 (缺 factor.py / MANIFEST.json): {standard_path}")

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    tags_path = standard_path / "tags.yaml"
    tags = yaml.safe_load(tags_path.read_text(encoding="utf-8")) if tags_path.exists() else {}

    factor_code = manifest.get("factor_code") or tags.get("factor_code")
    if not factor_code:
        raise ValueError("无法从 MANIFEST / tags 确定 factor_code")

    dependencies = parse_factor_dependencies(factor_py)
    manifest_inputs = manifest.get("matrix_inputs") or []
    if manifest_inputs:
        by_field = {d["field"]: d for d in dependencies}
        dependencies = []
        for item in manifest_inputs:
            field = item.get("field") if isinstance(item, dict) else str(item)
            dep = dict(by_field.get(field, {"field": field, "window": 1}))
            if isinstance(item, dict):
                dep.update(item)
            dependencies.append(dep)

    cache_inputs = parse_cache_inputs(factor_py)
    incremental_ready = check_incremental_ready(factor_py)
    style = standard_path.parent.parent.name

    entry: dict[str, Any] = {
        "factor_code": factor_code,
        "name": factor_code.lower(),
        "style": style,
        "standard_path": str(standard_path.relative_to(root)),
        "user": user,
        "indicators": ["score", "ic", "groups"],
        "matrix_inputs": dependencies,
        "cache_inputs": cache_inputs,
        "incremental_ready": incremental_ready,
        "schedule": schedule if incremental_ready else None,
        "origin": manifest.get("origin") or tags.get("origin"),
        "category": manifest.get("category") or tags.get("category") or style,
    }

    if dry_run:
        return entry

    reg_path = registry_path or _default_registry_path()
    reg = _load_registry(reg_path)
    factors = reg.setdefault("factors", [])
    factors[:] = [f for f in factors if f.get("factor_code") != factor_code]
    factors.append(entry)
    _save_registry(reg, reg_path)
    return entry


def rebuild_pipeline_registry(
    catalog_path: Path | None = None,
    registry_path: Path | None = None,
    *,
    dry_run: bool = False,
) -> dict:
    """从 catalog.yaml 派生 registry.yaml (管线投影)。

    catalog.yaml 是标准因子的唯一注册源; registry.yaml 只是管线投影。
    """
    root = _project_root()
    cat_path = catalog_path or _default_catalog_path()
    reg_path = registry_path or _default_registry_path()

    if not cat_path.exists():
        raise FileNotFoundError(f"catalog.yaml 不存在: {cat_path}")

    catalog = yaml.safe_load(cat_path.read_text(encoding="utf-8")) or {}
    entries = []
    for item in catalog.get("factors", []):
        standard_path = item.get("standard_path") or item.get("path")
        if not standard_path:
            continue
        path = Path(standard_path)
        if not path.is_absolute():
            path = root / path
        if path.name == "factor.py":
            path = path.parent
        user = item.get("user") or "system"
        entries.append(register_factor_to_pipeline(path, user=user, dry_run=True))

    registry = {
        "schema_version": "1.0.0",
        "source_catalog": str(cat_path.relative_to(root)),
        "factors": entries,
    }

    if not dry_run:
        _save_registry(registry, reg_path)

    return registry
