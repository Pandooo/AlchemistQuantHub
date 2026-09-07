#!/usr/bin/env python3
"""alpha96 头均值因子 N=150 · 稳定性两视角 (用户 2026-09-07)。

① 分组累计收益柱状图数据 —— 看**因子本身是否稳定** (单调性: 高分组该系统性跑赢低分组)
② G20 多头 / ^SP500TR 相对净值时序 —— 看**相对是否稳定** (超额是持续累积还是靠几段暴涨)
"""
from __future__ import annotations
import sys, json, warnings
from pathlib import Path
warnings.filterwarnings("ignore")
import numpy as np, pandas as pd

HERE = Path("factor/panyue/us_abcm_research/exploration").resolve()
sys.path.insert(0, str(HERE))
from stage2_timing_eval import SP500Evaluator                # noqa: E402

ROOT = HERE.parent / "rounds/r4/stage2_timing"
N = 150


def main() -> int:
    ev = SP500Evaluator(ROOT / "r3_weekly")
    mw = json.loads((ROOT / "r3_weekly/meta.json").read_text())
    md = json.loads((ROOT / "r3_daily/meta.json").read_text())
    aw = np.array(["_a" in n for n in mw["names"]]); ad = np.array(["_a" in n for n in md["names"]])
    X = np.concatenate([np.load(ROOT / "r3_daily/expo.npy")[:, :, ad],
                        np.load(ROOT / "r3_weekly/expo.npy")[:, :, aw]], axis=2)
    mu = np.where(ev.elig, np.nanmean(np.where(np.isfinite(X), X, np.nan), axis=2), np.nan)
    del X
    base = mu / np.nanmean(mu, axis=1)[:, None]
    base[~ev.elig] = np.nan
    sc = pd.DataFrame(base).rolling(N, min_periods=N // 3).mean().to_numpy()
    sc[~ev.elig] = np.nan

    out = {}
    print(f"== ① 分组累计收益 (N={N}, 全期, 含千1.5) ==")
    for ng in (10, 20):
        g = ev.run_groups(sc, "me", ng)
        gk = [f"G{i:02d}" for i in range(1, ng + 1)]
        cum = [float((g["nav"][k].iloc[-1] - 1) * 100) for k in gk]
        annv = [g["年化%"][k] for k in gk]
        ew_c = float((g["nav"]["EW"].iloc[-1] - 1) * 100); bm_c = float((g["nav"]["BENCH"].iloc[-1] - 1) * 100)
        out[f"g{ng}"] = {"labels": gk, "cum": [round(c, 2) for c in cum],
                         "ann": [round(a, 2) for a in annv],
                         "ew_cum": round(ew_c, 2), "bench_cum": round(bm_c, 2),
                         "rho": g["单调性ρ"], "n_per_group": g["组均只数"]}
        print(f"\n-- {ng} 组 (每组约 {g['组均只数']:.0f} 只) · Spearman ρ = {g['单调性ρ']:+.3f} --")
        print("  " + "  ".join(f"{k}:{c:+7.1f}%" for k, c in zip(gk, cum)))
        print(f"  域内等权 {ew_c:+.1f}% · ^SP500TR {bm_c:+.1f}%")
        # 单调性细节: 相邻组逆序次数
        inv = sum(1 for i in range(len(cum) - 1) if cum[i] > cum[i + 1])
        print(f"  相邻逆序 {inv}/{len(cum)-1} 次 · 首尾价差 {cum[-1]-cum[0]:+.1f}pp · "
              f"高半区均值 {np.mean(cum[ng//2:]):+.1f}% vs 低半区 {np.mean(cum[:ng//2]):+.1f}%")

    print(f"\n== ② G20 多头相对 ^SP500TR 走势 ==")
    g20 = ev.run_groups(sc, "me", 20)
    nav = g20["nav"]["G20"]; bm = g20["nav"]["BENCH"]
    rel = nav / bm
    dd = rel / rel.cummax() - 1
    newhigh = float((rel >= rel.cummax() - 1e-12).mean())
    yrs = {}
    for y in sorted({d.year for d in rel.index}):
        s = rel[rel.index.year == y]
        if len(s) > 5: yrs[y] = float((s.iloc[-1] / s.iloc[0] - 1) * 100)
    # 相对回撤最长持续期
    under = (dd < -1e-9).to_numpy()
    run = mx = 0
    for u in under:
        run = run + 1 if u else 0
        mx = max(mx, run)
    print(f"  相对净值末值 {rel.iloc[-1]:.3f} · 相对 MDD {dd.min()*100:.2f}% · 新高日占比 {newhigh:.1%}")
    print(f"  最长相对回撤持续 {mx} 个交易日 (≈{mx/21:.1f} 个月)")
    print(f"  逐年相对收益: " + " · ".join(f"{y} {v:+.1f}%" for y, v in yrs.items()))
    print(f"  正年 {sum(1 for v in yrs.values() if v>0)}/{len(yrs)}")

    idx = list(range(0, len(rel), 5))
    if idx[-1] != len(rel) - 1: idx.append(len(rel) - 1)
    # 回撤按块取**极小值**, 否则周频抽样会漏掉最深点, 图上显示不出真实 MDD
    blocks = [slice(idx[i], idx[i + 1] if i + 1 < len(idx) else len(dd)) for i in range(len(idx))]
    dd_env = [round(float(dd.iloc[b].min()) * 100, 2) if len(dd.iloc[b]) else round(float(dd.iloc[idx[i]]) * 100, 2)
              for i, b in enumerate(blocks)]
    out["rel"] = {"dates": [d.strftime("%Y-%m-%d") for d in rel.index[idx]],
                  "v": [round(float(x), 4) for x in rel.iloc[idx]],
                  "dd": dd_env,
                  "end": round(float(rel.iloc[-1]), 3), "mdd": round(float(dd.min() * 100), 2),
                  "newhigh": round(newhigh, 4), "maxrun": mx, "years": {int(k): round(v, 1) for k, v in yrs.items()}}
    SP = Path("/private/tmp/claude-501/-Volumes-panyue-ssd-Projects-AlchemistQuantHub/"
              "6f83efcd-0b77-41f6-b297-46291c8afbf0/scratchpad")
    (SP / "a96stab.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    pd.DataFrame({"rel": rel, "dd": dd}).to_parquet(ROOT / "a96_n150_relative.parquet")
    print(f"\n数据点 {len(out['rel']['dates'])}; 相对净值范围 {min(out['rel']['v']):.3f}~{max(out['rel']['v']):.3f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
