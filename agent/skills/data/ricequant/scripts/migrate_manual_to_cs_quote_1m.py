"""manual cn_eq_stock_mktinfo_1min → ricequant cn_cs_quote_1m 结构转译迁移 (已退役).

依据: .data/cache/panyue_data_rq1m_ablation/ABLATION_REPORT.md (2026-06-12 跨源消融)
状态: 一次性转译已完成；manual raw 已于 2026-06-15 删除，本脚本仅保留为历史 provenance，
      不再作为 active pipeline 使用。
口径 (用户确认):
  1. 列名: ts_code→secu_code, trade_time→datetime, vol→volume, amount→total_turnover
  2. 241→240 bar: 09:30 竞价 bar 并入 09:31 (open 取 09:30, high/low 极值, 量额加和)
  3. float32→float64; 补 num_trades=0.0 (与米筐无数据年代行为一致)
  4. 15:00 bar close 统一回刷为当日未复权日线 close (cn_cs_quote_1d);
     volume==0 的填充 bar 四价全刷, volume>0 只刷 close 并 clip high/low
  5. 输出 {year}.parquet.building (snappy, 每日一个 row group), align 通过后由
     调用方 rename 为 {year}.parquet

用法:
  .venv/bin/python3 agent/skills/data/ricequant/scripts/migrate_manual_to_cs_quote_1m.py --years 2016
  .venv/bin/python3 agent/skills/data/ricequant/scripts/migrate_manual_to_cs_quote_1m.py   # 全量 2010-2026
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

PROJ = Path(__file__).resolve().parents[5]
MANUAL = PROJ / ".data/raw/manual/cn_eq_stock_mktinfo_1min"
DAILY = PROJ / ".data/raw/ricequant/cn_cs_quote_1d"
TARGET = PROJ / ".data/raw/ricequant/cn_cs_quote_1m"

# 与已有 2005-2007.parquet (真米筐) 完全一致的列序与类型
SCHEMA = pa.schema([
    ("secu_code", pa.string()),
    ("datetime", pa.timestamp("ns")),
    ("open", pa.float64()),
    ("total_turnover", pa.float64()),
    ("close", pa.float64()),
    ("volume", pa.float64()),
    ("low", pa.float64()),
    ("num_trades", pa.float64()),
    ("high", pa.float64()),
])
COLS = [f.name for f in SCHEMA]


def load_daily_close(year: int) -> pd.Series:
    """(date_str, secu_code) → 未复权日线 close."""
    d = pd.read_parquet(DAILY / f"{year}.parquet", columns=["date", "secu_code", "close"])
    d["date"] = pd.to_datetime(d["date"]).dt.strftime("%Y-%m-%d")
    return d.set_index(["date", "secu_code"])["close"]


def convert_day(f: Path, day: str, daily_close: pd.Series, stats: dict) -> pd.DataFrame:
    m = pd.read_parquet(f)
    m = m.rename(columns={"ts_code": "secu_code", "vol": "volume",
                          "amount": "total_turnover"})
    m["datetime"] = pd.to_datetime(m["trade_time"])
    for c in ("open", "high", "low", "close", "volume", "total_turnover"):
        m[c] = m[c].astype("float64")

    # --- 09:30 竞价并入 09:31 ---
    t930 = pd.Timestamp(f"{day} 09:30:00")
    t931 = pd.Timestamp(f"{day} 09:31:00")
    b30 = m[m["datetime"] == t930].set_index("secu_code")
    m = m[m["datetime"] != t930]
    is31 = m["datetime"] == t931
    sub = m.loc[is31].set_index("secu_code")
    a = b30.reindex(sub.index)
    has = a["open"].notna()
    sub.loc[has, "open"] = a.loc[has, "open"]
    sub.loc[has, "high"] = pd.concat([sub.loc[has, "high"], a.loc[has, "high"]], axis=1).max(axis=1)
    sub.loc[has, "low"] = pd.concat([sub.loc[has, "low"], a.loc[has, "low"]], axis=1).min(axis=1)
    sub["volume"] = sub["volume"].add(a["volume"].fillna(0))
    sub["total_turnover"] = sub["total_turnover"].add(a["total_turnover"].fillna(0))
    m.loc[is31, ["open", "high", "low", "close", "volume", "total_turnover"]] = (
        sub[["open", "high", "low", "close", "volume", "total_turnover"]].to_numpy())

    # --- 15:00 close 回刷为日线 close ---
    t1500 = pd.Timestamp(f"{day} 15:00:00")
    is15 = m["datetime"] == t1500
    codes15 = m.loc[is15, "secu_code"]
    key = pd.MultiIndex.from_arrays([[day] * len(codes15), codes15])
    dc = pd.Series(daily_close.reindex(key).to_numpy(), index=m.index[is15])
    found = dc.notna()
    novol = m.loc[is15, "volume"].eq(0) & found
    onlyc = ~m.loc[is15, "volume"].eq(0) & found
    for c in ("open", "high", "low", "close"):
        m.loc[novol[novol].index, c] = dc[novol]
    m.loc[onlyc[onlyc].index, "close"] = dc[onlyc]
    m.loc[onlyc[onlyc].index, "high"] = pd.concat(
        [m.loc[onlyc[onlyc].index, "high"], dc[onlyc]], axis=1).max(axis=1)
    m.loc[onlyc[onlyc].index, "low"] = pd.concat(
        [m.loc[onlyc[onlyc].index, "low"], dc[onlyc]], axis=1).min(axis=1)
    stats["close_refreshed"] += int(found.sum())
    stats["close_daily_missing"] += int((~found).sum())

    m["num_trades"] = 0.0
    return m[COLS].sort_values(["secu_code", "datetime"])


def run_year(year: int) -> None:
    final = TARGET / f"{year}.parquet"
    if final.exists():
        print(f"[skip] {year}.parquet 已存在 (最终产物, 不覆盖)", flush=True)
        return
    files = sorted((MANUAL / str(year)).glob("*.parquet"))
    if not files:
        print(f"[skip] {year} manual 无文件", flush=True)
        return
    building = TARGET / f"{year}.parquet.building"
    daily_close = load_daily_close(year)
    stats = {"close_refreshed": 0, "close_daily_missing": 0}
    t0 = time.time()
    writer = pq.ParquetWriter(building, SCHEMA, compression="snappy")
    try:
        for i, f in enumerate(files, 1):
            day = f"{f.stem[:4]}-{f.stem[4:6]}-{f.stem[6:]}"
            df = convert_day(f, day, daily_close, stats)
            writer.write_table(pa.Table.from_pandas(df, schema=SCHEMA, preserve_index=False))
            if i % 50 == 0 or i == len(files):
                print(f"[{year}] {i}/{len(files)} ({day}) {time.time()-t0:.0f}s", flush=True)
    finally:
        writer.close()
    print(f"[done] {year}: {len(files)} 天, close 回刷 {stats['close_refreshed']}, "
          f"日线缺失保留原值 {stats['close_daily_missing']}, 耗时 {time.time()-t0:.0f}s",
          flush=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--years", nargs="*", type=int, default=list(range(2010, 2027)))
    args = ap.parse_args()
    if not MANUAL.exists():
        raise FileNotFoundError(
            f"{MANUAL} 已删除；migrate_manual_to_cs_quote_1m.py 已退役，请使用 "
            "agent/skills/data/ricequant/scripts/bootstrap_cs_quote_1m.py 维护 cn_cs_quote_1m"
        )
    print(f"转译年份: {args.years}", flush=True)
    for y in args.years:
        run_year(y)
    print("全部年份处理完毕", flush=True)


if __name__ == "__main__":
    main()
