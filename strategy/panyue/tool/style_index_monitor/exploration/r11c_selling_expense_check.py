"""r11 之三 (描述性, 回答用户 2026-11-23 的追问): 销售费用率单独叠加在「纠错 + 归属复核」之上是什么效果、它改变了价值成分的什么;
金融业不参与这一条在有了销售费用率之后还有没有额外作用。复用 r11b 的全部口径 (导入即重跑规则链)。"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import r11b_value_candidates as R  # noqa: E402
import r11_value_diagnosis as D  # noqa: E402  (只取行业名称表)

L, E, K0, T, sig, U, MV, ind = R.L, R.E, R.K0, R.T, R.sig, R.U, R.MV, R.ind
VERS = {"现行采用版": "0 现行采用版", "纠错+归属复核": "3 归属复核后的池", "纠错+归属复核+销售费用率": "参考A 归属复核 + 销售费用率",
        "再加金融业不参与": "参考C 金融业不参与 + 归属复核 + 销售费用率"}
OUT = R.OUT
for nm, key in VERS.items():
    R.SERIES[key]["score"].astype("float32").to_parquet(OUT / f"style_score_valq__{nm}.parquet")
    R.SERIES[key]["weights"].round(4).to_csv(OUT / f"valq_weights__{nm}.csv", encoding="utf-8")
bm_m = E.bench_m
others = pd.read_csv(R.SRC / "style_index_ret_daily.csv", index_col=0, parse_dates=True)
ex_o = E._period(others[["lvd", "micro", "growth"]], "ME").sub(bm_m, axis=0).loc["2013-01":]
idx_m = E.idx_m
size_ex = (idx_m["000300.XSHG"] - idx_m["000852.XSHG"]).loc["2013-01":]                # 大盘减小盘: 沪深300 − 中证1000
ind_ex = {n: (idx_m[f"{c}.INDX"] - bm_m).loc["2013-01":] for c, n in ((801120, "食品饮料"), (801110, "家用电器"), (801150, "医药生物"), (801780, "银行"))}
cons_ex = (idx_m["000932.XSHG"] - bm_m).loc["2013-01":]
rows, comp_rows = [], {}
for nm, key in VERS.items():
    V = R.SERIES[key]["score"]
    picks = E.picks(V.iloc[K0:])
    pct, comp, n_fin = [], [], []
    for j, p in enumerate(picks):
        t = K0 + j
        w = np.sqrt(MV[t, p]); w = w / w.sum()
        rk = pd.Series(MV[t]).where(U[t]).rank(pct=True).values
        pct.append(float((rk[p] * w).sum()))
        comp.append(pd.Series(w).groupby(ind[t, p]).sum())
    comp = pd.DataFrame(comp).fillna(0.0).mean().sort_values(ascending=False)
    comp_rows[nm] = "、".join(f"{D.SW.get(int(c), c)} {v * 100:.0f}%" for c, v in comp.head(7).items())
    ex = (E._period(R.SERIES[key]["idx"], "ME") - bm_m).loc["2013-01":]
    wts = R.SERIES[key]["weights"]
    r = {"版本": nm, "成分的市值分位(加权均值)": np.mean(pct), "与「大盘减小盘」的月相关": ex.corr(size_ex), "与中证消费": ex.corr(cons_ex),
         **{f"与{n}指数": ex.corr(v) for n, v in ind_ex.items()}, "与低波红利": ex.corr(ex_o["lvd"]), "与高波低流": ex.corr(ex_o["micro"]), "与成长": ex.corr(ex_o["growth"]),
         "销售费用率的权重(样本外均值)": float(wts["销售费用率"].iloc[K0:].mean()) if "销售费用率" in wts else np.nan,
         "销售费用率的权重(最近12月)": float(wts["销售费用率"].iloc[-12:].mean()) if "销售费用率" in wts else np.nan}
    # 控制「大盘减小盘」之后, 与中证消费 / 低波红利 的偏相关
    def partial(a, b, c):
        d = pd.concat([a, b, c], axis=1).dropna(); x, y, z = d.iloc[:, 0], d.iloc[:, 1], d.iloc[:, 2]
        rx = x - np.polyval(np.polyfit(z, x, 1), z); ry = y - np.polyval(np.polyfit(z, y, 1), z)
        return float(np.corrcoef(rx, ry)[0, 1])
    r["剔除大小盘后: 与中证消费"] = partial(ex, cons_ex, size_ex); r["剔除大小盘后: 与低波红利"] = partial(ex, ex_o["lvd"], size_ex)
    rows.append(r)
TAB = pd.DataFrame(rows).set_index("版本")
TAB.round(3).to_csv(OUT / "selling_expense_check.csv", encoding="utf-8")
chain = pd.read_csv(OUT / "value_candidates_chain.csv").set_index("版本")
cols = ["特征个数", "价值单独解释比例%", "价值独有贡献%", "价值与其余风格月超额相关(最大绝对值)", "截面解释力比", "宽基", "行业", "阶段命中", "价值里金融业占比%", "价值里消费类占比%", "价值年化超额%", "价值超额最大回撤%"]
pd.set_option("display.width", 300); pd.set_option("display.max_columns", 40); pd.set_option("display.max_colwidth", 200)
print("\n[四个版本: 判据]\n", chain.loc[list(VERS.values()), cols].round(3).T.to_string())
print("\n[四个版本: 成分与相关]\n", TAB.round(2).T.to_string())
print("\n[前七大行业]"); [print(" ", k, "→", v) for k, v in comp_rows.items()]
# 销售费用率最高的行业 (得分的行业均值, 样本外)
z = R.zmat("V19", R.ALL)
m = pd.Series({D.SW.get(int(c), c): float(np.nanmean(z[K0:][(ind[K0:] == c) & U[K0:]])) for c in R.P["sw_codes"] if ((ind[K0:] == c) & U[K0:]).sum() > 500}).sort_values(ascending=False)
print("\n[销售费用率标准化得分的行业均值: 最高 6 / 最低 6]\n", m.round(2).iloc[list(range(6)) + list(range(-6, 0))].to_string())
print("DONE")
