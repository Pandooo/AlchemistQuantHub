"""iFinD A股基本信息 Pipeline。

数据流:
  1. data_pool p03291 获取全部A股代码列表
  2. THS_BD (indipara) 分批获取 16 个基础指标
  3. 列名映射 + 写 parquet

缓存: .cache/ifind/cn_eq_stock_basicinfo/all.parquet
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


class StockBasicinfoPipeline:
    """iFinD A股基本信息 pipeline。"""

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

    # ── Step 1: 获取A股代码列表 ──

    def fetch_stock_codes(self) -> list[str]:
        """通过 data_pool p03291 获取沪深A股代码列表（排除北交所）。"""
        src = self.cfg["codes_source"]
        resp = self.client.data_pool(
            reportname=src["reportname"],
            functionpara={"date": time.strftime("%Y%m%d"), "blockname": src["blockname"]},
            outputpara="p03291_f002,p03291_f003",
        )
        tables = resp.get("tables", [])
        if tables:
            all_codes = tables[0].get("table", {}).get("p03291_f002", [])
            codes = [c for c in all_codes if not c.endswith(".BJ")]
            logger.info("沪深A股: %d 只 (排除北交所 %d 只)", len(codes), len(all_codes) - len(codes))
            return codes
        logger.warning("未获取到A股代码列表")
        return []

    # ── Step 2: 分批获取基本信息 ──

    def _build_indipara(self) -> list[dict[str, Any]]:
        """构建 THS_BD indipara 参数，处理 {today} 占位符。"""
        today = time.strftime("%Y-%m-%d")
        result = []
        for item in self.cfg["basicinfo_indicators"]:
            params = [
                p.replace("{today}", today) if isinstance(p, str) else p
                for p in item.get("indiparams", [])
            ]
            result.append({"indicator": item["indicator"], "indiparams": params})
        return result

    def _build_column_map(self) -> dict[str, str]:
        """构建 iFinD 指标名 → 简化列名 映射。"""
        return {
            item["indicator"]: item["column"]
            for item in self.cfg["basicinfo_indicators"]
        }

    def fetch_basicinfo(self, codes: list[str]) -> pd.DataFrame:
        """分批获取A股基本信息。"""
        batch_size = self.cfg.get("batch_size", 600)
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
                "批次 %d/%d: 获取 %d 只股票基本信息...",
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
        logger.info("基本信息 DataFrame: %d 行 × %d 列, 总额度消耗: %d", len(df), len(df.columns), total_vol)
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
        """执行完整 pipeline。"""
        if not force and self.parquet_path.exists():
            existing = pd.read_parquet(self.parquet_path)
            logger.info("已有缓存 %s: %d 行，跳过 (用 --force 强制重跑)", self.parquet_path, len(existing))
            return existing

        logger.info("=== iFinD A股基本信息 Pipeline 开始 ===")

        # Step 1: 获取代码列表
        codes = self.fetch_stock_codes()
        if not codes:
            logger.error("未获取到任何A股代码")
            return pd.DataFrame()

        # Step 2: 分批获取基本信息
        df = self.fetch_basicinfo(codes)

        # Step 3: 存储
        self.save(df)

        logger.info("=== Pipeline 完成: %d 只股票 ===", len(df))
        return df
