#!/usr/bin/env python3
"""192 弱因子 N 日环比 → mean → M 日均值 (用户 2026-09-07 指定口径)。

弱因子集 = r3 daily 96 头 + r3 weekly 96 头 = **192 个** (各含 48 alpha + 48 risk, 全部纳入)。
构造:  ① 每头 N 日环比  d_h(t,i) = expo_h(t,i) − expo_h(t−N,i)
       ② 逐日截面对 192 头取均值 (严格按"先环比再 mean")
       ③ 再取 M 日均值 (M=0 表示不平滑)
参数:  N ∈ [20,60,90,120]   M ∈ [0,5,10]

指标 (只报这四项):
  因子 IC 均值 / IC 胜率        —— 日度 RankIC vs fwd20, S&P500 域内
  10 组多头 年化收益 / 最大回撤   —— 分 10 组取最高分组 (G10) 绝对口径
  20 组多头 相对年化 / 相对最大回撤 —— 分 20 组取最高分组 (G20), 相对 ^SP500TR
调仓月末 T0 出信号 / T+1 收盘建仓, 组内等权, 单边千 1.5 (P13)。
"""
from __future__ import annotations
import sys, json, warnings
from pathlib import Path
warnings.filterwarnings("ignore")
import numpy as np, pandas as pd
from scipy.stats import rankdata

HERE = Path("factor/panyue/us_abcm_research/exploration").resolve()
sys.path.insert(0, str(HERE))
from stage2_timing_eval import SP500Evaluator                # noqa: E402

ROOT = HERE.parent / "rounds/r4/stage2_timing"
NS = (20, 60, 90, 120)
MS = (0, 5, 10)


def mean_diff(X: np.ndarray, N: int) -> np.ndarray:
    """先逐头 N 日环比, 再对头取均值 (逐头累加, 不生成 192 层 diff 张量)。"""
    T, P, H = X.shape
    S = np.zeros((T, P), dtype="float64"); C = np.zeros((T, P), dtype="float64")
    for h in range(H):
        col = X[:, :, h]
        d = np.full((T, P), np.nan, dtype="float32")
        d[N:] = col[N:] - col[:-N]
        ok = np.isfinite(d)
        S += np.where(ok, d, 0.0); C += ok
    return np.where(C > 0, S / np.where(C > 0, C, 1), np.nan)


def mdd(nav: pd.Series) -> float:
    return float((nav / nav.cummax() - 1).min() * 100)


def ann(nav: pd.Series) -> float:
    yrs = (nav.index[-1] - nav.index[0]).days / 365.25
    return float((nav.iloc[-1] ** (1 / yrs) - 1) * 100)


def main() -> int:
    ev = SP500Evaluator(ROOT / "r3_weekly")
    Xw = np.load(ROOT / "r3_weekly/expo.npy")
    Xd = np.load(ROOT / "r3_daily/expo.npy")
    X = np.concatenate([Xd, Xw], axis=2)                  # (T, P, 192): daily 96 + weekly 96
    del Xd, Xw
    print(f"[192] 弱因子张量 {X.shape} (daily 96 + weekly 96) · "
          f"{ev.dates[0].date()}→{ev.dates[-1].date()} · S&P 域日均 {ev.elig.sum(1).mean():.0f} 只")

    # fwd20 (serving 轴连续交易日): adj[t+21]/adj[t+1] − 1
    A = ev.close; T = ev.T
    fwd = np.full_like(A, np.nan)
    with np.errstate(invalid="ignore", divide="ignore"):
        fwd[:T - 21] = A[21:] / A[1:T - 20] - 1.0
    fwd[~ev.elig] = np.nan

    def ic_stats(sc):
        ics = []
        for t in range(T):
            m = ev.elig[t] & np.isfinite(sc[t]) & np.isfinite(fwd[t])
            if m.sum() < 60: continue
            ics.append(np.corrcoef(rankdata(sc[t][m]), rankdata(fwd[t][m]))[0, 1])
        ics = np.asarray(ics)
        return float(np.nanmean(ics)), float(np.nanmean(ics > 0)), len(ics)

    rows = []
    bench_ann = None
    for N in NS:
        base = mean_diff(X, N)
        base[~ev.elig] = np.nan
        for M in MS:
            sc = base if M == 0 else pd.DataFrame(base).rolling(M, min_periods=1).mean().to_numpy()
            if M > 0: sc[~ev.elig] = np.nan
            icm, icw, nd = ic_stats(sc)
            g10 = ev.run_groups(sc, "me", 10)
            g20 = ev.run_groups(sc, "me", 20)
            nav10 = g10["nav"]["G10"]                       # 10 组的多头组
            nav20 = g20["nav"]["G20"]                       # 20 组的多头组
            bm = g20["nav"]["BENCH"]
            rel20 = nav20 / bm
            if bench_ann is None:
                bench_ann = ann(bm); ew_ann = ann(g10["nav"]["EW"])
            rows.append({"N": N, "M": M, "IC均值": icm, "IC胜率": icw,
                         "10组多头年化%": ann(nav10), "10组多头MDD%": mdd(nav10),
                         "20组多头相对年化%": ann(nav20) - ann(bm), "20组多头相对MDD%": mdd(rel20),
                         "_10组只数": g10["组均只数"], "_20组只数": g20["组均只数"], "_IC天数": nd})
            r = rows[-1]
            print(f"  N={N:<4d} M={M:<3d} IC {icm:+.4f}  胜率 {icw:.3f}  "
                  f"10组多头 {r['10组多头年化%']:+7.2f}% / MDD {r['10组多头MDD%']:+7.2f}%  "
                  f"20组多头相对 {r['20组多头相对年化%']:+7.2f}% / 相对MDD {r['20组多头相对MDD%']:+7.2f}%")

    tab = pd.DataFrame(rows)
    tab.to_parquet(ROOT / "diff192.parquet")
    cols = ["N", "M", "IC均值", "IC胜率", "10组多头年化%", "10组多头MDD%", "20组多头相对年化%", "20组多头相对MDD%"]
    print("\n" + "=" * 108)
    print("== 192 弱因子 · N 日环比 → mean → M 日均值 (S&P500 域, 月末调仓, 千1.5) ==")
    print(tab[cols].round(4).to_string(index=False))
    print(f"\n基准 ^SP500TR 年化 {bench_ann:.2f}% · 域内等权年化 {ew_ann:.2f}% · "
          f"10 组每组约 {tab['_10组只数'].iloc[0]:.0f} 只 · 20 组每组约 {tab['_20组只数'].iloc[0]:.0f} 只 · "
          f"IC 有效天数 {tab['_IC天数'].iloc[0]}")
    print("\n-- 按 IC 均值排序 --")
    print(tab.sort_values("IC均值", ascending=False)[cols].round(4).to_string(index=False))
    print("\n-- 按 20 组多头相对年化排序 --")
    print(tab.sort_values("20组多头相对年化%", ascending=False)[cols].round(4).to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
