"""
Factor: UMR_VWAP_DRIFT
Extracted from multi-factor source by ast_extractor.
"""
from __future__ import annotations

import numpy as np

import pandas as pd

from quant_core.factor import BaseFactor, Dependency

D_RISK = 10

M_WEIGHT = 60

H_HALF = M_WEIGHT // 2

LOOKBACK_DAYS = D_RISK + M_WEIGHT + 30

REBOUND_LOOKBACK = 20

REBOUND_DRAWDOWN = -0.05

REBOUND_BOUNCE = 0.005

WINSORIZE_K = 3.0

MAT_CLOSE = 'gild_cn_eq_stock_quote_1d_close_price'

MAT_HIGH = 'gild_cn_eq_stock_quote_1d_high_price'

MAT_LOW = 'gild_cn_eq_stock_quote_1d_low_price'

MAT_OPEN = 'gild_cn_eq_stock_quote_1d_open_price'

MAT_VOLUME = 'gild_cn_eq_stock_quote_1d_turnover_volume'

MAT_ADJ_FACTOR = 'gild_cn_eq_stock_quote_1d_adj_factor'

MAT_DOWN_LIMIT = 'gild_cn_eq_stock_price_limit_down_limit'

MAT_ZZ_ALL = 'gild_cn_eq_index_quote_zz_all_close'

MAT_INFOPUBL_DAYS = 'gild_cn_eq_stock_fininfo_is_q_infopubldate_days'

MAT_MARKET_VAL = 'ricequant_cn_eq_stock_valuation_1d_a_share_market_val'

MAT_ZX1 = 'gild_cn_eq_stock_industry_zx1_firstindustrycode'

MAT_TURNOVER_VALUE = 'gild_cn_eq_stock_quote_1d_turnover_value'

MAT_BUY_VALUE_XL = 'gild_cn_eq_stock_capflow_1d_buy_value_xl'

MAT_BUY_VALUE_L = 'gild_cn_eq_stock_capflow_1d_buy_value_l'

MAT_BUY_VOLUME_XL = 'gild_cn_eq_stock_capflow_1d_buy_volume_xl'

MAT_BUY_VOLUME_L = 'gild_cn_eq_stock_capflow_1d_buy_volume_l'

def _strip_exchange_suffix(s: pd.Series | pd.DataFrame) -> pd.Series | pd.DataFrame:
    """统一 symbol 命名: '000001.SZ' / '600000.SH' → '000001' / '600000'.

    ricequant matrix 含交易所后缀, gild matrix 不含; 在 calc 内 reindex 前统一格式.
    """
    if isinstance(s, pd.Series):
        s = s.copy()
        s.index = pd.Index([str(x).split('.')[0] for x in s.index])
        return s
    elif isinstance(s, pd.DataFrame):
        s = s.copy()
        s.columns = pd.Index([str(x).split('.')[0] for x in s.columns])
        return s
    return s

def _decode_announce_dates(infopubl_panel: pd.DataFrame) -> dict[str, set[str]]:
    """从季度 OTV infopubldate_days panel 解码每只股票的所有公告日.

    SPEC §5.3 #4 + ALIGN_REPORT m-9: 字段语义 `infopubldate_days = (announce_date - 1970-01-01).days` (int 编码).
    OTV index = 季报 enddate, 仅在季末日有值; value = infopubldate (距 1970 天).

    Returns: dict {stock_code: set of announce_date strings 'YYYY-MM-DD'}
    """
    result: dict[str, set[str]] = {}
    epoch = pd.Timestamp('1970-01-01')
    for stock in infopubl_panel.columns:
        col = infopubl_panel[stock].dropna()
        if col.empty:
            continue
        announce_dates = set()
        for v in col.unique():
            try:
                d = epoch + pd.Timedelta(days=int(v))
                announce_dates.add(d.strftime('%Y-%m-%d'))
            except (ValueError, TypeError, OverflowError):
                continue
        result[stock] = announce_dates
    return result

