#!/usr/bin/env python3
"""一致性因子改用 **96 个 alpha 头** (r3 daily 48 + r3 weekly 48), 用户 2026-09-07 指定。

现役 ③ 只用 weekly 的 48 个 alpha 头; 本脚本扩到 daily+weekly 合计 96 个 alpha 头 (risk 头一律不纳入)。
一致性因子 = 逐日截面数「有多少个 alpha 头把该股放在 expo > 阈值 的位置」, 再取 M 日均值。

指标只报四项 (用户口径): 因子 IC 均值 / IC 胜率 / 10 组多头年化+MDD / 20 组多头相对年化+相对MDD。
月末调仓, T0 信号 / T+1 收盘建仓, 组内等权, 单边千 1.5 (P13), S&P500 PIT 域。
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

ROOT = HERE.parent / "rounds/r4/stage2_timing"
THS = (0.5, 0.75, 1.0, 1.25, 1.5)
MS = (0, 21, 63, 126)


def mdd(nav): return float((nav / nav.cummax() - 1).min() * 100)
def ann(nav):
    yrs = (nav.index[-1] - nav.index[0]).days / 365.25
    return float((nav.iloc[-1] ** (1 / yrs) - 1) * 100)


def main() -> int:
    ev = SP500Evaluator(ROOT / "r3_weekly")
    meta_w = json.loads((ROOT / "r3_weekly/meta.json").read_text())
    meta_d = json.loads((ROOT / "r3_daily/meta.json").read_text())
    aw = np.array(["_a" in n for n in meta_w["names"]])
    ad = np.array(["_a" in n for n in meta_d["names"]])
    Xw = np.load(ROOT / "r3_weekly/expo.npy")[:, :, aw]      # weekly 48 alpha
    Xd = np.load(ROOT / "r3_daily/expo.npy")[:, :, ad]       # daily  48 alpha
    print(f"[a96] weekly alpha {Xw.shape[2]} + daily alpha {Xd.shape[2]} = {Xw.shape[2]+Xd.shape[2]} 头 (risk 全部排除)")
    SETS = {"alpha48 weekly (现役③)": Xw, "alpha48 daily": Xd,
            "★ alpha96 daily+weekly": np.concatenate([Xd, Xw], axis=2)}

    A = ev.close; T = ev.T
    fwd = np.full_like(A, np.nan)
    with np.errstate(invalid="ignore", divide="ignore"):
        fwd[:T - 21] = A[21:] / A[1:T - 20] - 1.0
    fwd[~ev.elig] = np.nan

    def ic_stats(sc):
        ics = []
        for t in range(T):
            m = ev.elig[t] & np.isfinite(sc[t]) & np.isfinite(fwd[t])
            if m.sum() < 60: continue
            ics.append(np.corrcoef(rankdata(sc[t][m]), rankdata(fwd[t][m]))[0, 1])
        a = np.asarray(ics)
        return float(np.nanmean(a)), float(np.nanmean(a > 0))

    def evaluate(sc):
        icm, icw = ic_stats(sc)
        g10 = ev.run_groups(sc, "me", 10); g20 = ev.run_groups(sc, "me", 20)
        n10 = g10["nav"]["G10"]; n20 = g20["nav"]["G20"]; bm = g20["nav"]["BENCH"]
        return {"IC均值": icm, "IC胜率": icw,
                "10组多头年化%": ann(n10), "10组多头MDD%": mdd(n10),
                "20组多头相对年化%": ann(n20) - ann(bm), "20组多头相对MDD%": mdd(n20 / bm),
                "_bench": ann(bm), "_ew": ann(g10["nav"]["EW"]),
                "_n10": g10["组均只数"], "_n20": g20["组均只数"]}

    rows = []
    for sname, Xs in SETS.items():
        for th in THS:
            cnt = np.nansum(Xs > th, axis=2).astype("float64")
            nh = np.isfinite(Xs).sum(axis=2)
            cnt[(~ev.elig) | (nh < 8)] = np.nan
            for M in MS:
                sc = cnt if M == 0 else pd.DataFrame(cnt).rolling(M, min_periods=max(1, M // 3)).mean().to_numpy()
                if M > 0: sc[~ev.elig] = np.nan
                r = {"头集": sname, "阈值": th, "M": M, **evaluate(sc)}
                rows.append(r)
            print(f"  {sname:<24s} th={th:<5g} 完成 "
                  f"(最好 20组相对年化 {max(x['20组多头相对年化%'] for x in rows if x['头集']==sname and x['阈值']==th):+.2f}%)")
    tab = pd.DataFrame(rows)
    tab.to_parquet(ROOT / "alpha96_consistency.parquet")
    cols = ["头集", "阈值", "M", "IC均值", "IC胜率", "10组多头年化%", "10组多头MDD%",
            "20组多头相对年化%", "20组多头相对MDD%"]
    print("\n" + "=" * 118)
    print("== 一致性因子 · 头集对比 (S&P500 域, 月末调仓, 千1.5) ==")
    print(f"基准 ^SP500TR 年化 {rows[0]['_bench']:.2f}% · 域内等权 {rows[0]['_ew']:.2f}% · "
          f"10 组每组约 {rows[0]['_n10']:.0f} 只 · 20 组每组约 {rows[0]['_n20']:.0f} 只")
    print("\n-- 现役参数点 (阈值 1.0) 三头集直接对比 --")
    print(tab[tab["阈值"] == 1.0][cols].round(4).to_string(index=False))
    print("\n-- alpha96 全参数网格 --")
    print(tab[tab["头集"].str.startswith("★")][cols].round(4).to_string(index=False))
    print("\n-- 各头集最好 (按 20 组多头相对年化) --")
    best = tab.loc[tab.groupby("头集")["20组多头相对年化%"].idxmax()]
    print(best[cols].round(4).to_string(index=False))
    print("\n-- 全表 按 IC 均值 前 10 --")
    print(tab.sort_values("IC均值", ascending=False).head(10)[cols].round(4).to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
