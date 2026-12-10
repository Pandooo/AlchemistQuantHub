#!/usr/bin/env python3
"""全域均分环比 做分母 的因子试验 (用户 2026-09-07)。

【中文对照】个股均分=某股当天96个alpha头打分均值; 全域均分=当天域内所有股票均分的平均;
            环比=全域均分的 N 日差分 (今天的全域均分 − N 天前的全域均分)。

甲 用户方案   个股均分 ÷ 环比        —— 环比近半数为负 (47~51%), 那些天整日排序翻转
乙 去符号     个股均分 ÷ |环比|      —— 保留"变化慢则放大", 去掉翻转
丙 对照       个股均分
丁 状态变量   不做分母, 只按环比分档看 IC —— 回答"环比是否携带信息", 不受除法污染
参数: 环比窗 N ∈ {5,20,60}; 平滑 M ∈ {1,10,40}。指标: 标准六件套前四项。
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
import index_domain_backtest as IDB, multi_universe_backtest as MU   # noqa: E402
from gild_vs_fmp_backtest import _wide                       # noqa: E402

ROOT = HERE.parent / "rounds/r4/stage2_timing"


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
    per = np.where(ev.elig, np.nanmean(np.where(np.isfinite(X), X, np.nan), axis=2), np.nan)
    del X
    mean_all = np.nanmean(per, axis=1)

    A = ev.close; dfA = pd.DataFrame(A, index=ev.dates); R = dfA.pct_change(fill_method=None)
    fwd = np.full_like(A, np.nan)
    with np.errstate(invalid="ignore", divide="ignore"):
        fwd[:T - 21] = A[21:] / A[1:T - 20] - 1.0
    fwd[~ev.elig] = np.nan
    # 中性化版个股均分 (查是否风格)
    vol = R.rolling(60, min_periods=30).std().to_numpy()
    b = _wide(IDB.BENCH_MATRIX).reindex(ev.dates, method="ffill"); ms = b["^GSPC"].pct_change()
    cov = R.rolling(252, min_periods=120).cov(ms).to_numpy()
    mv = ms.rolling(252, min_periods=120).var().to_numpy()[:, None]
    beta = np.divide(cov, mv, out=np.full_like(cov, np.nan), where=np.isfinite(mv) & (mv > 0))
    mc = pd.read_parquet(MU.SC / "panel_marketcap.parquet").reindex(index=ev.dates, columns=ev.symbols).to_numpy()
    size = np.log(np.where(mc > 0, mc, np.nan)); mom = dfA.pct_change(126, fill_method=None).to_numpy()
    STY = [vol, beta, size, mom]
    for v in STY: v[~ev.elig] = np.nan
    neu = np.full_like(per, np.nan)
    for t in range(T):
        m = ev.elig[t] & np.isfinite(per[t])
        for v in STY: m &= np.isfinite(v[t])
        if m.sum() < 100: continue
        Z = np.column_stack([np.ones(m.sum())] + [v[t][m] for v in STY])
        Z[:, 1:] = (Z[:, 1:] - Z[:, 1:].mean(0)) / np.where(Z[:, 1:].std(0) > 0, Z[:, 1:].std(0), 1)
        c, *_ = np.linalg.lstsq(Z, per[t][m], rcond=None)
        neu[t, m] = per[t][m] - Z @ c

    def ic_series(sig):
        out = np.full(T, np.nan)
        for t in range(T):
            m = ev.elig[t] & np.isfinite(sig[t]) & np.isfinite(fwd[t])
            if m.sum() < 60: continue
            out[t] = np.corrcoef(rankdata(sig[t][m]), rankdata(fwd[t][m]))[0, 1]
        return out
    IC, ICN = ic_series(per), ic_series(neu)

    def ic_stats(sc):
        v = []
        for t in range(T):
            m = ev.elig[t] & np.isfinite(sc[t]) & np.isfinite(fwd[t])
            if m.sum() < 60: continue
            v.append(np.corrcoef(rankdata(sc[t][m]), rankdata(fwd[t][m]))[0, 1])
        a = np.asarray(v); return float(np.nanmean(a)), float(np.nanmean(a > 0))

    rows = []
    print(f"{'构造':<22s}{'环比N':>6s}{'平滑M':>6s}{'IC均值':>9s}{'IC胜率':>8s}"
          f"{'10组绝对%':>10s}{'20组绝对%':>10s}{'20组MDD%':>10s}{'20组相对%':>10s}")
    for N in (5, 20, 60):
        d = np.full(T, np.nan); d[N:] = mean_all[N:] - mean_all[:-N]
        RAW = {"甲 ÷环比 (用户方案)": per / d[:, None],
               "乙 ÷|环比|": per / np.abs(d)[:, None],
               "丙 对照 (不除)": per.copy()}
        for v in RAW.values(): v[~ev.elig] = np.nan
        for name, base in RAW.items():
            if name.startswith("丙") and N != 5: continue      # 对照与 N 无关, 只跑一次
            for M in (1, 10, 40):
                sc = base if M == 1 else pd.DataFrame(base).rolling(M, min_periods=max(1, M // 3)).mean().to_numpy()
                sc = np.where(ev.elig, sc, np.nan)
                icm, icw = ic_stats(sc)
                g10 = ev.run_groups(sc, "me", 10); g20 = ev.run_groups(sc, "me", 20)
                n10, n20, bm = g10["nav"]["G10"], g20["nav"]["G20"], g20["nav"]["BENCH"]
                r = {"构造": name, "环比N": N if not name.startswith("丙") else 0, "平滑M": M,
                     "IC均值": icm, "IC胜率": icw, "10组多头绝对年化%": ann(n10),
                     "20组多头绝对年化%": ann(n20), "20组多头绝对MDD%": mdd(n20),
                     "20组多头相对年化%": ann(n20) - ann(bm)}
                rows.append(r)
                print(f"{name:<22s}{r['环比N']:>6d}{M:>6d}{icm:>+9.4f}{icw:>8.3f}"
                      f"{r['10组多头绝对年化%']:>+10.2f}{r['20组多头绝对年化%']:>+10.2f}"
                      f"{r['20组多头绝对MDD%']:>+10.2f}{r['20组多头相对年化%']:>+10.2f}")
    pd.DataFrame(rows).to_parquet(ROOT / "momratio.parquet")

    print("\n== 丁: 把环比当**状态变量**, 按分档看 IC20 (不做除法, 无翻转污染) ==")
    def expq(v, q): return pd.Series(v, index=ev.dates).expanding(252).quantile(q).to_numpy()
    for N in (5, 20, 60):
        d = np.full(T, np.nan); d[N:] = mean_all[N:] - mean_all[:-N]
        print(f"\n  -- 环比窗 N={N} --")
        # 按环比水平 (升/降)
        for lbl, m in (("环比最低20% (全域看法快速转空)", np.isfinite(d) & (d <= expq(d, 0.2))),
                       ("环比最高20% (快速转多)", np.isfinite(d) & (d >= expq(d, 0.8))),
                       ("环比中间60%", np.isfinite(d) & (d > expq(d, 0.2)) & (d < expq(d, 0.8)))):
            print(f"    {lbl:<28s} n={m.sum():>4d}  IC20 {np.nanmean(IC[m]):+.4f}  中性化 {np.nanmean(ICN[m]):+.4f}")
        # 按 |环比| (变化快慢)
        a = np.abs(d)
        for lbl, m in (("|环比|最低20% (看法变化最慢)", np.isfinite(a) & (a <= expq(a, 0.2))),
                       ("|环比|最高20% (变化最快)", np.isfinite(a) & (a >= expq(a, 0.8)))):
            print(f"    {lbl:<28s} n={m.sum():>4d}  IC20 {np.nanmean(IC[m]):+.4f}  中性化 {np.nanmean(ICN[m]):+.4f}")
    print(f"\n  全样本对照: IC20 {np.nanmean(IC):+.4f} · 中性化 {np.nanmean(ICN):+.4f}")
    print(f"  基准 ^SP500TR 年化 {ann(ev.bench / ev.bench.iloc[0]):.2f}%")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