def _compute_decay_weights(m: int=M_WEIGHT, H: int=H_HALF) -> np.ndarray:
    """SPEC §3.1 Step 4: w_i = 2^{-(m-j+1)/H} / Σ 2^{-j/H}, 越近权重越大."""
    j = np.arange(1, m + 1)
    w_unnorm = np.power(2.0, -(m - j + 1) / H)
    return w_unnorm / w_unnorm.sum()

def _compute_special_mask(data: dict) -> pd.DataFrame:
    """SPEC §2.2: 特殊时点 mask = 盈余公告日 ∪ 一字跌停日 ∪ 反弹动量日.

    Returns: (W, N) bool DataFrame, True 表示该 (date, symbol) 是特殊时点.
    """
    close = data[MAT_CLOSE]
    n_dates, n_symbols = close.shape
    earnings_mask = pd.DataFrame(False, index=close.index, columns=close.columns)
    if MAT_INFOPUBL_DAYS in data:
        infopubl_panel = data[MAT_INFOPUBL_DAYS]
        announce_dates_per_stock = _decode_announce_dates(infopubl_panel)
        panel_date_strs = pd.Index([str(d)[:10] for d in close.index])
        for stock in close.columns:
            ann = announce_dates_per_stock.get(stock)
            if not ann:
                continue
            stock_mask = panel_date_strs.isin(ann)
            if stock_mask.any():
                earnings_mask[stock] = stock_mask
    high = data[MAT_HIGH]
    low = data[MAT_LOW]
    open_ = data[MAT_OPEN]
    down_limit = data[MAT_DOWN_LIMIT].reindex_like(close)
    limit_down_mask = ((high == low) & (open_ == close) & (close == low) & (close == down_limit)).fillna(False)
    zz_close = data[MAT_ZZ_ALL]
    if isinstance(zz_close, pd.DataFrame):
        zz_series = zz_close.iloc[:, 0]
    else:
        zz_series = zz_close
    zz_ret = zz_series.pct_change()
    zz_cumret_n = zz_series.pct_change(REBOUND_LOOKBACK)
    rebound_dates = (zz_cumret_n.shift(1) <= REBOUND_DRAWDOWN) & (zz_ret >= REBOUND_BOUNCE)
    rebound_dates = rebound_dates.fillna(False)
    rebound_mask = pd.DataFrame(np.tile(rebound_dates.values[:, None], (1, n_symbols)), index=close.index, columns=close.columns)
    return earnings_mask | limit_down_mask | rebound_mask

def _compute_excess_returns(data: dict) -> pd.DataFrame:
    """复权后日收益率 - 中证全指日收益率 (SPEC §3.1 Step 5).

    Returns: (W, N) DataFrame of excess returns.
    """
    close = data[MAT_CLOSE]
    adj = data[MAT_ADJ_FACTOR].reindex_like(close)
    adj_close = close * adj
    stock_ret = adj_close.pct_change()
    zz_close = data[MAT_ZZ_ALL]
    if isinstance(zz_close, pd.DataFrame):
        zz_series = zz_close.iloc[:, 0]
    else:
        zz_series = zz_close
    mkt_ret = zz_series.pct_change()
    return stock_ret.sub(mkt_ret, axis=0)

def _run_umr_pipeline(R_panel: pd.DataFrame, excess_panel: pd.DataFrame, special_mask: pd.DataFrame) -> pd.Series:
    """SPEC §3.1 Step 2-5: 特殊时点替换 → Risk_t → 加权累加 → 当 bar 截面 f_t.

    Args:
        R_panel: (W, N) 风险代理时序面板
        excess_panel: (W, N) 超额收益面板
        special_mask: (W, N) bool 特殊时点 mask

    Returns: 当 bar 截面 f_t (index=symbol)
    """
    R_ts_min = R_panel.rolling(D_RISK, min_periods=1).min()
    R_tilde = R_panel.where(~special_mask, R_ts_min)
    Risk = R_tilde.rolling(D_RISK, min_periods=D_RISK).mean() - R_tilde
    weighted = Risk * excess_panel
    if len(weighted) < M_WEIGHT:
        return pd.Series(np.nan, index=R_panel.columns)
    last_m = weighted.iloc[-M_WEIGHT:]
    w = _compute_decay_weights()
    valid_count = last_m.notna().sum(axis=0)
    min_valid = 5
    w_panel = pd.DataFrame(np.tile(w[:, None], (1, last_m.shape[1])), index=last_m.index, columns=last_m.columns)
    w_panel_valid = w_panel.where(last_m.notna(), 0.0)
    w_sum = w_panel_valid.sum(axis=0)
    weighted_clean = (last_m * w_panel).fillna(0.0).sum(axis=0)
    f_t = weighted_clean / w_sum.where(w_sum > 0, np.nan)
    f_t[valid_count < min_valid] = np.nan
    return f_t

