#!/usr/bin/env python3
"""将复权因子快照合并到个股日行情 parquet 中。

解决按年分区导出时窗口函数无法跨年 fill-forward 的问题。
策略: left join 除权事件 + groupby ffill + 跨年初始值回填。

用法:
    .venv/bin/python3 skills/gild/scripts/merge_adj_factor.py
    .venv/bin/python3 skills/gild/scripts/merge_adj_factor.py --year 2026
    .venv/bin/python3 skills/gild/scripts/merge_adj_factor.py --dry-run
"""
from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

CACHE_DIR = Path(".data/raw/gild")
QUOTE_DIR = CACHE_DIR / "cn_eq_stock_quote_1d"
ADJ_PATH = CACHE_DIR / "cn_eq_stock_adj_factor" / "all.parquet"


def load_adj_factor() -> pd.DataFrame:
    """加载复权因子快照，按 (secu_code, ex_divi_date) 排序。"""
    df = pd.read_parquet(ADJ_PATH)
    df["ex_divi_date"] = pd.to_datetime(df["ex_divi_date"])
    df = df.sort_values(["secu_code", "ex_divi_date"])
    return df[["secu_code", "ex_divi_date", "adj_factor"]]


def merge_one_year(path: Path, adj: pd.DataFrame, dry_run: bool = False) -> dict:
    """对单个年度 parquet 合并复权因子。

    三步合并:
    1. left join 当年除权事件 → 仅除权日有值
    2. groupby(secu_code) ffill → 年内向前填充
    3. 跨年初始值回填 → 填充年初到首次除权之间的空洞
    """
    df = pd.read_parquet(path)
    n_rows = len(df)
    if n_rows == 0:
        return {"file": path.name, "rows": 0, "skipped": True}

    df["trading_day"] = pd.to_datetime(df["trading_day"])

    # 移除旧的 adj_factor 列（如果存在）
    if "adj_factor" in df.columns:
        df = df.drop(columns=["adj_factor"])

    df = df.sort_values(["secu_code", "trading_day"]).reset_index(drop=True)
    year_start = df["trading_day"].min()

    # Step 1: 计算跨年初始值 — 每只股票在年初前的最新 adj_factor
    hist = adj[adj["ex_divi_date"] < year_start]
    if len(hist) > 0:
        initial = hist.groupby("secu_code").last().reset_index()
        initial = initial[["secu_code", "adj_factor"]].rename(
            columns={"adj_factor": "_init_adj"}
        )
    else:
        initial = pd.DataFrame(columns=["secu_code", "_init_adj"])

    # Step 2: left join 当年除权事件
    adj_events = adj.rename(columns={"ex_divi_date": "trading_day"})
    merged = df.merge(
        adj_events[["secu_code", "trading_day", "adj_factor"]],
        on=["secu_code", "trading_day"],
        how="left",
    )

    # Step 3: 年内 forward-fill
    merged = merged.sort_values(["secu_code", "trading_day"])
    merged["adj_factor"] = merged.groupby("secu_code")["adj_factor"].ffill()

    # Step 4: 用跨年初始值填充年初空洞
    merged = merged.merge(initial, on="secu_code", how="left")
    mask = merged["adj_factor"].isna() & merged["_init_adj"].notna()
    if mask.any():
        merged.loc[mask, "adj_factor"] = merged.loc[mask, "_init_adj"].values
    merged = merged.drop(columns=["_init_adj"])

    # Step 5: 从未除权的股票 → 1.0
    merged["adj_factor"] = merged["adj_factor"].fillna(1.0)

    n_ne1 = (merged["adj_factor"] != 1).sum()
    stats = {
        "file": path.name,
        "rows": n_rows,
        "adj_ne1": int(n_ne1),
        "pct": f"{n_ne1 / n_rows:.1%}",
        "skipped": False,
    }

    if not dry_run:
        merged.to_parquet(path, index=False, compression="zstd")

    return stats


def main():
    parser = argparse.ArgumentParser(description="合并复权因子到日行情")
    parser.add_argument("--year", type=int, help="仅处理指定年份")
    parser.add_argument("--dry-run", action="store_true", help="仅统计，不写入")
    args = parser.parse_args()

    if not ADJ_PATH.exists():
        print(f"[错误] 复权因子文件不存在: {ADJ_PATH}")
        print("请先导出 stock_adj_factor 数据集:")
        print("  python3 gild_export.py --only stock_adj_factor")
        return

    print("[加载] 复权因子快照...")
    adj = load_adj_factor()
    print(f"  {len(adj):,} 条除权记录, {adj.secu_code.nunique()} 只股票")
    print()

    files = sorted(QUOTE_DIR.glob("*.parquet"))
    if args.year:
        files = [f for f in files if f.stem == str(args.year)]

    if not files:
        print("[错误] 无 parquet 文件")
        return

    mode = "DRY-RUN" if args.dry_run else "写入"
    print(f"[合并] {len(files)} 个文件 ({mode})")
    print(f"{'文件':<20} {'行数':>10} {'非1因子':>10} {'占比':>8}")
    print("-" * 52)

    for f in files:
        stats = merge_one_year(f, adj, dry_run=args.dry_run)
        if stats["skipped"]:
            print(f"{stats['file']:<20} {'(空)':>10}")
        else:
            print(f"{stats['file']:<20} {stats['rows']:>10,} {stats['adj_ne1']:>10,} {stats['pct']:>8}")

    print()
    if args.dry_run:
        print("[完成] dry-run 结束，未修改任何文件")
    else:
        print(f"[完成] {len(files)} 个文件已更新")


if __name__ == "__main__":
    main()
