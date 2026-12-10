"""第五十七轮「三段因果链」的图解 (描述性, 不改结论): 把「波动大 → 动得大 / 持有类别 → 押注方向 / 市场会不会大涨」拆成逐段的图。
数据全部来自 live/rounds/r57/results/panel.parquet (26 个样本 × 月, 第五十七轮已登记的口径), 不重算策略。
词表: 倾斜 = 持有过去 12 个月最强两个风格减六风格等权的组合; 高波动 = 倾斜 63 日波动高于它自己此前历史的中位数;
只持防守 = 两个持仓都是低波红利/价值/国家/大市值; 大跌/大涨 = 次月倾斜收益落在该样本最差/最好的 10%。
用法 (项目根目录): PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/viz_r57_causal_chain.py"""
from pathlib import Path

import matplotlib
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

matplotlib.rcParams["font.family"] = ["Hiragino Sans GB"]; matplotlib.rcParams["axes.unicode_minus"] = False
R = Path(__file__).resolve().parent.parent / "live" / "rounds" / "r57" / "results"
D = pd.read_parquet(R / "panel.parquet")
D["防守"] = D["进攻风格个数"] == 0
DEF, OFF, GREY, INK = "#d6452a", "#2a78d6", "#9aa6b5", "#33393f"
H = D[D["高波动"]]

fig = plt.figure(figsize=(14, 21))
gs = fig.add_gridspec(4, 2, hspace=0.5, wspace=0.25, top=0.955, bottom=0.03)
fig.suptitle("「波动大之后往哪走」的三段因果链 (26 个样本: 18 个投资域 + 8 种构造, 2011–2026 月度)", fontsize=15, x=0.06, ha="left", y=0.99)


def style(ax, title, sub):
    ax.set_title(title, loc="left", fontsize=12, fontweight="bold", color=INK, pad=22)
    ax.text(0, 1.015, sub, transform=ax.transAxes, fontsize=9.5, color="#5b636b", va="bottom")
    ax.grid(alpha=0.25); ax.spines[["top", "right"]].set_visible(False)


# ── 第一段: 波动越大, 下个月动得越大 ──
D["档"] = D.groupby("样本")["倾斜波动%"].transform(lambda s: pd.qcut(s.rank(method="first"), 5, labels=False))
Q = D.groupby("档").agg(幅度=("次月倾斜%", lambda s: s.abs().mean()), 大跌=("大跌", "mean"), 大涨=("大涨", "mean"))
lab = ["最平静", "较平静", "中间", "较大", "最大"]
ax = fig.add_subplot(gs[0, 0])
b = ax.bar(range(5), Q["幅度"], color=["#c9d3de", "#aab8c7", "#8a9db0", "#6a8299", "#4a6782"])
for i, v in enumerate(Q["幅度"]):
    ax.text(i, v + 0.05, f"{v:.1f}", ha="center", fontsize=10)
ax.set_xticks(range(5)); ax.set_xticklabels(lab); ax.set_xlabel("信号日的倾斜波动 (每个样本内按大小分五档)"); ax.set_ylabel("下个月倾斜收益的平均幅度 (绝对值), 个点")
style(ax, "第一段【稳定】波动越大, 下个月动得越大", "最平静一档平均动 1.4 个点, 最大一档 3.0 个点")
ax = fig.add_subplot(gs[0, 1]); x = np.arange(5)
ax.bar(x - 0.18, Q["大跌"] * 100, 0.36, color=DEF, alpha=0.85, label="大跌的月份占比")
ax.bar(x + 0.18, Q["大涨"] * 100, 0.36, color="#3a9a5b", alpha=0.85, label="大涨的月份占比")
ax.set_xticks(x); ax.set_xticklabels(lab); ax.set_xlabel("信号日的倾斜波动 (五档)"); ax.set_ylabel("%"); ax.legend(frameon=False, fontsize=9.5, loc="upper left")
style(ax, "……但只说明「动得大」, 不说明往哪动", "大跌和大涨一起变多: 最大一档 大跌 17% / 大涨 18%, 两边几乎一样")

