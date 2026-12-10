"""第四十二轮出图: 读 r42_nets.pkl / r42_table.csv, 画 18 域累计超额、18 域合并的配对累计差、各域信息比率。
用法: PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r42b_plot.py"""
from __future__ import annotations

import pickle
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "live" / "rounds" / "r42" / "results"
plt.rcParams["font.sans-serif"] = ["Hiragino Sans GB", "Arial Unicode MS"]; plt.rcParams["axes.unicode_minus"] = False
D = pickle.load(open(OUT / "r42_nets.pkl", "rb")); NETS, BENCH = D["nets"], D["bench"]
TAB = pd.read_csv(OUT / "r42_table.csv")
DOMS = list(dict.fromkeys(TAB["域"]))
J, K, E = "甲 不约束", "乙 约束0.3", "丙 现行风格增强等权"
STYLE = {J: ("#2a6fdb", 1.6, "-"), "乙 约束0.1": ("#d1495b", 0.9, ":"), K: ("#d1495b", 2.0, "-"), "乙 约束0.5": ("#d1495b", 0.9, "--"), E: ("#14181d", 1.4, "-")}


def ex(dom, k):
    r = NETS[(dom, k)].dropna(); return np.log1p(r) - np.log1p(BENCH[dom].reindex(r.index))


# 1 各域累计超额 (对数, 对域基准)
fig, axes = plt.subplots(6, 3, figsize=(15, 20), sharex=True)
for ax, dom in zip(axes.flat, DOMS):
    for k, (col, lw, ls) in STYLE.items():
        x = ex(dom, k); ax.plot(x.index, np.exp(x.cumsum()), color=col, lw=lw, ls=ls, label=k)
    ax.axhline(1, color="#999", lw=0.6); ax.set_title(dom, loc="left", fontsize=11); ax.grid(alpha=0.2)
axes.flat[0].legend(fontsize=8, loc="upper left")
fig.suptitle("第四十二轮 各域相对域基准的累计净值 (扣费后; 信号 2015-02 至 2026-06)", fontsize=14, x=0.01, ha="left")
fig.tight_layout(rect=(0, 0, 1, 0.98)); fig.savefig(OUT / "r42_relative_nav_by_domain.png", dpi=110); plt.close(fig)

# 2 18 域合并: 配对逐月差的累计 (每月对 18 个域取平均)
fig, ax = plt.subplots(figsize=(12, 5.5))
pairs = [("乙 约束0.1", J, "#d1495b", ":"), (K, J, "#d1495b", "-"), ("乙 约束0.5", J, "#d1495b", "--"), (K, E, "#14181d", "-"), (J, E, "#2a6fdb", "-")]
for a, b, col, ls in pairs:
    m = pd.DataFrame({d: ex(d, a) - ex(d, b) for d in DOMS}).mean(axis=1).dropna()
    ax.plot(m.index, m.cumsum() * 100, color=col, ls=ls, lw=2 if ls == "-" else 1.1, label=f"{a} 减 {b} (每年 {m.mean() * 1200:+.1f} 点)")
ax.axhline(0, color="#999", lw=0.6); ax.axvline(pd.Timestamp("2021-01-01"), color="#bbb", lw=0.8, ls="--")
ax.set_ylabel("累计对数收益差 (个点)"); ax.grid(alpha=0.2); ax.legend(fontsize=9, loc="lower left")
ax.set_title("18 个域合并的配对差: 每月对 18 个域取平均后累计", loc="left", fontsize=13)
fig.tight_layout(); fig.savefig(OUT / "r42_paired_cumulative.png", dpi=120); plt.close(fig)

# 3 各域信息比率与超额回撤
fig, axs = plt.subplots(1, 2, figsize=(15, 6.5))
for ax, col, ttl in ((axs[0], "信息比率", "信息比率"), (axs[1], "超额最大回撤%", "超额最大回撤 (%)")):
    P = TAB.pivot(index="域", columns="组合", values=col).reindex(DOMS)
    y = np.arange(len(DOMS)); h = 0.26
    for i, k in enumerate((J, K, E)):
        ax.barh(y + (i - 1) * h, P[k], height=h - 0.03, color=STYLE[k][0], alpha=0.9 if k != E else 0.75, label=k)
    ax.set_yticks(y); ax.set_yticklabels(DOMS); ax.invert_yaxis(); ax.axvline(0, color="#999", lw=0.6); ax.grid(axis="x", alpha=0.2); ax.set_title(ttl, loc="left", fontsize=12)
axs[0].legend(fontsize=9, loc="lower right")
fig.suptitle("第四十二轮 各域的信息比率与超额最大回撤", fontsize=14, x=0.01, ha="left")
fig.tight_layout(); fig.savefig(OUT / "r42_ir_drawdown_by_domain.png", dpi=120); plt.close(fig)
print("DONE")
