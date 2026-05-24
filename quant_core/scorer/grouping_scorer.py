"""grouping_test — 分组净值检验 (单调性 + 多空 spread)

每日横截面按因子值分位分 n_groups 组, 每组等权, 累计净值, 看顶 - 底组的 spread + 单调性。

★ 标准对齐操作 (2026-05-12 修订, 同 ic_scorer):
    因子时间锁定 (不动), returns 用 backfill 向后 reindex 到 factor.index, 即对每个 factor_t,
    取 returns.index 中 ≥ factor_t 的最近一个 trade_date 的 forward_returns 值. PIT 安全保证
    trade_date ≥ factor_t, forward_return 是 trade_date → trade_date+h 的纯未来累计收益.

    bug 历史: 2026-05-12 前用 `factor_values.align(returns, join='inner')` + `r.shift(-1)` — 月频
    factor 月末日 (周日) 与日频 returns (交易日) 严格交集后, returns 变稀疏, 后续 shift(-1) 失真,
    分组收益基本 0 → Monotonicity / L-S Spread 全 0.

★ 标准执行口径 (2026-05-24 修订):
    默认 `entry_lag=1`, 即 T 日因子、T+1 建仓、T+1→T+1+h 归属到 T。
    低频因子的 `factor_values` 应只包含调仓日, 因而 group_nav 是调仓事件净值,
    不把策略构建起始日 T 的收益纳入组合。
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats

from quant_core.scorer.ic_scorer import _align_returns_to_factor, compound_forward_return


def grouping_test(
    factor_values: pd.DataFrame,
    returns: pd.DataFrame,
    n_groups: int = 10,
    *,
    forward_return_period: int = 1,
    entry_lag: int = 1,
) -> dict:
    """分组测试。

    Args:
        factor_values: date × symbol (index 可以是任意频率, 含非交易日如月末周日)
        returns: date × symbol 单期收益 DataFrame (index 必须是交易日)
        n_groups: 分组数 (默认 10 分位)
        forward_return_period: 因子 t 配对未来 h 个 trade_date 累计收益. 月频 factor 配 horizon=21
            (1 个月 ≈ 21 个交易日), h=63 (3 个月), h=126 (6 个月).
        entry_lag: 建仓延迟; 默认 1 表示 T 日因子、T+1 建仓。
    Returns:
        {
            'group_navs': DataFrame (date × group_id, 累计净值),
            'group_returns': DataFrame (每日各组 forward_return_period 期累计收益),
            'spread': float (顶组 - 底组累计净值差, 终态),
            'long_short_returns': Series (每期多空收益 = top_group - bottom_group),
            'long_short_nav': Series (多空累计净值 cumprod(1+ls_ret)),
            'monotonicity': float (Spearman 组别 vs 累计收益, [-1, 1]),
            'top_group_id': int, 'bottom_group_id': int,
            'n_periods': int,
        }

    ★ 2026-05-12 升级: 加 long_short_returns/long_short_nav 时序字段,
    用于后续算多空年化/Sharpe/Calmar; spread 保持 float 兼容旧调用.
    """
    # ★ 列对齐 (symbol) 用 inner, 行对齐 (date) 用 backfill (forward 寻找)
    common_cols = factor_values.columns.intersection(returns.columns)
    f = factor_values[common_cols]
    r = returns[common_cols]

    # forward_return_period 期复合累计收益, 与 FactorRunner.forward_returns 保存口径一致.
    h = max(int(forward_return_period), 1)
    future_ret = compound_forward_return(r, h, entry_lag=entry_lag)
    # ★ backfill 向后对齐到 factor.index
    future_ret_aligned = _align_returns_to_factor(f, future_ret)

    group_returns: dict[int, list[float]] = {g: [] for g in range(n_groups)}
    dates: list = []
    for date in f.index:
        f_row = f.loc[date]
        r_row = future_ret_aligned.loc[date]
        if r_row is None or np.all(np.isnan(r_row.to_numpy(dtype=float))):
            for g in range(n_groups):
                group_returns[g].append(float("nan"))
            dates.append(date)
            continue
        mask = f_row.notna() & r_row.notna()
        if mask.sum() < n_groups:
            for g in range(n_groups):
                group_returns[g].append(float("nan"))
            dates.append(date)
            continue
        valid_factor = f_row[mask]
        valid_return = r_row[mask]
        try:
            quantiles = pd.qcut(valid_factor, n_groups, labels=False, duplicates="drop")
        except ValueError:
            for g in range(n_groups):
                group_returns[g].append(float("nan"))
            dates.append(date)
            continue
        for g in range(n_groups):
            members = valid_return[quantiles == g]
            group_returns[g].append(float(members.mean()) if len(members) else float("nan"))
        dates.append(date)

    group_returns_df = pd.DataFrame(group_returns, index=pd.Index(dates, name="date"))
    group_navs_df = (1 + group_returns_df.fillna(0)).cumprod()
    final_navs = group_navs_df.iloc[-1] if len(group_navs_df) else pd.Series([])

    if len(final_navs) >= 2:
        spread = float(final_navs.iloc[-1] - final_navs.iloc[0])
        ranks = np.arange(n_groups)
        rho, _ = stats.spearmanr(ranks, final_navs.to_numpy())
        monotonicity = float(rho) if not np.isnan(rho) else 0.0
    else:
        spread = float("nan")
        monotonicity = float("nan")

    # ★ 多空时序 (top - bottom, 每期 forward_return_period 累计收益)
    top_id = n_groups - 1
    bot_id = 0
    if len(group_returns_df) and top_id in group_returns_df.columns and bot_id in group_returns_df.columns:
        long_short_returns = (
            group_returns_df[top_id].fillna(0) - group_returns_df[bot_id].fillna(0)
        ).rename("long_short_returns")
        long_short_nav = (1 + long_short_returns).cumprod().rename("long_short_nav")
    else:
        long_short_returns = pd.Series(dtype=float, name="long_short_returns")
        long_short_nav = pd.Series(dtype=float, name="long_short_nav")

    return {
        "group_navs": group_navs_df,
        "group_returns": group_returns_df,
        "spread": spread,
        "long_short_returns": long_short_returns,
        "long_short_nav": long_short_nav,
        "monotonicity": monotonicity,
        "top_group_id": top_id,
        "bottom_group_id": bot_id,
        "n_periods": len(group_returns_df),
    }
