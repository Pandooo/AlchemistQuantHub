#!/usr/bin/env python3
"""us_abcm r6 —— 从「IC 稳定性」出发看收益转化: 多空组合 + 分组单调性。

## 为什么要有这个脚本 (用户 2026-09-09 纠正)

此前只按「20 组多头相对基准年化」判变体优劣, 据此把 r6 判负 —— **这是用一种未优化的
组合构造去否定模型层的改进**, 顺序错了。模型层的事实是:

    变体 A (标签对 log 市值取 OLS 残差): IC 0.0194 / **IC 胜率 0.5999**
    r3 基线:                            IC 0.0090 / **IC 胜率 0.5064** (≈ 抛硬币)

IC 稳定性是模型的基础; 先确认排序能力真实可靠, 再解决"怎么把它变成收益"。
纯多头只用了排序的**一端**, 而高 IC + 高胜率意味着**全截面单调性**好 —— 那正是
多空组合吃的东西。本脚本因此测三样:

  ① **多空组合** (最高分组 − 最低分组), 逐日收益差累乘。做空按 P13 同样计单边千 1.5。
  ② **分组单调性** —— 各组年化是否随分位递增 (Spearman ρ + 首末组差), 直接反映排序质量。
  ③ 逐年稳定性 —— 多空的年度胜率, 判断它是否比纯多头稳。

用法: python eval_r6_longshort.py [--years 2020-2025]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import spearmanr

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import eval_r6_diag2019 as EV  # noqa: E402

R3_VAR = "us_abcm_weekly_r3_ohlcv_ohlc4_ex_atri"
LIVE = ("A", "C", "E")
DESC = {"r3": "r3 基线", "A": "A 市值残差", "C": "C 事前波动率残差", "E": "E 未来波动率残差"}
DOMS = ["宽域(全可建模池)", "S&P500", "NDX100"]


def ls_nav(navs: dict, n_groups: int) -> pd.Series:
    """多空净值: 逐日 (多头收益 − 空头收益) 累乘。

    ★ 不能用 nav_long / nav_short —— 那是"多头除以空头"的比值曲线, 不是多空组合的净值。
    多空组合每日的收益是两端收益之**差**, 必须在收益层相减再累乘。
    两端的交易成本已各自含在 group_nav 里 (P13 单边千 1.5)。
    """
    lo = navs["G01"]
    hi = navs[f"G{n_groups:02d}"]
    r_hi = hi.pct_change().fillna(0.0)
    r_lo = lo.pct_change().fillna(0.0)
    return (1.0 + (r_hi - r_lo)).cumprod()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--years", default="2020-2025")
    a = ap.parse_args()
    lo, hi = (int(x) for x in a.years.split("-"))
    years = tuple(range(lo, hi + 1))

    sc = {v: EV.load_scores("r6", f"us_abcm_weekly_r6_label_{v}",
                            stage="stage1_serving", years=years) for v in LIVE}
    sc["r3"] = EV.load_scores("r3", R3_VAR, stage="stage1_serving", years=years)
    ref = sc["A"]
    for k in list(sc):
        sc[k] = sc[k].reindex(index=ref.index, columns=ref.columns)
    panel = EV.load_panel(ref.index, list(ref.columns))
    dates = ref.index

    rows, rows_y, rows_mono = [], [], []
    for dom_name in DOMS:
        dom = panel["doms"][dom_name]
        for v in ("r3", *LIVE):
            s = sc[v].to_numpy("float64")
            for ng in (10, 20):
                navs = EV.group_nav(s, panel["close"], dates, dom, ng)
                ls = ls_nav(navs, ng)
                rows.append({"域": dom_name, "变体": DESC[v], "分组数": ng,
                             "多空年化%": round(EV._ann(ls), 2),
                             "多空回撤%": round(EV._mdd(ls), 2),
                             "多头绝对年化%": round(EV._ann(navs[f"G{ng:02d}"]), 2),
                             "空头绝对年化%": round(EV._ann(navs["G01"]), 2)})
                if ng == 20:
                    # 分组单调性: 各组年化 vs 分位序号
                    anns = [EV._ann(navs[f"G{g+1:02d}"]) for g in range(ng)]
                    rho, p = spearmanr(np.arange(ng), anns)
                    rows_mono.append({"域": dom_name, "变体": DESC[v],
                                      "单调性ρ": round(float(rho), 3), "p值": round(float(p), 4),
                                      "首末组年化差%": round(anns[-1] - anns[0], 2),
                                      "最低组年化%": round(anns[0], 2),
                                      "最高组年化%": round(anns[-1], 2)})
                    # 逐年多空
                    for y in years:
                        ym = ls.index.year == y
                        if int(ym.sum()) < 30:
                            continue
                        sub = ls[ym] / ls[ym].iloc[0]
                        rows_y.append({"域": dom_name, "变体": DESC[v], "年": y,
                                       "多空年化%": round(EV._ann(sub), 2)})
            EV._log(f"  {dom_name:16s} {DESC[v]:14s} 20组多空 "
                    f"{rows[-1]['多空年化%']:+7.2f}% (回撤 {rows[-1]['多空回撤%']:+.2f}%) | "
                    f"单调性ρ={rows_mono[-1]['单调性ρ']:+.3f}")

    out = EV.RESEARCH / "rounds" / "r6" / "eval"
    out.mkdir(parents=True, exist_ok=True)
    tag = f"{years[0]}_{years[-1]}"
    t, tm, ty = pd.DataFrame(rows), pd.DataFrame(rows_mono), pd.DataFrame(rows_y)
    for name, df in (("longshort", t), ("monotonicity", tm), ("longshort_byyear", ty)):
        (out / f"{name}_{tag}.json").write_text(
            json.dumps(df.to_dict("records"), ensure_ascii=False, indent=2), encoding="utf-8")

    EV._log("\n【多空组合 (含双边千1.5)】\n" + t.to_string(index=False))
    EV._log("\n【分组单调性 (20 组; ρ→1 表示分数越高收益越高)】\n" + tm.to_string(index=False))
    piv = ty.pivot_table(index=["域", "变体"], columns="年", values="多空年化%")
    piv["年度胜率"] = (piv > 0).mean(axis=1).round(3)
    EV._log("\n【逐年多空年化% (20 组)】\n" + piv.to_string())
    EV._log(f"\n产物: {out}/longshort_{tag}.json · monotonicity_{tag}.json · longshort_byyear_{tag}.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
