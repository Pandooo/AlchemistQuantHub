#!/usr/bin/env python3
"""什么是「极端环境」? den<0 与市场极端是否互为充要? alpha 持续期与极端程度是否单调?
(用户 2026-09-07 四问)

Q1 极端环境的候选定义有哪些, 各自下 alpha 的 IC 如何 (含**风格中性化后**的 IC —— 排除"只是高beta反弹")
Q2 den 低 与 市场极端 的重合度 (充分/必要性检验, 混淆矩阵)
Q3 如何更高频地捕捉"有 alpha 的时点" (放宽阈值看 IC-样本量权衡)
Q4 alpha 的**持续期**是否随极端程度单调 (每档的 IC 期限结构 fwd5→fwd120)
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
HORIZONS = (5, 10, 20, 40, 60, 120)


def main() -> int:
    ev = SP500Evaluator(ROOT / "r3_weekly"); T = ev.T
    mw = json.loads((ROOT / "r3_weekly/meta.json").read_text())
    md = json.loads((ROOT / "r3_daily/meta.json").read_text())
    aw = np.array(["_a" in n for n in mw["names"]]); ad = np.array(["_a" in n for n in md["names"]])
    X = np.concatenate([np.load(ROOT / "r3_daily/expo.npy")[:, :, ad],
                        np.load(ROOT / "r3_weekly/expo.npy")[:, :, aw]], axis=2)
    mu = np.where(ev.elig, np.nanmean(np.where(np.isfinite(X), X, np.nan), axis=2), np.nan)
    del X
    den = np.nanmean(mu, axis=1)
    A = ev.close; dfA = pd.DataFrame(A, index=ev.dates); R = dfA.pct_change(fill_method=None)

    FWD = {}
    for h in HORIZONS:
        f = np.full_like(A, np.nan)
        with np.errstate(invalid="ignore", divide="ignore"):
            f[:T - h - 1] = A[h + 1:] / A[1:T - h] - 1.0
        f[~ev.elig] = np.nan
        FWD[h] = f

    # 风格 (用于中性化 IC)
    vol = R.rolling(60, min_periods=30).std().to_numpy()
    b = _wide(IDB.BENCH_MATRIX).reindex(ev.dates, method="ffill")
    gspc = b["^GSPC"]; ms = gspc.pct_change()
    cov = R.rolling(252, min_periods=120).cov(ms).to_numpy()
    mv = ms.rolling(252, min_periods=120).var().to_numpy()[:, None]
    beta = np.divide(cov, mv, out=np.full_like(cov, np.nan), where=np.isfinite(mv) & (mv > 0))
    mc = pd.read_parquet(MU.SC / "panel_marketcap.parquet").reindex(index=ev.dates, columns=ev.symbols).to_numpy()
    size = np.log(np.where(mc > 0, mc, np.nan))
    mom = dfA.pct_change(126, fill_method=None).to_numpy()
    STY = [vol, beta, size, mom]
    for v in STY: v[~ev.elig] = np.nan

    mu_neu = np.full_like(mu, np.nan)
    for t in range(T):
        m = ev.elig[t] & np.isfinite(mu[t])
        for v in STY: m &= np.isfinite(v[t])
        if m.sum() < 100: continue
        Z = np.column_stack([np.ones(m.sum())] + [v[t][m] for v in STY])
        Z[:, 1:] = (Z[:, 1:] - Z[:, 1:].mean(0)) / np.where(Z[:, 1:].std(0) > 0, Z[:, 1:].std(0), 1)
        c, *_ = np.linalg.lstsq(Z, mu[t][m], rcond=None)
        mu_neu[t, m] = mu[t][m] - Z @ c

    def ic_series(sig, h):
        out = np.full(T, np.nan); f = FWD[h]
        for t in range(T):
            m = ev.elig[t] & np.isfinite(sig[t]) & np.isfinite(f[t])
            if m.sum() < 60: continue
            out[t] = np.corrcoef(rankdata(sig[t][m]), rankdata(f[t][m]))[0, 1]
        return out
    IC = {h: ic_series(mu, h) for h in HORIZONS}
    ICN = {h: ic_series(mu_neu, h) for h in HORIZONS}

    # ── 候选极端指标 (全部 t 日可知) ──
    vix = b["^VIX"].to_numpy()
    vix3m = b["^VIX3M"].to_numpy()
    dd = (gspc / gspc.rolling(250, min_periods=60).max() - 1).to_numpy()
    ret5 = gspc.pct_change(5).to_numpy()
    mvol = ms.rolling(21).std().to_numpy() * np.sqrt(252)
    disp = np.array([np.nanstd(mu[t][ev.elig[t]]) if ev.elig[t].sum() > 50 else np.nan for t in range(T)])
    EXT = {"den (域alpha均值)": den, "−VIX": -vix, "VIX期限倒挂(3M/1M)": vix3m / vix,
           "回撤(距250日高)": dd, "市场5日收益": ret5, "−市场21日波动": -mvol,
           "alpha截面离散度": disp}

    def expq(v, q): return pd.Series(v, index=ev.dates).expanding(252).quantile(q).to_numpy()

    print("== Q1+Q4: 各「极端」定义下 alpha 的 IC 期限结构 (最极端 20% vs 其余) ==")
    print(f"{'极端定义':<22s}{'档':<8s}{'天数':>6s}" + "".join(f"{'fwd'+str(h):>9s}" for h in HORIZONS)
          + "   | 中性化后 fwd20/fwd60")
    rows = []
    for name, v in EXT.items():
        lo = np.isfinite(v) & (v <= expq(v, 0.20))
        rest = np.isfinite(v) & ~lo
        for lbl, m in (("最极端20%", lo), ("其余80%", rest)):
            cells = "".join(f"{np.nanmean(IC[h][m]):>+9.4f}" for h in HORIZONS)
            print(f"{name if lbl.startswith('最') else '':<22s}{lbl:<8s}{m.sum():>6d}{cells}"
                  f"   | {np.nanmean(ICN[20][m]):+.4f} / {np.nanmean(ICN[60][m]):+.4f}")
            rows.append({"极端定义": name, "档": lbl, "天数": int(m.sum()),
                         **{f"IC{h}": float(np.nanmean(IC[h][m])) for h in HORIZONS},
                         "中性IC20": float(np.nanmean(ICN[20][m])), "中性IC60": float(np.nanmean(ICN[60][m]))})
        print()
    pd.DataFrame(rows).to_parquet(ROOT / "extreme_def.parquet")

    # ── Q2 充要性 ──
    print("== Q2: den 低 与 市场极端 的充要性 (各取扩张窗最极端 10%) ==")
    dlo = np.isfinite(den) & (den <= expq(den, 0.10))
    print(f"  den 最低10%: {dlo.sum()} 天")
    for name, v in (("VIX 最高10%", -vix), ("回撤最深10%", dd), ("市场5日跌幅最大10%", ret5),
                    ("市场波动最高10%", -mvol)):
        o = np.isfinite(v) & (v <= expq(v, 0.10))
        inter = (dlo & o).sum()
        print(f"  {name:<18s} {o.sum():>4d} 天 · 交集 {inter:>3d} · "
              f"P(市场极端|den低) {inter/max(dlo.sum(),1):.1%} · P(den低|市场极端) {inter/max(o.sum(),1):.1%}")
    print("  → 若两者互为充要, 两个条件概率都应接近 100%")

    # ── Q3 阈值-样本量权衡 ──
    print("\n== Q3: 放宽阈值的 IC-样本量权衡 (den 低分位, 事件后第 20 日建仓) ==")
    print(f"{'阈值':<10s}{'事件日数':>8s}{'当日IC20':>10s}{'+20日IC20':>11s}{'+20日中性IC20':>14s}")
    for q in (0.02, 0.05, 0.10, 0.15, 0.20, 0.30, 0.40):
        m0 = np.isfinite(den) & (den <= expq(den, q))
        e = np.flatnonzero(m0)
        i20 = np.unique(np.clip(e + 20, 0, T - 1))
        print(f"{q:<10.0%}{m0.sum():>8d}{np.nanmean(IC[20][m0]):>+10.4f}"
              f"{np.nanmean(IC[20][i20]):>+11.4f}{np.nanmean(ICN[20][i20]):>+14.4f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
