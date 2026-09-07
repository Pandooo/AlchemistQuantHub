#!/usr/bin/env python3
"""Stage-2 因子择时 · 最终综合排名 (S&P 500 域)。

把三批里各族最好的策略放进同一张表, 每个都跑三个窗口 (全期 / 剔2020 / 剔20&21) 的 5 相位评估,
并给出对「纯风格组合」的增量回归。这是交付表。
"""
from __future__ import annotations
import sys, json, warnings
from pathlib import Path
warnings.filterwarnings("ignore")
import numpy as np, pandas as pd

HERE = Path("factor/panyue/us_abcm_research/exploration").resolve()
sys.path.insert(0, str(HERE))
from stage2_timing_eval import SP500Evaluator, PHASES                       # noqa: E402
from stage2_timing_styleref import smooth, csrank                            # noqa: E402
from stage2_timing_strategies import state_vars, norm                        # noqa: E402
from stage2_timing_strategies3 import oos_regime                             # noqa: E402
import ensemble_group_backtest as E                                          # noqa: E402
import index_domain_backtest as IDB                                          # noqa: E402
import multi_universe_backtest as MU                                         # noqa: E402
from gild_vs_fmp_backtest import _wide                                       # noqa: E402

BASE = HERE.parent / "rounds/r4/stage2_timing/r3_weekly"
OUT = HERE.parent / "rounds/r4/stage2_timing"
WINS = {"全期": None, "剔2020": "2021-01-01", "剔20&21": "2022-01-01"}


