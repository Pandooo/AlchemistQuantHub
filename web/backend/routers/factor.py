"""factor router — 因子页 API

读取真实平台数据: StateIndex + factor.py + operators/*.md + matrix/*.parquet + research/
"""
from __future__ import annotations

import ast
import csv
import json
import math
import re
import signal
import shlex
import sys
import textwrap
import time
from datetime import datetime, timedelta
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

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
RESEARCH_DIR = PROJECT_ROOT / "factor" / "research"
OPERATORS_DIR = PROJECT_ROOT / "quant_core" / "factor" / "ops" / "operators"
MATRIX_DIR = PROJECT_ROOT / ".data" / "matrix"
CACHE_ROOT = PROJECT_ROOT / ".data" / "cache" / "factor"


def _list_standard_factors() -> list[dict]:
    """从 StateIndex 读取 factor_standard 实体列表."""
    from quant_core.state_index import query
    entities = query.list_entities("factor_standard", with_deps=True)
    factors = []
    for e in entities:
        factors.append({
            "factor_code": e["entity_code"],
            "name": e["entity_code"].lower(),
            "factor_name": e.get("display_name", ""),
            "category": (e.get("category") or "").lower(),
            "style": (e.get("category") or "").lower(),
            "version": e.get("version", ""),
            "package_version": (e.get("source_path") or "").rsplit("/", 1)[-1] if e.get("source_path") else "",
            "standard_path": e.get("source_path", ""),
            "origin": e.get("origin", ""),
            "user": e.get("author", ""),
            "audit_status": e.get("lifecycle_state", "registered"),
            "validation_status": "",
            "has_model_artifacts": False,
            "has_model_update_policy": False,
        })
    return factors



def _find_pipeline_entry(factor_code: str) -> dict | None:
    """从 StateIndex 查找单个 factor_standard 实体."""
    from quant_core.state_index import query
    entity = query.get_entity("factor_standard", factor_code.upper())
    if entity is None:
        return None
    return {
        "factor_code": entity["entity_code"],
        "name": entity["entity_code"].lower(),
        "category": (entity.get("category") or "").lower(),
        "origin": entity.get("origin", ""),
        "schedule": entity.get("schedule", "0 21 * * *"),
        "incremental_ready": entity.get("incremental_ready", True),
        "indicators": entity.get("indicators", ["score", "ic", "groups"]),
        "standard_path": entity.get("source_path", ""),
        "matrix_inputs": [
            {"field": d["dep_code"], "window": d.get("window")}
            for d in entity.get("dependencies", [])
            if d.get("dep_type") == "matrix"
        ],
    }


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
    """返回标准因子列表 (从 StateIndex 读取)."""
    factors = _list_standard_factors()
    return {"factors": factors, "total": len(factors)}


@router.get("/detail/{factor_code}")
async def detail(factor_code: str):
    """返回单个因子的详情: 代码 + matrix 依赖."""
    factors = _list_standard_factors()
    match = next((f for f in factors if f.get("factor_code", "").upper() == factor_code.upper()), None)
    if not match:
        return {"error": "not found", "factor_code": factor_code}
    deps = _parse_factor_deps(match.get("standard_path", ""))
    return {**match, **deps}


def _resolve_standard_factor_py(factor_code: str) -> Path:
    """Resolve and validate factor.py absolute path for a standard factor.

    Guards against path traversal: standard_path must resolve under STANDARD_DIR.
    """
    factors = _list_standard_factors()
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
         - 否则: 唯一性预检 + factor.py 重写 + StateIndex/cache 同步 + 必要时 git mv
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
            — 含唯一性预检 + StateIndex/cache 更新 + 必要时 git mv 目录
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
    factors = _list_standard_factors()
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


def _standard_entity_for(factor_code: str) -> dict:
    """从 StateIndex 获取标准因子完整信息."""
    from quant_core.state_index import query
    entity = query.get_entity("factor_standard", factor_code.upper())
    if entity is None:
        entity = query.get_entity("factor_standard", factor_code.lower())
    if entity is None:
        raise HTTPException(status_code=404, detail=f"standard factor not found: {factor_code}")
    sp = entity.get("source_path", "")
    result = {
        "factor_code": entity["entity_code"],
        "factor_name": entity.get("display_name", ""),
        "name": entity["entity_code"].lower(),
        "category": (entity.get("category") or "").lower(),
        "style": (entity.get("category") or "").lower(),
        "version": entity.get("version", ""),
        "standard_path": sp,
        "origin": entity.get("origin", ""),
        "author": entity.get("author", ""),
        "source_report": entity.get("source_report") if hasattr(entity, "source_report") else "",
    }
    return result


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
        df.index = pd.to_datetime(df.index, format="mixed")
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
    meta = _standard_entity_for(factor_code)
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


def _load_backtest_filters(adj_close):
    import pandas as pd
    from quant_core.data.adapter import MatrixAdapter

    adapter = MatrixAdapter(matrix_root=PROJECT_ROOT / ".data" / "matrix")
    start = adj_close.index.min().date().isoformat()
    end = adj_close.index.max().date().isoformat()
    filters: dict[str, pd.DataFrame] = {}
    optional = {
        "st": "ricequant_cn_cs_st",
        "suspended": "ricequant_cn_eq_stock_quote_1d_suspended",
        "listed_date": "ricequant_cn_cs_basicinfo_listed_date",
    }
    for key, field in optional.items():
        try:
            if key == "listed_date":
                df = adapter.get_matrix(field, warn_stale=False)
            else:
                df = adapter.get_matrix(field, start=start, end=end, warn_stale=False)
            if not isinstance(df.index, pd.DatetimeIndex):
                df.index = pd.to_datetime(df.index)
            filters[key] = df.sort_index()
        except FileNotFoundError:
            continue
    return filters


