"""PostProcessing 执行引擎 — 逐 bar 截面后处理.

由 FactorRunner 在 calc() 之后、scorer 之前调用. 每步在当前 bar 截面内执行, 不跨期, 保持逐 bar 前视安全.
ts_standardize 例外: 需要历史因子值上下文 (由 FactorRunner 传入 history 参数).

用法:
    from quant_core.factor.post_process import apply_post_processing
    results = apply_post_processing(raw_series, steps, bar_data)
    # results = {"raw": raw_series, "winsorize_3sigma": ..., "neutralize_industry": ..., ...}
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from quant_core.factor.base import PostProcess


def apply_post_processing(
    raw: pd.Series,
    steps: tuple[PostProcess, ...],
    bar_data: dict[str, pd.DataFrame],
    *,
    skip: set[str] | None = None,
    history: pd.DataFrame | None = None,
) -> dict[str, pd.Series]:
    """按 index 顺序逐步执行后处理, 返回每步中间结果.

    Args:
        raw: calc() 输出的原始因子值 (当 bar 截面, index=symbol)
        steps: BaseFactor.post_processing 声明的步骤
        bar_data: 当前 bar 的全部 dependency 数据 (由 _build_window_data 切好)
        skip: 跳过的步骤 name 集合 (Web 前端控制)
        history: 截至当前 bar 的因子值 DataFrame (date x symbol), 仅 ts_standardize 需要

    Returns:
        dict[step_name → pd.Series]: "raw" + 每个执行的步骤名 → 该步骤后的因子值
        最后一个 key 的 value 是最终因子值 (也会以 "final" 额外存一份)
    """
    skip = skip or set()
    results: dict[str, pd.Series] = {"raw": raw}
    current = raw

    sorted_steps = sorted(steps, key=lambda p: p.index)
    for step in sorted_steps:
        if step.name in skip:
            continue
        handler = _HANDLERS.get(step.method)
        if handler is None:
            raise ValueError(
                f"PostProcess method {step.method!r} 未注册. "
                f"支持: {list(_HANDLERS)}"
            )
        source_name = str(step.params.get("source", "") or "").strip()
        source = current
        if source_name:
            if source_name in skip:
                raise ValueError(
                    f"PostProcess step {step.name!r} 指定 source={source_name!r}, "
                    "但该 source 已被 skip"
                )
            if source_name not in results:
                raise ValueError(
                    f"PostProcess step {step.name!r} 指定 source={source_name!r}, "
                    f"但当前可用 source 只有 {list(results)}"
                )
            source = results[source_name]
        current = handler(source, step.params, bar_data, history=history)
        results[step.name] = current

    results["final"] = current
    return results


# ─── Method handlers ─────────────────────────────────────────────────────────

def _winsorize(series: pd.Series, params: dict, bar_data: dict, **kwargs) -> pd.Series:
    """截面 winsorize: ±Nσ drop 或 clip."""
    sigma = params.get("sigma", 3.0)
    mode = params.get("mode", "drop")

    s = series.dropna()
    if len(s) < 10:
        return s
    mu = s.mean()
    std = s.std()
    if std <= 0:
        return s

    lo, hi = mu - sigma * std, mu + sigma * std
    if mode == "clip":
        return s.clip(lower=lo, upper=hi)
    # drop
    return s[(s >= lo) & (s <= hi)]


def _neutralize(series: pd.Series, params: dict, bar_data: dict, **kwargs) -> pd.Series:
    """截面中性化: demean / group_zscore / ols_residual."""
    field = params.get("field", "")
    method = params.get("method", "demean")
    transform = params.get("transform")
    is_dummy = params.get("as_industry_dummy", False)
    min_count = int(params.get("min_count", 30))

    s = series.dropna()
    if len(s) < min_count:
        return s

    # 取中性化变量
    var_df = bar_data.get(field)
    if var_df is None or var_df.empty:
        return s

    # 取最后一行 (当前 bar)
    var_row = var_df.iloc[-1] if len(var_df) > 0 else None
    if var_row is None:
        return s

    if is_dummy and method == "group_zscore":
        return _industry_group_zscore(series, params, bar_data)

    if is_dummy and method == "demean":
        # 行业 demean: 按行业分组减组内均值
        if isinstance(var_row.index, pd.MultiIndex):
            # industry_dummy: MultiIndex(industry, symbol)
            ind_series = var_row.unstack(level=0).idxmax(axis=1)
        else:
            ind_series = var_row

        common = s.index.intersection(ind_series.dropna().index)
        if len(common) < min_count:
            return s
        groups = ind_series[common]
        means = s[common].groupby(groups).transform("mean")
        return s[common] - means

    # 连续变量: OLS residual
    x_series = var_row.dropna().astype(float)
    if transform == "log":
        x_series = np.log(np.abs(x_series) + 1e-8)

    standardize_field = str(params.get("standardize_field", "") or "").strip()
    if standardize_field == "mad_zscore":
        x_series = _mad_zscore(x_series, params, bar_data)
    elif standardize_field == "zscore":
        x_series = _cs_zscore(x_series, ddof=int(params.get("field_ddof", 0)))

    y_series = s
    if bool(params.get("standardize_y", False)):
        y_series = _cs_zscore(y_series, ddof=int(params.get("y_ddof", 0)))

    common = y_series.index.intersection(x_series.dropna().index)
    if len(common) < min_count:
        return s

    y = y_series[common].values.astype(float)
    x = x_series[common].values.astype(float)
    valid = np.isfinite(y) & np.isfinite(x)
    if int(valid.sum()) < min_count:
        return s

    fit_intercept = bool(params.get("fit_intercept", True))
    if fit_intercept:
        X = np.column_stack([np.ones(int(valid.sum())), x[valid]])
    else:
        X = x[valid][:, None]
    beta, _, _, _ = np.linalg.lstsq(X, y[valid], rcond=None)
    fitted = X @ beta
    residual = y.copy()
    residual[valid] = y[valid] - fitted
    return pd.Series(residual, index=common)


def _standardize(series: pd.Series, params: dict, bar_data: dict, **kwargs) -> pd.Series:
    """截面标准化: rank_pct / zscore / minmax."""
    method = params.get("method", "rank_pct")
    s = series.dropna()
    min_count = int(params.get("min_count", 2 if method == "zscore" else 1))
    if len(s) < min_count:
        return s

    if method == "rank_pct":
        return s.rank(pct=True)
    elif method == "zscore":
        return _cs_zscore(s, ddof=int(params.get("ddof", 0)))
    elif method == "minmax":
        lo, hi = s.min(), s.max()
        return (s - lo) / (hi - lo) if hi > lo else s * 0
    else:
        raise ValueError(f"standardize method {method!r} 未知, 支持: rank_pct / zscore / minmax")


def _ts_standardize(series: pd.Series, params: dict, bar_data: dict, *, history: pd.DataFrame | None = None, **kwargs) -> pd.Series:
    """时序标准化: ts_rank_pct / ts_zscore (需 history 上下文)."""
    if history is None or history.empty:
        raise ValueError(
            "ts_standardize 需要 history (factor_values), "
            "请确保 PostProcess.method='ts_standardize' 仅在 FactorRunner 管线中使用"
        )
    method = params.get("method", "ts_rank_pct")
    window = params.get("window")

    s = series.dropna()
    if len(s) < 2:
        return s

    common = s.index.intersection(history.columns)
    if len(common) < 10:
        return s

    hist = history[common]
    if window is not None and len(hist) > window:
        hist = hist.iloc[-window:]

    if method == "ts_rank_pct":
        ranked = hist.rank(axis=0, pct=True)
        return ranked.iloc[-1].reindex(s.index)
    elif method == "ts_zscore":
        mu = hist.mean(axis=0)
        std = hist.std(axis=0)
        return ((hist.iloc[-1] - mu) / std.replace(0, float("nan"))).reindex(s.index)
    else:
        raise ValueError(f"ts_standardize method {method!r} 未知, 支持: ts_rank_pct / ts_zscore")


def _cs_zscore(series: pd.Series, *, ddof: int = 0) -> pd.Series:
    s = series.dropna().astype(float)
    if len(s) < 2:
        return s
    std = s.std(ddof=ddof)
    if not np.isfinite(std) or std <= 0:
        return s * 0.0
    return (s - s.mean()) / std


def _mad_winsorize(series: pd.Series, params: dict, bar_data: dict, **kwargs) -> pd.Series:
    """MAD 去极值.

    对齐 logs/code/base_functions.py::mad_based_outlier + delete=False:
    先按截面值排序, 将超过 med +/- sigma*MAD 的尾部线性压回
    [med +/- tail_sigma*MAD, med +/- sigma*MAD] 区间, 再恢复原 index。
    """
    s = series.dropna().sort_values()
    if s.empty:
        return s
    values = s.to_numpy(dtype=float)
    med = float(np.median(values))
    mad = float(np.median(np.abs(values - med)) * 1.4826)
    if mad == 0 or not np.isfinite(mad):
        return series.dropna()

    sigma = float(params.get("sigma", 3.0))
    tail_sigma = float(params.get("tail_sigma", 3.5))
    low_cut = med - sigma * mad
    high_cut = med + sigma * mad
    low_limit = med - tail_sigma * mad
    high_limit = med + tail_sigma * mad
    small_n = int((values < low_cut).sum())
    large_n = int((values > high_cut).sum())

    middle = values[(values >= low_cut) & (values <= high_cut)].tolist()
    small = _tail_values(values[values < low_cut], small_n, low_limit, low_cut)
    large = _tail_values(values[values > high_cut], large_n, high_limit, high_cut)
    clipped = np.array(sorted([*middle, *small, *large]), dtype=float)
    out = s.astype(float).copy()
    out.iloc[:] = clipped
    return out.sort_index().reindex(series.index)


def _tail_values(raw_values: np.ndarray, count: int, outer: float, inner: float) -> list[float]:
    if count <= 0:
        return []
    if count == 1:
        return [float(inner)]
    vals = np.linspace(float(outer), float(inner), count).tolist()
    raw_sorted = sorted(float(x) for x in raw_values.tolist())
    for i in range(1, count):
        if raw_sorted[i] == raw_sorted[i - 1]:
            vals[i] = vals[i - 1]
    return vals


def _mad_zscore(series: pd.Series, params: dict, bar_data: dict, **kwargs) -> pd.Series:
    """MAD 去极值后做截面 zscore."""
    return _cs_zscore(_mad_winsorize(series, params, bar_data), ddof=int(params.get("ddof", 0)))


def _industry_group_zscore(series: pd.Series, params: dict, bar_data: dict, **kwargs) -> pd.Series:
    """按分类变量做组内 zscore."""
    field = params.get("field", "")
    ind_df = bar_data.get(field)
    if ind_df is None or ind_df.empty:
        return series.dropna()
    ind = ind_df.iloc[-1]
    s = series.dropna()
    common = s.index.intersection(ind.dropna().index)
    min_count = int(params.get("min_count", 2))
    if len(common) < min_count:
        return s
    grouped = s.loc[common].groupby(ind.loc[common])
    mean = grouped.transform("mean")
    ddof = int(params.get("ddof", 0))
    std = grouped.transform(lambda x: x.std(ddof=ddof)).replace(0, np.nan)
    return ((s.loc[common] - mean) / std).dropna()


def _identity(series: pd.Series, params: dict, bar_data: dict, **kwargs) -> pd.Series:
    """显式恢复某个 source 为后处理终点."""
    return series.dropna()


_HANDLERS: dict[str, Any] = {
    "winsorize": _winsorize,
    "mad_winsorize": _mad_winsorize,
    "mad_zscore": _mad_zscore,
    "neutralize": _neutralize,
    "industry_group_zscore": _industry_group_zscore,
    "standardize": _standardize,
    "ts_standardize": _ts_standardize,
    "identity": _identity,
}
