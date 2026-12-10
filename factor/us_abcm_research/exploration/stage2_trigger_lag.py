#!/usr/bin/env python3
"""触发变量 × 建仓延迟 的二维表 + 波动率控制检验。

【中文对照】个股均分=某股当天96个alpha头打分均值; 全域均分=当天域内所有股票均分的平均;
            截面离散度=当天域内"个股均分"的标准差(模型对不同股票看法的分散程度)。

Q1 两个触发变量 (全域均分低 / 截面离散度低) × 建仓延迟 (0~40日) 的 IC 二维表, 含风格中性化后的 IC。
Q2 截面离散度与市场波动率相关 +0.41~+0.51 → **控制波动率后**, 低离散度是否还有边际贡献?
   做法: 在"低波动日"内部再按离散度分档比较 (双重分组), 以及把两者放进同一回归看偏效应。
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
LAGS = (0, 5, 10, 20, 30, 40)


def main() -> int:
    ev = SP500Evaluator(ROOT / "r3_weekly"); T = ev.T
    mw = json.loads((ROOT / "r3_weekly/meta.json").read_text())
    md = json.loads((ROOT / "r3_daily/meta.json").read_text())
    aw = np.array(["_a" in n for n in mw["names"]]); ad = np.array(["_a" in n for n in md["names"]])
    X = np.concatenate([np.load(ROOT / "r3_daily/expo.npy")[:, :, ad],
                        np.load(ROOT / "r3_weekly/expo.npy")[:, :, aw]], axis=2)
    per_stock = np.where(ev.elig, np.nanmean(np.where(np.isfinite(X), X, np.nan), axis=2), np.nan)
    del X
    mean_all = np.nanmean(per_stock, axis=1)                      # 全域均分
    disp = np.array([np.nanstd(per_stock[t][ev.elig[t]]) if ev.elig[t].sum() > 50 else np.nan
                     for t in range(T)])                          # 截面离散度

    A = ev.close; dfA = pd.DataFrame(A, index=ev.dates); R = dfA.pct_change(fill_method=None)
    fwd = np.full_like(A, np.nan)
    with np.errstate(invalid="ignore", divide="ignore"):
        fwd[:T - 21] = A[21:] / A[1:T - 20] - 1.0
    fwd[~ev.elig] = np.nan

    # 风格中性化后的个股均分
    vol = R.rolling(60, min_periods=30).std().to_numpy()
    b = _wide(IDB.BENCH_MATRIX).reindex(ev.dates, method="ffill"); gspc = b["^GSPC"]; ms = gspc.pct_change()
    cov = R.rolling(252, min_periods=120).cov(ms).to_numpy()
    mv = ms.rolling(252, min_periods=120).var().to_numpy()[:, None]
    beta = np.divide(cov, mv, out=np.full_like(cov, np.nan), where=np.isfinite(mv) & (mv > 0))
    mc = pd.read_parquet(MU.SC / "panel_marketcap.parquet").reindex(index=ev.dates, columns=ev.symbols).to_numpy()
    size = np.log(np.where(mc > 0, mc, np.nan)); mom = dfA.pct_change(126, fill_method=None).to_numpy()
    STY = [vol, beta, size, mom]
    for v in STY: v[~ev.elig] = np.nan
    neu = np.full_like(per_stock, np.nan)
    for t in range(T):
        m = ev.elig[t] & np.isfinite(per_stock[t])
        for v in STY: m &= np.isfinite(v[t])
        if m.sum() < 100: continue
        Z = np.column_stack([np.ones(m.sum())] + [v[t][m] for v in STY])
        Z[:, 1:] = (Z[:, 1:] - Z[:, 1:].mean(0)) / np.where(Z[:, 1:].std(0) > 0, Z[:, 1:].std(0), 1)
        c, *_ = np.linalg.lstsq(Z, per_stock[t][m], rcond=None)
        neu[t, m] = per_stock[t][m] - Z @ c

    def ic_series(sig):
        out = np.full(T, np.nan)
        for t in range(T):
            m = ev.elig[t] & np.isfinite(sig[t]) & np.isfinite(fwd[t])
            if m.sum() < 60: continue
            out[t] = np.corrcoef(rankdata(sig[t][m]), rankdata(fwd[t][m]))[0, 1]
        return out
    IC, ICN = ic_series(per_stock), ic_series(neu)
    print(f"全样本 IC20 {np.nanmean(IC):+.4f} · 中性化后 {np.nanmean(ICN):+.4f}")

    def expq(v, q): return pd.Series(v, index=ev.dates).expanding(252).quantile(q).to_numpy()

    print("\n== Q1: 触发变量 × 建仓延迟 —— IC20 (括号内为风格中性化后) ==")
    for tname, tv, q in (("全域均分 最低10%", mean_all, 0.10),
                         ("截面离散度 最低10%", disp, 0.10),
                         ("截面离散度 最低20%", disp, 0.20)):
        trig = np.isfinite(tv) & (tv <= expq(tv, q))
        e = np.flatnonzero(trig)
        cells = []
        for lag in LAGS:
            i = np.unique(np.clip(e + lag, 0, T - 1))
            cells.append(f"{np.nanmean(IC[i]):+.4f} ({np.nanmean(ICN[i]):+.4f})")
        print(f"  {tname:<20s} 事件 {len(e):>4d} 日 | " + " | ".join(f"+{l}日 {c}" for l, c in zip(LAGS, cells)))

    print("\n== Q2: 控制市场波动率后, 低离散度是否仍有边际贡献 ==")
    mvol = (ms.rolling(21).std() * np.sqrt(252)).to_numpy()
    lowvol = np.isfinite(mvol) & (mvol <= expq(mvol, 0.33))
    hivol = np.isfinite(mvol) & (mvol > expq(mvol, 0.67))
    lowd = np.isfinite(disp) & (disp <= expq(disp, 0.33))
    hid = np.isfinite(disp) & (disp > expq(disp, 0.67))
    print(f"{'':<10s}{'低离散度':>24s}{'高离散度':>24s}")
    for vn, vm in (("低波动", lowvol), ("高波动", hivol)):
        row = []
        for dn, dm in (("低离散", lowd), ("高离散", hid)):
            m = vm & dm
            row.append(f"{np.nanmean(IC[m]):+.4f}/{np.nanmean(ICN[m]):+.4f} (n={m.sum()})")
        print(f"  {vn:<10s}" + "".join(f"{c:>26s}" for c in row))
    print("  (每格: 原始IC20 / 中性化IC20)")

    # 偏效应回归: IC ~ 离散度分位 + 波动率分位
    ok = np.isfinite(IC) & np.isfinite(ICN) & np.isfinite(disp) & np.isfinite(mvol)
    dr = pd.Series(disp[ok]).rank(pct=True).to_numpy()
    vr = pd.Series(mvol[ok]).rank(pct=True).to_numpy()
    for tag, y in (("原始IC20", IC[ok]), ("中性化IC20", ICN[ok])):
        Z = np.column_stack([np.ones(ok.sum()), dr, vr])
        bta, *_ = np.linalg.lstsq(Z, y, rcond=None)
        res = y - Z @ bta
        se = np.sqrt((res @ res) / (len(y) - 3) * np.diag(np.linalg.inv(Z.T @ Z)))
        print(f"\n  {tag} ~ 离散度分位 + 波动率分位 (n={ok.sum()}):")
        print(f"    离散度系数 {bta[1]:+.4f} (t {bta[1]/se[1]:+.2f}) · 波动率系数 {bta[2]:+.4f} (t {bta[2]/se[2]:+.2f})")
        print(f"    → 离散度分位越高 IC 越{'低' if bta[1]<0 else '高'}; "
              f"{'控制波动率后离散度仍显著' if abs(bta[1]/se[1])>2 else '控制波动率后离散度不显著'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
