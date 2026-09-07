#!/usr/bin/env python3
"""截面离散度择时因子 (用户 2026-09-07 提出)。

【中文对照表】
  个股均分  = 某只股票当天 96 个 alpha 头打分的平均值
  全域均分  = 当天 S&P500 域内所有股票"个股均分"的平均值
  离散度    = 当天域内"个股均分"的截面标准差 —— 即模型对不同股票看法的分散程度

【前情】诊断显示: **离散度处于历史低位** (模型看法趋同) 的日子, alpha 剥净风格后 IC 是平时的 4.6 倍
(fwd60 中性化 IC +0.0508 vs +0.0110), 且持续 40-60 天。用户提出的是**离散度走扩**方向, 与此相反, 两个方向都测。

【构造】乘以/除以当日标量**不改变当日截面排序**, 只改变各天在 N 日平均里的权重:
  甲 用户方案   离散度 × 个股均分   → 给**高离散日**加权
  乙 反向       个股均分 ÷ 离散度   → 给**低离散日**加权 (诊断支持的方向)
  丙 对照       个股均分           → 各天等权
  丁 条件持仓   只在离散度低位持仓, 其余时间持基准
N ∈ [5,10,20,40] (用户指定) + 补 [60,80,120] 看边界。
指标: 标准六件套前四项 (IC 均值/胜率, 10 组与 20 组多头绝对+相对年化与回撤)。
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
import index_domain_backtest as IDB                          # noqa: E402
from gild_vs_fmp_backtest import _wide                       # noqa: E402

ROOT = HERE.parent / "rounds/r4/stage2_timing"
NS = (5, 10, 20, 40, 60, 80, 120)


def mdd(n): return float((n / n.cummax() - 1).min() * 100)
def ann(n):
    y = (n.index[-1] - n.index[0]).days / 365.25
    return float((n.iloc[-1] ** (1 / y) - 1) * 100)


def main() -> int:
    ev = SP500Evaluator(ROOT / "r3_weekly"); T = ev.T
    mw = json.loads((ROOT / "r3_weekly/meta.json").read_text())
    md = json.loads((ROOT / "r3_daily/meta.json").read_text())
    aw = np.array(["_a" in n for n in mw["names"]]); ad = np.array(["_a" in n for n in md["names"]])
    X = np.concatenate([np.load(ROOT / "r3_daily/expo.npy")[:, :, ad],
                        np.load(ROOT / "r3_weekly/expo.npy")[:, :, aw]], axis=2)
    per_stock = np.where(ev.elig, np.nanmean(np.where(np.isfinite(X), X, np.nan), axis=2), np.nan)
    del X
    disp = np.array([np.nanstd(per_stock[t][ev.elig[t]]) if ev.elig[t].sum() > 50 else np.nan
                     for t in range(T)])

    # ── 离散度是不是波动率的代理? ──
    b = _wide(IDB.BENCH_MATRIX).reindex(ev.dates, method="ffill")
    gspc = b["^GSPC"]; ms = gspc.pct_change()
    mvol = (ms.rolling(21).std() * np.sqrt(252)).to_numpy()
    vix = b["^VIX"].to_numpy()
    dd = (gspc / gspc.rolling(250, min_periods=60).max() - 1).to_numpy()
    print("== 离散度的性质 ==")
    print(f"  分布: 均值 {np.nanmean(disp):.4f} 中位 {np.nanmedian(disp):.4f} "
          f"范围 {np.nanmin(disp):.4f}~{np.nanmax(disp):.4f} · 恒为正 {bool(np.nanmin(disp) > 0)} "
          f"(不会跨零, 无 [[cross-zero-denominator-trap]] 风险)")
    s = pd.Series(disp, index=ev.dates)
    for nm, v in (("市场21日波动", mvol), ("VIX", vix), ("距250日高点回撤", dd)):
        c = s.corr(pd.Series(v, index=ev.dates))
        cs = s.corr(pd.Series(v, index=ev.dates), method="spearman")
        print(f"  与{nm:<14s} Pearson {c:+.3f} · Spearman {cs:+.3f}")

    A = ev.close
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

    # 低离散度状态 (扩张窗分位, 严格 OOS)
    q20 = pd.Series(disp, index=ev.dates).expanding(252).quantile(0.20).to_numpy()
    low = np.isfinite(q20) & (disp <= q20)
    print(f"\n  低离散度日 (扩张窗最低20%): {low.sum()} 天")

    RAW = {"甲 离散度×均分 (用户方案)": disp[:, None] * per_stock,
           "乙 均分÷离散度 (诊断方向)": per_stock / disp[:, None],
           "丙 均分 (对照)": per_stock.copy()}
    for v in RAW.values(): v[~ev.elig] = np.nan

    rows = []
    print(f"\n{'构造':<24s}{'N':>5s}{'IC均值':>9s}{'IC胜率':>8s}{'10组绝对%':>10s}{'10组MDD%':>10s}"
          f"{'20组绝对%':>10s}{'20组MDD%':>10s}{'20组相对%':>10s}{'20组相对MDD%':>13s}")
    for name, base in RAW.items():
        for N in NS:
            sc = pd.DataFrame(base).rolling(N, min_periods=max(1, N // 3)).mean().to_numpy()
            sc[~ev.elig] = np.nan
            icm, icw = ic_stats(sc)
            g10 = ev.run_groups(sc, "me", 10); g20 = ev.run_groups(sc, "me", 20)
            n10, n20, bm = g10["nav"]["G10"], g20["nav"]["G20"], g20["nav"]["BENCH"]
            r = {"构造": name, "N": N, "IC均值": icm, "IC胜率": icw,
                 "10组多头绝对年化%": ann(n10), "10组多头绝对MDD%": mdd(n10),
                 "20组多头绝对年化%": ann(n20), "20组多头绝对MDD%": mdd(n20),
                 "20组多头相对年化%": ann(n20) - ann(bm), "20组多头相对MDD%": mdd(n20 / bm)}
            rows.append(r)
            print(f"{name if N == NS[0] else '':<24s}{N:>5d}{icm:>+9.4f}{icw:>8.3f}"
                  f"{r['10组多头绝对年化%']:>+10.2f}{r['10组多头绝对MDD%']:>+10.2f}"
                  f"{r['20组多头绝对年化%']:>+10.2f}{r['20组多头绝对MDD%']:>+10.2f}"
                  f"{r['20组多头相对年化%']:>+10.2f}{r['20组多头相对MDD%']:>+13.2f}")
        print()
    # 丁 条件持仓
    print("丁 条件持仓 (只在低离散度日持股, 其余持基准) —— 用仓位实现:")
    for N in (10, 20, 40):
        sc = pd.DataFrame(RAW["丙 均分 (对照)"]).rolling(N, min_periods=max(1, N // 3)).mean().to_numpy()
        sc[~ev.elig] = np.nan
        n20 = ev.run_phase(sc, "me", 25, exposure=np.where(low, 1.0, 0.0))["nav"]
        bm = ev.bench.reindex(n20.index, method="ffill"); bm = bm / bm.iloc[0]
        print(f"  N={N:<4d} 20组多头(Top25) 绝对 {ann(n20):+7.2f}% / MDD {mdd(n20):+7.2f}% / "
              f"相对 {ann(n20)-ann(bm):+7.2f}%  (低离散日才持股, 其余空仓)")
    tab = pd.DataFrame(rows); tab.to_parquet(ROOT / "dispersion.parquet")
    print("\n== 各构造最优点 (按 20 组多头相对年化) ==")
    print(tab.loc[tab.groupby("构造")["20组多头相对年化%"].idxmax()].round(4).to_string(index=False))
    print(f"\n基准 ^SP500TR 年化 {ann(ev.bench / ev.bench.iloc[0]):.2f}%")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
