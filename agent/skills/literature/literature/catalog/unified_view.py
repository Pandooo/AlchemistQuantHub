"""跨来源统一清单视图。

将 gangtise (parquet) 和 manual (CSV) 两个来源 merge 为统一 CatalogEntry,
供 Web API 和 Agent 共同使用。

性能优化: gangtise parquet 在 pandas 层面先过滤再转 dict, 避免逐行创建 Python 对象。

路径布局 (AQH):
- 代码: agent/skills/literature/literature/catalog/unified_view.py
- 数据: .data/literature/catalog/{gangtise,manual}/
"""

from __future__ import annotations

import csv
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

# AQH 项目根: agent/skills/literature/literature/catalog/unified_view.py → parents[5]
_PROJECT_ROOT = Path(__file__).resolve().parents[5]
_CATALOG_DIR = _PROJECT_ROOT / ".data" / "literature" / "catalog"


@dataclass
class CatalogEntry:
    """统一清单条目。"""

    doc_id: str
    source: str  # "gangtise" | "manual"
    title: str
    author: str | None = None
    institution: str | None = None
    publish_date: str = ""  # YYYYMMDD
    tags: list[str] | None = None
    category: str | None = None
    file_path: str | None = None
    file_available: bool = False
    report_pages: int = 0
    security_codes: str | None = None
    industry_name: str | None = None
    rating: str | None = None
    rating_change: str | None = None


