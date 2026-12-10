"""r31b: 第三十一轮的图与诊断 (读 r31_largecap_enhance 的路径缓存与取舍记录, 不重算)。
① 沪深300 / 中证800 相对全收益指数的净值: 起点对比每一步的候选 (上排 = 风险控制类 ①③④, 下排 = 打分类 ②⑤);
② 四个参数剖面; ③ 逐年超额 (起点 / 市值偏离 0.1 / 大盘专用打分 / 不用 AI 类); ④ 动态风格控制与自适应个股偏离的约束状态 (诊断)。
用法: STYLE_LIVE=1 PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/r31b_figures.py"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import r31_largecap_enhance as M  # noqa: E402

import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.ticker import FuncFormatter  # noqa: E402

plt.rcParams["font.sans-serif"] = ["Hiragino Sans GB", "Arial Unicode MS"]; plt.rcParams["axes.unicode_minus"] = False
OUT = M.OUT
LOG = json.loads((OUT / "r31_decisions.json").read_text(encoding="utf-8"))
ST = pd.read_csv(OUT / "steps.csv")
B = {"comp": "现行", "lc": None, "neutral": True, "size_dev": M.DEV_STY, "dynK": None, "te": None}
KEYS = {"① 市值偏离": "size_dev", "② 大盘专用打分": "lc", "③ 动态风格控制": "dynK", "④ 自适应个股偏离": "te"}
RISK = {"起点 (第三十轮)": B, "① 市值偏离 0.1 (草案主值)": B | {"size_dev": 0.1}, "① 市值偏离 0.05": B | {"size_dev": 0.05},
        "③ 动态风格控制 K=0": B | {"dynK": 0}, "④ 自适应个股偏离 目标 5%": B | {"te": 0.05}}
SCORE = {"起点 (第三十轮)": B, "② 大盘专用打分各半 (上限 30%)": B | {"lc": "30%"}, "⑤(a) 不做事后去暴露": B | {"neutral": False},
         "⑤(b) AI 类上限 50%": B | {"comp": "AI上限50%"}, "⑤(c) 不用 AI 类": B | {"comp": "不用AI"}}
PAL = ["#555555", "#2a78d6", "#8ab4e8", "#1baf7a", "#eda100", "#eb6834", "#8a5cd6"]
xd = M.C.P["exit"][M.T0:M.TR]


def rel(nm, cfg):
    net = M.path(nm, cfg)["net"]; bm = M.IRET[nm].reindex(M.per)
    return M.RL.rel_metrics(net, bm)


# ① 相对净值
fig, axes = plt.subplots(2, 2, figsize=(19, 12), sharex=True)
for r, (grp, D) in enumerate((("风险控制类", RISK), ("打分类", SCORE))):
    for c, nm in enumerate(M.JUDGE):
        ax = axes[r, c]
        for i, (lab, cfg) in enumerate(D.items()):
            m, v = rel(nm, cfg)
            ax.plot(xd[:len(v)], v.values, color=PAL[i], lw=2.6 if i == 0 else 1.4,
                    label=f"{lab}: 每年 {m['年化相对%']:+.1f}% · 信息比率 {m['信息比率']:.2f} · 回撤 {m['相对最大回撤%']:.1f}% · 月胜率 {m['月度跑赢%']:.0f}%")
        ax.axhline(1, color="k", lw=0.6); ax.set_yscale("log")
        ax.yaxis.set_major_formatter(FuncFormatter(lambda y, _: f"{y:.2f}")); ax.yaxis.set_minor_formatter(FuncFormatter(lambda y, _: f"{y:.1f}"))
        ax.set_title(f"{nm} · {grp} (相对全收益指数, 扣费后)", loc="left", fontsize=12.5)
        ax.legend(fontsize=9, frameon=False, loc="upper left"); ax.grid(alpha=0.25)
fig.suptitle("第三十一轮 大盘域指数增强: 每一步的候选对比起点 (对数坐标; 五步按事前规则都未采纳)", fontsize=16, x=0.01, ha="left")
fig.tight_layout(rect=(0, 0, 1, 0.955)); fig.savefig(OUT / "r31_relative_nav.png", dpi=90); plt.close(fig)

# ② 参数剖面
fig, axes = plt.subplots(1, 4, figsize=(22, 5.8))
base_t = np.mean([ST[(ST["步骤"] == "起点") & (ST["指数"] == nm)]["t值"].iloc[0] for nm in M.JUDGE])
for ax, (stp, k) in zip(axes, KEYS.items()):
    r = LOG[stp]; vals = list(r["剖面"]); avg_t = np.array(list(r["剖面"].values())); x = np.arange(len(vals))
    for nm, c in zip(M.JUDGE, ("#2a78d6", "#eb6834")):
        sub = ST[(ST["步骤"] == stp) & (ST["指数"] == nm)].drop_duplicates("方案")
        ax.plot(x, sub["t值"].values[:len(vals)], "o-", color=c, lw=1.2, alpha=0.85, label=nm)
    ax.plot(x, avg_t, "o-", color="k", lw=2.4, label="两个指数平均")
    ax.axhspan(avg_t.max() - M.TOL, avg_t.max(), color="#1baf7a", alpha=0.12, label="与最高相差 ≤ 0.3")
    ax.axhline(base_t, color="#999999", ls="--", lw=1.2, label="起点平均")
    lab = {"size_dev": "对数市值偏离上限", "lc": "大盘打分同类上限", "dynK": "波动排名前 K 的维度偏离设 0", "te": "目标跟踪误差"}[k]
    ax.set_xticks(x); ax.set_xticklabels(vals, fontsize=11); ax.set_xlabel(lab)
    ax.set_title(f"{stp}\n剖面判定: {r['剖面判定']} → 取 {r['取值']}; {'采纳' if r['采纳'] else '不采纳'}", loc="left", fontsize=11.5)
    ax.set_ylabel("超额 t 值 (信息比率 × √年数)"); ax.grid(alpha=0.25)
axes[0].legend(fontsize=9, frameon=False, loc="lower left")
fig.suptitle("四个参数剖面 (沪深300 / 中证800, 对全收益指数)", fontsize=15, x=0.01, ha="left")
fig.tight_layout(rect=(0, 0, 1, 0.9)); fig.savefig(OUT / "r31_profiles.png", dpi=90); plt.close(fig)

# ③ 逐年超额
YV = {"起点": B, "市值偏离 0.1": B | {"size_dev": 0.1}, "大盘专用打分各半": B | {"lc": "30%"}, "不用 AI 类": B | {"comp": "不用AI"}}
YC = ["#555555", "#2a78d6", "#1baf7a", "#eb6834"]
fig, axes = plt.subplots(2, 1, figsize=(18, 10), sharex=True)
YT = {}
for ax, nm in zip(axes, M.JUDGE):
    ys = {}
    for lab, cfg in YV.items():
        net = M.path(nm, cfg)["net"]; bm = M.IRET[nm].reindex(M.per)
        x = np.log1p(net) - np.log1p(bm); ys[lab] = (np.exp(x.groupby(x.index.year).sum()) - 1) * 100
    Y = pd.DataFrame(ys); YT[nm] = Y.round(2); xx = np.arange(len(Y)); w = 0.2
    for j, lab in enumerate(Y.columns):
        ax.bar(xx + (j - 1.5) * w, Y[lab], w, color=YC[j], label=lab)
    ax.axhline(0, color="k", lw=0.6); ax.set_xticks(xx); ax.set_xticklabels([str(y) for y in Y.index], fontsize=10.5)
    ax.set_title(f"{nm}: 逐年超额 % (对全收益指数, 按信号年; 2026 为 1–6 月)", loc="left", fontsize=12.5); ax.grid(alpha=0.25, axis="y")
axes[0].legend(fontsize=10.5, frameon=False, ncol=4)
fig.tight_layout(); fig.savefig(OUT / "r31_yearly_excess.png", dpi=90); plt.close(fig)

# ④ 诊断: 约束状态
H = M.hot_mask(M.style_hot(), 0)[M.T0:M.TR]
diag = {"动态风格控制 K=0: 每月被设为 0 的维度个数 (均值)": float(H.sum(axis=1).mean()),
        "动态风格控制 K=0: 各维度被设 0 的月份占比%": dict(zip(M.DIMS, (H.mean(axis=0) * 100).round(1).tolist()))}
for nm in M.JUDGE:
    lv = M.path(nm, B | {"te": 0.05})["level"]
    diag[f"{nm} 自适应目标 5%: 个股偏离档的分布 (月数)"] = {f"{k * 100:.1f}%": int(v) for k, v in lv.value_counts().sort_index().items()}
    diag[f"{nm} 自适应目标 5%: 收缩 (低于 1%) 的月份"] = [str(d.date()) for d, v in lv.items() if v < 0.01][:40]
    diag[f"{nm} 逐年超额 %"] = YT[nm].to_dict()
(OUT / "r31_diagnostics.json").write_text(json.dumps(diag, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
print(json.dumps({k: v for k, v in diag.items() if "逐年" not in k}, ensure_ascii=False, indent=1))
for nm in M.JUDGE:
    print(nm); print(YT[nm].to_string())
print("DONE")
