"""literature router — 文献研究页 API

读取 .data/literature/ 下的 pools + catalog, 返回给前端。
"""
from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Query

router = APIRouter(tags=["literature"])

PROJECT_ROOT = Path(__file__).resolve().parents[3]
LITERATURE_ROOT = PROJECT_ROOT / ".data" / "literature"
POOLS_DIR = LITERATURE_ROOT / "pools"
CATALOG_CSV = LITERATURE_ROOT / "catalog" / "manual" / "index.csv"
FACTOR_RESEARCH = PROJECT_ROOT / "factor" / "research"
STRATEGY_RESEARCH = PROJECT_ROOT / "strategy" / "research"


def _scan_research_dirs() -> tuple[set[str], set[str]]:
    """Scan factor/strategy research dirs, return sets of linked_strategy names found."""
    factor_dirs: set[str] = set()
    strategy_dirs: set[str] = set()
    for user_dir in FACTOR_RESEARCH.iterdir():
        if user_dir.is_dir() and not user_dir.name.startswith("."):
            for d in user_dir.iterdir():
                if d.is_dir():
                    factor_dirs.add(d.name)
    for user_dir in STRATEGY_RESEARCH.iterdir():
        if user_dir.is_dir() and not user_dir.name.startswith("."):
            for d in user_dir.iterdir():
                if d.is_dir():
                    for dd in d.iterdir():
                        if dd.is_dir():
                            strategy_dirs.add(dd.name)
    return factor_dirs, strategy_dirs


def _load_research_pool() -> list[dict]:
    """Load research pool enriched with catalog metadata."""
    import pandas as pd

    pool_path = POOLS_DIR / "research.parquet"
    if not pool_path.exists():
        return []

    pool = pd.read_parquet(pool_path)
    if pool.empty:
        return []

    if CATALOG_CSV.exists():
        cat = pd.read_csv(CATALOG_CSV)
        enrich_cols = [
            "doc_id", "author", "institution", "publish_date",
            "tags", "category", "strategy_type", "linked_strategy",
            "report_pages", "status",
        ]
        existing = [c for c in enrich_cols if c in cat.columns]
        pool = pool.merge(cat[existing], on="doc_id", how="left")

    factor_dirs, strategy_dirs = _scan_research_dirs()

    records = []
    for _, row in pool.iterrows():
        linked = row.get("linked_strategy") if "linked_strategy" in row.index else None
        if isinstance(linked, float):
            linked = None
        linked = str(linked) if linked else None

        factor_match = linked in factor_dirs if linked else False
        strategy_match = linked in strategy_dirs if linked else False

        tags_raw = row.get("tags", "")
        if isinstance(tags_raw, float) or tags_raw is None:
            tags_raw = ""
        tags = [t.strip() for t in str(tags_raw).replace(";", ",").split(",") if t.strip()]

        pub_date = row.get("publish_date", "")
        if _is_nan(pub_date):
            pub_date = ""
        else:
            pub_date = str(pub_date).strip()
            if pub_date.endswith(".0"):
                pub_date = pub_date[:-2]
            if len(pub_date) == 8 and pub_date.isdigit():
                pub_date = f"{pub_date[:4]}-{pub_date[4:6]}-{pub_date[6:]}"

        pages = row.get("report_pages", None)
        if isinstance(pages, float) and pages == pages:
            pages = int(pages)
        else:
            pages = None

        records.append({
            "doc_id": row["doc_id"],
            "title": row.get("title", ""),
            "author": row.get("author", "") if not _is_nan(row.get("author")) else "",
            "institution": row.get("institution", "") if not _is_nan(row.get("institution")) else "",
            "publish_date": pub_date,
            "tags": tags,
            "category": row.get("category", "") if not _is_nan(row.get("category")) else "",
            "strategy_type": row.get("strategy_type", "") if not _is_nan(row.get("strategy_type")) else "",
            "linked_strategy": linked or "",
            "report_pages": pages,
            "review_summary": row.get("review_summary", "") if not _is_nan(row.get("review_summary")) else "",
            "promoted_at": row.get("promoted_at", "") if not _is_nan(row.get("promoted_at")) else "",
            "factor_match": factor_match,
            "strategy_match": strategy_match,
        })

    return records


def _is_nan(v) -> bool:
    if v is None:
        return True
    if isinstance(v, float):
        return v != v
    return False


@router.get("/")
async def index():
    return {"router": "literature", "status": "active"}


@router.get("/research")
async def research(
    q: str = Query("", description="search query"),
    strategy_type: str = Query("", description="filter by strategy_type"),
    institution: str = Query("", description="filter by institution"),
):
    """Return enriched research pool literature items."""
    items = _load_research_pool()

    if q:
        ql = q.lower()
        items = [
            it for it in items
            if ql in it["title"].lower()
            or ql in it["institution"].lower()
            or ql in it["author"].lower()
            or any(ql in t.lower() for t in it["tags"])
            or ql in it["review_summary"].lower()
        ]

    if strategy_type:
        items = [it for it in items if it["strategy_type"] == strategy_type]

    if institution:
        items = [it for it in items if it["institution"] == institution]

    return {"items": items, "total": len(items)}


@router.get("/stats")
async def stats():
    """Return pool statistics."""
    import pandas as pd

    result = {}
    for name in ("triage", "research", "discard"):
        path = POOLS_DIR / f"{name}.parquet"
        if path.exists():
            df = pd.read_parquet(path)
            result[f"{name}_count"] = len(df)
        else:
            result[f"{name}_count"] = 0
    return result


@router.get("/filters")
async def filters():
    """Return available filter options (institutions, strategy_types)."""
    items = _load_research_pool()
    institutions = sorted({it["institution"] for it in items if it["institution"]})
    strategy_types = sorted({it["strategy_type"] for it in items if it["strategy_type"]})
    return {"institutions": institutions, "strategy_types": strategy_types}
