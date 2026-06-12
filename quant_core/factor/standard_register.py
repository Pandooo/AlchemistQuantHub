"""标准因子注册与管线派生 — 公共 API。

标准因子入库后的注册核心逻辑, 供上层运维流程调用。

事实源:
  factor.py (代码事实源) → StateIndex SQLite (状态事实源)
"""

from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Any

import yaml


def _project_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _dependency_type(field: str) -> str:
    return "temp_matrix" if str(field).startswith("temp_") else "matrix"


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
                "dep_type": _dependency_type(dep.field),
                "window": int(dep.window),
                "pit_anchor": dep.pit_anchor,
                "as_industry_dummy": bool(dep.as_industry_dummy),
                "sparse_ffill": bool(dep.sparse_ffill),
                "intraday_1min": bool(dep.intraday_1min),
                "calendar_fill_value": dep.calendar_fill_value,
                "preserve_pit_history": bool(dep.preserve_pit_history),
                "preserve_columns": bool(dep.preserve_columns),
            })
    return deps



def _is_factor_dependency_field(
    field: str,
    *,
    factor_code: str | None,
    known_factor_codes: set[str],
    manifest_factor_codes: set[str] | None = None,
) -> bool:
    code = str(field).upper()
    if factor_code and code == str(factor_code).upper():
        return True
    if code in known_factor_codes:
        return True
    if manifest_factor_codes and code in manifest_factor_codes:
        return True
    return False


