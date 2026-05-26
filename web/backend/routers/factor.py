"""factor router — 因子页 API

读取真实平台数据: catalog.yaml + factor.py + operators/*.md + matrix/*.parquet + research/
"""
from __future__ import annotations

import ast
import json
import math
import re
import signal
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

# Factor 元数据同步: 主动注册 + 4 处被动注册的统一闭环, 由 quant_core 提供
from quant_core.factor import (
    META_KEYS,
    check_factor_code_available,
    detect_relocation,
    extract_meta,
    sync_meta,
)

router = APIRouter(tags=["factor"])


class SaveCodePayload(BaseModel):
    code: str

PROJECT_ROOT = Path(__file__).resolve().parents[3]
STANDARD_DIR = PROJECT_ROOT / "factor" / "standard"
CATALOG_PATH = STANDARD_DIR / "catalog.yaml"
RESEARCH_DIR = PROJECT_ROOT / "factor" / "research"
OPERATORS_DIR = PROJECT_ROOT / "quant_core" / "factor" / "ops" / "operators"
MATRIX_DIR = PROJECT_ROOT / ".data" / "matrix"
REGISTRY_PATH = PROJECT_ROOT / "data" / "pipeline" / "sources" / "factor_standard" / "registry.yaml"
CACHE_ROOT = PROJECT_ROOT / ".data" / "cache" / "factor"


def _parse_catalog() -> list[dict]:
    """Parse factor/standard/catalog.yaml → list of factor dicts."""
    if not CATALOG_PATH.exists():
        return []
    import yaml
    data = yaml.safe_load(CATALOG_PATH.read_text(encoding="utf-8"))
    return data.get("factors", []) if data else []


def _parse_pipeline_registry() -> list[dict]:
    """Parse factor_standard registry.yaml → list of pipeline factor entries."""
    if not REGISTRY_PATH.exists():
        return []
    import yaml
    data = yaml.safe_load(REGISTRY_PATH.read_text(encoding="utf-8"))
    return data.get("factors", []) if data else []


def _find_pipeline_entry(factor_code: str) -> dict | None:
    target = factor_code.upper()
    return next(
        (entry for entry in _parse_pipeline_registry()
         if str(entry.get("factor_code", "")).upper() == target),
        None,
    )


def _parse_factor_deps(factor_path: str) -> dict:
    """Parse a factor.py to extract matrix dependencies from Dependency() calls.

    Handles both patterns:
      - Dependency("field_name", ...)       — direct string literal
      - Dependency(VAR_NAME, ...)           — variable reference → resolve from assignments
    """
    fp = PROJECT_ROOT / factor_path / "factor.py"
    if not fp.exists():
        return {"matrices": [], "code": ""}
    code = fp.read_text(encoding="utf-8")

    # Step 1: build variable → string value map from top-level assignments
    var_map: dict[str, str] = {}
    for m in re.finditer(r'^([A-Za-z_]\w*)\s*=\s*"([^"]+)"', code, re.MULTILINE):
        var_map[m.group(1)] = m.group(2)
    # Also catch: _DEP_X = Dependency("field", ...) pattern
    for m in re.finditer(r'Dependency\(\s*"([^"]+)"', code):
        var_map[f"__dep_{m.group(1)}"] = m.group(1)

    # Step 2: extract all Dependency() first arguments
    seen: set[str] = set()
    matrices = []

    # Pattern A: Dependency("string_literal", ...)
    for m in re.finditer(r'Dependency\(\s*"([^"]+)"', code):
        field = m.group(1)
        if field not in seen:
            seen.add(field)
            matrices.append({"var": field.split("_")[-1], "matrix": field})

    # Pattern B: Dependency(VARIABLE, ...) — resolve variable
    for m in re.finditer(r'Dependency\(\s*([A-Za-z_]\w+)\s*[,)]', code):
        var_name = m.group(1)
        if var_name in var_map and var_map[var_name] not in seen:
            field = var_map[var_name]
            seen.add(field)
            matrices.append({"var": var_name, "matrix": field})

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
    """返回 factor/standard/catalog.yaml 的完整因子列表.

    catalog.yaml 自身没有 factor_name (中文) 字段; 这里附加从 MANIFEST.json
    读出来的 factor_name, 供前端列表显示用 (键值仍是 factor_code).
    若 MANIFEST 仍是 slug, 回退解析 factor.py 的 class factor_name.
    """
    import json as _json
    factors = _parse_catalog()
    enriched: list[dict] = []
    for f in factors:
        sp = f.get("standard_path", "")
        slug = str(f.get("name", ""))
        code = str(f.get("factor_code", ""))
        factor_name = ""
        if sp:
            mp = PROJECT_ROOT / sp / "MANIFEST.json"
            if mp.exists():
                try:
                    factor_name = _json.loads(mp.read_text(encoding="utf-8")).get("factor_name", "") or ""
                except _json.JSONDecodeError:
                    factor_name = ""
            if not factor_name or factor_name in {slug, code, code.lower()}:
                fp = PROJECT_ROOT / sp / "factor.py"
                if fp.exists():
                    try:
                        tree = ast.parse(fp.read_text(encoding="utf-8"))
                        for node in tree.body:
                            if isinstance(node, ast.ClassDef):
                                for stmt in node.body:
                                    if (
                                        isinstance(stmt, ast.Assign)
                                        and any(isinstance(t, ast.Name) and t.id == "factor_name" for t in stmt.targets)
                                        and isinstance(stmt.value, ast.Constant)
                                        and isinstance(stmt.value.value, str)
                                    ):
                                        factor_name = stmt.value.value
                                        raise StopIteration
                    except StopIteration:
                        pass
                    except Exception:  # noqa: BLE001
                        pass
        enriched.append({**f, "factor_name": factor_name})
    return {"factors": enriched, "total": len(enriched)}


@router.get("/detail/{factor_code}")
async def detail(factor_code: str):
    """返回单个因子的详情: 代码 + matrix 依赖."""
    factors = _parse_catalog()
    match = next((f for f in factors if f.get("factor_code", "").upper() == factor_code.upper()), None)
    if not match:
        return {"error": "not found", "factor_code": factor_code}
    deps = _parse_factor_deps(match.get("standard_path", ""))
    return {**match, **deps}


def _resolve_standard_factor_py(factor_code: str) -> Path:
    """Resolve and validate factor.py absolute path for a standard factor.

    Guards against path traversal: standard_path must resolve under STANDARD_DIR.
    """
    factors = _parse_catalog()
    match = next((f for f in factors if f.get("factor_code", "").upper() == factor_code.upper()), None)
    if not match:
        raise HTTPException(status_code=404, detail=f"factor not found: {factor_code}")
    sp = match.get("standard_path", "")
    if not sp:
        raise HTTPException(status_code=400, detail="factor has no standard_path")
    fp = (PROJECT_ROOT / sp / "factor.py").resolve()
    if not str(fp).startswith(str(STANDARD_DIR.resolve())):
        raise HTTPException(status_code=403, detail="path escapes standard dir")
    return fp


# ─────────────────────────────────────────────────────────────────────────
# Factor 元信息编辑 (form + 脚本 双入口, 共用 quant_core.factor.meta_sync)
# ─────────────────────────────────────────────────────────────────────────


class FactorMeta(BaseModel):
    factor_code: str
    factor_name: str
    category: str
    origin: str
    author: str
    description: str


class FactorMetaPayload(FactorMeta):
    """form 提交; confirm=True 表示用户已在弹窗确认 rename / 迁移."""
    confirm: bool = False


class SaveCodeConfirmPayload(SaveCodePayload):
    """脚本提交; confirm=True 同上."""
    confirm: bool = False


def _validate_meta(meta: dict[str, str]) -> None:
    for k in ("factor_code", "factor_name", "category"):
        if not meta.get(k, "").strip():
            raise HTTPException(status_code=400, detail=f"{k} 不能为空")


def _handle_value_error(e: ValueError) -> "HTTPException":
    """sync_meta 抛 ValueError = factor_code 唯一性冲突 / 重写语法错."""
    msg = str(e)
    if "已被占用" in msg or "conflicts" in msg:
        return HTTPException(status_code=409, detail=msg)
    return HTTPException(status_code=400, detail=msg)


@router.get("/detail/{factor_code}/meta", response_model=FactorMeta)
async def get_factor_meta(factor_code: str):
    """读取 standard factor.py 的 class Factor 6 字段 (form 编辑面板的初始值)."""
    fp = _resolve_standard_factor_py(factor_code)
    if not fp.exists():
        raise HTTPException(status_code=404, detail="factor.py not found")
    return FactorMeta(**extract_meta(fp))


