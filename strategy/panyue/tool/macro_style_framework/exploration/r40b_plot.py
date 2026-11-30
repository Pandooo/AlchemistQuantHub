"""第四十轮作图: 读 r40_nets.pkl。
用法: .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r40b_plot.py"""
from pathlib import Path

import matplotlib
import numpy as np
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

R = Path(__file__).resolve().parents[1] / "live" / "rounds" / "r40"
z = pd.read_pickle(R / "results" / "r40_nets.pkl"); N, T2, INTD = z["NETS"], z["TAB2"], z["INTD"]
plt.rcParams["font.sans-serif"] = ["Hiragino Sans GB", "Arial Unicode MS"]; plt.rcParams["axes.unicode_minus"] = False
fig = plt.figure(figsize=(14, 12)); gs = fig.add_gridspec(2, 2, height_ratios=[1.1, 1])
ax = fig.add_subplot(gs[0, :])
for nm, c, lw in (("我的口径", "#d1495b", 2.2), ("单项·一 主导风格→单风格解释度", "#2a78d6", 1.6), ("内部原样 (窗口 t−1)", "#1baf7a", 2.0)):
    a, b = N[nm]; x = (np.log1p(a) - np.log1p(b)).fillna(0).cumsum()
    ax.plot(x.index, np.exp(x.values), color=c, lw=lw, label=f"{nm.replace('−', '-')}  年化 {z['TAB1'].loc[nm, '池子增量%']:+.1f} 个点 (t {z['TAB1'].loc[nm, '池子增量t']:+.2f})")
ax.axhline(1, color="#9aa3ad", lw=0.8); ax.grid(alpha=0.25); ax.legend(frameon=False, fontsize=10, loc="lower left")
ax.set_title("全市场: 池内选 ÷ 不加池 的累计净值 (向上 = 风格池有用; 扣费后)", loc="left", fontsize=12)

ax = fig.add_subplot(gs[1, 0]); t1 = z["TAB1"]["池子增量%"].iloc[::-1]
cols = ["#d1495b" if k == "我的口径" else ("#1baf7a" if k.startswith("内部") else ("#2a78d6" if k.startswith("单项") else "#9aa3ad")) for k in t1.index]
ax.barh(range(len(t1)), t1.values, color=cols); ax.set_yticks(range(len(t1))); ax.set_yticklabels([k.replace("−", "-") for k in t1.index], fontsize=9)
for i, v in enumerate(t1.values):
    ax.text(v + (0.2 if v >= 0 else -0.2), i, f"{v:+.1f}", va="center", ha="left" if v >= 0 else "right", fontsize=8)
ax.axvline(0, color="#5b6b7f", lw=0.8); ax.axvline(3.0, color="#eda100", ls="--", lw=1.2); ax.text(3.1, len(t1) - 0.6, "内部 +3.0", color="#b07800", fontsize=9)
ax.set_xlim(-11, 6); ax.grid(axis="x", alpha=0.25); ax.set_title("全市场池子增量 (年化百分点): 单项消融与累计路径", loc="left", fontsize=12)

ax = fig.add_subplot(gs[1, 1]); s = T2[T2["配置"] == "内部原样 (窗口 t−1)"].set_index("域")
INTD = INTD.reindex(s.index)
ax.scatter(INTD["无风格筛选"], s["不加池超额%"], color="#2a78d6", s=36, label="不加池 (只有综合因子)")
ax.scatter(INTD["风格池增强"], s["池内超额%"], color="#d1495b", s=36, marker="^", label="风格池内")
lo, hi = -5, 30; ax.plot([lo, hi], [lo, hi], color="#9aa3ad", lw=0.8, ls="--")
for dm in ("全市场", "沪深300", "军工", "红利", "中证2000"):
    ax.annotate(dm, (INTD.loc[dm, "风格池增强"], s.loc[dm, "池内超额%"]), fontsize=8, color="#d1495b", xytext=(3, -9), textcoords="offset points")
ax.set_xlim(lo, hi); ax.set_ylim(lo, hi); ax.grid(alpha=0.25); ax.legend(frameon=False, fontsize=9, loc="upper left")
ax.set_xlabel("内部结果: 年化超额 (个点)"); ax.set_ylabel("我方按内部原样复刻: 年化超额 (个点)")
ax.set_title("18 个域: 综合因子对得上, 风格池对不上", loc="left", fontsize=12)
fig.suptitle("第四十轮: 主导风格池轮动与内部实现的差异消融 (信号 2015-02 至 2026-06)", fontsize=14, x=0.01, ha="left")
fig.tight_layout(rect=(0, 0, 1, 0.97)); fig.savefig(R / "results" / "r40_ablation.png", dpi=100)
d = pd.DataFrame({"内部·不加池": INTD["无风格筛选"], "复刻·不加池": s["不加池超额%"], "内部·池内": INTD["风格池增强"], "复刻·池内": s["池内超额%"]})
d["不加池差"] = d["复刻·不加池"] - d["内部·不加池"]; d["池内差"] = d["复刻·池内"] - d["内部·池内"]
print(d.round(2).to_string()); print(d[["不加池差", "池内差"]].abs().median().round(2).to_dict(), d[["内部·不加池", "复刻·不加池"]].corr().iloc[0, 1].round(3), d[["内部·池内", "复刻·池内"]].corr().iloc[0, 1].round(3))
d.round(3).to_csv(R / "results" / "replica_vs_internal.csv", encoding="utf-8")
