#!/usr/bin/env python3
"""US_RNN_WEEKLY 因子分析 — 标准六件套 + 相位检验。

## 为什么不用 `run_score_backtest`

平台的 `quant_core.factor.backtest.run_score_backtest` 的**净值段委托 RQAlpha**
(A 股引擎, 见经验 [[run-score-backtest-gross-nofee]]), 它按 order_book_id 建仓 ——
本因子的股票轴是 gild `chain_id` (`g7000001` 形态), 不是 A 股代码, 于是**建不了仓**:
实测 20 个分组的净值全程恒为 1.0、`sharpe=NaN`, 而同一次运行的 IC 段 (纯 pandas)
正常给出 0.1075。手工复现证明数据本身没问题 (Top5% 月度 NET 年化 +12.34%)。

[[us_abcm_research]] 解法是项目层 driver 包装 RQAlpha + 213 行 `us_execution.py`
(整数股求解 / 分红现金流 / 退市清算 / 僵尸持仓核验, SPEC §7.3 二十余行参数) ——
那是**交易级**回测。本 skill 阶段要的是**因子分析口径**, 两者目标不同。

## 本脚本的口径 (与交易级回测的差别, 必须随结果一起报出)

| 项 | 本脚本 | 交易级 (abcm driver) |
|---|---|---|
| 持仓 | 等权、可分数股 | 整数股, 有可负担性求解 |
| 收益 | 全收益复权价的日收益 | 逐笔成交 + 分红现金流入账 |
| 费用 | 单边 0.0015 × 换手 (P13) | 逐 order 精确计费 |
| 退市 | 价格消失即退出 | oracle 提前强退 + 逐日重试清仓 |
| 停牌/不可交易 | 不建模 | 合法 bar gate |

结论用途: 判断因子**有没有经济价值、头部是否单调、是否只是相位假象**。
不用于容量估计、实盘成本估计或 standard 入库的最终收益认定。

## P13 口径 (硬约束)

T0 出信号 → **T+1 收盘**建仓; 单边综合费率 **0.0015** (买卖对称、含税、纯比例),
换手部分双边计。月末调仓 = 月内最后一个交易日出信号, 次日收盘成交。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

RESEARCH_DIR = Path(__file__).resolve().parents[1]
ROOT = Path(__file__).resolve().parents[4]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

SINGLE_SIDE_COST = 0.0015          # P13
TRADING_DAYS = 252
MX_CLOSE = "gild_us_eq_stock_1d_close"
MX_ADJ = "gild_us_eq_stock_1d_adj_factor"
BENCH_PRICE = "fmp_global_benchmark_eod_1d_close"          # 价格指数 (不含分红)
BENCH_TOTAL = "fmp_global_benchmark_dividend_adjusted_eod_1d_close"   # 全收益
# 大盘可交易域 (matrix/fmp/us_index_membership.py; 0/1 掩码, 与 gild 价格同轴)
DOMAINS = {
    "all": None,
    "sp500": "fmp_us_eq_index_1d_sp500_member",
    "ndx100": "fmp_us_eq_index_1d_ndx100_member",
}


def _log(m: str) -> None:
    print(f"[analysis] {m}", flush=True)


def apply_domain(score: pd.DataFrame, domain: str) -> pd.DataFrame:
    """把 score 收窄到指定域 —— 域外逐日置 NaN。

    域掩码是逐日的 (成分会调整), 故必须按 (date, chain) 逐格施加, 不能用静态名单。
    """
    matrix_name = DOMAINS[domain]
    if matrix_name is None:
        return score
    from quant_core.data.matrix import MatrixAdapter

    frame = MatrixAdapter().get_matrix(matrix_name)
    if isinstance(frame.index, pd.MultiIndex):
        frame = frame.copy()
        frame.index = pd.to_datetime(frame.index.get_level_values(0))
    mask = frame.reindex(index=score.index, columns=score.columns).to_numpy(dtype="float64")
    out = score.where(np.isfinite(mask) & (mask > 0.5))
    n_before = int(np.isfinite(score.to_numpy()).sum(axis=1).mean())
    n_after = int(np.isfinite(out.to_numpy()).sum(axis=1).mean())
    _log(f"域 {domain}: 逐日有分标的 {n_before} → {n_after}")
    return out


def load_inputs(score_path: Path) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """score + 全收益复权价 + 基准 (价格指数与全收益两版)。"""
    from quant_core.data.matrix import MatrixAdapter

    score = pd.read_parquet(score_path)
    adapter = MatrixAdapter()

    def flat(name: str) -> pd.DataFrame:
        frame = adapter.get_matrix(name)
        if isinstance(frame.index, pd.MultiIndex):
            frame = frame.copy()
            frame.index = pd.to_datetime(frame.index.get_level_values(0))
        return frame.sort_index()

    price = (flat(MX_CLOSE) * flat(MX_ADJ)).reindex(columns=score.columns)
    price = price.loc[(price.index >= score.index[0]) & (price.index <= score.index[-1])]

    marks: dict[str, pd.Series] = {}
    for label, matrix, col in (
        ("^GSPC (价格指数, 不含分红)", BENCH_PRICE, "^GSPC"),
        ("^IXIC (全收益)", BENCH_TOTAL, "^IXIC"),
    ):
        frame = flat(matrix)
        if col in frame.columns:
            marks[label] = frame[col].dropna()
    _log(f"score {score.shape} | 复权价 {price.shape} | 基准 {list(marks)}")
    return score, price, marks


def _daily_nav(
    price: pd.DataFrame, holdings: list[tuple[pd.Timestamp, pd.Timestamp, np.ndarray]],
) -> pd.Series:
    """按持仓区间累计等权日收益 → 日度净值; 每次换仓在建仓日扣双边费用。

    `holdings` 每项 = (建仓日, 平仓日, 成分列索引)。区间左闭右闭, 相邻区间首尾相接。
    """
    values = price.to_numpy(dtype="float64")
    dates = price.index
    pos = {d: i for i, d in enumerate(dates)}
    nav_dates, nav_values = [], []
    nav = 1.0
    prev: set[int] = set()

    for entry, exit_, cols in holdings:
        i0, i1 = pos[entry], pos[exit_]
        current = set(cols.tolist())
        # 换手 = 新旧持仓的对称差占比; 首建仓视为全额换入
        turnover = 1.0 if not prev else 1.0 - len(current & prev) / max(len(current), 1)
        nav *= 1.0 - SINGLE_SIDE_COST * turnover * 2.0
        prev = current
        nav_dates.append(entry)
        nav_values.append(nav)
        for t in range(i0 + 1, i1 + 1):
            p0, p1 = values[t - 1, cols], values[t, cols]
            ok = np.isfinite(p0) & np.isfinite(p1) & (p0 > 0)
            if ok.sum() == 0:
                nav_dates.append(dates[t]); nav_values.append(nav); continue
            nav *= 1.0 + float((p1[ok] / p0[ok] - 1.0).mean())
            nav_dates.append(dates[t]); nav_values.append(nav)
    return pd.Series(nav_values, index=pd.DatetimeIndex(nav_dates)).groupby(level=0).last()


def rebalance_dates(
    price: pd.DataFrame, score: pd.DataFrame, mode: str, period: int = 20, phase: int = 0,
) -> list[pd.Timestamp]:
    """信号日序列。`month_end` = 每月最后一个交易日; `fixed` = 每 period 日, 起点偏移 phase。"""
    common = [d for d in price.index if d in set(score.index)]
    if mode == "month_end":
        series = pd.Series(common, index=pd.DatetimeIndex(common))
        return series.groupby([series.index.year, series.index.month]).last().tolist()
    return common[phase::period]


def group_backtest(
    score: pd.DataFrame, price: pd.DataFrame, *, n_groups: int,
    mode: str = "month_end", period: int = 20, phase: int = 0,
) -> dict:
    """分 n_groups 组 (G1=最低分, G{n}=最高分), 逐组算日度净值。"""
    signals = rebalance_dates(price, score, mode, period, phase)
    pos = {d: i for i, d in enumerate(price.index)}
    # 每组的持仓区间: 信号日 t → 建仓 t+1, 持有到下个信号日 t' 的 t'+1
    per_group: dict[int, list] = {g: [] for g in range(n_groups)}
    n_used = 0
    for k in range(len(signals) - 1):
        t0, t1 = pos[signals[k]], pos[signals[k + 1]]
        if t0 + 1 > t1 or t1 + 1 >= len(price.index):
            continue
        s = score.loc[signals[k]].reindex(price.columns).to_numpy(dtype="float64")
        entry_px = price.iloc[t0 + 1].to_numpy(dtype="float64")
        ok = np.isfinite(s) & np.isfinite(entry_px) & (entry_px > 0)
        if ok.sum() < n_groups * 10:
            continue
        order = np.argsort(np.where(ok, s, np.nan), kind="stable")[: int(ok.sum())]
        chunks = np.array_split(order, n_groups)     # chunks[0] = 最低分
        for g, cols in enumerate(chunks):
            per_group[g].append((price.index[t0 + 1], price.index[t1 + 1], cols))
        n_used += 1

    navs = {f"G{g + 1}": _daily_nav(price, per_group[g]) for g in range(n_groups)}
    return {"nav": pd.DataFrame(navs).sort_index(), "n_periods": n_used,
            "signals": signals, "mode": mode, "period": period, "phase": phase}


def long_short_nav(nav: pd.DataFrame, n_groups: int) -> pd.Series:
    """多空净值 = 逐日 (多头日收益 − 空头日收益) 累乘。

    因子分析口径的市场中性读数: 两腿各自等权、各自已计入 P13 单边费用, 不建模融券成本
    与保证金占用 —— 它回答的是「因子的截面排序有没有钱」, 不是「这个组合能不能实盘」。
    """
    top, bottom = nav[f"G{n_groups}"], nav["G1"]
    r = top.pct_change().fillna(0.0) - bottom.pct_change().fillna(0.0)
    return (1.0 + r).cumprod()


def perf_stats(nav: pd.Series, bench: pd.Series | None = None) -> dict:
    """年化 / 波动 / Sharpe / 最大回撤 (+ 相对基准的同口径指标)。"""
    nav = nav.dropna()
    if len(nav) < 2:
        return {}
    years = (nav.index[-1] - nav.index[0]).days / 365.25
    total = float(nav.iloc[-1] / nav.iloc[0] - 1.0)
    ann = float((nav.iloc[-1] / nav.iloc[0]) ** (1 / years) - 1.0) if years > 0 else np.nan
    ret = nav.pct_change().dropna()
    vol = float(ret.std() * np.sqrt(TRADING_DAYS))
    dd = float((nav / nav.cummax() - 1.0).min())
    out = {"total_return": total, "annualized": ann, "volatility": vol,
           "sharpe": float(ann / vol) if vol > 1e-12 else np.nan,
           "max_drawdown": dd, "calmar": float(ann / abs(dd)) if dd < -1e-12 else np.nan,
           "years": float(years)}
    if bench is not None:
        b = bench.reindex(nav.index).ffill()
        b = b / b.iloc[0]
        rel = nav / nav.iloc[0] / b
        b_ann = float(b.iloc[-1] ** (1 / years) - 1.0) if years > 0 else np.nan
        out.update({
            "benchmark_annualized": b_ann,
            "excess_annualized": ann - b_ann,
            "relative_total": float(rel.iloc[-1] - 1.0),
            "relative_max_drawdown": float((rel / rel.cummax() - 1.0).min()),
        })
    return out


def ic_stats(score: pd.DataFrame, price: pd.DataFrame, horizon: int = 20) -> dict:
    """逐日截面 RankIC (score vs 前瞻 horizon 日收益) —— 六件套的 ①②。

    前瞻收益口径与训练标签一致: `close[t+h+1] / close[t+1] − 1` (T+1 建仓 T+h+1 平仓)。
    """
    common = [d for d in price.index if d in set(score.index)]
    px = price.loc[common].to_numpy(dtype="float64")
    sc = score.loc[common].reindex(columns=price.columns).to_numpy(dtype="float64")
    n = len(common)
    rows = []
    for t in range(n - horizon - 1):
        fwd = px[t + horizon + 1] / px[t + 1] - 1.0
        m = np.isfinite(sc[t]) & np.isfinite(fwd)
        if m.sum() < 100:
            continue
        a = pd.Series(sc[t][m]).rank().to_numpy()
        b = pd.Series(fwd[m]).rank().to_numpy()
        rows.append((common[t], float(np.corrcoef(a, b)[0, 1]), int(m.sum())))
    series = pd.DataFrame(rows, columns=["date", "rank_ic", "n"]).set_index("date")
    ic = series.rank_ic
    return {"series": series, "mean": float(ic.mean()), "median": float(ic.median()),
            "std": float(ic.std()), "win_rate": float((ic > 0).mean()),
            "icir_annual": float(ic.mean() / ic.std() * np.sqrt(TRADING_DAYS)),
            "n_days": int(len(ic)),
            "by_year": ic.groupby(ic.index.year).agg(["mean", "size",
                                                      lambda s: float((s > 0).mean())])}


def phase_check(score: pd.DataFrame, price: pd.DataFrame, *, n_groups: int = 20,
                period: int = 20, phases=(0, 5, 10, 15), bench: pd.Series | None = None) -> pd.DataFrame:
    """相位检验 (经验 [[rebalance-phase-sensitivity]]): 同一份分数, 固定 period 步长,
    起点偏移 0/5/10/15 各跑一次。单相位选出的配置一律不作数。"""
    rows = []
    for ph in phases:
        res = group_backtest(score, price, n_groups=n_groups, mode="fixed",
                             period=period, phase=ph)
        top = res["nav"][f"G{n_groups}"]
        st = perf_stats(top, bench)
        rows.append({"phase": ph, "n_periods": res["n_periods"],
                     "annualized": st.get("annualized"),
                     "excess_annualized": st.get("excess_annualized"),
                     "max_drawdown": st.get("max_drawdown"),
                     "sharpe": st.get("sharpe")})
    return pd.DataFrame(rows).set_index("phase")


def render_charts(out_dir: Path, nav20: pd.DataFrame, nav10: pd.DataFrame,
                  ic: dict, bench: dict, n_groups: int = 20) -> list[str]:
    """六件套的 ④⑤⑥ 图表。"""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    # macOS 自带 CJK 字体; 不设则标题里的中文全变成缺字方框
    matplotlib.rcParams["font.sans-serif"] = [
        "Arial Unicode MS", "Hiragino Sans GB", "Heiti TC", "DejaVu Sans"]
    matplotlib.rcParams["axes.unicode_minus"] = False

    out_dir.mkdir(parents=True, exist_ok=True)
    files = []

    # ④ 多头净值时序 (20 组 / 10 组 + 基准)
    fig, ax = plt.subplots(figsize=(11, 5.5))
    top20 = nav20[f"G{n_groups}"]
    ax.plot(top20.index, top20 / top20.iloc[0], lw=1.6, label=f"多头 G{n_groups} (20组)")
    n_small = nav10.shape[1]
    top10 = nav10[f"G{n_small}"]
    ax.plot(top10.index, top10 / top10.iloc[0], lw=1.3, alpha=.8,
            label=f"多头 G{n_small} ({n_small}组)")
    for label, series in bench.items():
        b = series.reindex(top20.index).ffill()
        ax.plot(b.index, b / b.iloc[0], lw=1.1, ls="--", alpha=.75, label=label)
    ax.set_title("多头净值时序 (月末调仓, T+1 收盘建仓, NET 单边 0.0015)")
    ax.set_ylabel("净值"); ax.legend(fontsize=8); ax.grid(alpha=.3)
    f = out_dir / "long_nav.png"; fig.tight_layout(); fig.savefig(f, dpi=130); plt.close(fig)
    files.append(f.name)

    # ⑤ 分组累计收益柱状图
    fig, axes = plt.subplots(1, 2, figsize=(13, 4.6))
    for ax, nav, n in ((axes[0], nav20, n_groups), (axes[1], nav10, nav10.shape[1])):
        cum = [(nav[f"G{g}"].iloc[-1] / nav[f"G{g}"].iloc[0] - 1) * 100 for g in range(1, n + 1)]
        colors = ["#c0392b" if v < 0 else "#2e86c1" for v in cum]
        ax.bar([f"G{g}" for g in range(1, n + 1)], cum, color=colors)
        rho = pd.Series(cum).corr(pd.Series(range(n)), method="spearman")
        ax.set_title(f"{n} 组累计收益 (%)   单调性 ρ={rho:+.3f}")
        ax.tick_params(axis="x", rotation=90 if n == 20 else 0, labelsize=7)
        ax.grid(alpha=.3, axis="y"); ax.axhline(0, color="k", lw=.8)
    f = out_dir / "group_cumulative.png"; fig.tight_layout(); fig.savefig(f, dpi=130); plt.close(fig)
    files.append(f.name)

    # 附: 多空净值 (对数轴 —— 空头端极强时线性轴会把多头压成一条平线)
    fig, ax = plt.subplots(figsize=(11, 4.6))
    for nav, n in ((nav20, n_groups), (nav10, nav10.shape[1])):
        lbl = f"{n}组"
        ls = long_short_nav(nav, n)
        ax.plot(ls.index, ls, lw=1.5, label=f"多空 G{n}−G1 ({lbl})")
    ax.set_yscale("log"); ax.axhline(1.0, color="k", lw=.8, ls=":")
    ax.set_title("多空净值 (对数轴, 两腿各自等权 NET; 未建模融券成本)")
    ax.legend(fontsize=8); ax.grid(alpha=.3, which="both")
    f = out_dir / "long_short_nav.png"; fig.tight_layout(); fig.savefig(f, dpi=130); plt.close(fig)
    files.append(f.name)

    # ⑥ 多头相对基准走势
    fig, ax = plt.subplots(figsize=(11, 4.6))
    for label, series in bench.items():
        b = series.reindex(top20.index).ffill()
        rel = (top20 / top20.iloc[0]) / (b / b.iloc[0])
        ax.plot(rel.index, rel, lw=1.4, label=f"G{n_groups} / {label}")
    ax.axhline(1.0, color="k", lw=.8, ls=":")
    ax.set_title("多头相对基准走势 (相对净值)"); ax.set_ylabel("相对净值")
    ax.legend(fontsize=8); ax.grid(alpha=.3)
    f = out_dir / "long_relative.png"; fig.tight_layout(); fig.savefig(f, dpi=130); plt.close(fig)
    files.append(f.name)

    # 附: IC 时序与累计 IC
    fig, axes = plt.subplots(2, 1, figsize=(11, 6), sharex=True)
    s = ic["series"].rank_ic
    axes[0].bar(s.index, s, width=2, color=np.where(s > 0, "#2e86c1", "#c0392b"), alpha=.65)
    axes[0].axhline(0, color="k", lw=.8)
    axes[0].set_title(f"逐日 RankIC (均值 {ic['mean']:+.4f}, 胜率 {ic['win_rate']:.1%})")
    axes[1].plot(s.index, s.cumsum(), lw=1.4, color="#1a5276")
    axes[1].set_title("累计 RankIC"); axes[1].grid(alpha=.3)
    f = out_dir / "ic_series.png"; fig.tight_layout(); fig.savefig(f, dpi=130); plt.close(fig)
    files.append(f.name)
    return files


def main() -> int:
    ap = argparse.ArgumentParser(description="US_RNN_WEEKLY 因子分析 (标准六件套 + 相位检验)")
    ap.add_argument("--score", default=None)
    ap.add_argument("--out", default=None)
    ap.add_argument("--horizon", type=int, default=20)
    ap.add_argument("--skip-phase", action="store_true")
    ap.add_argument("--domain", default="all", choices=list(DOMAINS),
                    help="评价域: all=宽域 / sp500 / ndx100 (后两者见 matrix/fmp/us_index_membership.py)")
    ap.add_argument("--groups", default=None,
                    help="分组数, 逗号分隔; 默认 all→20,10  sp500→10,5  ndx100→5,3")
    args = ap.parse_args()

    round_dir = RESEARCH_DIR / "rounds" / "r1"
    score_path = Path(args.score) if args.score else round_dir / "factors/US_RNN_WEEKLY/score.parquet"
    default_out = round_dir / "analysis" if args.domain == "all" else round_dir / f"analysis_{args.domain}"
    out_dir = Path(args.out) if args.out else default_out
    out_dir.mkdir(parents=True, exist_ok=True)

    score, price, bench = load_inputs(score_path)
    score = apply_domain(score, args.domain)
    # 小域没法切 20 组 (NDX 域内仅约 96 只), 组数随域缩小
    default_groups = {"all": (20, 10), "sp500": (10, 5), "ndx100": (5, 3)}[args.domain]
    n_big, n_small = ([int(x) for x in args.groups.split(",")] if args.groups else default_groups)

    _log("① ② IC 统计")
    ic = ic_stats(score, price, horizon=args.horizon)
    _log(f"  RankIC 均值 {ic['mean']:+.4f} 胜率 {ic['win_rate']:.1%} ICIR {ic['icir_annual']:.2f}")

    _log("③ 分组回测 (月末调仓)")
    res20 = group_backtest(score, price, n_groups=n_big)
    res10 = group_backtest(score, price, n_groups=n_small)
    _log(f"  {n_big} 组 {res20['n_periods']} 期 / {n_small} 组 {res10['n_periods']} 期")

    main_bench = bench.get("^GSPC (价格指数, 不含分红)")
    stats = {}
    for tag, res, n in ((f"g{n_big}", res20, n_big), (f"g{n_small}", res10, n_small)):
        for label, series in bench.items():
            stats[f"{tag}_top_vs_{'gspc' if 'GSPC' in label else 'ixic'}"] = perf_stats(
                res["nav"][f"G{n}"], series)
        stats[f"{tag}_bottom"] = perf_stats(res["nav"]["G1"], main_bench)
        stats[f"{tag}_long_short"] = perf_stats(long_short_nav(res["nav"], n))
        cum = [(res["nav"][f"G{g}"].iloc[-1] / res["nav"][f"G{g}"].iloc[0] - 1) for g in range(1, n + 1)]
        stats[f"{tag}_monotonicity_rho"] = float(
            pd.Series(cum).corr(pd.Series(range(n)), method="spearman"))
        stats[f"{tag}_group_cumulative"] = cum

    phase_df = None
    if not args.skip_phase:
        _log("★ 相位检验 (20 日步长, 起点偏移 0/5/10/15)")
        phase_df = phase_check(score, price, n_groups=n_big, bench=main_bench)
        _log("\n" + phase_df.round(4).to_string())

    _log("图表")
    charts = render_charts(out_dir, res20["nav"], res10["nav"], ic, bench, n_groups=n_big)

    res20["nav"].to_parquet(out_dir / f"group_nav_{n_big}.parquet")
    res10["nav"].to_parquet(out_dir / f"group_nav_{n_small}.parquet")
    ic["series"].to_parquet(out_dir / "ic_series.parquet")
    if phase_df is not None:
        phase_df.to_parquet(out_dir / "phase_check.parquet")
    payload = {
        "ic": {k: v for k, v in ic.items() if k not in ("series", "by_year")},
        "ic_by_year": {int(y): {"mean": float(r["mean"]), "n": int(r["size"]),
                                "win_rate": float(r.iloc[2])}
                       for y, r in ic["by_year"].iterrows()},
        "stats": stats,
        "phase_check": phase_df.to_dict(orient="index") if phase_df is not None else None,
        "charts": charts,
        "domain": args.domain,
        "n_groups": [n_big, n_small],
        "caliber": {
            "rebalance": "月末信号 → T+1 收盘建仓 (P13)",
            "cost": f"单边 {SINGLE_SIDE_COST} 双边计换手 (P13)",
            "weighting": "等权, 可分数股",
            "engine": "因子分析口径, 非交易级 (无整数股/分红现金流/退市清算/停牌门)",
            "benchmark_note": "^GSPC 是价格指数不含分红, 会高估超额约 1.5pp/年; ^IXIC 为全收益但截止 2026-07-16",
        },
    }
    (out_dir / "analysis.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
    _log(f"产物 → {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
