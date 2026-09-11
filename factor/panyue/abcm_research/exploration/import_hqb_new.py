#!/usr/bin/env python3
"""把外部因子 HQB_NEW 的逐日 CSV 导成回测可吃的 score.parquet。

来源: 用户提供的 HQB_NEW.zip → 三个独立 rar (非分卷) → 2,106 个逐日 CSV,
每个两列 `stock,factor_value`, 股票代码为 Wind 格式 (000001.SZ)。

做两件事, 都不改数值:
  1. 长表 → 日期 × 股票宽表
  2. 代码 Wind → rqalpha order_book_id (000001.SZ → 000001.XSHE), 与本项目
     既有 score.parquet 的列轴格式对齐, 否则回测端按列名 join 会全表落空

★ 不做任何标准化/去极值/中性化 —— 回测端统一按 `--standardize rank_pct` 处理,
  与 r6/华源V3 完全同一口径; 在这里先动数值会让三者不可比。
"""
from __future__ import annotations

import glob
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[4]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from quant_core.data.rqalpha_bridge.field_mapping import to_obid  # noqa: E402

SRC = Path(sys.argv[1]) if len(sys.argv) > 1 else None
OUT = ROOT / "factor/panyue/abcm_research/rounds/r6/factors/HQB_NEW/score.parquet"


def main() -> int:
    if SRC is None or not SRC.is_dir():
        print("用法: import_hqb_new.py <解压后的 CSV 根目录>")
        return 1
    files = sorted(glob.glob(str(SRC / "**" / "*.csv"), recursive=True))
    if not files:
        print(f"[FAIL] 未找到 CSV: {SRC}")
        return 1
    print(f"发现 {len(files)} 个逐日 CSV")

    series: dict[pd.Timestamp, pd.Series] = {}
    bad: list[str] = []
    for f in files:
        stem = Path(f).stem
        try:
            date = pd.Timestamp(f"{stem[:4]}-{stem[4:6]}-{stem[6:8]}")
        except Exception:  # noqa: BLE001
            bad.append(f"文件名非日期: {stem}")
            continue
        d = pd.read_csv(f)
        if list(d.columns) != ["stock", "factor_value"]:
            bad.append(f"{stem} 列名异常: {list(d.columns)}")
            continue
        s = pd.Series(d["factor_value"].to_numpy(), index=d["stock"].astype(str))
        if s.index.has_duplicates:
            bad.append(f"{stem} 股票重复 {int(s.index.duplicated().sum())} 个")
            s = s[~s.index.duplicated(keep="last")]
        if date in series:
            bad.append(f"{stem} 日期重复")
            continue
        series[date] = s
    if bad:
        print(f"[warn] {len(bad)} 处异常, 前 5: {bad[:5]}")

    df = pd.DataFrame(series).T.sort_index()
    df.index.name = "date"
    print(f"长表拼宽: {df.shape[0]} 日 × {df.shape[1]} 股 "
          f"({df.index[0].date()} → {df.index[-1].date()})")

    mapping = {c: to_obid(c) for c in df.columns}
    unmapped = [c for c, v in mapping.items() if not str(v).endswith(("XSHE", "XSHG", "XBEI"))]
    if unmapped:
        print(f"[warn] {len(unmapped)} 个代码未能映射到 rqalpha 后缀, 前 5: {unmapped[:5]}")
    df.columns = [mapping[c] for c in df.columns]
    if pd.Index(df.columns).has_duplicates:
        dup = pd.Index(df.columns)[pd.Index(df.columns).duplicated()].unique()
        print(f"[FAIL] 代码映射后出现重复列 {len(dup)} 个: {list(dup)[:5]}")
        return 1
    df = df.astype("float32")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(OUT)
    nn = df.notna().sum(axis=1)
    print(f"[OK] {OUT}")
    print(f"     逐日非空: 中位 {int(nn.median())}, 最小 {int(nn.min())}, 最大 {int(nn.max())}")
    print(f"     年度日数 {df.groupby(df.index.year).size().to_dict()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
