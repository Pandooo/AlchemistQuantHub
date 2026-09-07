#!/usr/bin/env python3
"""净值与分组回测 (S&P 500 域) — 补 stage2_timing 系列缺的三件事:

  ① **绝对净值**: 策略日度 NAV 与 ^SP500TR 同图可比 (均为全收益口径)
  ② **相对净值**: NAV_策略 / NAV_基准 —— 相对强弱曲线, 走平即无超额, 上行才是真跑赢
  ③ **十分位分组回测**: 域内按分数升序分 10 组, 组内等权, 同一建仓/持有/费率口径 (千1.5, P13)
     单调性 ρ 按 **多相位** 报 —— 既往教训: 大盘池单一相位的分组曲线不是稳定统计量

输出 `nav_curves.parquet` (日度净值宽表) + `group_table.parquet` + `group_nav.parquet`。
"""
from __future__ import annotations
import sys, json, warnings
from pathlib import Path
warnings.filterwarnings("ignore")
import numpy as np, pandas as pd

HERE = Path("factor/panyue/us_abcm_research/exploration").resolve()
sys.path.insert(0, str(HERE))
from stage2_timing_eval import SP500Evaluator, PHASES     # noqa: E402
from stage2_timing_styleref import smooth, csrank          # noqa: E402
import ensemble_group_backtest as E                        # noqa: E402
import index_domain_backtest as IDB                        # noqa: E402
import multi_universe_backtest as MU                       # noqa: E402
from gild_vs_fmp_backtest import _wide                     # noqa: E402

BASE = HERE.parent / "rounds/r4/stage2_timing/r3_weekly"
OUT = HERE.parent / "rounds/r4/stage2_timing"