@router.post("/detail/{factor_code}/meta")
async def save_factor_meta(factor_code: str, payload: FactorMetaPayload):
    """Form 同步入口 — 5 处注册自动同步; 触发 rename / category move 时需 confirm=true.

    流程:
      1. 字段必填校验
      2. quant_core.sync_meta(allow_relocate=payload.confirm):
         - 涉及目录搬迁但 confirm=false → 返回 {ok:false, needs_confirmation, plan} (不落盘)
         - 否则: 唯一性预检 + factor.py 重写 + MANIFEST/catalog/registry/cache 同步 + 必要时 git mv
      3. 返回详细 sync 报告
    """
    meta = payload.model_dump(exclude={"confirm"})
    _validate_meta(meta)
    try:
        report = sync_meta(
            factor_code,
            meta,
            rewrite_factor_py=True,
            allow_relocate=payload.confirm,
        )
    except ValueError as e:
        raise _handle_value_error(e) from e
    except (KeyError, FileNotFoundError, FileExistsError) as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    # sync_meta 返回的 ok=False 表示 needs_confirmation, 透传给前端
    return {"meta": meta, **report}


@router.post("/detail/{factor_code}/save")
async def save_detail(factor_code: str, payload: SaveCodeConfirmPayload):
    """脚本同步入口 — 保存 factor.py, 反向同步 4 处被动注册.

    流程:
      1. AST 语法校验
      2. 从新代码抽 meta + 必填校验
      3. dry-run: 触发 rename / category move 但 confirm=false → 返回 needs_confirmation, 不写盘
      4. 否则:
         a. quant_core.sync_meta(rewrite_factor_py=False, allow_relocate=confirm)
            — 含唯一性预检 + MANIFEST/catalog/registry/cache 更新 + 必要时 git mv 目录
         b. 把 payload.code 写入新路径 (relocation 后的 factor.py)
    """
    # 1. 语法校验
    try:
        ast.parse(payload.code)
    except SyntaxError as e:
        raise HTTPException(status_code=400, detail=f"factor.py 语法错误: {e}")

    # 2. 抽 meta
    src_meta = extract_meta_from_source(payload.code)
    _validate_meta(src_meta)

    # 3+4. sync (含 dry-run 协议) — rewrite_factor_py=False, 由 caller 之后写 payload.code
    try:
        report = sync_meta(
            factor_code,
            src_meta,
            rewrite_factor_py=False,
            allow_relocate=payload.confirm,
        )
    except ValueError as e:
        raise _handle_value_error(e) from e
    except (KeyError, FileNotFoundError, FileExistsError) as e:
        raise HTTPException(status_code=400, detail=str(e)) from e

    if not report.get("ok", True):
        # 需 confirm, 不写代码
        return {"meta": src_meta, **report}

    # 5. 把 payload.code 写到当前 factor.py 路径 (relocation 之后 catalog 已更新)
    final_fp = _resolve_standard_factor_py(src_meta["factor_code"])
    final_fp.write_text(payload.code, encoding="utf-8")
    return {
        "ok": True,
        "factor_code": src_meta["factor_code"],
        "path": str(final_fp.relative_to(PROJECT_ROOT)),
        "bytes": len(payload.code.encode("utf-8")),
        "mtime": datetime.fromtimestamp(final_fp.stat().st_mtime).isoformat(timespec="seconds"),
        "meta": src_meta,
        "sync": report,
    }


def extract_meta_from_source(src: str) -> dict[str, str]:
    """轻量包装: 从纯文本 src 抽 meta (quant_core.extract_meta 接 Path, 这里接 str)."""
    import tempfile, os
    fd, tmp = tempfile.mkstemp(suffix=".py", text=True)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(src)
        return extract_meta(tmp)
    finally:
        try: os.unlink(tmp)
        except OSError: pass


@router.get("/check-code")
async def check_code(new_code: str, current: str = ""):
    """factor_code 唯一性预检.

    Args:
      new_code: 候选 factor_code
      current: 当前正在编辑的 factor_code (排除自身)
    """
    if not new_code.strip():
        raise HTTPException(status_code=400, detail="new_code 不能为空")
    exclude = None
    if current:
        try:
            exclude = _resolve_standard_factor_py(current)
        except HTTPException:
            exclude = None
    return check_factor_code_available(new_code, exclude_path=exclude)


@router.post("/detail/{factor_code}/preview-relocation")
async def preview_relocation(factor_code: str, payload: FactorMeta):
    """前端在编辑时预览是否触发目录搬迁 (不写盘)."""
    meta = payload.model_dump()
    _validate_meta(meta)
    try:
        plan = detect_relocation(factor_code, meta)
    except KeyError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    if plan is None:
        return {"needs_relocation": False}
    return {"needs_relocation": True, "plan": plan.to_dict()}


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
    config_path = PROJECT_ROOT / ".data" / "web_cache" / "factor_test_config.json"
    if config_path.exists():
        return json.loads(config_path.read_text(encoding="utf-8"))
    return {"error": "config not found"}


def _mtime_str(p: Path) -> str:
    try:
        return datetime.fromtimestamp(p.stat().st_mtime).strftime("%Y-%m-%d")
    except OSError:
        return ""


def _parse_factor_spec_header(spec_path: Path) -> dict:
    info: dict = {
        "title": "", "factor_code": "", "factor_name": "",
        "category": "", "style": "", "frequency": "", "source": "",
    }
    if not spec_path.exists():
        return info
    text = spec_path.read_text(encoding="utf-8")

    for key, pattern in [
        ("title", r"^#\s+(.+?)(?:\n|$)"),
        ("factor_code", r"\*\*factor_code\*\*:\s*`([^`]+)`"),
        ("factor_name", r"\*\*factor_name\*\*:\s*`([^`]+)`"),
        ("category", r"\*\*category\*\*:\s*`([^`]+)`"),
        ("frequency", r"\*\*frequency\*\*:\s*`([^`]+)`"),
        ("source", r"\*\*来源报告\*\*:\s*`([^`]+)`"),
    ]:
        m = re.search(pattern, text, re.MULTILINE)
        if m:
            info[key] = m.group(1).strip()

    if not info["style"]:
        info["style"] = info["category"]

    return info


def _scan_research_factors() -> list[dict]:
    items = []
    if not RESEARCH_DIR.exists():
        return items

    for user_dir in sorted(RESEARCH_DIR.iterdir()):
        if not user_dir.is_dir() or user_dir.name.startswith("."):
            continue
        user = user_dir.name
        for factor_dir in sorted(user_dir.iterdir()):
            if not factor_dir.is_dir() or factor_dir.name.startswith("."):
                continue
            name = factor_dir.name
            spec_path = factor_dir / "SPEC.md"
            align_path = factor_dir / "ALIGN_REPORT.md"
            factor_py = factor_dir / "exploration" / "factor.py"
            manifest_path = factor_dir / "manifest.json"

            spec_info = _parse_factor_spec_header(spec_path)
            pipeline_method: dict = {}
            if manifest_path.exists():
                try:
                    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                    pipeline_method = manifest.get("pipeline_method") or {}
                except Exception:  # noqa: BLE001
                    pipeline_method = {}

            rounds_dir = factor_dir / "rounds"
            round_count = 0
            latest_round = 0
            if rounds_dir.exists():
                round_dirs = [
                    rd for rd in rounds_dir.iterdir()
                    if rd.is_dir() and rd.name.startswith("r") and rd.name[1:].isdigit()
                ]
                round_count = len(round_dirs)
                latest_round = max((int(rd.name[1:]) for rd in round_dirs), default=0)

            # has_standard: 扫 factor/standard 看是否有同名因子目录 (任何 category 下)
            has_standard = False
            standard_dir = PROJECT_ROOT / "factor" / "standard"
            if standard_dir.exists():
                for cat_dir in standard_dir.iterdir():
                    if cat_dir.is_dir() and (cat_dir / name).is_dir():
                        has_standard = True
                        break

            # align_kind: 对齐报告基于 rounds (r{N}) 还是 spec-only
            align_kind = ""
            if align_path.exists():
                if round_count > 0:
                    align_kind = f"r{latest_round}"
                else:
                    align_kind = "spec-only"

            # phase 顺序: spec → construct → backtest → align → standard (取最末段)
            phase = "spec"
            if factor_py.exists():
                phase = "construct"
            if round_count > 0:
                phase = "backtest"
            if align_path.exists():
                phase = "align"
            if has_standard:
                phase = "standard"

            rel_path = str(factor_dir.relative_to(PROJECT_ROOT))
            merged = {**spec_info}
            merged.update({
                "name": name,
                "research_key": rel_path.replace("/", "::"),
                "user": user,
                "path": rel_path,
                "pipeline_method": pipeline_method,
                "plugin": pipeline_method.get("plugin", ""),
                "method": pipeline_method.get("method", ""),
                "has_spec": spec_path.exists(),
                "has_align": align_path.exists(),
                "has_code": factor_py.exists(),
                "has_standard": has_standard,
                "phase": phase,
                "round_count": round_count,
                "latest_round": latest_round,
                "align_kind": align_kind,
                "mtime": _mtime_str(factor_dir),
            })
            items.append(merged)

    return items


