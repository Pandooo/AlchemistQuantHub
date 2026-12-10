"""单轮回测汇报图 (时序为主体): 每个因子一行 —— 十组相对净值扇形 / 多头端绝对与相对净值 / 累计 Rank IC, 另附分组年化柱状图。

只读平台标准产物 (group_nav / long_nav / cumulative_ic / ic_series / group_summary / summary / params.json), 不重算回测数值。

    .venv/bin/python3 factor/panyue/tonglian_factors/exploration/plot_round.py --round r1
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

plt.rcParams["font.sans-serif"] = ["Hiragino Sans GB", "Arial Unicode MS"]
plt.rcParams["axes.unicode_minus"] = False

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
FACTORS = [
    ("L2_TAIL_LCVOLES1", "小单卖出反弹占比 (反向)"),
    ("L2_TAIL_HCVOLES2", "小单买入浮亏占比 (正向)"),
    ("L2_TAIL_LCPES", "小单卖出反弹偏离 (正向)"),
]


def _month_ends() -> set:
    from quant_core.matrix import MatrixAdapter
    cal = MatrixAdapter().get_matrix("ricequant_cn_eq_stock_quote_1d_close", start="2020-01-01").index
    cal = pd.DatetimeIndex(cal.get_level_values(-1) if isinstance(cal, pd.MultiIndex) else cal)
    return set(pd.Series(cal, index=cal).groupby(cal.to_period("M")).max()) - {pd.Timestamp("2025-09-30")}


MONTH_ENDS: set = set()


def load(rd: Path, code: str) -> dict:
    d = rd / "factors" / code
    return {
        "group_nav": pd.read_parquet(d / "group_nav.parquet"),
        "long_nav": pd.read_parquet(d / "long_nav.parquet"),
        "ic": pd.read_parquet(d / "ic_series.parquet").iloc[:, 0].dropna(),
        "groups": pd.read_parquet(d / "group_summary.parquet"),
        "summary": pd.read_parquet(d / "summary.parquet").iloc[0],
        "params": json.loads((d / "params.json").read_text(encoding="utf-8")),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--round", default="r1")
    a = ap.parse_args()
    MONTH_ENDS.update(_month_ends())
    rd = ROOT / "rounds" / a.round
    out = rd / "charts"
    out.mkdir(parents=True, exist_ok=True)
    data = {c: load(rd, c) for c, _ in FACTORS}

    fig, axes = plt.subplots(len(FACTORS), 3, figsize=(18, 4.4 * len(FACTORS)))
    cmap = plt.get_cmap("RdYlGn")
    for i, (code, name) in enumerate(FACTORS):
        d = data[code]
        bench = d["long_nav"]["benchmark_nav"]
        gn = d["group_nav"]
        ax = axes[i, 0]
        n = gn.shape[1]
        for j, col in enumerate(gn.columns):
            ax.plot(gn.index, gn[col] / bench, color=cmap(j / max(n - 1, 1)), lw=1.2 if j in (0, n - 1) else 0.7,
                    label=f"G{j + 1}" if j in (0, n - 1) else None)
        ax.axhline(1, color="grey", lw=0.6)
        ax.set_title(f"{name}\n十组相对中证全指净值 (红=G1 → 绿=G{n})", fontsize=10)
        ax.legend(fontsize=8, loc="upper left")
        ax = axes[i, 1]
        ln = d["long_nav"]
        ax.plot(ln.index, ln["group_top_long_nav"], color="#1f77b4", label="多头组 (扣费) 绝对净值")
        ax.plot(ln.index, ln["group_top_benchmark_nav"], color="grey", label="中证全指")
        ax.plot(ln.index, ln["group_top_relative_nav"], color="#d62728", label="多头相对净值")
        ax.axhline(1, color="grey", lw=0.6)
        s = d["summary"]
        ax.set_title(f"多头端: 年化 {s['long_annualized_return']:.1%} / 相对年化 {s['long_relative_annualized_return']:.1%}", fontsize=10)
        ax.legend(fontsize=8, loc="upper left")
        ax = axes[i, 2]
        # 平台对 direction=low 已把得分取负后再算 IC, ic_series 本身就是方向调整后的; 只取月末信号日 (月度调仓)
        ic_adj = d["ic"][[x in MONTH_ENDS for x in d["ic"].index]]
        ax.bar(ic_adj.index, ic_adj.values, width=20, color=np.where(ic_adj > 0, "#d62728", "#2ca02c"), alpha=0.5, label="月度 Rank IC")
        ax2 = ax.twinx()
        ax2.plot(ic_adj.index, ic_adj.cumsum(), color="black", lw=1.2, label="累计")
        ax.set_title(f"月末信号 Rank IC (方向调整后) 均值 {ic_adj.mean():.2%} / 胜率 {(ic_adj > 0).mean():.0%} / t {ic_adj.mean() / ic_adj.std() * np.sqrt(len(ic_adj)):.2f}", fontsize=10)
        ax.axhline(0, color="grey", lw=0.6)
    fig.tight_layout()
    fig.savefig(out / "timeseries.png", dpi=110)
    plt.close(fig)

    fig, axes = plt.subplots(1, len(FACTORS), figsize=(18, 4))
    for i, (code, name) in enumerate(FACTORS):
        g = data[code]["groups"]
        ax = axes[i]
        ax.bar(g["group"], g["annualized_return"], color=[cmap(j / (len(g) - 1)) for j in range(len(g))])
        ax.axhline(0, color="grey", lw=0.6)
        ax.set_title(f"{name}: 分组年化 (扣费)", fontsize=10)
        ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:.0%}"))
    fig.tight_layout()
    fig.savefig(out / "group_bar.png", dpi=110)
    plt.close(fig)
    print(out)


if __name__ == "__main__":
    main()
