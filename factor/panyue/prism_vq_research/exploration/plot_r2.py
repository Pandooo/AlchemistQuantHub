"""r2 回测报告图表 + 六件套汇总 (读 backtest_r2.py 产物 rounds/r2/factors/<config>/<variant>/g{10,20}/)。

输出 rounds/r2/report/: *.png + six_pack.csv + yearly_long_relative.csv + turnover.csv + style_attribution.csv
换手为近似值: 按平台调仓日取第 10 组 (前 10%) 成分, 单边换手 = 1 − 与上期重合比例; 年化费用 ≈ 单边换手 × 2 × 千 1.5 × 年调仓次数。
双周 (固定 10 日) 的多头端: lightbacktest 主结果只用第一个起点, 其余 9 个起点单独存在 start_offset_long_nav;
本报告按 SPEC.7.5 "多起点平均" 取 10 个起点日收益等权合成 (10 个错开调仓日的子组合各占一份); 十组扇形与分组柱状图仍是第一个起点。
"""

from __future__ import annotations

from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

plt.rcParams["font.sans-serif"] = ["Hiragino Sans GB", "Arial Unicode MS", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False

R2 = Path(__file__).resolve().parents[1] / "rounds" / "r2"
OUT = R2 / "report"
CFG = {"h05_l20": "周度 (5 日标签, 20 日回看)", "h10_l20": "双周 (10 日标签, 20 日回看)",
       "h20_l20": "月度 (20 日标签, 20 日回看)", "h20_l60": "月度 (20 日标签, 60 日回看)"}
REB_PER_YEAR = {"h05_l20": 52, "h10_l20": 25.2, "h20_l20": 12, "h20_l60": 12}
VAR = {"jkp13": "JKP 13 主题", "rq10": "米筐十维", "style6": "六风格超额"}
COLORS = {"jkp13": "#2a6fdb", "rq10": "#d9822b", "style6": "#2e9e6b"}
FEE = 0.0015
COMMON_END = "2025-12-31"     # 三套先验共同窗口终点 (JKP 只到 2025 年底); 主表用它, 到数据末端的另列
BARRA = ("beta", "momentum", "size", "earnings_yield", "residual_volatility", "growth", "book_to_price",
         "leverage", "liquidity", "non_linear_size")
BARRA_CN = {"beta": "贝塔", "momentum": "动量", "size": "市值", "earnings_yield": "盈利收益率",
            "residual_volatility": "残差波动", "growth": "成长", "book_to_price": "账面市值比",
            "leverage": "杠杆", "liquidity": "流动性", "non_linear_size": "非线性市值"}


def d_(c: str, v: str, g: int = 10) -> Path:
    return R2 / "factors" / c / v / f"g{g}"


def _years(ax):
    ax.xaxis.set_major_locator(mdates.YearLocator(2))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    ax.grid(alpha=0.3)


def _ann(nav: pd.Series) -> float:
    nav = nav.dropna()
    return float(nav.iloc[-1] / nav.iloc[0]) ** (252 / max(len(nav) - 1, 1)) - 1


def _mdd(nav: pd.Series) -> float:
    return float((nav / nav.cummax() - 1).min())


def long_frame(c: str, v: str, g: int = 10) -> pd.DataFrame:
    """多头端净值 / 基准 / 相对净值; 双周取 10 个起点等权合成 (见模块说明)。"""
    ln = pd.read_parquet(d_(c, v, g) / "long_nav.parquet")[["long_nav", "benchmark_nav", "long_relative_nav"]]
    so = pd.read_parquet(d_(c, v, g) / "start_offset_long_nav.parquet")
    if c == "h10_l20" and so.shape[1] > 1:
        comp = (1 + so.pct_change().fillna(0).mean(axis=1)).cumprod()
        ln = ln.assign(long_nav=comp.reindex(ln.index), long_relative_nav=comp.reindex(ln.index) / ln["benchmark_nav"])
    return ln


def fig_cum_ic():
    fig, axes = plt.subplots(1, 4, figsize=(18, 4.2), sharey=True)
    for ax, (c, name) in zip(axes, CFG.items()):
        for v, vn in VAR.items():
            ic = pd.read_parquet(d_(c, v) / "ic_series.parquet").iloc[:, 0].dropna()
            ax.plot(ic.index, ic.cumsum(), color=COLORS[v], label=f"{vn} 均值 {ic.mean():.3f}")
        ax.set_title(name, fontsize=10)
        ax.legend(fontsize=8, loc="upper left")
        _years(ax)
    fig.suptitle("累计 RankIC (平台口径: 各自持有期的未来收益, 沪深300 成分, 2016 起逐年滚动样本外)", y=1.02)
    fig.tight_layout()
    fig.savefig(OUT / "cum_rank_ic.png", dpi=130, bbox_inches="tight")
    plt.close(fig)


def fig_long_relative():
    fig, axes = plt.subplots(1, 4, figsize=(18, 4.2), sharey=True)
    for ax, (c, name) in zip(axes, CFG.items()):
        for v, vn in VAR.items():
            ln = long_frame(c, v)
            com = ln.loc[:COMMON_END, "long_relative_nav"]
            ax.plot(ln.index, ln["long_relative_nav"], color=COLORS[v],
                    label=f"{vn} 2016–2025 年化超额 {_ann(com) * 100:+.1f}%")
        ax.axhline(1, color="#555", lw=0.8)
        ax.axvline(pd.Timestamp(COMMON_END), color="#999", ls=":", lw=1)
        ax.set_title(name, fontsize=10)
        ax.legend(fontsize=8, loc="upper left")
        _years(ax)
    fig.suptitle("多头端 (第 10 组, 约 30 只) 净值 ÷ 沪深300 (已扣单边千 1.5, T+1 收盘调仓; 双周为 10 个起点合成; "
                 "点线 = 三套共同窗口终点 2025-12-31, 之后 JKP 无数据)", y=1.02)
    fig.tight_layout()
    fig.savefig(OUT / "long_relative_nav.png", dpi=130, bbox_inches="tight")
    plt.close(fig)


def fig_group_fan():
    fig, axes = plt.subplots(4, 3, figsize=(15, 14), sharey=True)
    cmap = plt.get_cmap("RdYlGn")
    for r, (c, name) in enumerate(CFG.items()):
        for k, (v, vn) in enumerate(VAR.items()):
            ax = axes[r, k]
            gn = pd.read_parquet(d_(c, v) / "group_nav.parquet")
            bench = pd.read_parquet(d_(c, v) / "long_nav.parquet")["benchmark_nav"].reindex(gn.index)
            n = len(gn.columns)
            for i, col in enumerate(gn.columns):
                ax.plot(gn.index, gn[col] / bench, color=cmap(i / (n - 1)), lw=1.4 if i in (0, n - 1) else 0.8,
                        label=f"G{i + 1}" if i in (0, n - 1) else None)
            ax.axhline(1, color="#555", lw=0.8)
            ax.set_title(f"{name} · {vn}", fontsize=9)
            _years(ax)
            if r == 0 and k == 0:
                ax.legend(fontsize=8)
    fig.suptitle("十组净值 ÷ 沪深300 (G1 = 打分最低, G10 = 打分最高)", y=1.0)
    fig.tight_layout()
    fig.savefig(OUT / "group_relative_nav.png", dpi=110, bbox_inches="tight")
    plt.close(fig)


def fig_group_bars():
    fig, axes = plt.subplots(4, 3, figsize=(15, 12), sharey=True)
    for r, (c, name) in enumerate(CFG.items()):
        for k, (v, vn) in enumerate(VAR.items()):
            ax = axes[r, k]
            gs = pd.read_parquet(d_(c, v) / "group_summary.parquet")
            b = _ann(pd.read_parquet(d_(c, v) / "long_nav.parquet")["benchmark_nav"])
            ax.bar(range(1, len(gs) + 1), gs["annualized_return"] * 100,
                   color=[plt.get_cmap("RdYlGn")(i / (len(gs) - 1)) for i in range(len(gs))])
            ax.axhline(b * 100, color="#333", ls="--", lw=1, label=f"沪深300 {b * 100:.1f}%")
            ax.set_title(f"{name} · {vn}", fontsize=9)
            ax.legend(fontsize=7)
            ax.grid(alpha=0.3, axis="y")
    fig.suptitle("各组年化收益 (%, 已扣费)", y=1.0)
    fig.tight_layout()
    fig.savefig(OUT / "group_annualized_bar.png", dpi=110, bbox_inches="tight")
    plt.close(fig)


def fig_offsets():
    fig, axes = plt.subplots(1, 3, figsize=(16, 4.2), sharey=True)
    for ax, (v, vn) in zip(axes, VAR.items()):
        so = pd.read_parquet(d_("h10_l20", v) / "start_offset_long_nav.parquet")
        bench = pd.read_parquet(d_("h10_l20", v) / "long_nav.parquet")["benchmark_nav"]
        for col in so.columns:
            ax.plot(so.index, so[col] / bench, color="#999", lw=0.7)
        comp = long_frame("h10_l20", v)["long_relative_nav"]
        ax.plot(comp.index, comp, color=COLORS[v], lw=2,
                label=f"10 个起点合成 2016–2025 年化超额 {_ann(comp.loc[:COMMON_END]) * 100:+.1f}%")
        fin = (so.iloc[-1] / bench.iloc[-1])
        ax.set_title(f"双周 · {vn}: 单起点终值 {fin.min():.2f}–{fin.max():.2f}", fontsize=10)
        ax.axhline(1, color="#555", lw=0.8)
        ax.legend(fontsize=8, loc="upper left")
        _years(ax)
    fig.suptitle("双周调仓对起点敏感: 灰线 = 10 个错开 1–9 个交易日起步的单起点多头端 ÷ 沪深300", y=1.02)
    fig.tight_layout()
    fig.savefig(OUT / "biweekly_offsets.png", dpi=130, bbox_inches="tight")
    plt.close(fig)


def yearly_table() -> pd.DataFrame:
    rows = {}
    for c, name in CFG.items():
        for v, vn in VAR.items():
            rel = long_frame(c, v)["long_relative_nav"].dropna()
            ye = rel.groupby(rel.index.year).last()
            prev = ye.shift(1).fillna(rel.iloc[0])
            rows[f"{name.split(' ')[0]}{'·60日' if c == 'h20_l60' else ''} · {vn}"] = ye / prev - 1
    t = pd.DataFrame(rows).T
    t.to_csv(OUT / "yearly_long_relative.csv")
    fig, ax = plt.subplots(figsize=(13, 5.6))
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
    ax.set_title("逐年多头端 (第 10 组) 相对沪深300 超额 (%, 已扣费; 2026 年为年初至数据末端)")
    fig.tight_layout()
    fig.savefig(OUT / "yearly_long_relative.png", dpi=130)
    plt.close(fig)
    return t


def _rebalance_dates(c: str, idx: pd.DatetimeIndex) -> list[pd.DatetimeIndex]:
    s = pd.Series(idx, index=idx)
    if c == "h05_l20":
        return [pd.DatetimeIndex(s.groupby(idx.to_period("W-FRI")).max().values)]
    if c in ("h20_l20", "h20_l60"):
        return [pd.DatetimeIndex(s.groupby(idx.to_period("M")).max().values)]
    return [idx[o::10] for o in range(10)]


def turnover_table() -> pd.DataFrame:
    rows = []
    for c, name in CFG.items():
        for v, vn in VAR.items():
            ps = pd.read_parquet(d_(c, v) / "processed_score.parquet")
            ps = ps[ps.notna().sum(axis=1) > 0]
            tos = []
            for dates in _rebalance_dates(c, pd.DatetimeIndex(ps.index)):
                prev = None
                for dt in dates:
                    x = ps.loc[dt].dropna()
                    top = set(x[x.rank(pct=True) > 0.9].index)
                    if prev:
                        tos.append(1 - len(top & prev) / max(len(top), 1))
                    prev = top
            to = float(np.mean(tos))
            rows.append({"周期": name, "先验": vn, "每次单边换手": to, "年调仓次数": REB_PER_YEAR[c],
                         "年化单边换手": to * REB_PER_YEAR[c], "年化费用估算": to * 2 * FEE * REB_PER_YEAR[c]})
    t = pd.DataFrame(rows)
    t.to_csv(OUT / "turnover.csv", index=False)
    return t


def _rank_rows(a: np.ndarray) -> np.ndarray:
    """逐行 (截面) 百分位秩, NaN 保留。"""
    return pd.DataFrame(a).rank(axis=1, pct=True).to_numpy()


def style_table() -> pd.DataFrame:
    """打分与十维风格暴露 (滞后 1 个交易日) 的截面秩相关; 风格中性后 RankIC = 打分秩对十维暴露截面回归的残差
    与模型标签收益的秩相关 (同 r1 口径)。标签收益 = preds 里的 ret (T+1 收盘起 H 日)。"""
    from quant_core.matrix import MatrixAdapter
    ma = MatrixAdapter()
    expo = {}
    rows = []
    for c, name in CFG.items():
        for v, vn in VAR.items():
            df = pd.read_parquet(R2 / "preds" / c / v / "oos_ensemble.parquet")
            sc = df.pivot(index="date", columns="symbol", values="pred").sort_index()
            rt = df.pivot(index="date", columns="symbol", values="ret").reindex_like(sc)
            if not expo:
                for b in BARRA:
                    m = ma.get_matrix(f"mkt_cn_eq_stock_barra_cne5_1d_{b}", start="2015-12-01", warn_stale=False)
                    expo[b] = m.sort_index()
            X = np.stack([expo[b].shift(1).reindex(index=sc.index, columns=sc.columns).to_numpy(float)
                          for b in BARRA], axis=2)                                        # 日 × 股 × 10
            S, R = _rank_rows(sc.to_numpy(float)), _rank_rows(rt.to_numpy(float))
            corr = {b: [] for b in BARRA}
            ic_raw, ic_neu = [], []
            for t in range(len(sc)):
                ok = np.isfinite(S[t]) & np.isfinite(R[t])
                if ok.sum() < 50:
                    continue
                Xt = X[t][ok]
                mu, sd = np.nanmean(Xt, 0), np.nanstd(Xt, 0)
                Z = np.nan_to_num((Xt - mu) / np.where(sd > 0, sd, 1))
                for j, b in enumerate(BARRA):
                    xr = pd.Series(Xt[:, j]).rank().to_numpy()
                    if np.isfinite(xr).sum() > 50:
                        corr[b].append(pd.Series(S[t][ok]).corr(pd.Series(xr), method="pearson"))
                A = np.column_stack([np.ones(ok.sum()), Z])
                resid = S[t][ok] - A @ np.linalg.lstsq(A, S[t][ok], rcond=None)[0]
                r = pd.Series(R[t][ok])
                ic_raw.append(pd.Series(S[t][ok]).corr(r))
                ic_neu.append(pd.Series(resid).rank().corr(r))
            ic_raw, ic_neu = np.array(ic_raw), np.array(ic_neu)
            row = {"周期": name, "先验": vn, **{BARRA_CN[b]: float(np.nanmean(corr[b])) for b in BARRA},
                   "RankIC": float(np.nanmean(ic_raw)), "风格中性后RankIC": float(np.nanmean(ic_neu)),
                   "保留比例": float(np.nanmean(ic_neu) / np.nanmean(ic_raw)),
                   "中性后IC胜率": float(np.nanmean(ic_neu > 0))}
            rows.append(row)
            print(f"[style] {c} {v} RankIC {row['RankIC']:.4f} 中性后 {row['风格中性后RankIC']:.4f}", flush=True)
    t = pd.DataFrame(rows)
    t.to_csv(OUT / "style_attribution.csv", index=False)
    return t


def six_pack() -> pd.DataFrame:
    rows = []
    for win, end in (("2016–2025 共同窗口", COMMON_END), ("至数据末端", None)):
        for c, name in CFG.items():
            for v, vn in VAR.items():
                for g in (10, 20):
                    d = d_(c, v, g)
                    ic = pd.read_parquet(d / "ic_series.parquet").iloc[:, 0].dropna()
                    ln = long_frame(c, v, g)
                    ls = pd.read_parquet(d / "long_short_returns.parquet")["long_short_return"].fillna(0)
                    if end:
                        ic, ln, ls = ic[ic.index <= end], ln[ln.index <= end], ls[ls.index <= end]
                    rows.append({"窗口": win, "周期": name, "先验": vn, "分组": g, "终点": str(ln.index.max().date()),
                                 "RankIC均值": ic.mean(), "IC胜率": (ic > 0).mean(),
                                 "多头年化": _ann(ln["long_nav"]), "多头相对年化": _ann(ln["long_relative_nav"]),
                                 "多头最大回撤": _mdd(ln["long_nav"]), "相对最大回撤": _mdd(ln["long_relative_nav"]),
                                 "多空累计": float((1 + ls).prod() - 1), "沪深300年化": _ann(ln["benchmark_nav"])})
    t = pd.DataFrame(rows)
    t.to_csv(OUT / "six_pack.csv", index=False)
    return t


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    fig_cum_ic()
    fig_long_relative()
    fig_group_fan()
    fig_group_bars()
    fig_offsets()
    pd.set_option("display.width", 250)
    print(yearly_table().mul(100).round(1).to_string())
    print(six_pack().round(4).to_string())
    print(turnover_table().round(4).to_string())
    print(style_table().round(3).to_string())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