# ── 第二段: 手里拿什么, 决定押哪个方向 ──
ax = fig.add_subplot(gs[1, 0])
bins = np.quantile(H["基准次月%"], np.linspace(0, 1, 11))
for k, col, name in ((True, DEF, "只持防守"), (False, OFF, "含进攻 (小微/成长)")):
    g = H[H["防守"] == k]
    ax.scatter(g["基准次月%"], g["次月倾斜%"], s=5, color=col, alpha=0.12, lw=0)
    c = pd.cut(g["基准次月%"], bins, include_lowest=True)
    m = g.groupby(c, observed=True).agg(x=("基准次月%", "mean"), y=("次月倾斜%", "mean"))
    ax.plot(m["x"], m["y"], color=col, lw=2.6, marker="o", ms=5, label=f"{name} (按市场涨跌分十档的平均)")
ax.axhline(0, color="#888", lw=0.8); ax.axvline(0, color="#888", lw=0.8)
ax.set_xlim(-20, 20); ax.set_ylim(-12, 12)
ax.set_xlabel("市场 (本样本基准) 下个月涨跌, %"); ax.set_ylabel("倾斜下个月收益, 个点"); ax.legend(frameon=False, fontsize=9, loc="upper left")
style(ax, "第二段【稳定】手里拿什么, 决定押哪个方向", "只看波动大的月份。红线向右下: 只持防守, 市场越涨它越亏; 蓝线向右上")
ax = fig.add_subplot(gs[1, 1])
M = {k: (H[(H["防守"] == k) & (H["基准次月%"] > 0)]["次月倾斜%"].mean(), H[(H["防守"] == k) & (H["基准次月%"] <= 0)]["次月倾斜%"].mean()) for k in (True, False)}
x = np.arange(2)
for i, (k, col, name) in enumerate(((True, DEF, "只持防守"), (False, OFF, "含进攻"))):
    for xx, v in zip(x + (i - 0.5) * 0.36, M[k]):
        ax.bar(xx, v, 0.36, color=col, label=name if xx == x[0] + (i - 0.5) * 0.36 else None)
        ax.text(xx, v + (0.06 if v >= 0 else -0.06), f"{v:+.2f}", ha="center", va="bottom" if v >= 0 else "top", fontsize=11)
ax.set_xticks(x); ax.set_xticklabels(["市场下个月涨", "市场下个月跌"], fontsize=11); ax.axhline(0, color="#888", lw=0.8); ax.set_ylim(-1.9, 1.6)
ax.set_ylabel("倾斜下个月平均收益, 个点"); ax.legend(frameon=False, fontsize=10)
style(ax, "同一件事的两根柱子: 只持防守 = 反着押市场", "市场涨时亏 1.47, 市场跌时只赚 0.77 —— 不对称, 所以「怕大涨」")

# ── 第三段: 市场会不会大涨, 事前看不出 ──
ax = fig.add_subplot(gs[2, 0])
grp = [("波动大 · 只持防守", H[H["防守"]]["基准次月%"], DEF), ("波动大 · 含进攻", H[~H["防守"]]["基准次月%"], OFF), ("其余月份", D[~D["高波动"]]["基准次月%"], GREY)]
bb = np.arange(-24, 25, 2)
for name, s, col in grp:
    ax.hist(s.clip(-24, 24), bins=bb, density=True, histtype="step", lw=2, color=col, label=f"{name}: 下个月上涨 {(s > 0).mean() * 100:.0f}%")
