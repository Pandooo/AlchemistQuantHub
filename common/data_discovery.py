"""数据发现工具 — 跨数据源搜索本地缓存数据集。"""

from __future__ import annotations

from pathlib import Path

from common.cache_path import CACHE_ROOT


_SOURCE_TIERS = ("gild", "ricequant", "wind", "ifind", "mkt", "mysteel", "internal", "tushare")


def find_dataset(dataset_dir: str) -> dict[str, str | Path] | None:
    """跨所有数据源层级搜索指定数据集目录。

    Args:
        dataset_dir: 数据集目录名，如 "cn_eq_stock_mktinfo_1d"

    Returns:
        {"source": "gild", "path": Path(...)} 或 None（未找到时）
    """
    for source in _SOURCE_TIERS:
        p = CACHE_ROOT / source / dataset_dir
        if p.exists() and (p.is_dir() and any(p.rglob("*.parquet"))):
            return {"source": source, "path": p}
    return None


def find_all_datasets(dataset_dir: str) -> list[dict[str, str | Path]]:
    """搜索所有数据源中同名数据集（可能多个源有同一数据）。

    Returns:
        [{"source": "gild", "path": Path(...)}, ...] 列表
    """
    results = []
    for source in _SOURCE_TIERS:
        p = CACHE_ROOT / source / dataset_dir
        if p.exists() and (p.is_dir() and any(p.rglob("*.parquet"))):
            results.append({"source": source, "path": p})
    return results


def list_available_sources() -> list[str]:
    """列出所有有数据的数据源层级。"""
    return [
        d.name
        for d in sorted(CACHE_ROOT.iterdir())
        if d.is_dir() and d.name not in ("dq_reports",) and not d.name.startswith(".")
        and any(d.rglob("*.parquet"))
    ]


def list_datasets(source: str | None = None) -> list[dict[str, str | Path]]:
    """列出指定数据源（或所有源）下的数据集目录。

    Returns:
        [{"source": "gild", "dataset": "cn_eq_stock_quote_1d", "path": ...}, ...]
    """
    sources = [source] if source else list(_SOURCE_TIERS)
    results = []
    for src in sources:
        src_dir = CACHE_ROOT / src
        if not src_dir.exists():
            continue
        for d in sorted(src_dir.iterdir()):
            if d.is_dir() and not d.name.startswith("."):
                results.append({"source": src, "dataset": d.name, "path": d})
    return results
