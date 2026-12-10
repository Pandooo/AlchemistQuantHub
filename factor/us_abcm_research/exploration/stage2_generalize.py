#!/usr/bin/env python3
"""abcm 一致性 N 日均值因子 · 跨域泛化试验 (用户 2026-09-07)。

问题: 这个因子能不能作为**全美股域因子**存一份, 消费时直接取子域 (如 NDX100) 排序?
关键: 构造里唯一依赖域的是分母「当天 alpha 截面均值」。分母是当天标量, 不改变当日排序,
但 N 日平均后各天权重取决于分母 → **全域分母 + 子域排序** 与 **子域分母 + 子域排序** 不等价。
两种都测:
  full   分母取全池截面均值 (可当全域因子存盘, 子域直接取用)
  local  分母取该子域自身截面均值 (每个域各存一份)

域: 全池 (5,044/日) · S&P500 (497/日) · NDX100 (96/日)
N: 20 → 200 步长 10 (共 19 个), 用户指定的候选参数空间
指标: 标准六件套前四项 (IC 均值 / IC 胜率 / 10 组与 20 组多头绝对+相对年化与回撤)。
基准: S&P500→^SP500TR · NDX100→^XNDX · 全池→域内等权 (无对应市值加权指数)。
"""
from __future__ import annotations
import sys, json, warnings
from pathlib import Path
warnings.filterwarnings("ignore")
import numpy as np, pandas as pd
from scipy.stats import rankdata

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import index_domain_backtest as IDB          # noqa: E402
from gild_vs_fmp_backtest import _wide       # noqa: E402

ROOT = HERE.parent / "rounds/r4/stage2_timing"
FU = ROOT / "full_universe"
NS = tuple(range(20, 201, 10))
COST, PPY = 0.0015, 252


def daily_paths(close, weights, entry, exit_, cost=COST):
    T = exit_[-1] - entry[0] + 1
    nav = np.full(T, np.nan); level = 1.0; prev = None
    for i, (ep, xp) in enumerate(zip(entry, exit_, strict=True)):
        w = weights[i]
        turn = np.abs(w - prev).sum() if prev is not None else w.sum()
        level *= (1.0 - cost * turn)
        px = close[ep:xp + 1]
        p = pd.DataFrame(px).ffill().to_numpy()
        base = p[0]; ok = np.isfinite(base) & (base > 0) & (w > 0)
        ratio = np.ones_like(px); ratio[:, ok] = p[:, ok] / base[ok]
        vals = w[None, :] * ratio
        gross = (1.0 - w.sum()) + vals.sum(axis=1)
        seg = level * gross
        a = ep - entry[0]; nav[a:a + len(seg)] = seg
        level = seg[-1]
        prev = vals[-1] / gross[-1] if gross[-1] > 0 else np.zeros_like(w)
    nav[-1] *= (1.0 - cost * (np.abs(prev).sum() if prev is not None else 0.0))
    return nav


