#!/usr/bin/env python3
"""扩散指数 · 精筛: 完整 5 相位 × 三窗口 + 分组 + 风格归因 + 与现有因子的互补性。

粗筛只回答"哪组参数在样本里好"。真正要问的是三件事:
  ① 是不是平台 (邻域是否同样健康) —— 粗筛热力图已答, 此处复核代表点
  ② 是不是又一个风格暴露 (对 vol/beta/size/mom 中性化后还剩多少)
  ③ 与水平值一致性 ③ 是否**互补** (变化 vs 水平, 合成后是否优于各自)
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
from stage2_diffusion import build                          # noqa: E402
import ensemble_group_backtest as E                        # noqa: E402
import index_domain_backtest as IDB                        # noqa: E402
import multi_universe_backtest as MU                       # noqa: E402
from gild_vs_fmp_backtest import _wide                     # noqa: E402

BASE = HERE.parent / "rounds/r4/stage2_timing/r3_weekly"
OUT = HERE.parent / "rounds/r4/stage2_timing"
WINS = {"全期": None, "剔2020": "2021-01-01", "剔20&21": "2022-01-01"}


def main() -> int:
    cands = json.loads((OUT / "diffusion_top.json").read_text())
    ev = SP500Evaluator(BASE)
    X = ev.load_expo(BASE)
    kinds = np.array(["alpha" if "_a" in n else "risk" for n in ev.names])
    SEL = {"alpha48": kinds == "alpha", "all96": np.ones(96, bool)}

    # 风格
    A = ev.close; dfA = pd.DataFrame(A, index=ev.dates); R = dfA.pct_change(fill_method=None)
    vol = R.rolling(60, min_periods=30).std().to_numpy()
    sp = _wide(IDB.BENCH_MATRIX)["^GSPC"].reindex(ev.dates, method="ffill"); ms = sp.pct_change()
    cov = R.rolling(252, min_periods=120).cov(ms).to_numpy()
    mv = ms.rolling(252, min_periods=120).var().to_numpy()[:, None]
    beta = np.divide(cov, mv, out=np.full_like(cov, np.nan), where=np.isfinite(mv) & (mv > 0))
    mc = pd.read_parquet(MU.SC / "panel_marketcap.parquet").reindex(index=ev.dates, columns=ev.symbols).to_numpy()
    size = np.log(np.where(mc > 0, mc, np.nan))
    mom = dfA.pct_change(126, fill_method=None).to_numpy()
    for v in (vol, beta, size, mom): v[~ev.elig] = np.nan
    STY = {"vol": vol, "beta": beta, "size": size, "mom": mom}
    rk = {k: csrank(v, ev.elig) for k, v in STY.items()}
    style_best = smooth(csrank(np.where(ev.elig, rk["vol"] + rk["beta"], np.nan), ev.elig), 126, ev.elig)

    def neutralize(sc, keys):
        res = np.full_like(sc, np.nan)
        for t in range(ev.T):
            m = ev.elig[t] & np.isfinite(sc[t])
            for k in keys: m &= np.isfinite(STY[k][t])
            if m.sum() < 100: continue
            Z = np.column_stack([np.ones(m.sum())] + [STY[k][t][m] for k in keys])
            Z[:, 1:] = (Z[:, 1:] - Z[:, 1:].mean(0)) / np.where(Z[:, 1:].std(0) > 0, Z[:, 1:].std(0), 1)
            b, *_ = np.linalg.lstsq(Z, sc[t][m], rcond=None)
            res[t, m] = sc[t][m] - Z @ b
        return res

    # 候选去重 (同 头集/聚合 只取粗筛最好的 2 个参数点)
    seen, picks = {}, []
    for c in cands:
        k = (c["头集"], c["聚合"])
        seen.setdefault(k, 0)
        if seen[k] < 2:
            picks.append(c); seen[k] += 1
    print(f"[fine] 精筛 {len(picks)} 个候选: " + ", ".join(f"{c['头集']}/{c['聚合']}/N{c['N']}/M{c['M']}" for c in picks))

    # 基线
    cons = np.nansum(X[:, :, kinds == "alpha"] > 1.0, axis=2).astype("float64"); cons[~ev.elig] = np.nan
    lvl63 = smooth(cons, 63, ev.elig)
    raw, _ = E.load_ensemble_scores(serving_root=HERE.parent / "rounds/r3/results/stage1_serving/us_abcm_weekly_r3_ohlcv_ohlc4_ex_atri")
    raw.index = pd.DatetimeIndex(pd.to_datetime(raw.index)).normalize()
    raw = raw.reindex(index=ev.dates, columns=ev.symbols).to_numpy(); raw[~ev.elig] = np.nan

    S = {"③ 水平值一致性 平滑63 (现役)": lvl63, "① 基线 raw": raw, "★ 纯风格 vol+beta": style_best}
    cache = {}
    for c in picks:
        key = (c["头集"], c["N"])
        if key not in cache:
            cache[key] = build(X, SEL[c["头集"]], c["N"], ev.elig)
        sc = cache[key][c["聚合"]]
        S[f"{c['聚合']} {c['头集']} N{c['N']}·M{c['M']}"] = smooth(sc, c["M"], ev.elig) if c["M"] > 1 else sc

    rows = []
    print(f"\n{'因子':<32s}{'全期':>8s}{'最差相位':>9s}{'剔2020':>9s}{'剔20&21':>9s}{'正年':>6s}"
          f"{'最差年':>8s}{'IR':>7s}{'换手':>7s}{'ρ月末':>7s}")
    for name, sc in S.items():
        r = {"因子": name}
        for wl, st in WINS.items():
            ex = np.array([ev.run_phase(sc, p, 20, start=st)["超额%"] for p in PHASES])
            me = ev.run_phase(sc, "me", 20, start=st)
            r[f"{wl}_月末"] = ex[0]; r[f"{wl}_最差相位"] = ex.min()
            if wl == "全期":
                r["正年"] = me["正年数"]; r["总年"] = me["总年数"]; r["最差年%"] = me["最差年%"]
                r["IR"] = me["IR"]; r["年换手"] = me["年换手"]; r["逐年"] = me["逐年超额"]
        r["ρ月末"] = ev.run_groups(sc, "me", 10)["单调性ρ"]
        rows.append(r)
        print(f"{name:<32s}{r['全期_月末']:+8.2f}{r['全期_最差相位']:+9.2f}{r['剔2020_月末']:+9.2f}"
              f"{r['剔20&21_月末']:+9.2f}{r['正年']:>4d}/{r['总年']:<2d}{r['最差年%']:+8.2f}"
              f"{r['IR']:+7.2f}{r['年换手']:>7.2f}{r['ρ月末']:+7.2f}")

    print("\n== 风格归因: 中性化后月末超额 % (原始 → 去风格) ==")
    print(f"{'因子':<32s}{'原始':>8s}{'−vol/beta':>11s}{'−全部4风格':>12s}{'与vol相关':>10s}{'与mom相关':>10s}")
    for name, sc in S.items():
        c1 = ev.run_phase(neutralize(sc, ["vol", "beta"]), "me", 20)["超额%"]
        c2 = ev.run_phase(neutralize(sc, ["vol", "beta", "size", "mom"]), "me", 20)["超额%"]
        cs = {}
        for k in ("vol", "mom"):
            v = [spearmanr(sc[t][m], STY[k][t][m]).correlation for t in range(0, ev.T, 5)
                 if (m := ev.elig[t] & np.isfinite(sc[t]) & np.isfinite(STY[k][t])).sum() >= 100]
            cs[k] = float(np.nanmean(v))
        base = ev.run_phase(sc, "me", 20)["超额%"]
        print(f"{name:<32s}{base:+8.2f}{c1:+11.2f}{c2:+12.2f}{cs['vol']:>+10.3f}{cs['mom']:>+10.3f}")
        for r in rows:
            if r["因子"] == name:
                r["去vol_beta"] = c1; r["去全部风格"] = c2; r["与vol相关"] = cs["vol"]; r["与mom相关"] = cs["mom"]

    # ③ 互补性: 水平 + 变化 合成
    best_diff = max((r for r in rows if r["因子"] not in S or r["因子"].startswith(("DI", "MEAN"))),
                    key=lambda r: r["剔2020_最差相位"], default=None)
    if best_diff:
        bd = S[best_diff["因子"]]
        print(f"\n== 互补性: ③ 水平值 与 {best_diff['因子']} 的合成 ==")
        rl = csrank(lvl63, ev.elig); rd = csrank(bd, ev.elig)
        v = [spearmanr(lvl63[t][m], bd[t][m]).correlation for t in range(0, ev.T, 5)
             if (m := ev.elig[t] & np.isfinite(lvl63[t]) & np.isfinite(bd[t])).sum() >= 100]
        print(f"  两者截面秩相关 {np.nanmean(v):+.3f}")
        for w in (0.25, 0.5, 0.75):
            mix = np.where(ev.elig, (1 - w) * rl + w * rd, np.nan)
            ex = np.array([ev.run_phase(mix, p, 20)["超额%"] for p in PHASES])
            m21 = ev.run_phase(mix, "me", 20, start="2021-01-01")["超额%"]
            me = ev.run_phase(mix, "me", 20)
            print(f"  水平{1-w:.0%}+变化{w:.0%}: 全期 {ex[0]:+7.2f} 最差相位 {ex.min():+7.2f} "
                  f"剔2020 {m21:+7.2f} 最差年 {me['最差年%']:+7.2f} 正年 {me['正年数']}/{me['总年数']}")

    tab = pd.DataFrame(rows)
    tab.drop(columns=["逐年"]).to_parquet(OUT / "diffusion_fine.parquet")
    print("\n== 逐年超额 % ==")
    yrs = sorted(rows[0]["逐年"].keys())
    print(f"{'因子':<32s}" + "".join(f"{y:>9d}" for y in yrs))
    for r in rows:
        print(f"{r['因子']:<32s}" + "".join(f"{r['逐年'].get(y, float('nan')):>+9.1f}" for y in yrs))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
