#!/usr/bin/env python3
"""r6 收尾: 把 9 年 serving score 拼成标准 score.parquet, 供 run_backtest 消费。

落点 rounds/r6/factors/ABCM_R6_GROWTH_TILT/ —— 本轮产物归本轮目录, 不借放到 r5。
与 r5/华源V3 的口径一致靠 **CLI 参数相同** (SPEC §7.1C) 保证, 不靠共用目录:
run_backtest 的回测参数全部来自命令行, 换 --round-dir 跑第二次结果完全等价。
"""
from __future__ import annotations

import glob
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[4]
SERVING = ROOT / ("factor/panyue/abcm_research/rounds/r6/results/"
                  "stage1_serving/weekly_r6_growth_tilt")
OUT = ROOT / "factor/panyue/abcm_research/rounds/r6/factors/ABCM_R6_GROWTH_TILT"


def main() -> int:
    files = sorted(glob.glob(str(SERVING / "*" / "seed_990203_score.parquet")))
    if not files:
        print(f"[FAIL] 未找到 serving score: {SERVING}")
        return 1
    frames = [pd.read_parquet(f) for f in files]
    cols = frames[0].columns
    for f, d in zip(files[1:], frames[1:]):
        if not d.columns.equals(cols):
            print(f"[FAIL] 列轴不一致: {f}")
            return 1
    df = pd.concat(frames).sort_index()
    if df.index.has_duplicates:
        print("[FAIL] 日期重复")
        return 1
    df.index = pd.to_datetime(df.index)
    df.index.name = "date"
    OUT.mkdir(parents=True, exist_ok=True)
    df.to_parquet(OUT / "score.parquet")

    nn = df.notna().sum(axis=1)
    print(f"[OK] {len(files)} 个年度文件 → {df.shape[0]} 日 × {df.shape[1]} 股")
    print(f"     区间 {df.index[0].date()} → {df.index[-1].date()}")
    print(f"     逐日非空: 中位 {int(nn.median())}, 最小 {int(nn.min())}")
    print(f"     年度日数 {df.groupby(df.index.year).size().to_dict()}")
    print(f"     落点 {OUT / 'score.parquet'}")
    print("\n下一步 (参数与 r5/V3 逐项相同, SPEC §7.1C):")
    print("  .venv/bin/python3 agent/plugins/public/auto-factor-replicate/skills/"
          "backtest/scripts/run_backtest.py \\")
    print("    --round-dir factor/panyue/abcm_research/rounds/r6 \\")
    print("    --spec-md factor/panyue/abcm_research/SPEC.md \\")
    print("    --filter-exact ABCM_R6_GROWTH_TILT \\")
    print("    --start 2018-01-02 --end 2026-08-17 \\")
    print("    --rebalance-mode month_end --rebalance-period 21 --entry-lag 1 "
          "--n-groups 20 \\")
    print("    --backtest-universe all_market --benchmark equal_weight \\")
    print("    --direction high --standardize rank_pct \\")
    print("    --exclude-st true --exclude-suspended true --min-listing-days 365 \\")
    print("    --max-workers 4   # 本机 24GB: 每 worker 约 2.7GB, 别再并行多任务")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
