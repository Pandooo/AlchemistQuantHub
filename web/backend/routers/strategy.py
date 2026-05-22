"""strategy router — 策略页 API

读取真实平台数据: strategy/standard/catalog.yaml + strategy/research/ + pipeline/strategy_standard/
"""
from __future__ import annotations

import re
from datetime import datetime, date as dt_date
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

router = APIRouter(tags=["strategy"])

PROJECT_ROOT = Path(__file__).resolve().parents[3]
STANDARD_DIR = PROJECT_ROOT / "strategy" / "standard"
CATALOG_PATH = STANDARD_DIR / "catalog.yaml"
RESEARCH_DIR = PROJECT_ROOT / "strategy" / "research"
PIPELINE_DIR = PROJECT_ROOT / "data" / "pipeline" / "sources" / "strategy_standard"
REGISTRY_PATH = PIPELINE_DIR / "registry.yaml"
CACHE_DIR = PROJECT_ROOT / ".data" / "cache" / "strategy"
TAGS_SCHEMA_PATH = STANDARD_DIR / "_tags_schema.yaml"


def _mtime_str(p: Path) -> str:
    try:
        return datetime.fromtimestamp(p.stat().st_mtime).strftime("%Y-%m-%d")
    except OSError:
        return ""


def _parse_catalog() -> list[dict]:
    if not CATALOG_PATH.exists():
        return []
    import yaml
    data = yaml.safe_load(CATALOG_PATH.read_text(encoding="utf-8"))
    return data.get("strategies", []) if data else []


def _parse_spec_header(spec_path: Path) -> dict:
    """Extract key metadata from SPEC.md header section."""
    info: dict = {
        "title": "", "source": "", "category": "", "horizon": "",
        "asset": "", "turnover": "", "strategy_code": "", "strategy_name": "", "version": "",
    }
    if not spec_path.exists():
        return info
    text = spec_path.read_text(encoding="utf-8")

    for key, pattern in [
        ("title", r"^#\s+(.+?)(?:\n|$)"),
        ("strategy_code", r"\*\*strategy_code\*\*:\s*`([^`]+)`"),
        ("strategy_name", r"\*\*strategy_name\*\*:\s*`([^`]+)`"),
        ("source", r"\*\*来源报告\*\*:\s*`([^`]+)`"),
        ("category", r"\*\*category\*\*:\s*`([^`]+)`"),
        ("horizon", r"\*\*horizon\*\*:\s*`([^`]+)`"),
        ("asset", r"\*\*asset\*\*:\s*`([^`]+)`"),
        ("turnover", r"\*\*turnover\*\*:\s*`([^`]+)`"),
    ]:
        m = re.search(pattern, text, re.MULTILINE)
        if m:
            info[key] = m.group(1).strip()

    if not info["title"]:
        first_line = text.strip().split("\n")[0] if text.strip() else ""
        if first_line.startswith("# "):
            info["title"] = first_line[2:].strip()

    return info


def _scan_research_strategies() -> list[dict]:
    """Scan strategy/research/ for all research strategies."""
    items = []
    if not RESEARCH_DIR.exists():
        return items

    for user_dir in sorted(RESEARCH_DIR.iterdir()):
        if not user_dir.is_dir() or user_dir.name.startswith("."):
            continue
        user = user_dir.name
        for cat_dir in sorted(user_dir.iterdir()):
            if not cat_dir.is_dir() or cat_dir.name.startswith("."):
                continue
            category = cat_dir.name
            for strat_dir in sorted(cat_dir.iterdir()):
                if not strat_dir.is_dir() or strat_dir.name.startswith("."):
                    continue
                name = strat_dir.name
                spec_path = strat_dir / "SPEC.md"
                align_path = strat_dir / "ALIGN_REPORT.md"
                strategy_py = strat_dir / "exploration" / "strategy.py"

                spec_info = _parse_spec_header(spec_path)

                rounds_dir = strat_dir / "rounds"
                rounds = []
                if rounds_dir.exists():
                    for rd in sorted(rounds_dir.iterdir()):
                        if rd.is_dir() and rd.name.startswith("r"):
                            has_report = (rd / "BACKTEST_REPORT.md").exists()
                            has_results = (rd / "results").is_dir()
                            rounds.append({
                                "round": rd.name,
                                "has_report": has_report,
                                "has_results": has_results,
                            })

                phase = "spec"
                if rounds:
                    phase = "backtest"
                elif strategy_py.exists():
                    phase = "construct"
                if align_path.exists():
                    phase = "align"

                merged = {**spec_info}
                merged.update({
                    "name": name,
                    "user": user,
                    "category": category or spec_info.get("category", ""),
                    "path": str(strat_dir.relative_to(PROJECT_ROOT)),
                    "has_spec": spec_path.exists(),
                    "has_align": align_path.exists(),
                    "has_code": strategy_py.exists(),
                    "phase": phase,
                    "rounds": rounds,
                    "mtime": _mtime_str(strat_dir),
                })
                items.append(merged)

    return items


