"""data router — 数据三层状态 + pipeline 概览

读取 .data/matrix/ .data/raw/ .data/cache/ data/pipeline/ 的真实文件系统状态。
"""
from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query

router = APIRouter(tags=["data"])

_PREVIEW_MAX_POINTS = 5000
_PREVIEW_DISTINCT_LIMIT = 500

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
    limit: int = Query(_PREVIEW_DISTINCT_LIMIT, ge=1, le=2000),
):
    """枚举某列 distinct 值 (跨全部文件汇总, 截断); 可选用 filter_col=val 限定."""
    import pandas as pd
    ds_dir = _safe_raw_dataset_dir(source, dataset)
    files = _list_raw_data_files(ds_dir)
    if not files:
        return {"items": []}

    use_cols = [col]
    if filter_col and filter_col != col:
        use_cols.append(filter_col)

    seen: set = set()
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
            seen.add(sv)
            if len(seen) >= limit:
                break
        if len(seen) >= limit:
            break

    items = sorted(seen, key=lambda x: (len(x), x))[:limit]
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
    import pyarrow.parquet as pqlib
    pq_path = MATRIX_DIR / f"{name}.parquet"
    if not pq_path.exists():
        raise HTTPException(status_code=404, detail=f"matrix 不存在: {name}")
    schema = pqlib.read_schema(str(pq_path))
    all_cols = [c for c in schema.names]
    # 推测 index 字段, 排除掉; 优先用 pandas metadata
    index_cols: set = set()
    try:
        meta = pqlib.read_metadata(str(pq_path)).metadata or {}
        import json as _json
        pd_meta_raw = meta.get(b"pandas")
        if pd_meta_raw:
            pd_meta = _json.loads(pd_meta_raw.decode("utf-8"))
            for ic in pd_meta.get("index_columns", []):
                if isinstance(ic, str):
                    index_cols.add(ic)
    except Exception:
        pass
    data_cols = [c for c in all_cols if c not in index_cols and not c.startswith("__")]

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
    pq_path = MATRIX_DIR / f"{name}.parquet"
    if not pq_path.exists():
        raise HTTPException(status_code=404, detail=f"matrix 不存在: {name}")
    try:
        df = pd.read_parquet(str(pq_path), columns=[col])
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"读取列失败 {col}: {e}")
    if col not in df.columns:
        raise HTTPException(status_code=404, detail=f"列不存在: {col}")

    s = df[col].dropna()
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