def main() -> int:
    ax = np.load(FU / "axis.npz", allow_pickle=True)
    dates = pd.DatetimeIndex(ax["dates"].astype("datetime64[ns]"))
    symbols = ax["symbols"].astype(str)
    adj = ax["adj"].astype("float64"); elig = ax["elig"]
    masks = {"全池": elig, "S&P500": ax["mask_sp500"] & elig, "NDX100": ax["mask_ndx100"] & elig}
    mu = np.load(FU / "mu.npy")
    T = len(dates)
    print(f"[gen] {T} 日 × {len(symbols)} 标的; 域日均: " +
          " · ".join(f"{k} {v.sum(1).mean():.0f}" for k, v in masks.items()))

    fwd = np.full_like(adj, np.nan)
    with np.errstate(invalid="ignore", divide="ignore"):
        fwd[:T - 21] = adj[21:] / adj[1:T - 20] - 1.0

    bench_px = _wide(IDB.BENCH_MATRIX)
    BENCH = {"S&P500": "^SP500TR", "NDX100": "^XNDX", "全池": None}

    # 两种分母
    den_full = np.nanmean(np.where(elig, mu, np.nan), axis=1)
    DEN = {"full": {k: den_full for k in masks},
           "local": {k: np.nanmean(np.where(m, mu, np.nan), axis=1) for k, m in masks.items()}}
    for k, m in masks.items():
        d = DEN["local"][k]
        print(f"[gen] {k} 分母: 均值 {np.nanmean(d):+.4f} 范围 {np.nanmin(d):+.4f}~{np.nanmax(d):+.4f} "
              f"为负 {int((d<0).sum())} 天")

    def month_end(mask):
        ok = mask.sum(1) >= 30
        s = pd.Series(np.arange(T), index=dates)[ok]
        sig = s.groupby(s.index.to_period("M")).max().to_numpy()
        return sig[sig + 1 < T]

    def groups_top(sc, mask, ng, sig):
        ent = sig + 1; ext = np.r_[ent[1:], T - 1]
        keep = ext > ent; sig2, ent, ext = sig[keep], ent[keep], ext[keep]
        W, WE = [], []
        for sp, ep in zip(sig2, ent, strict=True):
            s = sc[sp]
            ok = np.isfinite(s) & mask[sp] & np.isfinite(adj[ep]) & (adj[ep] > 0)
            idx = np.flatnonzero(ok)
            w = np.zeros(len(symbols)); we = np.zeros(len(symbols))
            if len(idx) >= ng:
                top = np.array_split(idx[np.argsort(s[idx], kind="stable")], ng)[-1]
                w[top] = 1.0 / len(top)
            if len(idx): we[idx] = 1.0 / len(idx)
            W.append(w); WE.append(we)
        axis = dates[ent[0]:ext[-1] + 1]
        return (pd.Series(daily_paths(adj, W, ent, ext), index=axis),
                pd.Series(daily_paths(adj, WE, ent, ext), index=axis))

    def ann(n):
        y = (n.index[-1] - n.index[0]).days / 365.25
        return float((n.iloc[-1] ** (1 / y) - 1) * 100)
    def mdd(n): return float((n / n.cummax() - 1).min() * 100)

    rows = []
    for dname, mask in masks.items():
        sig = month_end(mask)
        bt = BENCH[dname]
        for mode in ("full", "local"):
            den = DEN[mode][dname]
            base = mu / den[:, None]
            base = np.where(mask, base, np.nan)
            for N in NS:
                sc = pd.DataFrame(base).rolling(N, min_periods=max(1, N // 3)).mean().to_numpy()
                sc = np.where(mask, sc, np.nan)
                ics = []
                for t in range(T):
                    m = mask[t] & np.isfinite(sc[t]) & np.isfinite(fwd[t])
                    if m.sum() < 60: continue
                    ics.append(np.corrcoef(rankdata(sc[t][m]), rankdata(fwd[t][m]))[0, 1])
                ics = np.asarray(ics)
                n10, ew = groups_top(sc, mask, 10, sig)
                n20, _ = groups_top(sc, mask, 20, sig)
                if bt is not None:
                    b = bench_px[bt].dropna().reindex(n10.index, method="ffill"); b = b / b.iloc[0]
                else:
                    b = ew / ew.iloc[0]
                rows.append({"域": dname, "分母": mode, "N": N,
                             "IC均值": float(np.nanmean(ics)), "IC胜率": float(np.nanmean(ics > 0)),
                             "10组多头绝对年化%": ann(n10), "10组多头绝对MDD%": mdd(n10),
                             "10组多头相对年化%": ann(n10) - ann(b), "10组多头相对MDD%": mdd(n10 / b),
                             "20组多头绝对年化%": ann(n20), "20组多头绝对MDD%": mdd(n20),
                             "20组多头相对年化%": ann(n20) - ann(b), "20组多头相对MDD%": mdd(n20 / b),
                             "_bench": ann(b), "_基准": bt or "域内等权"})
            r = max((x for x in rows if x["域"] == dname and x["分母"] == mode), key=lambda z: z["20组多头相对年化%"])
            print(f"  {dname:<8s} 分母={mode:<6s} 最优 N={r['N']:<4d} IC {r['IC均值']:+.4f} "
                  f"20组相对 {r['20组多头相对年化%']:+7.2f}% (基准 {r['_基准']} {r['_bench']:.2f}%)")
    tab = pd.DataFrame(rows); tab.to_parquet(ROOT / "generalize.parquet")
    cols = ["N", "IC均值", "IC胜率", "10组多头绝对年化%", "10组多头绝对MDD%", "10组多头相对年化%",
            "10组多头相对MDD%", "20组多头绝对年化%", "20组多头绝对MDD%", "20组多头相对年化%", "20组多头相对MDD%"]
    for dname in masks:
        for mode in ("full", "local"):
            sub = tab[(tab["域"] == dname) & (tab["分母"] == mode)]
            print(f"\n== {dname} · 分母={mode} · 基准 {sub['_基准'].iloc[0]} {sub['_bench'].iloc[0]:.2f}% ==")
            print(sub[cols].round(4).to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
