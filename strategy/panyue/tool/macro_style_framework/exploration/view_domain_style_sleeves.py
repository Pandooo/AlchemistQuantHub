"""查看: 18 个投资域里每个风格的增强组合 (只读既有产物, 不重算、不新登记)。
图一 各风格增强 ÷ 域基准, 叠加「风格增强等权」(只把当月保留风格的增强等权, 不含残差) —— 看等权与单个风格的关系;
图二 各风格增强 ÷ 同一风格的不增强组合 (域内该风格得分最高的 N 只) —— 看增强本身加了多少。
偏科域里风格只在被保留的月份有组合, 其余月份按 0 超额 (净值走平) 画, 指标只按保留月份算。
用法: STYLE_LIVE=1 PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/view_domain_style_sleeves.py"""
from __future__ import annotations

import pickle
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import port_lib as PL  # noqa: E402
from port_lib import CN, COL, STY  # noqa: E402

assert PL.L.LIVE, "须在延伸模式下运行 (STYLE_LIVE=1)"
CACHE = PL.ROUNDS / "r26" / "cache"; OUT = PL.ROUNDS / "views" / "domain_style_ew"; OUT.mkdir(parents=True, exist_ok=True)
AM = pd.read_csv(PL.ROUNDS / "r28" / "results" / "alloc_monthly_net.csv", index_col=0, parse_dates=True)
DOMS = list(dict.fromkeys(c.split("|")[0] for c in AM.columns))
BROAD = ["沪深300", "中证500", "中证800", "中证1000", "中证2000", "全市场"]
SN = [CN[s] for s in STY]


def stat(r: pd.Series, b: pd.Series) -> dict:
    ok = r.notna() & b.notna(); x = np.log1p(r[ok]) - np.log1p(b[ok])
    if len(x) < 12:
        return {"月数": int(len(x)), "每年多": np.nan, "信息比率": np.nan, "相对最大回撤%": np.nan, "月度跑赢%": np.nan}
    rel = np.exp(x.cumsum()); return {"月数": int(len(x)), "每年多": x.mean() * 1200, "信息比率": x.mean() / x.std() * np.sqrt(12),
                                      "相对最大回撤%": float((rel / rel.cummax() - 1).min() * 100), "月度跑赢%": float((x > 0).mean() * 100)}


rows, D = [], {}
for nm in DOMS:
    d = pickle.loads((CACHE / f"v4_{nm}_{'all' if nm in BROAD else 0.2}.pkl").read_bytes())
    ok = AM[f"{nm}|等权"].dropna().index
    enh = d["enh_net"][d["sel"]].reindex(ok); base = d["base_net"].reindex(ok); bench = d["bench_net"].reindex(ok)
    keep = d["keep"].reindex(ok).fillna(False).astype(bool)
    enh, base = enh.where(keep), base.where(keep)                                    # 只看保留的月份
    ew = enh.mean(axis=1)
    D[nm] = {"enh": enh, "base": base, "bench": bench, "ew": ew, "keep": keep}
    for s in [*SN, "等权"]:
        e = ew if s == "等权" else enh[s]
        if e.notna().sum() == 0:
            continue
        a = stat(e, bench); b_ = stat(base[s], bench) if s != "等权" else stat(base.mean(axis=1), bench); c = stat(e, base[s] if s != "等权" else base.mean(axis=1))
        rows.append({"域": nm, "风格": s, "保留月份占比%": float(keep[s].mean() * 100) if s != "等权" else 100.0, "月数": a["月数"],
                     "增强·比域基准每年多": a["每年多"], "增强·信息比率": a["信息比率"], "增强·相对最大回撤%": a["相对最大回撤%"], "增强·月度跑赢%": a["月度跑赢%"],
                     "不增强·比域基准每年多": b_["每年多"], "增强比不增强每年多": c["每年多"], "增强比不增强·信息比率": c["信息比率"]})