def _tradeable_mask(adj_close, filters: dict, *, min_listed_days: int = 60):
    import numpy as np
    import pandas as pd

    mask = adj_close.notna()
    st = filters.get("st")
    if st is not None and not st.empty:
        st_flag = st.reindex(index=adj_close.index, columns=adj_close.columns).fillna(0.0).astype("float64")
        mask &= ~st_flag.ne(0.0)
    suspended = filters.get("suspended")
    if suspended is not None and not suspended.empty:
        suspended_flag = suspended.reindex(index=adj_close.index, columns=adj_close.columns).fillna(0.0).astype("float64")
        mask &= ~suspended_flag.ne(0.0)
    listed = filters.get("listed_date")
    if listed is not None and not listed.empty:
        listed_row = listed.iloc[-1].reindex(adj_close.columns)
        listed_dates = pd.to_datetime(listed_row, errors="coerce").to_numpy(dtype="datetime64[D]")
        date_values = adj_close.index.to_numpy(dtype="datetime64[D]")
        days = (date_values[:, None] - listed_dates[None, :]).astype("timedelta64[D]").astype("float64")
        listed_ok = np.isnat(listed_dates)[None, :] | (days >= float(min_listed_days))
        mask &= pd.DataFrame(listed_ok, index=adj_close.index, columns=adj_close.columns)
    return mask.fillna(False)


def _group_labels(row, groups: int):
    import pandas as pd

    valid = row.dropna()
    if len(valid) < groups:
        return pd.Series(dtype="float64")
    ranks = valid.rank(method="first")
    return pd.qcut(ranks, q=groups, labels=False).astype(int)


def _factor_signal_date_sequences(score_dates, trade_dates, horizon: int):
    """Split dense daily scores into horizon offset sequences for low-frequency use."""
    import numpy as np
    import pandas as pd

    dates = pd.DatetimeIndex(score_dates).drop_duplicates().sort_values()
    calendar = pd.DatetimeIndex(trade_dates).drop_duplicates().sort_values()
    dates = dates[(dates >= calendar.min()) & (dates <= calendar.max())]
    if len(dates) == 0:
        return []
    horizon = max(int(horizon), 1)
    if horizon <= 1 or len(dates) < 2:
        return [dates]

    positions = np.array([int(calendar.searchsorted(dt, side="left")) for dt in dates], dtype=float)
    gaps = np.diff(positions)
    dense_daily = len(gaps) > 0 and float(np.nanmedian(gaps)) <= 1.5
    if not dense_daily:
        return [dates]

    n_offsets = min(horizon, len(dates))
    return [dates[offset::horizon] for offset in range(n_offsets) if len(dates[offset::horizon]) > 0]


def _average_nav_frames(frames):
    import pandas as pd

    if not frames:
        return pd.DataFrame()
    union = frames[0].index
    for frame in frames[1:]:
        union = union.union(frame.index)
    union = pd.DatetimeIndex(union).sort_values()
    aligned = [frame.reindex(union).ffill().fillna(1.0) for frame in frames]
    return sum(aligned) / len(aligned)


