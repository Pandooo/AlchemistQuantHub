"""gangtise 券商研报 Recognizer — 增量检测 + 缺失文档扫描。"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import pandas as pd

from data.pipeline.base.recognizer import BaseRecognizer

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[3]


class BrokerReportRecognizer(BaseRecognizer):
    """
    职责：
    1. get_latest_publish_date(year) — 读取缓存中最新 publish_date，支持增量续拉
    2. find_missing_docs() — 扫描有元数据但无本地 .md 的 report_id
    """

    def __init__(self, config: dict[str, Any] | None = None) -> None:
        super().__init__(config)
        cfg = config or {}
        datasets_cfg = cfg.get("datasets", {})
        meta_dir = datasets_cfg.get("metadata", {}).get(
            "cache_dir", "literature/catalog/gangtise"
        )
        docs_dir = datasets_cfg.get("docs", {}).get(
            "cache_dir", "literature/docs/gangtise"
        )
        self.meta_root = ROOT / meta_dir
        self.docs_root = ROOT / docs_dir

    def recognize(self, raw_data: Any, **kwargs: Any) -> Any:
        """直通，原始数据无需预处理。"""
        return raw_data

    def get_latest_publish_date(self, year: int) -> int | None:
        """
        返回指定年份 parquet 中最大的 publish_date（YYYYMMDD 整数）。
        用于确定增量拉取起点；文件不存在则返回 None（全量拉取）。
        """
        parquet_file = self.meta_root / f"{year}.parquet"
        if not parquet_file.exists():
            return None
        try:
            df = pd.read_parquet(parquet_file, columns=["publish_date"])
            if df.empty:
                return None
            return int(df["publish_date"].dropna().max())
        except Exception as e:
            logger.warning("读取缓存失败 %s: %s", parquet_file, e)
            return None

    def find_missing_docs(self) -> list[str]:
        """
        扫描所有年份的元数据 parquet，返回无对应 .md 文件的 report_id 列表。
        """
        if not self.meta_root.exists():
            return []

        all_ids: list[str] = []
        for pq in sorted(self.meta_root.glob("*.parquet")):
            try:
                df = pd.read_parquet(pq, columns=["report_id"])
                all_ids.extend(df["report_id"].dropna().astype(str).tolist())
            except Exception as e:
                logger.warning("读取 %s 失败: %s", pq, e)

        if not all_ids:
            return []

        self.docs_root.mkdir(parents=True, exist_ok=True)
        existing = {f.stem for f in self.docs_root.glob("*.md")}
        missing = [rid for rid in all_ids if rid not in existing]
        logger.info(
            "元数据共 %d 条，已下载 %d 篇，缺失 %d 篇",
            len(all_ids),
            len(existing),
            len(missing),
        )
        return missing
