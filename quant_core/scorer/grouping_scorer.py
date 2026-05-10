"""grouping_test — 分组净值检验 (单调性 + 多空 spread)

每日横截面按因子值分位分 n_groups 组, 每组等权, 累计净值, 看顶 - 底组的 spread + 单调性。
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats


def grouping_test(
    factor_values: pd.DataFrame,
    returns: pd.DataFrame,
    n_groups: int = 10,
    *,
    forward_return_period: int = 1,
) -> dict:
    """分组测试。

    Args:
        factor_values: date × symbol
        returns: date × symbol 单期收益
        n_groups: 分组数 (默认 10 分位)
        forward_return_period: 因子 t 配对收益 t+forward_return_period (避免 lookahead)
    Returns:
        {
            'group_navs': DataFrame (date × group_id, 累计净值),
            'group_returns': DataFrame (每日各组等权收益),
            'spread': float (顶组 - 底组累计收益),
            'monotonicity': float (Spearman 组别 vs 累计收益, [-1, 1]),
            'top_group_id': int, 'bottom_group_id': int,
            'n_periods': int,
        }
    """
    f, r = factor_values.align(returns, join="inner", axis=None)
    # 因子 t 与未来收益对齐
    fwd = r.shift(-forward_return_period)
    group_returns: dict[int, list[float]] = {g: [] for g in range(n_groups)}
    dates: list = []
    for date in f.index:
        f_row = f.loc[date]
        r_row = fwd.loc[date] if date in fwd.index else None
        if r_row is None:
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
    return {
        "group_navs": group_navs_df,
        "group_returns": group_returns_df,
        "spread": spread,
        "monotonicity": monotonicity,
        "top_group_id": n_groups - 1,
        "bottom_group_id": 0,
        "n_periods": len(group_returns_df),
    }
