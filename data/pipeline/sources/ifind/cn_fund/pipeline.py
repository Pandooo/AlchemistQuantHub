"""iFinD 公募基金基本信息 Pipeline。

数据流:
  1. data_pool p03291 获取各分类基金代码列表 → 去重
  2. THS_BD (indipara) 分批获取 16 个基础指标
  3. 列名映射 + 写 parquet

缓存: .cache/ifind/cn_fund_basicinfo/all.parquet
"""

from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Any

import pandas as pd
import yaml

logger = logging.getLogger(__name__)

_DIR = Path(__file__).resolve().parent
_CONFIG_PATH = _DIR / "config.yaml"


def _load_config() -> dict[str, Any]:
    with open(_CONFIG_PATH) as f:
        return yaml.safe_load(f)


class FundBasicinfoPipeline:
    """iFinD 公募基金基本信息 pipeline。"""

    def __init__(self, config: dict[str, Any] | None = None) -> None:
        self.cfg = config or _load_config()
        self._client = None

    @property
    def client(self):
        if self._client is None:
            from data.pipeline.clients.ths_client import create_ths_client
            self._client = create_ths_client()
        return self._client

    @property
    def cache_dir(self) -> Path:
        from data.pipeline.base.cache_path import IFIND_CACHE
        d = IFIND_CACHE / self.cfg["datasets"]["basicinfo"]["cache_dir"]
        d.mkdir(parents=True, exist_ok=True)
        return d

    @property
    def parquet_path(self) -> Path:
        return self.cache_dir / "all.parquet"

    # ── Step 1: 获取基金代码列表 ──

    def fetch_fund_codes(self) -> dict[str, list[str]]:
        """通过 data_pool p03291 获取各分类基金代码列表。

        Returns: {分类名: [代码列表]}
        """
        categories = self.cfg["fund_categories"]
        result: dict[str, list[str]] = {}

        for name, blockname in categories.items():
            resp = self.client.data_pool(
                reportname="p03291",
                functionpara={"date": time.strftime("%Y%m%d"), "blockname": blockname},
                outputpara="p03291_f002,p03291_f003",
            )
            tables = resp.get("tables", [])
            if tables:
                codes = tables[0].get("table", {}).get("p03291_f002", [])
                result[name] = codes
                logger.info("分类 %s (blockname=%s): %d 只基金", name, blockname, len(codes))
            else:
                result[name] = []
                logger.warning("分类 %s (blockname=%s): 无数据", name, blockname)

        return result

    def deduplicate_codes(self, category_codes: dict[str, list[str]]) -> list[str]:
        """去重并合并所有分类的基金代码。"""
        seen = set()
        unique: list[str] = []
        for codes in category_codes.values():
            for code in codes:
                if code not in seen:
                    seen.add(code)
                    unique.append(code)
        logger.info("去重后基金代码总数: %d", len(unique))
        return unique

    # ── Step 2: 分批获取基本信息 ──

    def _build_indipara(self) -> list[dict[str, Any]]:
        """构建 THS_BD indipara 参数。"""
        return [
            {"indicator": item["indicator"], "indiparams": []}
            for item in self.cfg["basicinfo_indicators"]
        ]

    def _build_column_map(self) -> dict[str, str]:
        """构建 iFinD 指标名 → 简化列名 映射。"""
        return {
            item["indicator"]: item["column"]
            for item in self.cfg["basicinfo_indicators"]
        }

    def fetch_basicinfo(self, codes: list[str]) -> pd.DataFrame:
        """分批获取基金基本信息。

        THS_BD 单次限制 10,000 行，每批 batch_size 只基金。
        """
        batch_size = self.cfg.get("batch_size", 600)
        indipara = self._build_indipara()
        column_map = self._build_column_map()

        all_rows: list[dict[str, Any]] = []
        total_batches = (len(codes) + batch_size - 1) // batch_size

        for i in range(0, len(codes), batch_size):
            batch = codes[i : i + batch_size]
            batch_num = i // batch_size + 1
            codes_str = ",".join(batch)

            logger.info(
                "批次 %d/%d: 获取 %d 只基金基本信息...",
                batch_num, total_batches, len(batch),
            )

            payload = {"codes": codes_str, "indipara": indipara}
            resp = self.client._post("/basic_data_service", payload)

            if resp.get("errorcode", 0) != 0:
                logger.error(
                    "批次 %d 失败: errorcode=%s errmsg=%s",
                    batch_num, resp.get("errorcode"), resp.get("errmsg"),
                )
                continue

            for table in resp.get("tables", []):
                thscode = table.get("thscode", "")
                tdata = table.get("table", {})
                row: dict[str, Any] = {"thscode": thscode}
                for indi_name, col_name in column_map.items():
                    vals = tdata.get(indi_name, [None])
                    row[col_name] = vals[0] if isinstance(vals, list) and vals else None
                all_rows.append(row)

            logger.info(
                "批次 %d/%d 完成: 获取 %d 条, 消耗 %d 行额度",
                batch_num, total_batches,
                len(resp.get("tables", [])),
                resp.get("dataVol", 0),
            )

        df = pd.DataFrame(all_rows)
        if not df.empty:
            df = df.drop_duplicates(subset=["thscode"], keep="last")
        logger.info("基本信息 DataFrame: %d 行 × %d 列", len(df), len(df.columns))
        return df

    # ── Step 3: 存储 ──

    def save(self, df: pd.DataFrame) -> Path:
        """写入 parquet，写前去重。"""
        if df.empty:
            logger.warning("空 DataFrame，跳过写入")
            return self.parquet_path

        df = df.drop_duplicates(subset=["thscode"], keep="last")
        df = df.sort_values("thscode").reset_index(drop=True)
        df.to_parquet(self.parquet_path, index=False)
        logger.info("写入 %s: %d 行", self.parquet_path, len(df))
        return self.parquet_path

    # ── 主流程 ──

    def run(self, force: bool = False) -> pd.DataFrame:
        """执行完整 pipeline。

        Args:
            force: 强制全量重跑，忽略已有缓存
        """
        if not force and self.parquet_path.exists():
            existing = pd.read_parquet(self.parquet_path)
            logger.info("已有缓存 %s: %d 行，跳过 (用 --force 强制重跑)", self.parquet_path, len(existing))
            return existing

        logger.info("=== iFinD 公募基金基本信息 Pipeline 开始 ===")

        # Step 1: 获取代码列表
        category_codes = self.fetch_fund_codes()
        all_codes = self.deduplicate_codes(category_codes)

        if not all_codes:
            logger.error("未获取到任何基金代码")
            return pd.DataFrame()

        # Step 2: 分批获取基本信息
        df = self.fetch_basicinfo(all_codes)

        # Step 3: 存储
        self.save(df)

        logger.info("=== Pipeline 完成: %d 只基金 ===", len(df))
        return df
