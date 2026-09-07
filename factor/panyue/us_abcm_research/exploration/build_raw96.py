#!/usr/bin/env python3
"""raw96: 2 路径 (daily, weekly) × 3 seed × 16 α 头 的均值 (SPEC 0.4.8, 用户 2026-09-06 "raw(96alpha mean)")。
每头已在 Stage-1 做过截面 zscore, 直接取均值。输出 rounds/r3/stage2_tree/raw96_alpha_mean.parquet (含 2019 若 serving 存在)。"""
import sys, numpy as np, pandas as pd
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import tree_stage2 as TS
frames = []
for year in TS.YEARS:
    acc = None; n = 0; dates = syms = None
    for path in ("daily", "weekly"):
        for seed in TS.SEEDS:
            root = TS.SERVING_ROOT if year >= 2020 else TS.SERVING_ROOT.parent / "stage1_serving_preroll"
            f = root / TS.VARIANTS[path] / str(year) / f"seed_{seed}_weak.npz"
            if not f.is_file(): continue
            z = np.load(f, allow_pickle=True); w = z["weak"][:, :, :int(z["alpha_dim"])]
            a = np.nanmean(w, axis=2); acc = a if acc is None else acc + a; n += 1
            dates = pd.to_datetime(z["dates"].astype(str)); syms = z["symbols"].astype(str)
    if acc is None: print(f"{year}: 无 serving, 跳过"); continue
    frames.append(pd.DataFrame(acc / n, index=dates, columns=syms)); print(f"{year}: {n} 个 (path, seed) 单元 → {frames[-1].shape}")
out = pd.concat(frames).sort_index(); f = TS.RESEARCH / "rounds/r3/stage2_tree/raw96_alpha_mean.parquet"; out.to_parquet(f)
print(f"写出 {f} {out.shape}, 首日 {out.index[0].date()}")