def _scan_cache() -> list[dict]:
    """Scan .data/cache/strategy/ for cached strategy results."""
    items = []
    if not CACHE_DIR.exists():
        return items

    for cat_dir in sorted(CACHE_DIR.iterdir()):
        if not cat_dir.is_dir() or cat_dir.name.startswith("."):
            continue
        category = cat_dir.name
        for strat_dir in sorted(cat_dir.iterdir()):
            if not strat_dir.is_dir() or strat_dir.name.startswith("."):
                continue
            parquets = list(strat_dir.glob("*.parquet"))
            total_size = sum(p.stat().st_size for p in parquets)
            meta_path = strat_dir / "meta.md"
            has_meta = meta_path.exists()

            items.append({
                "name": strat_dir.name,
                "category": category,
                "parquet_count": len(parquets),
                "size_mb": round(total_size / 1024 ** 2, 1),
                "has_meta": has_meta,
                "mtime": _mtime_str(strat_dir),
            })

    return items


@router.get("/")
async def index():
    return {"router": "strategy", "status": "active"}


@router.get("/catalog")
async def catalog():
    """Standard strategies from catalog.yaml."""
    strategies = _parse_catalog()
    return {"strategies": strategies, "total": len(strategies)}


@router.get("/research")
async def research():
    """Scan strategy/research/ for all research strategies."""
    items = _scan_research_strategies()
    return {"items": items, "total": len(items)}


@router.get("/detail/{strategy_name}")
async def detail(strategy_name: str):
    """Return strategy detail: SPEC content + code if available."""
    research_items = _scan_research_strategies()
    match = next((s for s in research_items if s["name"] == strategy_name), None)

    if not match:
        standard = _parse_catalog()
        match = next(
            (s for s in standard if s.get("name", "") == strategy_name
             or s.get("strategy_code", "").lower() == strategy_name.lower()),
            None,
        )
        if match:
            sp = match.get("standard_path", "")
            code = ""
            spec = ""
            if sp:
                code_path = PROJECT_ROOT / sp / "strategy.py"
                spec_path = PROJECT_ROOT / sp / "SPEC.md"
                if code_path.exists():
                    code = code_path.read_text(encoding="utf-8")
                if spec_path.exists():
                    spec = spec_path.read_text(encoding="utf-8")
            return {**match, "code": code, "spec": spec, "layer": "standard"}

        return {"error": "not found", "strategy_name": strategy_name}

    strat_path = PROJECT_ROOT / match["path"]
    spec_content = ""
    code_content = ""
    align_content = ""

    spec_path = strat_path / "SPEC.md"
    if spec_path.exists():
        spec_content = spec_path.read_text(encoding="utf-8")

    code_path = strat_path / "exploration" / "strategy.py"
    if code_path.exists():
        code_content = code_path.read_text(encoding="utf-8")

    align_path = strat_path / "ALIGN_REPORT.md"
    if align_path.exists():
        align_content = align_path.read_text(encoding="utf-8")

    return {
        **match,
        "spec": spec_content,
        "code": code_content,
        "align": align_content,
        "layer": "research",
    }


@router.get("/research-rounds/{strategy_name}")
async def research_rounds(strategy_name: str):
    """List rounds for a research strategy with directory tree."""
    items = _scan_research_strategies()
    match = next((s for s in items if s["name"] == strategy_name), None)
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
        rounds.append({"round": rd.name, "files": tree})

    return {"rounds": rounds, "total": len(rounds)}