TAB = pd.DataFrame(rows); TAB.round(2).to_csv(OUT / "domain_style_sleeves_metrics.csv", index=False, encoding="utf-8")
pd.set_option("display.width", 260); pd.set_option("display.max_columns", 30); pd.set_option("display.max_rows", 200)
print(TAB.round(1).to_string(index=False))

import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.ticker import FuncFormatter, LogLocator, NullFormatter  # noqa: E402

plt.rcParams["font.sans-serif"] = ["Hiragino Sans GB", "Arial Unicode MS"]; plt.rcParams["axes.unicode_minus"] = False
C = {CN[s]: COL[s] for s in STY}


def logfmt(ax):
    ax.set_yscale("log"); ax.yaxis.set_major_locator(LogLocator(subs=(1, 1.25, 1.5, 2, 3, 5, 7)))
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}")); ax.yaxis.set_minor_formatter(NullFormatter())


def relnav(r: pd.Series, b: pd.Series) -> np.ndarray:
    x = (np.log1p(r) - np.log1p(b)).fillna(0.0)                                      # 未保留的月份走平
    return np.exp(np.concatenate([[0.0], x.cumsum().values]))


def grid(kind: str):
    fig, axs = plt.subplots(6, 3, figsize=(18, 27)); T = TAB.set_index(["域", "风格"])
    for ax, nm in zip(axs.flat, DOMS):
        g = D[nm]; x = g["bench"].index + pd.offsets.MonthEnd(1); x = x.insert(0, g["bench"].index[0])
        for s in SN:
            if g["enh"][s].notna().sum() == 0:
                continue
            t = T.loc[(nm, s)]
            if kind == "基准":
                ax.plot(x, relnav(g["enh"][s], g["bench"]), color=C[s], lw=1.3, label=f"{s} {t['增强·比域基准每年多']:.1f} / {t['增强·信息比率']:.2f}" + ("" if t["保留月份占比%"] > 99 else f" (保留 {t['保留月份占比%']:.0f}%)"))
            else:
                ax.plot(x, relnav(g["enh"][s], g["base"][s]), color=C[s], lw=1.3, label=f"{s} {t['增强比不增强每年多']:.1f} / {t['增强比不增强·信息比率']:.2f}" + ("" if t["保留月份占比%"] > 99 else f" (保留 {t['保留月份占比%']:.0f}%)"))
        t = T.loc[(nm, "等权")]
        if kind == "基准":
            ax.plot(x, relnav(g["ew"], g["bench"]), color="#14181d", lw=2.4, label=f"风格增强等权 {t['增强·比域基准每年多']:.1f} / {t['增强·信息比率']:.2f}")
        else:
            ax.plot(x, relnav(g["ew"], g["base"].mean(axis=1)), color="#14181d", lw=2.4, label=f"等权 {t['增强比不增强每年多']:.1f} / {t['增强比不增强·信息比率']:.2f}")
        ax.axhline(1, color="#9aa3ad", lw=0.8); logfmt(ax); ax.grid(alpha=0.25); ax.legend(fontsize=8, frameon=False, loc="upper left", ncol=2)
        ax.set_title(nm, loc="left", fontsize=12.5)
    if kind == "基准":
        head = "各风格的增强组合 ÷ 域基准 (扣费后; 对数坐标)\n图例: 风格 每年多 (对数超额年化, 百分点) / 信息比率; 黑粗线 = 当月保留风格的增强等权 (不含残差); 偏科域未保留的月份走平"
    else:
        head = "各风格的增强组合 ÷ 同一风格的不增强组合 (域内该风格得分最高的 N 只; 扣费后; 对数坐标)\n图例: 风格 增强比不增强每年多 / 信息比率; 黑粗线 = 等权增强 ÷ 等权不增强; 偏科域未保留的月份走平"
    fig.suptitle(head, fontsize=14, x=0.01, ha="left")
    fig.tight_layout(rect=(0, 0, 1, 0.965)); fig.savefig(OUT / f"domain_style_sleeves_{'vs_bench' if kind == '基准' else 'vs_base'}.png", dpi=85); plt.close(fig)


grid("基准"); grid("不增强")
print("DONE", OUT)
