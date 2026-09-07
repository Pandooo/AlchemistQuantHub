#!/usr/bin/env python3
"""Stage-2 择时 · 平台 vs 尖点检验 (SPEC 0.4.2 尖点纪律)。

第二批出现两个高分候选 (P6 头一致性 / P1 长平滑)。格点扫描只报**平台**不报尖点:
一个候选只有在其超参邻域 (阈值 / 平滑窗 / TopN / 头集) 同时健康时才可信。
"""
from __future__ import annotations
import sys, json, warnings
from pathlib import Path
warnings.filterwarnings("ignore")
import numpy as np, pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from stage2_timing_eval import SP500Evaluator, PHASES     # noqa: E402
import ensemble_group_backtest as E                        # noqa: E402

BASE = HERE.parent / "rounds/r4/stage2_timing/r3_weekly"
OUT = HERE.parent / "rounds/r4/stage2_timing"


def smooth(sc, k, elig):
    if k <= 1: return sc
    o = pd.DataFrame(sc).rolling(k, min_periods=max(1, k // 3)).mean().to_numpy()
    o[~elig] = np.nan; return o


def main() -> int:
    ev = SP500Evaluator(BASE)
    X = ev.load_expo(BASE)
    kinds = np.array(["alpha" if "_a" in n else "risk" for n in ev.names])
    root = HERE.parent / "rounds/r3/results/stage1_serving/us_abcm_weekly_r3_ohlcv_ohlc4_ex_atri"
    raw, _ = E.load_ensemble_scores(serving_root=root)
    raw.index = pd.DatetimeIndex(pd.to_datetime(raw.index)).normalize()
    raw = raw.reindex(index=ev.dates, columns=ev.symbols).to_numpy(); raw[~ev.elig] = np.nan

    def cell(sc, tn):
        ex = np.array([ev.run_phase(sc, p, tn)["超额%"] for p in PHASES])
        me = ev.run_phase(sc, "me", tn)
        return {"月末": ex[0], "4相位均": ex[1:].mean(), "最差相位": ex.min(),
                "正年": me["正年数"], "最差年": me["最差年%"], "换手": me["年换手"], "IR": me["IR"]}

    rows = []
    print("== A) 头一致性: 阈值 × 平滑窗 × TopN × 头集 ==")
    for hs, lbl in ((kinds == "alpha", "alpha48"), (kinds == "risk", "risk48"), (np.ones(96, bool), "all96")):
        Xs = X[:, :, hs]
        for th in (0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 2.0):
            cons0 = np.nansum(Xs > th, axis=2).astype("float64"); cons0[~ev.elig] = np.nan
            for k in (21, 42, 63, 84, 126):
                sc = smooth(cons0, k, ev.elig)
                for tn in (10, 20, 30):
                    r = cell(sc, tn); r.update({"族": "一致性", "头集": lbl, "阈值": th, "平滑": k, "TopN": tn})
                    rows.append(r)
            print(f"  {lbl} th={th:<5g} 完成")
    print("\n== B) raw 分数平滑窗扫描 ==")
    for k in (1, 10, 21, 42, 63, 84, 105, 126, 147, 168, 189, 252):
        sc = smooth(raw, k, ev.elig)
        for tn in (10, 20, 30):
            r = cell(sc, tn); r.update({"族": "平滑", "头集": "raw", "阈值": np.nan, "平滑": k, "TopN": tn})
            rows.append(r)
    print("  完成")

    tab = pd.DataFrame(rows)
    tab.to_parquet(OUT / "platform_scan.parquet")

    print("\n== A 平台图: 一致性 (alpha48), 最差相位超额 % — 行=阈值 列=平滑窗, TopN=20 ==")
    a = tab[(tab["族"] == "一致性") & (tab["头集"] == "alpha48") & (tab["TopN"] == 20)]
    print(a.pivot(index="阈值", columns="平滑", values="最差相位").round(2).to_string())
    print("\n-- 同格 月末超额 % --")
    print(a.pivot(index="阈值", columns="平滑", values="月末").round(2).to_string())
    print("\n-- 同格 正年数 --")
    print(a.pivot(index="阈值", columns="平滑", values="正年").astype(int).to_string())

    print("\n== A2 TopN 稳健性 (alpha48, 平滑63) ==")
    a2 = tab[(tab["族"] == "一致性") & (tab["头集"] == "alpha48") & (tab["平滑"] == 63)]
    print(a2.pivot(index="阈值", columns="TopN", values="最差相位").round(2).to_string())

    print("\n== A3 头集对照 (阈值1.0, 平滑63, Top20) ==")
    print(tab[(tab["族"] == "一致性") & (tab["阈值"] == 1.0) & (tab["平滑"] == 63) & (tab["TopN"] == 20)]
          [["头集", "月末", "4相位均", "最差相位", "正年", "最差年", "换手", "IR"]].round(2).to_string(index=False))

    print("\n== B 平台图: raw 平滑, 最差相位超额 % — 行=窗口 列=TopN ==")
    b = tab[tab["族"] == "平滑"]
    print(b.pivot(index="平滑", columns="TopN", values="最差相位").round(2).to_string())
    print("\n-- 同格 月末超额 % --")
    print(b.pivot(index="平滑", columns="TopN", values="月末").round(2).to_string())

    print("\n== 全格点中 5相位全正 ∧ 正年≥5 的单元 ==")
    ok = tab[(tab["最差相位"] > 0) & (tab["正年"] >= 5)].sort_values("最差相位", ascending=False)
    print(f"{len(ok)} / {len(tab)} 个单元通过")
    print(ok.head(25)[["族", "头集", "阈值", "平滑", "TopN", "月末", "4相位均", "最差相位", "正年", "最差年", "换手", "IR"]].round(2).to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
