#!/usr/bin/env python3
"""为 r7/r8/r9 三个新架构派生**原始口径**标签 (r6 pack 的标签是 CNE5 中性化残差, 不能用)。

★ 为什么只派生标签、不重建 pack:
  r6 pack 里真正贵的部分 (fields 5009×5545×6、base_train_mask、feature_eligibility、
  scaler、close_adj) 对新架构**完全可复用** —— KNN240 准入门吃的是原始 fwd10, 不受
  标签中性化影响; 6 通道几何与位置级 scaler 三条线共用。重建一份 pack 要 30-60 分钟,
  且云盘只有 100G 且跨实例共享 (见记忆 cloud-disk-quota-pack-corruption), 不值得。

产出 5 个标签 (T×N float32), 三轮按需取用:

| 标签 | 定义 | r7 ASTGNN | r8/r9 StyleNet |
|---|---|---|---|
| `y_rank10` | rank_cdf(fwd10) | — | **alpha 训练目标** |
| `y_rank20` | rank_cdf(fwd20) | — | **R² 训练目标** |
| `y_ex20`   | fwd20 − 当日截面均值 | — | **早停 R² 目标** |
| `y_ex10`   | fwd10 − 当日截面均值 | **验证 RankIC 目标** | 验证 IC 目标 |
| `y_neu`    | KNN240 peer 中性化 fwd10 | **训练目标** | — |

★ 一个容易漏的口径点: 原版的 `_original` 标签是「ret_1day 连乘后**减当日全截面等权均值**」
  的超额收益, 而我们的 fwd 是裸的 `C[t+11]/C[t+1]−1`。
  · 对 rank_cdf 标签: 减均值是单调变换, **秩不变**, 故无差异 → y_rank10/20 不减。
  · 对 raw 标签 (R²/IC 用): **有差异** → y_ex10/y_ex20 显式减截面均值。

★ y_neu 直接复用 build_y_neu.py 的产物 (已与 train_r2 的 KNN240 逐格对账一致),
  其口径经 func.ipynb cell 296 证实即原版 `ret_10day(s)_neutral`
  (目录名 ReturnAdjCloseT1T11_240CorrTop30Zscore5_ZZQZ 逐段吻合)。
  两处已知残差: ① `Zscore5` 的 "5" 未解 (疑为 clip ±5) ② 原版 peer 池是中证全指,
  我们是全市场 5,545 只。两者都记在 SPEC 偏差表里。
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import torch

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import factor_r2 as FM  # noqa: E402

R6 = ROOT / "factor/panyue/abcm_research/rounds/r6"
PACK = R6 / "cache/pack_weekly_r6_growth_tilt.pt"
Y_NEU = R6 / "cache/y_neu_knn240.npz"
OUT = ROOT / "factor/panyue/abcm_research/rounds/r7/cache/labels_raw_weekly.npz"

MIN_CROSS = 10          # 与 FM.rank_cdf 的整日 NaN 门一致


def _fwd(close_adj: np.ndarray, horizon: int) -> np.ndarray:
    """C[t+horizon+1] / C[t+1] − 1; 末尾 horizon+1 天无标签置 NaN。"""
    T = close_adj.shape[0]
    out = np.full_like(close_adj, np.nan, dtype=np.float32)
    c = pd.DataFrame(close_adj).ffill().to_numpy(dtype=np.float64)
    end = T - (horizon + 1)
    if end > 0:
        with np.errstate(invalid="ignore", divide="ignore"):
            out[:end] = (c[horizon + 1:] / c[1:end + 1] - 1.0).astype(np.float32)
    return out


def _excess(x: np.ndarray) -> np.ndarray:
    """减当日全截面等权均值 (原版 `_original` 口径)。整日有效数 < 10 则整日 NaN。"""
    out = np.full_like(x, np.nan, dtype=np.float32)
    for t in range(x.shape[0]):
        row = x[t]
        ok = np.isfinite(row)
        if int(ok.sum()) < MIN_CROSS:
            continue
        out[t, ok] = row[ok] - row[ok].mean()
    return out


def main() -> int:
    print(f"读 pack: {PACK}")
    pack = torch.load(PACK, map_location="cpu", weights_only=False)
    close_adj = np.asarray(pack["close_adj"], dtype=np.float32)
    dates = pd.DatetimeIndex(pack["dates"])
    symbols = np.asarray(pack["symbols"])
    T, N = close_adj.shape
    print(f"  {T} 日 × {N} 股, {dates[0].date()} → {dates[-1].date()}")

    fwd10 = _fwd(close_adj, 10)
    fwd20 = _fwd(close_adj, 20)
    print(f"  fwd10 有限 {int(np.isfinite(fwd10).sum()):,} / fwd20 {int(np.isfinite(fwd20).sum()):,}")

    y_rank10 = FM.rank_cdf(fwd10)
    y_rank20 = FM.rank_cdf(fwd20)
    y_ex10 = _excess(fwd10)
    y_ex20 = _excess(fwd20)
    print(f"  rank_cdf 有限 {int(np.isfinite(y_rank10).sum()):,} / {int(np.isfinite(y_rank20).sum()):,}")
    print(f"  超额     有限 {int(np.isfinite(y_ex10).sum()):,} / {int(np.isfinite(y_ex20).sum()):,}")

    # ── y_neu: 复用已算好的 KNN240, 对齐到 pack 的完整日期轴 ──
    if not Y_NEU.exists():
        print(f"[FAIL] 缺 y_neu: {Y_NEU}\n       先跑 build_y_neu.py")
        return 1
    z = np.load(Y_NEU, allow_pickle=True)
    yn_dates = pd.to_datetime(pd.Index(z["dates"]), format="%Y%m%d")
    if not np.array_equal(np.asarray(z["symbols"]), symbols):
        print("[FAIL] y_neu 的股票轴与 pack 不一致")
        return 1
    y_neu = np.full((T, N), np.nan, dtype=np.float32)
    pos = dates.get_indexer(yn_dates)
    if (pos < 0).any():
        print(f"[FAIL] y_neu 有 {int((pos < 0).sum())} 个日期不在 pack 日期轴上")
        return 1
    y_neu[pos] = z["y_neu"].astype(np.float32)
    print(f"  y_neu    有限 {int(np.isfinite(y_neu).sum()):,} (覆盖 {yn_dates[0].date()} → {yn_dates[-1].date()})")

    # ── 一致性自检: 训练准入域内标签必须有值 ──
    mask = np.asarray(pack["base_train_mask"], dtype=bool)
    probe = mask[len(dates) - 2500:]        # 只查近 10 年, 早期 y_neu 本就没算
    for name, arr in (("y_rank10", y_rank10), ("y_ex10", y_ex10), ("y_neu", y_neu)):
        sub = arr[len(dates) - 2500:]
        bad = int((probe & ~np.isfinite(sub)).sum())
        tot = int(probe.sum())
        frac = bad / max(tot, 1)
        flag = "✓" if frac < 0.02 else "✗"
        print(f"  {flag} {name}: 准入域内缺失 {bad:,}/{tot:,} ({frac:.3%})")
        if frac > 0.05:
            print(f"    [FAIL] {name} 在训练准入域内缺失超 5%")
            return 1

    OUT.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(
        OUT,
        y_rank10=y_rank10, y_rank20=y_rank20,
        y_ex10=y_ex10, y_ex20=y_ex20, y_neu=y_neu,
        dates=dates.strftime("%Y%m%d").to_numpy(), symbols=symbols,
    )
    print(f"\n[OK] {OUT} ({OUT.stat().st_size / 1048576:.0f} MB)")
    print("     r8/r9 StyleNet 用 y_rank10(训练) + y_rank20(R²) + y_ex20(早停) + y_ex10(IC)")
    print("     r7 ASTGNN 用 y_neu(训练) + y_ex10(早停 RankIC)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
