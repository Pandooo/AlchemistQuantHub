"""factor router — 因子页 API

读取真实平台数据: StateIndex + factor.py + operators/*.md + matrix/*.parquet + research/
"""
from __future__ import annotations

import ast
import asyncio
import csv
import json
import math
import re
import signal
import shlex
import sys
import textwrap
import threading
import time
from datetime import datetime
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
from web.backend.storage.agent_training_monitor import (
    training_head_text_snapshot,
    training_monitor_snapshot,
    training_prompt_catalog_snapshot,
)
from web.backend.storage.agent_training_monitor_v4 import (
    training_monitor_snapshot_v4,
    training_v4_call_detail,
)

router = APIRouter(tags=["factor"])


class SaveCodePayload(BaseModel):
    code: str

from quant_core.factor.analysis_store import (
    AnalysisCell,
    decode_cell,
    factor_analysis_dir,
    is_cell_name,
)
from quant_core.runtime.paths import data_root, factor_analysis_root, factor_code_root, factor_result_root

PROJECT_ROOT = Path(__file__).resolve().parents[3]
STANDARD_DIR = factor_code_root()      # settings paths.factor.code 派生
RESEARCH_DIR = PROJECT_ROOT / "factor"  # 一级目录即 research (author 直隔离)
OPERATORS_DIR = PROJECT_ROOT / "quant_core" / "factor" / "ops" / "operators"
MATRIX_DIR = data_root() / "matrix"
CACHE_ROOT = factor_result_root()      # settings paths.factor.result 派生
ANALYSIS_ROOT = factor_analysis_root() # settings paths.factor.analysis 派生 (参数网格回测缓存)


def _rel_display(path: Path) -> str:
    """展示用路径: 项目根内 → 相对路径; 根外 (paths.* 配绝对路径数据池) → 绝对路径。"""
    try:
        return str(Path(path).relative_to(PROJECT_ROOT))
    except ValueError:
        return str(path)


def _list_standard_factors() -> list[dict]:
    """从 StateIndex 读取 factor_standard 实体列表."""
    from quant_core.state_index import query
    entities = query.list_entities("factor_standard", with_deps=True, active_only=True)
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
    entity = query.get_entity("factor_standard", factor_code.upper(), active_only=True)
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
        "path": _rel_display(final_fp),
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
    config_path = data_root() / "web_cache" / "factor_test_config.json"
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

            # has_standard: 扫 code 域看是否有同名因子目录 (任何 category 下)
            has_standard = False
            standard_dir = STANDARD_DIR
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

            rel_path = _rel_display(factor_dir)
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
    """Scan factor/<author>/ for all research factors."""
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


