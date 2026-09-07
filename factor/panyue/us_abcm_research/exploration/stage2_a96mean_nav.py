#!/usr/bin/env python3
"""alpha96 头均值因子 · 多头净值时序 (供可视化)。变体 A (除当天均值), 多个 N 的 G10/G20 多头。"""
from __future__ import annotations
import sys, json, warnings
from pathlib import Path
warnings.filterwarnings("ignore")
import numpy as np, pandas as pd

HERE = Path("factor/panyue/us_abcm_research/exploration").resolve()
sys.path.insert(0, str(HERE))
from stage2_timing_eval import SP500Evaluator                # noqa: E402

ROOT = HERE.parent / "rounds/r4/stage2_timing"
NS = (20, 60, 120, 150, 180, 250)


def main() -> int:
    ev = SP500Evaluator(ROOT / "r3_weekly")
    mw = json.loads((ROOT / "r3_weekly/meta.json").read_text())
    md = json.loads((ROOT / "r3_daily/meta.json").read_text())
    aw = np.array(["_a" in n for n in mw["names"]]); ad = np.array(["_a" in n for n in md["names"]])
    X = np.concatenate([np.load(ROOT / "r3_daily/expo.npy")[:, :, ad],
                        np.load(ROOT / "r3_weekly/expo.npy")[:, :, aw]], axis=2)
    mu = np.where(ev.elig, np.nanmean(np.where(np.isfinite(X), X, np.nan), axis=2), np.nan)
    del X
    base = mu / np.nanmean(mu, axis=1)[:, None]              # 变体 A
    base[~ev.elig] = np.nan

    out, meta = {}, {}
    for N in NS:
        sc = base if N == 1 else pd.DataFrame(base).rolling(N, min_periods=max(1, N // 3)).mean().to_numpy()
        sc[~ev.elig] = np.nan
        g10 = ev.run_groups(sc, "me", 10); g20 = ev.run_groups(sc, "me", 20)
        out[f"N{N}_G10"] = g10["nav"]["G10"]; out[f"N{N}_G20"] = g20["nav"]["G20"]
        if "EW" not in out:
            out["EW"] = g10["nav"]["EW"]; out["BENCH"] = g10["nav"]["BENCH"]
        meta[N] = {"G10_ann": float((g10["nav"]["G10"].iloc[-1] ** (365.25 / (g10["nav"]["G10"].index[-1] - g10["nav"]["G10"].index[0]).days) - 1) * 100),
                   "G20_ann": float((g20["nav"]["G20"].iloc[-1] ** (365.25 / (g20["nav"]["G20"].index[-1] - g20["nav"]["G20"].index[0]).days) - 1) * 100)}
        print(f"  N={N:<4d} G10 末值 {out[f'N{N}_G10'].iloc[-1]:.3f}  G20 末值 {out[f'N{N}_G20'].iloc[-1]:.3f}")
    df = pd.DataFrame(out)
    df.to_parquet(ROOT / "a96mean_nav_curves.parquet")
    print(f"\n净值轴 {df.index[0].date()} → {df.index[-1].date()} ({len(df)} 日)")
    print(f"基准末值 {df['BENCH'].iloc[-1]:.3f} · 域内等权末值 {df['EW'].iloc[-1]:.3f}")

    # 导出图表数据 (按周降采样)
    idx = list(range(0, len(df), 5))
    if idx[-1] != len(df) - 1: idx.append(len(df) - 1)
    sub = df.iloc[idx]
    data = {"dates": [d.strftime("%Y-%m-%d") for d in sub.index],
            "series": {c: [round(float(v), 4) for v in sub[c]] for c in sub.columns},
            "ns": list(NS), "meta": meta}
    Path("/private/tmp/claude-501/-Volumes-panyue-ssd-Projects-AlchemistQuantHub/"
         "6f83efcd-0b77-41f6-b297-46291c8afbf0/scratchpad/a96nav.json").write_text(
        json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"图表数据点 {len(sub)}; 净值范围 {sub.min().min():.3f}~{sub.max().max():.3f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
