#!/usr/bin/env python3
"""us_abcm r6 —— 六年时序可视化 (2020-2025)。

为什么这几张图: 用户 2026-09-09 指出「IC 稳定性才是模型的基础」, 而此前只报了汇总数字。
本脚本把**稳定性**画出来 —— 一条曲线是否一路向上, 比一个年化数字更能说明排序能力是否可靠:

  ① **多空净值** (最高分组 − 最低分组, 收益层相减再累乘) —— 排序能力的直接变现
  ② **累计 IC** —— 斜率恒定 = 预测能力稳定; 平台/回撤 = 该段失效
  ③ **20 组分组年化柱状图** —— 单调性 (排序质量) 的直观形态
  ④ **纯多头净值 + 相对基准** —— 标准六件套 ⑤⑥, 作对照

口径 P13: 月末信号 / T+1 收盘 / 组内等权 / 单边千 1.5 / 基准 ^SP500TR。

用法: python plot_r6_curves.py [--years 2020-2025] [--out <目录>]
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager as fm
from scipy.stats import spearmanr

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import eval_r6_diag2019 as EV  # noqa: E402

_names = {f.name for f in fm.fontManager.ttflist}
for _c in ("Heiti TC", "Hiragino Sans GB", "Arial Unicode MS", "Songti SC"):
    if _c in _names:
        plt.rcParams["font.family"] = _c
        break
plt.rcParams["axes.unicode_minus"] = False

R3_VAR = "us_abcm_weekly_r3_ohlcv_ohlc4_ex_atri"
ORDER = ["r3", "A", "C", "E"]
DESC = {"r3": "r3 基线", "A": "A 市值残差", "C": "C 事前波动率残差", "E": "E 未来波动率残差"}
COLOR = {"r3": "#7f7f7f", "A": "#d62728", "C": "#1f77b4", "E": "#2ca02c"}
LW = {"r3": 2.4, "A": 2.4, "C": 1.7, "E": 1.7}
DOMS = ["宽域(全可建模池)", "S&P500", "NDX100"]
NG = 20


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--years", default="2020-2025")
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    lo, hi = (int(x) for x in a.years.split("-"))
    years = tuple(range(lo, hi + 1))
    out = Path(a.out) if a.out else EV.RESEARCH / "rounds" / "r6" / "eval"
    out.mkdir(parents=True, exist_ok=True)

    sc = {v: EV.load_scores("r6", f"us_abcm_weekly_r6_label_{v}",
                            stage="stage1_serving", years=years) for v in ("A", "C", "E")}
    sc["r3"] = EV.load_scores("r3", R3_VAR, stage="stage1_serving", years=years)
    ref = sc["A"]
    for k in list(sc):
        sc[k] = sc[k].reindex(index=ref.index, columns=ref.columns)
    panel = EV.load_panel(ref.index, list(ref.columns))
    dates, close, bench = ref.index, panel["close"], panel["bench"]
    fwd = EV._fwd_returns(close, EV.FWD_H)

    # ── 逐域逐变体算一次, 复用给四类图 ──────────────────────────────────
    data: dict[tuple[str, str], dict] = {}
    for dom_name in DOMS:
        dom = panel["doms"][dom_name]
        for v in ORDER:
            s = sc[v].to_numpy("float64")
            navs = EV.group_nav(s, close, dates, dom, NG)
            r_hi = navs[f"G{NG:02d}"].pct_change().fillna(0.0)
            r_lo = navs["G01"].pct_change().fillna(0.0)
            ls = (1.0 + (r_hi - r_lo)).cumprod()
            ic = EV._rank_ic(s, fwd, dom)
            ic.index = dates
            icv = ic.dropna()
            bm = bench.reindex(navs[f"G{NG:02d}"].index, method="ffill")
            bm = bm / bm.iloc[0]
            data[(dom_name, v)] = {
                "ls": ls, "long": navs[f"G{NG:02d}"], "bench": bm,
                "rel": navs[f"G{NG:02d}"] / bm,
                "cum_ic": icv.cumsum(),
                "grp_ann": [EV._ann(navs[f"G{g+1:02d}"]) for g in range(NG)],
                "ic_mean": float(icv.mean()), "ic_win": float((icv > 0).mean()),
            }
            EV._log(f"  算完 {dom_name} / {DESC[v]}")

    # ══ 图1: 多空净值 (3 域) ══════════════════════════════════════════
    fig, axes = plt.subplots(1, 3, figsize=(19, 5.6))
    for ax, dom_name in zip(axes, DOMS, strict=True):
        for v in ORDER:
            d = data[(dom_name, v)]
            ann = EV._ann(d["ls"]); mdd = EV._mdd(d["ls"])
            ax.plot(d["ls"].index, d["ls"].to_numpy(), color=COLOR[v], lw=LW[v],
                    label=f"{DESC[v]}  年化{ann:+.1f}% 回撤{mdd:.1f}%")
        ax.set_yscale("log")
        ax.set_title(f"{dom_name} · 20组多空净值(对数轴)", fontsize=11)
        ax.axhline(1.0, color="k", lw=0.7, ls=":")
        ax.legend(fontsize=8, loc="upper left")
        ax.grid(alpha=0.25)
    fig.suptitle("r6 多空组合净值 2020–2025（最高分组 − 最低分组，含双边千1.5）", fontsize=13)
    fig.tight_layout()
    f1 = out / "r6_longshort_nav.png"; fig.savefig(f1, dpi=130); plt.close(fig)

    # ══ 图2: 累计 IC (3 域) ═══════════════════════════════════════════
    fig, axes = plt.subplots(1, 3, figsize=(19, 5.6))
    for ax, dom_name in zip(axes, DOMS, strict=True):
        for v in ORDER:
            d = data[(dom_name, v)]
            ax.plot(d["cum_ic"].index, d["cum_ic"].to_numpy(), color=COLOR[v], lw=LW[v],
                    label=f"{DESC[v]}  IC{d['ic_mean']:+.4f} 胜率{d['ic_win']:.3f}")
        ax.set_title(f"{dom_name} · 累计 RankIC", fontsize=11)
        ax.axhline(0.0, color="k", lw=0.7, ls=":")
        ax.legend(fontsize=8, loc="upper left")
        ax.grid(alpha=0.25)
    fig.suptitle("r6 累计 RankIC 2020–2025（斜率恒定 = 预测能力稳定；平台 = 该段失效）", fontsize=13)
    fig.tight_layout()
    f2 = out / "r6_cumulative_ic.png"; fig.savefig(f2, dpi=130); plt.close(fig)

    # ══ 图3: 分组年化柱状 + 单调性 ════════════════════════════════════
    fig, axes = plt.subplots(1, 3, figsize=(19, 5.6))
    w = 0.2
    for ax, dom_name in zip(axes, DOMS, strict=True):
        x = np.arange(1, NG + 1)
        for i, v in enumerate(ORDER):
            g = data[(dom_name, v)]["grp_ann"]
            rho, p = spearmanr(np.arange(NG), g)
            ax.bar(x + (i - 1.5) * w, g, width=w, color=COLOR[v],
                   label=f"{DESC[v]}  ρ={rho:+.3f} (p={p:.4f})", alpha=0.85)
        ax.set_title(f"{dom_name} · 20 组各组绝对年化%", fontsize=11)
        ax.set_xlabel("分位组（G01 最低分 → G20 最高分）")
        ax.axhline(0.0, color="k", lw=0.7)
        ax.set_xticks(x[::2]); ax.set_xticklabels([f"G{i:02d}" for i in x[::2]], fontsize=7)
        ax.legend(fontsize=8)
        ax.grid(alpha=0.25, axis="y")
    fig.suptitle("r6 分组单调性 2020–2025（ρ→1 表示分数越高收益越高，即排序质量）", fontsize=13)
    fig.tight_layout()
    f3 = out / "r6_group_monotonicity.png"; fig.savefig(f3, dpi=130); plt.close(fig)

    # ══ 图4: 纯多头净值 + 相对基准 (六件套 ⑤⑥) ═══════════════════════
    fig, axes = plt.subplots(2, 3, figsize=(19, 10))
    for j, dom_name in enumerate(DOMS):
        ax = axes[0, j]
        for v in ORDER:
            d = data[(dom_name, v)]
            ax.plot(d["long"].index, d["long"].to_numpy(), color=COLOR[v], lw=LW[v],
                    label=f"{DESC[v]}  年化{EV._ann(d['long']):+.1f}%")
        bm = data[(dom_name, "r3")]["bench"]
        ax.plot(bm.index, bm.to_numpy(), color="k", lw=1.3, ls="--",
                label=f"^SP500TR 基准 {EV._ann(bm):+.1f}%")
        ax.set_yscale("log")
        ax.set_title(f"{dom_name} · 20组多头净值(对数轴)", fontsize=11)
        ax.legend(fontsize=8, loc="upper left"); ax.grid(alpha=0.25)
        ax = axes[1, j]
        for v in ORDER:
            d = data[(dom_name, v)]
            ax.plot(d["rel"].index, d["rel"].to_numpy(), color=COLOR[v], lw=LW[v],
                    label=f"{DESC[v]}  相对{EV._ann(d['long']) - EV._ann(bm):+.1f}%")
        ax.axhline(1.0, color="k", lw=0.8, ls=":")
        ax.set_title(f"{dom_name} · 多头 / 基准（相对走势）", fontsize=11)
        ax.legend(fontsize=8, loc="upper left"); ax.grid(alpha=0.25)
    fig.suptitle("r6 纯多头净值与相对基准 2020–2025（标准六件套 ⑤⑥，作对照——非模型层判据）",
                 fontsize=13)
    fig.tight_layout()
    f4 = out / "r6_long_nav.png"; fig.savefig(f4, dpi=130); plt.close(fig)

    for f in (f1, f2, f3, f4):
        EV._log(f"  产物: {f}  ({f.stat().st_size // 1024} KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