@router.get("/research-detail/{factor_name}/training-monitor")
async def research_training_monitor(factor_name: str):
    """读取市场研究 Agent 专项的完整训练监控；不触发训练或写入。"""
    match = _find_research_factor(factor_name)
    if not match:
        raise HTTPException(status_code=404, detail="research factor 不存在")
    if match.get("name") != "agent_market_research_training":
        raise HTTPException(status_code=404, detail="该研究专项没有训练监控页面")
    try:
        return training_monitor_snapshot()
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.get("/research-detail/{factor_name}/training-monitor/head-texts")
async def research_training_head_texts(
    factor_name: str,
    epoch: int,
    phase: str,
    window_id: str,
):
    """按需读取单窗口 V3 Alpha 报告/Beta 矛盾或 V2 头原文。"""
    match = _find_research_factor(factor_name)
    if not match:
        raise HTTPException(status_code=404, detail="research factor 不存在")
    if match.get("name") != "agent_market_research_training":
        raise HTTPException(status_code=404, detail="该研究专项没有训练监控页面")
    try:
        return training_head_text_snapshot(
            epoch=epoch,
            phase=phase,
            window_id=window_id,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/research-detail/{factor_name}/training-monitor/prompts")
async def research_training_prompts(factor_name: str):
    """按需读取 V3 的 13 Forward + 13 Backward 完整系统 Prompt。"""
    match = _find_research_factor(factor_name)
    if not match:
        raise HTTPException(status_code=404, detail="research factor 不存在")
    if match.get("name") != "agent_market_research_training":
        raise HTTPException(status_code=404, detail="该研究专项没有训练监控页面")
    try:
        return training_prompt_catalog_snapshot()
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/research-detail/{factor_name}/training-monitor-v4")
async def research_training_monitor_v4(factor_name: str):
    """读取市场研究 Agent v4 Skill Bundle 网络的只读监控快照；不触发训练或写入。"""
    match = _find_research_factor(factor_name)
    if not match:
        raise HTTPException(status_code=404, detail="research factor 不存在")
    if match.get("name") != "agent_market_research_training":
        raise HTTPException(status_code=404, detail="该研究专项没有训练监控页面")
    try:
        return training_monitor_snapshot_v4()
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.get("/research-detail/{factor_name}/training-monitor-v4/call")
async def research_training_monitor_v4_call(factor_name: str, scope: str, identity_hash: str):
    """按需读取单次 v4 成功 activation 的完整 input(request) / output(payload) 与修复历史。"""
    match = _find_research_factor(factor_name)
    if not match:
        raise HTTPException(status_code=404, detail="research factor 不存在")
    if match.get("name") != "agent_market_research_training":
        raise HTTPException(status_code=404, detail="该研究专项没有训练监控页面")
    try:
        return training_v4_call_detail(scope=scope, identity_hash=identity_hash)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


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
    """保存 research 因子代码 — 覆写 factor/<user>/<name>/exploration/factor.py.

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
    entity = query.get_entity("factor_standard", factor_code.upper(), active_only=True)
    if entity is None:
        entity = query.get_entity("factor_standard", factor_code.lower(), active_only=True)
    if entity is None:
        raise HTTPException(status_code=404, detail=f"standard factor not found: {factor_code}")
    sp = entity.get("source_path", "")
    dependencies = entity.get("dependencies", []) or []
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
        "matrix_inputs": [
            {"field": d["dep_code"], "window": d.get("window")}
            for d in dependencies
            if d.get("dep_type") == "matrix"
        ],
        "upstream_factor_codes": [
            str(d["dep_code"]).upper()
            for d in dependencies
            if d.get("dep_type") == "factor"
        ],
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


def _rebase_nav_frame(df, columns: list[str | int] | None = None):
    if df is None or df.empty:
        return df
    out = df.copy()
    target_cols = columns or list(out.columns)
    for col in target_cols:
        if col not in out.columns:
            continue
        series = out[col].dropna()
        if series.empty:
            continue
        base = _finite(series.iloc[0])
        if base is None or abs(base) <= 1e-12:
            continue
        out[col] = out[col] / base
    return out


def _drawdown_frame_from_nav(df, columns: list[str | int]):
    if df is None or df.empty:
        return df
    out = df.iloc[:, 0:0].copy()
    for col in columns:
        if col not in df.columns:
            continue
        series = df[col].dropna()
        if series.empty:
            continue
        out[col.replace("_nav", "_drawdown") if isinstance(col, str) else col] = series / series.cummax() - 1.0
    return out


def _standard_cache_dir_for(factor_code: str) -> tuple[Path, dict]:
    meta = _standard_entity_for(factor_code)
    name = str(meta.get("name") or factor_code.lower())
    category = str(meta.get("category") or meta.get("style") or "other")
    cache_dir = CACHE_ROOT / category / name
    if not ((cache_dir / "score.parquet").exists() or any(cache_dir.glob("*/score.parquet"))):
        candidates = [
            p for p in CACHE_ROOT.glob(f"*/{name}")
            if (p / "score.parquet").exists() or any(p.glob("*/score.parquet"))
        ]
        if candidates:
            cache_dir = candidates[0]
        else:
            raise HTTPException(
                status_code=404,
                detail=f"{factor_code} 缺少标准缓存 score.parquet: {_rel_display(cache_dir)}",
            )
    return cache_dir, meta


def _score_cache_dir_for_report(cache_dir: Path, factor_code: str) -> Path:
    if (cache_dir / "score.parquet").exists():
        return cache_dir
    candidate = cache_dir / factor_code.upper()
    if (candidate / "score.parquet").exists():
        return candidate
    candidates = sorted(p for p in cache_dir.iterdir() if p.is_dir() and (p / "score.parquet").exists()) if cache_dir.exists() else []
    if len(candidates) == 1:
        return candidates[0]
    raise HTTPException(
        status_code=404,
        detail=(
            f"{factor_code} 缺少唯一的标准 score cache；请先通过 factor_standard pipeline 初始化，"
            "多 Factor 类包需选择具体 factor_code。"
        ),
    )


def _analysis_cells_for_cache(cache_dir: Path) -> list[dict]:
    """List available score analysis cells under standard and legacy cache layouts."""
    cells: list[dict] = []
    analysis_roots = sorted(p for p in cache_dir.glob("analysis*") if p.is_dir())
    for analysis in analysis_roots:
        for pool_dir in sorted(p for p in analysis.iterdir() if p.is_dir()):
            for mode_dir in sorted(p for p in pool_dir.iterdir() if p.is_dir()):
                for out_dir in sorted(p for p in mode_dir.iterdir() if p.is_dir()):
                    m = re.match(r"rebalance_(\d+)d$", out_dir.name)
                    if not m:
                        continue
                    params = _read_json_file(out_dir / "params.json", {})
                    groups = _finite(params.get("groups") or params.get("n_groups"))
                    if (out_dir / "long_nav.parquet").exists() or (out_dir / "summary.json").exists():
                        cells.append({
                            "layout": "analysis",
                            "analysis_name": analysis.name,
                            "pool": pool_dir.name,
                            "preprocess_mode": mode_dir.name,
                            "rebalance_period": int(m.group(1)),
                            "groups": int(groups) if groups is not None else None,
                            "path": out_dir,
                        })
    for out_dir in sorted(cache_dir.glob("analysis_*d_*g")):
        m = re.match(r"analysis_(\d+)d_(\d+)g$", out_dir.name)
        if not m:
            continue
        cells.append({
            "layout": "legacy",
            "analysis_name": out_dir.name,
            "pool": "legacy",
            "preprocess_mode": "raw",
            "rebalance_period": int(m.group(1)),
            "groups": int(m.group(2)),
            "path": out_dir,
        })
    return cells


def _grid_cells_for_factor(category: str, name: str) -> list[dict]:
    """扫描 analysis 域参数网格 cell (扁平命名, 见 quant_core.factor.analysis_store)."""
    cells: list[dict] = []
    grid_dir = factor_analysis_dir(category, name)
    if not grid_dir.exists():
        return cells
    for cell_dir in sorted(p for p in grid_dir.iterdir() if p.is_dir() and is_cell_name(p.name)):
        if not (cell_dir / "group_nav.parquet").exists():
            continue
        try:
            params = decode_cell(cell_dir.name)
        except ValueError:
            continue
        try:
            forward = int(params.get("forward", 0))
            groups = int(params["groups"]) if params.get("groups") else None
        except (TypeError, ValueError):
            continue
        rebalance_mode = params.get("rebalance_mode", "fixed_interval")
        if forward <= 0 and rebalance_mode != "month_end":
            continue
        cells.append({
            "layout": "grid",
            "analysis_name": "analysis",
            "pool": params.get("universe", "all_market"),
            "preprocess_mode": params.get("type", "raw"),
            "rebalance_period": forward,
            "rebalance_mode": rebalance_mode,
            "groups": groups,
            "path": cell_dir,
        })
    return cells


def _all_cells_for_factor(meta: dict, cache_dir: Path | None) -> list[dict]:
    """合并 analysis 域 grid cells (优先) 与 result 域旧布局 cells."""
    category = str(meta.get("category") or meta.get("style") or "other").lower()
    name = str(meta.get("name") or str(meta.get("factor_code", "")).lower())
    cells = _grid_cells_for_factor(category, name)
    if cache_dir is not None:
        cells.extend(_analysis_cells_for_cache(cache_dir))
    return cells


def _select_analysis_cell_from_cells(
    cells: list[dict],
    *,
    rebalance_period: int,
    groups: int,
    pool: str | None,
    preprocess_mode: str | None,
    analysis_name: str | None,
) -> dict | None:
    if not cells:
        return None

    desired_pool = (pool or "all_market").strip()
    desired_mode = (preprocess_mode or "raw").strip()
    desired_analysis = (analysis_name or "analysis").strip()
    desired_groups = int(groups)

    same_period = [cell for cell in cells if int(cell["rebalance_period"]) == int(rebalance_period)]
    if same_period:
        same_group = [
            cell for cell in same_period
            if (
                (cell.get("groups") is not None and int(cell["groups"]) == desired_groups)
                or (cell.get("groups") is None and desired_groups == 20)
            )
        ]
        if not same_group:
            return None
        cells = same_group

    def score(cell: dict) -> tuple[int, int, int, int, int, int]:
        period_hit = int(cell["rebalance_period"] == int(rebalance_period))
        cell_groups = cell.get("groups")
        group_score = 1 if cell_groups is None else int(int(cell_groups) == desired_groups) * 2
        analysis_hit = int(cell["analysis_name"] == desired_analysis)
        pool_hit = int(cell["pool"] == desired_pool)
        mode_hit = int(cell["preprocess_mode"] == desired_mode)
        legacy_ok = int(cell["layout"] == "legacy" and desired_pool in {"", "all_market", "legacy"})
        return (period_hit, group_score, analysis_hit, pool_hit or legacy_ok, mode_hit, int(cell["layout"] in ("analysis", "grid")))

    best = sorted(cells, key=score, reverse=True)[0]
    if best["rebalance_period"] != int(rebalance_period):
        exact_period = [cell for cell in cells if int(cell["rebalance_period"]) == int(rebalance_period)]
        if exact_period:
            best = sorted(exact_period, key=score, reverse=True)[0]
    return best


def _exact_cell_match(
    cells: list[dict],
    *,
    pool: str,
    preprocess_mode: str,
    rebalance_period: int,
    groups: int,
    rebalance_mode: str = "month_end",
) -> dict | None:
    """结构参数五元组在 grid/analysis 布局中的精确命中 (按需计算的 miss 判定)。"""
    for cell in cells:
        if cell["layout"] not in ("grid", "analysis"):
            continue
        if (
            str(cell["pool"]) == pool
            and str(cell["preprocess_mode"]) == preprocess_mode
            and int(cell["rebalance_period"]) == int(rebalance_period)
            and _cell_group(cell) == int(groups)
            and str(cell.get("rebalance_mode", "fixed_interval")) == rebalance_mode
        ):
            return cell
    return None


# ── 按需实时计算 (用户选中未缓存参数集时, 单 cell 同步构建) ──
# 共享面板按 (start, end) 窗口缓存最近一份 (全市场面板约数百 MB, 只留一窗口);
# per-cell 锁防止同一参数集并发重算。
_ONDEMAND_STATE: dict = {"window": None, "panels": None}
_ONDEMAND_PANELS_LOCK = threading.Lock()
_CELL_BUILD_LOCKS: dict[str, threading.Lock] = {}
_CELL_BUILD_GUARD = threading.Lock()

ON_DEMAND_TYPES = ("raw", "neutralized")
ON_DEMAND_FORWARD_RANGE = (1, 120)
ON_DEMAND_GROUPS_RANGE = (2, 50)
ON_DEMAND_DEFAULT_START = "2026-01-01"  # 与 analysis_grid 首批 YTD 跑批窗口一致


def _on_demand_reject_reason(
    pool: str, preprocess_mode: str, rebalance_period: int, groups: int, rebalance_mode: str = "month_end",
) -> str | None:
    """返回 None 表示该参数集可按需构建, 否则给出拒绝理由。"""
    from quant_core.factor.analysis_build import supported_universes

    if pool not in supported_universes():
        return f"universe {pool!r} 本地无成分 matrix (支持: {', '.join(supported_universes())})"
    if preprocess_mode not in ON_DEMAND_TYPES:
        return f"处理口径 {preprocess_mode!r} 不支持 (raw / neutralized)"
    if rebalance_mode not in ("month_end", "fixed_interval"):
        return f"调仓模式 {rebalance_mode!r} 不支持 (month_end / fixed_interval)"
    if rebalance_mode == "fixed_interval" and not (ON_DEMAND_FORWARD_RANGE[0] <= int(rebalance_period) <= ON_DEMAND_FORWARD_RANGE[1]):
        return f"窗口期 {rebalance_period} 超出范围 {ON_DEMAND_FORWARD_RANGE}"
    if not (ON_DEMAND_GROUPS_RANGE[0] <= int(groups) <= ON_DEMAND_GROUPS_RANGE[1]):
        return f"分组数 {groups} 超出范围 {ON_DEMAND_GROUPS_RANGE}"
    return None


def _ondemand_shared_panels(start: str, end: str) -> dict:
    """共享面板缓存 (最近一个窗口); 持锁加载, 并发请求等待同一份。"""
    from quant_core.factor.analysis_build import load_shared_panels

    key = (start, end)
    with _ONDEMAND_PANELS_LOCK:
        if _ONDEMAND_STATE["window"] != key or _ONDEMAND_STATE["panels"] is None:
            _ONDEMAND_STATE["panels"] = load_shared_panels(start, end)
            _ONDEMAND_STATE["window"] = key
        return _ONDEMAND_STATE["panels"]


def _cell_build_lock(key: str) -> threading.Lock:
    with _CELL_BUILD_GUARD:
        return _CELL_BUILD_LOCKS.setdefault(key, threading.Lock())


def _cell_long_methods(out_dir: Path) -> set[str]:
    """cell 产物中已包含的多头口径 (long_nav.parquet 列名轻量探测)。"""
    path = out_dir / "long_nav.parquet"
    if not path.exists():
        return set()
    try:
        import pyarrow.parquet as pq

        cols = pq.read_schema(path).names
    except Exception:  # noqa: BLE001
        return set()
    return {str(c)[: -len("_long_nav")] for c in cols if str(c).endswith("_long_nav") and str(c) != "long_nav"}


def _build_cell_on_demand(
    meta: dict,
    cache_dir: Path,
    factor_code: str,
    cell: AnalysisCell,
    *,
    start: str,
    end: str,
    ensure_long_method: str | None = None,
    force: bool = False,
) -> Path:
    """同步构建单个 cell (跑在 asyncio.to_thread 上), 落标准 analysis 域目录。

    ensure_long_method: 已有 cell 缺该多头口径列时强制重建补齐 (引擎默认
    long_methods 集合扩展后旧 cell 的按需追平路径); 为 None 时按 meta 幂等跳过。
    force: 跳过幂等检查, 强制重算。
    """
    from quant_core.factor.analysis_build import build_factor_cell, should_skip_cell
    from quant_core.factor.backtest import _load_frame, _normalize_frame

    category = str(meta.get("category") or meta.get("style") or "other").lower()
    name = str(meta.get("name") or factor_code.lower())
    cell_dir = factor_analysis_dir(category, name) / cell.name
    score_path = cache_dir / "score.parquet"
    if not score_path.exists():
        raise FileNotFoundError(f"score 缺失: {score_path}")

    with _cell_build_lock(str(cell_dir)):
        score_mtime = score_path.stat().st_mtime
        if not force:
            skip = should_skip_cell(cell_dir, cell, start=start, end=end, score_mtime=score_mtime)
            if ensure_long_method:
                skip = skip and ensure_long_method in _cell_long_methods(cell_dir)
            if skip:
                return cell_dir
        score = _normalize_frame(_load_frame(score_path), "score")
        score_last_date = str(score.index.max())[:10] if len(score.index) else ""
        panels = _ondemand_shared_panels(start, end)
        build_factor_cell(
            score,
            cell,
            cell_dir,
            panels,
            factor_code=factor_code,
            start=start,
            end=end,
            score_mtime=score_mtime,
            score_last_date=score_last_date,
        )
    return cell_dir


def _shared_artifact_path(out_dir: Path, name: str) -> Path:
    """Resolve deduped analysis artifacts from period/mode/pool levels."""
    candidates = [
        out_dir / name,
        out_dir.parent / name,
        out_dir.parent.parent / name,
    ]
    for path in candidates:
        if path.exists():
            return path
    return out_dir / name


def _read_json_file(path: Path, default):
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return default


def _group_display_name(col) -> str:
    text = str(col)
    if text.upper().startswith("G"):
        return text.upper()
    try:
        return f"G{int(col) + 1}"
    except Exception:  # noqa: BLE001
        return str(col)


def _backtest_report_missing_detail(factor_code: str, out_dir: Path) -> str:
    try:
        rel = out_dir.relative_to(PROJECT_ROOT)
    except ValueError:
        rel = out_dir
    return (
        f"{factor_code} 缺少标准回测产物: {rel}。"
        "常见原因: score.parquet 缺失或实时计算不可用；可运行 "
        "`python -m data.pipeline.sources.factor_standard.analysis_grid "
        f"--start <YYYY-MM-DD> --factors {factor_code}` 生成参数网格缓存。"
    )


def _cell_group(cell: dict) -> int:
    """Existing expanded analysis dirs without a group marker are 20-group cells."""
    return int(cell.get("groups") or 20)


def _analysis_facets(cells: list[dict]) -> dict:
    return {
        "rebalance_periods": sorted({int(cell["rebalance_period"]) for cell in cells}),
        "rebalance_modes": sorted({str(cell.get("rebalance_mode", "fixed_interval")) for cell in cells}),
        "groups": sorted({_cell_group(cell) for cell in cells}, reverse=True),
        "pools": sorted({str(cell["pool"]) for cell in cells}),
        "preprocess_modes": sorted({str(cell["preprocess_mode"]) for cell in cells}),
    }


def _format_facet_values(values: list | tuple | set) -> str:
    return ", ".join(str(v) for v in values) if values else "-"


def _analysis_missing_detail(
    factor_code: str,
    cells: list[dict],
    out_dir: Path,
    *,
    rebalance_period: int,
    groups: int,
    pool: str,
    preprocess_mode: str,
) -> str:
    scoped = [
        cell for cell in cells
        if int(cell["rebalance_period"]) == int(rebalance_period)
        and str(cell["pool"]) == str(pool)
        and str(cell["preprocess_mode"]) == str(preprocess_mode)
    ]
    if scoped:
        available_groups = sorted({_cell_group(cell) for cell in scoped}, reverse=True)
        return (
            f"{factor_code} 暂无 {pool}/{preprocess_mode}/{rebalance_period}D/{groups}组 标准回测产物；"
            f"当前该口径已生成分组: {', '.join(str(g) for g in available_groups)}。"
            f"实时计算未能补齐该参数集；请切换到已有分组，或通过 analysis_grid 生成 {groups} 组产物。"
        )
    if cells:
        facets = _analysis_facets(cells)
        return (
            f"{factor_code} 暂无所选标准回测口径: {pool}/{preprocess_mode}/{rebalance_period}D/{groups}组；"
            f"可用窗口: {_format_facet_values(facets['rebalance_periods'])}，"
            f"可用分组: {_format_facet_values(facets['groups'])}，"
            f"可用 universe: {_format_facet_values(facets['pools'])}，"
            f"可用处理口径: {_format_facet_values(facets['preprocess_modes'])}。"
        )
    return _backtest_report_missing_detail(factor_code, out_dir)


@router.get("/detail/{factor_code}/backtest-report")
async def factor_backtest_report(
    factor_code: str,
    rebalance_mode: str = "month_end",
    rebalance_period: int = 20,
    groups: int = 20,
    pool: str = "all_market",
    preprocess_mode: str = "raw",
    analysis_name: str = "analysis",
    long_method: str = "group_top",
    label_horizon: str = "1y",
    start: str | None = None,
    end: str | None = None,
    force: bool = False,
):
    """Return standard factor report data from factor_standard artifacts only."""
    desired_rebalance_mode = (rebalance_mode or "month_end").strip()
    if desired_rebalance_mode == "fixed_interval" and int(rebalance_period) <= 0:
        raise HTTPException(status_code=400, detail="fixed_interval 模式 rebalance_period 必须为正整数")
    cell_forward = 0 if desired_rebalance_mode == "month_end" else int(rebalance_period)

    root_cache_dir, meta = _standard_cache_dir_for(factor_code)
    cache_dir = _score_cache_dir_for_report(root_cache_dir, factor_code)
    factor_cells = _all_cells_for_factor(meta, cache_dir)
    desired_pool = (pool or "all_market").strip()
    desired_mode = (preprocess_mode or "raw").strip()
    cell = _exact_cell_match(
        factor_cells,
        pool=desired_pool,
        preprocess_mode=desired_mode,
        rebalance_period=cell_forward,
        groups=int(groups),
        rebalance_mode=desired_rebalance_mode,
    )
    computed_on_demand = False
    on_demand_warning: str | None = None
    window_start = (start or ON_DEMAND_DEFAULT_START)[:10]
    window_end = (end or datetime.now().date().isoformat())[:10]
    if cell is None or force:
        reject = _on_demand_reject_reason(
            desired_pool, desired_mode, int(rebalance_period), int(groups), desired_rebalance_mode,
        )
        if reject is None:
            build_cell = AnalysisCell(
                universe=desired_pool,
                type=desired_mode,
                forward=cell_forward,
                groups=int(groups),
                rebalance_mode=desired_rebalance_mode,
            )
            try:
                await asyncio.to_thread(
                    _build_cell_on_demand,
                    meta,
                    cache_dir,
                    factor_code,
                    build_cell,
                    start=window_start,
                    end=window_end,
                    force=force,
                )
            except Exception as exc:  # noqa: BLE001
                raise HTTPException(
                    status_code=500,
                    detail=f"{factor_code} 参数集 {build_cell.name} 实时计算失败: {type(exc).__name__}: {exc}",
                ) from exc
            computed_on_demand = True
            factor_cells = _all_cells_for_factor(meta, cache_dir)
            cell = _exact_cell_match(
                factor_cells,
                pool=desired_pool,
                preprocess_mode=desired_mode,
                rebalance_period=cell_forward,
                groups=int(groups),
                rebalance_mode=desired_rebalance_mode,
            )
        else:
            on_demand_warning = f"所选参数集无法实时计算: {reject}；已回落展示最接近的已缓存口径。"
            cell = _select_analysis_cell_from_cells(
                factor_cells,
                rebalance_period=rebalance_period,
                groups=groups,
                pool=pool,
                preprocess_mode=preprocess_mode,
                analysis_name=analysis_name,
            )
    else:
        # cell 已缓存 → 检查是否需按需补齐: ① 请求窗口超出缓存窗口 (修改起止时间);
        # ② 缺所选多头口径列 (引擎 long_methods 集合扩展后旧 cell)。重建窗口只扩不缩。
        from quant_core.factor.analysis_build import read_cell_meta, resolve_build_window
        from quant_core.factor.backtest import DEFAULT_LONG_METHODS as ENGINE_LONG_METHODS

        cell_dir_path = Path(cell["path"])
        cell_meta_json = read_cell_meta(cell_dir_path)
        meta_start = str(cell_meta_json.get("start") or "")[:10]
        meta_end = str(cell_meta_json.get("end") or "")[:10]
        window_expand = bool(meta_start and window_start < meta_start) or bool(meta_end and window_end > meta_end)
        requested_long_q = str(long_method or "group_top").strip().lower() or "group_top"
        long_missing = (
            requested_long_q in ENGINE_LONG_METHODS
            and requested_long_q != "group_top"
            and requested_long_q not in _cell_long_methods(cell_dir_path)
        )
        if (
            cell["layout"] == "grid"
            and (window_expand or long_missing)
            and _on_demand_reject_reason(desired_pool, desired_mode, int(rebalance_period), int(groups), desired_rebalance_mode) is None
        ):
            build_start, build_end = resolve_build_window(cell_dir_path, window_start, window_end)
            try:
                await asyncio.to_thread(
                    _build_cell_on_demand,
                    meta,
                    cache_dir,
                    factor_code,
                    AnalysisCell(
                        universe=desired_pool,
                        type=desired_mode,
                        forward=cell_forward,
                        groups=int(groups),
                        rebalance_mode=desired_rebalance_mode,
                    ),
                    start=build_start,
                    end=build_end,
                    ensure_long_method=requested_long_q if long_missing else None,
                )
                computed_on_demand = True
                window_start, window_end = build_start, build_end
            except Exception as exc:  # noqa: BLE001
                reason = "扩展时间窗口" if window_expand else f"补齐多头口径 {requested_long_q}"
                on_demand_warning = f"{reason}失败 ({type(exc).__name__}: {exc})；已回落展示已缓存区间/口径。"
    out_dir = Path(cell["path"]) if cell is not None else cache_dir / analysis_name / pool / preprocess_mode / f"rebalance_{cell_forward}d"
    if cell is None or not out_dir.exists():
        raise HTTPException(
            status_code=404,
            detail=_analysis_missing_detail(
                factor_code,
                factor_cells,
                out_dir,
                rebalance_period=cell_forward,
                groups=int(groups),
                pool=pool,
                preprocess_mode=preprocess_mode,
            ),
        )

    required = ["long_nav.parquet", "group_nav.parquet", "ic_series.parquet", "coverage.parquet"]
    missing = [name for name in required if not _shared_artifact_path(out_dir, name).exists()]
    if missing:
        raise HTTPException(
            status_code=404,
            detail=f"{factor_code} 标准回测产物不完整: {missing}; 请重新派发 factor_standard run。",
        )

    long_df_raw = _slice_frame(_read_frame(out_dir / "long_nav.parquet"), start, end)
    group_navs_raw = _slice_frame(_read_frame(out_dir / "group_nav.parquet"), start, end)
    import pandas as pd

    group_summary = pd.read_parquet(out_dir / "group_summary.parquet") if (out_dir / "group_summary.parquet").exists() else None
    long_method_summary = (
        pd.read_parquet(out_dir / "long_method_summary.parquet")
        if (out_dir / "long_method_summary.parquet").exists()
        else None
    )
    ic_df = _slice_frame(_read_frame(out_dir / "ic_series.parquet"), start, end)
    cumulative_ic = _slice_frame(_read_frame(out_dir / "cumulative_ic.parquet"), start, end)
    coverage_df = _slice_frame(_read_frame(_shared_artifact_path(out_dir, "coverage.parquet")), start, end)
    period_labels = (
        pd.read_parquet(out_dir / "period_labels.parquet")
        if (out_dir / "period_labels.parquet").exists()
        else pd.DataFrame()
    )
    warnings = _read_json_file(out_dir / "warnings.json", [])
    summary_json = _read_json_file(out_dir / "summary.json", {})
    params = _read_json_file(out_dir / "params.json", {})

    if long_df_raw is None or long_df_raw.empty:
        raise HTTPException(status_code=404, detail="所选区间无标准回测净值序列")

    requested_long = str(long_method or "group_top").strip() or "group_top"
    available_long_methods = []
    if long_method_summary is not None and not long_method_summary.empty and "long_method" in long_method_summary.columns:
        available_long_methods = [str(v) for v in long_method_summary["long_method"].dropna().unique().tolist()]
    if not available_long_methods:
        available_long_methods = [
            col[:-9]
            for col in long_df_raw.columns
            if str(col).endswith("_long_nav") and str(col) not in {"long_nav"}
        ]
    if requested_long not in available_long_methods:
        requested_long = "group_top" if "group_top" in available_long_methods else (available_long_methods[0] if available_long_methods else "long")
    # 下拉选项 = 实际产物口径 ∪ 引擎默认集 (缺失项选中时按需重建补齐); fallback 判断仍基于实际产物
    from quant_core.factor.backtest import DEFAULT_LONG_METHODS as _ENGINE_LONGS

    def _long_sort_key(m: str) -> tuple[int, int]:
        return (0, 0) if m == "group_top" else (1, int(m[3:]) if m[3:].isdigit() else 9999)

    available_long_methods = sorted(set(available_long_methods) | set(_ENGINE_LONGS), key=_long_sort_key)

    long_nav_col = f"{requested_long}_long_nav" if f"{requested_long}_long_nav" in long_df_raw.columns else "long_nav"
    benchmark_nav_col = f"{requested_long}_benchmark_nav" if f"{requested_long}_benchmark_nav" in long_df_raw.columns else "benchmark_nav"
    relative_nav_col = f"{requested_long}_relative_nav" if f"{requested_long}_relative_nav" in long_df_raw.columns else "long_relative_nav"
    long_chart_cols = [long_nav_col, benchmark_nav_col, relative_nav_col]
    long_df = _rebase_nav_frame(long_df_raw, long_chart_cols)
    drawdown_df = _drawdown_frame_from_nav(long_df, [long_nav_col, relative_nav_col])
    long_series = _series_from_frame(
        long_df,
        long_chart_cols,
        {
            long_nav_col: f"{requested_long} 多头累计收益",
            benchmark_nav_col: "基准累计收益",
            relative_nav_col: "相对基准累计收益",
        },
    )
    for col, name in [
        (long_nav_col.replace("_nav", "_drawdown"), "多头回撤"),
        (relative_nav_col.replace("_nav", "_drawdown"), "相对基准回撤"),
    ]:
        s = _series_from_frame(drawdown_df, [col], {col: name})
        for item in s:
            item["yAxis"] = 1
            item["type"] = "area"
        long_series.extend(s)

    group_cols = list(group_navs_raw.columns) if group_navs_raw is not None else []
    group_navs = _rebase_nav_frame(group_navs_raw, group_cols)
    group_series = _series_from_frame(group_navs, group_cols, {c: _group_display_name(c) for c in group_cols})
    group_bar = []
    if group_navs is not None and not group_navs.empty:
        for col in group_navs.columns:
            series = group_navs[col].dropna()
            group_bar.append({
                "name": _group_display_name(col),
                "value": _finite(series.iloc[-1] - 1.0) if len(series) >= 2 else None,
            })
    elif group_summary is not None and not group_summary.empty and {"group", "cumulative_return"}.issubset(group_summary.columns):
        for _, row in group_summary.iterrows():
            group_bar.append({
                "name": str(row.get("group")),
                "value": _finite(row.get("cumulative_return")),
            })

    ic_series = []
    if ic_df is not None and not ic_df.empty:
        report_period = int(cell["rebalance_period"]) or 21
        ic_col = f"ic_{report_period}d" if f"ic_{report_period}d" in ic_df.columns else ic_df.columns[0]
        ic_label = "IC(月末)" if desired_rebalance_mode == "month_end" else f"IC({rebalance_period}d)"
        ic_series = _series_from_frame(ic_df, [ic_col], {ic_col: ic_label})
        if ic_col in ic_df.columns:
            cumulative_ic = ic_df[[ic_col]].cumsum()
            cum_col = ic_col
        else:
            cum_col = (
                f"cumulative_ic_{report_period}d"
                if cumulative_ic is not None and f"cumulative_ic_{report_period}d" in cumulative_ic.columns
                else (cumulative_ic.columns[0] if cumulative_ic is not None and len(cumulative_ic.columns) else None)
            )
        cum = _series_from_frame(cumulative_ic, [cum_col], {cum_col: "累计IC"}) if cum_col is not None else []
        for item in cum:
            item["yAxis"] = 1
        ic_series.extend(cum)

    coverage_series = []
    if coverage_df is not None:
        target_universe = summary_json.get("target_universe")
        if target_universe and "market_coverage" in coverage_df.columns:
            coverage_names = {
                "target_coverage": f"目标 universe 覆盖率 ({target_universe})",
                "market_coverage": "全市场可交易覆盖率",
            }
        else:
            coverage_names = {"target_coverage": "覆盖率", "coverage": "覆盖率"}
        coverage_series = _series_from_frame(coverage_df, list(coverage_df.columns), coverage_names)

    date_min = None
    date_max = None
    for df in (long_df, group_navs, ic_df, coverage_df):
        if df is not None and not df.empty:
            d0 = df.index.min().date().isoformat()
            d1 = df.index.max().date().isoformat()
            date_min = d0 if date_min is None else min(date_min, d0)
            date_max = d1 if date_max is None else max(date_max, d1)

    from quant_core.factor.analysis_build import supported_universes

    available_cells = factor_cells
    available_pairs = [
        (int(item["rebalance_period"]), int(item["groups"] or groups))
        for item in available_cells
    ]
    # facets = 已缓存口径 ∪ 可按需实时计算口径 (universe 以本地成分 matrix 支持集为准)
    available_rebalance_periods = sorted({p for p, _ in available_pairs if p > 0} | {5, 10, 20, 60})
    available_groups = sorted({g for _, g in available_pairs} | {5, 10, 20}, reverse=True)
    available_pools = sorted(
        ({str(item["pool"]) for item in available_cells} - {"legacy"}) | set(supported_universes())
    )
    available_modes = sorted({str(item["preprocess_mode"]) for item in available_cells} | set(ON_DEMAND_TYPES))
    available_rebalance_modes = sorted(
        {str(item.get("rebalance_mode", "fixed_interval")) for item in available_cells} | {"month_end", "fixed_interval"}
    )
    available_label_horizons: list[str] = []
    label_rows: list[dict] = []
    if not period_labels.empty:
        label_frame = period_labels.reset_index()
        if "long_method" in label_frame.columns:
            label_frame = label_frame[label_frame["long_method"].astype(str) == requested_long]
        if "horizon" in label_frame.columns:
            available_label_horizons = [str(v) for v in label_frame["horizon"].dropna().unique().tolist()]
            if label_horizon and str(label_horizon).lower() != "all":
                label_frame = label_frame[label_frame["horizon"].astype(str) == str(label_horizon)]
        label_frame = label_frame.sort_values("date", ascending=False).head(200)
        for _, row in label_frame.iterrows():
            row_dict = row.to_dict()
            row_dict = _ensure_annualized_fields(
                row_dict,
                horizon=str(row_dict.get("horizon") or label_horizon),
                metric_date=str(row_dict.get("date", ""))[:10],
            )
            item = {}
            for key, value in row_dict.items():
                if key == "index":
                    continue
                numeric = _finite(value)
                item[key] = numeric if numeric is not None else str(value)
            label_rows.append(item)

    selected_summary = _interval_metrics_from_nav(
        out_dir,
        long_method=requested_long,
        start=start,
        end=end,
        rebalance_period=int(cell["rebalance_period"]) or 21,
    )
    if selected_summary:
        selected_summary["long_method"] = requested_long
        selected_summary["rebalance_period"] = int(cell["rebalance_period"]) or 21

    if not selected_summary and long_method_summary is not None and not long_method_summary.empty:
        rows = (
            long_method_summary[long_method_summary["long_method"].astype(str) == requested_long]
            if "long_method" in long_method_summary.columns
            else long_method_summary
        )
        if not rows.empty:
            for key, value in rows.iloc[0].to_dict().items():
                numeric = _finite(value)
                selected_summary[key] = numeric if numeric is not None else value
            years = _years_between(date_min, date_max)
            if _metric_value(selected_summary, "annualized_return", "long_annualized_return") is None and years:
                annualized = _annualize_return_over_years(
                    _metric_value(selected_summary, "cumulative_return", "long_cumulative_return"),
                    years=years,
                )
                if annualized is not None:
                    selected_summary["annualized_return"] = annualized
            if _metric_value(selected_summary, "relative_annualized_return", "long_relative_annualized_return") is None and years:
                relative_annualized = _annualize_return_over_years(
                    _metric_value(selected_summary, "relative_return", "long_relative_return"),
                    years=years,
                )
                if relative_annualized is not None:
                    selected_summary["relative_annualized_return"] = relative_annualized

    warnings = list(warnings or [])
    if on_demand_warning:
        warnings.append(on_demand_warning)
    if computed_on_demand:
        warnings.append(
            f"该参数集为本次请求实时计算 (窗口 {window_start}~{window_end})，已缓存到 analysis 域，后续访问直接命中。"
        )

    offset_series = []
    offset_path = out_dir / "start_offset_long_nav.parquet"
    if desired_rebalance_mode == "fixed_interval" and offset_path.exists():
        offset_df = _slice_frame(_read_frame(offset_path), start, end)
        if offset_df is not None and not offset_df.empty:
            offset_df = _rebase_nav_frame(offset_df, list(offset_df.columns))
            offset_series = _series_from_frame(
                offset_df,
                list(offset_df.columns),
                {c: c.replace("_long_nav", "").replace("_", " ") for c in offset_df.columns},
            )

    return {
        "factor_code": str(meta.get("factor_code") or factor_code).upper(),
        "factor_name": meta.get("factor_name") or meta.get("name") or factor_code,
        "round": "standard_cache",
        "result_path": _rel_display(out_dir),
        "analysis_name": cell["analysis_name"],
        "pool": cell["pool"],
        "preprocess_mode": cell["preprocess_mode"],
        "long_method": requested_long,
        "label_horizon": label_horizon,
        "rebalance_mode": str(cell.get("rebalance_mode", "fixed_interval")),
        "rebalance_period": int(cell["rebalance_period"]) or 21,
        "groups": int(cell["groups"] or groups),
        "available_rebalance_modes": available_rebalance_modes,
        "available_rebalance_periods": available_rebalance_periods,
        "available_groups": available_groups,
        "available_pools": available_pools,
        "available_preprocess_modes": available_modes,
        "available_long_methods": available_long_methods,
        "available_label_horizons": available_label_horizons or ["1w", "1m", "1q", "half_year", "1y", "ytd", "3y"],
        "date_range": {"start": date_min, "end": date_max},
        "warnings": warnings,
        "computed_on_demand": computed_on_demand,
        "summary": selected_summary,
        "period_labels": label_rows,
        "coverage_meta": {
            "target_universe": summary_json.get("target_universe"),
            "target_universe_matrix": summary_json.get("target_universe_matrix"),
            "source_factor_codes": [],
            "inferred_from": "",
            "primary": "target_coverage",
            "diagnostic": "market_coverage" if coverage_df is not None and "market_coverage" in coverage_df.columns else None,
        },
        "params": params,
        "charts": {
            "long_excess_drawdown": {"series": long_series},
            "group_nav": {"series": group_series},
            "group_bar": {"data": group_bar},
            "ic": {"series": ic_series},
            "coverage": {"series": coverage_series},
            "start_offset_long_nav": {"series": offset_series},
        },
    }


def _metric_value(payload: dict, *names: str):
    for name in names:
        if name in payload:
            return _finite(payload.get(name))
    return None


def _horizon_years(horizon: str, metric_date: str | None = None) -> float | None:
    key = str(horizon or "").strip().lower()
    trading_days = {
        "1w": 5,
        "1m": 21,
        "1q": 63,
        "half_year": 126,
        "1y": 252,
        "3y": 756,
    }
    if key in trading_days:
        return trading_days[key] / 252.0
    if key == "ytd" and metric_date:
        try:
            dt = datetime.fromisoformat(str(metric_date)[:10])
            year_start = datetime(dt.year, 1, 1)
            return max((dt - year_start).days + 1, 1) / 365.25
        except ValueError:
            return 1.0
    return None


def _annualize_return(value, *, horizon: str, metric_date: str | None = None):
    ret = _finite(value)
    if ret is None:
        return None
    years = _horizon_years(horizon, metric_date)
    return _annualize_return_over_years(ret, years=years)


def _annualize_return_over_years(value, *, years: float | None):
    ret = _finite(value)
    if ret is None:
        return None
    if years is None or years <= 0:
        return None
    if ret <= -1.0:
        return -1.0
    return (1.0 + ret) ** (1.0 / years) - 1.0


def _years_between(start: str | None, end: str | None) -> float | None:
    if not start or not end:
        return None
    try:
        start_dt = datetime.fromisoformat(str(start)[:10])
        end_dt = datetime.fromisoformat(str(end)[:10])
    except ValueError:
        return None
    days = (end_dt - start_dt).days
    if days <= 0:
        return None
    return days / 365.25


def _ensure_annualized_fields(row: dict, *, horizon: str, metric_date: str | None = None) -> dict:
    out = dict(row)
    date_text = metric_date or str(out.get("metric_date") or out.get("date") or "")[:10]
    if _metric_value(out, "annualized_return", "long_annualized_return") is None:
        ann = _annualize_return(
            _metric_value(out, "cumulative_return", "long_cumulative_return"),
            horizon=horizon,
            metric_date=date_text,
        )
        if ann is not None:
            out["annualized_return"] = ann
    if _metric_value(out, "relative_annualized_return", "long_relative_annualized_return") is None:
        rel_ann = _annualize_return(
            _metric_value(out, "relative_return", "long_relative_return"),
            horizon=horizon,
            metric_date=date_text,
        )
        if rel_ann is not None:
            out["relative_annualized_return"] = rel_ann
    return out


def _latest_window_metrics(out_dir: Path, *, long_method: str, horizon: str) -> dict:
    """Read latest horizon-specific risk/return label for dashboard rows.

    analysis writes period_labels.parquet with (date, long_method, horizon).
    Legacy reports only have yearly summaries, so for 1y/YTD we use the latest
    yearly row instead of leaking full-history cumulative returns into the
    horizon selector.
    """
    try:
        import pandas as pd

        if horizon in {"1y", "ytd"}:
            yearly_path = out_dir / "summary_by_year.parquet"
            if yearly_path.exists():
                frame = pd.read_parquet(yearly_path)
                if not frame.empty:
                    row = frame.sort_values("year").iloc[-1].to_dict()
                    year = str(int(row["year"])) if "year" in row and pd.notna(row["year"]) else ""
                    return _ensure_annualized_fields({
                        "cumulative_return": row.get("long_cumulative_return"),
                        "relative_return": row.get("long_relative_return"),
                        "max_drawdown": row.get("max_drawdown"),
                        "sharpe": row.get("sharpe"),
                        "ic": row.get("ic"),
                        "icir": row.get("icir"),
                        "coverage": row.get("coverage"),
                        "metric_horizon": "ytd" if horizon == "ytd" else "1y",
                        "metric_date": year,
                        "metric_source": "summary_by_year",
                    }, horizon="1y", metric_date=year)

        labels_path = out_dir / "period_labels.parquet"
        if labels_path.exists():
            frame = pd.read_parquet(labels_path).reset_index()
            rows = frame
            if "long_method" in rows.columns:
                scoped = rows[rows["long_method"].astype(str) == str(long_method)]
                if not scoped.empty:
                    rows = scoped
            if "horizon" in rows.columns:
                scoped = rows[rows["horizon"].astype(str) == str(horizon)]
                if scoped.empty:
                    return {}
                rows = scoped
            if "date" in rows.columns:
                rows = rows.sort_values("date")
            rows = rows.dropna(subset=["cumulative_return"], how="all") if "cumulative_return" in rows.columns else rows
            if not rows.empty:
                latest = rows.iloc[-1].to_dict()
                latest["metric_horizon"] = str(latest.get("horizon") or horizon)
                latest["metric_date"] = str(latest.get("date", ""))[:10]
                latest["metric_source"] = "period_labels"
                return _ensure_annualized_fields(
                    latest,
                    horizon=str(latest["metric_horizon"]),
                    metric_date=str(latest["metric_date"]),
                )
    except Exception:  # noqa: BLE001
        return {}
    return {}


LABEL_HORIZONS = ("1w", "1m", "1q", "half_year", "1y", "ytd", "3y")


def _nav_column(frame, *, long_method: str, suffix: str, fallback: str) -> str | None:
    preferred = f"{long_method}_{suffix}"
    if preferred in frame.columns:
        return preferred
    if fallback in frame.columns:
        return fallback
    candidates = [str(col) for col in frame.columns if str(col).endswith(f"_{suffix}")]
    return candidates[0] if candidates else None


def _max_drawdown_from_nav(series) -> float | None:
    values = series.dropna()
    if len(values) < 2:
        return None
    drawdown = values / values.cummax() - 1.0
    return _finite(drawdown.min())


def _sharpe_from_returns(series) -> float | None:
    values = series.dropna()
    if len(values) < 2:
        return None
    std = _finite(values.std(ddof=1))
    if std is None or abs(std) <= 1e-12:
        return None
    mean = _finite(values.mean())
    return _finite((mean or 0.0) / std * math.sqrt(252.0))


def _interval_metrics_from_nav(
    out_dir: Path,
    *,
    long_method: str,
    start: str | None,
    end: str | None,
    rebalance_period: int,
) -> dict:
    nav = _slice_frame(_read_frame(_shared_artifact_path(out_dir, "long_nav.parquet")), start, end)
    if nav is None or nav.empty:
        return {}
    long_col = _nav_column(nav, long_method=long_method, suffix="long_nav", fallback="long_nav")
    rel_col = _nav_column(nav, long_method=long_method, suffix="relative_nav", fallback="long_relative_nav")
    if long_col is None:
        return {}
    long_nav = nav[long_col].dropna()
    rel_nav = nav[rel_col].dropna() if rel_col else None
    if len(long_nav) < 2:
        return {}

    returns = long_nav.pct_change(fill_method=None).dropna()
    years = _years_between(str(long_nav.index[0])[:10], str(long_nav.index[-1])[:10])
    cumulative_return = _finite(long_nav.iloc[-1] / long_nav.iloc[0] - 1.0) if abs(float(long_nav.iloc[0])) > 1e-12 else None
    relative_return = (
        _finite(rel_nav.iloc[-1] / rel_nav.iloc[0] - 1.0)
        if rel_nav is not None and len(rel_nav) >= 2 and abs(float(rel_nav.iloc[0])) > 1e-12
        else None
    )
    max_drawdown = _max_drawdown_from_nav(long_nav)
    annualized_return = _annualize_return_over_years(cumulative_return, years=years)
    relative_annualized_return = _annualize_return_over_years(relative_return, years=years)
    volatility = _finite(returns.std(ddof=1) * math.sqrt(252.0)) if len(returns) >= 2 else None
    sharpe = _sharpe_from_returns(returns)
    calmar = (
        _finite((annualized_return or 0.0) / abs(max_drawdown))
        if annualized_return is not None and max_drawdown is not None and abs(max_drawdown) > 1e-12
        else None
    )

    ic_value = None
    ic_frame = _slice_frame(_read_frame(_shared_artifact_path(out_dir, "ic_series.parquet")), start, end)
    if ic_frame is not None and not ic_frame.empty:
        ic_col = f"ic_{int(rebalance_period)}d" if f"ic_{int(rebalance_period)}d" in ic_frame.columns else ic_frame.columns[0]
        ic_value = _finite(ic_frame[ic_col].mean(skipna=True))

    coverage_value = None
    coverage = _slice_frame(_read_frame(_shared_artifact_path(out_dir, "coverage.parquet")), start, end)
    if coverage is not None and not coverage.empty:
        for col in ("target_coverage", "coverage", "market_coverage"):
            if col in coverage.columns:
                coverage_value = _finite(coverage[col].mean(skipna=True))
                break

    return {
        "metric_horizon": "interval",
        "metric_start": str(long_nav.index[0])[:10],
        "metric_date": str(long_nav.index[-1])[:10],
        "metric_source": "long_nav_interval",
        "cumulative_return": cumulative_return,
        "relative_return": relative_return,
        "annualized_return": annualized_return,
        "relative_annualized_return": relative_annualized_return,
        "max_drawdown": max_drawdown,
        "volatility": volatility,
        "sharpe": sharpe,
        "calmar": calmar,
        "ic": ic_value,
        "coverage": coverage_value,
    }


def _period_snapshot_rows_for_factor(
    factor: dict,
    *,
    out_dir: Path,
    cache_dir: Path,
    cell: dict,
    long_method: str,
    end: str | None,
    horizons: tuple[str, ...] = LABEL_HORIZONS,
) -> list[dict]:
    yearly_path = _shared_artifact_path(out_dir, "summary_by_year.parquet")
    if yearly_path.exists():
        try:
            import pandas as pd

            frame = pd.read_parquet(yearly_path)
        except Exception:  # noqa: BLE001
            frame = None
        if frame is not None and not frame.empty:
            frame = frame.sort_values("year")
            if end and "year" in frame.columns:
                try:
                    end_year = int(str(end)[:4])
                    frame = frame[frame["year"].astype(int) <= end_year]
                except Exception:  # noqa: BLE001
                    pass
            if not frame.empty:
                row = frame.iloc[-1].to_dict()
                year = str(int(row["year"])) if "year" in row and pd.notna(row["year"]) else ""
                rows: list[dict] = []
                for metric_horizon in ("1y", "ytd"):
                    if metric_horizon not in horizons:
                        continue
                    selected = _ensure_annualized_fields({
                        "cumulative_return": row.get("long_cumulative_return"),
                        "relative_return": row.get("long_relative_return"),
                        "max_drawdown": row.get("max_drawdown"),
                        "sharpe": row.get("sharpe"),
                        "ic": row.get("ic"),
                        "icir": row.get("icir"),
                        "coverage": row.get("coverage"),
                    }, horizon="1y", metric_date=year)
                    rows.append({
                        "factor_code": factor.get("factor_code"),
                        "factor_name": factor.get("factor_name") or factor.get("name") or factor.get("factor_code"),
                        "style": factor.get("style") or factor.get("category") or "other",
                        "analysis_name": cell["analysis_name"],
                        "pool": cell["pool"],
                        "preprocess_mode": cell["preprocess_mode"],
                        "rebalance_period": int(cell["rebalance_period"]),
                        "long_method": long_method,
                        "metric_horizon": metric_horizon,
                        "metric_date": year,
                        "metric_source": "summary_by_year",
                        "result_path": _rel_display(out_dir),
                        "cache_path": _rel_display(cache_dir),
                        "cumulative_return": _metric_value(selected, "cumulative_return", "long_cumulative_return"),
                        "relative_return": _metric_value(selected, "relative_return", "long_relative_return"),
                        "annualized_return": _metric_value(selected, "annualized_return", "long_annualized_return"),
                        "relative_annualized_return": _metric_value(
                            selected,
                            "relative_annualized_return",
                            "long_relative_annualized_return",
                        ),
                        "max_drawdown": _metric_value(selected, "max_drawdown"),
                        "volatility": _metric_value(selected, "volatility"),
                        "sharpe": _metric_value(selected, "sharpe"),
                        "calmar": _metric_value(selected, "calmar"),
                        "ic": _metric_value(selected, "ic"),
                        "icir": _metric_value(selected, "icir"),
                        "coverage": _metric_value(selected, "coverage"),
                    })
                return rows

    labels_path = _shared_artifact_path(out_dir, "period_labels.parquet")
    if not labels_path.exists():
        return []
    try:
        import pandas as pd

        frame = pd.read_parquet(labels_path).reset_index()
    except Exception:  # noqa: BLE001
        return []
    if frame.empty or "horizon" not in frame.columns:
        return []
    if "long_method" in frame.columns:
        scoped = frame[frame["long_method"].astype(str) == str(long_method)]
        if scoped.empty:
            return []
        frame = scoped
    if "date" in frame.columns:
        frame["date"] = pd.to_datetime(frame["date"], format="mixed")
        frame = frame.sort_values("date")
        if end:
            frame = frame[frame["date"] <= pd.Timestamp(str(end))]
    if frame.empty:
        return []

    rows: list[dict] = []
    for horizon in horizons:
        scoped = frame[frame["horizon"].astype(str) == horizon]
        if scoped.empty:
            continue
        selected = scoped.iloc[-1].to_dict()
        selected = _ensure_annualized_fields(
            selected,
            horizon=str(selected.get("horizon") or horizon),
            metric_date=str(selected.get("date", ""))[:10],
        )
        rows.append({
            "factor_code": factor.get("factor_code"),
            "factor_name": factor.get("factor_name") or factor.get("name") or factor.get("factor_code"),
            "style": factor.get("style") or factor.get("category") or "other",
            "analysis_name": cell["analysis_name"],
            "pool": cell["pool"],
            "preprocess_mode": cell["preprocess_mode"],
            "rebalance_period": int(cell["rebalance_period"]),
            "long_method": selected.get("long_method") or long_method,
            "metric_horizon": horizon,
            "metric_date": str(selected.get("date", ""))[:10],
            "metric_source": "period_labels",
            "result_path": _rel_display(out_dir),
            "cache_path": _rel_display(cache_dir),
            "cumulative_return": _metric_value(selected, "cumulative_return", "long_cumulative_return"),
            "relative_return": _metric_value(selected, "relative_return", "long_relative_return"),
            "annualized_return": _metric_value(selected, "annualized_return", "long_annualized_return"),
            "relative_annualized_return": _metric_value(
                selected,
                "relative_annualized_return",
                "long_relative_annualized_return",
            ),
            "max_drawdown": _metric_value(selected, "max_drawdown"),
            "volatility": _metric_value(selected, "volatility"),
            "sharpe": _metric_value(selected, "sharpe"),
            "calmar": _metric_value(selected, "calmar"),
            "ic": _metric_value(selected, "ic"),
            "icir": _metric_value(selected, "icir"),
            "coverage": _metric_value(selected, "coverage"),
        })
    return rows


def _analysis_metric_row(
    factor: dict,
    *,
    cache_dir: Path,
    cell: dict,
    long_method: str,
    horizon: str,
    start: str | None = None,
    end: str | None = None,
) -> dict:
    out_dir = Path(cell["path"])
    summary_json = _read_json_file(out_dir / "summary.json", {})
    metrics = summary_json.get("metrics") or {}
    selected: dict = _interval_metrics_from_nav(
        out_dir,
        long_method=long_method,
        start=start,
        end=end,
        rebalance_period=int(cell["rebalance_period"]),
    ) if (start or end) else {}
    if not selected:
        selected = _latest_window_metrics(out_dir, long_method=long_method, horizon=horizon)

    if not selected:
        try:
            import pandas as pd

            long_summary_path = out_dir / "long_method_summary.parquet"
            if long_summary_path.exists():
                frame = pd.read_parquet(long_summary_path)
                if not frame.empty:
                    rows = frame
                    if "long_method" in frame.columns:
                        rows = frame[frame["long_method"].astype(str) == long_method]
                        if rows.empty:
                            rows = frame
                    selected = rows.iloc[0].to_dict()
                    selected["metric_horizon"] = "full_history"
                    selected["metric_date"] = ""
                    selected["metric_source"] = "long_method_summary"
        except Exception:  # noqa: BLE001
            selected = {}

    if not selected:
        # grid cell 最小产物集: summary.parquet 单行全量指标 (long_* 前缀键)
        try:
            import pandas as pd

            summary_path = out_dir / "summary.parquet"
            if summary_path.exists():
                frame = pd.read_parquet(summary_path)
                if not frame.empty:
                    selected = frame.iloc[0].to_dict()
                    selected["metric_horizon"] = "full_history"
                    selected["metric_date"] = ""
                    selected["metric_source"] = "summary_parquet"
        except Exception:  # noqa: BLE001
            selected = {}

    if not selected:
        selected = dict(metrics)
        selected["metric_horizon"] = "full_history"
        selected["metric_date"] = ""
        selected["metric_source"] = "summary"

    return {
        "factor_code": factor.get("factor_code"),
        "factor_name": factor.get("factor_name") or factor.get("name") or factor.get("factor_code"),
        "style": factor.get("style") or factor.get("category") or "other",
        "analysis_name": cell["analysis_name"],
        "pool": cell["pool"],
        "preprocess_mode": cell["preprocess_mode"],
        "rebalance_period": int(cell["rebalance_period"]),
        "long_method": selected.get("long_method") or long_method,
        "metric_horizon": selected.get("metric_horizon") or horizon,
        "metric_date": selected.get("metric_date") or "",
        "metric_source": selected.get("metric_source") or "",
        "result_path": _rel_display(out_dir),
        "cache_path": _rel_display(cache_dir),
        "cumulative_return": _metric_value(selected, "cumulative_return", "long_cumulative_return"),
        "relative_return": _metric_value(selected, "relative_return", "long_relative_return"),
        "annualized_return": _metric_value(selected, "annualized_return", "long_annualized_return"),
        "relative_annualized_return": _metric_value(
            selected,
            "relative_annualized_return",
            "long_relative_annualized_return",
        ),
        "max_drawdown": _metric_value(selected, "max_drawdown"),
        "volatility": _metric_value(selected, "volatility"),
        "sharpe": _metric_value(selected, "sharpe"),
        "calmar": _metric_value(selected, "calmar"),
        "ic": _metric_value(selected, "ic"),
        "icir": _metric_value(selected, "icir"),
        "coverage": _metric_value(selected, "coverage"),
    }


def _dashboard_style_clusters(metric_rows: list[dict]) -> list[dict]:
    clusters: list[dict] = []
    grouped: dict[str, list[dict]] = {}
    for row in metric_rows:
        grouped.setdefault(str(row.get("style") or "other"), []).append(row)
    for style, rows in sorted(grouped.items(), key=lambda item: (-len(item[1]), item[0])):
        sharpe_vals = [row.get("sharpe") for row in rows if row.get("sharpe") is not None]
        clusters.append({
            "cluster": style,
            "method": "style_group",
            "style": style,
            "factor_count": len(rows),
            "avg_sharpe": sum(sharpe_vals) / len(sharpe_vals) if sharpe_vals else None,
            "factors": [str(row.get("factor_code")) for row in rows[:12]],
        })
    return clusters


def _dashboard_style_cluster_graph(metric_rows: list[dict]) -> dict:
    by_code = {str(row.get("factor_code")): row for row in metric_rows if row.get("factor_code")}
    styles = sorted({str(row.get("style") or "other") for row in metric_rows})
    nodes: list[dict] = []
    source_rows = metric_rows[: min(len(metric_rows), 40)]
    for row in source_rows:
        code = str(row.get("factor_code") or "")
        if not code:
            continue
        style = str(row.get("style") or "other")
        sharpe = _finite(row.get("sharpe"))
        cumulative_return = _finite(row.get("cumulative_return"))
        size = 14
        if cumulative_return is not None:
            size += min(abs(cumulative_return), 0.8) * 8
        nodes.append({
            "id": code,
            "name": code,
            "factor_name": row.get("factor_name") or code,
            "style": style,
            "category": style,
            "cluster": f"style_{style}",
            "factor_count": 0,
            "sharpe": sharpe,
            "cumulative_return": cumulative_return,
            "symbol_size": round(size, 2),
        })

    return {
        "nodes": nodes,
        "edges": [],
        "categories": [{"name": style} for style in styles],
        "method": "style_group",
    }


# ─────────────────────────────────────────────────────────────────────────
# 全局统计 cells 快照: 552+ 因子的目录扫描在视图参数 (start/end/horizon) 变化时
# 不应重复执行 — 结构参数 (pool/mode/period/groups) 只决定 cell 选择, 快照本身参数无关.
# ─────────────────────────────────────────────────────────────────────────
_CELLS_SNAPSHOT_TTL_SECONDS = 60.0
_cells_snapshot_state: dict = {"ts": 0.0, "data": None}


def _locate_score_dir(factor: dict) -> Path | None:
    """从已有 factor dict 定位 result 域 score 目录, 不再单查 StateIndex."""
    factor_code = str(factor.get("factor_code") or "")
    name = str(factor.get("name") or factor_code.lower())
    category = str(factor.get("category") or factor.get("style") or "other")
    cache_dir = CACHE_ROOT / category / name
    if not cache_dir.exists():
        candidates = [p for p in CACHE_ROOT.glob(f"*/{name}") if p.is_dir()]
        if not candidates:
            return None
        cache_dir = candidates[0]
    if (cache_dir / "score.parquet").exists():
        return cache_dir
    child = cache_dir / factor_code.upper()
    if (child / "score.parquet").exists():
        return child
    children = sorted(p for p in cache_dir.iterdir() if p.is_dir() and (p / "score.parquet").exists())
    return children[0] if len(children) == 1 else None


def _factor_cells_snapshot(*, force: bool = False) -> list[dict]:
    """全部 standard 因子的 {factor, cache_dir, cells} 快照 (进程内 TTL 缓存)."""
    now = time.time()
    cached = _cells_snapshot_state["data"]
    if not force and cached is not None and now - _cells_snapshot_state["ts"] < _CELLS_SNAPSHOT_TTL_SECONDS:
        return cached
    snapshot: list[dict] = []
    for factor in _list_standard_factors():
        cache_dir = _locate_score_dir(factor)
        snapshot.append({
            "factor": factor,
            "cache_dir": cache_dir,
            "cells": _all_cells_for_factor(factor, cache_dir),
        })
    _cells_snapshot_state.update(ts=now, data=snapshot)
    return snapshot


def _backfill_command(
    factor_codes: list[str],
    *,
    pool: str,
    preprocess_mode: str,
    rebalance_period: int,
    groups: int,
) -> str:
    """生成补齐参数网格缓存的 analysis_grid CLI 命令 (Web 不在请求线程内计算)."""
    if len(factor_codes) > 8:
        factors_arg = ""  # 缺口面大时直接全量跑批 (幂等, 已有 cell 自动跳过)
    else:
        factors_arg = f" --factors {','.join(factor_codes)}"
    return (
        "python -m data.pipeline.sources.factor_standard.analysis_grid "
        f"--start 2026-01-01{factors_arg}"
    )


@router.get("/dashboard")
async def factor_dashboard(
    pool: str = "all_market",
    preprocess_mode: str = "raw",
    rebalance_period: int = 10,
    groups: int = 20,
    long_method: str = "group_top",
    horizon: str = "1y",
    start: str | None = None,
    end: str | None = None,
    limit: int = 80,
    refresh: bool = False,
):
    """全局标准因子统计页: 区间风险收益与多周期快照.

    结构参数 (pool/preprocess_mode/rebalance_period/groups) 选择 analysis cell;
    视图参数 (start/end/horizon/long_method) 从 cell 序列产物在线切片, 不触发重算.
    """
    metric_rows: list[dict] = []
    period_snapshot_rows: list[dict] = []
    cache_ready = 0
    analysis_ready = 0
    available_cells: list[dict] = []
    style_counts: dict[str, int] = {}
    score_only_codes: list[str] = []
    no_score_codes: list[str] = []
    snapshot = _factor_cells_snapshot(force=refresh)
    factors = [entry["factor"] for entry in snapshot]
    for entry in snapshot:
        factor = entry["factor"]
        cache_dir = entry["cache_dir"]
        factor_cells = entry["cells"]
        style = str(factor.get("style") or factor.get("category") or "other")
        style_counts[style] = style_counts.get(style, 0) + 1
        if cache_dir is None:
            no_score_codes.append(str(factor.get("factor_code")))
            continue
        cache_ready += 1
        available_cells.extend(factor_cells)
        cell = _select_analysis_cell_from_cells(
            factor_cells,
            rebalance_period=rebalance_period,
            groups=groups,
            pool=pool,
            preprocess_mode=preprocess_mode,
            analysis_name="analysis",
        )
        if cell is None:
            score_only_codes.append(str(factor.get("factor_code")))
            continue
        analysis_ready += 1
        metric_rows.append(_analysis_metric_row(
            factor,
            cache_dir=cache_dir,
            cell=cell,
            long_method=long_method,
            horizon=horizon,
            start=start,
            end=end,
        ))
        period_snapshot_rows.extend(_period_snapshot_rows_for_factor(
            factor,
            out_dir=Path(cell["path"]),
            cache_dir=cache_dir,
            cell=cell,
            long_method=long_method,
            end=end,
        ))

    metric_rows = sorted(
        metric_rows,
        key=lambda row: (row.get("sharpe") is not None, row.get("sharpe") or -9999),
        reverse=True,
    )
    clusters = _dashboard_style_clusters(metric_rows)
    cluster_graph = _dashboard_style_cluster_graph(metric_rows)
    facets = _analysis_facets(available_cells)
    warnings: list[str] = []
    if cache_ready and not analysis_ready:
        if available_cells:
            warnings.append(
                "当前筛选口径没有匹配的标准回测产物；"
                f"可用分组: {_format_facet_values(facets['groups'])}，"
                f"可用窗口: {_format_facet_values(facets['rebalance_periods'])}。"
            )
        else:
            warnings.append(
                "标准因子池当前只有 raw score (标准入池简化原则)；"
                "回测产物按参数口径按需派生，请通过下方补齐命令或因子详情页 Run 生成。"
            )
    elif score_only_codes:
        warnings.append(
            f"该参数口径下 {analysis_ready}/{cache_ready} 个因子已有回测产物，"
            f"其余 {len(score_only_codes)} 个为 score-only，可按需补齐。"
        )

    backfill_command = (
        _backfill_command(
            score_only_codes,
            pool=pool,
            preprocess_mode=preprocess_mode,
            rebalance_period=int(rebalance_period),
            groups=int(groups),
        )
        if score_only_codes
        else ""
    )

    sharpe_vals = [row["sharpe"] for row in metric_rows if row.get("sharpe") is not None]
    ic_vals = [row["ic"] for row in metric_rows if row.get("ic") is not None]
    return {
        "params": {
            "pool": pool,
            "preprocess_mode": preprocess_mode,
            "rebalance_period": int(rebalance_period),
            "groups": int(groups),
            "long_method": long_method,
            "horizon": horizon,
            "start": start,
            "end": end,
        },
        "available_rebalance_periods": facets["rebalance_periods"],
        "available_groups": facets["groups"],
        "available_pools": facets["pools"],
        "available_preprocess_modes": facets["preprocess_modes"],
        "warnings": warnings,
        "summary": {
            "factor_total": len(factors),
            "cache_ready": cache_ready,
            "analysis_ready": analysis_ready,
            "style_count": len(style_counts),
            "avg_sharpe": sum(sharpe_vals) / len(sharpe_vals) if sharpe_vals else None,
            "avg_ic": sum(ic_vals) / len(ic_vals) if ic_vals else None,
        },
        "coverage": {
            "score_only_count": len(score_only_codes),
            "score_only_factors": score_only_codes[:50],
            "no_score_count": len(no_score_codes),
            "no_score_factors": no_score_codes[:20],
            "backfill_command": backfill_command,
        },
        "styles": [{"style": key, "count": value} for key, value in sorted(style_counts.items())],
        "risk_return": metric_rows[: max(int(limit), 1)],
        "period_snapshots": period_snapshot_rows[: max(int(limit), 1) * len(LABEL_HORIZONS)],
        "style_clusters": clusters,
        "style_cluster_graph": cluster_graph,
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

    from quant_core.factor.ast_decorator import factor_def_keywords, find_factor_def_call

    factors: list[dict] = []
    for cls in tree.body:
        if not isinstance(cls, ast.ClassDef) or not _is_basefactor_subclass(cls):
            # function 形态: @factor_def 装饰函数 (form 标记供前端 badge)
            call = None if isinstance(cls, ast.ClassDef) else find_factor_def_call(cls)
            if call is not None:
                kw = factor_def_keywords(call)
                deps_fn = _eval_deps(kw.get("dependencies"), top)
                seen_fn: set[str] = set()
                deps_fn = [d for d in deps_fn if not (d in seen_fn or seen_fn.add(d))]
                factors.append({
                    "class_name": cls.name,
                    "factor_code": _str_attr(kw.get("factor_code"), cls.name),
                    "factor_name": _str_attr(kw.get("factor_name"), cls.name),
                    "category": _str_attr(kw.get("category"), "other"),
                    "frequency": _str_attr(kw.get("frequency"), "D"),
                    "description": _str_attr(kw.get("description")),
                    "deps": deps_fn,
                    "form": "function",
                })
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
            "form": "class",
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

EXPERIENCE_ROOT = data_root() / "experience" / "auto-factor-replicate"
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
    支持嵌套两层结构: strategy/<user>/<category>/<name>/.
    """
    sdir = PROJECT_ROOT / "strategy" / user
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
from web.backend.agent_runtime import (
    AgentEngine,
    detached_cmd,
    extract_agent_text,
    get_default_agent_engine,
    resume_command as _agent_resume_command,
    run_one_shot,
)

RUN_EXPECTED_STEPS = 4  # plan / model_plan / update / complete
RUN_TERMINAL_VISIBLE_SECONDS = 30 * 60
WORKTREES_ROOT = PROJECT_ROOT / ".claude" / "worktrees"
PLUGIN_ROOT = PROJECT_ROOT / "agent" / "plugins"
LITERATURE_CATALOG_ROOT = data_root() / "literature" / "catalog"
LITERATURE_DOCS_ROOT = data_root() / "literature" / "docs"


_RESEARCH_INIT_SLUG_RE = re.compile(r"[^a-z0-9_]+")


def _slugify_research_init(value: str, max_len: int = 32) -> str:
    slug = value.strip().lower().replace("-", "_").replace(" ", "_")
    slug = _RESEARCH_INIT_SLUG_RE.sub("_", slug)
    slug = re.sub(r"_+", "_", slug).strip("_")
    return slug[:max_len] or "untitled"


def _find_plugin_dir(plugin: str) -> Path | None:
    if "/" in plugin or "\\" in plugin or plugin.startswith("."):
        return None
    for tier in ("public", "private", "common"):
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
    agent: AgentEngine | None = None


class ResearchPromptResponse(BaseModel):
    prompt: str
    llm_ok: bool
    model: str
    agent: AgentEngine = "codex"
    fallback_reason: str = ""


class ResearchInitDispatchRequest(BaseModel):
    plugin: str
    prompt: str
    source_type: str = "text"
    factor_name: str | None = None
    doc_ids: list[str] = Field(default_factory=list)
    model: str = "opus"
    agent: AgentEngine | None = None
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
    engine = body.agent or get_default_agent_engine()

    try:
        proc = run_one_shot(engine, instruction, cwd=str(PROJECT_ROOT), model=body.model, timeout=120)
    except HTTPException as exc:
        return ResearchPromptResponse(
            prompt=fallback,
            llm_ok=False,
            model=body.model if engine == "claude" else "codex",
            agent=engine,
            fallback_reason=str(exc.detail),
        )
    except _subprocess.TimeoutExpired:
        return ResearchPromptResponse(
            prompt=fallback,
            llm_ok=False,
            model=body.model if engine == "claude" else "codex",
            agent=engine,
            fallback_reason="agent 生成 Prompt 超时, 已回退到保底 Prompt",
        )

    if proc.returncode != 0:
        return ResearchPromptResponse(
            prompt=fallback,
            llm_ok=False,
            model=body.model if engine == "claude" else "codex",
            agent=engine,
            fallback_reason=proc.stderr.strip() or "agent 生成 Prompt 失败, 已回退到保底 Prompt",
        )

    prompt = extract_agent_text(engine, proc.stdout)

    if not prompt:
        return ResearchPromptResponse(
            prompt=fallback,
            llm_ok=False,
            model=body.model if engine == "claude" else "codex",
            agent=engine,
            fallback_reason="agent 返回空 Prompt, 已回退到保底 Prompt",
        )
    return ResearchPromptResponse(
        prompt=prompt,
        llm_ok=True,
        model=body.model if engine == "claude" else "codex",
        agent=engine,
    )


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
    engine = body.agent or get_default_agent_engine()
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    nonce = _uuid.uuid4().hex[:6]
    task_id = f"factor-init-{factor_slug[:18]}-{ts}-{nonce}"
    branch = f"{engine}/{task_id}"
    worktree_path = WORKTREES_ROOT / task_id
    session_id = str(_uuid.uuid4()) if engine == "claude" else ""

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
    # author 直隔离: factor|strategy/<author>/ 是 gitignore 的, 逐 author 建 symlink
    for module in ("factor", "strategy", "model"):
        src_root = PROJECT_ROOT / module
        if not src_root.exists():
            continue
        for author_dir in src_root.iterdir():
            if not author_dir.is_dir() or author_dir.name.startswith("."):
                continue  # README.md 等 git 跟踪文件由 checkout 提供
            dst = worktree_path / module / author_dir.name
            if not dst.exists():
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.symlink_to(author_dir)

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

    log_file = worktree_path / f".{engine}-session.log"
    log_fh = open(log_file, "w", encoding="utf-8")
    cmd = detached_cmd(engine, full_prompt, model=body.model, session_id=session_id)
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
        raise HTTPException(500, f"{engine} CLI 未找到") from exc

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
                    "agent": engine,
                    "branch": branch,
                    "started_at": datetime.now().isoformat(timespec="seconds"),
                    "cmd": " ".join(shlex.quote(c) for c in cmd[:-1]) + " <prompt>",
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
    except OSError:
        pass

    resume_command = _agent_resume_command(engine, session_id) if engine == "claude" else f"tail -f {log_file}"
    resume_hint = (
        f"在 Claude Code 中: cd {worktree_path} && {resume_command}; 或直接打开 app, /resume 后选择匹配的 session"
        if engine == "claude"
        else f"Codex exec 已在后台运行: cd {worktree_path}; 查看日志 {log_file}"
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
    lines.append("")
    lines.append("### Cache 状态")
    from quant_core.state_index import query as sq
    cache_entity = sq.get_entity(
        "factor_standard",
        match.get("factor_code", "").upper(),
        active_only=True,
    )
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