def _neutralize_section(f_t: pd.Series, industry_dummy_row: pd.Series, log_mv: pd.Series, p_risk_neg: pd.Series, p_alpha_neg: pd.Series) -> pd.Series:
    """SPEC §3.1 Step 6: 截面 OLS 剥离 (行业 dummy + log(MV) + P_risk_neg + P_alpha_neg).

    Returns: 残差 ε (index=symbol, NaN 保留)
    """
    long = industry_dummy_row.dropna().reset_index()
    long.columns = ['industry', 'stock', 'dummy']
    ind_oh = long.pivot_table(index='stock', columns='industry', values='dummy', aggfunc='first').fillna(0.0)
    log_mv_a = log_mv.reindex(f_t.index)
    prn_a = p_risk_neg.reindex(f_t.index)
    pan_a = p_alpha_neg.reindex(f_t.index)
    valid_mask = f_t.notna() & log_mv_a.notna() & prn_a.notna() & pan_a.notna()
    if int(valid_mask.sum()) < 50:
        return pd.Series(np.nan, index=f_t.index)
    common = f_t[valid_mask].index.intersection(ind_oh.index)
    if len(common) < 50:
        return pd.Series(np.nan, index=f_t.index)
    log_mv = log_mv_a
    p_risk_neg = prn_a
    p_alpha_neg = pan_a
    y = f_t.loc[common].astype(float)
    mv = log_mv.loc[common].astype(float).rename('log_mv')
    prn = p_risk_neg.loc[common].astype(float).rename('p_risk_neg')
    pan = p_alpha_neg.loc[common].astype(float).rename('p_alpha_neg')
    ind = ind_oh.loc[common].astype(float)
    if ind.shape[1] > 1:
        ind = ind.iloc[:, 1:]
    X = pd.concat([pd.Series(1.0, index=common, name='intercept'), mv, prn, pan, ind], axis=1)
    X_arr = X.values.astype(float)
    y_arr = y.values.astype(float)
    try:
        beta, *_ = np.linalg.lstsq(X_arr, y_arr, rcond=None)
    except np.linalg.LinAlgError:
        return pd.Series(np.nan, index=f_t.index)
    resid = y_arr - X_arr @ beta
    out = pd.Series(np.nan, index=f_t.index)
    out.loc[common] = resid
    return out

def _winsorize_zscore(s: pd.Series, k: float=WINSORIZE_K) -> pd.Series:
    """SPEC §3.1 Step 7: MAD ±k σ winsorize + zscore."""
    valid = s.dropna()
    if len(valid) < 10:
        return pd.Series(np.nan, index=s.index)
    median = valid.median()
    mad = (valid - median).abs().median()
    if mad == 0:
        return pd.Series(0.0, index=s.index).where(s.notna())
    sigma_robust = 1.4826 * mad
    lower, upper = (median - k * sigma_robust, median + k * sigma_robust)
    clipped = s.clip(lower=lower, upper=upper)
    return (clipped - clipped.mean()) / clipped.std(ddof=1)