ax.axvline(0, color="#888", lw=0.8); ax.set_xlabel("市场 (本样本基准) 下个月涨跌, %"); ax.set_ylabel("月份分布 (密度)"); ax.set_ylim(0, 0.125); ax.legend(frameon=False, fontsize=9.5, loc="upper left")
style(ax, "第三段【不可预测】市场下个月会不会涨", "只持防守的月份, 市场上涨只占 47%, 和其余月份 (53%) 差不多 —— 事前没有「要反弹了」的信号")
ax = fig.add_subplot(gs[2, 1])
Y = H[H["防守"]].groupby(H[H["防守"]]["信号日"].dt.year).agg(y=("次月倾斜%", "mean"), n=("次月倾斜%", "size"), mk=("基准次月%", "mean"))
cols = [DEF if v < 0 else "#3a9a5b" for v in Y["y"]]
ax.bar(Y.index, Y["y"], color=cols)
for yr, r in Y.iterrows():
    ax.text(yr, max(r["y"], 0) + 0.12, f"{int(r['n'])}", ha="center", va="bottom", fontsize=8.5, color="#5b636b")
ax.axhline(0, color="#888", lw=0.8); ax.set_xticks(Y.index); ax.set_xticklabels([str(y)[2:] for y in Y.index])
ax.set_xlabel("年份 (柱上数字 = 该年「波动大且只持防守」的样本×月数)"); ax.set_ylabel("该状态下倾斜下个月平均收益, 个点")
style(ax, "所以「平均会不会亏」看碰上几次大反弹", "亏在 2014–15、2019、2021; 出现最多的 2017/18/24 年并不吃亏")

# ── 第四段: 为什么「25/26 一致」不算 25 份证据 ──
ax = fig.add_subplot(gs[3, 0])
W = D.pivot_table(index="信号日", columns="样本", values="次月倾斜%")
for c in W.columns:
    ax.plot(W.index, W[c].fillna(0).cumsum(), color=GREY, lw=0.8, alpha=0.6)
ax.plot(W.index, W.mean(axis=1).cumsum(), color=INK, lw=2.4, label="26 个样本的平均")
C = W.corr().to_numpy(); med = np.nanmedian(C[np.triu_indices_from(C, 1)])
ax.axhline(0, color="#888", lw=0.8); ax.set_ylabel("倾斜收益累计, 个点"); ax.legend(frameon=False, fontsize=9.5, loc="upper left")
style(ax, "26 个样本其实是同一段历史", f"每条灰线是一个样本的倾斜累计收益, 走势高度一致 (两两相关的中位数 {med:.2f})")
ax = fig.add_subplot(gs[3, 1])
m = H.groupby(["信号日", "防守"])["次月倾斜%"].mean().unstack(); diff = (m[True] - m[False]).dropna()
t = diff.mean() / diff.std() * np.sqrt(len(diff))
cum = diff.cumsum()
ax.plot(cum.index, cum, color=INK, lw=2.2, drawstyle="steps-post", marker="o", ms=2.5)
for a0, a1, txt in (("2015-01-01", "2015-12-31", "2015"), ("2019-01-01", "2019-12-31", "2019"), ("2021-01-01", "2023-12-31", "2021–23")):
    ax.axvspan(pd.Timestamp(a0), pd.Timestamp(a1), color=DEF, alpha=0.10)
    ax.text(pd.Timestamp(a0), cum.max() + 2, txt, fontsize=9, color=DEF)
ax.axhline(0, color="#888", lw=0.8); ax.set_ylim(cum.min() - 5, cum.max() + 6)
ax.set_ylabel("累计: 同一个月 只持防守的样本 减 含进攻的样本, 个点")
style(ax, "控制时间后, 差距不显著", f"同一个月里比较两类样本: 平均 {diff.mean():+.2f}, t {t:.2f}, 为负的月份 {(diff < 0).mean() * 100:.0f}%; 下跌集中在红色几段")

fig.text(0.06, 0.004, "结论: 稳定的是「受伤方式」(只持防守 → 市场大涨时受伤), 不是「平均会亏」。数据: 第五十七轮面板, 毛收益; 描述性, 不参与判据。", fontsize=10.5, color=INK)
out = R / "r57_causal_chain_explained.png"; fig.savefig(out, dpi=130, bbox_inches="tight"); print(out)
