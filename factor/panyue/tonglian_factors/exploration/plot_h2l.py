"""H2L 35 因子月度回测汇报 (时序为主): 十组相对净值扇形 7×5 网格 / 分组年化 7×5 网格 / 分家族累计 IC, 外加汇总表。

只读平台标准产物 (group_nav / long_nav / ic_series / group_summary / params.json); IC 只取月末信号日
(平台 ic_series 对 direction=low 已按方向调整)。

    .venv/bin/python3 factor/panyue/tonglian_factors/exploration/plot_h2l.py --round r2
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from scipy.stats import spearmanr  # noqa: E402

plt.rcParams["font.sans-serif"] = ["Hiragino Sans GB", "Arial Unicode MS"]
plt.rcParams["axes.unicode_minus"] = False
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[3]))
FAMILY = {
    "分钟收益矩": ["MIN_IRET_SKEW_AVE", "MIN_IRET_SKEW_STD", "MIN_IRET_STD_AVE", "MIN_IRET_STD_STD", "MIN_RET_STD_AVE",
               "MIN_RET_STD_STD", "FUZZY_VOV", "AMP_STD", "RSJ_RATIO", "UP_VOL_RATIO"],
    "日内收益 / 反转": ["INT_RET", "INT_RET_1H", "INT_RET_2H", "INT_RET_3H", "INT_RET_4H", "INT_RET_DE1", "RET_VOL_W"],
    "换手 / 成交分布": ["TR_1H", "TR_2H", "TR_3H", "TR_4H", "MIN_VOL_STD_AVE", "MIN_VOL_STD_STD", "MIN_VOL_SKEW_AVE",
                  "MIN_VOL_SKEW_STD", "OCVP", "OC_BCVP", "BCVP_5MIN", "BCVP_15MIN", "VWCE"],
    "量价相关 / 其他": ["PV_CORR", "RV_CORR", "MIN_BETA", "ILLIQ", "VWCR"],
}


def month_ends() -> set:
    from quant_core.matrix import MatrixAdapter
    cal = MatrixAdapter().get_matrix("ricequant_cn_eq_stock_quote_1d_close", start="2020-01-01").index
    cal = pd.DatetimeIndex(cal.get_level_values(-1) if isinstance(cal, pd.MultiIndex) else cal)
    return set(pd.Series(cal, index=cal).groupby(cal.to_period("M")).max())


def load(fd: Path, me: set) -> dict:
    gn = pd.read_parquet(fd / "group_nav.parquet")
    ln = pd.read_parquet(fd / "long_nav.parquet")
    ic = pd.read_parquet(fd / "ic_series.parquet").iloc[:, 0].dropna()
    ic = ic[[d in me for d in ic.index]]
    gs = pd.read_parquet(fd / "group_summary.parquet")
    p = json.loads((fd / "params.json").read_text(encoding="utf-8"))
    r = gn.pct_change().fillna(0)
    yrs = len(r) / 244
    ann = lambda x: (1 + x).prod() ** (1 / yrs) - 1  # noqa: E731
    ew = r.mean(1)
    return {"gn": gn, "bench": ln["benchmark_nav"], "ic": ic, "gs": gs, "dir": p.get("direction"),
            "row": {"月末IC均值": ic.mean(), "IC胜率": (ic > 0).mean(), "t值": ic.mean() / ic.std() * np.sqrt(len(ic)),
                    "单调性ρ": spearmanr(range(len(gs)), gs["annualized_return"])[0],
                    "多头年化": gs["annualized_return"].iloc[-1], "多头-十组均值": ann(r.iloc[:, -1] - ew),
                    "空头-十组均值": ann(r.iloc[:, 0] - ew), "多空年化": ann(r.iloc[:, -1] - r.iloc[:, 0])}}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--round", default="r2")
    a = ap.parse_args()
    rd = HERE.parent / "rounds" / a.round
    specs = {c: (n, d, t, dr) for c, n, d, t, dr in json.loads((HERE / "_h2l_specs.json").read_text(encoding="utf-8"))}
    me = month_ends()
    data = {c: load(rd / "factors" / c, me) for c in specs if (rd / "factors" / c / "group_nav.parquet").exists()}
    order = [c for fam in FAMILY.values() for c in fam if c in data]
    tab = pd.DataFrame([{"因子": c, "中文名": specs[c][0], "DER": specs[c][1], "变换": specs[c][2], "FAA方向": specs[c][3],
                         "家族": next(k for k, v in FAMILY.items() if c in v), **data[c]["row"]} for c in order])
    tab = tab.sort_values("t值", ascending=False)
    out = rd / "charts"
    out.mkdir(parents=True, exist_ok=True)
    tab.to_csv(out / "h2l_summary.csv", index=False)
    pd.set_option("display.width", 250)
    print(tab.drop(columns=["DER"]).round(4).to_string(index=False))

    cmap = plt.get_cmap("RdYlGn")
    nr, nc = 7, 5
    fig, axes = plt.subplots(nr, nc, figsize=(25, 26), sharex=True)
    for ax, c in zip(axes.flat, order):
        d = data[c]
        rel = d["gn"].div(d["bench"], axis=0)
        n = rel.shape[1]
        for j, col in enumerate(rel.columns):
            ax.plot(rel.index, rel[col], color=cmap(j / (n - 1)), lw=1.3 if j in (0, n - 1) else 0.5)
        ax.axhline(1, color="grey", lw=0.5)
        r = d["row"]
        ax.set_title(f"{c} {specs[c][0]} ({'正' if specs[c][3] > 0 else '反'}向)\nIC {r['月末IC均值']:.2%} t {r['t值']:.2f} · 单调 {r['单调性ρ']:.2f}", fontsize=9)
        ax.tick_params(labelsize=7)
    for ax in axes.flat[len(order):]:
        ax.axis("off")
    fig.suptitle("H2L 35 因子 · 十组相对中证全指净值 (红 = G1 空头端 → 绿 = G10 多头端, 按 FAA 方向) · 月度调仓 2020-02 ~ 2026-10", fontsize=14)
    fig.tight_layout(rect=(0, 0, 1, 0.98))
    fig.savefig(out / "h2l_fan.png", dpi=90)
    plt.close(fig)

    fig, axes = plt.subplots(nr, nc, figsize=(25, 22))
    for ax, c in zip(axes.flat, order):
        g = data[c]["gs"]
        ax.bar(range(1, len(g) + 1), g["annualized_return"], color=[cmap(j / (len(g) - 1)) for j in range(len(g))])
        ax.axhline(0, color="grey", lw=0.5)
        ax.set_title(f"{c} {specs[c][0]}", fontsize=9)
        ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:.0%}"))
        ax.tick_params(labelsize=7)
    for ax in axes.flat[len(order):]:
        ax.axis("off")
    fig.suptitle("H2L 35 因子 · 十组年化收益 (扣费, G1 → G10)", fontsize=14)
    fig.tight_layout(rect=(0, 0, 1, 0.98))
    fig.savefig(out / "h2l_group_bar.png", dpi=90)
    plt.close(fig)

    fig, axes = plt.subplots(2, 2, figsize=(20, 11))
    for ax, (fam, codes) in zip(axes.flat, FAMILY.items()):
        cm = plt.get_cmap("tab10" if len(codes) <= 10 else "tab20")
        for i, c in enumerate([x for x in codes if x in data]):
            ic = data[c]["ic"]
            ax.plot(ic.index, ic.cumsum(), color=cm(i), lw=1.3, label=f"{c} ({ic.mean():.2%})")
        ax.axhline(0, color="grey", lw=0.6)
        ax.set_title(f"{fam}: 月末信号 Rank IC 累计 (按 FAA 方向调整)", fontsize=11)
        ax.legend(fontsize=7, ncol=2, loc="upper left")
    fig.tight_layout()
    fig.savefig(out / "h2l_cum_ic.png", dpi=100)
    plt.close(fig)
    print(out)


if __name__ == "__main__":
    main()