@router.get("/research-file/{strategy_name}")
async def research_file(strategy_name: str, path: str = ""):
    """Read a file from a research strategy's directory."""
    items = _scan_research_strategies()
    match = next((s for s in items if s["name"] == strategy_name), None)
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
        return {**base, "content_type": "csv", "content": "\n".join(lines[:50]), "total_lines": len(lines)}
    if suffix == ".parquet":
        try:
            import pyarrow.parquet as pq
            meta = pq.read_metadata(file_path)
            return {**base, "content_type": "parquet", "rows": meta.num_rows, "cols": meta.num_columns,
                    "content": f"Parquet: {meta.num_rows} rows × {meta.num_columns} cols\nSize: {size_kb} KB"}
        except Exception as e:
            return {**base, "content_type": "parquet", "content": f"无法读取: {e}"}
    if suffix == ".py":
        content = file_path.read_text(encoding="utf-8", errors="replace")
        return {**base, "content_type": "code", "content": content}
    if suffix in (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg"):
        return {**base, "content_type": "image", "content": ""}
    return {**base, "content_type": "binary", "content": f"二进制文件 ({size_kb} KB)"}


def _resolve_research_strategy_file(strategy_name: str, path: str) -> Path:
    items = _scan_research_strategies()
    match = next((s for s in items if s["name"] == strategy_name), None)
    if not match or not path:
        raise HTTPException(status_code=404, detail="not found")
    base = (PROJECT_ROOT / match["path"]).resolve()
    fp = (PROJECT_ROOT / match["path"] / path).resolve()
    if not str(fp).startswith(str(base)):
        raise HTTPException(status_code=403, detail="access denied")
    if not fp.exists() or not fp.is_file():
        raise HTTPException(status_code=404, detail="file not found")
    return fp


@router.get("/research-image/{strategy_name}")
async def research_image(strategy_name: str, path: str = ""):
    """Return a raw image bytes from a research strategy's directory."""
    fp = _resolve_research_strategy_file(strategy_name, path)
    suffix = fp.suffix.lower()
    media_type = {
        ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
        ".gif": "image/gif", ".webp": "image/webp", ".svg": "image/svg+xml",
    }.get(suffix, "application/octet-stream")
    return FileResponse(fp, media_type=media_type)


# ─────────────────────────────────────────────────────────────────────────
# Research Progress — auto-strategy 7 阶段进度, 优先读 strategy/research/catalog.yaml
# ─────────────────────────────────────────────────────────────────────────

RESEARCH_CATALOG_PATH = PROJECT_ROOT / "strategy" / "research" / "catalog.yaml"

# auto-strategy:strategy 命令定义的阶段顺序 (主线 + 旁路)
PROGRESS_PHASES = [
    "spec",
    "align_spec_only",
    "construct",
    "backtest",
    "align_full",
    "standardize",
    "experience",
]


def _load_research_catalog() -> dict[str, dict]:
    """读取 strategy/research/catalog.yaml, 返回 strategy_code → entry 映射 (大写键)."""
    if not RESEARCH_CATALOG_PATH.exists():
        return {}
    import yaml
    try:
        data = yaml.safe_load(RESEARCH_CATALOG_PATH.read_text(encoding="utf-8")) or {}
    except Exception:  # noqa: BLE001
        return {}
    out: dict[str, dict] = {}
    for entry in data.get("strategies", []) or []:
        sc = str(entry.get("strategy_code", "")).upper()
        if sc:
            out[sc] = entry
    return out


def _rounds_summary(strat_dir: Path) -> tuple[int, int, str]:
    """扫描 rounds/r{N}/ 实际目录, 返回 (round_count, latest_round_num, align_kind).

    align_kind: "" / "spec-only" / "r{N}" — 与 factor 行为对齐.
      - 无 ALIGN_REPORT.md → ""
      - 有 ALIGN_REPORT.md 但 round_count == 0 → "spec-only" (仅基于 SPEC 审计)
      - 有 ALIGN_REPORT.md 且 round_count > 0 → "r{latest_round}"
    """
    align_path = strat_dir / "ALIGN_REPORT.md"
    rounds_dir = strat_dir / "rounds"
    round_dirs = []
    if rounds_dir.exists():
        round_dirs = [rd for rd in rounds_dir.iterdir() if rd.is_dir() and rd.name.startswith("r") and rd.name[1:].isdigit()]
    round_count = len(round_dirs)
    latest_round = max((int(rd.name[1:]) for rd in round_dirs), default=0)

    if not align_path.exists():
        return round_count, latest_round, ""
    align_kind = "spec-only" if round_count == 0 else f"r{latest_round}"
    return round_count, latest_round, align_kind


def _derive_progress_from_scan(strat_item: dict, round_count: int, align_kind: str) -> dict:
    """catalog.yaml 未命中时, 从扫描信息推导出 7 阶段状态."""
    has_align = strat_item.get("has_align", False)
    has_code = strat_item.get("has_code", False)
    # standard 包是否存在: 由 catalog (_parse_catalog) 反向匹配 strategy_code
    standard_codes = {str(s.get("strategy_code", "")).upper() for s in _parse_catalog()}
    sc = str(strat_item.get("strategy_code") or strat_item.get("name", "")).upper()
    has_standard = sc in standard_codes

    phases = {
        "spec": "completed" if strat_item.get("has_spec") else "pending",
        "align_spec_only": "completed" if (has_align and align_kind == "spec-only") else "pending",
        "construct": "completed" if has_code else "pending",
        "backtest": "completed" if round_count > 0 else "pending",
        "align_full": "completed" if (has_align and align_kind and align_kind != "spec-only") else "pending",
        "standardize": "completed" if has_standard else "pending",
        "experience": "pending",  # 旁路, 不在 scan 范围
    }
    return phases


@router.get("/research-progress/{strategy_name}")
async def research_progress(strategy_name: str):
    """返回单个研究策略的 7 阶段进度 + round/审计上下文.

    数据源优先级: strategy/research/catalog.yaml → _scan_research_strategies + rounds 派生.
    """
    items = _scan_research_strategies()
    match = next((s for s in items if s["name"] == strategy_name), None)
    if not match:
        raise HTTPException(status_code=404, detail=f"research strategy not found: {strategy_name}")

    strategy_code = str(match.get("strategy_code") or match["name"]).upper()
    strat_dir = PROJECT_ROOT / match["path"]
    round_count, latest_round, align_kind = _rounds_summary(strat_dir)

    cat = _load_research_catalog()
    catalog_entry = cat.get(strategy_code)

    if catalog_entry:
        phases = dict(catalog_entry.get("phases") or {})
        for k in PROGRESS_PHASES:
            phases.setdefault(k, "pending")
        # P2 兜底: scan 真实状态优先于 catalog 派生 (catalog 可能滞后)
        if round_count > 0 and phases.get("backtest") == "pending":
            phases["backtest"] = "completed"
        scan_latest_str = f"r{latest_round}" if latest_round else ""
        return {
            "strategy_name": strategy_name,
            "strategy_code": catalog_entry.get("strategy_code", strategy_code),
            "source": "catalog",
            "phases": phases,
            "phase_order": PROGRESS_PHASES,
            "latest_round": scan_latest_str or catalog_entry.get("latest_round", ""),
            "round_count": round_count,
            "spec_version": catalog_entry.get("spec_version", ""),
            "source_report": catalog_entry.get("source_report", ""),
            "doc_id": catalog_entry.get("doc_id", ""),
            "architecture": catalog_entry.get("architecture", ""),
            "factor_classes_declared": None,
            "backtest_suspect_latest": catalog_entry.get("backtest_suspect_latest"),
            "suspect_count": catalog_entry.get("suspect_count"),
        }

    phases = _derive_progress_from_scan(match, round_count, align_kind)
    return {
        "strategy_name": strategy_name,
        "strategy_code": strategy_code,
        "source": "scan",
        "phases": phases,
        "phase_order": PROGRESS_PHASES,
        "latest_round": f"r{latest_round}" if latest_round else "",
        "round_count": round_count,
        "spec_version": "",
        "source_report": "",
        "doc_id": "",
        "architecture": "",
        "factor_classes_declared": None,
        "backtest_suspect_latest": None,
        "suspect_count": None,
    }


@router.get("/pipeline")
async def pipeline():
    """Pipeline registry + cache overview."""
    import yaml

    registry: dict = {}
    if REGISTRY_PATH.exists():
        registry = yaml.safe_load(REGISTRY_PATH.read_text(encoding="utf-8")) or {}

    cache_items = _scan_cache()

    tags_schema: dict = {}
    if TAGS_SCHEMA_PATH.exists():
        tags_schema = yaml.safe_load(TAGS_SCHEMA_PATH.read_text(encoding="utf-8")) or {}

    return {
        "registry": registry,
        "cache_items": cache_items,
        "cache_total": len(cache_items),
        "tags_schema": tags_schema,
    }
