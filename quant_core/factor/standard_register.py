"""标准因子注册与管线派生 — 公共 API。

标准因子入库后的管线注册核心逻辑, 供上层运维流程调用。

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


def _manifest_dep_to_dict(item: Any) -> dict | None:
    """把 MANIFEST.matrix_inputs 条目规整成 Dependency-like dict.

    历史 MANIFEST 里 matrix_inputs 同时出现过 str、{"field": ...}、
    以及单键 dict。本函数只做结构兼容, 不判断它到底是 matrix 还是 factor_code。
    """
    if isinstance(item, str):
        field = item
        raw: dict[str, Any] = {}
    elif isinstance(item, dict):
        field = item.get("field")
        raw = dict(item)
        if field is None and item:
            field = next(iter(item.keys()))
    else:
        return None
    if not field:
        return None
    out = {"field": str(field)}
    try:
        out["window"] = int(raw.get("window", 1))
    except (TypeError, ValueError):
        out["window"] = 1
    for key in ("pit_anchor", "as_industry_dummy", "sparse_ffill", "intraday_1min"):
        if key in raw:
            out[key] = raw[key]
    return out


def _normalize_factor_codes(items: list | tuple | None) -> list[str]:
    codes: list[str] = []
    for item in items or []:
        if isinstance(item, str):
            code = item
        elif isinstance(item, dict):
            code = item.get("factor_code") or item.get("code") or item.get("name") or item.get("field")
        else:
            code = None
        if code:
            codes.append(str(code).upper())
    return list(dict.fromkeys(codes))


def _is_factor_dependency_field(
    field: str,
    *,
    factor_code: str | None,
    known_factor_codes: set[str],
    manifest_factor_codes: set[str],
) -> bool:
    code = str(field).upper()
    if factor_code and code == str(factor_code).upper():
        return True
    if code in known_factor_codes:
        return True
    if code in manifest_factor_codes:
        return True
    return False


def normalize_standard_dependency_spec(
    factor_py: Path,
    *,
    manifest: dict | None = None,
    factor_code: str | None = None,
    known_factor_codes: set[str] | list[str] | tuple[str, ...] | None = None,
) -> dict[str, Any]:
    """标准化 standard 因子的依赖声明。

    输出明确拆分:
    - matrix_inputs: 真正由 matrix 层提供的数据字段, 保留 window/PIT/稀疏/日内标记
    - upstream_factor_codes: 由其他 standard factor 产出的因子依赖

    规则:
    1. BaseFactor.dependencies 是首要事实源。
    2. MANIFEST.matrix_inputs 仅在无法 import/解析 factor.py 时作为 legacy fallback;
       当 factor.py 可解析时, 不再允许 MANIFEST 里的旧污染项覆盖真实依赖。
    3. 已知 factor_code 或 MANIFEST.upstream_factor_codes 命中的字段归为 factor 依赖,
       不再进入 matrix_inputs。
    """
    manifest = manifest or {}
    known_codes = {str(c).upper() for c in (known_factor_codes or [])}
    manifest_factor_codes = set(_normalize_factor_codes(
        manifest.get("upstream_factor_codes") or manifest.get("factor_inputs") or []
    ))
    matrix_inputs: list[dict] = []
    upstream_factor_codes: list[str] = []
    warnings: list[str] = []

    try:
        parsed_deps = parse_factor_dependencies(factor_py)
    except Exception as exc:  # noqa: BLE001
        parsed_deps = []
        warnings.append(f"factor.py dependencies 解析失败, 回退 MANIFEST.matrix_inputs: {type(exc).__name__}: {exc}")

    def add_upstream(raw_field: str) -> None:
        code = str(raw_field).upper()
        if factor_code and code == str(factor_code).upper():
            warnings.append(f"忽略自依赖字段 {code}")
            return
        if code not in upstream_factor_codes:
            upstream_factor_codes.append(code)

    seen_matrix_fields: set[str] = set()
    for dep in parsed_deps:
        field = str(dep.get("field") or "")
        if not field:
            continue
        if _is_factor_dependency_field(
            field,
            factor_code=factor_code,
            known_factor_codes=known_codes,
            manifest_factor_codes=manifest_factor_codes,
        ):
            add_upstream(field)
            continue
        if field not in seen_matrix_fields:
            matrix_inputs.append(dep)
            seen_matrix_fields.add(field)

    # factor.py 可解析时, MANIFEST.matrix_inputs 不再补充额外字段, 防止旧污染继续传播。
    if not parsed_deps:
        for item in manifest.get("matrix_inputs") or []:
            dep = _manifest_dep_to_dict(item)
            if not dep:
                continue
            field = dep["field"]
            if _is_factor_dependency_field(
                field,
                factor_code=factor_code,
                known_factor_codes=known_codes,
                manifest_factor_codes=manifest_factor_codes,
            ):
                add_upstream(field)
                continue
            if field not in seen_matrix_fields:
                matrix_inputs.append(dep)
                seen_matrix_fields.add(field)

    for code in manifest_factor_codes:
        add_upstream(code)

    return {
        "matrix_inputs": matrix_inputs,
        "upstream_factor_codes": upstream_factor_codes,
        "warnings": warnings,
    }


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
    known_factor_codes: set[str] | list[str] | tuple[str, ...] | None = None,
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

    dep_spec = normalize_standard_dependency_spec(
        factor_py,
        manifest=manifest,
        factor_code=factor_code,
        known_factor_codes=known_factor_codes,
    )
    dependencies = dep_spec["matrix_inputs"]
    upstream_factor_codes = dep_spec["upstream_factor_codes"]

    cache_inputs = parse_cache_inputs(factor_py)
    incremental_ready = check_incremental_ready(factor_py)
    style = manifest.get("style") or tags.get("style") or standard_path.parent.parent.name
    category = manifest.get("category") or tags.get("category") or style

    entry: dict[str, Any] = {
        "factor_code": factor_code,
        "name": factor_code.lower(),
        "style": style,
        "standard_path": str(standard_path.relative_to(root)),
        "user": user,
        "indicators": ["score", "ic", "groups"],
        "matrix_inputs": dependencies,
        "upstream_factor_codes": upstream_factor_codes,
        "cache_inputs": cache_inputs,
        "incremental_ready": incremental_ready,
        "schedule": schedule if incremental_ready else None,
        "origin": manifest.get("origin") or tags.get("origin"),
        "category": category,
        "validation_status": manifest.get("validation_status"),
    }
    if manifest.get("model_artifacts"):
        entry["model_artifacts"] = manifest["model_artifacts"]
    if manifest.get("model_update_policy"):
        entry["model_update_policy"] = manifest["model_update_policy"]
    if dep_spec["warnings"]:
        entry["dependency_warnings"] = dep_spec["warnings"]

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
    catalog_factors = catalog.get("factors", [])
    known_factor_codes = {
        str(item.get("factor_code")).upper()
        for item in catalog_factors
        if item.get("factor_code")
    }
    def _version_num(item: dict) -> int:
        raw = item.get("package_version") or item.get("version") or ""
        if not raw and item.get("standard_path"):
            raw = Path(str(item["standard_path"])).name
        raw = str(raw)
        if raw.startswith("v") and raw[1:].isdigit():
            return int(raw[1:])
        return -1

    latest_by_code: dict[str, dict] = {}
    for item in catalog_factors:
        code = str(item.get("factor_code") or "").upper()
        if not code:
            continue
        current = latest_by_code.get(code)
        if current is None or _version_num(item) >= _version_num(current):
            latest_by_code[code] = item

    entries = []
    for item in latest_by_code.values():
        standard_path = item.get("standard_path") or item.get("path")
        if not standard_path:
            continue
        path = Path(standard_path)
        if not path.is_absolute():
            path = root / path
        if path.name == "factor.py":
            path = path.parent
        user = item.get("user") or "system"
        entries.append(register_factor_to_pipeline(
            path,
            user=user,
            dry_run=True,
            known_factor_codes=known_factor_codes,
        ))

    registry = {
        "schema_version": "1.0.0",
        "source_catalog": str(cat_path.relative_to(root)),
        "factors": entries,
    }

    if not dry_run:
        _save_registry(registry, reg_path)

    return registry