def _build_daily_backtest(score, adj_close, horizon: int, groups: int, tradeable):
    import numpy as np
    import pandas as pd

    common_cols = sorted(set(score.columns) & set(adj_close.columns))
    if not common_cols:
        raise HTTPException(status_code=400, detail="score 与行情 matrix 没有交集股票列")
    score = score.loc[:, common_cols].sort_index()
    adj_close = adj_close.loc[:, common_cols].sort_index()
    tradeable = tradeable.reindex(index=adj_close.index, columns=common_cols).fillna(False).astype(bool)
    daily_returns = adj_close.pct_change(fill_method=None).replace([np.inf, -np.inf], np.nan)
    trade_dates = pd.DatetimeIndex(adj_close.index)
    score_dates = pd.DatetimeIndex(score.index[score.notna().any(axis=1)])
    score_dates = score_dates[(score_dates >= trade_dates.min()) & (score_dates <= trade_dates.max())]

    warnings: list[str] = []
    signal_sequences = _factor_signal_date_sequences(score_dates, trade_dates, horizon)
    if len(signal_sequences) > 1:
        warnings.append(
            f"日频 score 按 {len(signal_sequences)} 个起点构建 {int(horizon)} 日调仓策略，并对净值等权平均"
        )

    def _build_single_start(sequence) -> tuple[pd.DataFrame, pd.DataFrame] | None:
        long_parts: list[pd.Series] = []
        bench_parts: list[pd.Series] = []
        bottom_parts: list[pd.Series] = []
        group_parts: list[pd.DataFrame] = []

        for i, factor_date in enumerate(sequence):
            row = score.loc[factor_date] if factor_date in score.index else None
            if row is None:
                continue
            entry_pos = int(trade_dates.searchsorted(factor_date, side="right"))
            if entry_pos + 1 >= len(trade_dates):
                continue
            entry_date = trade_dates[entry_pos]
            if factor_date not in tradeable.index or entry_date not in tradeable.index:
                continue
            eligible = tradeable.loc[factor_date].reindex(row.index).fillna(False)
            eligible &= tradeable.loc[entry_date].reindex(row.index).fillna(False)
            labels = _group_labels(row.where(eligible), groups)
            if labels.empty:
                continue
            next_entry_pos = len(trade_dates) - 1
            if i + 1 < len(sequence):
                next_entry_pos = int(trade_dates.searchsorted(sequence[i + 1], side="right"))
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
            return None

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
        return returns, group_ret.reindex(index=returns.index)

    nav_frames: list[pd.DataFrame] = []
    group_nav_frames: list[pd.DataFrame] = []
    for sequence in signal_sequences:
        single = _build_single_start(sequence)
        if single is None:
            continue
        single_returns, single_group_returns = single
        single_nav = pd.DataFrame(index=single_returns.index)
        single_nav["long_nav"] = (1.0 + single_returns["long"].fillna(0.0)).cumprod()
        single_nav["benchmark_nav"] = (1.0 + single_returns["benchmark"].fillna(0.0)).cumprod()
        single_nav["excess_nav"] = (1.0 + single_returns["excess"].fillna(0.0)).cumprod()
        single_nav["long_short_nav"] = (1.0 + single_returns["long_short"].fillna(0.0)).cumprod()
        nav_frames.append(single_nav)
        group_nav_frames.append((1.0 + single_group_returns.fillna(0.0)).cumprod())

    if not nav_frames:
        valid_pct = score.notna().any(axis=1).mean() * 100
        raise HTTPException(
            status_code=400,
            detail=(
                f"无法从标准 score 构造日频组合收益 — "
                f"score 有效行占比 {valid_pct:.1f}%，"
                f"共 {len(score_dates)} 个因子日期，"
                f"需至少 {groups} 只股票有值才能分组"
            ),
        )

    avg_nav = _average_nav_frames(nav_frames)
    returns = pd.DataFrame({
        "long": avg_nav["long_nav"].pct_change(fill_method=None).fillna(0.0),
        "benchmark": avg_nav["benchmark_nav"].pct_change(fill_method=None).fillna(0.0),
        "excess": avg_nav["excess_nav"].pct_change(fill_method=None).fillna(0.0),
        "long_short": avg_nav["long_short_nav"].pct_change(fill_method=None).fillna(0.0),
    }, index=avg_nav.index)
    avg_group_nav = _average_nav_frames(group_nav_frames)
    group_ret = avg_group_nav.pct_change(fill_method=None).fillna(0.0).reindex(index=returns.index)

    tradeable_on_score = tradeable.reindex(index=score.index, columns=score.columns).fillna(False)
    denom = tradeable_on_score.sum(axis=1).replace(0, 1)
    numer = (score.notna() & tradeable_on_score).sum(axis=1)
    coverage = (numer / denom).fillna(0.0).clip(0, 1).astype("float64").to_frame("coverage")

    return returns, group_ret, coverage, warnings


def _group_display_name(col) -> str:
    try:
        return f"G{int(col) + 1}"
    except Exception:  # noqa: BLE001
        return str(col)


def _daily_ic_series(score, adj_close, horizon: int, tradeable=None):
    import pandas as pd
    from quant_core.factor.forward_returns import compute_forward_returns

    common_cols = sorted(set(score.columns) & set(adj_close.columns))
    score = score.loc[:, common_cols].sort_index()
    adj_close = adj_close.loc[:, common_cols].sort_index()
    if tradeable is not None:
        tradeable = tradeable.reindex(index=adj_close.index, columns=common_cols).fillna(False).astype(bool)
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
        if tradeable is not None and dt in tradeable.index:
            valid &= tradeable.loc[dt]
            entry_pos = int(adj_close.index.searchsorted(dt, side="right"))
            if entry_pos < len(adj_close.index):
                valid &= tradeable.loc[adj_close.index[entry_pos]]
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

    valid_rows = int(score.notna().any(axis=1).sum())
    if valid_rows == 0:
        raise HTTPException(
            status_code=404,
            detail=(
                f"{factor_code} 的 score.parquet 存在但全为 NaN "
                f"({score.shape[0]} 行 × {score.shape[1]} 列均无有效值)，"
                f"请检查上游 matrix 数据是否完整，或重新运行因子初始化"
            ),
        )

    warnings: list[str] = []
    adj_close = _load_adjusted_close(meta, score.index, horizon)
    filters = _load_backtest_filters(adj_close)
    tradeable = _tradeable_mask(adj_close, filters)
    returns, group_returns, coverage_df, build_warnings = _build_daily_backtest(score, adj_close, horizon, groups, tradeable)
    warnings.extend(build_warnings)
    ic_df = _daily_ic_series(score, adj_close, horizon, tradeable)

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
# 因子研究经验池 — .data/experience/auto-factor-replicate/<user>/entries/*.md
#   注: 经验池按 user 平铺所有 entries (跟 quant_core.experience.ExperienceStore
#   约定一致), 不按 factor_name 分子目录. factor_name URL 参数仅用来反查 user,
#   以及给前端高亮"与本因子相关"的条目 (按 frontmatter `factor:` 或文件名前缀).
# ─────────────────────────────────────────────────────────────────────────

EXPERIENCE_ROOT = PROJECT_ROOT / ".data" / "experience" / "auto-factor-replicate"
_FRONTMATTER_RE = re.compile(r"^---\n(.*?)\n---\n", re.DOTALL)


