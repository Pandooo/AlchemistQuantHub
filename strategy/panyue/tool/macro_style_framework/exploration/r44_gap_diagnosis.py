"""第四十四轮 (SPEC.4.84): 内部方法在我方复刻失败的差距拆解 —— 纯描述性诊断。
一 逐年池子增量; 二 按当月主导风格分组; 三 强制单一风格池 (六个风格各一次)。配置 = 第四十轮「内部原样」。
用法: STYLE_LIVE=1 PYTHONPATH=.:strategy/panyue/tool/style_index_monitor/exploration .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r44_gap_diagnosis.py"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eval_lib as EV  # noqa: E402
import r40_internal_diff_ablation as A  # noqa: E402
from r17_lib import CN, PL, STY  # noqa: E402

OUT = PL.ROUNDS / "r44" / "results"; OUT.mkdir(parents=True, exist_ok=True)
DOMS = ["全市场", "沪深300", "中证500", "中证800", "中证1000", "中证2000"]
INT = A.INTERNAL
for s in STY:                                                     # 强制单一风格池
    A.DOM[f"强制{s}"] = {t: {s: 1.0} for t in A.DOM["单风格"]}


def mdiff(a, b):
    return (np.log1p(a) - np.log1p(b)).dropna()


R, Y, G, NETS = [], [], [], {}
domseq = pd.Series({A.sig[t]: "、".join(CN[s] for s in v) for t, v in A.DOM["单风格"].items()})
for dom in DOMS:
    for key in ["单风格"] + [f"强制{s}" for s in STY]:
        a, b = A.backtest(INT | {"主导": key}, dom); x = mdiff(a, b); NETS[(dom, key)] = (a, b)
        lab = "内部原样 (主导风格逐月定)" if key == "单风格" else f"强制·{CN[key[2:]]}"
        R.append({"域": dom, "池子": lab, "每年%": x.mean() * 1200, "NW t": EV.nw_t(x), "月数": len(x),
                  "前段%": x[x.index < EV.H2].mean() * 1200, "后段%": x[x.index >= EV.H2].mean() * 1200})
        for yr, v in x.groupby(x.index.year):
            Y.append({"域": dom, "池子": lab, "年": yr, "每年%": v.mean() * 1200, "月数": len(v)})
        if key == "单风格":
            for st, v in x.groupby(domseq.reindex(x.index).values):
                G.append({"域": dom, "当月主导风格": st, "月数": len(v), "月均增量(个点)": v.mean() * 100, "合计贡献(个点/年)": v.sum() * 1200 / len(x)})
    print("域", dom, flush=True)

TR_, TY, TG = pd.DataFrame(R), pd.DataFrame(Y), pd.DataFrame(G)
TR_.round(3).to_csv(OUT / "forced_style_pools.csv", index=False, encoding="utf-8")
TY.round(3).to_csv(OUT / "yearly_pool_increment.csv", index=False, encoding="utf-8")
TG.round(3).to_csv(OUT / "by_dominant_style.csv", index=False, encoding="utf-8")
domseq.to_csv(OUT / "dominant_style_monthly.csv", header=["主导风格"], encoding="utf-8")
pd.to_pickle(NETS, OUT / "r44_nets.pkl")
pd.set_option("display.width", 250); pd.set_option("display.max_columns", 30)
print(TR_.pivot(index="池子", columns="域", values="每年%").round(2).to_string())
print(TR_.pivot(index="池子", columns="域", values="NW t").round(2).to_string())
print(TY.pivot_table(index=["池子", "年"], columns="域", values="每年%").round(1).loc["内部原样 (主导风格逐月定)"].to_string())
print(TY[TY["域"] == "全市场"].pivot(index="年", columns="池子", values="每年%").round(1).to_string())
print(TG.round(2).to_string())
print(domseq.groupby(domseq.index.year).agg(lambda s: s.value_counts().to_dict()).to_string())
(OUT / "r44_summary.json").write_text(json.dumps({"强制池": TR_.round(3).to_dict("records"), "按主导风格": TG.round(3).to_dict("records")}, ensure_ascii=False, indent=1), encoding="utf-8")
print("DONE")
