"""data router — 数据三层状态 + pipeline 概览

读取 .data/matrix/ .data/raw/ .data/factor/result/ data/pipeline/ 的真实文件系统状态。
matrix 预览/读取统一走 quant_core.data.matrix.MatrixAdapter。
standard 因子结果走 result 域 (quant_core.runtime.paths.factor_result_root)。
附加 /locate-hint: sonnet 协助把"自然语言数据问题"映射到具体节点+列, 驱动前端自动定位。
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import textwrap
from collections import OrderedDict
from datetime import datetime
from pathlib import Path
from threading import Lock
from typing import Literal, Optional

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel

from quant_core.data.matrix import MatrixAdapter, MatrixBuilder, MatrixCatalog
from quant_core.matrix import store
from quant_core.runtime.paths import data_root, factor_result_root
from web.backend.agent_runtime import AgentEngine, extract_agent_text, get_default_agent_engine, run_one_shot
from web.backend.storage.mac_reports import (
    get_report,
    list_reports,
    resolve_mac_static_asset,
)
from web.backend.storage.training_features import (
    feature_summary,
    get_training_feature,
    list_training_features,
)
from web.backend.storage.professional_phrases import (
    get_professional_phrase,
    list_professional_phrases,
    phrase_summary,
)

router = APIRouter(tags=["data"])


@router.get("/mac-reports")
async def mac_reports(
    document_type: Literal["all", "article", "report"] = "all",
    uploader: str = Query(default="", max_length=80),
    recovery_status: Literal[
        "all",
        "root_only",
        "support_augmented",
        "support_recovered",
        "missing",
    ] = "all",
    report_root_resolution: Literal[
        "all",
        "structure",
        "text_fallback",
        "orphan_children_fallback",
        "missing_structure_root_id",
        "missing_structure",
    ] = "all",
    q: str = Query(default="", max_length=200),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=30, ge=1, le=100),
):
    """分页查看 MAC article/report 轻量索引。"""
    try:
        return list_reports(
            document_type=document_type,
            uploader=uploader,
            recovery_status=recovery_status,
            report_root_resolution=report_root_resolution,
            query=q,
            page=page,
            page_size=page_size,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("/mac-static/{asset_path:path}", response_class=FileResponse)
async def mac_static_asset(asset_path: str):
    """只读返回 importer 白名单内且 hash 复核通过的 MAC 图片。"""
    try:
        candidate, content_type, sha256 = resolve_mac_static_asset(asset_path)
    except KeyError:
        raise HTTPException(status_code=404, detail="MAC static asset 不存在")
    return FileResponse(
        candidate,
        media_type=content_type,
        headers={
            "Content-Security-Policy": (
                "default-src 'none'; style-src 'unsafe-inline'; sandbox"
                if content_type == "image/svg+xml"
                else "default-src 'none'"
            ),
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "public, max-age=31536000, immutable",
            "ETag": f'"{sha256}"',
        },
    )


@router.get("/mac-reports/{document_id}")
async def mac_report_detail(document_id: str):
    """读取单篇已组装正文；不执行抽取、写入或 LLM 调用。"""
    try:
        return get_report(document_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/training-features/summary")
async def training_feature_summary():
    """读取最近一次训练特征构建摘要。"""
    try:
        return feature_summary()
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("/training-features")
async def training_features(
    status: Literal["all", "valid", "failed", "pending"] = "all",
    selected: Literal["all", "selected", "unselected"] = "selected",
    publish_year: int | None = Query(default=None, ge=1900, le=2200),
    report_type: str = Query(default="", max_length=80),
    q: str = Query(default="", max_length=200),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=30, ge=1, le=100),
):
    """分页读取标签样本与扁平特征轻量索引。"""
    try:
        return list_training_features(
            status=status,
            selected=selected,
            publish_year=publish_year,
            report_type=report_type,
            query=q,
            page=page,
            page_size=page_size,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("/training-features/{document_id}")
async def training_feature_detail(document_id: str):
    """按文档读取八段标签、证据、因果、矛盾、结论和审计。"""
    try:
        return get_training_feature(document_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/professional-phrases/summary")
async def professional_phrase_summary():
    """读取专业短语全量抽取与资产构建进度。"""
    try:
        return phrase_summary()
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("/professional-phrases")
async def professional_phrases(
    decision: Literal[
        "all", "accepted", "borderline", "rejected"
    ] = "all",
    phrase_type: Literal[
        "all", "alias", "expression", "jargon", "reject"
    ] = "all",
    support_state: str = Query(default="", max_length=80),
    q: str = Query(default="", max_length=200),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=30, ge=1, le=100),
):
    """分页读取专业短语、裁决、支持强度与使用边界。"""
    try:
        return list_professional_phrases(
            decision=decision,
            phrase_type=phrase_type,
            support_state=support_state,
            query=q,
            page=page,
            page_size=page_size,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("/professional-phrases/{phrase_id}")
async def professional_phrase_detail(phrase_id: str):
    """读取单个专业短语及完整原文证据。"""
    try:
        return get_professional_phrase(phrase_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

# locate-hint 进程内 LRU: key=md5(problem)[:12], value=完整 response dict.
# 仅供 URL ?hint=<id> 刷新页面恢复用; web 后端重启后失效.
_HINT_CACHE_MAX = 200
_HINT_CACHE: "OrderedDict[str, dict]" = OrderedDict()
_HINT_LOCK = Lock()


def _hint_id(problem: str) -> str:
    return hashlib.md5(problem.strip().encode("utf-8")).hexdigest()[:12]


def _hint_cache_set(hint_id: str, payload: dict) -> None:
    with _HINT_LOCK:
        if hint_id in _HINT_CACHE:
            _HINT_CACHE.move_to_end(hint_id)
        _HINT_CACHE[hint_id] = payload
        while len(_HINT_CACHE) > _HINT_CACHE_MAX:
            _HINT_CACHE.popitem(last=False)


def _hint_cache_get(hint_id: str) -> Optional[dict]:
    with _HINT_LOCK:
        if hint_id in _HINT_CACHE:
            _HINT_CACHE.move_to_end(hint_id)
            return _HINT_CACHE[hint_id]
        return None

_PREVIEW_MAX_POINTS = 5000
_PREVIEW_DISTINCT_LIMIT = 500

PROJECT_ROOT = Path(__file__).resolve().parents[3]
# 数据池域统一从 settings paths.data_root 派生 (支持 worktree / 外置数据池绝对路径)
MATRIX_DIR = data_root() / "matrix"
RAW_DIR = data_root() / "raw"
# standard 因子 raw score 落 result 域 (.data/factor/result/<cat>/<name>/), 2026-06-10 起替代旧 .data/cache/factor/
FACTOR_RESULT_DIR = factor_result_root()
PIPELINE_DIR = PROJECT_ROOT / "data" / "pipeline" / "sources"

# result 域下的保留子目录 (research 探索期临时结果), 不属于 standard 因子
_RESULT_SKIP_DIRS = {"research"}


def _result_factor_dirs() -> list[Path]:
    """factor result 域下的因子目录 (排除 research 保留目录).

    2026-09-18 起 result 域扁平: {paths.factor.result}/<factor_code>/, 无 barra 分类层。
    """
    if not FACTOR_RESULT_DIR.exists():
        return []
    return sorted(
        d for d in FACTOR_RESULT_DIR.iterdir()
        if d.is_dir() and not d.name.startswith(".") and d.name not in _RESULT_SKIP_DIRS
    )


def _standard_category_map() -> dict[str, str]:
    """factor_code(lower) → category 标注. category 已降级为纯元数据, 只能从 StateIndex 取."""
    from quant_core.state_index import query

    out: dict[str, str] = {}
    for e in query.list_entities("factor_standard", active_only=True):
        code = str(e.get("entity_code") or "").lower()
        if code:
            out[code] = str(e.get("category") or "")
    return out


def _matrix_adapter() -> MatrixAdapter:
    return MatrixAdapter(
        matrix_root=MATRIX_DIR,
        code_style="wind",
        auto_update=False,
    )


def _matrix_asset_paths(name: str) -> tuple[Path, Path]:
    route = MatrixBuilder(MATRIX_DIR).route(name)
    return Path(route["parquet_path"]), Path(route["md_path"])

# ---------------------------------------------------------------------------
# matrix 频率 → cache stale 阈值 (天)
# ---------------------------------------------------------------------------
_FREQ_STALE_MAP: dict[str, int] = {
    "1d": 5,
    "1m": 45,
    "1q": 120,
    "1y": 400,
    "static": 9999,
    "event": 9999,
}
_DEFAULT_STALE_DAYS = 5


def _parse_matrix_freq(matrix_name: str) -> str:
    """从 matrix .md 的 '- 频率: xxx' 行解析频率标签."""
    _, md_path = _matrix_asset_paths(matrix_name)
    if not md_path.exists():
        return ""
    try:
        for line in md_path.read_text(encoding="utf-8").splitlines():
            if line.startswith("- 频率:"):
                raw = line.split(":", 1)[1].strip().lower()
                if "1d" in raw or "日频" in raw:
                    return "1d"
                if "1q" in raw or "季" in raw:
                    return "1q"
                if "1y" in raw or "年" in raw:
                    return "1y"
                if "1m" in raw or "月" in raw:
                    return "1m"
                if "static" in raw:
                    return "static"
                if "event" in raw:
                    return "event"
                return raw
    except Exception:
        pass
    return ""


def _factor_stale_days(matrix_deps: list[str]) -> int:
    """取所有依赖 matrix 中最慢频率对应的 stale 天数."""
    max_days = _DEFAULT_STALE_DAYS
    for dep in matrix_deps:
        freq = _parse_matrix_freq(dep)
        days = _FREQ_STALE_MAP.get(freq, _DEFAULT_STALE_DAYS)
        if days > max_days:
            max_days = days
    return max_days


def _mtime_str(p: Path) -> str:
    try:
        return datetime.fromtimestamp(p.stat().st_mtime).strftime("%Y-%m-%d")
    except OSError:
        return ""


def _matrix_mtime_str(p: Path) -> str:
    """matrix 数据 mtime 展示: 目录式取日文件 max, legacy 单文件取自身。"""
    if p.is_dir():
        files = store.list_data_files(p)
        if files:
            try:
                return datetime.fromtimestamp(max(f.stat().st_mtime for f in files)).strftime("%Y-%m-%d")
            except OSError:
                return ""
    return _mtime_str(p)


def _mtime_iso(p: Path) -> str:
    try:
        return datetime.fromtimestamp(p.stat().st_mtime).isoformat(timespec="seconds")
    except OSError:
        return ""


def _iso_text(value) -> str:
    if not value:
        return ""
    if isinstance(value, datetime):
        return value.isoformat(timespec="seconds")
    return str(value).replace(" ", "T")[:19]


def _latest_mtime_iso(paths: list[Path]) -> str:
    mtimes = []
    for p in paths:
        try:
            mtimes.append(p.stat().st_mtime)
        except OSError:
            continue
    if not mtimes:
        return ""
    return datetime.fromtimestamp(max(mtimes)).isoformat(timespec="seconds")


def _watermark_from_time_range(time_range: str) -> str:
    dates = re.findall(r"\d{4}-\d{1,2}-\d{1,2}", time_range or "")
    if len(dates) >= 2:
        return dates[-1]
    if len(dates) == 1 and not re.search(r"\b(present|至今|now)\b", time_range or "", re.IGNORECASE):
        return dates[0]
    return ""


def _min_iso_date(values: list[str]) -> str:
    parsed: list[tuple[datetime, str]] = []
    for value in values:
        if not value:
            continue
        try:
            parsed.append((datetime.fromisoformat(value[:10]), value[:10]))
        except ValueError:
            continue
    if not parsed:
        return ""
    return min(parsed, key=lambda item: item[0])[1]


def _dir_size_mb(p: Path) -> float:
    total = 0
    for f in p.rglob("*"):
        if f.is_file():
            total += f.stat().st_size
    return round(total / 1024**2, 1)


def _parse_matrix_md(md_path: Path) -> dict:
    """Extract key fields from a matrix .md.

    Supports two formats:
    - Legacy: `matrix 来源:` / `来源 raw:` / `频率:` plain lines
    - Obsidian wiki-link (current): `> 上游: [[raw/<source>/<dataset>/README|...]]`
      with markdown table for 频率 / 时间范围 and `**来源**: <source>` bold pattern
    """
    info: dict = {"source": "", "time_range": "", "frequency": "", "scope": "", "raw_path": "", "matrix_class": ""}
    if not md_path.exists():
        return info
    text = md_path.read_text(encoding="utf-8")

    # ── 仅在 `> 上游:` 这一行内扫 wiki-link, 避免 §4 alternatives 的
    #    `[[matrix/...]]` 被误识别为真正的 matrix→matrix 上游, 导致 web 拓扑分层错位
    info["matrix_upstream"] = []
    upstream_line_match = re.search(r"^>\s*上游[:：]\s*(.+)$", text, re.MULTILINE)
    upstream_line = upstream_line_match.group(1) if upstream_line_match else ""

    # raw_path + source 只从 `> 上游:` 行的 [[raw/<source>/<dataset>/README]] 提取
    m = re.search(r"\[\[raw/([^/]+)/([^/|\]]+)", upstream_line) if upstream_line else None
    if m:
        info["source"] = m.group(1)
        info["raw_path"] = f".data/raw/{m.group(1)}/{m.group(2)}/"

    # matrix→matrix 上游 也只从 `> 上游:` 行的 [[matrix/<name>]] 提取
    if upstream_line:
        for mm in re.finditer(r"\[\[matrix/([^|\]]+)", upstream_line):
            upstream = mm.group(1).strip()
            if upstream and upstream not in info["matrix_upstream"]:
                info["matrix_upstream"].append(upstream)

    # ── new bold 来源
    m = re.search(r"\*\*来源\*\*[:：]\s*(\S+)", text)
    if m and not info["source"]:
        info["source"] = m.group(1).split(".")[0]

    # ── legacy plain lines (兼容旧 .md)
    m = re.search(r"matrix 来源[:：]\s*(\S+)", text)
    if m and not info["source"]:
        info["source"] = m.group(1).split(".")[0]

    m = re.search(r"来源 raw[:：]\s*(.+)", text)
    if m and not info["raw_path"]:
        info["raw_path"] = m.group(1).strip()

    # ── time_range / frequency: 优先新格式表格, 回退到 plain 行
    m = re.search(r"\|\s*时间\s*\|\s*([^|]+?)\s*\|", text)
    if m:
        info["time_range"] = m.group(1).strip()
    else:
        m = re.search(r"时间范围[:：]\s*(.+)", text)
        if m:
            info["time_range"] = m.group(1).strip()

    m = re.search(r"\|\s*频率\s*\|\s*([^|]+?)\s*\|", text)
    if m:
        info["frequency"] = m.group(1).strip()
    else:
        m = re.search(r"频率[:：]\s*(\S+)", text)
        if m:
            info["frequency"] = m.group(1).strip()

    m = re.search(r"适用范围[:：]\s*(.+)", text)
    if m:
        info["scope"] = m.group(1).strip()

    m = re.search(r"更新时间[:：]\s*(\S+)", text)
    if m:
        info["update_time"] = m.group(1).strip()

    m = re.search(r"matrix 类型[:：]\s*(\S+)", text)
    if m:
        raw_class = m.group(1).strip()
        if raw_class.startswith("factor"):
            info["matrix_class"] = "factor"
        elif raw_class in ("raw_direct", "raw_state", "source_normalized"):
            info["matrix_class"] = raw_class
        else:
            info["matrix_class"] = raw_class

    return info


def _parse_cache_meta(meta_path: Path) -> dict:
    """Extract fields from a factor cache meta.md."""
    info: dict = {"factor_code": "", "factor_name": "", "origin": "", "deps": [],
                  "shape": "", "first_date": "", "last_date": "", "coverage": 0.0, "run_id": ""}
    if not meta_path.exists():
        return info
    text = meta_path.read_text(encoding="utf-8")

    for key, pattern in [
        ("factor_code", r"factor_code:\s*(\S+)"),
        ("factor_name", r"factor_name:\s*(.+)"),
        ("origin", r"origin:\s*(\S+)"),
        ("shape", r"shape:\s*(.+)"),
        ("first_date", r"first_date:\s*(\S+)"),
        ("last_date", r"last_date:\s*(\S+)"),
        ("run_id", r"run_id:\s*(\S+)"),
    ]:
        m = re.search(pattern, text)
        if m:
            info[key] = m.group(1).strip()

    m = re.search(r"coverage_mean:\s*([\d.]+)", text)
    if m:
        info["coverage"] = float(m.group(1))

    deps_section = re.search(r"## Dependencies\n\n(.+?)(?:\n##|\Z)", text, re.DOTALL)
    if deps_section:
        # deps 可能写成多行, 也可能一行用逗号分隔多个 matrix; 全部拆分扁平化
        raw_lines = deps_section.group(1).strip().splitlines()
        deps: list[str] = []
        for line in raw_lines:
            line = line.strip()
            if not line or line.startswith("-") or line.startswith("#"):
                continue
            for piece in line.split(","):
                p = piece.strip()
                if p:
                    deps.append(p)
        info["deps"] = deps

    return info


@router.get("/")
async def index():
    return {"router": "data", "status": "active"}


@router.get("/overview")
async def overview():
    """Summary stats for all three data layers + pipeline."""
    matrix_count = len(MatrixCatalog(MATRIX_DIR).list())

    raw_sources = {}
    if RAW_DIR.exists():
        for src in sorted(RAW_DIR.iterdir()):
            if src.is_dir() and not src.name.startswith(".") and src.name not in _RAW_SKIP_SOURCES:
                sub_count = sum(1 for d in src.iterdir() if d.is_dir() and not d.name.startswith("."))
                raw_sources[src.name] = sub_count

    factor_dirs = _result_factor_dirs()
    cache_factor_count = len(factor_dirs)
    cache_styles: dict[str, int] = {}
    try:
        cat_map = _standard_category_map()
    except Exception:
        cat_map = {}
    for d in factor_dirs:
        style = cat_map.get(d.name.lower()) or "unclassified"
        cache_styles[style] = cache_styles.get(style, 0) + 1

    pipeline_sources = []
    if PIPELINE_DIR.exists():
        for d in sorted(PIPELINE_DIR.iterdir()):
            if d.is_dir() and d.name != "__pycache__":
                pipeline_sources.append(d.name)

    return {
        "matrix_count": matrix_count,
        "raw_source_count": len(raw_sources),
        "raw_total_datasets": sum(raw_sources.values()),
        "cache_factor_count": cache_factor_count,
        "cache_styles": cache_styles,
        "pipeline_sources": pipeline_sources,
    }


@router.get("/matrices")
async def matrices(q: str = Query("", description="search")):
    """List all matrix files with metadata."""
    names = MatrixCatalog(MATRIX_DIR).list()

    items = []
    adapter = _matrix_adapter()

    # base matrices
    for name in names:
        if q and q.lower() not in name.lower():
            continue
        pq_path, md_path = _matrix_asset_paths(name)
        md_info = _parse_matrix_md(md_path)

        try:
            meta = adapter.inspect(name, warn_stale=False)
            rows = meta["rows"]
            cols = meta["cols"]
            size_mb = round(meta["size_bytes"] / 1024**2, 1)
            mtime = _matrix_mtime_str(pq_path)
        except Exception:
            rows, cols, size_mb, mtime = 0, 0, 0.0, ""

        matrix_class = md_info.get("matrix_class", "")
        if not matrix_class:
            matrix_class = "raw_direct"

        items.append({
            "name": name,
            "source": md_info.get("source", name.split("_")[0]),
            "rows": rows,
            "cols": cols,
            "size_mb": size_mb,
            "mtime": mtime,
            "time_range": md_info.get("time_range", ""),
            "frequency": md_info.get("frequency", ""),
            "scope": md_info.get("scope", ""),
            "raw_path": md_info.get("raw_path", ""),
            "matrix_upstream": md_info.get("matrix_upstream", []),
            "has_md": md_path.exists(),
            "update_time": md_info.get("update_time", ""),
            "matrix_class": matrix_class,
        })

    return {"items": items, "total": len(items)}


@router.get("/matrix/{name}")
async def matrix_detail(name: str):
    """Single matrix detail — metadata + sample stats."""
    adapter = _matrix_adapter()
    pq_path, md_path = _matrix_asset_paths(name)

    if not adapter.exists(name):
        return {"error": "not found", "name": name}

    md_info = _parse_matrix_md(md_path)
    md_content = md_path.read_text(encoding="utf-8") if md_path.exists() else ""

    try:
        meta = adapter.inspect(name, warn_stale=False)
        rows = meta["rows"]
        cols = meta["cols"]
        size_mb = round(meta["size_bytes"] / 1024**2, 1)
    except Exception:
        rows, cols, size_mb = 0, 0, 0.0
    first_date = ""
    last_date = ""

    consumers = _find_matrix_consumers(name)

    return {
        "name": name,
        "rows": rows,
        "cols": cols,
        "size_mb": size_mb,
        "mtime": _matrix_mtime_str(pq_path),
        "first_date": first_date,
        "last_date": last_date,
        "md_content": md_content,
        "consumers": consumers,
        **md_info,
    }


def _find_matrix_consumers(matrix_name: str) -> list[dict]:
    """Find which standard factors depend on a given matrix."""
    consumers = []
    try:
        from quant_core.state_index import query
        entities = query.list_entities("factor_standard", with_deps=True, active_only=True)
        for e in entities:
            deps = e.get("dependencies", [])
            for dep in deps:
                if dep.get("dep_code") == matrix_name:
                    consumers.append({
                        "factor_code": e.get("entity_code", ""),
                        "name": e.get("entity_code", "").lower(),
                        "style": e.get("category", ""),
                    })
                    break
        return consumers
    except Exception:  # noqa: BLE001
        pass

    return consumers


_RAW_SKIP_SOURCES = {"dq_reports"}


def _parse_dataset_readme_title(readme_path: Path) -> str:
    if not readme_path.exists():
        return ""
    for line in readme_path.read_text(encoding="utf-8").splitlines():
        if line.startswith("# "):
            raw = line[2:].strip()
            return raw.split("—")[-1].strip() if "—" in raw else raw
    return ""


@router.get("/raw")
async def raw_sources():
    """List raw data sources with datasets (tree structure)."""
    if not RAW_DIR.exists():
        return {"items": []}

    items = []
    for src in sorted(RAW_DIR.iterdir()):
        if not src.is_dir() or src.name.startswith(".") or src.name in _RAW_SKIP_SOURCES:
            continue

        src_readme = src / "README.md"
        has_field_index = (src / "FIELD_INDEX.md").exists()

        datasets = []
        for ds in sorted(src.iterdir()):
            if not ds.is_dir() or ds.name.startswith("."):
                continue
            pqs = list(ds.glob("*.parquet"))
            csvs = list(ds.glob("*.csv"))
            file_count = len(pqs) + len(csvs)
            total_bytes = sum(f.stat().st_size for f in pqs) + sum(f.stat().st_size for f in csvs)
            ds_readme = ds / "README.md"

            datasets.append({
                "name": ds.name,
                "file_count": file_count,
                "size_mb": round(total_bytes / 1024**2, 1),
                "mtime": _mtime_str(ds),
                "has_readme": ds_readme.exists(),
                "title": _parse_dataset_readme_title(ds_readme),
            })

        items.append({
            "source": src.name,
            "dataset_count": len(datasets),
            "has_readme": src_readme.exists(),
            "has_field_index": has_field_index,
            "mtime": _mtime_str(src),
            "datasets": datasets,
        })
    return {"items": items}


def _get_research_map() -> dict[str, str]:
    """factor_code → research_project from StateIndex (research_path column)."""
    from quant_core.state_index import query as si_query
    mapping: dict[str, str] = {}
    try:
        entities = si_query.list_entities("factor_standard")
        for e in entities:
            rp = e.get("research_path") or ""
            if rp:
                proj = rp.rstrip("/").rsplit("/", 1)[-1]
                mapping[e["entity_code"]] = proj
    except Exception:
        pass
    return mapping


@router.get("/cache/factors")
async def cache_factors():
    """List standard factor result-domain score data with status from meta.md."""
    research_map = _get_research_map()

    items = []
    try:
        cat_map = _standard_category_map()
    except Exception:
        cat_map = {}
    for factor_dir in _result_factor_dirs():
        style = cat_map.get(factor_dir.name.lower(), "")
        meta_path = factor_dir / "meta.md"
        meta = _parse_cache_meta(meta_path)

        parquets = list(factor_dir.glob("*.parquet"))
        total_size = sum(p.stat().st_size for p in parquets)
        latest_mtime = max((p.stat().st_mtime for p in parquets), default=0)
        last_update = datetime.fromtimestamp(latest_mtime).strftime("%Y-%m-%d") if latest_mtime else ""

        today = datetime.now().strftime("%Y-%m-%d")
        last_date = meta.get("last_date", "")[:10]
        if last_date and last_update:
            from datetime import date as dt_date
            try:
                ld = dt_date.fromisoformat(last_date)
                td = dt_date.fromisoformat(today)
                gap_days = (td - ld).days
            except ValueError:
                gap_days = -1
        else:
            gap_days = -1

        if gap_days < 0:
            status = "missing"
        elif gap_days <= 2:
            status = "ok"
        elif gap_days <= 7:
            status = "stale"
        else:
            status = "stale"

        fc = meta.get("factor_code", factor_dir.name.upper())
        items.append({
            "factor_name": factor_dir.name,
            "style": style,
            "factor_code": fc,
            "display_name": meta.get("factor_name", ""),
            "origin": meta.get("origin", ""),
            "research_project": research_map.get(fc, ""),
            "status": status,
            "last_update": last_update,
            "last_date": last_date,
            "first_date": meta.get("first_date", "")[:10],
            "shape": meta.get("shape", ""),
            "gap_days": gap_days,
            "deps": meta.get("deps", []),
            "parquet_count": len(parquets),
            "size_mb": round(total_size / 1024**2, 1),
        })

    return {"items": items, "total": len(items)}


def _safe_raw_dataset_dir(source: str, dataset: str) -> Path:
    """Resolve and validate `.data/raw/<source>/<dataset>/`; 拒绝越界路径。"""
    if not source or not dataset or "/" in source or "/" in dataset or ".." in source or ".." in dataset:
        raise HTTPException(status_code=400, detail="非法 source/dataset")
    ds_dir = (RAW_DIR / source / dataset).resolve()
    raw_root = RAW_DIR.resolve()
    if not str(ds_dir).startswith(str(raw_root)):
        raise HTTPException(status_code=400, detail="路径越界")
    if not ds_dir.exists() or not ds_dir.is_dir():
        raise HTTPException(status_code=404, detail=f"raw 数据集不存在: {source}/{dataset}")
    return ds_dir


def _list_raw_data_files(ds_dir: Path) -> list[Path]:
    files = sorted(list(ds_dir.glob("*.parquet")) + list(ds_dir.glob("*.csv")))
    return [f for f in files if not f.name.startswith(".")]


def _read_raw_file(path: Path):
    import pandas as pd
    if path.suffix == ".parquet":
        return pd.read_parquet(str(path))
    if path.suffix == ".csv":
        return pd.read_csv(str(path))
    raise HTTPException(status_code=400, detail=f"不支持的文件类型: {path.suffix}")


def _classify_columns(df) -> dict:
    """按 dtype + 启发分类: time / key / value / other."""
    import pandas as pd
    time_cols, key_cols, value_cols, other_cols = [], [], [], []
    columns = []
    for col in df.columns:
        s = df[col]
        kind = "other"
        if pd.api.types.is_datetime64_any_dtype(s):
            kind = "time"
            time_cols.append(col)
        elif pd.api.types.is_numeric_dtype(s) and not pd.api.types.is_bool_dtype(s):
            kind = "value"
            value_cols.append(col)
        elif pd.api.types.is_bool_dtype(s):
            kind = "other"
            other_cols.append(col)
        else:
            # object/category → 看是否像日期字符串 (前 20 行抽样)
            sample = s.dropna().head(20).astype(str).tolist()
            looks_date = sample and all(re.match(r"^\d{4}[-/]\d{1,2}[-/]\d{1,2}", v) for v in sample)
            if looks_date:
                kind = "time"
                time_cols.append(col)
            else:
                kind = "key"
                key_cols.append(col)
        columns.append({"name": col, "dtype": str(s.dtype), "kind": kind})
    return {
        "columns": columns,
        "time_candidates": time_cols,
        "key_candidates": key_cols,
        "value_candidates": value_cols,
        "other_candidates": other_cols,
    }


@router.get("/raw/{source}/{dataset}/schema")
async def raw_dataset_schema(source: str, dataset: str):
    """raw 数据集 schema — 字段分类 (time/key/value) + 文件清单."""
    ds_dir = _safe_raw_dataset_dir(source, dataset)
    files = _list_raw_data_files(ds_dir)
    if not files:
        raise HTTPException(status_code=404, detail="数据集中无 parquet/csv")
    # 取体积最大的文件做 schema 推断 — 空 / 占位文件 (2027.parquet 全 NaN) 会让 dtype 退化为 float
    sample = max(files, key=lambda f: f.stat().st_size)
    df = _read_raw_file(sample).head(50)
    info = _classify_columns(df)
    return {
        "source": source,
        "dataset": dataset,
        **info,
        "files": [f.name for f in files],
        "sample_file": sample.name,
    }


@router.get("/raw/{source}/{dataset}/distinct")
async def raw_dataset_distinct(
    source: str,
    dataset: str,
    col: str = Query(..., description="列名"),
    filter_col: str | None = Query(None, description="二级筛选列名"),
    filter_val: str | None = Query(None, description="二级筛选列值"),
    q: str = Query("", description="子串模糊筛 (大小写不敏感)"),
    ensure: str = Query("", description="逗号分隔的必含值清单 (AI 推荐项, 即使在截断后也保留)"),
    limit: int = Query(_PREVIEW_DISTINCT_LIMIT, ge=1, le=2000),
):
    """枚举某列 distinct 值 (跨全部文件汇总, 截断); 可选用 filter_col=val 限定.

    - q: 子串模糊匹配 (大小写不敏感), 用于前端搜索框驱动后端过滤
    - ensure: 必须包含的值清单 (逗号分隔), 用于 AI 智能定位场景 — 即使被 limit
      截断也保证目标值能出现在结果开头, 避免 Select 显示空白
    """
    import pandas as pd
    ds_dir = _safe_raw_dataset_dir(source, dataset)
    files = _list_raw_data_files(ds_dir)
    if not files:
        return {"items": [], "truncated": False}

    use_cols = [col]
    if filter_col and filter_col != col:
        use_cols.append(filter_col)

    ensure_set = {v.strip() for v in ensure.split(",") if v.strip()}
    must_seen: set = set()  # ensure 命中集 (穿透 limit)
    seen: set = set()
    q_lower = q.strip().lower()

    for f in reversed(files):  # 从最近年开始, 大概率覆盖大部分 distinct
        try:
            if f.suffix == ".parquet":
                df = pd.read_parquet(str(f), columns=use_cols)
            else:
                df = pd.read_csv(str(f), usecols=use_cols)
        except Exception:
            continue
        if col not in df.columns:
            continue
        if filter_col and filter_val is not None and filter_col in df.columns:
            df = df[df[filter_col].astype(str) == filter_val]
        for v in df[col].dropna().unique():
            sv = str(v)
            if sv in ensure_set and sv not in must_seen:
                must_seen.add(sv)
            if q_lower and q_lower not in sv.lower():
                continue
            if sv in seen:
                continue
            if len(seen) < limit:
                seen.add(sv)
        if len(seen) >= limit and must_seen >= ensure_set:
            break

    items_sorted = sorted(seen, key=lambda x: (len(x), x))[:limit]
    # ensure 命中项 prepend 到前面 (去重)
    prefix = [v for v in ensure_set if v in must_seen and v not in items_sorted]
    items = prefix + items_sorted
    return {"items": items, "truncated": len(seen) >= limit}


@router.get("/raw/{source}/{dataset}/series")
async def raw_dataset_series(
    source: str,
    dataset: str,
    t_col: str = Query(..., description="时间列"),
    v_col: str = Query(..., description="数值列"),
    o_col: str = Query(..., description="主筛选列 (O)"),
    o_val: str = Query(..., description="O 值"),
    i_col: str | None = Query(None, description="次筛选列 (I)"),
    i_val: str | None = Query(None, description="I 值"),
    max_points: int = Query(_PREVIEW_MAX_POINTS, ge=10, le=20000),
):
    """按 O[+I] 键值筛选, 返回 (T,V) 时间序列。"""
    import pandas as pd
    ds_dir = _safe_raw_dataset_dir(source, dataset)
    files = _list_raw_data_files(ds_dir)
    if not files:
        return {"points": [], "count": 0}

    use_cols = list({t_col, v_col, o_col})
    if i_col and i_col != o_col:
        use_cols.append(i_col)

    frames: list = []
    for f in files:
        try:
            if f.suffix == ".parquet":
                df = pd.read_parquet(str(f), columns=use_cols)
            else:
                df = pd.read_csv(str(f), usecols=use_cols)
        except Exception:
            continue
        missing = [c for c in use_cols if c not in df.columns]
        if missing:
            continue
        mask = df[o_col].astype(str) == o_val
        if i_col and i_val is not None:
            mask &= df[i_col].astype(str) == i_val
        sub = df.loc[mask, [t_col, v_col]]
        if not sub.empty:
            frames.append(sub)

    if not frames:
        return {"points": [], "count": 0, "o_col": o_col, "o_val": o_val, "v_col": v_col, "t_col": t_col}

    out = pd.concat(frames, ignore_index=True)
    out[t_col] = pd.to_datetime(out[t_col], errors="coerce")
    out = out.dropna(subset=[t_col, v_col]).sort_values(t_col)

    total = len(out)
    if total > max_points:
        step = max(1, total // max_points)
        out = out.iloc[::step].head(max_points)

    points = [
        [int(ts.timestamp() * 1000), float(v) if pd.notna(v) else None]
        for ts, v in zip(out[t_col], out[v_col])
    ]
    return {
        "points": points,
        "count": len(points),
        "total": total,
        "o_col": o_col, "o_val": o_val,
        "i_col": i_col, "i_val": i_val,
        "t_col": t_col, "v_col": v_col,
    }


# ── label 解析缓存 (instrument code → 中文名) ─────────
_LABEL_CACHE: dict[str, dict[str, str]] = {}


def _load_label_dict(kind: str) -> dict[str, str]:
    """根据 kind ('cn_eq_stock'/'cn_cm_fut'/'cn_eq_index'/...) 加载 code→中文名 dict.

    优先使用 ricequant 的 snapshot.parquet (列名固定 + .SZ/.SH 后缀), 回退到 gild basicinfo.
    缓存到 _LABEL_CACHE.
    """
    import pandas as pd
    if kind in _LABEL_CACHE:
        return _LABEL_CACHE[kind]

    table: dict[str, str] = {}
    candidates: list[tuple[Path, str, str]] = []  # (path, code_col, label_col)

    if kind == "cn_eq_stock":
        candidates = [
            (RAW_DIR / "ricequant" / "cn_cs_instrument" / "snapshot.parquet", "secu_code", "symbol"),
            (RAW_DIR / "gild" / "cn_eq_stock_basicinfo" / "all.parquet", "secu_code", "secu_abbr"),
        ]
    elif kind == "cn_cm_fut":
        candidates = [
            (RAW_DIR / "ricequant" / "cn_fut_instrument" / "snapshot.parquet", "order_book_id", "symbol"),
        ]
    elif kind == "cn_eq_index":
        candidates = [
            (RAW_DIR / "ricequant" / "cn_eq_index_basicinfo" / "snapshot.parquet", "secu_code", "symbol"),
            (RAW_DIR / "gild" / "cn_eq_index_basicinfo" / "all.parquet", "secucode", "secuabbr"),
            (RAW_DIR / "gild" / "cn_eq_index_basicinfo" / "all.parquet", "secu_code", "secu_abbr"),
        ]
    elif kind == "cn_fund":
        candidates = [
            (RAW_DIR / "ricequant" / "cn_fund_instrument" / "snapshot.parquet", "order_book_id", "symbol"),
            (RAW_DIR / "gild" / "cn_fund_basicinfo" / "all.parquet", "secu_code", "secu_abbr"),
        ]
    elif kind == "cn_bond_convert":
        candidates = [
            (RAW_DIR / "ricequant" / "cn_cb_instrument" / "snapshot.parquet", "order_book_id", "symbol"),
        ]

    import pyarrow.parquet as pqlib
    for path, code_col, label_col in candidates:
        if not path.exists():
            continue
        try:
            # 列存在性预检, 跨 source 列名不一致时静默跳过
            schema_cols = set(pqlib.read_schema(str(path)).names)
            if code_col not in schema_cols or label_col not in schema_cols:
                continue
            df = pd.read_parquet(str(path), columns=[code_col, label_col])
            for code, label in zip(df[code_col].astype(str), df[label_col].astype(str)):
                if code and code != "nan" and label and label != "nan" and code not in table:
                    table[code] = label
        except Exception:
            continue

    _LABEL_CACHE[kind] = table
    return table


def _infer_label_kind(matrix_name: str) -> str | None:
    """从 matrix 命名推断 instrument 类型. 名字一般是 <source>_<region>_<asset>_..."""
    lname = matrix_name.lower()
    # 顺序敏感: bond_convert 优先于 cn_bond, fund 优先于 cn_eq_stock 否则 fund 会被吃掉
    if "_cn_bond_convert" in lname or "_cn_bond_cb" in lname:
        return "cn_bond_convert"
    if "_cn_cm_fut" in lname or "_cn_cmft_" in lname:
        return "cn_cm_fut"
    if "_cn_eq_index" in lname or "_cn_fi_index" in lname:
        return "cn_eq_index"
    if "_cn_fund" in lname:
        return "cn_fund"
    if "_cn_eq_stock" in lname:
        return "cn_eq_stock"
    return None


@router.get("/matrix/{name}/columns")
async def matrix_columns(name: str, q: str = "", limit: int = Query(_PREVIEW_DISTINCT_LIMIT, ge=1, le=20000)):
    """枚举 matrix 列 (asset 代码 / 字段名); 支持前缀模糊; 附带中文 label (若可推断)."""
    adapter = _matrix_adapter()
    if not adapter.exists(name):
        raise HTTPException(status_code=404, detail=f"matrix 不存在: {name}")
    try:
        column_info = adapter.list_columns(name, warn_stale=False)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=f"读取 matrix 列失败: {exc}") from exc
    index_cols = set(column_info.get("index_columns") or [])
    data_cols = list(column_info.get("data_columns") or column_info.get("columns") or [])

    # 中文 label 解析
    kind = _infer_label_kind(name)
    label_dict = _load_label_dict(kind) if kind else {}

    def _label(code: str) -> str:
        if not label_dict:
            return ""
        # 直接命中
        if code in label_dict:
            return label_dict[code]
        # 去掉 .SZ/.SH 后缀再试 (gild basicinfo 的 secu_code 不带后缀)
        stripped = code.split(".")[0]
        return label_dict.get(stripped, "")

    if q:
        ql = q.lower()
        # 同时按 code 和 label 模糊匹配
        data_cols = [c for c in data_cols if ql in c.lower() or (label_dict and ql in _label(c).lower())]
    truncated = len(data_cols) > limit
    items = [{"code": c, "label": _label(c) or c} for c in data_cols[:limit]]
    return {
        "items": items,
        "total": len(data_cols),
        "truncated": truncated,
        "index_cols": sorted(index_cols),
        "label_kind": kind or "",
    }


@router.get("/matrix/{name}/series")
async def matrix_series(
    name: str,
    col: str = Query(..., description="列名 (asset code 或字段)"),
    max_points: int = Query(_PREVIEW_MAX_POINTS, ge=10, le=20000),
):
    """按列取 matrix 时间序列 — 输出 (timestamp_ms, value)。"""
    import pandas as pd
    adapter = _matrix_adapter()
    if not adapter.exists(name):
        raise HTTPException(status_code=404, detail=f"matrix 不存在: {name}")
    try:
        schema_names = set(adapter.list_columns(name, warn_stale=False).get("data_columns") or [])
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=f"读取 matrix schema 失败: {exc}") from exc
    if col not in schema_names:
        # 探测事件存在型稀疏存储 matrix, 给出语义提示而非泛 "列不存在".
        # 不能用 "OTV" 单关键字 — "OTV: ..." 在 .md '数据变形描述' 中是通用前缀
        # (One-To-Value 等), 不专指稀疏. 用明确的消费端约定关键字组合判定.
        _, md_path = _matrix_asset_paths(name)
        hint = ""
        if md_path.exists():
            md_text = md_path.read_text(encoding="utf-8", errors="ignore")
            if "事件存在型" in md_text or "fillna(0)" in md_text or "稀疏存储" in md_text:
                hint = " (本 matrix 为事件存在型稀疏存储, 该资产可能从未发生过此事件)"
        raise HTTPException(status_code=404, detail=f"列不存在: {col}{hint}")
    try:
        df = adapter.get_matrix(name, warn_stale=False)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"读取列失败 {col}: {e}")

    selected_col = col
    if selected_col not in df.columns:
        translated_col = str(col)
        try:
            from quant_core.data.adapter.code_style import translate

            translated_col = translate(str(col), "wind")
        except Exception:
            pass
        if translated_col in df.columns:
            selected_col = translated_col
    if selected_col not in df.columns:
        raise HTTPException(status_code=404, detail=f"列不存在: {col}")

    s = df[selected_col].dropna()
    # MultiIndex (ann_date, biz_date) → 用 biz_date 做 x; 单 index 直接用
    if isinstance(s.index, pd.MultiIndex):
        names = list(s.index.names)
        x_name = "biz_date" if "biz_date" in names else names[-1]
        x_vals = s.index.get_level_values(x_name)
    else:
        x_name = s.index.name or "index"
        x_vals = s.index

    # 转 ts
    try:
        x_ts = pd.to_datetime(x_vals, errors="coerce")
    except Exception:
        x_ts = pd.Series(x_vals)

    out = pd.DataFrame({"ts": x_ts, "v": s.values}).dropna(subset=["ts", "v"])
    out = out.sort_values("ts")

    total = len(out)
    if total > max_points:
        step = max(1, total // max_points)
        out = out.iloc[::step].head(max_points)

    points = [
        [int(ts.timestamp() * 1000), float(v) if pd.notna(v) else None]
        for ts, v in zip(out["ts"], out["v"])
    ]
    return {"points": points, "count": len(points), "total": total, "col": col, "x_name": x_name}


@router.get("/factor-data-status")
async def factor_data_status():
    """For each standard factor: its matrix deps + cache status (compact, for factor list view)."""
    try:
        from quant_core.state_index import query
        entities = query.list_entities(
            "factor_standard",
            with_deps=True,
            with_cache=True,
            active_only=True,
        )
    except Exception:  # noqa: BLE001
        return {"items": []}

    items = []
    for e in entities:
        fc = e.get("entity_code", "")
        style = e.get("category", "")

        matrix_deps: list[str] = [
            d["dep_code"] for d in e.get("dependencies", [])
            if d.get("dep_type") == "matrix"
        ]

        matrix_status: list[dict] = []
        matrix_watermarks: list[str] = []
        adapter = _matrix_adapter()
        for dep in matrix_deps:
            pq, md = _matrix_asset_paths(dep)
            exists = adapter.exists(dep)
            mtime = _matrix_mtime_str(pq) if exists else ""
            md_info = _parse_matrix_md(md) if exists else {}
            watermark = _watermark_from_time_range(str(md_info.get("time_range", "")))
            if watermark:
                matrix_watermarks.append(watermark)
            matrix_status.append({
                "name": dep,
                "exists": exists,
                "mtime": mtime,
                "update_time": md_info.get("update_time", "") or mtime,
                "time_range": md_info.get("time_range", ""),
                "watermark_date": watermark,
                "frequency": md_info.get("frequency", ""),
            })

        all_matrix_ok = all(ms["exists"] for ms in matrix_status) if matrix_status else False

        cache_status = "missing"
        cache_first_date = ""
        cache_last_date = ""
        cache_gap = -1
        cache_updated_at = ""
        last_run_end = _iso_text(e.get("last_run_end"))
        factor_updated_at = ""
        standard_updated_at = ""
        source_path = str(e.get("source_path") or "")
        if source_path:
            package_dir = (PROJECT_ROOT / source_path).resolve()
            # standard 包当前结构只含 factor.py (类属性 + StateIndex)
            standard_updated_at = _latest_mtime_iso([package_dir / "factor.py"]) or _mtime_iso(package_dir)
        name_lower = fc.lower()
        if FACTOR_RESULT_DIR.exists():
            cache_path = FACTOR_RESULT_DIR / name_lower
            if cache_path.exists():
                cache_dirs = [cache_path]
                child_dir = cache_path / fc.upper()
                if child_dir.exists():
                    cache_dirs.insert(0, child_dir)
                meta_dir = next((p for p in cache_dirs if (p / "meta.md").exists()), cache_path)
                meta = _parse_cache_meta(meta_dir / "meta.md")
                score_paths = [p / "score.parquet" for p in cache_dirs if (p / "score.parquet").exists()]
                if not score_paths:
                    score_paths = list(cache_path.glob("*/score.parquet"))
                cache_updated_at = _latest_mtime_iso(score_paths)
                cache_first_date = meta.get("first_date", "")[:10]
                cache_last_date = meta.get("last_date", "")[:10] or str(e.get("last_date") or "")[:10]
                if cache_last_date:
                    from datetime import date as dt_date
                    try:
                        ld = dt_date.fromisoformat(cache_last_date)
                        td = dt_date.today()
                        cache_gap = (td - ld).days
                        stale_threshold = _factor_stale_days(matrix_deps)
                        cache_status = "ok" if cache_gap <= stale_threshold else "stale"
                    except ValueError:
                        cache_status = "missing"
                else:
                    cache_status = "missing"
        factor_updated_at = cache_updated_at or last_run_end or standard_updated_at
        upstream_watermark = _min_iso_date(matrix_watermarks)
        data_watermark = cache_last_date or upstream_watermark

        items.append({
            "factor_code": fc,
            "name": fc.lower(),
            "style": style,
            "matrix_deps": matrix_status,
            "all_matrix_ok": all_matrix_ok,
            "matrix_count": len(matrix_deps),
            "cache_status": cache_status,
            "cache_first_date": cache_first_date,
            "cache_last_date": cache_last_date,
            "cache_gap_days": cache_gap,
            "stale_threshold": _factor_stale_days(matrix_deps),
            "factor_updated_at": factor_updated_at,
            "cache_updated_at": cache_updated_at,
            "standard_updated_at": standard_updated_at,
            "data_watermark_date": data_watermark,
            "upstream_watermark_date": upstream_watermark,
            "last_run_end": last_run_end,
            "state_updated_at": _iso_text(e.get("updated_at")),
        })

    return {"items": items}


# ---------------------------------------------------------------------------
# /locate-hint — 自然语言数据问题 → 节点 + 列定位指令 (sonnet)
# 流程: 前端把当前可见的 matrix / raw_dataset / cache 候选名传过来 (避免幻觉),
# sonnet 读用户描述后返回严格 JSON, 前端拿到后驱动 lockedAnchorIds + 抽屉 + 预览面板.
# ---------------------------------------------------------------------------


class LocateHintCandidate(BaseModel):
    kind: str  # 'matrix' | 'raw_dataset' | 'cache'
    name: str  # matrix name 全称 / raw 'source/dataset' / cache factor_name


class LocateHintRequest(BaseModel):
    problem: str
    candidates: list[LocateHintCandidate]
    agent: AgentEngine | None = None


class LocateHintResponse(BaseModel):
    hint_id: str = ""                  # md5(problem)[:12], 前端写 URL ?hint=<id> 用于刷新恢复
    problem: str = ""                  # 原始问题文本回显, GET 回放时供 Modal 重填
    target_kind: Optional[str] = None  # 'matrix' | 'raw_dataset' | 'cache' | None
    target_name: Optional[str] = None  # 命中候选 name; 未命中为 None
    column: Optional[str] = None       # matrix 列代码 / raw 主筛选值 (asset code); 无则 None
    asset_codes: list[str] = []        # 从问题中提取的资产代码列表 (供前端展示)
    date_range: Optional[dict] = None  # {"from": "YYYY-MM-DD", "to": "YYYY-MM-DD"}
    rationale: str = ""                # 一句中文说明
    llm_ok: bool = True                # sonnet 调用是否成功; 失败时走 fallback 启发式
    model: str = "sonnet"


_TICKER_RE = re.compile(r"\b(\d{6})\.([A-Z]{1,5})\b")
_DATE_RE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")


def _heuristic_locate(problem: str, candidates: list[LocateHintCandidate]) -> dict:
    """sonnet 不可用时的启发式回退: 关键词 score + ticker / 日期正则."""
    tickers = _TICKER_RE.findall(problem)
    asset_codes = [f"{a}.{b}" for a, b in tickers]
    dates = _DATE_RE.findall(problem)
    date_range = None
    if dates:
        date_range = {
            "from": f"{dates[0][0]}-{dates[0][1]}-{dates[0][2]}",
            "to": f"{dates[-1][0]}-{dates[-1][1]}-{dates[-1][2]}",
        }
    problem_lc = problem.lower()
    best: tuple[int, LocateHintCandidate | None] = (0, None)
    for c in candidates:
        score = 0
        if c.name.lower() in problem_lc:
            score += 100
        for tok in re.split(r"[_/\s]+", c.name.lower()):
            if len(tok) >= 4 and tok in problem_lc:
                score += 10
        if score > best[0]:
            best = (score, c)
    target = best[1]
    column = ""
    if target and asset_codes:
        ac = asset_codes[0]
        if target.kind == "matrix":
            column = ac.split(".")[0]
        else:
            column = ac
    return {
        "target_kind": target.kind if target else None,
        "target_name": target.name if target else None,
        "column": column or None,
        "asset_codes": asset_codes,
        "date_range": date_range,
        "rationale": (
            f"(sonnet 不可用, 回退关键词命中: 候选 \"{target.name}\")"
            if target else "(sonnet 不可用, 未在候选清单中匹配到节点关键词)"
        ),
        "llm_ok": False,
        "model": "fallback",
    }


def _agent_locate(problem: str, candidates: list[LocateHintCandidate], engine: AgentEngine) -> Optional[dict]:
    """调所选 agent 把 problem 映射到 (kind, name, column).

    返回 dict (含 llm_ok=True) 或 None (调用失败/无法解析). 候选数量控制在
    ~400 内 (前端通常发 ~200-300 项), 避免 prompt 超长.
    """
    cand_lines: list[str] = []
    for c in candidates[:400]:
        cand_lines.append(f"- [{c.kind}] {c.name}")
    cand_text = "\n".join(cand_lines)
    instruction = textwrap.dedent(
        f"""\
        你是 AQH 数据视图的"智能定位助手". 用户在拓扑图前输入了一段数据问题,
        你的任务是从下列候选清单中挑出最相关的一个数据节点, 并给出该节点中
        需要重点检视的列 (matrix 是列代码 / raw_dataset 是主筛选值 / cache 是字段),
        让用户能立刻打开该节点的时序图查看现状.

        候选清单 (格式: `- [kind] name`):
        {cand_text}

        用户问题原文:
        ---
        {problem}
        ---

        严格输出 JSON, 不要任何额外解释 / 代码块包裹, schema:
        {{
          "target_kind": "matrix" | "raw_dataset" | "cache" | null,
          "target_name": "...",        // 必须完全等于候选清单中某个 name; 未命中填 null
          "column": "...",              // matrix 列代码 (如 '600603' 或 '600603.SH') / raw 主筛选值; 无填 null
          "asset_codes": ["..."],       // 用户问题中出现的全部股票/合约代码 (含交易所后缀)
          "date_range": null | {{"from": "YYYY-MM-DD", "to": "YYYY-MM-DD"}},
          "rationale": "一句中文说明你为什么选这个节点 + 这个列"
        }}
        """
    )
    try:
        proc = run_one_shot(engine, instruction, cwd=str(PROJECT_ROOT), model="sonnet", timeout=60)
    except (HTTPException, subprocess.TimeoutExpired):
        return None
    if proc.returncode != 0:
        return None
    raw = extract_agent_text(engine, proc.stdout)
    m = re.search(r"\{[\s\S]*\}", raw)
    if not m:
        return None
    try:
        parsed = json.loads(m.group(0))
    except json.JSONDecodeError:
        return None
    valid_kinds = {"matrix", "raw_dataset", "cache", None}
    if parsed.get("target_kind") not in valid_kinds:
        parsed["target_kind"] = None
        parsed["target_name"] = None
    if parsed.get("target_name"):
        cand_names = {c.name for c in candidates}
        if parsed["target_name"] not in cand_names:
            parsed["target_kind"] = None
            parsed["target_name"] = None
    parsed["asset_codes"] = parsed.get("asset_codes") or []
    parsed["llm_ok"] = True
    parsed["model"] = "sonnet" if engine == "claude" else "codex"
    return parsed


@router.post("/locate-hint", response_model=LocateHintResponse)
async def locate_hint(body: LocateHintRequest):
    """AI 辅助数据定位 — 用户用自然语言描述数据异常, sonnet 返回结构化指令.

    成功后把完整 response 写入进程内 LRU (key=md5(problem)[:12]), 前端将该 id
    挂到 URL ?hint=<id> 上, 刷新页面后通过 GET /locate-hint/{hint_id} 恢复.
    """
    if not body.problem.strip():
        raise HTTPException(400, "problem 不能为空")
    if not body.candidates:
        raise HTTPException(400, "candidates 不能为空 (前端需把当前可见节点传过来防幻觉)")
    engine = body.agent or get_default_agent_engine()
    parsed = _agent_locate(body.problem, body.candidates, engine)
    if parsed is None:
        parsed = _heuristic_locate(body.problem, body.candidates)
    hid = _hint_id(body.problem)
    payload = {**parsed, "hint_id": hid, "problem": body.problem}
    _hint_cache_set(hid, payload)
    return LocateHintResponse(**payload)


@router.get("/locate-hint/{hint_id}", response_model=LocateHintResponse)
async def locate_hint_get(hint_id: str):
    """按 hint_id 回放上次定位结果 — 用于 URL ?hint=<id> 刷新恢复.

    LRU 未命中返回 404, 前端清掉 URL param 让用户重新发起.
    """
    payload = _hint_cache_get(hint_id)
    if payload is None:
        raise HTTPException(404, f"hint_id 未命中 (LRU 已淘汰或服务重启): {hint_id}")
    return LocateHintResponse(**payload)


# ---------------------------------------------------------------------------
# matrix update — detached agent call
# ---------------------------------------------------------------------------

class MatrixUpdateRequest(BaseModel):
    matrix_name: str
    engine: AgentEngine | None = None
    model: str | None = None

@router.post("/matrix-update")
async def matrix_update(body: MatrixUpdateRequest):
    """Trigger a detached agent to rebuild a single matrix."""
    import os as _os
    import subprocess as _subprocess
    import uuid as _uuid

    from web.backend.agent_runtime import detached_cmd

    engine = body.engine or get_default_agent_engine()
    model = body.model or "sonnet"
    name = body.matrix_name

    prompt = (
        f"/auto-data:matrix 请重建 matrix `{name}`。"
        f"使用 `build --from-registry {name} --force` 全量重建，"
        f"重建后验证水位和元数据。"
    )

    run_id = f"matrix_update__{name}__{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    runs_dir = PROJECT_ROOT / "logs" / "runs"
    runs_dir.mkdir(parents=True, exist_ok=True)
    log_file = runs_dir / f"{run_id}__session.log"
    log_fh = open(log_file, "w", encoding="utf-8")

    child_env = dict(_os.environ)
    child_env["AQH_RUN_ID"] = run_id

    session_id = str(_uuid.uuid4()) if engine == "claude" else ""
    cmd = detached_cmd(engine, prompt, model=model, session_id=session_id)

    try:
        _subprocess.Popen(
            cmd,
            cwd=str(PROJECT_ROOT),
            stdout=log_fh,
            stderr=_subprocess.STDOUT,
            stdin=_subprocess.DEVNULL,
            env=child_env,
            start_new_session=True,
        )
    except FileNotFoundError as e:
        log_fh.close()
        raise HTTPException(500, f"{engine} CLI 未找到: {e}")

    return {"run_id": run_id, "matrix_name": name, "engine": engine, "model": model}
