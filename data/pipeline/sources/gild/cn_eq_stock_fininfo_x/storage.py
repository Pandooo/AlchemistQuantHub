"""gild_cn_eq_stock_fininfo_x Storage — 写 parquet 到 .cache/gild/cn_eq_stock_fininfo/{stmt}/{freq}/{year}.parquet。"""

from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq

logger = logging.getLogger(__name__)

from data.pipeline.base.cache_path import GILD_CACHE

CACHE_ROOT = GILD_CACHE / "cn_eq_stock_fininfo"
_DEDUP_KEYS = ["secucode", "enddate", "infopubldate"]


class GildFininfoXStorage:
    """写衍生 parquet，输出路径 = .cache/gild/cn_eq_stock_fininfo/{stmt}/{freq}/{year}.parquet。"""

    def __init__(self, config: dict[str, Any] | None = None) -> None:
        self.datasets_cfg: dict[str, Any] = (config or {}).get("datasets", {})

    def save(self, records: list[dict[str, Any]]) -> int:
        saved = 0
        for rec in records:
            df = rec["data"]
            if df.empty:
                continue

            path = self._resolve_path(rec)
            path.parent.mkdir(parents=True, exist_ok=True)

            # 写前去重
            key_cols = [k for k in _DEDUP_KEYS if k in df.columns]
            if key_cols:
                before = len(df)
                df = df.drop_duplicates(subset=key_cols, keep="last")
                if len(df) < before:
                    logger.warning(f"写入前去重: {before} → {len(df)} 行 ({path.name})")

            table = pa.Table.from_pandas(df, preserve_index=False)
            custom_meta = {
                "source": "gild_cn_eq_stock_fininfo_x",
                "dataset": rec["dataset"],
                "frequency": rec["frequency"],
                "year": str(rec["year"]),
                "updated_at": datetime.now().isoformat(),
                "record_count": str(len(df)),
            }
            existing_meta = table.schema.metadata or {}
            merged = {
                **existing_meta,
                **{k.encode(): v.encode() for k, v in custom_meta.items()},
            }
            table = table.replace_schema_metadata(merged)
            pq.write_table(table, path, compression="snappy")
            saved += 1
            logger.debug(f"写入: {path} ({len(df)} 行)")

        logger.info(f"已保存 {saved} 个文件")
        return saved

    def _resolve_path(self, rec: dict) -> Path:
        ds_cfg = self.datasets_cfg.get(rec["dataset"], {})
        stmt = ds_cfg.get("statement", "is")
        frequency = rec["frequency"]
        return CACHE_ROOT / stmt / frequency / f"{rec['year']}.parquet"
