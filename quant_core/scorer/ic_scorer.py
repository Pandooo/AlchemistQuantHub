"""ic_score — Information Coefficient 评分

每个 horizon 计算因子值 t 与未来 horizon 日累计收益的横截面 spearman 相关。

★ 标准对齐操作 (2026-05-12 修订):
    因子时间锁定 (不动), returns 用 backfill 向后 reindex 到 factor.index, 即对每个 factor_t,
    取 returns.index 中 ≥ factor_t 的最近一个 trade_date 的 forward_returns 值. 这保证:
    1. 月频/周频 factor (index 含非交易日 e.g. 月末日是周日) 不丢失 IC 样本
    2. 用的 forward_returns 起点 ≥ factor_t, 完全在 factor_t 之后, 无未来信息泄漏
    3. PIT 安全: factor_t 在评价 factor 之后的纯未来 h 期收益, 而非跨 factor_t 的混合收益

★ 标准执行口径 (2026-05-24 修订):
    默认 `entry_lag=1`, 即 T 日因子用 T+1 建仓后的未来收益评价。h=10 对应
    T+1 收盘 → T+11 收盘, 不把策略构建日 T 当成可交易收益起点。

    bug 历史: 2026-05-12 前用 `factor_values.align(returns, join='inner')` — 月频 factor 月末日
    (周日) 与日频 returns (交易日) 严格交集后, returns 变稀疏, 后续 rolling(h).sum() 失真.
"""

from __future__ import annotations

import math
from typing import Iterable

import numpy as np
import pandas as pd
from scipy import stats


def _spearman_row(factor_row: np.ndarray, return_row: np.ndarray) -> float:
    """单日横截面 spearmanr; 容忍部分 NaN, 全 NaN 返回 NaN。"""
    mask = ~(np.isnan(factor_row) | np.isnan(return_row))
    if mask.sum() < 3:
        return float("nan")
    rho, _ = stats.spearmanr(factor_row[mask], return_row[mask])
    return float(rho)


def _align_returns_to_factor(
    factor_values: pd.DataFrame, future_ret: pd.DataFrame
) -> pd.DataFrame:
    """★ 标准对齐: future_ret 向后 reindex 到 factor.index (backfill).

    对每个 factor_t, 取 future_ret.index 中 >= factor_t 的最近一个 trade_date 的值.

    PIT 安全保证: 该 trade_date 必 ≥ factor_t, 其 forward_return 是 trade_date → trade_date+h 的
    未来累计收益, 完全在 factor_t 之后. 不会引入 ≤ factor_t 的历史信息.
    """
    # 把 factor index / future_ret index 统一为 Timestamp
    f_idx = pd.DatetimeIndex(pd.to_datetime(factor_values.index))
    r_idx = pd.DatetimeIndex(pd.to_datetime(future_ret.index))
    # 对每个 factor_t 找 r_idx 中 ≥ factor_t 的最近一个 (即 backfill / forward)
    locs = r_idx.get_indexer(f_idx, method="backfill")
    # locs = -1 表示该 factor_t 之后无任何 r_idx 值 (尾部) → 该日 IC=NaN
    aligned = pd.DataFrame(
        np.nan, index=f_idx, columns=future_ret.columns, dtype=float
    )
    valid_mask = locs >= 0
    valid_factor_t = f_idx[valid_mask]
    valid_r_t = r_idx[locs[valid_mask]]
    # 用 valid_r_t 的 returns 填充 valid_factor_t 行
    aligned.loc[valid_factor_t] = future_ret.iloc[locs[valid_mask]].values
    return aligned


def compound_forward_return(
    returns: pd.DataFrame,
    horizon: int,
    *,
    entry_lag: int = 1,
) -> pd.DataFrame:
    """把单期收益转为 T+entry_lag → T+entry_lag+h 的复合累计收益。

    `returns[t] = close[t] / close[t-1] - 1`; 因此 T+1 建仓并持有 h 日时,
    应使用 T+2..T+1+h 这 h 个单期收益。
    """
    h = max(int(horizon), 1)
    lag = max(int(entry_lag), 0)
    return (
        (1.0 + returns)
        .rolling(window=h, min_periods=h)
        .apply(np.prod, raw=True)
        .shift(-(lag + h))
        - 1.0
    )


def ic_score(
    factor_values: pd.DataFrame,
    returns: pd.DataFrame,
    periods: Iterable[int] = (1, 5, 20),
    *,
    annualizer: int = 252,
    entry_lag: int = 1,
) -> dict[int, dict]:
    """因子值 vs 未来 horizon 日累计收益 的横截面 spearman IC。

    Args:
        factor_values: date × symbol DataFrame (index 可以是任意频率, 含非交易日如月末周日)
        returns: date × symbol 单期收益 DataFrame (index 必须是交易日)
        periods: 评估的未来期数 (按 returns index 单位计, e.g. 日频 returns + h=20 = 20 交易日)
        annualizer: 年化因子 (日频 252)
        entry_lag: 建仓延迟; 默认 1 表示 T 日因子、T+1 建仓
    Returns:
        {period: {ic_series, ic_mean, ic_std, ic_ir, ic_t, ic_n}}
        ★ 2026-05-12 统一 key 名: 所有 IC payload 字段加 `ic_` 前缀消除歧义.
    """
    # ★ 关键: 列对齐 (symbol) 用 inner, 行对齐 (date) 用 backfill (forward 寻找)
    common_cols = factor_values.columns.intersection(returns.columns)
    f = factor_values[common_cols]
    r = returns[common_cols]

    result: dict[int, dict] = {}
    for h in periods:
        # forward_ret[t] = close[t+entry_lag+h] / close[t+entry_lag] - 1,
        # 与 FactorRunner 保存口径一致.
        future_ret = compound_forward_return(r, h, entry_lag=entry_lag)
        # ★ backfill 向后对齐: 每个 factor_t 取 future_ret 中 ≥ factor_t 的最近一个 trade_date 的值
        future_ret_aligned = _align_returns_to_factor(f, future_ret)

        ic_list: list[float] = []
        idx_list: list = []
        for date in f.index:
            row_r = future_ret_aligned.loc[date].to_numpy(dtype=float)
            if np.all(np.isnan(row_r)):
                continue
            ic_list.append(
                _spearman_row(
                    f.loc[date].to_numpy(dtype=float),
                    row_r,
                )
            )
            idx_list.append(date)
        ic_series = pd.Series(ic_list, index=pd.Index(idx_list, name="date"), name=f"ic_{h}d")
        mean = float(ic_series.mean(skipna=True))
        std = float(ic_series.std(ddof=1, skipna=True))
        n_valid = int(ic_series.notna().sum())
        ir = (
            mean / std * math.sqrt(annualizer / max(h, 1))
            if std and not math.isnan(std)
            else float("nan")
        )
        t_stat = mean / (std / math.sqrt(n_valid)) if std and n_valid > 1 else float("nan")
        result[h] = {
            "ic_series": ic_series,
            "ic_mean": mean,
            "ic_std": std,
            "ic_ir": ir,
            "ic_t": t_stat,
            "ic_n": n_valid,
        }
    return result
