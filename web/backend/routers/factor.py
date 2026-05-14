"""factor router — 因子页 API

读取真实平台数据: catalog.yaml + factor.py + operators/*.md + matrix/*.parquet
"""
from __future__ import annotations

import re
from pathlib import Path

from fastapi import APIRouter

router = APIRouter(tags=["factor"])

PROJECT_ROOT = Path(__file__).resolve().parents[3]
STANDARD_DIR = PROJECT_ROOT / "factor" / "standard"
CATALOG_PATH = STANDARD_DIR / "catalog.yaml"
OPERATORS_DIR = PROJECT_ROOT / "quant_core" / "factor" / "ops" / "operators"
MATRIX_DIR = PROJECT_ROOT / ".data" / "matrix"


def _parse_catalog() -> list[dict]:
    """Parse factor/standard/catalog.yaml → list of factor dicts."""
    if not CATALOG_PATH.exists():
        return []
    import yaml
    data = yaml.safe_load(CATALOG_PATH.read_text(encoding="utf-8"))
    return data.get("factors", []) if data else []


def _parse_factor_deps(factor_path: str) -> dict:
    """Parse a factor.py to extract matrix dependencies and code."""
    fp = PROJECT_ROOT / factor_path / "factor.py"
    if not fp.exists():
        return {"matrices": [], "code": ""}
    code = fp.read_text(encoding="utf-8")
    mat_pattern = re.compile(r'^([A-Z_]+)\s*=\s*"([^"]+)"', re.MULTILINE)
    matrices = [{"var": m.group(1), "matrix": m.group(2)} for m in mat_pattern.finditer(code)]
    return {"matrices": matrices, "code": code}


def _parse_operators() -> list[dict]:
    """Parse quant_core/factor/ops/operators/*.md → list of operator dicts."""
    if not OPERATORS_DIR.exists():
        return []
    ops = []
    for md in sorted(OPERATORS_DIR.glob("*.md")):
        if md.name == "catalog.yaml":
            continue
        text = md.read_text(encoding="utf-8")
        name = md.stem
        title_match = re.search(r"^# .+ — (.+)", text)
        desc = title_match.group(1).strip() if title_match else ""
        formula_match = re.search(r"\$\$(.+?)\$\$", text, re.DOTALL)
        formula = formula_match.group(1).strip() if formula_match else ""
        category = "截面" if "截面" in desc or name.startswith("CS") else \
                   "时序" if "时序" in desc or name.endswith("_TS") else \
                   "滚动" if "MA" in name or "EMA" in name or "SUM" in name or "STD" in name else "基础"
        ops.append({"name": name, "description": desc, "formula": formula, "category": category})
    return ops


@router.get("/")
async def index():
    return {"router": "factor", "status": "active"}


@router.get("/catalog")
async def catalog():
    """返回 factor/standard/catalog.yaml 的完整因子列表."""
    factors = _parse_catalog()
    return {"factors": factors, "total": len(factors)}


@router.get("/detail/{factor_code}")
async def detail(factor_code: str):
    """返回单个因子的详情: 代码 + matrix 依赖."""
    factors = _parse_catalog()
    match = next((f for f in factors if f.get("factor_code", "").upper() == factor_code.upper()), None)
    if not match:
        return {"error": "not found", "factor_code": factor_code}
    deps = _parse_factor_deps(match.get("standard_path", ""))
    return {**match, **deps}


@router.get("/topology")
async def topology():
    """返回全局拓扑: 每个因子的 matrix 依赖, 用于前端构建拓扑网."""
    factors = _parse_catalog()
    nodes = []
    for f in factors:
        deps = _parse_factor_deps(f.get("standard_path", ""))
        nodes.append({
            "factor_code": f.get("factor_code", ""),
            "name": f.get("name", ""),
            "style": f.get("style", ""),
            "category": f.get("category", ""),
            "matrices": [m["matrix"] for m in deps.get("matrices", [])],
        })
    return {"factors": nodes}


@router.get("/test-config")
async def test_config():
    """返回因子测试框架配置 (框架ID等)."""
    import json
    config_path = PROJECT_ROOT / ".web_cache" / "factor_test_config.json"
    if config_path.exists():
        return json.loads(config_path.read_text(encoding="utf-8"))
    return {"error": "config not found"}


@router.get("/operators")
async def operators():
    """返回算子列表 (从 operators/*.md 解析)."""
    ops = _parse_operators()
    return {"operators": ops, "total": len(ops)}
