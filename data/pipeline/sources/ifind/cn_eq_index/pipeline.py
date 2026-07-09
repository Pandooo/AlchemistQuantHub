"""iFinD 指数基本信息 Pipeline。

数据流:
  1. 从 gild 缓存读取指数代码列表
  2. THS_BD (indipara) 分批获取 7 个基础指标
  3. 列名映射 + 写 parquet

缓存: .cache/ifind/cn_eq_index_basicinfo/all.parquet
"""

from __future__ import annotations

import logging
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


class IndexBasicinfoPipeline:
    """iFinD 指数基本信息 pipeline。"""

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

    # ── Step 1: 获取指数代码列表 ──

    def fetch_index_codes(self) -> list[str]:
        """从 gild 缓存读取指数代码列表。"""
        from data.pipeline.base.cache_path import GILD_CACHE

        src = self.cfg["codes_source"]
        parquet = GILD_CACHE / src["parquet_path"]
        if not parquet.exists():
            logger.error("gild 指数缓存不存在: %s", parquet)
            return []

        df = pd.read_parquet(parquet)
        codes = df[src["code_column"]].dropna().tolist()
        logger.info("从 gild 缓存加载指数代码: %d 只", len(codes))
        return codes

    # ── Step 2: 分批获取基本信息 ──

    def _build_indipara(self) -> list[dict[str, Any]]:
        """构建 THS_BD indipara 参数。"""
        return [
            {"indicator": item["indicator"], "indiparams": item.get("indiparams", [])}
            for item in self.cfg["basicinfo_indicators"]
        ]

    def _build_column_map(self) -> dict[str, str]:
        return {
            item["indicator"]: item["column"]
            for item in self.cfg["basicinfo_indicators"]
        }

    def fetch_basicinfo(self, codes: list[str]) -> pd.DataFrame:
        """分批获取指数基本信息。"""
        batch_size = self.cfg.get("batch_size", 1400)
        indipara = self._build_indipara()
        column_map = self._build_column_map()

        all_rows: list[dict[str, Any]] = []
        total_batches = (len(codes) + batch_size - 1) // batch_size
        total_vol = 0

        for i in range(0, len(codes), batch_size):
            batch = codes[i : i + batch_size]
            batch_num = i // batch_size + 1
            codes_str = ",".join(batch)

            logger.info(
                "批次 %d/%d: 获取 %d 只指数基本信息...",
                batch_num, total_batches, len(batch),
            )

            payload = {"codes": codes_str, "indipara": indipara}
            try:
                resp = self.client._post("/basic_data_service", payload)
            except Exception as e:
                logger.error("批次 %d 异常: %s", batch_num, e)
                logger.warning("停止获取，保存已有数据 (%d 条)", len(all_rows))
                break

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

            batch_vol = resp.get("dataVol", 0)
            total_vol += batch_vol
            logger.info(
                "批次 %d/%d 完成: %d 条, 本批 %d 行额度, 累计 %d",
                batch_num, total_batches,
                len(resp.get("tables", [])),
                batch_vol, total_vol,
            )

        df = pd.DataFrame(all_rows)
        if not df.empty:
            df = df.drop_duplicates(subset=["thscode"], keep="last")
        logger.info("指数基本信息 DataFrame: %d 行 × %d 列, 总额度消耗: %d", len(df), len(df.columns), total_vol)
        return df

    # ── Step 3: 存储 ──

    def save(self, df: pd.DataFrame) -> Path:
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
        if not force and self.parquet_path.exists():
            existing = pd.read_parquet(self.parquet_path)
            logger.info("已有缓存 %s: %d 行，跳过 (用 --force 强制重跑)", self.parquet_path, len(existing))
            return existing

        logger.info("=== iFinD 指数基本信息 Pipeline 开始 ===")

        codes = self.fetch_index_codes()
        if not codes:
            logger.error("未获取到任何指数代码")
            return pd.DataFrame()

        df = self.fetch_basicinfo(codes)
        self.save(df)

        logger.info("=== Pipeline 完成: %d 只指数 ===", len(df))
        return df