def _find_research_factor(factor_key: str) -> dict | None:
    """按稳定 research_key / path / legacy name 定位 research 因子."""
    normalized_path = factor_key.replace("::", "/")
    items = _scan_research_factors()
    return next(
        (
            f for f in items
            if f.get("research_key") == factor_key
            or f.get("path") == normalized_path
            or f.get("path") == factor_key
            or f.get("name") == factor_key
        ),
        None,
    )


@router.get("/research")
async def research():
    """Scan factor/research/ for all research factors."""
    items = _scan_research_factors()
    return {"items": items, "total": len(items)}


@router.get("/research-detail/{factor_name}")
async def research_detail(factor_name: str):
    """Return research factor detail: SPEC + code + align."""
    match = _find_research_factor(factor_name)
    if not match:
        return {"error": "not found", "factor_name": factor_name}

    factor_path = PROJECT_ROOT / match["path"]
    spec = ""
    code = ""
    align = ""
    spec_path = factor_path / "SPEC.md"
    if spec_path.exists():
        spec = spec_path.read_text(encoding="utf-8")
    code_path = factor_path / "exploration" / "factor.py"
    if code_path.exists():
        code = code_path.read_text(encoding="utf-8")
    align_path = factor_path / "ALIGN_REPORT.md"
    if align_path.exists():
        align = align_path.read_text(encoding="utf-8")

    return {**match, "spec": spec, "code": code, "align": align}


def _resolve_research_factor_py(factor_name: str) -> Path:
    """Resolve and validate exploration/factor.py for a research factor (traversal guard)."""
    match = _find_research_factor(factor_name)
    if not match:
        raise HTTPException(status_code=404, detail=f"research factor not found: {factor_name}")
    fp = (PROJECT_ROOT / match["path"] / "exploration" / "factor.py").resolve()
    if not str(fp).startswith(str(RESEARCH_DIR.resolve())):
        raise HTTPException(status_code=403, detail="path escapes research dir")
    return fp


@router.post("/research-detail/{factor_name}/save")
async def save_research_detail(factor_name: str, payload: SaveCodePayload):
    """保存 research 因子代码 — 覆写 factor/research/<user>/<name>/exploration/factor.py.

    若文件不存在则创建 (research 因子可能尚未 construct).
    """
    fp = _resolve_research_factor_py(factor_name)
    fp.parent.mkdir(parents=True, exist_ok=True)
    fp.write_text(payload.code, encoding="utf-8")
    return {
        "ok": True,
        "factor_name": factor_name,
        "path": str(fp.relative_to(PROJECT_ROOT)),
        "bytes": len(payload.code.encode("utf-8")),
        "mtime": datetime.fromtimestamp(fp.stat().st_mtime).isoformat(timespec="seconds"),
    }


@router.get("/research-rounds/{factor_name}")
async def research_rounds(factor_name: str):
    """List rounds for a research factor with directory tree."""
    match = _find_research_factor(factor_name)
    if not match:
        return {"error": "not found", "rounds": []}

    rounds_dir = PROJECT_ROOT / match["path"] / "rounds"
    if not rounds_dir.exists():
        return {"rounds": [], "total": 0}

    rounds = []
    for rd in sorted(rounds_dir.iterdir(), key=lambda p: p.name):
        if not rd.is_dir() or not rd.name.startswith("r"):
            continue
        tree = _build_dir_tree(rd, rd)
        rounds.append({
            "round": rd.name,
            "files": tree,
        })

    return {"rounds": rounds, "total": len(rounds)}


@router.get("/research-file/{factor_name}")
async def research_file(factor_name: str, path: str = ""):
    """Read a file from a research factor's rounds directory."""
    match = _find_research_factor(factor_name)
    if not match or not path:
        return {"error": "not found"}

    file_path = PROJECT_ROOT / match["path"] / path

    if not file_path.exists() or not file_path.is_file():
        return {"error": "file not found", "path": path}

    resolved = file_path.resolve()
    base = (PROJECT_ROOT / match["path"]).resolve()
    if not str(resolved).startswith(str(base)):
        return {"error": "access denied"}

    return _read_file_preview(file_path, path)


_TREE_ALLOWED_SUFFIXES = {".md", ".py", ".csv", ".png", ".json", ".yaml", ".yml", ".txt"}


def _build_dir_tree(root: Path, current: Path) -> list[dict]:
    items = []
    for entry in sorted(current.iterdir(), key=lambda p: (not p.is_dir(), p.name)):
        if entry.name.startswith(".") or entry.name == "__pycache__":
            continue
        rel = str(entry.relative_to(root))
        if entry.is_dir():
            children = _build_dir_tree(root, entry)
            if children:
                items.append({"name": entry.name, "type": "dir", "path": rel, "children": children})
        else:
            if entry.suffix.lower() not in _TREE_ALLOWED_SUFFIXES:
                continue
            size_kb = round(entry.stat().st_size / 1024, 1)
            items.append({"name": entry.name, "type": "file", "path": rel, "size_kb": size_kb})
    return items


