"""data router — 数据三层状态 + pipeline 概览

读取 .data/matrix/ .data/raw/ .data/cache/ data/pipeline/ 的真实文件系统状态。
"""
from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Query

router = APIRouter(tags=["data"])

PROJECT_ROOT = Path(__file__).resolve().parents[3]
MATRIX_DIR = PROJECT_ROOT / ".data" / "matrix"
RAW_DIR = PROJECT_ROOT / ".data" / "raw"
CACHE_DIR = PROJECT_ROOT / ".data" / "cache"
PIPELINE_DIR = PROJECT_ROOT / "data" / "pipeline" / "sources"
CATALOG_YAML = PROJECT_ROOT / "factor" / "standard" / "catalog.yaml"


def _mtime_str(p: Path) -> str:
    try:
        return datetime.fromtimestamp(p.stat().st_mtime).strftime("%Y-%m-%d")
    except OSError:
        return ""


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
    info: dict = {"source": "", "time_range": "", "frequency": "", "scope": "", "raw_path": ""}
    if not md_path.exists():
        return info
    text = md_path.read_text(encoding="utf-8")

    # ── new wiki-link 上游 → raw_path + source
    m = re.search(r"\[\[raw/([^/]+)/([^/|\]]+)", text)
    if m:
        info["source"] = m.group(1)
        info["raw_path"] = f".data/raw/{m.group(1)}/{m.group(2)}/"

    # ── matrix→matrix 上游 (derived 类 matrix 的 `> 上游: 同 [[matrix/<name>|alias]]`)
    info["matrix_upstream"] = []
    for mm in re.finditer(r"\[\[matrix/([^|\]]+)", text):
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
    matrix_count = len(list(MATRIX_DIR.glob("*.parquet"))) if MATRIX_DIR.exists() else 0

    raw_sources = {}
    if RAW_DIR.exists():
        for src in sorted(RAW_DIR.iterdir()):
            if src.is_dir() and not src.name.startswith(".") and src.name not in _RAW_SKIP_SOURCES:
                sub_count = sum(1 for d in src.iterdir() if d.is_dir() and not d.name.startswith("."))
                raw_sources[src.name] = sub_count

    cache_factor_count = 0
    cache_styles: dict[str, int] = {}
    factor_cache = CACHE_DIR / "factor"
    if factor_cache.exists():
        for style_dir in factor_cache.iterdir():
            if style_dir.is_dir():
                factors = [d for d in style_dir.iterdir() if d.is_dir()]
                cache_styles[style_dir.name] = len(factors)
                cache_factor_count += len(factors)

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
    """List all matrix files with metadata (fast: reads parquet footer only)."""
    import pyarrow.parquet as pqlib

    if not MATRIX_DIR.exists():
        return {"items": [], "total": 0}

    items = []
    for pq in sorted(MATRIX_DIR.glob("*.parquet")):
        name = pq.stem
        if q and q.lower() not in name.lower():
            continue

        stat = pq.stat()
        md_path = MATRIX_DIR / f"{name}.md"
        md_info = _parse_matrix_md(md_path)

        try:
            meta = pqlib.read_metadata(pq)
            rows = meta.num_rows
            cols = meta.num_columns
        except Exception:
            rows, cols = 0, 0

        items.append({
            "name": name,
            "source": md_info.get("source", name.split("_")[0]),
            "rows": rows,
            "cols": cols,
            "size_mb": round(stat.st_size / 1024**2, 1),
            "mtime": _mtime_str(pq),
            "time_range": md_info.get("time_range", ""),
            "frequency": md_info.get("frequency", ""),
            "scope": md_info.get("scope", ""),
            "raw_path": md_info.get("raw_path", ""),
            "matrix_upstream": md_info.get("matrix_upstream", []),
            "has_md": md_path.exists(),
            "update_time": md_info.get("update_time", ""),
        })

    return {"items": items, "total": len(items)}


@router.get("/matrix/{name}")
async def matrix_detail(name: str):
    """Single matrix detail — metadata + sample stats."""
    import pyarrow.parquet as pqlib

    pq_path = MATRIX_DIR / f"{name}.parquet"
    md_path = MATRIX_DIR / f"{name}.md"

    if not pq_path.exists():
        return {"error": "not found", "name": name}

    md_info = _parse_matrix_md(md_path)
    md_content = md_path.read_text(encoding="utf-8") if md_path.exists() else ""

    try:
        meta = pqlib.read_metadata(pq_path)
        rows = meta.num_rows
        cols = meta.num_columns
    except Exception:
        rows, cols = 0, 0
    first_date = ""
    last_date = ""

    consumers = _find_matrix_consumers(name)

    return {
        "name": name,
        "rows": rows,
        "cols": cols,
        "size_mb": round(pq_path.stat().st_size / 1024**2, 1),
        "mtime": _mtime_str(pq_path),
        "first_date": first_date,
        "last_date": last_date,
        "md_content": md_content,
        "consumers": consumers,
        **md_info,
    }


