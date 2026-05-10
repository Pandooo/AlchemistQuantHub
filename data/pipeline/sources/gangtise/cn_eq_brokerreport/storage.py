"""gangtise 券商研报 Storage — parquet 元数据 + Markdown 文件存储。"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import pandas as pd

from data.pipeline.base.storage import BaseStorage, StorageError

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[3]


class BrokerReportStorage(BaseStorage):
    """
    双轨存储：
    - 元数据 → literature/catalog/gangtise/{year}.parquet（按 publish_date 年份分区）
    - 正文   → literature/docs/gangtise/{report_id}.md
    """

    def __init__(self, config: dict[str, Any] | None = None) -> None:
        super().__init__("cn_eq_brokerreport", config)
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
        self.meta_root.mkdir(parents=True, exist_ok=True)
        self.docs_root.mkdir(parents=True, exist_ok=True)

    # ── 元数据 ──────────────────────────────────────────────────────

    def save(
        self,
        records: list[dict[str, Any]],
        year: int | None = None,
        **kwargs: Any,
    ) -> int:
        """
        保存元数据到 parquet，按 publish_date 年份分区。

        :param records: 标准化记录列表（来自 Structurer）
        :param year: 明确指定年份分区（None 则从 publish_date 自动提取）
        :returns: 新增/更新的记录数
        """
        if not records:
            return 0

        df_new = pd.DataFrame(records)
        if "publish_date" not in df_new.columns:
            raise StorageError("记录缺少 publish_date 字段")

        df_new["publish_date"] = pd.to_numeric(
            df_new["publish_date"], errors="coerce"
        ).astype("Int64")
        if "report_pages" in df_new.columns:
            df_new["report_pages"] = pd.to_numeric(
                df_new["report_pages"], errors="coerce"
            ).fillna(0).astype("Int64")

        # 分年存储
        if year is not None:
            year_groups = {year: df_new}
        else:
            valid = df_new["publish_date"].notna()
            df_new["_year"] = df_new.loc[valid, "publish_date"].astype(str).str[:4].astype(int)
            year_groups = {
                int(yr): grp.drop(columns=["_year"])
                for yr, grp in df_new[valid].groupby("_year")
            }

        total = 0
        for yr, chunk in year_groups.items():
            total += self._save_year(chunk, yr)
        return total

    def _save_year(self, df_new: pd.DataFrame, year: int) -> int:
        """合并写入单年 parquet，按 report_id 去重（保留最新）。"""
        parquet_file = self.meta_root / f"{year}.parquet"
        if parquet_file.exists():
            try:
                df_old = pd.read_parquet(parquet_file)
                before = len(df_old)
                df_merged = pd.concat([df_old, df_new], ignore_index=True)
                df_merged = df_merged.drop_duplicates(subset=["report_id"], keep="last")
                new_count = max(len(df_merged) - before, 0)
            except Exception as e:
                logger.warning("读取 %s 失败，覆盖写入: %s", parquet_file, e)
                df_merged = df_new.drop_duplicates(subset=["report_id"], keep="last")
                new_count = len(df_merged)
        else:
            df_merged = df_new.drop_duplicates(subset=["report_id"], keep="last")
            new_count = len(df_merged)

        df_merged.to_parquet(parquet_file, index=False)
        logger.info(
            "保存 %d.parquet: 共 %d 行，新增 %d 行",
            year, len(df_merged), new_count,
        )
        return new_count

    def load(
        self, years: list[int] | None = None, **kwargs: Any
    ) -> list[dict[str, Any]]:
        """加载元数据记录（指定年份或全部）。"""
        dfs: list[pd.DataFrame] = []
        files = (
            [self.meta_root / f"{y}.parquet" for y in years]
            if years
            else sorted(self.meta_root.glob("*.parquet"))
        )
        for fp in files:
            if fp.exists():
                try:
                    dfs.append(pd.read_parquet(fp))
                except Exception as e:
                    logger.warning("读取 %s 失败: %s", fp, e)
        if not dfs:
            return []
        return pd.concat(dfs, ignore_index=True).to_dict(orient="records")

    def load_df(self, years: list[int] | None = None) -> pd.DataFrame:
        """加载元数据为 DataFrame。"""
        records = self.load(years=years)
        return pd.DataFrame(records) if records else pd.DataFrame()

    def clear(self, **kwargs: Any) -> None:
        """删除所有元数据 parquet（谨慎使用）。"""
        for fp in self.meta_root.glob("*.parquet"):
            fp.unlink()
        logger.warning("已清空所有研报元数据 parquet")

    # ── 文档 ────────────────────────────────────────────────────────

    def save_document(self, report_id: str, content: bytes | str) -> None:
        """将研报内容保存为本地 Markdown 文件。"""
        target = self.docs_root / f"{report_id}.md"
        if isinstance(content, bytes):
            text = content.decode("utf-8", errors="replace")
        else:
            text = content
        target.write_text(text, encoding="utf-8")

    def doc_path(self, report_id: str) -> Path:
        return self.docs_root / f"{report_id}.md"

    def doc_exists(self, report_id: str) -> bool:
        return self.doc_path(report_id).exists()