class UnifiedCatalog:
    """跨来源统一清单查询。"""

    def __init__(self, catalog_dir: Path | None = None) -> None:
        self.catalog_dir = catalog_dir or _CATALOG_DIR
        self._gangtise_df: Any = None  # pandas DataFrame 缓存
        self._arxiv_df: Any = None  # arxiv parquet 缓存

    def _get_gangtise_df(self):
        """加载并缓存 gangtise parquet 为 DataFrame。"""
        if self._gangtise_df is not None:
            return self._gangtise_df

        gangtise_dir = self.catalog_dir / "gangtise"
        parquet_files = sorted(gangtise_dir.glob("*.parquet"))
        if not parquet_files:
            import pandas as pd
            self._gangtise_df = pd.DataFrame()
            return self._gangtise_df

        try:
            import pandas as pd
            frames = [pd.read_parquet(p) for p in parquet_files]
            df = pd.concat(frames, ignore_index=True)
            df["publish_date"] = df["publish_date"].astype(str)
            df["report_pages"] = pd.to_numeric(df["report_pages"], errors="coerce").fillna(0).astype(int)
            self._gangtise_df = df
            logger.info("gangtise parquet 已加载: %d 条", len(df))
            return df
        except Exception as e:
            logger.error("加载 gangtise parquet 失败: %s", e)
            import pandas as pd
            self._gangtise_df = pd.DataFrame()
            return self._gangtise_df

    def _query_gangtise(
        self,
        keyword: str | None = None,
        category: str | None = None,
        tag: str | None = None,
        date_start: str | None = None,
        date_end: str | None = None,
    ) -> list[dict]:
        """在 pandas 层面过滤 gangtise 数据, 返回 dict 列表。"""
        import pandas as pd

        df = self._get_gangtise_df()
        if df.empty:
            return []

        mask = pd.Series([True] * len(df), index=df.index)

        if category:
            mask = mask & (df["category"] == category)

        if keyword:
            kw = keyword.lower()
            mask = mask & (
                df["title"].str.lower().str.contains(kw, na=False)
                | df["broker_name"].astype(str).str.lower().str.contains(kw, na=False)
                | df["security_codes"].astype(str).str.lower().str.contains(kw, na=False)
                | df["industry_name"].astype(str).str.lower().str.contains(kw, na=False)
            )

        if date_start:
            mask = mask & (df["publish_date"] >= date_start)
        if date_end:
            mask = mask & (df["publish_date"] <= date_end)

        if tag:
            mask = mask & df["tags"].apply(
                lambda v: tag in v if isinstance(v, (list, str)) else False
            )

        filtered = df[mask].sort_values("publish_date", ascending=False)

        return self._df_to_records(filtered)

    @staticmethod
    def _df_to_records(df) -> list[dict]:
        """DataFrame 转 dict 列表 (只转必要列)。"""
        if df.empty:
            return []
        records = []
        for _, row in df.iterrows():
            tags_val = row.get("tags", [])
            if isinstance(tags_val, str):
                tags_val = [t.strip() for t in tags_val.split(",") if t.strip()]
            elif not isinstance(tags_val, list):
                tags_val = []
            rid = str(row.get("report_id", ""))
            records.append({
                "doc_id": rid, "source": "gangtise",
                "title": str(row.get("title", "")),
                "author": None,
                "institution": str(row.get("broker_name", "")) or None,
                "publish_date": str(row.get("publish_date", "")),
                "tags": tags_val,
                "category": str(row.get("category", "")) or None,
                "file_path": f"gangtise/{rid}.md",
                "file_available": False,
                "report_pages": int(row.get("report_pages", 0) or 0),
                "security_codes": str(row.get("security_codes", "")) or None,
                "industry_name": str(row.get("industry_name", "")) or None,
                "rating": str(row.get("rating", "")) or None,
                "rating_change": str(row.get("rating_change", "")) or None,
                "strategy_type": None,
                "data_tags": None,
            })
        return records

    def query_gangtise_paged(
        self,
        page: int = 1,
        page_size: int = 50,
        keyword: str | None = None,
        category: str | None = None,
        tag: str | None = None,
        date_start: str | None = None,
        date_end: str | None = None,
    ) -> tuple[int, list[dict]]:
        """分页查询 gangtise, 返回 (total, page_data)。只转当页数据为 dict。"""
        import pandas as pd
        df = self._get_gangtise_df()
        if df.empty:
            return 0, []

        mask = pd.Series([True] * len(df), index=df.index)
        if category:
            mask = mask & (df["category"] == category)
        if keyword:
            kw = keyword.lower()
            mask = mask & (
                df["title"].str.lower().str.contains(kw, na=False)
                | df["broker_name"].astype(str).str.lower().str.contains(kw, na=False)
                | df["security_codes"].astype(str).str.lower().str.contains(kw, na=False)
                | df["industry_name"].astype(str).str.lower().str.contains(kw, na=False)
            )
        if date_start:
            mask = mask & (df["publish_date"] >= date_start)
        if date_end:
            mask = mask & (df["publish_date"] <= date_end)
        if tag:
            mask = mask & df["tags"].apply(
                lambda v: tag in v if isinstance(v, (list, str)) else False
            )

        filtered = df[mask].sort_values("publish_date", ascending=False)
        total = len(filtered)
        start = (page - 1) * page_size
        page_df = filtered.iloc[start: start + page_size]
        return total, self._df_to_records(page_df)

    # -- arxiv 来源 --

    def _get_arxiv_df(self):
        """加载并缓存 arxiv parquet (catalog/arxiv/*.parquet) 为 DataFrame。"""
        if self._arxiv_df is not None:
            return self._arxiv_df
        import pandas as pd

        arxiv_dir = self.catalog_dir / "arxiv"
        parquet_files = sorted(arxiv_dir.glob("*.parquet")) if arxiv_dir.exists() else []
        if not parquet_files:
            self._arxiv_df = pd.DataFrame()
            return self._arxiv_df
        try:
            frames = [pd.read_parquet(p) for p in parquet_files]
            df = pd.concat(frames, ignore_index=True)
            df = df.drop_duplicates(subset=["arxiv_id"], keep="first")
            df["published"] = df["published"].astype(str)
            self._arxiv_df = df
            logger.info("arxiv parquet 已加载: %d 条", len(df))
            return df
        except Exception as e:  # noqa: BLE001
            logger.error("加载 arxiv parquet 失败: %s", e)
            self._arxiv_df = pd.DataFrame()
            return self._arxiv_df

    @staticmethod
    def _arxiv_row_to_record(row) -> dict:
        cats = str(row.get("categories", "") or "")
        tags = [c.strip() for c in cats.split(",") if c.strip()]
        return {
            "doc_id": str(row.get("arxiv_id", "")),
            "source": "arxiv",
            "title": str(row.get("title", "")),
            "author": str(row.get("authors", "")) or None,
            "institution": None,
            "publish_date": str(row.get("published", "")),
            "tags": tags,
            "category": str(row.get("primary_category", "")) or None,
            "file_path": f"arxiv/{row.get('arxiv_id', '')}.pdf",
            "file_available": False,
            "report_pages": 0,
            "security_codes": None,
            "industry_name": None,
            "rating": None,
            "rating_change": None,
            "strategy_type": None,
            "data_tags": None,
            "abstract": str(row.get("abstract", "")) or None,
            "pdf_url": str(row.get("pdf_url", "")) or None,
        }

    def _query_arxiv(
        self,
        keyword: str | None = None,
        category: str | None = None,
        date_start: str | None = None,
        date_end: str | None = None,
    ) -> list[dict]:
        """在 pandas 层面过滤 arxiv 数据, 返回 dict 列表。"""
        import pandas as pd

        df = self._get_arxiv_df()
        if df.empty:
            return []
        mask = pd.Series([True] * len(df), index=df.index)
        if category:
            mask = mask & (
                df["primary_category"].astype(str).str.contains(category, case=False, na=False)
                | df["categories"].astype(str).str.contains(category, case=False, na=False)
            )
        if keyword:
            kw = keyword.lower()
            mask = mask & (
                df["title"].astype(str).str.lower().str.contains(kw, na=False)
                | df["abstract"].astype(str).str.lower().str.contains(kw, na=False)
                | df["authors"].astype(str).str.lower().str.contains(kw, na=False)
            )
        if date_start:
            mask = mask & (df["published"] >= date_start.replace("-", ""))
        if date_end:
            mask = mask & (df["published"] <= date_end.replace("-", ""))
        filtered = df[mask].sort_values("published", ascending=False)
        return [self._arxiv_row_to_record(r) for _, r in filtered.iterrows()]

    def _load_manual(
        self,
        keyword: str | None = None,
        category: str | None = None,
    ) -> list[dict]:
        """从 manual CSV 加载并过滤。"""
        csv_path = self.catalog_dir / "manual" / "index.csv"
        if not csv_path.exists():
            return []

        records = []
        with open(csv_path, encoding="utf-8") as fh:
            reader = csv.DictReader(fh)
            for row in reader:
                if category and row.get("category") != category:
                    continue

                if keyword:
                    kw = keyword.lower()
                    searchable = f"{row.get('title', '')} {row.get('institution', '')} {row.get('author', '')}".lower()
                    if kw not in searchable:
                        continue

                tags_str = row.get("tags", "")
                tags = [t.strip() for t in tags_str.split(";") if t.strip()]

                data_tags_str = row.get("data_tags", "")
                data_tags = [t.strip() for t in data_tags_str.split(",") if t.strip()] if data_tags_str else []

                try:
                    pages_val = int(float(row.get("report_pages", 0) or 0))
                except (TypeError, ValueError):
                    pages_val = 0

                records.append({
                    "doc_id": row.get("doc_id", ""),
                    "source": "manual",
                    "title": row.get("title", ""),
                    "author": row.get("author") or None,
                    "institution": row.get("institution") or None,
                    "publish_date": row.get("publish_date", ""),
                    "tags": tags,
                    "category": row.get("category") or None,
                    "file_path": row.get("file_path") or None,
                    "file_available": False,
                    "report_pages": pages_val,
                    "security_codes": None,
                    "industry_name": None,
                    "rating": None,
                    "rating_change": None,
                    "strategy_type": row.get("strategy_type") or None,
                    "data_tags": data_tags or None,

                })
        return records

    def list_all(
        self,
        source: str | None = None,
        keyword: str | None = None,
        category: str | None = None,
        tag: str | None = None,
        date_start: str | None = None,
        date_end: str | None = None,
    ) -> list[dict]:
        """查询统一清单, 支持多维筛选。返回 dict 列表 (非 CatalogEntry, 避免对象创建开销)。"""
        results: list[dict] = []

        if source is None or source == "gangtise":
            results.extend(self._query_gangtise(
                keyword=keyword, category=category, tag=tag,
                date_start=date_start, date_end=date_end,
            ))
        if source is None or source == "manual":
            results.extend(self._load_manual(keyword=keyword, category=category))
        if source is None or source == "arxiv":
            results.extend(self._query_arxiv(
                keyword=keyword, category=category,
                date_start=date_start, date_end=date_end,
            ))

        if source is None:
            results.sort(key=lambda e: e.get("publish_date", ""), reverse=True)

        return results

    def get_by_id(self, doc_id: str) -> dict | None:
        """按 doc_id 查找单条。"""
        df = self._get_gangtise_df()
        if not df.empty and "report_id" in df.columns:
            match = df[df["report_id"] == doc_id]
            if len(match) > 0:
                row = match.iloc[0]
                tags_val = row.get("tags", [])
                if isinstance(tags_val, str):
                    tags_val = [t.strip() for t in tags_val.split(",") if t.strip()]
                elif not isinstance(tags_val, list):
                    tags_val = []
                return {
                    "doc_id": doc_id,
                    "source": "gangtise",
                    "title": str(row.get("title", "")),
                    "author": None,
                    "institution": str(row.get("broker_name", "")) or None,
                    "publish_date": str(row.get("publish_date", "")),
                    "tags": tags_val,
                    "category": str(row.get("category", "")) or None,
                    "file_path": f"gangtise/{doc_id}.md",
                    "file_available": False,
                    "report_pages": int(row.get("report_pages", 0) or 0),
                    "security_codes": str(row.get("security_codes", "")) or None,
                    "industry_name": str(row.get("industry_name", "")) or None,
                    "rating": str(row.get("rating", "")) or None,
                    "rating_change": str(row.get("rating_change", "")) or None,
                    "strategy_type": None,
                    "data_tags": None,
                }
        for entry in self._load_manual():
            if entry["doc_id"] == doc_id:
                return entry
        adf = self._get_arxiv_df()
        if not adf.empty and "arxiv_id" in adf.columns:
            match = adf[adf["arxiv_id"] == doc_id]
            if len(match) > 0:
                return self._arxiv_row_to_record(match.iloc[0])
        return None

    def get_meta(self) -> dict[str, Any]:
        """获取筛选字段枚举值。"""
        df = self._get_gangtise_df()
        if df.empty:
            return {"sources": ["gangtise", "manual", "arxiv"], "institutions": [], "categories": [], "tags": []}

        institutions = sorted(df["broker_name"].dropna().unique().tolist())
        categories = sorted(df["category"].dropna().unique().tolist())

        all_tags: set[str] = set()
        for t in df["tags"]:
            if isinstance(t, list):
                all_tags.update(t)
            elif isinstance(t, str) and t:
                all_tags.update(s.strip() for s in t.split(",") if s.strip())

        return {
            "sources": ["gangtise", "manual", "arxiv"],
            "institutions": institutions,
            "categories": categories,
            "tags": sorted(all_tags),
        }
