#!/usr/bin/env python3
"""alpha96 头均值因子 + N 日均值 (用户 2026-09-07 指定)。

① raw 因子 = 每股每日对 96 个 alpha 头 (r3 daily 48 + r3 weekly 48) 取均值, 再做日间标准化
② N 日均值, N ∈ [1,20,40,60,80,100,120]

日间标准化三变体 (N=1 时截面排序等价, N>1 才分化):
  A 除当天均值 (用户原口径)  s = mu / mean_j(mu)      —— 11 天分母为负会整日反转, 分母小的天被放大
  B 截面 zscore (稳健版)     s = (mu − mean_j) / std_j —— 同时消除当天水平与离散度, 无除零风险
  C 不做日间标准化 (对照)     s = mu

指标: IC 均值 / IC 胜率 / 10 组与 20 组多头的**绝对**年化+回撤 与**相对**年化+回撤。
月末调仓, T0 信号 / T+1 收盘建仓, 组内等权, 单边千 1.5 (P13), S&P500 PIT 域, 基准 ^SP500TR。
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
NS = tuple(int(x) for x in __import__('os').environ.get('A96_NS', '1,20,40,60,80,100,120').split(','))


def mdd(nav): return float((nav / nav.cummax() - 1).min() * 100)
def ann(nav):
    yrs = (nav.index[-1] - nav.index[0]).days / 365.25
    return float((nav.iloc[-1] ** (1 / yrs) - 1) * 100)


def main() -> int:
    ev = SP500Evaluator(ROOT / "r3_weekly")
    mw = json.loads((ROOT / "r3_weekly/meta.json").read_text())
    md = json.loads((ROOT / "r3_daily/meta.json").read_text())
    aw = np.array(["_a" in n for n in mw["names"]]); ad = np.array(["_a" in n for n in md["names"]])
    X = np.concatenate([np.load(ROOT / "r3_daily/expo.npy")[:, :, ad],
                        np.load(ROOT / "r3_weekly/expo.npy")[:, :, aw]], axis=2)
    print(f"[a96mean] alpha96 {X.shape} (daily 48 + weekly 48)")

    mu = np.where(ev.elig, np.nanmean(np.where(np.isfinite(X), X, np.nan), axis=2), np.nan)
    del X
    day_mean = np.nanmean(mu, axis=1)                       # 当天域内截面均值
    day_std = np.nanstd(mu, axis=1)
    neg = int((day_mean < 0).sum())
    print(f"[a96mean] 当天均值: {np.nanmin(day_mean):+.4f}~{np.nanmax(day_mean):+.4f}, 为负 {neg} 天 (变体 A 当日反转)")

    VAR = {
        "A 除当天均值(原口径)": mu / day_mean[:, None],
        "B 截面zscore(稳健)": (mu - day_mean[:, None]) / np.where(day_std > 0, day_std, np.nan)[:, None],
        "C 不标准化(对照)": mu.copy(),
    }
    for v in VAR.values(): v[~ev.elig] = np.nan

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
        a = np.asarray(ics)
        return float(np.nanmean(a)), float(np.nanmean(a > 0))

    rows, navs = [], {}
    bench = ew = None
    for vname, base in VAR.items():
        for N in NS:
            sc = base if N == 1 else pd.DataFrame(base).rolling(N, min_periods=max(1, N // 3)).mean().to_numpy()
            if N > 1: sc[~ev.elig] = np.nan
            icm, icw = ic_stats(sc)
            g10 = ev.run_groups(sc, "me", 10); g20 = ev.run_groups(sc, "me", 20)
            n10, n20, bm = g10["nav"]["G10"], g20["nav"]["G20"], g20["nav"]["BENCH"]
            if bench is None:
                bench, ew = ann(bm), ann(g10["nav"]["EW"])
            rows.append({"变体": vname, "N": N, "IC均值": icm, "IC胜率": icw,
                         "10组多头绝对年化%": ann(n10), "10组多头绝对MDD%": mdd(n10),
                         "10组多头相对年化%": ann(n10) - ann(bm), "10组多头相对MDD%": mdd(n10 / bm),
                         "20组多头绝对年化%": ann(n20), "20组多头绝对MDD%": mdd(n20),
                         "20组多头相对年化%": ann(n20) - ann(bm), "20组多头相对MDD%": mdd(n20 / bm)})
            navs[f"{vname}|N{N}|G10"] = n10; navs[f"{vname}|N{N}|G20"] = n20
            r = rows[-1]
            print(f"  {vname:<20s} N={N:<4d} IC {icm:+.4f} 胜率 {icw:.3f} | "
                  f"10组 绝对 {r['10组多头绝对年化%']:+6.2f}%/{r['10组多头绝对MDD%']:+7.2f}% "
                  f"相对 {r['10组多头相对年化%']:+6.2f}%/{r['10组多头相对MDD%']:+7.2f}% | "
                  f"20组 绝对 {r['20组多头绝对年化%']:+6.2f}% 相对 {r['20组多头相对年化%']:+6.2f}%")
    navs["^SP500TR"] = ev.bench.reindex(list(navs.values())[0].index, method="ffill").pipe(lambda s: s / s.iloc[0])
    tab = pd.DataFrame(rows); tab.to_parquet(ROOT / f"a96mean{__import__('os').environ.get('A96_TAG','')}.parquet")
    pd.DataFrame(navs).to_parquet(ROOT / "a96mean_nav.parquet")

    cols = ["变体", "N", "IC均值", "IC胜率", "10组多头绝对年化%", "10组多头绝对MDD%", "10组多头相对年化%",
            "10组多头相对MDD%", "20组多头绝对年化%", "20组多头绝对MDD%", "20组多头相对年化%", "20组多头相对MDD%"]
    print("\n" + "=" * 150)
    print(f"== alpha96 头均值 + N 日均值 (S&P500 域, 月末调仓, 千1.5) · 基准 ^SP500TR {bench:.2f}% · 域内等权 {ew:.2f}% ==")
    for v in VAR:
        print(f"\n-- {v} --")
        print(tab[tab["变体"] == v][cols[1:]].round(4).to_string(index=False))
    print("\n-- 全表按 20 组多头相对年化 前 10 --")
    print(tab.sort_values("20组多头相对年化%", ascending=False).head(10)[cols].round(4).to_string(index=False))
    print("\n-- 全表按 IC 均值 前 10 --")
    print(tab.sort_values("IC均值", ascending=False).head(10)[cols].round(4).to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
