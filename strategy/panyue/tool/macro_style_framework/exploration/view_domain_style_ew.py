"""查看: 18 个投资域的风格增强等权组合 —— 绝对净值与相对域基准的净值 (只读既有产物, 不重算、不新登记)。
两条线:
  ① 现行等权 = 保留风格的增强组合 + 残差增强组合, 等权, 在个股层面合成回测 (第二十八轮「等权」, SPEC.4.53 / 4.56 的现行配置);
  ② 风格增强等权 = 只把当月保留风格的增强组合等权平均 (不含残差增强; 按各组合的月度净收益平均, 各自已扣费)。
域基准 = 域内流通市值加权。偏科域用现行门槛 0.2 (SPEC.4.67), 宽基域六个风格都做。月末信号, 次月持有; 横轴为持有月。
用法: STYLE_LIVE=1 PYTHONPATH=. .venv/bin/python3 strategy/panyue/tool/macro_style_framework/exploration/view_domain_style_ew.py"""
from __future__ import annotations

import pickle
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import port_lib as PL  # noqa: E402

assert PL.L.LIVE, "须在延伸模式下运行 (STYLE_LIVE=1)"
R28, CACHE = PL.ROUNDS / "r28" / "results", PL.ROUNDS / "r26" / "cache"
OUT = PL.ROUNDS / "views" / "domain_style_ew"; OUT.mkdir(parents=True, exist_ok=True)
AM = pd.read_csv(R28 / "alloc_monthly_net.csv", index_col=0, parse_dates=True)
DOMS = list(dict.fromkeys(c.split("|")[0] for c in AM.columns))
BROAD = ["沪深300", "中证500", "中证800", "中证1000", "中证2000", "全市场"]


def metrics(r: pd.Series, b: pd.Series) -> dict:
    ok = r.notna() & b.notna(); r, b = r[ok], b[ok]; n = len(r)
    nav, bn = (1 + r).cumprod(), (1 + b).cumprod(); rel = nav / bn
    x = np.log1p(r) - np.log1p(b)
    return {"月数": n, "起": r.index[0].strftime("%Y-%m"), "年化%": (nav.iloc[-1] ** (12 / n) - 1) * 100, "年化波动%": r.std() * np.sqrt(12) * 100,
            "最大回撤%": (nav / nav.cummax() - 1).min() * 100, "基准年化%": (bn.iloc[-1] ** (12 / n) - 1) * 100,
            "比域基准每年多%": x.mean() * 1200, "信息比率": x.mean() / x.std() * np.sqrt(12), "相对最大回撤%": (rel / rel.cummax() - 1).min() * 100,
            "月度跑赢%": (x > 0).mean() * 100}


rows, SER = [], {}
for nm in DOMS:
    f = CACHE / f"v4_{nm}_{'all' if nm in BROAD else 0.2}.pkl"
    d = pickle.loads(f.read_bytes())
    enh = d["enh_net"][d["sel"]]; keep = d["keep"].reindex(enh.index).fillna(False).astype(bool)
    sty_ew = enh.where(keep).mean(axis=1)                                  # 当月保留风格的增强等权 (不含残差)
    ew = AM[f"{nm}|等权"]; bench = AM[f"{nm}|域基准"]
    assert np.allclose(bench.dropna().values, d["bench_net"].reindex(bench.dropna().index).values, atol=1e-6), nm
    sty_ew = sty_ew.reindex(ew.index)
    kv = keep.reindex(ew.dropna().index).fillna(False); no_keep = int((kv.sum(axis=1) == 0).sum())       # 只在有效期内计
    for lab, s in (("现行等权 (含残差)", ew), ("风格增强等权 (不含残差)", sty_ew)):
        rows.append({"域": nm, "类型": "宽基域" if nm in BROAD else "偏科域", "组合": lab, "平均保留风格数": float(kv.sum(axis=1).mean()),
                     "无保留风格的月数": no_keep, **metrics(s, bench)})
    SER[nm] = pd.DataFrame({"ew": ew, "sty": sty_ew, "bench": bench})
