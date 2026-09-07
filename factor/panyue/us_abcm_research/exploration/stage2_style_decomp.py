#!/usr/bin/env python3
"""纯风格拆解: 市值到底贡献了多少 (用户 2026-09-07 假设 "主要来自市值因子的影响")。

拆法:
  单因子   vol / beta / size / −size(小市值, 方向对照)
  两两组合 vol+beta (★去市值) / vol+size / beta+size
  三因子   vol+beta+size (原纯风格)
  中性化   vol+beta 再对 size 逐日截面残差化 (最严格的"去市值"——不只是不加它, 而是把它剔干净)
每个都跑: 三窗口 × 5 相位 + 逐年 + 十分位分组 + 净值, 口径与主表完全一致。
"""
from __future__ import annotations
import sys, json, warnings
from pathlib import Path
warnings.filterwarnings("ignore")
import numpy as np, pandas as pd
from scipy.stats import spearmanr

HERE = Path("factor/panyue/us_abcm_research/exploration").resolve()
sys.path.insert(0, str(HERE))
from stage2_timing_eval import SP500Evaluator, PHASES     # noqa: E402
from stage2_timing_styleref import smooth, csrank          # noqa: E402
import index_domain_backtest as IDB                        # noqa: E402
import multi_universe_backtest as MU                       # noqa: E402
from gild_vs_fmp_backtest import _wide                     # noqa: E402

BASE = HERE.parent / "rounds/r4/stage2_timing/r3_weekly"
OUT = HERE.parent / "rounds/r4/stage2_timing"
WINS = {"全期": None, "剔2020": "2021-01-01", "剔20&21": "2022-01-01"}
SM = 126


