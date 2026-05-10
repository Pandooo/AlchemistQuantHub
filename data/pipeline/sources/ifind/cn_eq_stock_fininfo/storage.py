"""iFinD 财务报表存储 — chunk 级增量写入。

每个 chunk 到达后立即 merge 到对应年份 parquet:
  - 新列 (同 thscode+time): column merge
  - 新行 (不同 date): row append
  - 重跑: 新值覆盖旧值

使用 combine_first 实现三合一 merge。

存储结构:
  .cache/ifind/cn_eq_stock_fininfo/
  ├── bs/MRQ/{year}.parquet
  ├── is/MRQ/{year}.parquet
  ├── cf/MRQ/{year}.parquet
  └── notes/MRQ/{year}.parquet
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import pandas as pd

logger = logging.getLogger(__name__)


class FininfoStorage:

    def __init__(self, base_dir: Path, config: dict[str, Any]) -> None:
        self.base_dir = base_dir
        self.cfg = config

    def _layer_dir(self, layer_name: str) -> Path:
        layers = self.cfg.get("layers", {})
        if layer_name in layers:
            data_type = layers[layer_name]["data_type"]
            stmt = layers[layer_name]["statement"]
        elif layer_name == "notes":
            data_type = self.cfg["notes"]["data_type"]
            stmt = "notes"
        else:
            raise ValueError(f"Unknown layer: {layer_name}")

        d = self.base_dir / stmt / data_type
        d.mkdir(parents=True, exist_ok=True)
        return d

    def _parquet_path(self, layer_name: str, year: int) -> Path:
        return self._layer_dir(layer_name) / f"{year}.parquet"

    def save_chunk(
        self, layer_name: str, date: str, new_df: pd.DataFrame,
    ) -> Path | None:
        """将一个 chunk 的数据 merge 到对应年份 parquet。

        支持:
          - 列扩展 (同日期新指标 chunk)
          - 行追加 (同年新日期)
          - 值覆盖 (重跑)
        """
        if new_df.empty:
            return None

        year = int(date[:4])
        path = self._parquet_path(layer_name, year)
        key_cols = ["thscode", "time"]

        if not path.exists():
            new_df.to_parquet(path, index=False)
            logger.info("[%s] %s: created %d rows × %d cols", layer_name, date, len(new_df), len(new_df.columns))
            return path

        existing = pd.read_parquet(path)

        # combine_first: new 优先, existing 补空值
        merged = (
            new_df.set_index(key_cols)
            .combine_first(existing.set_index(key_cols))
            .reset_index()
        )

        merged.to_parquet(path, index=False)
        logger.info(
            "[%s] %s: merged → %d rows × %d cols",
            layer_name, date, len(merged), len(merged.columns),
        )
        return path

    def status(self) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for layer_name in list(self.cfg.get("layers", {})) + ["notes"]:
            try:
                layer_dir = self._layer_dir(layer_name)
            except (ValueError, KeyError):
                continue
            files = list(layer_dir.glob("*.parquet"))
            total_rows = 0
            total_size = 0
            years = []
            for f in sorted(files):
                years.append(f.stem)
                total_size += f.stat().st_size
                try:
                    total_rows += len(pd.read_parquet(f, columns=["thscode"]))
                except Exception:
                    pass
            result[layer_name] = {
                "files": len(files),
                "rows": total_rows,
                "size_mb": round(total_size / 1024 / 1024, 2),
                "years": years,
            }
        return result
