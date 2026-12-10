"""第四十八轮 (SPEC.4.92): 主导风格与体感主流风格对照 —— 纯诊断。
一 逐年超额: 公开风格指数 (体感参照) 与我方六条风格指数 对中证全指; 二 我方指数与对应公开指数的月度超额相关;
三 测度滞后: 截面法 156 周 t、过去 12 个月超额最高 与 当年超额最高 逐年对照。输出 live/rounds/r48/results/。
用法 (项目根目录): STYLE_LIVE=1 PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r48_felt_style_recon.py"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from quant_core.matrix import MatrixAdapter

HERE = Path(__file__).resolve().parent; PROJ = HERE.parent
OUT = PROJ / "live" / "rounds" / "r48" / "results"; OUT.mkdir(parents=True, exist_ok=True)
STY = ["lvd", "micro", "valq", "growth", "nation", "big"]; CN = dict(zip(STY, ["低波红利", "小微", "价值", "成长", "国家", "大市值"]))
CUR = pd.read_csv(HERE.parents[1] / "style_index_monitor" / "live" / "rounds" / "r13" / "results" / "style_index_ret_daily.csv", index_col=0, parse_dates=True)

a = MatrixAdapter()
RQ = a.get_matrix("ricequant_cn_eq_index_quote_1d_close"); WD = a.get_matrix("wind_cn_eq_index_1d_s_dq_close")
for M in (RQ, WD):
    if isinstance(M.index, pd.MultiIndex):
        M.index = M.index.get_level_values(-1)
# 公开指数: (名称, 来源, 代码, 风格, 是否全收益)
PUB = [("中证2000", RQ, "932000.INDX", "小微", False), ("万得微盘股", WD, "8841431.WI", "小微", False), ("中证1000", RQ, "H00852.INDX", "小微", True),
       ("国证成长", RQ, "399370.XSHE", "成长", False), ("沪深300成长", RQ, "H00918.INDX", "成长", True), ("创业板指", RQ, "399006.XSHE", "成长", False),
       ("国证价值", RQ, "399371.XSHE", "价值", False), ("沪深300价值", RQ, "H00919.INDX", "价值", True),
       ("中证红利", RQ, "H00922.INDX", "低波红利", True), ("红利低波", RQ, "H20269.INDX", "低波红利", True),
       ("上证50", RQ, "H00016.INDX", "大市值", True)]
B_TR, B_PX = RQ["H00985.INDX"].dropna(), RQ["000985.XSHG"].dropna()
NAV = {n: M[c].dropna() for n, M, c, _, _ in PUB}
TR = {n: tr for n, _, _, _, tr in PUB}
OURNAV = (1 + CUR[STY + ["bench"]].fillna(0)).cumprod()
assert (OURNAV["bench"].pct_change().dropna() - B_TR.pct_change().reindex(OURNAV.index).dropna()).abs().max() < 1e-6   # 我方基准 = 中证全指全收益


def period_rel(nav: pd.Series, bench: pd.Series, freq: str) -> pd.Series:
    idx = nav.index.intersection(bench.index)
    n, b = nav.reindex(idx).groupby(pd.Grouper(freq=freq)).last(), bench.reindex(idx).groupby(pd.Grouper(freq=freq)).last()
    first = (n.index > idx[0])                                          # 首个不完整期丢掉
    return (np.log(n) - np.log(b)).diff()[first].dropna()


YR = {}
for n in NAV:
    YR[n] = period_rel(NAV[n], B_TR if TR[n] else B_PX, "YE")
for s in STY:
    YR[f"我方·{CN[s]}"] = period_rel(OURNAV[s], OURNAV["bench"], "YE")
Y = pd.DataFrame(YR); Y.index = Y.index.year; Y = Y.loc[2013:]
Y.to_csv(OUT / "yearly_excess.csv", encoding="utf-8-sig")

MO = {n: period_rel(NAV[n], B_TR if TR[n] else B_PX, "ME") for n in NAV}
MO.update({f"我方·{CN[s]}": period_rel(OURNAV[s], OURNAV["bench"], "ME") for s in STY})
MO = pd.DataFrame(MO).loc["2013":]
MO.to_csv(OUT / "monthly_excess.csv", encoding="utf-8-sig")

# 二 定义对照
COR = []
for n, _, _, st, _ in PUB:
    our = f"我方·{st}"; x = MO[[n, our]].dropna()
    by = x.groupby(x.index.year).apply(lambda g: g[n].corr(g[our]))
    COR.append({"风格": st, "公开指数": n, "全期月度超额相关": x[n].corr(x[our]), "逐年最低": by.min(), "逐年最低年份": int(by.idxmin()),
                "公开指数年化超额": float(x[n].mean() * 12), "我方年化超额": float(x[our].mean() * 12), "月数": len(x)})
COR = pd.DataFrame(COR); COR.to_csv(OUT / "definition_corr.csv", index=False, encoding="utf-8-sig")

# 三 测度滞后
OUR = Y[[f"我方·{CN[s]}" for s in STY]]
win_our = OUR.idxmax(axis=1).str.replace("我方·", "")
pubY = Y[[n for n in NAV]]
win_pub = pubY.apply(lambda r: r.dropna().idxmax() if r.notna().any() else None, axis=1)
win_pub_sty = win_pub.map({n: st for n, _, _, st, _ in PUB})
D46 = pd.read_csv(PROJ / "live" / "rounds" / "r46" / "results" / "dominant_by_method.csv", index_col=0, parse_dates=True)
mode = lambda s: s.groupby(s.index.year).agg(lambda g: "、".join(f"{k}{v}" for k, v in g.value_counts().items()))  # noqa: E731
OM = MO[[f"我方·{CN[s]}" for s in STY]]
past12 = OM.rolling(12).sum().idxmax(axis=1).str.replace("我方·", "")
past12 = past12[OM.rolling(12).sum().notna().all(1)]
agree = {}
for lab, ser in {"截面法联合156周": D46["截面法(风格收益t最大)"], "截面法单独156周": D46["截面法·单风格回归(补充)"], "过去12个月超额最高": past12,
                 "对中证全指单风格解释度(内部)": D46["单风格解释度法·中证全指全收益"]}.items():
    yy = ser.index.year
    agree[lab] = float((ser.to_numpy() == win_our.reindex(yy).to_numpy()).mean())
TAB = pd.DataFrame({"公开指数当年最强": win_pub + "(" + win_pub_sty.fillna("") + ")", "我方指数当年最强": win_our,
                    "截面法联合156周(年内月数)": mode(D46["截面法(风格收益t最大)"]), "截面法单独156周": mode(D46["截面法·单风格回归(补充)"]),
                    "过去12个月最强": mode(past12)}).loc[2013:]
TAB.to_csv(OUT / "yearly_winner_table.csv", encoding="utf-8-sig")
SUMM = {"逐月与当年最强一致率": agree, "定义对照": COR.round(3).to_dict("records")}
(OUT / "r48_summary.json").write_text(json.dumps(SUMM, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
pd.set_option("display.width", 260); pd.set_option("display.max_columns", 30)
print((Y * 100).round(1).to_string()); print(TAB.to_string()); print(COR.round(3).to_string()); print(agree)
