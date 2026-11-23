"""r2d 风格持续性 (工作项二「判断风格持续性」的验证部分, 版本 0.2.0 登记)。

输入: r2 的风格指数日收益。月频非重叠收益。回看窗口取 1/3/6/12/24/36 月六档 (看单调性, 不挑单点)。
(1) 时序: 各风格过去 k 月超额 → 未来 1 月超额的预测 (系数 t 值, 月频非重叠被解释变量)。
(2) 截面动量/反转: 每月持有过去 k 月超额最高 (或最低) 的那个风格, 次月超额。
(3) 状态持续时长: 12 月滚动超额符号的平均连续月数。
(4) 极端后的均值回归: 相对强弱 (两风格 36 月累计超额差) 处于历史极端分位时, 之后 12 月的走向。
"""
from __future__ import annotations

import json
from itertools import combinations
from pathlib import Path

import numpy as np
import pandas as pd

OUT = Path(__file__).resolve().parents[1] / "rounds" / "r2" / "results"
STYLES = ["lvd", "micro", "valq", "growth"]
CN = {"lvd": "低波红利", "micro": "小微", "valq": "价值", "growth": "成长"}
sd = pd.read_csv(OUT / "style_index_ret_daily.csv", index_col=0, parse_dates=True)
m = (1 + sd).groupby(pd.Grouper(freq="ME")).prod() - 1
ex = np.log1p(m[STYLES]).sub(np.log1p(m["bench"]), axis=0)          # 月度对数超额
K = [1, 3, 6, 12, 24, 36]


def t_of(x):
    x = pd.Series(x).dropna()
    return float(x.mean() / x.std() * np.sqrt(len(x)))


res = {"sample": [str(ex.index[0].date()), str(ex.index[-1].date()), int(len(ex))]}
# (1) 时序预测
ts = {}
for s in STYLES:
    row = {}
    for k in K:
        x = ex[s].rolling(k).sum().shift(1)
        d = pd.concat([ex[s].rename("y"), x.rename("x")], axis=1).dropna()
        b = np.polyfit(d.x, d.y, 1)[0]
        r = d.x.corr(d.y)
        row[f"{k}月"] = {"corr": round(float(r), 3), "t": round(float(r * np.sqrt((len(d) - 2) / (1 - r * r))), 2)}
    ts[CN[s]] = row
res["时序_过去k月超额对次月超额"] = ts
# (2) 截面动量 / 反转
xs = {}
series = {}
for k in K:
    past = ex.rolling(k).sum().shift(1).dropna()
    nxt = ex.reindex(past.index)
    win = pd.Series([nxt.at[d, past.loc[d].idxmax()] for d in past.index], index=past.index)
    lose = pd.Series([nxt.at[d, past.loc[d].idxmin()] for d in past.index], index=past.index)
    avg = nxt.mean(axis=1)
    xs[f"{k}月"] = {"持有最强风格_年化超额pct": round(float(win.mean() * 1200), 2), "持有最弱风格_年化超额pct": round(float(lose.mean() * 1200), 2),
                   "四风格等权_年化超额pct": round(float(avg.mean() * 1200), 2),
                   "强减弱_年化pct": round(float((win - lose).mean() * 1200), 2), "强减弱_t": round(t_of(win - lose), 2),
                   "强减等权_t": round(t_of(win - avg), 2),
                   "强减弱_前半段": round(float((win - lose).loc[:"2017"].mean() * 1200), 2), "强减弱_后半段": round(float((win - lose).loc["2018":].mean() * 1200), 2),
                   "换手_最强风格切换频率": round(float((past.idxmax(axis=1) != past.idxmax(axis=1).shift(1)).mean()), 3)}
    series[f"mom{k}"] = win
res["截面_持有过去k月最强或最弱风格"] = xs
pd.DataFrame(series).assign(ew=ex.mean(axis=1)).to_csv(OUT / "r2d_style_momentum_monthly.csv", encoding="utf-8")
# (3) 状态持续时长
dur = {}
r12 = ex.rolling(12).sum().dropna()
for s in STYLES:
    sg = np.sign(r12[s])
    runs = (sg != sg.shift()).cumsum()
    lens = sg.groupby(runs).size()
    dur[CN[s]] = {"平均连续月数": round(float(lens.mean()), 1), "中位": float(lens.median()), "最长": int(lens.max()), "切换次数": int(len(lens) - 1),
                  "占优月份占比": round(float((sg > 0).mean()), 3)}
res["状态持续_12月滚动超额符号"] = dur
lead = r12.idxmax(axis=1)
runs = (lead != lead.shift()).cumsum()
res["领先风格持续"] = {"平均连续月数": round(float(lead.groupby(runs).size().mean()), 1), "各风格领先月份占比": lead.map(CN).value_counts(normalize=True).round(3).to_dict()}
# (4) 两两相对强弱的极端与回归
pairs = {}
for a, b in combinations(STYLES, 2):
    rel = (ex[a] - ex[b])
    z = rel.rolling(36).sum()
    pct = z.expanding(min_periods=60).rank(pct=True)                 # 只用当时已知的历史定分位
    fwd = rel.rolling(12).sum().shift(-12)
    d = pd.concat([pct.rename("p"), fwd.rename("f")], axis=1).dropna()
    hi, lo, mid = d[d.p >= 0.9].f, d[d.p <= 0.1].f, d[(d.p > 0.1) & (d.p < 0.9)].f
    pairs[f"{CN[a]}−{CN[b]}"] = {"极强后12月_均值pct": round(float(hi.mean() * 100), 1) if len(hi) else None, "极强样本月数": int(len(hi)),
                                "极弱后12月_均值pct": round(float(lo.mean() * 100), 1) if len(lo) else None, "极弱样本月数": int(len(lo)),
                                "中间_均值pct": round(float(mid.mean() * 100), 1), "corr(36月相对强弱, 后12月)": round(float(z.corr(fwd)), 2)}
res["相对强弱_36月极端后12月"] = pairs
(OUT / "r2d_summary.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
for k, v in res.items():
    print(f"\n== {k} ==")
    if isinstance(v, dict):
        for a, b in v.items():
            print(" ", a, json.dumps(b, ensure_ascii=False))
    else:
        print(" ", v)
