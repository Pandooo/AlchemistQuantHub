"""BARRA CNE6 Storage — 写 parquet/npz 到 .cache/internal/cn_eq_barra_cne6_jianghai/。

records 格式 (由 structurer 产出):
    {
        "relative_path": "factor_exposure/Size/2024.parquet",
        "data": <DataFrame> 或 dict[str, np.ndarray] (用于 npz),
        "format": "parquet" | "npz",
        "dataset": "factor_exposure",
        "year": 2024,
        "factor_name": "Size",  # optional
    }

去重规则: parquet 文件按 trade_date 主键去重 (写前 drop_duplicates(keep="last"))。
"""

from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from common.cache_path import CACHE_ROOT
from data.pipeline.base.storage import BaseStorage

logger = logging.getLogger(__name__)

CACHE_BARRA = CACHE_ROOT / "internal" / "cn_eq_barra_cne6_jianghai"


class BarraStorage(BaseStorage):

    def __init__(self, source_name: str, config: dict[str, Any] | None = None) -> None:
        super().__init__(source_name, config)
        self.output_base = CACHE_BARRA

    def save(self, records: list[dict[str, Any]], **kwargs: Any) -> int:
        saved = 0
        for rec in records:
            rel_path = rec["relative_path"]
            target = self.output_base / rel_path
            target.parent.mkdir(parents=True, exist_ok=True)

            fmt = rec.get("format", "parquet")
            data = rec["data"]

            if fmt == "parquet":
                self._write_parquet(target, data, rec)
            elif fmt == "npz":
                self._write_npz(target, data, rec)
            else:
                raise ValueError(f"未知格式: {fmt}")

            saved += 1
            logger.info(f"  ✓ {rel_path}")

        return saved

    def _write_parquet(self, target: Path, df: pd.DataFrame, rec: dict[str, Any]) -> None:
        if df.empty:
            logger.warning(f"空 DataFrame 跳过: {target}")
            return

        # 写前去重 + DatetimeIndex 标准化: 把 index 转为名为 trade_date 的列,
        # 确保下游 dq/align 可按 unique_key=[trade_date] 加载
        if isinstance(df.index, pd.DatetimeIndex):
            before = len(df)
            df = df[~df.index.duplicated(keep="last")]
            if len(df) < before:
                logger.warning(f"按 index 去重: {before} → {len(df)} 行 ({target.name})")
            df = df.copy()
            df.index.name = "trade_date"
            df = df.reset_index()
        elif "trade_date" in df.columns:
            before = len(df)
            df = df.drop_duplicates(subset=["trade_date"], keep="last")
            if len(df) < before:
                logger.warning(f"按 trade_date 去重: {before} → {len(df)} 行 ({target.name})")

        table = pa.Table.from_pandas(df, preserve_index=False)
        custom_meta = {
            "source": "cn_eq_barra_cne6_jianghai",
            "dataset": str(rec.get("dataset", "")),
            "year": str(rec.get("year", "")),
            "updated_at": datetime.now().isoformat(),
            "record_count": str(len(df)),
        }
        if "factor_name" in rec:
            custom_meta["factor_name"] = str(rec["factor_name"])
        existing_meta = table.schema.metadata or {}
        merged = {**existing_meta,
                  **{k.encode(): v.encode() for k, v in custom_meta.items()}}
        table = table.replace_schema_metadata(merged)
        pq.write_table(table, target, compression="snappy")

    def _write_npz(self, target: Path, data: dict[str, np.ndarray], rec: dict[str, Any]) -> None:
        # npz 不写 metadata, 只写 arrays
        np.savez_compressed(target, **data)

    def load(self, **kwargs: Any) -> list[dict[str, Any]]:
        """通用加载接口 (主要供 align/dq 使用)。"""
        dataset = kwargs.get("dataset")
        results: list[dict[str, Any]] = []
        scan_root = self.output_base / dataset if dataset else self.output_base
        if not scan_root.exists():
            return results
        for fp in scan_root.rglob("*"):
            if fp.is_file() and fp.suffix in (".parquet", ".npz"):
                results.append({
                    "path": fp,
                    "relative_path": str(fp.relative_to(self.output_base)),
                    "size_bytes": fp.stat().st_size,
                })
        return results

    def clear(self, **kwargs: Any) -> None:
        import shutil
        dataset = kwargs.get("dataset")
        if dataset:
            target = self.output_base / dataset
            if target.exists():
                shutil.rmtree(target)
        else:
            if self.output_base.exists():
                shutil.rmtree(self.output_base)
