"""第四十三轮出图: 安慰剂增量 (灰) 与被复核结论 (彩) 的 18 域合并配对累计差; 年化幅度 × Newey–West t 散点 (标出噪声底)。
用法: PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r43b_plot.py"""
from __future__ import annotations

import pickle
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "live" / "rounds" / "r43" / "results"
plt.rcParams["font.sans-serif"] = ["Hiragino Sans GB", "Arial Unicode MS"]; plt.rcParams["axes.unicode_minus"] = False
P = pickle.load(open(OUT / "r43_paired.pkl", "rb")); F, Ft = P["floor"]["F"], P["floor"]["Ft"]
PT = pd.read_csv(OUT / "placebo_increments.csv"); RC = pd.read_csv(OUT / "recheck.csv")
COLS = ["#d1495b", "#eb6834", "#8a5cd6", "#2a6fdb", "#1baf7a", "#14181d", "#eda100"]

# 1 累计配对差
fig, ax = plt.subplots(figsize=(13, 6))
for nm, D in P["placebo_D"].items():
    m = D.mean(axis=1).dropna(); hot = nm == "不设最少期数"
    ax.plot(m.index, m.cumsum() * 100, color="#9aa1a9", lw=1.6 if hot else 0.9, ls="--" if hot else "-", alpha=0.9)
    ax.annotate(nm, (m.index[-1], m.cumsum().iloc[-1] * 100), fontsize=8, color="#6b7280", xytext=(4, 0), textcoords="offset points", va="center")
for (nm, D), col in zip(P["recheck_D"].items(), COLS):
    m = D.mean(axis=1).dropna()
    ax.plot(m.index, m.cumsum() * 100, color=col, lw=1.9, label=f"{nm.replace(' − ', ' 减 ')} (每年 {m.mean() * 1200:+.1f} 点)")
ax.axhline(0, color="#999", lw=0.6); ax.axvline(pd.Timestamp("2021-01-01"), color="#bbb", lw=0.8, ls="--")
ax.set_ylabel("累计对数收益差 (个点)"); ax.grid(alpha=0.2); ax.legend(fontsize=8.5, loc="lower left")
ax.set_title("18 个域合并的配对累计差: 灰线 = 8 个无关口径扰动 (安慰剂), 彩线 = 被复核的既有结论", loc="left", fontsize=12.5)
fig.tight_layout(); fig.savefig(OUT / "r43_placebo_vs_conclusions.png", dpi=120); plt.close(fig)

# 2 幅度 × t
fig, ax = plt.subplots(figsize=(10, 6.5))
ax.axvspan(-2 * F, 2 * F, color="#e5e7eb", alpha=0.6, label=f"幅度门槛 ±2F = ±{2 * F:.1f} 点")
ax.axhspan(-max(2, Ft), max(2, Ft), color="#dbeafe", alpha=0.45, label=f"t 门槛 ±{max(2, Ft):.2f}")
ax.scatter(PT["每年%"], PT["NW t"], color="#6b7280", s=40, zorder=3, label="安慰剂扰动")
for _, r in PT.iterrows():
    ax.annotate(r["扰动"], (r["每年%"], r["NW t"]), fontsize=8, color="#6b7280", xytext=(4, 3), textcoords="offset points")
for (_, r), col in zip(RC.iterrows(), COLS):
    ax.scatter(r["每年%"], r["NW t"], color=col, s=70, zorder=4, marker="D")
    ax.annotate(r["被复核项"].replace(" − ", " 减 "), (r["每年%"], r["NW t"]), fontsize=8.5, color=col, xytext=(5, -10), textcoords="offset points")
ax.axhline(0, color="#999", lw=0.6); ax.axvline(0, color="#999", lw=0.6); ax.grid(alpha=0.2)
ax.set_xlabel("年化配对增量 (个点, 18 域合并)"); ax.set_ylabel("Newey–West t (滞后 6 期)"); ax.legend(fontsize=8.5, loc="upper left")
ax.set_title("增量判定: 须同时跳出灰带 (幅度) 与蓝带 (t)", loc="left", fontsize=12.5)
fig.tight_layout(); fig.savefig(OUT / "r43_magnitude_vs_t.png", dpi=120); plt.close(fig)
print("DONE")