def _compute_p_neg(panel: pd.DataFrame, m: int=M_WEIGHT) -> pd.Series:
    """SPEC §2.3: 过去 m 天负值占比 (P_risk_neg / P_alpha_neg)."""
    if len(panel) < m:
        return pd.Series(np.nan, index=panel.columns)
    last_m = panel.iloc[-m:]
    n_valid = last_m.notna().sum(axis=0)
    n_neg = (last_m < 0).sum(axis=0)
    p = n_neg / n_valid.where(n_valid > 0, np.nan)
    return p

class Factor(BaseFactor):
    factor_code = 'UMR_VWAP_DRIFT'
    factor_name = '大单买入价偏离调整UMR'
    author = 'panyue'
    version = '0.1.0'
    category = 'other'
    market = 'CN_STOCK'
    frequency = 'M'
    description = '用大单+超大单 VWAP 偏离全天 VWAP 的绝对值作为风险代理的 UMR (gild capflow 替代 wind moneyflow)'
    origin = 'matrix_derived'
    dependencies = (Dependency(MAT_CLOSE, window=LOOKBACK_DAYS), Dependency(MAT_HIGH, window=LOOKBACK_DAYS), Dependency(MAT_LOW, window=LOOKBACK_DAYS), Dependency(MAT_OPEN, window=LOOKBACK_DAYS), Dependency(MAT_VOLUME, window=LOOKBACK_DAYS), Dependency(MAT_ADJ_FACTOR, window=LOOKBACK_DAYS), Dependency(MAT_DOWN_LIMIT, window=LOOKBACK_DAYS), Dependency(MAT_ZZ_ALL, window=LOOKBACK_DAYS), Dependency(MAT_INFOPUBL_DAYS, window=LOOKBACK_DAYS, sparse_ffill=True), Dependency(MAT_MARKET_VAL, window=LOOKBACK_DAYS), Dependency(MAT_TURNOVER_VALUE, window=LOOKBACK_DAYS), Dependency(MAT_BUY_VALUE_XL, window=LOOKBACK_DAYS), Dependency(MAT_BUY_VALUE_L, window=LOOKBACK_DAYS), Dependency(MAT_BUY_VOLUME_XL, window=LOOKBACK_DAYS), Dependency(MAT_BUY_VOLUME_L, window=LOOKBACK_DAYS), Dependency(MAT_ZX1, window=1, as_industry_dummy=True))

    def calc(self, data: dict) -> pd.Series:
        close = data[MAT_CLOSE]
        volume = data[MAT_VOLUME]
        turnover = data[MAT_TURNOVER_VALUE]
        bv_xl = data[MAT_BUY_VALUE_XL].reindex_like(close)
        bv_l = data[MAT_BUY_VALUE_L].reindex_like(close)
        bvol_xl = data[MAT_BUY_VOLUME_XL].reindex_like(close)
        bvol_l = data[MAT_BUY_VOLUME_L].reindex_like(close)
        big_value = bv_xl.fillna(0) + bv_l.fillna(0)
        big_volume = bvol_xl.fillna(0) + bvol_l.fillna(0)
        vwap_big = big_value / big_volume.replace(0, np.nan)
        vwap_all = turnover / volume.replace(0, np.nan)
        vwap_drift_panel = (vwap_big - vwap_all).abs() / vwap_all.replace(0, np.nan)
        special = _compute_special_mask(data)
        excess = _compute_excess_returns(data)
        f_t = _run_umr_pipeline(vwap_drift_panel, excess, special)
        R_ts_min = vwap_drift_panel.rolling(D_RISK, min_periods=1).min()
        R_tilde = vwap_drift_panel.where(~special, R_ts_min)
        Risk = R_tilde.rolling(D_RISK, min_periods=D_RISK).mean() - R_tilde
        p_risk_neg = _compute_p_neg(Risk)
        p_alpha_neg = _compute_p_neg(excess)
        log_mv = np.log(_strip_exchange_suffix(data[MAT_MARKET_VAL].iloc[-1].replace(0, np.nan)))
        ind_row = data[MAT_ZX1].iloc[-1]
        resid = _neutralize_section(f_t, ind_row, log_mv, p_risk_neg, p_alpha_neg)
        return _winsorize_zscore(resid)