def _read_file_preview(file_path: Path, rel_path: str) -> dict:
    suffix = file_path.suffix.lower()
    size_kb = round(file_path.stat().st_size / 1024, 1)
    base = {"name": file_path.name, "path": rel_path, "size_kb": size_kb, "suffix": suffix}

    if suffix in (".md", ".txt", ".yaml", ".yml"):
        content = file_path.read_text(encoding="utf-8", errors="replace")
        return {**base, "content_type": "text", "content": content}

    if suffix == ".json":
        content = file_path.read_text(encoding="utf-8", errors="replace")
        return {**base, "content_type": "json", "content": content}

    if suffix == ".csv":
        lines = file_path.read_text(encoding="utf-8", errors="replace").splitlines()
        preview = "\n".join(lines[:50])
        return {**base, "content_type": "csv", "content": preview, "total_lines": len(lines)}

    if suffix == ".parquet":
        try:
            import pyarrow.parquet as pq
            meta = pq.read_metadata(file_path)
            return {
                **base, "content_type": "parquet",
                "rows": meta.num_rows, "cols": meta.num_columns,
                "content": f"Parquet: {meta.num_rows} rows × {meta.num_columns} cols\nSize: {size_kb} KB",
            }
        except Exception as e:
            return {**base, "content_type": "parquet", "content": f"无法读取: {e}"}

    if suffix in (".py",):
        content = file_path.read_text(encoding="utf-8", errors="replace")
        return {**base, "content_type": "code", "content": content}

    if suffix in (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg"):
        return {**base, "content_type": "image", "content": ""}

    return {**base, "content_type": "binary", "content": f"二进制文件 ({size_kb} KB)"}


def _resolve_research_file(factor_name: str, path: str) -> Path:
    """Resolve a file under a research factor's directory with traversal guard."""
    match = _find_research_factor(factor_name)
    if not match or not path:
        raise HTTPException(status_code=404, detail="not found")
    base = (PROJECT_ROOT / match["path"]).resolve()
    fp = (PROJECT_ROOT / match["path"] / path).resolve()
    if not str(fp).startswith(str(base)):
        raise HTTPException(status_code=403, detail="access denied")
    if not fp.exists() or not fp.is_file():
        raise HTTPException(status_code=404, detail="file not found")
    return fp


@router.get("/research-image/{factor_name}")
async def research_image(factor_name: str, path: str = ""):
    """Return a raw image bytes from a research factor's directory (PNG/JPG/SVG/...)."""
    fp = _resolve_research_file(factor_name, path)
    suffix = fp.suffix.lower()
    media_type = {
        ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
        ".gif": "image/gif", ".webp": "image/webp", ".svg": "image/svg+xml",
    }.get(suffix, "application/octet-stream")
    return FileResponse(fp, media_type=media_type)


def _standard_manifest_for(factor_code: str) -> tuple[dict, Path]:
    factors = _parse_catalog()
    target_code = factor_code.upper()
    target_name = factor_code.lower()
    match = next(
        (
            f for f in factors
            if str(f.get("factor_code", "")).upper() == target_code
            or str(f.get("name", "")).lower() == target_name
        ),
        None,
    )
    if not match:
        raise HTTPException(status_code=404, detail=f"standard factor not found: {factor_code}")
    sp = match.get("standard_path", "")
    manifest_path = PROJECT_ROOT / sp / "MANIFEST.json"
    manifest: dict = {}
    if manifest_path.exists():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            manifest = {}
    return {**match, **manifest}, manifest_path


def _finite(v):
    try:
        x = float(v)
    except Exception:  # noqa: BLE001
        return None
    if not math.isfinite(x):
        return None
    return x


def _read_frame(path: Path):
    if not path.exists():
        return None
    import pandas as pd

    df = pd.read_parquet(path)
    if not isinstance(df.index, pd.DatetimeIndex):
        df = df.copy()
        df.index = pd.to_datetime(df.index)
    df = df.sort_index()
    return df


def _slice_frame(df, start: str | None, end: str | None):
    if df is None:
        return None
    if start:
        df = df[df.index >= start]
    if end:
        df = df[df.index <= end]
    return df


def _series_from_frame(df, columns: list[str | int], names: dict[str | int, str] | None = None) -> list[dict]:
    if df is None or df.empty:
        return []
    out = []
    for col in columns:
        if col not in df.columns:
            continue
        data = []
        for dt, val in df[col].items():
            y = _finite(val)
            if y is not None:
                data.append([int(dt.timestamp() * 1000), y])
        out.append({"name": (names or {}).get(col, str(col)), "data": data})
    return out


def _standard_cache_dir_for(factor_code: str) -> tuple[Path, dict]:
    meta, _manifest_path = _standard_manifest_for(factor_code)
    name = str(meta.get("name") or factor_code.lower())
    category = str(meta.get("category") or meta.get("style") or "other")
    cache_dir = CACHE_ROOT / category / name
    if not (cache_dir / "score.parquet").exists():
        candidates = [
            p for p in CACHE_ROOT.glob(f"*/{name}")
            if (p / "score.parquet").exists()
        ]
        if candidates:
            cache_dir = candidates[0]
        else:
            raise HTTPException(
                status_code=404,
                detail=f"{factor_code} 缺少标准缓存 score.parquet: {cache_dir.relative_to(PROJECT_ROOT)}",
            )
    return cache_dir, meta


def _price_fields_for_standard(meta: dict) -> tuple[str, str | None]:
    fields = [
        str(item.get("field", ""))
        for item in meta.get("matrix_inputs", [])
        if isinstance(item, dict)
    ]
    close = next((f for f in fields if f.endswith("_close")), "")
    adj = next((f for f in fields if f.endswith("_adj_factor")), None)
    if not close:
        close = "ricequant_cn_eq_stock_quote_1d_close"
    if adj is None and "ricequant_cn_eq_stock_quote_1d_adj_factor" in fields:
        adj = "ricequant_cn_eq_stock_quote_1d_adj_factor"
    return close, adj


def _load_adjusted_close(meta: dict, score_index, horizon: int):
    import pandas as pd
    from quant_core.data.adapter import MatrixAdapter

    close_field, adj_field = _price_fields_for_standard(meta)
    start = (score_index.min() - timedelta(days=10)).date().isoformat()
    end = (score_index.max() + timedelta(days=max(45, int(horizon) * 4 + 20))).date().isoformat()
    adapter = MatrixAdapter(matrix_root=PROJECT_ROOT / ".data" / "matrix")
    close = adapter.get_matrix(close_field, start=start, end=end, warn_stale=False)
    if not isinstance(close.index, pd.DatetimeIndex):
        close.index = pd.to_datetime(close.index)
    close = close.sort_index()
    if adj_field:
        adj = adapter.get_matrix(adj_field, start=start, end=end, warn_stale=False)
        adj = adj.reindex(index=close.index, columns=close.columns)
        return close.astype("float64") * adj.astype("float64")
    return close.astype("float64")


def _group_labels(row, groups: int):
    import pandas as pd

    valid = row.dropna()
    if len(valid) < groups:
        return pd.Series(dtype="float64")
    ranks = valid.rank(method="first")
    return pd.qcut(ranks, q=groups, labels=False).astype(int)


def _build_daily_backtest(score, adj_close, horizon: int, groups: int):
    import pandas as pd

    common_cols = sorted(set(score.columns) & set(adj_close.columns))
    if not common_cols:
        raise HTTPException(status_code=400, detail="score 与行情 matrix 没有交集股票列")
    score = score.loc[:, common_cols].sort_index()
    adj_close = adj_close.loc[:, common_cols].sort_index()
    daily_returns = adj_close.pct_change(fill_method=None)
    trade_dates = pd.DatetimeIndex(adj_close.index)
    score_dates = pd.DatetimeIndex(score.index)
    score_dates = score_dates[(score_dates >= trade_dates.min()) & (score_dates <= trade_dates.max())]

    long_parts: list[pd.Series] = []
    bench_parts: list[pd.Series] = []
    bottom_parts: list[pd.Series] = []
    group_parts: list[pd.DataFrame] = []
    warnings: list[str] = []

    for i, factor_date in enumerate(score_dates):
        row = score.loc[factor_date] if factor_date in score.index else None
        if row is None:
            continue
        labels = _group_labels(row, groups)
        if labels.empty:
            continue
        entry_pos = int(trade_dates.searchsorted(factor_date, side="right"))
        if entry_pos + 1 >= len(trade_dates):
            continue
        next_entry_pos = len(trade_dates) - 1
        if i + 1 < len(score_dates):
            next_entry_pos = int(trade_dates.searchsorted(score_dates[i + 1], side="right"))
        exit_pos = min(entry_pos + int(horizon), next_entry_pos)
        if exit_pos <= entry_pos:
            continue
        period_index = trade_dates[entry_pos + 1: exit_pos + 1]
        if len(period_index) == 0:
            continue

        period_ret = daily_returns.loc[period_index, labels.index]
        top_id = int(labels.max())
        bottom_id = int(labels.min())
        top_cols = labels.index[labels == top_id].tolist()
        bottom_cols = labels.index[labels == bottom_id].tolist()
        long_parts.append(period_ret[top_cols].mean(axis=1))
        bench_parts.append(period_ret.mean(axis=1))
        bottom_parts.append(period_ret[bottom_cols].mean(axis=1))

        gdf = pd.DataFrame(index=period_index)
        for g in range(groups):
            cols = labels.index[labels == g].tolist()
            gdf[g] = period_ret[cols].mean(axis=1) if cols else pd.NA
        group_parts.append(gdf)

    if not long_parts:
        raise HTTPException(status_code=400, detail="无法从标准 score 构造日频组合收益")

    def _merge_series(parts: list[pd.Series]) -> pd.Series:
        merged = pd.concat(parts).sort_index()
        merged = merged[~merged.index.duplicated(keep="last")]
        daily_index = trade_dates[(trade_dates >= merged.index.min()) & (trade_dates <= merged.index.max())]
        return merged.reindex(daily_index).fillna(0.0)

    long_ret = _merge_series(long_parts)
    bench_ret = _merge_series(bench_parts)
    bottom_ret = _merge_series(bottom_parts)
    group_ret = pd.concat(group_parts).sort_index()
    group_ret = group_ret[~group_ret.index.duplicated(keep="last")]
    group_ret = group_ret.reindex(long_ret.index).fillna(0.0)

    returns = pd.DataFrame({
        "long": long_ret,
        "benchmark": bench_ret.reindex(long_ret.index).fillna(0.0),
        "excess": (long_ret - bench_ret.reindex(long_ret.index)).fillna(0.0),
        "long_short": (long_ret - bottom_ret.reindex(long_ret.index)).fillna(0.0),
    })
    group_ret = group_ret.reindex(index=returns.index)

    price_on_score = adj_close.reindex(score.index)
    denom = price_on_score.notna().sum(axis=1).replace(0, pd.NA)
    coverage = (score.notna().sum(axis=1) / denom).astype("float64").to_frame("coverage")

    return returns, group_ret, coverage, warnings


def _group_display_name(col) -> str:
    try:
        return f"G{int(col) + 1}"
    except Exception:  # noqa: BLE001
        return str(col)


def _daily_ic_series(score, adj_close, horizon: int):
    import pandas as pd
    from quant_core.factor.forward_returns import compute_forward_returns

    common_cols = sorted(set(score.columns) & set(adj_close.columns))
    score = score.loc[:, common_cols].sort_index()
    adj_close = adj_close.loc[:, common_cols].sort_index()
    fwd = compute_forward_returns(adj_close, [horizon], entry_lag=1)[horizon]
    score_daily = score.reindex(adj_close.index).ffill()
    start = score.index.min()
    end = score.index.max()
    dates = adj_close.index[(adj_close.index >= start) & (adj_close.index <= end)]
    values: list[float | None] = []
    for dt in dates:
        s = score_daily.loc[dt]
        r = fwd.loc[dt]
        valid = s.notna() & r.notna()
        if valid.sum() < 10:
            values.append(None)
        else:
            values.append(float(s[valid].corr(r[valid], method="spearman")))
    return pd.DataFrame({f"ic_{horizon}d": values}, index=dates)


def _nav_frame_from_returns(returns):
    import pandas as pd

    nav = pd.DataFrame(index=returns.index)
    nav["long_nav"] = (1.0 + returns["long"].fillna(0.0)).cumprod()
    nav["benchmark_nav"] = (1.0 + returns["benchmark"].fillna(0.0)).cumprod()
    nav["excess_nav"] = (1.0 + returns["excess"].fillna(0.0)).cumprod()
    nav["long_short_nav"] = (1.0 + returns["long_short"].fillna(0.0)).cumprod()
    nav["long_drawdown"] = nav["long_nav"] / nav["long_nav"].cummax() - 1.0
    nav["excess_drawdown"] = nav["excess_nav"] / nav["excess_nav"].cummax() - 1.0
    return nav


@router.get("/detail/{factor_code}/backtest-report")
async def factor_backtest_report(
    factor_code: str,
    horizon: int = 10,
    groups: int = 20,
    start: str | None = None,
    end: str | None = None,
):
    """Return standard factor report data from .data/cache + daily matrix.

    这是标准化因子测试页接口: 事实源只允许 standard cache 与 matrix。
    research rounds 下的图表只作为布局参考, 不作为页面数据源。
    """
    if horizon not in {5, 10, 20, 60}:
        raise HTTPException(status_code=400, detail="horizon 仅支持 5/10/20/60")
    if groups not in {10, 20}:
        raise HTTPException(status_code=400, detail="groups 仅支持 10/20")

    cache_dir, meta = _standard_cache_dir_for(factor_code)
    score = _read_frame(cache_dir / "score.parquet")
    if score is None or score.empty:
        raise HTTPException(status_code=404, detail=f"{factor_code} 标准缓存 score.parquet 为空")

    warnings: list[str] = []
    adj_close = _load_adjusted_close(meta, score.index, horizon)
    returns, group_returns, coverage_df, build_warnings = _build_daily_backtest(score, adj_close, horizon, groups)
    warnings.extend(build_warnings)
    ic_df = _daily_ic_series(score, adj_close, horizon)

    returns = _slice_frame(returns, start, end)
    group_returns = _slice_frame(group_returns, start, end)
    ic_df = _slice_frame(ic_df, start, end)
    coverage_df = _slice_frame(coverage_df, start, end)
    if returns is None or returns.empty:
        raise HTTPException(status_code=404, detail="所选区间无日频回测序列")
    if group_returns is None:
        group_returns = returns.iloc[:, :0]

    long_df = _nav_frame_from_returns(returns)
    group_navs = (1.0 + group_returns.fillna(0.0)).cumprod()

    long_series = []
    long_series = _series_from_frame(
        long_df,
        ["long_nav", "benchmark_nav", "excess_nav"],
        {
            "long_nav": "多头净值",
            "benchmark_nav": "基准净值",
            "excess_nav": "相对基准净值",
        },
    )
    for col, name in [("long_drawdown", "多头回撤"), ("excess_drawdown", "相对基准回撤")]:
        s = _series_from_frame(long_df, [col], {col: name})
        for item in s:
            item["yAxis"] = 1
            item["type"] = "area"
        long_series.extend(s)

    group_cols = list(group_navs.columns) if group_navs is not None else []
    group_series = _series_from_frame(group_navs, group_cols, {c: _group_display_name(c) for c in group_cols})
    group_bar = []
    if group_returns is not None and not group_returns.empty:
        for col in group_returns.columns:
            group_bar.append({
                "name": _group_display_name(col),
                "value": _finite(group_navs[col].iloc[-1] - 1.0) if col in group_navs.columns and not group_navs.empty else None,
            })

    ic_series = []
    if ic_df is not None and not ic_df.empty:
        ic_col = ic_df.columns[0]
        ic_series = _series_from_frame(ic_df, [ic_col], {ic_col: f"IC({horizon}d)"})
        csum = ic_df[ic_col].fillna(0).cumsum().to_frame("cum_ic")
        csum.index = ic_df.index
        cum = _series_from_frame(csum, ["cum_ic"], {"cum_ic": "累计IC"})
        for item in cum:
            item["yAxis"] = 1
        ic_series.extend(cum)

    coverage_series = []
    if coverage_df is not None:
        coverage_series = _series_from_frame(coverage_df, list(coverage_df.columns), {"coverage": "覆盖率"})

    date_min = None
    date_max = None
    for df in (long_df, group_navs, ic_df, coverage_df):
        if df is not None and not df.empty:
            d0 = df.index.min().date().isoformat()
            d1 = df.index.max().date().isoformat()
            date_min = d0 if date_min is None else min(date_min, d0)
            date_max = d1 if date_max is None else max(date_max, d1)

    return {
        "factor_code": str(meta.get("factor_code") or factor_code).upper(),
        "factor_name": meta.get("factor_name") or meta.get("name") or factor_code,
        "round": "standard_cache",
        "result_path": str(cache_dir.relative_to(PROJECT_ROOT)),
        "horizon": horizon,
        "groups": groups,
        "available_horizons": [5, 10, 20, 60],
        "available_groups": [10, 20],
        "date_range": {"start": date_min, "end": date_max},
        "warnings": warnings,
        "charts": {
            "long_excess_drawdown": {"series": long_series},
            "group_nav": {"series": group_series},
            "group_bar": {"data": group_bar},
            "ic": {"series": ic_series},
            "coverage": {"series": coverage_series},
        },
    }


@router.get("/operators")
async def operators():
    """返回算子列表 (从 operators/*.md 解析)."""
    ops = _parse_operators()
    return {"operators": ops, "total": len(ops)}


# ─────────────────────────────────────────────────────────────────────────────
# Research factor.py AST 解析 — 多 BaseFactor 子类 + 每类 matrix 依赖
# 用于因子研究页 "数据拓扑" tab: 每个 class 注入为一个虚拟 cache 节点
# ─────────────────────────────────────────────────────────────────────────────


def _eval_deps(node: ast.AST, top: dict[str, ast.AST], visiting: frozenset[str] = frozenset()) -> list[str]:
    """求值 expr → matrix 名字符串列表.

    支持: Constant(str) / Tuple / List / BinOp(+) 元组拼接 / Name 顶层引用 /
    Call(Dependency(arg0, ...)) — arg0 为字符串字面量或顶层 Name. 其他形式返回 [].
    visiting 防止循环引用. 静态求值, 无副作用 (不 import 模块).
    """
    if node is None:
        return []
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return [node.value]
    if isinstance(node, (ast.Tuple, ast.List)):
        out: list[str] = []
        for el in node.elts:
            out.extend(_eval_deps(el, top, visiting))
        return out
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return _eval_deps(node.left, top, visiting) + _eval_deps(node.right, top, visiting)
    if isinstance(node, ast.Name):
        if node.id in visiting:
            return []
        if node.id in top:
            return _eval_deps(top[node.id], top, visiting | {node.id})
        return []
    if isinstance(node, ast.Call):
        fn = node.func
        is_dep = (isinstance(fn, ast.Name) and fn.id == "Dependency") or \
                 (isinstance(fn, ast.Attribute) and fn.attr == "Dependency")
        if is_dep and node.args:
            return _eval_deps(node.args[0], top, visiting)
        return []
    return []


def _is_basefactor_subclass(cls: ast.ClassDef) -> bool:
    for b in cls.bases:
        if isinstance(b, ast.Name) and b.id == "BaseFactor":
            return True
        if isinstance(b, ast.Attribute) and b.attr == "BaseFactor":
            return True
    return False


def _str_attr(value: ast.AST | None, default: str = "") -> str:
    if isinstance(value, ast.Constant) and isinstance(value.value, str):
        return value.value
    return default


def _parse_research_factor_classes(factor_py: Path) -> list[dict]:
    """AST 解析 research factor.py → 所有 BaseFactor 子类列表 + 每类的 matrix 依赖."""
    if not factor_py.exists():
        return []
    try:
        tree = ast.parse(factor_py.read_text(encoding="utf-8"))
    except SyntaxError:
        return []

    # 顶层 Name → 表达式 (用于 _GROWTH_DEPS / F_CLOSE 等引用解析)
    top: dict[str, ast.AST] = {}
    for stmt in tree.body:
        if isinstance(stmt, ast.Assign):
            for target in stmt.targets:
                if isinstance(target, ast.Name):
                    top[target.id] = stmt.value

    factors: list[dict] = []
    for cls in tree.body:
        if not isinstance(cls, ast.ClassDef) or not _is_basefactor_subclass(cls):
            continue
        # 收集类体顶层赋值 (含分号连写: a = 1; b = 2 也展开为两条 Assign)
        attrs: dict[str, ast.AST] = {}
        for s in cls.body:
            if isinstance(s, ast.Assign):
                for t in s.targets:
                    if isinstance(t, ast.Name):
                        attrs[t.id] = s.value

        deps = _eval_deps(attrs.get("dependencies"), top)
        seen: set[str] = set()
        deps_unique: list[str] = []
        for d in deps:
            if d not in seen:
                seen.add(d)
                deps_unique.append(d)

        factors.append({
            "class_name": cls.name,
            "factor_code": _str_attr(attrs.get("factor_code"), cls.name),
            "factor_name": _str_attr(attrs.get("factor_name"), cls.name),
            "category": _str_attr(attrs.get("category"), "other"),
            "frequency": _str_attr(attrs.get("frequency")),
            "description": _str_attr(attrs.get("description")),
            "deps": deps_unique,
        })

    return factors


@router.get("/research-factors/{factor_name}")
async def research_factors(factor_name: str):
    """解析 research 因子目录 exploration/factor.py 的所有 BaseFactor 子类 + 每类的 matrix 依赖.

    供因子研究页 "数据拓扑" tab 注入多虚 cache 节点 + 多锚点 BFS 使用.
    """
    match = _find_research_factor(factor_name)
    if not match:
        return {"error": "not found", "factors": [], "total": 0}
    factor_py = PROJECT_ROOT / match["path"] / "exploration" / "factor.py"
    classes = _parse_research_factor_classes(factor_py)
    return {"name": match["name"], "research_key": match.get("research_key"), "factors": classes, "total": len(classes)}


# ─────────────────────────────────────────────────────────────────────────
# 因子研究经验池 — .data/experience/auto-factor-replicate/<user>/factors/<factor_name>/*.md
# ─────────────────────────────────────────────────────────────────────────

EXPERIENCE_ROOT = PROJECT_ROOT / ".data" / "experience" / "auto-factor-replicate"


def _experience_dir(factor_name: str) -> tuple[Path, str]:
    """定位指定 research factor 的经验池目录, 返回 (绝对路径, user).

    路径约定: .data/experience/auto-factor-replicate/<user>/factors/<factor_name>/
    """
    match = _find_research_factor(factor_name)
    if not match:
        raise HTTPException(status_code=404, detail=f"research factor not found: {factor_name}")
    user = match["user"]
    exp_dir = EXPERIENCE_ROOT / user / "factors" / match["name"]
    return exp_dir, user


def _safe_experience_file(factor_name: str, fname: str) -> Path:
    """解析经验文件路径, 拦截 path traversal."""
    if "/" in fname or ".." in fname or fname.startswith("."):
        raise HTTPException(status_code=400, detail="非法文件名")
    exp_dir, _ = _experience_dir(factor_name)
    fp = (exp_dir / fname).resolve()
    if not str(fp).startswith(str(exp_dir.resolve())):
        raise HTTPException(status_code=403, detail="path escapes experience dir")
    return fp


@router.get("/research-experience/{factor_name}")
async def list_research_experience(factor_name: str):
    """列出指定研究因子的所有 markdown 经验文件."""
    exp_dir, user = _experience_dir(factor_name)
    files: list[dict] = []
    if exp_dir.exists():
        for f in sorted(exp_dir.iterdir()):
            if not f.is_file() or not f.name.endswith(".md") or f.name.startswith("."):
                continue
            stat = f.stat()
            files.append({
                "name": f.name,
                "size_bytes": stat.st_size,
                "mtime": datetime.fromtimestamp(stat.st_mtime).isoformat(timespec="seconds"),
            })
    return {
        "factor_name": factor_name,
        "user": user,
        "dir": str(exp_dir.relative_to(PROJECT_ROOT)),
        "exists": exp_dir.exists(),
        "files": files,
    }


@router.get("/research-experience/{factor_name}/file/{fname}")
async def get_research_experience(factor_name: str, fname: str):
    """读取单个经验文件全文."""
    fp = _safe_experience_file(factor_name, fname)
    if not fp.exists():
        raise HTTPException(status_code=404, detail=f"experience file not found: {fname}")
    return {
        "name": fname,
        "content": fp.read_text(encoding="utf-8"),
        "mtime": datetime.fromtimestamp(fp.stat().st_mtime).isoformat(timespec="seconds"),
    }


class ExperienceSavePayload(BaseModel):
    content: str


@router.post("/research-experience/{factor_name}/file/{fname}")
async def save_research_experience(factor_name: str, fname: str, payload: ExperienceSavePayload):
    """保存经验文件 (覆盖写入). 文件不存在时会新建."""
    if not fname.endswith(".md"):
        raise HTTPException(status_code=400, detail="经验文件必须为 .md")
    fp = _safe_experience_file(factor_name, fname)
    fp.parent.mkdir(parents=True, exist_ok=True)
    fp.write_text(payload.content, encoding="utf-8")
    return {
        "ok": True,
        "name": fname,
        "path": str(fp.relative_to(PROJECT_ROOT)),
        "bytes": len(payload.content.encode("utf-8")),
        "mtime": datetime.fromtimestamp(fp.stat().st_mtime).isoformat(timespec="seconds"),
    }


@router.delete("/research-experience/{factor_name}/file/{fname}")
async def delete_research_experience(factor_name: str, fname: str):
    """删除经验文件."""
    fp = _safe_experience_file(factor_name, fname)
    if not fp.exists():
        raise HTTPException(status_code=404, detail=f"file not found: {fname}")
    fp.unlink()
    return {"ok": True, "deleted": fname}


class ExperienceRenamePayload(BaseModel):
    new_name: str


@router.post("/research-experience/{factor_name}/file/{fname}/rename")
async def rename_research_experience(factor_name: str, fname: str, payload: ExperienceRenamePayload):
    """改名经验文件 (同目录内)."""
    new_name = payload.new_name.strip()
    if not new_name.endswith(".md"):
        raise HTTPException(status_code=400, detail="新文件名必须以 .md 结尾")
    src = _safe_experience_file(factor_name, fname)
    dst = _safe_experience_file(factor_name, new_name)
    if not src.exists():
        raise HTTPException(status_code=404, detail=f"file not found: {fname}")
    if dst.exists():
        raise HTTPException(status_code=409, detail=f"目标已存在: {new_name}")
    src.rename(dst)
    return {"ok": True, "from": fname, "to": new_name}


# ─────────────────────────────────────────────────────────────────────────
# Factor Run — 派发 deterministic factor_standard 增量更新, 进度通过 AQH_RUN_ID 收集
# ─────────────────────────────────────────────────────────────────────────

import os as _os
import subprocess as _subprocess
import uuid as _uuid

from quant_core.runtime import start_run, complete_run, get_progress as _get_progress

RUN_EXPECTED_STEPS = 4  # plan / model_plan / update / complete


def _describe_factor_topology(factor_code: str) -> str:
    """把当前因子的拓扑+数据状态串成文本, 返回给 run 派发响应.

    Returns:
        多行 markdown 文本: 因子元 / matrix 依赖 / 每个 matrix 文件存在性与时间范围 / cache 现状
    """
    factors = _parse_catalog()
    match = next((f for f in factors if f.get("factor_code", "").upper() == factor_code.upper()), None)
    if not match:
        return f"(因子 {factor_code} 不在 catalog.yaml)"
    deps = _parse_factor_deps(match.get("standard_path", ""))
    matrices = deps.get("matrices", []) or []

    lines: list[str] = []
    lines.append(f"## 因子 {match.get('factor_code')} ({match.get('name')})")
    lines.append(f"- category: {match.get('category')}  origin: {match.get('origin')}")
    lines.append(f"- standard_path: {match.get('standard_path')}")
    lines.append(f"- factor.py: {match.get('standard_path')}/factor.py")
    pipeline_entry = _find_pipeline_entry(factor_code)
    if pipeline_entry:
        artifacts = pipeline_entry.get("model_artifacts") or {}
        policy = pipeline_entry.get("model_update_policy") or {}
        if artifacts or policy:
            lines.append("")
            lines.append("### 模型更新策略")
            lines.append(f"- model_artifacts.type: {artifacts.get('type', '(none)')}")
            lines.append(f"- model_artifacts.registry: {artifacts.get('registry', '(none)')}")
            lines.append(f"- model_update_policy.kind: {policy.get('kind', '(none)')}")
            lines.append(f"- inference_policy: {policy.get('inference_policy', '(none)')}")
            lines.append(f"- allow_year_alias: {policy.get('allow_year_alias', False)}")
            lines.append(f"- train_entrypoint: {policy.get('train_entrypoint', '(none)')}")
    lines.append("")
    lines.append(f"### Matrix 依赖 ({len(matrices)})")
    if not matrices:
        lines.append("- (无 Dependency, 纯计算因子)")
    for m in matrices:
        mname = m["matrix"]
        mp = MATRIX_DIR / f"{mname}.parquet"
        if mp.exists():
            try:
                size_mb = round(mp.stat().st_size / 1024 / 1024, 2)
                mt = datetime.fromtimestamp(mp.stat().st_mtime).strftime("%Y-%m-%d %H:%M")
            except OSError:
                size_mb, mt = -1, "?"
            lines.append(f"- [HIT] `{mname}` — {size_mb}MB, mtime={mt}")
        else:
            lines.append(f"- [MISS] `{mname}` — 需要从 raw 通过 raw_to_matrix 构建")
    # cache 现状
    cat = match.get("category") or match.get("style") or "other"
    name = match.get("name") or str(match.get("factor_code", "")).lower()
    cache_dir = PROJECT_ROOT / ".data" / "cache" / "factor" / cat / name
    lines.append("")
    lines.append("### Cache 状态")
    cache_reg = cache_dir / "_registry.json"
    if cache_reg.exists():
        try:
            r = json.loads(cache_reg.read_text(encoding="utf-8"))
            lines.append(f"- _registry.json 存在: last_date={r.get('last_date', '?')}, "
                         f"updated_at={r.get('updated_at', '?')}")
        except Exception:  # noqa: BLE001
            lines.append("- _registry.json 存在但解析失败")
    else:
        lines.append("- (无 _registry.json — cache 未初始化)")
    return "\n".join(lines)


class RunDispatchRequest(BaseModel):
    model: str = "sonnet"


class RunDispatchResponse(BaseModel):
    ok: bool
    run_id: str
    task_id: str
    session_id: str
    pid: int
    cwd: str
    log_file: str
    dispatch_file: str
    expected_steps: int
    topology_preview: str


class RunCancelResponse(BaseModel):
    ok: bool
    run_id: str
    status: str
    message: str
    pid: int | None = None


@router.post("/detail/{factor_code}/run", response_model=RunDispatchResponse)
async def run_factor(factor_code: str, body: RunDispatchRequest):
    """派发一次标准因子增量 run — 本地 deterministic runner 直接在主仓库跑.

    设计动机:
      - run 的业务产物全部在 `.data/` 下 (已 .gitignore, 走 OSS 同步, 不入 git)
      - 不用 worktree, 避免 `.data/` 双写隔离和回收遗漏
      - 直接在主仓库 cwd 运行, `.data/` 改动立即生效, 无搬运成本
      - 复杂模型因子只做 plan/update; 缺 checkpoint 时写清 plan 后停止, 不自动启动云训练

    产物布局:
      - **业务产物** 落 `.data/` (matrix/cache/...): 持久化, 走 OSS 同步
      - **运行态日志** 落 `logs/runs/<run_id>*` (不持久化, gitignore):
        - <run_id>.json             — quant_core.runtime 维护的进度
        - <run_id>__dispatch.json   — 派发元数据 (factor_code/session_id/pid/...)
        - <run_id>__session.log     — factor_standard runner stdout/stderr
    """
    # 定位因子, 抽拓扑
    fp = _resolve_standard_factor_py(factor_code)
    if not fp.exists():
        raise HTTPException(status_code=404, detail=f"factor.py 不存在: {factor_code}")
    topology_md = _describe_factor_topology(factor_code)

    # 注册 run (落 logs/runs/<run_id>.json)
    run_id = start_run(
        f"factor:{factor_code}:run",
        expected_steps=RUN_EXPECTED_STEPS,
        context={"factor_code": factor_code, "model": body.model},
    )

    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    nonce = _uuid.uuid4().hex[:6]
    task_id = f"factor-{factor_code.lower()}-{ts}-{nonce}"
    session_id = str(_uuid.uuid4())

    # 副产物落 logs/runs/, 与 progress.json 同级
    runs_dir = PROJECT_ROOT / "logs" / "runs"
    runs_dir.mkdir(parents=True, exist_ok=True)
    log_file = runs_dir / f"{run_id}__session.log"
    dispatch_file = runs_dir / f"{run_id}__dispatch.json"
    log_fh = open(log_file, "w", encoding="utf-8")

    # 子进程 env: AQH_RUN_ID 让 pipeline _emit_progress 上报
    child_env = dict(_os.environ)
    child_env["AQH_RUN_ID"] = run_id

    python_bin = PROJECT_ROOT / ".venv" / "bin" / "python3"
    python_cmd = str(python_bin) if python_bin.exists() else sys.executable
    cmd = [
        python_cmd,
        "-u",
        "-m",
        "data.pipeline.sources.factor_standard.run_incremental",
        factor_code,
    ]
    try:
        proc = _subprocess.Popen(
            cmd,
            cwd=str(PROJECT_ROOT),         # ★ 直接在主仓库 cwd 跑, 不开 worktree
            stdout=log_fh,
            stderr=_subprocess.STDOUT,
            stdin=_subprocess.DEVNULL,
            env=child_env,
            start_new_session=True,        # detach: 与 web 后端生命周期解耦
        )
    except FileNotFoundError:
        log_fh.close()
        complete_run(run_id, status="failed", message=f"Python 解释器未找到 ({python_cmd})")
        raise HTTPException(500, f"Python 解释器未找到 ({python_cmd})")

    # 落 dispatch metadata
    try:
        dispatch_file.write_text(
            json.dumps({
                "task_id": task_id,
                "factor_code": factor_code,
                "run_id": run_id,
                "session_id": session_id,
                "pid": proc.pid,
                "model": body.model,
                "runner": "factor_standard_incremental",
                "command": cmd,
                "cwd": str(PROJECT_ROOT),
                "log_file": str(log_file),
                "started_at": datetime.now().isoformat(timespec="seconds"),
            }, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except OSError:
        pass

    return RunDispatchResponse(
        ok=True,
        run_id=run_id,
        task_id=task_id,
        session_id=session_id,
        pid=proc.pid,
        cwd=str(PROJECT_ROOT),
        log_file=str(log_file),
        dispatch_file=str(dispatch_file),
        expected_steps=RUN_EXPECTED_STEPS,
        topology_preview=topology_md,
    )


def _is_pid_alive(pid: int) -> bool:
    """跨进程探活: signal 0 不杀进程, 只检查是否存在."""
    if not pid or pid <= 0:
        return False
    try:
        _os.kill(pid, 0)
        return True
    except (OSError, ProcessLookupError):
        return False


def _terminate_run_process(run_id: str) -> tuple[int | None, str]:
    """Terminate only the local process group recorded in dispatch metadata."""
    dispatch_fp = PROJECT_ROOT / "logs" / "runs" / f"{run_id}__dispatch.json"
    if not dispatch_fp.exists():
        return None, "无 dispatch 记录, 仅标记 cancelled"
    try:
        d = json.loads(dispatch_fp.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None, "dispatch 解析失败, 仅标记 cancelled"
    pid = int(d.get("pid") or 0)
    if not pid:
        return None, "dispatch 无 pid, 仅标记 cancelled"
    if not _is_pid_alive(pid):
        return pid, f"PID {pid} 已不存在, 标记 cancelled"

    try:
        pgid = _os.getpgid(pid)
    except OSError:
        pgid = pid
    try:
        _os.killpg(pgid, signal.SIGTERM)
    except ProcessLookupError:
        return pid, f"PID {pid} 已退出, 标记 cancelled"
    except OSError:
        try:
            _os.kill(pid, signal.SIGTERM)
        except OSError:
            pass

    time.sleep(0.8)
    if _is_pid_alive(pid):
        try:
            _os.killpg(pgid, signal.SIGKILL)
        except OSError:
            try:
                _os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
        return pid, f"已向本地进程组 {pgid} 发送 SIGTERM/SIGKILL"
    return pid, f"已向本地进程组 {pgid} 发送 SIGTERM"


def _reconcile_run_state(state: dict) -> dict:
    """检测 running 状态的孤魂 run — 派发 PID 已死 → 自动 complete_run(failed).

    背景: claude session 的 complete_run 是 prompt 内嘱托 claude 自调; 若 claude
    异常退出 / API 失败 / 用户 kill, logs/runs/<id>.json 会停留在 running.
    本函数在每次读 run 时主动做一次 reconcile, 让前端不再卡在假 running.
    """
    if state.get("status") != "running":
        return state
    run_id = state.get("run_id")
    if not run_id:
        return state
    dispatch_fp = PROJECT_ROOT / "logs" / "runs" / f"{run_id}__dispatch.json"
    if not dispatch_fp.exists():
        # 早期 worktree 模式遗留的 ghost 没 dispatch.json. 新机制必有, 因此无即视为 ghost.
        # 加 5 分钟 mtime 缓冲, 避免极端竞态 (start_run 写完 progress 但 dispatch 还没写).
        try:
            mt = (PROJECT_ROOT / "logs" / "runs" / f"{run_id}.json").stat().st_mtime
            if datetime.now().timestamp() - mt > 300:
                complete_run(run_id, status="failed", message="无 dispatch 记录, 视为历史遗留 ghost")
                return _get_progress(run_id) or state
        except OSError:
            pass
        return state
    try:
        d = json.loads(dispatch_fp.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return state
    pid = int(d.get("pid") or 0)
    if not pid or _is_pid_alive(pid):
        return state
    # PID 已死, mark failed
    complete_run(
        run_id,
        status="failed",
        message=f"claude session PID {pid} 已退出但未调用 complete_run (可能崩溃或被 kill)",
    )
    refreshed = _get_progress(run_id)
    return refreshed or state


@router.post("/run-progress/{run_id}/cancel", response_model=RunCancelResponse)
async def cancel_run(run_id: str):
    """Cancel a Web-dispatched factor run.

    Safety boundary: this endpoint only terminates the local process group stored
    in logs/runs/<run_id>__dispatch.json. It never scans or kills remote GPU
    processes.
    """
    state = _get_progress(run_id)
    if state is None:
        raise HTTPException(status_code=404, detail=f"run_id not found: {run_id}")
    pid, msg = _terminate_run_process(run_id)
    complete_run(run_id, status="cancelled", message=msg)
    log_fp = PROJECT_ROOT / "logs" / "runs" / f"{run_id}__session.log"
    try:
        with log_fp.open("a", encoding="utf-8") as f:
            f.write(f"\n[{datetime.now().isoformat(timespec='seconds')}] CANCEL: {msg}\n")
    except OSError:
        pass
    return RunCancelResponse(ok=True, run_id=run_id, status="cancelled", message=msg, pid=pid)


@router.get("/run-progress/{run_id}")
async def run_progress(run_id: str):
    """读取一个 run 的实时进度. running 状态会自动做 ghost reconcile."""
    state = _get_progress(run_id)
    if state is None:
        raise HTTPException(status_code=404, detail=f"run_id not found: {run_id}")
    return _reconcile_run_state(state)


@router.get("/detail/{factor_code}/active-run")
async def get_active_run(factor_code: str):
    """返回该因子的活跃 / 最近一次 run 完整 state.

    用于前端在切换因子 / 刷新页面时恢复进度条:
      - 所有候选 running 先做 PID 探活 reconcile (ghost → failed)
      - reconcile 后还有 running 的 → 取最新 started_at
      - 否则取最近一次任意状态 run (done/failed) — 让用户能回看最后结果
      - 都没有 → 返回 {"run_id": null}
    """
    from quant_core.runtime import list_runs
    target = factor_code.upper()
    candidates: list[dict] = []
    for summary in list_runs(limit=500):
        state = _get_progress(summary["run_id"])
        if state is None:
            continue
        ctx = state.get("context") or {}
        if str(ctx.get("factor_code", "")).upper() == target:
            # 探活 reconcile
            candidates.append(_reconcile_run_state(state))
    if not candidates:
        return {"run_id": None}
    running = [c for c in candidates if c.get("status") == "running"]
    pool = running if running else candidates
    return max(pool, key=lambda s: s.get("started_at", ""))


@router.get("/run-log/{run_id}")
async def run_log(run_id: str, tail: int = 200):
    """读 logs/runs/<run_id>__session.log 末尾 N 行, 供前端调试 claude session."""
    log_fp = PROJECT_ROOT / "logs" / "runs" / f"{run_id}__session.log"
    if not log_fp.exists():
        raise HTTPException(status_code=404, detail=f"session log not found: {run_id}")
    try:
        text = log_fp.read_text(encoding="utf-8", errors="replace")
    except OSError as e:
        raise HTTPException(status_code=500, detail=str(e))
    lines = text.splitlines()
    tail = max(1, min(int(tail), 5000))
    return {
        "run_id": run_id,
        "path": str(log_fp.relative_to(PROJECT_ROOT)),
        "size_bytes": log_fp.stat().st_size,
        "total_lines": len(lines),
        "tail": tail,
        "content": "\n".join(lines[-tail:]) if lines else "",
    }


# ─────────────────────────────────────────────────────────────────────────
# Research Progress — auto-factor-replicate 8 阶段进度, 优先读 factor/research/catalog.yaml
# ─────────────────────────────────────────────────────────────────────────

RESEARCH_CATALOG_PATH = PROJECT_ROOT / "factor" / "research" / "catalog.yaml"

# auto-factor-replicate:factor 命令定义的阶段顺序 (主线 + 旁路)
PROGRESS_PHASES = [
    "spec",
    "align_spec_only",
    "construct",
    "backtest_factors",
    "backtest_strategies",
    "align_full",
    "standardize",
    "experience",
]


def _load_research_catalog() -> dict[str, dict]:
    """读取 factor/research/catalog.yaml, 返回 factor_code/path/research_key → entry 映射."""
    if not RESEARCH_CATALOG_PATH.exists():
        return {}
    import yaml
    try:
        data = yaml.safe_load(RESEARCH_CATALOG_PATH.read_text(encoding="utf-8")) or {}
    except Exception:  # noqa: BLE001
        return {}
    out: dict[str, dict] = {}
    for entry in data.get("factors", []) or []:
        fc = str(entry.get("factor_code", "")).upper()
        if fc:
            out[fc] = entry
        path = str(entry.get("path", "")).rstrip("/")
        if path:
            out[path] = entry
            out[path.replace("/", "::")] = entry
    return out


def _derive_progress_from_scan(factor_item: dict) -> dict:
    """catalog.yaml 未命中时, 从 _scan_research_factors 推导出 8 阶段状态.

    与 catalog.yaml schema 对齐 (字符串值: completed / pending / skipped / in_progress / partial / failed).
    """
    has_align = factor_item.get("has_align", False)
    has_code = factor_item.get("has_code", False)
    has_standard = factor_item.get("has_standard", False)
    round_count = int(factor_item.get("round_count", 0) or 0)
    align_kind = factor_item.get("align_kind", "")

    phases = {
        "spec": "completed" if factor_item.get("has_spec") else "pending",
        "align_spec_only": "completed" if (has_align and align_kind == "spec-only") else "pending",
        "construct": "completed" if has_code else "pending",
        "backtest_factors": "completed" if round_count > 0 else "pending",
        "backtest_strategies": "skipped",
        "align_full": "completed" if (has_align and align_kind and align_kind != "spec-only") else "pending",
        "standardize": "completed" if has_standard else "pending",
        "experience": "pending",  # 旁路, 不在 scan 范围
    }
    return phases


@router.get("/research-progress/{factor_name}")
async def research_progress(factor_name: str):
    """返回单个研究因子的 8 阶段进度 + round/审计上下文.

    数据源优先级: factor/research/catalog.yaml (auto-factor-replicate 维护的派生索引) → _scan_research_factors 推导.
    """
    match = _find_research_factor(factor_name)
    if not match:
        raise HTTPException(status_code=404, detail=f"research factor not found: {factor_name}")

    factor_code = str(match.get("factor_code") or match["name"]).upper()
    cat = _load_research_catalog()
    catalog_entry = (
        cat.get(str(match.get("path", "")).rstrip("/"))
        or cat.get(str(match.get("research_key", "")))
        or cat.get(factor_code)
    )

    if catalog_entry:
        phases = dict(catalog_entry.get("phases") or {})
        # 补齐缺失键 (旧 catalog 可能没列全)
        for k in PROGRESS_PHASES:
            phases.setdefault(k, "pending")
        # standardize 真实值兜底: scan 检测到 standard 包就强制 completed (catalog 派生可能滞后)
        if match.get("has_standard") and phases.get("standardize") == "pending":
            phases["standardize"] = "completed"
        # backtest_factors 兜底: scan 检测到任一 round 就视为已回测 (catalog 派生可能滞后)
        if match.get("round_count", 0) > 0 and phases.get("backtest_factors") == "pending":
            phases["backtest_factors"] = "completed"
        # P2: 文件=事实源, catalog=派生; scan 真实 latest_round 优先, catalog 兜底
        scan_latest = match.get("latest_round")
        scan_latest_str = f"r{scan_latest}" if scan_latest else ""
        return {
            "factor_name": match["name"],
            "research_key": match.get("research_key", ""),
            "factor_code": catalog_entry.get("factor_code", factor_code),
            "source": "catalog",
            "phases": phases,
            "phase_order": PROGRESS_PHASES,
            "latest_round": scan_latest_str or catalog_entry.get("latest_round", ""),
            "round_count": match.get("round_count", 0),
            "spec_version": catalog_entry.get("spec_version", ""),
            "source_report": catalog_entry.get("source_report", ""),
            "doc_id": catalog_entry.get("doc_id", ""),
            "architecture": catalog_entry.get("architecture", ""),
            "factor_classes_declared": catalog_entry.get("factor_classes_declared"),
            "backtest_suspect_latest": catalog_entry.get("backtest_suspect_latest"),
            "suspect_count": catalog_entry.get("suspect_count"),
        }

    # Fallback: scan-derived
    phases = _derive_progress_from_scan(match)
    return {
        "factor_name": match["name"],
        "research_key": match.get("research_key", ""),
        "factor_code": factor_code,
        "source": "scan",
        "phases": phases,
        "phase_order": PROGRESS_PHASES,
        "latest_round": f"r{match['latest_round']}" if match.get("latest_round") else "",
        "round_count": match.get("round_count", 0),
        "spec_version": "",
        "source_report": "",
        "doc_id": "",
        "architecture": "",
        "factor_classes_declared": None,
        "backtest_suspect_latest": None,
        "suspect_count": None,
    }
