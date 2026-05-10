"""iFinD 财务报表增量检测 — chunk 级检查点。

检查点 key 格式: "{date}|{chunk_key}"
  chunk_key 示例: "bs_0", "bs_1", "is_0", "meta_0", "notes_g0_0"
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

import pandas as pd

logger = logging.getLogger(__name__)


class FininfoRecognizer:

    def __init__(self, base_dir: Path) -> None:
        self.base_dir = base_dir
        self._ckpt_path = base_dir / "_checkpoint.json"
        self._ckpt: dict[str, Any] = self._load()

    def _load(self) -> dict[str, Any]:
        if self._ckpt_path.exists():
            with open(self._ckpt_path) as f:
                return json.load(f)
        return {"done": {}}

    def _save(self) -> None:
        self.base_dir.mkdir(parents=True, exist_ok=True)
        with open(self._ckpt_path, "w", encoding="utf-8") as f:
            json.dump(self._ckpt, f, ensure_ascii=False)

    def is_chunk_done(self, date: str, chunk_key: str) -> bool:
        return self._ckpt["done"].get(f"{date}|{chunk_key}", False)

    def mark_chunk_done(self, date: str, chunk_key: str) -> None:
        self._ckpt["done"][f"{date}|{chunk_key}"] = True
        self._save()

    def is_date_fully_done(self, date: str, all_chunk_keys: list[str]) -> bool:
        return all(self.is_chunk_done(date, k) for k in all_chunk_keys)

    def get_completed_count(self) -> int:
        return sum(1 for v in self._ckpt["done"].values() if v)

    # ── IPO 日期过滤 ──

    @staticmethod
    def load_ipo_map(ifind_cache: Path, config: dict[str, Any]) -> dict[str, int]:
        """从 basicinfo 缓存加载 {thscode: ipo_year} 映射。"""
        ipo_cfg = config["ipo_source"]
        path = ifind_cache / ipo_cfg["cache_path"]
        if not path.exists():
            logger.warning("IPO 缓存不存在: %s, 不做日期过滤", path)
            return {}

        df = pd.read_parquet(path, columns=[ipo_cfg["code_column"], ipo_cfg["ipo_column"]])
        ipo_map: dict[str, int] = {}
        for _, row in df.iterrows():
            code = row[ipo_cfg["code_column"]]
            ipo_date = row[ipo_cfg["ipo_column"]]
            if pd.notna(ipo_date):
                try:
                    year = pd.Timestamp(ipo_date).year
                    ipo_map[code] = year
                except Exception:
                    pass
        logger.info("IPO 映射: %d 只股票", len(ipo_map))
        return ipo_map

    @staticmethod
    def filter_codes_for_date(
        codes: list[str], ipo_map: dict[str, int], date: str, lookback: int = 3,
    ) -> list[str]:
        """过滤: 只保留 (IPO年 - lookback) <= date年 的股票。"""
        if not ipo_map:
            return codes
        target_year = int(date[:4])
        # IPO年 - lookback <= target_year → IPO年 <= target_year + lookback
        max_ipo_year = target_year + lookback
        return [c for c in codes if ipo_map.get(c, 0) <= max_ipo_year]

    # ── 日期序列 ──

    @staticmethod
    def generate_date_sequence(
        start_year: int,
        min_year: int,
        report_dates: list[str],
    ) -> list[str]:
        """生成倒序日期序列。"""
        dates: list[str] = []
        for year in range(start_year, min_year - 1, -1):
            for md in reversed(report_dates):
                dates.append(f"{year}-{md}")
        return dates