def main() -> int:
    ev = SP500Evaluator(BASE)
    X = ev.load_expo(BASE)
    kinds = np.array(["alpha" if "_a" in n else "risk" for n in ev.names])
    A = ev.close; dfA = pd.DataFrame(A, index=ev.dates); R = dfA.pct_change(fill_method=None)
    vol60 = R.rolling(60, min_periods=30).std().to_numpy()
    sp = _wide(IDB.BENCH_MATRIX)["^GSPC"].reindex(ev.dates, method="ffill"); mser = sp.pct_change()
    cov = R.rolling(252, min_periods=120).cov(mser).to_numpy()
    mvar = mser.rolling(252, min_periods=120).var().to_numpy()[:, None]
    beta = np.divide(cov, mvar, out=np.full_like(cov, np.nan), where=np.isfinite(mvar) & (mvar > 0))
    mc = pd.read_parquet(MU.SC / "panel_marketcap.parquet").reindex(index=ev.dates, columns=ev.symbols).to_numpy()
    size = np.log(np.where(mc > 0, mc, np.nan))
    for v in (vol60, beta, size): v[~ev.elig] = np.nan
    rk = {k: csrank(v, ev.elig) for k, v in (("vol", vol60), ("beta", beta), ("size", size))}
    style_sc = smooth(rk["vol"] + rk["beta"] + rk["size"], 126, ev.elig)

    root = HERE.parent / "rounds/r3/results/stage1_serving/us_abcm_weekly_r3_ohlcv_ohlc4_ex_atri"
    raw, _ = E.load_ensemble_scores(serving_root=root)
    raw.index = pd.DatetimeIndex(pd.to_datetime(raw.index)).normalize()
    raw = raw.reindex(index=ev.dates, columns=ev.symbols).to_numpy(); raw[~ev.elig] = np.nan
    cons_a = np.nansum(X[:, :, kinds == "alpha"] > 1.0, axis=2).astype("float64"); cons_a[~ev.elig] = np.nan
    cand_a126 = smooth(cons_a, 126, ev.elig)
    cand_a63 = smooth(cons_a, 63, ev.elig)

    # 行业中性
    sec = pd.read_parquet(MU.SC / "chain_sector.parquet")
    scol = [c for c in sec.columns if sec[c].dtype == object][0]
    smap = dict(zip(sec.index.astype(str), sec[scol].astype(str)))
    codes = pd.Series([smap.get(s, "NA") for s in ev.symbols]).astype("category").cat.codes.to_numpy()
    def sector_neutral(sc):
        out = np.full_like(sc, np.nan)
        for t in range(ev.T):
            m = ev.elig[t] & np.isfinite(sc[t])
            if m.sum() < 50: continue
            v = sc[t]
            for c in np.unique(codes[m]):
                mm = m & (codes == c)
                if mm.sum() >= 5: out[t, mm] = v[mm] - v[mm].mean()
        return out

    # 跳跃模型 regime (K=2, λ=50) + J1/J2
    print("[final] 拟合跳跃模型 K=2 λ=50 ...")
    bfull = _wide(IDB.BENCH_MATRIX)
    fd = bfull.index[(bfull.index >= pd.Timestamp("2010-01-01")) & (bfull.index <= ev.dates[-1])]
    svf = state_vars(fd); bf = bfull.reindex(fd, method="ffill")
    svf["fvx"] = bf["^FVX"]; svf["tnx"] = bf["^TNX"]
    pif = np.searchsorted(fd.to_numpy(), ev.dates.to_numpy(), side="right") - 1
    lab = oos_regime(svf, ["vix", "vix_ts", "tnx", "fvx", "mkt_vol", "mkt_mom"], 2, 50.0)[pif]
    sigs = {"cand": cand_a126, "style": style_sc, "raw": raw}
    navs = {k: ev.run_phase(v, "me", 20)["nav"] for k, v in sigs.items()}
    rets = {k: v.pct_change().reindex(ev.dates).fillna(0).to_numpy() for k, v in navs.items()}
    pick = np.full(ev.T, "cand", dtype=object); cum = {k: np.zeros(2) for k in sigs}; cnt = np.zeros(2)
    for t in range(ev.T):
        s0 = lab[t]
        if s0 >= 0 and cnt[s0] >= 60:
            pick[t] = max(sigs, key=lambda k: cum[k][s0] / max(cnt[s0], 1))
        if s0 >= 0:
            for k in sigs: cum[k][s0] += rets[k][t]
            cnt[s0] += 1
    j1 = np.where(np.array([pick == "cand"]).T, cand_a126,
                  np.where(np.array([pick == "style"]).T, style_sc, raw))
    vmean = [svf["mkt_vol"].to_numpy()[pif][lab == k].mean() for k in range(2)]
    expo_j = np.where(lab == int(np.argmax(vmean)), 0.5, 1.0)

    CAND = [
        ("① 基线 Stage-1 raw",                 raw,          dict(top_n=20)),
        ("② 基线 Stage-1 raw Top10",           raw,          dict(top_n=10)),
        ("③ 头一致性α>1 平滑63",                cand_a63,     dict(top_n=20)),
        ("④ 头一致性α>1 平滑126",               cand_a126,    dict(top_n=20)),
        ("⑤ raw 平滑126",                      smooth(raw, 126, ev.elig), dict(top_n=20)),
        ("⑥ raw 平滑147",                      smooth(raw, 147, ev.elig), dict(top_n=20)),
        ("⑦ raw 平滑126 Top10",                smooth(raw, 126, ev.elig), dict(top_n=10)),
        ("⑧ 平滑63+缓冲3×",                     smooth(raw, 63, ev.elig),  dict(top_n=20, buffer=3.0)),
        ("⑨ 跳跃K2λ50 择信号",                  j1,           dict(top_n=20)),
        ("⑩ 跳跃K2λ50 危险态半仓",              cand_a126,    dict(top_n=20, exposure=expo_j)),
        ("⑪ 头一致性 行业中性",                  sector_neutral(cand_a126), dict(top_n=20)),
        ("⑫ 纯风格 vol+beta+size (无模型)",     style_sc,     dict(top_n=20)),
        ("⑬ 纯风格 高波动 (无模型)",             smooth(rk["vol"], 126, ev.elig), dict(top_n=20)),
    ]

    rows = []
    for name, sc, kw in CAND:
        r = {"策略": name, "TopN": kw.get("top_n", 20)}
        for wl, st in WINS.items():
            ex = np.array([ev.run_phase(sc, p, start=st, **kw)["超额%"] for p in PHASES])
            me = ev.run_phase(sc, "me", start=st, **kw)
            r[f"{wl}_月末"] = ex[0]; r[f"{wl}_最差相位"] = ex.min()
            r[f"{wl}_全正"] = bool((ex > 0).all()); r[f"{wl}_正年"] = f"{me['正年数']}/{me['总年数']}"
        me = ev.run_phase(sc, "me", **kw)
        r["最差年%"] = me["最差年%"]; r["IR"] = me["IR"]; r["年换手"] = me["年换手"]; r["MDD%"] = me["MDD%"]
        r["逐年"] = me["逐年超额"]
        rows.append(r)
        print(f"  {name:<30s} 全期 {r['全期_月末']:+7.2f}  剔2020 {r['剔2020_月末']:+7.2f}  剔20&21 {r['剔20&21_月末']:+7.2f}")

    tab = pd.DataFrame(rows)
    tab.drop(columns=["逐年"]).to_parquet(OUT / "final_ranking.parquet")
    json.dump(rows, open(OUT / "final_ranking.json", "w"), ensure_ascii=False, indent=2, default=float)

    print("\n" + "=" * 150)
    print("== 最终交付表: S&P 500 域因子择时 (月末信号 / T+1 建仓 / 千1.5 / 对 ^SP500TR) ==")
    show = ["策略", "TopN", "全期_月末", "全期_最差相位", "全期_正年", "剔2020_月末", "剔2020_最差相位",
            "剔2020_正年", "剔20&21_月末", "最差年%", "IR", "年换手"]
    print(tab[show].round(2).to_string(index=False))

    print("\n== 逐年超额 % (月末 Top-N) ==")
    yrs = sorted(rows[0]["逐年"].keys())
    print(f"{'策略':<32s}" + "".join(f"{y:>9d}" for y in yrs))
    for r in rows:
        print(f"{r['策略']:<32s}" + "".join(f"{r['逐年'].get(y, float('nan')):>+9.1f}" for y in yrs))

    # 增量回归: 每个策略 vs 纯风格组合 (⑫)
    print("\n== 对纯风格组合 ⑫ 的增量 alpha (日超额回归) ==")
    bm = ev.bench
    def exret(sc, kw, st):
        nav = ev.run_phase(sc, "me", start=st, **kw)["nav"]
        b = bm.reindex(nav.index, method="ffill"); b = b / b.iloc[0]
        return (nav.pct_change() - b.pct_change()).dropna()
    for st, lbl in ((None, "全期"), ("2021-01-01", "剔2020")):
        ref = exret(style_sc, dict(top_n=20), st)
        print(f"  ── {lbl} ──")
        for name, sc, kw in CAND:
            if name.startswith("⑫"): continue
            y0 = exret(sc, kw, st); idx = y0.index.intersection(ref.index)
            y, x = y0.reindex(idx).to_numpy(), ref.reindex(idx).to_numpy()
            m = np.isfinite(y) & np.isfinite(x); y, x = y[m], x[m]
            Z = np.column_stack([np.ones(len(x)), x]); b_, *_ = np.linalg.lstsq(Z, y, rcond=None)
            res = y - Z @ b_
            se = np.sqrt((res @ res) / (len(y) - 2) * np.linalg.inv(Z.T @ Z)[0, 0])
            t = b_[0] / se
            print(f"    {name:<30s} alpha {b_[0]*252*100:+7.2f}%/年  t {t:+6.2f}  {'显著' if abs(t) > 2 else '不显著'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
