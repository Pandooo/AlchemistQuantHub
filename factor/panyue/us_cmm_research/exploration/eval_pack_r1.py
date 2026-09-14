#!/usr/bin/env python3
"""r1 pack 路径诊断评价 (research 用, 非标准回测产物):
逐月 (信号日) 用 label_cutoff ≤ T 的批次 5 seed 推理, 计算
  - ẑ 的截面离散度 (std / 分位) —— 判定权重函数是否退化为等权 (ẑ≈常数 ⇒ CMM≡SM)
  - CMM 与 SM 的月度 Spearman RankIC (对 pack 内 z-score 标签, 秩不变) / 胜率 / ICIR
  - CMM 与 SM 的截面秩相关
  - 权重稀疏性 (📖 Fig.2 锚点 A3): 前 1% / 15% 天承担的权重份额
  - 各批次训练曲线摘要 (best_epoch / val_mse / epochs_run)
用法: .venv/bin/python3 eval_pack_r1.py [--pack ...] [--ckpt-root ...] [--out rounds/r1/eval/pack_eval.md]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import torch
from scipy.stats import spearmanr

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import factor_r1 as FM  # noqa: E402
from feature_r1 import load_pack  # noqa: E402
from train_r1 import DEFAULT_PACK, DEFAULT_ROUND_DIR, DEFAULT_VARIANT, ckpt_root_for, load_models  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pack", default=str(DEFAULT_PACK))
    ap.add_argument("--variant", default=DEFAULT_VARIANT, choices=sorted(FM.VARIANT_CHARS))
    ap.add_argument("--ckpt-root", default=None, help="默认 <ROUND_DIR>/checkpoints/us_cmm_<variant>")
    ap.add_argument("--out", default=None, help="默认 <ROUND_DIR>/eval/pack_eval_<variant>.md")
    args = ap.parse_args()
    pack = load_pack(Path(args.pack))
    ckpt_root = Path(args.ckpt_root) if args.ckpt_root else ckpt_root_for(args.variant)
    args.out = args.out or str(DEFAULT_ROUND_DIR / "eval" / f"pack_eval_{args.variant}.md")
    vcols = FM.variant_column_index(pack.get("char_names", FM.CHAR_NAMES), args.variant)
    cutoffs = sorted(c for c in (FM.parse_vintage_dirname(p.name) for p in ckpt_root.glob("vintage_*")) if c is not None)
    months = pd.to_datetime(pack["months"])
    X, R, M, Y = pack["x"], pack["r"], pack["mask"], pack["y"].numpy()
    mid = pack["month_id"].numpy()
    device = torch.device("cpu")
    rows = []
    cache: dict[str, list] = {}
    with torch.no_grad():
        for k, T in enumerate(months):
            c = FM.select_vintage(T, cutoffs)
            if c is None:
                continue
            key = str(c)
            if key not in cache:
                cache[key] = load_models(ckpt_root, c, device)
            idx = np.where(mid == k)[0]
            x, r, m = X[idx][:, vcols].contiguous(), R[idx], M[idx]
            zs = torch.stack([mod(x) for mod in cache[key]])            # seeds × N
            sig = torch.stack([FM.cmm_signal(zs[i], r, m) for i in range(zs.shape[0])]).mean(0).numpy()
            zbar = zs.mean(0).numpy()
            sm = FM.sm_signal(r.numpy(), m.numpy())
            y = Y[idx]
            fin = np.isfinite(y)
            ic_cmm = spearmanr(sig[fin], y[fin]).correlation if fin.sum() > 30 else np.nan
            ic_sm = spearmanr(sm[fin], y[fin]).correlation if fin.sum() > 30 else np.nan
            rho = spearmanr(sig, sm).correlation
            # 权重稀疏性: 用 seed 均值 ẑ 算一次权重 (近似)
            score = zbar[:, None] * r.numpy()
            score = np.where(m.numpy(), score, -np.inf)
            e = np.exp(score - score.max(1, keepdims=True)); e = np.where(m.numpy(), e, 0.0)
            w = e / e.sum(1, keepdims=True)
            ws = -np.sort(-w, axis=1)
            cum = np.cumsum(ws, axis=1)
            share_top1 = np.nanmean(cum[:, max(1, int(round(0.01 * FM.N_FORMATION))) - 1])
            share_top15 = np.nanmean(cum[:, int(round(0.15 * FM.N_FORMATION)) - 1])
            rows.append({"T": T, "vintage": key, "n": len(idx), "z_std": float(zbar.std()), "z_p05": float(np.percentile(zbar, 5)),
                         "z_p95": float(np.percentile(zbar, 95)), "z_mean": float(zbar.mean()), "ic_cmm": ic_cmm, "ic_sm": ic_sm,
                         "rho_cmm_sm": rho, "w_top1pct": share_top1, "w_top15pct": share_top15,
                         "seed_corr": float(np.mean([spearmanr(zs[i].numpy(), zs[j].numpy()).correlation
                                                     for i in range(zs.shape[0]) for j in range(i + 1, zs.shape[0])]))})
    df = pd.DataFrame(rows).set_index("T")
    lines = [f"# {DEFAULT_ROUND_DIR.name} pack 路径诊断 (非标准回测, 变体 {args.variant})", "", f"months served: {len(df)}  ({df.index[0].date()} .. {df.index[-1].date()})", ""]
    ev = df.dropna(subset=["ic_cmm"])
    def _s(col):
        v = ev[col]; return f"mean={v.mean():+.4f} win={np.mean(v > 0):.1%} ICIR={v.mean() / v.std():.2f}"
    lines += ["## 月度 RankIC (对下月收益, 样本外月份)", f"- CMM: {_s('ic_cmm')}", f"- SM : {_s('ic_sm')}",
              f"- CMM−SM 月度差 mean={(ev.ic_cmm - ev.ic_sm).mean():+.4f}, CMM>SM 月占比 {np.mean(ev.ic_cmm > ev.ic_sm):.1%}", ""]
    lines += ["## ẑ 离散度与权重稀疏性 (📖 Fig.2: 1% 天≈30%, 15% 天≈50% 权重)",
              f"- ẑ 截面 std: median {df.z_std.median():.3f}, p05..p95 of (z_p05,z_p95) 中位 [{df.z_p05.median():.2f}, {df.z_p95.median():.2f}], ẑ 均值中位 {df.z_mean.median():.3f}",
              f"- 权重份额: top1% 天 {df.w_top1pct.mean():.1%} (等权 1.0%), top15% 天 {df.w_top15pct.mean():.1%} (等权 15%)",
              f"- CMM 与 SM 截面秩相关 中位 {df.rho_cmm_sm.median():.3f}", f"- 5 seed 的 ẑ 两两秩相关 中位 {df.seed_corr.median():.3f}", ""]
    lines += ["## 分年 RankIC", ev.groupby(ev.index.year)[["ic_cmm", "ic_sm"]].mean().round(4).to_string(), ""]
    lines += ["## 批次训练摘要"]
    for c in cutoffs:
        mp = ckpt_root / FM.vintage_dirname(c) / "manifest.json"
        if mp.exists():
            m = json.loads(mp.read_text())
            lines.append(f"- {c}: " + ", ".join(f"seed{s[-2:]} ep{v['best_epoch']}/{v['epochs_run']} val={v['val_mse']:.6f}" for s, v in m["seeds"].items()))
    out = Path(args.out); out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines), encoding="utf-8")
    df.to_parquet(out.with_suffix(".parquet"))
    print("\n".join(lines))


if __name__ == "__main__":
    main()
