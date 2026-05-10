"""cn_eq_stock_margin_stat_1d → EDB 兼容格式转换器。

将 gild 落地的 cn_eq_stock_margin_stat_1d 数据转换为 iFinD EDB parquet 格式，
写入 .cache/ifind/edb_data/margin_finance.parquet。

目标格式 (与 EdbDataPipeline 输出对齐):
  code   str  — 虚拟指标代码 (GILD_MT_946_{field})
  name   str  — 指标中文名
  date   date — 交易日期
  value  float — 指标值
  rtime  str  — 空字符串 (gild 无发布时间字段)

写入的虚拟指标:
  GILD_MT_946_rzmre  融资买入额(元) [SPEC 目标字段]
  GILD_MT_946_rzye   融资余额(元)
  GILD_MT_946_rqmcl  融券卖出量(股)
  GILD_MT_946_rqye   融券余额(元)
  GILD_MT_946_rzrqye 融资融券余额(元)

用法:
    .venv/bin/python3 -m data_pipeline.sources.gild.cn_eq_stock_margin_stat_1d.to_edb_format
    或:
    .venv/bin/python3 data_pipeline/sources/gild/cn_eq_stock_margin_stat_1d/to_edb_format.py
"""
from __future__ import annotations

import logging
import sys
from pathlib import Path

import pandas as pd

# 路径相关 (确保在项目根目录运行时可 import)
_PROJECT_ROOT = Path(__file__).resolve().parents[4]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from common.cache_path import GILD_CACHE, IFIND_CACHE

logger = logging.getLogger(__name__)

GILD_DIR = GILD_CACHE / "cn_eq_stock_margin_stat_1d"
OUT_PATH = IFIND_CACHE / "edb_data" / "margin_finance.parquet"

# 字段映射: gild 字段 → (虚拟EDB代码, 中文名)
FIELD_MAP = {
    "finance_buy_value": ("GILD_MT_946_rzmre", "融资买入额(元):全市场:沪深北合计"),
    "finance_value":     ("GILD_MT_946_rzye",  "融资余额(元):全市场:沪深北合计"),
    "security_sell_volume": ("GILD_MT_946_rqmcl", "融券卖出量(股):全市场:沪深北合计"),
    "security_value":    ("GILD_MT_946_rqye",  "融券余额(元):全市场:沪深北合计"),
    "trading_value":     ("GILD_MT_946_rzrqye", "融资融券余额(元):全市场:沪深北合计"),
}


def load_gild_margin() -> pd.DataFrame:
    """加载 gild cn_eq_stock_margin_stat_1d 所有年份数据。"""
    if not GILD_DIR.exists():
        raise FileNotFoundError(
            f"gild 数据目录不存在: {GILD_DIR}\n"
            "请先在聚源内网执行: python3 gild_export.py --only margin_stat_1d --year-start 2010\n"
            "然后搬运并: .venv/bin/python3 skills/gild/scripts/gild_import.py /path/to/received/"
        )

    files = sorted(GILD_DIR.glob("*.parquet"))
    if not files:
        raise FileNotFoundError(f"gild 数据目录为空: {GILD_DIR}")

    dfs = []
    for f in files:
        df = pd.read_parquet(f)
        dfs.append(df)
        logger.info(f"加载: {f.name} ({len(df)} 行)")

    combined = pd.concat(dfs, ignore_index=True)
    combined["trading_day"] = pd.to_datetime(combined["trading_day"])
    combined = combined.sort_values("trading_day").reset_index(drop=True)
    logger.info(f"gild margin 合计: {len(combined)} 行, {combined['trading_day'].min()} ~ {combined['trading_day'].max()}")
    return combined


def convert_to_edb(df: pd.DataFrame) -> pd.DataFrame:
    """将宽表转换为 EDB 长格式。"""
    records = []
    for gild_col, (code, name) in FIELD_MAP.items():
        if gild_col not in df.columns:
            logger.warning(f"字段缺失，跳过: {gild_col}")
            continue
        sub = pd.DataFrame({
            "code": code,
            "name": name,
            "date": df["trading_day"],
            "value": pd.to_numeric(df[gild_col], errors="coerce"),
            "rtime": "",
        })
        sub = sub.dropna(subset=["value"])
        records.append(sub)
        logger.info(f"指标 {code}: {len(sub)} 行")

    if not records:
        raise ValueError("没有任何有效字段，转换失败")

    out = pd.concat(records, ignore_index=True)
    out["date"] = pd.to_datetime(out["date"])
    out = out.drop_duplicates(subset=["code", "date"], keep="last")
    out = out.sort_values(["code", "date"]).reset_index(drop=True)
    return out


def main():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    logger.info("=== cn_eq_stock_margin_stat_1d → margin_finance.parquet ===")

    # 1. 加载 gild 数据
    raw = load_gild_margin()

    # 2. 转换为 EDB 长格式
    edb_df = convert_to_edb(raw)

    # 3. 写入
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    edb_df.to_parquet(OUT_PATH, index=False)
    logger.info(f"写入: {OUT_PATH} ({len(edb_df)} 行)")

    # 4. 摘要
    for code, grp in edb_df.groupby("code"):
        name = grp["name"].iloc[0]
        logger.info(
            f"  {code}: {len(grp)} 条, {grp['date'].min().date()} ~ {grp['date'].max().date()}"
            f"  [{name}]"
        )

    logger.info("=== 完成 ===")
    logger.info(f"下游加载路径: {OUT_PATH}")
    logger.info("SPEC 目标指标: GILD_MT_946_rzmre (融资买入额, 等价 Wind S_MARGIN_PURCHWITHBORROWMONEY)")


if __name__ == "__main__":
    main()
