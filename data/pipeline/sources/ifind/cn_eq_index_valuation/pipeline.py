"""iFinD 指数估值时序 Pipeline。

数据流:
  THS_DS (date_sequence) → 按年分 parquet

缓存: .cache/ifind/cn_eq_index_valuation/{year}.parquet

Schema:
  trade_date  str    "YYYY-MM-DD"
  index_code  str    "000985.CSI"
  total_mv    float  总市值（元）
  float_mv    float  流通市值（元）

指标:
  ths_market_value_index  — 总市值 (估值指标节点 seq=660341)
  ths_current_mv_index    — 流通市值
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


class IndexValuationPipeline:
    """iFinD 指数估值时序 pipeline（单/少量标的 OTV）。"""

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
        d = IFIND_CACHE / self.cfg["datasets"]["cn_eq_index_valuation"]["cache_dir"]
        d.mkdir(parents=True, exist_ok=True)
        return d

    # ── 增量检测 ──

    def detect_missing_years(self, start_year: int, end_year: int) -> list[int]:
        """返回缺失或不完整的年份列表。"""
        import datetime
        missing = []
        current_year = datetime.date.today().year
        for y in range(start_year, end_year + 1):
            fp = self.cache_dir / f"{y}.parquet"
            if not fp.exists():
                missing.append(y)
            elif y == current_year:
                # 当年文件总是重拉以获取最新数据
                missing.append(y)
        return missing

    # ── 数据拉取 ──

    def _fetch_segment(self, code: str, startdate: str, enddate: str) -> pd.DataFrame:
        """拉取单个代码单段时间的估值时序（内部方法，单次请求）。"""
        indipara = [
            {"indicator": item["indicator"], "indiparams": list(item["indiparams"])}
            for item in self.cfg["indicators"]
        ]

        resp = self.client.ths_ds(
            codes=code,
            indipara=indipara,
            startdate=startdate,
            enddate=enddate,
            functionpara={"Fill": "Blank"},
        )

        if resp.get("errorcode", 0) != 0:
            logger.error(
                "拉取 %s [%s~%s] 失败: errorcode=%s errmsg=%s",
                code, startdate, enddate, resp.get("errorcode"), resp.get("errmsg"),
            )
            return pd.DataFrame()

        tables = resp.get("tables", [])
        if not tables:
            return pd.DataFrame()

        t = tables[0]
        times = t.get("time", [])
        tdata = t.get("table", {})

        if not times:
            return pd.DataFrame()

        rows: dict[str, list] = {"trade_date": times, "index_code": [code] * len(times)}
        for item in self.cfg["indicators"]:
            col = item["column"]
            indi = item["indicator"]
            rows[col] = tdata.get(indi, [None] * len(times))

        df = pd.DataFrame(rows)
        logger.debug(
            "  %s [%s~%s]: %d 行, dataVol=%s",
            code, startdate, enddate, len(df), resp.get("dataVol", "?"),
        )
        return df

    def fetch_year(self, code: str, year: int) -> pd.DataFrame:
        """拉取单个代码单个年份的估值时序（按季度分批，避免服务器超时）。"""
        # 按季度分批，每批约 60 个交易日
        quarters = [
            (f"{year}-01-01", f"{year}-03-31"),
            (f"{year}-04-01", f"{year}-06-30"),
            (f"{year}-07-01", f"{year}-09-30"),
            (f"{year}-10-01", f"{year}-12-31"),
        ]

        frames: list[pd.DataFrame] = []
        for start, end in quarters:
            seg = self._fetch_segment(code, start, end)
            if not seg.empty:
                frames.append(seg)

        if not frames:
            logger.warning("拉取 %s %d 年: 全部季度均无数据", code, year)
            return pd.DataFrame()

        df = pd.concat(frames, ignore_index=True)
        df = df.drop_duplicates(subset=["trade_date", "index_code"], keep="last")
        df = df.sort_values("trade_date").reset_index(drop=True)
        logger.info("  %s %d 年: %d 行 (按季度分批)", code, year, len(df))
        return df

    # ── 存储 ──

    def save_year(self, df: pd.DataFrame, year: int) -> Path:
        """按年写 parquet，写前按主键去重。"""
        if df.empty:
            logger.warning("  %d 年 DataFrame 为空，跳过写入", year)
            return self.cache_dir / f"{year}.parquet"

        df = df.drop_duplicates(subset=["trade_date", "index_code"], keep="last")
        df = df.sort_values(["index_code", "trade_date"]).reset_index(drop=True)
        fp = self.cache_dir / f"{year}.parquet"
        df.to_parquet(fp, index=False)
        logger.info("  写入 %s: %d 行", fp, len(df))
        return fp

    # ── 主流程 ──

    def run(self, force: bool = False, start_year: int = 2005) -> pd.DataFrame:
        """全量执行（或增量补齐缺失年份）。"""
        import datetime
        end_year = datetime.date.today().year

        if force:
            missing_years = list(range(start_year, end_year + 1))
            logger.info("=== [force] 全量重拉 %d~%d ===", start_year, end_year)
        else:
            missing_years = self.detect_missing_years(start_year, end_year)
            if not missing_years:
                logger.info("全部年份已到位，跳过 (用 --force 强制重跑)")
                return self._load_all()
            logger.info("=== 增量补齐: %s ===", missing_years)

        codes = self.cfg["codes"]
        all_frames: list[pd.DataFrame] = []

        for code in codes:
            logger.info("处理代码: %s", code)
            for year in missing_years:
                df_year = self.fetch_year(code, year)
                if not df_year.empty:
                    self.save_year(df_year, year)
                    all_frames.append(df_year)

        result = pd.concat(all_frames, ignore_index=True) if all_frames else pd.DataFrame()
        logger.info("=== Pipeline 完成: 本次拉取 %d 行 ===", len(result))
        return result

    def _load_all(self) -> pd.DataFrame:
        """读取所有年份 parquet，合并返回。"""
        frames = [
            pd.read_parquet(fp)
            for fp in sorted(self.cache_dir.glob("*.parquet"))
        ]
        return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