TAB = pd.DataFrame(rows); TAB.round(2).to_csv(OUT / "domain_style_ew_metrics.csv", index=False, encoding="utf-8")
pd.set_option("display.width", 260); pd.set_option("display.max_columns", 30)
print(TAB[["域", "组合", "起", "年化%", "最大回撤%", "基准年化%", "比域基准每年多%", "信息比率", "相对最大回撤%", "月度跑赢%", "平均保留风格数", "无保留风格的月数"]].round(1).to_string(index=False))

import matplotlib  # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.ticker import FuncFormatter, LogLocator, NullFormatter  # noqa: E402

plt.rcParams["font.sans-serif"] = ["Hiragino Sans GB", "Arial Unicode MS"]; plt.rcParams["axes.unicode_minus"] = False
C_EW, C_STY, C_B = "#d1495b", "#2a78d6", "#8a929b"


def logfmt(ax):
    ax.set_yscale("log"); ax.yaxis.set_major_locator(LogLocator(subs=(1, 1.5, 2, 3, 5, 7)))
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}")); ax.yaxis.set_minor_formatter(NullFormatter())


def grid(kind: str):
    fig, axs = plt.subplots(6, 3, figsize=(18, 26)); T = TAB.set_index(["域", "组合"])
    for ax, nm in zip(axs.flat, DOMS):
        s = SER[nm].dropna(subset=["ew", "bench"]); x = s.index + pd.offsets.MonthEnd(1)       # 横轴 = 持有月
        a, b2 = T.loc[(nm, "现行等权 (含残差)")], T.loc[(nm, "风格增强等权 (不含残差)")]
        x = x.insert(0, s.index[0])                                                              # 起点 (首个信号月末) = 1
        cp = lambda r: np.concatenate([[1.0], (1 + r).cumprod().values])  # noqa: E731
        ew, sty, bn = cp(s["ew"]), cp(s["sty"].fillna(s["bench"])), cp(s["bench"])
        if kind == "绝对":
            ax.plot(x, bn, color=C_B, lw=1.4, ls="--", label=f"域基准 {a['基准年化%']:.1f}%")
            ax.plot(x, sty, color=C_STY, lw=1.5, label=f"风格增强等权 {b2['年化%']:.1f}% (回撤 {b2['最大回撤%']:.0f}%)")
            ax.plot(x, ew, color=C_EW, lw=2.0, label=f"现行等权 {a['年化%']:.1f}% (回撤 {a['最大回撤%']:.0f}%)")
            ax.set_title(f"{nm}", loc="left", fontsize=12.5)
        else:
            ax.plot(x, sty / bn, color=C_STY, lw=1.5, label=f"风格增强等权 每年多 {b2['比域基准每年多%']:.1f}, 信息比率 {b2['信息比率']:.2f}, 相对回撤 {b2['相对最大回撤%']:.0f}%")
            ax.plot(x, ew / bn, color=C_EW, lw=2.0, label=f"现行等权 每年多 {a['比域基准每年多%']:.1f}, 信息比率 {a['信息比率']:.2f}, 相对回撤 {a['相对最大回撤%']:.0f}%")
            ax.axhline(1, color=C_B, lw=0.8)
            ax.set_title(f"{nm}  (月度跑赢 {a['月度跑赢%']:.0f}% / {b2['月度跑赢%']:.0f}%)", loc="left", fontsize=12.5)
        logfmt(ax); ax.grid(alpha=0.25); ax.legend(fontsize=8.5, frameon=False, loc="upper left")
    head = "绝对净值 (扣费后; 对数坐标; 括号内为最大回撤)" if kind == "绝对" else "相对域基准的净值 (扣费后; 对数坐标; 每年多 = 对数超额年化, 百分点)"
    fig.suptitle(f"各投资域的风格增强等权组合 · {head}\n红 = 现行等权 (保留风格的增强 + 残差增强, 个股层面合成); 蓝 = 只把保留风格的增强等权 (不含残差); 灰 = 域基准 (域内流通市值加权)",
                 fontsize=14, x=0.01, ha="left")
    fig.tight_layout(rect=(0, 0, 1, 0.965)); fig.savefig(OUT / f"domain_style_ew_{'abs' if kind == '绝对' else 'rel'}.png", dpi=85); plt.close(fig)


grid("绝对"); grid("相对")
print("DONE", OUT)
