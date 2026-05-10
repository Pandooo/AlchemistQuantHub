"""cn_eq_stock_toplist_attach Structurer — 境内股票交易公开营业部信息 (从表).

状态: PENDING — 等待实际表名和字段确认后实现。
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from common.cache_path import GILD_CACHE

logger = logging.getLogger(__name__)

CACHE_ROOT = GILD_CACHE / "cn_eq_stock_toplist_attach"

# 占位: 实际字段清单待确认后补全
PRIMARY_KEYS: list[str] = []  # e.g. ["secu_code", "trading_day", "type_code"]


def get_cache_status() -> list[dict[str, Any]]:
    rows = []
    if not CACHE_ROOT.exists():
        return rows
    for f in sorted(CACHE_ROOT.glob("*.parquet")):
        try:
            import pandas as pd
            year = int(f.stem)
            df = pd.read_parquet(f)
            rows.append({
                "year": year,
                "rows": len(df),
                "size_mb": f"{f.stat().st_size / 1024 / 1024:.1f}",
                "cols": list(df.columns),
            })
        except Exception as e:
            rows.append({"year": f.stem, "error": str(e)})
    return rows