def main() -> int:
    ev = SP500Evaluator(BASE)
    X = ev.load_expo(BASE)
    kinds = np.array(["alpha" if "_a" in n else "risk" for n in ev.names])
    A = ev.close; dfA = pd.DataFrame(A, index=ev.dates); R = dfA.pct_change(fill_method=None)
    vol60 = R.rolling(60, min_periods=30).std().to_numpy()
    sp = _wide(IDB.BENCH_MATRIX)["^GSPC"].reindex(ev.dates, method="ffill"); ms = sp.pct_change()
    cov = R.rolling(252, min_periods=120).cov(ms).to_numpy()
    mv = ms.rolling(252, min_periods=120).var().to_numpy()[:, None]
    beta = np.divide(cov, mv, out=np.full_like(cov, np.nan), where=np.isfinite(mv) & (mv > 0))
    mc = pd.read_parquet(MU.SC / "panel_marketcap.parquet").reindex(index=ev.dates, columns=ev.symbols).to_numpy()
    size = np.log(np.where(mc > 0, mc, np.nan))
    for v in (vol60, beta, size): v[~ev.elig] = np.nan
    rk = {k: csrank(v, ev.elig) for k, v in (("vol", vol60), ("beta", beta), ("size", size))}

    srv = HERE.parent / "rounds/r3/results/stage1_serving/us_abcm_weekly_r3_ohlcv_ohlc4_ex_atri"
    raw, _ = E.load_ensemble_scores(serving_root=srv)
    raw.index = pd.DatetimeIndex(pd.to_datetime(raw.index)).normalize()
    raw = raw.reindex(index=ev.dates, columns=ev.symbols).to_numpy(); raw[~ev.elig] = np.nan
    cons = np.nansum(X[:, :, kinds == "alpha"] > 1.0, axis=2).astype("float64"); cons[~ev.elig] = np.nan

    S = {"③ 头一致性α>1 平滑63": smooth(cons, 63, ev.elig),
         "④ 头一致性α>1 平滑126": smooth(cons, 126, ev.elig),
         "⑥ raw 平滑147": smooth(raw, 147, ev.elig),
         "① 基线 Stage-1 raw": raw,
         "⑫ 纯风格 vol+beta+size": smooth(rk["vol"] + rk["beta"] + rk["size"], 126, ev.elig)}

    # ── ① ② 净值 ────────────────────────────────────────────────
    print("== 绝对净值 / 相对净值 (月末 Top20, 含千1.5) ==")
    curves = {}
    stats = []
    for name, sc in S.items():
        r = ev.run_phase(sc, "me", 20)
        nav = r["nav"]
        bm = ev.bench.reindex(nav.index, method="ffill"); bm = bm / bm.iloc[0]
        rel = nav / bm
        curves[name] = nav
        curves[name + " |相对"] = rel
        dd_abs = (nav / nav.cummax() - 1).min() * 100
        dd_rel = (rel / rel.cummax() - 1).min() * 100
        # 相对净值新高占比 (相对强弱是否持续)
        newhigh = float((rel >= rel.cummax() - 1e-12).mean())
        stats.append({"策略": name, "期末绝对净值": nav.iloc[-1], "期末相对净值": rel.iloc[-1],
                      "年化%": r["年化%"], "基准年化%": r["基准年化%"], "超额%": r["超额%"],
                      "绝对MDD%": dd_abs, "相对MDD%": dd_rel, "相对净值新高日占比": newhigh,
                      "Sharpe": r["Sharpe"], "IR": r["IR"]})
    curves["^SP500TR 基准"] = (lambda b: b / b.iloc[0])(ev.bench.reindex(curves["① 基线 Stage-1 raw"].index, method="ffill"))
    nav_df = pd.DataFrame(curves)
    nav_df.to_parquet(OUT / "nav_curves.parquet")
    st = pd.DataFrame(stats)
    print(st.round(3).to_string(index=False))
    print(f"\n净值轴: {nav_df.index[0].date()} → {nav_df.index[-1].date()} ({len(nav_df)} 日)")

    # ── ③ 十分位分组 ───────────────────────────────────────────
    print("\n== 十分位分组回测 (域内按分数升序 G01→G10, 组内等权, 千1.5) ==")
    rows, gnav = [], {}
    for name, sc in S.items():
        print(f"\n-- {name} --")
        for ph in PHASES:
            g = ev.run_groups(sc, ph, 10)
            gk = [f"G{i:02d}" for i in range(1, 11)]
            row = {"策略": name, "相位": str(ph), "单调性ρ": g["单调性ρ"],
                   "G10−G01": g["多空G10−G01"], "组均只数": g["组均只数"]}
            row.update({k: g["年化%"][k] for k in gk})
            row["EW"] = g["年化%"]["EW"]; row["BENCH"] = g["年化%"]["BENCH"]
            rows.append(row)
            if ph == "me":
                for k in gk + ["EW", "BENCH"]:
                    gnav[f"{name}|{k}"] = g["nav"][k]
            print(f"   相位 {str(ph):>3s}: ρ {g['单调性ρ']:+.2f}  G01 {g['年化%']['G01']:+7.2f}  "
                  f"G10 {g['年化%']['G10']:+7.2f}  G10−G01 {g['多空G10−G01']:+7.2f}  "
                  f"EW {g['年化%']['EW']:+6.2f}  组均 {g['组均只数']:.0f} 只")
    gt = pd.DataFrame(rows)
    gt.to_parquet(OUT / "group_table.parquet")
    pd.DataFrame(gnav).to_parquet(OUT / "group_nav.parquet")

    print("\n== 分组年化 % (月末相位) ==")
    me = gt[gt["相位"] == "me"].set_index("策略")
    print(me[[f"G{i:02d}" for i in range(1, 11)] + ["EW", "BENCH", "单调性ρ"]].round(2).to_string())
    print("\n== 单调性 ρ 跨相位 (行=策略, 列=相位) ==")
    print(gt.pivot(index="策略", columns="相位", values="单调性ρ").round(2).to_string())
    print("\n== G10−G01 年化价差 跨相位 ==")
    print(gt.pivot(index="策略", columns="相位", values="G10−G01").round(2).to_string())
    st.to_parquet(OUT / "nav_stats.parquet")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