def normalize_standard_dependency_spec(
    factor_py: Path,
    *,
    factor_code: str | None = None,
    known_factor_codes: set[str] | list[str] | tuple[str, ...] | None = None,
) -> dict[str, Any]:
    """标准化 standard 因子的依赖声明。

    输出明确拆分:
    - matrix_inputs: 真正由 base matrix 层提供的数据字段, 保留 window/PIT/稀疏/日内标记
    - temp_matrix_inputs: 由 owner 管线维护的 temp matrix 字段
    - upstream_factor_codes: 由其他 standard factor 产出的因子依赖

    事实源: BaseFactor.dependencies (factor.py 代码事实源)。
    """
    known_codes = {str(c).upper() for c in (known_factor_codes or [])}
    matrix_inputs: list[dict] = []
    temp_matrix_inputs: list[dict] = []
    upstream_factor_codes: list[str] = []
    warnings: list[str] = []

    try:
        parsed_deps = parse_factor_dependencies(factor_py)
    except Exception as exc:  # noqa: BLE001
        parsed_deps = []
        warnings.append(f"factor.py dependencies 解析失败: {type(exc).__name__}: {exc}")

    def add_upstream(raw_field: str) -> None:
        code = str(raw_field).upper()
        if factor_code and code == str(factor_code).upper():
            warnings.append(f"忽略自依赖字段 {code}")
            return
        if code not in upstream_factor_codes:
            upstream_factor_codes.append(code)

    seen_matrix_fields: set[str] = set()
    seen_temp_fields: set[str] = set()
    for dep in parsed_deps:
        field = str(dep.get("field") or "")
        if not field:
            continue
        if _is_factor_dependency_field(
            field,
            factor_code=factor_code,
            known_factor_codes=known_codes,
            manifest_factor_codes=set(),
        ):
            add_upstream(field)
            continue
        dep_type = str(dep.get("dep_type") or _dependency_type(field))
        if dep_type == "temp_matrix":
            if field not in seen_temp_fields:
                temp_matrix_inputs.append(dep)
                seen_temp_fields.add(field)
            continue
        if field not in seen_matrix_fields:
            matrix_inputs.append(dep)
            seen_matrix_fields.add(field)

    return {
        "matrix_inputs": matrix_inputs,
        "temp_matrix_inputs": temp_matrix_inputs,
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
    known_factor_codes: set[str] | list[str] | tuple[str, ...] | None = None,
) -> dict:
    """从 factor.py 生成 registry entry 并写入 StateIndex。

    Parameters
    ----------
    standard_path : Path
        标准包目录 (含 factor.py)
    user : str
        因子发布者
    schedule : str
        cron 表达式 (默认每日 21:00)
    dry_run : bool
        仅生成 entry 不写入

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
    if not factor_py.exists():
        raise FileNotFoundError(f"标准包不完整 (缺 factor.py): {standard_path}")

    from quant_core.factor.meta_sync import extract_meta
    meta = extract_meta(factor_py)
    tags_path = standard_path / "tags.yaml"
    tags = yaml.safe_load(tags_path.read_text(encoding="utf-8")) if tags_path.exists() else {}

    factor_code = meta.get("factor_code") or tags.get("factor_code")
    if not factor_code:
        raise ValueError("无法从 factor.py 确定 factor_code")

    dep_spec = normalize_standard_dependency_spec(
        factor_py,
        factor_code=factor_code,
        known_factor_codes=known_factor_codes,
    )
    dependencies = dep_spec["matrix_inputs"]
    temp_dependencies = dep_spec["temp_matrix_inputs"]
    upstream_factor_codes = dep_spec["upstream_factor_codes"]

    cache_inputs = parse_cache_inputs(factor_py)
    incremental_ready = check_incremental_ready(factor_py)
    style = meta.get("category") or tags.get("style") or standard_path.parent.parent.name
    category = meta.get("category") or tags.get("category") or style

    entry: dict[str, Any] = {
        "factor_code": factor_code,
        "name": factor_code.lower(),
        "style": style,
        "standard_path": str(standard_path.relative_to(root)),
        "user": user,
        "indicators": ["score", "ic", "groups"],
        "matrix_inputs": dependencies,
        "temp_matrix_inputs": temp_dependencies,
        "upstream_factor_codes": upstream_factor_codes,
        "cache_inputs": cache_inputs,
        "incremental_ready": incremental_ready,
        "schedule": schedule if incremental_ready else None,
        "origin": meta.get("origin") or tags.get("origin"),
        "category": category,
    }
    if dep_spec["warnings"]:
        entry["dependency_warnings"] = dep_spec["warnings"]

    # ★ 依赖 matrix 契约完备性检查 (制度缺口堵口 2026-06-12):
    #   research 期 matrix 被 standard 因子依赖后, 此前没有任何环节强制补契约,
    #   导致日更链路 contract_missing。入库时即检查: 无契约依赖列入 contract_gaps,
    #   skill 层必须把 gaps 呈现给用户 (补契约 / 显式接受为手动维护) 后才能入库。
    gaps = []
    try:
        from quant_core.state_index.registry_sync import find_contract_for_matrix
        for dep in dependencies:
            dep_name = dep.get("field") if isinstance(dep, dict) else str(dep)
            if dep_name and find_contract_for_matrix(dep_name) is None:
                gaps.append(dep_name)
    except Exception:  # noqa: BLE001
        pass  # 状态库不可达时不阻塞注册 (工作区降级场景)
    if gaps:
        entry["contract_gaps"] = gaps

    if dry_run:
        return entry

    # 写入 StateIndex
    from quant_core.state_index.scanner import scan_factor_standard
    scan_factor_standard()

    return entry


def rebuild_pipeline_registry(
    *,
    dry_run: bool = False,
) -> dict:
    """重建管线注册 (触发 StateIndex 全量扫描)."""
    from quant_core.state_index.scanner import scan_factor_standard
    from quant_core.state_index import query

    if not dry_run:
        scan_factor_standard()

    entities = query.list_entities("factor_standard", with_deps=True, active_only=True)
    entries = []
    for e in entities:
        entries.append({
            "factor_code": e["entity_code"],
            "name": e["entity_code"].lower(),
            "category": (e.get("category") or "").lower(),
            "standard_path": e.get("source_path", ""),
            "origin": e.get("origin", ""),
            "schedule": e.get("schedule", "0 21 * * *"),
            "incremental_ready": e.get("incremental_ready", True),
            "indicators": e.get("indicators", ["score", "ic", "groups"]),
            "matrix_inputs": [
                {"field": d["dep_code"], "window": d.get("window")}
                for d in e.get("dependencies", [])
                if d.get("dep_type") == "matrix"
            ],
            "temp_matrix_inputs": [
                {"field": d["dep_code"], "window": d.get("window")}
                for d in e.get("dependencies", [])
                if d.get("dep_type") == "temp_matrix"
            ],
        })

    return {
        "schema_version": "2.0.0",
        "source": "state_index.sqlite",
        "factors": entries,
    }