def _find_matrix_consumers(matrix_name: str) -> list[dict]:
    """Find which standard factors depend on a given matrix."""
    consumers = []
    if not CATALOG_YAML.exists():
        return consumers
    import yaml
    data = yaml.safe_load(CATALOG_YAML.read_text(encoding="utf-8"))
    factors = data.get("factors", []) if data else []

    for f in factors:
        sp = f.get("standard_path", "")
        fp = PROJECT_ROOT / sp / "factor.py" if sp else None
        if not fp or not fp.exists():
            continue
        code = fp.read_text(encoding="utf-8")
        if matrix_name in code:
            consumers.append({
                "factor_code": f.get("factor_code", ""),
                "name": f.get("name", ""),
                "style": f.get("style", ""),
            })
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


@router.get("/cache/factors")
async def cache_factors():
    """List cached factor data with status from meta.md."""
    factor_cache = CACHE_DIR / "factor"
    if not factor_cache.exists():
        return {"items": []}

    items = []
    for style_dir in sorted(factor_cache.iterdir()):
        if not style_dir.is_dir():
            continue
        style = style_dir.name
        for factor_dir in sorted(style_dir.iterdir()):
            if not factor_dir.is_dir():
                continue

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

            items.append({
                "factor_name": factor_dir.name,
                "style": style,
                "factor_code": meta.get("factor_code", factor_dir.name.upper()),
                "display_name": meta.get("factor_name", ""),
                "origin": meta.get("origin", ""),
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


@router.get("/factor-data-status")
async def factor_data_status():
    """For each standard factor: its matrix deps + cache status (compact, for factor list view)."""
    import yaml

    if not CATALOG_YAML.exists():
        return {"items": []}

    data = yaml.safe_load(CATALOG_YAML.read_text(encoding="utf-8"))
    factors = data.get("factors", []) if data else []

    factor_cache = CACHE_DIR / "factor"

    items = []
    for f in factors:
        fc = f.get("factor_code", "")
        style = f.get("style", "")
        sp = f.get("standard_path", "")

        # Parse matrix deps from factor.py
        matrix_deps: list[str] = []
        fp = PROJECT_ROOT / sp / "factor.py" if sp else None
        if fp and fp.exists():
            code = fp.read_text(encoding="utf-8")
            var_map: dict[str, str] = {}
            for m in re.finditer(r'^([A-Za-z_]\w*)\s*=\s*"([^"]+)"', code, re.MULTILINE):
                var_map[m.group(1)] = m.group(2)
            for m in re.finditer(r'Dependency\(\s*"([^"]+)"', code):
                if m.group(1) not in matrix_deps:
                    matrix_deps.append(m.group(1))
            for m in re.finditer(r'Dependency\(\s*([A-Za-z_]\w+)\s*[,)]', code):
                val = var_map.get(m.group(1), "")
                if val and val not in matrix_deps:
                    matrix_deps.append(val)

        # Matrix availability
        matrix_status: list[dict] = []
        for dep in matrix_deps:
            pq = MATRIX_DIR / f"{dep}.parquet"
            exists = pq.exists()
            mtime = _mtime_str(pq) if exists else ""
            matrix_status.append({"name": dep, "exists": exists, "mtime": mtime})

        all_matrix_ok = all(ms["exists"] for ms in matrix_status) if matrix_status else False

        # Cache availability
        cache_status = "missing"
        cache_last_date = ""
        cache_gap = -1
        name_lower = fc.lower()
        if factor_cache.exists():
            cache_path = factor_cache / style / name_lower
            if not cache_path.exists():
                for s_dir in factor_cache.iterdir():
                    if s_dir.is_dir():
                        candidate = s_dir / name_lower
                        if candidate.exists():
                            cache_path = candidate
                            break
            if cache_path.exists():
                meta = _parse_cache_meta(cache_path / "meta.md")
                cache_last_date = meta.get("last_date", "")[:10]
                if cache_last_date:
                    from datetime import date as dt_date
                    try:
                        ld = dt_date.fromisoformat(cache_last_date)
                        td = dt_date.today()
                        cache_gap = (td - ld).days
                        cache_status = "ok" if cache_gap <= 2 else "stale"
                    except ValueError:
                        cache_status = "missing"
                else:
                    cache_status = "missing"

        items.append({
            "factor_code": fc,
            "name": f.get("name", ""),
            "style": style,
            "matrix_deps": matrix_status,
            "all_matrix_ok": all_matrix_ok,
            "matrix_count": len(matrix_deps),
            "cache_status": cache_status,
            "cache_last_date": cache_last_date,
            "cache_gap_days": cache_gap,
        })

    return {"items": items}