def _experience_dir(factor_name: str) -> tuple[Path, str, dict]:
    """从 factor_name 反查 research factor entry, 返回 (<user>/entries 目录, user, match dict).

    factor_name URL 参数可能是 research_key / path (含 user/) / 裸 name / 大写 factor_code 等多种形式;
    _find_research_factor 内部已做兼容. 返回 match 给上层做精确 related 匹配 (用 match['name']).
    """
    match = _find_research_factor(factor_name)
    if not match:
        # 兜底: 用大小写不敏感 + factor_code 比对
        target = factor_name.lower()
        for f in _scan_research_factors():
            if (
                str(f.get("name", "")).lower() == target
                or str(f.get("factor_code", "")).lower() == target
                or str(f.get("research_key", "")).lower() == target
                or str(f.get("path", "")).lower() == target
            ):
                match = f
                break
    if not match:
        raise HTTPException(status_code=404, detail=f"research factor not found: {factor_name}")
    user = match["user"]
    exp_dir = EXPERIENCE_ROOT / user / "entries"
    return exp_dir, user, match


def _safe_experience_file(factor_name: str, fname: str) -> Path:
    """解析经验文件路径, 拦截 path traversal."""
    if "/" in fname or ".." in fname or fname.startswith("."):
        raise HTTPException(status_code=400, detail="非法文件名")
    exp_dir, _, _ = _experience_dir(factor_name)
    fp = (exp_dir / fname).resolve()
    if not str(fp).startswith(str(exp_dir.resolve())):
        raise HTTPException(status_code=403, detail="path escapes experience dir")
    return fp


def _parse_entry_frontmatter(fp: Path) -> dict:
    """解析 entries/*.md 顶部的 YAML frontmatter, 抓 type/phase/factor/strategy/tags/created."""
    try:
        head = fp.read_text(encoding="utf-8", errors="replace")[:2048]
    except OSError:
        return {}
    m = _FRONTMATTER_RE.match(head)
    if not m:
        return {}
    meta: dict = {}
    for line in m.group(1).splitlines():
        if ":" not in line:
            continue
        k, _, v = line.partition(":")
        meta[k.strip()] = v.strip()
    # tags 可能是 "[a, b, c]" 形态, 简单切一下
    if "tags" in meta and meta["tags"].startswith("["):
        meta["tags"] = [t.strip(" '\"") for t in meta["tags"][1:-1].split(",") if t.strip()]
    return meta


def _existing_research_factors(user: str) -> set[str]:
    """user 名下当前仍存在的 factor research 目录名集合 (小写)."""
    udir = RESEARCH_DIR / user
    if not udir.is_dir():
        return set()
    return {d.name.lower() for d in udir.iterdir() if d.is_dir() and not d.name.startswith(".")}


def _existing_research_strategies(user: str) -> set[str]:
    """user 名下当前仍存在的 strategy research 目录名集合 (小写).
    支持嵌套两层结构: strategy/research/<user>/<category>/<name>/.
    """
    sdir = PROJECT_ROOT / "strategy" / "research" / user
    if not sdir.is_dir():
        return set()
    names: set[str] = set()
    for cat in sdir.iterdir():
        if not cat.is_dir() or cat.name.startswith("."):
            continue
        # 同时支持平铺 (无 category) 与嵌套
        names.add(cat.name.lower())
        for sub in cat.iterdir():
            if sub.is_dir() and not sub.name.startswith("."):
                names.add(sub.name.lower())
    return names


