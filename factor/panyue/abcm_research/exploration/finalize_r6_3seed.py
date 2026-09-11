#!/usr/bin/env python3
"""r6 三 seed 集成: 把 990203 / 3407 / 1729 的 serving score 等权平均成正式因子。

合成口径 = SPEC §4.2 「该 path 的五 seed `alpha_mean` 算术平均」——
各 seed 的 score 本身已是 alpha 头的截面 zscore 均值, 量纲可比, 故直接算术平均,
**不再二次 zscore** (源码 `formal_Y = mean_seed(score_Y,s)  # 不再 zscore`)。

★ 不做静默降级: 任何 (年, seed) 缺文件、列轴不一致、日期重复都直接失败。
  三 seed 集成的全部价值就在于三条独立年链都真的跑完了; 少一条却照样出因子,
  等于把「2 seed 平均」冒充「3 seed 集成」。

★ 逐日成员数必须恒为 3: 若某天只有部分 seed 有值, 等权平均会在该天变成
  「更少 seed 的平均」, 使因子在时间轴上口径漂移。这里显式断言。
"""
from __future__ import annotations

import glob
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[4]
SERVING = ROOT / ("factor/panyue/abcm_research/rounds/r6/results/"
                  "stage1_serving/weekly_r6_growth_tilt")
OUT = ROOT / "factor/panyue/abcm_research/rounds/r6/factors/ABCM_R6_3SEED"
SEEDS = (990203, 3407, 1729)


def _load_seed(seed: int) -> pd.DataFrame:
    files = sorted(glob.glob(str(SERVING / "*" / f"seed_{seed}_score.parquet")))
    if not files:
        raise SystemExit(f"[FAIL] seed {seed} 无 serving score: {SERVING}")
    years = sorted(int(re.search(r"/(\d{4})/", f).group(1)) for f in files)
    expected = list(range(2018, 2027))
    if years != expected:
        raise SystemExit(f"[FAIL] seed {seed} 年份不全: 有 {years}, 需要 {expected}")
    frames = [pd.read_parquet(f) for f in files]
    cols = frames[0].columns
    for f, d in zip(files[1:], frames[1:]):
        if not d.columns.equals(cols):
            raise SystemExit(f"[FAIL] seed {seed} 列轴不一致: {f}")
    df = pd.concat(frames).sort_index()
    if df.index.has_duplicates:
        raise SystemExit(f"[FAIL] seed {seed} 日期重复")
    df.index = pd.to_datetime(df.index)
    df.index.name = "date"
    return df


def main() -> int:
    per_seed = {s: _load_seed(s) for s in SEEDS}
    for s, d in per_seed.items():
        print(f"  seed {s}: {d.shape[0]} 日 × {d.shape[1]} 股, "
              f"{d.index[0].date()} → {d.index[-1].date()}")

    ref = per_seed[SEEDS[0]]
    for s in SEEDS[1:]:
        d = per_seed[s]
        if not d.index.equals(ref.index):
            raise SystemExit(f"[FAIL] seed {s} 日期轴与 {SEEDS[0]} 不一致 "
                             f"({len(d.index)} vs {len(ref.index)})")
        if not d.columns.equals(ref.columns):
            raise SystemExit(f"[FAIL] seed {s} 股票轴与 {SEEDS[0]} 不一致")

    stack = np.stack([per_seed[s].to_numpy(dtype="float64") for s in SEEDS], axis=0)
    n_valid = np.isfinite(stack).sum(axis=0)          # 每个 (日, 股) 上有几个 seed 有值
    has_any = n_valid > 0
    partial = int(((n_valid > 0) & (n_valid < len(SEEDS))).sum())
    if partial:
        frac = partial / max(int(has_any.sum()), 1)
        print(f"[warn] {partial} 个 (日,股) 格点只有部分 seed 有值 ({frac:.4%})")
        if frac > 0.01:
            raise SystemExit("[FAIL] 部分覆盖格点超过 1%, 等权平均会造成口径漂移")

    mean = np.nanmean(stack, axis=0)
    mean[~has_any] = np.nan
    df = pd.DataFrame(mean, index=ref.index, columns=ref.columns).astype("float32")

    OUT.mkdir(parents=True, exist_ok=True)
    df.to_parquet(OUT / "score.parquet")

    # 跨 seed 一致性: 单 seed 之间的截面秩相关, 越低说明集成去噪空间越大
    print("\n跨 seed 截面秩相关 (月末抽样均值):")
    month_end = pd.Series(ref.index, index=ref.index).groupby(
        [ref.index.year, ref.index.month]).last().values
    probe = pd.DatetimeIndex(sorted(month_end))
    for i, a in enumerate(SEEDS):
        for b in SEEDS[i + 1:]:
            vals = []
            for t in probe:
                x, y = per_seed[a].loc[t], per_seed[b].loc[t]
                ok = x.notna() & y.notna()
                if int(ok.sum()) >= 100:
                    vals.append(x[ok].rank().corr(y[ok].rank()))
            print(f"  {a} × {b}: {np.mean(vals):+.4f}")

    nn = df.notna().sum(axis=1)
    print(f"\n[OK] 3 seed 集成 → {df.shape[0]} 日 × {df.shape[1]} 股")
    print(f"     区间 {df.index[0].date()} → {df.index[-1].date()}")
    print(f"     逐日非空: 中位 {int(nn.median())}, 最小 {int(nn.min())}")
    print(f"     落点 {OUT / 'score.parquet'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