def main() -> int:
    ev = SP500Evaluator(BASE)
    A = ev.close; dfA = pd.DataFrame(A, index=ev.dates); R = dfA.pct_change(fill_method=None)
    vol60 = R.rolling(60, min_periods=30).std().to_numpy()
    sp = _wide(IDB.BENCH_MATRIX)["^GSPC"].reindex(ev.dates, method="ffill"); ms = sp.pct_change()
    cov = R.rolling(252, min_periods=120).cov(ms).to_numpy()
    mv = ms.rolling(252, min_periods=120).var().to_numpy()[:, None]
    beta = np.divide(cov, mv, out=np.full_like(cov, np.nan), where=np.isfinite(mv) & (mv > 0))
    mc = pd.read_parquet(MU.SC / "panel_marketcap.parquet").reindex(index=ev.dates, columns=ev.symbols).to_numpy()
    size = np.log(np.where(mc > 0, mc, np.nan))
    for v in (vol60, beta, size): v[~ev.elig] = np.nan
    rk = {"vol": csrank(vol60, ev.elig), "beta": csrank(beta, ev.elig), "size": csrank(size, ev.elig)}

    def neutral_size(sc):
        """逐日截面把 size 从分数里剔干净 (残差化)。"""
        res = np.full_like(sc, np.nan)
        for t in range(ev.T):
            m = ev.elig[t] & np.isfinite(sc[t]) & np.isfinite(rk["size"][t])
            if m.sum() < 100: continue
            x = rk["size"][t][m]; x = (x - x.mean()) / (x.std() if x.std() > 0 else 1)
            Z = np.column_stack([np.ones(m.sum()), x])
            b, *_ = np.linalg.lstsq(Z, sc[t][m], rcond=None)
            res[t, m] = sc[t][m] - Z @ b
        return res

    S = {
        "vol 单独":              smooth(rk["vol"], SM, ev.elig),
        "beta 单独":             smooth(rk["beta"], SM, ev.elig),
        "size 单独 (大市值)":     smooth(rk["size"], SM, ev.elig),
        "−size 单独 (小市值)":    smooth(-rk["size"], SM, ev.elig),
        "★ vol+beta (去市值)":   smooth(rk["vol"] + rk["beta"], SM, ev.elig),
        "vol+size":             smooth(rk["vol"] + rk["size"], SM, ev.elig),
        "beta+size":            smooth(rk["beta"] + rk["size"], SM, ev.elig),
        "vol+beta+size (原纯风格)": smooth(rk["vol"] + rk["beta"] + rk["size"], SM, ev.elig),
        "★ vol+beta 对size中性化": smooth(neutral_size(rk["vol"] + rk["beta"]), SM, ev.elig),
    }

    rows = []
    print("== 风格拆解 (S&P500 域 Top20 月末+4相位, 千1.5, 对 ^SP500TR) ==")
    print(f"{'组合':<26s}{'全期':>8s}{'最差相位':>9s}{'剔2020':>9s}{'剔20&21':>9s}{'正年':>6s}"
          f"{'最差年':>8s}{'IR':>7s}{'换手':>7s}{'与size相关':>10s}")
    for name, sc in S.items():
        r = {"组合": name}
        for wl, st in WINS.items():
            ex = np.array([ev.run_phase(sc, p, 20, start=st)["超额%"] for p in PHASES])
            me = ev.run_phase(sc, "me", 20, start=st)
            r[f"{wl}_月末"] = ex[0]; r[f"{wl}_最差相位"] = ex.min()
            if wl == "全期":
                r["正年"] = me["正年数"]; r["总年"] = me["总年数"]; r["最差年%"] = me["最差年%"]
                r["IR"] = me["IR"]; r["年换手"] = me["年换手"]; r["MDD%"] = me["MDD%"]
                r["年化%"] = me["年化%"]; r["逐年"] = me["逐年超额"]
        # 与 size 的截面秩相关
        cs = []
        for t in range(0, ev.T, 5):
            m = ev.elig[t] & np.isfinite(sc[t]) & np.isfinite(rk["size"][t])
            if m.sum() >= 100:
                cs.append(spearmanr(sc[t][m], rk["size"][t][m]).correlation)
        r["与size相关"] = float(np.nanmean(cs))
        # 分组单调性 (五相位)
        rho = [ev.run_groups(sc, p, 10)["单调性ρ"] for p in PHASES]
        r["ρ月末"] = rho[0]; r["ρ五相位最小"] = float(np.min(rho))
        rows.append(r)
        print(f"{name:<26s}{r['全期_月末']:+8.2f}{r['全期_最差相位']:+9.2f}{r['剔2020_月末']:+9.2f}"
              f"{r['剔20&21_月末']:+9.2f}{r['正年']:>4d}/{r['总年']:<2d}{r['最差年%']:+8.2f}"
              f"{r['IR']:+7.2f}{r['年换手']:>7.2f}{r['与size相关']:>+10.3f}")

    tab = pd.DataFrame(rows)
    tab.drop(columns=["逐年"]).to_parquet(OUT / "style_decomp.parquet")

    print("\n== 逐年超额 % (月末 Top20) ==")
    yrs = sorted(rows[0]["逐年"].keys())
    print(f"{'组合':<26s}" + "".join(f"{y:>9d}" for y in yrs))
    for r in rows:
        print(f"{r['组合']:<26s}" + "".join(f"{r['逐年'].get(y, float('nan')):>+9.1f}" for y in yrs))

    print("\n== 分组单调性 ρ ==")
    print(f"{'组合':<26s}{'ρ月末':>8s}{'ρ五相位最小':>12s}")
    for r in rows:
        print(f"{r['组合']:<26s}{r['ρ月末']:+8.2f}{r['ρ五相位最小']:+12.2f}")

    # 直接判定用户假设
    print("\n" + "=" * 96)
    d = {r["组合"]: r for r in rows}
    a = d["★ vol+beta (去市值)"]; b = d["vol+beta+size (原纯风格)"]; c = d["★ vol+beta 对size中性化"]
    sz = d["size 单独 (大市值)"]
    print("== 用户假设「纯风格主要来自市值」的直接判定 ==")
    for wl in WINS:
        print(f"  {wl:<8s}: 原纯风格 {b[f'{wl}_月末']:+7.2f}  |  去市值 {a[f'{wl}_月末']:+7.2f}  "
              f"(差 {a[f'{wl}_月末']-b[f'{wl}_月末']:+6.2f})  |  再把 size 剔干净 {c[f'{wl}_月末']:+7.2f}  "
              f"(差 {c[f'{wl}_月末']-b[f'{wl}_月末']:+6.2f})")
    print(f"  size 单独: 全期 {sz['全期_月末']:+.2f} / 剔2020 {sz['剔2020_月末']:+.2f} / "
          f"最差年 {sz['最差年%']:+.2f} / 换手 {sz['年换手']:.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