@router.get("/research-experience/{factor_name}")
async def list_research_experience(factor_name: str, show_all: bool = False):
    """列出经验池条目, 默认只显示与本因子相关的.

    related_to_factor = True 当满足任一:
      - frontmatter `factor:` 命中 factor_name (大小写不敏感)
      - 文件名以 `<factor_name>_` / `<factor_name>.` 开头 (容忍命名前缀)

    注: frontmatter `strategy:` 字段不算"与因子相关" — 策略经验属于另一个域,
    不应该混进因子经验列表 (即便经验文件物理上落在 user 平铺池里).

    `show_all=true` 时返回 user 下所有 entries (含 strategy 经验等), 标注 related 字段.
    """
    exp_dir, user, match = _experience_dir(factor_name)
    # related 匹配用 research 裸 name + factor_code 双 key (兼容 entries frontmatter 写法的多样性)
    match_name = str(match.get("name", "")).lower()
    match_code = str(match.get("factor_code", "")).lower()
    factor_keys = {k for k in (match_name, match_code, factor_name.lower()) if k}
    factors_alive = _existing_research_factors(user)
    strategies_alive = _existing_research_strategies(user)
    files: list[dict] = []
    if exp_dir.exists():
        for f in sorted(exp_dir.iterdir()):
            if not f.is_file() or not f.name.endswith(".md") or f.name.startswith("."):
                continue
            stat = f.stat()
            meta = _parse_entry_frontmatter(f)
            fm_factor = str(meta.get("factor", "")).lower()
            fm_strategy = str(meta.get("strategy", "")).lower()
            fname_lower = f.name.lower()
            related = (
                (bool(fm_factor) and fm_factor in factor_keys)
                or any(
                    fname_lower.startswith(f"{k}_") or fname_lower.startswith(f"{k}.")
                    for k in factor_keys
                )
            )
            if not show_all and not related:
                continue
            # 孤儿检测: frontmatter 指向的 factor/strategy 在 research 目录已不存在
            if fm_factor:
                orphan = fm_factor not in factors_alive
            elif fm_strategy:
                orphan = fm_strategy not in strategies_alive
            else:
                orphan = False  # 无关联字段, 视为通用经验, 不算孤儿
            files.append({
                "name": f.name,
                "size_bytes": stat.st_size,
                "mtime": datetime.fromtimestamp(stat.st_mtime).isoformat(timespec="seconds"),
                "type": meta.get("type"),
                "phase": meta.get("phase"),
                "factor": meta.get("factor"),
                "strategy": meta.get("strategy"),
                "tags": meta.get("tags") if isinstance(meta.get("tags"), list) else None,
                "created": meta.get("created"),
                "related_to_factor": related,
                "orphan": orphan,
            })
    # 关联本因子的排前面, 其它按 mtime 倒序
    files.sort(key=lambda x: (not x["related_to_factor"], -datetime.fromisoformat(x["mtime"]).timestamp()))
    return {
        "factor_name": factor_name,
        "user": user,
        "dir": str(exp_dir.relative_to(PROJECT_ROOT)),
        "exists": exp_dir.exists(),
        "show_all": show_all,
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
RUN_TERMINAL_VISIBLE_SECONDS = 30 * 60
CLAUDE_CLI = _os.environ.get("CLAUDE_CLI", "claude")
WORKTREES_ROOT = PROJECT_ROOT / ".claude" / "worktrees"
PLUGIN_ROOT = PROJECT_ROOT / "agent" / "plugins"
LITERATURE_CATALOG_ROOT = PROJECT_ROOT / ".data" / "literature" / "catalog"
LITERATURE_DOCS_ROOT = PROJECT_ROOT / ".data" / "literature" / "docs"


_RESEARCH_INIT_SLUG_RE = re.compile(r"[^a-z0-9_]+")


def _slugify_research_init(value: str, max_len: int = 32) -> str:
    slug = value.strip().lower().replace("-", "_").replace(" ", "_")
    slug = _RESEARCH_INIT_SLUG_RE.sub("_", slug)
    slug = re.sub(r"_+", "_", slug).strip("_")
    return slug[:max_len] or "untitled"


def _find_plugin_dir(plugin: str) -> Path | None:
    if "/" in plugin or "\\" in plugin or plugin.startswith("."):
        return None
    for tier in ("private", "common"):
        candidate = PLUGIN_ROOT / tier / plugin
        if candidate.is_dir():
            return candidate
    return None


def _resolve_literature_docs(doc_ids: list[str]) -> tuple[list[dict], list[str]]:
    """Resolve literature doc_id to catalog metadata and absolute document paths."""
    wanted = {doc_id for doc_id in doc_ids if doc_id}
    if not wanted or not LITERATURE_CATALOG_ROOT.exists():
        return [], sorted(wanted)

    found: dict[str, dict] = {}
    for csv_path in sorted(LITERATURE_CATALOG_ROOT.glob("**/*.csv")):
        try:
            with csv_path.open("r", encoding="utf-8", newline="") as fh:
                for row in csv.DictReader(fh):
                    doc_id = str(row.get("doc_id", "")).strip()
                    if doc_id not in wanted or doc_id in found:
                        continue
                    rel_file = str(row.get("file_path", "")).strip()
                    abs_path = (LITERATURE_DOCS_ROOT / rel_file).resolve() if rel_file else None
                    found[doc_id] = {
                        "doc_id": doc_id,
                        "title": row.get("title", "") or "",
                        "author": row.get("author", "") or "",
                        "institution": row.get("institution", "") or "",
                        "publish_date": row.get("publish_date", "") or "",
                        "file_path": rel_file,
                        "abs_path": str(abs_path) if abs_path and abs_path.exists() else "",
                        "catalog": str(csv_path.relative_to(PROJECT_ROOT)),
                    }
        except OSError:
            continue

    missing = sorted(wanted - set(found))
    ordered = [found[doc_id] for doc_id in doc_ids if doc_id in found]
    return ordered, missing


def _format_literature_source_context(docs: list[dict], missing: list[str]) -> str:
    if not docs and not missing:
        return ""
    lines = ["## 后端解析的文献路径"]
    for idx, doc in enumerate(docs, start=1):
        lines.extend([
            f"{idx}. {doc.get('title') or doc.get('doc_id')}",
            f"   - doc_id: `{doc.get('doc_id', '')}`",
            f"   - catalog: `{doc.get('catalog', '')}`",
            f"   - file_path: `{doc.get('file_path', '')}`",
            f"   - abs_path: `{doc.get('abs_path') or '(文件未找到)'}`",
        ])
    if missing:
        lines.append(f"- 未在 catalog 中解析到的 doc_id: {', '.join(missing)}")
    return "\n".join(lines)


def _plugin_skill_flow(plugin_dir: Path, plugin_name: str) -> list[str]:
    marketplace = plugin_dir / "marketplace.json"
    if not marketplace.exists():
        return [
            f"/{plugin_name}:spec",
            f"/{plugin_name}:construct",
            f"/{plugin_name}:backtest",
            f"/{plugin_name}:align",
            f"/{plugin_name}:standard",
            f"/{plugin_name}:experience",
        ]
    try:
        meta = json.loads(marketplace.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return []
    skills = meta.get("skills") or []
    result = []
    for skill in skills:
        name = skill if isinstance(skill, str) else skill.get("name")
        if name:
            result.append(f"/{plugin_name}:{name}")
    return result


def _build_research_prompt_instruction(
    *,
    plugin: str,
    plugin_dir: Path,
    source_type: str,
    docs: list[dict],
    missing_docs: list[str],
    report_description: str,
    text_description: str,
) -> str:
    skill_flow = _plugin_skill_flow(plugin_dir, plugin)
    source_context = _format_literature_source_context(docs, missing_docs)
    if source_type == "upload" and report_description.strip():
        source_context = f"{source_context}\n\n## 用户补充报告描述\n{report_description.strip()}".strip()
    if source_type == "text":
        source_context = f"## 用户文本描述\n{text_description.strip() or '(空)'}"

    return textwrap.dedent(
        f"""\
        你是 AlchemistQuantHub (AQH) 的因子研究初始化助手。

        现在需要为 Web `/factor/init` 第三步生成一份"交给长流程 agent 执行"的 Prompt。
        这份 Prompt 会被研究员人工审核/修改后, 再派发给 Claude Code worktree。

        请根据材料动态生成, 不要复读模板。Prompt 必须具体、可执行、可追溯。

        已选择的研究方法:
        - plugin: `{plugin}`
        - plugin_dir: `{plugin_dir.relative_to(PROJECT_ROOT)}`
        - source_type: `{source_type}`
        - 建议 skill 顺序: {", ".join(skill_flow) if skill_flow else "(按 plugin 文档判断)"}

        来源材料:
        {source_context or "(无结构化材料, 请基于用户描述生成)"}

        生成要求:
        1. 不要提前指定 factor_name; 命名应由 `{plugin}:spec` 基于材料提炼, 必要时 AskUserQuestion。
        2. 明确要求研究目录写入 `manifest.json`, 且 `pipeline_method.plugin` = `{plugin}`。
        3. 研究进度通过 StateIndex 自动追踪, 无需手动同步索引文件。
        4. 明确平台约束: 输入只能来自 `.data/matrix` / `.data/cache` / standard 产物; 最终只能落 `factor.standard`。
        5. 明确流程: spec → construct → backtest → align → standard → experience, 但表述要结合材料来源动态改写。
        6. 对报告池/上传报告, 要要求先粗读报告并提炼核心因子定义、参数、样本、评价锚点。
        7. 对纯文本描述, 要要求先把文本转化为可审计 SPEC, 歧义点停止询问。
        8. 只输出最终 Prompt 正文, 不要输出解释、不要 markdown 代码块。
        """
    )


def _fallback_research_prompt(
    *,
    plugin: str,
    plugin_dir: Path,
    source_type: str,
    docs: list[dict],
    missing_docs: list[str],
    report_description: str,
    text_description: str,
) -> str:
    skill_flow = "\n".join(f"{idx + 1}. {cmd}" for idx, cmd in enumerate(_plugin_skill_flow(plugin_dir, plugin)))
    source_context = _format_literature_source_context(docs, missing_docs)
    if source_type == "upload" and report_description.strip():
        source_context = f"{source_context}\n\n## 用户补充报告描述\n{report_description.strip()}".strip()
    if source_type == "text":
        source_context = f"## 用户文本描述\n{text_description.strip() or '(空)'}"
    return textwrap.dedent(
        f"""\
        # 因子研究初始化

        ## 研究方法
        - plugin: `{plugin}`
        - plugin_dir: `{plugin_dir.relative_to(PROJECT_ROOT)}`

        ## 来源材料
        {source_context or "(无结构化材料)"}

        ## 执行要求
        请按所选 plugin 推进因子研究, 因子命名由 `{plugin}:spec` 基于材料提炼, 必要时先询问用户。

        建议流程:
        {skill_flow or f"1. /{plugin}:spec\n2. /{plugin}:construct\n3. /{plugin}:backtest\n4. /{plugin}:align\n5. /{plugin}:standard\n6. /{plugin}:experience"}

        ## 平台约束
        1. 研究目录必须写入 `manifest.json`, 并在 `pipeline_method.plugin` 记录 `{plugin}`。
        2. 研究进度通过 StateIndex 自动追踪, Web 研究列表按 pipeline 展示进度。
        3. 输入只能消费 `.data/matrix`、`.data/cache` 或已 standard 的平台产物。
        4. 中间研究过程可以开放, 但最终产物只能是标准 `factor.standard`。
        5. 任何 SPEC 参数或报告复现歧义都先停下来询问用户, 不自行假设。
        6. 完成 forward 后必须执行 align, 最后用 standard skill 入库, 并沉淀 experience。

        开始执行。
        """
    )


class ResearchPromptRequest(BaseModel):
    plugin: str
    source_type: str = "text"
    doc_ids: list[str] = Field(default_factory=list)
    report_description: str = ""
    text_description: str = ""
    model: str = "sonnet"


class ResearchPromptResponse(BaseModel):
    prompt: str
    llm_ok: bool
    model: str
    fallback_reason: str = ""


class ResearchInitDispatchRequest(BaseModel):
    plugin: str
    prompt: str
    source_type: str = "text"
    factor_name: str | None = None
    doc_ids: list[str] = Field(default_factory=list)
    model: str = "opus"
    base_branch: str = "main"


class ResearchInitDispatchResponse(BaseModel):
    task_id: str
    pid: int
    session_id: str
    worktree: str
    branch: str
    log_file: str
    resume_command: str
    resume_hint: str


@router.post("/research-init/build-prompt", response_model=ResearchPromptResponse)
async def research_init_build_prompt(body: ResearchPromptRequest):
    """Use agent to generate the editable factor research prompt; fallback to static text."""
    plugin = body.plugin.strip()
    if not plugin:
        raise HTTPException(400, "plugin 不能为空")
    if not plugin.startswith("auto-factor-"):
        raise HTTPException(400, "factor init 只能选择 auto-factor-* 研究方法")
    plugin_dir = _find_plugin_dir(plugin)
    if plugin_dir is None:
        raise HTTPException(404, f"plugin not found: {plugin}")

    docs, missing_docs = _resolve_literature_docs(body.doc_ids)
    fallback = _fallback_research_prompt(
        plugin=plugin,
        plugin_dir=plugin_dir,
        source_type=body.source_type,
        docs=docs,
        missing_docs=missing_docs,
        report_description=body.report_description,
        text_description=body.text_description,
    )
    instruction = _build_research_prompt_instruction(
        plugin=plugin,
        plugin_dir=plugin_dir,
        source_type=body.source_type,
        docs=docs,
        missing_docs=missing_docs,
        report_description=body.report_description,
        text_description=body.text_description,
    )

    try:
        proc = _subprocess.run(
            [
                CLAUDE_CLI, "--model", body.model, "-p", instruction,
                "--output-format", "json",
                "--no-session-persistence",
                "--permission-mode", "default",
            ],
            cwd=str(PROJECT_ROOT),
            capture_output=True,
            text=True,
            timeout=120,
        )
    except FileNotFoundError:
        return ResearchPromptResponse(
            prompt=fallback,
            llm_ok=False,
            model=body.model,
            fallback_reason=f"claude CLI 未找到 ({CLAUDE_CLI})",
        )
    except _subprocess.TimeoutExpired:
        return ResearchPromptResponse(
            prompt=fallback,
            llm_ok=False,
            model=body.model,
            fallback_reason="agent 生成 Prompt 超时, 已回退到保底 Prompt",
        )

    if proc.returncode != 0:
        return ResearchPromptResponse(
            prompt=fallback,
            llm_ok=False,
            model=body.model,
            fallback_reason=proc.stderr.strip() or "agent 生成 Prompt 失败, 已回退到保底 Prompt",
        )

    try:
        wrapper = json.loads(proc.stdout)
        prompt = str(wrapper.get("result", "")).strip()
    except json.JSONDecodeError:
        prompt = proc.stdout.strip()

    if not prompt:
        return ResearchPromptResponse(
            prompt=fallback,
            llm_ok=False,
            model=body.model,
            fallback_reason="agent 返回空 Prompt, 已回退到保底 Prompt",
        )
    return ResearchPromptResponse(prompt=prompt, llm_ok=True, model=body.model)


@router.post("/research-init/dispatch", response_model=ResearchInitDispatchResponse)
async def research_init_dispatch(body: ResearchInitDispatchRequest):
    """Dispatch factor research init prompt to a detached Claude Code worktree."""
    plugin = body.plugin.strip()
    if not plugin:
        raise HTTPException(400, "plugin 不能为空")
    if not plugin.startswith("auto-factor-"):
        raise HTTPException(400, "factor init 只能选择 auto-factor-* 研究方法")
    plugin_dir = _find_plugin_dir(plugin)
    if plugin_dir is None:
        raise HTTPException(404, f"plugin not found: {plugin}")
    if not body.prompt.strip():
        raise HTTPException(400, "prompt 不能为空")

    docs, missing_docs = _resolve_literature_docs(body.doc_ids)
    source_context = _format_literature_source_context(docs, missing_docs)
    factor_slug = _slugify_research_init(body.factor_name or plugin)
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    nonce = _uuid.uuid4().hex[:6]
    task_id = f"factor-init-{factor_slug[:18]}-{ts}-{nonce}"
    branch = f"claude/{task_id}"
    worktree_path = WORKTREES_ROOT / task_id
    session_id = str(_uuid.uuid4())

    WORKTREES_ROOT.mkdir(parents=True, exist_ok=True)

    try:
        _subprocess.run(
            ["git", "-C", str(PROJECT_ROOT), "worktree", "add", "-b", branch,
             str(worktree_path), body.base_branch],
            check=True, capture_output=True, text=True,
        )
    except _subprocess.CalledProcessError as exc:
        try:
            _subprocess.run(
                ["git", "-C", str(PROJECT_ROOT), "worktree", "add", "-b", branch,
                 str(worktree_path), "HEAD"],
                check=True, capture_output=True, text=True,
            )
        except _subprocess.CalledProcessError as fallback_exc:
            raise HTTPException(
                500,
                f"git worktree add failed: {fallback_exc.stderr or exc.stderr or 'unknown'}",
            ) from fallback_exc

    # gitignore 共享资产 symlink — 与 .data/.venv 同理, 避免 session 结束后手动迁移
    for shared_dir in ("factor/research", "strategy/research", "model/research"):
        src = PROJECT_ROOT / shared_dir
        dst = worktree_path / shared_dir
        if src.exists() and not dst.exists():
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.symlink_to(src)

    full_prompt = textwrap.dedent(
        f"""\
        # AQH Web 因子初始化派发

        - 入口: `/factor/init`
        - 研究方法 plugin: `{plugin}`
        - plugin_dir: `{plugin_dir.relative_to(PROJECT_ROOT)}`
        - source_type: `{body.source_type}`
        - factor_name: `{body.factor_name or '(待研究过程命名)'}`
        - worktree: `{worktree_path}`

        请在当前 worktree 内按用户确认的 Prompt 执行, 不要回写主仓库工作区。
        若需要读取上传/报告池文件, 优先使用下方后端解析出的 `abs_path`。

        {source_context}

        ---

        {body.prompt.strip()}
        """
    )

    log_file = worktree_path / ".claude-session.log"
    log_fh = open(log_file, "w", encoding="utf-8")
    cmd = [
        CLAUDE_CLI,
        "--model", body.model,
        "--session-id", session_id,
        "--permission-mode", "acceptEdits",
        "--output-format", "stream-json",
        "--verbose",
        "-p", full_prompt,
    ]
    try:
        proc = _subprocess.Popen(
            cmd,
            cwd=str(worktree_path),
            stdout=log_fh,
            stderr=_subprocess.STDOUT,
            stdin=_subprocess.DEVNULL,
            start_new_session=True,
        )
    except FileNotFoundError as exc:
        log_fh.close()
        raise HTTPException(500, f"claude CLI 未找到 ({CLAUDE_CLI})") from exc

    dispatch_file = worktree_path / ".aqh-dispatch.json"
    try:
        dispatch_file.write_text(
            json.dumps(
                {
                    "task_id": task_id,
                    "plugin": plugin,
                    "source_type": body.source_type,
                    "factor_name": body.factor_name,
                    "doc_ids": body.doc_ids,
                    "resolved_docs": docs,
                    "missing_docs": missing_docs,
                    "session_id": session_id,
                    "pid": proc.pid,
                    "model": body.model,
                    "branch": branch,
                    "started_at": datetime.now().isoformat(timespec="seconds"),
                    "cmd": " ".join(shlex.quote(c) for c in cmd[:-1]) + " -p <prompt>",
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
    except OSError:
        pass

    resume_command = f"claude --resume {session_id}"
    resume_hint = (
        f"在 Claude Code 中: cd {worktree_path} && {resume_command}; "
        f"或直接打开 app, /resume 后选择匹配的 session"
    )
    return ResearchInitDispatchResponse(
        task_id=task_id,
        pid=proc.pid,
        session_id=session_id,
        worktree=str(worktree_path),
        branch=branch,
        log_file=str(log_file),
        resume_command=resume_command,
        resume_hint=resume_hint,
    )


def _describe_factor_topology(factor_code: str) -> str:
    """把当前因子的拓扑+数据状态串成文本, 返回给 run 派发响应.

    Returns:
        多行 markdown 文本: 因子元 / matrix 依赖 / 每个 matrix 文件存在性与时间范围 / cache 现状
    """
    factors = _list_standard_factors()
    match = next((f for f in factors if f.get("factor_code", "").upper() == factor_code.upper()), None)
    if not match:
        return f"(因子 {factor_code} 不在 StateIndex)"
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
    from quant_core.state_index import query as sq
    cache_entity = sq.get_entity("factor_standard", match.get("factor_code", "").upper())
    if cache_entity and cache_entity.get("last_date"):
        lines.append(f"- StateIndex: last_date={cache_entity['last_date']}, "
                     f"last_run_mode={cache_entity.get('last_run_mode', '?')}, "
                     f"run_count={cache_entity.get('run_count', 0)}")
    else:
        lines.append("- (StateIndex 无运行记录 — cache 未初始化)")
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


def _run_terminal_visible(state: dict) -> bool:
    """终态 run 只作为短时回执展示, 避免旧失败状态冒充当前事实."""
    ts = state.get("finished_at") or state.get("started_at") or ""
    if not ts:
        return True
    try:
        dt = datetime.fromisoformat(ts)
    except ValueError:
        return True
    return (datetime.now() - dt).total_seconds() <= RUN_TERMINAL_VISIBLE_SECONDS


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
    """返回该因子的活跃 / 最近短时终态 run 完整 state.

    用于前端在切换因子 / 刷新页面时恢复进度条:
      - 所有候选 running 先做 PID 探活 reconcile (ghost → failed)
      - reconcile 后还有 running 的 → 取最新 started_at
      - 否则只短时展示最近终态 run, 避免旧失败状态长期误导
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
    terminal = [c for c in candidates if c.get("status") != "running" and _run_terminal_visible(c)]
    pool = running if running else terminal
    if not pool:
        return {"run_id": None}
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
# Research Progress — auto-factor-replicate 8 阶段进度, 从 StateIndex 读取
# ─────────────────────────────────────────────────────────────────────────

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
    """从 StateIndex 读取 factor_research 实体."""
    from quant_core.state_index import query
    entities = query.list_entities("factor_research")
    out: dict[str, dict] = {}
    for e in entities:
        fc = e["entity_code"].upper()
        entry = {
            "factor_code": e["entity_code"],
            "factor_name": e.get("display_name", ""),
            "author": e.get("author", ""),
            "path": e.get("source_path", ""),
        }
        out[fc] = entry
        path = (e.get("source_path") or "").rstrip("/")
        if path:
            out[path] = entry
            out[path.replace("/", "::")] = entry
    return out


def _derive_progress_from_scan(factor_item: dict) -> dict:
    """StateIndex 未命中时, 从 _scan_research_factors 推导出 8 阶段状态.

    字符串值: completed / pending / skipped / in_progress / partial / failed.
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

    数据源优先级: StateIndex (factor_research 实体) → _scan_research_factors 推导.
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
