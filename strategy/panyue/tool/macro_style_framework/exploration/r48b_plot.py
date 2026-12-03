"""第四十八轮作图: 我方六风格与公开风格指数的逐年超额热力图 (方框 = 用户所述体感), 各测度的逐月最强风格。
用法 (项目根目录): .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r48b_plot.py"""
from pathlib import Path

import matplotlib
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.patches import Patch, Rectangle

matplotlib.rcParams["font.family"] = ["Hiragino Sans GB"]; matplotlib.rcParams["axes.unicode_minus"] = False
P = Path(__file__).resolve().parent.parent / "live" / "rounds"; R = P / "r48" / "results"
Y = (pd.read_csv(R / "yearly_excess.csv", index_col=0) * 100).rename(columns=lambda c: c.replace("我方·", ""))
OUR = ["低波红利", "小微", "价值", "成长", "国家", "大市值"]
PUB = ["中证红利", "红利低波", "万得微盘股", "中证2000", "国证价值", "沪深300价值", "国证成长", "创业板指", "上证50"]
# 用户 2026-11-28 所述体感 (年份 → 风格)
FELT = {2014: ["小微", "成长"], 2015: ["小微", "成长"], 2016: ["价值", "国家"], 2017: ["价值", "国家"], 2018: ["价值"], 2019: ["价值"],
        2020: ["价值", "成长"], 2021: ["价值", "成长"], 2022: ["成长"], 2023: ["小微", "低波红利"], 2024: ["低波红利"], 2025: ["成长"], 2026: ["成长", "低波红利"]}
COL = {"低波红利": "#2a78d6", "小微": "#eb6834", "价值": "#1baf7a", "成长": "#eda100", "国家": "#8a5cd6", "大市值": "#5b6b7f"}

fig = plt.figure(figsize=(14, 12.5)); gs = fig.add_gridspec(3, 1, height_ratios=[1.25, 1.6, 1.0], hspace=0.38)
yrs = list(range(2014, 2027))


def heat(ax, cols, title, felt_map):
    M = Y.loc[yrs, cols].T
    ax.imshow(M.to_numpy(dtype=float), cmap="RdBu_r", vmin=-30, vmax=30, aspect="auto")
    for i, c in enumerate(cols):
        for j, y in enumerate(yrs):
            v = M.loc[c, y]
            if np.isfinite(v):
                ax.text(j, i, f"{v:+.0f}", ha="center", va="center", fontsize=8.5, color="white" if abs(v) > 20 else "#222")
            if felt_map(c) in FELT.get(y, []):
                ax.add_patch(Rectangle((j - 0.5, i - 0.5), 1, 1, fill=False, ec="#111", lw=2.0))
    ax.set_xticks(range(len(yrs)), [str(y) for y in yrs]); ax.set_yticks(range(len(cols)), cols)
    ax.set_title(title, fontsize=10.5, loc="left")


heat(fig.add_subplot(gs[0]), OUR, "我方六条风格指数 对中证全指全收益的当年超额 (%) —— 黑框 = 你说的体感主流风格 (2026 至 11-23)", lambda c: c)
PMAP = {"中证红利": "低波红利", "红利低波": "低波红利", "万得微盘股": "小微", "中证2000": "小微", "国证价值": "价值", "沪深300价值": "价值",
        "国证成长": "成长", "创业板指": "成长", "上证50": "大市值"}
heat(fig.add_subplot(gs[1]), PUB, "公开风格指数的当年超额 (%) —— 黑框 = 体感 (万得微盘至 2026-09-14; 国证、创业板、中证2000 为价格指数, 对中证全指价格指数)", lambda c: PMAP[c])

ax = fig.add_subplot(gs[2])
M = pd.read_csv(R / "monthly_excess.csv", index_col=0, parse_dates=True)
OM = M[[f"我方·{c}" for c in OUR]]; OM.columns = OUR
D46 = pd.read_csv(P / "r46" / "results" / "dominant_by_method.csv", index_col=0, parse_dates=True)
yrw = Y[OUR].idxmax(axis=1)
ROWS = [("当年超额最高 (事后, 即体感)", pd.Series([yrw.get(d.year) for d in OM.index], index=OM.index)),
        ("过去 3 个月超额最高", OM.rolling(3).sum().dropna().idxmax(axis=1)),
        ("过去 12 个月超额最高", OM.rolling(12).sum().dropna().idxmax(axis=1)),
        ("截面法 156 周 (联合)", D46["截面法(风格收益t最大)"]), ("截面法 156 周 (单独)", D46["截面法·单风格回归(补充)"]),
        ("对中证全指单风格解释度 (内部)", D46["单风格解释度法·中证全指全收益"])]
for j, (lab, s) in enumerate(ROWS):
    s = s[(s.index >= "2014-01-01")].dropna(); idx = s.index; nxt = list(idx[1:]) + [idx[-1] + pd.offsets.MonthEnd(1)]
    for a, b, v in zip(idx, nxt, s):
        ax.barh(len(ROWS) - 1 - j, (b - a).days, left=a, height=0.72, color=COL[v])
    ax.text(pd.Timestamp("2013-12-01"), len(ROWS) - 1 - j, lab, ha="right", va="center", fontsize=9)
ax.set_yticks([]); ax.spines[["left", "top", "right"]].set_visible(False); ax.set_xlim(pd.Timestamp("2014-01-01"), pd.Timestamp("2026-12-31"))
ax.legend(handles=[Patch(color=v, label=k) for k, v in COL.items()], ncol=6, loc="upper center", bbox_to_anchor=(0.5, 1.2), frameon=False, fontsize=9)
ax.set_title("各测度逐月判出的最强风格: 窗口越长越滞后, 156 周与体感几乎错开", fontsize=10.5, loc="left", pad=22)
fig.savefig(R / "r48_felt_style.png", dpi=150, bbox_inches="tight"); print(R / "r48_felt_style.png")
