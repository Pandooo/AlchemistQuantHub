#!/usr/bin/env python3
"""分母口径试验 (用户 2026-09-07): 如何既保留"分母小的日子被放大"的有效性, 又去掉分母为负导致的整日反转。

变体:
  A  除法 (现行)        mu / den                 —— 有放大效应; den<0 的 11 天整日反转
  B  差值 → 平滑 → 截面zscore (用户方案)         —— 无反转; 但减的是当日标量, **截面排序等价于 C**
  B2 差值 → 平滑 (不做 zscore)                   —— 用来验证 zscore 对 RankIC/分组确实无影响
  C  不做日间处理 (对照)  mu
  D  除以 |den|         mu / |den|               —— 保留放大, 去掉符号反转
  E  除以截断分母        mu / max(den, ε)         —— 保留放大, 负分母与极小分母都被夹住
N ∈ 20~200 步长 10, S&P500 域, 标准四指标。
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
NS = tuple(range(20, 201, 10))


def mdd(n): return float((n / n.cummax() - 1).min() * 100)
def ann(n):
    y = (n.index[-1] - n.index[0]).days / 365.25
    return float((n.iloc[-1] ** (1 / y) - 1) * 100)


def main() -> int:
    ev = SP500Evaluator(ROOT / "r3_weekly")
    mw = json.loads((ROOT / "r3_weekly/meta.json").read_text())
    md = json.loads((ROOT / "r3_daily/meta.json").read_text())
    aw = np.array(["_a" in n for n in mw["names"]]); ad = np.array(["_a" in n for n in md["names"]])
    X = np.concatenate([np.load(ROOT / "r3_daily/expo.npy")[:, :, ad],
                        np.load(ROOT / "r3_weekly/expo.npy")[:, :, aw]], axis=2)
    mu = np.where(ev.elig, np.nanmean(np.where(np.isfinite(X), X, np.nan), axis=2), np.nan)
    del X
    den = np.nanmean(mu, axis=1)
    eps = float(np.nanpercentile(np.abs(den), 10))
    print(f"[den] 分母 均值 {np.nanmean(den):+.4f} 范围 {np.nanmin(den):+.4f}~{np.nanmax(den):+.4f} · "
          f"为负 {int((den<0).sum())} 天 · 截断 ε = |den| 的 10% 分位 = {eps:.4f}")

    RAW = {"A 除法 (现行)": mu / den[:, None],
           "B 差值 (用户方案)": mu - den[:, None],
           "C 不处理 (对照)": mu.copy(),
           "D 除以 |分母|": mu / np.abs(den)[:, None],
           "E 除以截断分母": mu / np.maximum(den, eps)[:, None]}
    for v in RAW.values(): v[~ev.elig] = np.nan

    A = ev.close; T = ev.T
    fwd = np.full_like(A, np.nan)
    with np.errstate(invalid="ignore", divide="ignore"):
        fwd[:T - 21] = A[21:] / A[1:T - 20] - 1.0
    fwd[~ev.elig] = np.nan

    def ic_stats(sc):
        v = []
        for t in range(T):
            m = ev.elig[t] & np.isfinite(sc[t]) & np.isfinite(fwd[t])
            if m.sum() < 60: continue
            v.append(np.corrcoef(rankdata(sc[t][m]), rankdata(fwd[t][m]))[0, 1])
        a = np.asarray(v); return float(np.nanmean(a)), float(np.nanmean(a > 0))

    def cs_z(sc):
        m = np.nanmean(np.where(ev.elig, sc, np.nan), axis=1)[:, None]
        s = np.nanstd(np.where(ev.elig, sc, np.nan), axis=1)[:, None]
        return np.where(ev.elig, (sc - m) / np.where(s > 0, s, np.nan), np.nan)

    rows = []
    for name, base in RAW.items():
        for N in NS:
            sm = pd.DataFrame(base).rolling(N, min_periods=max(1, N // 3)).mean().to_numpy()
            sm[~ev.elig] = np.nan
            variants = {name: sm}
            if name.startswith("B"):
                variants = {"B 差值+平滑+截面zscore": cs_z(sm), "B2 差值+平滑 (无zscore)": sm}
            for vn, sc in variants.items():
                icm, icw = ic_stats(sc)
                g10 = ev.run_groups(sc, "me", 10); g20 = ev.run_groups(sc, "me", 20)
                n10, n20, bm = g10["nav"]["G10"], g20["nav"]["G20"], g20["nav"]["BENCH"]
                rows.append({"变体": vn, "N": N, "IC均值": icm, "IC胜率": icw,
                             "10组多头绝对年化%": ann(n10), "10组多头绝对MDD%": mdd(n10),
                             "10组多头相对年化%": ann(n10) - ann(bm), "10组多头相对MDD%": mdd(n10 / bm),
                             "20组多头绝对年化%": ann(n20), "20组多头绝对MDD%": mdd(n20),
                             "20组多头相对年化%": ann(n20) - ann(bm), "20组多头相对MDD%": mdd(n20 / bm)})
        print(f"  {name:<20s} 完成 (最好 20组相对 "
              f"{max(r['20组多头相对年化%'] for r in rows if r['变体'].startswith(name[:2])):+.2f}%)")

    tab = pd.DataFrame(rows); tab.to_parquet(ROOT / "denominator.parquet")
    cols = ["N", "IC均值", "IC胜率", "10组多头绝对年化%", "10组多头绝对MDD%", "10组多头相对年化%",
            "20组多头绝对年化%", "20组多头绝对MDD%", "20组多头相对年化%", "20组多头相对MDD%"]
    print("\n" + "=" * 130)
    for vn in tab["变体"].unique():
        sub = tab[tab["变体"] == vn]
        b = sub.loc[sub["20组多头相对年化%"].idxmax()]
        print(f"\n== {vn} · 最优 N={int(b['N'])} ==")
        print(sub[cols].round(4).to_string(index=False))
    print("\n== 等价性检验: B / B2 / C 三者是否逐格相同 (截面排序等价 ⇒ RankIC 与分组必然相同) ==")
    for a_, b_ in (("B 差值+平滑+截面zscore", "B2 差值+平滑 (无zscore)"), ("B2 差值+平滑 (无zscore)", "C 不处理 (对照)")):
        x = tab[tab["变体"] == a_].set_index("N")[cols[1:]]
        y = tab[tab["变体"] == b_].set_index("N")[cols[1:]]
        d = (x - y).abs().max().max()
        print(f"  {a_:<26s} vs {b_:<26s} 最大逐格差 {d:.2e} → {'完全等价 ✓' if d < 1e-8 else '★有差异'}")
    print("\n== 各变体最优点对比 ==")
    best = tab.loc[tab.groupby("变体")["20组多头相对年化%"].idxmax()]
    print(best[["变体"] + cols].round(4).to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
