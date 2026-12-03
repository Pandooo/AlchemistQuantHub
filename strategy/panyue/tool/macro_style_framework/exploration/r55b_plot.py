"""第五十五轮作图: 各域收力度增量的累计时序、崩盘斜率与收力度增量的 t、高波动组的大跌与大涨频率。
用法 (项目根目录): PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r55b_plot.py"""
import pickle
from pathlib import Path

import matplotlib
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

matplotlib.rcParams["font.family"] = ["Hiragino Sans GB"]; matplotlib.rcParams["axes.unicode_minus"] = False
R = Path(__file__).resolve().parent.parent / "live" / "rounds" / "r55" / "results"
RES = pd.read_csv(R / "domain_vol_slope.csv"); S = pickle.load(open(R / "series.pkl", "rb"))
MAIN = RES["域"].iloc[0]
RES["标签"] = RES["域"].replace({MAIN: "主线 (六风格指数)"})
# 高波动组的大跌 / 大涨频率
hb = []
for k, v in S.items():
    y = v["倾斜收益%"]; ng = 5 if len(y) >= 100 else 3; g = pd.qcut(v["倾斜波动%"].rank(method="first"), ng, labels=False)
    hb.append({"域": k, "大跌": float((y <= y.quantile(0.1))[g == ng - 1].mean() * 100), "大涨": float((y >= y.quantile(0.9))[g == ng - 1].mean() * 100)})
HB = pd.DataFrame(hb).set_index("域").reindex(RES["域"]); HB.index = RES["标签"]

fig = plt.figure(figsize=(13, 16)); gs = fig.add_gridspec(3, 2, height_ratios=[1.0, 1.15, 1.0], hspace=0.35, wspace=0.35)
ax = fig.add_subplot(gs[0, :])
for k, v in S.items():
    c = v["收力度−固定"].cumsum() * 100
    if k == MAIN:
        ax.plot(c.index, c, color="#d6452a", lw=2.4, label="主线 · 六风格指数", zorder=5)
    elif k in ("沪深300", "中证2000", "全市场"):
        ax.plot(c.index, c, lw=1.6, label=f"域 · {k}", color={"沪深300": "#2a78d6", "中证2000": "#3aa37a", "全市场": "#8a5cd6"}[k])
    else:
        ax.plot(c.index, c, color="#b8c0cc", lw=0.8)
ax.axhline(0, color="#999", lw=0.8); ax.grid(alpha=0.25); ax.legend(frameon=False, fontsize=9, loc="upper left"); ax.set_ylabel("累计, 个点")
ax.set_title("按波动收倾斜相对同平均力度固定倾斜的累计增量 (灰线 = 其余 15 个域)", loc="left", fontsize=11)
for j, (col, ttl, ref) in enumerate((("高减低 t", "崩盘斜率: 高波动组减低波动组的次月倾斜收益 t (负 = 高波动更差)", -2), ("收力度−固定 t", "收力度增量的 t (正 = 收力度更好)", 2))):
    ax = fig.add_subplot(gs[1, j]); d = RES.iloc[::-1]
    ax.barh(d["标签"], d[col], color=["#d6452a" if l.startswith("主线") else "#5b6b7f" for l in d["标签"]])
    ax.axvline(0, color="#999", lw=0.8); ax.axvline(ref, color="#111", ls="--", lw=0.9); ax.grid(alpha=0.25, axis="x"); ax.tick_params(axis="y", labelsize=9)
    ax.set_title(ttl, loc="left", fontsize=9.5)
ax = fig.add_subplot(gs[2, :]); x = np.arange(len(HB))
ax.bar(x - 0.2, HB["大跌"], 0.4, color="#d6452a", label="高波动组里 次月大跌 (该域最差 10%) 的频率")
ax.bar(x + 0.2, HB["大涨"], 0.4, color="#3aa37a", label="高波动组里 次月大涨 (该域最好 10%) 的频率")
ax.axhline(10, color="#111", ls="--", lw=0.9); ax.set_xticks(x); ax.set_xticklabels(HB.index, rotation=45, ha="right", fontsize=9)
ax.grid(alpha=0.25, axis="y"); ax.legend(frameon=False, fontsize=9, loc="upper right"); ax.set_ylabel("%")
ax.set_title("倾斜波动高时: 大跌和大涨都更多 (波动预测的是幅度); 只有大跌明显多于大涨的域, 收力度才多赚", loc="left", fontsize=11)
fig.savefig(R / "r55_domain_vol_slope.png", dpi=150, bbox_inches="tight"); print(R / "r55_domain_vol_slope.png")
