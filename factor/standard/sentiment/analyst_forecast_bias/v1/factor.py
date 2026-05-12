"""
Factor: ANALYST_FORECAST_BIAS (基本面模型, 主) + ANALYST_FORECAST_BIAS_TS (时序模型, 对照)
SPEC: factor/research/panyue/analyst_forecast_bias/SPEC.md (v0.1.0)
原文: 兴业证券《猎金系列之三十一: 分析师一致预期偏差研究》(2018-12-20)

实现要点 (与 SPEC §3 + ALIGN_REPORT P0 修订点一一对应):
  - 双 Factor 类 (SPEC §7.1): Factor (基本面 4 特征截面 OLS) + Factor2 (时序 N=5 同月均值)
  - 月频 (frequency='M'), execute_factor 自动 filter 调仓日
  - 因子值 = -FE_pred (取负后, 升序 qcut 组 9 = 多头, SPEC §3.5 方向声明)
  - PIT 财报: actual_eps + np_q 配 pit_anchor 走 asof_resample
  - FE 标签: (con_eps_fy0[t-12M] - actual_eps_annual_PIT[t-12M]) / |actual_eps|
  - 4 特征 (与原文表11 顺序): EP_SQ / EPS_FY0_CV / Growth_Ltg / EPS_FY0_R1M
  - 训练: 3 个历史截面 (t-12M, t-24M, t-36M) → 3 个 β_single → β_avg (稳健性 §3.2 step 5)
  - 预测: β_avg · X_t → FE_pred(t) (SPEC §3.2 step 6)
  - 中性化策略 (SPEC §3.4 修订, r2 完整版): winsorize → 行业 dummy (OOTV dense, 走 Dependency.as_industry_dummy) + log(totalmv) 联合 OLS 取残差
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from quant_core.factor.legacy import BaseFactor, Dependency


LOOKBACK_DAYS = 252 * 7  # ★ r4 修正: 7 年覆盖 N=5 时序 + FE PIT 年度匹配 (con_eps_fy0 取 offset+12M 时点), 最大 offset = 5*252+252 = 1512, 需 LOOKBACK > 1512
TRADING_DAYS_PER_YEAR = 252
WINSORIZE_Q = 0.01
MIN_DATA_YEARS = 5
TRAIN_OFFSETS = (TRADING_DAYS_PER_YEAR, 2 * TRADING_DAYS_PER_YEAR, 3 * TRADING_DAYS_PER_YEAR)

MAT_CON_EPS_FY0 = "wind_cn_eq_stock_consensus_eps_avg_fy1_90d"
MAT_CON_EPS_FY1 = "wind_cn_eq_stock_consensus_eps_avg_fy2_90d"
MAT_EPS_STD_FY0 = "wind_cn_eq_stock_consensus_eps_dev_fy1_90d"
MAT_NP_Q = "gild_cn_eq_stock_fininfo_is_q_npparentcompanyowners"
MAT_NP_Q_ANCHOR = "gild_cn_eq_stock_fininfo_is_q_infopubldate_days"
MAT_TOTALMV = "gild_cn_eq_stock_valuation_1d_totalmv"
MAT_BASICEPS = "gild_cn_eq_stock_fininfo_is_mrq_basiceps_annual"
MAT_BASICEPS_ANCHOR = "gild_cn_eq_stock_fininfo_is_mrq_infopubldate_days_annual"
MAT_ZX1 = "gild_cn_eq_stock_industry_zx1_firstindustrycode"


def _cs_rank_pct(s: pd.Series) -> pd.Series:
    return s.rank(pct=True, method="average")


def _winsorize_cs(s: pd.Series, q: float = WINSORIZE_Q) -> pd.Series:
    if s.dropna().empty:
        return s
    lo, hi = s.quantile([q, 1 - q])
    return s.clip(lower=lo, upper=hi)


def _industry_mv_neutralize(
    signal: pd.Series,
    industry_dummy_row: pd.Series,
    log_mv: pd.Series,
) -> pd.Series:
    """行业 dummy + log(总市值) 联合 OLS 取残差 (SPEC §3.4 完整版).

    Args:
        signal: 当 bar 截面信号 (index=stock_code, value=signal_value)
        industry_dummy_row: 当 bar OOTV dummy 一行 (MultiIndex (industry, stock), value=1/NaN)
        log_mv: 当 bar log(totalmv) (index=stock_code)

    Returns: 中性化后残差 (index=stock_code, NaN 处保留)
    """
    # 把 industry_dummy MultiIndex row 转 (stock × industry) one-hot DataFrame
    long = industry_dummy_row.dropna().reset_index()
    long.columns = ["industry", "stock", "dummy"]
    # one-hot: index=stock, columns=industry, value=1/0
    industry_one_hot = long.pivot_table(
        index="stock", columns="industry", values="dummy", aggfunc="first"
    ).fillna(0.0)

    valid_mask = signal.notna() & log_mv.notna()
    if int(valid_mask.sum()) < 10:
        return pd.Series(np.nan, index=signal.index)
    common_stocks = signal[valid_mask].index.intersection(industry_one_hot.index)
    if len(common_stocks) < 10:
        return pd.Series(np.nan, index=signal.index)

    y = signal.loc[common_stocks].astype(float)
    mv = log_mv.loc[common_stocks].astype(float)
    ind = industry_one_hot.loc[common_stocks].astype(float)
    # drop 一个行业作 baseline (避免共线性), 加 log_mv + intercept
    if ind.shape[1] > 1:
        ind = ind.iloc[:, 1:]
    X = pd.concat(
        [pd.Series(1.0, index=common_stocks, name="intercept"), mv.rename("log_mv"), ind],
        axis=1,
    )
    X_arr = X.values.astype(float)
    y_arr = y.values.astype(float)
    try:
        beta, *_ = np.linalg.lstsq(X_arr, y_arr, rcond=None)
    except np.linalg.LinAlgError:
        return pd.Series(np.nan, index=signal.index)
    resid = y_arr - X_arr @ beta
    out = pd.Series(np.nan, index=signal.index)
    out.loc[common_stocks] = resid
    return out


def _section_at_offset(df: pd.DataFrame, offset_days: int) -> pd.Series:
    """从 (window, N) DataFrame 取 (current_bar - offset_days) 时点的截面 Series."""
    n = len(df.index)
    if offset_days >= n:
        return pd.Series(np.nan, index=df.columns)
    return df.iloc[-1 - offset_days]


def _compute_features(data: dict, offset_days: int) -> pd.DataFrame:
    """计算指定时点的 4 特征截面 [EP_SQ, EPS_FY0_CV, Growth_Ltg, EPS_FY0_R1M]."""
    con_eps_fy0_df = data[MAT_CON_EPS_FY0]
    con_eps_fy1_df = data[MAT_CON_EPS_FY1]
    eps_std_df = data[MAT_EPS_STD_FY0]
    np_q_df = data[MAT_NP_Q]
    totalmv_df = data[MAT_TOTALMV]

    fy0 = _section_at_offset(con_eps_fy0_df, offset_days)
    fy1 = _section_at_offset(con_eps_fy1_df, offset_days)
    std = _section_at_offset(eps_std_df, offset_days)
    np_q = _section_at_offset(np_q_df, offset_days)
    mv = _section_at_offset(totalmv_df, offset_days)

    mv_safe = mv.replace(0, np.nan)
    fy0_safe = fy0.replace(0, np.nan)

    ep_sq = np_q / mv_safe
    growth_ltg = fy1 / fy0_safe - 1
    eps_fy0_cv = std / fy0.abs().replace(0, np.nan)

    if offset_days + 20 < len(con_eps_fy0_df.index):
        fy0_t20 = con_eps_fy0_df.iloc[-1 - offset_days - 20]
        fy0_t20_safe_abs = fy0_t20.abs().replace(0, np.nan)
        eps_fy0_r1m = (fy0 - fy0_t20) / fy0_t20_safe_abs
    else:
        eps_fy0_r1m = pd.Series(np.nan, index=fy0.index)

    feats = pd.DataFrame(
        {
            "EP_SQ": ep_sq,
            "EPS_FY0_CV": eps_fy0_cv,
            "Growth_Ltg": growth_ltg,
            "EPS_FY0_R1M": eps_fy0_r1m,
        }
    )
    return feats


def _compute_fe_label(data: dict, offset_days: int) -> pd.Series:
    """事后 FE 标签计算 (★ r4 PIT 年度匹配修复 — 经济学正确 + 不引入前视).

    bug 历史 (r3 及之前): con_eps_fy0 和 actual_eps_PIT 在同一 offset 时点取数, 但:
        - wind FY1 = est_dt 时点的"对未披露年度预测" (e.g. 2017-06 时 FY1=对 2017 预测)
        - gild actual_eps_PIT = est_dt 时点已披露最近年报 (e.g. 2017-06 时 actual=2016)
        - 直接相减 = (2017 预测 - 2016 实际), 年度错位 1 年 → β 反向

    r4 修复 (经济学语义):
        - actual_eps_PIT at (t-offset) = 年度 j 的 EPS (j = max year where infopubldate ≤ t-offset)
        - 通常 j = year(t-offset) - 1 (年报披露滞后 ~3-5 个月)
        - con_eps_fy0 对**同一 j 年**的预测 = (t-offset) - 12M 时点的 FY1 (因为 12 个月前 FY1 正指 j 年报)
        - FE_j = (fy1_for_j - actual_eps[j]) / abs(actual_eps[j])

    PIT 安全: con_eps_fy0 取 (t-offset-12M) ≤ (t-offset) ≤ t-1, 完全在 bar 之前; actual 走 PIT
    重采样 (走 pit_anchor 已保证 infopubldate ≤ 时点).
    """
    con_eps_fy0_df = data[MAT_CON_EPS_FY0]
    actual_eps_df = data[MAT_BASICEPS]

    # actual at (t - offset): PIT 已披露的年度 j 的 EPS
    actual = _section_at_offset(actual_eps_df, offset_days)
    # fy1 对 j 年的事前预测: 取 (t - offset - 252) 时点 (即 j 年报披露前 ~1 年)
    fy1_for_j = _section_at_offset(con_eps_fy0_df, offset_days + TRADING_DAYS_PER_YEAR)
    fe = (fy1_for_j - actual) / actual.abs().replace(0, np.nan)
    return fe


def _train_section_beta(data: dict, offset_days: int) -> np.ndarray | None:
    """单期截面 OLS: y = α + β·X (4 特征) → 返回 5 维 β 向量 (含 intercept). 失败返 None."""
    X = _compute_features(data, offset_days)
    y = _compute_fe_label(data, offset_days)
    mask = X.notna().all(axis=1) & y.notna()
    if int(mask.sum()) < 50:
        return None
    X_valid = X.loc[mask].apply(_cs_rank_pct, axis=0).astype(float)
    y_valid = _cs_rank_pct(y.loc[mask]).astype(float)
    X_design = X_valid.copy()
    X_design.insert(0, "intercept", 1.0)
    try:
        beta, *_ = np.linalg.lstsq(X_design.values, y_valid.values, rcond=None)
    except np.linalg.LinAlgError:
        return None
    return beta


class Factor(BaseFactor):
    factor_code = "ANALYST_FORECAST_BIAS"
    factor_name = "分析师一致预期偏差(基本面模型)"
    author = "panyue"
    version = "0.1.0"
    category = "OTHER"
    market = "CN_STOCK"
    frequency = "M"
    description = "用 EP_SQ/EPS_FY0_CV/Growth_Ltg/EPS_FY0_R1M 月度截面 OLS 估计分析师 EPS 一致预期相对实际盈利的事前偏差"

    dependencies = (
        Dependency(MAT_CON_EPS_FY0, window=LOOKBACK_DAYS, sparse_ffill=True),
        Dependency(MAT_CON_EPS_FY1, window=LOOKBACK_DAYS, sparse_ffill=True),
        Dependency(MAT_EPS_STD_FY0, window=LOOKBACK_DAYS, sparse_ffill=True),
        Dependency(MAT_NP_Q, window=LOOKBACK_DAYS, pit_anchor=MAT_NP_Q_ANCHOR),
        Dependency(MAT_TOTALMV, window=LOOKBACK_DAYS),
        Dependency(MAT_BASICEPS, window=LOOKBACK_DAYS, pit_anchor=MAT_BASICEPS_ANCHOR),
        Dependency(MAT_ZX1, window=21, as_industry_dummy=True),
    )

    # ★ 外部化中间产物 (A1/A2 锚点对账用) — class 级状态, 跨 bar 累积
    _beta_avg_history: list = []
    _fe_history_stack: list = []

    def calc(self, data: dict) -> pd.Series:
        symbols = data[MAT_TOTALMV].columns

        # FE 历史样本累积 (A1 锚点用) — 每个训练 offset 时点的 FE 全样本
        for offset in TRAIN_OFFSETS:
            fe_at_offset = _compute_fe_label(data, offset)
            valid_fe = fe_at_offset.dropna()
            if len(valid_fe) > 0:
                bar_date = str(data[MAT_TOTALMV].index[-1])
                self._fe_history_stack.append({
                    "bar_date": bar_date,
                    "offset_days": offset,
                    "fe_values": valid_fe.values.tolist(),
                    "n_samples": len(valid_fe),
                })

        betas = []
        for offset in TRAIN_OFFSETS:
            beta = _train_section_beta(data, offset)
            if beta is not None:
                betas.append(beta)

        if len(betas) == 0:
            return pd.Series(np.nan, index=symbols)

        beta_avg = np.mean(np.vstack(betas), axis=0)
        # ★ β_avg 外部化 (A2 锚点用)
        bar_date = str(data[MAT_TOTALMV].index[-1])
        self._beta_avg_history.append({
            "bar_date": bar_date,
            "beta_intercept": float(beta_avg[0]),
            "beta_EP_SQ": float(beta_avg[1]),
            "beta_EPS_FY0_CV": float(beta_avg[2]),
            "beta_Growth_Ltg": float(beta_avg[3]),
            "beta_EPS_FY0_R1M": float(beta_avg[4]),
        })

        X_t = _compute_features(data, offset_days=0)
        mask_t = X_t.notna().all(axis=1)
        if int(mask_t.sum()) < 10:
            return pd.Series(np.nan, index=symbols)

        X_t_valid = X_t.loc[mask_t].apply(_cs_rank_pct, axis=0).astype(float)
        X_t_design = X_t_valid.copy()
        X_t_design.insert(0, "intercept", 1.0)

        fe_pred = pd.Series(np.nan, index=X_t.index)
        fe_pred.loc[mask_t] = X_t_design.values @ beta_avg

        fe_pred = _winsorize_cs(fe_pred)

        totalmv = _section_at_offset(data[MAT_TOTALMV], 0)
        log_mv = np.log(totalmv.replace(0, np.nan))
        industry_dummy_row = data[MAT_ZX1].iloc[-1]
        fe_pred_neut = _industry_mv_neutralize(fe_pred, industry_dummy_row, log_mv)

        signal = -fe_pred_neut
        return signal.reindex(symbols)


class Factor2(BaseFactor):
    factor_code = "ANALYST_FORECAST_BIAS_TS"
    factor_name = "分析师一致预期偏差(时序模型)"
    author = "panyue"
    version = "0.1.0"
    category = "OTHER"
    market = "CN_STOCK"
    frequency = "M"
    description = "过去 N=5 年同月份事后 FE 的样本均值, 作为 t 月末未来 1 年 FE 的事前估计"

    dependencies = (
        Dependency(MAT_CON_EPS_FY0, window=LOOKBACK_DAYS, sparse_ffill=True),
        Dependency(MAT_BASICEPS, window=LOOKBACK_DAYS, pit_anchor=MAT_BASICEPS_ANCHOR),
        Dependency(MAT_TOTALMV, window=LOOKBACK_DAYS),
        Dependency(MAT_ZX1, window=21, as_industry_dummy=True),
    )

    def calc(self, data: dict) -> pd.Series:
        symbols = data[MAT_TOTALMV].columns
        N = MIN_DATA_YEARS

        fe_columns = []
        for k in range(1, N + 1):
            offset = k * TRADING_DAYS_PER_YEAR
            fe_k = _compute_fe_label(data, offset)
            fe_columns.append(fe_k.rename(f"fe_y{k}"))

        fe_df = pd.concat(fe_columns, axis=1)
        valid_count = fe_df.notna().sum(axis=1)
        fe_mean = fe_df.mean(axis=1)
        fe_mean = fe_mean.where(valid_count >= N, np.nan)

        signal = _winsorize_cs(fe_mean)
        totalmv = _section_at_offset(data[MAT_TOTALMV], 0)
        log_mv = np.log(totalmv.replace(0, np.nan))
        industry_dummy_row = data[MAT_ZX1].iloc[-1]
        signal_neut = _industry_mv_neutralize(signal, industry_dummy_row, log_mv)

        return (-signal_neut).reindex(symbols)
