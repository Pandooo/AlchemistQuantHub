"""r1 回测报告图表 + 六件套汇总 (读 backtest_r1.py / paper_caliber.py / 训练器 preds 的产物)。

输出 rounds/r1/report/: *.png + six_pack.csv + yearly_ic.csv
"""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

plt.rcParams["font.sans-serif"] = ["Hiragino Sans GB", "Arial Unicode MS", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False

R1 = Path(__file__).resolve().parents[1] / "rounds" / "r1"
OUT = R1 / "report"
VAR = {"jkp13": ("PRISM_VQ_JKP13", "JKP 13 主题"), "rq10": ("PRISM_VQ_RQ10", "米筐十维"),
       "style6": ("PRISM_VQ_STYLE6", "六风格超额")}
COLORS = {"jkp13": "#2a6fdb", "rq10": "#d9822b", "style6": "#2e9e6b"}


def run_dir(v: str, window: str = "common_2022_2025", g: int = 10) -> Path:
    return R1 / "factors" / VAR[v][0] / f"{window}_g{g}"


def daily_rank_ic(df: pd.DataFrame) -> pd.Series:
    def f(x):
        x = x.dropna()
        return x["pred"].rank().corr(x["ret5"].rank()) if len(x) > 2 else np.nan
    return df.groupby("date")[["pred", "ret5"]].apply(f).dropna()


def fig_cum_ic():
    fig, ax = plt.subplots(figsize=(10, 4.6))
    rows = []
    for v, (_, name) in VAR.items():
        ens = pd.read_parquet(R1 / "preds" / v / "test_ensemble.parquet")
        ic = daily_rank_ic(ens)
        ic = ic[ic.index <= "2025-12-31"]
        ax.plot(ic.index, ic.cumsum(), color=COLORS[v], label=f"{name} (均值 {ic.mean():.4f})")
        by = ic.groupby(ic.index.year).agg(["mean", lambda s: (s > 0).mean()])
        for y, r in by.iterrows():
            rows.append({"variant": name, "year": y, "rank_ic": r.iloc[0], "ic_win_rate": r.iloc[1]})
        seeds = []
        for s in range(5):
            t = pd.read_parquet(R1 / "preds" / v / f"test_s{s}.parquet")
            si = daily_rank_ic(t)
            seeds.append(si[si.index <= "2025-12-31"].cumsum())
        sd = pd.concat(seeds, axis=1)
        ax.fill_between(sd.index, sd.min(axis=1), sd.max(axis=1), color=COLORS[v], alpha=0.12, lw=0)
    x = pd.bdate_range("2022-01-04", "2025-12-31")
    ax.plot(x, 0.0646 * np.arange(1, len(x) + 1) * (969 / len(x)), color="#888", ls="--", lw=1,
            label="原文 RankIC 0.0646 的斜率")
    ax.set_title("测试期累计日 RankIC (5 种子集成; 阴影 = 5 个单种子的范围)")
    ax.legend(loc="upper left", fontsize=9)
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(OUT / "cum_rank_ic.png", dpi=130)
    plt.close(fig)
    pd.DataFrame(rows).to_csv(OUT / "yearly_ic.csv", index=False)


def fig_group_fan():
    fig, axes = plt.subplots(1, 3, figsize=(15, 4.4), sharey=True)
    for ax, (v, (_, name)) in zip(axes, VAR.items()):
        d = run_dir(v)
        gn = pd.read_parquet(d / "group_nav.parquet")
        bench = pd.read_parquet(d / "long_nav.parquet")["benchmark_nav"]
        cmap = plt.get_cmap("RdYlGn")
        for i, c in enumerate(gn.columns):
            ax.plot(gn.index, gn[c] / bench, color=cmap(i / (len(gn.columns) - 1)), lw=1.4 if i in (0, 9) else 0.9,
                    label=f"G{i + 1}" if i in (0, 4, 9) else None)
        ax.axhline(1, color="#555", lw=0.8)
        ax.xaxis.set_major_locator(mdates.YearLocator())
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
        ax.set_title(f"{name}: 十组净值 ÷ 沪深300")
        ax.grid(alpha=0.3)
    axes[0].legend(fontsize=8)
    fig.suptitle("平台口径 (周度调仓, T+1 收盘, 单边千 1.5) 2022–2025: 十组相对净值", y=1.02)
    fig.tight_layout()
    fig.savefig(OUT / "group_relative_nav.png", dpi=130, bbox_inches="tight")
    plt.close(fig)


def fig_long_excess():
    fig, ax = plt.subplots(figsize=(10, 4.4))
    for v, (_, name) in VAR.items():
        for w, ls in (("common_2022_2025", "-"), ("full", ":")):
            d = run_dir(v, w)
            if not (d / "long_nav.parquet").exists():
                continue
            ln = pd.read_parquet(d / "long_nav.parquet")
            lab = f"{name} 第10组 ÷ 沪深300" if w == "common_2022_2025" else None
            ax.plot(ln.index, ln["long_relative_nav"], color=COLORS[v], ls=ls, label=lab)
    ax.axhline(1, color="#555", lw=0.8)
    ax.set_title("多头端 (第 10 组, 约 30 只) 相对沪深300 走势; 虚线 = 延伸到数据末端")
    ax.legend(fontsize=9)
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(OUT / "long_relative_nav.png", dpi=130)
    plt.close(fig)


def fig_group_bars():
    fig, axes = plt.subplots(1, 3, figsize=(15, 3.8), sharey=True)
    for ax, (v, (_, name)) in zip(axes, VAR.items()):
        gs = pd.read_parquet(run_dir(v) / "group_summary.parquet")
        bench = pd.read_parquet(run_dir(v) / "long_nav.parquet")["benchmark_nav"]
        b_ann = bench.iloc[-1] ** (252 / len(bench)) - 1
        ax.bar(gs["group"], gs["annualized_return"] * 100, color=[plt.get_cmap("RdYlGn")(i / 9) for i in range(10)])
        ax.axhline(b_ann * 100, color="#333", ls="--", lw=1, label=f"沪深300 {b_ann * 100:.1f}%")
        ax.set_title(f"{name}: 各组年化 (%, 已扣费)")
        ax.legend(fontsize=8)
        ax.grid(alpha=0.3, axis="y")
    fig.tight_layout()
    fig.savefig(OUT / "group_annualized_bar.png", dpi=130)
    plt.close(fig)


def fig_paper_caliber():
    fig, ax = plt.subplots(figsize=(10, 4.4))
    for v, (_, name) in VAR.items():
        p = R1 / "preds" / v / "paper_caliber_daily_qlib.parquet"
        if not p.exists():
            continue
        d = pd.read_parquet(p)
        d = d[d.index <= "2025-12-31"]
        ax.plot(d.index, np.exp(np.log1p(d["net"]).cumsum()), color=COLORS[v], label=f"{name} 扣费净值")
        ax.plot(d.index, np.exp(np.log1p(d["return"]).cumsum()), color=COLORS[v], ls=":", lw=1)
    b = pd.read_parquet(R1 / "preds" / "jkp13" / "paper_caliber_daily_qlib.parquet")["bench"]
    b = b[b.index <= "2025-12-31"]
    ax.plot(b.index, np.exp(np.log1p(b).cumsum()), color="#333", lw=1.2, label="沪深300")
    x = pd.bdate_range("2022-01-04", "2024-12-31")
    ax.plot(x, np.exp(np.log(1.3077) * np.arange(len(x)) / 252), color="#888", ls="--", lw=1,
            label="原文年化 30.77% 的轨迹 (2022–2024)")
    ax.axvline(pd.Timestamp("2024-12-31"), color="#aaa", lw=0.8)
    ax.set_title("原文口径 (Qlib TopK30 / 每日换 5 只 / 买 5bp 卖 15bp): 绝对净值, 点线 = 未扣费")
    ax.legend(fontsize=9)
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(OUT / "paper_caliber_excess.png", dpi=130)
    plt.close(fig)


def six_pack():
    rows = []
    for v, (_, name) in VAR.items():
        ens = pd.read_parquet(R1 / "preds" / v / "test_ensemble.parquet")
        ic = daily_rank_ic(ens)
        ic = ic[ic.index <= "2025-12-31"]
        for g in (10, 20):
            d = run_dir(v, g=g)
            s = pd.read_parquet(d / "summary.parquet").iloc[0]
            rows.append({"变体": name, "分组": g, "RankIC均值": ic.mean(), "IC胜率": (ic > 0).mean(),
                         "多头年化": s["long_annualized_return"], "多头相对年化": s["long_relative_annualized_return"],
                         "多头最大回撤": s["max_drawdown"], "相对最大回撤": s["relative_max_drawdown"],
                         "多空累计": s["long_short_cumulative_return"]})
    pd.DataFrame(rows).to_csv(OUT / "six_pack.csv", index=False)
    return pd.DataFrame(rows)


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    fig_cum_ic()
    fig_group_fan()
    fig_long_excess()
    fig_group_bars()
    fig_paper_caliber()
    print(six_pack().round(4).to_string())
    print(json.dumps({p.name: p.stat().st_size for p in OUT.glob("*.png")}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
