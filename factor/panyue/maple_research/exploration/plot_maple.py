"""MAPLE 回测报告图表 + 六件套汇总 (读 backtest_maple.py 产物 rounds/<轮次>/backtest/<week|month>/g{10,20}/)。

输出 rounds/<轮次>/report/: *.png + six_pack.csv + yearly_long_relative.csv + turnover.csv + style_attribution.csv
- 主基准 = 沪深300 域内等权 (SPEC.7.2); 另给多头端 ÷ 沪深300 价格指数 (不含分红), 便于与 PRISM-VQ r2 横向比较。
- 换手为近似值: 按调仓日取第 10 组 (前 10%) 成分, 单边换手 = 1 − 与上期重合比例; 年化费用 ≈ 单边换手 × 2 × 千 1.5 × 年调仓次数。
- 风格归因: 打分与十维 CNE5 暴露 (滞后 1 日) 的截面秩相关; 中性后 RankIC = 打分秩对十维暴露截面回归残差与 5 日标签的秩相关。
用法 (AQH 根目录): .venv/bin/python3 factor/panyue/maple_research/exploration/plot_maple.py [--round r1]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

plt.rcParams["font.sans-serif"] = ["Hiragino Sans GB", "Arial Unicode MS", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False

PROJECT = Path(__file__).resolve().parents[1]
ROOT = PROJECT.parents[2]
sys.path.insert(0, str(ROOT))

MODES = {"week": "周度 (周末信号, 下周首日收盘调仓)", "month": "月度 (月末信号, 次月首日收盘调仓)"}
REB_PER_YEAR = {"week": 52, "month": 12}
COLORS = {"week": "#2a6fdb", "month": "#d9822b"}
FEE = 0.0015
INDEX_FIELD, INDEX_COL = "ricequant_cn_eq_index_quote_1d_close", "000300.XSHG"
BARRA = ("beta", "momentum", "size", "earnings_yield", "residual_volatility", "growth", "book_to_price",
         "leverage", "liquidity", "non_linear_size")
BARRA_CN = {"beta": "贝塔", "momentum": "动量", "size": "市值", "earnings_yield": "盈利收益率",
            "residual_volatility": "残差波动", "growth": "成长", "book_to_price": "账面市值比",
            "leverage": "杠杆", "liquidity": "流动性", "non_linear_size": "非线性市值"}


class Ctx:
    def __init__(self, rnd: str):
        self.rnd = PROJECT / "rounds" / rnd
        self.out = self.rnd / "report"
        self.out.mkdir(parents=True, exist_ok=True)
        self._index: pd.Series | None = None

    def d(self, mode: str, g: int = 10) -> Path:
        return self.rnd / "backtest" / mode / f"g{g}"

    def index_close(self) -> pd.Series:
        if self._index is None:
            from quant_core.matrix import MatrixAdapter
            m = MatrixAdapter(str(ROOT / ".data" / "matrix")).get_matrix(INDEX_FIELD, start="2015-06-01",
                                                                          warn_stale=False)
            self._index = m[INDEX_COL].astype(float).sort_index()
        return self._index

    def long(self, mode: str, g: int = 10) -> pd.DataFrame:
        """多头端净值 + 等权基准 + 相对等权; 另算相对沪深300 价格指数。"""
        ln = pd.read_parquet(self.d(mode, g) / "long_nav.parquet")[["long_nav", "benchmark_nav", "long_relative_nav"]]
        idx = self.index_close().reindex(ln.index).ffill()
        idx = idx / idx.iloc[0]
        return ln.assign(index_nav=idx, long_rel_index=ln["long_nav"] / idx)


def _years(ax):
    ax.xaxis.set_major_locator(mdates.YearLocator(1))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%y"))
    ax.grid(alpha=0.3)


def _ann(nav: pd.Series) -> float:
    nav = nav.dropna()
    return float(nav.iloc[-1] / nav.iloc[0]) ** (252 / max(len(nav) - 1, 1)) - 1


def _mdd(nav: pd.Series) -> float:
    return float((nav / nav.cummax() - 1).min())


def fig_long_relative(c: Ctx):
    fig, axes = plt.subplots(1, 2, figsize=(15, 4.6), sharey=True)
    for ax, (bk, bname) in zip(axes, (("long_relative_nav", "沪深300 域内等权 (主基准)"),
                                      ("long_rel_index", "沪深300 价格指数 (不含分红, 对照 PRISM-VQ)"))):
        for mode, name in MODES.items():
            for g, ls in ((10, "-"), (20, "--")):
                ln = c.long(mode, g)
                ax.plot(ln.index, ln[bk], color=COLORS[mode], ls=ls, lw=1.3,
                        label=f"{name.split(' ')[0]} · {g} 组 年化超额 {_ann(ln[bk]) * 100:+.1f}%")
        ax.axhline(1, color="#555", lw=0.8)
        ax.set_title(f"多头端净值 ÷ {bname}", fontsize=10)
        ax.legend(fontsize=8, loc="upper left")
        _years(ax)
    fig.suptitle("MAPLE 多头端 (10 组约 28 只 / 20 组约 14 只) 相对走势, 已扣单边千 1.5, T+1 收盘调仓, 2016 起逐年滚动样本外",
                 y=1.02)
    fig.tight_layout()
    fig.savefig(c.out / "long_relative_nav.png", dpi=130, bbox_inches="tight")
    plt.close(fig)


def fig_group_fan(c: Ctx):
    fig, axes = plt.subplots(1, 2, figsize=(15, 4.8), sharey=True)
    cmap = plt.get_cmap("RdYlGn")
    for ax, (mode, name) in zip(axes, MODES.items()):
        gn = pd.read_parquet(c.d(mode) / "group_nav.parquet")
        bench = pd.read_parquet(c.d(mode) / "long_nav.parquet")["benchmark_nav"].reindex(gn.index)
        n = len(gn.columns)
        for i, col in enumerate(gn.columns):
            ax.plot(gn.index, gn[col] / bench, color=cmap(i / (n - 1)), lw=1.6 if i in (0, n - 1) else 0.8,
                    label=f"第 {i + 1} 组" if i in (0, n - 1) else None)
        ax.axhline(1, color="#555", lw=0.8)
        ax.set_title(name, fontsize=10)
        ax.legend(fontsize=8, loc="upper left")
        _years(ax)
    fig.suptitle("十组净值 ÷ 域内等权 (第 1 组 = 打分最低, 第 10 组 = 打分最高)", y=1.02)
    fig.tight_layout()
    fig.savefig(c.out / "group_relative_nav.png", dpi=130, bbox_inches="tight")
    plt.close(fig)


def fig_group_bars(c: Ctx):
    fig, axes = plt.subplots(2, 2, figsize=(14, 7.5))
    for r, (mode, name) in enumerate(MODES.items()):
        for k, g in enumerate((10, 20)):
            ax = axes[r, k]
            gs = pd.read_parquet(c.d(mode, g) / "group_summary.parquet")
            b = _ann(pd.read_parquet(c.d(mode, g) / "long_nav.parquet")["benchmark_nav"])
            ax.bar(range(1, len(gs) + 1), gs["annualized_return"] * 100,
                   color=[plt.get_cmap("RdYlGn")(i / (len(gs) - 1)) for i in range(len(gs))])
            ax.axhline(b * 100, color="#333", ls="--", lw=1, label=f"域内等权 {b * 100:.1f}%")
            ax.set_title(f"{name} · {g} 组", fontsize=9)
            ax.set_xticks(range(1, len(gs) + 1))
            ax.legend(fontsize=8)
            ax.grid(alpha=0.3, axis="y")
    fig.suptitle("各组年化收益 (%, 已扣费, 2016-01 ~ 2026-08)", y=1.0)
    fig.tight_layout()
    fig.savefig(c.out / "group_annualized_bar.png", dpi=130, bbox_inches="tight")
    plt.close(fig)


def fig_cum_ic(c: Ctx):
    """左: 平台口径 (各自持有期收益); 右: 日度 5 日标签 RankIC 的累计与逐年。"""
    fig, axes = plt.subplots(1, 2, figsize=(15, 4.4))
    ax = axes[0]
    for mode, name in MODES.items():
        ic = pd.read_parquet(c.d(mode) / "ic_series.parquet").iloc[:, 0].dropna()
        ax.plot(ic.index, ic.cumsum(), color=COLORS[mode], label=f"{name.split(' ')[0]} 均值 {ic.mean():.3f} 胜率 {(ic > 0).mean():.0%}")
    ax.set_title("平台口径累计 RankIC (调仓日打分 vs 持有期收益)", fontsize=10)
    ax.legend(fontsize=8, loc="upper left")
    _years(ax)
    ax = axes[1]
    t = pd.read_csv(c.rnd / "oos_rank_ic.csv")
    yrs = [x for x in t.columns if x.isdigit()]
    for _, row in t.iterrows():
        main = row["打分"].startswith("综合")
        ax.plot([int(y) for y in yrs], row[yrs].astype(float), marker="o" if main else None,
                lw=2.2 if main else 0.8, color="#222" if main else "#aaa",
                label=row["打分"] if main or row["打分"] == "种子 0" else None)
    ax.axhline(0, color="#555", lw=0.8)
    ax.set_title("逐年日度 RankIC (5 日标签; 粗线 = 24 alpha × 5 种子综合, 灰线 = 单种子)", fontsize=10)
    ax.legend(fontsize=8)
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(c.out / "cum_rank_ic.png", dpi=130, bbox_inches="tight")
    plt.close(fig)


def fig_alpha_corr(c: Ctx):
    t = pd.read_csv(c.rnd / "alpha_corr.csv")
    yrs = [x for x in t.columns if x.isdigit()]
    fig, ax = plt.subplots(figsize=(8, 4))
    for _, row in t.iterrows():
        ax.plot([int(y) for y in yrs], row[yrs].astype(float), marker="o", lw=1, label=f"种子 {int(row['种子'])}")
    ax.axhline(0.731, color="#c33", ls="--", lw=1, label="原文 0.731 (四市场平均, 一次训练)")
    ax.set_title("24 个 alpha 两两截面秩相关 (逐年均值); 2016 为冷启动, 之后逐年热启动", fontsize=10)
    ax.legend(fontsize=8)
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(c.out / "alpha_corr.png", dpi=130, bbox_inches="tight")
    plt.close(fig)


def yearly_table(c: Ctx) -> pd.DataFrame:
    rows = {}
    for mode, name in MODES.items():
        for g in (10, 20):
            ln = c.long(mode, g)
            for bk, bn in (("long_relative_nav", "相对等权"), ("long_rel_index", "相对沪深300")):
                rel = ln[bk].dropna()
                ye = rel.groupby(rel.index.year).last()
                prev = ye.shift(1).fillna(rel.iloc[0])
                rows[f"{name.split(' ')[0]} · {g} 组 · {bn}"] = ye / prev - 1
    t = pd.DataFrame(rows).T
    t.to_csv(c.out / "yearly_long_relative.csv")
    fig, ax = plt.subplots(figsize=(13, 4.8))
    m = t.values * 100
    lim = np.nanmax(np.abs(m))
    im = ax.imshow(m, cmap="RdYlGn", vmin=-lim, vmax=lim, aspect="auto")
    ax.set_xticks(range(t.shape[1]), [str(x) for x in t.columns])
    ax.set_yticks(range(t.shape[0]), t.index, fontsize=9)
    for i in range(m.shape[0]):
        for j in range(m.shape[1]):
            if np.isfinite(m[i, j]):
                ax.text(j, i, f"{m[i, j]:+.1f}", ha="center", va="center", fontsize=8)
    fig.colorbar(im, ax=ax, shrink=0.8, label="%")
    ax.set_title("逐年多头端超额 (%, 已扣费; 2026 年为年初至 08-17)")
    fig.tight_layout()
    fig.savefig(c.out / "yearly_long_relative.png", dpi=130)
    plt.close(fig)
    return t


def turnover_table(c: Ctx) -> pd.DataFrame:
    rows = []
    for mode, name in MODES.items():
        ps = pd.read_parquet(c.d(mode) / "processed_score.parquet")
        ps = ps[ps.notna().sum(axis=1) > 0]
        idx = pd.DatetimeIndex(ps.index)
        s = pd.Series(idx, index=idx)
        per = idx.to_period("W-FRI") if mode == "week" else idx.to_period("M")
        prev, tos = None, []
        for dt in pd.DatetimeIndex(s.groupby(per).max().values):
            x = ps.loc[dt].dropna()
            top = set(x[x.rank(pct=True) > 0.9].index)
            if prev:
                tos.append(1 - len(top & prev) / max(len(top), 1))
            prev = top
        to = float(np.mean(tos))
        rows.append({"周期": name, "每次单边换手": to, "年调仓次数": REB_PER_YEAR[mode],
                     "年化单边换手": to * REB_PER_YEAR[mode], "年化费用估算": to * 2 * FEE * REB_PER_YEAR[mode]})
    t = pd.DataFrame(rows)
    t.to_csv(c.out / "turnover.csv", index=False)
    return t


def _rank_rows(a: np.ndarray) -> np.ndarray:
    return pd.DataFrame(a).rank(axis=1, pct=True).to_numpy()


def style_table(c: Ctx) -> pd.DataFrame:
    from quant_core.matrix import MatrixAdapter
    ma = MatrixAdapter(str(ROOT / ".data" / "matrix"))
    sc = pd.read_parquet(c.rnd / "preds" / "score.parquet").pivot(index="date", columns="symbol", values="score")
    sc = sc.sort_index()
    pack = c.rnd / "cache" / "pack"
    meta = json.loads((pack / "meta.json").read_text(encoding="utf-8"))
    lab = pd.DataFrame(np.load(pack / "label.npy"), index=pd.to_datetime(meta["dates"]), columns=meta["symbols"])
    rt = lab.reindex(index=sc.index, columns=sc.columns)
    X = np.stack([ma.get_matrix(f"mkt_cn_eq_stock_barra_cne5_1d_{b}", start="2015-12-01", warn_stale=False)
                  .sort_index().shift(1).reindex(index=sc.index, columns=sc.columns).to_numpy(float) for b in BARRA], 2)
    S, R = _rank_rows(sc.to_numpy(float)), _rank_rows(rt.to_numpy(float))
    corr = {b: [] for b in BARRA}
    ic_raw, ic_neu, years = [], [], []
    for t in range(len(sc)):
        ok = np.isfinite(S[t]) & np.isfinite(R[t]) & np.isfinite(X[t]).all(1)
        if ok.sum() < 50:
            continue
        Xt = X[t][ok]
        Z = (Xt - Xt.mean(0)) / np.where(Xt.std(0) > 0, Xt.std(0), 1)
        for j, b in enumerate(BARRA):
            corr[b].append(np.corrcoef(S[t][ok], pd.Series(Xt[:, j]).rank().to_numpy())[0, 1])
        A = np.column_stack([np.ones(ok.sum()), Z])
        resid = S[t][ok] - A @ np.linalg.lstsq(A, S[t][ok], rcond=None)[0]
        r = pd.Series(R[t][ok])
        ic_raw.append(pd.Series(S[t][ok]).corr(r))
        ic_neu.append(pd.Series(resid).rank().corr(r))
        years.append(sc.index[t].year)
    ic_raw, ic_neu = np.array(ic_raw), np.array(ic_neu)
    row = {**{BARRA_CN[b]: float(np.nanmean(corr[b])) for b in BARRA}, "RankIC": float(np.nanmean(ic_raw)),
           "风格中性后RankIC": float(np.nanmean(ic_neu)), "保留比例": float(np.nanmean(ic_neu) / np.nanmean(ic_raw)),
           "中性后IC胜率": float(np.nanmean(ic_neu > 0))}
    t = pd.DataFrame([row])
    t.to_csv(c.out / "style_attribution.csv", index=False)
    yy = pd.DataFrame({"年": years, "RankIC": ic_raw, "中性后": ic_neu}).groupby("年").mean()
    yy.to_csv(c.out / "style_neutral_yearly.csv")
    print(yy.round(4).to_string())
    return t


def six_pack(c: Ctx) -> pd.DataFrame:
    rows = []
    for mode, name in MODES.items():
        for g in (10, 20):
            d = c.d(mode, g)
            ic = pd.read_parquet(d / "ic_series.parquet").iloc[:, 0].dropna()
            ln = c.long(mode, g)
            ls = pd.read_parquet(d / "long_short_returns.parquet")["long_short_return"].fillna(0)
            rows.append({"周期": name.split(" ")[0], "分组": g, "起点": str(ln.index.min().date()),
                         "终点": str(ln.index.max().date()), "RankIC均值": ic.mean(), "IC胜率": (ic > 0).mean(),
                         "多头年化": _ann(ln["long_nav"]), "相对等权年化": _ann(ln["long_relative_nav"]),
                         "相对沪深300年化": _ann(ln["long_rel_index"]), "多头最大回撤": _mdd(ln["long_nav"]),
                         "相对等权最大回撤": _mdd(ln["long_relative_nav"]), "多空累计": float((1 + ls).prod() - 1),
                         "域内等权年化": _ann(ln["benchmark_nav"]), "沪深300年化": _ann(ln["index_nav"])})
    t = pd.DataFrame(rows)
    t.to_csv(c.out / "six_pack.csv", index=False)
    return t


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--round", default="r1")
    ap.add_argument("--skip-style", action="store_true")
    a = ap.parse_args(argv)
    c = Ctx(a.round)
    pd.set_option("display.width", 250)
    fig_long_relative(c)
    fig_group_fan(c)
    fig_group_bars(c)
    fig_cum_ic(c)
    fig_alpha_corr(c)
    print(six_pack(c).round(4).to_string())
    print(yearly_table(c).mul(100).round(1).to_string())
    print(turnover_table(c).round(4).to_string())
    if not a.skip_style:
        print(style_table(c).round(3).to_string())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
