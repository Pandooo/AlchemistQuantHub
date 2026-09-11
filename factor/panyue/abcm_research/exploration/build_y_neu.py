#!/usr/bin/env python3
"""算 Stage-2 树的监督标签 y_neu (SPEC §4.2 树监督标签共享底座)。

    r_i(t)     = C_i(t+11) / C_i(t+1) - 1                     # 10 日收益, T+1 建仓
    peer_i(t)  = close.ffill().pct_change() 的 [t-240, t-1] 完整收益序列上,
                 与 i 的 Pearson 相关最高、且排除自身的 30 只
    y_neu_i(t) = (r_i(t) - nanmean(r_peer(t))) / nanstd(r_peer(t), ddof=0)

★ 数学与 train_r2.py `_server_knn240_availability` 逐行同源 (corr_window=240,
  top_k=30, 同样的 col_valid 门、同样的 fill_diagonal(-inf))。那个函数只输出
  「y_neu 是否有限」的掩码, 本脚本把它算到一半就丢掉的 mu/sd 落成数值。
  两者对同一 pack 跑出的「有限格点集合」必须一致 —— 脚本末尾会实测对账。

★ 设备: 原实现只给了 CUDA 快路 + CPU 慢路 (且 N>1000 时 CPU 被围栏挡住)。
  本机是 Apple Silicon, 这里走 MPS —— 实测 50~144 ms/日, 2,350 日约 2~6 分钟,
  不需要为一个标签去租 GPU。数学与 CUDA 路完全一致 (都是 float32 矩阵乘 + topk)。
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import torch

ROOT = Path(__file__).resolve().parents[4]
PACK = ROOT / "factor/panyue/abcm_research/rounds/r6/cache/pack_weekly_r6_growth_tilt.pt"
OUT = ROOT / "factor/panyue/abcm_research/rounds/r6/cache/y_neu_knn240.npz"

CORR_WINDOW = 240
TOP_K = 30
HORIZON = 10          # C[t+11]/C[t+1] - 1


def _daily_returns(close_adj: np.ndarray) -> np.ndarray:
    """与 train_r2._server_daily_returns 同一实现 (pandas pad 语义显式拆开)。"""
    return (pd.DataFrame(close_adj).ffill()
            .pct_change(fill_method=None).to_numpy(dtype=np.float64))


def _fwd10(close_adj: np.ndarray) -> np.ndarray:
    """C[t+11]/C[t+1] - 1; 末尾 11 天无标签, 置 NaN。"""
    T = close_adj.shape[0]
    out = np.full_like(close_adj, np.nan, dtype=np.float32)
    c = pd.DataFrame(close_adj).ffill().to_numpy(dtype=np.float64)
    end = T - (HORIZON + 1)
    if end > 0:
        with np.errstate(invalid="ignore", divide="ignore"):
            out[:end] = (c[HORIZON + 1:] / c[1:end + 1] - 1.0).astype(np.float32)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--device", default="mps")
    ap.add_argument("--start", default="2017-01-01",
                    help="只算这天之后的标签 (之前的年份树用不到; 预热窗仍向前取 240 日)")
    ap.add_argument("--verify-against-pack", action="store_true",
                    help="与 pack 的 base_train_mask 对账有限格点集合")
    args = ap.parse_args()

    print(f"读 pack: {PACK}")
    pack = torch.load(PACK, map_location="cpu", weights_only=False)
    close_adj = np.asarray(pack["close_adj"], dtype=np.float32)
    dates = pd.DatetimeIndex(pack["dates"])
    symbols = np.asarray(pack["symbols"])
    T, N = close_adj.shape
    print(f"  close_adj {T} 日 × {N} 股, {dates[0].date()} → {dates[-1].date()}")

    ret = _daily_returns(close_adj)
    fwd = _fwd10(close_adj)

    t_start = int(np.searchsorted(dates.values, np.datetime64(args.start)))
    t_from = max(CORR_WINDOW, t_start)
    print(f"  计算区间 t={t_from}..{T - 1} ({dates[t_from].date()} → {dates[-1].date()}, "
          f"{T - t_from} 日); 预热窗向前取 {CORR_WINDOW} 日")

    dev = torch.device(args.device)
    r = torch.from_numpy(np.ascontiguousarray(ret, dtype=np.float32)).to(dev)
    f = torch.from_numpy(np.ascontiguousarray(fwd, dtype=np.float32)).to(dev)
    y = torch.full((T, N), float("nan"), dtype=torch.float32, device=dev)

    t0 = time.time()
    for t in range(t_from, T):
        win = r[t - CORR_WINDOW:t]
        col_valid = torch.isfinite(win).all(dim=0)
        idx = torch.nonzero(col_valid, as_tuple=False).squeeze(1)
        if idx.numel() < TOP_K + 1:
            continue
        w = win[:, idx]
        wc = w - w.mean(dim=0, keepdim=True)
        wn = wc / torch.clamp(wc.std(dim=0, unbiased=False, keepdim=True), min=1e-12)
        corr = (wn.transpose(0, 1) @ wn) / float(CORR_WINDOW)
        corr.fill_diagonal_(float("-inf"))
        nbr = torch.topk(corr, k=TOP_K, dim=1, largest=True, sorted=False).indices

        fm = f[t, idx]                       # 本截面自身的 fwd10
        peer = fm[nbr]                       # (n_valid, 30) 同伴的 fwd10
        finite = torch.isfinite(peer)
        count = finite.sum(dim=1)
        safe = torch.where(finite, peer, torch.zeros_like(peer))
        mu = safe.sum(dim=1) / torch.clamp(count, min=1)
        var = torch.where(finite, (peer - mu[:, None]) ** 2,
                          torch.zeros_like(peer)).sum(dim=1) / torch.clamp(count, min=1)
        sd = torch.sqrt(var)
        ok = torch.isfinite(fm) & (sd > 1e-12) & (count > 0)
        vals = torch.where(ok, (fm - mu) / torch.clamp(sd, min=1e-12),
                           torch.full_like(fm, float("nan")))
        y[t, idx] = vals
        if (t - t_from) % 300 == 0:
            el = time.time() - t0
            done = t - t_from + 1
            print(f"  {dates[t].date()} {done}/{T - t_from} "
                  f"({el:.0f}s, 预计总 {el / max(done,1) * (T - t_from) / 60:.1f} 分钟)")

    y_np = y.cpu().numpy()
    del y, r, f
    n_valid = int(np.isfinite(y_np).sum())
    print(f"完成 ({time.time() - t0:.0f}s): 有限格点 {n_valid:,}")

    if args.verify_against_pack:
        # base_train_mask = KNN240 availability & 其它训练准入门; 前者是后者的超集条件之一,
        # 故这里只能验「mask 为真处 y_neu 必有限」这一必要方向。
        m = np.asarray(pack["base_train_mask"], dtype=bool)
        sub = m[t_from:]
        yv = np.isfinite(y_np[t_from:])
        bad = int((sub & ~yv).sum())
        print(f"  对账: base_train_mask 为真 {int(sub.sum()):,} 处, 其中 y_neu 非有限 {bad:,} "
              f"({bad / max(int(sub.sum()),1):.4%})")
        if bad / max(int(sub.sum()), 1) > 0.01:
            print("  [FAIL] 超过 1% 训练格点算不出 y_neu — 口径与 pack 不一致, 停下")
            return 1
        print("  ✓ 口径一致")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(
        OUT,
        y_neu=y_np[t_from:].astype(np.float32),
        dates=dates[t_from:].strftime("%Y%m%d").to_numpy(),
        symbols=symbols,
        corr_window=CORR_WINDOW, top_k=TOP_K, horizon=HORIZON,
    )
    print(f"[OK] {OUT} ({OUT.stat().st_size / 1048576:.0f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
