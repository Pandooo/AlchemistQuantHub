"""向量化组合回测引擎 — 市场无关, 为美股等非 A 股市场提供执行层。

## 为什么需要它

`run_score_backtest` 的**评分侧**(预处理 / 中性化 / 分组 / 信号调度 / 多空成员选取)
完全与市场无关, 但**执行侧**走 `rqalpha_group_backtest` → RQAlpha, 而那条路是 A 股专用:

- `_is_valid_stock` 是硬编码 A 股后缀白名单 (`.SZ/.SH/.BJ/.XSHE/.XSHG/...`),
  美股 ticker (`AAPL` / `AAPL.XNAS` / `AAPL.US`) 一律 False
- `to_obid` 只做 A 股交易所后缀映射
- 后果不是报错而是**静默空仓**: 全列被滤 → 调仓计划为空 → 所有组合 NAV 恒为 1.0,
  只有基准正常。2026-09-04 实测美股全部 26 条净值列均为 1.0000; 同一失效模式
  在 A 股侧也发生过 (见 `_is_valid_stock` docstring 记录的 r7 刷新事故)

本模块用**纯向量化**的权重/漂移/换手计算替代 RQAlpha 逐单撮合, 复用
`backtest.py` 的全部评分侧组件, 不引入第二套评分口径。

## 口径 (与 A 股路径一致, P13)

- **T0 出信号、T+entry_lag 收盘建仓**; 持有区间收盘到收盘, 下一个建仓日封闭
- 组内**等权**; 20 组按处理后分数升序等分 (G01 最低分)
- **多空两腿定义对称**: `group_top` ↔ 最低分组; `topN` ↔ 最低 N 只
- 费率**单边 0.0015** (`SINGLE_SIDE_COST`, 含印花税、买卖对称、纯比例), 按换手事件扣:
  首期全额建仓 / 中间 `|新权重 − 漂移后旧权重|` / 末期全额清仓
- 多空按**做空实现**计: 资金各半 → 单期 `0.5·r_long − 0.5·r_short`。直接把
  `r_long − r_short` 当组合收益累乘是错的 (空头单期涨超 100% 即 `1+r<0`, 净值
  穿零后 cumprod 无意义)。**但减半不是保证** —— `r_short > 2 + r_long` 时
  (空头单期涨超约 200%) 仍会穿零, 这在经济上就是**爆仓**。故净值单独用
  `_compound_with_ruin` 计算: 一旦触及 ≤0 即置 0 并锁定 (清算不可逆),
  `diagnostics["ruined"]` 记录是否发生及首次发生的事件日

## 向量化要点

价格比值矩阵 `ratio` (n_periods × n_symbols) 一次算出; 组合收益用
`np.bincount` 在 (period × portfolio) 展平维上一次归约, 不逐组合跑独立回测。
换手用成员索引数组的集合运算, 避免物化 (n_periods × n_portfolios × n_symbols)
的稠密权重张量 (7,042 标的 × 334 期 × 42 组合 ≈ 790 MB)。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd

from quant_core.data.rqalpha_bridge.cost import SINGLE_SIDE_COST
from quant_core.factor.backtest import (
    FactorScoreBacktestParams,
    _group_labels,
    _mask_like,
    _normalize_frame,
    _normalize_long_methods,
    _preprocess_scores,
    _select_long_members,
    _select_short_members,
)
from quant_core.factor.rqalpha_group_backtest import (
    fixed_interval_schedule,
    month_end_schedule,
    week_end_schedule,
)

__all__ = [
    "VectorBacktestParams",
    "VectorBacktestResult",
    "run_vector_backtest",
]

TRADING_DAYS_PER_YEAR = 252


@dataclass(frozen=True)
class VectorBacktestParams:
    """向量化回测参数。与 `FactorScoreBacktestParams` 的同名字段语义一致。"""

    rebalance_mode: str = "week_end"
    rebalance_period: int = 5
    entry_lag: int = 1
    n_groups: int = 20
    direction: str = "high"
    long_methods: tuple[str, ...] = ("group_top", "top30")
    standardize: str = "rank_pct"
    winsorize_sigma: float | None = None
    single_side_cost: float = SINGLE_SIDE_COST
    start: str | None = None
    end: str | None = None
    benchmark_name: str = "benchmark"

    def normalized_long_methods(self) -> tuple[str, ...]:
        return _normalize_long_methods(self.long_methods)


@dataclass
class VectorBacktestResult:
    group_nav: pd.DataFrame
    group_returns: pd.DataFrame
    portfolio_nav: pd.DataFrame
    portfolio_returns: pd.DataFrame
    turnover: pd.DataFrame
    summary: pd.DataFrame
    summary_by_year: pd.DataFrame
    diagnostics: dict[str, Any] = field(default_factory=dict)


# ── 内部: 单个组合的逐期净收益 + 换手 ──────────────────────────
def _portfolio_track(
    members: list[np.ndarray],
    ratio: np.ndarray,
    cost: float,
) -> tuple[np.ndarray, np.ndarray]:
    """给定逐期成员索引, 返回 (净收益事件序列, 换手事件序列)。

    成员等权。漂移后权重 = ratio_i / Σratio_members —— 即持有期内价格变动导致的
    权重再分布, 换手按它与下期目标权重之差计, 与 A 股路径同口径。
    """
    n_per = len(members)
    gross = np.zeros(n_per, dtype="float64")
    turn = np.zeros(n_per + 1, dtype="float64")
    prev_idx: np.ndarray | None = None
    prev_w: np.ndarray | None = None

    for i, idx in enumerate(members):
        if len(idx) == 0:
            gross[i] = 0.0
            if prev_idx is not None and len(prev_idx):
                turn[i] = float(np.abs(prev_w).sum())
            prev_idx, prev_w = None, None
            continue
        w = np.full(len(idx), 1.0 / len(idx), dtype="float64")
        r = ratio[i, idx]
        # 未定价成员按持平处理 (ratio 已在调用方填 1.0), 与 A 股路径一致
        gf = float((w * r).sum())
        gross[i] = gf - 1.0

        if prev_idx is None or not len(prev_idx):
            turn[i] = float(w.sum())
        else:
            union = np.union1d(prev_idx, idx)
            new_w = np.zeros(len(union)); new_w[np.searchsorted(union, idx)] = w
            old_w = np.zeros(len(union)); old_w[np.searchsorted(union, prev_idx)] = prev_w
            turn[i] = float(np.abs(new_w - old_w).sum())

        drift = (w * r) / (gf if gf > 0 else 1.0)
        prev_idx, prev_w = idx, drift

    if prev_idx is not None and len(prev_idx):
        turn[-1] = float(np.abs(prev_w).sum())

    gross_ev = np.zeros(n_per + 1, dtype="float64")
    gross_ev[1:] = gross
    return gross_ev - cost * turn, turn


def _compound_with_ruin(returns: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, str]]:
    """逐列复利, 触及 ≤0 即判爆仓: 净值置 0 并锁定 (清算不可逆)。

    朴素 `(1+r).cumprod()` 在穿零后会继续乘, 得到正负跳变的无意义序列 ——
    实测多空腿曾出现终值 −0.123 与 MaxDD −182.6% 这类不成立的数。
    """
    out = pd.DataFrame(index=returns.index, columns=returns.columns, dtype="float64")
    ruined: dict[str, str] = {}
    for col in returns.columns:
        nav, val = [], 1.0
        dead = False
        for dt, r in returns[col].items():
            if dead:
                nav.append(0.0); continue
            val = val * (1.0 + (0.0 if not np.isfinite(r) else float(r)))
            if val <= 0.0:
                dead = True
                ruined[col] = str(pd.Timestamp(dt).date())
                val = 0.0
            nav.append(val)
        out[col] = nav
    return out, ruined


def _metrics(returns: pd.Series, periods_per_year: float,
             benchmark: pd.Series | None = None) -> dict[str, float]:
    r = returns.dropna()
    if r.empty:
        return {}
    nav = (1.0 + r).cumprod()
    years = len(r) / periods_per_year
    final = float(nav.iloc[-1])
    ann = final ** (1.0 / years) - 1.0 if years > 0 and final > 0 else float("nan")
    vol = float(r.std(ddof=1) * np.sqrt(periods_per_year)) if len(r) > 1 else float("nan")
    dd = float((nav / nav.cummax() - 1.0).min())
    out = {
        "total_return": final - 1.0,
        "ann_return": float(ann),
        "ann_vol": vol,
        "sharpe": float(ann / vol) if vol and np.isfinite(vol) and vol > 0 else float("nan"),
        "max_drawdown": dd,
        "win_rate": float((r > 0).mean()),
        "periods": int(len(r)),
    }
    if benchmark is not None:
        b = benchmark.reindex(r.index).dropna()
        if len(b) > 1:
            bn = (1.0 + b).cumprod()
            by = len(b) / periods_per_year
            b_final = float(bn.iloc[-1])
            b_ann = b_final ** (1.0 / by) - 1.0 if by > 0 and b_final > 0 else float("nan")
            out["bench_ann_return"] = float(b_ann)
            out["excess_ann_return"] = out["ann_return"] - float(b_ann)
            out["bench_max_drawdown"] = float((bn / bn.cummax() - 1.0).min())
            common = r.index.intersection(b.index)
            d = (r.reindex(common) - b.reindex(common)).dropna()
            if len(d) > 1:
                te = float(d.std(ddof=1) * np.sqrt(periods_per_year))
                out["tracking_error"] = te
                out["info_ratio"] = float(out["excess_ann_return"] / te) if te > 0 else float("nan")
    return out


def run_vector_backtest(
    score: pd.DataFrame,
    close: pd.DataFrame,
    *,
    params: VectorBacktestParams | None = None,
    tradeable: pd.DataFrame | None = None,
    benchmark_close: pd.Series | None = None,
) -> VectorBacktestResult:
    """向量化组合回测。

    Args:
        score: 因子值 (index=交易日, columns=标的)。**未经处理的原始 score**,
            标准化/去极值由 `params` 驱动, 与 A 股路径同一套 `_preprocess_scores`。
        close: **复权后**价格 (同轴)。调用方负责复权 —— 本引擎不做业务口径判断
            (SPEC 0.3.37: matrix 只出事实, 复权在消费层)。
        tradeable: 可交易掩码; None 表示 `isfinite(close)` 即可交易。
        benchmark_close: 基准价格序列; 对齐到事件日后按事件间收益计。
    """
    params = params or VectorBacktestParams()
    score = _normalize_frame(score, "score")
    close = _normalize_frame(close, "close").reindex(index=score.index, columns=score.columns)

    if params.start:
        score = score.loc[score.index >= pd.Timestamp(params.start)]
        close = close.loc[close.index >= pd.Timestamp(params.start)]
    if params.end:
        score = score.loc[score.index <= pd.Timestamp(params.end)]
        close = close.loc[close.index <= pd.Timestamp(params.end)]
    if score.empty:
        raise ValueError("score 在 start/end 裁剪后为空")

    tradeable_mask = _mask_like(tradeable, score.index, score.columns, default=True)
    priced = close.notna() & (close > 0)
    eligibility = tradeable_mask & priced

    # 复用 A 股路径同一套预处理 (标准化 / 去极值 / 方向), 不另立口径。
    # 中性化留给调用方: 本引擎不内建行业/市值矩阵的市场假设。
    warnings: list[str] = []
    bt_params = FactorScoreBacktestParams(
        standardize=params.standardize,
        winsorize_sigma=params.winsorize_sigma,
        direction=params.direction,
        n_groups=params.n_groups,
        rebalance_mode=params.rebalance_mode,
        rebalance_period=params.rebalance_period,
        entry_lag=params.entry_lag,
    )
    processed = _preprocess_scores(
        score.where(eligibility),
        params=bt_params, industry=None, size=None,
        calendar=close.index, warnings=warnings,
    )

    # 调仓日程复用 A 股同一套生成器 (P13: 月末/周末最后一个交易日出信号, T+lag 建仓)
    sdates = pd.DatetimeIndex(processed.index)
    if params.rebalance_mode == "month_end":
        pairs = month_end_schedule(sdates, sdates, params.entry_lag)
    elif params.rebalance_mode == "week_end":
        pairs = week_end_schedule(sdates, sdates, params.entry_lag)
    else:
        pairs = fixed_interval_schedule(
            sdates, sdates, int(params.rebalance_period), offset=0, entry_lag=params.entry_lag,
        )
    if not pairs:
        raise ValueError("没有可用的 (信号日, 建仓日) 对")

    dates = processed.index
    pos = {d: i for i, d in enumerate(dates)}
    signal_pos = np.array([pos[s] for s, _ in pairs], dtype=int)
    entry_pos = np.array([pos[e] for _, e in pairs], dtype=int)
    exit_pos = np.r_[entry_pos[1:], len(dates) - 1]
    keep = exit_pos > entry_pos
    signal_pos, entry_pos, exit_pos = signal_pos[keep], entry_pos[keep], exit_pos[keep]
    n_per = len(entry_pos)
    if n_per == 0:
        raise ValueError("裁剪后没有有效持有区间")

    close_np = close.to_numpy(dtype="float64")
    ok_np = eligibility.to_numpy(dtype=bool)
    score_np = processed.to_numpy(dtype="float64")

    # ── 价格比值矩阵: 一次算出, 不逐组合重算 ──
    entry_px, exit_px = close_np[entry_pos], close_np[exit_pos]
    with np.errstate(invalid="ignore", divide="ignore"):
        ratio = exit_px / entry_px
    valid_pair = np.isfinite(entry_px) & (entry_px > 0) & np.isfinite(exit_px) & (exit_px > 0)
    ratio = np.where(valid_pair, ratio, 1.0)   # 无出场价 → 持平, 与 A 股路径一致

    # ── 逐期成员 ──
    n_groups = int(params.n_groups)
    methods = params.normalized_long_methods()
    group_members: list[list[np.ndarray]] = [[] for _ in range(n_groups)]
    leg_members: dict[str, list[np.ndarray]] = {
        f"{m}_{side}": [] for m in methods for side in ("long", "short")
    }
    eligible_counts: list[int] = []

    for i, (sp, ep) in enumerate(zip(signal_pos, entry_pos, strict=True)):
        row_ok = ok_np[sp] & np.isfinite(score_np[sp]) & np.isfinite(close_np[ep]) & (close_np[ep] > 0)
        idx = np.flatnonzero(row_ok)
        eligible_counts.append(len(idx))
        if len(idx) < n_groups:
            for g in range(n_groups):
                group_members[g].append(np.empty(0, dtype=int))
            for k in leg_members:
                leg_members[k].append(np.empty(0, dtype=int))
            continue
        row = pd.Series(score_np[sp][idx], index=score.columns[idx])
        labels = _group_labels(row, n_groups)
        col_pos = {c: j for j, c in enumerate(score.columns)}
        for g in range(n_groups):
            sel = labels.index[labels == g]
            group_members[g].append(np.sort(np.array([col_pos[c] for c in sel], dtype=int)))
        for m in methods:
            for side, fn in (("long", _select_long_members), ("short", _select_short_members)):
                sel = fn(row, labels, m)
                leg_members[f"{m}_{side}"].append(
                    np.sort(np.array([col_pos[c] for c in sel], dtype=int))
                )

    ev_dates = pd.DatetimeIndex([*dates[entry_pos], dates[exit_pos[-1]]])
    cost = float(params.single_side_cost)

    g_ret, g_turn = {}, {}
    for g in range(n_groups):
        net, turn = _portfolio_track(group_members[g], ratio, cost)
        g_ret[f"G{g + 1:02d}"] = net
        g_turn[f"G{g + 1:02d}"] = turn
    group_returns = pd.DataFrame(g_ret, index=ev_dates)
    group_returns.index.name = "event_date"

    p_ret, p_turn = {}, {}
    for key, mem in leg_members.items():
        net, turn = _portfolio_track(mem, ratio, cost)
        p_ret[key] = net
        p_turn[key] = turn
    for m in methods:
        # 做空实现: 资金一半做多、一半做空 → (r_long − r_short)/2
        p_ret[f"{m}_long_short"] = 0.5 * p_ret[f"{m}_long"] - 0.5 * p_ret[f"{m}_short"]
    portfolio_returns = pd.DataFrame(p_ret, index=ev_dates)
    portfolio_returns.index.name = "event_date"

    bench_ret: pd.Series | None = None
    if benchmark_close is not None and len(benchmark_close):
        b = pd.Series(benchmark_close).astype(float).sort_index()
        b.index = pd.DatetimeIndex(b.index).normalize()
        bench_ret = b.reindex(ev_dates, method="ffill").pct_change()
        portfolio_returns[params.benchmark_name] = bench_ret.to_numpy()

    ppy = TRADING_DAYS_PER_YEAR / max(int(params.rebalance_period), 1)
    all_ret = pd.concat([group_returns, portfolio_returns], axis=1)
    summary = pd.DataFrame(
        {c: _metrics(all_ret[c], ppy, bench_ret) for c in all_ret.columns}
    ).T
    summary.index.name = "portfolio"

    rows = {}
    for c in all_ret.columns:
        for year, grp in all_ret[c].groupby(all_ret.index.year):
            rows[(c, str(year))] = _metrics(grp, ppy, bench_ret)
    summary_by_year = pd.DataFrame(rows).T
    summary_by_year.index.names = ["portfolio", "year"]

    ar = summary.loc[[f"G{g + 1:02d}" for g in range(n_groups)], "ann_return"]
    spearman = float(ar.reset_index(drop=True).corr(pd.Series(range(n_groups)), method="spearman"))

    group_nav, ruined_g = _compound_with_ruin(group_returns)
    portfolio_nav, ruined_p = _compound_with_ruin(portfolio_returns)
    return VectorBacktestResult(
        group_nav=group_nav,
        group_returns=group_returns,
        portfolio_nav=portfolio_nav,
        portfolio_returns=portfolio_returns,
        turnover=pd.DataFrame({**g_turn, **p_turn}, index=ev_dates),
        summary=summary,
        summary_by_year=summary_by_year,
        diagnostics={
            "periods": int(n_per),
            "periods_per_year": float(ppy),
            "event_start": str(ev_dates[0].date()),
            "event_end": str(ev_dates[-1].date()),
            "eligible_min": int(min(eligible_counts)) if eligible_counts else 0,
            "eligible_median": int(np.median(eligible_counts)) if eligible_counts else 0,
            "single_side_cost": cost,
            "long_methods": list(methods),
            "group_monotonicity_spearman": spearman,
            "ruined": {**ruined_g, **ruined_p},
        },
    )
